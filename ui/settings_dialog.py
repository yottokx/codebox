"""
設定ダイアログ群:
  _field()               — スタイル統一済み QLineEdit 生成ヘルパー
  _info()                — 情報ラベル生成ヘルパー
  _err()                 — エラーラベル生成ヘルパー
  _ok_lbl()              — 成功ラベル生成ヘルパー
  _is_master_set()       — マスターパスワード設定済みか確認
  _load_master_key_material() — マスターパスワード素材を DB から読み込む
  _GeneralTab            — 一般設定タブ（ホームディレクトリ等）
  _ProxyTab              — プロキシ設定タブ
  _MasterPasswordTab     — マスターパスワード設定タブ
  _HistorySettingsTab    — 実行履歴設定タブ
  SettingsDialog         — アプリ設定ダイアログ（プロキシ / マスターパスワード）
"""
import base64
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QPushButton, QSpinBox, QCheckBox, QTabWidget,
    QGroupBox, QDialog, QDialogButtonBox, QInputDialog, QMessageBox, QFormLayout,
    QVBoxLayout, QHBoxLayout, QListWidget, QFileDialog, QScrollArea, QFrame,
    QRadioButton,
)
import db
import crypto
import session
from cryptography.fernet import InvalidToken
from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, SUCCESS, BASE_STYLE
from .packages_dialog import PackagesDialog


# -- DB キー定数 -------------------------------------------------------------
_K_MASTER_SALT    = "master_pw_kdf_salt"     # base64 salt
_K_MASTER_VERIFY  = "master_pw_verify_enc"   # base64 Fernet token
_K_PROXY_ENABLED  = "proxy_enabled"
_K_PROXY_HOST     = "proxy_host"
_K_PROXY_PORT     = "proxy_port"
_K_PROXY_USER     = "proxy_user"
_K_PROXY_PW_ENC   = "proxy_password_enc"     # base64 Fernet token
_K_PROXY_SET_ENV  = "proxy_set_env"          # コード実行時に HTTP_PROXY/HTTPS_PROXY を設定
_K_HOME_DIR       = "home_dir"               # ファイルダイアログのデフォルトディレクトリ


def _field(placeholder: str = "", *, password: bool = False) -> QLineEdit:
    """スタイル統一済みの QLineEdit を生成するヘルパー。"""
    w = QLineEdit()
    w.setPlaceholderText(placeholder)
    if password:
        w.setEchoMode(QLineEdit.EchoMode.Password)
    return w


