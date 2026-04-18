# title: file_info
# desc: ファイルを選択して名前・サイズ・更新日時を返す（open_file UI のサンプル）
# tags: ui, file, io
from typing import Annotated
from pathlib import Path


def file_info(
    path: Annotated[Path, {'codebox': {'ui': 'open_file', 'filter': 'すべてのファイル (*)'}}],
) -> dict:
    import datetime
    p = Path(path)
    st = p.stat()
    return {
        'name':     p.name,
        'suffix':   p.suffix,
        'bytes':    st.st_size,
        'modified': datetime.datetime.fromtimestamp(st.st_mtime).isoformat(),
    }
