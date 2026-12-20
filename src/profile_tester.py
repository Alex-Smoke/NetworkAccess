from app_paths import DATA_DIR, TEST_RESULTS_DIR
from app_paths import ROOT as APP_ROOT

"""Run supplied profiles sequentially on Windows; administrator required."""

import argparse, concurrent.futures, csv, ctypes, json, os, re, subprocess, sys, time
from pathlib import Path
from driver_service import query_driver
from profile_catalog import synchronize
from profile_result_writer import store_results
from profile_memory import ProfileMemory
from engine_integrity import EngineIntegrity
from contextlib import closing
import sqlite3

SITES = {
    "YouTube": "https://www.youtube.com/",
    "Discord": "https://discord.com/",
    "Google": "https://www.google.com/",
}


def run(args, timeout=20):
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def ensure_no_other_engine():
    result = run(["tasklist.exe", "/FO", "CSV", "/NH"], 10)
    if result.returncode != 0:
        raise RuntimeError("Unable to check other winws processes")
    names = {
        row[0].lower()
        for row in csv.reader(result.stdout.splitlines())
        if row
    }
    if names.intersection({"winws.exe", "winws2.exe"}):
        raise RuntimeError("Another winws process exists; driver left untouched")


def driver_snapshot():
    from driver_inspector import DriverInspector

    return query_driver(), DriverInspector().inspect()


def driver_absent(service, inspection):
    return service["returncode"] == 1060 and inspection["status"] == "ABSENT"


def ensure_idle():
    ensure_no_other_engine()
    service, inspection = driver_snapshot()
    if not driver_absent(service, inspection):
        raise RuntimeError(
            "Existing WinDivert driver; close the owning program. "
            + str(inspection.get("path") or inspection["status"])
        )


def parse(path, root):
    s = path.read_text(encoding="utf-8-sig")
    s = re.sub(r"\^\s*\n\s*", " ", s)
    m = re.search(
        r'^start\s+"[^"]*"\s+/min\s+"%BIN%winws\.exe"\s+([^\n]+)', s, re.M | re.I
    )
    if not m:
        raise ValueError("Unrecognized BAT start line")
    args = m[1].strip()
    missing = [
        str(root / ("bin" if folder == "BIN" else "lists") / name)
        for folder, name in set(re.findall(r'%((?:BIN|LISTS))%([^"\s]+)', args))
        if not (root / ("bin" if folder == "BIN" else "lists") / name).is_file()
    ]
    if missing:
        raise FileNotFoundError("; ".join(missing))
    args = (
        args.replace("%BIN%", str(root / "bin") + "\\")
        .replace("%LISTS%", str(root / "lists") + "\\")
        .replace("%GameFilter%", "12")
        .replace("^!", "!")
    )
    if "%" in args or "^" in args:
        raise ValueError("Unexpanded BAT syntax")
    return args


def probe(name, url, mode="normal"):
    args = [
        "curl.exe",
        "-4",
        "--noproxy",
        "*",
        "-sS",
        "-L",
        "--max-redirs",
        "4",
        "--connect-timeout",
        "8",
        "--max-time",
        "15",
        "-o",
        "NUL",
        "-w",
        "%{http_code} %{time_total}",
    ]
    if mode == "DoH":
        args += ["--doh-url", "https://dns.google/dns-query"]
    if mode == "QUIC":
        args += ["--http3-only"]
    else:
        args += ["--http1.1"]
    try:
        r = run(args + [url], 20)
        parts = r.stdout.strip().split()
        code = int(parts[0]) if parts else 0
        status = (
            (
                "OK"
                if 200 <= code < 300
                else "REDIRECT"
                if 300 <= code < 400
                else "HTTP_" + str(code)
            )
            if r.returncode == 0 and code
            else {
                6: "DNS_FAIL",
                7: "TCP_FAIL",
                28: "TIMEOUT",
                35: "TLS_FAIL",
                60: "CERT_FAIL",
            }.get(r.returncode, "CURL_" + str(r.returncode))
        )
        return {
            "site": name,
            "mode": mode,
            "result": status,
            "http": code,
            "seconds": parts[1] if len(parts) > 1 else "",
            "detail": r.stderr.strip(),
        }
    except Exception as e:
        return {
            "site": name,
            "mode": mode,
            "result": "TEST_ERROR",
            "http": 0,
            "seconds": "",
            "detail": str(e),
        }


def probes(quic):
    tasks = [
        (n, u, m)
        for n, u in SITES.items()
        for m in ["normal", "DoH"] + (["QUIC"] if quic else [])
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda x: probe(*x), tasks))


