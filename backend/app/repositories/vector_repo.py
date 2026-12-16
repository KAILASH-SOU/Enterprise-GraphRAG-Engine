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

        conditions: list[Any] = [
            FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id))
        ]
        if document_ids:
            conditions.append(
                FieldCondition(key="document_id", match=MatchAny(any=document_ids))
            )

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
