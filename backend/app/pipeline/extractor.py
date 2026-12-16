import json
import re
from typing import Any

from app.core.logging import get_logger
from app.models.domain import ExtractedEntity, ExtractedRelationship

logger = get_logger(__name__)

_EXTRACTION_SYSTEM_PROMPT = """You extract a clean knowledge graph from enterprise text.
Return strictly valid JSON with keys:
- "entities": list of {"name": string, "type": string, "description": string}
- "relationships": list of {"source": string, "target": string, "relation": string,
  "description": string}
Keep entity names concise and canonical. Use uppercase snake_case for relation
(e.g. OWNED_BY, USES, DEPENDS_ON, PART_OF, GOVERNS).
Extract at most 12 entities and 15 relationships per chunk."""


def normalize_entity_name(name: str) -> str:
    """Normalizes entity names into canonical lowercase keys for deduplication."""
    cleaned = re.sub(r"\s+", " ", name.strip()).lower()
    return cleaned


def normalize_relation_type(relation: str) -> str:
    """Normalizes relationship labels into uppercase snake_case."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", relation.strip()).strip("_").upper()
    return cleaned or "RELATED_TO"


def _parse_extraction_json(
    raw_content: str,
) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
    try:
        data = json.loads(raw_content)
    except json.JSONDecodeError:
        return [], []

    entities_by_key: dict[str, ExtractedEntity] = {}
    for item in data.get("entities", []) or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        canonical = normalize_entity_name(name)
        if len(canonical) < 2:
            continue
        entity_type = str(item.get("type", "CONCEPT")).strip().upper() or "CONCEPT"
        description = str(item.get("description", "")).strip()[:300]
        if canonical not in entities_by_key:
            entities_by_key[canonical] = ExtractedEntity(
                name=name,
                canonical_name=canonical,
                entity_type=entity_type,
                description=description,
            )

    relationships: list[ExtractedRelationship] = []
    seen_rels: set[tuple[str, str, str]] = set()
    for item in data.get("relationships", []) or []:
        if not isinstance(item, dict):
            continue
        src_raw = str(item.get("source", "")).strip()
        tgt_raw = str(item.get("target", "")).strip()
        src = normalize_entity_name(src_raw)
        tgt = normalize_entity_name(tgt_raw)
        if len(src) < 2 or len(tgt) < 2 or src == tgt:
            continue
        # Ensure endpoint entities exist even if LLM omitted one from the entity list
        if src not in entities_by_key:
            entities_by_key[src] = ExtractedEntity(
                name=src_raw, canonical_name=src, entity_type="CONCEPT"
            )
        if tgt not in entities_by_key:
            entities_by_key[tgt] = ExtractedEntity(
                name=tgt_raw, canonical_name=tgt, entity_type="CONCEPT"
            )
        rel_type = normalize_relation_type(str(item.get("relation", "RELATED_TO")))
        key = (src, tgt, rel_type)
        if key in seen_rels:
            continue
        seen_rels.add(key)
        relationships.append(
            ExtractedRelationship(
                source=src,
                target=tgt,
                relation_type=rel_type,
                description=str(item.get("description", "")).strip()[:300],
            )
        )

    return list(entities_by_key.values()), relationships


async def extract_entities_and_relationships(
    chunk_text: str,
    openai_client: Any,
    model: str = "gpt-4o-mini",
) -> tuple[list[ExtractedEntity], list[ExtractedRelationship]]:
    """Extracts and normalizes entities and relationships from a single text chunk."""
    if not chunk_text or not chunk_text.strip():
        return [], []

    try:
        response = await openai_client.chat.completions.create(
            model=model,
            temperature=0.0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": chunk_text[:6000]},
            ],
        )
        content = response.choices[0].message.content or "{}"
    except Exception as exc:
        logger.warning(
            "Entity extraction LLM call failed for chunk",
            extra={"extra_data": {"error": str(exc)}},
        )
        return [], []

    return _parse_extraction_json(content)
