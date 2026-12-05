-- agrisim platform schema. Safe to run on every start.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS cases (
    case_id          text PRIMARY KEY,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    created_by       text,
    customer_id      text NOT NULL,
    customer_name    text,
    district         text,
    persona          text,
    crop             text,
    acres            double precision,
    requested_amount double precision NOT NULL,
    status           text NOT NULL,
    lane             text,
    amount           double precision,
    application      jsonb NOT NULL
);

-- Products other than the crop loan, and applications still being typed in the chat.
ALTER TABLE cases ADD COLUMN IF NOT EXISTS product text;
ALTER TABLE cases ALTER COLUMN customer_id DROP NOT NULL;
ALTER TABLE cases ALTER COLUMN requested_amount DROP NOT NULL;

CREATE TABLE IF NOT EXISTS consents (
    consent_id  text PRIMARY KEY,
    case_id     text NOT NULL,
    customer_id text NOT NULL,
    purpose     text NOT NULL,
    data_types  jsonb NOT NULL,
    granted_at  text NOT NULL,
    expires_on  text NOT NULL,
    revoked     boolean NOT NULL DEFAULT false
);

-- The audit log. One hash chain per case: `hash` covers this record and `prev_hash`.
CREATE TABLE IF NOT EXISTS audit_log (
    id        bigserial PRIMARY KEY,
    case_id   text NOT NULL,
    seq       integer NOT NULL,
    ts        text NOT NULL,
    actor     text NOT NULL,
    kind      text NOT NULL,
    summary   text NOT NULL,
    detail    jsonb NOT NULL,
    prev_hash text NOT NULL,
    hash      text NOT NULL,
    UNIQUE (case_id, seq)
);

-- Append-only: the database itself refuses to change or remove an audit record.
CREATE OR REPLACE FUNCTION audit_log_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % is not allowed', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_no_change ON audit_log;
CREATE TRIGGER audit_log_no_change
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_is_append_only();

DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log;
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();

-- PDFs live on disk as flat files; this is their index.
CREATE TABLE IF NOT EXISTS documents (
    doc_id     text PRIMARY KEY,
    case_id    text,
    kind       text NOT NULL,
    title      text NOT NULL,
    path       text NOT NULL,
    sha256     text NOT NULL,
    bytes      integer NOT NULL,
    pages      integer,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- The vector store: text chunks of the PDFs with their embeddings.
CREATE TABLE IF NOT EXISTS doc_chunks (
    chunk_id    bigserial PRIMARY KEY,
    doc_id      text NOT NULL REFERENCES documents (doc_id) ON DELETE CASCADE,
    page        integer NOT NULL,
    chunk_index integer NOT NULL,
    heading     text,
    content     text NOT NULL,
    embedding   vector({dim}) NOT NULL
);

CREATE INDEX IF NOT EXISTS doc_chunks_embedding_idx
    ON doc_chunks USING hnsw (embedding vector_cosine_ops);

-- What people said to the on-screen assistant, and what it said and did.
CREATE TABLE IF NOT EXISTS assistant_log (
    id       bigserial PRIMARY KEY,
    ts       timestamptz NOT NULL DEFAULT now(),
    user_id  text NOT NULL,
    role     text NOT NULL,
    path     text,
    speaker  text NOT NULL,
    text     text NOT NULL,
    intent   text,
    action   text,
    case_id  text
);
CREATE INDEX IF NOT EXISTS assistant_log_user ON assistant_log (user_id, ts DESC);

-- Schemes: variants of a product, drafted by one person and approved by another.
CREATE TABLE IF NOT EXISTS schemes (
    scheme_id  text PRIMARY KEY,
    status     text NOT NULL,
    body       jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
