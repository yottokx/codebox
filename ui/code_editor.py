"""
Python code editor widget with syntax highlighting and auto-indent.
"""
import re
import sys
from PySide6.QtCore import Qt, QRect, QSize, Signal
from PySide6.QtGui import (
    QColor, QTextCharFormat, QFont, QSyntaxHighlighter,
    QPainter, QTextFormat, QKeySequence, QTextCursor,
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPlainTextEdit, QTextEdit, QLabel, QPushButton, QFrame,
)


# ---------------------------------------------------------------------------
# Colour scheme (dark)
# ---------------------------------------------------------------------------
THEME = {
    "background":   "#1e1e2e",
    "foreground":   "#cdd6f4",
    "line_num_bg":  "#181825",
    "line_num_fg":  "#585b70",
    "current_line": "#313244",
    "selection":    "#45475a",
    # syntax
    "keyword":      "#cba6f7",   # mauve
    "builtin":      "#89b4fa",   # blue
    "string":       "#a6e3a1",   # green
    "comment":      "#6c7086",   # overlay0
    "number":       "#fab387",   # peach
    "decorator":    "#f5c2e7",   # pink
    "class_func":   "#89dceb",   # sky
    "operator":     "#89dceb",   # sky
    "self_cls":     "#f38ba8",   # red
    "special":      "#f9e2af",   # yellow  (dunder / magic names)
}


