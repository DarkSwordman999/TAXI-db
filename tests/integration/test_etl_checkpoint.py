"""Integration test against an isolated PostgreSQL database and real repo files."""
import gzip
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "parser"))
import load_rides  # noqa: E402
from audit_archives import audit_archives  # noqa: E402


class CheckpointTest(unittest.TestCase):
    def test_partial_failure_resume_replay_and_force_repair(self):
        name = "taxi_etl_test_" + uuid.uuid4().hex[:12]
        admin = psycopg2.connect(**{**load_rides.DB_CONFIG, "dbname": "postgres"})
        self.addCleanup(admin.close)
        admin.autocommit = True
        with admin.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{name}"')

        def cleanup():
            with admin.cursor() as cur:
                cur.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        self.addCleanup(cleanup)
        conn = psycopg2.connect(**{**load_rides.DB_CONFIG, "dbname": name})
        self.addCleanup(conn.close)
        subprocess.run(["psql", "-X", "-w", "-v", "ON_ERROR_STOP=1", "-d", name,
                        "-f", "setup/rebuild_database.sql"], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        first, second = sorted(load_rides.RIDES_DIR.glob("*/*.csv.gz"))[:2]
        with tempfile.TemporaryDirectory() as tmp:
            corrupt = Path(tmp) / second.name
            with gzip.open(corrupt, "wt", encoding="utf-8") as f:
                f.write("wrong,header\n1,2\n")
            with self.assertRaisesRegex(ValueError, "unexpected CSV header"):
                load_rides.load_files(conn, [first, corrupt])
        with conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM ПОЕЗДКИ")
            count = cur.fetchone()[0]
            self.assertGreater(count, 0)
            cur.execute("SELECT COUNT(*) FROM taxi_import_files")
            self.assertEqual(cur.fetchone()[0], 1)
        prepared = {r["day"]: r for r in audit_archives([first, second], "processes", 2)}
        if os.environ.get("TAXI_NATIVE_AUDIT"):
            native = {r["day"]: r for r in audit_archives([first, second], "native", 2, os.environ["TAXI_NATIVE_AUDIT"])}
            self.assertEqual(prepared, native)
            prepared = native
        read, inserted, skipped = load_rides.load_files(conn, [first, second], prepared=prepared)
        self.assertEqual((read, skipped), (1, 1))
        self.assertGreater(inserted, 0)
        self.assertEqual(load_rides.load_files(conn, [first, second], prepared=prepared), (0, 0, 2))
        stale = {key: dict(value) for key, value in prepared.items()}
        stale[load_rides.file_day(first)]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "archive changed since preflight"):
            load_rides.load_files(conn, [first, second], prepared=stale)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM taxi_import_files")
            self.assertEqual(cur.fetchone()[0], 2)
            cur.execute("SELECT COUNT(*) FROM ПОЕЗДКИ")
            full = cur.fetchone()[0]
            cur.execute("DELETE FROM ПОЕЗДКИ WHERE код_поездки=(SELECT min(код_поездки) FROM ПОЕЗДКИ)")
        read, inserted, skipped = load_rides.load_files(conn, [first, second], force=True)
        self.assertEqual((read, inserted, skipped), (2, 1, 0))
        with conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM ПОЕЗДКИ")
            self.assertEqual(cur.fetchone()[0], full)

        # Provision roles only in the freshly created disposable database.
        # Keep role creation and grants in a transaction and roll them back,
        # since PostgreSQL roles are cluster-wide.
        suffix = uuid.uuid4().hex[:8]
        role_sql = (ROOT / "setup/security_roles.sql").read_text(encoding="utf-8")
        role_sql = role_sql.replace("BEGIN;\n", "", 1).replace("COMMIT;\n", "")
        for role in ("taxi_reader", "taxi_editor", "taxi_etl"):
            role_sql = role_sql.replace(role, role + "_" + suffix)
        try:
            with conn.cursor() as cur:
                cur.execute(role_sql)
                cur.execute("""
                    SELECT has_table_privilege(%s, 'public.ПОЕЗДКИ', 'SELECT'),
                           has_table_privilege(%s, 'public.ПОЕЗДКИ', 'INSERT'),
                           has_table_privilege(%s, 'public.ПОЕЗДКИ', 'INSERT'),
                           has_table_privilege(%s, 'public.taxi_import_files', 'INSERT'),
                           has_table_privilege(%s, 'public.taxi_import_files', 'DELETE'),
                           has_schema_privilege(%s, 'public', 'CREATE')
                """, ("taxi_reader_"+suffix, "taxi_reader_"+suffix,
                        "taxi_editor_"+suffix, "taxi_etl_"+suffix,
                        "taxi_etl_"+suffix, "taxi_etl_"+suffix))
                self.assertEqual(cur.fetchone(), (True, False, True, True, False, False))
        finally:
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
