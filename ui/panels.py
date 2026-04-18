"""
左右パネル・LLMパネル:
  SnippetListItem  / SnippetListPanel — 左ペイン
  HistoryTab / EditorPanel           — 右ペイン
  LLMPanel                           — LLMサイドパネル
"""
import ast
import json

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor, QCursor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QPushButton, QToolButton,
    QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QComboBox, QCheckBox,
    QTextEdit, QPlainTextEdit, QTabWidget, QTreeWidget, QTreeWidgetItem,
    QFrame, QSplitter, QMessageBox, QDialog, QApplication, QDialogButtonBox,
)
from .theme import BG, BG2, FG, FG2, SEL, KW, ACCENT, DANGER, SUCCESS, NM, COMP
from .code_editor import CodeEditor
from .widgets import TagChip, TagFilterWidget, InlineTagInput
import db
import executor


def _set_gray(widget) -> None:
    """QPlainTextEdit の全テキストをグレー (FG2) で表示する。"""
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(FG2))
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    cursor.setCharFormat(fmt)


# ---------------------------------------------------------------------------
# Snippet list item
# ---------------------------------------------------------------------------
class SnippetListItem(QWidget):
    _BTN_W = 36
    _BTN_H = 36
    _BTN_STYLE = (f"background:{ACCENT}; color:{BG}; font-weight:bold;"
                  f" border-radius:18px; font-size:12pt;")

    def __init__(self, data: dict, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 6, 4, 6)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(6)
        title_color = COMP if data.get("is_composition") else FG
        title = QLabel(data["title"])
        title.setStyleSheet(f"font-weight:bold; color:{title_color}; font-size:10pt;")
        self._runs = QLabel(f"▶ {data.get('runs', 0)}")
        self._runs.setStyleSheet(f"color:{FG2}; font-size:8pt;")
        top.addWidget(title)
        top.addStretch()
        if data.get("is_composition"):
            comp_icon = QLabel("⬡")
            comp_icon.setStyleSheet(f"color:{COMP}; font-size:11pt;")
            comp_icon.setToolTip("コンポジション")
            top.addWidget(comp_icon)
        top.addWidget(self._runs)

        desc = QLabel(data.get("desc", ""))
        desc.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        desc.setWordWrap(True)

        tags_row = QHBoxLayout()
        tags_row.setSpacing(4)
        for tag in data.get("tags", []):
            tags_row.addWidget(TagChip(tag))
        tags_row.addStretch()

        layout.addLayout(top)
        layout.addWidget(desc)
        layout.addLayout(tags_row)

        # オーバーレイ Run ボタン（レイアウト外）
        self._run_btn = QPushButton("▶", self)
        self._run_btn.setFixedSize(self._BTN_W, self._BTN_H)
        self._run_btn.setStyleSheet(self._BTN_STYLE)
        self._run_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._run_btn.hide()
        self._exec_state = "idle"

    def _place_btn(self):
        x = self.width() - self._BTN_W - 4
        y = (self.height() - self._BTN_H) // 2
        self._run_btn.move(x, y)

    def set_exec_state(self, state: str) -> None:
        """state: 'idle' | 'this_running' | 'other_running'"""
        self._exec_state = state
        if state == "this_running":
            self._run_btn.setText("✕")
            self._run_btn.setStyleSheet(
                f"background:{DANGER}; color:white; font-weight:bold;"
                f" border-radius:18px; font-size:12pt;"
            )
            self._place_btn()
            self._runs.setVisible(False)
            self._run_btn.show()
            self._run_btn.raise_()
            self.setEnabled(True)
        elif state == "other_running":
            self._run_btn.hide()
            self._run_btn.setText("▶")
            self._run_btn.setStyleSheet(self._BTN_STYLE)
            self._runs.setVisible(True)
            self.setEnabled(False)
        else:  # idle
            self._run_btn.hide()
            self._run_btn.setText("▶")
            self._run_btn.setStyleSheet(self._BTN_STYLE)
            self._runs.setVisible(True)
            self.setEnabled(True)

    def enterEvent(self, event):
        if self._exec_state == "idle":
            self._runs.setVisible(False)
            self._place_btn()
            self._run_btn.show()
            self._run_btn.raise_()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self._exec_state == "idle":
            self._run_btn.hide()
            self._runs.setVisible(True)
        super().leaveEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._run_btn.isVisible():
            self._place_btn()


