"""
Python Toolbox — エントリーポイント
"""
import sys
from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox
from ui.main_window import MainWindow
from db import DB_PATH

_LOCK_PATH = str(DB_PATH.with_suffix(".lock"))


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    lock = QLockFile(_LOCK_PATH)
    if not lock.tryLock(100):
        QMessageBox.warning(
            None,
            "多重起動エラー",
            "Python Toolbox はすでに起動しています。",
        )
        sys.exit(1)

    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
