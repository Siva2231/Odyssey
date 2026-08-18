"""Crash recovery: WAL replay, SSTable merge, and checkpoint handling."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

from kvstore.checkpoint import Checkpoint, load_checkpoint
from kvstore.sstable import Entry, list_sstables, load_sstable
from kvstore.wal import CHECKPOINT, DELETE, PUT, iter_records, list_segments, segment_id_from_path

LiveEntry = Tuple[int, bytes]


def _merge_entries(target: Dict[bytes, LiveEntry], source: Dict[bytes, Entry]) -> None:
    for key, (_, seq, value) in source.items():
        prev = target.get(key)
        if prev is None:
            target[key] = (seq, value)
            continue
        prev_seq, prev_val = prev
        # BUG: tombstones never win over prior live values during SSTable merge.
        if seq > prev_seq and value:
            target[key] = (seq, value)


def _replay_from_wal(
    wal_dir: Path,
    checkpoint: Checkpoint | None,
    into: Dict[bytes, LiveEntry],
) -> int:
    segments = list_segments(wal_dir)
    if not segments:
        return checkpoint.last_seq if checkpoint else 0

    start_segment = checkpoint.segment_id if checkpoint else segment_id_from_path(segments[0])
    start_offset = checkpoint.byte_offset if checkpoint else 0
    last_seq = checkpoint.last_seq if checkpoint else 0

    for path in segments:
        seg_id = segment_id_from_path(path)
        if seg_id < start_segment:
            continue
        offset = start_offset if path == segments[0] else 0
        for rec in iter_records(path, offset):
            if rec.seq < last_seq:
                continue
            last_seq = rec.seq
            if rec.record_type == PUT:
                into[rec.key] = (rec.seq, rec.value)
            elif rec.record_type == DELETE:
                into[rec.key] = (rec.seq, b"")
            elif rec.record_type == CHECKPOINT:
                last_seq = max(last_seq, rec.seq)

    return last_seq


def recover(data_dir: Path) -> Dict[bytes, LiveEntry]:
    wal_dir = data_dir / "wal"
    sst_dir = data_dir / "sstables"
    checkpoint_path = data_dir / "checkpoint.json"

    state: Dict[bytes, LiveEntry] = {}
    checkpoint = load_checkpoint(checkpoint_path)

    _replay_from_wal(wal_dir, checkpoint, state)

    for table_path in list_sstables(sst_dir):
        table = load_sstable(table_path)
        _merge_entries(state, table)

    return state
