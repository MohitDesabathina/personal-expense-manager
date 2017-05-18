"""Versioned encrypted backups and transactional restore from validated memory."""

from __future__ import annotations

import os
import sqlite3
import struct
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

from nacl import bindings, pwhash, utils
from nacl.exceptions import CryptoError

from pem.db import APPLICATION_ID, SCHEMA_VERSION, Database, book_check
from pem.file_io import (
    close_file,
    flush_file,
    open_binary_writer,
    read_file_bytes,
    replace_file,
    write_file_chunk,
)

MAGIC = b"PEMBAK01"
KDF_ID = b"\x01\x00\x00\x00"
DEFAULT_PASSES = 3
MIN_PASSES = 1
MAX_PASSES = 10
DEFAULT_MEMORY = 256 * 1024 * 1024
MIN_MEMORY = 64 * 1024 * 1024
MAX_MEMORY = 1024 * 1024 * 1024
KEY_SIZE = 32
SALT_SIZE = 16
STREAM_HEADER_SIZE = 24
CHUNK_SIZE = 65_536
ABYTES = 17
HEADER_SIZE = 68
FRAME_SIZE = CHUNK_SIZE + ABYTES
SAFETY_NAME = "ledger-before-restore.db"


class BackupError(ValueError):
    """A safe, deliberately non-specific backup failure."""


class BackupFormatError(BackupError):
    pass


class WrongPasswordError(BackupError):
    pass


class BackupIOError(BackupError):
    pass


@dataclass(frozen=True)
class BackupSnapshot:
    data: bytes = field(repr=False)
    entries: int


@dataclass(frozen=True)
class BackupDocument:
    data: bytes = field(repr=False)
    entries: int


@dataclass(frozen=True)
class RestoreReceipt:
    entries: int
    currency: str
    decimals: int
    safety_name: str = SAFETY_NAME


def _password_bytes(password: str, *, enforce_length: bool) -> bytes:
    if enforce_length and len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    return unicodedata.normalize("NFC", password).encode("utf-8")


def _derive_key(password: str, salt: bytes, passes: int, memory: int, *, enforce_length: bool) -> bytearray:
    try:
        return bytearray(
            pwhash.argon2id.kdf(
                KEY_SIZE,
                _password_bytes(password, enforce_length=enforce_length),
                salt,
                opslimit=passes,
                memlimit=memory,
            )
        )
    except MemoryError as error:
        raise BackupError("Not enough memory to derive the backup key; nothing was changed") from error


def _validate_parameters(passes: int, memory: int) -> None:
    if not MIN_PASSES <= passes <= MAX_PASSES or not MIN_MEMORY <= memory <= MAX_MEMORY:
        raise BackupFormatError("The file is damaged")


def _schema_rows(connection: sqlite3.Connection) -> list[tuple[object, ...]]:
    return connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()


def _validate_connection(connection: sqlite3.Connection) -> int:
    try:
        application_id = connection.execute("PRAGMA application_id").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    except (sqlite3.DatabaseError, TypeError, IndexError) as error:
        raise BackupFormatError("The restored ledger is not a compatible Personal Expense Manager ledger") from error
    if application_id != APPLICATION_ID or version != SCHEMA_VERSION:
        raise BackupFormatError("The restored ledger is not a compatible Personal Expense Manager ledger")
    expected = sqlite3.connect(":memory:")
    try:
        schema = files("pem").joinpath("schema.sql").read_text(encoding="utf-8")
        expected.executescript(schema)
        if _schema_rows(connection) != _schema_rows(expected):
            raise BackupFormatError("The restored ledger schema is not compatible")
    finally:
        expected.close()
    try:
        problems = book_check(connection)
        entries = connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0]
    except sqlite3.DatabaseError as error:
        raise BackupFormatError("The restored ledger failed its book check") from error
    if problems:
        raise BackupFormatError("The restored ledger failed its book check")
    return int(entries)


