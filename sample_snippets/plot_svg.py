# title: plot_svg
# desc: matplotlibでグラフを作成しSVGとして返す（SVG preview UIのサンプル）
# tags: ui, svg, matplotlib, plot
import io
from typing import Annotated


def plot_svg(
    title: str = "sin / cos",
    n_points: int = 300,
) -> Annotated[str, {"codebox": {"preview_style": "svg", 'no_history': True}}]:
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "path"  # テキストをパスに変換し font <use> 参照を排除
    import matplotlib.pyplot as plt
    import numpy as np

    x = np.linspace(0, 2 * np.pi, n_points)

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(x, np.sin(x), label="sin(x)", linewidth=1.8)
    ax.plot(x, np.cos(x), label="cos(x)", linewidth=1.8, linestyle="--")
    ax.set_title(title)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
