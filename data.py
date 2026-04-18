"""
Tag utilities and seed data for Python Toolbox.

SAMPLE_SNIPPETS — DBが空のときのシードデータ。
TAG_COLORS      — タグ表示色のマッピング。
"""

# sample_snippets/ フォルダ内の .py ファイルからシードデータを動的に読み込む。
# 各ファイルの先頭コメント行でメタデータを指定する:
#   # title: <タイトル>
#   # desc:  <説明>
#   # tags:  <カンマ区切りタグ>
def _load_sample_snippets() -> list[dict]:
    from pathlib import Path
    snippets: list[dict] = []
    folder = Path(__file__).parent / "sample_snippets"
    for path in sorted(folder.glob("*.py")):
        code = path.read_text(encoding="utf-8")
        meta: dict[str, str] = {}
        for line in code.splitlines():
            if not line.startswith("#"):
                break
            if ":" in line:
                key, _, val = line[1:].partition(":")
                meta[key.strip()] = val.strip()
        snippets.append({
            "title": meta.get("title", path.stem),
            "desc":  meta.get("desc", ""),
            "tags":  [t.strip() for t in meta.get("tags", "").split(",") if t.strip()],
            "code":  code,
        })
    return snippets

SAMPLE_SNIPPETS: list[dict] = _load_sample_snippets()

_ALL_TAG_FREQ: dict[str, int] = {}
for _s in SAMPLE_SNIPPETS:
    for _t in _s["tags"]:
        _ALL_TAG_FREQ[_t] = _ALL_TAG_FREQ.get(_t, 0) + 1

# フォールバック用。実行時は db.get_tag_freq() を使うこと
POPULAR_TAGS: list[str] = sorted(_ALL_TAG_FREQ, key=lambda t: -_ALL_TAG_FREQ[t])
ALL_TAGS: list[str] = sorted(_ALL_TAG_FREQ.keys())

# Catppuccin Mocha から彩度・輝度が十分な色だけを厳選したパレット。
# 全タグをハッシュで割り当てることで、未登録タグも同等の視認性を保つ。
_TAG_PALETTE: list[str] = [
    "#89b4fa",  # blue
    "#a6e3a1",  # green
    "#fab387",  # peach
    "#cba6f7",  # mauve
    "#89dceb",  # sky
    "#f5c2e7",  # pink
    "#f38ba8",  # red
    "#74c7ec",  # sapphire
    "#94e2d5",  # teal
    "#eba0ac",  # flamingo
    "#b4befe",  # lavender
    "#a6da95",  # green (variant)
]


def tag_color(tag: str) -> str:
    return _TAG_PALETTE[hash(tag) % len(_TAG_PALETTE)]
