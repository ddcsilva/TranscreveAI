"""Schema SQLite versionado e idempotente."""

from __future__ import annotations

SCHEMA_VERSION = 6

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    duration_sec REAL,
    sample_rate INTEGER,
    channels INTEGER,
    codec TEXT,
    size_bytes INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transcription_jobs (
    id TEXT PRIMARY KEY,
    media_file_id INTEGER NOT NULL REFERENCES media_files(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    model TEXT NOT NULL,
    device TEXT NOT NULL,
    compute_type TEXT NOT NULL,
    language TEXT,
    diarize INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON transcription_jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON transcription_jobs(created_at);

-- Metadados do resultado sem duplicar o texto dos segmentos e palavras.
CREATE TABLE IF NOT EXISTS result_metadata (
    job_id TEXT PRIMARY KEY REFERENCES transcription_jobs(id) ON DELETE CASCADE,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES transcription_jobs(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    text TEXT NOT NULL,
    speaker TEXT,
    avg_logprob REAL,
    no_speech_prob REAL
);
CREATE INDEX IF NOT EXISTS idx_segments_job ON segments(job_id);

CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    segment_id INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    text TEXT NOT NULL,
    probability REAL,
    speaker TEXT
);
CREATE INDEX IF NOT EXISTS idx_words_segment ON words(segment_id);

CREATE TABLE IF NOT EXISTS speakers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES transcription_jobs(id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    display_name TEXT,
    UNIQUE(job_id, speaker_id)
);

CREATE TABLE IF NOT EXISTS exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES transcription_jobs(id) ON DELETE CASCADE,
    format TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ─── Realtime (schema v2) ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS realtime_sessions (
    id TEXT PRIMARY KEY,
    profile TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    language TEXT,
    source TEXT,                         -- mic | loopback | mix
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_rts_started ON realtime_sessions(started_at);

CREATE TABLE IF NOT EXISTS realtime_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES realtime_sessions(id) ON DELETE CASCADE,
    seg_index INTEGER NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    text TEXT NOT NULL,
    is_partial INTEGER NOT NULL DEFAULT 0,
    is_final INTEGER NOT NULL DEFAULT 0,
    speaker TEXT,
    confidence REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_rte_session ON realtime_events(session_id);
CREATE INDEX IF NOT EXISTS idx_rte_session_index ON realtime_events(session_id, seg_index);

CREATE TABLE IF NOT EXISTS provider_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    kind TEXT NOT NULL,                  -- realtime | batch
    session_id TEXT,
    job_id TEXT,
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT,
    status TEXT,
    error TEXT
);

-- ─── Semantic Search / Summaries (schema v3) ────────────────────────────────
CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts
    USING fts5(text, content='segments', content_rowid='id');

CREATE VIRTUAL TABLE IF NOT EXISTS realtime_events_fts
    USING fts5(text, content='realtime_events', content_rowid='id');

-- Triggers FTS5 para segments
CREATE TRIGGER IF NOT EXISTS segments_fts_ai
    AFTER INSERT ON segments BEGIN
        INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
    END;

CREATE TRIGGER IF NOT EXISTS segments_fts_au
    AFTER UPDATE OF text ON segments BEGIN
        INSERT INTO segments_fts(segments_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
    END;

CREATE TRIGGER IF NOT EXISTS segments_fts_ad
    AFTER DELETE ON segments BEGIN
        INSERT INTO segments_fts(segments_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END;

-- Triggers FTS5 para realtime_events
CREATE TRIGGER IF NOT EXISTS realtime_events_fts_ai
    AFTER INSERT ON realtime_events BEGIN
        INSERT INTO realtime_events_fts(rowid, text) VALUES (new.id, new.text);
    END;

CREATE TRIGGER IF NOT EXISTS realtime_events_fts_au
    AFTER UPDATE OF text ON realtime_events BEGIN
        INSERT INTO realtime_events_fts(realtime_events_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO realtime_events_fts(rowid, text) VALUES (new.id, new.text);
    END;

CREATE TRIGGER IF NOT EXISTS realtime_events_fts_ad
    AFTER DELETE ON realtime_events BEGIN
        INSERT INTO realtime_events_fts(realtime_events_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END;

-- Scaffold para summaries/embeddings (faiss-cpu futuro — sem lógica por ora)
CREATE TABLE IF NOT EXISTS session_summaries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT    NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    source_id   TEXT    NOT NULL,
    summary_text TEXT,
    embedding   BLOB,                    -- reservado para faiss-cpu
    model_used  TEXT,
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_type, source_id)
);
CREATE INDEX IF NOT EXISTS idx_summaries_source
    ON session_summaries(source_type, source_id);

-- ─── AI Semantic Layer (schema v4) ─────────────────────────────────────────────
-- Sem FK polímorfica: session_id referencia batch (transcription_jobs.id)
-- ou realtime (realtime_sessions.id). Integridade garantida pelo repositório.

CREATE TABLE IF NOT EXISTS ai_summaries (
    id           TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL,
    source_type  TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    chunk_id     TEXT,                    -- NULL = summary intermediário ou final
    summary_type TEXT NOT NULL
                 CHECK(summary_type IN ('chunk', 'intermediate', 'final')),
    content      TEXT NOT NULL,
    model_used   TEXT NOT NULL,
    embedding    BLOB,                    -- reservado para embeddings vetoriais futuros
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_summaries_session
    ON ai_summaries(session_id, summary_type);

CREATE TABLE IF NOT EXISTS ai_topics (
    id          TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    topic       TEXT NOT NULL,
    relevance   REAL NOT NULL CHECK(relevance BETWEEN 0.0 AND 1.0),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_topics_session
    ON ai_topics(session_id);

CREATE TABLE IF NOT EXISTS ai_highlights (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    source_type   TEXT NOT NULL CHECK(source_type IN ('batch', 'realtime')),
    start_seconds REAL NOT NULL CHECK(start_seconds >= 0),
    end_seconds   REAL NOT NULL CHECK(end_seconds > start_seconds),
    content       TEXT NOT NULL,
    importance    REAL NOT NULL CHECK(importance BETWEEN 0.0 AND 1.0),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_highlights_session
    ON ai_highlights(session_id);
"""

# As falas originais permanecem nas tabelas de reconhecimento (versão zero).
SCHEMA_SQL += """
CREATE TABLE IF NOT EXISTS review_versions (
 source_type TEXT NOT NULL CHECK(source_type IN ('batch','realtime')),
 source_id TEXT NOT NULL,
 revision INTEGER NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 changes TEXT NOT NULL,
 PRIMARY KEY(source_type, source_id, revision)
);
CREATE VIRTUAL TABLE IF NOT EXISTS review_fts USING fts5(
 source_type UNINDEXED, source_id UNINDEXED, idx UNINDEXED, text
);
CREATE TABLE IF NOT EXISTS analysis_state (
 source_type TEXT NOT NULL, source_id TEXT NOT NULL,
 revision INTEGER, request_id TEXT,
 PRIMARY KEY(source_type,source_id)
);
CREATE TABLE IF NOT EXISTS recording_tracks (
 session_id TEXT NOT NULL REFERENCES realtime_sessions(id) ON DELETE CASCADE,
 source TEXT NOT NULL CHECK(source IN ('mic','loopback')),
 root TEXT NOT NULL, folder TEXT NOT NULL, token TEXT NOT NULL,
 identity TEXT NOT NULL, frames INTEGER NOT NULL DEFAULT 0,
 state TEXT NOT NULL DEFAULT 'writing', protected INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(session_id,source)
);
CREATE TABLE IF NOT EXISTS pending_deletions (
 token TEXT NOT NULL, source TEXT NOT NULL, root TEXT NOT NULL,
 folder TEXT NOT NULL, identity TEXT NOT NULL,
 PRIMARY KEY(token,source)
);
"""
