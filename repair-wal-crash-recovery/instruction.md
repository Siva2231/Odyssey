# Repair WAL crash recovery in the telemetry buffer store

You are on-call for an edge telemetry service that buffers sensor readings in a small embedded key-value store before uplink. The store persists mutations through a write-ahead log (WAL) with periodic checkpoints and SSTable snapshots. After a series of field crashes, operators report **stale values**, **deleted keys coming back**, and **missing writes** that only appear after log rotation or checkpointing.

The codebase lives in `/app`. The public API is `KVStore` in `kvstore/store.py`. WAL segments, recovery, and SSTable merge logic are in `kvstore/wal.py`, `kvstore/recovery.py`, `kvstore/sstable.py`, `kvstore/checkpoint.py`, and `kvstore/crc.py`.

## Symptoms

- Clean shutdown followed by reopen usually works for tiny datasets.
- After **log segment rotation** and a **checkpoint**, crash recovery loses writes that happened in newer segments.
- **Deletes** sometimes resurrect after recovery when an SSTable snapshot is merged with newer WAL records.
- **Torn WAL records** at segment tails (crash mid-write) corrupt recovery instead of being discarded.
- Checksum validation during replay is inconsistent across code paths.

A developer smoke test is available:

```bash
cd /app && python3 dev_tests/smoke_test.py
```

It covers a happy path only. Production grading adds rotation/checkpoint crashes, tombstone merge cases, torn-write tails, and checkpoint idempotency.

## Your task

Fix the durability bugs in `/app/kvstore` so crash recovery is correct after checkpointing, log segment rotation, and simulated crashes. Repair `kvstore/crc.py`, `kvstore/wal.py`, `kvstore/recovery.py`, and `kvstore/store.py` (checkpoint must flush SSTables) without changing the on-disk record format or `KVStore` public method signatures.

## Done when

All production checks pass: correct state after checkpoint + crash, correct behavior across segment rotation, tombstones preserved across SSTable merge, torn writes discarded, and stable replay after checkpointing.
