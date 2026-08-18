"""Hidden verifier tests for access exception audit compiler."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
APP_ROOT = Path("/app")


def run_compile(dataset: Path, output_dir: Path, use_module: bool = False) -> subprocess.CompletedProcess[str]:
    if use_module:
        cmd = [
            sys.executable,
            "-m",
            "scripts.audit_policy",
            "--input-dir",
            str(dataset),
            "--output-dir",
            str(output_dir),
        ]
        return subprocess.run(cmd, capture_output=True, text=True)
    script = Path("/app/scripts/audit_policy.py")
    cmd = [
        sys.executable,
        str(script),
        "--input-dir",
        str(dataset),
        "--output-dir",
        str(output_dir),
    ]
    return subprocess.run(cmd, capture_output=True, text=True)


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp))


class AuditPolicyHiddenTests(unittest.TestCase):
    def compile_fixture(self, name: str, use_module: bool = False) -> Path:
        dataset = FIXTURES / name
        tmp = tempfile.mkdtemp(prefix=f"audit-{name}-")
        out = Path(tmp)
        proc = run_compile(dataset, out, use_module=use_module)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        return out

    def test_waiver_and_prod_no_violations(self) -> None:
        out = self.compile_fixture("waiver_and_prod")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["violations"], 0)
        self.assertEqual(summary["active_exceptions"], 1)
        violations = read_csv_rows(out / "violations.csv")
        self.assertEqual(violations, [])

    def test_duplicate_exception_winner(self) -> None:
        out = self.compile_fixture("duplicate_exceptions")
        rows = read_csv_rows(out / "exception_register.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["exception_id"], "EX-B")
        self.assertEqual(rows[0]["winner"], "true")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["violations"], 0)

    def test_audit_log_reconcile_prod_and_revoke(self) -> None:
        out = self.compile_fixture("audit_reconcile")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["violations"], 0)
        self.assertEqual(summary["active_exceptions"], 0)
        rows = read_csv_rows(out / "exception_register.csv")
        self.assertEqual(rows, [])

    def test_malformed_records_and_pending(self) -> None:
        out = self.compile_fixture("malformed_mixed")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(summary["malformed_records"], 4)
        self.assertGreaterEqual(summary["pending_reviews"], 4)
        pending = json.loads((out / "pending_reviews.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pending), summary["pending_reviews"])
        queue = (out / "review_queue.txt").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(queue), len(pending))
        violations = read_csv_rows(out / "violations.csv")
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0]["violation_type"], "ROLE_VIOLATION")

    def test_active_grant_windows(self) -> None:
        out = self.compile_fixture("active_windows")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["active_grants"], 1)
        self.assertEqual(summary["active_exceptions"], 0)
        violations = read_csv_rows(out / "violations.csv")
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0]["grant_id"], "G-500B")

    def test_unknown_risk_pending_only(self) -> None:
        out = self.compile_fixture("unknown_risk")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["violations"], 0)
        pending = json.loads((out / "pending_reviews.json").read_text(encoding="utf-8"))
        self.assertTrue(any(p["category"] == "unknown_risk_tier" for p in pending))

    def test_owner_summary_matches(self) -> None:
        out = self.compile_fixture("malformed_mixed")
        owners = read_csv_rows(out / "owner_summary.csv")
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        total_v = sum(int(r["violations"]) for r in owners)
        total_p = sum(int(r["pending_reviews"]) for r in owners)
        self.assertEqual(total_v, summary["violations"])
        self.assertEqual(total_p, summary["pending_reviews"])

    def test_exact_violation_ordering(self) -> None:
        out = self.compile_fixture("malformed_mixed")
        text = (out / "violations.csv").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("grant_id,user_id,resource,violation_type,owner,details\n"))
        violations = read_csv_rows(out / "violations.csv")
        keys = [(v["resource"], v["user_id"], v["violation_type"], v["grant_id"]) for v in violations]
        self.assertEqual(keys, sorted(keys))

    def test_alerts_match_violations(self) -> None:
        out = self.compile_fixture("malformed_mixed")
        violations = read_csv_rows(out / "violations.csv")
        alerts = (out / "alerts.txt").read_text(encoding="utf-8").strip().splitlines()
        expected = sorted(
            f"ALERT|{v['violation_type']}|{v['user_id']}|{v['resource']}|{v['details']}" for v in violations
        )
        self.assertEqual(alerts, expected)

    def test_summary_json_key_order(self) -> None:
        out = self.compile_fixture("waiver_and_prod")
        raw = (out / "summary.json").read_text(encoding="utf-8")
        keys = [
            "as_of",
            "snapshot_id",
            "active_grants",
            "active_exceptions",
            "violations",
            "pending_reviews",
            "malformed_records",
            "alerts",
        ]
        pos = [raw.index(f'"{k}"') for k in keys]
        self.assertEqual(pos, sorted(pos))

    def test_module_execution_path(self) -> None:
        out = self.compile_fixture("waiver_and_prod", use_module=True)
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["snapshot_id"], "waiver-001")

    def test_unassigned_owner(self) -> None:
        out = self.compile_fixture("duplicate_exceptions")
        rows = read_csv_rows(out / "exception_register.csv")
        self.assertEqual(rows[0]["resource"], "db/prod/analytics")


if __name__ == "__main__":
    unittest.main()
