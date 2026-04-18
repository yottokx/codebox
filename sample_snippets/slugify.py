# title: slugify
# desc: 文字列をURLフレンドリーなスラッグに変換
# tags: string, utility
def slugify(text: str) -> str:
    import re, unicodedata
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode()
    text = re.sub(r'[^\w\s-]', '', text).strip().lower()
    return re.sub(r'[\s_-]+', '-', text)
