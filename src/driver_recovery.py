import logging
import subprocess
import time
import csv
import io


def recover_orphan_driver(engine, confirm):
    from driver_inspector import DriverInspector
    from driver_service import query_driver

    with engine.lock:
        if engine.is_running():
            return False

        if query_driver()["returncode"] == 1060:
            return True

        if DriverInspector().inspect()["status"] != "OWN":
            return False

        def engines_exist():
            result = subprocess.run(
                ["tasklist.exe", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                errors="replace",
                check=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            return any(
                row and row[0].lower() in ("winws.exe", "winws2.exe")
                for row in csv.reader(io.StringIO(result.stdout))
            )

        if engines_exist():
            return False

        if not confirm():
            return False

        if engines_exist():
            return False

        if DriverInspector().inspect()["status"] != "OWN":
            return False

        subprocess.run(
            ["sc.exe", "stop", "WinDivert"],
            capture_output=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        for _ in range(20):
            if query_driver()["returncode"] == 1060:
                logging.info("Orphan driver recovered")
                return True

            time.sleep(0.5)

        logging.error("Orphan driver recovery failed")
        return False
