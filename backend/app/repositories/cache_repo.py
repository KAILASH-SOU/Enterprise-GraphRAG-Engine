import hashlib
import json
import time
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)


class CacheRepository:
    """Redis repository for query/embedding caches, corpus versions, and rate limiting."""

    def __init__(self, redis_client: Any | None, default_ttl_seconds: int = 3600) -> None:
        self._redis = redis_client
        self._ttl = default_ttl_seconds

    async def get_corpus_version(self, tenant_id: str) -> int:
        if self._redis is None:
            return 1
        try:
            val = await self._redis.get(f"graphrag:corpus_ver:{tenant_id}")
            return int(val) if val else 1
        except Exception as exc:
            logger.warning(
                "Redis corpus version read failed", extra={"extra_data": {"error": str(exc)}}
            )
            return 1

    async def bump_corpus_version(self, tenant_id: str) -> int:
        if self._redis is None:
            return 1
        try:
            return int(await self._redis.incr(f"graphrag:corpus_ver:{tenant_id}"))
        except Exception as exc:
            logger.warning(
                "Redis corpus version bump failed", extra={"extra_data": {"error": str(exc)}}
            )
            return 1

    @staticmethod
    def _query_cache_key(
        tenant_id: str, corpus_version: int, retrieval_mode: str, question: str
    ) -> str:
        normalized = " ".join(question.strip().lower().split())
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
        return f"graphrag:qcache:{tenant_id}:v{corpus_version}:{retrieval_mode}:{digest}"

    async def get_cached_query(
        self, tenant_id: str, retrieval_mode: str, question: str
    ) -> dict[str, Any] | None:
        if self._redis is None:
            return None
        try:
            version = await self.get_corpus_version(tenant_id)
            key = self._query_cache_key(tenant_id, version, retrieval_mode, question)
            raw = await self._redis.get(key)
            if not raw:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.warning(
                "Redis query cache read failed", extra={"extra_data": {"error": str(exc)}}
            )
            return None

    async def set_cached_query(
        self,
        tenant_id: str,
        retrieval_mode: str,
        question: str,
        payload: dict[str, Any],
    ) -> None:
        if self._redis is None:
            return
        try:
            version = await self.get_corpus_version(tenant_id)
            key = self._query_cache_key(tenant_id, version, retrieval_mode, question)
            await self._redis.setex(key, self._ttl, json.dumps(payload))
        except Exception as exc:
            logger.warning(
                "Redis query cache write failed", extra={"extra_data": {"error": str(exc)}}
            )

    async def get_cached_embedding(self, model: str, text: str) -> list[float] | None:
        if self._redis is None:
            return None
        try:
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            raw = await self._redis.get(f"graphrag:emb:{model}:{digest}")
            if not raw:
                return None
            return json.loads(raw)
        except Exception:
            return None

    async def set_cached_embedding(self, model: str, text: str, embedding: list[float]) -> None:
        if self._redis is None:
            return
        try:
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            await self._redis.setex(f"graphrag:emb:{model}:{digest}", 86400, json.dumps(embedding))
        except Exception:
            return

    async def check_rate_limit(self, tenant_id: str, limit_per_minute: int) -> bool:
        """Returns True if request is allowed under sliding 60-second window."""
        if self._redis is None or limit_per_minute <= 0:
            return True
        bucket = int(time.time() // 60)
        key = f"graphrag:rl:{tenant_id}:{bucket}"
        try:
            count = await self._redis.incr(key)
            if count == 1:
                await self._redis.expire(key, 65)
            return int(count) <= limit_per_minute
        except Exception as exc:
            logger.warning(
                "Redis rate limiter degraded gracefully", extra={"extra_data": {"error": str(exc)}}
            )
            return True
