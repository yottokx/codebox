# title: stats_report
# desc: 乱数を生成→統計計算→テーブル整形をスニペットに委譲するコンポジションサンプル
# tags: statistics, composition, sample
from typing import Annotated


def stats_report(
    count: Annotated[int,   {"codebox": {"ui": "slider", "min": 5,   "max": 200,  "step": 5}}]   = 30,
    low:   Annotated[float, {"codebox": {"ui": "slider", "min": 0.0, "max": 50.0, "step": 0.5}}] = 0.0,
    high:  Annotated[float, {"codebox": {"ui": "slider", "min": 0.0, "max": 100.0,"step": 0.5}}] = 100.0,
) -> dict:
    """
    コンポジション: 複数のスニペットを組み合わせて統計レポートを生成する。

    呼び出すスニペット:
      generate_numbers(count, low, high) → list[float]
      calc_stats(numbers)                → dict
      format_table(data, title)          → str
    """
    # 各スニペットは通常の関数として呼び出すだけでよい
    numbers = generate_numbers(count, low, high)   # noqa: F821
    stats   = calc_stats(numbers)                  # noqa: F821
    report  = format_table(                        # noqa: F821
        stats,
        f"乱数 {count} 個の統計  (範囲: {low} 〜 {high})"
    )
    print(report)
    return stats
