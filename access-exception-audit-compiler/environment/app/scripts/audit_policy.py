#!/usr/bin/env python3
"""Starter access exception audit compiler (incomplete)."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

UNASSIGNED = "__unassigned__"


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fp:
        return json.load(fp)


def normalize_resource(resource: Any) -> Optional[str]:
    if not isinstance(resource, str):
        return None
    text = resource.strip().lower()
    parts = [p for p in text.split("/") if p]
    return "/".join(parts) if parts else None


def compile_audit(input_dir: Path, output_dir: Path) -> None:
    snapshot = read_json(input_dir / "snapshot.json")
    as_of = snapshot.get("as_of", "")
    snapshot_id = snapshot.get("snapshot_id", "unknown")

    policies = {
        normalize_resource(p.get("resource")): p
        for p in read_json(input_dir / "policies.json").get("policies", [])
        if normalize_resource(p.get("resource"))
    }
    grants = read_json(input_dir / "grants.json").get("grants", [])

    violations: List[Dict[str, str]] = []
    for grant in grants:
        resource = normalize_resource(grant.get("resource"))
        policy = policies.get(resource)
        if not policy:
            continue
        owner = policy.get("owner") or UNASSIGNED
        required = policy.get("required_role")
        role = grant.get("role")
        if required and role and role != required:
            violations.append(
                {
                    "grant_id": grant.get("grant_id", ""),
                    "user_id": grant.get("user_id", ""),
                    "resource": resource or "",
                    "violation_type": "ROLE_VIOLATION",
                    "owner": owner,
                    "details": f"role={role} required={required}",
                }
            )

    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "violations.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(["grant_id", "user_id", "resource", "violation_type", "owner", "details"])
        for row in violations:
            writer.writerow(
                [
                    row["grant_id"],
                    row["user_id"],
                    row["resource"],
                    row["violation_type"],
                    row["owner"],
                    row["details"],
                ]
            )

    summary = {
        "as_of": as_of,
        "snapshot_id": snapshot_id,
        "active_grants": len(grants),
        "active_exceptions": 0,
        "violations": len(violations),
        "pending_reviews": 0,
        "malformed_records": 0,
        "alerts": len(violations),
    }
    with open(output_dir / "summary.json", "w", encoding="utf-8", newline="\n") as fp:
        json.dump(summary, fp, indent=2)
        fp.write("\n")

    alerts = [f"ALERT|{v['violation_type']}|{v['user_id']}|{v['resource']}|{v['details']}" for v in violations]
    with open(output_dir / "alerts.txt", "w", encoding="utf-8", newline="\n") as fp:
        fp.write("\n".join(alerts) + ("\n" if alerts else ""))

    with open(output_dir / "exception_register.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(
            ["exception_id", "user_id", "resource", "ticket_id", "approved_at", "expires_at", "waives", "winner"]
        )

    with open(output_dir / "owner_summary.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(["owner", "violations", "pending_reviews", "alerts"])
        if violations:
            owner = violations[0]["owner"]
            writer.writerow([owner, len(violations), 0, len(violations)])

    with open(output_dir / "pending_reviews.json", "w", encoding="utf-8", newline="\n") as fp:
        json.dump([], fp, indent=2)
        fp.write("\n")

    with open(output_dir / "review_queue.txt", "w", encoding="utf-8", newline="\n") as fp:
        fp.write("")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compile access exception audit reports")
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    compile_audit(args.input_dir, args.output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
