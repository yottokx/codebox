# title: format_table
# desc: 辞書をキー・値の整列されたテキストテーブルに整形する
# tags: text, formatting, utility
def format_table(data: dict, title: str = "") -> str:
    if not data:
        return "(空)"
    sep = "─" * 34
    lines = []
    if title:
        lines += [sep, f"  {title}", sep]
    key_w = max(len(str(k)) for k in data) + 2
    for k, v in data.items():
        lines.append(f"  {str(k):<{key_w}} {v}")
    lines.append(sep)
    return "\n".join(lines)
