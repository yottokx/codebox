"""
定数ストレージ (codebox_constants.db)

テーブル:
  const_groups: id, name, ord
  constants:    id, group_id (NULL=未分類), name, value_json, created_at, updated_at
"""
import sqlite3
from pathlib import Path

CONSTANTS_DB_PATH = Path(__file__).parent / "codebox_constants.db"


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(str(CONSTANTS_DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    with _conn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS const_groups (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                ord  INTEGER DEFAULT 0
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS constants (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id   INTEGER REFERENCES const_groups(id) ON DELETE SET NULL,
                name       TEXT NOT NULL,
                value_json TEXT,
                ord        INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)
        try:
            con.execute("ALTER TABLE constants ADD COLUMN ord INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        con.commit()


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------
def get_groups() -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM const_groups ORDER BY ord, id"
        ).fetchall()
    return [dict(r) for r in rows]


def add_group(name: str) -> dict:
    with _conn() as con:
        cur = con.execute("INSERT INTO const_groups (name) VALUES (?)", (name,))
        con.commit()
        row = con.execute(
            "SELECT * FROM const_groups WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def update_group(group_id: int, name: str) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE const_groups SET name=? WHERE id=?", (name, group_id)
        )
        con.commit()


def delete_group(group_id: int) -> None:
    """グループを削除する。所属定数は未分類になる。"""
    with _conn() as con:
        con.execute(
            "UPDATE constants SET group_id=NULL WHERE group_id=?", (group_id,)
        )
        con.execute("DELETE FROM const_groups WHERE id=?", (group_id,))
        con.commit()


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
def get_all_constants() -> list[dict]:
    """全定数をグループ順・ord 順で返す。"""
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM constants ORDER BY group_id NULLS LAST, ord, id"
        ).fetchall()
    return [dict(r) for r in rows]


def get_constants_in_group(group_id: int | None) -> list[dict]:
    """指定グループの定数を返す。group_id=None なら未分類。"""
    with _conn() as con:
        if group_id is None:
            rows = con.execute(
                "SELECT * FROM constants WHERE group_id IS NULL ORDER BY ord, id"
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM constants WHERE group_id=? ORDER BY ord, id",
                (group_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def reorder_groups(ordered_ids: list[int]) -> None:
    """グループの表示順を更新する。ordered_ids は新しい順序の id リスト。"""
    with _conn() as con:
        for i, gid in enumerate(ordered_ids):
            con.execute("UPDATE const_groups SET ord=? WHERE id=?", (i, gid))
        con.commit()


def reorder_constants(ordered_ids: list[int]) -> None:
    """定数の表示順を更新する。ordered_ids は新しい順序の id リスト。"""
    with _conn() as con:
        for i, cid in enumerate(ordered_ids):
            con.execute("UPDATE constants SET ord=? WHERE id=?", (i, cid))
        con.commit()


def add_constant(name: str, value_json: str, group_id: int | None = None) -> dict:
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO constants (name, value_json, group_id) VALUES (?, ?, ?)",
            (name, value_json, group_id),
        )
        con.commit()
        row = con.execute(
            "SELECT * FROM constants WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def update_constant(
    const_id: int, name: str, value_json: str, group_id: int | None
) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE constants SET name=?, value_json=?, group_id=?,"
            " updated_at=datetime('now','localtime') WHERE id=?",
            (name, value_json, group_id, const_id),
        )
        con.commit()


def delete_constant(const_id: int) -> None:
    with _conn() as con:
        con.execute("DELETE FROM constants WHERE id=?", (const_id,))
        con.commit()


def vacuum() -> None:
    """VACUUM を実行して未使用領域を回収する。"""
    with _conn() as con:
        con.execute("VACUUM")
