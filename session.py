"""
アプリケーションセッションの共有状態。
UI モジュール間の循環インポートを避けるため、UI に依存しない独立モジュールとして定義する。
"""

_master_pw: str | None = None


def get_session_master_pw() -> str | None:
    """起動時に入力・検証済みのマスターパスワードを返す。未入力なら None。"""
    return _master_pw


def set_session_master_pw(pw: str | None) -> None:
    global _master_pw
    _master_pw = pw
