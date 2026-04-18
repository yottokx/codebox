"""
スクラッチパッド専用 DB (scratchpad.db)

scratches テーブル:
  id         INTEGER PK
  name       TEXT    タブ名
  code       TEXT    コード
  is_open    INTEGER 1=開いている 0=閉じた(アーカイブ)
  created_at TEXT    ISO8601
  updated_at TEXT    ISO8601
"""
import sqlite3
from datetime import datetime
from pathlib import Path

_DB_PATH = Path(__file__).parent / "scratchpad.db"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(str(_DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS scratches (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL,
                code       TEXT    NOT NULL DEFAULT '',
                is_open    INTEGER NOT NULL DEFAULT 1,
                created_at TEXT    NOT NULL,
                updated_at TEXT    NOT NULL
            )
        """)


def create_scratch(name: str, code: str = "") -> int:
    now = _now()
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO scratches (name, code, is_open, created_at, updated_at) VALUES (?,?,1,?,?)",
            (name, code, now, now),
        )
        return cur.lastrowid


def update_code(scratch_id: int, code: str) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE scratches SET code=?, updated_at=? WHERE id=?",
            (code, _now(), scratch_id),
        )


def update_name(scratch_id: int, name: str) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE scratches SET name=?, updated_at=? WHERE id=?",
            (name, _now(), scratch_id),
        )


def set_open(scratch_id: int, is_open: bool) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE scratches SET is_open=?, updated_at=? WHERE id=?",
            (1 if is_open else 0, _now(), scratch_id),
        )


def get_open_scratches() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM scratches WHERE is_open=1 ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]


def get_closed_scratches() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM scratches WHERE is_open=0 ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_scratches() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM scratches ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def delete_scratch(scratch_id: int) -> None:
    with _conn() as c:
        c.execute("DELETE FROM scratches WHERE id=?", (scratch_id,))


def get_scratch(scratch_id: int) -> dict | None:
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM scratches WHERE id=?", (scratch_id,)
        ).fetchone()
        return dict(row) if row else None
