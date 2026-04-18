# title: count_words
# desc: テキスト中の単語頻度を集計して頻度降順の辞書を返す
# tags: text, nlp, utility
def count_words(text: str) -> dict:
    freq: dict[str, int] = {}
    for word in text.split():
        freq[word] = freq.get(word, 0) + 1
    return dict(sorted(freq.items(), key=lambda x: -x[1]))
