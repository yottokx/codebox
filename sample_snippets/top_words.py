# title: top_words
# desc: 単語頻度辞書から出現回数の多い上位 N 語を (単語, 回数) のリストで返す
# tags: text, nlp, utility
from typing import Annotated


def top_words(
    freq: dict,
    n: Annotated[int, {"codebox": {"ui": "slider", "min": 1, "max": 30, "step": 1}}] = 10,
) -> list:
    items = sorted(freq.items(), key=lambda x: -x[1])
    return items[:n]
