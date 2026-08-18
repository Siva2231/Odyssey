"""Embedded KV store with WAL durability."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

from kvstore.checkpoint import Checkpoint, save_checkpoint
from kvstore.recovery import recover
from kvstore.sstable import write_sstable
from kvstore.wal import CHECKPOINT, DELETE, PUT, WalWriter, list_segments, segment_id_from_path

LiveEntry = Tuple[int, bytes]


class KVStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.wal_dir = self.data_dir / "wal"
        self.sst_dir = self.data_dir / "sstables"
        self.checkpoint_path = self.data_dir / "checkpoint.json"
        self._memtable: Dict[bytes, LiveEntry] = {}
        self._seq = 0
        self._writer: Optional[WalWriter] = None
        self._segment_id = 0

    def open(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        live = recover(self.data_dir)
        self._memtable = dict(live)
        if self._memtable:
            self._seq = max(seq for seq, _ in self._memtable.values())
        segments = list_segments(self.wal_dir)
        if segments:
            self._segment_id = segment_id_from_path(segments[-1])
        self._writer = WalWriter(self.wal_dir, self._segment_id)

    def close(self) -> None:
        if self._writer:
            self._writer.close()
            self._writer = None

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def put(self, key: bytes, value: bytes) -> None:
        seq = self._next_seq()
        assert self._writer is not None
        self._writer.append(PUT, seq, key, value)
        self._memtable[key] = (seq, value)

    def get(self, key: bytes) -> Optional[bytes]:
        entry = self._memtable.get(key)
        if entry is None:
            return None
        _, value = entry
        if value == b"":
            return None
        return value

    def delete(self, key: bytes) -> None:
        seq = self._next_seq()
        assert self._writer is not None
        self._writer.append(DELETE, seq, key, b"")
        self._memtable[key] = (seq, b"")

    def rotate_log(self) -> None:
        """Force a new WAL segment (simulates size-based rotation)."""
        if self._writer:
            self._writer.close()
        self._segment_id += 1
        self._writer = WalWriter(self.wal_dir, self._segment_id)

    def checkpoint(self) -> None:
        """Flush memtable to SSTable and record WAL checkpoint."""
        assert self._writer is not None
        table_id = len(list(self.sst_dir.glob("table-*.json")))
        table_path = self.sst_dir / f"table-{table_id:06d}.json"
        entries = {key: (key, seq, val) for key, (seq, val) in self._memtable.items()}
        write_sstable(table_path, entries)
        seq = self._next_seq()
        self._writer.append(CHECKPOINT, seq, b"", b"")
        offset = self._writer.path.stat().st_size
        save_checkpoint(
            self.checkpoint_path,
            Checkpoint(self._segment_id, offset, seq),
        )

    def simulate_crash(self) -> None:
        """Drop in-memory state without closing WAL (crash)."""
        if self._writer:
            self._writer._fp.flush()
        self._writer = None
        self._memtable = {}
        self._seq = 0

    def recover_after_crash(self) -> None:
        live = recover(self.data_dir)
        self._memtable = dict(live)
        if self._memtable:
            self._seq = max(seq for seq, _ in self._memtable.values())
        segments = list_segments(self.wal_dir)
        if segments:
            self._segment_id = segment_id_from_path(segments[-1])
        self._writer = WalWriter(self.wal_dir, self._segment_id)
