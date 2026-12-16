from typing import Any

from app.models.domain import ExtractedEntity, ExtractedRelationship


class GraphRepository:
    """Neo4j repository enforcing strict tenant_id scoping on every Cypher query."""

    def __init__(self, driver: Any, database: str = "neo4j") -> None:
        self._driver = driver
        self._database = database

    def write_document_graph(
        self,
        *,
        tenant_id: str,
        document_id: str,
        title: str,
        source_type: str,
        preview: str,
        chunks: list[tuple[int, str]],
        chunk_entities: dict[int, list[ExtractedEntity]],
        relationships: list[ExtractedRelationship],
    ) -> int:
        """Creates or updates Document, Chunk, Entity, and RELATED_TO graph structures."""
        nodes_touched = 1
        with self._driver.session(database=self._database) as session:
            session.run(
                """
                MERGE (d:Document {tenant_id: $tenant_id, id: $document_id})
                SET d.title = $title,
                    d.source_type = $source_type,
                    d.text_preview = $preview
                """,
                tenant_id=tenant_id,
                document_id=document_id,
                title=title,
                source_type=source_type,
                preview=preview[:200],
            )
            for idx, chunk_text in chunks:
                chunk_id = f"{document_id}_{idx}"
                session.run(
                    """
                    MATCH (d:Document {tenant_id: $tenant_id, id: $document_id})
                    MERGE (c:Chunk {tenant_id: $tenant_id, id: $chunk_id})
                    SET c.document_id = $document_id,
                        c.index = $index,
                        c.text = $chunk_text
                    MERGE (d)-[:HAS_CHUNK]->(c)
                    """,
                    tenant_id=tenant_id,
                    document_id=document_id,
                    chunk_id=chunk_id,
                    index=idx,
                    chunk_text=chunk_text,
                )
                nodes_touched += 1

                for entity in chunk_entities.get(idx, []):
                    session.run(
                        """
                        MATCH (c:Chunk {tenant_id: $tenant_id, id: $chunk_id})
                        MERGE (e:Entity {tenant_id: $tenant_id, canonical_name: $canonical_name})
                        ON CREATE SET e.name = $name,
                                      e.entity_type = $entity_type,
                                      e.description = $description
                        ON MATCH SET e.description = CASE
                            WHEN coalesce(e.description, '') = '' THEN $description
                            ELSE e.description
                        END
                        MERGE (c)-[:MENTIONS]->(e)
                        """,
                        tenant_id=tenant_id,
                        chunk_id=chunk_id,
                        canonical_name=entity.canonical_name,
                        name=entity.name,
                        entity_type=entity.entity_type,
                        description=entity.description,
                    )

            for rel in relationships:
                session.run(
                    """
                    MATCH (src:Entity {tenant_id: $tenant_id, canonical_name: $src_name})
                    MATCH (tgt:Entity {tenant_id: $tenant_id, canonical_name: $tgt_name})
                    MERGE (src)-[r:RELATED_TO {
                        tenant_id: $tenant_id,
                        relation_type: $relation_type,
                        document_id: $document_id
                    }]->(tgt)
                    ON CREATE SET r.weight = 1, r.description = $description
                    ON MATCH SET r.weight = coalesce(r.weight, 1) + 1
                    """,
                    tenant_id=tenant_id,
                    src_name=rel.source,
                    tgt_name=rel.target,
                    relation_type=rel.relation_type,
                    document_id=document_id,
                    description=rel.description,
                )
        return nodes_touched

    def delete_document_graph(self, *, tenant_id: str, document_id: str) -> None:
        """Removes a document, its chunks, its document-scoped edges, and orphaned entities."""
        with self._driver.session(database=self._database) as session:
            session.run(
                """
                MATCH (:Entity {tenant_id: $tenant_id})-[r:RELATED_TO {
                    tenant_id: $tenant_id,
                    document_id: $document_id
                }]->(:Entity {tenant_id: $tenant_id})
                DELETE r
                """,
                tenant_id=tenant_id,
                document_id=document_id,
            )
            session.run(
                """
                MATCH (d:Document {tenant_id: $tenant_id, id: $document_id})
                OPTIONAL MATCH (d)-[:HAS_CHUNK]->(c:Chunk {tenant_id: $tenant_id})
                DETACH DELETE c, d
                """,
                tenant_id=tenant_id,
                document_id=document_id,
            )
            session.run(
                """
                MATCH (e:Entity {tenant_id: $tenant_id})
                WHERE NOT (:Chunk {tenant_id: $tenant_id})-[:MENTIONS]->(e)
                DETACH DELETE e
                """,
                tenant_id=tenant_id,
            )

    def find_relevant_subgraph(
        self,
        *,
        tenant_id: str,
        terms: list[str],
        hops: int = 2,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Finds matching tenant entities, multi-hop relationships, and linked chunk keys."""
        clean_terms = [t.strip().lower() for t in terms if len(t.strip()) >= 2][:10]
        if not clean_terms:
            return {"triples": [], "chunk_keys": [], "entities": []}

        safe_hops = 1 if hops <= 1 else 2
        with self._driver.session(database=self._database) as session:
            rel_rows = session.run(
                f"""
                MATCH (seed:Entity {{tenant_id: $tenant_id}})
                WHERE any(term IN $terms WHERE seed.canonical_name CONTAINS term
                    OR toLower(seed.name) CONTAINS term)
                OPTIONAL MATCH path = (seed)-[r:RELATED_TO*1..{safe_hops}]-(
                    neighbor:Entity {{tenant_id: $tenant_id}}
                )
                WITH seed, relationships(path) AS rels
                UNWIND coalesce(rels, [null]) AS edge
                WITH seed, edge
                WHERE edge IS NOT NULL
                MATCH (a:Entity {{tenant_id: $tenant_id}})
                      -[edge]->(b:Entity {{tenant_id: $tenant_id}})
                RETURN DISTINCT a.name AS source,
                                edge.relation_type AS relation,
                                b.name AS target,
                                coalesce(edge.description, '') AS description
                LIMIT $limit
                """,
                tenant_id=tenant_id,
                terms=clean_terms,
                limit=limit,
            )
            triples = [dict(record) for record in rel_rows]

            chunk_rows = session.run(
                """
                MATCH (seed:Entity {tenant_id: $tenant_id})
                WHERE any(term IN $terms WHERE seed.canonical_name CONTAINS term
                    OR toLower(seed.name) CONTAINS term)
                OPTIONAL MATCH (seed)-[:RELATED_TO*1..2]-(neighbor:Entity {tenant_id: $tenant_id})
                WITH collect(DISTINCT seed) + collect(DISTINCT neighbor) AS entities
                UNWIND entities AS e
                MATCH (c:Chunk {tenant_id: $tenant_id})-[:MENTIONS]->(e)
                RETURN DISTINCT c.document_id AS document_id,
                                c.index AS chunk_index,
                                collect(DISTINCT e.name) AS matched_entities
                LIMIT $limit
                """,
                tenant_id=tenant_id,
                terms=clean_terms,
                limit=limit,
            )
            chunk_keys = [dict(record) for record in chunk_rows]

            entity_rows = session.run(
                """
                MATCH (e:Entity {tenant_id: $tenant_id})
                WHERE any(term IN $terms WHERE e.canonical_name CONTAINS term
                    OR toLower(e.name) CONTAINS term)
                RETURN DISTINCT e.name AS name,
                                e.entity_type AS entity_type,
                                coalesce(e.description, '') AS description
                LIMIT $limit
                """,
                tenant_id=tenant_id,
                terms=clean_terms,
                limit=limit,
            )
            entities = [dict(record) for record in entity_rows]

        return {"triples": triples, "chunk_keys": chunk_keys, "entities": entities}

    def export_tenant_entity_graph(
        self, tenant_id: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Exports tenant entities and relationships for community detection."""
        with self._driver.session(database=self._database) as session:
            nodes = [
                dict(r)
                for r in session.run(
                    """
                    MATCH (e:Entity {tenant_id: $tenant_id})
                    RETURN e.canonical_name AS canonical_name,
                           e.name AS name,
                           coalesce(e.entity_type, 'CONCEPT') AS entity_type,
                           coalesce(e.description, '') AS description
                    """,
                    tenant_id=tenant_id,
                )
            ]
            edges = [
                dict(r)
                for r in session.run(
                    """
                    MATCH (a:Entity {tenant_id: $tenant_id})
                          -[r:RELATED_TO {tenant_id: $tenant_id}]->
                          (b:Entity {tenant_id: $tenant_id})
                    RETURN a.canonical_name AS source,
                           b.canonical_name AS target,
                           r.relation_type AS relation_type
                    """,
                    tenant_id=tenant_id,
                )
            ]
        return nodes, edges

    def save_communities(self, tenant_id: str, communities: list[dict[str, Any]]) -> None:
        """Persists community nodes and IN_COMMUNITY edges in Neo4j for a tenant."""
        with self._driver.session(database=self._database) as session:
            session.run(
                "MATCH (c:Community {tenant_id: $tenant_id}) DETACH DELETE c",
                tenant_id=tenant_id,
            )
            for comm in communities:
                session.run(
                    """
                    CREATE (c:Community {
                        tenant_id: $tenant_id,
                        community_id: $community_key,
                        title: $title,
                        summary: $summary,
                        entity_count: $entity_count
                    })
                    WITH c
                    UNWIND $members AS member_name
                    MATCH (e:Entity {tenant_id: $tenant_id, canonical_name: member_name})
                    SET e.community_id = $community_key
                    MERGE (e)-[:IN_COMMUNITY]->(c)
                    """,
                    tenant_id=tenant_id,
                    community_key=comm["community_key"],
                    title=comm["title"],
                    summary=comm["summary"],
                    entity_count=comm["entity_count"],
                    members=comm["members"],
                )

    def list_entities(
        self, tenant_id: str, search: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        clean_search = search.strip().lower()
        with self._driver.session(database=self._database) as session:
            rows = session.run(
                """
                MATCH (e:Entity {tenant_id: $tenant_id})
                WHERE $search = ''
                   OR e.canonical_name CONTAINS $search
                   OR toLower(e.name) CONTAINS $search
                OPTIONAL MATCH (e)-[r:RELATED_TO {tenant_id: $tenant_id}]-()
                RETURN e.canonical_name AS canonical_name,
                       e.name AS name,
                       coalesce(e.entity_type, 'CONCEPT') AS entity_type,
                       coalesce(e.description, '') AS description,
                       coalesce(e.community_id, '') AS community_id,
                       count(DISTINCT r) AS degree
                ORDER BY degree DESC, name ASC
                LIMIT $limit
                """,
                tenant_id=tenant_id,
                search=clean_search,
                limit=limit,
            )
            return [dict(r) for r in rows]

    def get_subgraph(self, tenant_id: str, entity: str = "", limit: int = 50) -> dict[str, Any]:
        clean_entity = entity.strip().lower()
        with self._driver.session(database=self._database) as session:
            if clean_entity:
                rows = session.run(
                    """
                    MATCH (a:Entity {tenant_id: $tenant_id})
                          -[r:RELATED_TO {tenant_id: $tenant_id}]->
                          (b:Entity {tenant_id: $tenant_id})
                    WHERE a.canonical_name CONTAINS $entity OR b.canonical_name CONTAINS $entity
                    RETURN a.name AS source,
                           a.entity_type AS source_type,
                           r.relation_type AS relation,
                           b.name AS target,
                           b.entity_type AS target_type
                    LIMIT $limit
                    """,
                    tenant_id=tenant_id,
                    entity=clean_entity,
                    limit=limit,
                )
            else:
                rows = session.run(
                    """
                    MATCH (a:Entity {tenant_id: $tenant_id})
                          -[r:RELATED_TO {tenant_id: $tenant_id}]->
                          (b:Entity {tenant_id: $tenant_id})
                    RETURN a.name AS source,
                           a.entity_type AS source_type,
                           r.relation_type AS relation,
                           b.name AS target,
                           b.entity_type AS target_type
                    LIMIT $limit
                    """,
                    tenant_id=tenant_id,
                    limit=limit,
                )
            edges = [dict(r) for r in rows]

        nodes_map: dict[str, str] = {}
        for edge in edges:
            nodes_map[edge["source"]] = edge.get("source_type") or "CONCEPT"
            nodes_map[edge["target"]] = edge.get("target_type") or "CONCEPT"
        nodes = [{"name": name, "entity_type": etype} for name, etype in nodes_map.items()]
        return {"nodes": nodes, "edges": edges}
