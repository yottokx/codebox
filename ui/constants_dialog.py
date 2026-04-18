"""
定数管理ダイアログ。

ConstantsDialog  — メインダイアログ (ツリー + プレビュー)
_ConstantEditDialog — 追加/編集サブダイアログ
_ValueEditor        — 単一値入力ウィジェット (入力支援付き)
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy,
    QSplitter, QToolButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

import constants_db
import db
from .theme import ACCENT, BG, BG2, DANGER, FG, FG2, SEL, BASE_STYLE
from .result_dialog import _make_preview_widget, _type_summary, _short_label


# ---------------------------------------------------------------------------
# 型マーカー
# ---------------------------------------------------------------------------
class _Unset:
    pass

_UNSET = _Unset()
_DISPLAY_MAX = 120


# ---------------------------------------------------------------------------
# _ValueEditor — 単一値入力ウィジェット (入力 + ▾ 入力支援)
# ---------------------------------------------------------------------------
class _ValueEditor(QWidget):
    """QLineEdit + ▾ ボタンで構成される単一値入力ウィジェット。

    get_rv_data() → typed dict | None
    set_rv_data(rv_data)  → 値をセット
    """

    value_changed = Signal()   # 値が変わるたびに emit

    def __init__(self, history_manager=None, python_exe: str | None = None, parent=None):
        super().__init__(parent)
        self._hm         = history_manager
        self._python_exe = python_exe or sys.executable
        self._typed_value = _UNSET
        self._err_lbl: QLabel | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._input = QLineEdit()
        self._input.setPlaceholderText('例: 42   "hello"   [1, 2, 3]   True')
        self._input.textEdited.connect(self._reset_typed)

        self._assist_btn = QToolButton()
        self._assist_btn.setText("▾")
        self._assist_btn.setToolTip("入力支援")
        self._assist_btn.setFixedWidth(28)
        self._assist_btn.clicked.connect(self._show_assist_menu)

        layout.addWidget(self._input)
        layout.addWidget(self._assist_btn)

    def set_error_label(self, lbl: QLabel) -> None:
        self._err_lbl = lbl

    def _set_err(self, msg: str) -> None:
        if self._err_lbl:
            self._err_lbl.setText(msg)

    # ------------------------------------------------------------------
    def get_rv_data(self) -> dict | None:
        """現在の値を typed dict で返す。空/不正なら None。"""
        if not isinstance(self._typed_value, _Unset):
            try:
                import serializers
                return serializers.serialize(self._typed_value)
            except Exception:
                return None
        text = self._input.text().strip()
        if not text:
            return None
        try:
            import serializers
            return serializers.serialize(ast.literal_eval(text))
        except Exception:
            return None

    def get_text(self) -> str:
        return self._input.text().strip()

    def set_rv_data(self, rv_data: dict) -> None:
        self._apply_rv(rv_data)

    # ------------------------------------------------------------------
    def _reset_typed(self) -> None:
        if not isinstance(self._typed_value, _Unset):
            self._typed_value = _UNSET
            self._input.setReadOnly(False)
            self._input.setStyleSheet("")
        self.value_changed.emit()

    def _apply_rv(self, rv_data: dict) -> None:
        from .arg_dialog import _is_literal, _rv_type_preview
        import serializers

        self._set_err("")

        if _is_literal(rv_data):
            try:
                value = serializers.deserialize(rv_data)
                text  = repr(value)
                if len(text) <= _DISPLAY_MAX:
                    self._input.setText(text)
                    self._input.setReadOnly(False)
                    self._input.setStyleSheet("")
                    self._typed_value = _UNSET
                    self.value_changed.emit()
                    return
                self._typed_value = value
            except Exception as e:
                self._set_err(f"デシリアライズ失敗: {e}")
                return
        else:
            try:
                self._typed_value = serializers.deserialize(rv_data)
            except Exception:
                self._typed_value = rv_data

        type_str, preview = _rv_type_preview(rv_data)
        display = f"<{type_str}> {preview}" if preview else f"<{type_str}>"
        if len(display) > _DISPLAY_MAX:
            display = display[:_DISPLAY_MAX] + "…"
        self._input.setText(display)
        self._input.setReadOnly(True)
        self._input.setStyleSheet(f"QLineEdit {{ color:{FG2}; }}")
        self.value_changed.emit()

    # ------------------------------------------------------------------
    # 入力支援メニュー (型ヒントフィルタなし — 全項目表示)
    # ------------------------------------------------------------------
    def _show_assist_menu(self) -> None:
        from .arg_dialog import _pkg_available

        menu = QMenu(self)

        if not isinstance(self._typed_value, _Unset):
            reset = menu.addAction("手動入力に戻す")
            reset.triggered.connect(lambda: self._reset_to_manual())
            menu.addSeparator()

        hist = menu.addAction("履歴から")
        if self._hm is not None:
            hist.triggered.connect(self._pick_from_history)
        else:
            hist.setEnabled(False)

        try:
            _has_pil    = _pkg_available("PIL",    self._python_exe)
            _has_numpy  = _pkg_available("numpy",  self._python_exe)
            _has_pandas = _pkg_available("pandas", self._python_exe)
        except Exception:
            _has_pil = _has_numpy = _has_pandas = True

        menu.addSeparator()

        # 文字列
        str_menu = menu.addMenu("文字列")
        str_menu.addAction("クリップボードから").triggered.connect(
            self._str_from_clipboard)
        str_menu.addAction("マルチライン入力").triggered.connect(
            self._str_multiline)

        # 日付時刻
        dt_top = menu.addMenu("日付時刻")
        dt_dt  = dt_top.addMenu("日付時刻")
        dt_dt.addAction("datetime").triggered.connect(
            lambda: self._pick_datetime("datetime", "object"))
        dt_dt.addAction("str").triggered.connect(
            lambda: self._pick_datetime("datetime", "str"))
        dt_d = dt_top.addMenu("日付")
        dt_d.addAction("date").triggered.connect(
            lambda: self._pick_datetime("date", "object"))
        dt_d.addAction("str").triggered.connect(
            lambda: self._pick_datetime("date", "str"))
        dt_t = dt_top.addMenu("時刻")
        dt_t.addAction("time").triggered.connect(
            lambda: self._pick_datetime("time", "object"))
        dt_t.addAction("str").triggered.connect(
            lambda: self._pick_datetime("time", "str"))

        # パス
        path_menu = menu.addMenu("パス")
        file_menu = path_menu.addMenu("ファイル")
        file_menu.addAction("pathlib.Path").triggered.connect(
            lambda: self._pick_path(False, "pathlib"))
        file_menu.addAction("str (絶対パス)").triggered.connect(
            lambda: self._pick_path(False, "abs"))
        file_menu.addAction("str (相対パス)").triggered.connect(
            lambda: self._pick_path(False, "rel"))
        dir_menu = path_menu.addMenu("フォルダ")
        dir_menu.addAction("pathlib.Path").triggered.connect(
            lambda: self._pick_path(True, "pathlib"))
        dir_menu.addAction("str (絶対パス)").triggered.connect(
            lambda: self._pick_path(True, "abs"))

        # DataFrame
        if _has_pandas:
            df_menu = menu.addMenu("データフレーム")
            df_menu.addAction("クリップボードから").triggered.connect(
                self._df_from_clipboard)
            df_menu.addAction("CSV ファイルから").triggered.connect(
                self._df_from_csv)

        # 画像
        if _has_pil or _has_numpy:
            img_menu = menu.addMenu("画像")
            clip_menu = img_menu.addMenu("クリップボードから")
            if _has_pil:
                clip_menu.addAction("PIL.Image").triggered.connect(
                    lambda: self._img_from_clipboard("pil"))
            if _has_numpy:
                clip_menu.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._img_from_clipboard("numpy"))
            file_m = img_menu.addMenu("ファイルから")
            if _has_pil:
                file_m.addAction("PIL.Image").triggered.connect(
                    lambda: self._img_from_file("pil"))
            if _has_numpy:
                file_m.addAction("numpy.ndarray").triggered.connect(
                    lambda: self._img_from_file("numpy"))

        menu.exec(self._assist_btn.mapToGlobal(
            self._assist_btn.rect().bottomLeft()
        ))

    # ------------------------------------------------------------------
    def _reset_to_manual(self) -> None:
        self._typed_value = _UNSET
        self._input.setReadOnly(False)
        self._input.setStyleSheet("")
        self._input.clear()

    def _pick_from_history(self) -> None:
        from .arg_dialog import _ArgHistoryPickerDialog
        dlg = _ArgHistoryPickerDialog(self._hm, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            rv = dlg.selected_rv_data()
            if rv:
                self._apply_rv(rv)

    def _str_from_clipboard(self) -> None:
        text = QApplication.clipboard().text()
        if text:
            self._apply_rv({"type": "str", "value": text})
        else:
            self._set_err("クリップボードにテキストがありません")

    def _str_multiline(self) -> None:
        from .arg_dialog import _MultilineInputDialog
        dlg = _MultilineInputDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            rv = dlg.rv_data()
            if rv:
                self._apply_rv(rv)

    def _pick_datetime(self, mode: str, output_type: str) -> None:
        from .arg_dialog import _DateTimePickerDialog
        dlg = _DateTimePickerDialog(mode, self, initial_output=output_type)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            rv = dlg.rv_data()
            if rv:
                self._apply_rv(rv)

    def _pick_path(self, is_dir: bool, output_type: str) -> None:
        home = db.get_home_dir()
        if is_dir:
            path_str = QFileDialog.getExistingDirectory(self, "フォルダを選択", home)
        else:
            path_str, _ = QFileDialog.getOpenFileName(self, "ファイルを選択", home)
        if not path_str:
            return
        p = Path(path_str)
        self._set_err("")
        import serializers
        if output_type == "pathlib":
            self._apply_rv(serializers.serialize(p))
        elif output_type == "abs":
            self._apply_rv({"type": "str", "value": str(p.resolve())})
        else:
            try:
                rel = p.resolve().relative_to(Path.cwd())
                self._apply_rv({"type": "str", "value": str(rel)})
            except ValueError:
                self._set_err("相対パスに変換できないため絶対パスを使用します。")
                self._apply_rv({"type": "str", "value": str(p.resolve())})

    def _df_from_clipboard(self) -> None:
        try:
            import pandas  # noqa
        except ImportError:
            self._set_err("pandas がインストールされていません")
            return
        try:
            from .dataframe_dialog import _DataFrameImportDialog, _read_clipboard_raw
            raw = _read_clipboard_raw()
            if not raw:
                self._set_err("クリップボードにテーブルデータがありません")
                return
            dlg = _DataFrameImportDialog(raw, "クリップボード", self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                import serializers
                self._apply_rv(serializers.serialize(dlg.result_dataframe()))
        except Exception as e:
            self._set_err(f"クリップボードの読み込みに失敗しました: {e}")

    def _df_from_csv(self) -> None:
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
            if dlg.exec() == QDialog.DialogCode.Accepted:
                import serializers
                self._apply_rv(serializers.serialize(dlg.result_dataframe()))
        except Exception as e:
            self._set_err(f"CSV の読み込みに失敗しました: {e}")

    def _img_from_clipboard(self, output_type: str) -> None:
        try:
            from PIL import Image  # noqa
        except ImportError:
            self._set_err("Pillow がインストールされていません")
            return
        from PySide6.QtCore import QBuffer, QIODevice
        import io
        qimg = QApplication.clipboard().image()
        if qimg.isNull():
            self._set_err("クリップボードに画像がありません")
            return
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        qimg.save(buf, "PNG")
        from PIL import Image
        img = Image.open(io.BytesIO(bytes(buf.data())))
        img.load()
        self._apply_image(img, output_type)

    def _img_from_file(self, output_type: str) -> None:
        try:
            from PIL import Image  # noqa
        except ImportError:
            self._set_err("Pillow がインストールされていません")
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
            self._set_err(f"画像の読み込みに失敗しました: {e}")
            return
        self._apply_image(img, output_type)

    def _apply_image(self, img, output_type: str) -> None:
        import serializers
        if output_type == "pil":
            self._apply_rv(serializers.serialize(img))
        else:
            try:
                import numpy as np
            except ImportError:
                self._set_err("numpy がインストールされていません")
                return
            self._apply_rv(serializers.serialize(np.array(img)))


# ---------------------------------------------------------------------------
# _ConstantEditDialog — 定数の追加/編集ダイアログ
# ---------------------------------------------------------------------------
class _ConstantEditDialog(QDialog):
    def __init__(
        self,
        groups: list[dict],
        history_manager=None,
        python_exe: str | None = None,
        existing: dict | None = None,   # 編集時に渡す constants レコード
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("定数を編集" if existing else "定数を追加")
        self.setMinimumWidth(520)
        self.setStyleSheet(BASE_STYLE)

        self._result: dict | None = None  # {"name", "value_json", "group_id"}

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # 名前
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("名前:"))
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("定数名")
        name_row.addWidget(self._name_edit)
        layout.addLayout(name_row)

        # グループ
        grp_row = QHBoxLayout()
        grp_row.addWidget(QLabel("グループ:"))
        self._grp_combo = QComboBox()
        self._grp_combo.addItem("(未分類)", userData=None)
        for g in groups:
            self._grp_combo.addItem(g["name"], userData=g["id"])
        grp_row.addWidget(self._grp_combo)
        layout.addLayout(grp_row)

        # 値
        val_row = QHBoxLayout()
        val_row.addWidget(QLabel("値:"))
        self._editor = _ValueEditor(history_manager, python_exe, self)
        self._editor.value_changed.connect(self._update_preview)
        val_row.addWidget(self._editor)
        layout.addLayout(val_row)

        # エラーラベル
        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        self._editor.set_error_label(self._err_lbl)
        layout.addWidget(self._err_lbl)

        # プレビュー
        prev_row = QHBoxLayout()
        prev_lbl_title = QLabel("フォーマット:")
        prev_lbl_title.setFixedWidth(70)
        self._preview_lbl = QLabel("—")
        self._preview_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        self._preview_lbl.setWordWrap(True)
        prev_row.addWidget(prev_lbl_title)
        prev_row.addWidget(self._preview_lbl, stretch=1)
        layout.addLayout(prev_row)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        # 編集モードなら既存値を反映
        if existing:
            self._name_edit.setText(existing.get("name", ""))
            gid = existing.get("group_id")
            idx = self._grp_combo.findData(gid)
            if idx >= 0:
                self._grp_combo.setCurrentIndex(idx)
            vj = existing.get("value_json")
            if vj:
                try:
                    self._editor.set_rv_data(json.loads(vj))
                except Exception:
                    pass

    def _update_preview(self) -> None:
        rv = self._editor.get_rv_data()
        if rv is None:
            text = self._editor.get_text()
            if text:
                try:
                    import serializers
                    rv = serializers.serialize(ast.literal_eval(text))
                except Exception:
                    self._preview_lbl.setText("—")
                    return
            else:
                self._preview_lbl.setText("—")
                return
        self._preview_lbl.setText(_type_summary(rv) or _short_label(rv))

    def _on_ok(self) -> None:
        name = self._name_edit.text().strip()
        if not name:
            self._err_lbl.setText("名前を入力してください")
            self._name_edit.setFocus()
            return

        rv = self._editor.get_rv_data()
        if rv is None:
            self._err_lbl.setText("値を入力してください")
            return

        self._result = {
            "name":       name,
            "value_json": json.dumps(rv, ensure_ascii=False),
            "group_id":   self._grp_combo.currentData(),
        }
        self.accept()

    def result_data(self) -> dict | None:
        return self._result


# ---------------------------------------------------------------------------
# _GroupEditDialog — グループ名入力ダイアログ
# ---------------------------------------------------------------------------
class _GroupEditDialog(QDialog):
    def __init__(self, existing_name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("グループを編集" if existing_name else "グループを追加")
        self.setMinimumWidth(320)
        self.setStyleSheet(BASE_STYLE)
        self._result: str | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(QLabel("グループ名:"))
        self._edit = QLineEdit(existing_name)
        row.addWidget(self._edit)
        layout.addLayout(row)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_ok(self) -> None:
        name = self._edit.text().strip()
        if not name:
            return
        self._result = name
        self.accept()

    def result_name(self) -> str | None:
        return self._result


# ---------------------------------------------------------------------------
# ConstantsDialog — メインダイアログ
# ---------------------------------------------------------------------------
_KIND_GROUP = "group"
_KIND_CONST = "const"


class ConstantsDialog(QDialog):
    def __init__(self, history_manager=None, python_exe: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("定数")
        self.resize(820, 560)
        self.setStyleSheet(BASE_STYLE)

        self._hm         = history_manager
        self._python_exe = python_exe

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background:{SEL}; width:1px; }}"
        )

        # ── 左ペイン: ツールバー + ツリー ────────────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(4)

        btn_row = QHBoxLayout()
        self._add_grp_btn  = QPushButton("+ グループ")
        self._add_btn      = QPushButton("+ 定数")
        self._edit_btn     = QPushButton("編集")
        self._del_btn      = QPushButton("削除")
        self._up_btn       = QPushButton("↑")
        self._down_btn     = QPushButton("↓")
        for b in (self._edit_btn, self._del_btn, self._up_btn, self._down_btn):
            b.setEnabled(False)
        for b in (self._add_grp_btn, self._add_btn, self._edit_btn, self._del_btn,
                  self._up_btn, self._down_btn):
            b.setFixedHeight(26)
            btn_row.addWidget(b)
        left_layout.addLayout(btn_row)

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setStyleSheet(
            f"QTreeWidget {{ background:{BG2}; border:none; outline:none; }}"
            f"QTreeWidget::item {{ padding:3px 4px; }}"
            f"QTreeWidget::item:selected {{ background:{SEL}; color:{FG}; }}"
            f"QTreeWidget::item:hover:!selected {{ background:{BG}; }}"
        )
        self._tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        left_layout.addWidget(self._tree, stretch=1)

        # ── 右ペイン: プレビュー ─────────────────────────────────────────
        self._preview_wrap = QWidget()
        self._preview_wrap.setStyleSheet(f"background:{BG};")
        self._preview_layout = QVBoxLayout(self._preview_wrap)
        self._preview_layout.setContentsMargins(0, 0, 0, 0)
        self._placeholder = QLabel("← 定数を選択してプレビュー")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet(f"color:{FG2}; padding:8px;")
        self._preview_layout.addWidget(self._placeholder)
        self._current_preview: QWidget | None = None

        splitter.addWidget(left)
        splitter.addWidget(self._preview_wrap)
        splitter.setSizes([280, 520])
        root.addWidget(splitter, stretch=1)

        close_btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_btns.rejected.connect(self.reject)
        root.addWidget(close_btns)

        # シグナル接続
        self._add_grp_btn.clicked.connect(self._on_add_group)
        self._add_btn.clicked.connect(self._on_add_const)
        self._edit_btn.clicked.connect(self._on_edit)
        self._del_btn.clicked.connect(self._on_delete)
        self._up_btn.clicked.connect(self._on_move_up)
        self._down_btn.clicked.connect(self._on_move_down)
        self._tree.itemSelectionChanged.connect(self._on_selection_changed)
        self._tree.itemDoubleClicked.connect(lambda item, _: self._on_edit())

        self._rebuild_tree()

    # ------------------------------------------------------------------
    def _rebuild_tree(self, reselect_kind: str | None = None, reselect_id: int | None = None) -> None:
        self._tree.clear()
        groups    = constants_db.get_groups()
        all_consts = constants_db.get_all_constants()

        target_item = None

        # グループ化された定数
        for g in groups:
            grp_item = QTreeWidgetItem([g["name"]])
            grp_item.setData(0, Qt.ItemDataRole.UserRole, {"kind": _KIND_GROUP, "id": g["id"]})
            grp_item.setForeground(0, QColor(ACCENT))
            font = grp_item.font(0)
            font.setBold(True)
            grp_item.setFont(0, font)
            for c in all_consts:
                if c["group_id"] == g["id"]:
                    ci = self._make_const_item(c)
                    grp_item.addChild(ci)
                    if reselect_kind == _KIND_CONST and reselect_id == c["id"]:
                        target_item = ci
            self._tree.addTopLevelItem(grp_item)
            grp_item.setExpanded(True)
            if reselect_kind == _KIND_GROUP and reselect_id == g["id"]:
                target_item = grp_item

        # 未分類定数
        ungrouped = [c for c in all_consts if c["group_id"] is None]
        if ungrouped:
            ug_item = QTreeWidgetItem(["(未分類)"])
            ug_item.setData(0, Qt.ItemDataRole.UserRole, {"kind": _KIND_GROUP, "id": None})
            ug_item.setForeground(0, QColor(FG2))
            for c in ungrouped:
                ci = self._make_const_item(c)
                ug_item.addChild(ci)
                if reselect_kind == _KIND_CONST and reselect_id == c["id"]:
                    target_item = ci
            self._tree.addTopLevelItem(ug_item)
            ug_item.setExpanded(True)

        if target_item:
            self._tree.setCurrentItem(target_item)

    def _make_const_item(self, c: dict) -> QTreeWidgetItem:
        label = c["name"]
        vj = c.get("value_json")
        if vj:
            try:
                rv = json.loads(vj)
                label += f"  {_short_label(rv, max_len=50)}"
            except Exception:
                pass
        item = QTreeWidgetItem([label])
        item.setData(0, Qt.ItemDataRole.UserRole, {"kind": _KIND_CONST, "id": c["id"], "record": c})
        return item

    def _on_selection_changed(self) -> None:
        items = self._tree.selectedItems()
        if not items:
            for b in (self._edit_btn, self._del_btn, self._up_btn, self._down_btn):
                b.setEnabled(False)
            self._set_preview(None)
            return

        data = items[0].data(0, Qt.ItemDataRole.UserRole)
        kind = data.get("kind") if data else None

        self._edit_btn.setEnabled(True)
        self._del_btn.setEnabled(True)

        # ↑/↓ の有効/無効: 未分類グループは移動不可
        can_move = not (kind == _KIND_GROUP and data.get("id") is None)
        self._up_btn.setEnabled(can_move)
        self._down_btn.setEnabled(can_move)

        if kind == _KIND_CONST:
            c = data["record"]
            vj = c.get("value_json")
            if vj:
                try:
                    rv = json.loads(vj)
                    self._set_preview(_make_preview_widget(rv))
                    return
                except Exception:
                    pass
        self._set_preview(None)

    def _set_preview(self, w: QWidget | None) -> None:
        if self._current_preview is not None:
            self._preview_layout.removeWidget(self._current_preview)
            self._current_preview.deleteLater()
            self._current_preview = None
        if w is None:
            self._placeholder.setVisible(True)
        else:
            self._placeholder.setVisible(False)
            self._preview_layout.addWidget(w)
            self._current_preview = w

    # ------------------------------------------------------------------
    def _on_add_group(self) -> None:
        dlg = _GroupEditDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_name():
            try:
                g = constants_db.add_group(dlg.result_name())
                self._rebuild_tree(_KIND_GROUP, g["id"])
            except Exception as e:
                QMessageBox.warning(self, "エラー", f"グループの追加に失敗しました: {e}")

    def _on_add_const(self) -> None:
        groups = constants_db.get_groups()
        # 現在グループが選択されていれば、そのグループをデフォルトにする
        preselect_gid = None
        items = self._tree.selectedItems()
        if items:
            d = items[0].data(0, Qt.ItemDataRole.UserRole)
            if d and d.get("kind") == _KIND_GROUP:
                preselect_gid = d.get("id")
            elif d and d.get("kind") == _KIND_CONST:
                preselect_gid = d["record"].get("group_id")

        dlg = _ConstantEditDialog(groups, self._hm, self._python_exe, parent=self)
        # 選択グループをプリセット
        if preselect_gid is not None:
            idx = dlg._grp_combo.findData(preselect_gid)
            if idx >= 0:
                dlg._grp_combo.setCurrentIndex(idx)

        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_data():
            d = dlg.result_data()
            c = constants_db.add_constant(d["name"], d["value_json"], d["group_id"])
            self._rebuild_tree(_KIND_CONST, c["id"])

    def _on_edit(self) -> None:
        items = self._tree.selectedItems()
        if not items:
            return
        data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind = data.get("kind")

        if kind == _KIND_GROUP:
            gid = data.get("id")
            if gid is None:
                return   # 未分類は編集不可
            # グループ名の編集
            groups = constants_db.get_groups()
            current_name = next((g["name"] for g in groups if g["id"] == gid), "")
            dlg = _GroupEditDialog(current_name, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_name():
                try:
                    constants_db.update_group(gid, dlg.result_name())
                    self._rebuild_tree(_KIND_GROUP, gid)
                except Exception as e:
                    QMessageBox.warning(self, "エラー", f"グループの更新に失敗しました: {e}")

        elif kind == _KIND_CONST:
            c = data["record"]
            groups = constants_db.get_groups()
            dlg = _ConstantEditDialog(groups, self._hm, self._python_exe, existing=c, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_data():
                d = dlg.result_data()
                constants_db.update_constant(c["id"], d["name"], d["value_json"], d["group_id"])
                self._rebuild_tree(_KIND_CONST, c["id"])

    def _on_delete(self) -> None:
        items = self._tree.selectedItems()
        if not items:
            return
        data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind = data.get("kind")

        if kind == _KIND_GROUP:
            gid = data.get("id")
            if gid is None:
                return
            name = items[0].text(0)
            child_count = items[0].childCount()
            msg = f"グループ「{name}」を削除しますか？"
            if child_count:
                msg += f"\n(所属する {child_count} 件の定数は未分類になります)"
            reply = QMessageBox.question(
                self, "グループを削除", msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                constants_db.delete_group(gid)
                constants_db.vacuum()
                self._rebuild_tree()

        elif kind == _KIND_CONST:
            c = data["record"]
            reply = QMessageBox.question(
                self, "定数を削除",
                f"定数「{c['name']}」を削除しますか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                constants_db.delete_constant(c["id"])
                constants_db.vacuum()
                self._rebuild_tree()

    # ------------------------------------------------------------------
    def _on_move_up(self) -> None:
        self._move(delta=-1)

    def _on_move_down(self) -> None:
        self._move(delta=+1)

    def _move(self, delta: int) -> None:
        items = self._tree.selectedItems()
        if not items:
            return
        item = items[0]
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind = data.get("kind")

        if kind == _KIND_GROUP:
            gid = data.get("id")
            if gid is None:
                return
            groups = constants_db.get_groups()
            ids = [g["id"] for g in groups]
            idx = ids.index(gid)
            new_idx = idx + delta
            if not (0 <= new_idx < len(ids)):
                return
            ids[idx], ids[new_idx] = ids[new_idx], ids[idx]
            constants_db.reorder_groups(ids)
            self._rebuild_tree(_KIND_GROUP, gid)

        elif kind == _KIND_CONST:
            c = data["record"]
            siblings = constants_db.get_constants_in_group(c["group_id"])
            ids = [s["id"] for s in siblings]
            idx = ids.index(c["id"])
            new_idx = idx + delta
            if not (0 <= new_idx < len(ids)):
                return
            ids[idx], ids[new_idx] = ids[new_idx], ids[idx]
            constants_db.reorder_constants(ids)
            self._rebuild_tree(_KIND_CONST, c["id"])
