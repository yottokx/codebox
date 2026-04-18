"""
汎用ウィジェット群:
  FlowLayout / FlowWidget — 折り返しレイアウト
  TagChip                 — タグ表示チップ
  TagFilterWidget         — タグ絞り込み入力
  PanelToggleStrip        — 左右ペイン境界（クリック開閉・ドラッグリサイズ）
"""
from PySide6.QtCore import Qt, QSize, QRect, QEvent, Signal, QTimer
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QToolButton,
    QVBoxLayout, QHBoxLayout, QFrame, QLayout, QSizePolicy,
)
from .theme import BG2, FG, FG2, SEL, ACCENT, DANGER
from data import POPULAR_TAGS, tag_color


# ---------------------------------------------------------------------------
# FlowLayout
# ---------------------------------------------------------------------------
class FlowLayout(QLayout):
    def __init__(self, spacing: int = 4, parent=None):
        super().__init__(parent)
        self._spacing = spacing
        self._items: list = []

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return QSize(
            size.width()  + m.left() + m.right(),
            size.height() + m.top()  + m.bottom(),
        )

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        x = rect.x() + m.left()
        y = rect.y() + m.top()
        row_h = 0
        right_limit = rect.right() - m.right()

        for item in self._items:
            w = item.sizeHint()
            if x + w.width() > right_limit and x > rect.x() + m.left():
                x = rect.x() + m.left()
                y += row_h + self._spacing
                row_h = 0
            if not test_only:
                item.setGeometry(QRect(x, y, w.width(), w.height()))
            x += w.width() + self._spacing
            row_h = max(row_h, w.height())

        return y + row_h - rect.y() + m.bottom()


# ---------------------------------------------------------------------------
# FlowWidget
# ---------------------------------------------------------------------------
class FlowWidget(QWidget):
    """コンテンツ量に合わせて高さを自動調整する FlowLayout ウィジェット。"""

    def __init__(self, spacing: int = 4, max_rows: int | None = None, parent=None):
        super().__init__(parent)
        self._flow = FlowLayout(spacing)
        self._flow.setContentsMargins(0, 0, 0, 0)
        self._max_rows = max_rows
        self._need_height_update = True
        self.setLayout(self._flow)
        self.setStyleSheet("background:transparent;")

    def add_widget(self, w: QWidget):
        self._flow.addWidget(w)
        w.show()
        self._invalidate()

    def clear_widgets(self):
        while self._flow.count():
            item = self._flow.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._invalidate()

    def showEvent(self, event):
        super().showEvent(event)
        self._invalidate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._invalidate()

    def paintEvent(self, event):
        if self._need_height_update:
            self._need_height_update = False
            self._apply_height()
        super().paintEvent(event)

    def _invalidate(self):
        self._need_height_update = True
        self.update()

    def _row_cap(self) -> int | None:
        if self._max_rows is None:
            return None
        row_h = 20
        for i in range(self._flow.count()):
            item = self._flow.itemAt(i)
            if item and item.widget():
                row_h = item.sizeHint().height()
                break
        return row_h * self._max_rows + self._flow._spacing * (self._max_rows - 1)

    def _apply_height(self):
        w = self.width()
        if w <= 0:
            self._need_height_update = True
            return
        h = self._flow.heightForWidth(w)
        cap = self._row_cap()
        if cap is not None:
            h = min(h, cap)
        h = max(h, 1)
        if self.maximumHeight() != h:
            self.setFixedHeight(h)
            self.updateGeometry()
            p = self.parentWidget()
            if p:
                p.updateGeometry()
                if p.layout():
                    p.layout().activate()


# ---------------------------------------------------------------------------
# TagChip
# ---------------------------------------------------------------------------
class TagChip(QLabel):
    clicked = Signal(str)

    def __init__(self, tag: str, clickable: bool = False, parent=None):
        super().__init__(tag, parent)
        self._tag = tag
        self._clickable = clickable
        color = tag_color(tag)
        self.setStyleSheet(
            f"background:transparent; color:{color}; border:1px solid {color};"
            f" border-radius:10px; padding:1px 8px; font-size:8pt;"
        )
        self.setFixedHeight(20)
        if clickable:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.setToolTip(f"「{tag}」でフィルタ")

    def mousePressEvent(self, event):
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._tag)
        super().mousePressEvent(event)


