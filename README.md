# Odyssey

Task bundle for Odyssey submission: **repair-wal-crash-recovery**

## Bundle location

```
repair-wal-crash-recovery/
├── task.toml
├── instruction.md
├── DRAFT.md              # copy-paste fields for Odyssey draft form
├── environment/
│   ├── Dockerfile
│   └── app/              # becomes /app in the container
├── tests/
│   ├── test.sh
│   └── verify.py
└── solution/
    ├── solve.sh
    └── kvstore/          # fixed modules
```

## Create ZIP for upload

```bash
cd repair-wal-crash-recovery
zip -r ../repair-wal-crash-recovery.zip .
```

## Local validation

```bash
export PYTHONPATH=repair-wal-crash-recovery/environment/app
export REWARD_PATH=/tmp/reward.txt
python3 repair-wal-crash-recovery/tests/verify.py
cat /tmp/reward.txt   # expect 0.0000 on broken baseline

# Oracle simulation
cp repair-wal-crash-recovery/solution/kvstore/*.py \
   repair-wal-crash-recovery/environment/app/kvstore/
python3 repair-wal-crash-recovery/tests/verify.py
cat /tmp/reward.txt   # expect 1.0000
```

## Difficulty design

Broken baseline scores **0.0** on sealed verifier. Frontier models must fix **five interacting bug classes** across four modules:

| Module | Bug |
|--------|-----|
| `crc.py` | CRC header endianness mismatch on replay |
| `wal.py` | Torn tail records parsed instead of discarded |
| `recovery.py` | Wrong segment skip/offset, WAL-before-SST order, tombstone merge, idempotency |
| `store.py` | Checkpoint never flushes SSTables |

Smoke test in `/app/dev_tests` only covers a happy path; sealed tests require all fixes.
