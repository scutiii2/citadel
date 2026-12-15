"""Persistent Fernet keys and versioned ciphertext for service settings."""
from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet

PREFIX = "enc:v1:"


def ensure_key(path: Path) -> bytes:
    try:
        return path.read_bytes().strip()
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    # Serialize creators on SQLite-capable volumes, including Docker Desktop bind mounts without hard links.
    # Do not unlink the lock database: another process may still have it open.
    with closing(sqlite3.connect(path.with_name(f".{path.name}.init.db"), timeout=15)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        try:
            return path.read_bytes().strip()
        except FileNotFoundError:
            pass
        fd, name = tempfile.mkstemp(prefix=".key-tmp-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(key := Fernet.generate_key())
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, path)
            return key
        finally:
            Path(name).unlink(missing_ok=True)


def seal(path: Path, value: str) -> str:
    return PREFIX + Fernet(ensure_key(path)).encrypt(value.encode()).decode()


def unseal(path: Path, value: str) -> str:
    # Never create a replacement key when decrypting existing data.
    return Fernet(path.read_bytes().strip()).decrypt(value[len(PREFIX):].encode()).decode()
