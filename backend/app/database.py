"""SQLite database layer (WAL + FTS5) for ResearchMate."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DATA_DIR, SQLITE_DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: Path = SQLITE_DB_PATH) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vector_idx INTEGER NOT NULL UNIQUE,
            openalex_id TEXT NOT NULL UNIQUE,
            sbert_input_text TEXT NOT NULL,
            title TEXT NOT NULL,
            abstract TEXT NOT NULL,
            doi TEXT NOT NULL DEFAULT '',
            oa_url TEXT NOT NULL DEFAULT '',
            authors TEXT NOT NULL DEFAULT '',
            publication_year INTEGER NOT NULL,
            cited_by_count INTEGER NOT NULL DEFAULT 0,
            work_type TEXT NOT NULL DEFAULT 'article',
            source_name TEXT NOT NULL DEFAULT '',
            publisher_name_verified TEXT NOT NULL DEFAULT '',
            language TEXT NOT NULL DEFAULT 'en',
            primary_subfield TEXT NOT NULL DEFAULT 'Computer Science',
            topic_id INTEGER NOT NULL DEFAULT -1,
            topic_label TEXT NOT NULL DEFAULT '-1_outlier',
            topic_keywords TEXT NOT NULL DEFAULT '',
            umap_x REAL NOT NULL DEFAULT 0.0,
            umap_y REAL NOT NULL DEFAULT 0.0,
            source_origin TEXT NOT NULL DEFAULT 'bootstrap',
            ingested_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_papers_topic ON papers(topic_id);
        CREATE INDEX IF NOT EXISTS idx_papers_year ON papers(publication_year);
        CREATE INDEX IF NOT EXISTS idx_papers_subfield ON papers(primary_subfield);
        CREATE INDEX IF NOT EXISTS idx_papers_citations ON papers(cited_by_count DESC);
        CREATE INDEX IF NOT EXISTS idx_papers_doi ON papers(doi);
        CREATE INDEX IF NOT EXISTS idx_papers_work_type ON papers(work_type);

        CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(
            title,
            abstract,
            authors,
            topic_keywords,
            source_name,
            content='papers',
            content_rowid='id'
        );

        CREATE TRIGGER IF NOT EXISTS papers_ai AFTER INSERT ON papers BEGIN
            INSERT INTO papers_fts(rowid, title, abstract, authors, topic_keywords, source_name)
            VALUES (new.id, new.title, new.abstract, new.authors, new.topic_keywords, new.source_name);
        END;

        CREATE TRIGGER IF NOT EXISTS papers_ad AFTER DELETE ON papers BEGIN
            INSERT INTO papers_fts(papers_fts, rowid, title, abstract, authors, topic_keywords, source_name)
            VALUES ('delete', old.id, old.title, old.abstract, old.authors, old.topic_keywords, old.source_name);
        END;

        CREATE TABLE IF NOT EXISTS topics (
            topic_id INTEGER PRIMARY KEY,
            display_name TEXT NOT NULL,
            raw_label TEXT NOT NULL,
            doc_count INTEGER NOT NULL DEFAULT 0,
            proportion_pct REAL NOT NULL DEFAULT 0.0,
            keywords TEXT NOT NULL DEFAULT '',
            dominant_subfield TEXT NOT NULL DEFAULT '',
            purity_pct REAL NOT NULL DEFAULT 0.0,
            avg_citations REAL NOT NULL DEFAULT 0.0,
            median_citations INTEGER NOT NULL DEFAULT 0,
            rep_title_1 TEXT NOT NULL DEFAULT '',
            rep_title_2 TEXT NOT NULL DEFAULT '',
            centroid_umap_x REAL NOT NULL DEFAULT 0.0,
            centroid_umap_y REAL NOT NULL DEFAULT 0.0,
            early_count INTEGER NOT NULL DEFAULT 0,
            recent_count INTEGER NOT NULL DEFAULT 0,
            growth_rate_pct REAL NOT NULL DEFAULT 0.0,
            trend_status TEXT NOT NULL DEFAULT 'stable',
            neighbors_json TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS topic_trends (
            topic_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            frequency INTEGER NOT NULL DEFAULT 0,
            words TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (topic_id, year)
        );

        CREATE TABLE IF NOT EXISTS sync_runs (
            run_id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            trigger_type TEXT NOT NULL DEFAULT 'manual',
            status TEXT NOT NULL DEFAULT 'running',
            from_date TEXT NOT NULL DEFAULT '',
            fetched_count INTEGER NOT NULL DEFAULT 0,
            accepted_count INTEGER NOT NULL DEFAULT 0,
            quarantined_count INTEGER NOT NULL DEFAULT 0,
            duplicate_skipped INTEGER NOT NULL DEFAULT 0,
            sheets_raw_appended INTEGER NOT NULL DEFAULT 0,
            sheets_clean_appended INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS quarantine_papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            openalex_id TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            doi TEXT NOT NULL DEFAULT '',
            publication_year INTEGER NOT NULL DEFAULT 0,
            failed_reasons TEXT NOT NULL DEFAULT '',
            raw_payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_sessions (
            session_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT 'New Research Session',
            mode TEXT NOT NULL DEFAULT 'qa',
            last_interaction_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            rewritten_query TEXT DEFAULT '',
            citations_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id) ON DELETE CASCADE
        );
        """
    )

    # Safe incremental migration for pre-existing SQLite DBs without client_id
    cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_sessions)").fetchall()}
    if "client_id" not in cols:
        conn.execute("ALTER TABLE chat_sessions ADD COLUMN client_id TEXT NOT NULL DEFAULT ''")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_sessions_client ON chat_sessions(client_id, updated_at DESC)"
    )

    conn.commit()
    conn.close()


