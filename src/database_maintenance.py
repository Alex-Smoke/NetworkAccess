from app_paths import DATA_DIR
import sqlite3

DB = DATA_DIR / "networkaccess.db"


def cleanup_database():
    with sqlite3.connect(DB, timeout=10) as db:
        db.execute("PRAGMA busy_timeout=10000")

        diagnostics = db.execute("""
            DELETE FROM diagnostics
            WHERE created_at < datetime('now', '-30 days')
        """).rowcount

        events = db.execute("""
            DELETE FROM events
            WHERE created_at < datetime('now', '-30 days')
        """).rowcount

    db.close()

    return diagnostics, events


if __name__ == "__main__":
    diagnostics, events = cleanup_database()

    print("OLD DIAGNOSTICS REMOVED:", diagnostics)
    print("OLD EVENTS REMOVED:", events)
    print("DATABASE CLEANUP PASSED")
