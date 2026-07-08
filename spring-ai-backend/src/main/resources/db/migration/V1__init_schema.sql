-- Users, threads, messages, documents (matches FastAPI alembic 001-003)

CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY,
    email           VARCHAR(255) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    display_name    VARCHAR(100),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    supabase_user_id VARCHAR(36)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_users_supabase_user_id
    ON users (supabase_user_id);

CREATE TABLE IF NOT EXISTS threads (
    id         UUID PRIMARY KEY,
    user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title      VARCHAR(200) NOT NULL DEFAULT 'New chat',
    is_shared  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_threads_user_id ON threads (user_id);

CREATE TABLE IF NOT EXISTS messages (
    id         UUID PRIMARY KEY,
    thread_id  UUID NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    user_id    UUID REFERENCES users(id),
    role       VARCHAR(20) NOT NULL,
    content    TEXT NOT NULL,
    contexts   JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_messages_thread_id ON messages (thread_id);

CREATE TABLE IF NOT EXISTS documents (
    id                 UUID PRIMARY KEY,
    user_id            UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename           VARCHAR(500) NOT NULL,
    storage_path       VARCHAR(1000) NOT NULL,
    chroma_collection  VARCHAR(200) NOT NULL,
    chunk_count        INTEGER NOT NULL DEFAULT 0,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    document_metadata  JSONB
);
