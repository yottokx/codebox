"""
引数入力ダイアログ群:
  _Unset                   — 「未設定」センチネル型
  _UNSET                   — センチネルインスタンス
  _COLLECTION_TYPES        — コレクション型名の集合
  _normalize_arg_dialog_params() — パラメータリストを統一形式に変換
  _rv_type_preview()       — 戻り値データの型名・値プレビューを返す
  _is_literal()            — リテラル評価可能か判定
  _build_tree_children()   — ツリーウィジェットに子ノードを追加
  _MultilineInputDialog    — 複数行テキスト入力ダイアログ
  _DateTimePickerDialog    — 日付・時刻選択ダイアログ
  _ArgHistoryPickerDialog  — 実行履歴から引数を選択するダイアログ
  ArgDialog                — 引数指定ダイアログ（実行時に表示）
"""
import importlib.util
import json
import ast
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTime
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QPushButton, QToolButton,
    QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem,
    QPlainTextEdit, QCheckBox, QComboBox, QSlider,
    QDialog, QDialogButtonBox, QFileDialog, QColorDialog, QInputDialog, QMessageBox, QFormLayout,
    QAbstractItemView, QApplication, QCalendarWidget, QHeaderView,
    QMenu, QRadioButton, QScrollArea, QTreeWidget, QTreeWidgetItem,
)
import db
from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE
from .time_picker import _TimePickerWidget


# ---------------------------------------------------------------------------
# Argument dialog (実行時に引数がある関数で表示)
# ---------------------------------------------------------------------------
def _normalize_arg_dialog_params(
    params: list[str] | list[tuple[str, str | None]] | list[tuple[str, str | None, str | None]],
) -> list[tuple[str, str | None, str | None]]:
    """list[str] または get_func_params 形式の list[tuple[name, default, hint]] を統一する。"""
    out: list[tuple[str, str | None, str | None]] = []
    for p in params:
        if isinstance(p, str):
            out.append((p, None, None))
        elif len(p) >= 3:
            out.append((p[0], p[1], p[2]))
        else:
            out.append((p[0], p[1], None))
    return out


# ---------------------------------------------------------------------------
# 入力支援ヘルパー
# ---------------------------------------------------------------------------

_COLLECTION_TYPES = {"list", "tuple", "set", "frozenset", "dict"}

# 入力欄に表示するプレビューの最大文字数。これを超える場合は型付き保持に切り替える。
_DISPLAY_MAX = 100

# 型ヒント文字列 → 許可する入力支援カテゴリの集合。
# カテゴリはメニューの末端要素単位で定義し、型に合わない末端は非表示にする。
# None を返す型ヒントはマップに存在せず、すべてのカテゴリを表示する。
# 空集合の場合は「履歴から」のみ表示する。
#
# datetime 末端カテゴリ:
#   datetime_datetime_obj / datetime_datetime_str
#   datetime_date_obj     / datetime_date_str
#   datetime_time_obj     / datetime_time_str
# パス末端カテゴリ:
#   path_pathlib  — pathlib.Path を返す
#   path_str      — str (絶対パス / 相対パス) を返す
_HINT_TO_ALLOWED: dict[str, set[str]] = {
    "int":               set(),
    "float":             set(),
    "bool":              set(),
    "complex":           set(),
    "bytes":             set(),
    "str":               {"str_assist", "path_str", "datetime_datetime_str",
                          "datetime_date_str", "datetime_time_str", "color_hex"},
    "datetime":          {"datetime_datetime_obj"},
    "datetime.datetime": {"datetime_datetime_obj"},
    "date":              {"datetime_date_obj"},
    "datetime.date":     {"datetime_date_obj"},
    "time":              {"datetime_time_obj"},
    "datetime.time":     {"datetime_time_obj"},
    "Path":              {"path_pathlib"},
    "pathlib.Path":      {"path_pathlib"},
    "PurePath":          {"path_pathlib"},
    "DataFrame":         {"dataframe"},
    "pd.DataFrame":      {"dataframe"},
    "pandas.DataFrame":  {"dataframe"},
    "list":              {"structured"},
    "tuple":                   {"structured", "color_int_rgb", "color_float_rgb"},
    "tuple[float, float]":    {"latlng", "structured", "color_int_rgb", "color_float_rgb"},
    "dict":              {"structured"},
    "set":               {"structured"},
    "frozenset":         {"structured"},
    "Image":             {"image"},
    "PIL.Image":         {"image"},
    "PIL.Image.Image":   {"image"},
    "ndarray":           {"image"},
    "np.ndarray":        {"image"},
    "numpy.ndarray":     {"image"},
    "Callable":          {"expr"},
}

# 型ヒント → 定数フィルタ用: 受け入れ可能な value_json["type"] の集合
_HINT_TO_TYPES: dict[str, set[str]] = {
    "int":              {"int", "int8", "int16", "int32", "int64",
                         "uint8", "uint16", "uint32", "uint64"},
    "float":            {"float", "float16", "float32", "float64"},
    "bool":             {"bool", "bool_"},
    "complex":          {"complex"},
    "bytes":            {"bytes"},
    "str":              {"str"},
    "datetime":         {"datetime"},
    "datetime.datetime":{"datetime"},
    "date":             {"date"},
    "datetime.date":    {"date"},
    "time":             {"time"},
    "datetime.time":    {"time"},
    "timedelta":        {"timedelta"},
    "Path":             {"Path"},
    "pathlib.Path":     {"Path"},
    "PurePath":         {"Path"},
    "DataFrame":        {"DataFrame"},
    "pd.DataFrame":     {"DataFrame"},
    "pandas.DataFrame": {"DataFrame"},
    "Series":           {"Series"},
    "pd.Series":        {"Series"},
    "pandas.Series":    {"Series"},
    "Index":            {"Index"},
    "pd.Index":         {"Index"},
    "pandas.Index":     {"Index"},
    "Image":            {"Image"},
    "PIL.Image":        {"Image"},
    "PIL.Image.Image":  {"Image"},
    "ndarray":          {"ndarray"},
    "np.ndarray":       {"ndarray"},
    "numpy.ndarray":    {"ndarray"},
    "list":             {"list"},
    "tuple":            {"tuple"},
    "dict":             {"dict"},
    "set":              {"set"},
    "frozenset":        {"frozenset"},
}


# ---------------------------------------------------------------------------
# パッケージ可用性チェック (FS チェック + キャッシュ)
# ---------------------------------------------------------------------------
# {python_exe: {pkg_dir_name: bool}}
_PKG_CACHE: dict[str, dict[str, bool]] = {}


def _pkg_available(pkg_dir: str, python_exe: str) -> bool:
    """パッケージが python_exe 環境にインストールされているか確認する。

    同一プロセスの Python は importlib.util.find_spec、それ以外は
    venv の site-packages ディレクトリ存在チェック（高速）を使用する。
    結果は python_exe ごとにキャッシュされる。
    """
    exe = python_exe or sys.executable
    if exe not in _PKG_CACHE:
        _PKG_CACHE[exe] = {}
    cache = _PKG_CACHE[exe]
    if pkg_dir in cache:
        return cache[pkg_dir]

    if exe == sys.executable:
        # メインプロセスと同一 Python — importlib で確認
        found = importlib.util.find_spec(pkg_dir) is not None
    else:
        # 別の venv / Python — ファイルシステムチェック
        venv_root = Path(exe).parent.parent  # Scripts/bin の 1 つ上
        candidates: list[Path] = [venv_root / "Lib" / "site-packages" / pkg_dir]
        lib_dir = venv_root / "lib"
        if lib_dir.is_dir():
            for sp in lib_dir.iterdir():
                if sp.name.startswith("python"):
                    candidates.append(sp / "site-packages" / pkg_dir)
        found = any(c.is_dir() for c in candidates)

    cache[pkg_dir] = found
    return found


# typing モジュールの大文字エイリアス → Python 3.10+ 小文字表記へのマッピング
_TYPING_ALIAS: dict[str, str] = {
    "List":      "list",
    "Tuple":     "tuple",
    "Dict":      "dict",
    "Set":       "set",
    "FrozenSet": "frozenset",
    "Type":      "type",
    "Optional":  "Optional",   # Optional[X] → X | None は別処理のためそのまま
}


def _normalize_hint(hint: str) -> str:
    """typing モジュールの大文字ジェネリックエイリアスを小文字に正規化する。

    例: "Tuple[float, float]"        → "tuple[float, float]"
        "typing.Tuple[float, float]" → "tuple[float, float]"
        "List[int]"                  → "list[int]"
    """
    import re
    # typing.Xxx → Xxx (モジュールプレフィックスを除去)
    hint = re.sub(r'\btyping\.([A-Za-z])', lambda m: m.group(1), hint)
    # 大文字エイリアス → 小文字
    def _replace(m: re.Match) -> str:
        return _TYPING_ALIAS.get(m.group(0), m.group(0))
    return re.sub(r'\b[A-Z][a-zA-Z]+', _replace, hint)


def _unwrap_annotated(hint: str) -> str:
    """Annotated[X, ...] から X を取り出す。それ以外はそのまま返す。"""
    s = hint.strip()
    if not s.startswith("Annotated[") or not s.endswith("]"):
        return s
    inner = s[10:-1]  # "X, ..." の部分
    # トップレベルの最初のカンマで分割して X を取り出す
    depth = 0
    for i, ch in enumerate(inner):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return inner[:i].strip()
    return inner.strip()


def _extract_codebox_hint(hint: str) -> dict | None:
    """Annotated[X, {"codebox": {...}}] から codebox ヒント dict を抽出する。

    Returns None if not present or parse error.
    """
    s = hint.strip()
    if not s.startswith("Annotated[") or not s.endswith("]"):
        return None
    inner = s[10:-1]
    depth = 0
    for i, ch in enumerate(inner):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            meta_str = inner[i + 1:].strip()
            try:
                meta = ast.literal_eval(meta_str)
                if isinstance(meta, dict):
                    return meta.get("codebox")
            except Exception:
                pass
            return None
    return None


def _extract_literal_items(hint: str) -> list[str] | None:
    """Literal["a", "b", ...] から文字列アイテムリストを返す。

    Annotated[Literal[...], ...] の場合は先に _unwrap_annotated を通してから渡すこと。
    Literal でなければ None を返す。
    """
    s = hint.strip()
    if not (s.startswith("Literal[") and s.endswith("]")):
        return None
    try:
        items = ast.literal_eval(f"({s[8:-1]},)")
        result = [x for x in items if isinstance(x, str)]
        return result if result else None
    except Exception:
        return None


def _check_type_hint(value, hint: str) -> bool:
    """型ヒント文字列に対して value が適合するか判定する。
    不明な型ヒントの場合は True（スキップ）を返す。
    """
    import datetime
    from pathlib import PurePath

    # Annotated[X, ...] → X を取り出して検証
    stripped = _unwrap_annotated(hint)

    # None リテラル
    if stripped == "None":
        return value is None

    # Optional[X]
    if stripped.startswith("Optional[") and stripped.endswith("]"):
        inner = stripped[9:-1].strip()
        return value is None or _check_type_hint(value, inner)

    # X | Y | ...（Union 表記）
    if "|" in stripped:
        parts = [p.strip() for p in stripped.split("|")]
        return any(_check_type_hint(value, p) for p in parts)

    _MAP: dict[str, type | tuple] = {
        "int":               int,
        "float":             (float, int),
        "bool":              bool,
        "str":               str,
        "bytes":             bytes,
        "complex":           (complex, float, int),
        "list":              list,
        "tuple":             tuple,
        "dict":              dict,
        "set":               set,
        "frozenset":         frozenset,
        "datetime":          datetime.datetime,
        "datetime.datetime": datetime.datetime,
        "date":              datetime.date,
        "datetime.date":     datetime.date,
        "time":              datetime.time,
        "datetime.time":     datetime.time,
        "Path":              PurePath,
        "pathlib.Path":      PurePath,
        "PurePath":          PurePath,
    }

    # 外部ライブラリ型（インストール済みの場合のみ検証）
    try:
        import pandas as _pd
        _MAP["DataFrame"]         = _pd.DataFrame
        _MAP["pd.DataFrame"]      = _pd.DataFrame
        _MAP["pandas.DataFrame"]  = _pd.DataFrame
        _MAP["Series"]            = _pd.Series
        _MAP["pd.Series"]         = _pd.Series
        _MAP["pandas.Series"]     = _pd.Series
    except ImportError:
        pass
    try:
        import numpy as _np
        _MAP["ndarray"]        = _np.ndarray
        _MAP["np.ndarray"]     = _np.ndarray
        _MAP["numpy.ndarray"]  = _np.ndarray
    except ImportError:
        pass
    try:
        from PIL import Image as _PILImage
        _MAP["Image"]           = _PILImage.Image
        _MAP["PIL.Image"]       = _PILImage.Image
        _MAP["PIL.Image.Image"] = _PILImage.Image
    except ImportError:
        pass

    if stripped not in _MAP:
        return True  # 不明な型ヒントはチェックをスキップ

    expected = _MAP[stripped]
    # bool は int のサブクラスなので int チェック時は除外
    if stripped == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    # datetime は date のサブクラスなので date チェック時は除外
    if stripped in ("date", "datetime.date"):
        return isinstance(value, datetime.date) and not isinstance(value, datetime.datetime)
    # float/complex は int を受け入れるが bool は除外
    if stripped in ("float", "complex"):
        return isinstance(value, expected) and not isinstance(value, bool)
    return isinstance(value, expected)


