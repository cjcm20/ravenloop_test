"""Esquema inicial: grupos, documentos, permisos, fragmentos, entidades y relaciones.

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""

import os

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TIMESTAMP, TSVECTOR

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Tablas en las que la API escribe; en "groups" solo lee.
APP_TABLES = ["documents", "document_groups", "chunks", "entities", "relations"]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    groups = op.create_table(
        "groups",
        sa.Column("name", sa.Text, primary_key=True),
        sa.Column("description", sa.Text, nullable=False),
    )
    op.bulk_insert(
        groups,
        [
            {"name": "soc", "description": "Acceso a todos los documentos"},
            {"name": "externo", "description": "Solo documentos públicos"},
        ],
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column("extraction_status", sa.Text, nullable=False),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("extraction_status IN ('model', 'fallback')", name="documents_extraction_status_check"),
    )

    op.create_table(
        "document_groups",
        sa.Column("doc_id", sa.Text, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("group_name", sa.Text, sa.ForeignKey("groups.name"), nullable=False),
        sa.PrimaryKeyConstraint("doc_id", "group_name"),
    )
    op.create_index("document_groups_group_idx", "document_groups", ["group_name", "doc_id"])

    op.create_table(
        "chunks",
        sa.Column("doc_id", sa.Text, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("tsv", TSVECTOR, sa.Computed("to_tsvector('spanish', text)", persisted=True)),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("embedder", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("doc_id", "position"),
    )
    op.create_index("chunks_tsv_idx", "chunks", ["tsv"], postgresql_using="gin")
    op.create_index(
        "chunks_embedding_idx",
        "chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "entities",
        sa.Column("doc_id", sa.Text, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("doc_id", "text", "type"),
        sa.CheckConstraint(
            "type IN ('ACTOR', 'MALWARE', 'IP', 'DOMAIN', 'HASH', 'ORG', 'LOCATION', 'OTHER')",
            name="entities_type_check",
        ),
    )

    op.create_table(
        "relations",
        sa.Column("doc_id", sa.Text, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("predicate", sa.Text, nullable=False),
        sa.Column("target", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("doc_id", "source", "predicate", "target"),
    )

    _grant_app_role()


def _grant_app_role() -> None:
    """Permisos mínimos para el rol de la API (lo crea docker/postgres/init/02-app-role.sql).

    Solo leer e insertar: la API no actualiza, no borra y no crea tablas. Una migración que añada
    tablas debe dar sus permisos de forma explícita, como aquí.
    """
    app_user = os.environ.get("POSTGRES_APP_USER")
    if not app_user:
        return
    role = '"' + app_user.replace('"', '""') + '"'
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    op.execute(f"GRANT SELECT ON groups TO {role}")
    op.execute(f"GRANT SELECT, INSERT ON {', '.join(APP_TABLES)} TO {role}")


def downgrade() -> None:
    for table in ["relations", "entities", "chunks", "document_groups", "documents", "groups"]:
        op.drop_table(table)
