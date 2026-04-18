"""
ExternalLLMDialog — 外部 LLM (ChatGPT 等ブラウザ) 連携ダイアログ。

用途:
  ユーザーが要求テキストを入力 →「プロンプトをコピー」でクリップボードにコピー →
  外部 LLM に貼り付けて結果を得る → コードをコピー →「結果を貼り付け」でコード・
  タイトル・説明・タグをエディタに反映する。
"""
import re
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QClipboard
from PySide6.QtWidgets import (
    QDialog, QWidget, QLabel, QPushButton, QPlainTextEdit,
    QVBoxLayout, QHBoxLayout, QApplication, QMessageBox,
)
from .theme import BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE


# ---------------------------------------------------------------------------
# 対応型一覧（プロンプトに埋め込む）
# ---------------------------------------------------------------------------
_SUPPORTED_TYPES = [
    "int", "float", "bool", "complex", "bytes",
    "str",
    "datetime.datetime", "datetime.date", "datetime.time",
    "pathlib.Path",
    "list", "tuple", "dict", "set", "frozenset",
    "pd.DataFrame", "pd.Series",
    "PIL.Image.Image",
    "numpy.ndarray",
    "Callable",
    "None",
]

_HEADER_SCHEMA = """\
# title: <タイトル（関数名と一致・スペースなし識別子）>
# desc: <1行の説明>
# tags: <タグ1>, <タグ2>, ..."""

_HEADER_SAMPLE = """\
# title: calc_stats
# desc: リストの基本統計量を計算する
# tags: math, statistics
def calc_stats(numbers: list[float]) -> dict:
    ..."""


def build_llm_prompt(user_request: str, existing_code: str) -> str:
    """プロンプト文字列を構築して返す。"""
    types_str = "\n".join(f"  - {t}" for t in _SUPPORTED_TYPES)

    prompt = (
        f"{user_request.strip()}\n\n"
        "---\n\n"
        "以下の制約に従って Python スニペットを生成してください。\n\n"
        "【ヘッダコメント（必須）】\n"
        f"{_HEADER_SCHEMA}\n\n"
        "【コード規約】\n"
        "- 「title」の値（スペースなし識別子）と同名の関数をエントリーポイントにすること\n"
        "- 「desc」は 1 行に収めること\n"
        "- 引数・戻り値にはなるべく型ヒントを付けること\n"
        "- トップレベルに実行文（関数呼び出し・代入・print など）を含めないこと\n\n"
        "【引数・戻り値に使用できる型】\n"
        f"{types_str}\n\n"
        "【ヘッダコメントのスキーマとサンプル】\n"
        f"{_HEADER_SAMPLE}\n"
    )

    if existing_code.strip():
        prompt += (
            "\n【既存コード（改修する場合はコード全体を返すこと）】\n"
            "```python\n"
            f"{existing_code.strip()}\n"
            "```\n"
        )

    return prompt


def parse_llm_result(text: str) -> dict:
    """LLM が返したテキストからコード・title・desc・tags を抽出する。

    ヘッダコメントはコード先頭が理想だが、import 等の後にある場合も考慮して
    コード全体から # title / # desc / # tags を探す。
    """
    # ```python ... ``` ブロックがあれば中身を取り出す
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
    code = m.group(1).rstrip() if m else text.strip()

    # コード全体から # key: value 形式のコメントを検索
    meta: dict[str, str] = {}
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        inner = stripped[1:].strip()
        if ":" not in inner:
            continue
        key, _, val = inner.partition(":")
        key = key.strip().lower()
        if key in ("title", "desc", "tags") and key not in meta:
            meta[key] = val.strip()

    return {
        "code":  code,
        "title": meta.get("title", ""),
        "desc":  meta.get("desc", ""),
        "tags":  [t.strip() for t in meta.get("tags", "").split(",") if t.strip()],
    }


# ---------------------------------------------------------------------------
# ダイアログ
# ---------------------------------------------------------------------------
class ExternalLLMDialog(QDialog):
    """外部 LLM 連携ダイアログ。"""

    # 結果適用シグナル: {"code": str, "title": str, "desc": str, "tags": list[str]}
    result_applied = Signal(dict)

    def __init__(self, existing_code: str = "", parent=None):
        super().__init__(parent)
        self._existing_code = existing_code
        self.setWindowTitle("外部 LLM 連携")
        self.setMinimumSize(560, 340)
        self.setStyleSheet(BASE_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 12)
        root.setSpacing(10)

        # 説明ラベル
        info = QLabel(
            "LLM への要求を入力して「プロンプトをコピー」し、外部 LLM に貼り付けてください。\n"
            "LLM の返答（コード）をコピーしてから「結果を貼り付け」を押すとエディタに反映されます。"
        )
        info.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        info.setWordWrap(True)
        root.addWidget(info)

        # 要求入力欄
        self._request_edit = QPlainTextEdit()
        self._request_edit.setPlaceholderText("例: CSV ファイルを読み込んで各列の統計量を返す関数")
        self._request_edit.setMinimumHeight(120)
        root.addWidget(self._request_edit)

        # ボタン行
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._copy_btn = QPushButton("📋 プロンプトをコピー")
        self._copy_btn.clicked.connect(self._on_copy_prompt)

        self._paste_btn = QPushButton("✅ 結果を貼り付け")
        self._paste_btn.setObjectName("run_btn")
        self._paste_btn.clicked.connect(self._on_paste_result)

        cancel_btn = QPushButton("キャンセル")
        cancel_btn.clicked.connect(self.reject)

        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet(f"color:{SUCCESS}; font-size:9pt;")

        btn_row.addWidget(self._copy_btn)
        btn_row.addWidget(self._status_lbl)
        btn_row.addStretch()
        btn_row.addWidget(self._paste_btn)
        btn_row.addWidget(cancel_btn)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    def _on_copy_prompt(self) -> None:
        request = self._request_edit.toPlainText().strip()
        if not request:
            self._status_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
            self._status_lbl.setText("要求を入力してください")
            return
        prompt = build_llm_prompt(request, self._existing_code)
        QApplication.clipboard().setText(prompt)
        self._status_lbl.setStyleSheet(f"color:{SUCCESS}; font-size:9pt;")
        self._status_lbl.setText("✓ コピーしました")

    def _on_paste_result(self) -> None:
        text = QApplication.clipboard().text().strip()
        if not text:
            QMessageBox.warning(self, "クリップボードが空",
                                "LLM の結果をクリップボードにコピーしてから押してください。")
            return
        parsed = parse_llm_result(text)
        if not parsed["code"]:
            QMessageBox.warning(self, "解析失敗",
                                "コードを取り出せませんでした。コードブロックごとコピーしてください。")
            return
        self.result_applied.emit(parsed)
        self.accept()
