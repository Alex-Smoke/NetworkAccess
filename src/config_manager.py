from app_paths import CONFIG_DIR, DATA_DIR, LOG_DIR
from app_paths import ROOT as APP_ROOT
from copy import deepcopy
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import threading
import sqlite3
from contextlib import closing
from profile_catalog import synchronize

ROOT = APP_ROOT
CONFIG_FILE = CONFIG_DIR / "settings.json"
BACKUP_FILE = CONFIG_DIR / "settings.backup.json"
CONFIG_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)
logging.basicConfig(
    handlers=[
        RotatingFileHandler(
            LOG_DIR / "config_manager.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
    ],
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
DEFAULT_CONFIG = {
    "schema_version": 1,
    "active_profile": "test",
    "settings": {
        "auto_start": False,
        "auto_select": False,
        "monitor_enabled": False,
        "monitor_interval": 60,
        "theme": "dark",
        "test_mode": True,
    },
    "profiles": {
        "test": {
            "name": "Test profile",
            "description": "Basic configuration test",
            "parameters": ["--wf-tcp=8080"],
            "enabled": True,
            "test_results": [],
        }
    },
}
PROFILE_DB = DATA_DIR / "profile_memory.db"
PROFILE_DIR = ROOT / "profiles"


class ConfigManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.data = self.load()

    def _write(self, path, data):
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=4)
        os.replace(temporary, path)

    def load(self):
        with self.lock:
            if not CONFIG_FILE.exists():
                data = deepcopy(DEFAULT_CONFIG)
                self._write(CONFIG_FILE, data)
                return data
            with CONFIG_FILE.open("r", encoding="utf-8") as file:
                data = json.load(file)
            self._validate(data)
            return data

    def _validate(self, data):
        if not isinstance(data, dict):
            raise ValueError("Invalid configuration")
        if data.get("schema_version") != 1:
            raise ValueError("Unsupported schema version")
        profiles = data.get("profiles")
        if not isinstance(profiles, dict):
            raise ValueError("Invalid profiles")
        if data.get("active_profile") not in profiles:
            raise ValueError("Active profile not found")
        if not isinstance(data.get("settings"), dict):
            raise ValueError("Invalid settings")

    def save(self):
        with self.lock:
            self._validate(self.data)
            if CONFIG_FILE.exists():
                previous = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                self._validate(previous)
                self._write(BACKUP_FILE, previous)
            self._write(CONFIG_FILE, self.data)
            logging.info("Configuration saved")

    def get_settings(self):
        with self.lock:
            return deepcopy(self.data["settings"])

    def get_profiles(self):
        with self.lock:
            synchronize()
            profiles = {
                "auto": {
                    "name": "Автоматический выбор",
                    "description": "Выбор конфигурации по сохранённым результатам",
                    "parameters": [],
                    "enabled": True,
                    "test_results": [],
                }
            }
            with closing(sqlite3.connect(PROFILE_DB)) as db:
                rows = db.execute(
                    "SELECT name, enabled, revision FROM profiles ORDER BY name"
                ).fetchall()
            for name, enabled, revision in rows:
                path = PROFILE_DIR / (name + ".bat")
                if not path.is_file():
                    continue
                profiles[name] = {
                    "name": name,
                    "description": f"Конфигурация: {name}\nРевизия: {revision}",
                    "parameters": [],
                    "enabled": bool(enabled),
                    "test_results": [],
                }
            return profiles

    def get_active_profile(self):
        with self.lock:
            profiles = self.get_profiles()
            with closing(sqlite3.connect(PROFILE_DB)) as db:
                row = db.execute(
                    "SELECT value FROM settings WHERE key=?", ("selection_mode",)
                ).fetchone()
            profile_id = row[0] if row else "auto"
            if profile_id not in profiles or not profiles[profile_id]["enabled"]:
                profile_id = "auto"
            return {"id": profile_id, **profiles[profile_id]}

    def select_profile(self, profile_id):
        with self.lock:
            profiles = self.get_profiles()
            if profile_id not in profiles or not profiles[profile_id]["enabled"]:
                return False
            with closing(sqlite3.connect(PROFILE_DB)) as db:
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                        ("selection_mode", profile_id),
                    )
            logging.info("Profile selection mode: %s", profile_id)
            return True

    def update_setting(self, key, value):
        with self.lock:
            settings = self.data["settings"]
            if key not in settings:
                raise KeyError(key)
            if type(value) is not type(settings[key]):
                raise ValueError("Invalid setting type")
            if key == "monitor_interval" and value < 10:
                raise ValueError("Interval is too short")
            if key == "theme" and value not in ("dark", "light"):
                raise ValueError("Invalid theme")
            settings[key] = value
            self.save()

    def add_test_result(self, profile_id, success):
        with self.lock:
            if profile_id not in self.data["profiles"]:
                return False
            self.data["profiles"][profile_id]["test_results"].append(
                {"timestamp": datetime.now().isoformat(), "success": bool(success)}
            )
            self.save()
            return True

    def restore_backup(self):
        with self.lock:
            if not BACKUP_FILE.exists():
                return False
            with BACKUP_FILE.open("r", encoding="utf-8") as file:
                data = json.load(file)
            self._validate(data)
            self._write(CONFIG_FILE, data)
            self.data = data
            logging.info("Backup restored")
            return True

    def get_working_profiles(self):
        from profile_selector import ProfileSelector

        with self.lock:
            profiles = self.get_profiles()
            working = {"auto": profiles["auto"]}
            for candidate in ProfileSelector().get_candidates():
                name = candidate["name"]
                if name in profiles and profiles[name]["enabled"]:
                    working[name] = profiles[name]
            return working
