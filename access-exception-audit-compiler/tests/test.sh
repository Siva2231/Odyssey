#!/bin/bash
set -euo pipefail

export PYTHONPATH=/app
mkdir -p /logs/verifier

python3 -m unittest discover -s /tests -p "test_*.py" -v

echo "1.0" > /logs/verifier/reward.txt
