"""SQL de la consulta. El filtro de permisos va dentro de cada consulta: la base nunca devuelve
fragmentos ni documentos que el grupo no puede leer, aunque el código Python tuviera un fallo."""

from dataclasses import dataclass

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, exists, select, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.embedders.base import EMBEDDING_DIM
from app.repositories.tables import document_groups, documents, groups

# Constante habitual de Reciprocal Rank Fusion: suaviza el peso de las primeras posiciones.
RRF_K = 60

# plainto_tsquery analiza la pregunta igual que los documentos (misma configuración "spanish")
# pero exige TODAS las palabras; cambiar & por | pide que aparezca ALGUNA.
_HYBRID_SEARCH = text("""
WITH allowed AS (
    SELECT doc_id FROM document_groups WHERE group_name = :group
),
query AS (
    SELECT replace(plainto_tsquery('spanish', :question)::text, '&', '|')::tsquery AS q
),
by_text AS (
    SELECT c.doc_id, c.position,
           row_number() OVER (ORDER BY ts_rank_cd(c.tsv, query.q) DESC, c.doc_id, c.position) AS rank
    FROM chunks c
    JOIN allowed USING (doc_id)
    CROSS JOIN query
    WHERE c.tsv @@ query.q
    ORDER BY rank
    LIMIT :limit
),
by_vector AS (
    SELECT c.doc_id, c.position,
           row_number() OVER (ORDER BY c.embedding <=> :vector, c.doc_id, c.position) AS rank
    FROM chunks c
    JOIN allowed USING (doc_id)
    WHERE CAST(:vector AS vector) IS NOT NULL AND c.embedder = :embedder
    ORDER BY rank
    LIMIT :limit
),
fused AS (
    SELECT doc_id, position, sum(1.0 / (:rrf_k + rank)) AS score
    FROM (SELECT * FROM by_text UNION ALL SELECT * FROM by_vector) ranked
    GROUP BY doc_id, position
)
SELECT f.doc_id, f.position, c.text, f.score
FROM fused f
JOIN chunks c USING (doc_id, position)
ORDER BY f.score DESC, f.doc_id, f.position
LIMIT :limit
""").bindparams(bindparam("vector", type_=Vector(EMBEDDING_DIM)))


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    position: int
    text: str
    score: float


async def group_exists(conn: AsyncConnection, group: str) -> bool:
    return await conn.scalar(select(exists().where(groups.c.name == group)))


async def hybrid_search(
    conn: AsyncConnection,
    group: str,
    question: str,
    vector: list[float] | None,
    embedder: str,
    limit: int,
) -> list[Chunk]:
    """Fragmentos autorizados más relevantes, combinando texto completo y vectores con RRF.

    Si `vector` es None (pregunta sin palabras útiles para el embedder), solo cuenta el texto completo.
    """
    rows = await conn.execute(
        _HYBRID_SEARCH,
        {"group": group, "question": question, "vector": vector, "embedder": embedder, "limit": limit, "rrf_k": RRF_K},
    )
    return [Chunk(row.doc_id, row.position, row.text, float(row.score)) for row in rows]


async def authorized_texts(conn: AsyncConnection, group: str, doc_ids: list[str]) -> dict[str, str]:
    """Texto completo de los documentos pedidos que el grupo puede leer (vuelve a filtrar por permisos)."""
    statement = (
        select(documents.c.id, documents.c.text)
        .join(
            document_groups,
            (document_groups.c.doc_id == documents.c.id) & (document_groups.c.group_name == group),
        )
        .where(documents.c.id.in_(doc_ids))
    )
    return {row.id: row.text for row in await conn.execute(statement)}