def _fmt(color: str, bold=False, italic=False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    if italic:
        f.setFontItalic(True)
    return f


# ---------------------------------------------------------------------------
# Syntax highlighter
# ---------------------------------------------------------------------------
class PythonHighlighter(QSyntaxHighlighter):
    KEYWORDS = {
        "False", "None", "True", "and", "as", "assert", "async", "await",
        "break", "class", "continue", "def", "del", "elif", "else", "except",
        "finally", "for", "from", "global", "if", "import", "in", "is",
        "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try",
        "while", "with", "yield",
    }
    BUILTINS = {
        "abs", "all", "any", "ascii", "bin", "bool", "breakpoint", "bytearray",
        "bytes", "callable", "chr", "classmethod", "compile", "complex",
        "copyright", "credits", "delattr", "dict", "dir", "divmod", "enumerate",
        "eval", "exec", "exit", "filter", "float", "format", "frozenset",
        "getattr", "globals", "hasattr", "hash", "help", "hex", "id", "input",
        "int", "isinstance", "issubclass", "iter", "len", "license", "list",
        "locals", "map", "max", "memoryview", "min", "next", "object", "oct",
        "open", "ord", "pow", "print", "property", "quit", "range", "repr",
        "reversed", "round", "set", "setattr", "slice", "sorted", "staticmethod",
        "str", "sum", "super", "tuple", "type", "vars", "zip",
    }

    def __init__(self, document):
        super().__init__(document)
        kw  = _fmt(THEME["keyword"],    bold=True)
        bi  = _fmt(THEME["builtin"])
        st  = _fmt(THEME["string"])
        cm  = _fmt(THEME["comment"],    italic=True)
        nm  = _fmt(THEME["number"])
        dc  = _fmt(THEME["decorator"],  italic=True)
        cf  = _fmt(THEME["class_func"], bold=True)
        op  = _fmt(THEME["operator"])
        sl  = _fmt(THEME["self_cls"],   italic=True)
        sp  = _fmt(THEME["special"])

        kw_pattern = r"\b(" + "|".join(sorted(self.KEYWORDS, key=len, reverse=True)) + r")\b"
        bi_pattern = r"\b(" + "|".join(sorted(self.BUILTINS, key=len, reverse=True)) + r")\b"

        # (pattern, format, group_index)
        self._rules: list[tuple[re.Pattern, QTextCharFormat, int]] = [
            # decorator
            (re.compile(r"@[\w\.]+"),          dc, 0),
            # def / class name
            (re.compile(r"\b(def|class)\s+(\w+)"), cf, 2),
            # self / cls
            (re.compile(r"\b(self|cls)\b"),    sl, 0),
            # dunder names
            (re.compile(r"\b(__\w+__)\b"),     sp, 0),
            # keywords
            (re.compile(kw_pattern),           kw, 0),
            # builtins
            (re.compile(bi_pattern),           bi, 0),
            # numbers (int, float, hex, oct, bin, complex)
            (re.compile(r"\b(0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+|"
                        r"\d+\.?\d*([eE][+-]?\d+)?[jJ]?)\b"), nm, 0),
            # operators
            (re.compile(r"[+\-*/%&|^~<>=!:]+"), op, 0),
        ]

        self._string_fmt  = st
        self._comment_fmt = cm

        # multi-line string state values
        self._TRIPLE_DOUBLE = 1
        self._TRIPLE_SINGLE = 2

    # ------------------------------------------------------------------
    def highlightBlock(self, text: str):
        # Inline single-line strings first (greedy, skips escaped quotes)
        self._highlight_inline_strings(text)

        # Apply rule-based patterns (skip string/comment regions)
        for pattern, fmt, grp in self._rules:
            for m in pattern.finditer(text):
                start = m.start(grp)
                length = m.end(grp) - start
                self.setFormat(start, length, fmt)

        # Multi-line strings (triple-quoted) — handled via block state
        self._highlight_multiline_strings(text)

        # Comments (overwrite everything after #, but not inside strings)
        self._highlight_comments(text)

    def _highlight_inline_strings(self, text: str):
        """Highlight single-line strings (single or double quoted)."""
        pattern = re.compile(
            r'(?<!\\)("""(?:\\.|[^\\"])*?"""|'
            r"'''(?:\\.|[^\\'])*?'''|"
            r'"(?:\\.|[^"\\])*?"|'
            r"'(?:\\.|[^'\\])*?')"
        )
        for m in pattern.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._string_fmt)

    def _highlight_multiline_strings(self, text: str):
        state = self.previousBlockState()
        i = 0
        while i < len(text):
            if state in (self._TRIPLE_DOUBLE, self._TRIPLE_SINGLE):
                quote = '"""' if state == self._TRIPLE_DOUBLE else "'''"
                end = text.find(quote, i)
                if end == -1:
                    self.setFormat(i, len(text) - i, self._string_fmt)
                    self.setCurrentBlockState(state)
                    return
                else:
                    end += 3
                    self.setFormat(i, end - i, self._string_fmt)
                    state = -1
                    i = end
            else:
                # look for opening triple quote
                dq = text.find('"""', i)
                sq = text.find("'''", i)
                if dq == -1 and sq == -1:
                    break
                if dq != -1 and (sq == -1 or dq <= sq):
                    start, quote, state = dq, '"""', self._TRIPLE_DOUBLE
                else:
                    start, quote, state = sq, "'''", self._TRIPLE_SINGLE
                end = text.find(quote, start + 3)
                if end == -1:
                    self.setFormat(start, len(text) - start, self._string_fmt)
                    self.setCurrentBlockState(state)
                    return
                else:
                    end += 3
                    self.setFormat(start, end - start, self._string_fmt)
                    state = -1
                    i = end
        self.setCurrentBlockState(-1)

    def _highlight_comments(self, text: str):
        # Find # not inside a string
        in_str = [False] * len(text)
        i = 0
        while i < len(text):
            ch = text[i]
            if ch in ('"', "'"):
                q = ch
                # check triple
                if text[i:i+3] in ('"""', "'''"):
                    q3 = text[i:i+3]
                    j = text.find(q3, i + 3)
                    end = (j + 3) if j != -1 else len(text)
                    for k in range(i, end):
                        in_str[k] = True
                    i = end
                    continue
                else:
                    j = i + 1
                    while j < len(text):
                        if text[j] == '\\':
                            j += 2
                            continue
                        if text[j] == q:
                            break
                        j += 1
                    end = j + 1 if j < len(text) else len(text)
                    for k in range(i, end):
                        in_str[k] = True
                    i = end
                    continue
            i += 1

        for i, ch in enumerate(text):
            if ch == '#' and not in_str[i]:
                self.setFormat(i, len(text) - i, self._comment_fmt)
                break


