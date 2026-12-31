"""
Knowledge Graph Repository

Responsibility: Database operations for knowledge graph (entities, relationships, queries).

UPDATED 2025-12-31: Migrated from legacy kg_entities/kg_relationships to kg_nodes/kg_edges schema.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

logger = logging.getLogger(__name__)


class KnowledgeGraphRepository:
    """Service for knowledge graph database operations using kg_nodes/kg_edges schema"""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        """
        Initialize KnowledgeGraphRepository.

        Args:
            db_pool: AsyncPG connection pool
        """
        self.db_pool = db_pool

    def _generate_entity_id(self, entity_type: str, canonical_name: str) -> str:
        """
        Generate a canonical entity_id from type and name.

        Args:
            entity_type: Type of entity (law, topic, company, etc.)
            canonical_name: Normalized entity name

        Returns:
            Canonical entity ID like "law_pp_number_32_2023"
        """
        name_normalized = canonical_name.upper().strip().replace(" ", "_").lower()
        return f"{entity_type.lower()}_{name_normalized}"

    async def upsert_entity(
        self,
        entity_type: str,
        name: str,
        canonical_name: str,
        metadata: dict[str, Any],
        conn: asyncpg.Connection,
        source_chunk_id: str | None = None,
    ) -> str:
        """
        Insert or update entity, return entity_id.

        Args:
            entity_type: Type of entity (law, topic, company, etc.)
            name: Entity name as mentioned
            canonical_name: Normalized entity name
            metadata: Additional metadata
            conn: Database connection (must be in transaction)
            source_chunk_id: Optional source chunk ID for provenance

        Returns:
            Entity ID (TEXT)
        """
        entity_id = self._generate_entity_id(entity_type, canonical_name)
        chunk_ids = [source_chunk_id] if source_chunk_id else []

        # ::text::jsonb (both binds of $4) — the app pools register a jsonb
        # codec (encoder=json.dumps); a bare $4 inferred as jsonb from the
        # column double-encodes json.dumps(metadata) into a jsonb string
        # scalar (kg_nodes.properties had 1517 polluted rows, live-probe
        # 2026-07-16). Typing the param as text makes the server parse it.
        await conn.execute(
            """
            INSERT INTO kg_nodes (
                entity_id, entity_type, name, properties,
                confidence, source_chunk_ids, created_at, updated_at
            )
            VALUES ($1, $2, $3, $4::text::jsonb, 1.0, $5, NOW(), NOW())
            ON CONFLICT (entity_id) DO UPDATE SET
                properties = kg_nodes.properties || $4::text::jsonb,
                source_chunk_ids = (
                    SELECT array_agg(DISTINCT elem)
                    FROM unnest(
                        COALESCE(kg_nodes.source_chunk_ids, ARRAY[]::text[]) || $5
                    ) elem
                ),
                updated_at = NOW()
            """,
            entity_id,
            entity_type,
            name,
            json.dumps(metadata),
            chunk_ids,
        )

        return entity_id

    async def upsert_relationship(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        strength: float,
        evidence: str,
        source_ref: dict[str, Any],
        conn: asyncpg.Connection,
        source_chunk_id: str | None = None,
    ):
        """
        Insert or update relationship.

        Args:
            source_id: Source entity ID (TEXT)
            target_id: Target entity ID (TEXT)
            rel_type: Relationship type
            strength: Relationship strength (0-1), maps to confidence
            evidence: Evidence text
            source_ref: Source reference metadata
            conn: Database connection (must be in transaction)
            source_chunk_id: Optional source chunk ID for provenance
        """
        relationship_id = f"{source_id}_{rel_type}_{target_id}"
        chunk_ids = [source_chunk_id] if source_chunk_id else []

        properties = {
            "evidence": [evidence] if evidence else [],
            "source_references": [source_ref] if source_ref else [],
        }

        # $5::text::jsonb — the app pools register a jsonb codec (encoder=
        # json.dumps); a bare $5 inferred as jsonb from the column
        # double-encodes json.dumps(properties) into a jsonb string scalar
        # (kg_edges.properties had 4735 polluted rows, live-probe
        # 2026-07-16). Typing the param as text makes the server parse it.
        await conn.execute(
            """
            INSERT INTO kg_edges (
                relationship_id, source_entity_id, target_entity_id,
                relationship_type, properties, confidence,
                source_chunk_ids, created_at
            )
            VALUES ($1, $2, $3, $4, $5::text::jsonb, $6, $7, NOW())
            ON CONFLICT (relationship_id) DO UPDATE SET
                confidence = (kg_edges.confidence + EXCLUDED.confidence) / 2,
                properties = jsonb_set(
                    kg_edges.properties,
                    '{evidence}',
                    COALESCE(kg_edges.properties->'evidence', '[]'::jsonb) ||
                    COALESCE(EXCLUDED.properties->'evidence', '[]'::jsonb)
                ),
                source_chunk_ids = (
                    SELECT array_agg(DISTINCT elem)
                    FROM unnest(
                        COALESCE(kg_edges.source_chunk_ids, ARRAY[]::text[]) || $7
                    ) elem
                )
            """,
            relationship_id,
            source_id,
            target_id,
            rel_type,
            json.dumps(properties),
            strength,
            chunk_ids,
        )

    async def get_entity_context_for_query(
        self,
        query: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """
        Get relevant entities for a query to enrich AI context.

        Args:
            query: User's query text
            limit: Maximum entities to return

        Returns:
            List of relevant entities with descriptions
        """
        try:
            async with self.db_pool.acquire() as conn:
                # Text-based search
                query_pattern = f"%{query}%"
                rows = await conn.fetch(
                    """
                    SELECT
                        n.entity_id,
                        n.entity_type as type,
                        n.name,
                        n.description,
                        n.properties,
                        COALESCE(array_length(n.source_chunk_ids, 1), 0) as mention_count,
                        array_agg(DISTINCT e.relationship_type)
                            FILTER (WHERE e.relationship_type IS NOT NULL) as relationship_types
                    FROM kg_nodes n
                    LEFT JOIN kg_edges e ON n.entity_id = e.source_entity_id
                                         OR n.entity_id = e.target_entity_id
                    WHERE
                        n.name ILIKE $1
                        OR n.entity_id ILIKE $1
                        OR n.description ILIKE $1
                    GROUP BY n.entity_id, n.entity_type, n.name, n.description,
                             n.properties, n.source_chunk_ids
                    ORDER BY mention_count DESC
                    LIMIT $2
                    """,
                    query_pattern,
                    limit,
                )

                return [
                    {
                        "entity_id": row["entity_id"],
                        "type": row["type"],
                        "name": row["name"],
                        "description": row["description"],
                        "properties": row["properties"],
                        "mentions": row["mention_count"],
                        "relationships": row["relationship_types"] or [],
                    }
                    for row in rows
                ]

        except Exception as e:
            logger.warning('Error getting entity context: %s', type(e).__name__)
            return []

    async def get_entity_by_id(self, entity_id: str) -> dict[str, Any] | None:
        """
        Get a single entity by its ID.

        Args:
            entity_id: Entity ID (TEXT)

        Returns:
            Entity dict or None if not found
        """
        try:
            async with self.db_pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT
                        entity_id, entity_type, name, description,
                        properties, confidence, source_collection,
                        source_chunk_ids, created_at, updated_at
                    FROM kg_nodes
                    WHERE entity_id = $1
                    """,
                    entity_id,
                )

                if not row:
                    return None

                return {
                    "entity_id": row["entity_id"],
                    "type": row["entity_type"],
                    "name": row["name"],
                    "description": row["description"],
                    "properties": row["properties"],
                    "confidence": row["confidence"],
                    "source_collection": row["source_collection"],
                    "source_chunk_ids": row["source_chunk_ids"] or [],
                    "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                    "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
                }

        except Exception as e:
            logger.error("Error getting entity by ID: %s", e)
            return None

    async def get_entity_relationships(
        self,
        entity_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """
        Get relationships for an entity.

        Args:
            entity_id: Entity ID (TEXT)
            limit: Maximum relationships to return

        Returns:
            List of relationships with connected entities
        """
        try:
            async with self.db_pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT
                        e.relationship_id,
                        e.relationship_type,
                        e.confidence,
                        e.properties,
                        e.source_chunk_ids,
                        CASE
                            WHEN e.source_entity_id = $1 THEN 'outgoing'
                            ELSE 'incoming'
                        END as direction,
                        CASE
                            WHEN e.source_entity_id = $1 THEN n.entity_id
                            ELSE n2.entity_id
                        END as connected_entity_id,
                        CASE
                            WHEN e.source_entity_id = $1 THEN n.name
                            ELSE n2.name
                        END as connected_entity_name,
                        CASE
                            WHEN e.source_entity_id = $1 THEN n.entity_type
                            ELSE n2.entity_type
                        END as connected_entity_type
                    FROM kg_edges e
                    LEFT JOIN kg_nodes n ON e.target_entity_id = n.entity_id
                    LEFT JOIN kg_nodes n2 ON e.source_entity_id = n2.entity_id
                    WHERE e.source_entity_id = $1 OR e.target_entity_id = $1
                    ORDER BY e.confidence DESC
                    LIMIT $2
                    """,
                    entity_id,
                    limit,
                )

                return [
                    {
                        "relationship_id": row["relationship_id"],
                        "type": row["relationship_type"],
                        "direction": row["direction"],
                        "confidence": row["confidence"],
                        "properties": row["properties"],
                        "connected_entity": {
                            "id": row["connected_entity_id"],
                            "name": row["connected_entity_name"],
                            "type": row["connected_entity_type"],
                        },
                    }
                    for row in rows
                ]

        except Exception as e:
            logger.error("Error getting entity relationships: %s", e)
            return []