@contextmanager
def get_db(db_path: Path = SQLITE_DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
    finally:
        conn.close()


def get_setting(key: str, default: str = "") -> str:
    with get_db() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO app_settings(key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, utc_now_iso()),
        )
        conn.commit()


def serialize_paper_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    return {
        "id": d.get("id"),
        "vector_idx": d.get("vector_idx"),
        "openalex_id": d.get("openalex_id", ""),
        "title": d.get("title", ""),
        "abstract": d.get("abstract", ""),
        "doi": d.get("doi", ""),
        "oa_url": d.get("oa_url", ""),
        "authors": d.get("authors", ""),
        "publication_year": int(d.get("publication_year", 0) or 0),
        "cited_by_count": int(d.get("cited_by_count", 0) or 0),
        "work_type": d.get("work_type", "article"),
        "source_name": d.get("source_name", ""),
        "publisher_name_verified": d.get("publisher_name_verified", ""),
        "language": d.get("language", "en"),
        "primary_subfield": d.get("primary_subfield", ""),
        "topic_id": int(d.get("topic_id", -1)),
        "topic_label": d.get("topic_label", ""),
        "topic_keywords": d.get("topic_keywords", ""),
        "umap_x": float(d.get("umap_x", 0.0) or 0.0),
        "umap_y": float(d.get("umap_y", 0.0) or 0.0),
        "source_origin": d.get("source_origin", "bootstrap"),
    }


def save_chat_turn(
    session_id: str,
    mode: str,
    user_query: str,
    rewritten_query: str,
    assistant_answer: str,
    citations: list[dict[str, Any]],
    interaction_id: str | None = None,
    client_id: str = "",
) -> None:
    now = utc_now_iso()
    title = (user_query[:70] + "...") if len(user_query) > 70 else user_query
    cid = (client_id or "").strip()[:80]
    with get_db() as conn:
        existing = conn.execute(
            "SELECT session_id FROM chat_sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if not existing:
            conn.execute(
                """
                INSERT INTO chat_sessions(session_id, client_id, title, mode, last_interaction_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, cid, title, mode, interaction_id, now, now),
            )
        else:
            conn.execute(
                """
                UPDATE chat_sessions
                SET mode = ?,
                    client_id = COALESCE(NULLIF(client_id, ''), ?),
                    last_interaction_id = COALESCE(?, last_interaction_id),
                    updated_at = ?
                WHERE session_id = ?
                """,
                (mode, cid, interaction_id, now, session_id),
            )

        conn.execute(
            """
            INSERT INTO chat_messages(session_id, role, content, rewritten_query, citations_json, created_at)
            VALUES (?, 'user', ?, ?, '[]', ?)
            """,
            (session_id, user_query, rewritten_query, now),
        )
        conn.execute(
            """
            INSERT INTO chat_messages(session_id, role, content, rewritten_query, citations_json, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?)
            """,
            (session_id, assistant_answer, rewritten_query, json.dumps(citations, ensure_ascii=False), now),
        )
        conn.commit()
