import threading
import time
import logging

from diagnostics import run_diagnostics
from config_manager import ConfigManager
from connection_health import ConnectionHealth


class NetworkMonitor:
    def __init__(self):
        self.config = ConfigManager()
        self.thread = None
        self.stop_event = threading.Event()
        self.lock = threading.RLock()
        self.last_results = []
        self.last_error = None
        self.cycles = 0
        self.checking = False
        self.next_check_at = None
        self.last_completed_at = None
        self.auto_switch = None
        self.health = ConnectionHealth()
        self.health_state = "UNKNOWN"

    def is_running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        with self.lock:
            if self.is_running():
                return False

            self.stop_event.clear()
            self.health.reset()
            self.health_state = "UNKNOWN"
            self.last_results = []
            self.last_error = None

            if self.auto_switch is not None:
                self.auto_switch.switch_count = 0
                self.auto_switch.analysis_count = 0

            self.thread = threading.Thread(
                target=self._worker, daemon=True, name="NetworkMonitor"
            )

            self.thread.start()
            return True

    def _worker(self):
        while not self.stop_event.is_set():
            try:
                with self.lock:
                    self.checking = True
                    self.next_check_at = None

                results = run_diagnostics()

                with self.lock:
                    self.checking = False
                    self.last_completed_at = time.time()

                with self.lock:
                    self.last_results = results
                    self.health_state = self.health.evaluate(results)

                    if self.health_state == "RESOURCE_FAILURE":
                        logging.warning("Resource failure confirmed")
                    self.cycles += 1
                    self.last_error = None

            except Exception as error:
                with self.lock:
                    self.last_error = str(error)
                    self.checking = False
                    self.next_check_at = time.monotonic() + self.health.retry_interval
                    self.last_results = []
                    self.health.clear_failures()
                    self.health_state = "MONITOR_ERROR"

                logging.exception("Monitor error")

                if self.stop_event.wait(self.health.retry_interval):
                    break

                continue

            if (
                not self.stop_event.is_set()
                and self.auto_switch is not None
                and self.health_state == "RESOURCE_FAILURE"
            ):
                try:
                    outcome = self.auto_switch.handle(self.health_state, results)

                    logging.info("AutoSwitch: %s", outcome)

                    self.health.reset()

                    with self.lock:
                        self.health_state = outcome

                except Exception:
                    logging.exception("AutoSwitch error")

            interval = (
                self.health.retry_interval
                if self.health_state
                in ("RECHECK", "SWITCHED", "ANALYSIS_COMPLETED", "SWITCH_FAILED")
                else self.health.check_interval
            )

            with self.lock:
                self.next_check_at = time.monotonic() + interval

            if self.stop_event.wait(interval):
                break

        with self.lock:
            self.checking = False
            self.next_check_at = None

    def stop(self):
        self.stop_event.set()

        if self.thread is not None:
            self.thread.join(timeout=30)

        return not self.is_running()

    def get_status(self):
        with self.lock:
            return {
                "running": self.is_running(),
                "checking": self.checking,
                "last_completed_at": self.last_completed_at,
                "next_check_in": (
                    max(0, self.next_check_at - time.monotonic())
                    if self.next_check_at is not None
                    else None
                ),
                "cycles": self.cycles,
                "health_state": self.health_state,
                "last_error": self.last_error,
                "checked_hosts": len(self.last_results),
            }


if __name__ == "__main__":
    monitor = NetworkMonitor()

    print("MONITOR START:", monitor.start())
    print("DOUBLE START:", monitor.start())

    try:
        deadline = time.monotonic() + 90

        while monitor.cycles == 0:
            if time.monotonic() >= deadline:
                print("TEST TIMEOUT")
                break

            time.sleep(1)

        print("\nSTATUS:")
        print(monitor.get_status())

    finally:
        print("\nMONITOR STOP:", monitor.stop())

    print("\nFINAL STATUS:")
    print(monitor.get_status())
