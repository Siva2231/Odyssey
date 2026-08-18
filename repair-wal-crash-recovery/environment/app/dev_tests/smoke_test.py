"""Developer-visible smoke tests (subset of production grading)."""
import shutil
import tempfile
from pathlib import Path

from kvstore import KVStore


def run_smoke() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        store = KVStore(tmp / "data")
        store.open()
        store.put(b"ping", b"pong")
        store.put(b"alpha", b"1")
        store.delete(b"alpha")
        store.checkpoint()
        store.close()

        store2 = KVStore(tmp / "data")
        store2.open()
        assert store2.get(b"ping") == b"pong"
        assert store2.get(b"alpha") is None
        store2.close()
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    run_smoke()
    print("smoke ok")
