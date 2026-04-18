# title: filter_lines
# desc: テキストから指定ログレベルを含む行だけ抽出する（dropdown / str+items UI のサンプル）
# tags: ui, string, log
from typing import Annotated


def filter_lines(
    text: str,
    level: Annotated[str, {'codebox': {'ui': 'dropdown',
                                       'items': ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']}}]
           = 'WARNING',
) -> list[str]:
    return [line for line in text.splitlines() if level in line]
