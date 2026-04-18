# title: encode_text
# desc: テキストを選択したエンコーディングでバイト列に変換する（dropdown / Literal UI のサンプル）
# tags: ui, string, encoding
from typing import Annotated, Literal


def encode_text(
    text: str,
    encoding: Annotated[Literal['utf-8', 'utf-16', 'shift_jis', 'euc-jp', 'ascii'],
                        {'codebox': {'ui': 'dropdown'}}] = 'utf-8',
) -> bytes:
    return text.encode(encoding)
