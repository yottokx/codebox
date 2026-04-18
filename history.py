"""
実行履歴マネージャー。

通常モード : 履歴は DB (exec_history テーブル) に永続化される。
シークレットモード : 履歴はメモリのみに保持され、アプリ終了時に消える。

セッション内の実行順序はメモリで管理する。
前回以前の通常モード履歴は DB の id 順で十分に整列している。
"""
from __future__ import annotations

import json
from datetime import datetime

import db

_DEFAULT_MAX_BYTES      = 1_000_000   # 1 MB
_DEFAULT_RETENTION_DAYS = 14


class HistoryManager:
    """実行履歴の追加・取得・モード切替を担う。"""

    def __init__(self) -> None:
        self._secret_mode = False
        # セッション内の追加順: [(snippet_id, "db"|"secret", entry_id)]
        self._session_log: list[tuple[int, str, int]] = []
        # シークレットエントリ: {secret_id: entry_dict}
        self._secret_entries: dict[int, dict] = {}
        self._secret_counter = 0

    # ------------------------------------------------------------------
    # シークレットモード
    # ------------------------------------------------------------------
    @property
    def secret_mode(self) -> bool:
        return self._secret_mode

    def set_secret_mode(self, enabled: bool) -> None:
        self._secret_mode = enabled

    # ------------------------------------------------------------------
    # 追加
    # ------------------------------------------------------------------
    def add(self, snippet_id: int, result: dict) -> None:
        """実行結果を履歴に追加する。強制終了・no_history の場合は記録しない。"""
        if result.get("killed") or result.get("no_history"):
            return

        entry = self._build_entry(snippet_id, result)

        if self._secret_mode:
            self._secret_counter += 1
            sid = self._secret_counter
            entry["executed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._secret_entries[sid] = entry
            self._session_log.append((snippet_id, "secret", sid))
        else:
            db_id = db.add_history(entry)
            if db_id is not None:
                self._session_log.append((snippet_id, "db", db_id))

    def _build_entry(self, snippet_id: int, result: dict) -> dict:
        raw_max = db.get_setting("history_max_bytes")
        max_bytes = int(raw_max) if raw_max else _DEFAULT_MAX_BYTES

        stdout    = result.get("stdout") or ""
        rv_typed  = result.get("return_value_typed")   # _runner.py が設定
        error     = result.get("error")
        exit_code = result.get("exit_code", 0)

        # return_value_typed がなければ基本型から生成 (フォールバック)
        if rv_typed is None and not error:
            try:
                import serializers
                rv_typed = serializers.serialize(result.get("return_value"))
            except Exception:
                rv = result.get("return_value")
                rv_typed = {"type": "str", "value": repr(rv)} if rv is not None else None

        rv_json = (
            json.dumps(rv_typed, ensure_ascii=False)
            if rv_typed is not None
            else None
        )

        # 戻り値と標準出力の合計サイズで判断する
        total = len((rv_json or "").encode()) + len(stdout.encode())
        size_exceeded = total > max_bytes

        return {
            "snippet_id":    snippet_id,
            "return_value":  None if size_exceeded else rv_json,
            "stdout":        None if size_exceeded else (stdout or None),
            "error":         error,
            "exit_code":     exit_code,
            "size_exceeded": size_exceeded,
        }

    # ------------------------------------------------------------------
    # 取得
    # ------------------------------------------------------------------
    def get_all(self) -> list[dict]:
        """全スニペットの実行履歴を実行順（新しい順）で返す。

        セッション内エントリ (DB + シークレット混在) → セッション前の DB エントリ
        という順序で結合する。各エントリに snippet_title を付加する。
        """
        session_entries: list[dict] = []
        session_db_ids:  set[int]   = set()

        for snippet_id, source, eid in reversed(self._session_log):
            snippet = db.get_snippet(snippet_id)
            title   = snippet["title"] if snippet else "(削除済み)"
            if source == "db":
                entry = db.get_history_entry(eid)
                if entry:
                    session_entries.append(
                        {**entry, "secret": False, "snippet_title": title}
                    )
                    session_db_ids.add(eid)
            else:
                e = self._secret_entries.get(eid)
                if e:
                    session_entries.append(
                        {**e, "secret": True, "id": f"s{eid}", "snippet_title": title}
                    )

        old_entries = [
            {**e, "secret": False}
            for e in db.get_all_history()
            if e["id"] not in session_db_ids
        ]

        return session_entries + old_entries
