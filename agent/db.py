"""SQLite database initialization and connection helper for Case & Client Management."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "cases.db"
CASES_FILES_DIR = Path(__file__).resolve().parent.parent / "cases"


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with foreign keys enabled and automatic close."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CASES_FILES_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(DATA_DIR, 0o700)
        os.chmod(CASES_FILES_DIR, 0o700)
    except OSError:
        pass

    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Create tables for users, sessions, isolated cases, case documents, and case history."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                template_id TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'formal_hindi',
                font_mode TEXT NOT NULL DEFAULT 'krutidev10',
                leave_physical_dates_blank INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'draft',
                client_name_index TEXT NOT NULL DEFAULT '',
                loan_no_index TEXT NOT NULL DEFAULT '',
                court_index TEXT NOT NULL DEFAULT '',
                case_form_json TEXT NOT NULL,
                last_generated_draft TEXT NOT NULL DEFAULT '',
                last_analysis_json TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                FOREIGN KEY (owner_user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_cases_owner ON cases(owner_user_id, updated_at DESC);

            CREATE TABLE IF NOT EXISTS case_documents (
                doc_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                owner_user_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                display_name TEXT NOT NULL,
                mime_type TEXT NOT NULL DEFAULT '',
                font_mode TEXT NOT NULL DEFAULT 'unicode',
                file_rel_path TEXT NOT NULL,
                extracted_text TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
                FOREIGN KEY (owner_user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_case_docs ON case_documents(case_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS case_history (
                history_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                owner_user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                summary TEXT NOT NULL,
                snapshot_json TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
                FOREIGN KEY (owner_user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_case_history ON case_history(case_id, created_at DESC);
            """
        )
        conn.commit()
    try:
        if DB_PATH.exists():
            os.chmod(DB_PATH, 0o600)
    except OSError:
        pass
