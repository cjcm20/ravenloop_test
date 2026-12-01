"""SQL de la consulta. El filtro de permisos va dentro de cada consulta: la base nunca devuelve
fragmentos ni documentos que el grupo no puede leer, aunque el código Python tuviera un fallo."""

from dataclasses import dataclass

import asyncpg

# Constante habitual de Reciprocal Rank Fusion: suaviza el peso de las primeras posiciones.
RRF_K = 60

# plainto_tsquery analiza la pregunta igual que los documentos (misma configuración "spanish")
# pero exige TODAS las palabras; cambiar & por | pide que aparezca ALGUNA.
_HYBRID_SEARCH = """
WITH allowed AS (
    SELECT doc_id FROM document_groups WHERE group_name = $1
),
query AS (
    SELECT replace(plainto_tsquery('spanish', $2)::text, '&', '|')::tsquery AS q
),
by_text AS (
    SELECT c.doc_id, c.position,
           row_number() OVER (ORDER BY ts_rank_cd(c.tsv, query.q) DESC, c.doc_id, c.position) AS rank
    FROM chunks c
    JOIN allowed USING (doc_id)
    CROSS JOIN query
    WHERE c.tsv @@ query.q
    ORDER BY rank
    LIMIT $5
),
by_vector AS (
    SELECT c.doc_id, c.position,
           row_number() OVER (ORDER BY c.embedding <=> $3::vector, c.doc_id, c.position) AS rank
    FROM chunks c
    JOIN allowed USING (doc_id)
    WHERE $3::vector IS NOT NULL AND c.embedder = $4
    ORDER BY rank
    LIMIT $5
),
fused AS (
    SELECT doc_id, position, sum(1.0 / ($6 + rank)) AS score
    FROM (SELECT * FROM by_text UNION ALL SELECT * FROM by_vector) ranked
    GROUP BY doc_id, position
)
SELECT f.doc_id, f.position, c.text, f.score
FROM fused f
JOIN chunks c USING (doc_id, position)
ORDER BY f.score DESC, f.doc_id, f.position
LIMIT $5
"""


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    position: int
    text: str
    score: float


async def group_exists(conn: asyncpg.Connection, group: str) -> bool:
    return await conn.fetchval("SELECT EXISTS (SELECT 1 FROM groups WHERE name = $1)", group)


async def hybrid_search(
    conn: asyncpg.Connection,
    group: str,
    question: str,
    vector: list[float] | None,
    embedder: str,
    limit: int,
) -> list[Chunk]:
    """Fragmentos autorizados más relevantes, combinando texto completo y vectores con RRF.

    Si `vector` es None (pregunta sin palabras útiles para el embedder), solo cuenta el texto completo.
    """
    rows = await conn.fetch(_HYBRID_SEARCH, group, question, vector, embedder, limit, RRF_K)
    return [Chunk(row["doc_id"], row["position"], row["text"], float(row["score"])) for row in rows]


async def authorized_texts(conn: asyncpg.Connection, group: str, doc_ids: list[str]) -> dict[str, str]:
    """Texto completo de los documentos pedidos que el grupo puede leer (vuelve a filtrar por permisos)."""
    rows = await conn.fetch(
        """
        SELECT d.id, d.text
        FROM documents d
        JOIN document_groups g ON g.doc_id = d.id AND g.group_name = $1
        WHERE d.id = ANY($2::text[])
        """,
        group,
        doc_ids,
    )
    return {row["id"]: row["text"] for row in rows}
