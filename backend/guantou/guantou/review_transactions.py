"""Recover only from SQLite snapshot/write contention after an atomic review rolls back."""

import sqlite3


def sqlite_write_conflict(exc):
    code = getattr(exc.__cause__, "sqlite_errorcode", 0) or 0
    return (code & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
