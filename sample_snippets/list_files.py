# title: list_files
# desc: フォルダを選択してファイル一覧を拡張子別に集計する（open_dir UI のサンプル）
# tags: ui, file, io
from typing import Annotated
from pathlib import Path


def list_files(
    directory: Annotated[Path, {'codebox': {'ui': 'open_dir'}}],
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for p in sorted(Path(directory).iterdir()):
        if p.is_file():
            ext = p.suffix.lower() or '(なし)'
            result.setdefault(ext, []).append(p.name)
    return result
