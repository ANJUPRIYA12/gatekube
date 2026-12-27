-- Content-addressed storage: each distinct section text is stored (and embedded) once.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS sections (
    hash       text PRIMARY KEY,
    text       text NOT NULL,
    embedding  vector({dim}),
    tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS section_refs (
    version      text NOT NULL,
    page_path    text NOT NULL,
    anchor       text NOT NULL,
    part         int  NOT NULL,
    page_title   text NOT NULL,
    heading_path text[] NOT NULL,
    url          text NOT NULL,
    hash         text NOT NULL REFERENCES sections(hash),
    PRIMARY KEY (version, page_path, anchor, part)
);

CREATE INDEX IF NOT EXISTS section_refs_version_hash ON section_refs (version, hash);
CREATE INDEX IF NOT EXISTS sections_tsv ON sections USING gin (tsv);
CREATE INDEX IF NOT EXISTS sections_embedding ON sections
    USING hnsw (embedding vector_cosine_ops);

-- Kafka update consumer bookkeeping (phase 4): processed message ids for idempotency.
CREATE TABLE IF NOT EXISTS processed_updates (
    message_id   text PRIMARY KEY,
    version      text NOT NULL,
    page_path    text NOT NULL,
    content_hash text NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE processed_updates ADD COLUMN IF NOT EXISTS outcome text NOT NULL DEFAULT 'applied';

-- Last applied update per page: a retried message from an older poll must not undo a newer one.
CREATE TABLE IF NOT EXISTS page_state (
    version    text NOT NULL,
    page_path  text NOT NULL,
    to_commit  text NOT NULL,
    polled_at  timestamptz NOT NULL,
    PRIMARY KEY (version, page_path)
);

-- Poller: last branch head turned into messages, per version.
CREATE TABLE IF NOT EXISTS poller_state (
    version     text PRIMARY KEY,
    head_commit text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
