"""Validate raw samples and recompute all durations without Docker."""
import csv
import json
import sys
from pathlib import Path
from statistics import mean
from run_experiment import EXPECTED, PATHS


def check(ok, message):
    if not ok:
        raise ValueError(message)


def analyze(folder):
    ev = json.loads((folder / "events.json").read_text())
    with (folder / "requests.csv").open() as f:
        rows = list(csv.DictReader(f))
    check(len(rows) == 100, folder)
    bad = []
    lag = []
    recovery = None
    baseline = folder.name.startswith("baseline")
    for i, r in enumerate(rows):
        start, end = float(r["sent"]), float(r["received"])
        lag.append(start - float(r["scheduled"]))
        check(int(r["seq"]) == i and r["path"] == PATHS[i % 3] and end >= start, r)
        actual = (int(r["status"]), json.loads(r["body"]))
        check(r["version"] in (("v1", "v2") if baseline else ("v2",)), r)
        if actual != EXPECTED[i % 3]:
            check(baseline and i % 3 == 2 and r["version"] == "v1" and
                  actual == (500, {"error": "internal_server_error"}), r)
            bad.append(end)
        elif baseline and i % 3 == 2 and start >= ev["rollback"] and recovery is None:
            check(r["version"] == "v2", r)
            recovery = end
    check(max(lag) < 0.05, "Missed schedule")
    metrics = [folder.name, len(rows), len(bad), round(1000 * max(lag), 3)]
    if baseline:
        check(bad and ev["injected"] <= bad[0] <= ev["alarm"] <= ev["rollback"] <= recovery
              and bad[-1] < recovery, ev)
        t = ev["injected"]
        return metrics + [round(1000*(x-t), 3) for x in (bad[0], ev["alarm"], ev["rollback"], recovery)] + [""]
    gate = "promoted" if folder.name == "control" else "blocked"
    check(gate in ev and "alarm" not in ev and ev["gate_end"] < float(rows[-1]["sent"]), ev)
    output = (folder / "test.txt").read_text()
    check(("v2 exit=0" in output and "PASS" in output) if gate == "promoted" else
          ("v3 exit=1" in output and "expected HTTP 404, got 500" in output), output)
    return metrics + ["", "", "", "", round(1000*(ev["gate_end"]-ev["gate_start"]), 3)]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    names = ["control"] + [f"{p}-{i}" for p in ("baseline", "protected") for i in range(1, 6)]
    data = [analyze(root / n) for n in names]
    with (root / "summary.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow("trial requests errors max_lag_ms first_error_ms alarm_ms rollback_ms recovery_ms gate_ms".split())
        w.writerows(data)
    print((root / "summary.csv").read_text())
    print("Mean first error, detection, rollback, recovery, gate (ms):",
          [mean(r[k] for r in data[1:] if r[k] != "") for k in range(4, 9)])