def _parse_generic_args(hint: str) -> list[str]:
    """型ヒント文字列のトップレベルジェネリック引数リストを返す。

    "list[int]"          → ["int"]
    "dict[str, float]"   → ["str", "float"]
    "tuple[int, str]"    → ["int", "str"]
    "tuple[int, ...]"    → ["int", "..."]
    "list" / "tuple"     → []
    """
    s = hint.strip()
    start = s.find("[")
    if start == -1 or not s.endswith("]"):
        return []
    inner = s[start + 1:-1]
    args: list[str] = []
    depth = 0
    cur = ""
    for ch in inner:
        if ch in "([{":
            depth += 1
            cur += ch
        elif ch in ")]}":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        args.append(cur.strip())
    return args


def _split_union_pipe(s: str) -> list[str]:
    """トップレベルの | でスプリットする (ジェネリクス対応)。"""
    parts: list[str] = []
    depth = 0
    cur = ""
    for ch in s:
        if ch in "([{":
            depth += 1
            cur += ch
        elif ch in ")]}":
            depth -= 1
            cur += ch
        elif ch == "|" and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _extract_union_types(hint: str) -> tuple[list[str] | None, bool]:
    """Optional[T] / Union[T,...] / T|U を展開して (non_none_types, has_none) を返す。

    Union/Optional/pipe でない場合は (None, False) を返す。
    """
    s = hint.strip()
    if s.startswith("Optional[") and s.endswith("]"):
        return ([s[9:-1].strip()], True)
    if s.startswith("Union[") and s.endswith("]"):
        parts = _parse_generic_args(s)
        has_none = "None" in parts
        return ([p for p in parts if p != "None"], has_none)
    if "|" in s:
        parts = _split_union_pipe(s)
        if len(parts) > 1:
            has_none = any(p == "None" for p in parts)
            return ([p for p in parts if p != "None"], has_none)
    return (None, False)


def _color_to_rv(color: "QColor", output_type: str) -> dict:
    """QColor を指定形式の rv_data に変換する。"""
    if output_type == "hex":
        return {"type": "str", "value": color.name()}          # "#rrggbb"
    if output_type == "int_rgb":
        return {
            "type": "tuple",
            "value": [
                {"type": "int", "value": color.red()},
                {"type": "int", "value": color.green()},
                {"type": "int", "value": color.blue()},
            ],
        }
    # float_rgb
    return {
        "type": "tuple",
        "value": [
            {"type": "float", "value": round(color.redF(),   6)},
            {"type": "float", "value": round(color.greenF(), 6)},
            {"type": "float", "value": round(color.blueF(),  6)},
        ],
    }


class _Unset:
    """typed_values の「未設定」センチネル。"""


_UNSET = _Unset()


def _rv_type_preview(rv_data: dict) -> tuple[str, str]:
    """(型名, 値プレビュー文字列) を返す。"""
    tp = rv_data.get("type", "?")
    v  = rv_data.get("value")
    if tp == "NoneType":
        return ("None", "None")
    if tp in ("int", "float", "bool", "complex"):
        return (tp, str(v))
    if tp == "str":
        s = repr(str(v))
        return (tp, s[:80] + "…" if len(s) > 80 else s)
    if tp == "bytes":
        return (tp, f"b'...' ({len(v)} chars)")
    if tp in ("list", "tuple", "set", "frozenset"):
        n = len(v) if isinstance(v, list) else "?"
        return (tp, f"[{n} items]")
    if tp == "dict":
        n = len(v) if isinstance(v, list) else "?"
        return (tp, f"{{{n} keys}}")
    if tp == "ndarray":
        return (tp, f"shape={rv_data.get('shape')} dtype={rv_data.get('dtype')}")
    if tp == "Image":
        return (tp, f"mode={rv_data.get('mode', '?')} format={rv_data.get('format', '?')}")
    if tp == "DataFrame":
        return (tp, "(DataFrame)")
    if tp == "Series":
        return (tp, f"name={rv_data.get('name')!r}")
    if tp in ("datetime", "date", "time"):
        return (tp, str(v)[:19])
    if tp == "Enum":
        cls = rv_data.get("class", "Enum").rsplit(".", 1)[-1]
        return (cls, str(rv_data.get("name")))
    if tp == "PurePath":
        return (rv_data.get("class", "Path"), str(v))
    return (tp, str(v)[:60] if v is not None else "")


def _is_literal(rv_data: dict) -> bool:
    """戻り値データが ast.literal_eval で評価可能なリテラルとして表現できるか判定する。"""
    tp = rv_data.get("type")
    if tp in {"NoneType", "bool", "int", "str", "bytes"}:
        return True
    if tp == "float":
        # nan / inf は "nan"/"inf" という文字列で格納されており、リテラル不可
        return not isinstance(rv_data.get("value"), str)
    if tp in {"list", "tuple"}:
        items = rv_data.get("value", [])
        return isinstance(items, list) and all(_is_literal(i) for i in items)
    if tp == "set":
        items = rv_data.get("value", [])
        # 空セットは set() (関数呼び出し) になるためリテラル不可
        return isinstance(items, list) and len(items) > 0 and all(_is_literal(i) for i in items)
    if tp == "dict":
        pairs = rv_data.get("value", [])
        return isinstance(pairs, list) and all(
            _is_literal(k) and _is_literal(v) for k, v in pairs
        )
    return False


def _build_tree_children(parent_item: QTreeWidgetItem, rv_data: dict, depth: int = 0) -> None:
    """コレクション型の各アイテムをツリー子ノードとして追加する（最大深さ 4）。"""
    if depth > 4:
        return
    tp    = rv_data.get("type")
    items = rv_data.get("value", [])
    if not isinstance(items, list):
        return

    if tp in {"list", "tuple", "set", "frozenset"}:
        for i, child_data in enumerate(items):
            type_str, preview = _rv_type_preview(child_data)
            child = QTreeWidgetItem(["", f"[{i}]", "", type_str, preview])
            child.setData(0, Qt.ItemDataRole.UserRole, child_data)
            parent_item.addChild(child)
            if child_data.get("type") in _COLLECTION_TYPES:
                _build_tree_children(child, child_data, depth + 1)

    elif tp == "dict":
        for k_data, v_data in items:
            _, k_preview = _rv_type_preview(k_data)
            _, v_preview = _rv_type_preview(v_data)
            # 辞書の各エントリは (key, value) タプルとして選択できるようにする
            tuple_data = {"type": "tuple", "value": [k_data, v_data]}
            child = QTreeWidgetItem(["", k_preview, "", "tuple", f"({k_preview}, {v_preview})"])
            child.setData(0, Qt.ItemDataRole.UserRole, tuple_data)
            parent_item.addChild(child)
            # タプルの [0]=key / [1]=value を展開可能にする（値がコレクションの場合も対応）
            _build_tree_children(child, tuple_data, depth + 1)


