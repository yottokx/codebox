"""
SQLite storage for Python Toolbox.

codebox.db         — snippets / exec_envs / settings
codebox_history.db — exec_history (大きくなりやすいため分離)

exec_history: id, snippet_id, snippet_title, return_value, stdout,
              error, exit_code, size_exceeded, executed_at
"""
import json
import sqlite3
from pathlib import Path

DB_PATH         = Path(__file__).parent / "codebox.db"
HISTORY_DB_PATH = Path(__file__).parent / "codebox_history.db"
VENVS_DIR       = Path.home() / ".codebox" / "venvs"


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------
def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def _hconn() -> sqlite3.Connection:
    con = sqlite3.connect(str(HISTORY_DB_PATH))
    con.row_factory = sqlite3.Row
    return con


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
def init_db() -> None:
    """codebox.db の全テーブルが存在しなければ作成する。"""
    with _conn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS snippets (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                title          TEXT    NOT NULL DEFAULT '',
                desc           TEXT    DEFAULT '',
                code           TEXT    DEFAULT '',
                tags           TEXT    DEFAULT '[]',
                runs           INTEGER DEFAULT 0,
                use_func       INTEGER DEFAULT 1,
                is_composition INTEGER DEFAULT 0,
                created_at     TEXT    DEFAULT (datetime('now', 'localtime')),
                updated_at     TEXT    DEFAULT (datetime('now', 'localtime'))
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS exec_envs (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL UNIQUE,
                path       TEXT    NOT NULL,
                is_active  INTEGER NOT NULL DEFAULT 0,
                created_at TEXT    DEFAULT (datetime('now', 'localtime'))
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS secret_constants (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                enc  TEXT NOT NULL,
                ord  INTEGER DEFAULT 0
            )
        """)
        try:
            con.execute("ALTER TABLE snippets ADD COLUMN use_func INTEGER DEFAULT 1")
        except sqlite3.OperationalError:
            pass
        try:
            con.execute("ALTER TABLE snippets ADD COLUMN is_composition INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        con.commit()

    init_history_db()


def init_history_db() -> None:
    """codebox_history.db のテーブルが存在しなければ作成する。"""
    with _hconn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS exec_history (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                snippet_id     INTEGER NOT NULL,
                snippet_title  TEXT    NOT NULL DEFAULT '',
                return_value   TEXT,
                stdout         TEXT,
                error          TEXT,
                exit_code      INTEGER,
                size_exceeded  INTEGER NOT NULL DEFAULT 0,
                executed_at    TEXT    DEFAULT (datetime('now', 'localtime'))
            )
        """)
        con.commit()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        d["tags"] = json.loads(d["tags"]) if d["tags"] else []
    except (json.JSONDecodeError, TypeError):
        d["tags"] = []
    return d


_SORT_KEY = {
    "title":      lambda s: s["title"].lower(),
    "runs":       lambda s: -s.get("runs", 0),
    "updated_at": lambda s: s.get("updated_at", ""),
}


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------
def get_all_snippets(
    search: str = "",
    filter_tags: list[str] | None = None,
    sort: str = "title",
) -> list[dict]:
    """全スニペットを返す。search / filter_tags / sort でフィルタ・ソート可能。"""
    with _conn() as con:
        rows = con.execute("SELECT * FROM snippets").fetchall()
    snippets = [_row_to_dict(r) for r in rows]

    if search:
        sl = search.lower()
        snippets = [
            s for s in snippets
            if sl in s["title"].lower() or sl in s.get("desc", "").lower()
        ]

    if filter_tags:
        snippets = [s for s in snippets if all(t in s["tags"] for t in filter_tags)]

    key_fn = _SORT_KEY.get(sort, _SORT_KEY["title"])
    reverse = sort == "updated_at"
    snippets.sort(key=key_fn, reverse=reverse)

    return snippets


def get_snippet(snippet_id: int) -> dict | None:
    """ID でスニペットを1件取得する。"""
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM snippets WHERE id = ?", (snippet_id,)
        ).fetchone()
    return _row_to_dict(row) if row else None


