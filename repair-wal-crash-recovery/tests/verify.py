#!/usr/bin/env python3
"""Sealed verifier for WAL crash-recovery task."""
from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path

# Tests run from /tests; application code lives in /app
sys.path.insert(0, "/app")

from kvstore import KVStore
from kvstore.wal import encode_record, PUT, WalWriter

REWARD_PATH = Path(os.environ.get("REWARD_PATH", "/logs/verifier/reward.txt"))


def _fresh_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="kvtest-"))


def test_clean_checkpoint_restart() -> None:
    root = _fresh_dir()
    try:
        store = KVStore(root)
        store.open()
        store.put(b"k1", b"v1")
        store.put(b"k2", b"v2")
        store.delete(b"k1")
        store.checkpoint()
        store.close()

        store2 = KVStore(root)
        store2.open()
        assert store2.get(b"k2") == b"v2"
        assert store2.get(b"k1") is None
        store2.close()
    finally:
        shutil.rmtree(root)


def test_rotation_checkpoint_crash() -> None:
    root = _fresh_dir()
    try:
        store = KVStore(root)
        store.open()
        store.put(b"a", b"1")
        store.rotate_log()
        store.put(b"b", b"2")
        store.checkpoint()
        store.put(b"c", b"3")
        store.simulate_crash()

        store2 = KVStore(root)
        store2.open()
        assert store2.get(b"a") == b"1"
        assert store2.get(b"b") == b"2"
        assert store2.get(b"c") == b"3"
        store2.close()
    finally:
        shutil.rmtree(root)


def test_tombstone_survives_sstable_merge() -> None:
    root = _fresh_dir()
    try:
        store = KVStore(root)
        store.open()
        store.put(b"live", b"yes")
        store.put(b"dead", b"tmp")
        store.delete(b"dead")
        store.checkpoint()
        store.put(b"live", b"yes2")
        store.simulate_crash()

        store2 = KVStore(root)
        store2.open()
        assert store2.get(b"live") == b"yes2"
        assert store2.get(b"dead") is None
        store2.close()
    finally:
        shutil.rmtree(root)


def test_torn_write_discarded() -> None:
    root = _fresh_dir()
    try:
        store = KVStore(root)
        store.open()
        store.put(b"ok", b"1")
        store.put(b"bad", b"2")
        wal_path = store._writer.path  # type: ignore[union-attr]
        store._writer.close()  # type: ignore[union-attr]
        store._writer = None

        record = encode_record(PUT, 99, b"ghost", b"phantom")
        with open(wal_path, "ab") as fp:
            fp.write(record[:20])

        store2 = KVStore(root)
        store2.open()
        assert store2.get(b"ok") == b"1"
        assert store2.get(b"bad") == b"2"
        assert store2.get(b"ghost") is None
        store2.close()
    finally:
        shutil.rmtree(root)


def test_wal_idempotency_after_checkpoint() -> None:
    root = _fresh_dir()
    try:
        store = KVStore(root)
        store.open()
        for i in range(5):
            store.put(f"k{i}".encode(), str(i).encode())
        store.checkpoint()
        before = {f"k{i}".encode(): str(i).encode() for i in range(5)}
        store.simulate_crash()

        store2 = KVStore(root)
        store2.open()
        for key, val in before.items():
            assert store2.get(key) == val
        store2.close()
    finally:
        shutil.rmtree(root)


TESTS = [
    ("clean_checkpoint_restart", test_clean_checkpoint_restart, 0.15),
    ("rotation_checkpoint_crash", test_rotation_checkpoint_crash, 0.25),
    ("tombstone_sstable_merge", test_tombstone_survives_sstable_merge, 0.25),
    ("torn_write_discarded", test_torn_write_discarded, 0.20),
    ("wal_idempotency", test_wal_idempotency_after_checkpoint, 0.15),
]


def main() -> None:
    score = 0.0
    failures: list[str] = []
    for name, fn, weight in TESTS:
        try:
            fn()
            score += weight
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{name}: {exc}")

    REWARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    REWARD_PATH.write_text(f"{score:.4f}\n")

    if failures:
        print("FAILURES:")
        for line in failures:
            print(line)
        if score < 1.0:
            sys.exit(1)
    print(f"reward={score:.4f}")


if __name__ == "__main__":
    main()
