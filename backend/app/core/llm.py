from app.core.config import Settings


def get_openai_client(settings: Settings) -> "AsyncOpenAI":
    try:
        from openai import AsyncOpenAI
    except ImportError:
        raise ImportError(
            "The 'openai' package is not installed. "
            "Install it with: uv add openai"
        )

    return AsyncOpenAI(api_key=settings.openai_api_key)