# title: calc_stats
# desc: リストの基本統計量（件数・合計・平均・中央値・標準偏差・最小・最大）を計算する
# tags: math, statistics, utility
def calc_stats(numbers: list) -> dict:
    if not numbers:
        return {}
    n = len(numbers)
    mean = sum(numbers) / n
    sorted_nums = sorted(numbers)
    mid = n // 2
    median = (
        sorted_nums[mid]
        if n % 2
        else (sorted_nums[mid - 1] + sorted_nums[mid]) / 2
    )
    variance = sum((x - mean) ** 2 for x in numbers) / n
    std_dev = variance ** 0.5
    return {
        "件数":    n,
        "合計":    round(sum(numbers), 4),
        "平均":    round(mean, 4),
        "中央値":  round(median, 4),
        "標準偏差": round(std_dev, 4),
        "最小":    round(min(numbers), 4),
        "最大":    round(max(numbers), 4),
    }