class _MultilineInputDialog(QDialog):
    """複数行テキスト入力ダイアログ。入力内容を文字列リテラルに変換する。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("マルチライン入力")
        self.setMinimumSize(500, 320)
        self.setStyleSheet(BASE_STYLE)
        self._rv_data: dict | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(QLabel("テキストを入力してください。文字列リテラルに変換されます。"))

        self._text_edit = QPlainTextEdit()
        layout.addWidget(self._text_edit)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_ok(self) -> None:
        self._rv_data = {"type": "str", "value": self._text_edit.toPlainText()}
        self.accept()

    def rv_data(self) -> dict | None:
        return self._rv_data


class _DateTimePickerDialog(QDialog):
    """日付・時刻選択ダイアログ。

    mode:
        "datetime" — カレンダー + タイムピッカー → datetime.datetime or 書式文字列
        "date"     — カレンダー               → datetime.date or 書式文字列
        "time"     — タイムピッカー            → datetime.time or 書式文字列
    """

    _DEFAULT_FMT = {"datetime": "%Y-%m-%d %H:%M:%S", "date": "%Y-%m-%d", "time": "%H:%M:%S"}
    _TYPE_LABEL  = {"datetime": "datetime.datetime", "date": "datetime.date", "time": "datetime.time"}

    def __init__(self, mode: str, parent=None, *, initial_output: str = "object"):
        super().__init__(parent)
        self._mode = mode
        self._output_type = initial_output
        titles = {"datetime": "日付時刻の選択", "date": "日付の選択", "time": "時刻の選択"}
        self.setWindowTitle(titles[mode])
        self.setStyleSheet(BASE_STYLE)
        self.setMinimumWidth(440)
        self._rv_data: dict | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        if mode in ("datetime", "date"):
            self._cal = QCalendarWidget()
            self._cal.setGridVisible(True)
            self._cal.selectionChanged.connect(self._update_preview)
            layout.addWidget(self._cal)

        if mode in ("datetime", "time"):
            now = QTime.currentTime()
            self._time_picker = _TimePickerWidget()
            self._time_picker.set_time(now.hour(), now.minute(), now.second())
            self._time_picker.time_changed.connect(self._update_preview)
            layout.addWidget(self._time_picker)

        # str 出力のときのみ書式文字列入力を表示
        if initial_output == "str":
            fmt_row = QHBoxLayout()
            fmt_row.addWidget(QLabel("書式文字列:"))
            self._fmt_edit = QLineEdit(self._DEFAULT_FMT[mode])
            self._fmt_edit.textChanged.connect(self._update_preview)
            fmt_row.addWidget(self._fmt_edit)
            layout.addLayout(fmt_row)
        else:
            self._fmt_edit = None

        self._preview_lbl = QLabel("")
        self._preview_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        layout.addWidget(self._preview_lbl)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        self._update_preview()

    # ------------------------------------------------------------------
    def _current_dt(self):
        """選択中の値を datetime / date / time オブジェクトとして返す。"""
        import datetime as _dt
        if self._mode == "datetime":
            qd    = self._cal.selectedDate()
            h, m, s = self._time_picker.get_time()
            return _dt.datetime(qd.year(), qd.month(), qd.day(), h, m, s)
        if self._mode == "date":
            qd = self._cal.selectedDate()
            return _dt.date(qd.year(), qd.month(), qd.day())
        # time
        h, m, s = self._time_picker.get_time()
        return _dt.time(h, m, s)

    def _update_preview(self) -> None:
        val = self._current_dt()
        if self._output_type == "str":
            try:
                fmt = self._fmt_edit.text() if self._fmt_edit else self._DEFAULT_FMT[self._mode]
                self._preview_lbl.setText(f"プレビュー: {repr(val.strftime(fmt))}")
            except Exception as e:
                self._preview_lbl.setText(f"エラー: {e}")
        else:
            if self._mode == "datetime":
                self._preview_lbl.setText(f"プレビュー: datetime.datetime({val.year}, {val.month}, {val.day}, {val.hour}, {val.minute}, {val.second})")
            elif self._mode == "date":
                self._preview_lbl.setText(f"プレビュー: datetime.date({val.year}, {val.month}, {val.day})")
            else:
                self._preview_lbl.setText(f"プレビュー: datetime.time({val.hour}, {val.minute}, {val.second})")

    def _on_ok(self) -> None:
        val = self._current_dt()
        if self._output_type == "str":
            fmt = self._fmt_edit.text() if self._fmt_edit else self._DEFAULT_FMT[self._mode]
            self._rv_data = {"type": "str", "value": val.strftime(fmt)}
        else:
            import serializers
            self._rv_data = serializers.serialize(val)
        self.accept()

    def rv_data(self) -> dict | None:
        return self._rv_data


class _ArgHistoryPickerDialog(QDialog):
    """実行履歴の戻り値（またはコレクション要素）を引数として選択するダイアログ。"""

    def __init__(self, history_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("履歴から選択")
        self.setMinimumSize(720, 480)
        self.setStyleSheet(BASE_STYLE)

        self._selected_rv_data: dict | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(5)
        self._tree.setHeaderLabels(["#", "スニペット", "日時", "型", "値"])
        self._tree.setColumnWidth(0, 36)
        self._tree.setColumnWidth(1, 180)
        self._tree.setColumnWidth(2, 130)
        self._tree.setColumnWidth(3, 90)
        self._tree.header().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._tree.setAlternatingRowColors(False)
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.itemSelectionChanged.connect(self._on_selection_changed)
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self._tree)

        self._btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._btns.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        self._btns.accepted.connect(self._on_ok)
        self._btns.rejected.connect(self.reject)
        layout.addWidget(self._btns)

        self._populate(history_manager)

    def _populate(self, hm) -> None:
        entries = hm.get_all()
        if not entries:
            placeholder = QTreeWidgetItem(["", "(実行履歴がありません)", "", "", ""])
            placeholder.setFlags(placeholder.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            placeholder.setForeground(1, QColor(FG2))
            self._tree.addTopLevelItem(placeholder)
            return

        for i, entry in enumerate(entries):
            idx_str  = str(i + 1)
            title    = entry.get("snippet_title", "")
            ts       = (entry.get("executed_at") or "")[:16]
            if entry.get("secret"):
                title = "🔒 " + title
            size_exceeded = bool(entry.get("size_exceeded"))
            error         = entry.get("error")
            rv_json       = entry.get("return_value")

            if error or size_exceeded or rv_json is None:
                label = "(エラー)" if error else "(未保存: サイズ超過)" if size_exceeded else "(戻り値なし)"
                top = QTreeWidgetItem([idx_str, title, ts, "—", label])
                top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                top.setForeground(4, QColor(FG2))
                self._tree.addTopLevelItem(top)
                continue

            try:
                rv_data = json.loads(rv_json)
            except Exception:
                top = QTreeWidgetItem([idx_str, title, ts, "?", rv_json[:40]])
                top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                self._tree.addTopLevelItem(top)
                continue

            type_str, preview = _rv_type_preview(rv_data)
            top = QTreeWidgetItem([idx_str, title, ts, type_str, preview])
            top.setData(0, Qt.ItemDataRole.UserRole, rv_data)
            self._tree.addTopLevelItem(top)

            if rv_data.get("type") in _COLLECTION_TYPES:
                _build_tree_children(top, rv_data)
                top.setExpanded(True)

    def _on_selection_changed(self) -> None:
        items  = self._tree.selectedItems()
        ok_btn = self._btns.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setEnabled(
            bool(items) and items[0].data(0, Qt.ItemDataRole.UserRole) is not None
        )

    def _on_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
        rv_data = item.data(0, Qt.ItemDataRole.UserRole)
        if rv_data is not None:
            self._selected_rv_data = rv_data
            self.accept()

    def _on_ok(self) -> None:
        items = self._tree.selectedItems()
        if items:
            rv_data = items[0].data(0, Qt.ItemDataRole.UserRole)
            if rv_data is not None:
                self._selected_rv_data = rv_data
                self.accept()

    def selected_rv_data(self) -> dict | None:
        return self._selected_rv_data


# ---------------------------------------------------------------------------
# コレクションビルダーダイアログ (リスト・タプル・辞書)
# ---------------------------------------------------------------------------

class _CollectionBuilderDialog(QDialog):
    """リスト・タプル・辞書をアイテムごとに入力するダイアログ。

    collection_type: "list" | "tuple" | "dict"
    type_hint_str  : 型ヒント文字列 (例: "list[int]", "tuple[str, int]", "dict[str, float]")
    """

    def __init__(self, collection_type: str, type_hint_str: str,
                 history_manager, python_exe: str, parent=None):
        super().__init__(parent)
        self._col_type   = collection_type
        self._hint_str   = type_hint_str or collection_type
        self._hm         = history_manager
        self._python_exe = python_exe or sys.executable
        self._rv_data_out: dict | None = None

        self._type_args = _parse_generic_args(self._hint_str)

        # タプルモード判定
        self._tuple_mode = "free"
        if collection_type == "tuple" and self._type_args:
            if len(self._type_args) == 2 and self._type_args[1] == "...":
                self._tuple_mode = "variadic"
            else:
                self._tuple_mode = "fixed"

        titles = {"list": "リスト入力", "tuple": "タプル入力", "dict": "辞書入力"}
        self.setWindowTitle(titles.get(collection_type, "コレクション入力"))
        self.setMinimumSize(560, 320)
        self.setStyleSheet(BASE_STYLE)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)

        # 型ヒント表示
        if self._hint_str != collection_type:
            lbl = QLabel(f"型ヒント: {self._hint_str}")
            lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
            main_layout.addWidget(lbl)

        # スクロールエリア
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._items_container = QWidget()
        self._items_layout = QVBoxLayout(self._items_container)
        self._items_layout.setSpacing(4)
        self._items_layout.setContentsMargins(0, 0, 0, 0)
        self._items_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(self._items_container)
        main_layout.addWidget(scroll, 1)

        self._rows: list[dict] = []

        # 行の初期化
        if collection_type == "tuple" and self._tuple_mode == "fixed":
            for arg in self._type_args:
                self._add_row(hint=arg, allow_remove=False)
        else:
            # list / free tuple / variadic tuple / dict: 最初の行を1つ追加
            init_hint = self._item_hint_for_new_row()
            self._add_row(hint=init_hint, allow_remove=True)

        # 追加ボタン (list / free tuple / variadic tuple / dict)
        can_add = (
            collection_type in ("list", "dict")
            or (collection_type == "tuple" and self._tuple_mode in ("free", "variadic"))
        )
        if can_add:
            add_row = QHBoxLayout()
            self._add_item_btn = QPushButton("＋ アイテムを追加")
            self._add_item_btn.setFixedWidth(140)
            self._add_item_btn.clicked.connect(
                lambda: self._add_row(hint=self._item_hint_for_new_row(), allow_remove=True)
            )
            add_row.addWidget(self._add_item_btn)
            add_row.addStretch()
            main_layout.addLayout(add_row)

        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        main_layout.addWidget(self._err_lbl)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        main_layout.addWidget(btns)

    # ------------------------------------------------------------------
    def _item_hint_for_new_row(self) -> str | None:
        """新規行に適用すべき型ヒントを返す。"""
        if self._col_type == "list" and self._type_args:
            return self._type_args[0]
        if self._col_type == "tuple" and self._tuple_mode == "variadic" and self._type_args:
            return self._type_args[0]
        if self._col_type == "dict" and len(self._type_args) >= 2:
            return self._type_args[1]
        return None

    def _add_row(self, hint: str | None = None, allow_remove: bool = True) -> dict:
        """アイテム行を1つ追加する。"""
        idx = len(self._rows)

        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 2, 0, 2)
        row_layout.setSpacing(4)

        key_edit: QLineEdit | None = None
        idx_lbl:  QLabel    | None = None

        if self._col_type == "dict":
            key_edit = QLineEdit()
            key_edit.setPlaceholderText("キー (str)")
            key_edit.setFixedWidth(130)
            row_layout.addWidget(key_edit)
        elif self._col_type == "tuple" and self._tuple_mode == "fixed":
            idx_lbl = QLabel(f"[{idx}] {hint or ''}:")
            idx_lbl.setFixedWidth(90)
            idx_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
            row_layout.addWidget(idx_lbl)
        else:
            idx_lbl = QLabel(f"[{idx}]:")
            idx_lbl.setFixedWidth(36)
            idx_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
            row_layout.addWidget(idx_lbl)

        val_edit = QLineEdit()
        val_edit.setPlaceholderText('例: 42   "hello"   True')
        row_layout.addWidget(val_edit)

        assist_btn = QToolButton()
        assist_btn.setText("▾")
        assist_btn.setToolTip("入力支援")
        assist_btn.setFixedWidth(28)
        row_layout.addWidget(assist_btn)

        remove_btn: QToolButton | None = None
        if allow_remove:
            remove_btn = QToolButton()
            remove_btn.setText("✕")
            remove_btn.setToolTip("削除")
            remove_btn.setFixedWidth(28)
            row_layout.addWidget(remove_btn)

        row_data: dict = {
            "key_edit":    key_edit,
            "val_edit":    val_edit,
            "typed_value": _UNSET,
            "hint":        hint,
            "row_widget":  row_widget,
            "idx_lbl":     idx_lbl,
        }

        self._rows.append(row_data)
        self._items_layout.addWidget(row_widget)

        val_edit.textEdited.connect(lambda _, rd=row_data: self._reset_item_typed(rd))
        assist_btn.clicked.connect(lambda: self._show_item_assist_menu(row_data))
        if remove_btn is not None:
            remove_btn.clicked.connect(lambda: self._remove_row(row_data))

        return row_data

    def _remove_row(self, row_data: dict) -> None:
        if row_data not in self._rows:
            return
        self._rows.remove(row_data)
        row_data["row_widget"].deleteLater()
        self._renumber_rows()

    def _renumber_rows(self) -> None:
        """list / free tuple / variadic tuple の行インデックスラベルを振り直す。"""
        if self._col_type == "dict":
            return
        if self._col_type == "tuple" and self._tuple_mode == "fixed":
            return
        for i, rd in enumerate(self._rows):
            lbl = rd.get("idx_lbl")
            if isinstance(lbl, QLabel):
                lbl.setText(f"[{i}]:")

    def _reset_item_typed(self, row_data: dict) -> None:
        if not isinstance(row_data["typed_value"], _Unset):
            row_data["typed_value"] = _UNSET
            row_data["val_edit"].setReadOnly(False)
            row_data["val_edit"].setStyleSheet("")

    def _apply_to_item(self, row_data: dict, rv_data: dict) -> None:
        """選択した rv_data をアイテム行に反映する。"""
        import serializers
        val_edit = row_data["val_edit"]
        self._err_lbl.setText("")

        if _is_literal(rv_data):
            try:
                value = serializers.deserialize(rv_data)
                text  = repr(value)
                if len(text) <= _DISPLAY_MAX:
                    val_edit.setText(text)
                    val_edit.setReadOnly(False)
                    val_edit.setStyleSheet("")
                    row_data["typed_value"] = _UNSET
                    return
                row_data["typed_value"] = value
            except Exception as e:
                self._err_lbl.setText(f"デシリアライズ失敗: {e}")
                return
        else:
            try:
                row_data["typed_value"] = serializers.deserialize(rv_data)
            except Exception:
                row_data["typed_value"] = rv_data

        type_str, preview = _rv_type_preview(rv_data)
        display = f"<{type_str}> {preview}" if preview else f"<{type_str}>"
        if len(display) > _DISPLAY_MAX:
            display = display[:_DISPLAY_MAX] + "…"
        val_edit.setText(display)
        val_edit.setReadOnly(True)
        val_edit.setStyleSheet(f"QLineEdit {{ color:{FG2}; }}")

    # ------------------------------------------------------------------
    # アイテム用入力支援メニュー
    # ------------------------------------------------------------------
    def _show_item_assist_menu(self, row_data: dict) -> None:
        hint      = row_data["hint"]
        _resolved = _unwrap_annotated(hint) if hint else None
        _base     = _resolved.split("[")[0] if _resolved else None

        if _resolved is None:
            allowed: set[str] | None = None
        else:
            allowed = _HINT_TO_ALLOWED.get(_resolved, _HINT_TO_ALLOWED.get(_base, set()))

        def _show(cat: str) -> bool:
            return allowed is None or cat in allowed

        menu = QMenu(self)

        if not isinstance(row_data["typed_value"], _Unset):
            menu.addAction("手動入力に戻す").triggered.connect(
                lambda: self._reset_item_to_manual(row_data))
            menu.addSeparator()

        # 履歴から
        hist_act = menu.addAction("履歴から")
        if self._hm is not None:
            hist_act.triggered.connect(lambda: self._item_pick_from_history(row_data))
        else:
            hist_act.setEnabled(False)

        # 定数から
        try:
            import constants_db as _cdb
            _all_consts = _cdb.get_all_constants()
            if _resolved is not None:
                _accepted = _HINT_TO_TYPES.get(_resolved) or _HINT_TO_TYPES.get(_base) or set()
                _filtered = [
                    c for c in _all_consts
                    if c.get("value_json") and
                    json.loads(c["value_json"]).get("type") in _accepted
                ] if _accepted else []
            else:
                _filtered = _all_consts
            if _filtered:
                const_menu = menu.addMenu("定数から")
                _groups_ordered = _cdb.get_groups()
                _ungrouped = [c for c in _filtered if c["group_id"] is None]
                for c in _ungrouped:
                    _rv = json.loads(c["value_json"])
                    const_menu.addAction(c["name"]).triggered.connect(
                        lambda _ch=False, r=_rv, rd=row_data: self._apply_to_item(rd, r))
                if _ungrouped:
                    const_menu.addSeparator()
                for g in _groups_ordered:
                    _gconsts = [c for c in _filtered if c["group_id"] == g["id"]]
                    if _gconsts:
                        _sub = const_menu.addMenu(g["name"])
                        for c in _gconsts:
                            _rv = json.loads(c["value_json"])
                            _sub.addAction(c["name"]).triggered.connect(
                                lambda _ch=False, r=_rv, rd=row_data: self._apply_to_item(rd, r))
        except Exception:
            pass

        try:
            _has_pil    = _pkg_available("PIL",    self._python_exe)
            _has_numpy  = _pkg_available("numpy",  self._python_exe)
            _has_pandas = _pkg_available("pandas", self._python_exe)
        except Exception:
            _has_pil = _has_numpy = _has_pandas = True

        _dt_any = (
            _show("datetime_datetime_obj") or _show("datetime_datetime_str")
            or _show("datetime_date_obj")  or _show("datetime_date_str")
            or _show("datetime_time_obj")  or _show("datetime_time_str")
        )
        _path_any = _show("path_pathlib") or _show("path_str")
        _color_any = _show("color_hex") or _show("color_int_rgb") or _show("color_float_rgb")
        has_extra = (
            _show("str_assist")
            or _dt_any
            or _path_any
            or _color_any
            or (_show("dataframe") and _has_pandas)
            or (_show("image") and (_has_pil or _has_numpy))
        )
        if has_extra:
            menu.addSeparator()

        # 文字列
        if _show("str_assist"):
            str_menu = menu.addMenu("文字列")
            str_menu.addAction("クリップボードから").triggered.connect(
                lambda: self._item_str_from_clipboard(row_data))
            str_menu.addAction("マルチライン入力").triggered.connect(
                lambda: self._item_str_multiline(row_data))
            str_menu.addAction("ファイルから").triggered.connect(
                lambda: self._item_str_from_file(row_data))

        # 日付時刻（末端カテゴリ単位でフィルタ）
        if _dt_any:
            dt_top = menu.addMenu("日付時刻")
            _dt_dt_any = _show("datetime_datetime_obj") or _show("datetime_datetime_str")
            if _dt_dt_any:
                dt_dt = dt_top.addMenu("日付時刻")
                if _show("datetime_datetime_obj"):
                    dt_dt.addAction("datetime").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "datetime", "object"))
                if _show("datetime_datetime_str"):
                    dt_dt.addAction("str").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "datetime", "str"))
            _dt_d_any = _show("datetime_date_obj") or _show("datetime_date_str")
            if _dt_d_any:
                dt_d = dt_top.addMenu("日付")
                if _show("datetime_date_obj"):
                    dt_d.addAction("date").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "date", "object"))
                if _show("datetime_date_str"):
                    dt_d.addAction("str").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "date", "str"))
            _dt_t_any = _show("datetime_time_obj") or _show("datetime_time_str")
            if _dt_t_any:
                dt_t = dt_top.addMenu("時刻")
                if _show("datetime_time_obj"):
                    dt_t.addAction("time").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "time", "object"))
                if _show("datetime_time_str"):
                    dt_t.addAction("str").triggered.connect(
                        lambda: self._item_pick_datetime(row_data, "time", "str"))

        # パス（末端カテゴリ単位でフィルタ）
        if _path_any:
            path_menu = menu.addMenu("パス")
            file_menu = path_menu.addMenu("ファイル")
            if _show("path_pathlib"):
                file_menu.addAction("pathlib.Path").triggered.connect(
                    lambda: self._item_pick_path(row_data, False, "pathlib"))
            if _show("path_str"):
                file_menu.addAction("str (絶対パス)").triggered.connect(
                    lambda: self._item_pick_path(row_data, False, "abs"))
                file_menu.addAction("str (相対パス)").triggered.connect(
                    lambda: self._item_pick_path(row_data, False, "rel"))
            dir_menu = path_menu.addMenu("フォルダ")
            if _show("path_pathlib"):
                dir_menu.addAction("pathlib.Path").triggered.connect(
                    lambda: self._item_pick_path(row_data, True, "pathlib"))
            if _show("path_str"):
                dir_menu.addAction("str (絶対パス)").triggered.connect(
                    lambda: self._item_pick_path(row_data, True, "abs"))
                dir_menu.addAction("str (相対パス)").triggered.connect(
                    lambda: self._item_pick_path(row_data, True, "rel"))

        # 色
        _color_any = _show("color_hex") or _show("color_int_rgb") or _show("color_float_rgb")
        if _color_any:
            color_menu = menu.addMenu("色")
            if _show("color_hex"):
                color_menu.addAction("HEX 文字列 (str)").triggered.connect(
                    lambda: self._item_pick_color(row_data, "hex"))
            if _show("color_int_rgb"):
                color_menu.addAction("RGB タプル (0–255)").triggered.connect(
                    lambda: self._item_pick_color(row_data, "int_rgb"))
            if _show("color_float_rgb"):
                color_menu.addAction("RGB タプル (0.0–1.0)").triggered.connect(
                    lambda: self._item_pick_color(row_data, "float_rgb"))

        # データフレーム
        if _show("dataframe") and _has_pandas:
            df_menu = menu.addMenu("データフレーム")
            df_menu.addAction("クリップボードから").triggered.connect(
                lambda: self._item_df_from_clipboard(row_data))
            df_menu.addAction("CSVから").triggered.connect(
                lambda: self._item_df_from_csv(row_data))

        # 画像
        if _show("image") and (_has_pil or _has_numpy):
            img_menu = menu.addMenu("画像")
            img_clip = img_menu.addMenu("クリップボードから")
            if _has_pil:
                img_clip.addAction("PIL.Image").triggered.connect(
                    lambda: self._item_img_from_clipboard(row_data, "pil"))
            if _has_numpy:
                img_clip.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._item_img_from_clipboard(row_data, "numpy"))
            img_file = img_menu.addMenu("ファイルから")
            if _has_pil:
                img_file.addAction("PIL.Image").triggered.connect(
                    lambda: self._item_img_from_file(row_data, "pil"))
            if _has_numpy:
                img_file.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._item_img_from_file(row_data, "numpy"))

        menu.exec(QCursor.pos())

    # ------------------------------------------------------------------
    # アイテム入力支援の各アクション実装
    # ------------------------------------------------------------------
    def _reset_item_to_manual(self, row_data: dict) -> None:
        row_data["typed_value"] = _UNSET
        row_data["val_edit"].setReadOnly(False)
        row_data["val_edit"].setStyleSheet("")
        row_data["val_edit"].clear()
        row_data["val_edit"].setFocus()

    def _item_pick_from_history(self, row_data: dict) -> None:
        dlg = _ArgHistoryPickerDialog(self._hm, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv = dlg.selected_rv_data()
        if rv is not None:
            self._apply_to_item(row_data, rv)

    def _item_str_from_clipboard(self, row_data: dict) -> None:
        text = QApplication.clipboard().text()
        if not text:
            self._err_lbl.setText("クリップボードにテキストがありません")
            return
        self._apply_to_item(row_data, {"type": "str", "value": text})

    def _item_str_multiline(self, row_data: dict) -> None:
        dlg = _MultilineInputDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv = dlg.rv_data()
        if rv is not None:
            self._apply_to_item(row_data, rv)

    def _item_str_from_file(self, row_data: dict) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "ファイルを選択", db.get_home_dir(),
            "テキストファイル (*.txt *.csv *.json *.md *.log *.yaml *.yml);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            text = Path(path_str).read_text(encoding="utf-8", errors="replace")
            self._apply_to_item(row_data, {"type": "str", "value": text})
        except Exception as e:
            self._err_lbl.setText(f"ファイルの読み込みに失敗しました: {e}")

    def _item_pick_datetime(self, row_data: dict, mode: str, output_type: str) -> None:
        dlg = _DateTimePickerDialog(mode, self, initial_output=output_type)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv = dlg.rv_data()
        if rv is not None:
            self._apply_to_item(row_data, rv)

    def _item_pick_path(self, row_data: dict, is_dir: bool, output_type: str) -> None:
        home = db.get_home_dir()
        if is_dir:
            path_str = QFileDialog.getExistingDirectory(self, "フォルダを選択", home)
        else:
            path_str, _ = QFileDialog.getOpenFileName(self, "ファイルを選択", home)
        if not path_str:
            return
        p = Path(path_str)
        if output_type == "pathlib":
            import serializers
            self._apply_to_item(row_data, serializers.serialize(p))
        elif output_type == "abs":
            self._apply_to_item(row_data, {"type": "str", "value": str(p.resolve())})
        else:
            try:
                rel = p.resolve().relative_to(Path.cwd())
                self._apply_to_item(row_data, {"type": "str", "value": str(rel)})
            except ValueError:
                self._apply_to_item(row_data, {"type": "str", "value": str(p.resolve())})

    def _item_pick_color(self, row_data: dict, output_type: str) -> None:
        color = QColorDialog.getColor(QColor("white"), self, "色を選択")
        if not color.isValid():
            return
        self._err_lbl.setText("")
        self._apply_to_item(row_data, _color_to_rv(color, output_type))

    def _item_df_from_clipboard(self, row_data: dict) -> None:
        try:
            from .dataframe_dialog import _DataFrameImportDialog, _read_clipboard_raw
            raw = _read_clipboard_raw()
            if not raw:
                self._err_lbl.setText("クリップボードにテーブルデータがありません")
                return
            dlg = _DataFrameImportDialog(raw, "クリップボード", self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            import serializers
            self._apply_to_item(row_data, serializers.serialize(dlg.result_dataframe()))
        except Exception as e:
            self._err_lbl.setText(f"クリップボードの読み込みに失敗しました: {e}")

    def _item_df_from_csv(self, row_data: dict) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "CSV ファイルを選択", db.get_home_dir(),
            "CSV ファイル (*.csv);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            from .dataframe_dialog import _DataFrameImportDialog, _read_csv_raw
            raw = _read_csv_raw(path_str)
            dlg = _DataFrameImportDialog(raw, Path(path_str).name, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            import serializers
            self._apply_to_item(row_data, serializers.serialize(dlg.result_dataframe()))
        except Exception as e:
            self._err_lbl.setText(f"CSV の読み込みに失敗しました: {e}")

    def _item_img_from_clipboard(self, row_data: dict, output_type: str) -> None:
        try:
            from PIL import Image
        except ImportError:
            self._err_lbl.setText("Pillow がインストールされていません")
            return
        from PySide6.QtCore import QBuffer, QIODevice
        import io
        qimg = QApplication.clipboard().image()
        if qimg.isNull():
            self._err_lbl.setText("クリップボードに画像がありません")
            return
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        qimg.save(buf, "PNG")
        img = Image.open(io.BytesIO(bytes(buf.data())))
        img.load()
        self._item_apply_image(row_data, img, output_type)

    def _item_img_from_file(self, row_data: dict, output_type: str) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "画像ファイルを選択", db.get_home_dir(),
            "画像ファイル (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            from PIL import Image
            img = Image.open(path_str)
            img.load()
        except Exception as e:
            self._err_lbl.setText(f"画像の読み込みに失敗しました: {e}")
            return
        self._item_apply_image(row_data, img, output_type)

    def _item_apply_image(self, row_data: dict, img, output_type: str) -> None:
        import serializers
        if output_type == "pil":
            self._apply_to_item(row_data, serializers.serialize(img))
        else:
            try:
                import numpy as np
                self._apply_to_item(row_data, serializers.serialize(np.array(img)))
            except ImportError:
                self._err_lbl.setText("numpy がインストールされていません")

    # ------------------------------------------------------------------
    # OK: 結果の収集
    # ------------------------------------------------------------------
    def _get_row_rv(self, row_data: dict, row_idx: int) -> dict | None:
        """1 行の値を rv_data として返す。エラー時は None を返す。"""
        import ast as _ast
        import serializers

        tv = row_data["typed_value"]
        if not isinstance(tv, _Unset):
            try:
                return serializers.serialize(tv)
            except Exception as e:
                self._err_lbl.setText(f"行 {row_idx + 1}: シリアライズ失敗: {e}")
                return None

        text = row_data["val_edit"].text().strip()
        if not text:
            self._err_lbl.setText(f"行 {row_idx + 1}: 値を入力してください")
            row_data["val_edit"].setFocus()
            return None
        try:
            value = _ast.literal_eval(text)
            return serializers.serialize(value)
        except (ValueError, SyntaxError) as e:
            self._err_lbl.setText(f"行 {row_idx + 1}: {e}")
            row_data["val_edit"].setFocus()
            return None

    def _on_ok(self) -> None:
        if self._col_type == "dict":
            pairs = []
            for i, rd in enumerate(self._rows):
                key_text = rd["key_edit"].text().strip() if rd["key_edit"] else ""
                if not key_text:
                    self._err_lbl.setText(f"行 {i + 1}: キーを入力してください")
                    if rd["key_edit"]:
                        rd["key_edit"].setFocus()
                    return
                v_rv = self._get_row_rv(rd, i)
                if v_rv is None:
                    return
                pairs.append([{"type": "str", "value": key_text}, v_rv])
            self._rv_data_out = {"type": "dict", "value": pairs}

        elif self._col_type == "tuple":
            items = []
            for i, rd in enumerate(self._rows):
                v_rv = self._get_row_rv(rd, i)
                if v_rv is None:
                    return
                items.append(v_rv)
            self._rv_data_out = {"type": "tuple", "value": items}

        else:  # list
            items = []
            for i, rd in enumerate(self._rows):
                v_rv = self._get_row_rv(rd, i)
                if v_rv is None:
                    return
                items.append(v_rv)
            self._rv_data_out = {"type": "list", "value": items}

        self.accept()

    def rv_data(self) -> dict | None:
        return self._rv_data_out


# ---------------------------------------------------------------------------
# Argument dialog (実行時に引数がある関数で表示)
# ---------------------------------------------------------------------------
class ArgDialog(QDialog):
    def __init__(
        self,
        params: list[str] | list[tuple[str, str | None]],
        history_manager=None,
        parent=None,
        *,
        python_exe: str | None = None,
        prefill: dict[int, dict] | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("引数の指定")
        self.setMinimumWidth(520)
        self.setStyleSheet(BASE_STYLE)
        rows = _normalize_arg_dialog_params(params)
        self._param_names    = [name for name, _, _ in rows]
        # *args / **kwargs を検出し、コレクションビルダー誘導用に型ヒントを合成する。
        # 例: *args: int  → tuple[int, ...]
        #     **kwargs: str → dict[str, str]
        self._vararg_indices:   set[int] = set()
        self._varkwarg_indices: set[int] = set()
        _synth_hints: list[str | None] = []
        for _si, (_sn, _, _sh) in enumerate(rows):
            if _sn.startswith("**"):
                self._varkwarg_indices.add(_si)
                _synth_hints.append(f"dict[str, {_sh}]" if _sh else "dict")
            elif _sn.startswith("*"):
                self._vararg_indices.add(_si)
                _synth_hints.append(f"tuple[{_sh}, ...]" if _sh else "tuple")
            else:
                _synth_hints.append(_sh)
        self._type_hints: list[str | None] = _synth_hints
        self._hm           = history_manager
        self._python_exe   = python_exe or sys.executable
        self._inputs:       list[QLineEdit | None] = []   # None for checkbox/path/dropdown/slider
        self._typed_values: list                   = [_UNSET] * len(rows)
        self._checkboxes:   dict[int, QCheckBox]   = {}
        self._path_inputs:  dict[int, QLineEdit]   = {}  # open_file / save_file / open_dir
        self._dropdowns:    dict[int, QComboBox]   = {}
        self._sliders:      dict[int, dict]        = {}  # widget/s_min/s_step/is_float/val_lbl
        self._ui_hints:     list[dict | None]      = []
        self._result:       list | None            = None

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        _has_normal = False  # True になったらループ後に先頭へリテラル説明を挿入

        for i, (name, default, hint) in enumerate(rows):
            cb_hint  = _extract_codebox_hint(hint) if hint else None
            ui_type  = cb_hint.get("ui") if cb_hint else None
            self._ui_hints.append(cb_hint)

            row = QHBoxLayout()
            lbl_text = f"{name}: {_unwrap_annotated(hint)}" if hint else f"{name}:"
            lbl = QLabel(lbl_text)
            lbl.setFixedWidth(110)

            if ui_type == "checkbox":
                # ── チェックボックス ──────────────────────────────────────
                cb_default = cb_hint.get("default", False)
                if default is not None:
                    try:
                        cb_default = ast.literal_eval(default)
                    except Exception:
                        pass
                cb = QCheckBox(lbl_text)
                cb.setChecked(bool(cb_default))
                cb.setStyleSheet("font-size:9pt;")
                self._checkboxes[i] = cb
                self._inputs.append(None)
                row.addWidget(cb)
                row.addStretch()

            elif ui_type == "password":
                # ── パスワード入力欄 ──────────────────────────────────────
                inp = QLineEdit()
                inp.setEchoMode(QLineEdit.EchoMode.Password)
                inp.setPlaceholderText("パスワードを入力")
                if default is not None:
                    inp.setText(default)
                inp.textEdited.connect(lambda _, idx=i: self._reset_typed(idx))
                self._inputs.append(inp)
                assist_btn = QToolButton()
                assist_btn.setText("▾")
                assist_btn.setToolTip("入力支援")
                assist_btn.setFixedWidth(28)
                assist_btn.clicked.connect(lambda checked=False, idx=i: self._show_assist_menu(idx))
                row.addWidget(lbl)
                row.addWidget(inp)
                row.addWidget(assist_btn)

            elif ui_type in ("open_file", "save_file", "open_dir"):
                # ── ファイル / フォルダ選択 ──────────────────────────────
                path_str = ""
                if default is not None:
                    try:
                        val = ast.literal_eval(default)
                        if isinstance(val, str):
                            path_str = val
                    except Exception:
                        pass
                inp = QLineEdit(path_str)
                inp.setPlaceholderText("パスを選択または入力…")
                self._path_inputs[i] = inp
                self._inputs.append(None)
                browse_btn = QPushButton("…")
                browse_btn.setFixedWidth(36)
                if ui_type == "open_dir":
                    browse_btn.clicked.connect(
                        lambda checked=False, w=inp: self._browse_dir(w)
                    )
                else:
                    flt  = (cb_hint.get("filter", "") if cb_hint else "")
                    save = (ui_type == "save_file")
                    browse_btn.clicked.connect(
                        lambda checked=False, w=inp, f=flt, s=save: self._browse_file(w, f, s)
                    )
                row.addWidget(lbl)
                row.addWidget(inp)
                row.addWidget(browse_btn)

            elif ui_type == "dropdown":
                # ── プルダウン ────────────────────────────────────────────
                resolved = _unwrap_annotated(hint) if hint else ""
                items: list[str] = _extract_literal_items(resolved) or []
                if not items:
                    items = list(cb_hint.get("items") or []) if cb_hint else []
                # デフォルト値が items にない場合は通常入力にフォールバック
                default_idx = 0
                if items and default is not None:
                    try:
                        dv = str(ast.literal_eval(default))
                        if dv in items:
                            default_idx = items.index(dv)
                        else:
                            items = []  # フォールバックトリガー
                    except Exception:
                        items = []
                if not items:
                    inp = self._make_normal_lineedit(i, default)
                    _has_normal = True
                    row.addWidget(lbl)
                    row.addWidget(inp)
                    layout.addLayout(row)
                    continue
                combo = QComboBox()
                for item in items:
                    combo.addItem(item)
                combo.setCurrentIndex(default_idx)
                self._dropdowns[i] = combo
                self._inputs.append(None)
                row.addWidget(lbl)
                row.addWidget(combo)

            elif ui_type == "slider":
                # ── スライダー ────────────────────────────────────────────
                resolved  = _unwrap_annotated(hint) if hint else ""
                is_float  = resolved in ("float", "float16", "float32", "float64")
                s_min  = float(cb_hint.get("min",  0))
                s_max  = float(cb_hint.get("max",  100))
                s_step = float(cb_hint.get("step", 0.01 if is_float else 1))
                start_val = s_min
                if default is not None:
                    try:
                        dv = float(ast.literal_eval(default))
                        if s_min <= dv <= s_max:
                            start_val = dv
                        else:
                            raise ValueError("out of range")
                    except Exception:
                        inp = self._make_normal_lineedit(i, default)
                        _has_normal = True
                        row.addWidget(lbl)
                        row.addWidget(inp)
                        layout.addLayout(row)
                        continue
                n_steps    = max(1, round((s_max - s_min) / s_step))
                start_tick = round((start_val - s_min) / s_step)
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setRange(0, n_steps)
                slider.setValue(start_tick)
                val_lbl = QLabel()
                val_lbl.setFixedWidth(60)
                val_lbl.setAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self._sliders[i] = {
                    "widget": slider, "s_min": s_min, "s_step": s_step,
                    "is_float": is_float, "val_lbl": val_lbl,
                }
                self._inputs.append(None)
                self._on_slider_changed(i, start_tick)
                slider.valueChanged.connect(
                    lambda v, idx=i: self._on_slider_changed(idx, v)
                )
                row.addWidget(lbl)
                row.addWidget(slider)
                row.addWidget(val_lbl)

            else:
                # ── 通常 QLineEdit ────────────────────────────────────────
                _has_normal = True

                # デフォルト値が literal_eval 不可かどうか判定
                _default_unliteral = False
                if default is not None:
                    try:
                        ast.literal_eval(default)
                    except (ValueError, SyntaxError):
                        _default_unliteral = True

                assist_btn = QToolButton()
                assist_btn.setText("▾")
                assist_btn.setToolTip("入力支援")
                assist_btn.setFixedWidth(28)
                assist_btn.clicked.connect(lambda checked=False, idx=i: self._show_assist_menu(idx))

                if _default_unliteral:
                    # literal_eval 不可: グレーアウトでデフォルト式を表示
                    inp = QLineEdit()
                    inp.setPlaceholderText('例: 42   "hello"   [1, 2, 3]   {"key": "val"}')
                    inp.setText(f"default: {default}")
                    inp.setReadOnly(True)
                    inp.setStyleSheet(f"QLineEdit {{ color:{FG2}; font-style:italic; }}")
                    inp.textEdited.connect(lambda _, idx=i: self._reset_typed(idx))
                    self._inputs.append(inp)
                    self._typed_values[i] = {"__default_expr__": default}

                    assist_btn.setVisible(False)

                    reset_btn = QPushButton("手動入力に戻す")
                    reset_btn.setFixedWidth(100)
                    reset_btn.setStyleSheet("font-size:8pt;")

                    def _on_reset_default(
                        checked=False, idx=i, w=inp, ab=assist_btn, rb=reset_btn
                    ):
                        w.clear()
                        w.setPlaceholderText('例: 42   "hello"   [1, 2, 3]   {"key": "val"}')
                        w.setReadOnly(False)
                        w.setStyleSheet("")
                        self._typed_values[idx] = _UNSET
                        ab.setVisible(True)
                        rb.setVisible(False)
                        w.setFocus()

                    reset_btn.clicked.connect(_on_reset_default)

                    row.addWidget(lbl)
                    row.addWidget(inp)
                    row.addWidget(assist_btn)
                    row.addWidget(reset_btn)
                else:
                    inp = self._make_normal_lineedit(i, default)
                    # *args / **kwargs 用プレースホルダーを上書き
                    if i in self._vararg_indices:
                        inp.setPlaceholderText('例: (1, 2, 3)   ()')
                    elif i in self._varkwarg_indices:
                        inp.setPlaceholderText('例: {"key": "val"}   {}')
                    row.addWidget(lbl)
                    row.addWidget(inp)
                    row.addWidget(assist_btn)

            layout.addLayout(row)

        if _has_normal:
            layout.insertWidget(0, QLabel("Python リテラルで引数を指定してください。"))

        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        layout.addWidget(self._err_lbl)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        # 事前設定値を適用 (送る機能から呼ばれる場合)
        if prefill:
            for idx, rv_data in prefill.items():
                if 0 <= idx < len(self._inputs) and idx not in self._checkboxes:
                    self._apply_rv(idx, rv_data)

    # ------------------------------------------------------------------
    # 内部ヘルパー
    # ------------------------------------------------------------------
    def _make_normal_lineedit(self, idx: int, default: str | None) -> QLineEdit:
        """通常の QLineEdit を作成して self._inputs に追加する。"""
        inp = QLineEdit()
        inp.setPlaceholderText('例: 42   "hello"   [1, 2, 3]   {"key": "val"}')
        if default is not None:
            inp.setText(default)
        inp.textEdited.connect(lambda _, i=idx: self._reset_typed(i))
        self._inputs.append(inp)
        return inp

    def _browse_file(self, inp: QLineEdit, filter_str: str, save: bool) -> None:
        """ファイル選択ダイアログを開いてパスを inp にセットする。"""
        start_dir = inp.text() or db.get_home_dir()
        if save:
            path, _ = QFileDialog.getSaveFileName(
                self, "保存先を選択", start_dir, filter_str or "すべてのファイル (*)"
            )
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "ファイルを選択", start_dir, filter_str or "すべてのファイル (*)"
            )
        if path:
            inp.setText(path)

    def _browse_dir(self, inp: QLineEdit) -> None:
        """フォルダ選択ダイアログを開いてパスを inp にセットする。"""
        start_dir = inp.text() or db.get_home_dir()
        path = QFileDialog.getExistingDirectory(self, "フォルダを選択", start_dir)
        if path:
            inp.setText(path)

    def _on_slider_changed(self, idx: int, tick: int) -> None:
        """スライダー値変更時にラベルを更新する。"""
        info = self._sliders.get(idx)
        if info is None:
            return
        raw = info["s_min"] + tick * info["s_step"]
        if info["is_float"]:
            info["val_lbl"].setText(f"{raw:.6g}")
        else:
            info["val_lbl"].setText(str(int(round(raw))))

    # ------------------------------------------------------------------
    # 入力支援
    # ------------------------------------------------------------------
    def _reset_typed(self, idx: int) -> None:
        """手動編集時に typed_value をリセットし、スタイルを通常に戻す。"""
        inp = self._inputs[idx]
        if inp is None:
            return
        if not isinstance(self._typed_values[idx], _Unset):
            self._typed_values[idx] = _UNSET
            inp.setReadOnly(False)
            inp.setStyleSheet("")

    def _show_assist_menu(self, idx: int) -> None:
        menu = QMenu(self)
        ui_hint = self._ui_hints[idx]
        ui_type = ui_hint.get("ui") if ui_hint else None

        # パスワード欄: 機密定数のみ表示して即 exec
        if ui_type == "password":
            if not isinstance(self._typed_values[idx], _Unset):
                reset_act = menu.addAction("手動入力に戻す")
                reset_act.triggered.connect(lambda: self._reset_to_manual(idx))
                menu.addSeparator()
            try:
                import db as _db
                from .settings_dialog import _is_master_set as _ims
                if _ims():
                    _secret_meta = _db.get_secret_constants_meta()
                    if _secret_meta:
                        sec_menu = menu.addMenu("🔒 機密定数から")
                        for _sc in _secret_meta:
                            sec_menu.addAction(_sc["name"]).triggered.connect(
                                lambda _ch=False, _sid=_sc["id"], _sn=_sc["name"]:
                                    self._apply_secret_const(idx, _sid, _sn)
                            )
                    else:
                        menu.addAction("(機密定数が登録されていません)").setEnabled(False)
                else:
                    menu.addAction("(マスターパスワード未設定)").setEnabled(False)
            except Exception:
                pass
            menu.exec(QCursor.pos())
            return

        # 型ヒントによるフィルタ判定（Annotated[X, ...] は X を取り出して判定）
        hint = self._type_hints[idx]
        _resolved = _normalize_hint(_unwrap_annotated(hint)) if hint is not None else None
        # ヒントなし (None) → allowed=None → 全表示
        # ヒントあり・登録済み → 登録カテゴリのみ表示
        # ヒントあり・未登録 (list 等) → set() → 履歴のみ表示
        _has_none_hint = False
        if _resolved is None:
            allowed: set[str] | None = None
        else:
            _union_types, _has_none_hint = _extract_union_types(_resolved)
            if _union_types is not None:
                # Optional[T] / Union[T1, T2, ...] / T | U
                allowed = set()
                for _ut in _union_types:
                    _ut_base = _ut.split("[")[0]
                    _ut_allowed = _HINT_TO_ALLOWED.get(_ut, _HINT_TO_ALLOWED.get(_ut_base))
                    if _ut_allowed is None:
                        # いずれかの型が未登録 → 全表示
                        allowed = None
                        break
                    allowed = allowed | _ut_allowed
            else:
                _base = _resolved.split("[")[0]
                allowed = _HINT_TO_ALLOWED.get(_resolved, _HINT_TO_ALLOWED.get(_base, set()))

        def _show(cat: str) -> bool:
            return allowed is None or cat in allowed

        if not isinstance(self._typed_values[idx], _Unset):
            reset_act = menu.addAction("手動入力に戻す")
            reset_act.triggered.connect(lambda: self._reset_to_manual(idx))
            menu.addSeparator()

        # 「履歴から」は型ヒントの有無に関わらず常に表示
        hist_act = menu.addAction("履歴から")
        if self._hm is not None:
            hist_act.triggered.connect(lambda: self._pick_from_history(idx))
        else:
            hist_act.setEnabled(False)

        # 定数から
        try:
            import constants_db as _cdb
            _all_consts = _cdb.get_all_constants()
            if _resolved is not None:
                _union_types_c, _ = _extract_union_types(_resolved)
                if _union_types_c is not None:
                    # Union/Optional: 各型の accepted を合算
                    _accepted: set[str] = set()
                    for _ut in _union_types_c:
                        _ut_base = _ut.split("[")[0]
                        _ut_acc = _HINT_TO_TYPES.get(_ut) or _HINT_TO_TYPES.get(_ut_base) or set()
                        _accepted = _accepted | _ut_acc
                else:
                    _base = _resolved.split("[")[0]
                    _accepted = _HINT_TO_TYPES.get(_resolved) or _HINT_TO_TYPES.get(_base) or set()
                _filtered = [
                    c for c in _all_consts
                    if c.get("value_json") and
                    json.loads(c["value_json"]).get("type") in _accepted
                ] if _accepted else []
            else:
                _filtered = _all_consts
            if _filtered:
                const_menu = menu.addMenu("定数から")
                _groups_map = {g["id"]: g["name"] for g in _cdb.get_groups()}
                _groups_ordered = _cdb.get_groups()
                _ungrouped = [c for c in _filtered if c["group_id"] is None]
                for c in _ungrouped:
                    _rv = json.loads(c["value_json"])
                    const_menu.addAction(c["name"]).triggered.connect(
                        lambda _ch=False, r=_rv: self._apply_rv(idx, r))
                if _ungrouped:
                    const_menu.addSeparator()
                for g in _groups_ordered:
                    _gconsts = [c for c in _filtered if c["group_id"] == g["id"]]
                    if _gconsts:
                        _sub = const_menu.addMenu(g["name"])
                        for c in _gconsts:
                            _rv = json.loads(c["value_json"])
                            _sub.addAction(c["name"]).triggered.connect(
                                lambda _ch=False, r=_rv: self._apply_rv(idx, r))
        except Exception:
            pass

        # 機密定数から (str 型のみ / 型ヒントなし)
        if _resolved is None or _resolved == "str":
            try:
                import db as _db
                from .settings_dialog import _is_master_set as _ims
                if _ims():
                    _secret_meta = _db.get_secret_constants_meta()
                    if _secret_meta:
                        sec_menu = menu.addMenu("🔒 機密定数から")
                        for _sc in _secret_meta:
                            sec_menu.addAction(_sc["name"]).triggered.connect(
                                lambda _ch=False, _sid=_sc["id"], _sn=_sc["name"]:
                                    self._apply_secret_const(idx, _sid, _sn)
                            )
            except Exception:
                pass

        # パッケージ可用性 (FS チェック + キャッシュ)
        try:
            _has_pil    = _pkg_available("PIL",    self._python_exe)
            _has_numpy  = _pkg_available("numpy",  self._python_exe)
            _has_pandas = _pkg_available("pandas", self._python_exe)
        except Exception:
            _has_pil = _has_numpy = _has_pandas = True  # フォール���ック: 全表示

        # 型ヒントありでフィルタされる項目がある場合のみセパレータを追加
        _dt_any = (
            _show("datetime_datetime_obj") or _show("datetime_datetime_str")
            or _show("datetime_date_obj")  or _show("datetime_date_str")
            or _show("datetime_time_obj")  or _show("datetime_time_str")
        )
        _path_any = _show("path_pathlib") or _show("path_str")
        _color_any = _show("color_hex") or _show("color_int_rgb") or _show("color_float_rgb")
        has_extra = (
            _show("str_assist")
            or _dt_any
            or _path_any
            or _color_any
            or _show("latlng")
            or _show("structured")
            or (_show("dataframe") and _has_pandas)
            or (_show("image") and (_has_pil or _has_numpy))
            or _show("expr")
            or _has_none_hint
        )
        if has_extra:
            menu.addSeparator()

        # 文字列
        if _show("str_assist"):
            str_menu = menu.addMenu("文字列")
            str_menu.addAction("クリップボードから").triggered.connect(
                lambda: self._str_from_clipboard(idx))
            str_menu.addAction("マルチライン入力").triggered.connect(
                lambda: self._str_multiline(idx))
            str_menu.addAction("ファイルから").triggered.connect(
                lambda: self._str_from_file(idx))

        # 日付時刻系 — 階層メニュー（末端カテゴリ単位でフィルタ）
        if _dt_any:
            dt_top = menu.addMenu("日付時刻")
            _dt_dt_any = _show("datetime_datetime_obj") or _show("datetime_datetime_str")
            if _dt_dt_any:
                dt_dt = dt_top.addMenu("日付時刻")
                if _show("datetime_datetime_obj"):
                    dt_dt.addAction("datetime").triggered.connect(
                        lambda: self._pick_datetime(idx, "datetime", "object"))
                if _show("datetime_datetime_str"):
                    dt_dt.addAction("str").triggered.connect(
                        lambda: self._pick_datetime(idx, "datetime", "str"))
            _dt_d_any = _show("datetime_date_obj") or _show("datetime_date_str")
            if _dt_d_any:
                dt_d = dt_top.addMenu("日付")
                if _show("datetime_date_obj"):
                    dt_d.addAction("date").triggered.connect(
                        lambda: self._pick_datetime(idx, "date", "object"))
                if _show("datetime_date_str"):
                    dt_d.addAction("str").triggered.connect(
                        lambda: self._pick_datetime(idx, "date", "str"))
            _dt_t_any = _show("datetime_time_obj") or _show("datetime_time_str")
            if _dt_t_any:
                dt_t = dt_top.addMenu("時刻")
                if _show("datetime_time_obj"):
                    dt_t.addAction("time").triggered.connect(
                        lambda: self._pick_datetime(idx, "time", "object"))
                if _show("datetime_time_str"):
                    dt_t.addAction("str").triggered.connect(
                        lambda: self._pick_datetime(idx, "time", "str"))

        # パス（末端カテゴリ単位でフィルタ）
        if _path_any:
            path_menu = menu.addMenu("パス")
            file_menu = path_menu.addMenu("ファイル")
            if _show("path_pathlib"):
                file_menu.addAction("pathlib.Path").triggered.connect(
                    lambda: self._pick_path(idx, False, "pathlib"))
            if _show("path_str"):
                file_menu.addAction("str (絶対パス)").triggered.connect(
                    lambda: self._pick_path(idx, False, "abs"))
                file_menu.addAction("str (相対パス)").triggered.connect(
                    lambda: self._pick_path(idx, False, "rel"))
            dir_menu = path_menu.addMenu("フォルダ")
            if _show("path_pathlib"):
                dir_menu.addAction("pathlib.Path").triggered.connect(
                    lambda: self._pick_path(idx, True, "pathlib"))
            if _show("path_str"):
                dir_menu.addAction("str (絶対パス)").triggered.connect(
                    lambda: self._pick_path(idx, True, "abs"))
                dir_menu.addAction("str (相対パス)").triggered.connect(
                    lambda: self._pick_path(idx, True, "rel"))

        # 緯度経度
        if _show("latlng"):
            menu.addAction("緯度経度").triggered.connect(
                lambda: self._pick_latlng(idx))

        # 色
        _color_any = _show("color_hex") or _show("color_int_rgb") or _show("color_float_rgb")
        if _color_any:
            color_menu = menu.addMenu("色")
            if _show("color_hex"):
                color_menu.addAction("HEX 文字列 (str)").triggered.connect(
                    lambda: self._pick_color(idx, "hex"))
            if _show("color_int_rgb"):
                color_menu.addAction("RGB タプル (0–255)").triggered.connect(
                    lambda: self._pick_color(idx, "int_rgb"))
            if _show("color_float_rgb"):
                color_menu.addAction("RGB タプル (0.0–1.0)").triggered.connect(
                    lambda: self._pick_color(idx, "float_rgb"))

        # コレクションビルダー (list / tuple / dict)
        if _show("structured"):
            if _resolved is None:
                # 型ヒントなし: 3種類をサブメニューで表示
                coll_menu = menu.addMenu("コレクション入力")
                coll_menu.addAction("リスト入力").triggered.connect(
                    lambda: self._open_collection_builder(idx, "list"))
                coll_menu.addAction("タプル入力").triggered.connect(
                    lambda: self._open_collection_builder(idx, "tuple"))
                coll_menu.addAction("辞書入力").triggered.connect(
                    lambda: self._open_collection_builder(idx, "dict"))
            else:
                # Union/Optional の場合は各型について個別にビルダーを追加
                _union_types_cb, _ = _extract_union_types(_resolved)
                _cb_candidates = _union_types_cb if _union_types_cb is not None else [_resolved]
                for _cb_hint in _cb_candidates:
                    _cb_base = _cb_hint.split("[")[0]
                    if _cb_base not in ("list", "tuple", "dict"):
                        continue
                    # dict でキー型が str 以外のジェネリック辞書は非表示
                    if _cb_base == "dict" and "[" in _cb_hint:
                        _dict_args = _parse_generic_args(_cb_hint)
                        if _dict_args and _dict_args[0] not in ("str", "Any"):
                            continue
                    _builder_label = {
                        "list":  "リスト入力",
                        "tuple": "タプル入力",
                        "dict":  "辞書入力",
                    }[_cb_base]
                    menu.addAction(_builder_label).triggered.connect(
                        lambda _ch=False, _h=_cb_hint: self._open_collection_builder(idx, hint_override=_h))

        # 構造化データ
        if _show("structured"):
            struct_menu = menu.addMenu("構造化データから")
            struct_menu.addAction("JSON").triggered.connect(
                lambda: self._struct_from_json(idx))
            struct_menu.addAction("YAML").triggered.connect(
                lambda: self._struct_from_yaml(idx))

        # データフレーム (pandas がある場合のみ)
        if _show("dataframe") and _has_pandas:
            df_menu = menu.addMenu("データフレーム")
            df_menu.addAction("クリップボードから").triggered.connect(
                lambda: self._df_from_clipboard(idx))
            df_menu.addAction("CSVから").triggered.connect(
                lambda: self._df_from_csv(idx))

        # 画像 (PIL/numpy が少なくとも一方ある場合のみ)
        if _show("image") and (_has_pil or _has_numpy):
            img_menu = menu.addMenu("画像")
            img_clip_menu = img_menu.addMenu("クリップボードから")
            if _has_pil:
                img_clip_menu.addAction("PIL.Image").triggered.connect(
                    lambda: self._img_from_clipboard(idx, "pil"))
            if _has_numpy:
                img_clip_menu.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._img_from_clipboard(idx, "numpy"))
            img_file_menu = img_menu.addMenu("ファイルから")
            if _has_pil:
                img_file_menu.addAction("PIL.Image").triggered.connect(
                    lambda: self._img_from_file(idx, "pil"))
            if _has_numpy:
                img_file_menu.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._img_from_file(idx, "numpy"))

        # 式
        if _show("expr"):
            menu.addAction("式を入力").triggered.connect(lambda: self._enter_expr(idx))

        # None を入力 (Optional[T] / Union[..., None] / T | None の場合)
        if _has_none_hint:
            menu.addAction("None を入力").triggered.connect(
                lambda: self._apply_rv(idx, {"type": "NoneType", "value": None}))

        menu.exec(QCursor.pos())

    def _reset_to_manual(self, idx: int) -> None:
        self._typed_values[idx] = _UNSET
        inp = self._inputs[idx]
        if inp is None:
            return
        inp.setReadOnly(False)
        inp.setStyleSheet("")
        inp.clear()
        inp.setFocus()

    def _enter_expr(self, idx: int) -> None:
        existing = self._typed_values[idx]
        prefill = existing.get("__expr__", "") if isinstance(existing, dict) and "__expr__" in existing else ""
        text, ok = QInputDialog.getText(self, "式を入力", "Python 式:", text=prefill)
        if not ok:
            return
        text = text.strip()
        if not text:
            return
        try:
            ast.parse(text, mode='eval')
        except SyntaxError as e:
            self._err_lbl.setText(f"構文エラー: {e}")
            return
        self._err_lbl.setText("")
        self._typed_values[idx] = {"__expr__": text}
        inp = self._inputs[idx]
        if inp is not None:
            inp.setText(f"= {text}")
            inp.setReadOnly(True)
            inp.setStyleSheet(f"QLineEdit {{ color:{FG2}; font-style:italic; }}")

    def _pick_from_history(self, idx: int) -> None:
        dlg = _ArgHistoryPickerDialog(self._hm, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv_data = dlg.selected_rv_data()
        if rv_data is None:
            return
        self._apply_rv(idx, rv_data)

    # ── 文字列 ──────────────────────────────────────────────────────────
    def _str_from_clipboard(self, idx: int) -> None:
        text = QApplication.clipboard().text()
        if not text:
            self._err_lbl.setText("クリップボードにテキストがありません")
            return
        self._apply_rv(idx, {"type": "str", "value": text})

    def _str_multiline(self, idx: int) -> None:
        dlg = _MultilineInputDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv_data = dlg.rv_data()
        if rv_data is not None:
            self._apply_rv(idx, rv_data)

    def _str_from_file(self, idx: int) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "ファイルを選択", db.get_home_dir(),
            "テキストファイル (*.txt *.csv *.tsv *.json *.xml *.html *.md *.log *.yaml *.yml *.toml *.ini *.cfg *.conf);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            raw_bytes = Path(path_str).read_bytes()
            enc: str | None = None
            try:
                import chardet
                result = chardet.detect(raw_bytes)
                if result and result.get("confidence", 0) >= 0.5:
                    enc = result["encoding"]
            except ImportError:
                pass
            for candidate in ([enc] if enc else []) + ["utf-8-sig", "utf-8", "cp932", "shift_jis", "latin-1"]:
                if not candidate:
                    continue
                try:
                    text = raw_bytes.decode(candidate)
                    break
                except (UnicodeDecodeError, LookupError):
                    continue
            else:
                text = raw_bytes.decode("utf-8", errors="replace")
            self._err_lbl.setText("")
            self._apply_rv(idx, {"type": "str", "value": text})
        except Exception as e:
            self._err_lbl.setText(f"ファイルの読み込みに失敗しました: {e}")

    # ── 構造化データ ──────────────────────────────────────────────────────

    def _read_text_auto(self, path_str: str) -> str:
        """ファイルを文字コード自動検出で読み込んでテキストを返す。"""
        raw_bytes = Path(path_str).read_bytes()
        enc: str | None = None
        try:
            import chardet
            result = chardet.detect(raw_bytes)
            if result and result.get("confidence", 0) >= 0.5:
                enc = result["encoding"]
        except ImportError:
            pass
        for candidate in ([enc] if enc else []) + ["utf-8-sig", "utf-8", "cp932", "latin-1"]:
            if not candidate:
                continue
            try:
                return raw_bytes.decode(candidate)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw_bytes.decode("utf-8", errors="replace")

    def _struct_from_json(self, idx: int) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "JSON ファイルを選択", "",
            "JSON ファイル (*.json);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            text = self._read_text_auto(path_str)
            value = json.loads(text)
            import serializers
            self._err_lbl.setText("")
            self._apply_rv(idx, serializers.serialize(value))
        except Exception as e:
            self._err_lbl.setText(f"JSON の読み込みに失敗しました: {e}")

    def _struct_from_yaml(self, idx: int) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "YAML ファイルを選択", "",
            "YAML ファイル (*.yaml *.yml);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            import yaml
        except ImportError:
            self._err_lbl.setText("PyYAML がインストールされていません (pip install pyyaml)")
            return
        try:
            text = self._read_text_auto(path_str)
            value = yaml.safe_load(text)
            import serializers
            self._err_lbl.setText("")
            self._apply_rv(idx, serializers.serialize(value))
        except Exception as e:
            self._err_lbl.setText(f"YAML の読み込みに失敗しました: {e}")

    # ── コレクションビルダー ──────────────────────────────────────────────
    def _open_collection_builder(
        self,
        idx: int,
        force_type: str | None = None,
        hint_override: str | None = None,
    ) -> None:
        hint     = self._type_hints[idx]
        resolved = _unwrap_annotated(hint) if hint else None
        if hint_override:
            # Union/Optional の各型を個別に開く場合
            base     = hint_override.split("[")[0]
            hint_str = hint_override
        elif force_type:
            # 型ヒントなし or 型ヒントと異なる種別を強制指定された場合
            base     = force_type
            hint_str = force_type
        else:
            base     = resolved.split("[")[0] if resolved else "list"
            hint_str = resolved or "list"
        if base not in ("list", "tuple", "dict"):
            base     = "list"
            hint_str = "list"
        dlg = _CollectionBuilderDialog(
            base, hint_str, self._hm, self._python_exe, self
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv = dlg.rv_data()
        if rv is not None:
            self._apply_rv(idx, rv)

    # ── 日付時刻 ─────────────────────────────────────────────────────────
    def _pick_datetime(self, idx: int, mode: str, output_type: str = "object") -> None:
        dlg = _DateTimePickerDialog(mode, self, initial_output=output_type)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rv_data = dlg.rv_data()
        if rv_data is not None:
            self._apply_rv(idx, rv_data)

    # ── パス ─────────────────────────────────────────────────────────────
    def _pick_path(self, idx: int, is_dir: bool, output_type: str) -> None:
        home = db.get_home_dir()
        if is_dir:
            path_str = QFileDialog.getExistingDirectory(self, "フォルダを選択", home)
        else:
            path_str, _ = QFileDialog.getOpenFileName(self, "ファイルを選択", home)
        if not path_str:
            return

        p = Path(path_str)
        self._err_lbl.setText("")

        if output_type == "pathlib":
            import serializers
            self._apply_rv(idx, serializers.serialize(p))
        elif output_type == "abs":
            self._apply_rv(idx, {"type": "str", "value": str(p.resolve())})
        else:  # rel
            try:
                rel = p.resolve().relative_to(Path.cwd())
                self._apply_rv(idx, {"type": "str", "value": str(rel)})
            except ValueError:
                self._err_lbl.setText("相対パスに変換できないため絶対パスを使用します。")
                self._apply_rv(idx, {"type": "str", "value": str(p.resolve())})

    # ── 色 ───────────────────────────────────────────────────────────────
    def _pick_color(self, idx: int, output_type: str) -> None:
        color = QColorDialog.getColor(QColor("white"), self, "色を選択")
        if not color.isValid():
            return
        self._err_lbl.setText("")
        self._apply_rv(idx, _color_to_rv(color, output_type))

    # ── 緯度経度 ──────────────────────────────────────────────────────────
    def _pick_latlng(self, idx: int) -> None:
        from .latlng_dialog import LatLngPickerDialog
        existing = self._typed_values[idx]
        init = None
        if isinstance(existing, tuple) and len(existing) == 2:
            try:
                init = (float(existing[0]), float(existing[1]))
            except (TypeError, ValueError):
                pass
        # ArgDialog は exec() で動いているため、QWebEngineView を持つダイアログを
        # 子として open()/exec() するとネストしたイベントループ内で WebEngine が
        # 動作できずクラッシュする。parent=None + ApplicationModal で独立させる。
        dlg = LatLngPickerDialog(init_latlng=init, parent=None)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._latlng_dlg = dlg  # GC されないよう参照を保持
        dlg.accepted.connect(lambda: self._apply_latlng_result(idx, dlg))
        dlg.finished.connect(lambda _=None: setattr(self, '_latlng_dlg', None))
        dlg.show()

    def _apply_latlng_result(self, idx: int, dlg) -> None:
        result = dlg.result_latlng()
        if result is None:
            return
        lat, lng = result
        self._err_lbl.setText("")
        self._apply_rv(idx, {
            "type": "tuple",
            "value": [
                {"type": "float", "value": lat},
                {"type": "float", "value": lng},
            ],
        })

    # ── データフレーム ────────────────────────────────────────────────────
    def _df_from_clipboard(self, idx: int) -> None:
        try:
            import pandas as pd  # noqa: F401 – availability check
        except ImportError:
            self._err_lbl.setText("pandas がインストールされていません")
            return
        try:
            from .dataframe_dialog import _DataFrameImportDialog, _read_clipboard_raw
            raw = _read_clipboard_raw()
            if not raw:
                self._err_lbl.setText("クリップボードにテーブルデータがありません")
                return
            dlg = _DataFrameImportDialog(raw, "クリップボード", self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            df = dlg.result_dataframe()
            import serializers
            self._apply_rv(idx, serializers.serialize(df))
        except Exception as e:
            self._err_lbl.setText(f"クリップボードの読み込みに失敗しました: {e}")

    # ── 画像 ─────────────────────────────────────────────────────────────
    def _img_from_clipboard(self, idx: int, output_type: str) -> None:
        try:
            from PIL import Image  # noqa: F401 – availability check
        except ImportError:
            self._err_lbl.setText("Pillow がインストールされていません")
            return
        from PySide6.QtCore import QBuffer, QIODevice
        import io

        qimg = QApplication.clipboard().image()
        if qimg.isNull():
            self._err_lbl.setText("クリップボードに画像がありません")
            return
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        qimg.save(buf, "PNG")
        from PIL import Image
        img = Image.open(io.BytesIO(bytes(buf.data())))
        img.load()
        self._apply_image(idx, img, output_type)

    def _img_from_file(self, idx: int, output_type: str) -> None:
        try:
            from PIL import Image  # noqa: F401 – availability check
        except ImportError:
            self._err_lbl.setText("Pillow がインストールされていません")
            return
        path_str, _ = QFileDialog.getOpenFileName(
            self, "画像ファイルを選択", db.get_home_dir(),
            "画像ファイル (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            from PIL import Image
            img = Image.open(path_str)
            img.load()
        except Exception as e:
            self._err_lbl.setText(f"画像の読み込みに失敗しました: {e}")
            return
        self._apply_image(idx, img, output_type)

    def _apply_image(self, idx: int, img, output_type: str) -> None:
        import serializers
        if output_type == "pil":
            self._apply_rv(idx, serializers.serialize(img))
        else:  # numpy
            try:
                import numpy as np
            except ImportError:
                self._err_lbl.setText("numpy がインストールされていません")
                return
            import numpy as np
            self._apply_rv(idx, serializers.serialize(np.array(img)))

    def _df_from_csv(self, idx: int) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "CSV ファイルを選択", db.get_home_dir(),
            "CSV ファイル (*.csv);;すべてのファイル (*)",
        )
        if not path_str:
            return
        try:
            import pandas as pd  # noqa: F401 – availability check
        except ImportError:
            self._err_lbl.setText("pandas がインストールされていません")
            return
        try:
            from .dataframe_dialog import _DataFrameImportDialog, _read_csv_raw
            from pathlib import Path
            raw = _read_csv_raw(path_str)
            dlg = _DataFrameImportDialog(raw, Path(path_str).name, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            df = dlg.result_dataframe()
            import serializers
            self._apply_rv(idx, serializers.serialize(df))
        except Exception as e:
            self._err_lbl.setText(f"CSV の読み込みに失敗しました: {e}")

    def _apply_rv(self, idx: int, rv_data: dict) -> None:
        """選択した戻り値データを入力欄に反映する。

        短いリテラル (repr が _DISPLAY_MAX 以内) のみ手動編集可能な形式で表示する。
        それ以外は _typed_values にデシリアライズ済み値を保持し、
        入力欄には先頭 _DISPLAY_MAX 文字のプレビューだけを表示する（読み取り専用）。
        """
        import serializers
        inp = self._inputs[idx]
        if inp is None:
            return  # checkbox param — not applicable
        self._err_lbl.setText("")

        # パスワード欄: str 型のみ受け付け、値は伏せて表示
        ui_hint = self._ui_hints[idx]
        if ui_hint and ui_hint.get("ui") == "password":
            if rv_data.get("type") == "str":
                try:
                    self._typed_values[idx] = serializers.deserialize(rv_data)
                    inp.setText("****")
                    inp.setReadOnly(True)
                    inp.setStyleSheet(f"QLineEdit {{ color:{FG2}; }}")
                except Exception as e:
                    self._err_lbl.setText(f"デシリアライズ失敗: {e}")
            return

        # ── リテラル可能な型: repr が短ければ手動編集可能として表示 ──────────
        if _is_literal(rv_data):
            try:
                value = serializers.deserialize(rv_data)
                text  = repr(value)
                if len(text) <= _DISPLAY_MAX:
                    inp.setText(text)
                    inp.setReadOnly(False)
                    inp.setStyleSheet("")
                    self._typed_values[idx] = _UNSET
                    return
                # repr が長すぎる → 型付き保持に落とす
                self._typed_values[idx] = value
            except Exception as e:
                self._err_lbl.setText(f"デシリアライズ失敗: {e}")
                return
        else:
            # ── リテラル不可: デシリアライズして _typed_values に保持 ──────────
            try:
                self._typed_values[idx] = serializers.deserialize(rv_data)
            except Exception:
                self._typed_values[idx] = rv_data

        # 型付き保持パス共通: プレビュー文字列だけ入力欄に表示
        type_str, preview = _rv_type_preview(rv_data)
        display = f"<{type_str}> {preview}" if preview else f"<{type_str}>"
        if len(display) > _DISPLAY_MAX:
            display = display[:_DISPLAY_MAX] + "…"
        inp.setText(display)
        inp.setReadOnly(True)
        inp.setStyleSheet(f"QLineEdit {{ color:{FG2}; }}")

    def _apply_secret_const(self, idx: int, sc_id: int, name: str) -> None:
        """機密定数をマスターパスワードで復号して引数に設定する。値は表示しない。"""
        import base64
        import crypto as _crypto
        import db as _db
        from .settings_dialog import _load_master_key_material

        mat = _load_master_key_material()
        if not mat:
            self._err_lbl.setText("マスターパスワードが設定されていません")
            return

        salt, verify_token = mat
        master_pw, ok = QInputDialog.getText(
            self,
            "機密定数",
            f"「{name}」を使用するにはマスターパスワードが必要です:",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return

        if not _crypto.verify_master_password(master_pw, verify_token, salt):
            self._err_lbl.setText("マスターパスワードが正しくありません")
            return

        enc_b64 = _db.get_secret_constant_enc(sc_id)
        if not enc_b64:
            self._err_lbl.setText("機密定数が見つかりません")
            return

        try:
            value_str = _crypto.decrypt(base64.b64decode(enc_b64), master_pw, salt)
        except Exception:
            self._err_lbl.setText("復号に失敗しました")
            return

        self._err_lbl.setText("")
        self._typed_values[idx] = value_str
        inp = self._inputs[idx]
        inp.setText(f"🔒 {name}  ****")
        inp.setReadOnly(True)
        inp.setStyleSheet(f"QLineEdit {{ color:{FG2}; }}")

    # ------------------------------------------------------------------
    # OK / 結果
    # ------------------------------------------------------------------
    def _on_ok(self) -> None:
        import ast as _ast
        results = []
        for i, inp in enumerate(self._inputs):
            ui_hint = self._ui_hints[i]
            ui_type = ui_hint.get("ui") if ui_hint else None

            # ── チェックボックス ──────────────────────────────────────────
            if i in self._checkboxes:
                results.append(self._checkboxes[i].isChecked())
                continue

            # ── ファイル / フォルダパス ───────────────────────────────────
            if i in self._path_inputs:
                text = self._path_inputs[i].text().strip()
                if not text:
                    self._err_lbl.setText(f"'{self._param_names[i]}' のパスを選択してください")
                    self._path_inputs[i].setFocus()
                    return
                results.append(Path(text))
                continue

            # ── プルダウン ────────────────────────────────────────────────
            if i in self._dropdowns:
                results.append(self._dropdowns[i].currentText())
                continue

            # ── スライダー ────────────────────────────────────────────────
            if i in self._sliders:
                info = self._sliders[i]
                raw  = info["s_min"] + info["widget"].value() * info["s_step"]
                results.append(float(raw) if info["is_float"] else int(round(raw)))
                continue

            # ── typed_values に値がある場合 ───────────────────────────────
            tv = self._typed_values[i]
            if not isinstance(tv, _Unset):
                results.append(tv)
                continue

            # ── パスワード欄: raw text をそのまま str として使用 ───────────
            if ui_type == "password":
                text = inp.text()   # strip しない (スペースも有効)
                if not text:
                    self._err_lbl.setText(f"'{self._param_names[i]}' を入力してください")
                    inp.setFocus()
                    return
                results.append(text)
                continue

            # ── 通常 QLineEdit: literal_eval ─────────────────────────────
            text = inp.text().strip()
            if not text:
                self._err_lbl.setText(f"'{self._param_names[i]}' を入力してください")
                inp.setFocus()
                return
            try:
                value = _ast.literal_eval(text)
            except (ValueError, SyntaxError) as e:
                self._err_lbl.setText(f"'{self._param_names[i]}': {e}")
                inp.setFocus()
                return

            # 型ヒントチェック (password と checkbox は上で処理済み)
            hint = self._type_hints[i]
            if hint is not None and not _check_type_hint(value, hint):
                actual = type(value).__name__
                self._err_lbl.setText(
                    f"'{self._param_names[i]}': {_unwrap_annotated(hint)} 型が必要ですが"
                    f" {actual} 型が入力されました"
                )
                inp.setFocus()
                return

            results.append(value)

        # *args / **kwargs をランナー展開用センチネルにラップする
        final_results: list = []
        for _i, _v in enumerate(results):
            if _i in self._vararg_indices:
                if not isinstance(_v, (tuple, list)):
                    _inp = self._inputs[_i]
                    self._err_lbl.setText(
                        f"'{self._param_names[_i]}': タプルを入力してください (例: (1, 2, 3))"
                    )
                    if _inp:
                        _inp.setFocus()
                    return
                final_results.append({"__varargs__": list(_v)})
            elif _i in self._varkwarg_indices:
                if not isinstance(_v, dict):
                    _inp = self._inputs[_i]
                    self._err_lbl.setText(
                        f"'{self._param_names[_i]}': 辞書を入力してください (例: {{\"key\": \"val\"}})"
                    )
                    if _inp:
                        _inp.setFocus()
                    return
                final_results.append({"__varkwargs__": _v})
            else:
                final_results.append(_v)
        self._result = final_results
        self.accept()

    def get_args(self) -> list | None:
        """評価済み引数リストを返す。キャンセル時は None。"""
        return self._result
