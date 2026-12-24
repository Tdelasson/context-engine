"""Lossless compressed local artifacts; raw results remain independently replayable."""

import gzip
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from benchmarks.benchmark_evidence_selection import serialize_artifact


def read_artifact(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    raw = json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)
    if not isinstance(raw, dict) or any(not isinstance(key, str) for key in raw):
        raise ValueError("Evaluation artifacts must be JSON objects with string keys.")
    return {str(key): value for key, value in raw.items()}


def write_artifact(path: Path, output: dict[str, Any]) -> None:
    data = serialize_artifact(output).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    # A failed write must leave the previous checkpoint readable.
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