def get_tag_freq() -> dict[str, int]:
    """全スニペットのタグ出現回数 {tag: count} を返す。"""
    freq: dict[str, int] = {}
    for s in get_all_snippets():
        for t in s["tags"]:
            freq[t] = freq.get(t, 0) + 1
    return freq


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------
def _unique_title(base: str, exclude_id: int | None = None) -> str:
    """既存タイトルと衝突しない一意なタイトルを生成する。

    base が空き → base を返す。
    衝突する   → "base 2", "base 3", ... の中で最初の空きを返す。
    exclude_id を指定すると、そのスニペット自身は重複チェックから除外する。
    """
    with _conn() as con:
        if exclude_id is None:
            rows = con.execute("SELECT title FROM snippets").fetchall()
        else:
            rows = con.execute(
                "SELECT title FROM snippets WHERE id != ?", (exclude_id,)
            ).fetchall()
    existing = {r[0] for r in rows}
    if base not in existing:
        return base
    n = 2
    while True:
        candidate = f"{base} {n}"
        if candidate not in existing:
            return candidate
        n += 1


def title_exists(title: str, exclude_id: int | None = None) -> bool:
    """同名のスニペットが既に存在するか確認する。"""
    with _conn() as con:
        if exclude_id is None:
            row = con.execute(
                "SELECT 1 FROM snippets WHERE title=? LIMIT 1", (title,)
            ).fetchone()
        else:
            row = con.execute(
                "SELECT 1 FROM snippets WHERE title=? AND id!=? LIMIT 1",
                (title, exclude_id),
            ).fetchone()
    return row is not None


def create_snippet(
    title: str = "新しいスニペット",
    desc: str = "",
    code: str = "",
    tags: list[str] | None = None,
    use_func: int = 1,
    is_composition: int = 0,
) -> dict:
    """新規スニペット/コンポジションを挿入して返す。タイトルは既存と衝突しないよう連番で補完する。"""
    title = _unique_title(title)
    tags_json = json.dumps(tags or [], ensure_ascii=False)
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO snippets (title, desc, code, tags, use_func, is_composition)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (title, desc, code, tags_json, use_func, is_composition),
        )
        con.commit()
        row = con.execute(
            "SELECT * FROM snippets WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return _row_to_dict(row)


def update_snippet(snippet_id: int, **fields) -> dict | None:
    """指定フィールドを更新して最新レコードを返す。

    tags は list[str] を渡すと自動的に JSON に変換される。
    """
    if not fields:
        return get_snippet(snippet_id)

    # runs のみの更新（実行回数インクリメント）は updated_at を変更しない
    runs_only = set(fields.keys()) == {"runs"}
    set_parts = [] if runs_only else ["updated_at = datetime('now', 'localtime')"]
    values: list = []
    for k, v in fields.items():
        if k == "tags" and isinstance(v, list):
            v = json.dumps(v, ensure_ascii=False)
        set_parts.append(f"{k} = ?")
        values.append(v)
    values.append(snippet_id)

    sql = f"UPDATE snippets SET {', '.join(set_parts)} WHERE id = ?"
    with _conn() as con:
        con.execute(sql, values)
        con.commit()
        row = con.execute(
            "SELECT * FROM snippets WHERE id = ?", (snippet_id,)
        ).fetchone()
    return _row_to_dict(row) if row else None


def delete_snippet(snippet_id: int) -> None:
    """スニペットを削除する。"""
    with _conn() as con:
        con.execute("DELETE FROM snippets WHERE id = ?", (snippet_id,))
        con.commit()


# ---------------------------------------------------------------------------
# exec_envs — 実行環境管理
# ---------------------------------------------------------------------------
def get_exec_envs() -> list[dict]:
    """登録済み実行環境を作成日順で返す。"""
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM exec_envs ORDER BY created_at"
        ).fetchall()
    return [dict(r) for r in rows]


