from app_paths import DATA_DIR
from app_paths import ROOT as APP_ROOT
import sqlite3

ROOT = APP_ROOT
DB_FILE = DATA_DIR / "networkaccess.db"

DATA_DIR.mkdir(exist_ok=True)


class Database:
    def connect(self):
        connection = sqlite3.connect(DB_FILE, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def initialize(self):
        connection = self.connect()

        try:
            connection.execute("PRAGMA journal_mode = WAL")

            connection.executescript("""
                CREATE TABLE IF NOT EXISTS diagnostics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    domain TEXT NOT NULL,
                    dns_ok INTEGER,
                    tcp_ok INTEGER,
                    tls_ok INTEGER,
                    http_status INTEGER,
                    latency_ms REAL,
                    error TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS connection_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT,
                    started_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    stopped_at TEXT,
                    status TEXT NOT NULL,
                    error TEXT
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    component TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_diagnostics_domain
                ON diagnostics(domain, created_at);

                CREATE INDEX IF NOT EXISTS idx_events_created
                ON events(created_at);
            """)

            connection.commit()

        finally:
            connection.close()

    def add_event(self, level, component, message):
        connection = self.connect()

        try:
            connection.execute(
                """
                INSERT INTO events (level, component, message)
                VALUES (?, ?, ?)
                """,
                (level, component, message),
            )
            connection.commit()

        finally:
            connection.close()

    def get_tables(self):
        connection = self.connect()

        try:
            rows = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()

            return [row["name"] for row in rows]

        finally:
            connection.close()

    def integrity_check(self):
        connection = self.connect()

        try:
            return connection.execute("PRAGMA integrity_check").fetchone()[0]

        finally:
            connection.close()


if __name__ == "__main__":
    db = Database()
    db.initialize()

    db.add_event("INFO", "database", "Database initialization successful")

    print("DATABASE:", DB_FILE)

    print("\nTABLES:")
    for table in db.get_tables():
        print(table)

    print("\nINTEGRITY:", db.integrity_check())
    print("DATABASE TEST: OK")
