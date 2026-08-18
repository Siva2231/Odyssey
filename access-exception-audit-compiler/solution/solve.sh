#!/bin/bash
set -euo pipefail

cp "$(dirname "$0")/audit_policy.py" /app/scripts/audit_policy.py
echo "reference audit_policy.py installed"
