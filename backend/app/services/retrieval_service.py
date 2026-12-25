import re
import time
from typing import Any

from app.core.config import Settings
from app.core.database import get_pinecone_client
from app.core.exceptions import ExternalServiceError, ValidationError
from app.core.llm import estimate_cost_usd, estimate_tokens
from app.core.logging import get_logger
from app.pipeline.embeddings import get_embedding
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.tenant_repo import TenantRepository
from app.repositories.vector_repo import PineconeVectorRepository, VectorRepository

logger = get_logger(__name__)

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "what",
        "which",
        "who",
        "whom",
        "where",
        "when",
        "why",
        "how",
        "are",
        "was",
        "were",
        "does",
        "did",
        "have",
        "has",
        "had",
        "into",
        "about",
        "across",
        "between",
        "all",
        "can",
    }
)

_GLOBAL_HINTS = (
    "summarize",
    "summary",
    "overview",
    "themes",
    "overall",
    "main topics",
    "across all",
)
_MULTIHOP_HINTS = (
    "relate",
    "relationship",
    "connect",
    "depends",
    "owned by",
    "who owns",
    "impact",
    "chain",
    "path",
    "linked",
    "between",
    "responsible",
)


def classify_query(question: str) -> str:
    """Classifies query complexity for cost-aware model and retrieval routing."""
    lowered = question.strip().lower()
    if any(hint in lowered for hint in _GLOBAL_HINTS):
        return "global_summary"
    if any(hint in lowered for hint in _MULTIHOP_HINTS):
        return "multi_hop_relational"
    return "factual_lookup"


def extract_query_terms(question: str) -> list[str]:
    """Extracts meaningful keywords from a user question for graph seed matching."""
    tokens = re.findall(r"[A-Za-z0-9_-]{2,}", question.lower())
    seen: set[str] = set()
    terms: list[str] = []
    for token in tokens:
        if token in _STOPWORDS or token in seen:
            continue
        seen.add(token)
        terms.append(token)
    return terms[:10]


