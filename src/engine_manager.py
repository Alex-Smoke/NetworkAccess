from app_paths import DATA_DIR, LOG_DIR
from app_paths import ROOT as APP_ROOT
from contextlib import closing
from pathlib import Path
import subprocess
import logging
from logging.handlers import RotatingFileHandler
import time
import sqlite3

from engine_integrity import EngineIntegrity
from process_controller import ProcessController

ROOT = APP_ROOT
ENGINE_DIR = ROOT / "engine_v72" / "bin"
ENGINE_EXE = ENGINE_DIR / "winws.exe"
DB_FILE = DATA_DIR / "profile_memory.db"

LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    handlers=[
        RotatingFileHandler(
            LOG_DIR / "engine_manager.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
    ],
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


class BaseEngineManager(ProcessController):
    def __init__(self):
        super().__init__()
        self.running_profile = None

    def check_files(self):
        return {
            name: (ENGINE_DIR / name).is_file()
            for name in ("winws.exe", "WinDivert.dll", "WinDivert64.sys", "cygwin1.dll")
        }

    def get_version(self):
        if not EngineIntegrity().is_valid():
            raise RuntimeError("Engine integrity failed")

        result = subprocess.run(
            [str(ENGINE_EXE), "--version"],
            cwd=ENGINE_DIR,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        return result.stdout.strip()

    def get_selected_profile(self):
        with closing(sqlite3.connect(DB_FILE)) as db, db:
            row = db.execute(
                "SELECT value FROM settings WHERE key=?", ("selected_profile",)
            ).fetchone()

        return row[0] if row else None

    def validate_config(self):
        from profile_tester import parse, run

        if not EngineIntegrity().is_valid():
            return False

        name = self.resolve_profile()

        if not name or Path(name).name != name:
            return False

        path = ROOT / "profiles" / (name + ".bat")

        if not path.is_file():
            return False

        try:
            args = parse(path, ROOT / "engine_v72")
            cmd = subprocess.list2cmdline([str(ENGINE_EXE)]) + " " + args + " --dry-run"

            return run(cmd, 15).returncode == 0

        except Exception as error:
            self.last_error = str(error)
            return False

    def driver_status(self):
        from driver_service import query_driver

        return query_driver()

    def is_running(self):
        with self.lock:
            if self.process is None:
                return False

            exit_code = self.process.poll()

            if exit_code is None:
                return True

            self.last_error = f"Process exited with code {exit_code}"
            logging.warning(self.last_error)

            self.process = None
            self.started_at = None

            return False

    def start(self):
        from profile_tester import parse
        import ctypes

        with self.lock:
            if self.is_running():
                return False

            self.last_error = None

            try:
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    raise PermissionError("Administrator rights required")

                if not EngineIntegrity().is_valid():
                    raise RuntimeError("Engine integrity failed")

                if self.driver_status()["returncode"] != 1060:
                    raise RuntimeError("Existing WinDivert service detected")

                name = self.resolve_profile()

                if not name or Path(name).name != name:
                    raise RuntimeError("No valid profile selected")

                path = ROOT / "profiles" / (name + ".bat")
                arguments = parse(path, ROOT / "engine_v72")

                cmd = subprocess.list2cmdline([str(ENGINE_EXE)]) + " " + arguments

                check = subprocess.run(
                    cmd + " --dry-run",
                    executable=str(ENGINE_EXE),
                    cwd=ENGINE_DIR,
                    capture_output=True,
                    timeout=15,
                    shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )

                if check.returncode != 0:
                    raise RuntimeError("Configuration validation failed")

                from log_maintenance import rotate_runtime_log

                runtime_log = LOG_DIR / "engine_runtime.log"
                rotate_runtime_log(runtime_log)

                with runtime_log.open("ab") as log:
                    self.process = subprocess.Popen(
                        cmd,
                        executable=str(ENGINE_EXE),
                        cwd=ENGINE_DIR,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        shell=False,
                        creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP)
                        | subprocess.CREATE_NO_WINDOW,
                    )

                self.started_at = time.monotonic()

                time.sleep(3)

                if not self.is_running():
                    raise RuntimeError("Engine exited during startup")

                driver = self.driver_status()

                if driver["state"] != 4:
                    raise RuntimeError("Driver initialization failed")

                self.running_profile = name
                logging.info("Engine started: %s", name)

                return True

            except Exception as error:
                cleanup_ok = super().stop()

                self.running_profile = None
                self.last_error = str(error)

                if not cleanup_ok:
                    self.last_error += "; Process cleanup failed"

                logging.exception("Engine startup failed")
                return False

    def stop(self):
        with self.lock:
            owned = self.running_profile is not None

            if not super().stop():
                return False

            self.last_error = None

            try:
                if owned and self.driver_status()["returncode"] == 0:
                    processes = subprocess.run(
                        ["tasklist.exe"],
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=10,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )

                    if processes.returncode != 0:
                        raise RuntimeError("Process check failed")

                    names = processes.stdout.lower()

                    if "winws.exe" in names or "winws2.exe" in names:
                        raise RuntimeError("Another engine is running")

                    subprocess.run(
                        ["sc.exe", "stop", "WinDivert"],
                        capture_output=True,
                        timeout=15,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )

                    for _ in range(20):
                        if self.driver_status()["returncode"] == 1060:
                            break
                        time.sleep(0.5)
                    else:
                        raise RuntimeError("Driver cleanup failed")

                self.running_profile = None
                logging.info("Shutdown completed")
                return True

            except Exception as error:
                self.last_error = str(error)
                logging.exception("Shutdown failed")
                return False

    def get_status(self):
        with self.lock:
            running = self.is_running()

            return {
                "running": running,
                "pid": self.process.pid if running else None,
                "uptime": (
                    round(time.monotonic() - self.started_at, 2)
                    if running and self.started_at is not None
                    else 0
                ),
                "last_error": self.last_error,
                "test_mode": not running,
                "profile": self.running_profile if running else self.resolve_profile(),
            }

    def resolve_profile(self):
        from config_manager import ConfigManager
        from profile_selector import ProfileSelector

        config = ConfigManager()
        active = config.get_active_profile()["id"]

        if active == "auto":
            best = ProfileSelector().select_best()

            if best is None:
                return None

            return best["name"]

        if active in config.get_working_profiles():
            return active

        return None


from dns_manager import DNSManager


class DnsEngineManager(BaseEngineManager):
    def __init__(self):
        super().__init__()
        self.dns = DNSManager()

    def start(self):
        with self.lock:
            if self.is_running():
                return False

            if self.dns.has_backup():
                self.last_error = "Previous DNS session requires recovery"
                return False

            try:
                # Unsupported native DoH leaves Windows DNS unchanged.
                # Other failures still raise and prevent startup.
                self.dns.enable()

                if not super().start():
                    self.dns.restore()
                    return False

                return True

            except Exception as error:
                self.last_error = str(error)

                try:
                    self.dns.restore()
                except Exception as restore_error:
                    self.last_error += "; DNS recovery: " + str(restore_error)

                return False

    def stop(self):
        with self.lock:
            result = super().stop()

            try:
                self.dns.restore()
            except Exception as error:
                self.last_error = str(error)
                return False

            return result


from scan_state import ScanState


class ScanEngineManager(DnsEngineManager):
    def __init__(self):
        super().__init__()
        self.scan_state = ScanState()

    def analysis_required(self):
        from profile_selector import ProfileSelector

        return self.scan_state.needs_scan() or not ProfileSelector().get_candidates()


class SwitchEngineManager(ScanEngineManager):
    def __init__(self):
        super().__init__()
        self._profile_override = None

    def resolve_profile(self):
        if self._profile_override is not None:
            return self._profile_override
        return super().resolve_profile()

    def switch_profile(self, name):
        from profile_selector import ProfileSelector

        with self.lock:
            if not self.is_running():
                return False

            candidates = {item["name"] for item in ProfileSelector().get_candidates()}

            if name not in candidates:
                return False

            if name == self.running_profile:
                return False

            if not self.stop():
                return False

            self._profile_override = name

            try:
                success = self.start()

                if success:
                    self.scan_state.set("selected_profile", name)
                    logging.info("Profile switched: %s", name)

                return success

            finally:
                self._profile_override = None


class RecoveryEngineManager(SwitchEngineManager):
    def switch_profile(self, name):
        with self.lock:
            previous = self.running_profile

            if not previous or not self.is_running():
                return False

            if super().switch_profile(name):
                return True

            error = self.last_error or "Switch failed"

            if self.is_running():
                self.last_error = error
                return False

            logging.warning("Restoring previous profile: %s", previous)

            if not self.stop():
                return False

            self._profile_override = previous

            try:
                if self.start():
                    self.scan_state.set("selected_profile", previous)

                    self.last_error = error + "; previous profile restored"

                    logging.info(self.last_error)
                else:
                    self.last_error = (
                        error + "; recovery failed: " + str(self.last_error)
                    )

                return False

            finally:
                self._profile_override = None


class AnalysisEngineManager(RecoveryEngineManager):
    def run_profile_analysis(self):
        import sys
        from profile_catalog import synchronize
        from profile_selector import ProfileSelector
        from profile_tester import ensure_idle

        with self.lock:
            if self.is_running():
                self.last_error = "Stop engine before analysis"
                return False

            try:
                self.scan_state.reset()
                logging.info("Profile analysis started")

                result = subprocess.run(
                    (
                        [
                            str(ROOT / "NetworkAccessTester.exe"),
                            str(ROOT / "engine_v72"),
                        ]
                        if getattr(sys, "frozen", False)
                        else [
                            sys.executable,
                            str(ROOT / "src" / "profile_tester.py"),
                            str(ROOT / "engine_v72"),
                        ]
                    ),
                    cwd=str(ROOT),
                    timeout=3600,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )

                if result.returncode == 2 or (DATA_DIR / "cancel_analysis.flag").exists():
                    raise RuntimeError("Подбор конфигураций отменён")

                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "").strip()[-2000:]
                    raise RuntimeError(f"Ошибка подбора ({result.returncode}): {detail}")

                # The tester must have released its process and driver before
                # any results can become the active pool.
                ensure_idle()
                synchronize()
                if not self.scan_state.all_profiles_tested(allow_profile_errors=True):
                    raise RuntimeError("Проверены не все конфигурации")

                candidates = ProfileSelector().get_candidates(allow_unpublished=True)
                if not candidates:
                    raise RuntimeError(
                        "Не найдены конфигурации, доступные одновременно для YouTube и Discord"
                    )

                if (DATA_DIR / "cancel_analysis.flag").exists():
                    raise RuntimeError("Подбор конфигураций отменён")

                self.scan_state.mark_completed()
                logging.info(
                    "Profile analysis completed: %s eligible; best: %s",
                    len(candidates),
                    candidates[0]["name"],
                )
                return True

            except Exception as error:
                self.last_error = str(error)
                logging.exception("Profile analysis failed")
                return False

    def start(self):
        with self.lock:
            self.scan_completed_in_start = False
            if self._profile_override is None:
                if self.analysis_required():
                    if not self.run_profile_analysis():
                        return False
                    self.scan_completed_in_start = True

            if not self.scan_state.is_completed():
                self.last_error = "Дождитесь завершения полного подбора конфигураций"
                return False

            return super().start()


