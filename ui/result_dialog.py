"""
実行結果ダイアログ。

ResultDialog — 戻り値タブ + 出力タブの2タブ構成。
  戻り値タブ:
    スカラー型   → テキスト表示
    コレクション型 → ツリー + 右側プレビュー (クリックで表示、右クリックで送るメニュー)
    Image        → 画像表示
    DataFrame/Series/Index → テーブル表示
  出力タブ: stdout/stderr テキスト
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QTimer, Signal, QByteArray, QMimeData
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QFileDialog, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .theme import ACCENT, BG, BG2, DANGER, FG, FG2, SEL, BASE_STYLE


# ---------------------------------------------------------------------------
# 型分類
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 送る — return type → 受け入れ可能な型ヒント文字列のマッピング
# ---------------------------------------------------------------------------
_TYPE_TO_HINTS: dict[str, set[str]] = {
    "int":       {"int"},
    "float":     {"float"},
    "bool":      {"bool"},
    "complex":   {"complex"},
    "bytes":     {"bytes"},
    "str":       {"str"},
    "datetime":  {"datetime", "datetime.datetime"},
    "date":      {"date", "datetime.date"},
    "time":      {"time", "datetime.time"},
    "timedelta": {"timedelta"},
    "Path":      {"Path", "pathlib.Path", "PurePath", "pathlib.PurePath"},
    "DataFrame": {"DataFrame", "pd.DataFrame", "pandas.DataFrame"},
    "Series":    {"Series", "pd.Series", "pandas.Series"},
    "Index":     {"Index", "pd.Index", "pandas.Index"},
    "Image":     {"Image", "PIL.Image", "PIL.Image.Image"},
    "ndarray":   {"ndarray", "np.ndarray", "numpy.ndarray"},
    "list":      {"list"},
    "tuple":     {"tuple"},
    "dict":      {"dict"},
    "set":       {"set"},
    "frozenset": {"frozenset"},
    # numpy 整数スカラーは int として扱う
    "int8":  {"int"}, "int16": {"int"}, "int32": {"int"}, "int64": {"int"},
    "uint8": {"int"}, "uint16":{"int"}, "uint32":{"int"}, "uint64":{"int"},
    # numpy 浮動小数スカラー
    "float16": {"float"}, "float32": {"float"}, "float64": {"float"},
    "bool_":   {"bool"},
}


def _find_sendable(rv_type: str) -> list[tuple[dict, list[tuple[int, str]]]]:
    """rv_type に対応する型ヒントを持つスニペットを検索する。

    Returns: [(snippet_dict, [(arg_idx, arg_name), ...]), ...]
    """
    import db
    import executor

    accepted = _TYPE_TO_HINTS.get(rv_type, set())
    if not accepted:
        return []

    results = []
    for snippet in db.get_all_snippets():
        if not snippet.get("use_func", 1):
            continue
        code      = snippet.get("code", "")
        func_name = executor.sanitize_title(snippet.get("title", ""))
        params    = executor.get_func_params(code, func_name)
        if not params:
            continue
        import_map = executor.build_import_map(code)
        alias_map  = executor.build_alias_map(code)
        matching = [
            (i, name)
            for i, (name, _default, hint) in enumerate(params)
            if hint is not None
            and executor.resolve_hint(executor.resolve_alias(hint, alias_map), import_map) in accepted
        ]
        if matching:
            results.append((snippet, matching))
    return results


_SCALAR_TYPES = {
    "NoneType", "bool", "int", "float", "complex", "str", "bytes",
    "datetime", "date", "time", "timedelta", "Path",
    "Enum",
    # numpy スカラー
    "int8", "int16", "int32", "int64",
    "uint8", "uint16", "uint32", "uint64",
    "float16", "float32", "float64",
    "bool_", "str_", "bytes_", "complex64", "complex128",
    "longdouble", "clongdouble",
}
_COLLECTION_TYPES = {"list", "tuple", "dict", "set", "frozenset"}
_IMAGE_TYPES      = {"Image"}
_TABLE_TYPES      = {"DataFrame", "Series", "Index"}


# ---------------------------------------------------------------------------
# 型サマリー (上部バー用)
# ---------------------------------------------------------------------------
def _type_summary(typed: dict | None) -> str:
    """戻り値タブの上部に表示する「型名: 概要」文字列を返す。"""
    if typed is None:
        return ""
    t = typed.get("type", "?")
    if t == "NoneType":
        return "NoneType"
    if t in ("bool", "int", "float"):
        return f"{t}:  {typed.get('value', '')}"
    if t == "complex":
        v = typed.get("value", {})
        return f"complex:  ({v.get('real', 0)}+{v.get('imag', 0)}j)"
    if t == "str":
        s = typed.get("value", "")
        preview = repr(s[:50] + "…" if len(s) > 50 else s)
        return f"str:  {preview}"
    if t == "bytes":
        n = len(base64.b64decode(typed.get("value", "")))
        return f"bytes:  {n} B"
    if t == "Image":
        return f"Image:  {typed.get('format', '?')}, {typed.get('mode', '?')}"
    if t == "DataFrame":
        try:
            data = json.loads(typed["json"])
            rows = len(data.get("data", []))
            cols = len(data.get("columns", []))
            return f"DataFrame:  {rows} 行 × {cols} 列"
        except Exception:
            return "DataFrame"
    if t == "Series":
        try:
            data = json.loads(typed["json"])
            n = len(data.get("data", []))
            name = typed.get("name") or ""
            return f"Series:  {n} 要素" + (f"  [{name}]" if name else "")
        except Exception:
            return "Series"
    if t == "Index":
        return f"Index:  {len(typed.get('data', []))} 要素"
    if t in ("list", "tuple", "set", "frozenset"):
        return f"{t}:  {len(typed.get('value', []))} 要素"
    if t == "dict":
        return f"dict:  {len(typed.get('value', []))} キー"
    if t in ("datetime", "date", "time", "timedelta"):
        return f"{t}:  {typed.get('value', '')}"
    if t == "Path":
        return f"Path:  {typed.get('value', '')}"
    if t == "Enum":
        return f"Enum ({typed.get('class', '')}):  {typed.get('value', '')}"
    if t == "__unserializable__":
        return f"(シリアライズ不可):  {typed.get('typename', '?')}"
    # numpy スカラー等
    v = typed.get("value")
    return f"{t}:  {v}" if v is not None else t


# ---------------------------------------------------------------------------
# ショートラベル生成
# ---------------------------------------------------------------------------
def _short_label(typed: dict, max_len: int = 60) -> str:
    t = typed.get("type", "?")
    if t == "NoneType":
        return "None"
    if t in ("bool", "int", "float"):
        return str(typed.get("value", ""))
    if t == "str":
        s = typed.get("value", "")
        if len(s) > max_len:
            s = s[:max_len] + "…"
        return repr(s)
    if t == "bytes":
        n = len(base64.b64decode(typed.get("value", "")))
        return f"<bytes {n}B>"
    if t == "complex":
        v = typed.get("value", {})
        return f"({v.get('real', 0)}+{v.get('imag', 0)}j)"
    if t in ("datetime", "date", "time", "timedelta"):
        return str(typed.get("value", ""))
    if t == "Path":
        return str(typed.get("value", ""))
    if t == "Enum":
        return f"{typed.get('class', '')}({typed.get('value', '')})"
    if t == "Image":
        return f"<Image mode={typed.get('mode', '?')}>"
    if t == "DataFrame":
        try:
            data = json.loads(typed["json"])
            rows = len(data.get("data", []))
            cols = len(data.get("columns", []))
            return f"<DataFrame {rows}×{cols}>"
        except Exception:
            return "<DataFrame>"
    if t == "Series":
        try:
            data = json.loads(typed["json"])
            rows = len(data.get("data", []))
            return f"<Series len={rows}>"
        except Exception:
            return "<Series>"
    if t == "Index":
        return f"<Index len={len(typed.get('data', []))}>"
    if t == "list":
        return f"list[{len(typed.get('value', []))}]"
    if t == "tuple":
        return f"tuple[{len(typed.get('value', []))}]"
    if t in ("set", "frozenset"):
        return f"{t}{{{len(typed.get('value', []))}}}"
    if t == "dict":
        return f"dict{{{len(typed.get('value', []))}}}"
    if t == "__unserializable__":
        return f"<{typed.get('typename', '?')}>"
    v = typed.get("value")
    if v is not None:
        return str(v)
    return f"<{t}>"


# ---------------------------------------------------------------------------
# プレビューウィジェット生成
# ---------------------------------------------------------------------------
def _make_preview_widget(typed: dict | None) -> QWidget:
    if typed is None:
        lbl = QLabel("(値なし)")
        lbl.setStyleSheet(f"color:{FG2}; padding:8px;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return lbl

    t = typed.get("type", "")
    if t in _IMAGE_TYPES:
        return _make_image_widget(typed)
    if t in _TABLE_TYPES:
        return _make_table_widget(typed)
    if t in _COLLECTION_TYPES:
        return _CollectionWidget(typed)
    return _make_scalar_widget(typed)


def _return_hint_preview_style(return_hint: str) -> str | None:
    """Annotated[X, {'codebox': {'preview_style': '...'}}] から preview_style を返す。"""
    import ast as _ast
    s = return_hint.strip()
    if not (s.startswith("Annotated[") and s.endswith("]")):
        return None
    inner = s[10:-1]
    depth = 0
    for i, ch in enumerate(inner):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            try:
                meta = _ast.literal_eval(inner[i + 1:].strip())
                if isinstance(meta, dict):
                    cb = meta.get("codebox")
                    if isinstance(cb, dict):
                        return cb.get("preview_style")
            except Exception:
                pass
            return None
    return None


def _copy_svg_as_vector(svg_str: str, clipboard) -> None:
    """SVG を image/svg+xml MIME タイプでクリップボードに配置する。

    PowerPoint 2016+ / LibreOffice など image/svg+xml を認識するアプリは
    ベクター画像として貼り付けられる。
    QSvgRenderer は <use> フォント参照を解釈できないため PNG フォールバックは使用しない。
    """
    mime = QMimeData()
    mime.setData("image/svg+xml", QByteArray(svg_str.encode("utf-8")))
    clipboard.setMimeData(mime)


def _make_svg_widget(svg_str: str) -> QWidget:
    """SVG を HTML に埋め込んで QWebEngineView で表示する。
    QSvgWidget は <use> フォント参照など一部の SVG 機能を解釈できないため使用しない。
    """
    html = (
        '<!DOCTYPE html><html><body style="margin:0;padding:0;'
        f'background:{BG2};">' + svg_str + '</body></html>'
    )
    return _make_html_widget(html)


def _make_html_widget(html: str) -> QWidget:
    """HTML 文字列を QWebEngineView で表示するウィジェットを返す。
    WebEngine が使えない場合はプレーンテキストにフォールバックする。
    """
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView
        view = QWebEngineView()
        view.setHtml(html)
        return view
    except Exception:
        w = QPlainTextEdit(html)
        w.setReadOnly(True)
        w.setStyleSheet(f"background:{BG2}; color:{FG}; border:none; padding:4px;")
        return w


def _make_scalar_widget(typed: dict) -> QWidget:
    t = typed.get("type", "")
    if t == "NoneType":
        text = "None"
    elif t == "__unserializable__":
        text = f"シリアライズ未対応の型: {typed.get('typename', '?')}"
    elif t == "str":
        text = typed.get("value", "")
    elif t == "bytes":
        raw = base64.b64decode(typed.get("value", ""))
        if len(raw) <= 256:
            text = f"bytes ({len(raw)}B):\n" + raw.hex(" ")
        else:
            text = f"bytes ({len(raw)}B)"
    else:
        text = _short_label(typed, max_len=100_000)

    w = QPlainTextEdit(text)
    w.setReadOnly(True)
    w.setStyleSheet(f"background:{BG2}; color:{FG}; border:none; padding:4px;")
    return w


class _ImageLabel(QLabel):
    """リサイズ時に pixmap を自動スケールする QLabel。"""
    def __init__(self, pix: QPixmap, parent=None):
        super().__init__(parent)
        self._src_pix = pix
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(1, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._src_pix.isNull():
            self.setPixmap(self._src_pix.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))


def _make_image_widget(typed: dict) -> QWidget:
    lbl_wrap = QWidget()
    layout = QVBoxLayout(lbl_wrap)
    layout.setContentsMargins(0, 0, 0, 0)
    try:
        raw = base64.b64decode(typed["data"])
        pix = QPixmap()
        if pix.loadFromData(raw):
            img_lbl = _ImageLabel(pix)
            layout.addWidget(img_lbl)
        else:
            lbl = QLabel("(画像の読み込みに失敗しました)")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color:{FG2}; padding:8px;")
            layout.addWidget(lbl)
    except Exception as e:
        lbl = QLabel(f"(画像エラー: {e})")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(f"color:{FG2}; padding:8px;")
        layout.addWidget(lbl)
    lbl_wrap.setStyleSheet(f"background:{BG2};")
    return lbl_wrap


def _make_table_widget(typed: dict) -> QWidget:
    t = typed.get("type", "")
    tbl = QTableWidget()
    tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tbl.setStyleSheet(
        f"QTableWidget {{ gridline-color:{SEL}; background:{BG2}; }}"
        f"QTableWidget::item {{ color:{FG}; padding:1px 4px; }}"
        f"QHeaderView::section {{ background:{BG}; color:{FG2}; padding:2px 4px;"
        f" border:none; border-bottom:1px solid {SEL}; }}"
    )
    tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    tbl.horizontalHeader().setStretchLastSection(True)
    tbl.verticalHeader().setDefaultSectionSize(22)
    tbl.verticalHeader().setVisible(False)

    try:
        if t == "DataFrame":
            data    = json.loads(typed["json"])
            columns = data.get("columns", [])
            rows    = data.get("data", [])   # list[list]
            index   = data.get("index", [])
            tbl.setColumnCount(len(columns) + 1)
            tbl.setHorizontalHeaderItem(0, QTableWidgetItem("index"))
            for c, col in enumerate(columns):
                tbl.setHorizontalHeaderItem(c + 1, QTableWidgetItem(str(col)))
            tbl.setRowCount(len(rows))
            for r, row in enumerate(rows):
                idx_item = QTableWidgetItem(str(index[r]) if r < len(index) else "")
                idx_item.setForeground(QColor(FG2))
                tbl.setItem(r, 0, idx_item)
                for c, val in enumerate(row):
                    tbl.setItem(r, c + 1, QTableWidgetItem("" if val is None else str(val)))
        elif t == "Series":
            data   = json.loads(typed["json"])
            values = data.get("data", [])    # list (フラット)
            index  = data.get("index", [])
            name   = typed.get("name") or "value"
            tbl.setColumnCount(2)
            tbl.setHorizontalHeaderItem(0, QTableWidgetItem("index"))
            tbl.setHorizontalHeaderItem(1, QTableWidgetItem(str(name)))
            tbl.setRowCount(len(values))
            for r, val in enumerate(values):
                idx_item = QTableWidgetItem(str(index[r]) if r < len(index) else "")
                idx_item.setForeground(QColor(FG2))
                tbl.setItem(r, 0, idx_item)
                tbl.setItem(r, 1, QTableWidgetItem("" if val is None else str(val)))
        elif t == "Index":
            data = typed.get("data", [])
            name = typed.get("name") or "index"
            tbl.setColumnCount(1)
            tbl.setHorizontalHeaderItem(0, QTableWidgetItem(name))
            tbl.setRowCount(len(data))
            for r, val in enumerate(data):
                tbl.setItem(r, 0, QTableWidgetItem(str(val)))
    except Exception as e:
        tbl.setColumnCount(1)
        tbl.setRowCount(1)
        tbl.setItem(0, 0, QTableWidgetItem(f"表示エラー: {e}"))
    return tbl


class _CollectionWidget(QSplitter):
    """コレクション型: 左ツリー + 右プレビュー のスプリットウィジェット。"""

    def __init__(self, typed: dict, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setStyleSheet(f"QSplitter::handle {{ background:{SEL}; width:1px; }}")
        self._selected_rv: dict | None = None

        # ── 左: ツリー ──────────────────────────────────────────────────────
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setStyleSheet(
            f"QTreeWidget {{ background:{BG2}; border:none; outline:none; }}"
            f"QTreeWidget::item {{ padding:3px 4px; }}"
            f"QTreeWidget::item:selected {{ background:{SEL}; color:{FG}; }}"
            f"QTreeWidget::item:hover:!selected {{ background:{BG}; }}"
        )
        tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tree.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        root_item = QTreeWidgetItem([_short_label(typed)])
        root_item.setData(0, Qt.ItemDataRole.UserRole, typed)
        _populate_tree(root_item, typed)
        tree.invisibleRootItem().addChild(root_item)
        tree.expandToDepth(0)

        # ── 右: プレビューエリア ──────────────────────────────────────────
        preview_wrap = QWidget()
        preview_wrap.setStyleSheet(f"background:{BG};")
        preview_layout = QVBoxLayout(preview_wrap)
        preview_layout.setContentsMargins(0, 0, 0, 0)

        placeholder = QLabel("← 項目を選択してプレビュー")
        placeholder.setStyleSheet(f"color:{FG2}; padding:8px;")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(placeholder)

        _current = [None]

        def _set_preview(w: QWidget) -> None:
            old = _current[0]
            if old is not None:
                preview_layout.removeWidget(old)
                old.deleteLater()
            _current[0] = w
            placeholder.setVisible(False)
            preview_layout.addWidget(w)

        def _on_clicked(item: QTreeWidgetItem, _col: int) -> None:
            sub = item.data(0, Qt.ItemDataRole.UserRole)
            if sub is None:
                return
            # コレクション型はツリー側で展開するため、右ペインでは再分割しない
            if sub.get("type") in _COLLECTION_TYPES:
                self._selected_rv = None
                lbl = QLabel(_short_label(sub))
                lbl.setStyleSheet(f"color:{FG2}; padding:8px;")
                lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                _set_preview(lbl)
            else:
                self._selected_rv = sub
                _set_preview(_make_preview_widget(sub))

        tree.itemClicked.connect(_on_clicked)

        self.addWidget(tree)
        self.addWidget(preview_wrap)
        self.setSizes([220, 380])

    def selected_rv_data(self) -> dict | None:
        """選択中のスカラー/テーブル/画像アイテムを返す。未選択・コレクション選択時は None。"""
        return self._selected_rv


def _populate_tree(parent: QTreeWidgetItem, typed: dict) -> None:
    """typed シリアライズデータを QTreeWidgetItem に再帰展開する。"""
    t = typed.get("type", "")
    if t in ("list", "tuple"):
        for i, child in enumerate(typed.get("value", [])):
            label = f"[{i}]  {_short_label(child)}"
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, child)
            if child.get("type") in _COLLECTION_TYPES:
                _populate_tree(item, child)
            parent.addChild(item)
    elif t == "dict":
        for k_typed, v_typed in typed.get("value", []):
            key_str = _short_label(k_typed, max_len=40)
            val_str = _short_label(v_typed, max_len=40)
            label = f"{key_str}:  {val_str}"
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, v_typed)
            if v_typed.get("type") in _COLLECTION_TYPES:
                _populate_tree(item, v_typed)
            parent.addChild(item)
    elif t in ("set", "frozenset"):
        for i, child in enumerate(typed.get("value", [])):
            label = _short_label(child)
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, child)
            if child.get("type") in _COLLECTION_TYPES:
                _populate_tree(item, child)
            parent.addChild(item)


# ---------------------------------------------------------------------------
# エクスポートヘルパー
# ---------------------------------------------------------------------------
def _to_separated_text(
    typed: dict,
    sep: str = "\t",
    *,
    header: bool = True,
    index: bool = True,
) -> str:
    """DataFrame / Series / Index を区切り文字テキストに変換する。

    header: 列名行を含めるか
    index:  インデックス列を含めるか
    """
    t = typed.get("type", "")
    try:
        if t == "DataFrame":
            data    = json.loads(typed["json"])
            columns = data.get("columns", [])
            rows    = data.get("data", [])
            idx_col = data.get("index", [])
            lines = []
            if header:
                head_cells = ([""] if index else []) + [str(c) for c in columns]
                lines.append(sep.join(head_cells))
            for r, row in enumerate(rows):
                cells = []
                if index:
                    cells.append(str(idx_col[r]) if r < len(idx_col) else "")
                cells += ["" if v is None else str(v) for v in row]
                lines.append(sep.join(cells))
            return "\n".join(lines)
        if t == "Series":
            data   = json.loads(typed["json"])
            values = data.get("data", [])
            idx_col = data.get("index", [])
            name   = typed.get("name") or "value"
            lines  = []
            if header:
                lines.append(sep.join((["index"] if index else []) + [str(name)]))
            for r, val in enumerate(values):
                cells = []
                if index:
                    cells.append(str(idx_col[r]) if r < len(idx_col) else "")
                cells.append("" if val is None else str(val))
                lines.append(sep.join(cells))
            return "\n".join(lines)
        if t == "Index":
            name = typed.get("name") or "index"
            data = typed.get("data", [])
            lines = ([str(name)] if header else []) + [str(v) for v in data]
            return "\n".join(lines)
    except Exception:
        pass
    return ""


def _typed_to_python(typed: dict):
    """typed シリアライズデータをネイティブ Python 値に変換する (JSON エクスポート用)。"""
    t = typed.get("type", "")
    if t == "NoneType":
        return None
    if t in ("int", "float", "bool", "str"):
        return typed.get("value")
    if t == "complex":
        v = typed.get("value", {})
        return [v.get("real", 0), v.get("imag", 0)]
    if t in ("datetime", "date", "time", "timedelta", "Path", "Enum"):
        return str(typed.get("value", ""))
    if t in ("list", "tuple"):
        return [_typed_to_python(v) for v in typed.get("value", [])]
    if t == "dict":
        return {str(_typed_to_python(k)): _typed_to_python(v)
                for k, v in typed.get("value", [])}
    if t in ("set", "frozenset"):
        return [_typed_to_python(v) for v in typed.get("value", [])]
    v = typed.get("value")
    if v is not None:
        return v
    return typed


# ---------------------------------------------------------------------------
# ResultDialog
# ---------------------------------------------------------------------------
class ResultDialog(QDialog):
    """実行結果ダイアログ (戻り値タブ + 出力タブ + 戻り値(JSON)タブ)。"""

    # (snippet_id, arg_idx, rv_data)
    send_requested = Signal(int, int, dict)

    def __init__(
        self,
        result: dict,
        snippet_title: str = "",
        parent=None,
        *,
        window_title: str | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(
            window_title
            or (f"実行結果 — {snippet_title}" if snippet_title else "実行結果")
        )
        self.resize(760, 520)
        self.setStyleSheet(BASE_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(4)

        tabs = QTabWidget()
        tabs.addTab(self._build_retval_tab(result), "戻り値")
        tabs.addTab(self._build_output_tab(result), "出力")
        tabs.addTab(self._build_json_tab(result), "戻り値 (JSON)")
        root.addWidget(tabs)

    # ------------------------------------------------------------------
    @classmethod
    def from_entry(cls, entry: dict, parent=None) -> "ResultDialog":
        """実行履歴 entry から ResultDialog を生成する。"""
        rv_json       = entry.get("return_value")
        size_exceeded = bool(entry.get("size_exceeded"))

        try:
            typed = json.loads(rv_json) if (rv_json and not size_exceeded) else None
        except Exception:
            typed = None

        if size_exceeded:
            error_msg = "(未保存: 戻り値と標準出力の合計サイズが上限を超えました)"
        else:
            error_msg = entry.get("error")

        result = {
            "return_value_typed": typed,
            "stdout":             entry.get("stdout") or "",
            "error":              error_msg,
            "return_value":       None,
            "_rv_json_raw":       rv_json,   # JSON タブ用
        }

        parts = ["実行履歴"]
        snippet_title = entry.get("snippet_title", "")
        if snippet_title:
            parts.append(snippet_title)
        ts = (entry.get("executed_at") or "")[:19]
        if ts:
            parts.append(ts)
        if entry.get("secret"):
            parts.append("🔒")
        win_title = "  —  ".join(parts[:2]) + ("   " + "  ".join(parts[2:]) if len(parts) > 2 else "")

        return cls(result, snippet_title, parent, window_title=win_title)

    # ------------------------------------------------------------------
    def _build_retval_tab(self, result: dict) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setContentsMargins(6, 6, 6, 6)
        vbox.setSpacing(4)

        typed  = result.get("return_value_typed")
        error  = result.get("error")
        killed = result.get("killed", False)

        # コレクションの場合に選択アイテムを追跡するための参照
        _coll_widget: list[_CollectionWidget | None] = [None]

        # 上部バー: 型サマリー + アクションボタン
        top_bar = QHBoxLayout()
        summary_text = _type_summary(typed) if (not error and not killed) else ""
        if summary_text:
            type_lbl = QLabel(summary_text)
            type_lbl.setStyleSheet(
                f"color:{FG2}; font-size:9pt; padding:2px 4px;"
            )
            top_bar.addWidget(type_lbl)
        top_bar.addStretch()

        has_data = typed is not None and not error and not killed

        # str 型かつ Annotated preview_style が指定されている場合に取得
        _return_hint = result.get("return_hint", "")
        _preview_style: str | None = (
            _return_hint_preview_style(_return_hint)
            if (has_data and _return_hint and typed and typed.get("type") == "str")
            else None
        )

        def _get_send_target() -> dict | None:
            cw = _coll_widget[0]
            if cw is not None:
                sel = cw.selected_rv_data()
                if sel is not None:
                    return sel
            return typed

        add_const_btn = QPushButton("定数に追加")
        add_const_btn.setFixedWidth(96)
        add_const_btn.setEnabled(has_data)
        add_const_btn.clicked.connect(lambda: self._add_to_constants(_get_send_target()))

        copy_btn = QPushButton("コピー")
        copy_btn.setFixedWidth(60)
        copy_btn.setEnabled(has_data)
        def _on_copy_clicked():
            target = _get_send_target()
            ps = _preview_style if (target is typed) else None
            self._on_copy(copy_btn, target, preview_style=ps)
        copy_btn.clicked.connect(_on_copy_clicked)

        save_btn = QPushButton("保存")
        save_btn.setFixedWidth(60)
        save_btn.setEnabled(has_data)

        def _on_save():
            target = _get_send_target()
            # preview_style は最上位の typed にのみ適用（コレクション選択アイテムには不適用）
            ps = _preview_style if (target is typed) else None
            self._save_rv(target, preview_style=ps)

        save_btn.clicked.connect(_on_save)

        send_btn = QPushButton("送る ▾")
        send_btn.setFixedWidth(80)
        send_btn.clicked.connect(lambda: self._show_send_menu(send_btn, _get_send_target()))

        top_bar.addWidget(add_const_btn)
        top_bar.addWidget(copy_btn)
        top_bar.addWidget(save_btn)
        top_bar.addWidget(send_btn)
        vbox.addLayout(top_bar)

        if error or killed:
            msg = "(実行エラーのため戻り値はありません)" if error else "(強制停止されました)"
            lbl = QLabel(msg)
            lbl.setStyleSheet(f"color:{FG2}; padding:8px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            vbox.addWidget(lbl, stretch=1)
        elif typed is None:
            # シリアライズ未対応 → return_value (repr/JSON) を表示
            rv = result.get("return_value")
            try:
                text = json.dumps(rv, ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                text = repr(rv)
            te = QPlainTextEdit(text)
            te.setReadOnly(True)
            te.setStyleSheet(f"background:{BG2}; color:{FG}; border:none;")
            vbox.addWidget(te, stretch=1)
        else:
            if _preview_style == "html":
                preview = _make_html_widget(typed.get("value", ""))
            elif _preview_style == "svg":
                preview = _make_svg_widget(typed.get("value", ""))
            else:
                preview = _make_preview_widget(typed)
            if isinstance(preview, _CollectionWidget):
                _coll_widget[0] = preview
            vbox.addWidget(preview, stretch=1)

        return w

    def _build_output_tab(self, result: dict) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setContentsMargins(6, 6, 6, 6)

        stdout = result.get("stdout") or ""
        error  = result.get("error") or ""
        killed = result.get("killed", False)

        parts = []
        if stdout:
            parts.append(stdout)
        if error:
            parts.append(error)
        if killed:
            parts.append("✕ 強制停止されました")
        text = "\n".join(parts).strip() or "(出力なし)"

        te = QPlainTextEdit(text)
        te.setReadOnly(True)
        te.setStyleSheet(
            f"background:{BG2}; color:{FG}; border:none;"
            f" font-family:'Consolas','Courier New',monospace; font-size:9pt;"
        )
        vbox.addWidget(te)
        return w

    def _build_json_tab(self, result: dict) -> QWidget:
        w = QWidget()
        vbox = QVBoxLayout(w)
        vbox.setContentsMargins(6, 6, 6, 6)

        te = QPlainTextEdit()
        te.setReadOnly(True)
        te.setStyleSheet(
            f"background:{BG2}; color:{FG}; border:none;"
            f" font-family:'Consolas','Courier New',monospace; font-size:9pt;"
        )

        raw   = result.get("_rv_json_raw")
        typed = result.get("return_value_typed")
        error = result.get("error")

        if error:
            te.setPlainText("(エラーのため戻り値なし)")
            te.setStyleSheet(te.styleSheet() + f" color:{FG2};")
        elif raw is not None:
            try:
                te.setPlainText(json.dumps(json.loads(raw), ensure_ascii=False, indent=2))
            except Exception:
                te.setPlainText(raw)
        elif typed is not None:
            te.setPlainText(json.dumps(typed, ensure_ascii=False, indent=2))
        else:
            te.setPlainText("(戻り値なし)")
            te.setStyleSheet(te.styleSheet() + f" color:{FG2};")

        vbox.addWidget(te)
        return w

    def _add_to_constants(self, typed: dict | None) -> None:
        """戻り値を定数 DB に追加する。"""
        if typed is None:
            return
        import constants_db
        name, ok = QInputDialog.getText(
            self, "定数に追加", "定数名:", QLineEdit.EchoMode.Normal
        )
        if not ok or not name.strip():
            return
        value_json = json.dumps(typed, ensure_ascii=False)
        try:
            constants_db.add_constant(name.strip(), value_json)
            QMessageBox.information(self, "追加完了", f"定数 '{name.strip()}' を追加しました。")
        except Exception as e:
            QMessageBox.warning(self, "エラー", f"追加に失敗しました:\n{e}")

    def _on_copy(self, btn: QPushButton, typed: dict | None, *, preview_style: str | None = None) -> None:
        """コピーボタン押下ハンドラ。テーブル型はメニューで形式を選択させる。"""
        if typed is None:
            return
        if typed.get("type") in _TABLE_TYPES:
            menu = QMenu(self)
            menu.addAction("TSV（ヘッダー・インデックスあり）").triggered.connect(
                lambda: self._copy_rv(typed, header=True, index=True)
            )
            menu.addAction("TSV（データのみ）").triggered.connect(
                lambda: self._copy_rv(typed, header=False, index=False)
            )
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        else:
            self._copy_rv(typed, preview_style=preview_style)

    def _copy_rv(self, typed: dict | None, *, header: bool = True, index: bool = True, preview_style: str | None = None) -> None:
        """戻り値をクリップボードにコピーする。"""
        if typed is None:
            return
        t = typed.get("type", "")
        clipboard = QApplication.clipboard()

        if t in _IMAGE_TYPES:
            try:
                raw = base64.b64decode(typed["data"])
                pix = QPixmap()
                pix.loadFromData(raw)
                if not pix.isNull():
                    clipboard.setPixmap(pix)
            except Exception:
                pass
            return

        if t in _TABLE_TYPES:
            clipboard.setText(_to_separated_text(typed, "\t", header=header, index=index))
            return

        if t in _COLLECTION_TYPES:
            try:
                text = json.dumps(_typed_to_python(typed), ensure_ascii=False, indent=2)
            except Exception:
                text = json.dumps(typed, ensure_ascii=False, indent=2)
            clipboard.setText(text)
            return

        if t == "bytes":
            raw = base64.b64decode(typed.get("value", ""))
            clipboard.setText(raw.hex(" "))
            return

        if t == "str":
            if preview_style == "svg":
                _copy_svg_as_vector(typed.get("value", ""), clipboard)
            else:
                clipboard.setText(typed.get("value", ""))
            return

        # その他スカラー (int / float / bool / datetime / Path / ndarray 等)
        clipboard.setText(_short_label(typed, max_len=10_000_000))

    def _save_rv(self, typed: dict | None, *, preview_style: str | None = None) -> None:
        """戻り値をファイルに保存する。"""
        if typed is None:
            return
        import db
        t = typed.get("type", "")
        home = db.get_home_dir()

        if t in _IMAGE_TYPES:
            path, _ = QFileDialog.getSaveFileName(
                self, "画像を保存", home,
                "PNG (*.png);;JPEG (*.jpg *.jpeg);;BMP (*.bmp);;すべてのファイル (*)",
            )
            if not path:
                return
            raw = base64.b64decode(typed["data"])
            ext = Path(path).suffix.lower()
            fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP"}.get(ext, "PNG")
            try:
                from PIL import Image as _PILImage
                import io as _io
                _PILImage.open(_io.BytesIO(raw)).save(path, format=fmt)
            except ImportError:
                Path(path).write_bytes(raw)
            return

        if t in _TABLE_TYPES:
            path, _ = QFileDialog.getSaveFileName(
                self, "テーブルを保存", home,
                "CSV (*.csv);;TSV (*.tsv);;すべてのファイル (*)",
            )
            if not path:
                return
            sep = "," if Path(path).suffix.lower() == ".csv" else "\t"
            Path(path).write_text(_to_separated_text(typed, sep), encoding="utf-8-sig")
            return

        if t == "bytes":
            path, _ = QFileDialog.getSaveFileName(
                self, "バイナリを保存", home,
                "バイナリ (*.bin);;すべてのファイル (*)",
            )
            if not path:
                return
            Path(path).write_bytes(base64.b64decode(typed.get("value", "")))
            return

        if t == "str":
            if preview_style == "html":
                title  = "HTML を保存"
                filt   = "HTML (*.html *.htm);;テキストファイル (*.txt);;すべてのファイル (*)"
            elif preview_style == "svg":
                title  = "SVG を保存"
                filt   = "SVG (*.svg);;テキストファイル (*.txt);;すべてのファイル (*)"
            else:
                title  = "テキストを保存"
                filt   = "テキストファイル (*.txt);;すべてのファイル (*)"
            path, _ = QFileDialog.getSaveFileName(self, title, home, filt)
            if not path:
                return
            Path(path).write_text(typed.get("value", ""), encoding="utf-8")
            return

        if t in _COLLECTION_TYPES:
            path, _ = QFileDialog.getSaveFileName(
                self, "JSON を保存", home,
                "JSON (*.json);;すべてのファイル (*)",
            )
            if not path:
                return
            try:
                text = json.dumps(_typed_to_python(typed), ensure_ascii=False, indent=2)
            except Exception:
                text = json.dumps(typed, ensure_ascii=False, indent=2)
            Path(path).write_text(text, encoding="utf-8")
            return

        # その他スカラー
        path, _ = QFileDialog.getSaveFileName(
            self, "テキストを保存", home,
            "テキストファイル (*.txt);;すべてのファイル (*)",
        )
        if not path:
            return
        Path(path).write_text(_short_label(typed, max_len=10_000_000), encoding="utf-8")

    def _show_send_menu(self, btn: QPushButton, typed: dict | None) -> None:
        menu = QMenu(self)

        if typed is None:
            menu.addAction("(戻り値なし)").setEnabled(False)
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
            return

        rv_type  = typed.get("type", "")
        sendable = _find_sendable(rv_type)

        if not sendable:
            menu.addAction("(送れるスニペットがありません)").setEnabled(False)
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
            return

        for snippet, args in sendable:
            sid   = snippet["id"]
            title = snippet.get("title", f"#{sid}")
            if len(args) == 1:
                arg_idx, arg_name = args[0]
                act = menu.addAction(f"{title}  ▸  {arg_name}")
                act.triggered.connect(
                    lambda _checked=False, s=sid, a=arg_idx, d=typed:
                        self._do_send(s, a, d)
                )
            else:
                sub = menu.addMenu(title)
                for arg_idx, arg_name in args:
                    act = sub.addAction(arg_name)
                    act.triggered.connect(
                        lambda _checked=False, s=sid, a=arg_idx, d=typed:
                            self._do_send(s, a, d)
                    )

        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _do_send(self, snippet_id: int, arg_idx: int, rv_data: dict) -> None:
        self.accept()
        QTimer.singleShot(0, lambda: self.send_requested.emit(snippet_id, arg_idx, rv_data))
