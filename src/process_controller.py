from pathlib import Path
import subprocess
import threading
import time
import logging
import ctypes


class ProcessController:
    def __init__(self):
        self.process = None
        self.lock = threading.RLock()
        self.last_error = None
        self.started_at = None

    def is_running(self):
        with self.lock:
            return self.process is not None and self.process.poll() is None

    def start(self, executable, arguments, log_path):
        with self.lock:
            if self.is_running():
                return False

            self.last_error = None

            try:
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    raise PermissionError("Administrator rights required")

                executable = Path(executable).resolve()

                if not executable.is_file():
                    raise FileNotFoundError(executable)

                if not isinstance(arguments, (list, tuple)):
                    raise TypeError("Expected argument list")

                with open(log_path, "ab") as log:
                    self.process = subprocess.Popen(
                        [str(executable), *arguments],
                        cwd=executable.parent,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        shell=False,
                        creationflags=(
                            (subprocess.CREATE_NEW_PROCESS_GROUP)
                            | subprocess.CREATE_NO_WINDOW
                        ),
                    )

                self.started_at = time.monotonic()

                time.sleep(2)

                if not self.is_running():
                    raise RuntimeError("Process exited during startup")

                logging.info("Process started: PID=%s", self.process.pid)

                return True

            except Exception as error:
                self.last_error = str(error)
                logging.exception("Startup failed")
                self.stop()
                return False

    def stop(self):
        with self.lock:
            try:
                if self.is_running():
                    self.process.terminate()

                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=5)

                self.process = None
                self.started_at = None

                return True

            except Exception as error:
                self.last_error = str(error)
                logging.exception("Shutdown failed")
                return False
