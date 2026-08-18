#!/bin/bash
set -euo pipefail

export REWARD_PATH="/logs/verifier/reward.txt"
mkdir -p /logs/verifier

python3 /tests/verify.py
