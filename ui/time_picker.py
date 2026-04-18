"""
アナログ時計ベースの時刻選択ウィジェット:
  _ClockFaceWidget   — 時計フェイス（時・分・秒をマウスで選択）
  _TimePickerWidget  — デジタル表示 + 時計フェイスの組み合わせウィジェット
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from .theme import BG, BG2, FG, FG2, ACCENT


# ---------------------------------------------------------------------------
# アナログ時計ピッカーウィジェット
# ---------------------------------------------------------------------------

class _ClockFaceWidget(QWidget):
    """時計フェイスで時(0-23)・分(0-59)・秒(0-59)をマウスで選択するウィジェット。

    時モード  : 外リング 0-11 / 内リング 12-23
    分・秒モード: 5刻みラベル + 全60ドット
    """

    value_changed  = Signal(int)   # 値が変わるたびに emit
    selection_done = Signal()      # マウスリリース時に emit

    MODE_HOUR   = "hour"
    MODE_MINUTE = "minute"
    MODE_SECOND = "second"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode     = self.MODE_HOUR
        self._value    = 0
        self._pressing = False
        self.setMinimumSize(220, 220)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    # ── public API ───────────────────────────────────────────────────
    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def set_value(self, v: int) -> None:
        self._value = v
        self.update()

    def value(self) -> int:
        return self._value

    # ── paint ────────────────────────────────────────────────────────
    def paintEvent(self, event):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h   = self.width(), self.height()
        cx, cy = w / 2, h / 2
        R      = min(w, h) / 2 - 8

        # 文字盤背景
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BG2))
        p.drawEllipse(int(cx - R), int(cy - R), int(2 * R), int(2 * R))

        if self._mode == self.MODE_HOUR:
            self._paint_hour(p, cx, cy, R)
        else:
            self._paint_minute(p, cx, cy, R)   # 分・秒とも同じ描画

        # 中心ドット
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT))
        p.drawEllipse(int(cx - 4), int(cy - 4), 8, 8)

    def _hand_angle_rad(self) -> float:
        import math
        if self._mode == self.MODE_HOUR:
            return math.radians((self._value % 12) / 12 * 360 - 90)
        return math.radians(self._value / 60 * 360 - 90)

    def _draw_hand(self, p: QPainter, cx: float, cy: float, length: float) -> None:
        import math
        a  = self._hand_angle_rad()
        ex = cx + length * math.cos(a)
        ey = cy + length * math.sin(a)
        p.setPen(QPen(QColor(ACCENT), 2))
        p.drawLine(int(cx), int(cy), int(ex), int(ey))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT))
        p.drawEllipse(int(ex - 10), int(ey - 10), 20, 20)

    def _paint_hour(self, p: QPainter, cx: float, cy: float, R: float) -> None:
        import math
        self._draw_hand(p, cx, cy, R * (0.55 if self._value >= 12 else 0.75))

        font = QFont()
        for i in range(12):
            angle = math.radians(i * 30 - 90)
            for r_ratio, h_val, dot_sz, fg, fsz in (
                (0.80, i,      22, FG,  9),   # 外リング 0-11
                (0.55, i + 12, 20, FG2, 8),   # 内リング 12-23
            ):
                rx = cx + R * r_ratio * math.cos(angle)
                ry = cy + R * r_ratio * math.sin(angle)
                selected = h_val == self._value
                font.setPointSize(fsz)
                p.setFont(font)
                if selected:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(ACCENT))
                    p.drawEllipse(int(rx - dot_sz // 2), int(ry - dot_sz // 2),
                                  dot_sz, dot_sz)
                    p.setPen(QColor(BG))
                else:
                    p.setPen(QColor(fg))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawText(
                    int(rx - dot_sz // 2), int(ry - dot_sz // 2),
                    dot_sz, dot_sz,
                    Qt.AlignmentFlag.AlignCenter, str(h_val),
                )

    def _paint_minute(self, p: QPainter, cx: float, cy: float, R: float) -> None:
        import math
        self._draw_hand(p, cx, cy, R * 0.78)

        font = QFont()
        font.setPointSize(9)
        p.setFont(font)

        for i in range(60):
            angle    = math.radians(i * 6 - 90)
            selected = i == self._value

            if i % 5 == 0:
                tr  = R * 0.80
                tx  = cx + tr * math.cos(angle)
                ty  = cy + tr * math.sin(angle)
                sz  = 22
                if selected:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(ACCENT))
                    p.drawEllipse(int(tx - sz // 2), int(ty - sz // 2), sz, sz)
                    p.setPen(QColor(BG))
                else:
                    p.setPen(QColor(FG))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawText(int(tx - sz // 2), int(ty - sz // 2), sz, sz,
                           Qt.AlignmentFlag.AlignCenter, str(i))
            else:
                dr = R * 0.85
                dx = cx + dr * math.cos(angle)
                dy = cy + dr * math.sin(angle)
                p.setPen(Qt.PenStyle.NoPen)
                if selected:
                    p.setBrush(QColor(ACCENT))
                    p.drawEllipse(int(dx - 5), int(dy - 5), 10, 10)
                else:
                    p.setBrush(QColor(FG2))
                    p.drawEllipse(int(dx - 2), int(dy - 2), 4, 4)

    # ── mouse ────────────────────────────────────────────────────────
    def mousePressEvent(self, event) -> None:
        self._pressing = True
        self._update_from_pos(event.position())

    def mouseMoveEvent(self, event) -> None:
        if self._pressing:
            self._update_from_pos(event.position())

    def mouseReleaseEvent(self, event) -> None:
        self._pressing = False
        self.selection_done.emit()

    def _update_from_pos(self, pos) -> None:
        import math
        cx, cy = self.width() / 2, self.height() / 2
        dx, dy = pos.x() - cx, pos.y() - cy
        dist   = math.sqrt(dx * dx + dy * dy)
        angle  = (math.degrees(math.atan2(dy, dx)) + 90) % 360
        R      = min(self.width(), self.height()) / 2 - 8

        if self._mode == self.MODE_HOUR:
            raw = round(angle / 30) % 12
            self._value = raw + 12 if dist < R * 0.65 else raw  # 内=12-23 / 外=0-11
        else:  # minute / second
            self._value = round(angle / 6) % 60

        self.update()
        self.value_changed.emit(self._value)


class _TimePickerWidget(QWidget):
    """デジタル表示 + アナログ時計フェイスで時刻(時・分・秒)を選択するウィジェット。"""

    time_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hour = self._minute = self._second = 0

        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.setContentsMargins(0, 0, 0, 0)

        # ── デジタル表示 (時ボタン : 分ボタン : 秒ボタン) ──
        disp  = QHBoxLayout()
        self._btn_h = QPushButton("00")
        sep1        = QLabel(":")
        self._btn_m = QPushButton("00")
        sep2        = QLabel(":")
        self._btn_s = QPushButton("00")

        for lbl in (sep1, sep2):
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("font-size:18pt; font-weight:bold;")
        for btn in (self._btn_h, self._btn_m, self._btn_s):
            btn.setCheckable(True)
            btn.setFixedSize(64, 44)
            btn.setStyleSheet("font-size:18pt; font-weight:bold;")

        disp.addStretch()
        for w in (self._btn_h, sep1, self._btn_m, sep2, self._btn_s):
            disp.addWidget(w)
        disp.addStretch()
        root.addLayout(disp)

        # ── アナログ時計フェイス ──
        self._clock = _ClockFaceWidget()
        root.addWidget(self._clock, alignment=Qt.AlignmentFlag.AlignHCenter)

        # ── 接続 ──
        self._btn_h.clicked.connect(lambda: self._set_mode(_ClockFaceWidget.MODE_HOUR))
        self._btn_m.clicked.connect(lambda: self._set_mode(_ClockFaceWidget.MODE_MINUTE))
        self._btn_s.clicked.connect(lambda: self._set_mode(_ClockFaceWidget.MODE_SECOND))
        self._clock.value_changed.connect(self._on_clock_value)
        self._clock.selection_done.connect(self._on_clock_done)

        self._set_mode(_ClockFaceWidget.MODE_HOUR)

    def set_time(self, h: int, m: int, s: int) -> None:
        self._hour, self._minute, self._second = h, m, s
        self._btn_h.setText(f"{h:02d}")
        self._btn_m.setText(f"{m:02d}")
        self._btn_s.setText(f"{s:02d}")
        # 現在のモードに合わせてフェイスを更新
        v = {_ClockFaceWidget.MODE_HOUR: h,
             _ClockFaceWidget.MODE_MINUTE: m,
             _ClockFaceWidget.MODE_SECOND: s}.get(self._clock._mode, h)
        self._clock.set_value(v)

    def get_time(self) -> tuple[int, int, int]:
        return self._hour, self._minute, self._second

    def _set_mode(self, mode: str) -> None:
        self._clock.set_mode(mode)
        val_map = {
            _ClockFaceWidget.MODE_HOUR:   self._hour,
            _ClockFaceWidget.MODE_MINUTE: self._minute,
            _ClockFaceWidget.MODE_SECOND: self._second,
        }
        self._clock.set_value(val_map[mode])
        self._btn_h.setChecked(mode == _ClockFaceWidget.MODE_HOUR)
        self._btn_m.setChecked(mode == _ClockFaceWidget.MODE_MINUTE)
        self._btn_s.setChecked(mode == _ClockFaceWidget.MODE_SECOND)

    def _on_clock_value(self, v: int) -> None:
        mode = self._clock._mode
        if mode == _ClockFaceWidget.MODE_HOUR:
            self._hour = v
            self._btn_h.setText(f"{v:02d}")
        elif mode == _ClockFaceWidget.MODE_MINUTE:
            self._minute = v
            self._btn_m.setText(f"{v:02d}")
        else:
            self._second = v
            self._btn_s.setText(f"{v:02d}")
        self.time_changed.emit()

    def _on_clock_done(self) -> None:
        """時 → 分 → 秒 の順に自動的にモードを進める。"""
        mode = self._clock._mode
        if mode == _ClockFaceWidget.MODE_HOUR:
            self._set_mode(_ClockFaceWidget.MODE_MINUTE)
        elif mode == _ClockFaceWidget.MODE_MINUTE:
            self._set_mode(_ClockFaceWidget.MODE_SECOND)
