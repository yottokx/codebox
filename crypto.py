"""
暗号化ユーティリティ。
マスターパスワードから PBKDF2 で Fernet キーを導出し、
プロキシパスワード等の秘匿情報を暗号化・復号する。
"""
import base64
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# OWASP 推奨イテレーション数 (2024)
_PBKDF2_ITERATIONS = 600_000
# 検証用プレーンテキスト (マスターパスワードの正否確認に使用)
_VERIFY_PLAINTEXT = b"PYTHON_TOOLBOX_VERIFY_v1"


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------
def _derive_key(master_password: str, salt: bytes) -> Fernet:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_ITERATIONS,
    )
    key = base64.urlsafe_b64encode(kdf.derive(master_password.encode("utf-8")))
    return Fernet(key)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def generate_salt() -> bytes:
    """ランダムな 16 バイトのソルトを生成する。"""
    return os.urandom(16)


def make_verify_token(master_password: str, salt: bytes) -> bytes:
    """マスターパスワード検証用 Fernet トークンを生成する。"""
    return _derive_key(master_password, salt).encrypt(_VERIFY_PLAINTEXT)


def verify_master_password(master_password: str, verify_token: bytes, salt: bytes) -> bool:
    """入力されたマスターパスワードが正しいか検証する。"""
    try:
        plaintext = _derive_key(master_password, salt).decrypt(verify_token)
        return plaintext == _VERIFY_PLAINTEXT
    except (InvalidToken, Exception):
        return False


def encrypt(plaintext: str, master_password: str, salt: bytes) -> bytes:
    """平文文字列を Fernet で暗号化してトークン (bytes) を返す。"""
    return _derive_key(master_password, salt).encrypt(plaintext.encode("utf-8"))


def decrypt(token: bytes, master_password: str, salt: bytes) -> str:
    """Fernet トークンを復号して平文文字列を返す。
    パスワードが誤っている場合は InvalidToken を送出する。
    """
    return _derive_key(master_password, salt).decrypt(token).decode("utf-8")
