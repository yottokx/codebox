"""
ScratchpadWindow — Python コードをその場で実行するモードレスウィンドウ。
"""
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QSplitter, QVBoxLayout, QHBoxLayout,
    QPushButton, QPlainTextEdit, QTabWidget, QMenu, QInputDialog,
    QLineEdit, QDialog, QTableWidget, QTableWidgetItem, QAbstractItemView,
    QHeaderView, QLabel, QMessageBox, QFileDialog,
)
from .code_editor import CodeEditor
from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE
import db
import executor
import scratchpad_db


# ---------------------------------------------------------------------------
# スクラッチ一覧ダイアログ
# ---------------------------------------------------------------------------
class _ScratchListDialog(QDialog):
    _COLS = ["", "名前", "作成日時", "更新日時"]

    def __init__(self, window: "ScratchpadWindow", parent=None):
        super().__init__(parent)
        self.setWindowTitle("スクラッチ一覧")
        self.setMinimumSize(620, 400)
        self._window = window

        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, len(self._COLS))
        self._table.setHorizontalHeaderLabels(self._COLS)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setAlternatingRowColors(False)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self._table)

        btn_row = QHBoxLayout()
        self._del_btn = QPushButton("削除")
        self._del_btn.setEnabled(False)
        self._del_btn.setStyleSheet(
            f"color:{DANGER}; border:1px solid {DANGER}; padding:4px 10px; border-radius:4px;"
        )
        self._del_btn.clicked.connect(self._on_delete)
        self._open_btn = QPushButton("開く / アクティブにする")
        self._open_btn.setEnabled(False)
        self._open_btn.clicked.connect(self._on_open)
        close_btn = QPushButton("閉じる")
        close_btn.clicked.connect(self.reject)
        btn_row.addWidget(self._del_btn)
        btn_row.addStretch()
        btn_row.addWidget(self._open_btn)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self._refresh()

    def _refresh(self):
        self._table.setRowCount(0)
        open_ids = self._window._open_scratch_ids()
        for s in scratchpad_db.get_all_scratches():  # updated_at DESC
            is_open = s["id"] in open_ids
            row = self._table.rowCount()
            self._table.insertRow(row)

            mark = QTableWidgetItem("●" if is_open else "")
            mark.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setData(Qt.ItemDataRole.UserRole, s["id"])
            if is_open:
                mark.setForeground(QColor(ACCENT))

            name_item = QTableWidgetItem(s["name"])
            created_item = QTableWidgetItem(s["created_at"])
            updated_item = QTableWidgetItem(s["updated_at"])

            for item in (mark, name_item, created_item, updated_item):
                if is_open:
                    item.setForeground(QColor(ACCENT))
                item.setData(Qt.ItemDataRole.UserRole, s["id"])

            self._table.setItem(row, 0, mark)
            self._table.setItem(row, 1, name_item)
            self._table.setItem(row, 2, created_item)
            self._table.setItem(row, 3, updated_item)

        self._on_selection_changed()

    def _selected_ids(self) -> list[int]:
        seen: set[int] = set()
        ids: list[int] = []
        for item in self._table.selectedItems():
            sid = item.data(Qt.ItemDataRole.UserRole)
            if sid not in seen:
                seen.add(sid)
                ids.append(sid)
        return ids

    def _on_selection_changed(self):
        ids = self._selected_ids()
        self._del_btn.setEnabled(bool(ids))
        self._open_btn.setEnabled(len(ids) == 1)

    def _on_double_click(self, _row, _col):
        ids = self._selected_ids()
        if len(ids) == 1:
            self._window._activate_or_open(ids[0])
            self.accept()

    def _on_open(self):
        ids = self._selected_ids()
        if len(ids) == 1:
            self._window._activate_or_open(ids[0])
            self.accept()

    def _on_delete(self):
        ids = self._selected_ids()
        if not ids:
            return
        names = []
        for sid in ids:
            s = scratchpad_db.get_scratch(sid)
            if s:
                names.append(f"・{s['name']}")
        msg = "以下のスクラッチを完全に削除しますか？\nこの操作は取り消せません。\n\n" + "\n".join(names)
        if QMessageBox.question(
            self, "削除の確認", msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        for sid in ids:
            self._window._delete_scratch(sid)
        self._refresh()


# ---------------------------------------------------------------------------
# 1タブ分のウィジェット
# ---------------------------------------------------------------------------
class _ScratchTab(QWidget):
    _AUTOSAVE_MS = 800

    def __init__(self, scratch_id: int, code: str = "", parent=None):
        super().__init__(parent)
        self.scratch_id = scratch_id

        self._runner = executor.SnippetRunner(self)
        self._runner.started.connect(self._on_started)
        self._runner.stderr_line.connect(self._on_stderr)
        self._runner.finished.connect(self._on_finished)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(self._AUTOSAVE_MS)
        self._save_timer.timeout.connect(self._auto_save)

        self.editor = CodeEditor()
        self.editor.setPlaceholderText("# Python コードを入力してください")

        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        self._output.setStyleSheet(
            f"background:{BG2}; color:{FG}; font-family:Consolas,'Courier New',monospace;"
            f" font-size:10pt; border:none; border-top:1px solid {SEL};"
        )
        self._output.setPlaceholderText("実行結果がここに表示されます")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.editor)
        splitter.addWidget(self._output)
        splitter.setSizes([420, 200])
        splitter.setHandleWidth(4)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        # self.editor.textChanged.disconnect if False else None # 不要？
        self.editor.setPlainText(code)
        self.editor.textChanged.connect(self._save_timer.start)

    @property
    def is_running(self) -> bool:
        return self._runner.is_running

    def run(self):
        code = self.editor.toPlainText().strip()
        if not code or self._runner.is_running:
            return
        self._output.clear()
        python_exe, _ = executor.resolve_python(db.get_active_env())
        self._runner.run(python_exe, code, "", [])

    def stop(self):
        self._runner.stop()

    def flush_save(self):
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._auto_save()

    def _auto_save(self):
        scratchpad_db.update_code(self.scratch_id, self.editor.toPlainText())

    def _on_started(self):
        if win := self._find_window():
            win._refresh_buttons()

    def _on_stderr(self, line: str):
        self._append_text(line + "\n", color=DANGER)

    def _on_finished(self, result: dict):
        if win := self._find_window():
            win._refresh_buttons()
        if result.get("killed"):
            self._append_text("⏹ 停止しました\n", color=FG2)
            return
        stdout = result.get("stdout", "")
        if stdout:
            self._append_text(stdout)
        error = result.get("error")
        if error:
            self._append_text(error, color=DANGER)
        elif not stdout:
            rv = result.get("return_value")
            if rv is not None:
                self._append_text(repr(rv) + "\n", color=ACCENT)
            else:
                self._append_text("✓ 完了\n", color=SUCCESS)

    def _find_window(self) -> "ScratchpadWindow | None":
        w = self.parent()
        while w is not None:
            if isinstance(w, ScratchpadWindow):
                return w
            w = w.parent()
        return None

    def _append_text(self, text: str, color: str | None = None):
        cursor = self._output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        if color:
            fmt.setForeground(QColor(color))
        cursor.setCharFormat(fmt)
        cursor.insertText(text)
        self._output.setTextCursor(cursor)
        self._output.ensureCursorVisible()


