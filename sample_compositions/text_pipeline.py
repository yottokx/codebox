# title: text_pipeline
# desc: テキストのクリーニング・単語頻度集計・上位語抽出をつなぐコンポジションサンプル
# tags: text, nlp, composition, sample
from typing import Annotated


def text_pipeline(
    text:  str = (
        "The quick brown fox jumps over the lazy dog. "
        "The dog barked at the fox. A fox is quick and a dog is lazy."
    ),
    top_n: Annotated[int, {"codebox": {"ui": "slider", "min": 1, "max": 20, "step": 1}}] = 5,
) -> dict:
    """
    コンポジション: テキスト処理の各ステップをスニペットに委譲する。

    呼び出すスニペット:
      clean_text(text)       → str
      count_words(text)      → dict
      top_words(freq, n)     → list[tuple[str, int]]
    """
    # 各スニペットは通常の関数として呼び出すだけでよい
    cleaned = clean_text(text)           # noqa: F821
    freq    = count_words(cleaned)       # noqa: F821
    top     = top_words(freq, top_n)     # noqa: F821

    print(f"[入力テキスト]\n{text}\n")
    print(f"[クリーニング後]\n{cleaned}\n")
    print(f"総単語数: {sum(freq.values())}  /  ユニーク語数: {len(freq)}")
    print(f"\nTop {top_n} 単語:")
    for word, cnt in top:
        bar = "█" * cnt
        print(f"  {word:<20} {bar} ({cnt})")

    return {
        "freq":   freq,
        "top":    top,
        "total":  sum(freq.values()),
        "unique": len(freq),
    }
