from app_paths import DATA_DIR
import logging


def recover_previous_session(engine):
    from driver_inspector import DriverInspector
    from driver_service import query_driver
    import subprocess

    with engine.lock:
        if engine.is_running():
            return False

        driver = query_driver()
        inspection = DriverInspector().inspect()

        if driver["returncode"] != 1060:
            logging.warning("Recovery blocked: existing driver %s", inspection)
            return False

        processes = subprocess.run(
            ["tasklist.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        names = processes.stdout.lower()

        if '"winws.exe"' in names or '"winws2.exe"' in names:
            logging.warning("Recovery blocked: existing engine")
            return False

        if engine.dns.has_backup():
            engine.dns.restore()
            logging.info("Interrupted DNS session restored")

        for name in (
            "cancel_analysis.flag",
            "analysis_progress.json",
            "analysis_progress.tmp",
        ):
            (DATA_DIR / name).unlink(missing_ok=True)

        logging.info("Previous session recovery completed")

        return True