# ---------------------------------------------------------------------------
# Left panel — snippet list
# ---------------------------------------------------------------------------
class SnippetListPanel(QWidget):
    snippet_selected     = Signal(dict)   # スニペットが選択されたとき
    snippet_run_requested = Signal(dict)  # リストの ▶ ボタンが押されたとき
    count_changed        = Signal(int)    # 表示件数が変わったとき
    stop_requested       = Signal(int)    # 実行中アイテムの停止ボタンが押されたとき

    _SORT_MAP = {"名前順": "title", "実行回数": "runs", "更新日時": "updated_at"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 4, 8)
        layout.setSpacing(6)

        # --- 検索 & 追加 ---
        search_row = QHBoxLayout()
        search_row.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  インクリメントサーチ…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(list(self._SORT_MAP.keys()))
        _saved_sort = db.get_setting("snippet_sort") or "名前順"
        if _saved_sort in self._SORT_MAP:
            self.sort_combo.setCurrentText(_saved_sort)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        add_btn = QPushButton("＋ 追加")
        add_btn.setObjectName("add_btn")
        add_btn.setFixedWidth(70)
        add_btn.setToolTip("新しいスニペットを追加します")
        add_btn.clicked.connect(self._create_new)
        search_row.addWidget(self.search)
        search_row.addWidget(add_btn)
        layout.addLayout(search_row)

        # --- タグフィルタ (ラベルと入力欄を同行に) ---
        tag_freq = db.get_tag_freq()
        popular = sorted(tag_freq, key=lambda t: -tag_freq[t])
        self.tag_filter = InlineTagInput(popular=popular)
        self.tag_filter.tags_changed.connect(self._refresh)
        tag_header_row = QHBoxLayout()
        tag_header_row.setSpacing(6)
        tag_lbl = QLabel("タグ絞込:")
        tag_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        tag_header_row.addWidget(tag_lbl, alignment=Qt.AlignmentFlag.AlignTop)
        tag_header_row.addWidget(self.tag_filter)
        layout.addLayout(tag_header_row)

        # よく使うタグは左ペイン全幅で配置（タグ絞込ラベルの下に揃える）
        _pop_layout = self.tag_filter.popular_layout()
        if _pop_layout is not None:
            layout.addLayout(_pop_layout)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color:{SEL};")
        layout.addWidget(line)

        # --- リスト ---
        self.list_widget = QListWidget()
        self.list_widget.setSpacing(0)
        self.list_widget.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list_widget, stretch=1)

        # --- 並替 & 件数 ---
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(4)
        sort_lbl = QLabel("並替:")
        sort_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        self.sort_combo.setFixedWidth(96)
        self.sort_combo.setStyleSheet("font-size:9pt;")
        bottom_row.addWidget(sort_lbl)
        bottom_row.addWidget(self.sort_combo)
        bottom_row.addStretch()
        self._count_label = QLabel()
        self._count_label.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        bottom_row.addWidget(self._count_label)
        layout.addLayout(bottom_row)

        self._refresh()

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def refresh(self, select_id: int | None = None, *, emit: bool = False) -> None:
        """リストを再構築する。
        select_id が指定されればそのアイテムを選択する。
        emit=True のときのみ snippet_selected を発行する。
        """
        self._refresh(select_id=select_id, emit=emit)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _on_sort_changed(self) -> None:
        db.set_setting("snippet_sort", self.sort_combo.currentText())
        self._refresh()

    def _current_sort(self) -> str:
        return self._SORT_MAP.get(self.sort_combo.currentText(), "title")

    def _refresh(self, *_, select_id: int | None = None, emit: bool = False) -> None:
        search = self.search.text().strip()
        filter_tags = self.tag_filter.tags()
        sort = self._current_sort()

        snippets = db.get_all_snippets(search=search, filter_tags=filter_tags, sort=sort)

        self.list_widget.clear()
        for data in snippets:
            item = QListWidgetItem(self.list_widget)
            item.setData(Qt.ItemDataRole.UserRole, data["id"])
            widget = SnippetListItem(data)
            # ▶/⏹ ボタンを接続（実行状態に応じて動作が変わる）
            sid = data["id"]
            widget._run_btn.clicked.connect(
                lambda _, s=sid: self._on_item_btn_clicked(s)
            )

            # 実行中状態を再適用
            if self._running_id is not None:
                widget.set_exec_state(
                    "this_running" if sid == self._running_id else "other_running"
                )
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, widget)
            widget.adjustSize()
            sh = widget.sizeHint()
            sh.setHeight(sh.height() + 6)
            item.setSizeHint(sh)

        self._count_label.setText(f"{len(snippets)} 件")
        self.count_changed.emit(len(snippets))

        if select_id is not None:
            self._select_by_id(select_id, emit=emit)
        elif self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _select_by_id(self, snippet_id: int, *, emit: bool = False) -> None:
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == snippet_id:
                self.list_widget.setCurrentItem(item)
                self.list_widget.scrollToItem(item)
                if emit:
                    data = db.get_snippet(snippet_id)
                    if data:
                        self.snippet_selected.emit(data)
                return

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if self._running_id is not None:
            return  # 実行中は選択変更を無効化
        snippet_id = item.data(Qt.ItemDataRole.UserRole)
        data = db.get_snippet(snippet_id)
        if data:
            self.snippet_selected.emit(data)

    def _on_item_btn_clicked(self, snippet_id: int) -> None:
        if self._running_id == snippet_id:
            self.stop_requested.emit(snippet_id)
        elif self._running_id is None:
            self._on_list_run(snippet_id)

    def _on_list_run(self, snippet_id: int) -> None:
        data = db.get_snippet(snippet_id)
        if data:
            self.snippet_run_requested.emit(data)

    def set_execution_state(self, state: str, snippet_id: int) -> None:
        """実行状態を全アイテムに反映する。"""
        self._running_id = snippet_id if state == "running" else None
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            w = self.list_widget.itemWidget(item)
            if item and w:
                sid = item.data(Qt.ItemDataRole.UserRole)
                if state != "running":
                    w.set_exec_state("idle")
                elif sid == snippet_id:
                    w.set_exec_state("this_running")
                else:
                    w.set_exec_state("other_running")

    def _create_new(self) -> None:
        new_data = db.create_snippet()
        self._refresh(select_id=new_data["id"], emit=True)



