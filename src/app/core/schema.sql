-- Se aplica al arrancar. Todas las sentencias son idempotentes.

CREATE EXTENSION IF NOT EXISTS vector;

-- Grupos conocidos. Un grupo que no esté aquí recibe 403 en /query.
CREATE TABLE IF NOT EXISTS groups (
    name        text PRIMARY KEY,
    description text NOT NULL
);

INSERT INTO groups (name, description) VALUES
    ('soc', 'Acceso a todos los documentos'),
    ('externo', 'Solo documentos públicos')
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS documents (
    id                text PRIMARY KEY,
    title             text NOT NULL,
    text              text NOT NULL,
    content_hash      text NOT NULL,
    -- 'model': entidades extraídas por el modelo; 'fallback': por las regex de respaldo.
    extraction_status text NOT NULL CHECK (extraction_status IN ('model', 'fallback')),
    created_at        timestamptz NOT NULL DEFAULT now()
);

-- Permisos: una fila por grupo con permiso de lectura.
CREATE TABLE IF NOT EXISTS document_groups (
    doc_id     text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    group_name text NOT NULL REFERENCES groups (name),
    PRIMARY KEY (doc_id, group_name)
);

CREATE INDEX IF NOT EXISTS document_groups_group_idx ON document_groups (group_name, doc_id);

-- Fragmentos indexados para la búsqueda híbrida.
CREATE TABLE IF NOT EXISTS chunks (
    doc_id    text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    position  int  NOT NULL,
    text      text NOT NULL,
    tsv       tsvector GENERATED ALWAYS AS (to_tsvector('spanish', text)) STORED,
    embedding vector(384) NOT NULL,
    -- Embedder que generó el vector: vectores de embedders distintos no son comparables.
    embedder  text NOT NULL,
    PRIMARY KEY (doc_id, position)
);

CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS entities (
    doc_id text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    text   text NOT NULL,
    type   text NOT NULL CHECK (type IN ('ACTOR', 'MALWARE', 'IP', 'DOMAIN', 'HASH', 'ORG', 'LOCATION', 'OTHER')),
    PRIMARY KEY (doc_id, text, type)
);

CREATE TABLE IF NOT EXISTS relations (
    doc_id    text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    source    text NOT NULL,
    predicate text NOT NULL,
    target    text NOT NULL,
    PRIMARY KEY (doc_id, source, predicate, target)
);
