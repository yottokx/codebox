"""PIL.Image 型のシリアライザ。

対応型:
  - PIL.Image.Image (およびそのサブクラス)

シリアライズ形式:
    {
        "type":   "Image",
        "format": "PNG",          # 保存フォーマット (デフォルト PNG)
        "mode":   "RGB",          # 画像モード
        "data":   "<base64>",     # PNG/JPEG 等のバイナリを Base64 エンコードした文字列
    }
"""
from __future__ import annotations

import base64
import io

from PIL import Image

from . import register


@register(Image.Image)
class PilImageSerializer:
    _DEFAULT_FORMAT = "PNG"

    @staticmethod
    def serialize(value: Image.Image) -> dict:
        fmt = value.format or PilImageSerializer._DEFAULT_FORMAT
        # ファイルハンドルが閉じている場合(with ブロック内で return 等)でも
        # ピクセルデータがメモリに展開されていれば save() できる。
        # load() を先に呼んで遅延読み込みを強制完了させる。
        try:
            value.load()
        except Exception:
            pass  # すでに読み込み済みか、ファイルが閉じている場合はそのまま続行
        buf = io.BytesIO()
        value.save(buf, format=fmt)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "type": "Image",
            "format": fmt,
            "mode": value.mode,
            "data": encoded,
        }

    @staticmethod
    def deserialize(data: dict) -> Image.Image:
        raw = base64.b64decode(data["data"])
        img = Image.open(io.BytesIO(raw))
        img.load()  # ファイルハンドルを閉じるために即時デコード
        return img
