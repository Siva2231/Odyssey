#!/usr/bin/env python3
"""Compile offline policy snapshots into deterministic audit reports."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

TICKET_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{3,}$")
UNASSIGNED = "__unassigned__"
WAIVE_KEYS = ("role", "duration", "production_approval")


def parse_ts(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def fmt_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_resource(resource: Any) -> Optional[str]:
    if not isinstance(resource, str):
        return None
    text = resource.strip().lower()
    if not text:
        return None
    parts = [p for p in text.split("/") if p]
    if not parts:
        return None
    return "/".join(parts)


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fp:
        return json.load(fp)


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(content)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fp:
        json.dump(data, fp, indent=2, sort_keys=False)
        fp.write("\n")


@dataclass
class PendingReview:
    review_id: str
    category: str
    subject: str
    detail: str

    def queue_line(self) -> str:
        return f"REVIEW|{self.review_id}|{self.category}|{self.subject}|{self.detail}"

    def as_dict(self) -> Dict[str, str]:
        return {
            "review_id": self.review_id,
            "category": self.category,
            "subject": self.subject,
            "detail": self.detail,
        }


@dataclass
class Violation:
    grant_id: str
    user_id: str
    resource: str
    violation_type: str
    owner: str
    details: str

    def alert_line(self) -> str:
        return f"ALERT|{self.violation_type}|{self.user_id}|{self.resource}|{self.details}"


@dataclass
class AuditState:
    as_of: datetime
    snapshot_id: str
    malformed_records: int = 0
    pending: List[PendingReview] = field(default_factory=list)
    violations: List[Violation] = field(default_factory=list)
    active_exception_count: int = 0
    active_grant_count: int = 0
    review_seq: int = 0

    def add_pending(self, category: str, subject: str, detail: str) -> None:
        self.review_seq += 1
        self.pending.append(
            PendingReview(
                review_id=f"PR-{self.review_seq:04d}",
                category=category,
                subject=subject,
                detail=detail,
            )
        )

    def mark_malformed(self, category: str, subject: str, detail: str) -> None:
        self.malformed_records += 1
        self.add_pending(category, subject, detail)


def load_snapshot(input_dir: Path, state: AuditState) -> None:
    data = read_json(input_dir / "snapshot.json")
    if not isinstance(data, dict):
        state.mark_malformed("snapshot", "snapshot.json", "root must be object")
        return
    as_of = parse_ts(data.get("as_of"))
    if as_of is None:
        state.mark_malformed("snapshot", "snapshot.json", "invalid as_of")
        as_of = datetime(1970, 1, 1, tzinfo=timezone.utc)
    state.as_of = as_of
    snap_id = data.get("snapshot_id")
    state.snapshot_id = snap_id if isinstance(snap_id, str) and snap_id else "unknown"


def index_users(data: Any, state: AuditState) -> Dict[str, Dict[str, Any]]:
    users: Dict[str, Dict[str, Any]] = {}
    if not isinstance(data, dict) or not isinstance(data.get("users"), list):
        state.mark_malformed("users", "users.json", "users must be list")
        return users
    for idx, row in enumerate(data["users"]):
        if not isinstance(row, dict):
            state.mark_malformed("users", f"users[{idx}]", "record must be object")
            continue
        uid = row.get("user_id")
        if not isinstance(uid, str) or not uid.strip():
            state.mark_malformed("users", f"users[{idx}]", "missing user_id")
            continue
        users[uid] = row
    return users


def index_policies(data: Any, state: AuditState) -> Dict[str, Dict[str, Any]]:
    policies: Dict[str, Dict[str, Any]] = {}
    if not isinstance(data, dict) or not isinstance(data.get("policies"), list):
        state.mark_malformed("policies", "policies.json", "policies must be list")
        return policies
    for idx, row in enumerate(data["policies"]):
        if not isinstance(row, dict):
            state.mark_malformed("policies", f"policies[{idx}]", "record must be object")
            continue
        resource = normalize_resource(row.get("resource"))
        if resource is None:
            state.mark_malformed("policies", f"policies[{idx}]", "invalid resource")
            continue
        policies[resource] = row
    return policies


def owner_from_policy(policy: Dict[str, Any]) -> str:
    owner = policy.get("owner")
    if isinstance(owner, str) and owner.strip():
        return owner.strip()
    return UNASSIGNED


def is_active_window(start: Optional[datetime], end: Optional[datetime], as_of: datetime) -> bool:
    if start is None:
        return False
    if start > as_of:
        return False
    if end is not None and end <= as_of:
        return False
    return True


def valid_ticket(ticket_id: Any) -> bool:
    if not isinstance(ticket_id, str):
        return False
    ticket = ticket_id.strip()
    if not ticket:
        return False
    return bool(TICKET_RE.match(ticket))


def parse_grant(row: Any, idx: int, state: AuditState) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        state.mark_malformed("grants", f"grants[{idx}]", "record must be object")
        return None
    grant_id = row.get("grant_id")
    user_id = row.get("user_id")
    resource = normalize_resource(row.get("resource"))
    granted_at = parse_ts(row.get("granted_at"))
    expires_at = parse_ts(row.get("expires_at"))
    role = row.get("role")
    if not isinstance(grant_id, str) or not grant_id.strip():
        state.mark_malformed("grants", f"grants[{idx}]", "missing grant_id")
        return None
    if not isinstance(user_id, str) or not user_id.strip():
        state.mark_malformed("grants", f"grants[{idx}]", "missing user_id")
        return None
    if resource is None:
        state.mark_malformed("grants", f"grants[{idx}]", "invalid resource")
        return None
    if granted_at is None:
        state.mark_malformed("grants", f"grants[{idx}]", "invalid granted_at")
        return None
    if row.get("expires_at") not in (None, "") and expires_at is None:
        state.mark_malformed("grants", f"grants[{idx}]", "invalid expires_at")
        return None
    if not isinstance(role, str) or not role.strip():
        state.mark_malformed("grants", f"grants[{idx}]", "missing role")
        return None
    return {
        "grant_id": grant_id.strip(),
        "user_id": user_id.strip(),
        "resource": resource,
        "granted_at": granted_at,
        "expires_at": expires_at,
        "role": role.strip(),
    }


def parse_exception(row: Any, idx: int, state: AuditState) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "record must be object")
        return None
    exc_id = row.get("exception_id")
    user_id = row.get("user_id")
    resource = normalize_resource(row.get("resource"))
    ticket_id = row.get("ticket_id")
    approved_at = parse_ts(row.get("approved_at"))
    expires_at = parse_ts(row.get("expires_at"))
    revoked_at = parse_ts(row.get("revoked_at"))
    waives = row.get("waives")
    if not isinstance(exc_id, str) or not exc_id.strip():
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "missing exception_id")
        return None
    if not isinstance(user_id, str) or not user_id.strip():
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "missing user_id")
        return None
    if resource is None:
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "invalid resource")
        return None
    if approved_at is None:
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "invalid approved_at")
        return None
    if row.get("expires_at") not in (None, "") and expires_at is None:
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "invalid expires_at")
        return None
    if row.get("revoked_at") not in (None, "") and revoked_at is None:
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "invalid revoked_at")
        return None
    waive_set: Set[str] = set()
    if waives is None:
        waive_set = set()
    elif not isinstance(waives, list):
        state.mark_malformed("exceptions", f"exceptions[{idx}]", "waives must be list")
        waive_set = set()
    else:
        for w in waives:
            if isinstance(w, str) and w in WAIVE_KEYS:
                waive_set.add(w)
    return {
        "exception_id": exc_id.strip(),
        "user_id": user_id.strip(),
        "resource": resource,
        "ticket_id": ticket_id,
        "approved_at": approved_at,
        "expires_at": expires_at,
        "revoked_at": revoked_at,
        "waives": waive_set,
    }


def parse_deployment(row: Any, idx: int, state: AuditState) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        state.mark_malformed("deployments", f"deployments[{idx}]", "record must be object")
        return None
    dep_id = row.get("deployment_id")
    resource = normalize_resource(row.get("resource"))
    approved_by = row.get("approved_by")
    deployed_at = parse_ts(row.get("deployed_at"))
    if not isinstance(dep_id, str) or not dep_id.strip():
        state.mark_malformed("deployments", f"deployments[{idx}]", "missing deployment_id")
        return None
    if resource is None:
        state.mark_malformed("deployments", f"deployments[{idx}]", "invalid resource")
        return None
    if deployed_at is None:
        state.mark_malformed("deployments", f"deployments[{idx}]", "invalid deployed_at")
        return None
    approver = approved_by.strip() if isinstance(approved_by, str) else ""
    return {
        "deployment_id": dep_id.strip(),
        "resource": resource,
        "approved_by": approver,
        "deployed_at": deployed_at,
    }


def parse_log(row: Any, idx: int, state: AuditState) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict):
        state.mark_malformed("audit_logs", f"events[{idx}]", "record must be object")
        return None
    event_id = row.get("event_id")
    event_type = row.get("event_type")
    timestamp = parse_ts(row.get("timestamp"))
    if not isinstance(event_id, str) or not event_id.strip():
        state.mark_malformed("audit_logs", f"events[{idx}]", "missing event_id")
        return None
    if not isinstance(event_type, str) or not event_type.strip():
        state.mark_malformed("audit_logs", f"events[{idx}]", "missing event_type")
        return None
    if timestamp is None:
        state.mark_malformed("audit_logs", f"events[{idx}]", "invalid timestamp")
        return None
    parsed = {
        "event_id": event_id.strip(),
        "event_type": event_type.strip(),
        "timestamp": timestamp,
        "user_id": row.get("user_id"),
        "resource": normalize_resource(row.get("resource")),
        "decision": row.get("decision"),
        "ticket_id": row.get("ticket_id"),
        "approver": row.get("approver"),
    }
    return parsed


def exception_is_active(exc: Dict[str, Any], as_of: datetime) -> bool:
    if not is_active_window(exc["approved_at"], exc["expires_at"], as_of):
        return False
    if exc["revoked_at"] is not None and exc["revoked_at"] <= as_of:
        return False
    if not valid_ticket(exc["ticket_id"]):
        return False
    return True


def choose_exception_winner(candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    return sorted(
        candidates,
        key=lambda e: (e["approved_at"], e["exception_id"]),
        reverse=True,
    )[0]


def reconcile_exception_decisions(
    logs: List[Dict[str, Any]], as_of: datetime, state: AuditState
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in logs:
        if row["event_type"] != "exception_decision":
            continue
        if row["timestamp"] > as_of:
            continue
        uid = row.get("user_id")
        resource = row.get("resource")
        if not isinstance(uid, str) or not uid.strip() or resource is None:
            state.mark_malformed("audit_logs", row["event_id"], "invalid exception_decision fields")
            continue
        key = (uid.strip(), resource)
        grouped.setdefault(key, []).append(row)

    winners: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key, events in grouped.items():
        by_ts: Dict[datetime, List[Dict[str, Any]]] = {}
        for ev in events:
            by_ts.setdefault(ev["timestamp"], []).append(ev)
        latest_ts = max(by_ts.keys())
        bucket = by_ts[latest_ts]
        revoked = [e for e in bucket if isinstance(e.get("decision"), str) and e["decision"].lower() == "revoked"]
        if revoked:
            winner = sorted(revoked, key=lambda e: e["event_id"])[0]
        else:
            winner = sorted(bucket, key=lambda e: e["event_id"])[-1]
        winners[key] = winner
    return winners


def deployment_approvals(
    logs: List[Dict[str, Any]], as_of: datetime, state: AuditState
) -> Dict[str, datetime]:
    approvals: Dict[str, datetime] = {}
    for row in logs:
        if row["event_type"] != "deployment_approval":
            continue
        if row["timestamp"] > as_of:
            continue
        resource = row.get("resource")
        if resource is None:
            state.mark_malformed("audit_logs", row["event_id"], "invalid deployment_approval resource")
            continue
        approver = row.get("approver")
        if not isinstance(approver, str) or not approver.strip():
            state.mark_malformed("audit_logs", row["event_id"], "missing approver")
            continue
        prev = approvals.get(resource)
        if prev is None or row["timestamp"] > prev:
            approvals[resource] = row["timestamp"]
    return approvals


def production_approved(
    resource: str,
    deployments: List[Dict[str, Any]],
    log_approvals: Dict[str, datetime],
    as_of: datetime,
) -> bool:
    for dep in deployments:
        if dep["resource"] != resource:
            continue
        if dep["deployed_at"] > as_of:
            continue
        if dep["approved_by"]:
            return True
    if resource in log_approvals:
        return True
    return False


def grant_duration_hours(grant: Dict[str, Any], as_of: datetime) -> float:
    end = grant["expires_at"] if grant["expires_at"] is not None else as_of
    seconds = (end - grant["granted_at"]).total_seconds()
    return max(0.0, seconds / 3600.0)


def compile_audit(input_dir: Path, output_dir: Path) -> None:
    state = AuditState(
        as_of=datetime(1970, 1, 1, tzinfo=timezone.utc),
        snapshot_id="unknown",
    )
    load_snapshot(input_dir, state)
    as_of = state.as_of

    users = index_users(read_json(input_dir / "users.json"), state)
    policies = index_policies(read_json(input_dir / "policies.json"), state)

    grants_raw = read_json(input_dir / "grants.json")
    grants: List[Dict[str, Any]] = []
    if isinstance(grants_raw, dict) and isinstance(grants_raw.get("grants"), list):
        for idx, row in enumerate(grants_raw["grants"]):
            parsed = parse_grant(row, idx, state)
            if parsed is not None:
                grants.append(parsed)
    else:
        state.mark_malformed("grants", "grants.json", "grants must be list")

    exceptions_raw = read_json(input_dir / "exceptions.json")
    exceptions: List[Dict[str, Any]] = []
    if isinstance(exceptions_raw, dict) and isinstance(exceptions_raw.get("exceptions"), list):
        for idx, row in enumerate(exceptions_raw["exceptions"]):
            parsed = parse_exception(row, idx, state)
            if parsed is not None:
                exceptions.append(parsed)
    else:
        state.mark_malformed("exceptions", "exceptions.json", "exceptions must be list")

    deployments_raw = read_json(input_dir / "deployments.json")
    deployments: List[Dict[str, Any]] = []
    if isinstance(deployments_raw, dict) and isinstance(deployments_raw.get("deployments"), list):
        for idx, row in enumerate(deployments_raw["deployments"]):
            parsed = parse_deployment(row, idx, state)
            if parsed is not None:
                deployments.append(parsed)
    else:
        state.mark_malformed("deployments", "deployments.json", "deployments must be list")

    logs_raw = read_json(input_dir / "audit_logs.json")
    logs: List[Dict[str, Any]] = []
    if isinstance(logs_raw, dict) and isinstance(logs_raw.get("events"), list):
        for idx, row in enumerate(logs_raw["events"]):
            parsed = parse_log(row, idx, state)
            if parsed is not None:
                logs.append(parsed)
    else:
        state.mark_malformed("audit_logs", "audit_logs.json", "events must be list")

    log_decisions = reconcile_exception_decisions(logs, as_of, state)
    log_dep_approvals = deployment_approvals(logs, as_of, state)

    active_exceptions_by_key: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for exc in exceptions:
        if not exception_is_active(exc, as_of):
            continue
        key = (exc["user_id"], exc["resource"])
        active_exceptions_by_key.setdefault(key, []).append(exc)

    winners: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key, group in active_exceptions_by_key.items():
        winner = choose_exception_winner(group)
        decision = log_decisions.get(key)
        if decision is not None:
            dec = decision.get("decision")
            if isinstance(dec, str) and dec.lower() == "revoked":
                continue
        winners[key] = winner

    state.active_exception_count = len(winners)

    active_grants = [g for g in grants if is_active_window(g["granted_at"], g["expires_at"], as_of)]
    state.active_grant_count = len(active_grants)

    for grant in active_grants:
        policy = policies.get(grant["resource"])
        if policy is None:
            state.add_pending(
                "unknown_policy",
                grant["resource"],
                f"no policy for grant {grant['grant_id']}",
            )
            continue

        owner = owner_from_policy(policy)
        risk = policy.get("risk_tier")
        if not isinstance(risk, str) or not risk.strip():
            state.add_pending(
                "unknown_risk_tier",
                grant["resource"],
                f"policy missing risk tier for grant {grant['grant_id']}",
            )
        elif risk.strip().lower() == "unknown":
            state.add_pending(
                "unknown_risk_tier",
                grant["resource"],
                f"unknown risk tier for grant {grant['grant_id']}",
            )

        exc = winners.get((grant["user_id"], grant["resource"]))
        waives = exc["waives"] if exc is not None else set()

        required_role = policy.get("required_role")
        if isinstance(required_role, str) and required_role.strip():
            if grant["role"] != required_role.strip() and "role" not in waives:
                state.violations.append(
                    Violation(
                        grant_id=grant["grant_id"],
                        user_id=grant["user_id"],
                        resource=grant["resource"],
                        violation_type="ROLE_VIOLATION",
                        owner=owner,
                        details=f"role={grant['role']} required={required_role.strip()}",
                    )
                )

        max_hours = policy.get("max_duration_hours")
        if isinstance(max_hours, (int, float)) and max_hours >= 0:
            hours = grant_duration_hours(grant, as_of)
            if hours > float(max_hours) and "duration" not in waives:
                state.violations.append(
                    Violation(
                        grant_id=grant["grant_id"],
                        user_id=grant["user_id"],
                        resource=grant["resource"],
                        violation_type="DURATION_VIOLATION",
                        owner=owner,
                        details=f"hours={hours:.2f} max={float(max_hours):.2f}",
                    )
                )

        requires_prod = policy.get("requires_production_approval")
        if requires_prod is True:
            if "production_approval" not in waives:
                if not production_approved(grant["resource"], deployments, log_dep_approvals, as_of):
                    state.violations.append(
                        Violation(
                            grant_id=grant["grant_id"],
                            user_id=grant["user_id"],
                            resource=grant["resource"],
                            violation_type="PRODUCTION_APPROVAL_VIOLATION",
                            owner=owner,
                            details="missing production approval",
                        )
                    )

    state.violations.sort(key=lambda v: (v.resource, v.user_id, v.violation_type, v.grant_id))
    state.pending.sort(key=lambda p: (p.review_id, p.category, p.subject, p.detail))

    owner_violations: Dict[str, int] = {}
    owner_pending: Dict[str, int] = {}
    owner_alerts: Dict[str, int] = {}

    for v in state.violations:
        owner_violations[v.owner] = owner_violations.get(v.owner, 0) + 1
        owner_alerts[v.owner] = owner_alerts.get(v.owner, 0) + 1

    for p in state.pending:
        subject = p.subject
        policy = policies.get(normalize_resource(subject) or "")
        owner = owner_from_policy(policy) if policy else UNASSIGNED
        owner_pending[owner] = owner_pending.get(owner, 0) + 1

    owner_rows = sorted(set(owner_violations) | set(owner_pending) | set(owner_alerts))
    if not owner_rows and (state.violations or state.pending):
        owner_rows = [UNASSIGNED]

    output_dir.mkdir(parents=True, exist_ok=True)

    with open(output_dir / "violations.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(["grant_id", "user_id", "resource", "violation_type", "owner", "details"])
        for v in state.violations:
            writer.writerow([v.grant_id, v.user_id, v.resource, v.violation_type, v.owner, v.details])

    summary = {
        "as_of": fmt_ts(state.as_of),
        "snapshot_id": state.snapshot_id,
        "active_grants": state.active_grant_count,
        "active_exceptions": state.active_exception_count,
        "violations": len(state.violations),
        "pending_reviews": len(state.pending),
        "malformed_records": state.malformed_records,
        "alerts": len(state.violations),
    }
    write_json(output_dir / "summary.json", summary)

    alerts = sorted({v.alert_line() for v in state.violations})
    write_text(output_dir / "alerts.txt", "\n".join(alerts) + ("\n" if alerts else ""))

    with open(output_dir / "exception_register.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(
            ["exception_id", "user_id", "resource", "ticket_id", "approved_at", "expires_at", "waives", "winner"]
        )
        register_rows = sorted(
            winners.values(),
            key=lambda e: (e["resource"], e["user_id"], e["exception_id"]),
        )
        for exc in register_rows:
            expires = fmt_ts(exc["expires_at"]) if exc["expires_at"] else ""
            waives = ",".join(sorted(exc["waives"]))
            writer.writerow(
                [
                    exc["exception_id"],
                    exc["user_id"],
                    exc["resource"],
                    exc["ticket_id"],
                    fmt_ts(exc["approved_at"]),
                    expires,
                    waives,
                    "true",
                ]
            )

    with open(output_dir / "owner_summary.csv", "w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(["owner", "violations", "pending_reviews", "alerts"])
        for owner in sorted(owner_rows):
            writer.writerow(
                [
                    owner,
                    owner_violations.get(owner, 0),
                    owner_pending.get(owner, 0),
                    owner_alerts.get(owner, 0),
                ]
            )

    write_json(output_dir / "pending_reviews.json", [p.as_dict() for p in state.pending])

    queue_lines = sorted(p.queue_line() for p in state.pending)
    write_text(output_dir / "review_queue.txt", "\n".join(queue_lines) + ("\n" if queue_lines else ""))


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
