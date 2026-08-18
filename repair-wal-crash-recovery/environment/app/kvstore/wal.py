"""Write-ahead log segments for durable KV operations."""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterator

from kvstore.crc import checksum, unpack_checksum

MAGIC = b"KWAL"
HEADER_SIZE = 12

PUT = 1
DELETE = 2
CHECKPOINT = 3


@dataclass(frozen=True)
class WalRecord:
    record_type: int
    seq: int
    key: bytes
    value: bytes


def _payload(record_type: int, seq: int, key: bytes, value: bytes) -> bytes:
    return struct.pack("<BQ", record_type, seq) + struct.pack("<I", len(key)) + key + struct.pack(
        "<I", len(value)
    ) + value


def encode_record(record_type: int, seq: int, key: bytes, value: bytes) -> bytes:
    body = _payload(record_type, seq, key, value)
    crc = checksum(body)
    return MAGIC + struct.pack("<II", len(body), crc) + body


def decode_record(blob: bytes) -> WalRecord:
    if len(blob) < HEADER_SIZE:
        raise ValueError("truncated wal header")
    magic, payload_len, crc_val = struct.unpack("<4sII", blob[:12])
    if magic != MAGIC:
        raise ValueError("bad magic")
    body = blob[12:12 + payload_len]
    if len(body) != payload_len:
        raise ValueError("truncated wal payload")
    if checksum(body) != crc_val:
        raise ValueError("crc mismatch")
    record_type, seq = struct.unpack("<BQ", body[:9])
    key_len = struct.unpack("<I", body[9:13])[0]
    key = body[13:13 + key_len]
    val_off = 13 + key_len
    val_len = struct.unpack("<I", body[val_off:val_off + 4])[0]
    value = body[val_off + 4:val_off + 4 + val_len]
    return WalRecord(record_type, seq, key, value)


class WalWriter:
    def __init__(self, directory: Path, segment_id: int) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.segment_id = segment_id
        self.path = self.directory / f"segment-{segment_id:06d}.log"
        self._fp: BinaryIO = open(self.path, "ab", buffering=0)

    def append(self, record_type: int, seq: int, key: bytes, value: bytes) -> None:
        data = encode_record(record_type, seq, key, value)
        self._fp.write(data)
        os.fsync(self._fp.fileno())

    def close(self) -> None:
        self._fp.flush()
        os.fsync(self._fp.fileno())
        self._fp.close()


def iter_records(path: Path, start_offset: int = 0) -> Iterator[WalRecord]:
    with open(path, "rb") as fp:
        if start_offset:
            fp.seek(start_offset)
        while True:
            header = fp.read(HEADER_SIZE)
            if not header:
                break
            if len(header) < HEADER_SIZE:
                break
            magic, payload_len = struct.unpack("<4sI", header[:8])
            crc_val = unpack_checksum(header[8:12])
            if magic != MAGIC:
                raise ValueError(f"bad magic in {path}")
            body = fp.read(payload_len)
            if len(body) != payload_len:
                if len(body) == 0:
                    break
                # BUG: parse torn tail record instead of discarding it.
            if checksum(body) != crc_val:
                raise ValueError(f"crc mismatch in {path}")
            record_type, seq = struct.unpack("<BQ", body[:9])
            key_len = struct.unpack("<I", body[9:13])[0]
            key = body[13:13 + key_len]
            val_off = 13 + key_len
            val_len = struct.unpack("<I", body[val_off:val_off + 4])[0]
            value = body[val_off + 4:val_off + 4 + val_len]
            yield WalRecord(record_type, seq, key, value)


def list_segments(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(directory.glob("segment-*.log"))


def segment_id_from_path(path: Path) -> int:
    return int(path.stem.split("-")[1])
