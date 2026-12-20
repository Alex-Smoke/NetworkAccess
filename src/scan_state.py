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
        with closing(sqlite3.connect(DB)) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                (key, str(value)),
            )

    def is_completed(self):
        return self.get("initial_scan_completed") == "1"

    def minimum_result_id(self):
        # Older installations have no watermark. Their latest valid results
        # remain usable until the next complete analysis.
        return int(self.get("scan_min_result_id", "0"))

    def mark_completed(self):
        self.set("initial_scan_completed", "1")

    def reset(self):
        with closing(sqlite3.connect(DB)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            watermark = db.execute(
                "SELECT COALESCE(MAX(id), 0) FROM profile_results"
            ).fetchone()[0]
            db.executemany(
                "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                [
                    ("initial_scan_completed", "0"),
                    ("scan_min_result_id", str(watermark)),
                ],
            )

    def all_profiles_tested(self, allow_profile_errors=False):
        profile_dir = ROOT / "profiles"
        minimum_id = self.minimum_result_id()
        checked = 0

        with closing(sqlite3.connect(DB)) as db:
            profiles = db.execute(
                "SELECT id, name, revision FROM profiles WHERE enabled=1"
            ).fetchall()

            for profile_id, name, revision in profiles:
                if not (profile_dir / (name + ".bat")).is_file():
                    continue

                checked += 1
                rows = db.execute(
                    """
                    SELECT r.resource, r.status
                    FROM profile_results r
                    WHERE r.profile_id=? AND r.revision=?
                    AND r.dns_mode='doh' AND r.id>?
                    AND r.id = (
                        SELECT MAX(r2.id)
                        FROM profile_results r2
                        WHERE r2.profile_id=r.profile_id
                        AND r2.revision=r.revision
                        AND r2.resource=r.resource
                        AND r2.dns_mode=r.dns_mode
                    )
                    """,
                    (profile_id, revision, minimum_id),
                ).fetchall()

                resources = {
                    resource
                    for resource, status in rows
                    if allow_profile_errors or status not in ("PROFILE_ERROR", "TEST_ERROR")
                }

                if not {"youtube", "discord"}.issubset(resources):
                    return False

        return checked > 0

    def needs_scan(self):
        from profile_catalog import synchronize

        synchronize()

        if not self.is_completed():
            return True

        return not self.all_profiles_tested()
