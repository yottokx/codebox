"""
MainWindow — アプリケーションのメインウィンドウ。
"""
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QLabel, QPushButton,
    QHBoxLayout, QToolBar, QStatusBar, QSizePolicy,
)
from .theme import ACCENT, FG, FG2, BASE_STYLE
from .widgets import PanelToggleStrip
from .panels import SnippetListPanel, EditorPanel, LLMPanel
from .dialogs import ArgDialog, ExecEnvDialog, SettingsDialog, ConstantsDialog, ScratchpadWindow
from .settings_dialog import prompt_master_password_at_startup
import constants_db
from .result_dialog import ResultDialog
import db
import executor
from data import SAMPLE_SNIPPETS
from history import HistoryManager


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Codebox")
        self.resize(1280, 800)
        self.setStyleSheet(BASE_STYLE)
        self._right_expanded = True
        self._scratchpad: ScratchpadWindow | None = None

        # DB 初期化 & シード
        db.init_db()
        db.seed_if_empty(SAMPLE_SNIPPETS)
        constants_db.init_db()

        prompt_master_password_at_startup(self)

        # 履歴マネージャー初期化 & 期限切れ履歴を削除
        self._history_manager = HistoryManager()
        raw_days = db.get_setting("history_retention_days")
        days = int(raw_days) if raw_days else 14
        db.purge_old_history(days)

        self._build_toolbar()
        self._build_central()
        self._build_statusbar()

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------
    def _build_toolbar(self):
        tb = QToolBar("メイン")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))

        app_label = QLabel("  🧰 Codebox  ")
        app_label.setStyleSheet(f"font-weight:bold; font-size:12pt; color:{ACCENT};")
        tb.addWidget(app_label)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        scratch_btn = QPushButton("📝 スクラッチパッド")
        scratch_btn.setStyleSheet("padding:4px 10px;")
        scratch_btn.clicked.connect(self._open_scratchpad)
        scratch_act = tb.addWidget(scratch_btn)

        self.llm_btn = QPushButton("🤖 LLM")
        self.llm_btn.setCheckable(True)
        self.llm_btn.setStyleSheet("padding:4px 10px;")
        self.llm_btn.clicked.connect(self._toggle_llm)
        llm_act   = tb.addWidget(self.llm_btn)
        sep_act   = tb.addSeparator()
        const_btn = QPushButton("📌 定数")
        const_btn.setStyleSheet("padding:4px 10px;")
        const_btn.clicked.connect(self._open_constants)
        const_act = tb.addWidget(const_btn)

        settings_btn = QPushButton("⚙ 設定")
        settings_btn.setStyleSheet("padding:4px 10px;")
        settings_btn.clicked.connect(self._open_settings)
        settings_act = tb.addWidget(settings_btn)

        self._toolbar_extras: list = [scratch_act, llm_act, sep_act, const_act, settings_act]

        self.addToolBar(tb)

    def _build_central(self):
        root = QWidget()
        self._root_layout = QHBoxLayout(root)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(0)

        self._left = SnippetListPanel()
        self._left.setMinimumWidth(260)

        self._strip = PanelToggleStrip()
        self._strip.clicked.connect(self._toggle_right)
        self._strip.drag_started.connect(self._on_drag_started)
        self._strip.drag_moved.connect(self._on_drag_moved)
        self._strip.drag_done.connect(self._on_drag_done)

        # 最初に表示するスニペット (リストの先頭)
        first_snippets = db.get_all_snippets(sort="title")
        first_data = first_snippets[0] if first_snippets else {
            "id": None, "title": "", "desc": "", "code": "", "tags": [], "runs": 0
        }
        self._right = EditorPanel(first_data, history_manager=self._history_manager)

        # シグナル接続
        self._left.snippet_selected.connect(self._right.load)
        self._left.snippet_run_requested.connect(self._on_run_from_list)
        self._left.stop_requested.connect(lambda _: self._right.stop_run())
        self._right.saved.connect(self._on_snippet_saved)
        self._right.deleted.connect(self._on_snippet_deleted)
        self._right.run_state_changed.connect(self._left.set_execution_state)
        self._right.run_state_changed.connect(self._on_run_state_changed)
        self._right.run_result_ready.connect(self._on_run_result_ready)
        self._right.send_requested.connect(self._on_send_requested)

        self._root_layout.addWidget(self._left,  stretch=1)
        self._root_layout.addWidget(self._strip)
        self._root_layout.addWidget(self._right, stretch=3)

        self._llm_panel = LLMPanel()
        self._llm_panel.setVisible(False)
        self._root_layout.addWidget(self._llm_panel)

        self.setCentralWidget(root)

    def _build_statusbar(self):
        sb = QStatusBar()
        self._status_bar = sb
        self._last_result: dict | None = None
        self._last_snippet_title: str  = ""

        # クリッカブルなステータスラベル
        self._status_label = QPushButton("")
        self._status_label.setFlat(True)
        self._status_label.setStyleSheet(
            f"QPushButton {{ background:transparent; border:none; color:{FG2};"
            f" font-size:9pt; padding:2px 6px; text-align:left; }}"
            f"QPushButton:enabled:hover {{ color:{FG}; text-decoration:underline; }}"
        )
        self._status_label.setEnabled(False)
        self._status_label.clicked.connect(self._open_result_dialog)
        sb.addWidget(self._status_label)

        self._env_btn = QPushButton()
        self._env_btn.setStyleSheet(
            f"QPushButton {{ background:transparent; border:none; color:{FG2};"
            f" font-size:9pt; padding:2px 6px; }}"
            f"QPushButton:hover {{ color:#cdd6f4; text-decoration:underline; }}"
        )
        self._env_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._env_btn.setToolTip("クリックして実行環境を変更")
        self._env_btn.clicked.connect(self._open_exec_env)
        sb.addPermanentWidget(self._env_btn)
        self._refresh_env_btn()

        self.setStatusBar(sb)

    # ------------------------------------------------------------------
    # Drag resize
    # ------------------------------------------------------------------
    def _on_drag_started(self):
        self._drag_left_w  = self._left.width()
        self._drag_total_w = self._left.width() + self._right.width()

    def _on_drag_moved(self, delta_x: int):
        new_w = max(260, min(self._drag_left_w + delta_x, self._drag_total_w - 200))
        self._left.setFixedWidth(new_w)

    def _on_drag_done(self):
        left_w  = self._left.width()
        right_w = self._right.width()
        self._left.setMinimumWidth(260)
        self._left.setMaximumWidth(16777215)
        self._root_layout.setStretch(0, left_w)
        self._root_layout.setStretch(2, right_w)

    def _release_left_fixed(self):
        if not self._right_expanded:
            self._left.setMinimumWidth(0)
            self._left.setMaximumWidth(16777215)

    # ------------------------------------------------------------------
    # Panel toggle
    # ------------------------------------------------------------------
    def _toggle_right(self):
        self._right_expanded = not self._right_expanded
        if not self._right_expanded:
            self._saved_right_w = self._right.width()
            left_w  = self._left.width()
            strip_w = self._strip.width()
            self._right.setVisible(False)
            self._llm_panel.setVisible(False)
            self._strip.set_expanded(False)
            for act in self._toolbar_extras:
                act.setVisible(False)
            self._env_btn.setVisible(False)
            self.setMinimumWidth(0)
            self._left.setMinimumSize(0, 0)
            self._left.setFixedWidth(left_w)
            self.resize(left_w + strip_w, self.height())
            QTimer.singleShot(0, self._release_left_fixed)
        else:
            right_w  = getattr(self, "_saved_right_w", 944)
            left_w   = self._left.width()
            llm_w    = 320 if self.llm_btn.isChecked() else 0
            total_w  = left_w + self._strip.width() + right_w + llm_w
            self._left.setFixedWidth(left_w)
            self.resize(total_w, self.height())
            self._right.setVisible(True)
            self._llm_panel.setVisible(self.llm_btn.isChecked())
            self._strip.set_expanded(True)
            for act in self._toolbar_extras:
                act.setVisible(True)
            self._env_btn.setVisible(True)
            self._left.setMinimumWidth(260)
            self._left.setMaximumWidth(16777215)
            self._root_layout.setStretch(0, left_w)
            self._root_layout.setStretch(2, right_w)

    def _toggle_llm(self, checked: bool):
        left_w = self._left.width()
        self._left.setFixedWidth(left_w)
        if checked:
            self.resize(self.width() + 320, self.height())
            self._llm_panel.setVisible(True)
        else:
            self._llm_panel.setVisible(False)
            self.resize(self.width() - 320, self.height())
        self._left.setMinimumWidth(260)
        self._left.setMaximumWidth(16777215)

    # ------------------------------------------------------------------
    # Snippet signal handlers
    # ------------------------------------------------------------------
    def _on_run_from_list(self, data: dict) -> None:
        """リストの ▶ ボタン → スニペットをエディタに読み込んで即実行。"""
        self._right.load(data)
        self._right.trigger_run()

    def _on_snippet_saved(self, data: dict) -> None:
        """自動保存完了 → リストを再描画して選択を維持する。"""
        self._left.refresh(select_id=data["id"])

    def _on_snippet_deleted(self, snippet_id: int) -> None:
        """削除完了 → リストを再描画して先頭を選択する。"""
        snippets = db.get_all_snippets(sort="title")
        self._left.refresh()
        if snippets:
            self._right.load(snippets[0])
        else:
            self._right.load(
                {"id": None, "title": "", "desc": "", "code": "", "tags": [], "runs": 0}
            )

    def _on_run_state_changed(self, state: str, snippet_id: int) -> None:
        snippet = db.get_snippet(snippet_id)
        title = snippet["title"] if snippet else ""
        if state == "running":
            self._status_label.setText(f"実行中:{title}")
            self._status_label.setEnabled(False)
            self._status_label.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        elif state == "error":
            self._status_label.setText(f"エラー:{title}")
            self._status_label.setEnabled(True)
            self._status_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        else:
            self._status_label.setText(f"実行完了:{title}")
            self._status_label.setEnabled(True)
            self._status_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def _on_run_result_ready(self, result: dict, snippet_id: int) -> None:
        snippet = db.get_snippet(snippet_id)
        self._last_result = result
        self._last_snippet_title = snippet["title"] if snippet else ""

    def _open_result_dialog(self) -> None:
        if self._last_result is None:
            return
        dlg = ResultDialog(self._last_result, self._last_snippet_title, self)
        dlg.send_requested.connect(self._on_send_requested)
        dlg.exec()

    def _on_send_requested(self, snippet_id: int, arg_idx: int, rv_data: dict) -> None:
        """送る: 対象スニペットをエディタに読み込み、引数ダイアログを事前設定して開く。"""
        snippet = db.get_snippet(snippet_id)
        if snippet is None:
            return
        self._left.refresh(select_id=snippet_id)
        self._right.load(snippet)
        self._right.run_with_prefill(arg_idx, rv_data)

    # ------------------------------------------------------------------
    # Dialog launchers
    # ------------------------------------------------------------------
    def _open_scratchpad(self):
        if self._scratchpad is None:
            self._scratchpad = ScratchpadWindow()
        self._scratchpad.show()
        self._scratchpad.raise_()
        self._scratchpad.activateWindow()

    def closeEvent(self, event):
        if self._scratchpad is not None:
            self._scratchpad.close()
        super().closeEvent(event)

    def _open_exec_env(self):
        ExecEnvDialog(self).exec()
        self._refresh_env_btn()

    def _refresh_env_btn(self):
        import platform
        active = db.get_active_env()
        if active:
            ver, _ = db.get_venv_info(active["path"])
            self._env_btn.setText(f"🐍 Python {ver}  |  {active['name']}")
        else:
            self._env_btn.setText(f"🐍 Python {platform.python_version()}  |  (未設定)")

    def _open_constants(self):
        python_exe, _ = executor.resolve_python(db.get_active_env())
        ConstantsDialog(self._history_manager, python_exe, self).exec()

    def _open_settings(self):
        SettingsDialog(self).exec()
