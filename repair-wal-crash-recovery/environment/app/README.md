# KVStore WAL Recovery

This package implements a small durable key-value store used by an edge telemetry buffer service.

## Layout

- `kvstore/store.py` — public API (`put`, `get`, `delete`, checkpointing)
- `kvstore/wal.py` — append-only segment logs
- `kvstore/recovery.py` — crash recovery and SSTable merge
- `kvstore/checkpoint.py` — checkpoint metadata
- `kvstore/sstable.py` — immutable on-disk tables
- `kvstore/crc.py` — record checksums

## Dev smoke tests

```bash
cd /app && python3 dev_tests/smoke_test.py
```

These cover clean shutdown and a single crash/reopen cycle. Production verification uses additional sealed stress scenarios.
