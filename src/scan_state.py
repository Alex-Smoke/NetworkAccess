from app_paths import DATA_DIR
from app_paths import ROOT as APP_ROOT
import sqlite3
from contextlib import closing

ROOT = APP_ROOT
DB = DATA_DIR / "profile_memory.db"


class ScanState:
    def get(self, key, default=None):
        with closing(sqlite3.connect(DB)) as db:
            row = db.execute(
                "SELECT value FROM settings WHERE key=?", (key,)
            ).fetchone()

        return row[0] if row else default

    def set(self, key, value):
        with closing(sqlite3.connect(DB)) as db:
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                    (key, str(value)),
                )

    def is_completed(self):
        return self.get("initial_scan_completed") == "1"

    def mark_completed(self):
        self.set("initial_scan_completed", "1")

    def reset(self):
        self.set("initial_scan_completed", "0")

    def needs_scan(self):
        from profile_catalog import synchronize

        synchronize()

        if not self.is_completed():
            return True

        profile_dir = ROOT / "profiles"

        with closing(sqlite3.connect(DB)) as db:
            profiles = db.execute(
                "SELECT id, name, revision FROM profiles WHERE enabled=1"
            ).fetchall()

            for profile_id, name, revision in profiles:
                if not (profile_dir / (name + ".bat")).is_file():
                    continue

                rows = db.execute(
                    "SELECT DISTINCT resource FROM profile_results "
                    "WHERE profile_id=? AND revision=? "
                    "AND dns_mode='doh' "
                    "AND status != 'PROFILE_ERROR'",
                    (profile_id, revision),
                ).fetchall()

                resources = {row[0] for row in rows}

                if not {"youtube", "discord"}.issubset(resources):
                    return True

        return False
