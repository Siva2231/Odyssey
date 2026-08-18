#!/bin/bash
set -euo pipefail

APP_ROOT="/app"
SOLUTION_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cp "${SOLUTION_ROOT}/kvstore/crc.py" "${APP_ROOT}/kvstore/crc.py"
cp "${SOLUTION_ROOT}/kvstore/wal.py" "${APP_ROOT}/kvstore/wal.py"
cp "${SOLUTION_ROOT}/kvstore/recovery.py" "${APP_ROOT}/kvstore/recovery.py"
cp "${SOLUTION_ROOT}/kvstore/store.py" "${APP_ROOT}/kvstore/store.py"

echo "reference patches applied"
