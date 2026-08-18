# Access Exception Audit Compiler

Finish `/app/scripts/audit_policy.py`, a offline compiler that reads a policy snapshot directory and writes deterministic audit reports.

## CLI

```bash
python3 /app/scripts/audit_policy.py --input-dir <snapshot_dir> --output-dir <report_dir>
python3 -m scripts.audit_policy --input-dir <snapshot_dir> --output-dir <report_dir>
```

Use **Python standard library only**.

## Input files (all required in each snapshot directory)

| File | Purpose |
|------|---------|
| `snapshot.json` | `as_of` timestamp and `snapshot_id` |
| `users.json` | user directory |
| `policies.json` | resource policies |
| `grants.json` | access grants |
| `exceptions.json` | approved exceptions / waivers |
| `deployments.json` | deployment approvals |
| `audit_logs.json` | `events` audit trail |

## Required outputs (exact filenames)

Write all of the following into `--output-dir`:

- `violations.csv`
- `summary.json`
- `alerts.txt`
- `exception_register.csv`
- `owner_summary.csv`
- `pending_reviews.json`
- `review_queue.txt`

## Core rules

1. **Active grants** — a grant is active when `granted_at <= as_of` and (`expires_at` is empty or `expires_at > as_of`).
2. **Active exceptions** — active when approved on/before `as_of`, not expired, not revoked on/before `as_of`, and `ticket_id` matches `^[A-Z0-9][A-Z0-9_-]{3,}$`.
3. **Resource normalization** — lowercase, trim, collapse `/` segments (e.g. `DB/Prod/X` → `db/prod/x`).
4. **Violations** (only for **active** grants with a matching policy):
   - `ROLE_VIOLATION` when grant `role` ≠ policy `required_role` (unless exception waives `role`)
   - `DURATION_VIOLATION` when grant span hours `(expires_at or as_of) - granted_at` exceed `max_duration_hours` (unless exception waives `duration`)
   - `PRODUCTION_APPROVAL_VIOLATION` when policy `requires_production_approval` is true and approval is missing (unless exception waives `production_approval`)
5. **Production approval** is satisfied when any deployment for the resource on/before `as_of` has non-blank `approved_by`, **or** an `deployment_approval` audit event exists for the resource on/before `as_of`.
6. **Exception waivers** — exception `waives` may include `role`, `duration`, `production_approval`.
7. **Duplicate active exceptions** for the same normalized `(user_id, resource)` — winner is latest `approved_at`, then highest `exception_id` lexicographically. Only winners appear in `exception_register.csv` with `winner=true`.
8. **Audit log reconciliation for `exception_decision`** — for each `(user_id, resource)`, latest timestamp wins; if multiple events share the latest timestamp, `revoked` beats `approved`. If the winning decision is `revoked`, the exception does **not** waive violations and is **not** registered.
9. **Owners** — blank/missing policy `owner` becomes `__unassigned__`. `owner_summary.csv` counts must match totals from violations and pending reviews attributed to each owner.
10. **Unknown risk tier** — if policy `risk_tier` is missing or `unknown` (case-insensitive), create a pending review but **do not** create a violation solely for risk.
11. **Malformed records** — invalid grant/exception/deployment/log rows must not crash the compiler. Count each in `summary.json` `malformed_records` and emit a pending review plus `review_queue.txt` line.

## Output formatting (deterministic)

- **violations.csv** header: `grant_id,user_id,resource,violation_type,owner,details`
- Sort violation rows by: `resource`, `user_id`, `violation_type`, `grant_id`
- **alerts.txt** — one line per violation: `ALERT|<violation_type>|<user_id>|<resource>|<details>`, sorted lexicographically
- **exception_register.csv** header: `exception_id,user_id,resource,ticket_id,approved_at,expires_at,waives,winner`
- Sort register rows by: `resource`, `user_id`, `exception_id`
- **owner_summary.csv** header: `owner,violations,pending_reviews,alerts`; sort by `owner`
- **pending_reviews.json** — array of objects `{review_id,category,subject,detail}` sorted by `review_id`
- **review_queue.txt** — lines `REVIEW|<review_id>|<category>|<subject>|<detail>`, sorted lexicographically
- **summary.json** keys in order: `as_of`, `snapshot_id`, `active_grants`, `active_exceptions`, `violations`, `pending_reviews`, `malformed_records`, `alerts`
- Use UTC `YYYY-MM-DDTHH:MM:SSZ` timestamps in outputs
- CSV newline: `\n` only; JSON indent 2 with trailing newline

## Public self-check

```bash
cd /app && python3 -m unittest discover -s tests_public -p "test_*.py"
```

Sample data: `/app/data/sample_snapshot/`
