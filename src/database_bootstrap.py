import sqlite3
from contextlib import closing
from app_paths import DATA_DIR


def initialize_profile_database():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DATA_DIR / "profile_memory.db")) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                enabled INTEGER DEFAULT 1,
                config_hash TEXT,
                revision INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS profile_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL REFERENCES profiles(id),
                resource TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms REAL,
                checked_at TEXT DEFAULT CURRENT_TIMESTAMP,
                revision INTEGER NOT NULL DEFAULT 1,
                dns_mode TEXT
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)


if __name__ == "__main__":
    initialize_profile_database()
    print("PROFILE DATABASE: OK")
