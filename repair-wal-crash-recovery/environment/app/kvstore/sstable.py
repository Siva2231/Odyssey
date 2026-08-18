"""Immutable on-disk tables (JSON snapshot for this teaching store)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Tuple


Entry = Tuple[bytes, int, bytes]  # key, seq, value; empty value means tombstone


def write_sstable(path: Path, entries: Dict[bytes, Entry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serializable = {
        key.decode("utf-8"): [seq, val.decode("utf-8")]
        for key, (seq, val) in ((k, (e[1], e[2])) for k, e in entries.items())
    }
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(serializable, fp)


def load_sstable(path: Path) -> Dict[bytes, Entry]:
    with open(path, "r", encoding="utf-8") as fp:
        raw = json.load(fp)
    out: Dict[bytes, Entry] = {}
    for key_str, (seq, val_str) in raw.items():
        key = key_str.encode("utf-8")
        val = val_str.encode("utf-8")
        out[key] = (key, seq, val)
    return out


def list_sstables(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(directory.glob("table-*.json"))
