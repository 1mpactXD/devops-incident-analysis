"""Run from the project root with Python 3.10+. Only loopback ports are used."""
import csv
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOCK = time.monotonic
PORTS = {"v1": 18081, "v2": 18082, "v3": 18083}
PATHS = ["/health", "/api/orders/42", "/api/orders/missing"]
EXPECTED = [(200, {"status": "ok"}), (200, {"id": 42, "status": "created"}),
            (404, {"error": "order_not_found"})]
LOCK = threading.Lock()
active = "v2"


def compose(*args):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True,
                          stdout=subprocess.PIPE, text=True).stdout


def fetch(port, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, response.getheader("X-Version"), response.read()
    finally:
        conn.close()


class Gateway(BaseHTTPRequestHandler):
    def do_GET(self):
        with LOCK:
            port = PORTS[active]
        status, version, body = fetch(port, self.path)
        self.send_response(status)
        self.send_header("X-Version", version)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def switch(version):
    global active
    with LOCK:
        active = version
        return CLOCK()


def release(version, folder, events):
    """The only path to promotion after the gate has been enabled."""
    start = events["gate_start"] = CLOCK()
    result = subprocess.run([sys.executable, str(ROOT / "tests/check_missing_order.py")],
        env={**os.environ, "API_URL": f"http://127.0.0.1:{PORTS[version]}"},
        capture_output=True, text=True, timeout=6)
    end = events["gate_end"] = CLOCK()
    (folder / "test.txt").write_text(f"{version} exit={result.returncode}\n" +
                                     result.stdout + result.stderr)
    if result.returncode == 0:
        events["promoted"] = switch(version)
    else:
        events["blocked"] = end
    return result, end - start


def generate(path, origin):
    with path.open("w", buffering=1) as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "scheduled", "sent", "received", "path", "status", "version", "body"])
        for i in range(100):
            target = origin + i / 20
            time.sleep(max(0, target - CLOCK()))
            sent = CLOCK()
            try:
                status, version, body = fetch(18080, PATHS[i % 3])
                payload = body.decode()
            except Exception as exc:
                status, version, payload = 0, "-", str(exc)
            writer.writerow([i, target, sent, CLOCK(), PATHS[i % 3], status, version, payload])


def watch(path, stop, alarm, events):
    # Read only the live traffic log. Neither the schedule nor the release is provided.
    with path.open() as f:
        while not stop.is_set():
            line = f.readline()
            if not line:
                stop.wait(0.005)
                continue
            row = next(csv.reader([line]))
            if row[0] != "seq" and 500 <= int(row[5]) < 600:
                events["alarm"] = CLOCK()
                alarm.set()
                return


def trial(root, name, offset):
    folder = root / name
    folder.mkdir()
    log = folder / "requests.csv"
    log.touch()
    events = {}
    stop, alarm = threading.Event(), threading.Event()
    observer = threading.Thread(target=watch, args=(log, stop, alarm, events))
    origin = events["origin"] = CLOCK() + 0.05
    load = threading.Thread(target=generate, args=(log, origin))
    observer.start()
    load.start()
    try:
        time.sleep(max(0, origin + offset - CLOCK()))
        if name.startswith("baseline"):
            events["injected"] = switch("v1")
            if not alarm.wait(2):
                raise RuntimeError("No 5xx alarm")
            events["rollback"] = switch("v2")
        elif name.startswith("protected"):
            result, _ = release("v3", folder, events)
            if result.returncode != 1 or "expected HTTP 404, got 500" not in result.stdout:
                raise RuntimeError("Unexpected gate outcome")
        else:
            result, _ = release("v2", folder, events)
            if result.returncode:
                raise RuntimeError("Healthy candidate failed")
    finally:
        load.join()
        stop.set()
        observer.join()
        (folder / "events.json").write_text(json.dumps(events, indent=2))
    print(name, flush=True)


def main():
    root = ROOT / "results" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root.mkdir(parents=True)
    for directory in ("app", "tests", "experiment"):
        shutil.copytree(ROOT / directory, root / "sources" / directory,
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "compose.yaml", root / "sources")
    print(root, flush=True)
    with ThreadingHTTPServer(("127.0.0.1", 18080), Gateway) as server:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "60")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            (root / "images.txt").write_text(compose("images"))
            for version, port in PORTS.items():
                if fetch(port, "/health")[:2] != (200, version):
                    raise RuntimeError(version)
            trial(root, "control", 1.5)
            rng = random.Random(307)
            for n in range(1, 6):
                delay = rng.uniform(1, 2.5)
                trial(root, f"baseline-{n}", delay)
                trial(root, f"protected-{n}", delay)
            subprocess.run([sys.executable, str(ROOT / "experiment/analyze.py"), str(root)], check=True)
        finally:
            server.shutdown()
            (root / "containers.log").write_text(compose("logs", "--no-color", "--timestamps"))
            compose("down")


if __name__ == "__main__":
    main()