# ---------------------------------------------------------------------------
# TagFilterWidget
# ---------------------------------------------------------------------------
class TagFilterWidget(QWidget):
    tags_changed = Signal(list)

    def __init__(
        self,
        popular: list[str] | None = None,
        show_popular: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self._tags: list[str] = []
        self._popular = popular if popular is not None else POPULAR_TAGS

        sp = self.sizePolicy()
        sp.setVerticalPolicy(QSizePolicy.Policy.Maximum)
        self.setSizePolicy(sp)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self._input = QLineEdit()
        self._input.setPlaceholderText("タグを入力… (カンマまたはEnterで確定)")
        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._commit)
        root.addWidget(self._input)

        self._chips_widget = FlowWidget(spacing=4)
        self._chips_widget.setVisible(False)
        root.addWidget(self._chips_widget)

        if show_popular and self._popular:
            # _pop_widget を作成するが root には追加しない。
            # 呼び出し側が popular_layout() で取得して外部の適切な位置に配置する。
            self._pop_widget = FlowWidget(spacing=4, max_rows=2)
            for tag in self._popular:
                self._pop_widget.add_widget(self._make_pop_btn(tag))
        else:
            self._pop_widget = None

    def popular_layout(self) -> "QHBoxLayout | None":
        """よく使うタグ行 (ラベル + タグボタン群) を返す。
        呼び出し側がこのレイアウトを親ウィジェットの任意の位置に addLayout する。
        _pop_widget はひとつの親にしか属せないため、一度だけ呼び出すこと。
        """
        if self._pop_widget is None:
            return None
        row = QHBoxLayout()
        row.setSpacing(4)
        row.setContentsMargins(0, 0, 0, 0)
        pop_lbl = QLabel("よく使うタグ:")
        pop_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        pop_lbl.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        row.addWidget(pop_lbl, alignment=Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._pop_widget)
        return row

    def _make_pop_btn(self, tag: str) -> QToolButton:
        color = tag_color(tag)
        btn = QToolButton()
        btn.setText(f"+ {tag}")
        btn.setStyleSheet(
            f"QToolButton {{ background:transparent; color:{color};"
            f" border:1px dashed {color}88; border-radius:10px;"
            f" padding:1px 7px; font-size:8pt; }}"
            f"QToolButton:hover {{ background:{color}22; border-color:{color}; }}"
        )
        btn.setFixedHeight(20)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.clicked.connect(lambda _, t=tag: self._add_tag(t))
        return btn

    def _on_text_changed(self, text: str):
        if "," in text:
            parts = [p.strip() for p in text.split(",")]
            for p in parts[:-1]:
                if p:
                    self._add_tag(p)
            self._input.blockSignals(True)
            self._input.setText(parts[-1])
            self._input.blockSignals(False)

    def _commit(self):
        text = self._input.text().strip().rstrip(",")
        if text:
            self._add_tag(text)
        self._input.clear()

    def _add_tag(self, tag: str):
        tag = tag.strip()
        if tag and tag not in self._tags:
            self._tags.append(tag)
            self._input.clear()
            self._rebuild_chips()
            self.tags_changed.emit(self._tags)

    def _remove_tag(self, tag: str):
        if tag in self._tags:
            self._tags.remove(tag)
            self._rebuild_chips()
            self.tags_changed.emit(self._tags)

    def _rebuild_chips(self):
        self._chips_widget.clear_widgets()
        for tag in self._tags:
            wrap = QWidget()
            wrap.setStyleSheet("background:transparent;")
            row = QHBoxLayout(wrap)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(1)
            chip = TagChip(tag)
            rm = QToolButton()
            rm.setText("×")
            rm.setFixedSize(14, 14)
            rm.setStyleSheet(
                f"QToolButton {{ color:{FG2}; border:none; font-size:8pt;"
                f" padding:0; background:transparent; }}"
                f"QToolButton:hover {{ color:{DANGER}; }}"
            )
            rm.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            rm.clicked.connect(lambda _, t=tag: self._remove_tag(t))
            row.addWidget(chip)
            row.addWidget(rm)
            self._chips_widget.add_widget(wrap)
        self._chips_widget.setVisible(len(self._tags) > 0)

    def tags(self) -> list[str]:
        return list(self._tags)

    def set_tags(self, tags: list[str]) -> None:
        """タグをプログラム的にセットする（既存タグを置き換える）。"""
        self._tags = []
        self._input.clear()
        for tag in tags:
            tag = tag.strip()
            if tag and tag not in self._tags:
                self._tags.append(tag)
        self._rebuild_chips()


