from typing import Any

from app.core.config import Settings

# Approximate USD per 1M tokens (input, output) for cost analytics estimation
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
    "llama-3.1-8b-instant": (0.0, 0.0),
    "llama-3.3-70b-versatile": (0.0, 0.0),
    "llama-text-embed-v2": (0.0, 0.0),
}


def get_openai_client(settings: Settings) -> Any:
    """Creates an AsyncOpenAI client with configured timeout and optional custom base URL."""
    try:
        from openai import AsyncOpenAI
    except ImportError as exc:
        raise ImportError(
            "The 'openai' package is not installed. Install it with: uv add openai"
        ) from exc

    kwargs: dict[str, Any] = {
        "api_key": settings.openai_api_key,
        "timeout": settings.llm_timeout_seconds,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url

    return AsyncOpenAI(**kwargs)


def estimate_tokens(text: str) -> int:
    """Estimates token count using a fast ~4-characters-per-token heuristic."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int = 0) -> float:
    """Computes estimated USD cost from token counts and known model pricing."""
    input_rate, output_rate = _MODEL_PRICING_PER_1M.get(model, (0.15, 0.60))
    cost = (prompt_tokens / 1_000_000.0) * input_rate + (
        completion_tokens / 1_000_000.0
    ) * output_rate
    return round(cost, 8)
