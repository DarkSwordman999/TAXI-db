"""Compare native C++ threads with Python on identical actual archives."""

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parser.audit_archives import RIDES_DIR, audit_archives


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native-bin", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError("Refuse to overwrite results")
    files = sorted(RIDES_DIR.glob("*/*.csv.gz"))
    modes = {
        "python_sequential": ("sequential", 1),
        "python_processes": ("processes", 4),
        "cpp_one_thread": ("native", 1),
        "cpp_four_threads": ("native", 4),
    }
    times = {m: [] for m in modes}
    order = list(modes)
    expected = None
    for repeat in range(a.repeats):
        for name in order[repeat % len(order) :] + order[: repeat % len(order)]:
            mode, workers = modes[name]
            t = time.perf_counter()
            rows = audit_archives(files, mode, workers, a.native_bin)
            elapsed = time.perf_counter() - t
            if expected is None:
                expected = rows
            elif rows != expected:
                raise AssertionError(f"Native/Python result mismatch: {name}")
            times[name].append(elapsed)
            print(f"{name} {repeat + 1}: {elapsed:.3f}s", flush=True)
    base = statistics.median(times["python_sequential"])
    native = statistics.median(times["cpp_one_thread"])
    total = sum(r["rows"] for r in expected)
    result = {
        "archives": len(expected),
        "rows": total,
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "exact_day_results_equal": True,
        "native_thread_speedup": native / statistics.median(times["cpp_four_threads"]),
        "modes": {
            m: {
                "seconds": ts,
                "median_s": statistics.median(ts),
                "rows_per_second": total / statistics.median(ts),
                "speedup_vs_python_sequential": base / statistics.median(ts),
            }
            for m, ts in times.items()
        },
    }
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