class ReanalysisEngineManager(AnalysisEngineManager):
    def reanalyze_and_start(self):
        with self.lock:
            if not self.stop():
                return False

            if not self.run_profile_analysis():
                return False

            from profile_selector import ProfileSelector

            candidate = ProfileSelector().select_best()

            if candidate is None:
                self.last_error = "No working profiles after analysis"
                logging.error(self.last_error)
                return False

            self._profile_override = candidate["name"]

            try:
                if not self.start():
                    return False

                self.scan_state.set("selected_profile", candidate["name"])

                logging.info("Analysis selected: %s", candidate["name"])

                return True

            finally:
                self._profile_override = None


class CancellationEngineManager(ReanalysisEngineManager):
    def cancel_analysis(self):
        flag = DATA_DIR / "cancel_analysis.flag"
        flag.touch(exist_ok=True)
        logging.info("Analysis cancellation requested")

    def run_profile_analysis(self):
        flag = DATA_DIR / "cancel_analysis.flag"

        try:
            if flag.exists():
                self.last_error = "Analysis cancelled"
                return False

            return super().run_profile_analysis()

        finally:
            flag.unlink(missing_ok=True)


class DnsRecoveryEngineManager(CancellationEngineManager):
    def recover_dns_session(self):
        with self.lock:
            if not self.dns.has_backup():
                return True

            try:
                if self.is_running():
                    raise RuntimeError("Engine is running")

                if self.driver_status()["returncode"] != 1060:
                    raise RuntimeError("Existing driver detected")

                processes = subprocess.run(
                    ["tasklist.exe"],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=10,
                    check=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )

                names = processes.stdout.lower()

                if "winws.exe" in names or "winws2.exe" in names:
                    raise RuntimeError("Existing engine detected")

                self.dns.restore()
                logging.info("Previous DNS session recovered")
                return True

            except Exception as error:
                self.last_error = str(error)
                logging.exception("DNS recovery failed")
                return False

    def start(self):
        with self.lock:
            if self.is_running():
                return False

            if not self.recover_dns_session():
                return False

            return super().start()


from driver_inspector import DriverInspector


class EngineManager(DnsRecoveryEngineManager):
    def start(self):
        with self.lock:
            if self.is_running():
                return False

            driver = DriverInspector().inspect()
            service = self.driver_status()

            if driver["status"] == "FOREIGN":
                self.last_error = (
                    "Обнаружен сторонний WinDivert. Закройте программу, "
                    "которая его использует, и повторите запуск. "
                    "Путь к драйверу: " + driver["path"]
                )
                logging.warning(self.last_error)
                return False

            if driver["status"] != "ABSENT" or service["returncode"] != 1060:
                self.last_error = "WinDivert requires recovery: " + str(driver)
                logging.warning(self.last_error)
                return False

            return super().start()


if __name__ == "__main__":
    manager = EngineManager()

    print("FILES:", manager.check_files())
    print("VERSION:", manager.get_version())
    print("SELECTED PROFILE:", manager.get_selected_profile())
    print("CONFIGURATION VALID:", manager.validate_config())
    print("DRIVER:", manager.driver_status())
    print("STATUS:", manager.get_status())
