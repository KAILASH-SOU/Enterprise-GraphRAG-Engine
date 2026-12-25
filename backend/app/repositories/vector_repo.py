import uuid
from typing import Any


def build_point_id(tenant_id: str, document_id: str, chunk_index: int) -> str:
    """Builds a deterministic UUIDv5 point ID for idempotent Qdrant upserts."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}:{document_id}:{chunk_index}"))


class VectorRepository:
    """Qdrant repository enforcing strict tenant_id filtering on every read and write."""

    def __init__(self, client: Any, collection_name: str) -> None:
        self._client = client
        self._collection_name = collection_name

    def upsert_document_chunks(
        self,
        *,
        tenant_id: str,
        document_id: str,
        document_title: str,
        chunks: list[tuple[int, str, list[float]]],
    ) -> int:
        from qdrant_client.models import PointStruct

        if not chunks:
            return 0

        points = [
            PointStruct(
                id=build_point_id(tenant_id, document_id, idx),
                vector=embedding,
                payload={
                    "tenant_id": tenant_id,
                    "document_id": document_id,
                    "document_title": document_title,
                    "chunk_index": idx,
                    "chunk_text": text,
                    "chunk_id": f"{document_id}_{idx}",
                },
            )
            for idx, text, embedding in chunks
        ]
        self._client.upsert(collection_name=self._collection_name, points=points)
        return len(points)

    def search_similar(
        self,
        *,
        tenant_id: str,
        query_vector: list[float],
        limit: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

        conditions: list[Any] = [FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id))]
        if document_ids:
            conditions.append(FieldCondition(key="document_id", match=MatchAny(any=document_ids)))

        tenant_filter = Filter(must=conditions)
        response = self._client.query_points(
            collection_name=self._collection_name,
            query=query_vector,
            query_filter=tenant_filter,
            limit=limit,
            with_payload=True,
        )
        points = getattr(response, "points", response)
        results: list[dict[str, Any]] = []
        for hit in points:
            payload = getattr(hit, "payload", {}) or {}
            # Defense-in-depth verification even after Qdrant payload filter
            if payload.get("tenant_id") != tenant_id:
                continue
            results.append(
                {
                    "document_id": payload.get("document_id", ""),
                    "document_title": payload.get("document_title", ""),
                    "chunk_index": int(payload.get("chunk_index", 0)),
                    "chunk_text": payload.get("chunk_text", ""),
                    "score": float(getattr(hit, "score", 0.0) or 0.0),
                }
            )
        return results

    def delete_document_vectors(self, *, tenant_id: str, document_id: str) -> None:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        selector = FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
                    FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                ]
            )
        )
        self._client.delete(
            collection_name=self._collection_name,
            points_selector=selector,
        )


def build_pinecone_vector_id(document_id: str, chunk_index: int) -> str:
    """Builds a deterministic prefix-listable vector ID for Pinecone upserts and deletes."""
    return f"{document_id}#{chunk_index}"


class PineconeVectorRepository:
    """Pinecone repository enforcing strict tenant isolation via namespace + metadata filter."""

    _UPSERT_BATCH_SIZE = 100
    _MAX_METADATA_TEXT_CHARS = 30000

    def __init__(self, client: Any, index_name: str, host: str = "") -> None:
        self._client = client
        self._index_name = index_name
        self._host = host.strip()
        self._index: Any | None = None

    @property
    def client(self) -> Any:
        return self._client

    def _get_index(self) -> Any:
        if self._index is None:
            if self._host:
                self._index = self._client.Index(host=self._host)
            else:
                self._index = self._client.Index(self._index_name)
        return self._index

    def upsert_document_chunks(
        self,
        *,
        tenant_id: str,
        document_id: str,
        document_title: str,
        chunks: list[tuple[int, str, list[float]]],
    ) -> int:
        if not chunks:
            return 0

        index = self._get_index()
        vectors = [
            {
                "id": build_pinecone_vector_id(document_id, idx),
                "values": list(embedding),
                "metadata": {
                    "tenant_id": tenant_id,
                    "document_id": document_id,
                    "document_title": document_title,
                    "chunk_index": idx,
                    "chunk_text": text[: self._MAX_METADATA_TEXT_CHARS],
                    "chunk_id": f"{document_id}_{idx}",
                },
            }
            for idx, text, embedding in chunks
        ]
        for start in range(0, len(vectors), self._UPSERT_BATCH_SIZE):
            batch = vectors[start : start + self._UPSERT_BATCH_SIZE]
            index.upsert(vectors=batch, namespace=tenant_id)
        return len(vectors)

    def search_similar(
        self,
        *,
        tenant_id: str,
        query_vector: list[float],
        limit: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        index = self._get_index()
        metadata_filter: dict[str, Any] = {"tenant_id": {"$eq": tenant_id}}
        if document_ids:
            metadata_filter["document_id"] = {"$in": list(document_ids)}

        response = index.query(
            vector=list(query_vector),
            top_k=limit,
            namespace=tenant_id,
            include_metadata=True,
            filter=metadata_filter,
        )
        matches = (
            response.get("matches", [])
            if isinstance(response, dict)
            else getattr(response, "matches", []) or []
        )

        results: list[dict[str, Any]] = []
        for match in matches:
            metadata = (
                match.get("metadata", {})
                if isinstance(match, dict)
                else getattr(match, "metadata", {}) or {}
            )
            if metadata.get("tenant_id") != tenant_id:
                continue
            score = (
                match.get("score", 0.0)
                if isinstance(match, dict)
                else getattr(match, "score", 0.0) or 0.0
            )
            results.append(
                {
                    "document_id": str(metadata.get("document_id", "")),
                    "document_title": str(metadata.get("document_title", "")),
                    "chunk_index": int(metadata.get("chunk_index", 0)),
                    "chunk_text": str(metadata.get("chunk_text", "")),
                    "score": float(score),
                }
            )
        return results

    def delete_document_vectors(self, *, tenant_id: str, document_id: str) -> None:
        index = self._get_index()
        try:
            index.delete(
                filter={
                    "tenant_id": {"$eq": tenant_id},
                    "document_id": {"$eq": document_id},
                },
                namespace=tenant_id,
            )
        except Exception:
            # Fallback for indexes/plans that prefer prefix ID listing over filter deletes
            prefix = f"{document_id}#"
            for id_batch in index.list(prefix=prefix, namespace=tenant_id):
                ids = list(id_batch) if not isinstance(id_batch, str) else [id_batch]
                if ids:
                    index.delete(ids=ids, namespace=tenant_id)


def create_vector_repository(
    vector_client: Any, settings: Any
) -> VectorRepository | PineconeVectorRepository:
    """Instantiates the vector repository matching the configured vector backend."""
    if getattr(settings, "vector_backend", "qdrant") == "pinecone":
        return PineconeVectorRepository(
            client=vector_client,
            index_name=settings.pinecone_index_name,
            host=getattr(settings, "pinecone_host", ""),
        )
    return VectorRepository(vector_client, settings.qdrant_collection_name)