# ---------------------------------------------------------------------------
# Helpers for history display
# ---------------------------------------------------------------------------
def _parse_rv(rv_json: str | None) -> tuple[str, str]:
    """return_value JSON から (型名, 値プレビュー) を返す。
    None が渡された場合は未保存扱い（呼び出し側で size_exceeded を先に判定すること）。
    """
    if rv_json is None:
        return ("—", "(なし)")
    try:
        d = json.loads(rv_json)
        tp = d.get("type", "?")
        v  = d.get("value")
        if tp == "NoneType":
            return ("None", "None")
        if tp in ("int", "float", "bool", "complex"):
            return (tp, str(v))
        if tp == "str":
            preview = repr(str(v))
            return (tp, preview[:60] + "…" if len(preview) > 60 else preview)
        if tp == "bytes":
            return (tp, f"b'...' ({len(v)} chars)")
        if tp in ("list", "tuple", "set", "frozenset"):
            n = len(v) if isinstance(v, list) else "?"
            return (tp, f"[{n} items]")
        if tp == "dict":
            n = len(v) if isinstance(v, list) else "?"
            return (tp, f"{{{n} keys}}")
        if tp == "ndarray":
            return (tp, f"shape={d.get('shape')} dtype={d.get('dtype')}")
        if tp == "DataFrame":
            return (tp, "(DataFrame)")
        if tp == "Series":
            return (tp, f"name={d.get('name')!r}")
        if tp == "datetime":
            return (tp, str(v)[:19])
        if tp == "Enum":
            return (d.get("class", "Enum").rsplit(".", 1)[-1], str(d.get("name")))
        return (tp, str(v)[:60] if v is not None else "")
    except Exception:
        return ("?", rv_json[:60])


