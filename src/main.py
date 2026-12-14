from app_paths import DATA_DIR
import sqlite3
from contextlib import closing


def check_profile_database():
    path = DATA_DIR / "profile_memory.db"

    if not path.is_file():
        return False

    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


from engine_manager import EngineManager
from config_manager import ConfigManager
from database import Database
from network_monitor import NetworkMonitor
from network_analyzer import NetworkAnalyzer


def main():
    print("=" * 50)
    print("NetworkAccess v0.5")
    print("SYSTEM CHECK")
    print("=" * 50)

    engine = EngineManager()
    config = ConfigManager()
    database = Database()
    monitor = NetworkMonitor()
    analyzer = NetworkAnalyzer()

    database.initialize()

    checks = {
        "Engine files": all(engine.check_files().values()),
        "Engine version": bool(engine.get_version()),
        "Configuration": engine.validate_config(),
        "Settings": bool(config.get_settings()),
        "Active profile": bool(config.get_active_profile()),
        "Database": database.integrity_check() == "ok",
        "Monitor stopped": not monitor.is_running(),
        "Analyzer DNS failure": analyzer.analyze({"dns_ok": False}) == "UNAVAILABLE",
        "Analyzer HTTP failure": analyzer.analyze(
            {"dns_ok": True, "tcp_ok": True, "tls_ok": True, "http_status": 403}
        )
        == "UNAVAILABLE",
        "Analyzer TLS failure": analyzer.analyze(
            {"dns_ok": True, "tcp_ok": True, "tls_ok": False, "http_status": 200}
        )
        == "UNAVAILABLE",
        "Analyzer available": analyzer.analyze(
            {"dns_ok": True, "tcp_ok": True, "tls_ok": True, "http_status": 200}
        )
        == "AVAILABLE",
        "Profile database": check_profile_database(),
    }

    print()

    for name, result in checks.items():
        status = "OK" if result else "FAIL"
        print(f"[{status}] {name}")

    print("\nENGINE STATUS:")
    print(engine.get_status())

    print("\nDRIVER STATUS:")
    print(engine.driver_status())

    passed = sum(checks.values())

    print(f"\nTESTS PASSED: {passed}/{len(checks)}")

    if all(checks.values()):
        print("SYSTEM READY")
    else:
        print("SYSTEM CHECK FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
