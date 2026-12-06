from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from installer.installer.catalog import default_catalog
from installer.installer.engine import (
    attempt_install_system_toolchain,
    cpm_command_available,
    list_installed_cpyte_related,
    pip_install_specs,
    pip_uninstall_packages,
    run_cpm_add,
)
from installer.installer.state import PersistedState, load_state, save_state
from installer.platforms.system_info import collect_system_profile
from installer.platforms.toolchain_hints import hints_for_os


APP_STYLE = """
QMainWindow, QWidget {
    background-color: #f5f6f8;
    color: #1f2937;
    font-size: 13px;
}
QTabWidget::pane {
    border: 1px solid #d1d5db;
    border-radius: 6px;
    background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    padding: 10px 20px;
    margin-right: 2px;
    background: #e5e7eb;
    border: 1px solid #d1d5db;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    color: #374151;
}
QTabBar::tab:selected {
    background: #ffffff;
    color: #111827;
    font-weight: 600;
}
QTabBar::tab:hover:!selected {
    background: #f3f4f6;
}
QGroupBox {
    font-weight: 600;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 12px;
    background: #fafbfc;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #374151;
}
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #1d4ed8;
}
QPushButton:pressed {
    background-color: #1e40af;
}
QPushButton:disabled {
    background-color: #9ca3af;
    color: #e5e7eb;
}
QPushButton#secondaryBtn {
    background-color: #ffffff;
    color: #374151;
    border: 1px solid #d1d5db;
}
QPushButton#secondaryBtn:hover {
    background-color: #f9fafb;
    border-color: #9ca3af;
}
QLineEdit {
    border: 1px solid #d1d5db;
    border-radius: 6px;
    padding: 6px 10px;
    background: #ffffff;
    selection-background-color: #bfdbfe;
}
QLineEdit:focus {
    border: 1px solid #2563eb;
}
QPlainTextEdit {
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    background: #1e1e1e;
    color: #d4d4d4;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
    font-size: 12px;
    padding: 8px;
}
QTableWidget {
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    gridline-color: #e5e7eb;
    background: #ffffff;
    alternate-background-color: #f9fafb;
}
QTableWidget::item:selected {
    background-color: #dbeafe;
    color: #1e3a8a;
}
QHeaderView::section {
    background-color: #f3f4f6;
    padding: 8px;
    border: none;
    border-bottom: 2px solid #e5e7eb;
    font-weight: 600;
    color: #374151;
}
QCheckBox {
    spacing: 8px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
}
QRadioButton {
    spacing: 8px;
}
QScrollArea {
    border: none;
    background: transparent;
}
"""


