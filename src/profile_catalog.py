from app_paths import DATA_DIR
from app_paths import ROOT as APP_ROOT
from contextlib import closing
import sqlite3
import hashlib

ROOT = APP_ROOT
PROFILE_DIR = ROOT / "profiles"
DB_FILE = DATA_DIR / "profile_memory.db"


def synchronize():
    PROFILE_DIR.mkdir(exist_ok=True)
    added = 0
    updated = 0
    unchanged = 0

    with closing(sqlite3.connect(DB_FILE)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")

        for file in sorted(PROFILE_DIR.glob("*.bat")):
            name = file.stem
            digest = hashlib.sha256(file.read_bytes()).hexdigest()

            row = db.execute(
                "SELECT id, config_hash FROM profiles WHERE name=?", (name,)
            ).fetchone()

            if row is None:
                db.execute(
                    "INSERT INTO profiles(name,config_hash) VALUES (?,?)",
                    (name, digest),
                )
                added += 1

            elif row[1] != digest:
                db.execute(
                    "UPDATE profiles SET config_hash=?, revision=revision+1 WHERE id=?",
                    (digest, row[0]),
                )
                updated += 1

            else:
                unchanged += 1

    return {"added": added, "updated": updated, "unchanged": unchanged}


if __name__ == "__main__":
    print("PROFILE SYNCHRONIZATION")
    print(synchronize())
