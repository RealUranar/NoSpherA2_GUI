"""The main window's helpers: where the library is, example working copies, a call off the GUI thread, and the
"Project" tree (structure, inputs, then one node per job with its outputs; a tick shows an output in the 3D view)."""
import os, shutil, threading, time
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui import theme
from nosgui.workflow import EXAMPLES

REPO = Path(__file__).resolve().parents[2]
DEV_LIB = REPO / ".nos-bin" / ("win/NoSpherA2.dll" if os.name == "nt" else "linux/libNoSpherA2.so")
STRUCTURE_EXT = {".xyz", ".molden", ".input", ".fchk", ".fch", ".wfn", ".wfx", ".cif", ".gbw", ".mp2nat", ".nat", ".mmcif", ".pdb", ".ent"}
KIND_ICON = {"cube": "isosurface", "surface": "surface", "tsc": "tsc", "nbo": "table", "fingerprint": "chart",
             "table": "table", "wavefunction": "wavefunction", "log": "file", "other": "file", "points": "analysis",
             "structure": "wavefunction", "frequencies": "table",
             **dict.fromkeys(("charges", "bond_indices", "eqc", "interaction", "polarizability", "critical_points", "basins", "pda"), "table"),
             **dict.fromkeys(("bond_profile", "fractal", "reaction", "scan"), "chart")}
STATUS_ICON = {"queued": "queue", "running": "run", "done": "check", "stopped": "check", "failed": "error",
               "cancelled": "stop"}
ROLE = QtCore.Qt.UserRole


def find_library(saved=""):
    """NOSGUI_LIB (a bundle's launcher) > the saved choice > the development build; None when none exists."""
    for p in (os.environ.get("NOSGUI_LIB"), saved, DEV_LIB):
        if p and Path(p).is_file():
            return Path(p)
    return None


def is_library(path):
    """True for a file that starts like a shared library (PE, ELF, Mach-O); the worker checks the rest."""
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except OSError:
        return False
    return head[:2] == b"MZ" or head in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def settings_for(scope=None):
    """(QSettings, data folder) of the app. NOSGUI_SETTINGS (or `scope`) keeps a test run off the owner's settings:
    an .ini path (data next to it) or an application name under the AKL organisation."""
    scope = scope or os.environ.get("NOSGUI_SETTINGS", "")
    if scope.lower().endswith(".ini"):
        return QtCore.QSettings(scope, QtCore.QSettings.IniFormat), Path(scope).parent / "data"
    s = QtCore.QSettings("AKL", scope or "nosgui")
    return s, None if not scope else Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.GenericDataLocation)) / "AKL" / scope


def job_env(lib):
    """DUSK's .gbs basis files (ECPs of -occ, -eqc_basis) for jobs: the folder basis/ beside the library, unless
    DUSK_BASIS_DIR is set. DUSK itself looks beside the executable, which is python.exe here."""
    d = lib and Path(lib).parent / "basis"
    return {"DUSK_BASIS_DIR": str(d)} if d and d.is_dir() and not os.environ.get("DUSK_BASIS_DIR") else {}


def example_root(folder, data_dir):
    """A writable copy of a bundled example under data_dir/examples, made on first use (NoSpherA2 writes next to
    the wavefunction, and an installed package may be read-only). Returns the root that holds <folder>.
    A bundled file that changed since (a newer version of the app) or went missing is copied again; results stay."""
    root = Path(data_dir) / "examples"
    for src in (EXAMPLES / folder).rglob("*"):
        dst = root / folder / src.relative_to(EXAMPLES / folder)
        s = src.stat()
        if src.is_file() and (not dst.is_file() or (dst.stat().st_size, dst.stat().st_mtime_ns) != (s.st_size, s.st_mtime_ns)):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)  # copyfile: not the read-only bit
            os.utime(dst, ns=(s.st_atime_ns, s.st_mtime_ns))  # the stamp the next call compares
    return root