def cleanup(p):
    # Stop only the process this test started.
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)

    # Allow WinDivert to unload by itself before requesting a driver stop.
    for _ in range(5):
        ensure_no_other_engine()
        service, inspection = driver_snapshot()
        if driver_absent(service, inspection):
            return
        if inspection["status"] in ("FOREIGN", "UNKNOWN"):
            raise RuntimeError("WinDivert ownership changed; driver left untouched")
        time.sleep(0.5)

    ensure_no_other_engine()
    service, inspection = driver_snapshot()
    if driver_absent(service, inspection):
        return

    if service["returncode"] == 0 and inspection["status"] == "OWN":
        if service["state"] not in (1, 3):
            run(["sc.exe", "stop", "WinDivert"], 15)
    elif not (service["returncode"] == 1060 and inspection["status"] == "OWN"):
        raise RuntimeError("Unexpected WinDivert state; driver left untouched")

    for _ in range(20):
        ensure_no_other_engine()
        service, inspection = driver_snapshot()
        if driver_absent(service, inspection):
            return
        if inspection["status"] in ("FOREIGN", "UNKNOWN"):
            raise RuntimeError("WinDivert ownership changed; no further profiles will run")
        time.sleep(0.5)
    raise RuntimeError("WinDivert cleanup failed; no further profiles will run")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--profile", default=None)
    a = ap.parse_args()
    root = (APP_ROOT / "engine_v72").resolve()
    if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
        sys.exit("Run PowerShell as administrator")
    exe = root / "bin" / "winws.exe"
    if not EngineIntegrity().is_valid():
        sys.exit("Engine integrity failed")
    if not exe.is_file():
        sys.exit("Missing " + str(exe))
    ensure_idle()
    synchronize()
    project = APP_ROOT

    with closing(sqlite3.connect(DATA_DIR / "profile_memory.db")) as db:
        enabled = {
            row[0] for row in db.execute("SELECT name FROM profiles WHERE enabled=1")
        }

    files = sorted(p for p in (project / "profiles").glob("*.bat") if p.stem in enabled)

    if a.profile:
        files = [p for p in files if p.stem == a.profile]

    if not files:
        sys.exit("No matching enabled profiles")
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        sys.exit("Missing profiles: " + str(missing))
    out = TEST_RESULTS_DIR / ("test_results_" + time.strftime("%Y%m%d_%H%M%S"))
    out.mkdir()
    ver = run(["curl.exe", "--version"]).stdout
    quic = bool(re.search(r"^Features:.*\bHTTP3\b", ver, re.M | re.I))
    print("HTTP3 supported:", quic, flush=True)
    print("Direct curl checks; no system DNS changes; GameFilter=12", flush=True)
    rows = []

    def save(label, results):
        store_results(label, results)
        for r in results:
            rows.append({"profile": label, **r})
        with (out / "results.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(
                f,
                fieldnames=[
                    "profile",
                    "site",
                    "mode",
                    "result",
                    "http",
                    "seconds",
                    "detail",
                ],
            )
            w.writeheader()
            w.writerows(rows)
        print(
            label,
            " | ".join(f"{r['site']}/{r['mode']}={r['result']}" for r in results),
            flush=True,
        )

    def fail(label, error):
        memory = ProfileMemory()

        for resource in ("youtube", "discord"):
            for mode in ("normal", "doh", "quic"):
                memory.save_result(label, resource, "PROFILE_ERROR", None, mode)
        save(
            label,
            [
                {
                    "site": n,
                    "mode": "profile",
                    "result": "PROFILE_ERROR",
                    "http": 0,
                    "seconds": "",
                    "detail": str(error),
                }
                for n in SITES
            ],
        )

    save("BASELINE", probes(quic))
    progress_path = DATA_DIR / "analysis_progress.json"

    def publish_progress(done, profile):
        temp = progress_path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(
                {"done": done, "total": len(files), "profile": profile},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        os.replace(temp, progress_path)

    for index, path in enumerate(files):
        publish_progress(index, path.stem)
        if (DATA_DIR / "cancel_analysis.flag").exists():
            print("Analysis cancelled", flush=True)
            return 2
        label = path.stem
        print("\nTesting " + label, flush=True)
        try:
            args = parse(path, root)
        except Exception as e:
            fail(label, e)
            continue
        cmd = subprocess.list2cmdline([str(exe)]) + " " + args
        ensure_idle()
        try:
            d = run(cmd + " --dry-run", 15)
            if d.returncode:
                raise RuntimeError("Dry run failed: " + d.stdout + " " + d.stderr)
        except Exception as e:
            fail(label, e)
            continue
        ensure_idle()
        with (out / (label + ".log")).open("wb") as log:
            p = subprocess.Popen(
                cmd,
                executable=str(exe),
                cwd=exe.parent,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP)
                | subprocess.CREATE_NO_WINDOW,
            )
            try:
                time.sleep(3)
                if p.poll() is not None or query_driver()["state"] != 4:
                    raise RuntimeError("Engine/driver not running; see log")
                results = probes(quic)
                if p.poll() is not None:
                    raise RuntimeError("Engine exited during test")
                save(label, results)
            except Exception as e:
                fail(label, e)
            finally:
                cleanup(p)

    if (DATA_DIR / "cancel_analysis.flag").exists():
        print("Analysis cancelled", flush=True)
        return 2
    ensure_idle()
    publish_progress(len(files), "Analysis completed")
    print("\nFINAL SUMMARY (HTTPS reachability, not video/login):")
    for label in ["BASELINE"] + [p.stem for p in files]:
        print(
            label,
            " | ".join(
                n
                + ": "
                + ",".join(
                    r["mode"] + "=" + r["result"]
                    for r in rows
                    if r["profile"] == label and r["site"] == n
                )
                for n in SITES
            ),
        )
    print("CSV:", out / "results.csv")
    print("No playback or login test was performed.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        progress_path = DATA_DIR / "analysis_progress.json"
        progress_path.unlink(missing_ok=True)