def rrf_fuse(
    vector_hits: list[dict[str, Any]],
    graph_chunks: list[dict[str, Any]],
    *,
    k: int = 60,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Combines vector and graph chunk rankings via Reciprocal Rank Fusion."""
    scored: dict[tuple[str, int], dict[str, Any]] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        key = (hit["document_id"], int(hit["chunk_index"]))
        entry = scored.setdefault(
            key,
            {
                "document_id": hit["document_id"],
                "document_title": hit.get("document_title", ""),
                "chunk_index": int(hit["chunk_index"]),
                "chunk_text": hit.get("chunk_text", ""),
                "rrf_score": 0.0,
                "sources": set(),
            },
        )
        entry["rrf_score"] += 1.0 / (k + rank)
        entry["sources"].add("vector")

    for rank, hit in enumerate(graph_chunks, start=1):
        key = (hit["document_id"], int(hit["chunk_index"]))
        entry = scored.setdefault(
            key,
            {
                "document_id": hit["document_id"],
                "document_title": hit.get("document_title", ""),
                "chunk_index": int(hit["chunk_index"]),
                "chunk_text": hit.get("chunk_text", ""),
                "rrf_score": 0.0,
                "sources": set(),
            },
        )
        entry["rrf_score"] += 1.0 / (k + rank)
        entry["sources"].add("graph")

    ordered = sorted(scored.values(), key=lambda x: -x["rrf_score"])[:top_n]
    for item in ordered:
        sources = sorted(item.pop("sources"))
        item["source"] = "hybrid" if len(sources) > 1 else sources[0]
        item["score"] = round(float(item.pop("rrf_score")), 4)
    return ordered


class RetrievalService:
    """Executes tenant-isolated hybrid GraphRAG retrieval, caching, and grounded synthesis."""

    def __init__(
        self,
        *,
        settings: Settings,
        document_repo: DocumentRepository,
        vector_repo: VectorRepository | PineconeVectorRepository,
        graph_repo: GraphRepository,
        cache_repo: CacheRepository,
        analytics_repo: AnalyticsRepository,
        tenant_repo: TenantRepository,
        openai_client: Any,
    ) -> None:
        self._settings = settings
        self._doc_repo = document_repo
        self._vector_repo = vector_repo
        self._graph_repo = graph_repo
        self._cache_repo = cache_repo
        self._analytics_repo = analytics_repo
        self._tenant_repo = tenant_repo
        self._openai_client = openai_client

    async def answer_query(
        self,
        *,
        tenant_id: str,
        user_id: str,
        question: str,
        retrieval_mode: str = "auto",
        top_k: int = 5,
        use_cache: bool = True,
        document_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        clean_question = question.strip()
        if not clean_question:
            raise ValidationError("Question must not be empty.")

        query_type = classify_query(clean_question)
        mode_used = self._resolve_mode(retrieval_mode, query_type)

        # Skip cache when custom document_ids filter is supplied to keep cache keys simple
        can_cache = use_cache and not document_ids
        if can_cache:
            cached = await self._cache_repo.get_cached_query(tenant_id, mode_used, clean_question)
            if cached is not None:
                latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
                cached_usage = dict(cached.get("usage", {}))
                cached_usage.update(
                    {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                        "estimated_cost_usd": 0.0,
                        "cache_hit": True,
                        "latency_ms": latency_ms,
                    }
                )
                cached["usage"] = cached_usage
                await self._analytics_repo.record_query(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    query_text=clean_question,
                    query_type=query_type,
                    retrieval_mode=mode_used,
                    model_used=str(cached_usage.get("model_used", self._settings.openai_model)),
                    cache_hit=True,
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                    estimated_cost_usd=0.0,
                    latency_ms=latency_ms,
                )
                return cached

        vector_hits: list[dict[str, Any]] = []
        graph_triples: list[dict[str, Any]] = []
        graph_chunks: list[dict[str, Any]] = []
        communities_used: list[dict[str, Any]] = []

        if mode_used in ("vector", "hybrid", "global"):
            query_vector = await self._get_or_compute_query_embedding(clean_question)
            vector_hits = self._vector_repo.search_similar(
                tenant_id=tenant_id,
                query_vector=query_vector,
                limit=max(top_k, 3),
                document_ids=document_ids,
            )

        if mode_used in ("graph", "hybrid"):
            terms = extract_query_terms(clean_question)
            subgraph = self._graph_repo.find_relevant_subgraph(
                tenant_id=tenant_id,
                terms=terms,
                hops=2 if query_type == "multi_hop_relational" else 1,
                limit=max(top_k * 3, 12),
            )
            graph_triples = subgraph["triples"]
            chunk_pairs = [
                (item["document_id"], int(item["chunk_index"]))
                for item in subgraph["chunk_keys"]
                if item.get("document_id") is not None
            ]
            if document_ids:
                allowed = set(document_ids)
                chunk_pairs = [pair for pair in chunk_pairs if pair[0] in allowed]
            resolved_chunks = await self._doc_repo.get_chunk_texts_by_keys(tenant_id, chunk_pairs)
            for doc_id, chunk_idx in chunk_pairs:
                chunk_row = resolved_chunks.get((doc_id, chunk_idx))
                if chunk_row:
                    graph_chunks.append(chunk_row)

        if mode_used in ("global", "hybrid"):
            all_communities = await self._doc_repo.list_communities(tenant_id)
            communities_used = all_communities[:4]

        fused_chunks = rrf_fuse(vector_hits, graph_chunks, top_n=top_k)

        if not fused_chunks and not graph_triples and not communities_used:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            empty_result = {
                "answer": (
                    "No matching knowledge was found in your organization's indexed documents."
                ),
                "query_type": query_type,
                "retrieval_mode_used": mode_used,
                "citations": [],
                "graph_paths": [],
                "communities_used": [],
                "usage": {
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "estimated_cost_usd": 0.0,
                    "cache_hit": False,
                    "model_used": self._settings.openai_model,
                    "latency_ms": latency_ms,
                },
            }
            await self._analytics_repo.record_query(
                tenant_id=tenant_id,
                user_id=user_id,
                query_text=clean_question,
                query_type=query_type,
                retrieval_mode=mode_used,
                model_used=self._settings.openai_model,
                cache_hit=False,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                estimated_cost_usd=0.0,
                latency_ms=latency_ms,
            )
            return empty_result

        model_used = (
            self._settings.openai_complex_model
            if query_type == "multi_hop_relational"
            else self._settings.openai_model
        )
        context_text = self._assemble_budgeted_context(
            fused_chunks=fused_chunks,
            graph_triples=graph_triples,
            communities=communities_used,
            max_tokens=self._settings.max_context_tokens,
        )

        answer, prompt_tokens, completion_tokens = await self._synthesize_answer(
            question=clean_question,
            context_text=context_text,
            model=model_used,
        )
        total_tokens = prompt_tokens + completion_tokens
        cost_usd = estimate_cost_usd(model_used, prompt_tokens, completion_tokens)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)

        response_payload = {
            "answer": answer,
            "query_type": query_type,
            "retrieval_mode_used": mode_used,
            "citations": [
                {
                    "document_id": c["document_id"],
                    "document_title": c.get("document_title", ""),
                    "chunk_index": c["chunk_index"],
                    "snippet": c["chunk_text"][:280],
                    "score": c["score"],
                    "source": c["source"],
                }
                for c in fused_chunks
            ],
            "graph_paths": [
                {
                    "source": t["source"],
                    "relation": t["relation"],
                    "target": t["target"],
                    "description": t.get("description", ""),
                }
                for t in graph_triples[:15]
            ],
            "communities_used": [c["title"] for c in communities_used],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "estimated_cost_usd": cost_usd,
                "cache_hit": False,
                "model_used": model_used,
                "latency_ms": latency_ms,
            },
        }

        if can_cache:
            await self._cache_repo.set_cached_query(
                tenant_id, mode_used, clean_question, response_payload
            )

        await self._analytics_repo.record_query(
            tenant_id=tenant_id,
            user_id=user_id,
            query_text=clean_question,
            query_type=query_type,
            retrieval_mode=mode_used,
            model_used=model_used,
            cache_hit=False,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost_usd,
            latency_ms=latency_ms,
        )
        await self._tenant_repo.write_audit_log(
            tenant_id=tenant_id,
            user_id=user_id,
            action="query.execute",
            resource_type="query",
            metadata={"mode": mode_used, "query_type": query_type, "total_tokens": total_tokens},
        )
        return response_payload

    @staticmethod
    def _resolve_mode(requested_mode: str, query_type: str) -> str:
        if requested_mode != "auto":
            return requested_mode
        if query_type == "global_summary":
            return "global"
        return "hybrid"

    async def _get_or_compute_query_embedding(self, question: str) -> list[float]:
        model = self._settings.openai_embedding_model
        cached = await self._cache_repo.get_cached_embedding(model, question)
        if cached is not None:
            return cached
        pinecone_client = None
        if self._settings.embedding_provider == "pinecone":
            pinecone_client = (
                self._vector_repo.client
                if isinstance(self._vector_repo, PineconeVectorRepository)
                else get_pinecone_client(self._settings)
            )
        try:
            vec = await get_embedding(
                question,
                self._openai_client,
                model=model,
                embedding_provider=self._settings.embedding_provider,
                pinecone_client=pinecone_client,
                input_type="query",
                dimension=self._settings.embedding_dimension,
            )
        except Exception as exc:
            raise ExternalServiceError("Failed to generate query embedding.") from exc
        await self._cache_repo.set_cached_embedding(model, question, vec)
        return vec

    @staticmethod
    def _assemble_budgeted_context(
        *,
        fused_chunks: list[dict[str, Any]],
        graph_triples: list[dict[str, Any]],
        communities: list[dict[str, Any]],
        max_tokens: int,
    ) -> str:
        sections: list[str] = []
        used_tokens = 0

        if communities:
            comm_lines = ["[Community Summaries]"]
            for comm in communities:
                line = f"- {comm['title']}: {comm['summary']}"
                cost = estimate_tokens(line)
                if used_tokens + cost > max_tokens:
                    break
                comm_lines.append(line)
                used_tokens += cost
            if len(comm_lines) > 1:
                sections.append("\n".join(comm_lines))

        if graph_triples:
            rel_lines = ["[Knowledge Graph Relationships]"]
            for triple in graph_triples:
                line = f"- {triple['source']} --[{triple['relation']}]--> {triple['target']}"
                cost = estimate_tokens(line)
                if used_tokens + cost > max_tokens:
                    break
                rel_lines.append(line)
                used_tokens += cost
            if len(rel_lines) > 1:
                sections.append("\n".join(rel_lines))

        if fused_chunks:
            chunk_lines = ["[Document Evidence]"]
            for chunk in fused_chunks:
                header = (
                    f"[{chunk['document_id']}:{chunk['chunk_index']}] "
                    f"({chunk.get('document_title', '')})"
                )
                body = f"{header}\n{chunk['chunk_text']}"
                cost = estimate_tokens(body)
                if used_tokens + cost > max_tokens:
                    remaining_chars = max(0, (max_tokens - used_tokens) * 4)
                    if remaining_chars > 120:
                        chunk_lines.append(body[:remaining_chars])
                    break
                chunk_lines.append(body)
                used_tokens += cost
            if len(chunk_lines) > 1:
                sections.append("\n".join(chunk_lines))

        return "\n\n".join(sections)

    async def _synthesize_answer(
        self, *, question: str, context_text: str, model: str
    ) -> tuple[str, int, int]:
        try:
            response = await self._openai_client.chat.completions.create(
                model=model,
                temperature=0.1,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an enterprise knowledge assistant. Answer ONLY using the "
                            "provided context. Cite sources inline using [document_id:chunk_index] "
                            "when referencing document chunks, and mention graph relationships "
                            "when relevant. If context is insufficient, say so clearly."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Context:\n{context_text}\n\nQuestion:\n{question}",
                    },
                ],
            )
        except Exception as exc:
            logger.exception("LLM synthesis failed", extra={"extra_data": {"model": model}})
            raise ExternalServiceError("Failed to synthesize answer from LLM provider.") from exc

        answer = (response.choices[0].message.content or "").strip()
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or estimate_tokens(context_text))
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or estimate_tokens(answer))
        return answer, prompt_tokens, completion_tokens
