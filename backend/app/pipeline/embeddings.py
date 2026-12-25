import asyncio
from typing import Any


def _extract_pinecone_vectors(response: Any) -> list[list[float]]:
    """Extracts float vectors from Pinecone Inference embed() responses."""
    items = (
        response.get("data", [])
        if isinstance(response, dict)
        else getattr(response, "data", response)
    )
    vectors: list[list[float]] = []
    for item in items:
        raw_values = item["values"] if isinstance(item, dict) else getattr(item, "values", [])
        vectors.append([float(v) for v in raw_values])
    return vectors


def _pinecone_embed_sync(
    pinecone_client: Any,
    inputs: list[str],
    model: str,
    input_type: str,
    dimension: int | None = None,
) -> list[list[float]]:
    params: dict[str, Any] = {"input_type": input_type, "truncate": "END"}
    if dimension is not None and model == "llama-text-embed-v2":
        params["dimension"] = dimension
    response = pinecone_client.inference.embed(
        model=model,
        inputs=inputs,
        parameters=params,
    )
    return _extract_pinecone_vectors(response)


async def get_embedding(
    text: str,
    client: Any,
    model: str = "text-embedding-3-small",
    *,
    embedding_provider: str = "openai",
    pinecone_client: Any | None = None,
    input_type: str = "query",
    dimension: int | None = None,
) -> list[float]:
    """Generates a single embedding vector via OpenAI-compatible or Pinecone Inference."""
    if not text or not text.strip():
        raise ValueError("text must not be empty or whitespace only.")

    if embedding_provider == "pinecone":
        if pinecone_client is None:
            raise ValueError("pinecone_client is required when embedding_provider='pinecone'.")
        vectors = await asyncio.to_thread(
            _pinecone_embed_sync, pinecone_client, [text], model, input_type, dimension
        )
        return vectors[0]

    response = await client.embeddings.create(
        input=text,
        model=model,
    )

    return response.data[0].embedding


async def get_embeddings_batch(
    texts: list[str],
    client: Any,
    model: str = "text-embedding-3-small",
    cache_repo: Any | None = None,
    batch_size: int = 32,
    *,
    embedding_provider: str = "openai",
    pinecone_client: Any | None = None,
    input_type: str = "passage",
    dimension: int | None = None,
) -> list[list[float]]:
    """Generates embeddings in batches while reusing cached chunk embeddings."""
    if not texts:
        return []

    results: list[list[float] | None] = [None] * len(texts)
    missing_indices: list[int] = []

    for idx, text in enumerate(texts):
        if not text or not text.strip():
            raise ValueError("All chunks must contain non-whitespace text.")
        if cache_repo is not None:
            cached = await cache_repo.get_cached_embedding(model, text)
            if cached is not None:
                results[idx] = cached
                continue
        missing_indices.append(idx)

    for start in range(0, len(missing_indices), batch_size):
        batch_idxs = missing_indices[start : start + batch_size]
        batch_inputs = [texts[i] for i in batch_idxs]
        if embedding_provider == "pinecone":
            if pinecone_client is None:
                raise ValueError("pinecone_client is required when embedding_provider='pinecone'.")
            batch_vectors = await asyncio.to_thread(
                _pinecone_embed_sync, pinecone_client, batch_inputs, model, input_type, dimension
            )
            for offset, vector in enumerate(batch_vectors):
                target_idx = batch_idxs[offset]
                results[target_idx] = vector
                if cache_repo is not None:
                    await cache_repo.set_cached_embedding(model, texts[target_idx], vector)
        else:
            response = await client.embeddings.create(
                input=batch_inputs,
                model=model,
            )
            for offset, item in enumerate(response.data):
                target_idx = batch_idxs[offset]
                vector = list(item.embedding)
                results[target_idx] = vector
                if cache_repo is not None:
                    await cache_repo.set_cached_embedding(model, texts[target_idx], vector)

    return [vec for vec in results if vec is not None]
