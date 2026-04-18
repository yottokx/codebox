# title: save_as_text
# desc: テキストをファイルに書き出す（save_file UI のサンプル）
# tags: ui, file, io
from typing import Annotated
from pathlib import Path


def save_as_text(
    text: str,
    path: Annotated[Path, {'codebox': {'ui': 'save_file', 'filter': 'テキストファイル (*.txt);;すべてのファイル (*)'}}],
) -> str:
    Path(path).write_text(text, encoding='utf-8')
    return f'保存完了: {path}  ({len(text)} 文字)'
