from typing import Any


async def get_embedding(
    text: str, client: Any, model: str = "text-embedding-3-small"
) -> list[float]:
    """Generates a single embedding vector using the configured OpenAI-compatible client."""
    if not text or not text.strip():
        raise ValueError("text must not be empty or whitespace only.")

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