def validate_database(data: bytes) -> BackupDocument:
    connection = sqlite3.connect(":memory:")
    try:
        try:
            connection.deserialize(data)
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.DatabaseError as error:
            raise BackupFormatError(
                "The restored ledger is not a compatible Personal Expense Manager ledger"
            ) from error
        return BackupDocument(data, _validate_connection(connection))
    finally:
        connection.close()


def encrypt_backup(
    snapshot: BackupSnapshot,
    password: str,
    *,
    passes: int = DEFAULT_PASSES,
    memory: int = DEFAULT_MEMORY,
) -> bytes:
    _validate_parameters(passes, memory)
    salt = utils.random(SALT_SIZE)
    key = _derive_key(password, salt, passes, memory, enforce_length=True)
    try:
        state = bindings.crypto_secretstream_xchacha20poly1305_state()
        stream_header = bindings.crypto_secretstream_xchacha20poly1305_init_push(state, bytes(key))
        header = struct.pack(
            ">8s4sIQ16s24sI", MAGIC, KDF_ID, passes, memory, salt, stream_header, CHUNK_SIZE
        )
        chunks = [snapshot.data[offset : offset + CHUNK_SIZE] for offset in range(0, len(snapshot.data), CHUNK_SIZE)]
        if not chunks:
            chunks = [b""]
        frames: list[bytes] = []
        for index, chunk in enumerate(chunks):
            tag = (
                bindings.crypto_secretstream_xchacha20poly1305_TAG_FINAL
                if index == len(chunks) - 1
                else bindings.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
            )
            frames.append(bindings.crypto_secretstream_xchacha20poly1305_push(state, chunk, ad=header, tag=tag))
        return header + b"".join(frames)
    except MemoryError as error:
        raise BackupError("Not enough memory to encrypt the backup; nothing was changed") from error
    finally:
        key[:] = b"\x00" * len(key)


def decrypt_backup(payload: bytes, password: str) -> BackupDocument:
    if len(payload) < HEADER_SIZE or payload[:8] != MAGIC or payload[8:12] != KDF_ID:
        raise BackupFormatError("The file is damaged")
    passes = struct.unpack(">I", payload[12:16])[0]
    memory = struct.unpack(">Q", payload[16:24])[0]
    chunk_size = struct.unpack(">I", payload[64:68])[0]
    if chunk_size != CHUNK_SIZE:
        raise BackupFormatError("The file is damaged")
    _validate_parameters(passes, memory)
    salt = payload[24:40]
    stream_header = payload[40:64]
    key = _derive_key(password, salt, passes, memory, enforce_length=False)
    chunks: list[bytes] = []
    try:
        state = bindings.crypto_secretstream_xchacha20poly1305_state()
        try:
            bindings.crypto_secretstream_xchacha20poly1305_init_pull(state, stream_header, bytes(key))
        except CryptoError as error:
            raise WrongPasswordError("Wrong password, or the file is damaged") from error
        offset = HEADER_SIZE
        frame_number = 0
        while offset < len(payload):
            end = min(offset + FRAME_SIZE, len(payload))
            frame = payload[offset:end]
            try:
                plain, tag = bindings.crypto_secretstream_xchacha20poly1305_pull(state, frame, ad=payload[:HEADER_SIZE])
            except CryptoError as error:
                if frame_number == 0:
                    raise WrongPasswordError("Wrong password, or the file is damaged") from error
                raise BackupFormatError("The file is damaged") from error
            is_final = tag == bindings.crypto_secretstream_xchacha20poly1305_TAG_FINAL
            if is_final:
                if end != len(payload):
                    raise BackupFormatError("The file is damaged: data follows the final frame")
            elif len(frame) != FRAME_SIZE or len(plain) != CHUNK_SIZE:
                raise BackupFormatError("The file is damaged")
            chunks.append(plain)
            offset = end
            frame_number += 1
            if is_final:
                return validate_database(b"".join(chunks))
        raise BackupFormatError("The file is damaged: the final frame is missing")
    except MemoryError as error:
        raise BackupError("Not enough memory to read the backup; the ledger was not changed") from error
    finally:
        key[:] = b"\x00" * len(key)


