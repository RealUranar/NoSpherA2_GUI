import os, shlex, subprocess, sys, time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.forms import SCHEMA, FlagForm, build_argv
from nosgui.runner import Runner
from nosgui.viewer import CubeViewer

# the zip's launcher names its bundled library; otherwise the development build
DEFAULT_DLL = os.environ.get("NOSGUI_LIB", r"C:\Users\Lukas\source\repos\NoSpherA2_TEST\build\release-windows\Src\dll\NoSpherA2.dll")
ONE_SHOT = {f["flag"] for f in SCHEMA if f["one_shot"]}


class Main(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NoSpherA2")
        self.settings = QtCore.QSettings("AKL", "nosgui")
        self.form = FlagForm()
        # a zip's launcher names its own library; a remembered path may belong to an older unpacked copy
        saved = self.settings.value("dll", "")
        bundled = "NOSGUI_LIB" in os.environ
        self.dll = QtWidgets.QLineEdit(saved if saved and Path(saved).is_file() and not bundled else DEFAULT_DLL)
        self.cwd = QtWidgets.QLineEdit(placeholderText="working directory (default: folder of -wfn)")
        self.extra = QtWidgets.QLineEdit(placeholderText="extra arguments, passed verbatim")
        self.preview = QtWidgets.QPlainTextEdit(readOnly=True, maximumHeight=70)
        self.run_btn = QtWidgets.QPushButton("Run")
        self.cancel_btn = QtWidgets.QPushButton("Cancel", enabled=False)
        self.log = QtWidgets.QPlainTextEdit(readOnly=True)
        self.log.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.log.setMaximumBlockCount(50000)
        self.cubes = QtWidgets.QListWidget()
        self.viewer = CubeViewer()
        self.runner = Runner(self)

        opts = QtWidgets.QFormLayout()
        for label, edit, pick in (("DLL", self.dll, self._pick_dll), ("Folder", self.cwd, self._pick_cwd)):
            row = QtWidgets.QHBoxLayout()
            row.addWidget(edit)
            btn = QtWidgets.QToolButton(text="…")
            btn.clicked.connect(pick)
            row.addWidget(btn)
            opts.addRow(label, row)
        opts.addRow("Extra", self.extra)
        opts.addRow("Command", self.preview)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.run_btn)
        buttons.addWidget(self.cancel_btn)
        left = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(left)
        lay.addWidget(self.form, 1)
        lay.addLayout(opts)
        lay.addLayout(buttons)

        view = QtWidgets.QSplitter()
        view.addWidget(self.cubes)
        view.addWidget(self.viewer)
        view.setSizes([180, 700])
        self.right = QtWidgets.QTabWidget()
        self.right.addTab(self.log, "Log")
        self.right.addTab(view, "Cube viewer")
        split = QtWidgets.QSplitter()
        split.addWidget(left)
        split.addWidget(self.right)
        split.setSizes([700, 800])
        self.setCentralWidget(split)

        menu = self.menuBar().addMenu("&File")
        menu.addAction("&Open cube…", self._open_cube, QtGui.QKeySequence.Open)
        menu.addAction("&Copy command", lambda: QtWidgets.QApplication.clipboard().setText(self.preview.toPlainText()))
        menu.addAction("&Quit", self.close, QtGui.QKeySequence.Quit)

        self.form.changed.connect(self._update)
        self.extra.textChanged.connect(self._update)
        self.run_btn.clicked.connect(self._run)
        self.cancel_btn.clicked.connect(self.runner.cancel)
        self.runner.output.connect(self._append)
        self.runner.done.connect(self._done)
        self.cubes.itemDoubleClicked.connect(lambda it: self._show(it.data(QtCore.Qt.UserRole)))
        self._update()

    def argv(self):
        return build_argv(self.form.chosen(), self.extra.text())

    def _update(self):
        argv = self.argv()
        self.preview.setPlainText(subprocess.list2cmdline(["NoSpherA2.exe", *argv]) if os.name == "nt"
                                  else shlex.join(["NoSpherA2", *argv]))
        shots = ONE_SHOT & set(self.form.chosen())
        self.statusBar().showMessage(
            f"Several one-shot flags ({', '.join(sorted(shots))}): only the first runs." if len(shots) > 1 else "")

    def _folder(self):
        """The job's working directory: the Folder box, else the folder of an absolute -wfn path."""
        if self.cwd.text().strip():
            return Path(self.cwd.text().strip()).resolve()
        wfn = self.form.value("-wfn")
        return Path(wfn[0]).parent if wfn and Path(wfn[0]).is_absolute() else Path.cwd()

    def _run(self):
        dll, cwd = Path(self.dll.text().strip()).resolve(), self._folder()
        if not dll.is_file():
            return QtWidgets.QMessageBox.warning(self, "NoSpherA2", f"DLL not found:\n{dll}")
        if not cwd.is_dir():
            return QtWidgets.QMessageBox.warning(self, "NoSpherA2", f"Folder not found:\n{cwd}")
        self.log.clear()
        self.started = time.time()
        try:
            self.runner.start(dll, cwd, self.argv())
        except ValueError as e:
            return QtWidgets.QMessageBox.warning(self, "NoSpherA2", str(e))
        self.settings.setValue("dll", str(dll))
        wfn = self.form.value("-wfn")
        self.job_dirs = {cwd, (cwd / wfn[0]).resolve().parent if wfn else cwd}
        self.right.setCurrentIndex(0)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)

    def _append(self, text):
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.ensureCursorVisible()

    def _done(self, code, crashed):
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._append("\n--- worker crashed or was cancelled ---\n" if crashed else f"\n--- finished with code {code} ---\n")
        new = sorted({p for d in self.job_dirs for ext in ("*.cube", "*.cubeb") for p in d.glob(ext)
                      if p.stat().st_mtime >= self.started - 1})
        for p in new:
            self._list(p)
        if new:
            self._show(new[0])

    def _list(self, path):
        it = QtWidgets.QListWidgetItem(path.name)
        it.setData(QtCore.Qt.UserRole, path)
        it.setToolTip(str(path))
        self.cubes.addItem(it)

    def _show(self, path):
        try:
            self.viewer.load(path)
        except Exception as e:  # any unreadable file: report it, keep the window
            return QtWidgets.QMessageBox.warning(self, "Cube", f"{path}\n{e}")
        self.right.setCurrentIndex(1)

    def _open_cube(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open cube", str(self._folder()), "Cube (*.cube *.cubeb)")
        if path:
            self._list(Path(path))
            self._show(Path(path))

    def _pick_dll(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "NoSpherA2 library", self.dll.text(), "Library (*.dll *.so *.dylib)")
        if path:
            self.dll.setText(path)

    def _pick_cwd(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Working directory", str(self._folder()))
        if path:
            self.cwd.setText(path)

    def closeEvent(self, e):
        if self.runner.running():
            self.runner.cancel()
            self.runner.proc.waitForFinished(3000)
        super().closeEvent(e)


def run():
    app = QtWidgets.QApplication(sys.argv)
    w = Main()
    w.resize(1500, 900)
    w.show()
    sys.exit(app.exec())