def get_active_env() -> dict | None:
    """アクティブな実行環境を返す。未設定なら None。"""
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM exec_envs WHERE is_active=1 LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def register_exec_env(name: str, path: str) -> dict:
    """新しい実行環境をDBに登録して返す。"""
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO exec_envs (name, path) VALUES (?, ?)",
            (name, path),
        )
        con.commit()
        row = con.execute(
            "SELECT * FROM exec_envs WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def set_active_env(env_id: int) -> None:
    """指定 ID の環境をアクティブにする（他はすべて解除）。"""
    with _conn() as con:
        con.execute("UPDATE exec_envs SET is_active=0")
        con.execute("UPDATE exec_envs SET is_active=1 WHERE id=?", (env_id,))
        con.commit()


def delete_exec_env(env_id: int) -> None:
    """実行環境をDBから削除する（ディレクトリは削除しない）。"""
    with _conn() as con:
        con.execute("DELETE FROM exec_envs WHERE id=?", (env_id,))
        con.commit()


def get_venv_info(path: str) -> tuple[str, str]:
    """(version, status) を返す。
    status は "ok" または "broken"。
    version は pyvenv.cfg から読み取る。見つからなければ "不明"。
    """
    venv_path = Path(path)
    python_exe = venv_path / "Scripts" / "python.exe"   # Windows
    if not python_exe.exists():
        python_exe = venv_path / "bin" / "python"        # Unix

    if not python_exe.exists():
        return ("不明", "broken")

    cfg = venv_path / "pyvenv.cfg"
    version = "不明"
    if cfg.exists():
        try:
            text = cfg.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = cfg.read_text(encoding="latin-1")
        for line in text.splitlines():
            if line.lower().startswith("version"):
                version = line.split("=", 1)[1].strip()
                break
    return (version, "ok")


# ---------------------------------------------------------------------------
# settings — キーバリュー設定ストア
# ---------------------------------------------------------------------------
def get_setting(key: str) -> str | None:
    """設定値を返す。未設定なら None。"""
    with _conn() as con:
        row = con.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
    return row[0] if row else None


def set_setting(key: str, value: str) -> None:
    """設定値を upsert する。"""
    with _conn() as con:
        con.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        con.commit()


def delete_setting(key: str) -> None:
    """設定値を削除する。"""
    with _conn() as con:
        con.execute("DELETE FROM settings WHERE key=?", (key,))
        con.commit()


def get_module_dirs() -> list[str]:
    """追加インポートディレクトリの一覧を返す。未設定なら空リスト。"""
    raw = get_setting("module_dirs")
    if not raw:
        return []
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []


def set_module_dirs(dirs: list[str]) -> None:
    """追加インポートディレクトリの一覧を保存する。"""
    set_setting("module_dirs", json.dumps(dirs, ensure_ascii=False))


def get_venvs_dir() -> Path:
    """venv 保存先ディレクトリを返す。設定がなければデフォルト (VENVS_DIR)。"""
    saved = get_setting("venvs_dir")
    return Path(saved) if saved else VENVS_DIR


def set_venvs_dir(path: Path) -> None:
    """venv 保存先ディレクトリを設定する。"""
    set_setting("venvs_dir", str(path))


def get_home_dir() -> str:
    """ファイルダイアログのデフォルトディレクトリを返す。未設定なら空文字列。"""
    return get_setting("home_dir") or ""


def set_home_dir(path: str) -> None:
    """ファイルダイアログのデフォルトディレクトリを設定する。"""
    if path:
        set_setting("home_dir", path)
    else:
        delete_setting("home_dir")


# ---------------------------------------------------------------------------
# secret_constants — 機密定数 (codebox.db、暗号化済み)
# ---------------------------------------------------------------------------
def get_secret_constants_meta() -> list[dict]:
    """機密定数の id, name, ord を返す (enc は含まない)。"""
    with _conn() as con:
        rows = con.execute(
            "SELECT id, name, ord FROM secret_constants ORDER BY ord, id"
        ).fetchall()
    return [dict(r) for r in rows]


def get_secret_constant_enc(sc_id: int) -> str | None:
    """暗号化済み値 (base64 Fernet token) を返す。"""
    with _conn() as con:
        row = con.execute(
            "SELECT enc FROM secret_constants WHERE id=?", (sc_id,)
        ).fetchone()
    return row[0] if row else None


def get_all_secret_constants_enc() -> list[dict]:
    """全機密定数 (id, name, enc, ord) を返す。再暗号化用。"""
    with _conn() as con:
        rows = con.execute(
            "SELECT id, name, enc, ord FROM secret_constants ORDER BY ord, id"
        ).fetchall()
    return [dict(r) for r in rows]


def add_secret_constant(name: str, enc: str) -> dict:
    """機密定数を追加して {id, name, ord} を返す。"""
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO secret_constants (name, enc) VALUES (?, ?)", (name, enc)
        )
        con.commit()
        row = con.execute(
            "SELECT id, name, ord FROM secret_constants WHERE id=?", (cur.lastrowid,)
        ).fetchone()
    return dict(row)


