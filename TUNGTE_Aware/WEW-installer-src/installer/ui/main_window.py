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
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from installer.installer.catalog import default_catalog
from installer.installer.engine import (
    attempt_install_python,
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
    background-color: #f3f4f6;
    color: #1f2937;
    font-size: 13px;
}
QFrame#headerBar {
    background-color: #ffffff;
    border: 1px solid #dbe2ea;
    border-radius: 8px;
}
QFrame#navBar {
    background-color: #f8fafc;
    border-top: 1px solid #dbe2ea;
}
QGroupBox {
    font-weight: 600;
    border: 1px solid #dbe2ea;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    background: #ffffff;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #374151;
}
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
    min-width: 84px;
}
QPushButton:hover { background-color: #1d4ed8; }
QPushButton:pressed { background-color: #1e40af; }
QPushButton:disabled { background-color: #9ca3af; color: #e5e7eb; }
QPushButton#secondaryBtn {
    background-color: #ffffff;
    color: #374151;
    border: 1px solid #cbd5e1;
}
QPushButton#secondaryBtn:hover { background-color: #f8fafc; border-color: #94a3b8; }
QPushButton#dangerBtn {
    background-color: #ffffff;
    color: #b91c1c;
    border: 1px solid #fecaca;
}
QPushButton#dangerBtn:hover { background-color: #fef2f2; }
QLineEdit {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 10px;
    background: #ffffff;
}
QLineEdit:focus { border: 1px solid #2563eb; }
QPlainTextEdit {
    border: 1px solid #dbe2ea;
    border-radius: 6px;
    background: #fbfcfd;
    color: #1f2937;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
    font-size: 11px;
    padding: 6px;
}
QTableWidget {
    border: 1px solid #dbe2ea;
    border-radius: 6px;
    gridline-color: #e5e7eb;
    background: #ffffff;
}
QHeaderView::section {
    background-color: #f3f4f6;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #dbe2ea;
    font-weight: 600;
}
QProgressBar {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    background: #ffffff;
    text-align: center;
    min-height: 18px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}
QCheckBox { spacing: 8px; }
QRadioButton { spacing: 8px; }
QScrollArea { border: none; background: transparent; }
"""


class WorkerThread(QThread):
    log = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)  # current, total, status
    finished_ok = pyqtSignal(bool, str)

    def __init__(self, fn: Callable[[Callable[[str], None], Callable[[int, int, str], None]], bool], summary: str):
        super().__init__()
        self._fn = fn
        self._summary = summary

    def run(self):
        def emit(s: str):
            self.log.emit(s)

        def progress(cur: int, total: int, status: str = ""):
            self.progress.emit(cur, total, status)

        try:
            ok = bool(self._fn(emit, progress))
            self.finished_ok.emit(ok, self._summary)
        except Exception as e:
            self.log.emit(f"Unhandled error: {e}")
            self.finished_ok.emit(False, self._summary)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cpyte Setup")
        self.resize(860, 620)
        self.setMinimumSize(720, 540)

        self._state: PersistedState = load_state()
        self._profile = collect_system_profile()
        self._worker: WorkerThread | None = None
        self._item_checks: dict[str, QCheckBox] = {}
        self._pages: list[tuple[str, QWidget]] = []

        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(14, 14, 14, 10)
        root_layout.setSpacing(10)

        root_layout.addWidget(self._header_bar())

        self._steps_label = QLabel()
        self._steps_label.setStyleSheet("color: #475569; padding: 2px 2px;")
        root_layout.addWidget(self._steps_label)

        self._stack = QStackedWidget()
        root_layout.addWidget(self._stack, 1)

        self._pages = [
            ("Welcome", self._build_welcome_page()),
            ("Components", self._build_components_page()),
            ("Toolchain", self._build_toolchain_page()),
            ("Install", self._build_install_page()),
        ]
        for _, page in self._pages:
            self._stack.addWidget(page)

        root_layout.addWidget(self._build_nav_bar())
        self.setCentralWidget(root)

        self._refresh_manager_table()
        self._refresh_summary()
        self._go_to(0)

    # ------------------------------------------------------------------
    # Shared UI
    # ------------------------------------------------------------------

    def _header_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("headerBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 12, 16, 12)

        title_col = QVBoxLayout()
        title = QLabel("Cpyte Ecosystem Setup")
        tf = QFont()
        tf.setPointSize(14)
        tf.setBold(True)
        title.setFont(tf)
        title.setStyleSheet("color: #111827;")
        subtitle = QLabel("Install Python, Cpyte, a C toolchain, and optional packages.")
        subtitle.setStyleSheet("color: #64748b;")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        layout.addLayout(title_col, 1)

        meta = QLabel(
            f"{self._profile.os_pretty}\n{self._profile.arch} · Python {sys.version_info.major}.{sys.version_info.minor}"
        )
        meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        meta.setStyleSheet("color: #64748b; font-size: 11px;")
        layout.addWidget(meta)
        return bar

    def _build_nav_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("navBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 10, 10, 6)
        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setObjectName("secondaryBtn")
        self._btn_cancel.clicked.connect(self.close)
        self._btn_back = QPushButton("< Back")
        self._btn_back.setObjectName("secondaryBtn")
        self._btn_back.clicked.connect(self._go_back)
        self._btn_next = QPushButton("Next >")
        self._btn_next.clicked.connect(self._go_next)
        layout.addWidget(self._btn_cancel)
        layout.addStretch(1)
        layout.addWidget(self._btn_back)
        layout.addWidget(self._btn_next)
        return bar

    def _set_page_title(self, title: str, subtitle: str) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        t = QLabel(title)
        f = QFont()
        f.setPointSize(13)
        f.setBold(True)
        t.setFont(f)
        t.setStyleSheet("color: #111827;")
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet("color: #64748b;")
        layout.addWidget(t)
        layout.addWidget(s)
        return box

    def _go_to(self, idx: int):
        idx = max(0, min(idx, len(self._pages) - 1))
        self._stack.setCurrentIndex(idx)
        names = []
        for i, (name, _) in enumerate(self._pages):
            if i == idx:
                names.append(f"<b>{name}</b>")
            else:
                names.append(f"<span style='color:#94a3b8'>{name}</span>")
        self._steps_label.setText("  &gt;  ".join(names))
        self._btn_back.setEnabled(idx > 0 and not self._is_busy())
        is_last = idx == len(self._pages) - 1
        self._btn_next.setText("Install" if idx == len(self._pages) - 2 else ("Close" if is_last else "Next >"))
        self._btn_next.setEnabled(not self._is_busy())
        if idx == len(self._pages) - 2:  # entering toolchain page before install
            self._refresh_summary()
        if idx == len(self._pages) - 1:
            self._refresh_summary()

    def _go_back(self):
        if self._is_busy():
            return
        self._go_to(self._stack.currentIndex() - 1)

    def _go_next(self):
        if self._is_busy():
            return
        idx = self._stack.currentIndex()
        if idx == len(self._pages) - 2:
            # Toolchain page -> start install
            self._go_to(idx + 1)
            self._on_install_clicked()
            return
        if idx >= len(self._pages) - 1:
            self.close()
            return
        if idx == 1:
            # Validate components/cpm project dir before moving on.
            catalog = {it.id: it for it in default_catalog()}
            selected = [cid for cid, cb in self._item_checks.items() if cb.isChecked()]
            cpm_specs = [catalog[c].cpm_spec for c in selected if catalog[c].kind == "cpm_package" and catalog[c].cpm_spec]
            if cpm_specs:
                proj_dir = Path(self._proj_edit.text().strip()).expanduser()
                if not self._proj_edit.text().strip() or not proj_dir.exists() or not proj_dir.is_dir():
                    QMessageBox.warning(self, "Project directory", "Select a valid CPM project directory for the selected CPM packages.")
                    return
        self._refresh_summary()
        self._go_to(idx + 1)

    def _is_busy(self) -> bool:
        return bool(self._worker and self._worker.isRunning())

    def _set_busy(self, busy: bool):
        self._btn_back.setEnabled(not busy and self._stack.currentIndex() > 0)
        self._btn_next.setEnabled(not busy)
        self._btn_cancel.setEnabled(not busy)
        for w in (getattr(self, "_btn_install_now", None), getattr(self, "_btn_install_tc", None), getattr(self, "_btn_install_python", None), getattr(self, "_btn_uninstall", None)):
            if w is not None:
                w.setEnabled(not busy)
        idx = self._stack.currentIndex()
        self._btn_back.setEnabled(not busy and idx > 0)
        if busy:
            self._btn_next.setText("Please wait...")
        else:
            self._go_to(idx)

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------

    def _build_welcome_page(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)
        root.addWidget(self._set_page_title("Welcome", "Choose where to install. Python can be installed automatically if missing."))

        intro = QLabel(
            "<b>Required for compiling Cpyte programs:</b> a working <code>cpyte</code> and a C toolchain "
            "(clang + C standard library). Python is required to run the <code>cpyte</code>/<code>cpm</code> CLIs."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#eff6ff;border:1px solid #bfdbfe;border-radius:6px;padding:10px;color:#1e3a8a;")
        root.addWidget(intro)

        scope_box = QGroupBox("Install scope")
        scope_layout = QVBoxLayout(scope_box)
        self._scope_group = QButtonGroup(self)
        self._rb_user = QRadioButton("Home / user install (recommended, no administrator rights)")
        self._rb_system = QRadioButton("System-wide install (may require administrator / root)")
        self._scope_group.addButton(self._rb_user, 0)
        self._scope_group.addButton(self._rb_system, 1)
        (self._rb_system if self._state.scope == "system" else self._rb_user).setChecked(True)
        scope_layout.addWidget(self._rb_user)
        scope_layout.addWidget(self._rb_system)
        root.addWidget(scope_box)

        py_box = QGroupBox("Python")
        py_layout = QVBoxLayout(py_box)
        py_layout.setSpacing(6)
        self._chk_install_python = QCheckBox("Install Python 3 if it is not available (recommended)")
        self._chk_install_python.setChecked(not self._profile.host_pip_available)
        py_layout.addWidget(self._chk_install_python)
        self._py_status = QLabel()
        self._py_status.setWordWrap(True)
        self._py_status.setStyleSheet("color:#475569; font-weight:normal;")
        py_layout.addWidget(self._py_status)
        py_row = QHBoxLayout()
        self._btn_install_python = QPushButton("Install Python now")
        self._btn_install_python.setObjectName("secondaryBtn")
        self._btn_install_python.clicked.connect(self._on_install_python_clicked)
        py_row.addWidget(self._btn_install_python)
        py_row.addStretch(1)
        py_layout.addLayout(py_row)
        root.addWidget(py_box)
        self._update_python_status()

        root.addStretch(1)
        return w

    def _build_components_page(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)
        root.addWidget(self._set_page_title("Components", "Select what to install. Cpyte is required; the rest are optional."))

        items_box = QGroupBox("Packages")
        items_layout = QVBoxLayout(items_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setSpacing(2)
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
            desc.setStyleSheet("color:#64748b; margin-left:24px; margin-bottom:6px; font-weight:normal; font-size:12px;")
            inner_layout.addWidget(desc)
        inner_layout.addStretch(1)
        scroll.setWidget(inner)
        items_layout.addWidget(scroll)
        root.addWidget(items_box, 1)

        proj_box = QGroupBox("CPM project directory (only for selected CPM packages)")
        proj_layout = QHBoxLayout(proj_box)
        self._proj_edit = QLineEdit(self._state.project_dir or str(Path.cwd()))
        btn_browse = QPushButton("Browse…")
        btn_browse.setObjectName("secondaryBtn")
        btn_browse.clicked.connect(self._browse_project)
        proj_layout.addWidget(self._proj_edit, 1)
        proj_layout.addWidget(btn_browse)
        root.addWidget(proj_box)
        return w

    def _build_toolchain_page(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)
        root.addWidget(self._set_page_title("Toolchain", "Optional but recommended: install clang/LLVM and libraries needed to compile Cpyte programs."))

        status_box = QGroupBox("Detected")
        status_layout = QVBoxLayout(status_box)
        self._tc_info = QLabel()
        self._tc_info.setWordWrap(True)
        self._tc_info.setTextFormat(Qt.TextFormat.RichText)
        self._tc_info.setStyleSheet("color:#475569; font-weight:normal;")
        status_layout.addWidget(self._tc_info)
        root.addWidget(status_box)

        opts = QGroupBox("Options")
        opts_layout = QVBoxLayout(opts)
        self._chk_install_toolchain = QCheckBox("Install / update C toolchain during setup")
        self._chk_install_toolchain.setChecked(not bool(self._profile.clang_found))
        self._chk_tc_libs = QCheckBox("Also install GMP / MPFR / OpenSSL dev libraries")
        self._chk_tc_libs.setChecked(True)
        self._chk_tc_binary = QCheckBox("Allow official LLVM binary fallback (per-user, no admin)")
        self._chk_tc_binary.setChecked(True)
        for cb in (self._chk_install_toolchain, self._chk_tc_libs, self._chk_tc_binary):
            opts_layout.addWidget(cb)
        root.addWidget(opts)

        actions = QHBoxLayout()
        self._btn_install_tc = QPushButton("Install toolchain now")
        self._btn_install_tc.setObjectName("secondaryBtn")
        self._btn_install_tc.clicked.connect(self._on_install_toolchain_clicked)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._on_refresh)
        actions.addWidget(self._btn_install_tc)
        actions.addWidget(btn_refresh)
        actions.addStretch(1)
        root.addLayout(actions)

        hints = hints_for_os(self._profile.os_name, os_id=self._profile.os_id, is_immutable=self._profile.is_immutable, brew_path=self._profile.brew_found)
        details = QGroupBox("Manual commands (advanced)")
        details_layout = QVBoxLayout(details)
        cmd = QPlainTextEdit()
        cmd.setReadOnly(True)
        cmd.setPlainText("\n".join(hints.commands))
        cmd.setMaximumHeight(90)
        cmd.setStyleSheet("QPlainTextEdit{background:#f8fafc;color:#334155;font-size:11px;}")
        details_layout.addWidget(cmd)
        root.addWidget(details)

        self._update_toolchain_info()
        root.addStretch(1)
        return w

    def _build_install_page(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)
        root.addWidget(self._set_page_title("Install", "Review progress below. You can also manage installed packages."))

        self._summary_label = QLabel()
        self._summary_label.setWordWrap(True)
        self._summary_label.setStyleSheet("background:#ffffff;border:1px solid #dbe2ea;border-radius:6px;padding:10px;color:#334155;")
        root.addWidget(self._summary_label)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setFormat("Ready")
        root.addWidget(self._progress)

        self._status_label = QLabel("Click Next on the previous page to start installation.")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet("color:#475569;")
        root.addWidget(self._status_label)

        self._install_log = QPlainTextEdit()
        self._install_log.setReadOnly(True)
        self._install_log.setPlaceholderText("Installation output will appear here…")
        self._install_log.setMinimumHeight(140)
        root.addWidget(self._install_log, 1)

        mgr = QGroupBox("Manage installed Cpyte packages (current environment)")
        mgr_layout = QVBoxLayout(mgr)
        mgr_layout.setSpacing(6)
        self._mgr_table = QTableWidget(0, 2)
        self._mgr_table.setHorizontalHeaderLabels(["Package", "Version"])
        self._mgr_table.horizontalHeader().setStretchLastSection(True)
        self._mgr_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._mgr_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._mgr_table.setMaximumHeight(120)
        mgr_layout.addWidget(self._mgr_table)
        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Refresh list")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._refresh_manager_table)
        self._btn_uninstall = QPushButton("Uninstall selected")
        self._btn_uninstall.setObjectName("dangerBtn")
        self._btn_uninstall.clicked.connect(self._on_uninstall_selected)
        self._btn_install_now = QPushButton("Run install now")
        self._btn_install_now.setObjectName("secondaryBtn")
        self._btn_install_now.clicked.connect(self._on_install_clicked)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(self._btn_uninstall)
        btn_row.addStretch(1)
        btn_row.addWidget(self._btn_install_now)
        mgr_layout.addLayout(btn_row)
        root.addWidget(mgr)
        return w

    # ------------------------------------------------------------------
    # Actions / state
    # ------------------------------------------------------------------

    def _selected_scope(self) -> str:
        return "system" if self._rb_system.isChecked() else "user"

    def _browse_project(self):
        d = QFileDialog.getExistingDirectory(self, "Select project directory", self._proj_edit.text())
        if d:
            self._proj_edit.setText(d)

    def _append_install_log(self, text: str):
        self._install_log.appendPlainText(text)
        sb = self._install_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _append_mgr_log(self, text: str):
        self._install_log.appendPlainText(text)
        sb = self._install_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_progress(self, current: int, total: int, status: str):
        total = max(total, 1)
        pct = max(0, min(100, int(current * 100 / total)))
        self._progress.setRange(0, 100)
        self._progress.setValue(pct)
        if status:
            self._status_label.setText(status)
            self._progress.setFormat(f"{pct}% — {status}")
        else:
            self._progress.setFormat(f"{pct}%")

    def _update_python_status(self):
        p = self._profile
        py = p.host_python_exe or p.python_exe
        pip = "yes" if p.host_pip_available else "no"
        self._py_status.setText(
            f"Detected Python: <code>{py}</code><br>"
            f"pip available: <b>{pip}</b><br>"
            f"Note: this installer can install Python system/user-wide; the running app may need a restart to use a newly installed Python."
        )

    def _update_toolchain_info(self):
        if not hasattr(self, "_tc_info"):
            return
        p = self._profile
        bits = [
            f"OS: <b>{p.os_pretty}</b> ({p.arch})"
            + (f" · {p.os_id}" if p.os_id else "")
            + (" · <b>immutable</b>" if p.is_immutable else ""),
            f"clang: <code>{p.clang_found or 'not found'}</code> · gcc/cc: <code>{p.gcc_found or 'not found'}</code>",
            f"Homebrew: <code>{p.brew_found or 'not found'}</code> · winget: {p.winget_found} · choco: {p.choco_found} · vcpkg: {p.vcpkg_found}",
            "Headers: "
            f"gmp.h={'yes' if p.gmp_header_found else 'no'}, "
            f"mpfr.h={'yes' if p.mpfr_header_found else 'no'}, "
            f"openssl/ssl.h={'yes' if p.openssl_header_found else 'no'}",
        ]
        self._tc_info.setText("<br>".join(bits))

    def _refresh_summary(self):
        if not hasattr(self, "_summary_label"):
            return
        catalog = {it.id: it for it in default_catalog()}
        selected = [catalog[cid].label for cid, cb in self._item_checks.items() if cb.isChecked() and cid in catalog]
        scope = "System-wide" if self._selected_scope() == "system" else "Home / user"
        py = "yes" if getattr(self, "_chk_install_python", None) and self._chk_install_python.isChecked() else "no"
        tc = "yes" if getattr(self, "_chk_install_toolchain", None) and self._chk_install_toolchain.isChecked() else "no"
        self._summary_label.setText(
            f"<b>Scope:</b> {scope}<br>"
            f"<b>Install Python if missing:</b> {py}<br>"
            f"<b>Install/update toolchain:</b> {tc}<br>"
            f"<b>Components:</b> {', '.join(selected) if selected else '(none)'}"
        )

    def _on_refresh(self):
        self._profile = collect_system_profile()
        self._update_toolchain_info()
        self._update_python_status()
        self._refresh_summary()

    def _refresh_manager_table(self):
        self._mgr_table.setRowCount(0)
        rows = list_installed_cpyte_related()
        for i, (name, ver) in enumerate(rows):
            self._mgr_table.insertRow(i)
            self._mgr_table.setItem(i, 0, QTableWidgetItem(name))
            self._mgr_table.setItem(i, 1, QTableWidgetItem(ver))

    def _on_install_python_clicked(self):
        if self._is_busy():
            return
        p = self._profile
        scope = self._selected_scope()
        def run(log, progress):
            progress(0, 1, "Installing Python…")
            res = attempt_install_python(p.os_name, p.is_admin, log=log, scope=scope, is_immutable=p.is_immutable)
            progress(1, 1, "Python install finished" if res.ok else "Python install failed")
            return res.ok
        self._start_worker(run, "Python install", on_done=self._after_simple_action)

    def _on_install_toolchain_clicked(self):
        if self._is_busy():
            return
        p = self._profile
        scope = self._selected_scope()
        install_libs = self._chk_tc_libs.isChecked()
        allow_binary = self._chk_tc_binary.isChecked()
        def run(log, progress):
            progress(0, 1, "Installing C toolchain…")
            res = attempt_install_system_toolchain(
                p.os_name, p.is_admin, log=log, scope=scope,
                install_libs=install_libs, allow_binary_fallback=allow_binary,
                is_immutable=p.is_immutable, os_id=p.os_id,
            )
            progress(1, 1, "Toolchain install finished" if res.ok else "Toolchain install failed")
            return res.ok
        self._start_worker(run, "Toolchain install", on_done=self._after_simple_action)

    def _after_simple_action(self, ok: bool, summary: str):
        self._profile = collect_system_profile()
        self._update_toolchain_info()
        self._update_python_status()
        self._refresh_manager_table()
        self._refresh_summary()
        if ok:
            QMessageBox.information(self, summary, f"{summary} completed.")
        else:
            QMessageBox.warning(self, summary, f"{summary} did not complete successfully. Review the output log.")

    def _start_worker(self, fn, summary: str, on_done):
        if self._is_busy():
            QMessageBox.warning(self, "Busy", "Another operation is already running.")
            return
        # Show progress/log page.
        self._go_to(len(self._pages) - 1)
        self._install_log.clear()
        self._progress.setValue(0)
        self._progress.setFormat("Starting…")
        self._status_label.setText(f"Running: {summary}")
        self._set_busy(True)
        self._worker = WorkerThread(fn, summary)
        self._worker.log.connect(self._append_install_log)
        self._worker.progress.connect(self._on_progress)
        def done(ok: bool, s: str):
            self._set_busy(False)
            self._worker = None
            on_done(ok, s)
        self._worker.finished_ok.connect(done)
        self._worker.start()

    def _on_install_clicked(self):
        if self._is_busy():
            return

        scope = self._selected_scope()
        catalog = {it.id: it for it in default_catalog()}
        selected = [cid for cid, cb in self._item_checks.items() if cb.isChecked()]
        if not selected and not self._chk_install_python.isChecked() and not self._chk_install_toolchain.isChecked():
            QMessageBox.information(self, "Nothing selected", "Select Python, toolchain, or at least one component.")
            return

        pip_specs: list[str] = []
        cpm_specs: list[tuple[str, str]] = []
        proj_dir = Path(self._proj_edit.text().strip()).expanduser().resolve() if self._proj_edit.text().strip() else Path.cwd()

        for cid in selected:
            item = catalog[cid]
            if item.kind == "pip" and item.pip_spec:
                pip_specs.append(item.pip_spec)
            elif item.kind == "cpm_package" and item.cpm_spec:
                if not proj_dir.exists() or not proj_dir.is_dir():
                    QMessageBox.critical(self, "Invalid project directory", f"Select a valid directory for CPM packages:\n{proj_dir}")
                    return
                cpm_specs.append((item.cpm_spec, str(proj_dir)))

        self._state.scope = scope
        self._state.project_dir = str(proj_dir)
        self._state.last_selected_items = selected
        save_state(self._state)
        self._refresh_summary()

        do_python = self._chk_install_python.isChecked()
        do_tc = self._chk_install_toolchain.isChecked()
        install_libs = self._chk_tc_libs.isChecked()
        allow_binary = self._chk_tc_binary.isChecked()

        steps: list[tuple[str, Callable]] = []
        p = self._profile
        if do_python:
            steps.append(("Install Python", lambda log: attempt_install_python(p.os_name, p.is_admin, log=log, scope=scope, is_immutable=p.is_immutable).ok))
        if pip_specs:
            steps.append((f"Install pip packages ({len(pip_specs)})", lambda log, specs=pip_specs: pip_install_specs(specs, scope=scope, log=log).ok))
        if cpm_specs:
            def run_cpm(log, specs=cpm_specs):
                if not cpm_command_available():
                    log("ERROR: `cpm` not found on PATH. Install cpyte-cpm first.")
                    return False
                ok_all = True
                for spec, pdir in specs:
                    log(f"--- cpm add {spec} (in {pdir}) ---")
                    if not run_cpm_add(spec, Path(pdir), log=log).ok:
                        ok_all = False
                return ok_all
            steps.append((f"Install CPM packages ({len(cpm_specs)})", run_cpm))
        if do_tc:
            steps.append(("Install C toolchain", lambda log: attempt_install_system_toolchain(
                p.os_name, p.is_admin, log=log, scope=scope,
                install_libs=install_libs, allow_binary_fallback=allow_binary,
                is_immutable=p.is_immutable, os_id=p.os_id,
            ).ok))
        if not steps:
            steps.append(("Nothing to do", lambda log: True))

        def run(log, progress):
            total = len(steps)
            ok_all = True
            log(f"Scope: {scope}")
            log(f"Python: {sys.executable}")
            log("")
            for i, (label, fn) in enumerate(steps, start=1):
                progress(i - 1, total, label)
                log(f"=== [{i}/{total}] {label} ===")
                try:
                    ok = bool(fn(log))
                except Exception as e:
                    log(f"Error: {e}")
                    ok = False
                if not ok:
                    ok_all = False
                    log(f"Step failed: {label}")
                log("")
            progress(total, total, "Completed" if ok_all else "Completed with errors")
            log("=== Finished ===")
            return ok_all

        def done(ok: bool, summary: str):
            self._refresh_manager_table()
            self._profile = collect_system_profile()
            self._update_toolchain_info()
            self._update_python_status()
            self._refresh_summary()
            if ok:
                self._status_label.setText("Setup completed successfully.")
                QMessageBox.information(self, "Setup complete", "Installation completed successfully.")
            else:
                self._status_label.setText("Setup finished with errors. Review the output log.")
                QMessageBox.warning(self, "Setup finished with errors", "One or more steps failed. Review the output log.")

        self._start_worker(run, "Setup", on_done=done)

    def _on_uninstall_selected(self):
        if self._is_busy():
            return
        rows = sorted({idx.row() for idx in self._mgr_table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "No selection", "Select one or more packages to uninstall.")
            return
        names = [self._mgr_table.item(r, 0).text() for r in rows if self._mgr_table.item(r, 0)]
        names = [n for n in names if n]
        if not names:
            return
        ret = QMessageBox.question(self, "Confirm uninstall", "Uninstall the following packages?\n\n" + "\n".join(names))
        if ret != QMessageBox.StandardButton.Yes:
            return

        def run(log, progress):
            progress(0, 1, "Uninstalling packages…")
            res = pip_uninstall_packages(names, log=log)
            progress(1, 1, "Uninstall finished" if res.ok else "Uninstall failed")
            return res.ok

        def done(ok: bool, _summary: str):
            self._refresh_manager_table()
            if ok:
                QMessageBox.information(self, "Uninstall", "Uninstall completed.")
            else:
                QMessageBox.warning(self, "Uninstall", "Uninstall finished with errors.")

        self._start_worker(run, "Uninstall", on_done=done)
