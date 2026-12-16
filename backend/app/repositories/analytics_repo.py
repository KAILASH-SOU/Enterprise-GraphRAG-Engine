import uuid
from typing import Any


class AnalyticsRepository:
    """PostgreSQL repository for query cost, token, cache, and latency analytics."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def record_query(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        query_text: str,
        query_type: str,
        retrieval_mode: str,
        model_used: str,
        cache_hit: bool,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        estimated_cost_usd: float,
        latency_ms: float,
    ) -> None:
        log_id = str(uuid.uuid4())
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO query_logs (
                    id, tenant_id, user_id, query_text, query_type, retrieval_mode,
                    model_used, cache_hit, prompt_tokens, completion_tokens,
                    total_tokens, estimated_cost_usd, latency_ms
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                """,
                log_id,
                tenant_id,
                user_id,
                query_text[:1000],
                query_type,
                retrieval_mode,
                model_used,
                cache_hit,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                estimated_cost_usd,
                latency_ms,
            )

    async def get_summary(self, tenant_id: str) -> dict[str, Any]:
        async with self._pool.acquire() as conn:
            doc_stats = await conn.fetchrow(
                """
                SELECT COUNT(*)::int AS total_documents,
                       COALESCE(SUM(chunk_count), 0)::int AS total_chunks
                FROM documents
                WHERE tenant_id = $1
                """,
                tenant_id,
            )
            query_stats = await conn.fetchrow(
                """
                SELECT COUNT(*)::int AS total_queries,
                       COALESCE(SUM(CASE WHEN cache_hit THEN 1 ELSE 0 END), 0)::int AS cache_hits,
                       COALESCE(SUM(total_tokens), 0)::int AS total_tokens,
                       COALESCE(SUM(estimated_cost_usd), 0.0)::double precision AS total_cost_usd,
                       COALESCE(
                           AVG(CASE WHEN NOT cache_hit THEN estimated_cost_usd END),
                           0.0
                       )::double precision AS avg_uncached_cost_usd,
                       COALESCE(
                           PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY latency_ms),
                           0.0
                       )::double precision AS p50_latency_ms,
                       COALESCE(
                           PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms),
                           0.0
                       )::double precision AS p95_latency_ms
                FROM query_logs
                WHERE tenant_id = $1
                """,
                tenant_id,
            )
        total_queries = int(query_stats["total_queries"]) if query_stats else 0
        cache_hits = int(query_stats["cache_hits"]) if query_stats else 0
        avg_uncached = float(query_stats["avg_uncached_cost_usd"]) if query_stats else 0.0
        cache_hit_rate = round(cache_hits / total_queries, 4) if total_queries else 0.0
        estimated_savings_usd = round(cache_hits * avg_uncached, 6)

        return {
            "total_documents": int(doc_stats["total_documents"]) if doc_stats else 0,
            "total_chunks": int(doc_stats["total_chunks"]) if doc_stats else 0,
            "total_queries": total_queries,
            "cache_hits": cache_hits,
            "cache_hit_rate": cache_hit_rate,
            "total_tokens": int(query_stats["total_tokens"]) if query_stats else 0,
            "total_cost_usd": round(
                float(query_stats["total_cost_usd"]) if query_stats else 0.0, 6
            ),
            "estimated_savings_usd": estimated_savings_usd,
            "p50_latency_ms": round(
                float(query_stats["p50_latency_ms"]) if query_stats else 0.0, 2
            ),
            "p95_latency_ms": round(
                float(query_stats["p95_latency_ms"]) if query_stats else 0.0, 2
            ),
        }

    async def list_recent_queries(self, tenant_id: str, limit: int = 25) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, query_text, query_type, retrieval_mode, model_used,
                       cache_hit, total_tokens, estimated_cost_usd, latency_ms, created_at
                FROM query_logs
                WHERE tenant_id = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                tenant_id,
                limit,
            )
        return [dict(row) for row in rows]