class WorkerThread(QThread):
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(bool, str)

    def __init__(self, fn: Callable[[Callable[[str], None]], bool], summary: str):
        super().__init__()
        self._fn = fn
        self._summary = summary

    def run(self):
        def emit(s: str):
            self.log.emit(s)

        try:
            ok = bool(self._fn(emit))
            self.finished_ok.emit(ok, self._summary)
        except Exception as e:
            self.log.emit(f"Unhandled error: {e}")
            self.finished_ok.emit(False, self._summary)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cpyte Ecosystem Installer")
        self.resize(980, 680)
        self.setMinimumSize(600, 400)

        self._state: PersistedState = load_state()
        self._profile = collect_system_profile()
        self._worker: WorkerThread | None = None
        self._item_checks: dict[str, QCheckBox] = {}

        tabs = QTabWidget()
        tabs.addTab(self._build_install_tab(), "Install")
        tabs.addTab(self._build_manager_tab(), "Packages")
        tabs.addTab(self._build_toolchain_tab(), "Toolchain")

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setFrameShape(QFrame.Shape.NoFrame)
        outer.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        outer.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        outer.setWidget(tabs)
        self.setCentralWidget(outer)
        self._refresh_manager_table()

    def _header_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("headerBar")
        bar.setStyleSheet(
            "#headerBar { background-color: #ffffff; border: 1px solid #e5e7eb; "
            "border-radius: 8px; }"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 16, 20, 16)

        title_col = QVBoxLayout()
        title = QLabel("Cpyte Ecosystem Installer")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet("color: #111827;")
        subtitle = QLabel(
            "Install the Cpyte toolchain from official registries, then manage packages from one place."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #6b7280;")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        layout.addLayout(title_col, 1)

        meta = QLabel(
            f"{self._profile.os_pretty}\n{self._profile.arch} · Python {sys.version_info.major}.{sys.version_info.minor}"
        )
        meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        meta.setStyleSheet("color: #4b5563; font-size: 12px;")
        layout.addWidget(meta)
        return bar

    def _build_install_tab(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        root.addWidget(self._header_bar())

        intro = QLabel(
            "<b>Required:</b> <span style='color:#059669;'>cpyte</span> (compiler, <code>cpy</code>). "
            "All other components listed below are <b>optional</b>. "
            "A working <b>clang + C standard library (ISO C)</b> is required to compile programs — "
            "the <b>Toolchain</b> tab can install clang/LLVM and GMP/MPFR/OpenSSL for you."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            "background-color: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 6px; "
            "padding: 12px; color: #065f46;"
        )
        root.addWidget(intro)

        scope_box = QGroupBox("Install scope")
        scope_layout = QVBoxLayout(scope_box)
        scope_layout.setSpacing(8)
        self._scope_group = QButtonGroup(self)
        self._rb_user = QRadioButton("Home / user install (recommended — no administrator privileges)")
        self._rb_system = QRadioButton("System-wide install (may require administrator / root)")
        self._scope_group.addButton(self._rb_user, 0)
        self._scope_group.addButton(self._rb_system, 1)
        if self._state.scope == "system":
            self._rb_system.setChecked(True)
        else:
            self._rb_user.setChecked(True)
        scope_layout.addWidget(self._rb_user)
        scope_layout.addWidget(self._rb_system)
        root.addWidget(scope_box)

        proj_box = QGroupBox("Optional CPM packages")
        proj_layout = QVBoxLayout(proj_box)
        proj_hint = QLabel(
            "If you select any CPM package below, choose a directory of an existing CPM project "
            "(with <code>cpytoml</code>) or a folder where you plan to run <code>cpm init</code>."
        )
        proj_hint.setWordWrap(True)
        proj_hint.setStyleSheet("color: #4b5563; font-weight: normal;")
        proj_layout.addWidget(proj_hint)
        row = QHBoxLayout()
        self._proj_edit = QLineEdit(self._state.project_dir or str(Path.cwd()))
        btn_browse = QPushButton("Browse…")
        btn_browse.setObjectName("secondaryBtn")
        btn_browse.clicked.connect(self._browse_project)
        row.addWidget(QLabel("Project directory:"))
        row.addWidget(self._proj_edit, 1)
        row.addWidget(btn_browse)
        proj_layout.addLayout(row)
        root.addWidget(proj_box)

        items_box = QGroupBox("Components")
        items_layout = QVBoxLayout(items_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        inner_layout = QVBoxLayout(inner)
        inner_layout.setSpacing(4)

        for item in default_catalog():
            cb = QCheckBox(item.label)
            cb.setChecked(item.default_selected or item.required)
            cb.setToolTip(item.description)
            if item.required:
                cb.setEnabled(False)
            self._item_checks[item.id] = cb
            inner_layout.addWidget(cb)
            desc = QLabel(item.description)
            desc.setWordWrap(True)
            desc.setStyleSheet("color: #6b7280; margin-left: 26px; margin-bottom: 2px; font-weight: normal;")
            inner_layout.addWidget(desc)
            if item.notes:
                n = QLabel(item.notes)
                n.setWordWrap(True)
                n.setStyleSheet("color: #4b5563; margin-left: 26px; margin-bottom: 10px; font-weight: normal;")
                inner_layout.addWidget(n)

        inner_layout.addStretch(1)
        scroll.setWidget(inner)
        items_layout.addWidget(scroll)
        root.addWidget(items_box, 1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self._btn_install = QPushButton("Install selected")
        self._btn_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_install.clicked.connect(self._on_install_clicked)
        btn_refresh = QPushButton("Refresh system info")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._on_refresh)
        actions.addWidget(self._btn_install)
        actions.addWidget(btn_refresh)
        actions.addStretch(1)
        root.addLayout(actions)

        root.addWidget(QLabel("Output"))
        self._install_log = QPlainTextEdit()
        self._install_log.setReadOnly(True)
        self._install_log.setPlaceholderText("Installation output will appear here…")
        self._install_log.setMinimumHeight(160)
        root.addWidget(self._install_log)

        return w

    def _build_manager_tab(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        header = QLabel("Package manager")
        hf = QFont()
        hf.setPointSize(14)
        hf.setBold(True)
        header.setFont(hf)
        header.setStyleSheet("color: #111827;")
        root.addWidget(header)

        root.addWidget(
            QLabel(
                "Lists packages related to Cpyte in the <b>host Python environment</b> used for pip "
                f"(<code>{self._profile.host_python_exe}</code>). Uninstall removes them there. "
                "If you ran the GUI from a different Python, that is expected."
            )
        )

        self._mgr_table = QTableWidget(0, 2)
        self._mgr_table.setHorizontalHeaderLabels(["Package", "Version"])
        self._mgr_table.horizontalHeader().setStretchLastSection(True)
        self._mgr_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._mgr_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._mgr_table.setAlternatingRowColors(True)
        root.addWidget(self._mgr_table, 1)

        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Refresh list")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._refresh_manager_table)
        self._btn_uninstall = QPushButton("Uninstall selected")
        self._btn_uninstall.clicked.connect(self._on_uninstall_selected)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(self._btn_uninstall)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        root.addWidget(QLabel("Output"))
        self._mgr_log = QPlainTextEdit()
        self._mgr_log.setReadOnly(True)
        self._mgr_log.setPlaceholderText("Uninstall output will appear here…")
        root.addWidget(self._mgr_log)

        return w

    def _build_toolchain_tab(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(16)

        hints = hints_for_os(
            self._profile.os_name,
            os_id=self._profile.os_id,
            is_immutable=self._profile.is_immutable,
            brew_path=self._profile.brew_found,
        )

        header = QLabel("Toolchain & system notes")
        hf = QFont()
        hf.setPointSize(14)
        hf.setBold(True)
        header.setFont(hf)
        header.setStyleSheet("color: #111827;")
        root.addWidget(header)

        warn = QLabel(
            "<b>This installer can install clang/LLVM and common build libraries</b> "
            "(GMP/MPFR/OpenSSL) for you. System-wide installs may show a password/administrator "
            "prompt; Home/User scope avoids that by using Homebrew or the official LLVM binary. "
            "If automatic install is not supported, follow the manual commands below."
        )
        warn.setWordWrap(True)
        warn.setStyleSheet(
            "background-color: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px; "
            "padding: 12px; color: #1e3a8a;"
        )
        root.addWidget(warn)

        title = QLabel(hints.title)
        tf = QFont()
        tf.setPointSize(12)
        tf.setBold(True)
        title.setFont(tf)
        title.setStyleSheet("color: #1f2937;")
        root.addWidget(title)

        body = QLabel(hints.body)
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setStyleSheet("color: #374151; line-height: 1.4;")
        root.addWidget(body)

        scope_box = QGroupBox("Toolchain install options")
        scope_layout = QVBoxLayout(scope_box)
        scope_layout.setSpacing(6)
        self._chk_tc_libs = QCheckBox(
            "Also install GMP / MPFR / OpenSSL development libraries (recommended for big numbers and crypto)"
        )
        self._chk_tc_libs.setChecked(True)
        self._chk_tc_binary = QCheckBox(
            "Allow downloading the official LLVM binary (per-user, no administrator rights)"
        )
        self._chk_tc_binary.setChecked(True)
        scope_layout.addWidget(self._chk_tc_libs)
        scope_layout.addWidget(self._chk_tc_binary)
        if self._profile.is_immutable:
            imm = QLabel(
                "Immutable OS detected: system packages need <code>rpm-ostree install</code> and a "
                "reboot. Home/User scope uses Homebrew or the LLVM binary instead."
            )
            imm.setWordWrap(True)
            imm.setStyleSheet(
                "background-color: #fefce8; border: 1px solid #fde047; border-radius: 6px; "
                "padding: 8px; color: #713f12; font-weight: normal;"
            )
            scope_layout.addWidget(imm)
        root.addWidget(scope_box)

        tc_actions = QHBoxLayout()
        self._btn_install_tc = QPushButton("Install / update toolchain (auto)")
        self._btn_install_tc.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_install_tc.clicked.connect(self._on_install_toolchain_clicked)
        btn_tc_refresh = QPushButton("Refresh detection")
        btn_tc_refresh.setObjectName("secondaryBtn")
        btn_tc_refresh.clicked.connect(self._on_refresh)
        tc_actions.addWidget(self._btn_install_tc)
        tc_actions.addWidget(btn_tc_refresh)
        tc_actions.addStretch(1)
        root.addLayout(tc_actions)

        root.addWidget(QLabel("<b>Suggested manual commands (review before running)</b>"))
        cmds = QPlainTextEdit()
        cmds.setReadOnly(True)
        cmds.setPlainText("\n".join(hints.commands))
        cmds.setMaximumHeight(140)
        root.addWidget(cmds)

        root.addWidget(QLabel("Toolchain install output"))
        self._toolchain_log = QPlainTextEdit()
        self._toolchain_log.setReadOnly(True)
        self._toolchain_log.setPlaceholderText("Toolchain installation output will appear here…")
        self._toolchain_log.setMinimumHeight(140)
        root.addWidget(self._toolchain_log)

        self._tc_info = QLabel()
        self._tc_info.setWordWrap(True)
        self._tc_info.setTextFormat(Qt.TextFormat.RichText)
        self._tc_info.setStyleSheet("color: #4b5563;")
        root.addWidget(self._tc_info)
        self._update_toolchain_info()
        root.addStretch(1)
        return w

    def _update_toolchain_info(self):
        if not hasattr(self, "_tc_info"):
            return
        p = self._profile
        bits = [
            f"<b>Detected</b><br>",
            f"OS: {p.os_pretty} ({p.arch})"
            + (f" · id: {p.os_id}" if p.os_id else "")
            + (" · <b>immutable</b>" if p.is_immutable else "")
            + "<br>",
            f"Python: {p.python_exe}<br>",
            f"Administrator/root: {'yes' if p.is_admin else 'no'}<br>",
            f"clang: {p.clang_found or 'not found'}<br>",
            f"gcc/cc: {p.gcc_found or 'not found'}<br>",
            f"Homebrew: {p.brew_found or 'not found'}<br>",
            f"apt: {p.apt_found} · dnf: {p.dnf_found} · pacman: {p.pacman_found}"
            + (f" · rpm-ostree: {p.rpm_ostree_found}" if p.os_name == "linux" else "")
            + "<br>",
            f"winget: {p.winget_found} · choco: {p.choco_found} · vcpkg: {p.vcpkg_found}<br>",
            f"Headers — gmp.h: {'yes' if p.gmp_header_found else 'no'} · "
            f"mpfr.h: {'yes' if p.mpfr_header_found else 'no'} · "
            f"openssl/ssl.h: {'yes' if p.openssl_header_found else 'no'}",
        ]
        self._tc_info.setText("".join(bits))


    def _browse_project(self):
        d = QFileDialog.getExistingDirectory(self, "Select project directory", self._proj_edit.text())
        if d:
            self._proj_edit.setText(d)

    def _append_install_log(self, text: str):
        self._install_log.appendPlainText(text)
        sb = self._install_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _append_mgr_log(self, text: str):
        self._mgr_log.appendPlainText(text)
        sb = self._mgr_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _selected_scope(self) -> str:
        if self._rb_system.isChecked():
            return "system"
        return "user"

    def _on_refresh(self):
        self._profile = collect_system_profile()
        self._update_toolchain_info()
        QMessageBox.information(
            self,
            "System information refreshed",
            f"Detected: {self._profile.os_pretty} ({self._profile.arch})\n\n"
            f"clang: {self._profile.clang_found or 'not found'}\n"
            f"gcc/cc: {self._profile.gcc_found or 'not found'}\n"
            f"GMP/MPFR headers: {'yes' if self._profile.gmp_header_found else 'no'} / "
            f"{'yes' if self._profile.mpfr_header_found else 'no'}",
        )

    def _refresh_manager_table(self):
        self._mgr_table.setRowCount(0)
        rows = list_installed_cpyte_related()
        for i, (name, ver) in enumerate(rows):
            self._mgr_table.insertRow(i)
            self._mgr_table.setItem(i, 0, QTableWidgetItem(name))
            self._mgr_table.setItem(i, 1, QTableWidgetItem(ver))

    def _append_toolchain_log(self, text: str):
        if hasattr(self, "_toolchain_log"):
            self._toolchain_log.appendPlainText(text)
            sb = self._toolchain_log.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _on_install_toolchain_clicked(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "Operation in progress", "Another operation is running.")
            return
        self._profile = collect_system_profile()
        self._update_toolchain_info()

        p = self._profile
        scope = self._selected_scope()
        install_libs = self._chk_tc_libs.isChecked()
        allow_binary = self._chk_tc_binary.isChecked()

        if p.os_name == "linux":
            if p.is_immutable and scope == "system":
                plan = (
                    "This looks like an immutable OS. A System-wide install uses "
                    "`rpm-ostree install` and needs a reboot; if that is not possible, "
                    "the installer falls back to a per-user install."
                )
            elif scope == "system":
                plan = (
                    "System-wide install: the package manager (apt/dnf/pacman) will be used, "
                    "which may show a password/administrator prompt."
                )
            else:
                plan = (
                    "Home/User install: Homebrew (if available) or the official LLVM binary "
                    "will be installed per-user — no administrator rights required."
                )
        elif p.os_name == "macos":
            plan = "macOS: Homebrew will be used (per-user, no administrator rights)."
        elif p.os_name == "windows":
            plan = (
                "Windows: winget (then choco) will be tried; if neither is available, the "
                "official LLVM binary is installed per-user and added to PATH."
            )
        else:
            plan = "Automatic installation is not supported on this OS."

        detail = [
            f"OS: {p.os_pretty} ({p.arch})",
            f"Scope: {'System-wide' if scope == 'system' else 'Home/User'}",
            f"GMP/MPFR/OpenSSL libraries: {'yes' if install_libs else 'no'}",
            f"Official LLVM binary fallback: {'allowed' if allow_binary else 'not allowed'}",
            "",
            plan,
        ]
        ret = QMessageBox.question(
            self,
            "Install toolchain",
            "\n".join(detail),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return

        def run(log: Callable[[str], None]) -> bool:
            res = attempt_install_system_toolchain(
                p.os_name,
                p.is_admin,
                log=log,
                scope=scope,
                install_libs=install_libs,
                allow_binary_fallback=allow_binary,
                is_immutable=p.is_immutable,
                os_id=p.os_id,
            )
            return res.ok

        self._btn_install_tc.setEnabled(False)
        if hasattr(self, "_toolchain_log"):
            self._toolchain_log.clear()

        def done(ok: bool, _summary: str):
            self._btn_install_tc.setEnabled(True)
            self._profile = collect_system_profile()
            self._update_toolchain_info()
            clang = self._profile.clang_found
            if ok:
                QMessageBox.information(
                    self,
                    "Toolchain",
                    "Toolchain installation finished.\n\n"
                    f"clang: {clang or 'not found yet (a reboot may be required for rpm-ostree installs)'}\n\n"
                    "Open a new terminal before using `cpy` so the updated PATH is visible.",
                )
            else:
                QMessageBox.warning(
                    self,
                    "Toolchain",
                    "Toolchain install did not complete successfully. Check the output log, "
                    "or install clang manually using the commands above.",
                )
            self._worker = None

        self._worker = WorkerThread(run, "Toolchain install")
        self._worker.log.connect(self._append_toolchain_log)
        self._worker.finished_ok.connect(done)
        self._worker.start()

    def _on_install_clicked(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "Operation in progress", "An installation is already running.")
            return

        scope = self._selected_scope()
        if scope == "system" and not self._profile.is_admin and os.name != "nt":
            ret = QMessageBox.warning(
                self,
                "Administrator privileges may be required",
                "System-wide installation typically requires elevated permissions. "
                "Continue anyway? (pip may fail without root.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ret != QMessageBox.StandardButton.Yes:
                return

        catalog = {it.id: it for it in default_catalog()}
        selected = [cid for cid, cb in self._item_checks.items() if cb.isChecked()]
        if not selected:
            QMessageBox.information(self, "No components selected", "Select at least one component to install.")
            return

        pip_specs: list[str] = []
        cpm_specs: list[tuple[str, str]] = []
        proj_dir = Path(self._proj_edit.text().strip()).expanduser().resolve()

        for cid in selected:
            item = catalog[cid]
            if item.kind == "pip" and item.pip_spec:
                pip_specs.append(item.pip_spec)
            elif item.kind == "cpm_package" and item.cpm_spec:
                if not proj_dir.exists() or not proj_dir.is_dir():
                    QMessageBox.critical(
                        self,
                        "Invalid project directory",
                        f"Select a valid directory for CPM packages.\n\nPath: {proj_dir}",
                    )
                    return
                cpm_specs.append((item.cpm_spec, str(proj_dir)))

        self._state.scope = scope
        self._state.project_dir = str(proj_dir)
        self._state.last_selected_items = selected
        save_state(self._state)

        def run(log: Callable[[str], None]) -> bool:
            ok_all = True
            log(f"Scope: {scope}")
            log(f"Python: {sys.executable}")
            log("")

            if pip_specs:
                log("--- pip install ---")
                res = pip_install_specs(pip_specs, scope=scope, log=log)
                if not res.ok:
                    ok_all = False
                log("")

            if cpm_specs:
                if not cpm_command_available():
                    log("ERROR: `cpm` was not found on PATH. Install CPM (optional component) first, or remove CPM package selections.")
                    ok_all = False
                else:
                    for spec, pdir in cpm_specs:
                        log(f"--- cpm add {spec} (in {pdir}) ---")
                        res = run_cpm_add(spec, Path(pdir), log=log)
                        if not res.ok:
                            ok_all = False
                        log("")

            log("--- finished ---")
            return ok_all

        self._btn_install.setEnabled(False)
        self._install_log.clear()
        self._worker = WorkerThread(run, "Installation")
        self._worker.log.connect(self._append_install_log)
        self._worker.finished_ok.connect(self._on_install_finished)
        self._worker.start()

    def _on_install_finished(self, ok: bool, summary: str):
        self._btn_install.setEnabled(True)
        self._refresh_manager_table()
        if ok:
            QMessageBox.information(self, summary, "Installation completed successfully.")
        else:
            QMessageBox.warning(self, summary, "Installation finished with errors. Review the output log.")
        self._worker = None

    def _on_uninstall_selected(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "Operation in progress", "Another operation is running.")
            return
        rows = sorted({idx.row() for idx in self._mgr_table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "No selection", "Select one or more packages to uninstall.")
            return
        names = []
        for r in rows:
            it = self._mgr_table.item(r, 0)
            if it:
                names.append(it.text())
        names = [n for n in names if n]
        if not names:
            return
        ret = QMessageBox.question(
            self,
            "Confirm uninstall",
            "Uninstall the following packages from the current Python environment?\n\n" + "\n".join(names),
        )
        if ret != QMessageBox.StandardButton.Yes:
            return

        def run(log: Callable[[str], None]) -> bool:
            res = pip_uninstall_packages(names, log=log)
            return res.ok

        self._btn_uninstall.setEnabled(False)
        self._mgr_log.clear()

        def done(ok: bool, _summary: str):
            self._btn_uninstall.setEnabled(True)
            self._refresh_manager_table()
            if ok:
                QMessageBox.information(self, "Uninstall", "Uninstall completed.")
            else:
                QMessageBox.warning(self, "Uninstall", "Uninstall finished with errors. Review the output log.")
            self._worker = None

        self._worker = WorkerThread(run, "Uninstall")
        self._worker.log.connect(self._append_mgr_log)
        self._worker.finished_ok.connect(done)
        self._worker.start()