# ---------------------------------------------------------------------------
# InlineTagInput — タグチップを入力欄内にインライン表示するウィジェット
# ---------------------------------------------------------------------------
class InlineTagInput(QWidget):
    """選択タグのチップと QLineEdit を 1 つのボックス内に並べるタグフィルタ。
    TagFilterWidget と同じ外部 API (tags / set_tags / tags_changed / popular_layout /_add_tag)。
    """
    tags_changed = Signal(list)

    def __init__(self, popular=None, show_popular: bool = True, parent=None):
        super().__init__(parent)
        self._tags: list[str] = []
        self._popular = popular if popular is not None else POPULAR_TAGS

        sp = self.sizePolicy()
        sp.setVerticalPolicy(QSizePolicy.Policy.Maximum)
        self.setSizePolicy(sp)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # ── 入力ボックス（フレーム + FlowLayout）────────────────────────────
        self._frame = QFrame()
        self._frame.setObjectName("InlineTagFrame")
        self._frame.setStyleSheet(
            f"QFrame#InlineTagFrame {{ background:{BG2}; border:1px solid {SEL};"
            f" border-radius:4px; }}"
        )
        self._flow = FlowLayout(spacing=3)
        self._flow.setContentsMargins(4, 3, 4, 3)
        self._frame.setLayout(self._flow)
        root.addWidget(self._frame)

        # テキスト入力（常にフローの末尾）
        self._input = QLineEdit()
        self._input.setStyleSheet("background:transparent; border:none; padding:1px 2px;")
        self._input.setPlaceholderText("タグを入力… (Enter / カンマで確定)")
        self._input.setMinimumWidth(120)
        self._input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._commit)
        self._input.installEventFilter(self)

        # popular widget（外部配置用）
        if show_popular and self._popular:
            self._pop_widget = FlowWidget(spacing=4, max_rows=2)
            for tag in self._popular:
                self._pop_widget.add_widget(self._make_pop_btn(tag))
        else:
            self._pop_widget = None

        self._rebuild()

    # ------------------------------------------------------------------
    # Public API (TagFilterWidget 互換)
    # ------------------------------------------------------------------
    def popular_layout(self) -> "QHBoxLayout | None":
        if self._pop_widget is None:
            return None
        row = QHBoxLayout()
        row.setSpacing(4)
        row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("よく使うタグ:")
        lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        lbl.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        row.addWidget(lbl, alignment=Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._pop_widget)
        return row

    def tags(self) -> list[str]:
        return list(self._tags)

    def set_tags(self, tags: list[str]) -> None:
        self._tags = []
        self._input.clear()
        for tag in tags:
            tag = tag.strip()
            if tag and tag not in self._tags:
                self._tags.append(tag)
        self._rebuild()

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        self._input.setFocus()
        super().mousePressEvent(event)

    def eventFilter(self, obj, event):
        if obj is self._input:
            t = event.type()
            if t == QEvent.Type.FocusIn:
                self._frame.setStyleSheet(
                    f"QFrame#InlineTagFrame {{ background:{BG2};"
                    f" border:1px solid {ACCENT}; border-radius:4px; }}"
                )
            elif t == QEvent.Type.FocusOut:
                self._frame.setStyleSheet(
                    f"QFrame#InlineTagFrame {{ background:{BG2};"
                    f" border:1px solid {SEL}; border-radius:4px; }}"
                )
            elif t == QEvent.Type.KeyPress:
                # Backspace で末尾タグを削除
                if (event.key() == Qt.Key.Key_Backspace
                        and not self._input.text() and self._tags):
                    self._remove_tag(self._tags[-1])
                    return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._update_height()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _make_pop_btn(self, tag: str) -> QToolButton:
        color = tag_color(tag)
        btn = QToolButton()
        btn.setText(f"+ {tag}")
        btn.setStyleSheet(
            f"QToolButton {{ background:transparent; color:{color};"
            f" border:1px dashed {color}88; border-radius:10px;"
            f" padding:1px 7px; font-size:8pt; }}"
            f"QToolButton:hover {{ background:{color}22; border-color:{color}; }}"
        )
        btn.setFixedHeight(20)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.clicked.connect(lambda _, t=tag: self._add_tag(t))
        return btn

    def _on_text_changed(self, text: str):
        if "," in text:
            parts = [p.strip() for p in text.split(",")]
            for p in parts[:-1]:
                if p:
                    self._add_tag(p)
            self._input.blockSignals(True)
            self._input.setText(parts[-1])
            self._input.blockSignals(False)

    def _commit(self):
        text = self._input.text().strip().rstrip(",")
        if text:
            self._add_tag(text)
        self._input.clear()

    def _add_tag(self, tag: str):
        tag = tag.strip()
        if tag and tag not in self._tags:
            self._tags.append(tag)
            self._input.clear()
            self._rebuild()
            self.tags_changed.emit(self._tags)

    def _remove_tag(self, tag: str):
        if tag in self._tags:
            self._tags.remove(tag)
            self._rebuild()
            # レイアウト・deleteLater 処理が完了した後にフォーカスとキャレットを設定
            QTimer.singleShot(0, self._focus_input_head)
            self.tags_changed.emit(self._tags)

    def _rebuild(self):
        # 入力フィールドをフローから退避（削除しない）
        for i in range(self._flow.count() - 1, -1, -1):
            item = self._flow.itemAt(i)
            if item and item.widget() is self._input:
                self._flow.takeAt(i)
                break

        # 既存チップをすべて削除
        while self._flow.count():
            item = self._flow.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        # タグチップを追加
        for tag in self._tags:
            wrap = QWidget()
            wrap.setStyleSheet("background:transparent;")
            hbox = QHBoxLayout(wrap)
            hbox.setContentsMargins(0, 0, 0, 0)
            hbox.setSpacing(1)
            chip = TagChip(tag)
            rm = QToolButton()
            rm.setText("×")
            rm.setFixedSize(14, 14)
            rm.setStyleSheet(
                f"QToolButton {{ color:{FG2}; border:none; font-size:8pt;"
                f" padding:0; background:transparent; }}"
                f"QToolButton:hover {{ color:{DANGER}; }}"
            )
            rm.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            rm.clicked.connect(lambda _, t=tag: self._remove_tag(t))
            hbox.addWidget(chip)
            hbox.addWidget(rm)
            self._flow.addWidget(wrap)

        # 入力フィールドを末尾に再追加
        self._flow.addWidget(self._input)
        self._input.show()
        self._update_height()

    def _focus_input_head(self):
        """フォーカスを一度外してから再設定し、キャレットを先頭へ移動する。"""
        self._input.clearFocus()
        QTimer.singleShot(0, self._refocus_input_head)

    def _refocus_input_head(self):
        self._input.setFocus()
        self._input.setCursorPosition(0)

    def _update_height(self):
        w = self._frame.width()
        if w <= 0:
            QTimer.singleShot(0, self._update_height)
            return
        h = self._flow.heightForWidth(w)
        h = max(h, 28)
        self._frame.setFixedHeight(h)
        self.updateGeometry()
        p = self.parentWidget()
        if p:
            p.updateGeometry()
            if p.layout():
                p.layout().activate()


