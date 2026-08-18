"""Public contract tests for audit_policy (visible to agents)."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = APP_ROOT / "data" / "sample_snapshot"


class PublicContractTests(unittest.TestCase):
    def run_compiler(self, input_dir: Path, output_dir: Path) -> None:
        cmd = [
            sys.executable,
            "-m",
            "scripts.audit_policy",
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(output_dir),
        ]
        proc = subprocess.run(cmd, cwd=str(APP_ROOT), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_cli_writes_required_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.run_compiler(SAMPLE, out)
            required = [
                "violations.csv",
                "summary.json",
                "alerts.txt",
                "exception_register.csv",
                "owner_summary.csv",
                "pending_reviews.json",
                "review_queue.txt",
            ]
            for name in required:
                self.assertTrue((out / name).is_file(), f"missing {name}")

    def test_sample_snapshot_role_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.run_compiler(SAMPLE, out)
            with open(out / "violations.csv", encoding="utf-8", newline="") as fp:
                rows = list(csv.DictReader(fp))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["violation_type"], "ROLE_VIOLATION")
            self.assertEqual(rows[0]["grant_id"], "G-001")

    def test_summary_counts_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.run_compiler(SAMPLE, out)
            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            for key in (
                "as_of",
                "snapshot_id",
                "active_grants",
                "active_exceptions",
                "violations",
                "pending_reviews",
                "malformed_records",
                "alerts",
            ):
                self.assertIn(key, summary)


if __name__ == "__main__":
    unittest.main()
