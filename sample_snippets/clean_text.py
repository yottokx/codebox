# title: clean_text
# desc: テキストを正規化する（小文字化・記号除去・連続空白を単一化）
# tags: text, nlp, utility
import re


def clean_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)   # 記号 → スペース
    text = re.sub(r"\s+", " ", text)        # 連続空白 → 1つ
    return text.strip()