# ---------------------------------------------------------------------------
# Line number area
# ---------------------------------------------------------------------------
class LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self._editor.line_number_area_paint_event(event)


# ---------------------------------------------------------------------------
# Main editor widget
# ---------------------------------------------------------------------------
class CodeEditor(QPlainTextEdit):
    """QPlainTextEdit with line numbers, syntax highlight, and auto-indent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_font()
        self._setup_palette()

        self._line_number_area = LineNumberArea(self)
        self._highlighter = PythonHighlighter(self.document())

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        self._update_line_number_area_width()
        self._highlight_current_line()

        self.setTabStopDistance(
            self.fontMetrics().horizontalAdvance(" ") * 4
        )

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _setup_font(self):
        font = QFont()
        for name in ("Consolas", "JetBrains Mono", "Fira Code", "Courier New"):
            font.setFamily(name)
            if font.exactMatch():
                break
        font.setPointSize(11)
        self.setFont(font)

    def _setup_palette(self):
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Base,            QColor(THEME["background"]))
        pal.setColor(QPalette.ColorRole.Text,            QColor(THEME["foreground"]))
        pal.setColor(QPalette.ColorRole.Highlight,       QColor(THEME["selection"]))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(THEME["foreground"]))
        self.setPalette(pal)

    # ------------------------------------------------------------------
    # Line number area
    # ------------------------------------------------------------------
    def line_number_area_width(self) -> int:
        digits = max(1, len(str(self.blockCount())))
        return 8 + self.fontMetrics().horizontalAdvance("9") * digits + 8

    def _update_line_number_area_width(self):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int):
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(
                0, rect.y(), self._line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def line_number_area_paint_event(self, event):
        painter = QPainter(self._line_number_area)
        painter.fillRect(event.rect(), QColor(THEME["line_num_bg"]))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        current_line = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                is_current = (block_number == current_line)
                color = QColor(THEME["foreground"] if is_current else THEME["line_num_fg"])
                painter.setPen(color)
                painter.drawText(
                    0, top,
                    self._line_number_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    # ------------------------------------------------------------------
    # Current line highlight
    # ------------------------------------------------------------------
    def _highlight_current_line(self):
        selections = []
        if not self.isReadOnly():
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor(THEME["current_line"]))
            sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            sel.cursor = self.textCursor()
            sel.cursor.clearSelection()
            selections.append(sel)
        self.setExtraSelections(selections)

    # ------------------------------------------------------------------
    # Key handling — auto-indent, smart tab, bracket close
    # ------------------------------------------------------------------
    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()

        # Tab → insert 4 spaces (or indent selection)
        if key == Qt.Key.Key_Tab and not modifiers & Qt.KeyboardModifier.ShiftModifier:
            cursor = self.textCursor()
            if cursor.hasSelection():
                self._indent_selection(cursor, dedent=False)
            else:
                cursor.insertText("    ")
            return

        # Shift+Tab → dedent
        if key == Qt.Key.Key_Tab and modifiers & Qt.KeyboardModifier.ShiftModifier:
            cursor = self.textCursor()
            self._indent_selection(cursor, dedent=True)
            return
        if key == Qt.Key.Key_Backtab:
            cursor = self.textCursor()
            self._indent_selection(cursor, dedent=True)
            return

        # Enter → smart auto-indent
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._handle_return()
            return

        # Backspace → un-indent if on indent boundary
        if key == Qt.Key.Key_Backspace and not modifiers:
            if self._handle_backspace():
                return

        super().keyPressEvent(event)

        # Auto-close brackets / quotes after insertion
        if key in (Qt.Key.Key_ParenLeft, Qt.Key.Key_BracketLeft,
                   Qt.Key.Key_BraceLeft):
            pairs = {
                Qt.Key.Key_ParenLeft:   ")",
                Qt.Key.Key_BracketLeft: "]",
                Qt.Key.Key_BraceLeft:   "}",
            }
            cursor = self.textCursor()
            cursor.insertText(pairs[key])
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)

    def _current_line_text(self) -> str:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfLine)
        cursor.movePosition(
            QTextCursor.MoveOperation.EndOfLine,
            QTextCursor.MoveMode.KeepAnchor,
        )
        return cursor.selectedText()

    def _leading_spaces(self, line: str) -> int:
        return len(line) - len(line.lstrip(" "))

    def _handle_return(self):
        cursor = self.textCursor()
        line = self._current_line_text()
        indent = " " * self._leading_spaces(line)
        stripped = line.rstrip()

        # Increase indent after block-opening statements
        extra = ""
        if stripped.endswith(":"):
            extra = "    "

        cursor.insertText("\n" + indent + extra)
        self.setTextCursor(cursor)

    def _handle_backspace(self) -> bool:
        """Delete up to 4 spaces if cursor is at an indent boundary."""
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        pos = cursor.positionInBlock()
        line = self._current_line_text()
        before = line[:pos]
        if before and before == " " * len(before) and len(before) % 4 == 0:
            # remove one indent level (4 spaces)
            for _ in range(4):
                cursor.deletePreviousChar()
            return True
        return False

    def _indent_selection(self, cursor: QTextCursor, dedent: bool):
        start = cursor.selectionStart()
        end   = cursor.selectionEnd()

        cursor.setPosition(start)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        start_block = cursor.blockNumber()

        cursor.setPosition(end, QTextCursor.MoveMode.MoveAnchor)
        if cursor.atBlockStart() and end > start:
            cursor.movePosition(QTextCursor.MoveOperation.PreviousBlock)
        end_block = cursor.blockNumber()

        cursor.beginEditBlock()
        block = self.document().findBlockByNumber(start_block)
        while block.isValid() and block.blockNumber() <= end_block:
            c = QTextCursor(block)
            if dedent:
                text = block.text()
                spaces = min(4, len(text) - len(text.lstrip(" ")))
                if spaces:
                    c.movePosition(
                        QTextCursor.MoveOperation.Right,
                        QTextCursor.MoveMode.KeepAnchor,
                        spaces,
                    )
                    c.removeSelectedText()
            else:
                c.insertText("    ")
            block = block.next()
        cursor.endEditBlock()


# ---------------------------------------------------------------------------
# Demo window
# ---------------------------------------------------------------------------
SAMPLE_CODE = '''\
def greet(name: str, times: int = 1) -> str:
    """Return a greeting string repeated *times* times."""
    message = f"Hello, {name}!"
    results = []
    for i in range(times):
        results.append(f"{i + 1}: {message}")
    return "\\n".join(results)


class Greeter:
    """A simple greeter class."""

    def __init__(self, default_name: str = "World"):
        self.default_name = default_name
        self._count = 0  # private counter

    def greet(self, name: str | None = None) -> str:
        self._count += 1
        target = name or self.default_name
        return greet(target, times=self._count)

    @property
    def count(self) -> int:
        return self._count

    @staticmethod
    def version() -> str:
        return "1.0.0"


if __name__ == "__main__":
    g = Greeter()
    print(g.greet())        # Hello, World!
    print(g.greet("Alice")) # Hello, Alice!
    print(g.count)          # 2
    # numbers: 0xFF  0o77  0b1010  3.14e-2  2+3j
    x: list[int] = [1, 2, 3]
    y = {"key": True, "val": None}
'''


class DemoWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Python Code Editor Widget — Demo")
        self.resize(800, 600)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # toolbar
        bar = QWidget()
        bar.setStyleSheet(f"background:{THEME['line_num_bg']};")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(8, 4, 8, 4)
        label = QLabel("Python Editor Widget")
        label.setStyleSheet(f"color:{THEME['foreground']}; font-weight:bold;")
        bar_layout.addWidget(label)
        bar_layout.addStretch()

        self._editor = CodeEditor()
        self._editor.setPlainText(SAMPLE_CODE)

        layout.addWidget(bar)
        layout.addWidget(self._editor)

        self.setStyleSheet(f"background:{THEME['background']};")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = DemoWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