def _info(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
    lbl.setWordWrap(True)
    return lbl


def _err(text: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
    lbl.setWordWrap(True)
    return lbl


def _ok_lbl(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color:{SUCCESS}; font-size:9pt;")
    return lbl


def prompt_master_password_at_startup(parent=None) -> None:
    """マスターパスワードが設定済みであれば起動時に入力ダイアログを表示し、
    検証済みパスワードをセッションキャッシュに保存する。
    キャンセルまたは失敗しても起動は続行する。
    """
    if not _is_master_set():
        return
    mat = _load_master_key_material()
    if mat is None:
        return
    salt, verify_token = mat
    for _ in range(3):
        pw, ok = QInputDialog.getText(
            parent,
            "マスターパスワード",
            "マスターパスワードを入力してください:",
            QLineEdit.EchoMode.Password,
        )
        if not ok:
            return
        if crypto.verify_master_password(pw, verify_token, salt):
            session.set_session_master_pw(pw)
            return
        QMessageBox.warning(parent, "エラー", "マスターパスワードが正しくありません。")


def _is_master_set() -> bool:
    return db.get_setting(_K_MASTER_SALT) is not None


def _load_master_key_material() -> tuple[bytes, bytes] | None:
    """(salt_bytes, verify_token_bytes) を返す。未設定なら None。"""
    salt_b64   = db.get_setting(_K_MASTER_SALT)
    verify_b64 = db.get_setting(_K_MASTER_VERIFY)
    if not salt_b64 or not verify_b64:
        return None
    return base64.b64decode(salt_b64), base64.b64decode(verify_b64)


# -- 一般設定タブ -------------------------------------------------------------
class _GeneralTab(QWidget):
    """ホームディレクトリ・マイモジュール・実行履歴の設定を行うタブ。"""

    _KEY_DAYS      = "history_retention_days"
    _KEY_BYTES     = "history_max_bytes"
    _DEFAULT_DAYS  = 14
    _DEFAULT_MB    = 1

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # ── ホームディレクトリ ─────────────────────────────────────────────
        dir_group = QGroupBox("ファイルダイアログ")
        dir_inner = QVBoxLayout(dir_group)
        dir_inner.setSpacing(8)
        dir_inner.addWidget(_info(
            "ファイルダイアログを開く際のデフォルトディレクトリを設定します。\n"
            "未設定の場合は OS のデフォルトディレクトリが使用されます。"
        ))
        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self._home_edit = QLineEdit()
        self._home_edit.setPlaceholderText("例: C:/Users/username/Documents")
        self._home_edit.setText(db.get_home_dir())
        browse_btn = QPushButton("参照…")
        browse_btn.setFixedWidth(72)
        browse_btn.clicked.connect(self._browse)
        dir_row.addWidget(self._home_edit, stretch=1)
        dir_row.addWidget(browse_btn)
        dir_form = QFormLayout()
        dir_form.setSpacing(8)
        dir_form.addRow("ホームディレクトリ:", dir_row)
        dir_inner.addLayout(dir_form)
        layout.addWidget(dir_group)

        # ── マイモジュール ─────────────────────────────────────────────────
        from .env_dialog import MyModulesDialog
        mod_group = QGroupBox("マイモジュール")
        mod_inner = QVBoxLayout(mod_group)
        mod_inner.setContentsMargins(4, 4, 4, 4)
        self._modules_widget = MyModulesDialog()
        mod_inner.addWidget(self._modules_widget)
        layout.addWidget(mod_group)

        # ── 実行履歴 ───────────────────────────────────────────────────────
        hist_group = QGroupBox("実行履歴")
        hist_inner = QVBoxLayout(hist_group)
        hist_inner.setContentsMargins(8, 8, 8, 8)
        hist_inner.setSpacing(12)

        hist_form = QFormLayout()
        hist_form.setSpacing(10)

        raw_days  = db.get_setting(self._KEY_DAYS)
        raw_bytes = db.get_setting(self._KEY_BYTES)
        cur_days  = int(raw_days)  if raw_days  else self._DEFAULT_DAYS
        cur_mb    = int(raw_bytes) // (1024 * 1024) if raw_bytes else self._DEFAULT_MB

        self._days_spin = QSpinBox()
        self._days_spin.setRange(1, 3650)
        self._days_spin.setValue(cur_days)
        self._days_spin.setSuffix(" 日")
        self._days_spin.setToolTip("DB に保存した履歴の保持期間。期間を過ぎた履歴は起動時に自動削除されます。")

        self._mb_spin = QSpinBox()
        self._mb_spin.setRange(1, 1024)
        self._mb_spin.setValue(cur_mb)
        self._mb_spin.setSuffix(" MB")
        self._mb_spin.setToolTip("1 フィールド (戻り値 / 標準出力) あたりのサイズ上限。超えた場合はそのフィールドを NULL で保存します。")

        hist_form.addRow("保持期間:", self._days_spin)
        hist_form.addRow("フィールドサイズ上限:", self._mb_spin)
        hist_inner.addLayout(hist_form)

        danger_row = QHBoxLayout()
        clear_btn = QPushButton("DB の履歴をすべて削除…")
        clear_btn.setStyleSheet(f"color:{DANGER}; border:1px solid {DANGER};")
        clear_btn.setFixedWidth(200)
        clear_btn.clicked.connect(self._on_clear_all)
        danger_row.addStretch()
        danger_row.addWidget(clear_btn)
        hist_inner.addLayout(danger_row)

        layout.addWidget(hist_group)

        # ── デフォルト座標 ─────────────────────────────────────────────────
        from .latlng_dialog import KEY_DEFAULT_LATLNG
        self._latlng_key = KEY_DEFAULT_LATLNG

        coord_group = QGroupBox("デフォルト座標")
        coord_inner = QVBoxLayout(coord_group)
        coord_inner.setSpacing(8)
        coord_inner.addWidget(_info(
            "緯度経度入力支援ダイアログを開いたとき、初期表示の中心座標として使用します。\n"
            "未設定の場合は東京(35.6812, 139.7671)が使われます。"
        ))
        coord_row = QHBoxLayout()
        coord_row.setSpacing(6)
        self._latlng_edit = QLineEdit()
        self._latlng_edit.setPlaceholderText("例: 35.6812, 139.7671")
        self._latlng_edit.setReadOnly(True)
        raw_latlng = db.get_setting(KEY_DEFAULT_LATLNG)
        if raw_latlng:
            self._latlng_edit.setText(raw_latlng)
        self._latlng_value: tuple[float, float] | None = None
        if raw_latlng:
            try:
                parts = raw_latlng.split(",")
                self._latlng_value = (float(parts[0]), float(parts[1]))
            except Exception:
                pass
        map_btn = QPushButton("地図で選択…")
        map_btn.setFixedWidth(96)
        map_btn.clicked.connect(self._pick_default_latlng)
        clear_coord_btn = QPushButton("クリア")
        clear_coord_btn.setFixedWidth(60)
        clear_coord_btn.clicked.connect(self._clear_default_latlng)
        coord_row.addWidget(self._latlng_edit, stretch=1)
        coord_row.addWidget(map_btn)
        coord_row.addWidget(clear_coord_btn)
        coord_form = QFormLayout()
        coord_form.setSpacing(8)
        coord_form.addRow("デフォルト座標:", coord_row)
        coord_inner.addLayout(coord_form)
        layout.addWidget(coord_group)

        layout.addStretch()
        scroll.setWidget(inner)
        root.addWidget(scroll)

    def _browse(self) -> None:
        current = self._home_edit.text().strip()
        path = QFileDialog.getExistingDirectory(self, "ホームディレクトリを選択", current)
        if path:
            self._home_edit.setText(path)

    def _pick_default_latlng(self) -> None:
        from .latlng_dialog import LatLngPickerDialog
        from PySide6.QtCore import Qt
        # SettingsDialog も exec() で動いているため、parent=None + ApplicationModal で独立させる
        dlg = LatLngPickerDialog(init_latlng=self._latlng_value, parent=None)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._latlng_dlg = dlg
        dlg.accepted.connect(lambda: self._apply_latlng_setting(dlg))
        dlg.finished.connect(lambda _=None: setattr(self, '_latlng_dlg', None))
        dlg.show()

    def _apply_latlng_setting(self, dlg) -> None:
        result = dlg.result_latlng()
        if result:
            self._latlng_value = result
            self._latlng_edit.setText(f"{result[0]:.6f}, {result[1]:.6f}")

    def _clear_default_latlng(self) -> None:
        self._latlng_value = None
        self._latlng_edit.clear()

    def save(self) -> None:
        db.set_home_dir(self._home_edit.text().strip())
        db.set_setting(self._KEY_DAYS,  str(self._days_spin.value()))
        db.set_setting(self._KEY_BYTES, str(self._mb_spin.value() * 1024 * 1024))
        if self._latlng_value:
            db.set_setting(self._latlng_key,
                           f"{self._latlng_value[0]},{self._latlng_value[1]}")
        else:
            db.delete_setting(self._latlng_key)

    def _on_clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "全履歴を削除",
            "DB に保存されたすべての実行履歴を削除しますか？\nこの操作は取り消せません。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            n = db.clear_all_history()
            db.vacuum()
            size_kb = db.HISTORY_DB_PATH.stat().st_size // 1024
            QMessageBox.information(
                self, "削除完了",
                f"{n} 件の履歴を削除しました。\n履歴 DB サイズ: {size_kb} KB"
            )


# -- プロキシ設定タブ ---------------------------------------------------------
class _ProxyTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setSpacing(10)
        root.setContentsMargins(16, 16, 16, 8)

        # プロキシ有効チェック
        self._enabled_cb = QCheckBox("プロキシを使用する")
        self._enabled_cb.toggled.connect(self._on_toggle)
        root.addWidget(self._enabled_cb)

        # 入力フォーム
        self._form_group = QGroupBox()
        self._form_group.setStyleSheet(
            f"QGroupBox {{ border:1px solid {SEL}; border-radius:4px; padding:8px; }}"
        )
        form = QFormLayout(self._form_group)
        form.setSpacing(8)

        self._host  = _field("例: proxy.example.com")
        self._port  = QSpinBox()
        self._port.setRange(1, 65535)
        self._port.setValue(8080)
        self._port.setStyleSheet("QSpinBox { padding: 4px; }")
        self._user  = _field("ユーザー名 (任意)")
        self._pw    = _field("新しいパスワードを入力 (空欄で維持)", password=True)

        form.addRow("ホスト:",     self._host)
        form.addRow("ポート:",     self._port)
        form.addRow("ユーザー名:", self._user)
        form.addRow("パスワード:", self._pw)

        root.addWidget(self._form_group)

        # パスワードに関する注記
        self._pw_note = _info(
            "パスワードはマスターパスワードで暗号化して保存されます。\n"
            "変更しない場合は空欄のままにしてください。"
        )
        root.addWidget(self._pw_note)

        # マスターパスワード未設定の警告
        self._no_master_warn = QLabel(
            "⚠  パスワードを保存するには、先に「マスターパスワード」タブで設定が必要です。"
        )
        self._no_master_warn.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        self._no_master_warn.setWordWrap(True)
        root.addWidget(self._no_master_warn)

        # 既存パスワードのクリア
        self._clear_pw_cb = QCheckBox("保存済みパスワードをクリアする")
        self._clear_pw_cb.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        root.addWidget(self._clear_pw_cb)

        # コード実行時に環境変数を設定
        self._set_env_cb = QCheckBox("コード実行時に環境変数を設定 (HTTP_PROXY / HTTPS_PROXY)")
        root.addWidget(self._set_env_cb)

        root.addStretch()

        self._load_values()

    def _load_values(self) -> None:
        self._enabled_cb.setChecked(db.get_setting(_K_PROXY_ENABLED) == "1")
        self._host.setText(db.get_setting(_K_PROXY_HOST) or "")
        port_str = db.get_setting(_K_PROXY_PORT)
        if port_str and port_str.isdigit():
            self._port.setValue(int(port_str))
        self._user.setText(db.get_setting(_K_PROXY_USER) or "")

        master_set = _is_master_set()
        enc_pw_exists = db.get_setting(_K_PROXY_PW_ENC) is not None
        self._pw.setEnabled(master_set)
        self._pw.setPlaceholderText(
            "保存済み (空欄で維持)" if enc_pw_exists
            else ("新しいパスワードを入力" if master_set else "マスターパスワード未設定")
        )
        self._no_master_warn.setVisible(not master_set)
        self._clear_pw_cb.setVisible(enc_pw_exists)
        self._set_env_cb.setChecked(db.get_setting(_K_PROXY_SET_ENV) == "1")
        self._on_toggle(self._enabled_cb.isChecked())

    def _on_toggle(self, checked: bool) -> None:
        self._form_group.setEnabled(checked)
        self._pw_note.setEnabled(checked)
        self._clear_pw_cb.setEnabled(checked)
        self._set_env_cb.setEnabled(checked)

    def save(self) -> str | None:
        """設定を保存する。エラーがあればメッセージを返す。成功なら None。"""
        db.set_setting(_K_PROXY_ENABLED, "1" if self._enabled_cb.isChecked() else "0")
        db.set_setting(_K_PROXY_HOST, self._host.text().strip())
        db.set_setting(_K_PROXY_PORT, str(self._port.value()))
        db.set_setting(_K_PROXY_USER, self._user.text().strip())
        db.set_setting(_K_PROXY_SET_ENV, "1" if self._set_env_cb.isChecked() else "0")

        new_pw = self._pw.text()

        if self._clear_pw_cb.isChecked():
            db.delete_setting(_K_PROXY_PW_ENC)

        elif new_pw:
            mat = _load_master_key_material()
            if not mat:
                return "マスターパスワードが設定されていません（「マスターパスワード」タブで設定してください）"
            salt, verify_token = mat
            master_password, ok = QInputDialog.getText(
                self,
                "マスターパスワード",
                "プロキシパスワードの暗号化にマスターパスワードが必要です:",
                QLineEdit.EchoMode.Password,
            )
            if not ok:
                return "キャンセルされました"
            if not crypto.verify_master_password(master_password, verify_token, salt):
                return "マスターパスワードが正しくありません"
            enc_bytes = crypto.encrypt(new_pw, master_password, salt)
            db.set_setting(_K_PROXY_PW_ENC, base64.b64encode(enc_bytes).decode())

        return None


# -- マスターパスワードタブ ---------------------------------------------------
class _MasterPasswordTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(16, 16, 16, 8)

        root.addWidget(_info(
            "マスターパスワードはプロキシパスワード等の秘匿情報を暗号化するために使用します。\n"
            "アプリ外には保存されません。忘れると暗号化済みデータは復元できません。"
        ))

        # --- 設定済みステータス ---
        self._status_lbl = QLabel()
        root.addWidget(self._status_lbl)

        # --- 設定フォーム (未設定時) ---
        self._set_group = QGroupBox("マスターパスワードを設定")
        self._set_group.setStyleSheet(
            f"QGroupBox {{ border:1px solid {SEL}; border-radius:4px; padding-top:12px; }}"
            f"QGroupBox::title {{ color:{FG2}; padding:0 4px; }}"
        )
        sg = QFormLayout(self._set_group)
        sg.setSpacing(8)
        self._new_pw1 = _field("新しいマスターパスワード", password=True)
        self._new_pw2 = _field("確認 (再入力)", password=True)
        sg.addRow("パスワード:", self._new_pw1)
        sg.addRow("確認:",       self._new_pw2)
        self._set_err = _err()
        sg.addRow("", self._set_err)
        self._set_btn = QPushButton("設定する")
        self._set_btn.setObjectName("run_btn")
        self._set_btn.setFixedWidth(90)
        self._set_btn.clicked.connect(self._on_set)
        sg.addRow("", self._set_btn)
        root.addWidget(self._set_group)

        # --- 変更フォーム (設定済み時) ---
        self._change_group = QGroupBox("マスターパスワードを変更")
        self._change_group.setStyleSheet(
            f"QGroupBox {{ border:1px solid {SEL}; border-radius:4px; padding-top:12px; }}"
            f"QGroupBox::title {{ color:{FG2}; padding:0 4px; }}"
        )
        cg = QFormLayout(self._change_group)
        cg.setSpacing(8)
        self._cur_pw   = _field("現在のマスターパスワード", password=True)
        self._chg_pw1  = _field("新しいマスターパスワード", password=True)
        self._chg_pw2  = _field("確認 (再入力)", password=True)
        cg.addRow("現在:",   self._cur_pw)
        cg.addRow("新規:",   self._chg_pw1)
        cg.addRow("確認:",   self._chg_pw2)
        self._chg_warn = _info(
            "※ 変更するとプロキシパスワードは削除されます。"
            "機密定数は新しいパスワードで再暗号化されます。"
        )
        cg.addRow("", self._chg_warn)
        self._chg_err = _err()
        cg.addRow("", self._chg_err)
        self._chg_btn = QPushButton("変更する")
        self._chg_btn.setObjectName("run_btn")
        self._chg_btn.setFixedWidth(90)
        self._chg_btn.clicked.connect(self._on_change)
        cg.addRow("", self._chg_btn)
        root.addWidget(self._change_group)

        root.addStretch()
        self._refresh_ui()

    def _refresh_ui(self) -> None:
        is_set = _is_master_set()
        if is_set:
            self._status_lbl.setText("✓ マスターパスワードは設定済みです。")
            self._status_lbl.setStyleSheet(f"color:{SUCCESS};")
        else:
            self._status_lbl.setText("マスターパスワードは未設定です。")
            self._status_lbl.setStyleSheet(f"color:{FG2};")
        self._set_group.setVisible(not is_set)
        self._change_group.setVisible(is_set)

    def _on_set(self) -> None:
        pw1 = self._new_pw1.text()
        pw2 = self._new_pw2.text()
        if not pw1:
            self._set_err.setText("パスワードを入力してください")
            return
        if pw1 != pw2:
            self._set_err.setText("パスワードが一致しません")
            return
        if len(pw1) < 8:
            self._set_err.setText("8文字以上で設定してください")
            return

        salt = crypto.generate_salt()
        verify_token = crypto.make_verify_token(pw1, salt)
        db.set_setting(_K_MASTER_SALT,   base64.b64encode(salt).decode())
        db.set_setting(_K_MASTER_VERIFY, base64.b64encode(verify_token).decode())

        self._new_pw1.clear()
        self._new_pw2.clear()
        self._set_err.setText("")
        self._refresh_ui()

        QMessageBox.information(self, "設定完了", "マスターパスワードを設定しました。")

    def _on_change(self) -> None:
        cur_pw = self._cur_pw.text()
        new_pw1 = self._chg_pw1.text()
        new_pw2 = self._chg_pw2.text()

        if not cur_pw:
            self._chg_err.setText("現在のパスワードを入力してください")
            return

        mat = _load_master_key_material()
        if not mat:
            self._chg_err.setText("マスターパスワード情報が見つかりません")
            return
        salt, verify_token = mat

        if not crypto.verify_master_password(cur_pw, verify_token, salt):
            self._chg_err.setText("現在のパスワードが正しくありません")
            return

        if not new_pw1:
            self._chg_err.setText("新しいパスワードを入力してください")
            return
        if new_pw1 != new_pw2:
            self._chg_err.setText("新しいパスワードが一致しません")
            return
        if len(new_pw1) < 8:
            self._chg_err.setText("8文字以上で設定してください")
            return

        # プロキシパスワードを削除し、新しいマスターパスワードを設定
        db.delete_setting(_K_PROXY_PW_ENC)
        new_salt = crypto.generate_salt()
        new_verify = crypto.make_verify_token(new_pw1, new_salt)
        db.set_setting(_K_MASTER_SALT,   base64.b64encode(new_salt).decode())
        db.set_setting(_K_MASTER_VERIFY, base64.b64encode(new_verify).decode())

        # 機密定数を新しいパスワードで再暗号化
        reenc_ok = 0
        reenc_fail = 0
        for sc in db.get_all_secret_constants_enc():
            try:
                plain = crypto.decrypt(base64.b64decode(sc["enc"]), cur_pw, salt)
                new_enc = crypto.encrypt(plain, new_pw1, new_salt)
                db.update_secret_constant_enc_only(sc["id"], base64.b64encode(new_enc).decode())
                reenc_ok += 1
            except Exception:
                db.delete_secret_constant(sc["id"])
                reenc_fail += 1

        self._cur_pw.clear()
        self._chg_pw1.clear()
        self._chg_pw2.clear()
        self._chg_err.setText("")
        self._refresh_ui()

        msg = "マスターパスワードを変更しました。\nプロキシパスワードはクリアされました。"
        if reenc_ok:
            msg += f"\n機密定数 {reenc_ok} 件を再暗号化しました。"
        if reenc_fail:
            msg += f"\n復号できなかった機密定数 {reenc_fail} 件を削除しました。"
        QMessageBox.information(self, "変更完了", msg)


# -- 履歴設定タブ --------------------------------------------------------------
class _HistorySettingsTab(QWidget):
    """実行履歴の保持期間・サイズ上限を設定するタブ。"""

    _KEY_DAYS  = "history_retention_days"
    _KEY_BYTES = "history_max_bytes"
    _DEFAULT_DAYS  = 14
    _DEFAULT_MB    = 1

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        raw_days = db.get_setting(self._KEY_DAYS)
        raw_bytes = db.get_setting(self._KEY_BYTES)
        cur_days = int(raw_days) if raw_days else self._DEFAULT_DAYS
        cur_mb   = int(raw_bytes) // (1024 * 1024) if raw_bytes else self._DEFAULT_MB

        self._days_spin = QSpinBox()
        self._days_spin.setRange(1, 3650)
        self._days_spin.setValue(cur_days)
        self._days_spin.setSuffix(" 日")
        self._days_spin.setToolTip("DB に保存した履歴の保持期間。期間を過ぎた履歴は起動時に自動削除されます。")

        self._mb_spin = QSpinBox()
        self._mb_spin.setRange(1, 1024)
        self._mb_spin.setValue(cur_mb)
        self._mb_spin.setSuffix(" MB")
        self._mb_spin.setToolTip("1 フィールド (戻り値 / 標準出力) あたりのサイズ上限。超えた場合はそのフィールドを NULL で保存します。")

        form.addRow("保持期間:", self._days_spin)
        form.addRow("フィールドサイズ上限:", self._mb_spin)
        layout.addLayout(form)

        layout.addStretch()

        # 全履歴削除ボタン
        danger_row = QHBoxLayout()
        clear_btn = QPushButton("DB の履歴をすべて削除…")
        clear_btn.setStyleSheet(f"color:{DANGER}; border:1px solid {DANGER};")
        clear_btn.setFixedWidth(200)
        clear_btn.clicked.connect(self._on_clear_all)
        danger_row.addStretch()
        danger_row.addWidget(clear_btn)
        layout.addLayout(danger_row)

    def save(self) -> None:
        db.set_setting(self._KEY_DAYS,  str(self._days_spin.value()))
        db.set_setting(self._KEY_BYTES, str(self._mb_spin.value() * 1024 * 1024))

    def _on_clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "全履歴を削除",
            "DB に保存されたすべての実行履歴を削除しますか？\nこの操作は取り消せません。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            n = db.clear_all_history()
            db.vacuum()
            size_kb = db.HISTORY_DB_PATH.stat().st_size // 1024
            QMessageBox.information(
                self, "削除完了",
                f"{n} 件の履歴を削除しました。\n履歴 DB サイズ: {size_kb} KB"
            )


# -- 機密定数設定タブ ---------------------------------------------------------
class _SecretConstEditDialog(QDialog):
    """機密定数の追加・編集ダイアログ。"""

    def __init__(self, parent=None, *, name: str = "", is_edit: bool = False):
        super().__init__(parent)
        self.setWindowTitle("機密定数を編集" if is_edit else "機密定数を追加")
        self.setStyleSheet(BASE_STYLE)
        self.setMinimumWidth(420)
        self._is_edit = is_edit

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self._name_edit = _field("定数名")
        self._name_edit.setText(name)
        form.addRow("名前:", self._name_edit)

        self._value_edit = _field("値 (最大 1 KB)", password=True)
        if is_edit:
            form.addRow("値:", self._value_edit)
            form.addRow("", _info("空欄の場合は名前のみ変更 (マスターパスワード不要)"))
        else:
            self._value_confirm = _field("値 (確認)", password=True)
            form.addRow("値:", self._value_edit)
            form.addRow("確認:", self._value_confirm)

        self._master_pw_edit = _field("マスターパスワード", password=True)
        self._master_pw_lbl = QLabel("マスターパスワード:")
        form.addRow(self._master_pw_lbl, self._master_pw_edit)
        if is_edit:
            self._master_pw_lbl.setStyleSheet(f"color:{FG2};")
            self._master_pw_edit.setPlaceholderText("値を変更する場合に必要")

        root.addLayout(form)

        self._err_lbl = _err()
        root.addWidget(self._err_lbl)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        self._result_name: str | None = None
        self._result_enc:  str | None = None  # base64、None = 変更なし

    def _on_ok(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            self._err_lbl.setText("名前を入力してください")
            return

        value     = self._value_edit.text()
        master_pw = self._master_pw_edit.text()

        if value:
            if len(value.encode("utf-8")) > 1024:
                self._err_lbl.setText("値が 1 KB を超えています")
                return
            if not self._is_edit:
                if value != self._value_confirm.text():
                    self._err_lbl.setText("値が一致しません")
                    return
        elif not self._is_edit:
            self._err_lbl.setText("値を入力してください")
            return

        if value:
            # 値を変更する場合はマスターパスワードが必要
            if not master_pw:
                self._err_lbl.setText("マスターパスワードを入力してください")
                return
            mat = _load_master_key_material()
            if not mat:
                self._err_lbl.setText("マスターパスワードが設定されていません")
                return
            salt, verify_token = mat
            if not crypto.verify_master_password(master_pw, verify_token, salt):
                self._err_lbl.setText("マスターパスワードが正しくありません")
                return
            enc_bytes = crypto.encrypt(value, master_pw, salt)
            self._result_enc = base64.b64encode(enc_bytes).decode()

        self._result_name = name
        self.accept()

    def result_name(self) -> str | None:
        return self._result_name

    def result_enc(self) -> str | None:
        """base64 暗号化値。None = 変更なし (編集時の名前のみ変更)。"""
        return self._result_enc


class _SecretConstantsTab(QWidget):
    """設定ダイアログ内の機密定数管理タブ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        root.addWidget(_info(
            "機密定数はマスターパスワードで暗号化して codebox.db に保存されます。\n"
            "str 型のみ、最大 1 KB。入力支援から使用する際はマスターパスワードの入力が必要です。"
        ))

        self._no_master_warn = QLabel(
            "⚠  機密定数を使用するには、先に「マスターパスワード」タブで設定が必要です。"
        )
        self._no_master_warn.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        self._no_master_warn.setWordWrap(True)
        root.addWidget(self._no_master_warn)

        # リスト + ボタン行
        content = QHBoxLayout()
        content.setSpacing(8)

        self._list = QListWidget()
        self._list.setStyleSheet(
            f"QListWidget {{ background:{BG}; border:1px solid {SEL}; }}"
            f"QListWidget::item {{ padding:4px 6px; }}"
            f"QListWidget::item:selected {{ background:{SEL}; }}"
        )
        self._list.currentRowChanged.connect(self._on_selection_changed)
        content.addWidget(self._list, stretch=1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(4)
        self._add_btn = QPushButton("＋ 追加")
        self._edit_btn = QPushButton("編集")
        self._del_btn  = QPushButton("削除")
        self._up_btn   = QPushButton("↑")
        self._dn_btn   = QPushButton("↓")
        for b in (self._add_btn, self._edit_btn, self._del_btn, self._up_btn, self._dn_btn):
            b.setFixedWidth(72)
            btn_col.addWidget(b)
        btn_col.addStretch()
        self._del_btn.setStyleSheet(f"color:{DANGER};")
        content.addLayout(btn_col)
        root.addLayout(content, stretch=1)

        self._add_btn.clicked.connect(self._on_add)
        self._edit_btn.clicked.connect(self._on_edit)
        self._del_btn.clicked.connect(self._on_delete)
        self._up_btn.clicked.connect(self._on_up)
        self._dn_btn.clicked.connect(self._on_dn)

        self._reload()

    def _reload(self, select_id: int | None = None) -> None:
        self._items = db.get_secret_constants_meta()  # [{id, name, ord}]
        self._list.clear()
        for it in self._items:
            self._list.addItem(it["name"])
        master_set = _is_master_set()
        self._no_master_warn.setVisible(not master_set)
        self._add_btn.setEnabled(master_set)
        self._on_selection_changed(self._list.currentRow())

        if select_id is not None:
            for i, it in enumerate(self._items):
                if it["id"] == select_id:
                    self._list.setCurrentRow(i)
                    break

    def _on_selection_changed(self, row: int) -> None:
        has = row >= 0
        self._edit_btn.setEnabled(has and _is_master_set())
        self._del_btn.setEnabled(has)
        self._up_btn.setEnabled(has and row > 0)
        self._dn_btn.setEnabled(has and row < len(self._items) - 1)

    def _current_id(self) -> int | None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self._items):
            return None
        return self._items[row]["id"]

    def _on_add(self) -> None:
        dlg = _SecretConstEditDialog(self, is_edit=False)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        sc = db.add_secret_constant(dlg.result_name(), dlg.result_enc())
        self._reload(select_id=sc["id"])

    def _on_edit(self) -> None:
        sc_id = self._current_id()
        if sc_id is None:
            return
        current_name = self._items[self._list.currentRow()]["name"]
        dlg = _SecretConstEditDialog(self, name=current_name, is_edit=True)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_enc = dlg.result_enc()
        if new_enc is not None:
            db.update_secret_constant(sc_id, dlg.result_name(), new_enc)
        else:
            db.rename_secret_constant(sc_id, dlg.result_name())
        self._reload(select_id=sc_id)

    def _on_delete(self) -> None:
        sc_id = self._current_id()
        if sc_id is None:
            return
        name = self._items[self._list.currentRow()]["name"]
        reply = QMessageBox.question(
            self, "機密定数を削除",
            f"「{name}」を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        db.delete_secret_constant(sc_id)
        db.vacuum()
        self._reload()

    def _on_up(self) -> None:
        row = self._list.currentRow()
        if row <= 0:
            return
        ids = [it["id"] for it in self._items]
        ids[row - 1], ids[row] = ids[row], ids[row - 1]
        db.reorder_secret_constants(ids)
        self._reload(select_id=self._items[row]["id"])
        self._list.setCurrentRow(row - 1)

    def _on_dn(self) -> None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self._items) - 1:
            return
        ids = [it["id"] for it in self._items]
        ids[row], ids[row + 1] = ids[row + 1], ids[row]
        db.reorder_secret_constants(ids)
        self._reload(select_id=self._items[row]["id"])
        self._list.setCurrentRow(row + 1)


# -- スニペット インポート / エクスポートタブ ------------------------------------
def _snippet_to_py(snippet: dict) -> str:
    """スニペット dict を sample_snippets 形式の .py 文字列に変換する。"""
    tags_str = ", ".join(snippet.get("tags") or [])
    header = (
        f"# title: {snippet.get('title', '')}\n"
        f"# desc: {snippet.get('desc', '')}\n"
        f"# tags: {tags_str}\n"
    )
    code = snippet.get("code", "")
    # コードがヘッダコメントを既に持っていたら付けない
    if code.startswith("# title:"):
        return code
    return header + code


def _py_to_snippet(text: str) -> dict:
    """sample_snippets 形式の .py 文字列をスニペット dict に変換する。"""
    meta: dict[str, str] = {}
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        if ":" in line:
            key, _, val = line[1:].partition(":")
            meta[key.strip()] = val.strip()
    return {
        "title":    meta.get("title", ""),
        "desc":     meta.get("desc", ""),
        "tags":     [t.strip() for t in meta.get("tags", "").split(",") if t.strip()],
        "code":     text,
        "use_func": 1,
    }


class _SnippetsTab(QWidget):
    """スニペットの .py ファイル個別インポート / エクスポートを行うタブ。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        # ── インポート ────────────────────────────────────────────────────
        imp_group = QGroupBox("インポート")
        imp_layout = QVBoxLayout(imp_group)
        imp_layout.setSpacing(8)
        imp_layout.addWidget(_info(
            ".py ファイルを選択してスニペットとして追加します（複数可）。\n"
            "sample_snippets フォルダのファイルと同じ形式です。\n"
            "既存スニペットと同名の場合は連番が付きます。"
        ))
        imp_btn = QPushButton(".py ファイルを選択…")
        imp_btn.setFixedWidth(160)
        imp_btn.clicked.connect(self._on_import)
        imp_layout.addWidget(imp_btn)
        root.addWidget(imp_group)

        # ── エクスポート ──────────────────────────────────────────────────
        exp_group = QGroupBox("エクスポート")
        exp_layout = QVBoxLayout(exp_group)
        exp_layout.setSpacing(8)
        exp_layout.addWidget(_info("エクスポートするスニペットを選択して .py ファイルに書き出します。"))

        self._exp_list = QListWidget()
        self._exp_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self._exp_list.setFixedHeight(160)
        self._exp_list.setStyleSheet(
            f"QListWidget {{ background:{BG}; border:1px solid {SEL}; }}"
            f"QListWidget::item {{ padding:3px 6px; }}"
            f"QListWidget::item:selected {{ background:{SEL}; }}"
        )
        exp_layout.addWidget(self._exp_list)

        exp_btn_row = QHBoxLayout()
        self._exp_btn = QPushButton("選択した項目をエクスポート…")
        self._exp_btn.setFixedWidth(200)
        self._exp_btn.clicked.connect(self._on_export)
        exp_btn_row.addWidget(self._exp_btn)
        exp_btn_row.addStretch()
        exp_layout.addLayout(exp_btn_row)
        root.addWidget(exp_group)

        self._msg_lbl = QLabel("")
        self._msg_lbl.setWordWrap(True)
        root.addWidget(self._msg_lbl)
        root.addStretch()

        self._reload_list()

    # ------------------------------------------------------------------
    def _reload_list(self) -> None:
        self._snippets = db.get_all_snippets(sort="title")
        self._exp_list.clear()
        for s in self._snippets:
            self._exp_list.addItem(s["title"])

    def _set_ok(self, text: str) -> None:
        self._msg_lbl.setStyleSheet(f"color:{SUCCESS}; font-size:9pt;")
        self._msg_lbl.setText(text)

    def _set_err(self, text: str) -> None:
        self._msg_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        self._msg_lbl.setText(text)

    # ------------------------------------------------------------------
    def _on_import(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "スニペットファイルを選択", "", "Python ファイル (*.py)"
        )
        if not paths:
            return
        ok = skipped = 0
        for path in paths:
            try:
                text = open(path, encoding="utf-8").read()
                s = _py_to_snippet(text)
                db.create_snippet(
                    title=s["title"] or "インポートしたスニペット",
                    desc=s["desc"],
                    code=s["code"],
                    tags=s["tags"],
                    use_func=s["use_func"],
                )
                ok += 1
            except Exception:
                skipped += 1
        self._reload_list()
        msg = f"✓ {ok} 件をインポートしました。"
        if skipped:
            msg += f"（{skipped} 件はスキップ）"
        self._set_ok(msg)

    def _on_export(self) -> None:
        selected = [self._snippets[i.row()] for i in self._exp_list.selectedIndexes()]
        if not selected:
            self._set_err("エクスポートするスニペットを選択してください。")
            return
        if len(selected) == 1:
            s = selected[0]
            safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in s["title"])
            path, _ = QFileDialog.getSaveFileName(
                self, "エクスポート先を選択", f"{safe_name}.py", "Python ファイル (*.py)"
            )
            if not path:
                return
            paths = [path]
        else:
            folder = QFileDialog.getExistingDirectory(self, "エクスポート先フォルダを選択")
            if not folder:
                return
            from pathlib import Path
            paths = []
            for s in selected:
                safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in s["title"])
                paths.append(str(Path(folder) / f"{safe_name}.py"))

        ok = skipped = 0
        for s, path in zip(selected, paths):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(_snippet_to_py(s))
                ok += 1
            except Exception:
                skipped += 1
        msg = f"✓ {ok} 件をエクスポートしました。"
        if skipped:
            msg += f"（{skipped} 件は失敗）"
        self._set_ok(msg)


# -- ライセンスタブ -----------------------------------------------------------
class _LicensesTab(QWidget):
    _LICENSE_FILE = Path(__file__).parent.parent / "THIRD_PARTY_LICENSES.txt"

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QPlainTextEdit
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(6)

        note = _info(
            "サードパーティライブラリのライセンス情報です。\n"
            f"ファイル: {self._LICENSE_FILE.name}  "
            "(pip-licenses で再生成できます)"
        )
        layout.addWidget(note)

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setStyleSheet(
            f"background:{BG2}; color:{FG}; font-family:Consolas,'Courier New',monospace;"
            f" font-size:9pt; border:none;"
        )

        if self._LICENSE_FILE.exists():
            try:
                view.setPlainText(self._LICENSE_FILE.read_text(encoding="utf-8"))
            except Exception as e:
                view.setPlainText(f"読み込みエラー: {e}")
        else:
            view.setPlainText(
                f"{self._LICENSE_FILE.name} が見つかりません。\n\n"
                "以下のコマンドで生成してください:\n\n"
                "  pip install pip-licenses\n"
                "  pip-licenses --format=plain-vertical --with-license-file "
                "--no-license-path --output-file=THIRD_PARTY_LICENSES.txt"
            )

        layout.addWidget(view, stretch=1)


# -- メインダイアログ ---------------------------------------------------------
class SettingsDialog(QDialog):
    """アプリ設定ダイアログ（プロキシ / マスターパスワード）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("設定")
        self.setMinimumSize(600, 560)
        self.setStyleSheet(BASE_STYLE)

        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(0, 0, 0, 8)

        tabs = QTabWidget()
        self._general_tab   = _GeneralTab()
        self._packages_tab  = PackagesDialog()
        self._master_tab    = _MasterPasswordTab()
        self._secret_tab    = _SecretConstantsTab()
        self._proxy_tab     = _ProxyTab()
        self._snippets_tab  = _SnippetsTab()
        self._licenses_tab  = _LicensesTab()
        tabs.addTab(self._general_tab,   "⚙ 一般")
        tabs.addTab(self._packages_tab,  "📦 パッケージ")
        tabs.addTab(self._master_tab,    "🔑 マスターパスワード")
        tabs.addTab(self._secret_tab,    "🔒 機密定数")
        tabs.addTab(self._proxy_tab,     "🌐 プロキシ設定")
        tabs.addTab(self._snippets_tab,  "📁 スニペット")
        tabs.addTab(self._licenses_tab,  "📄 ライセンス")
        root.addWidget(tabs, stretch=1)

        self._save_err = _err()
        self._save_err.setContentsMargins(8, 0, 8, 0)
        root.addWidget(self._save_err)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(8, 0, 8, 0)
        btn_row.addStretch()
        save_btn = QPushButton("保存して閉じる")
        save_btn.setObjectName("run_btn")
        save_btn.setFixedWidth(120)
        save_btn.clicked.connect(self._on_save)
        cancel_btn = QPushButton("キャンセル")
        cancel_btn.setFixedWidth(80)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        root.addLayout(btn_row)

    def _on_save(self) -> None:
        err = self._proxy_tab.save()
        if err:
            self._save_err.setText(f"⚠ {err}")
            return
        self._general_tab.save()
        self._save_err.setText("")
        self.accept()
