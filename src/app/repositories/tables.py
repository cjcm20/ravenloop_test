"""Esquema de la base de datos en Python. Los cambios se aplican con migraciones de Alembic (migrations/);
tests/test_migrations.py comprueba que este fichero y las migraciones describen el mismo esquema."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Column,
    Computed,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP, TSVECTOR

from app.embedders.base import EMBEDDING_DIM

metadata = MetaData()

# Grupos conocidos. Un grupo que no esté aquí recibe 403 en /query y 400 en la ingesta.
groups = Table(
    "groups",
    metadata,
    Column("name", Text, primary_key=True),
    Column("description", Text, nullable=False),
)

documents = Table(
    "documents",
    metadata,
    Column("id", Text, primary_key=True),
    Column("title", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("content_hash", Text, nullable=False),
    # 'model': entidades extraídas por el modelo; 'fallback': por las regex de respaldo.
    Column("extraction_status", Text, nullable=False),
    Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
    CheckConstraint("extraction_status IN ('model', 'fallback')", name="documents_extraction_status_check"),
)

# Permisos: una fila por grupo con permiso de lectura.
document_groups = Table(
    "document_groups",
    metadata,
    Column("doc_id", Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    Column("group_name", Text, ForeignKey("groups.name"), nullable=False),
    PrimaryKeyConstraint("doc_id", "group_name"),
    Index("document_groups_group_idx", "group_name", "doc_id"),
)

# Fragmentos indexados para la búsqueda híbrida.
chunks = Table(
    "chunks",
    metadata,
    Column("doc_id", Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    Column("position", Integer, nullable=False),
    Column("text", Text, nullable=False),
    Column("tsv", TSVECTOR, Computed("to_tsvector('spanish', text)", persisted=True)),
    Column("embedding", Vector(EMBEDDING_DIM), nullable=False),
    # Embedder que generó el vector: vectores de embedders distintos no son comparables.
    Column("embedder", Text, nullable=False),
    PrimaryKeyConstraint("doc_id", "position"),
    Index("chunks_tsv_idx", "tsv", postgresql_using="gin"),
    Index(
        "chunks_embedding_idx",
        "embedding",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    ),
)

entities = Table(
    "entities",
    metadata,
    Column("doc_id", Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    Column("text", Text, nullable=False),
    Column("type", Text, nullable=False),
    PrimaryKeyConstraint("doc_id", "text", "type"),
    CheckConstraint(
        "type IN ('ACTOR', 'MALWARE', 'IP', 'DOMAIN', 'HASH', 'ORG', 'LOCATION', 'OTHER')",
        name="entities_type_check",
    ),
)

relations = Table(
    "relations",
    metadata,
    Column("doc_id", Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    Column("source", Text, nullable=False),
    Column("predicate", Text, nullable=False),
    Column("target", Text, nullable=False),
    PrimaryKeyConstraint("doc_id", "source", "predicate", "target"),
)
