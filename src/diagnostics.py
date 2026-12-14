import socket
import ssl
import time
import sys

from database import Database
from database_maintenance import cleanup_database
import threading
import logging

_maintenance_lock = threading.Lock()
_last_maintenance = None


def scheduled_maintenance():
    global _last_maintenance

    with _maintenance_lock:
        now = time.monotonic()

        if _last_maintenance is not None and now - _last_maintenance < 86400:
            return

        try:
            diagnostics, events = cleanup_database()
            _last_maintenance = now

            logging.info(
                "Database maintenance: diagnostics=%s, events=%s", diagnostics, events
            )

        except Exception:
            logging.exception("Database maintenance failed")


TIMEOUT = 8

DEFAULT_HOSTS = ["google.com", "youtube.com", "discord.com", "ya.ru"]


def measure(name, action):
    start = time.perf_counter()

    try:
        result = action()
        elapsed = (time.perf_counter() - start) * 1000

        print(f"[OK] {name}: {elapsed:.1f} ms | {result}")

        return {
            "ok": True,
            "result": result,
            "latency_ms": round(elapsed, 2),
            "error": None,
        }

    except Exception as error:
        elapsed = (time.perf_counter() - start) * 1000

        print(f"[FAIL] {name}: {elapsed:.1f} ms | {error}")

        return {
            "ok": False,
            "result": None,
            "latency_ms": round(elapsed, 2),
            "error": str(error),
        }


def check_host(host):
    print(f"\n===== {host} =====")

    started = time.perf_counter()

    def check_dns():
        records = socket.getaddrinfo(host, 443)
        return ", ".join(sorted({r[4][0] for r in records}))

    def check_tcp():
        with socket.create_connection((host, 443), TIMEOUT) as sock:
            return sock.getpeername()

    def check_tls():
        context = ssl.create_default_context()

        with socket.create_connection((host, 443), TIMEOUT) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                return tls.version()

    def check_http():
        import urllib.request
        import urllib.error

        request = urllib.request.Request(
            f"https://{host}/", headers={"User-Agent": "NetworkAccess/0.5"}
        )

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                return response.status

        except urllib.error.HTTPError as error:
            return error.code

    dns = measure("DNS", check_dns)
    tcp = measure("TCP", check_tcp)
    tls = measure("TLS", check_tls)
    http = measure("HTTP", check_http)

    errors = []

    for name, result in [("DNS", dns), ("TCP", tcp), ("TLS", tls), ("HTTP", http)]:
        if not result["ok"]:
            errors.append(f"{name}: {result['error']}")

    return {
        "domain": host,
        "dns_ok": dns["ok"],
        "tcp_ok": tcp["ok"],
        "tls_ok": tls["ok"],
        "http_status": http["result"],
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        "error": "; ".join(errors) if errors else None,
        "stages": {"dns": dns, "tcp": tcp, "tls": tls, "http": http},
    }


def save_result(db, result):
    connection = db.connect()

    try:
        connection.execute(
            """
            INSERT INTO diagnostics (
                domain,
                dns_ok,
                tcp_ok,
                tls_ok,
                http_status,
                latency_ms,
                error
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["domain"],
                int(result["dns_ok"]),
                int(result["tcp_ok"]),
                int(result["tls_ok"]),
                result["http_status"],
                result["latency_ms"],
                result["error"],
            ),
        )

        connection.commit()

        print("[DATABASE] Result saved")

    finally:
        connection.close()


def run_diagnostics(hosts=None):
    if hosts is None:
        hosts = DEFAULT_HOSTS

    db = Database()
    db.initialize()
    scheduled_maintenance()

    results = []

    for host in hosts:
        result = check_host(host)
        save_result(db, result)
        results.append(result)

    db.add_event("INFO", "diagnostics", f"Diagnostics completed: {len(results)} hosts")

    return results


if __name__ == "__main__":
    print("NetworkAccess v0.2")
    print("Network diagnostics")

    hosts = sys.argv[1:] or DEFAULT_HOSTS

    run_diagnostics(hosts)

    print("\nDiagnostics completed.")
