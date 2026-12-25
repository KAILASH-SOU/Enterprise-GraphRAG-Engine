import asyncio
from typing import Any

from app.core.config import Settings
from app.core.database import get_pinecone_client
from app.core.llm import estimate_tokens
from app.core.logging import get_logger
from app.models.domain import ExtractedEntity, ExtractedRelationship
from app.pipeline.chunking import chunk_text
from app.pipeline.embeddings import get_embedding, get_embeddings_batch
from app.pipeline.extractor import extract_entities_and_relationships
from app.pipeline.parser import compute_content_hash
from app.repositories.cache_repo import CacheRepository
from app.repositories.document_repo import DocumentRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.vector_repo import PineconeVectorRepository, VectorRepository

logger = get_logger(__name__)


async def ingest_document(
    document_id: str,
    text: str,
    settings: Settings,
    qdrant_client: Any,
    postgres_pool: Any,
    neo4j_driver: Any,
    openai_client: Any,
) -> dict[str, Any]:
    """Legacy single-document ingestion entry point preserved for compatibility."""
    from qdrant_client.models import PointStruct

    chunks = chunk_text(text)
    if not chunks:
        return {
            "document_id": document_id,
            "chunk_count": 0,
            "vectors_stored": 0,
            "graph_nodes_created": 0,
        }

    points = []
    for i, chunk in enumerate(chunks):
        embedding = await get_embedding(chunk, openai_client, settings.openai_embedding_model)
        points.append(
            PointStruct(
                id=f"{document_id}_{i}",
                vector=embedding,
                payload={
                    "document_id": document_id,
                    "chunk_index": i,
                    "chunk_text": chunk,
                },
            )
        )

    qdrant_client.upsert(
        collection_name=settings.qdrant_collection_name,
        points=points,
    )

    async with postgres_pool.acquire() as conn:
        for i, chunk in enumerate(chunks):
            await conn.execute(
                "INSERT INTO document_chunks (document_id, chunk_index, chunk_text) "
                "VALUES ($1, $2, $3)",
                document_id,
                i,
                chunk,
            )

    with neo4j_driver.session(database=settings.neo4j_database) as session:
        session.run(
            "MERGE (d:Document {id: $document_id}) SET d.text_preview = $preview",
            document_id=document_id,
            preview=text[:200],
        )
        for i, chunk in enumerate(chunks):
            session.run(
                """
                MERGE (d:Document {id: $document_id})
                MERGE (c:Chunk {id: $chunk_id})
                SET c.text = $chunk_text, c.index = $index
                MERGE (d)-[:HAS_CHUNK]->(c)
                """,
                document_id=document_id,
                chunk_id=f"{document_id}_{i}",
                chunk_text=chunk,
                index=i,
            )

    return {
        "document_id": document_id,
        "chunk_count": len(chunks),
        "vectors_stored": len(points),
        "graph_nodes_created": len(chunks) + 1,
    }


async def run_enterprise_ingestion(
    *,
    tenant_id: str,
    document_id: str,
    job_id: str,
    title: str,
    source_type: str,
    text: str,
    settings: Settings,
    document_repo: DocumentRepository,
    vector_repo: VectorRepository | PineconeVectorRepository,
    graph_repo: GraphRepository,
    cache_repo: CacheRepository,
    openai_client: Any,
) -> dict[str, Any]:
    """Runs idempotent multi-tenant GraphRAG ingestion across Qdrant, Postgres, and Neo4j."""
    await document_repo.mark_job_processing(tenant_id, job_id, document_id)

    try:
        chunks = chunk_text(text)
        if not chunks:
            await document_repo.replace_chunks_and_complete_job(
                tenant_id=tenant_id,
                document_id=document_id,
                job_id=job_id,
                chunks=[],
                entities_extracted=0,
                relationships_created=0,
            )
            return {
                "document_id": document_id,
                "chunk_count": 0,
                "vectors_stored": 0,
                "entities_extracted": 0,
                "relationships_created": 0,
            }

        pinecone_client = None
        if settings.embedding_provider == "pinecone":
            pinecone_client = (
                vector_repo.client
                if isinstance(vector_repo, PineconeVectorRepository)
                else get_pinecone_client(settings)
            )

        embeddings = await get_embeddings_batch(
            chunks,
            openai_client,
            model=settings.openai_embedding_model,
            cache_repo=cache_repo,
            embedding_provider=settings.embedding_provider,
            pinecone_client=pinecone_client,
            input_type="passage",
            dimension=settings.embedding_dimension,
        )

        # Extract entities/relationships concurrently per chunk (bounded to avoid rate bursts)
        semaphore = asyncio.Semaphore(4)

        async def _extract_one(
            chunk_str: str,
        ) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
            async with semaphore:
                return await extract_entities_and_relationships(
                    chunk_str, openai_client, model=settings.openai_model
                )

        extraction_results = await asyncio.gather(*(_extract_one(c) for c in chunks))

        chunk_entities: dict[int, list[ExtractedEntity]] = {}
        unique_entities: set[str] = set()
        all_relationships: list[ExtractedRelationship] = []
        seen_rel_keys: set[tuple[str, str, str]] = set()

        for idx, (ents, rels) in enumerate(extraction_results):
            chunk_entities[idx] = ents
            for ent in ents:
                unique_entities.add(ent.canonical_name)
            for rel in rels:
                key = (rel.source, rel.target, rel.relation_type)
                if key not in seen_rel_keys:
                    seen_rel_keys.add(key)
                    all_relationships.append(rel)

        vectors_stored = vector_repo.upsert_document_chunks(
            tenant_id=tenant_id,
            document_id=document_id,
            document_title=title,
            chunks=[(idx, chunk, embeddings[idx]) for idx, chunk in enumerate(chunks)],
        )

        graph_repo.write_document_graph(
            tenant_id=tenant_id,
            document_id=document_id,
            title=title,
            source_type=source_type,
            preview=text[:200],
            chunks=[(idx, chunk) for idx, chunk in enumerate(chunks)],
            chunk_entities=chunk_entities,
            relationships=all_relationships,
        )

        pg_chunks = [
            (idx, chunk, compute_content_hash(chunk), estimate_tokens(chunk))
            for idx, chunk in enumerate(chunks)
        ]
        await document_repo.replace_chunks_and_complete_job(
            tenant_id=tenant_id,
            document_id=document_id,
            job_id=job_id,
            chunks=pg_chunks,
            entities_extracted=len(unique_entities),
            relationships_created=len(all_relationships),
        )
        await cache_repo.bump_corpus_version(tenant_id)

        return {
            "document_id": document_id,
            "chunk_count": len(chunks),
            "vectors_stored": vectors_stored,
            "entities_extracted": len(unique_entities),
            "relationships_created": len(all_relationships),
        }
    except Exception as exc:
        logger.exception(
            "Enterprise ingestion failed",
            extra={
                "extra_data": {"tenant_id": tenant_id, "document_id": document_id, "job_id": job_id}
            },
        )
        await document_repo.mark_job_failed(tenant_id, job_id, document_id, str(exc))
        raise
