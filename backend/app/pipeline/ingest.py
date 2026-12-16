from app.core.config import Settings
from app.pipeline.chunking import chunk_text
from app.pipeline.embeddings import get_embedding


async def ingest_document(
    document_id: str,
    text: str,
    settings: Settings,
    qdrant_client,
    postgres_pool,
    neo4j_driver,
    openai_client,
) -> dict:
    from qdrant_client.models import PointStruct

    # Step 1: Split document into chunks
    chunks = chunk_text(text)
    if not chunks:
        return {
            "document_id": document_id,
            "chunk_count": 0,
            "vectors_stored": 0,
            "graph_nodes_created": 0,
        }

    # Step 2: Generate embeddings and store in Qdrant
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

    # Step 3: Store metadata in PostgreSQL
    async with postgres_pool.acquire() as conn:
        for i, chunk in enumerate(chunks):
            await conn.execute(
                "INSERT INTO document_chunks (document_id, chunk_index, chunk_text) VALUES ($1, $2, $3)",
                document_id,
                i,
                chunk,
            )

    # Step 4: Create graph nodes and relationships in Neo4j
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