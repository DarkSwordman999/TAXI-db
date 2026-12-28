"""Optional C++17 archive audit tests; compiler executable is supplied by CI."""

import csv
import gzip
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "parser"))
from audit_archives import FIELDS, audit_archives


@unittest.skipUnless(os.environ.get("TAXI_NATIVE_AUDIT"), "native executable not built")
class NativeAuditTest(unittest.TestCase):
    def make(self, root, ids):
        path = root / "2026-03-01.csv.gz"
        with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for id_ in ids:
                w.writerow(
                    {
                        "trip_id": id_,
                        "taxi_id": "a",
                        "trip_start_timestamp": "2026-03-01T10:00:00",
                        "company": 'Mixed, "quoted"\nname',
                    }
                )
        return path

    def test_native_matches_full_python_result(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), ["a", "b"])
            expected = audit_archives([path])
            for workers in (1, 4):
                self.assertEqual(
                    expected,
                    audit_archives(
                        [path], "native", workers, os.environ["TAXI_NATIVE_AUDIT"]
                    ),
                )

    def test_corruption_and_duplicate_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.make(Path(d), ["a", "a"])
            with self.assertRaises(subprocess.CalledProcessError):
                audit_archives([path], "native", 2, os.environ["TAXI_NATIVE_AUDIT"])
            path = self.make(Path(d), ["a"])
            data = path.read_bytes()
            path.write_bytes(data + b"junk")
            with self.assertRaises(subprocess.CalledProcessError):
                audit_archives([path], "native", 2, os.environ["TAXI_NATIVE_AUDIT"])
            path.write_bytes(data[:-8])
            with self.assertRaises(subprocess.CalledProcessError):
                audit_archives([path], "native", 2, os.environ["TAXI_NATIVE_AUDIT"])


if __name__ == "__main__":
    unittest.main()