def duration(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min {s:02d} s" if m else f"{s} s"


class Call(QtCore.QObject):
    """fn() in a thread; done(result, error) arrives on the GUI thread."""
    done = QtCore.Signal(object, object)

    def __init__(self, fn, on_done, parent):
        super().__init__(parent)
        self.done.connect(on_done, QtCore.Qt.QueuedConnection)
        self.done.connect(self.deleteLater, QtCore.Qt.QueuedConnection)
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()

    def _run(self, fn):
        try:
            r, e = fn(), None
        except Exception as x:  # shown to the user as a banner
            r, e = None, x
        self.done.emit(r, e)


class ProjectTree(QtWidgets.QTreeWidget):
    """Items carry ROLE = ("output", output dict) | ("job", id) | ("file", path); ROLE + 1 = icon name."""
    toggled = QtCore.Signal(dict, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setColumnCount(2)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.setTextElideMode(QtCore.Qt.ElideMiddle)  # "Surface coloured … (Hirshfeld_surface_esp.obj)": both ends say what it is
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.setAccessibleName("Project")
        self.structure = self._top("Structure", "molecule")
        self.inputs = self._top("Inputs", "folder")
        self.opened = self.folder = None
        self.jobs = {}
        self.set_structure(None)
        self.set_inputs({})
        self.itemChanged.connect(self._changed)

    def _top(self, text, icon):
        it = QtWidgets.QTreeWidgetItem(self, [text])
        self._icon(it, icon)
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setExpanded(True)
        return it

    def _icon(self, it, name):
        it.setData(0, ROLE + 1, name)
        it.setIcon(0, theme.icon(name, "text_muted" if name in ("file", "folder") else None))

    def retheme(self):
        it = QtWidgets.QTreeWidgetItemIterator(self)
        while it.value():
            if name := it.value().data(0, ROLE + 1):
                self._icon(it.value(), name)
            it += 1

    @staticmethod
    def _hint(parent, text):
        parent.takeChildren()
        it = QtWidgets.QTreeWidgetItem(parent, [text])
        it.setToolTip(0, text)
        it.setForeground(0, QtWidgets.QApplication.palette().placeholderText())
        it.setFlags(QtCore.Qt.ItemIsEnabled)
        it.setFirstColumnSpanned(True)

    def set_structure(self, path, atoms=0):
        if path is None:
            return self._hint(self.structure, "None yet: open a file or pick a task")
        self.structure.takeChildren()
        it = QtWidgets.QTreeWidgetItem(self.structure, [Path(path).name, f"{atoms} atom{'s' * (atoms != 1)}"])
        it.setToolTip(0, str(path))
        it.setData(0, ROLE, ("file", str(path)))
        self._icon(it, "molecule")

    def set_inputs(self, labelled):
        """labelled: {label: path}, empty paths left out."""
        files = {k: v for k, v in labelled.items() if v}
        if not files:
            return self._hint(self.inputs, "Files you give a task appear here")
        self.inputs.takeChildren()
        for label, p in files.items():
            it = QtWidgets.QTreeWidgetItem(self.inputs, [Path(p).name])
            it.setToolTip(0, f"{label}\n{p}")
            it.setFirstColumnSpanned(True)
            it.setData(0, ROLE, ("file", str(p)))
            self._icon(it, "file")

    def update_job(self, j):
        it = self.jobs.get(j["id"])
        if it is None:
            it = self.jobs[j["id"]] = QtWidgets.QTreeWidgetItem(self, [j["title"] or "Job"])
            it.setData(0, ROLE, ("job", j["id"]))
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
        started = j.get("started")
        it.setText(1, time.strftime("%H:%M", time.localtime(started)) if started else j["status"])
        it.setToolTip(0, f"{j['title']}: {j['status']}\n{j.get('cwd', '')}")
        self._icon(it, STATUS_ICON.get(j["status"], "queue"))
        return it

    def drop_unstarted(self, ids):
        """Nodes of jobs taken out of the queue before they ran (ids: the jobs still in it)."""
        for i in [i for i, it in self.jobs.items() if i not in ids and it.text(1) == "queued"]:
            self.takeTopLevelItem(self.indexOfTopLevelItem(self.jobs.pop(i)))

    def set_folder(self, files, more, folder):
        """The files of the project folder under one node, but those listed already: a map or surface with its tick, any
        other opens by a double-click; more: how many are left out."""
        at, now = self.verticalScrollBar().value(), self.currentItem()
        now = now.data(0, ROLE) if now is not None and now.parent() is self.folder is not None else None
        now = now and str(now[1]["path"] if now[0] == "output" else now[1])  # the row selected stays selected
        if self.folder is None:
            self.folder = self._top("Files in the folder", "folder")
        self.folder.takeChildren()
        self.folder.setToolTip(0, str(folder))
        self.blockSignals(True)
        for o in files:
            if self.items_for(o["path"]):
                continue
            if o["kind"] in ("cube", "surface"):
                it = self._output(self.folder, o, True)
                it.setText(0, Path(o["path"]).name)  # a list of files: the kind is in the tooltip
                if str(o["path"]) == now:
                    self.setCurrentItem(it)
                continue
            it = QtWidgets.QTreeWidgetItem(self.folder, [Path(o["path"]).name])
            if str(o["path"]) == now:
                self.setCurrentItem(it)
            it.setToolTip(0, f"{o['label']}\n{o['path']}" + "\nDouble-click to open" * (o["kind"] != "other"))
            it.setFirstColumnSpanned(True)
            it.setData(0, ROLE, ("file", str(o["path"])))
            self._icon(it, KIND_ICON.get(o["kind"], "file"))
        if more:
            it = QtWidgets.QTreeWidgetItem(self.folder, [f"and {more} more: use Open file…"])
            it.setFlags(QtCore.Qt.ItemIsEnabled)
        self.blockSignals(False)
        if not self.folder.childCount():
            self._hint(self.folder, "No other files the window can open" if files else "No file the window can open yet")
        self.executeDelayedItemsLayout()  # the scroll bar's range counts the new rows
        self.verticalScrollBar().setValue(at)

    def forget(self, keep):
        """Another project folder: its jobs (but the ids to keep), opened files and file list leave the tree."""
        for i in [i for i in self.jobs if i not in keep]:
            self.remove_node(self.jobs[i])
        for it in (self.opened, self.folder):
            if it is not None:
                self.invisibleRootItem().removeChild(it)
        self.opened = self.folder = None

    def remove_node(self, it):
        """Takes a job's node or an opened file out of the list; returns the outputs that were under it."""
        outs, todo = [], [it]
        while todo:
            x = todo.pop()
            d = x.data(0, ROLE)
            if d and d[0] == "output":
                outs.append(d[1])
            todo += [x.child(i) for i in range(x.childCount())]
        d = it.data(0, ROLE)
        if d and d[0] == "job":
            self.jobs.pop(d[1], None)
        (it.parent() or self.invisibleRootItem()).removeChild(it)
        if self.opened is not None and not self.opened.childCount():
            self.invisibleRootItem().removeChild(self.opened)
            self.opened = None
        return outs

    def set_outputs(self, j, outputs, displayable):
        it = self.update_job(j)
        it.takeChildren()
        self.blockSignals(True)
        groups = {}  # an output's "group" (and "group_note", the second column): a folded node holding its files
        for o in outputs:
            if (g := o.get("group")) and g not in groups:
                groups[g] = QtWidgets.QTreeWidgetItem(it, [g, o.get("group_note", "")])
                groups[g].setToolTip(0, g)
                self._icon(groups[g], "folder")
            self._output(groups[g] if g else it, o, displayable(o))
        self.blockSignals(False)
        for other in self.jobs.values():  # the newest job open, earlier ones folded: a short list, not a wall of rows
            other.setExpanded(other is it)
        if not outputs:
            self._hint(it, "No new files")

    def drop_unread(self, path):
        """An opened file that cannot be read leaves the list: there is nothing to tick. Later: its row may be sending the tick now."""
        def drop():
            for it in [it for it in self.items_for(path) if self.opened is not None and it.parent() is self.opened]:
                self.remove_node(it)
        QtCore.QTimer.singleShot(0, self, drop)

    def add_opened(self, o, can_show):
        if self.opened is None:
            self.opened = self._top("Opened files", "open")
        self.blockSignals(True)
        it = self._output(self.opened, o, can_show)
        self.blockSignals(False)
        return it

    def _output(self, parent, o, can_show):
        it = QtWidgets.QTreeWidgetItem(parent)
        it.setData(0, ROLE, ("output", o))
        self._icon(it, KIND_ICON.get(o["kind"], "file"))
        if can_show:
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(0, QtCore.Qt.Unchecked)
        it.setFirstColumnSpanned(True)  # no second value: its room is the name's
        self._name(it, o)
        return it

    @staticmethod
    def _name(it, o):
        """The row's words. An output a later run wrote over names that run and has no tick: it would draw that run's data."""
        name = Path(o["path"]).name
        short = name if o["kind"] in ("log", "other") else o["label"]
        text = o.get("declared") or short  # the task's words first; in a group the node says them, its files are short
        # with the file's name: several files of a run can have the same words
        it.setText(0, short if o.get("group") else text if name in text else f"{text} ({name})")
        it.setToolTip(0, f"{text}\n{o['path']}")
        if by := o.get("overwritten"):
            it.setFirstColumnSpanned(False)
            it.setText(1, "overwritten")  # by whom in the tooltip: the long title would be cut in the middle, with the row's own words
            it.setToolTip(0, f"{it.toolTip(0)}\nOverwritten by {by}")
            it.setToolTip(1, f"Overwritten by {by}")
            it.setFlags(it.flags() & ~QtCore.Qt.ItemIsUserCheckable)
            it.setData(0, QtCore.Qt.CheckStateRole, None)
            it.setForeground(0, QtWidgets.QApplication.palette().placeholderText())

    def mark_overwritten(self):
        """The rows whose file a later run wrote over (JobQueue.mark_overwritten) say so."""
        self.blockSignals(True)
        it = QtWidgets.QTreeWidgetItemIterator(self)
        while it.value():
            d = it.value().data(0, ROLE)
            if d and d[0] == "output" and d[1].get("overwritten"):
                self._name(it.value(), d[1])
            it += 1
        self.blockSignals(False)

    def items_for(self, path, own=False):
        """The rows of a file; own: without those of runs whose file a later run wrote over."""
        it, out = QtWidgets.QTreeWidgetItemIterator(self), []
        while it.value():
            d = it.value().data(0, ROLE)
            if d and d[0] == "output" and str(d[1]["path"]) == str(path) and not (own and d[1].get("overwritten")):
                out.append(it.value())
            it += 1
        return out

    def set_checked(self, path, on):
        self.blockSignals(True)
        for it in self.items_for(path):
            if it.flags() & QtCore.Qt.ItemIsUserCheckable:
                it.setCheckState(0, QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
        self.blockSignals(False)

    def _changed(self, it, col):
        d = it.data(0, ROLE)
        if col == 0 and d and d[0] == "output" and it.flags() & QtCore.Qt.ItemIsUserCheckable:
            on = it.checkState(0) == QtCore.Qt.Checked
            self.set_checked(d[1]["path"], on)  # the same file under another node follows
            self.toggled.emit(d[1], on)
