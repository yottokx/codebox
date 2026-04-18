# title: generate_numbers
# desc: 乱数リストを生成する（slider / int・float UI のサンプル）
# tags: ui, random, utility
from typing import Annotated


def generate_numbers(
    count: Annotated[int,   {'codebox': {'ui': 'slider', 'min': 1,   'max': 100,  'step': 1}}]   = 10,
    low:   Annotated[float, {'codebox': {'ui': 'slider', 'min': 0.0, 'max': 10.0, 'step': 0.1}}] = 0.0,
    high:  Annotated[float, {'codebox': {'ui': 'slider', 'min': 0.0, 'max': 10.0, 'step': 0.1}}] = 1.0,
) -> list[float]:
    import random
    return [round(random.uniform(low, high), 4) for _ in range(count)]
