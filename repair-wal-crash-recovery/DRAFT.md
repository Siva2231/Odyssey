# Odyssey Draft — repair-wal-crash-recovery

Use this when filling the Odyssey draft form.

## Task identity

| Field | Value |
|-------|-------|
| **title** | Repair WAL crash recovery in embedded KV store |
| **workingSlug** | repair-wal-crash-recovery |
| **collectionFamily** | Product clone |
| **taskFamily** | debugging |
| **verifierFamily** | programmatic |

## What the task is

### objective

Fix crash-recovery bugs in `/app/kvstore` so an embedded WAL-backed key-value store correctly restores state after checkpointing, log segment rotation, and simulated process crashes. The agent must repair `kvstore/crc.py`, `kvstore/wal.py`, and `kvstore/recovery.py` (and related internals if needed) without changing the on-disk record format or `KVStore` public API. Done means: after checkpoint + crash, all puts/deletes are reflected; tombstones are not resurrected from SSTables; torn WAL tail records are ignored; CRC validation is consistent; WAL replay respects checkpoint segment/offset and does not double-apply records at or below the checkpoint sequence.

### motivation

Edge devices buffer telemetry locally before uplink. A incorrect WAL replay after rotation or checkpoint is a realistic production incident: data loss, duplicate readings, and revived deleted credentials. This task exercises the same debugging skills as repairing durability in a real embedded store—subtle serialization bugs, merge semantics, and crash-boundary behavior—not a toy CRUD exercise.

## Difficulty & effort

### difficultyExplanation

Difficulty is concentrated in **interacting durability semantics**, not API surface area.

1. **Checkpoint + rotation**: The checkpoint records both `segment_id` and `byte_offset`. A common model failure is replaying from the first segment file’s offset instead of the checkpointed segment, which drops writes in newer segments after rotation. The buggy code replays using `segments[0]` for offset application and ignores `checkpoint.segment_id` when choosing offsets.

2. **SSTable tombstone merge**: Deletes are empty values with sequence numbers. The buggy merge compares only sequence numbers and skips tombstone wins when an older live value exists with the same sequence ordering pattern models expect from LSM merges. Agents often “fix” replay while leaving deleted keys resurrecting after SSTable flush.

3. **CRC endianness**: `pack_checksum` uses little-endian `<I` but `unpack_checksum` uses big-endian `>I`. Writes succeed; replay after reopen fails CRC checks or silently mis-validates depending on code path—models frequently patch the wrong layer (WAL iteration vs recovery’s inline parser).

4. **Torn WAL tails**: On crash mid-record, a partial payload must be discarded. The buggy `iter_records` decodes truncated bodies, yielding phantom keys or misaligned segment offsets.

5. **Checkpoint flush**: `KVStore.checkpoint()` must write SSTable snapshots; the buggy implementation only appends a CHECKPOINT WAL record.

Models tend to pass the visible smoke test only after fixing CRC, while still failing sealed rotation/tombstone/torn-write cases until recovery order, segment offsets, tombstone merge, torn-record handling, and checkpoint flush are all corrected together.

### expertTimeEstimateHours

6

## Environment & resources

### environmentSummary

Python 3.12 slim image. `/app` contains the `kvstore` package (~500 lines), a README, and `dev_tests/smoke_test.py` (public subset). No network at agent runtime. WAL segments stored under per-test temp dirs during verification; image includes stdlib only.

### resourceEstimate

| Field | Value |
|-------|-------|
| cpuMillis | 2000 |
| memoryMb | 4096 |
| storageMb | 10240 |
| gpuCount | 0 |
| agentTimeoutSec | 7200 |
| verifierTimeoutSec | 600 |

### networkRequirements

- **mode**: none
- **justification**: Fully offline; all dependencies baked into image.

## Oracle & verification

### oracleStrategy

`solution/solve.sh` copies fixed `crc.py`, `wal.py`, `recovery.py`, and `store.py` from `/solution/kvstore/` into `/app/kvstore/`. The oracle does not touch tests. Fixed code passes all weighted verifier scenarios for reward 1.0.

### verificationStrategy

`tests/test.sh` runs `tests/verify.py`, which writes a float reward to `/logs/verifier/reward.txt`.

**Visible to agent (approximation):** `instruction.md` describes required behaviors; `/app/dev_tests/smoke_test.py` checks clean checkpoint restart only.

**Sealed (tests/):** Five independent scenarios with monotone partial credit:

| Weight | Scenario |
|--------|----------|
| 0.15 | Clean checkpoint + reopen |
| 0.25 | Segment rotation + checkpoint + crash — all keys restored |
| 0.25 | Tombstone survives SSTable merge after further writes + crash |
| 0.20 | Torn WAL tail ignored; no phantom keys |
| 0.15 | Idempotent replay after checkpoint (no double-apply) |

Held-out tests construct crash/rotation patterns programmatically; no golden answer files to hard-code.

## Scoring & exploits

### binarySuccessCondition

`reward == 1.0` (all five sealed scenarios pass).

### partialScoreStrategy

Continuous partial credit: each scenario adds its weight (0.15, 0.25, 0.25, 0.20, 0.15). Monotone — passing more scenarios strictly increases reward. Broken starting code typically scores 0.0 because CRC/endian bug breaks any replay path.

### anticipatedExploits

1. **Hard-code smoke paths**: Sealed tests use unique keys and temp directories per scenario; rotation/tombstone/torn-write cases differ from smoke test.
2. **Read sealed tests**: `tests/` is not in the agent image; only `/tests` at verify time on harness.
3. **Skip CRC/replay; patch store API only**: Verifier opens fresh `KVStore` instances and simulates crash via `simulate_crash()`; API-only stubs cannot pass rotation/tombstone cases.
4. **Disable WAL**: SSTable-only state cannot satisfy post-checkpoint WAL writes (`c` key after checkpoint in rotation test).
5. **Always truncate WAL on torn write**: Must preserve valid prefix records before torn tail; tests assert earlier keys remain.

## Bundle checklist

- [x] `task.toml` — valid TOML, resources match draft
- [x] `instruction.md`
- [x] `environment/Dockerfile`
- [x] `tests/test.sh`
- [x] `solution/solve.sh`