def _atomic_replace(source: Path, destination: Path, message: str) -> None:
    for attempt in range(5):
        try:
            replace_file(source, destination, os.replace)
            return
        except OSError as error:
            if attempt == 4:
                raise BackupIOError(message) from error
            time.sleep(0.5)


def write_backup(
    path: Path,
    snapshot: BackupSnapshot,
    password: str,
    *,
    passes: int = DEFAULT_PASSES,
    memory: int = DEFAULT_MEMORY,
) -> int:
    part = Path(str(path) + ".part")
    try:
        encoded = encrypt_backup(snapshot, password, passes=passes, memory=memory)
        stream = open_binary_writer(part)
        try:
            for offset in range(0, len(encoded), CHUNK_SIZE):
                write_file_chunk(stream, encoded[offset : offset + CHUNK_SIZE])
            flush_file(stream, sync=True)
        finally:
            close_file(stream)
        checked = decrypt_backup(read_file_bytes(part), password)
        if checked.data != snapshot.data:
            raise BackupFormatError("The backup check failed; the previous backup was kept")
        _atomic_replace(part, path, "Could not replace the backup; the previous backup was kept")
        return checked.entries
    except BackupError:
        part.unlink(missing_ok=True)
        raise
    except OSError as error:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise BackupIOError("Backup could not be written; the previous backup was kept") from error


def read_backup(path: Path, password: str) -> BackupDocument:
    try:
        payload = read_file_bytes(path)
    except OSError as error:
        raise BackupIOError("Backup could not be read; the ledger was not changed") from error
    return decrypt_backup(payload, password)


class BackupService:
    def __init__(
        self,
        database: Database,
        *,
        restore_pages: int = 256,
        restore_progress: Callable[[int, int], None] | None = None,
    ) -> None:
        self.database = database
        self.restore_pages = restore_pages
        self.restore_progress = restore_progress

    def snapshot(self) -> BackupSnapshot:
        try:
            data = self.database.connection().serialize()
        except sqlite3.DatabaseError as error:
            raise BackupError("The ledger could not be prepared for backup") from error
        document = validate_database(data)
        return BackupSnapshot(document.data, document.entries)

    def backup_snapshot(self) -> BackupSnapshot:
        return self.snapshot()

    def _save_safety_copy(self) -> Path:
        safety = self.database.path.with_name(SAFETY_NAME)
        part = Path(str(safety) + ".part")
        try:
            part.unlink(missing_ok=True)
            self.database.copy_to(part)
            _atomic_replace(part, safety, "Could not keep the previous ledger; restore was not started")
            return safety
        except BackupError:
            part.unlink(missing_ok=True)
            raise
        except (OSError, sqlite3.DatabaseError) as error:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            raise BackupIOError("Could not keep the previous ledger; restore was not started") from error

    def restore(self, document: BackupDocument) -> RestoreReceipt:
        checked = validate_database(document.data)
        self._save_safety_copy()
        source = sqlite3.connect(":memory:")
        try:
            source.deserialize(checked.data)
            progress = None
            if self.restore_progress is not None:
                callback = self.restore_progress

                def progress(_status: int, remaining: int, total: int) -> None:
                    callback(remaining, total)

            try:
                self.database.restore_from(source, pages=self.restore_pages, progress=progress)
            except TimeoutError as error:
                raise BackupError("Another program is using the ledger; nothing was restored") from error
            except sqlite3.OperationalError as error:
                if "lock" in str(error).lower() or "busy" in str(error).lower():
                    raise BackupError("Another program is using the ledger; nothing was restored") from error
                raise BackupError("Restore did not finish; the previous ledger was kept") from error
            except Exception as error:
                raise BackupError("Restore did not finish; the previous ledger was kept") from error
        finally:
            source.close()
        row = self.database.connection().execute("SELECT currency, decimals FROM book WHERE id = 1").fetchone()
        return RestoreReceipt(checked.entries, str(row[0]), int(row[1]))

    def restore_backup(self, document: BackupDocument) -> RestoreReceipt:
        return self.restore(document)
