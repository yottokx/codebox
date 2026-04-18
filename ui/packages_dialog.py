"""
パッケージ管理ダイアログ:
  _resolve_python()  — アクティブ環境の python 実行パスを解決する
  PackagesDialog     — pip を使ったパッケージのインストール・アンインストール管理ウィジェット
"""
import sys
import base64
import re
import json
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QProcessEnvironment
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem,
    QPlainTextEdit,
    QGroupBox, QMessageBox, QInputDialog,
)
import db
import crypto
from cryptography.fernet import InvalidToken
from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE
import session


# -- DB キー定数 -------------------------------------------------------------
_K_MASTER_SALT    = "master_pw_kdf_salt"
_K_MASTER_VERIFY  = "master_pw_verify_enc"
_K_PROXY_ENABLED  = "proxy_enabled"
_K_PROXY_HOST     = "proxy_host"
_K_PROXY_PORT     = "proxy_port"
_K_PROXY_USER     = "proxy_user"
_K_PROXY_PW_ENC   = "proxy_password_enc"     # base64 Fernet token


def _load_master_key_material() -> tuple[bytes, bytes] | None:
    salt_b64   = db.get_setting(_K_MASTER_SALT)
    verify_b64 = db.get_setting(_K_MASTER_VERIFY)
    if not salt_b64 or not verify_b64:
        return None
    return base64.b64decode(salt_b64), base64.b64decode(verify_b64)


# ---------------------------------------------------------------------------
# Packages dialog
# ---------------------------------------------------------------------------
def _resolve_python(active_env: dict | None) -> tuple[str, str]:
    """(python_exe_path, env_label) を返す。"""
    if active_env:
        venv_path = Path(active_env["path"])
        for candidate in (
            venv_path / "Scripts" / "python.exe",
            venv_path / "bin" / "python",
        ):
            if candidate.exists():
                return str(candidate), active_env["name"]
    return sys.executable, f"(アクティブ環境なし — {Path(sys.executable).name})"


