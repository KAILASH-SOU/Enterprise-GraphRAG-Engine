async def get_embedding(text: str, client, model: str = "text-embedding-3-small") -> list[float]:
    if not text or not text.strip():
        raise ValueError("text must not be empty or whitespace only.")

    response = await client.embeddings.create(
        input=text,
        model=model,
    )

    return response.data[0].embedding