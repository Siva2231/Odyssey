"""Checkpoint metadata persisted between runs."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Checkpoint:
    segment_id: int
    byte_offset: int
    last_seq: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "byte_offset": self.byte_offset,
            "last_seq": self.last_seq,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Checkpoint":
        return Checkpoint(
            segment_id=int(data["segment_id"]),
            byte_offset=int(data["byte_offset"]),
            last_seq=int(data["last_seq"]),
        )


def load_checkpoint(path: Path) -> Checkpoint | None:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as fp:
        return Checkpoint.from_dict(json.load(fp))


def save_checkpoint(path: Path, checkpoint: Checkpoint) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(checkpoint.to_dict(), fp)
