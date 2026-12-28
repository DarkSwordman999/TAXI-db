"""ETL preflight: fixtures test corruption and equality, not performance."""

import csv
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "parser"))
from audit_archives import audit_archives, audit_one, FIELDS


class ArchiveAuditTest(unittest.TestCase):
    def make(self, root, day, ids):
        path = root / f"{day}.csv.gz"
        with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for id_ in ids:
                w.writerow(
                    {
                        "trip_id": id_,
                        "taxi_id": "a",
                        "trip_start_timestamp": day + "T00:00:00",
                    }
                )
        return path

    def test_all_modes_equivalent(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            paths = [
                self.make(root, "2026-03-01", ["a", "b"]),
                self.make(root, "2026-03-02", ["c"]),
            ]
            expected = audit_archives(paths)
            self.assertEqual(expected, audit_archives(paths, "threads", 2))
            self.assertEqual(expected, audit_archives(paths, "processes", 2))
            self.assertEqual(sum(r["rows"] for r in expected), 3)

    def test_bad_archive(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), "2026-03-01", ["a", "a"])
            with self.assertRaisesRegex(ValueError, "duplicate trip ID"):
                audit_one(path)
            path.write_bytes(b"corrupted")
            with self.assertRaises(OSError):
                audit_one(path)

    def test_guards(self):
        with self.assertRaises(ValueError):
            audit_archives([], workers=9)
        with self.assertRaises(ValueError):
            audit_archives([], mode="unknown")


if __name__ == "__main__":
    unittest.main()