class PackagesDialog(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self._process: QProcess | None = None
        self._list_buf   = ""          # pip list の標準出力バッファ
        self._pkg_data:  list[dict] = []  # キャッシュ済みパッケージ一覧
        self._master_pw: str | None = session.get_session_master_pw()  # 起動時キャッシュを引き継ぐ

        self._python, self._env_label = _resolve_python(db.get_active_env())

        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        # --- 対象環境 ---
        env_lbl = QLabel(f"対象環境: {self._env_label}")
        env_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        layout.addWidget(env_lbl)

        py_lbl = QLabel(self._python)
        py_lbl.setStyleSheet(
            f"color:{FG2}; font-size:8pt; font-family:'Consolas','Courier New';"
        )
        layout.addWidget(py_lbl)

        # --- インストール ---
        g_inst = QGroupBox("インストール")
        g_inst.setStyleSheet(
            f"QGroupBox {{ border:1px solid {SEL}; border-radius:4px; padding-top:12px; }}"
            f"QGroupBox::title {{ color:{FG2}; padding:0 4px; }}"
        )
        inst_row = QHBoxLayout(g_inst)
        self._install_input = QLineEdit()
        self._install_input.setPlaceholderText(
            "パッケージ名 (例: requests  numpy==1.26  スペース区切りで複数可)"
        )
        self._install_input.returnPressed.connect(self._on_install)
        self._install_btn = QPushButton("pip install")
        self._install_btn.setObjectName("run_btn")
        self._install_btn.setFixedWidth(100)
        self._install_btn.clicked.connect(self._on_install)
        inst_row.addWidget(self._install_input)
        inst_row.addWidget(self._install_btn)
        layout.addWidget(g_inst)

        # --- インストール済みヘッダ ---
        list_header = QHBoxLayout()
        list_header.addWidget(QLabel("インストール済み"))
        self._filter_input = QLineEdit()
        self._filter_input.setPlaceholderText("🔍 フィルタ…")
        self._filter_input.setClearButtonEnabled(True)
        self._filter_input.setMaximumWidth(200)
        self._filter_input.textChanged.connect(self._on_filter)
        self._refresh_btn = QPushButton("🔄")
        self._refresh_btn.setFixedWidth(32)
        self._refresh_btn.setToolTip("一覧を更新")
        self._refresh_btn.clicked.connect(self._load_packages)
        list_header.addStretch()
        list_header.addWidget(self._filter_input)
        list_header.addWidget(self._refresh_btn)
        layout.addLayout(list_header)

        # --- パッケージ一覧 ---
        self._pkg_list = QListWidget()
        self._pkg_list.setStyleSheet(f"""
            QListWidget {{ background:{BG}; border:1px solid {SEL}; border-radius:4px; }}
            QListWidget::item {{ padding:0px; border-bottom:1px solid {BG2}; }}
        """)
        layout.addWidget(self._pkg_list, stretch=1)

        self._loading_lbl = QLabel("読込中…")
        self._loading_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._loading_lbl.setStyleSheet(f"color:{FG2};")
        layout.addWidget(self._loading_lbl)

        # --- 出力エリア ---
        self._output = QPlainTextEdit()
        self._output.setReadOnly(True)
        self._output.setPlaceholderText("pip の出力がここに表示されます")
        self._output.setStyleSheet(
            f"background:{BG2}; font-family:'Consolas','Courier New';"
        )
        self._output.setMinimumHeight(90)
        self._output.setMaximumHeight(150)
        layout.addWidget(self._output)

        # --- プロキシ情報 ---
        proxy_on  = db.get_setting(_K_PROXY_ENABLED) == "1"
        proxy_host = db.get_setting(_K_PROXY_HOST) or ""
        if proxy_on and proxy_host:
            proxy_port = db.get_setting(_K_PROXY_PORT) or "8080"
            proxy_info = QLabel(f"🔒 プロキシ: {proxy_host}:{proxy_port}")
            proxy_info.setStyleSheet(f"color:{ACCENT}; font-size:9pt;")
        else:
            proxy_info = QLabel("プロキシ: 未使用")
            proxy_info.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        layout.addWidget(proxy_info)

        self._load_packages()

    # ------------------------------------------------------------------
    # Proxy helpers
    # ------------------------------------------------------------------
    def _get_proxy_args(self) -> list[str] | None:
        """pip に渡す --proxy 引数リストを返す。
        キャンセルされた場合は None（呼び出し元は処理を中止すること）。
        """
        if db.get_setting(_K_PROXY_ENABLED) != "1":
            return []
        host = db.get_setting(_K_PROXY_HOST) or ""
        if not host:
            return []

        port     = db.get_setting(_K_PROXY_PORT) or "8080"
        user     = db.get_setting(_K_PROXY_USER) or ""
        enc_b64  = db.get_setting(_K_PROXY_PW_ENC)

        password = ""
        if enc_b64:
            if self._master_pw is None:
                pw, ok = QInputDialog.getText(
                    self,
                    "マスターパスワード",
                    "プロキシパスワードの復号にマスターパスワードが必要です:",
                    QLineEdit.EchoMode.Password,
                )
                if not ok:
                    return None   # ユーザーがキャンセル
                self._master_pw = pw

            mat = _load_master_key_material()
            if mat:
                salt, verify_token = mat
                if not crypto.verify_master_password(self._master_pw, verify_token, salt):
                    self._append_output(
                        "⚠ マスターパスワードが正しくありません。プロキシなしで実行します。"
                    )
                    self._master_pw = None
                    return []
                try:
                    password = crypto.decrypt(
                        base64.b64decode(enc_b64), self._master_pw, salt
                    )
                except Exception:
                    self._append_output("⚠ パスワード復号に失敗しました。プロキシなしで実行します。")
                    return []

        if user and password:
            url = f"http://{user}:{password}@{host}:{port}"
        elif user:
            url = f"http://{user}@{host}:{port}"
        else:
            url = f"http://{host}:{port}"

        return ["--proxy", url]

    # ------------------------------------------------------------------
    # pip execution
    # ------------------------------------------------------------------
    def _run_pip(self, args: list[str], *, mode: str) -> None:
        """QProcess で pip コマンドを実行する。mode: "list" | "install" | "uninstall"."""
        if self._process is not None:
            return

        if mode == "list":
            self._list_buf = ""
            self._pkg_list.setVisible(False)
            self._loading_lbl.setVisible(True)
        else:
            # コマンドログ表示（パスワードは伏せる）
            safe_args = [
                "***" if (i > 0 and args[i - 1] == "--proxy") else a
                for i, a in enumerate(args)
            ]
            self._append_output(f"$ pip {' '.join(safe_args[2:])}")

        self._set_busy(True)

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")

        self._process = QProcess(self)
        self._process.setProcessEnvironment(env)
        self._process.setProgram(self._python)
        self._process.setArguments(args)

        capture = mode == "list"
        self._process.readyReadStandardOutput.connect(
            lambda: self._on_stdout(capture=capture)
        )
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(
            lambda code, _status: self._on_finished(code, mode)
        )
        self._process.start()

    def _on_stdout(self, *, capture: bool) -> None:
        if not self._process:
            return
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if capture:
            self._list_buf += data
        else:
            self._append_output(data.rstrip())

    def _on_stderr(self) -> None:
        if not self._process:
            return
        data = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
        text = data.strip()
        if text:
            self._append_output(text)

    def _on_finished(self, exit_code: int, mode: str) -> None:
        self._process = None
        self._set_busy(False)

        if mode == "list":
            self._loading_lbl.setVisible(False)
            self._pkg_list.setVisible(True)
            self._populate_list(self._list_buf)
        else:
            if exit_code == 0:
                self._append_output("✓ 完了\n")
            else:
                self._append_output(f"✗ 終了コード: {exit_code}\n")
            self._load_packages()   # 完了後に一覧を更新

    # ------------------------------------------------------------------
    # Package list
    # ------------------------------------------------------------------
    def _load_packages(self) -> None:
        self._run_pip(["-m", "pip", "list", "--format=json"], mode="list")

    def _populate_list(self, json_text: str) -> None:
        try:
            pkgs = json.loads(json_text.strip())
        except (json.JSONDecodeError, ValueError):
            self._append_output("⚠ パッケージ一覧の解析に失敗しました")
            return
        self._pkg_data = sorted(pkgs, key=lambda p: p["name"].lower())
        self._filter_input.clear()
        self._render_list(self._pkg_data)

    def _render_list(self, packages: list[dict]) -> None:
        self._pkg_list.clear()
        for pkg in packages:
            name = pkg["name"]
            ver  = pkg["version"]
            item = QListWidgetItem(self._pkg_list)
            w = QWidget()
            w.setStyleSheet("background:transparent;")
            r = QHBoxLayout(w)
            r.setContentsMargins(8, 3, 8, 3)
            name_lbl = QLabel(name)
            ver_lbl  = QLabel(ver)
            ver_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
            del_btn = QPushButton("削除")
            del_btn.setObjectName("del_btn")
            del_btn.setFixedWidth(50)
            del_btn.clicked.connect(lambda _, n=name: self._on_uninstall(n))
            r.addWidget(name_lbl)
            r.addStretch()
            r.addWidget(ver_lbl)
            r.addWidget(del_btn)
            item.setSizeHint(w.sizeHint())
            self._pkg_list.addItem(item)
            self._pkg_list.setItemWidget(item, w)

    def _on_filter(self, text: str) -> None:
        if not text:
            self._render_list(self._pkg_data)
        else:
            tl = text.lower()
            self._render_list([p for p in self._pkg_data if tl in p["name"].lower()])

    # ------------------------------------------------------------------
    # Install / Uninstall
    # ------------------------------------------------------------------
    def _on_install(self) -> None:
        text = self._install_input.text().strip()
        if not text:
            return
        packages = [p for p in re.split(r"[\s,]+", text) if p]

        proxy_args = self._get_proxy_args()
        if proxy_args is None:
            return  # キャンセル

        self._run_pip(
            ["-m", "pip", "install"] + packages + proxy_args,
            mode="install",
        )
        self._install_input.clear()

    def _on_uninstall(self, pkg_name: str) -> None:
        reply = QMessageBox.question(
            self,
            "アンインストール確認",
            f"「{pkg_name}」をアンインストールしますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        proxy_args = self._get_proxy_args()
        if proxy_args is None:
            return  # キャンセル

        self._run_pip(
            ["-m", "pip", "uninstall", "-y", pkg_name] + proxy_args,
            mode="uninstall",
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _append_output(self, text: str) -> None:
        self._output.appendPlainText(text)
        self._output.verticalScrollBar().setValue(
            self._output.verticalScrollBar().maximum()
        )

    def _set_busy(self, busy: bool) -> None:
        self._install_btn.setEnabled(not busy)
        self._refresh_btn.setEnabled(not busy)
        # 削除ボタンも無効化
        for i in range(self._pkg_list.count()):
            item = self._pkg_list.item(i)
            w = self._pkg_list.itemWidget(item)
            if w:
                for child in w.findChildren(QPushButton):
                    child.setEnabled(not busy)