# ---------------------------------------------------------------------------
# メインウィンドウ
# ---------------------------------------------------------------------------
class ScratchpadWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("スクラッチパッド")
        self.resize(900, 650)
        self.setStyleSheet(BASE_STYLE)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        self._tab_counter = 0
        # scratch_id → _ScratchTab の逆引き
        self._tab_by_id: dict[int, _ScratchTab] = {}

        scratchpad_db.init_db()
        self._build_ui()
        self._load_open_scratches()

        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        shortcut.activated.connect(self._run)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        bar_widget = QWidget()
        bar_widget.setStyleSheet(f"background:{BG2}; border-bottom:1px solid {SEL};")
        bar = QHBoxLayout(bar_widget)
        bar.setContentsMargins(8, 4, 8, 4)
        bar.setSpacing(6)

        list_btn = QPushButton("スクラッチ一覧")
        list_btn.setStyleSheet("padding:4px 10px;")
        list_btn.clicked.connect(self._show_scratch_list)

        close_all_btn = QPushButton("すべて閉じる")
        close_all_btn.setStyleSheet("padding:4px 10px;")
        close_all_btn.clicked.connect(self._close_all_tabs)

        save_py_btn = QPushButton(".py に保存")
        save_py_btn.setStyleSheet("padding:4px 10px;")
        save_py_btn.clicked.connect(self._save_as_py)

        self._run_btn = QPushButton("▶ 実行 (Ctrl+Enter)")
        self._run_btn.setStyleSheet(
            f"background:{ACCENT}; color:{BG}; font-weight:bold;"
            f" padding:4px 12px; border-radius:4px;"
        )
        self._run_btn.clicked.connect(self._run)

        self._stop_btn = QPushButton("■ 停止")
        self._stop_btn.setStyleSheet(
            f"color:{DANGER}; border:1px solid {DANGER}; padding:4px 12px; border-radius:4px;"
        )
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._stop)

        bar.addWidget(list_btn)
        bar.addWidget(close_all_btn)
        bar.addWidget(save_py_btn)
        bar.addStretch()
        bar.addWidget(self._stop_btn)
        bar.addWidget(self._run_btn)

        # タブウィジェット
        self._tabs = QTabWidget()
        self._tabs.setTabsClosable(True)
        self._tabs.setMovable(True)
        self._tabs.tabCloseRequested.connect(self._close_tab)
        self._tabs.currentChanged.connect(lambda _: self._refresh_buttons())

        # "+" タブ追加ボタンをタブバー右端に配置
        add_btn = QPushButton("+")
        add_btn.setFixedHeight(self._tabs.tabBar().sizeHint().height())
        add_btn.setStyleSheet("padding:0 8px; font-weight:bold; font-size:14pt;")
        add_btn.setToolTip("新しいタブ (Ctrl+T)")
        add_btn.clicked.connect(self._add_tab)
        self._tabs.setCornerWidget(add_btn, Qt.Corner.TopRightCorner)

        # タブバーの右クリックをイベントフィルタで捕捉
        self._tabs.tabBar().installEventFilter(self)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar_widget)
        layout.addWidget(self._tabs)
        self.setCentralWidget(root)

        shortcut_new = QShortcut(QKeySequence("Ctrl+T"), self)
        shortcut_new.activated.connect(self._add_tab)

    # ------------------------------------------------------------------
    # イベントフィルタ（タブバー右クリック）
    # ------------------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj is self._tabs.tabBar() and event.type() == QEvent.Type.ContextMenu:
            self._show_tabbar_menu(event.pos())
            return True
        return super().eventFilter(obj, event)

    def _show_tabbar_menu(self, pos):
        tab_index = self._tabs.tabBar().tabAt(pos)
        menu = QMenu(self)

        if tab_index >= 0:
            menu.addAction("名前を変更...", lambda: self._rename_tab(tab_index))
            menu.addAction("このタブを閉じる", lambda: self._close_tab(tab_index))
            menu.addSeparator()

        menu.addAction("スクラッチ一覧...", self._show_scratch_list)
        menu.addAction("すべてのタブを閉じる", self._close_all_tabs)
        menu.exec(self._tabs.tabBar().mapToGlobal(pos))

    # ------------------------------------------------------------------
    # DB ロード
    # ------------------------------------------------------------------
    def _load_open_scratches(self):
        rows = scratchpad_db.get_open_scratches()
        if rows:
            for s in rows:
                self._open_tab(s["id"], s["name"], s["code"])
        else:
            self._add_tab()

    # ------------------------------------------------------------------
    # タブ操作
    # ------------------------------------------------------------------
    def _next_name(self) -> str:
        existing = {s["name"] for s in scratchpad_db.get_all_scratches()}
        while True:
            self._tab_counter += 1
            name = f"スクラッチ {self._tab_counter}"
            if name not in existing:
                return name

    def _add_tab(self):
        name = self._next_name()
        sid = scratchpad_db.create_scratch(name)
        self._open_tab(sid, name, "")

    def _open_tab(self, scratch_id: int, name: str, code: str):
        tab = _ScratchTab(scratch_id, code)
        self._tab_by_id[scratch_id] = tab
        self._tabs.addTab(tab, name)
        self._tabs.setCurrentWidget(tab)
        scratchpad_db.set_open(scratch_id, True)
        tab.editor.setFocus()

    def _close_tab(self, index: int):
        tab: _ScratchTab = self._tabs.widget(index)
        tab.flush_save()
        if tab.is_running:
            tab.stop()
        scratchpad_db.set_open(tab.scratch_id, False)
        self._tab_by_id.pop(tab.scratch_id, None)
        self._tabs.removeTab(index)
        if self._tabs.count() == 0:
            self._add_tab()

    def _close_all_tabs(self):
        for _ in range(self._tabs.count()):
            tab: _ScratchTab = self._tabs.widget(0)
            tab.flush_save()
            if tab.is_running:
                tab.stop()
            scratchpad_db.set_open(tab.scratch_id, False)
            self._tab_by_id.pop(tab.scratch_id, None)
            self._tabs.removeTab(0)
        self._add_tab()

    def _rename_tab(self, index: int):
        tab: _ScratchTab = self._tabs.widget(index)
        current = self._tabs.tabText(index)
        name, ok = QInputDialog.getText(
            self, "タブ名を変更", "新しい名前:", QLineEdit.EchoMode.Normal, current
        )
        if ok and name.strip():
            name = name.strip()
            self._tabs.setTabText(index, name)
            scratchpad_db.update_name(tab.scratch_id, name)

    # ------------------------------------------------------------------
    # スクラッチ一覧から呼ばれる操作
    # ------------------------------------------------------------------
    def _open_scratch_ids(self) -> set[int]:
        return set(self._tab_by_id.keys())

    def _activate_or_open(self, scratch_id: int) -> bool:
        """開いているタブならアクティブに、閉じているなら開く。True を返す。"""
        if scratch_id in self._tab_by_id:
            self._tabs.setCurrentWidget(self._tab_by_id[scratch_id])
        else:
            s = scratchpad_db.get_scratch(scratch_id)
            if s:
                self._open_tab(s["id"], s["name"], s["code"])
        return True

    def _delete_scratch(self, scratch_id: int):
        if scratch_id in self._tab_by_id:
            tab = self._tab_by_id[scratch_id]
            index = self._tabs.indexOf(tab)
            tab.flush_save()
            if tab.is_running:
                tab.stop()
            self._tab_by_id.pop(scratch_id, None)
            self._tabs.removeTab(index)
            if self._tabs.count() == 0:
                self._add_tab()
        scratchpad_db.delete_scratch(scratch_id)

    # ------------------------------------------------------------------
    # ダイアログ
    # ------------------------------------------------------------------
    def _save_as_py(self):
        tab = self._current_tab()
        if tab is None:
            return
        name = self._tabs.tabText(self._tabs.currentIndex())
        default = name.replace(" ", "_") + ".py"
        path, _ = QFileDialog.getSaveFileName(
            self, ".py ファイルに保存", default, "Python Files (*.py)"
        )
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(tab.editor.toPlainText())
            except OSError as e:
                QMessageBox.warning(self, "保存エラー", str(e))

    def _show_scratch_list(self):
        dlg = _ScratchListDialog(self, self)
        dlg.exec()

    # ------------------------------------------------------------------
    # 実行
    # ------------------------------------------------------------------
    def _current_tab(self) -> _ScratchTab | None:
        return self._tabs.currentWidget()

    def _run(self):
        if tab := self._current_tab():
            tab.run()

    def _stop(self):
        if tab := self._current_tab():
            tab.stop()

    def _refresh_buttons(self):
        tab = self._current_tab()
        running = tab.is_running if tab else False
        self._run_btn.setEnabled(not running)
        self._stop_btn.setEnabled(running)

    # ------------------------------------------------------------------
    def closeEvent(self, event):
        for i in range(self._tabs.count()):
            self._tabs.widget(i).flush_save()
        super().closeEvent(event)
