# title: html_report
# desc: ディレクトリのファイル一覧をHTMLレポートとして生成する（html preview UIのサンプル）
# tags: ui, html, file, io
from typing import Annotated
from pathlib import Path


def html_report(
    directory: Annotated[Path, {'codebox': {'ui': 'open_dir'}}],
) -> Annotated[str, {'codebox': {'preview_style': 'html', 'no_history': True}}]:
    p = Path(directory)
    rows = ""
    for i, f in enumerate(sorted(p.iterdir())):
        kind = "📁" if f.is_dir() else "📄"
        size = f"-" if f.is_dir() else f"{f.stat().st_size:,} B"
        bg = "#1e1e2e" if i % 2 == 0 else "#181825"
        rows += (
            f"<tr style='background:{bg}'>"
            f"<td>{kind} {f.name}</td>"
            f"<td style='text-align:right;color:#a6adc8'>{size}</td>"
            f"</tr>"
        )
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ background:#1e1e2e; color:#cdd6f4;
         font-family:'Segoe UI',sans-serif; padding:16px; margin:0; }}
  h2   {{ color:#89b4fa; margin-bottom:12px; }}
  table {{ border-collapse:collapse; width:100%; font-size:13px; }}
  td   {{ padding:5px 10px; }}
</style>
</head>
<body>
  <h2>📂 {p.name}</h2>
  <table>{rows}</table>
</body>
</html>"""