# ---------------------------------------------------------------------------
# History detail dialog
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Run history tab
# ---------------------------------------------------------------------------
class HistoryTab(QWidget):
    send_requested = Signal(int, int, dict)   # (snippet_id, arg_idx, rv_data)

    def __init__(self, history_manager, parent=None):
        super().__init__(parent)
        self._hm      = history_manager
        self._entries: list[dict] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["#", "スニペット", "実行日時", "型", "戻り値", "stdout"])
        self._tree.setColumnWidth(0, 42)
        self._tree.setColumnWidth(1, 120)
        self._tree.setColumnWidth(2, 132)
        self._tree.setColumnWidth(3, 68)
        self._tree.setColumnWidth(4, 160)
        self._tree.setRootIsDecorated(False)
        self._tree.setAlternatingRowColors(True)
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background:{BG}; border:none;
                alternate-background-color:{BG2};
            }}
            QTreeWidget::item {{ padding:3px; }}
            QTreeWidget::item:selected {{ background:{SEL}; }}
            QHeaderView::section {{
                background:{BG2}; color:{FG2}; border:none;
                border-right:1px solid {SEL}; padding:3px;
            }}
        """)
        layout.addWidget(self._tree)

        reuse_row = QHBoxLayout()
        reuse_row.addStretch()
        self._copy_btn = QPushButton("戻り値をクリップボードにコピー")
        self._copy_btn.setStyleSheet(f"color:{ACCENT}; border:1px solid {ACCENT};")
        self._copy_btn.clicked.connect(self._on_copy)
        reuse_row.addWidget(self._copy_btn)
        layout.addLayout(reuse_row)

        self._tree.itemDoubleClicked.connect(self._on_double_click)

    # ------------------------------------------------------------------
    def load(self, _snippet_id=None) -> None:
        """スニペット切替時に呼ぶ（全件表示のため引数は無視）。"""
        self._refresh()

    def refresh(self) -> None:
        self._refresh()

    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        self._tree.clear()
        if self._hm is None:
            return

        self._entries = self._hm.get_all()
        for i, e in enumerate(self._entries, start=1):
            secret      = e.get("secret", False)
            size_exceeded = bool(e.get("size_exceeded", False))
            num_str     = f"🔒{i}" if secret else str(i)
            title       = e.get("snippet_title", "")
            ts          = e.get("executed_at", "")[:19]
            error       = e.get("error")

            if error:
                tp_str = "error"
                rv_str = error.strip().splitlines()[-1][:60]
            elif size_exceeded:
                tp_str = "—"
                rv_str = "(未保存: サイズ超過)"
            else:
                tp_str, rv_str = _parse_rv(e.get("return_value"))

            stdout_raw = e.get("stdout") or ""
            if size_exceeded:
                stdout_str = "(未保存: サイズ超過)"
            elif stdout_raw.strip():
                stdout_str = stdout_raw.strip().splitlines()[0][:60]
            else:
                stdout_str = "(出力なし)"

            item = QTreeWidgetItem([num_str, title, ts, tp_str, rv_str, stdout_str])
            if secret:
                for col in range(6):
                    item.setForeground(col, QColor(ACCENT))
            if error:
                item.setForeground(4, QColor(DANGER))
            if size_exceeded:
                item.setForeground(4, QColor(FG2))
                item.setForeground(5, QColor(FG2))
            elif not stdout_raw.strip():
                item.setForeground(5, QColor(FG2))
            if error:
                item.setToolTip(4, error.strip()[-400:])
            elif e.get("return_value"):
                item.setToolTip(4, e["return_value"][:400])
            if stdout_raw:
                item.setToolTip(5, stdout_raw.strip()[:400])
            self._tree.addTopLevelItem(item)

    def _on_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
        row = self._tree.indexOfTopLevelItem(item)
        if 0 <= row < len(self._entries):
            from .result_dialog import ResultDialog
            dlg = ResultDialog.from_entry(self._entries[row], parent=self)
            dlg.send_requested.connect(self.send_requested)
            dlg.exec()

    def _on_copy(self) -> None:
        item = self._tree.currentItem()
        if item is None or self._hm is None:
            return
        row = self._tree.indexOfTopLevelItem(item)
        if row < 0 or row >= len(self._entries):
            return
        rv_json = self._entries[row].get("return_value")
        if rv_json is None:
            return
        try:
            import serializers
            val  = serializers.deserialize(json.loads(rv_json))
            text = repr(val)
        except Exception:
            text = rv_json
        QApplication.clipboard().setText(text)
        self._copy_btn.setText("コピーしました ✓")
        QTimer.singleShot(1500, lambda: self._copy_btn.setText("戻り値をクリップボードにコピー"))


# ---------------------------------------------------------------------------
# Right panel — editor + output
# ---------------------------------------------------------------------------
class EditorPanel(QWidget):
    saved             = Signal(dict)       # 保存完了 (最新データ)
    deleted           = Signal(int)        # 削除完了 (snippet_id)
    run_state_changed = Signal(str, int)   # (状態: "running"/"done"/"error", snippet_id)
    run_result_ready  = Signal(dict, int)  # (result, snippet_id) — 完了/エラー時
    send_requested    = Signal(int, int, dict)  # 履歴ダイアログ送る (snippet_id, arg_idx, rv_data)

    _SAVE_DELAY_MS = 800

    def __init__(self, data: dict, history_manager=None, parent=None):
        super().__init__(parent)
        self._snippet_id: int | None = data.get("id")
        self._is_composition: bool = bool(data.get("is_composition", 0))
        self._loading = False
        self._hm      = history_manager
        self._runner  = executor.SnippetRunner(self)
        self._runner.finished.connect(self._on_run_finished)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 8, 8)
        layout.setSpacing(6)

        # --- ヘッダ行 (タイトル | モードピル群 | 削除 / Run) ---
        _pill = (
            f"QToolButton {{ border:none; border-radius:3px; padding:1px 8px;"
            f" font-size:9pt; color:{FG2}; background:transparent; }}"
            f"QToolButton:hover {{ background:{SEL}; color:{FG}; }}"
            f"QToolButton:checked {{ color:{ACCENT}; font-weight:bold; }}"
        )
        _pill_action = (
            f"QToolButton {{ border:none; border-radius:3px; padding:1px 8px;"
            f" font-size:9pt; color:{FG2}; background:transparent; }}"
            f"QToolButton:hover {{ background:{SEL}; color:{FG}; }}"
        )

        self._get_func_btn = QToolButton()
        self._get_func_btn.setText("𝑓→")
        self._get_func_btn.setToolTip("コードから関数名を取得してスニペット名にコピー")
        self._get_func_btn.setStyleSheet(_pill_action)
        self._get_func_btn.clicked.connect(self._on_get_func_name)

        _comp_pill = (
            f"QToolButton {{ border:none; border-radius:3px; padding:1px 8px;"
            f" font-size:9pt; color:{FG2}; background:transparent; }}"
            f"QToolButton:hover {{ background:{SEL}; color:{FG}; }}"
            f"QToolButton:checked {{ color:{ACCENT}; font-weight:bold; }}"
        )
        self._comp_toggle = QToolButton()
        self._comp_toggle.setCheckable(True)
        self._comp_toggle.setChecked(self._is_composition)
        self._comp_toggle.setStyleSheet(_comp_pill)
        self._comp_toggle.setToolTip(
            "🔩 スニペット / 🔧 コンポジション — クリックで切替\n"
            "コンポジション: コード内で全スニペットを関数として呼び出せます"
        )
        # 長い方("🔧 コンポジション")で実測してから固定幅を設定
        self._comp_toggle.setText("🔧 コンポジション")
        self._comp_toggle.ensurePolished()
        self._comp_toggle.setFixedWidth(self._comp_toggle.sizeHint().width())
        self._comp_toggle.setText("🔧 コンポジション" if self._is_composition else "🔩 スニペット")
        self._comp_toggle.toggled.connect(self._on_comp_toggled)

        _use_func_init = bool(data.get("use_func", 1))
        _func_pill = (
            f"QToolButton {{ border:none; border-radius:3px; padding:1px 8px;"
            f" font-size:9pt; color:{FG2}; background:transparent; }}"
            f"QToolButton:hover {{ background:{SEL}; color:{FG}; }}"
            f"QToolButton:checked {{ color:{ACCENT}; font-weight:bold; }}"
        )
        self._func_toggle = QToolButton()
        self._func_toggle.setCheckable(True)
        self._func_toggle.setChecked(_use_func_init)
        self._func_toggle.setStyleSheet(_func_pill)
        self._func_toggle.setToolTip(
            "f(x): タイトルと同名の関数をエントリーポイントとして呼び出す\n"
            "p(): コードをトップレベルで実行する"
        )
        # 長い方("f(x)")で実測してから固定幅を設定
        self._func_toggle.setText("f(x)")
        self._func_toggle.ensurePolished()
        self._func_toggle.setFixedWidth(self._func_toggle.sizeHint().width())
        self._func_toggle.setText("f(x)" if _use_func_init else "p()")
        self._func_toggle.toggled.connect(self._on_func_toggled)

        self._secret_btn = QToolButton()
        self._secret_btn.setCheckable(True)
        self._secret_btn.setText("🔓")
        self._secret_btn.setToolTip(
            "通常モード — クリックでシークレットモードに切替\n"
            "(シークレットモードの履歴はアプリ終了時に消えます)"
        )
        self._secret_btn.setStyleSheet(_pill)
        self._secret_btn.toggled.connect(self._on_secret_toggled)

        self._run_btn = QPushButton("▶  Run")
        self._run_btn.setObjectName("run_btn")
        self._run_btn.setFixedWidth(90)
        self._run_btn.setToolTip("コードを実行します")
        self._run_btn.clicked.connect(self._on_run)
        self._del_btn = QPushButton("削除")
        self._del_btn.setObjectName("del_btn")
        self._del_btn.setFixedWidth(60)
        self._del_btn.setToolTip("このスニペットを削除します")
        self._del_btn.clicked.connect(self._on_delete)

        def _hsep():
            ln = QFrame()
            ln.setFrameShape(QFrame.Shape.VLine)
            ln.setFixedWidth(1)
            ln.setStyleSheet(f"color:{SEL}; margin:6px 2px;")
            return ln

        for _b in (self._get_func_btn, self._comp_toggle,
                   self._func_toggle, self._secret_btn):
            _b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        self.title_edit = QLineEdit(data.get("title", ""))
        self.title_edit.setStyleSheet(
            f"font-size:14pt; font-weight:bold; border:none;"
            f" border-bottom:2px solid {ACCENT}; border-radius:0; background:transparent;"
        )
        header = QHBoxLayout()
        header.setSpacing(0)
        header.addWidget(self.title_edit)   # Expanding — 残りスペースを全て占有
        header.addSpacing(8)
        header.addWidget(self._get_func_btn)
        header.addWidget(_hsep())
        header.addWidget(self._comp_toggle)
        header.addWidget(self._func_toggle)
        header.addWidget(_hsep())
        header.addWidget(self._secret_btn)
        header.addSpacing(12)
        header.addWidget(self._del_btn)
        header.addSpacing(8)
        header.addWidget(self._run_btn)
        layout.addLayout(header)

        # --- 説明 ---
        self.desc_edit = QLineEdit(data.get("desc", ""))
        self.desc_edit.setPlaceholderText("説明 (任意)")
        layout.addWidget(self.desc_edit)

        # --- タグ編集 ---
        tags_row = QHBoxLayout()
        tags_row.addWidget(QLabel("タグ:"))
        tag_freq = db.get_tag_freq()
        popular = sorted(tag_freq, key=lambda t: -tag_freq[t])
        self.tag_editor = InlineTagInput(popular=popular, show_popular=False)
        self.tag_editor.set_tags(data.get("tags", []))
        tags_row.addWidget(self.tag_editor)
        layout.addLayout(tags_row)

        # --- コードエディタ / 出力 ---
        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.setHandleWidth(4)

        editor_frame = QFrame()
        editor_frame.setStyleSheet(
            f"QFrame {{ border:1px solid {SEL}; border-radius:4px; }}"
        )
        ef_layout = QVBoxLayout(editor_frame)
        ef_layout.setContentsMargins(0, 0, 0, 0)
        ef_layout.setSpacing(0)

        # ソースヘッダ行（ラベル + 外部LLMボタン）
        _eh_widget = QWidget()
        _eh_widget.setStyleSheet(
            f"background:{BG2}; border-bottom:1px solid {SEL};"
        )
        _eh_layout = QHBoxLayout(_eh_widget)
        _eh_layout.setContentsMargins(6, 2, 4, 2)
        _eh_layout.setSpacing(4)
        _eh_lbl = QLabel("ソース")
        _eh_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt; background:transparent; border:none;")
        self._ext_llm_btn = QToolButton()
        self._ext_llm_btn.setText("🤖 外部LLM")
        self._ext_llm_btn.setStyleSheet(
            f"QToolButton {{ background:transparent; color:{FG2}; border:1px solid {SEL};"
            f" border-radius:3px; padding:1px 6px; font-size:8pt; }}"
            f"QToolButton:hover {{ background:{SEL}; color:{FG}; }}"
        )
        self._ext_llm_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._ext_llm_btn.setToolTip("外部 LLM (ChatGPT 等) を使ってコードを生成・改修する")
        self._ext_llm_btn.clicked.connect(self._open_ext_llm)
        _eh_layout.addWidget(_eh_lbl)
        _eh_layout.addStretch()
        _eh_layout.addWidget(self._ext_llm_btn)

        # スニペット + f(x) モードのときのみ表示
        self._update_ext_llm_btn_visibility()

        self.editor = CodeEditor()
        self.editor.setPlainText(data.get("code", ""))
        ef_layout.addWidget(_eh_widget)
        ef_layout.addWidget(self.editor)
        vsplit.addWidget(editor_frame)

        self._out_tabs = QTabWidget()
        self._stdout_w = QPlainTextEdit()
        self._stdout_w.setReadOnly(True)
        self._stdout_w.setPlainText("# まだ実行されていません")
        self._stdout_w.setStyleSheet(
            f"background:{BG2}; color:{SUCCESS}; font-family:'Consolas','Courier New';"
        )
        self._out_tabs.addTab(self._stdout_w, "標準出力")
        self._ret_w = QPlainTextEdit()
        self._ret_w.setReadOnly(True)
        self._ret_w.setPlainText("null")
        self._ret_w.setStyleSheet(
            f"background:{BG2}; color:{NM}; font-family:'Consolas','Courier New';"
        )
        self._out_tabs.addTab(self._ret_w, "戻り値 (JSON)")
        self._history_tab = HistoryTab(history_manager)
        self._history_tab.load(self._snippet_id)
        self._history_tab.send_requested.connect(self.send_requested)
        self._out_tabs.addTab(self._history_tab, "実行履歴")
        vsplit.addWidget(self._out_tabs)
        vsplit.setSizes([400, 180])

        layout.addWidget(vsplit)

        # --- 自動保存タイマー ---
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(self._SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._do_save)

        # 変更検知
        self.title_edit.textChanged.connect(self._on_changed)
        self.desc_edit.textChanged.connect(self._on_changed)
        self.editor.textChanged.connect(self._on_changed)
        self.tag_editor.tags_changed.connect(self._on_changed)

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def load(self, data: dict) -> None:
        """新しいスニペット/コンポジションをエディタに読み込む。自動保存はトリガしない。"""
        self._loading = True
        self._snippet_id = data.get("id")
        self._is_composition = bool(data.get("is_composition", 0))

        # 重複エラー状態のままタイトルが変更されずにスニペットを切り替えた場合は
        # タイトル入力欄をリセットする（DB 側は保存されていないので不整合なし）
        self.title_edit.setStyleSheet(
            f"font-size:14pt; font-weight:bold; border:none;"
            f" border-bottom:2px solid {ACCENT}; border-radius:0; background:transparent;"
        )
        self.title_edit.setToolTip("")

        self.title_edit.setText(data.get("title", ""))
        self.desc_edit.setText(data.get("desc", ""))
        self.editor.setPlainText(data.get("code", ""))
        self.tag_editor.set_tags(data.get("tags", []))
        use_func = bool(data.get("use_func", 1))
        self._func_toggle.setChecked(use_func)
        self._func_toggle.setText("f(x)" if use_func else "p()")

        # コンポジション/スニペットの切り替え表示
        self._comp_toggle.setChecked(self._is_composition)
        self._comp_toggle.setText("🔧 コンポジション" if self._is_composition else "🔩 スニペット")
        self._update_ext_llm_btn_visibility()

        self._loading = False
        self._history_tab.load(self._snippet_id)

    def trigger_run(self) -> None:
        """プログラム的に Run を起動する（リストの ▶ ボタン用）。"""
        self._on_run()

    def run_with_prefill(self, arg_idx: int, rv_data: dict) -> None:
        """送る機能: 指定引数を事前設定した状態で実行ダイアログを開く。"""
        self._prefill_args = {arg_idx: rv_data}
        self._on_run()

    # ------------------------------------------------------------------
    # 関数名取得
    # ------------------------------------------------------------------
    def _on_get_func_name(self) -> None:
        """コードをパースしてトップレベル関数名をスニペット名にコピーする。"""
        code = self.editor.toPlainText()
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return

        names = [
            node.name
            for node in ast.iter_child_nodes(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        if not names:
            return

        if len(names) == 1:
            self.title_edit.setText(names[0])
            return

        # 複数関数: 選択ダイアログ
        dlg = QDialog(self)
        dlg.setWindowTitle("関数名を選択")
        dlg.setStyleSheet(self.styleSheet())
        dlg.setMinimumWidth(260)
        vbox = QVBoxLayout(dlg)
        vbox.setSpacing(8)
        vbox.addWidget(QLabel("スニペット名にコピーする関数を選択してください:"))
        lst = QListWidget()
        for n in names:
            lst.addItem(n)
        lst.setCurrentRow(0)
        lst.itemDoubleClicked.connect(lambda _: dlg.accept())
        vbox.addWidget(lst)
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        item = lst.currentItem()
        if item:
            self.title_edit.setText(item.text())

    # ------------------------------------------------------------------
    # Toggle handlers
    # ------------------------------------------------------------------
    def _on_comp_toggled(self, checked: bool) -> None:
        """コンポジション/スニペット切り替え。"""
        self._is_composition = checked
        self._comp_toggle.setText("🔧 コンポジション" if checked else "🔩 スニペット")
        self._update_ext_llm_btn_visibility()
        self._on_changed()

    def _on_func_toggled(self, checked: bool) -> None:
        """関数モード/プレーン実行切り替え。"""
        self._func_toggle.setText("f(x)" if checked else "p()")
        self._update_ext_llm_btn_visibility()
        self._on_changed()

    def _update_ext_llm_btn_visibility(self) -> None:
        """スニペット + f(x) モードのときのみ外部LLMボタンを表示する。"""
        visible = (
            not self._is_composition
            and self._func_toggle.isChecked()
        )
        self._ext_llm_btn.setVisible(visible)

    # ------------------------------------------------------------------
    # 外部 LLM ダイアログ
    # ------------------------------------------------------------------
    def _open_ext_llm(self) -> None:
        from .external_llm_dialog import ExternalLLMDialog
        dlg = ExternalLLMDialog(
            existing_code=self.editor.toPlainText(),
            parent=self,
        )
        dlg.result_applied.connect(self._apply_llm_result)
        dlg.exec()

    def _apply_llm_result(self, parsed: dict) -> None:
        """外部 LLM の結果をエディタ・タイトル・説明・タグに反映する。"""
        self.editor.setPlainText(parsed["code"])
        if parsed.get("title"):
            self.title_edit.setText(parsed["title"])
        if parsed.get("desc"):
            self.desc_edit.setText(parsed["desc"])
        if parsed.get("tags"):
            self.tag_editor.set_tags(parsed["tags"])

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------
    def _on_run(self) -> None:
        if self._runner.is_running or self._snippet_id is None:
            return
        prefill = getattr(self, "_prefill_args", None)
        self._prefill_args = None

        # 未保存の変更があれば先に保存
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._do_save()

        code = self.editor.toPlainText()
        use_func = self._func_toggle.isChecked()

        python_exe, _ = executor.resolve_python(db.get_active_env())

        func_name = ""
        args: list = []
        if use_func:
            title     = self.title_edit.text().strip()
            func_name = executor.sanitize_title(title)

            params = executor.get_func_params(code, func_name)
            if params is not None and params:
                _imap  = executor.build_import_map(code)
                _amap  = executor.build_alias_map(code)
                params = [
                    (name, default,
                     executor.resolve_hint(executor.resolve_alias(hint, _amap), _imap)
                     if hint else None)
                    for name, default, hint in params
                ]
            if params is None:
                self._stdout_w.setPlainText(
                    f"エラー: 関数 '{func_name}' がコード内に見つかりません\n\n"
                    f"スニペットのタイトルと同名の関数をエントリーポイントとして定義してください。"
                )
                self._out_tabs.setCurrentIndex(0)
                return

            if params:
                from .dialogs import ArgDialog
                dlg = ArgDialog(params, self._hm, self, python_exe=python_exe,
                                prefill=prefill)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                args = dlg.get_args()
                if args is None:
                    return

        self._run_btn.setText("✕ Stop")
        self._run_btn.setObjectName("del_btn")   # 赤スタイルに切り替え
        self._run_btn.setStyleSheet("")           # objectName を反映させる
        self._run_btn.clicked.disconnect()
        self._run_btn.clicked.connect(self._on_stop)
        self._stdout_w.setPlainText("実行中…")
        self._ret_w.setPlainText("")
        self._out_tabs.setCurrentIndex(0)

        self.run_state_changed.emit("running", self._snippet_id)

        # コンポジション: 全スニペット（コンポジション以外）を名前空間として渡す
        snippets = None
        if self._is_composition:
            all_snips = db.get_all_snippets()
            snippets = [
                s for s in all_snips
                if not s.get("is_composition") and s.get("id") != self._snippet_id
            ]

        self._runner.run(python_exe, code, func_name, args, db.get_module_dirs(),
                         snippets=snippets)

    def _on_stop(self) -> None:
        """強制停止ボタン押下。"""
        self._runner.stop()

    def stop_run(self) -> None:
        """外部から停止を要求する（リストの停止ボタン用）。"""
        self._runner.stop()

    def _restore_run_btn(self) -> None:
        """Run ボタンを通常状態に戻す。"""
        self._run_btn.clicked.disconnect()
        self._run_btn.clicked.connect(self._on_run)
        self._run_btn.setText("▶  Run")
        self._run_btn.setObjectName("run_btn")
        self._run_btn.setStyleSheet("")   # objectName を反映させる

    def _on_run_finished(self, result: dict) -> None:
        self._restore_run_btn()

        # 戻り値型ヒントをコードから抽出して result に付加する
        if self._snippet_id is not None and not result.get("killed"):
            code      = self.editor.toPlainText()
            func_name = executor.sanitize_title(self.title_edit.text().strip())
            hint = executor.get_return_hint(code, func_name)
            if hint:
                hint = executor.resolve_alias(hint, executor.build_alias_map(code))
                result["return_hint"] = hint
                cb = executor.parse_codebox_hint(hint)
                if cb and cb.get("no_history"):
                    result["no_history"] = True

        stdout   = result.get("stdout", "")
        error    = result.get("error")
        ret_val  = result.get("return_value")
        killed   = result.get("killed", False)

        state = "error" if (error or killed) else "done"
        self.run_state_changed.emit(state, self._snippet_id or 0)
        self.run_result_ready.emit(result, self._snippet_id or 0)

        if error:
            combined = (stdout + "\n" if stdout else "") + error
            self._stdout_w.setPlainText(combined.strip())
            self._ret_w.setPlainText("null")
        elif killed:
            self._stdout_w.setPlainText(
                (stdout + "\n" if stdout else "") + "✕ 強制停止されました"
            )
        else:
            if stdout:
                self._stdout_w.setPlainText(stdout)
            else:
                self._stdout_w.setPlainText("(出力なし)")
                _set_gray(self._stdout_w)
            try:
                self._ret_w.setPlainText(
                    json.dumps(ret_val, ensure_ascii=False, indent=2)
                )
            except (TypeError, ValueError):
                self._ret_w.setPlainText(repr(ret_val))

        # 履歴に追加
        if self._snippet_id is not None and self._hm is not None:
            self._hm.add(self._snippet_id, result)
            self._history_tab.refresh()

        # 実行回数を更新
        if self._snippet_id is not None:
            snap = db.get_snippet(self._snippet_id)
            if snap:
                updated = db.update_snippet(
                    self._snippet_id, runs=snap.get("runs", 0) + 1
                )
                if updated:
                    self.saved.emit(updated)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _on_secret_toggled(self, checked: bool) -> None:
        if self._hm is not None:
            self._hm.set_secret_mode(checked)
        if checked:
            self._secret_btn.setText("🕵")
            self._secret_btn.setToolTip(
                "シークレットモード — クリックで通常モードに切替\n(履歴はアプリ終了時に消えます)"
            )
        else:
            self._secret_btn.setText("🔓")
            self._secret_btn.setToolTip(
                "通常モード — クリックでシークレットモードに切替\n(シークレットモードの履歴はアプリ終了時に消えます)"
            )

    def _on_changed(self, *_) -> None:
        if self._loading or self._snippet_id is None:
            return
        self._save_timer.start()

    def _do_save(self) -> None:
        if self._snippet_id is None:
            return
        new_title = self.title_edit.text()
        if db.title_exists(new_title, exclude_id=self._snippet_id):
            self.title_edit.setStyleSheet(
                f"font-size:14pt; font-weight:bold; border:none;"
                f" border-bottom:2px solid {DANGER}; border-radius:0; background:transparent;"
            )
            self.title_edit.setToolTip("このタイトルは既に使用されています")
            return
        self.title_edit.setStyleSheet(
            f"font-size:14pt; font-weight:bold; border:none;"
            f" border-bottom:2px solid {ACCENT}; border-radius:0; background:transparent;"
        )
        self.title_edit.setToolTip("")
        updated = db.update_snippet(
            self._snippet_id,
            title=new_title,
            desc=self.desc_edit.text(),
            code=self.editor.toPlainText(),
            tags=self.tag_editor.tags(),
            use_func=1 if self._is_composition else int(self._func_toggle.isChecked()),
            is_composition=int(self._is_composition),
        )
        if updated:
            self.saved.emit(updated)

    def _on_delete(self) -> None:
        if self._snippet_id is None:
            return
        title = self.title_edit.text() or "このスニペット"
        reply = QMessageBox.question(
            self,
            "削除の確認",
            f"「{title}」を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._save_timer.stop()
            sid = self._snippet_id
            self._snippet_id = None
            db.delete_snippet(sid)
            self.deleted.emit(sid)


# ---------------------------------------------------------------------------
# LLM side panel
# ---------------------------------------------------------------------------
class LLMPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(320)
        self.setStyleSheet(f"background:{BG2}; border-left:1px solid {SEL};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        title = QLabel("LLM アシスタント")
        title.setStyleSheet(f"font-weight:bold; color:{KW}; font-size:11pt;")
        layout.addWidget(title)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("モデル:"))
        mc = QComboBox()
        mc.addItems(["claude-sonnet-4-6", "claude-opus-4-6", "gpt-4o"])
        model_row.addWidget(mc)
        layout.addLayout(model_row)

        self.history = QTextEdit()
        self.history.setReadOnly(True)
        self.history.setStyleSheet(f"background:{BG}; border:none;")
        self.history.setHtml(
            f'<p style="color:{FG2};">アシスタントに質問したり、コードの説明・改善を依頼できます。</p>'
            f'<p style="color:{FG2}; font-size:9pt;">例: "この関数を型アノテーション付きに書き直して"</p>'
        )
        layout.addWidget(self.history, stretch=1)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("メッセージを入力… (Ctrl+Enter で送信)")
        self.input.setFixedHeight(80)
        layout.addWidget(self.input)

        btn_row = QHBoxLayout()
        ctx = QCheckBox("現在のコードをコンテキストに含める")
        ctx.setChecked(True)
        ctx.setStyleSheet(
            f"color:{FG2}; font-size:9pt;"
            " QCheckBox::indicator { width:13px; height:13px;"
            " border:1px solid white; border-radius:2px; background:transparent; }"
            " QCheckBox::indicator:checked { background:white; }"
        )
        send = QPushButton("送信")
        send.setObjectName("run_btn")
        send.setFixedWidth(70)
        btn_row.addWidget(ctx)
        btn_row.addStretch()
        btn_row.addWidget(send)
        layout.addLayout(btn_row)
