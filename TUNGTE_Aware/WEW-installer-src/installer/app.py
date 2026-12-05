from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from installer.ui.main_window import APP_STYLE, MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Cpyte Ecosystem Installer")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
