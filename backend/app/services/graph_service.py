from typing import Any

from app.core.config import Settings
from app.core.security import assert_role
from app.pipeline.community import detect_communities, summarize_communities
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.tenant_repo import TenantRepository


class GraphService:
    """Service for tenant-scoped knowledge graph exploration and community rebuilding."""

    def __init__(
        self,
        *,
        settings: Settings,
        graph_repo: GraphRepository,
        document_repo: DocumentRepository,
        tenant_repo: TenantRepository,
        cache_repo: CacheRepository,
        openai_client: Any,
    ) -> None:
        self._settings = settings
        self._graph_repo = graph_repo
        self._doc_repo = document_repo
        self._tenant_repo = tenant_repo
        self._cache_repo = cache_repo
        self._openai_client = openai_client

    def list_entities(
        self, *, tenant_id: str, search: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        return self._graph_repo.list_entities(tenant_id=tenant_id, search=search, limit=limit)

    def get_subgraph(self, *, tenant_id: str, entity: str = "", limit: int = 50) -> dict[str, Any]:
        return self._graph_repo.get_subgraph(tenant_id=tenant_id, entity=entity, limit=limit)

    async def list_communities(self, *, tenant_id: str) -> list[dict[str, Any]]:
        return await self._doc_repo.list_communities(tenant_id)

    async def rebuild_communities(
        self, *, tenant_id: str, user_id: str, user_role: str
    ) -> dict[str, Any]:
        assert_role(user_role, ("admin", "editor"))
        nodes, edges = self._graph_repo.export_tenant_entity_graph(tenant_id)
        clusters = detect_communities(nodes, edges)
        summarized = await summarize_communities(
            clusters,
            openai_client=self._openai_client,
            model=self._settings.openai_model,
        )
        self._graph_repo.save_communities(tenant_id, summarized)
        await self._doc_repo.upsert_communities(tenant_id, summarized)
        await self._cache_repo.bump_corpus_version(tenant_id)
        await self._tenant_repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action="graph.communities_rebuild",
            resource_type="community",
            metadata={"community_count": len(summarized)},
        )
        return {
            "community_count": len(summarized),
            "communities": [
                {
                    "community_key": c["community_key"],
                    "title": c["title"],
                    "summary": c["summary"],
                    "entity_count": c["entity_count"],
                }
                for c in summarized
            ],
        }