def update_secret_constant(sc_id: int, name: str, enc: str) -> None:
    """名前と暗号化値を更新する。"""
    with _conn() as con:
        con.execute(
            "UPDATE secret_constants SET name=?, enc=? WHERE id=?", (name, enc, sc_id)
        )
        con.commit()


def rename_secret_constant(sc_id: int, name: str) -> None:
    """名前のみ更新する (暗号化値は変更しない)。"""
    with _conn() as con:
        con.execute(
            "UPDATE secret_constants SET name=? WHERE id=?", (name, sc_id)
        )
        con.commit()


def update_secret_constant_enc_only(sc_id: int, enc: str) -> None:
    """暗号化値のみ更新する (再暗号化用)。"""
    with _conn() as con:
        con.execute(
            "UPDATE secret_constants SET enc=? WHERE id=?", (enc, sc_id)
        )
        con.commit()


def delete_secret_constant(sc_id: int) -> None:
    """機密定数を削除する。"""
    with _conn() as con:
        con.execute("DELETE FROM secret_constants WHERE id=?", (sc_id,))
        con.commit()


def reorder_secret_constants(ordered_ids: list[int]) -> None:
    """表示順を更新する。"""
    with _conn() as con:
        for i, sid in enumerate(ordered_ids):
            con.execute("UPDATE secret_constants SET ord=? WHERE id=?", (i, sid))
        con.commit()


# ---------------------------------------------------------------------------
# exec_history — 実行履歴 (codebox_history.db)
# ---------------------------------------------------------------------------
def add_history(entry: dict) -> int | None:
    """実行履歴を追加してIDを返す。snippet_title は snippet_id から自動取得。"""
    snippet = get_snippet(entry["snippet_id"])
    title   = snippet["title"] if snippet else "(削除済み)"
    with _hconn() as con:
        cur = con.execute(
            """INSERT INTO exec_history
               (snippet_id, snippet_title, return_value, stdout, error, exit_code, size_exceeded)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                entry["snippet_id"],
                title,
                entry.get("return_value"),
                entry.get("stdout"),
                entry.get("error"),
                entry.get("exit_code", 0),
                int(bool(entry.get("size_exceeded", False))),
            ),
        )
        con.commit()
        return cur.lastrowid


def get_history(snippet_id: int) -> list[dict]:
    """スニペットの実行履歴を新しい順で返す。"""
    with _hconn() as con:
        rows = con.execute(
            "SELECT * FROM exec_history WHERE snippet_id=? ORDER BY id DESC",
            (snippet_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_history() -> list[dict]:
    """全スニペットの実行履歴を新しい順に返す。"""
    with _hconn() as con:
        rows = con.execute(
            "SELECT * FROM exec_history ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_history_entry(entry_id: int) -> dict | None:
    """IDで履歴を1件取得する。"""
    with _hconn() as con:
        row = con.execute(
            "SELECT * FROM exec_history WHERE id=?", (entry_id,)
        ).fetchone()
    return dict(row) if row else None


def purge_old_history(days: int) -> int:
    """指定日数より古い履歴を削除して削除件数を返す。"""
    with _hconn() as con:
        cur = con.execute(
            "DELETE FROM exec_history"
            " WHERE executed_at < datetime('now', 'localtime', ? || ' days')",
            (f"-{days}",),
        )
        con.commit()
    return cur.rowcount


def clear_all_history(snippet_id: int | None = None) -> int:
    """履歴を全削除する。snippet_id 指定なら対象スニペットのみ。"""
    with _hconn() as con:
        if snippet_id is None:
            cur = con.execute("DELETE FROM exec_history")
        else:
            cur = con.execute(
                "DELETE FROM exec_history WHERE snippet_id=?", (snippet_id,)
            )
        con.commit()
    return cur.rowcount


def vacuum() -> None:
    """両 DB の VACUUM を実行して未使用領域を回収する。"""
    with _conn() as con:
        con.execute("VACUUM")
    with _hconn() as con:
        con.execute("VACUUM")


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------
def seed_if_empty(sample_snippets: list[dict]) -> None:
    """テーブルが空の場合のみサンプルデータを挿入する。"""
    with _conn() as con:
        count = con.execute("SELECT COUNT(*) FROM snippets").fetchone()[0]
    if count == 0:
        for s in sample_snippets:
            create_snippet(
                title=s["title"],
                desc=s.get("desc", ""),
                code=s["code"],
                tags=s.get("tags", []),
            )
