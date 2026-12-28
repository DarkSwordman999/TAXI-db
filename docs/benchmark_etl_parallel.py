"""Benchmark the same real archived Chicago rides; compare every result, not only totals."""

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parser.audit_archives import audit_archives, RIDES_DIR


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=RIDES_DIR)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError("Refuse to overwrite benchmark")
    paths = sorted(a.root.glob("*/*.csv.gz"))
    if not paths:
        raise ValueError("No actual archives")
    timings = {m: [] for m in ["sequential", "threads", "processes"]}
    modes = list(timings)
    expected = None
    for repeat in range(a.repeats):
        for mode in modes[repeat % 3 :] + modes[: repeat % 3]:
            start = time.perf_counter()
            rows = audit_archives(paths, mode, a.workers)
            elapsed = time.perf_counter() - start
            if expected is None:
                expected = rows
            elif rows != expected:
                raise AssertionError(f"ETL results differ: {mode}")
            timings[mode].append(elapsed)
            print(f"{mode} {repeat + 1}: {elapsed:.3f}s", flush=True)
    base = statistics.median(timings["sequential"])
    total = sum(r["rows"] for r in expected)
    result = {
        "archives": len(expected),
        "rows": total,
        "workers": a.workers,
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "exact_day_results_equal": True,
        "days": expected,
        "modes": {
            m: {
                "seconds": ts,
                "median_s": statistics.median(ts),
                "rows_per_second": total / statistics.median(ts),
                "speedup": base / statistics.median(ts),
            }
            for m, ts in timings.items()
        },
    }
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
