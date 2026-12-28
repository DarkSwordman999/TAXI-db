"""Bounded parallel ETL preflight: validate immutable daily CSV.gz archives, no DB writes."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import multiprocessing
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date
from pathlib import Path

try:
    from .chicago_fetch import FIELDS, RIDES_DIR
except ImportError:
    from chicago_fetch import FIELDS, RIDES_DIR


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_one(path: Path) -> dict:
    """Independent day: validate schema, IDs, CSV integrity and date; retain no trip IDs."""
    day = date.fromisoformat(path.name.split(".")[0])
    sha = digest_file(path)
    seen = set()
    count = invalid_time = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"{path.name}: unexpected header")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"{path.name}: wrong column count")
            id_ = row["trip_id"]
            if not (1 <= len(id_) <= 16 and 1 <= len(row["taxi_id"]) <= 16):
                raise ValueError(f"{path.name}: invalid ID")
            if id_ in seen:
                raise ValueError(f"{path.name}: duplicate trip ID")
            seen.add(id_)
            if date.fromisoformat(row["trip_start_timestamp"][:10]) != day:
                raise ValueError(f"{path.name}: trip outside source day")
            if (
                row["trip_end_timestamp"]
                and row["trip_end_timestamp"] < row["trip_start_timestamp"]
            ):
                invalid_time += 1
            count += 1
    if not count:
        raise ValueError(f"{path.name}: empty day")
    if digest_file(path) != sha:
        raise ValueError(f"{path.name}: changed during preflight")
    return {
        "day": day.isoformat(),
        "sha256": sha,
        "rows": count,
        "invalid_time": invalid_time,
    }


def audit_archives(paths, mode="sequential", workers=4, native_bin=None):
    paths = sorted(paths)
    if workers < 1 or workers > 8:
        raise ValueError("workers must be between 1 and 8")
    if mode == "sequential":
        rows = list(map(audit_one, paths))
    elif mode == "threads":
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(audit_one, paths))
    elif mode == "processes":
        with ProcessPoolExecutor(
            max_workers=workers, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            rows = list(pool.map(audit_one, paths, chunksize=4))
    elif mode == "native":
        if native_bin is None:
            raise ValueError("native mode requires --native-bin")
        resolved = [str(p.resolve()) for p in paths]
        if any("\n" in p or "\r" in p for p in resolved):
            raise ValueError("unsupported newline in archive path")
        manifest = "\n".join(resolved) + "\n"
        result = subprocess.run(
            [str(Path(native_bin).resolve()), str(workers)],
            input=manifest,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
            timeout=600,
        )
        rows = []
        for line in result.stdout.splitlines():
            day, sha, count, invalid = line.split("\t")
            rows.append(
                {
                    "day": day,
                    "sha256": sha,
                    "rows": int(count),
                    "invalid_time": int(invalid),
                }
            )
        if len(rows) != len(paths):
            raise ValueError("native audit returned incomplete results")
    else:
        raise ValueError("unknown mode")
    if len({r["day"] for r in rows}) != len(rows):
        raise ValueError("Duplicate archive day")
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=RIDES_DIR)
    p.add_argument(
        "--mode",
        choices=("sequential", "threads", "processes", "native"),
        default="sequential",
    )
    p.add_argument("--workers", type=int, default=4)
    p.add_argument(
        "--native-bin",
        type=Path,
        help="optional compiled C++17 archive audit executable",
    )
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError("Refuse to overwrite audit")
    paths = list(a.root.glob("*/*.csv.gz"))
    if not paths:
        raise ValueError("No daily archives")
    t = time.perf_counter()
    rows = audit_archives(paths, a.mode, a.workers, a.native_bin)
    elapsed = time.perf_counter() - t
    result = {
        "mode": a.mode,
        "workers": a.workers,
        "seconds": elapsed,
        "archives": len(rows),
        "rows": sum(r["rows"] for r in rows),
        "days": rows,
    }
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Validated {result['rows']:,} trips across {len(rows)} days, {elapsed:.3f}s")


if __name__ == "__main__":
    main()
