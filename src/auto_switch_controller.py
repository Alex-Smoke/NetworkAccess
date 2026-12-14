import logging
import threading

from config_manager import ConfigManager
from profile_failure_handler import ProfileFailureHandler


class AutoSwitchController:
    def __init__(self, engine):
        self.engine = engine
        self.config = ConfigManager()
        self.handler = ProfileFailureHandler()
        self.lock = threading.Lock()
        self.switch_count = 0
        self.analysis_count = 0

    def handle(self, state, results):

        if state != "RESOURCE_FAILURE":
            return "NO_ACTION"

        if not self.lock.acquire(blocking=False):
            return "BUSY"

        try:
            if not self.engine.is_running():
                return "ENGINE_OFF"

            if self.config.get_active_profile()["id"] != "auto":
                return "MANUAL_MODE"

            current = self.engine.running_profile

            if not current:
                return "NO_PROFILE"

            failed = self.handler.register_failure(current, results)

            if not failed:
                return "NO_CONFIRMED_FAILURE"

            candidate = self.handler.next_profile(current)

            if candidate is None:
                logging.warning("No working profiles remain")
                if self.analysis_count >= 1:
                    return "ANALYSIS_LIMIT_REACHED"

                self.analysis_count += 1

                if self.engine.reanalyze_and_start():
                    return "ANALYSIS_COMPLETED"

                return "ANALYSIS_FAILED"

            logging.info("Switching profile: %s -> %s", current, candidate)

            if self.engine.switch_profile(candidate):
                self.switch_count += 1
                return "SWITCHED"

            logging.error("Profile switch failed: %s", self.engine.last_error)

            return "SWITCH_FAILED"

        finally:
            self.lock.release()
