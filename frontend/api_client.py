import os
from typing import Any

import httpx


class ApiClientError(Exception):
    """Raised when the FastAPI backend returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: int = 0, code: str = "api_error") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class GraphRAGApiClient:
    """Dedicated HTTP client for communicating with the FastAPI GraphRAG backend."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float | None = None,
    ) -> None:
        resolved_url = base_url or os.environ.get("API_BASE_URL", "http://localhost:8000")
        self.base_url = resolved_url.rstrip("/")
        self.token = token
        self.timeout = timeout or float(os.environ.get("REQUEST_TIMEOUT_SECONDS", "30.0"))

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.request(
                    method=method,
                    url=url,
                    headers=self._headers(),
                    json=json_body,
                    params=params,
                    files=files,
                )
        except httpx.TimeoutException as exc:
            raise ApiClientError("Backend request timed out. Please try again.") from exc
        except httpx.RequestError as exc:
            raise ApiClientError(
                f"Unable to connect to backend API at {self.base_url}."
            ) from exc

        if response.status_code >= 400:
            message = f"Request failed with status {response.status_code}."
            code = "api_error"
            try:
                payload = response.json()
                err = payload.get("error", {})
                if isinstance(err, dict):
                    message = err.get("message") or message
                    code = err.get("code") or code
                elif "detail" in payload:
                    message = str(payload["detail"])
            except Exception:
                pass
            raise ApiClientError(message=message, status_code=response.status_code, code=code)

        if response.status_code == 204 or not response.content:
            return {}
        return response.json()

    def get_health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def get_readiness(self) -> dict[str, Any]:
        return self._request("GET", "/ready")

    def register_tenant(
        self,
        *,
        tenant_name: str,
        tenant_slug: str,
        email: str,
        password: str,
        retention_days: int = 365,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/auth/register",
            json_body={
                "tenant_name": tenant_name,
                "tenant_slug": tenant_slug,
                "email": email,
                "password": password,
                "retention_days": retention_days,
            },
        )

    def login(self, *, tenant_slug: str, email: str, password: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/auth/login",
            json_body={
                "tenant_slug": tenant_slug,
                "email": email,
                "password": password,
            },
        )

    def get_me(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/auth/me")

    def list_users(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/auth/users")

    def create_user(self, *, email: str, password: str, role: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/auth/users",
            json_body={"email": email, "password": password, "role": role},
        )

    def submit_text_document(
        self, *, title: str, content: str, source_type: str = "text"
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/documents",
            json_body={"title": title, "content": content, "source_type": source_type},
        )

    def upload_document(self, *, filename: str, content: bytes) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/documents/upload",
            files={"file": (filename, content)},
        )

    def list_documents(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/documents", params={"limit": limit})

    def get_document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/documents/{document_id}")

    def delete_document(self, document_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/v1/documents/{document_id}")

    def purge_expired_documents(self) -> dict[str, Any]:
        return self._request("POST", "/api/v1/documents/retention/purge")

    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/documents/jobs", params={"limit": limit})

    def query(
        self,
        *,
        question: str,
        retrieval_mode: str = "auto",
        top_k: int = 5,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/query",
            json_body={
                "question": question,
                "retrieval_mode": retrieval_mode,
                "top_k": top_k,
                "use_cache": use_cache,
            },
        )

    def list_entities(self, search: str = "", limit: int = 50) -> list[dict[str, Any]]:
        return self._request(
            "GET", "/api/v1/graph/entities", params={"search": search, "limit": limit}
        )

    def get_subgraph(self, entity: str = "", limit: int = 50) -> dict[str, Any]:
        return self._request(
            "GET", "/api/v1/graph/subgraph", params={"entity": entity, "limit": limit}
        )

    def list_communities(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/graph/communities")

    def rebuild_communities(self) -> dict[str, Any]:
        return self._request("POST", "/api/v1/graph/communities/rebuild")

    def get_analytics_summary(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/analytics/summary")

    def list_recent_queries(self, limit: int = 25) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/analytics/queries", params={"limit": limit})

    def list_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/analytics/audit-logs", params={"limit": limit})
