import logging

from profile_memory import ProfileMemory
from profile_selector import ProfileSelector


class ProfileFailureHandler:
    def __init__(self):
        self.memory = ProfileMemory()
        self.selector = ProfileSelector()

    def register_failure(self, profile_name, results):
        states = {}

        for result in results:
            status = result.get("http_status")

            states[result["domain"]] = (
                result.get("dns_ok", False)
                and result.get("tcp_ok", False)
                and result.get("tls_ok", False)
                and isinstance(status, int)
                and 200 <= status < 300
            )

        required = ("google.com", "ya.ru", "youtube.com", "discord.com")

        if not all(host in states for host in required):
            return []

        if not states["google.com"] and not states["ya.ru"]:
            return []

        failed = []

        for resource in ("youtube", "discord"):
            if not states[resource + ".com"]:
                self.memory.save_result(profile_name, resource, "FAIL", None, "doh")

                failed.append(resource)

                logging.warning("Profile failure: %s | %s", profile_name, resource)

        return failed

    def next_profile(self, current_profile):
        for candidate in self.selector.get_candidates():
            if candidate["name"] != current_profile:
                return candidate["name"]

        return None
