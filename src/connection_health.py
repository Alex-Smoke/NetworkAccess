import time


class ConnectionHealth:
    def __init__(self):
        self.check_interval = 60
        self.retry_interval = 5
        self.reset()

    def evaluate(self, results):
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

        self.last_check = time.monotonic()

        required = ("google.com", "ya.ru", "youtube.com", "discord.com")

        if not all(host in states for host in required):
            self.clear_failures()
            return "INCOMPLETE"

        if not states["google.com"] and not states["ya.ru"]:
            self.clear_failures()
            return "INTERNET_UNAVAILABLE"

        for host in self.resource_failures:
            if states[host]:
                self.resource_failures[host] = 0
            else:
                self.resource_failures[host] += 1

        self.failures = max(self.resource_failures.values())

        if self.failures == 0:
            return "HEALTHY"

        if self.failures < 3:
            return "RECHECK"

        return "RESOURCE_FAILURE"

    def clear_failures(self):
        self.resource_failures = {"youtube.com": 0, "discord.com": 0}

        self.failures = 0

    def reset(self):
        self.clear_failures()
        self.last_check = 0
