from collections import Counter, defaultdict
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)


def detect_communities(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    max_iterations: int = 10,
) -> list[dict[str, Any]]:
    """Groups tenant entities into communities using deterministic label propagation."""
    if not nodes:
        return []

    node_map = {n["canonical_name"]: n for n in nodes}
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        src = edge.get("source", "")
        tgt = edge.get("target", "")
        if src in node_map and tgt in node_map and src != tgt:
            adjacency[src].append(tgt)
            adjacency[tgt].append(src)

    labels = {name: name for name in sorted(node_map)}
    sorted_nodes = sorted(node_map)

    for _ in range(max_iterations):
        changed = False
        for node in sorted_nodes:
            neighbors = adjacency.get(node, [])
            if not neighbors:
                continue
            counts = Counter(labels[n] for n in neighbors)
            best_label = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            if labels[node] != best_label:
                labels[node] = best_label
                changed = True
        if not changed:
            break

    groups: dict[str, list[str]] = defaultdict(list)
    for node, label in labels.items():
        groups[label].append(node)

    communities: list[dict[str, Any]] = []
    for idx, (_, members) in enumerate(
        sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])), start=1
    ):
        member_names = [node_map[m]["name"] for m in sorted(members)]
        member_set = set(members)
        rel_snippets = [
            f"{node_map[e['source']]['name']} -[{e['relation_type']}]-> "
            f"{node_map[e['target']]['name']}"
            for e in edges
            if e.get("source") in member_set and e.get("target") in member_set
        ][:10]
        communities.append(
            {
                "community_key": f"comm_{idx}",
                "title": f"Cluster {idx}: {', '.join(member_names[:3])}",
                "members": sorted(members),
                "member_names": member_names,
                "relationships": rel_snippets,
                "entity_count": len(members),
            }
        )
    return communities


async def summarize_communities(
    communities: list[dict[str, Any]],
    openai_client: Any | None = None,
    model: str = "gpt-4o-mini",
) -> list[dict[str, Any]]:
    """Produces concise summaries for each detected community to optimize global query tokens."""
    summarized: list[dict[str, Any]] = []
    for comm in communities[:20]:
        fallback_summary = (
            f"Entities ({comm['entity_count']}): {', '.join(comm['member_names'][:12])}. "
            + (
                "Key relations: " + "; ".join(comm["relationships"][:6])
                if comm["relationships"]
                else "No inter-entity links recorded yet."
            )
        )
        summary_text = fallback_summary
        if openai_client is not None and comm["entity_count"] >= 2:
            try:
                prompt = (
                    "Summarize this enterprise knowledge graph cluster in 2 concise sentences.\n"
                    f"Entities: {', '.join(comm['member_names'][:20])}\n"
                    f"Relationships: {'; '.join(comm['relationships'][:12])}"
                )
                resp = await openai_client.chat.completions.create(
                    model=model,
                    temperature=0.0,
                    max_tokens=140,
                    messages=[
                        {
                            "role": "system",
                            "content": "You summarize enterprise knowledge clusters.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                )
                generated = (resp.choices[0].message.content or "").strip()
                if generated:
                    summary_text = generated
            except Exception as exc:
                logger.warning(
                    "Community summarization fell back to deterministic summary",
                    extra={"extra_data": {"error": str(exc)}},
                )

        summarized.append(
            {
                "community_key": comm["community_key"],
                "title": comm["title"],
                "summary": summary_text,
                "entity_count": comm["entity_count"],
                "members": comm["members"],
            }
        )
    return summarized
