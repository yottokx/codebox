"""
実行環境管理ダイアログ群:
  MyModulesDialog   — sys.path に追加するマイモジュールディレクトリの管理ウィジェット
  CreateVenvDialog  — 新規 venv 作成ダイアログ
  ExecEnvDialog     — 実行環境（venv）の管理ダイアログ
"""
import re
import sys
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QProcess
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem,
    QPlainTextEdit,
    QDialog, QFileDialog, QMessageBox,
)
import db
from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE


# ---------------------------------------------------------------------------
# My modules dialog
# ---------------------------------------------------------------------------
class MyModulesDialog(QWidget):
    """スニペット実行時に sys.path に追加するディレクトリを管理するウィジェット。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        note = QLabel(
            "ここに登録したディレクトリは、スニペット実行時に "
            "<code>sys.path</code> の先頭に追加されます。"
        )
        note.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        note.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(note)

        # --- ディレクトリ追加行 ---
        add_row = QHBoxLayout()
        self._path_input = QLineEdit()
        self._path_input.setPlaceholderText("追加するディレクトリのパスを入力、または参照…")
        self._path_input.returnPressed.connect(self._on_add)
        browse_btn = QPushButton("参照…")
        browse_btn.setFixedWidth(64)
        browse_btn.clicked.connect(self._on_browse)
        add_btn = QPushButton("追加")
        add_btn.setObjectName("run_btn")
        add_btn.setFixedWidth(56)
        add_btn.clicked.connect(self._on_add)
        add_row.addWidget(self._path_input, stretch=1)
        add_row.addWidget(browse_btn)
        add_row.addWidget(add_btn)
        layout.addLayout(add_row)

        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        layout.addWidget(self._err_lbl)

        # --- 一覧 ---
        self._list = QListWidget()
        self._list.setStyleSheet(f"""
            QListWidget {{ background:{BG}; border:1px solid {SEL}; border-radius:4px; }}
            QListWidget::item {{ padding:0px; border-bottom:1px solid {BG2}; }}
        """)
        layout.addWidget(self._list, stretch=1)

        self._empty_lbl = QLabel("登録されているディレクトリがありません。")
        self._empty_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty_lbl)

        self._refresh()

    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        self._list.clear()
        dirs = db.get_module_dirs()
        self._empty_lbl.setVisible(len(dirs) == 0)
        self._list.setVisible(len(dirs) > 0)
        for d in dirs:
            item = QListWidgetItem(self._list)
            w = self._make_row(d)
            item.setSizeHint(w.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, w)

    def _make_row(self, path: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        row = QHBoxLayout(w)
        row.setContentsMargins(8, 5, 8, 5)
        lbl = QLabel(path)
        lbl.setStyleSheet(
            f"font-family:'Consolas','Courier New'; font-size:9pt; color:{FG};"
        )
        exists = Path(path).is_dir()
        st = QLabel("✓ 存在" if exists else "✗ 未存在")
        st.setStyleSheet(
            f"color:{SUCCESS}; font-size:9pt;" if exists
            else f"color:{DANGER}; font-size:9pt;"
        )
        st.setFixedWidth(62)
        rm_btn = QPushButton("削除")
        rm_btn.setObjectName("del_btn")
        rm_btn.setFixedWidth(50)
        rm_btn.clicked.connect(lambda _=False, p=path: self._on_remove(p))
        row.addWidget(lbl, stretch=1)
        row.addWidget(st)
        row.addWidget(rm_btn)
        return w

    def _on_browse(self) -> None:
        current = self._path_input.text().strip() or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "ディレクトリを選択", current)
        if d:
            self._path_input.setText(d)
            self._err_lbl.setText("")

    def _on_add(self) -> None:
        path = self._path_input.text().strip()
        if not path:
            return
        self._err_lbl.setText("")
        dirs = db.get_module_dirs()
        if path in dirs:
            self._err_lbl.setText("すでに登録されています。")
            return
        dirs.append(path)
        db.set_module_dirs(dirs)
        self._path_input.clear()
        self._refresh()

    def _on_remove(self, path: str) -> None:
        dirs = db.get_module_dirs()
        if path in dirs:
            dirs.remove(path)
            db.set_module_dirs(dirs)
        self._refresh()


# ---------------------------------------------------------------------------
# Create venv dialog
# ---------------------------------------------------------------------------
_NAME_RE = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_\-]*$')


class CreateVenvDialog(QDialog):
    """新規 venv を作成するダイアログ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新規 venv 作成")
        self.setMinimumSize(540, 360)
        self.setStyleSheet(BASE_STYLE)
        self._process: QProcess | None = None
        self._created_env: dict | None = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- 環境名 ---
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("環境名:"))
        self._name_input = QLineEdit()
        self._name_input.setPlaceholderText("例: my_project  (英数字・ハイフン・アンダースコア)")
        self._name_input.textChanged.connect(self._on_name_changed)
        name_row.addWidget(self._name_input)
        root.addLayout(name_row)

        # --- 作成先パス (自動表示) ---
        self._path_lbl = QLabel(f"作成先:  {db.get_venvs_dir() / '(名前を入力してください)'}")
        self._path_lbl.setStyleSheet(
            f"color:{FG2}; font-size:9pt; font-family:'Consolas','Courier New';"
        )
        root.addWidget(self._path_lbl)

        # --- ベース Python ---
        import platform
        py_ver = platform.python_version()
        base_py_lbl = QLabel(f"ベース Python:  {py_ver}  ({sys.executable})")
        base_py_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        base_py_lbl.setWordWrap(True)
        root.addWidget(base_py_lbl)

        # --- エラーラベル ---
        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        root.addWidget(self._err_lbl)

        # --- 出力エリア ---
        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        self._output.setPlaceholderText("作成ログがここに表示されます")
        self._output.setStyleSheet(
            f"background:{BG2}; color:{SUCCESS}; font-family:'Consolas','Courier New';"
        )
        root.addWidget(self._output, stretch=1)

        # --- ボタン ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._create_btn = QPushButton("作成する")
        self._create_btn.setObjectName("run_btn")
        self._create_btn.setFixedWidth(100)
        self._create_btn.setEnabled(False)
        self._create_btn.clicked.connect(self._on_create)
        self._close_btn = QPushButton("閉じる")
        self._close_btn.setFixedWidth(80)
        self._close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self._create_btn)
        btn_row.addWidget(self._close_btn)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    def created_env(self) -> dict | None:
        """作成が完了した環境の dict を返す（未完了なら None）。"""
        return self._created_env

    # ------------------------------------------------------------------
    def _on_name_changed(self, text: str) -> None:
        venv_path = db.get_venvs_dir() / text if text else db.get_venvs_dir() / "(名前を入力してください)"
        self._path_lbl.setText(f"作成先:  {venv_path}")
        self._err_lbl.setText("")

        ok = bool(text) and bool(_NAME_RE.match(text))
        self._create_btn.setEnabled(ok)

    def _on_create(self) -> None:
        name = self._name_input.text().strip()
        if not _NAME_RE.match(name):
            self._err_lbl.setText("名前に使えるのは英数字・ハイフン・アンダースコアのみです")
            return

        venv_path = db.get_venvs_dir() / name
        if venv_path.exists():
            self._err_lbl.setText(f"既に存在します: {venv_path}")
            return

        # すでに同名がDBにある場合
        existing = [e for e in db.get_exec_envs() if e["name"] == name]
        if existing:
            self._err_lbl.setText(f"名前 '{name}' は既に登録されています")
            return

        # ディレクトリ作成
        try:
            db.get_venvs_dir().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._err_lbl.setText(f"ディレクトリ作成失敗: {exc}")
            return

        # UI を作成中モードに
        self._create_btn.setEnabled(False)
        self._name_input.setEnabled(False)
        self._close_btn.setEnabled(False)
        self._output.setPlainText(f"python -m venv {venv_path}\n\n")

        self._process = QProcess(self)
        self._process.setProgram(sys.executable)
        self._process.setArguments(["-m", "venv", str(venv_path)])
        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.start()

    def _on_stdout(self) -> None:
        if self._process:
            text = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
            self._output.appendPlainText(text)

    def _on_stderr(self) -> None:
        if self._process:
            text = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
            self._output.appendPlainText(text)

    def _on_finished(self, exit_code: int, _) -> None:
        self._close_btn.setEnabled(True)
        name = self._name_input.text().strip()
        venv_path = db.get_venvs_dir() / name

        if exit_code == 0:
            self._output.appendPlainText("\n✓ venv の作成が完了しました。")
            self._created_env = db.register_exec_env(name, str(venv_path))
        else:
            self._output.appendPlainText(f"\n✗ 作成失敗 (終了コード: {exit_code})")
            self._name_input.setEnabled(True)
            self._create_btn.setEnabled(True)


