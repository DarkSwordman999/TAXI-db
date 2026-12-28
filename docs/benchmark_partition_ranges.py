#!/usr/bin/env python3
"""Heap, BRIN, B-tree and monthly range partitions; actual rows, temporary copies only."""

from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
import platform
import statistics
import time
from pathlib import Path

import psycopg2
from psycopg2 import sql


def next_month(d):
    return date(d.year + (d.month == 12), 1 if d.month == 12 else d.month + 1, 1)


def measure(cur, table, start, end, repeats, expected):
    query = sql.SQL(
        "SELECT count(*),sum(стоимость) FROM {} WHERE дата >= %s AND дата < %s"
    ).format(sql.Identifier(table))
    cur.execute(query, (start, end))
    if cur.fetchone() != expected:
        raise AssertionError(f"Different aggregate: {table}, {start}, {end}")
    times, plans = [], []

    def collect(plan):
        yield (
            plan.get("Node Type", ""),
            plan.get("Relation Name", ""),
            plan.get("Index Name", ""),
        )
        for child in plan.get("Plans", []):
            yield from collect(child)

    for i in range(repeats + 1):
        cur.execute(
            sql.SQL("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ") + query, (start, end)
        )
        data = cur.fetchone()[0][0]
        if i:
            times.append(data["Execution Time"])
            plans.append(data["Plan"])
    nodes = list(collect(plans[-1]))
    return {
        "median_ms": round(statistics.median(times), 3),
        "min_ms": min(times),
        "max_ms": max(times),
        "runs_ms": times,
        "nodes": nodes,
        "relations_scanned": sorted(
            {r for _, r, _ in nodes if r.startswith("bench_part_")}
        ),
    }


def run(database, repeats):
    result = {
        "server": None,
        "platform": platform.platform(),
        "repeats": repeats,
        "cases": {},
        "storage_bytes": {},
        "build_ms": {},
    }
    with psycopg2.connect(dbname=database) as conn:
        with conn.cursor() as cur:
            cur.execute("SHOW server_version")
            result["server"] = cur.fetchone()[0]
            cur.execute(
                "SELECT count(*), min(дата)::date,max(дата)::date FROM public.ПОЕЗДКИ"
            )
            count, first, last = cur.fetchone()
            if not count:
                raise ValueError("No source rides")
            result.update(
                rows=count, first_day=first.isoformat(), last_day=last.isoformat()
            )
            begin = date(first.year, first.month, 1)
            end = next_month(date(last.year, last.month, 1))
            middle = first + (last - first) // 2
            ranges = {
                "day": (middle, middle + timedelta(days=1)),
                "month": (
                    date(middle.year, middle.month, 1),
                    next_month(date(middle.year, middle.month, 1)),
                ),
                "90_days": (middle - timedelta(days=45), middle + timedelta(days=45)),
                "all": (begin, end),
            }
            # Original rows and types; no source mutation, copying follows stored order.
            cur.execute(
                "CREATE TEMP TABLE bench_heap ON COMMIT DROP AS SELECT * FROM public.ПОЕЗДКИ"
            )
            cur.execute("ANALYZE bench_heap")
            expected = {}
            for name, (start, stop) in ranges.items():
                cur.execute(
                    "SELECT count(*),sum(стоимость) FROM bench_heap WHERE дата >= %s AND дата < %s",
                    (start, stop),
                )
                expected[name] = cur.fetchone()
                result["cases"][name] = {
                    "start": start.isoformat(),
                    "end_exclusive": stop.isoformat(),
                    "rows": expected[name][0],
                    "revenue": str(expected[name][1]),
                    "variants": {},
                }

            def benchmark(v, table):
                for name, (start, stop) in ranges.items():
                    result["cases"][name]["variants"][v] = measure(
                        cur, table, start, stop, repeats, expected[name]
                    )
                print(v, "all ranges exactly equal", flush=True)

            cur.execute("SELECT pg_total_relation_size('bench_heap')")
            result["storage_bytes"]["heap"] = cur.fetchone()[0]
            benchmark("heap", "bench_heap")
            for variant, definition in (
                ("brin", "USING BRIN(дата) WITH (pages_per_range=64)"),
                ("btree", "USING BTREE(дата)"),
            ):
                start = time.perf_counter()
                cur.execute("CREATE INDEX bench_index ON bench_heap " + definition)
                cur.execute("ANALYZE bench_heap")
                result["build_ms"][variant] = round(
                    (time.perf_counter() - start) * 1000, 3
                )
                cur.execute("SELECT pg_relation_size('bench_index')")
                result["storage_bytes"][variant + "_index"] = cur.fetchone()[0]
                benchmark(variant, "bench_heap")
                cur.execute("DROP INDEX bench_index")
            start = time.perf_counter()
            cur.execute(
                "CREATE TEMP TABLE bench_partitioned (LIKE bench_heap) PARTITION BY RANGE(дата)"
            )
            names = []
            d = begin
            while d < end:
                stop = next_month(d)
                name = f"bench_part_{d:%Y%m}"
                names.append(name)
                cur.execute(
                    sql.SQL(
                        "CREATE TEMP TABLE {} PARTITION OF bench_partitioned FOR VALUES FROM ({}) TO ({})"
                    ).format(sql.Identifier(name), sql.Literal(d), sql.Literal(stop))
                )
                d = stop
            cur.execute("INSERT INTO bench_partitioned SELECT * FROM bench_heap")
            cur.execute("ANALYZE bench_partitioned")
            result["build_ms"]["monthly_partitions"] = round(
                (time.perf_counter() - start) * 1000, 3
            )
            cur.execute("SELECT count(*) FROM bench_partitioned")
            if cur.fetchone()[0] != count:
                raise AssertionError("Partition row count mismatch")

            def size():
                cur.execute(
                    "SELECT coalesce(sum(pg_total_relation_size(relid)),0) FROM pg_partition_tree('bench_partitioned') WHERE isleaf"
                )
                return int(cur.fetchone()[0])

            result["storage_bytes"]["monthly_partitions"] = size()
            result["partitions"] = len(names)
            benchmark("monthly_partitions", "bench_partitioned")
            start = time.perf_counter()
            cur.execute("CREATE INDEX bench_part_idx ON bench_partitioned(дата)")
            cur.execute("ANALYZE bench_partitioned")
            result["build_ms"]["monthly_partitions_btree"] = round(
                (time.perf_counter() - start) * 1000, 3
            )
            result["storage_bytes"]["monthly_partitions_btree"] = size()
            benchmark("monthly_partitions_btree", "bench_partitioned")
            conn.rollback()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", required=True)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    if args.repeats < 3:
        p.error("at least 3 repetitions")
    result = run(args.database, args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
