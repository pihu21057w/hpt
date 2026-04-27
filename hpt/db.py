"""
HPT local state database — SQLite-backed store for HPT-specific data:
  - transaction history
  - dependency ownership (auto-installed tracking)
  - snapshot registry
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Generator


# ── Schema ─────────────────────────────────────────────────────────────────

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    kind        TEXT    NOT NULL,  -- 'install','upgrade','remove','rollback','deploy'
    summary     TEXT    NOT NULL,
    detail_json TEXT    NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS auto_installed (
    name        TEXT PRIMARY KEY,
    reason      TEXT NOT NULL DEFAULT 'dependency'
);

CREATE TABLE IF NOT EXISTS hold (
    name        TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS snapshots (
    name        TEXT PRIMARY KEY,
    created     REAL NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    pkgs_json   TEXT NOT NULL DEFAULT '[]'
);
"""


# ── Connection helper ──────────────────────────────────────────────────────

@contextmanager
def _connect(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Transaction history ────────────────────────────────────────────────────

def record_transaction(
    db_path: Path,
    kind: str,
    summary: str,
    detail: dict | None = None,
) -> int:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO transactions (ts, kind, summary, detail_json) VALUES (?,?,?,?)",
            (time.time(), kind, summary, json.dumps(detail or {})),
        )
        return cur.lastrowid  # type: ignore[return-value]


def get_history(db_path: Path, limit: int = 50) -> list[dict]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM transactions ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json", "{}"))
        result.append(d)
    return result


# ── Auto-installed tracking ────────────────────────────────────────────────

def mark_auto_installed(db_path: Path, names: list[str]) -> None:
    with _connect(db_path) as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO auto_installed (name) VALUES (?)",
            [(n,) for n in names],
        )


def mark_manual_installed(db_path: Path, names: list[str]) -> None:
    with _connect(db_path) as conn:
        conn.executemany(
            "DELETE FROM auto_installed WHERE name=?",
            [(n,) for n in names],
        )


def get_auto_installed(db_path: Path) -> set[str]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT name FROM auto_installed").fetchall()
    return {r["name"] for r in rows}


# ── Hold management ────────────────────────────────────────────────────────

def add_hold(db_path: Path, name: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("INSERT OR IGNORE INTO hold (name) VALUES (?)", (name,))


def remove_hold(db_path: Path, name: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM hold WHERE name=?", (name,))


def get_held(db_path: Path) -> set[str]:
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT name FROM hold").fetchall()
    return {r["name"] for r in rows}


# ── Snapshots ──────────────────────────────────────────────────────────────

def save_snapshot(
    db_path: Path,
    name: str,
    pkgs: list[dict],
    note: str = "",
) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO snapshots (name, created, note, pkgs_json) VALUES (?,?,?,?)",
            (name, time.time(), note, json.dumps(pkgs)),
        )


def load_snapshot(db_path: Path, name: str) -> list[dict] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM snapshots WHERE name=?", (name,)
        ).fetchone()
    if row is None:
        return None
    return json.loads(row["pkgs_json"])


def list_snapshots(db_path: Path) -> list[dict]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT name, created, note, pkgs_json FROM snapshots ORDER BY created DESC"
        ).fetchall()
    result = []
    import datetime
    for r in rows:
        pkgs = json.loads(r["pkgs_json"])
        dt = datetime.datetime.fromtimestamp(r["created"]).strftime("%Y-%m-%d %H:%M:%S")
        result.append({
            "name":    r["name"],
            "created": dt,
            "note":    r["note"],
            "count":   len(pkgs),
            "pkgs":    pkgs,
        })
    return result


def delete_snapshot(db_path: Path, name: str) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM snapshots WHERE name=?", (name,))
        return cur.rowcount > 0
