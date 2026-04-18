"""
DataFrame 取り込みダイアログ。

  _DataFrameImportDialog — ヘッダー行/列・取り込み行/列を対話的に指定して
                           DataFrame を構築するダイアログ
  _read_clipboard_raw()  — クリップボードをタブ/CSV 区切りで raw 読み込み
  _read_csv_raw()        — CSV ファイルを raw 読み込み
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QDialogButtonBox,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .theme import BG, BG2, FG, FG2, SEL, ACCENT, DANGER, BASE_STYLE


# ---------------------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------------------

def _col_letter(n: int) -> str:
    """0 ベースの列番号 → Excel スタイルの列名 (A, B, ..., Z, AA, ...)。"""
    result = ""
    n += 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        result = chr(65 + r) + result
    return result


def _parse_row_range(text: str, max_row: int) -> set[int]:
    """'1-5, 8, 12-16' → {1,2,3,4,5,8,12,13,14,15,16}  (1 ベース)。"""
    result: set[int] = set()
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            result.update(range(min(a, b), max(a, b) + 1))
        elif part.isdigit():
            result.add(int(part))
    return {r for r in result if 1 <= r <= max_row}


def _rows_to_range_text(rows: set[int]) -> str:
    """行番号セット → '1-5, 8, 12-16' 形式の文字列。"""
    if not rows:
        return ""
    sorted_rows = sorted(rows)
    parts: list[str] = []
    start = end = sorted_rows[0]
    for r in sorted_rows[1:]:
        if r == end + 1:
            end = r
        else:
            parts.append(str(start) if start == end else f"{start}-{end}")
            start = end = r
    parts.append(str(start) if start == end else f"{start}-{end}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# raw データ読み込み
# ---------------------------------------------------------------------------

def _read_clipboard_raw() -> list[list[str]]:
    """クリップボードのテキストをタブ区切り (Excel 等) またはカンマ区切りでパースする。"""
    text = QApplication.clipboard().text()
    if not text:
        return []
    # タブ区切りを試みる
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    # 全行が1列のみなら CSV として再試行
    if rows and all(len(r) <= 1 for r in rows if r):
        rows = list(csv.reader(io.StringIO(text)))
    return rows


def _read_csv_raw(path: str) -> list[list[str]]:
    """CSV ファイルを読んで list[list[str]] を返す。
    chardet で文字コードを自動検出し、失敗時は UTF-8 (エラー置換) にフォールバックする。
    """
    raw_bytes = Path(path).read_bytes()

    # chardet で自動検出
    detected_enc: str | None = None
    try:
        import chardet
        result = chardet.detect(raw_bytes)
        if result and result.get("confidence", 0) >= 0.5:
            detected_enc = result["encoding"]
    except ImportError:
        pass

    # 試みるエンコードリスト: 自動検出結果を先頭に、定番を後続に
    candidates: list[str] = []
    if detected_enc:
        candidates.append(detected_enc)
    for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis", "latin-1"):
        if enc.lower() not in [c.lower() for c in candidates]:
            candidates.append(enc)

    for enc in candidates:
        try:
            text = raw_bytes.decode(enc)
            # UTF-8-BOM (BOM 付き UTF-8) は decode("utf-8-sig") で BOM を除去できるが、
            # chardet が "UTF-8-SIG" を返す場合もあるため正規化しておく
            return list(csv.reader(io.StringIO(text)))
        except (UnicodeDecodeError, LookupError):
            continue

    # 最終フォールバック
    text = raw_bytes.decode("utf-8", errors="replace")
    return list(csv.reader(io.StringIO(text)))


# ---------------------------------------------------------------------------
# カスタム垂直ヘッダー (Shift / Ctrl クリック対応)
# ---------------------------------------------------------------------------

class _VHeaderView(QHeaderView):
    """Shift / Ctrl + クリックに対応した垂直ヘッダービュー。"""

    section_pressed = Signal(int, bool, bool)   # (row, shift, ctrl)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.setSectionsClickable(True)
        self.setDefaultSectionSize(22)

    def mousePressEvent(self, event) -> None:
        idx = self.logicalIndexAt(event.position().toPoint())
        if idx >= 0:
            mods  = event.modifiers()
            shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            ctrl  = bool(mods & Qt.KeyboardModifier.ControlModifier)
            self.section_pressed.emit(idx, shift, ctrl)
        # super() を呼ばない → QTableWidget 標準の行選択を無効化


# ---------------------------------------------------------------------------
# DataFrame 取り込みダイアログ
# ---------------------------------------------------------------------------

class _DataFrameImportDialog(QDialog):
    """表データのヘッダー行/列・取り込み行/列を指定して DataFrame を構築するダイアログ。

    raw_data     : list[list[str]] — 全行・全列の文字列データ
    source_label : str             — タイトルバーに表示するソース名
    """

    # セル色
    _COL_SEL_ROW_BG = SEL          # チェックボックス行の背景
    _COL_INDEX_BG   = BG2          # インデックス列の背景
    _COL_ROW_NORMAL = BG2          # 通常データセル
    _COL_ROW_SEL    = None         # 選択行 (後で ACCENT から生成)

    def __init__(self, raw_data: list[list[str]], source_label: str = "", parent=None):
        super().__init__(parent)
        title = f"DataFrame の取り込み — {source_label}" if source_label else "DataFrame の取り込み"
        self.setWindowTitle(title)
        self.setMinimumSize(860, 600)
        self.setStyleSheet(BASE_STYLE)

        self._raw               = raw_data
        self._result_df         = None
        self._col_checks:       list[QCheckBox | None] = []  # None = インデックス列
        self._col_idxs:         list[int]              = []  # 表示列の raw インデックス
        self._index_col_local:  int | None             = None
        self._selected_rows:    set[int]               = set()   # 1 ベース (データ行のみ)
        self._last_row_clicked: int | None             = None
        self._block_range_sync: bool                   = False

        # 選択行ハイライト色
        sel_c = QColor(ACCENT)
        sel_c.setAlpha(70)
        self._sel_color = sel_c

        # ── メインレイアウト ──────────────────────────────────────────
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # ── 見出し指定 ──────────────────────────────────────────────
        hdr_grp    = QGroupBox("見出しの指定")
        hdr_layout = QHBoxLayout(hdr_grp)
        hdr_layout.setSpacing(16)

        max_rows = max(1, len(raw_data))
        max_cols = max(1, max((len(r) for r in raw_data), default=1))

        # 見出し行
        hdr_layout.addWidget(QLabel("見出し行:"))
        self._chk_hr = QCheckBox("なし")
        self._chk_hr.setChecked(False)
        hdr_layout.addWidget(self._chk_hr)
        self._spin_hr = QSpinBox()
        self._spin_hr.setRange(1, max_rows)
        self._spin_hr.setValue(1)
        self._spin_hr.setSuffix(" 行目")
        self._spin_hr.setFixedWidth(90)
        hdr_layout.addWidget(self._spin_hr)

        hdr_layout.addSpacing(32)

        # 見出し列
        hdr_layout.addWidget(QLabel("見出し列:"))
        self._chk_hc = QCheckBox("なし")
        self._chk_hc.setChecked(True)   # デフォルト = なし
        hdr_layout.addWidget(self._chk_hc)
        self._spin_hc = QSpinBox()
        self._spin_hc.setRange(1, max_cols)
        self._spin_hc.setValue(1)
        self._spin_hc.setSuffix(" 列目")
        self._spin_hc.setFixedWidth(90)
        self._spin_hc.setEnabled(False)
        hdr_layout.addWidget(self._spin_hc)
        hdr_layout.addStretch()

        root.addWidget(hdr_grp)

        # ── 列選択 ───────────────────────────────────────────────────
        col_grp    = QGroupBox("取り込む列の選択")
        col_layout = QHBoxLayout(col_grp)
        col_layout.addWidget(QLabel("チェックボックスで選択 /"))
        self._btn_col_all = QPushButton("全選択")
        self._btn_col_all.setFixedWidth(70)
        self._btn_col_all.clicked.connect(self._select_all_cols)
        self._btn_col_none = QPushButton("解除")
        self._btn_col_none.setFixedWidth(60)
        self._btn_col_none.clicked.connect(self._deselect_all_cols)
        col_layout.addWidget(self._btn_col_all)
        col_layout.addWidget(self._btn_col_none)
        col_layout.addStretch()
        root.addWidget(col_grp)

        # ── プレビューテーブル ──────────────────────────────────────
        self._table = QTableWidget()
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(False)
        self._table.setStyleSheet(
            f"QTableWidget {{ gridline-color: {SEL}; }}"
            f"QTableWidget::item {{ color: {FG}; padding: 1px 4px; }}"
        )

        # カスタム垂直ヘッダー
        self._vh = _VHeaderView(self._table)
        self._table.setVerticalHeader(self._vh)
        self._vh.section_pressed.connect(self._on_row_header_click)

        root.addWidget(self._table, stretch=1)

        # ── 行選択 ──────────────────────────────────────────────────
        row_grp    = QGroupBox("取り込む行の選択")
        row_layout = QHBoxLayout(row_grp)
        row_layout.addWidget(QLabel("行範囲:"))
        self._range_edit = QLineEdit()
        self._range_edit.setPlaceholderText("例: 1-5, 8, 12-16  （空欄 = 全行）")
        self._range_edit.textEdited.connect(self._on_range_edited)
        row_layout.addWidget(self._range_edit, stretch=1)
        btn_all = QPushButton("全選択")
        btn_all.setFixedWidth(70)
        btn_all.clicked.connect(self._select_all_rows)
        btn_none = QPushButton("解除")
        btn_none.setFixedWidth(60)
        btn_none.clicked.connect(self._deselect_all_rows)
        row_layout.addWidget(btn_all)
        row_layout.addWidget(btn_none)
        root.addWidget(row_grp)

        # ── エラーラベル + ボタン ─────────────────────────────────
        self._err_lbl = QLabel("")
        self._err_lbl.setStyleSheet(f"color:{DANGER}; font-size:9pt;")
        root.addWidget(self._err_lbl)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        # ── シグナル接続 ─────────────────────────────────────────
        self._chk_hr.toggled.connect(self._on_header_changed)
        self._spin_hr.valueChanged.connect(self._on_header_changed)
        self._chk_hc.toggled.connect(self._on_hc_toggled)
        self._spin_hc.valueChanged.connect(self._on_header_changed)

        # 初期描画
        self._rebuild_table()

    # ── 見出し指定変更 ───────────────────────────────────────────────

    def _on_hc_toggled(self, checked: bool) -> None:
        self._spin_hc.setEnabled(not checked)
        self._on_header_changed()

    def _on_header_changed(self) -> None:
        self._rebuild_table()

    def _hr_idx(self) -> int | None:
        """見出し行の 0 ベース raw 行インデックス。なし = None。"""
        return None if self._chk_hr.isChecked() else self._spin_hr.value() - 1

    def _hc_idx(self) -> int | None:
        """見出し列の 0 ベース raw 列インデックス。なし = None。"""
        return None if self._chk_hc.isChecked() else self._spin_hc.value() - 1

    # ── テーブル再構築 ───────────────────────────────────────────────

    def _rebuild_table(self) -> None:
        hr = self._hr_idx()
        hc = self._hc_idx()

        # 表示対象の raw データ行
        data_start   = (hr + 1) if hr is not None else 0
        raw_data_rows = self._raw[data_start:]

        # 表示対象の raw 列インデックス
        max_cols = max((len(r) for r in self._raw), default=0)
        if hc is not None:
            # 見出し列以降を表示 (見出し列自体をインデックス列として先頭に置く)
            self._col_idxs       = list(range(hc, max_cols))
            self._index_col_local = 0
        else:
            self._col_idxs        = list(range(max_cols))
            self._index_col_local = None

        # 列名 (水平ヘッダー用)
        if hr is not None:
            hdr_row = self._raw[hr] if hr < len(self._raw) else []
            col_names = [hdr_row[c] if c < len(hdr_row) else "" for c in self._col_idxs]
        else:
            col_names = [_col_letter(i) for i in range(len(self._col_idxs))]

        n_cols = len(self._col_idxs)
        n_data = len(raw_data_rows)

        # ── テーブル再構築 ──
        self._table.blockSignals(True)
        self._table.clearContents()
        self._table.setRowCount(n_data + 1)   # row 0 = チェックボックス行
        self._table.setColumnCount(n_cols)
        self._table.setHorizontalHeaderLabels(col_names)

        # 垂直ヘッダー: row0 = "列選択", row1〜 = 行番号
        v_labels = ["列選択"] + [str(i + 1) for i in range(n_data)]
        self._table.setVerticalHeaderLabels(v_labels)
        self._vh.setDefaultSectionSize(22)
        self._table.setRowHeight(0, 28)

        # ── チェックボックス行 (row 0) ──
        self._col_checks = []
        for c_local in range(n_cols):
            raw_c = self._col_idxs[c_local]
            if c_local == self._index_col_local:
                # インデックス列: チェックボックスなし、ラベル表示
                item = QTableWidgetItem("INDEX")
                item.setBackground(QColor(SEL))
                item.setForeground(QColor(FG2))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self._table.setItem(0, c_local, item)
                self._col_checks.append(None)
            else:
                chk = QCheckBox()
                chk.setChecked(True)
                wrapper = QWidget()
                wrapper.setStyleSheet(f"background: {self._COL_SEL_ROW_BG};")
                wl = QHBoxLayout(wrapper)
                wl.setContentsMargins(0, 0, 0, 0)
                wl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                wl.addWidget(chk)
                self._table.setCellWidget(0, c_local, wrapper)
                self._col_checks.append(chk)

        # ── データ行 ──
        self._data_rows_cache = raw_data_rows
        for r, row_data in enumerate(raw_data_rows):
            tbl_r = r + 1
            for c_local, raw_c in enumerate(self._col_idxs):
                text = row_data[raw_c] if raw_c < len(row_data) else ""
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if c_local == self._index_col_local:
                    item.setBackground(QColor(SEL))
                    item.setForeground(QColor(FG2))
                else:
                    item.setBackground(QColor(self._COL_ROW_NORMAL))
                self._table.setItem(tbl_r, c_local, item)

        self._table.blockSignals(False)

        # 行選択をリセット (全選択)
        self._selected_rows    = set(range(1, n_data + 1))
        self._last_row_clicked = None
        self._update_row_colors()
        self._sync_range_text()

    # ── 行選択 ──────────────────────────────────────────────────────

    def _on_row_header_click(self, tbl_row: int, shift: bool, ctrl: bool) -> None:
        if tbl_row == 0:   # チェックボックス行は無視
            return
        n_data = self._table.rowCount() - 1
        if tbl_row > n_data:
            return

        if shift and self._last_row_clicked is not None:
            lo = min(tbl_row, self._last_row_clicked)
            hi = max(tbl_row, self._last_row_clicked)
            self._selected_rows |= set(range(lo, hi + 1))
        elif ctrl:
            if tbl_row in self._selected_rows:
                self._selected_rows.discard(tbl_row)
            else:
                self._selected_rows.add(tbl_row)
        else:
            self._selected_rows = {tbl_row}

        self._last_row_clicked = tbl_row
        self._update_row_colors()
        self._sync_range_text()

    def _update_row_colors(self) -> None:
        n_data = self._table.rowCount() - 1
        for r in range(1, n_data + 1):
            is_sel = r in self._selected_rows
            for c_local in range(self._table.columnCount()):
                if c_local == self._index_col_local:
                    continue   # インデックス列の色は変えない
                item = self._table.item(r, c_local)
                if item:
                    item.setBackground(self._sel_color if is_sel else QColor(BG2))

    def _on_range_edited(self, text: str) -> None:
        if self._block_range_sync:
            return
        n_data = self._table.rowCount() - 1
        if text.strip():
            self._selected_rows = _parse_row_range(text, n_data)
        else:
            self._selected_rows = set(range(1, n_data + 1))
        self._last_row_clicked = None
        self._update_row_colors()

    def _sync_range_text(self) -> None:
        n_data  = self._table.rowCount() - 1
        all_rows = set(range(1, n_data + 1))
        self._block_range_sync = True
        self._range_edit.setText(
            "" if self._selected_rows == all_rows
            else _rows_to_range_text(self._selected_rows)
        )
        self._block_range_sync = False

    def _select_all_cols(self) -> None:
        for chk in self._col_checks:
            if chk is not None:
                chk.setChecked(True)

    def _deselect_all_cols(self) -> None:
        for chk in self._col_checks:
            if chk is not None:
                chk.setChecked(False)

    def _select_all_rows(self) -> None:
        n_data = self._table.rowCount() - 1
        self._selected_rows = set(range(1, n_data + 1))
        self._update_row_colors()
        self._sync_range_text()

    def _deselect_all_rows(self) -> None:
        self._selected_rows = set()
        self._update_row_colors()
        self._sync_range_text()

    # ── OK / DataFrame 構築 ─────────────────────────────────────────

    def _on_ok(self) -> None:
        if not self._selected_rows:
            self._err_lbl.setText("取り込む行が選択されていません。")
            return
        try:
            import pandas as pd
            self._result_df = self._build_dataframe(pd)
            self.accept()
        except Exception as e:
            self._err_lbl.setText(f"DataFrame の構築に失敗しました: {e}")

    def _build_dataframe(self, pd):
        hr = self._hr_idx()
        hc = self._hc_idx()

        # 列名
        if hr is not None:
            hdr_row  = self._raw[hr] if hr < len(self._raw) else []
            col_names = [hdr_row[c] if c < len(hdr_row) else "" for c in self._col_idxs]
        else:
            col_names = [_col_letter(i) for i in range(len(self._col_idxs))]

        # チェックがオンのデータ列 (インデックス列を除く)
        data_local_idxs = [
            i for i, chk in enumerate(self._col_checks)
            if chk is not None and chk.isChecked()
        ]
        final_col_names = [col_names[i] for i in data_local_idxs]
        final_raw_idxs  = [self._col_idxs[i] for i in data_local_idxs]

        # データ行の raw インデックスを解決
        data_start = (hr + 1) if hr is not None else 0
        n_data     = len(self._raw) - data_start
        sorted_sel = sorted(self._selected_rows)

        records    = []
        index_vals = [] if hc is not None else None

        for tbl_r in sorted_sel:
            raw_r = data_start + (tbl_r - 1)
            if raw_r >= len(self._raw):
                continue
            row = self._raw[raw_r]
            records.append([row[c] if c < len(row) else "" for c in final_raw_idxs])
            if hc is not None:
                index_vals.append(row[hc] if hc < len(row) else "")

        if hc is not None:
            # インデックス列の名前 (見出し行がある場合)
            idx_name = None
            if hr is not None:
                hdr_row = self._raw[hr] if hr < len(self._raw) else []
                idx_name = hdr_row[hc] if hc < len(hdr_row) else None
            df = pd.DataFrame(records, columns=final_col_names, index=index_vals)
            df.index.name = idx_name
        else:
            df = pd.DataFrame(records, columns=final_col_names)

        return df

    def result_dataframe(self):
        """OK で閉じた後に構築済み DataFrame を返す。キャンセル時は None。"""
        return self._result_df