# ---------------------------------------------------------------------------
# Execution environment dialog
# ---------------------------------------------------------------------------
class ExecEnvDialog(QDialog):
    """実行環境（venv）の管理ダイアログ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("実行環境の設定")
        self.setMinimumSize(600, 380)
        self.setStyleSheet(BASE_STYLE)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        note = QLabel("スニペット実行用の venv を管理します。")
        note.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        root.addWidget(note)

        dir_row = QHBoxLayout()
        dir_row.addWidget(QLabel("保存先:"))
        self._venvs_dir_lbl = QLabel(str(db.get_venvs_dir()))
        self._venvs_dir_lbl.setStyleSheet(
            f"color:{FG2}; font-size:9pt; font-family:'Consolas','Courier New';"
        )
        dir_row.addWidget(self._venvs_dir_lbl, stretch=1)
        change_dir_btn = QPushButton("変更")
        change_dir_btn.setFixedWidth(60)
        change_dir_btn.clicked.connect(self._on_change_venvs_dir)
        dir_row.addWidget(change_dir_btn)
        root.addLayout(dir_row)

        self._list = QListWidget()
        self._list.setStyleSheet(f"""
            QListWidget {{ background:{BG}; border:1px solid {SEL}; border-radius:4px; }}
            QListWidget::item {{ padding:0px; border-bottom:1px solid {BG2}; }}
            QListWidget::item:selected {{ background:{SEL}; }}
        """)
        root.addWidget(self._list, stretch=1)

        self._empty_lbl = QLabel("登録済みの venv がありません。「＋ 新規 venv 作成」から追加してください。")
        self._empty_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._empty_lbl)

        btn_row = QHBoxLayout()
        create_btn = QPushButton("＋ 新規 venv 作成")
        create_btn.setObjectName("run_btn")
        create_btn.clicked.connect(self._on_create)

        self._del_btn = QPushButton("リストから削除")
        self._del_btn.setObjectName("del_btn")
        self._del_btn.setFixedWidth(110)
        self._del_btn.clicked.connect(self._on_delete)

        btn_row.addWidget(create_btn)
        btn_row.addWidget(self._del_btn)
        btn_row.addStretch()

        self._apply_btn = QPushButton("適用して閉じる")
        self._apply_btn.setObjectName("run_btn")
        self._apply_btn.setFixedWidth(120)
        self._apply_btn.clicked.connect(self._on_apply)
        cancel_btn = QPushButton("キャンセル")
        cancel_btn.setFixedWidth(80)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self._apply_btn)
        btn_row.addWidget(cancel_btn)
        root.addLayout(btn_row)

        self._refresh_list()

    # ------------------------------------------------------------------
    def _refresh_list(self) -> None:
        self._list.clear()
        envs = db.get_exec_envs()
        self._empty_lbl.setVisible(len(envs) == 0)
        self._list.setVisible(len(envs) > 0)
        self._del_btn.setEnabled(len(envs) > 0)
        self._apply_btn.setEnabled(len(envs) > 0)

        for env in envs:
            ver, status = db.get_venv_info(env["path"])
            item = QListWidgetItem(self._list)
            w = self._make_env_row(env, ver, status)
            item.setData(Qt.ItemDataRole.UserRole, env["id"])
            item.setSizeHint(w.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, w)

            if env["is_active"]:
                self._list.setCurrentItem(item)

    def _make_env_row(self, env: dict, ver: str, status: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        row = QHBoxLayout(w)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(10)

        dot = QLabel("●" if env["is_active"] else "○")
        dot.setFixedWidth(14)
        dot.setStyleSheet(
            f"color:{ACCENT}; font-size:10pt;" if env["is_active"]
            else f"color:{FG2}; font-size:10pt;"
        )

        name_lbl = QLabel(env["name"])
        name_lbl.setStyleSheet(
            f"font-weight:bold; color:{FG};"
            + (" " if env["is_active"] else "")
        )
        name_lbl.setFixedWidth(140)

        path_lbl = QLabel(env["path"])
        path_lbl.setStyleSheet(
            f"color:{FG2}; font-size:9pt; font-family:'Consolas','Courier New';"
        )

        ver_lbl = QLabel(ver)
        ver_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        ver_lbl.setFixedWidth(56)

        if status == "ok":
            st_lbl = QLabel("✓ 正常")
            st_lbl.setStyleSheet(f"color:{SUCCESS}; font-size:9pt;")
        else:
            st_lbl = QLabel("✗ 破損")
            st_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        st_lbl.setFixedWidth(56)

        row.addWidget(dot)
        row.addWidget(name_lbl)
        row.addWidget(path_lbl, stretch=1)
        row.addWidget(ver_lbl)
        row.addWidget(st_lbl)
        return w

    def _on_create(self) -> None:
        dlg = CreateVenvDialog(self)
        dlg.exec()
        if dlg.created_env() is not None:
            self._refresh_list()

    def _on_delete(self) -> None:
        item = self._list.currentItem()
        if not item:
            return
        env_id = item.data(Qt.ItemDataRole.UserRole)
        envs = db.get_exec_envs()
        env = next((e for e in envs if e["id"] == env_id), None)
        if not env:
            return

        msg = QMessageBox(self)
        msg.setWindowTitle("削除の確認")
        msg.setText(f"「{env['name']}」を削除しますか？")
        msg.setInformativeText(
            f"パス: {env['path']}\n\n"
            "⚠ このvenvを他のプログラムが使用中の可能性があります。\n"
            "実ファイルを削除すると元に戻せません。"
        )
        list_only_btn  = msg.addButton("リストから削除のみ",       QMessageBox.ButtonRole.AcceptRole)
        delete_all_btn = msg.addButton("リストと実ファイルを削除", QMessageBox.ButtonRole.DestructiveRole)
        msg.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == list_only_btn:
            db.delete_exec_env(env_id)
            self._refresh_list()
        elif clicked == delete_all_btn:
            db.delete_exec_env(env_id)
            venv_path = Path(env["path"])
            if venv_path.exists():
                try:
                    shutil.rmtree(str(venv_path))
                except OSError as exc:
                    QMessageBox.warning(self, "削除エラー", f"ディレクトリの削除に失敗しました:\n{exc}")
            self._refresh_list()

    def _on_change_venvs_dir(self) -> None:
        new_dir = QFileDialog.getExistingDirectory(
            self, "venv 保存先ディレクトリを選択", str(db.get_venvs_dir())
        )
        if new_dir:
            db.set_venvs_dir(Path(new_dir))
            self._venvs_dir_lbl.setText(new_dir)

    def _on_apply(self) -> None:
        item = self._list.currentItem()
        if item:
            env_id = item.data(Qt.ItemDataRole.UserRole)
            db.set_active_env(env_id)
        self.accept()
