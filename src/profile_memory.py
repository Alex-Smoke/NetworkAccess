from app_paths import DATA_DIR
from app_paths import ROOT as APP_ROOT
from contextlib import closing
import sqlite3

ROOT = APP_ROOT
DB_FILE = DATA_DIR / "profile_memory.db"

RESOURCES = ("youtube", "discord")


class ProfileMemory:
    def save_result(self, name, resource, status, latency_ms=None, dns_mode="normal"):

        if resource not in RESOURCES:
            raise ValueError("Unsupported resource")

        with closing(sqlite3.connect(DB_FILE)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")

            row = db.execute(
                "SELECT id, revision FROM profiles WHERE name=?", (name,)
            ).fetchone()

            if row is None:
                raise ValueError("Unknown profile")

            db.execute(
                """
                INSERT INTO profile_results
                (profile_id, resource, status,
                 latency_ms, revision, dns_mode)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (row[0], resource, status, latency_ms, row[1], dns_mode),
            )

    def get_working(self, resource):
        if resource not in RESOURCES:
            raise ValueError("Unsupported resource")

        with closing(sqlite3.connect(DB_FILE)) as db, db:
            rows = db.execute(
                """
                SELECT p.name, r.latency_ms, r.dns_mode
                FROM profiles p
                JOIN profile_results r ON r.profile_id=p.id
                WHERE p.enabled=1
                AND r.resource=?
                AND r.revision=p.revision
                AND r.status='OK'
                AND r.id=(
                    SELECT MAX(r2.id)
                    FROM profile_results r2
                    WHERE r2.profile_id=p.id
                    AND r2.resource=r.resource
                    AND r2.revision=p.revision
                    AND r2.dns_mode=r.dns_mode
                )
                ORDER BY r.latency_ms IS NULL, r.latency_ms
            """,
                (resource,),
            ).fetchall()

            return rows


if __name__ == "__main__":
    memory = ProfileMemory()
    print("YOUTUBE:", memory.get_working("youtube"))
    print("DISCORD:", memory.get_working("discord"))
    print("PROFILE MEMORY READY")
