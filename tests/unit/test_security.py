"""Bounded defensive regression tests, no live database or network."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from scripts.security import csv_safe, db_failure, literal_contains  # noqa: E402


class SecurityTests(unittest.TestCase):
    def test_literal_contains(self):
        self.assertEqual(literal_contains("A_100%!"), "%A!_100!%!!%")
        self.assertEqual(literal_contains("O'Reilly"), "%O'Reilly%")
        self.assertEqual(literal_contains("a" * 256), "%" + "a" * 256 + "%")
        with self.assertRaises(ValueError):
            literal_contains("a" * 257)

    def test_csv_formula_hygiene(self):
        for text in ("=1+1", " +1", "-1", "@text", "\rtext", "\ttext", "＝1"):
            with self.subTest(text=text):
                self.assertEqual(csv_safe(text), "'" + text)
        self.assertEqual(csv_safe(Decimal("-1.25")), Decimal("-1.25"))
        self.assertEqual(csv_safe("Flash Cab"), "Flash Cab")
        self.assertIsNone(csv_safe(None))

    def test_db_failure_omits_raw_input(self):
        class Failure(Exception):
            pgcode = "22001"
        with self.assertLogs("taxi.security", level="WARNING") as output:
            db_failure("gui_query", Failure("test-secret\nforged-event"))
        line = output.records[0].getMessage()
        self.assertNotIn("test-secret", line)
        self.assertNotIn("\n", line)
        self.assertEqual(json.loads(line)["sqlstate"], "22001")

    def test_project_sql_uses_quoted_psql_values(self):
        # Numeric casts plus psql's literal quoting are required even when
        # run_sql.sh is invoked directly, not just via validated helper commands.
        for folder in ("helper", "queries"):
            for path in (ROOT / folder).rglob("*.sql"):
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.lstrip().startswith(("--", "\\")):
                        continue
                    self.assertIsNone(
                        re.search(r"(?<!:):(?:arg[0-9]+|company_id|driver_id)\b", line),
                        f"unquoted psql substitution in {path.name}",
                    )

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "requires POSIX bash")
    def test_shell_blocks_multiline_before_psql(self):
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "psql"
            sentinel = Path(tmp) / "called"
            executable.write_text('#!/bin/sh\ntouch "$TAXI_TEST_SENTINEL"\n', encoding="utf-8")
            executable.chmod(0o700)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                       TAXI_TEST_SENTINEL=str(sentinel))
            result = subprocess.run(
                ["bash", str(ROOT / "help.sh"), "find-company", "one\ntwo"],
                env=env, capture_output=True, timeout=15, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(sentinel.exists())


if __name__ == "__main__":
    unittest.main()