# ---------------------------------------------------------------------------
# PanelToggleStrip — 左右ペイン境界（クリック開閉・ドラッグリサイズ）
# ---------------------------------------------------------------------------
class PanelToggleStrip(QFrame):
    clicked      = Signal()
    drag_started = Signal()
    drag_moved   = Signal(int)   # グローバル座標での累積 delta_x
    drag_done    = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(16)
        self._drag_enabled = True
        self.setCursor(QCursor(Qt.CursorShape.SplitHCursor))
        self.setStyleSheet(
            f"QFrame {{ background:{BG2}; border-left:1px solid {SEL};"
            f" border-right:1px solid {SEL}; }}"
            f"QFrame:hover {{ background:{SEL}; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._icon = QLabel("◀")
        self._icon.setStyleSheet(f"color:{FG2}; font-size:9pt; background:transparent;")
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addStretch()
        lay.addWidget(self._icon)
        lay.addStretch()

        self._press_pos = None
        self._dragging  = False

    def set_expanded(self, expanded: bool):
        self._icon.setText("◀" if expanded else "▶")
        self._drag_enabled = expanded
        self.setCursor(QCursor(
            Qt.CursorShape.SplitHCursor if expanded else Qt.CursorShape.PointingHandCursor
        ))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._dragging  = False

    def mouseMoveEvent(self, event):
        if self._press_pos is None or not self._drag_enabled:
            return
        diff = event.globalPosition().toPoint() - self._press_pos
        if not self._dragging and abs(diff.x()) + abs(diff.y()) > 4:
            self._dragging = True
            self.drag_started.emit()
        if self._dragging:
            self.drag_moved.emit(diff.x())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self.drag_done.emit()
            else:
                self.clicked.emit()
        self._press_pos = None
        self._dragging  = False
