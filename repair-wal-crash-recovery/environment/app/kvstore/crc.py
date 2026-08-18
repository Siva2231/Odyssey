"""CRC32 checksum helpers for WAL records."""
import struct
import zlib

_MASK = 0xFFFFFFFF


def checksum(data: bytes) -> int:
    return zlib.crc32(data) & _MASK


def pack_checksum(value: int) -> bytes:
    return struct.pack("<I", value & _MASK)


def unpack_checksum(blob: bytes) -> int:
    # BUG: endianness mismatch with writers on little-endian hosts.
    return struct.unpack(">I", blob)[0]
