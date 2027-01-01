"""The molecule builder: the panel beside the 3D view, whose clicks place, change and join atoms (mode "build" of
SceneView). The chemistry is build.py; the clean-up of the geometry is a DUSK job in a worker process of its own, in a
temporary folder, so it is no result and the job list does not show it."""
import itertools, re, tempfile
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import build as B, dusk
from nosgui.crystal import write_xyz
from nosgui.project import job_env
from nosgui.scene_undo import step
from nosgui.start import heading
from nosgui.structure import ELEMENTS, load_structure

COMMON = ("H", "B", "C", "N", "O", "F", "Si", "P", "S", "Cl", "Br", "I")
QUICK = {"method": "hf", "basis": "sto-3g", "opt_convergence": "loose"}  # with a library that has no force field
ZMATRIX = """O
O 1 1.45
H 1 0.97 2 100
H 2 0.97 1 100 3 115
"""  # hydrogen peroxide
HINT = "Click an empty spot of the 3D view to place {what}, or a hydrogen to put it there{more}. Drag to rotate. Ctrl + click selects atoms."


def free_source(path, used=()):
    """`path` (of no file, see Builder.start) or with _2, _3, … the first that is not in `used` and has no files named after it
    yet. Results belong to the source they were made from, so another molecule needs another one."""
    try:
        there = [p.name for p in path.parent.iterdir()]
    except OSError:  # the folder is gone: saving will say so
        there = []
    return next(q for n in itertools.count(1) if (q := path.with_name(f"{path.name}_{n}") if n > 1 else path) not in used
                and not any(x.startswith(f"{q.name}_") for x in there))


class Builder(QtWidgets.QWidget):
    newRequested = QtCore.Signal()
    editRequested = QtCore.Signal()  # start from the molecule shown
    resumeRequested = QtCore.Signal()  # the molecule built last, after something else was shown
    edited = QtCore.Signal()  # another molecule is drawn: a step, an undo, a clean-up
    written = QtCore.Signal(str)  # "Use this molecule": the file

    def __init__(self, view):
        super().__init__()
        self.view, self.mol, self.source, self.drawn, self.run, self.what = view, B.Molecule(), None, None, None, "C"
        self.kept = self.mol  # as it was started or last written
        self.sources = set()  # all there were: results of any may still be listed
        self.handed = None  # the molecule a task or DUSK took last
        inner = QtWidgets.QWidget()
        scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll)
        v = QtWidgets.QVBoxLayout(inner)
        v.setContentsMargins(16, 12, 16, 12)
        v.addWidget(heading("Build a molecule", 1.4, "taskTitle"))
        self.b_new, self.b_edit, self.b_resume = (QtWidgets.QPushButton(t) for t in ("New molecule", "Edit the molecule shown", ""))
        self.b_edit.setToolTip("Starts from the selected atoms, or the whole molecule shown (of a crystal: the complete molecules).\n"
                               "Its file is not changed.")
        for b, sig in ((self.b_new, self.newRequested), (self.b_edit, self.editRequested), (self.b_resume, self.resumeRequested)):
            b.clicked.connect(sig)
        v.addLayout(self._row(self.b_new, self.b_edit))
        v.addWidget(self.b_resume)
        self.b_z = QtWidgets.QPushButton("From a Z-matrix…", toolTip="Type or paste distances, angles and dihedrals")
        self.b_z.clicked.connect(self.ask_zmatrix)
        v.addWidget(self.b_z)

        self.body = QtWidgets.QWidget()
        v.addWidget(self.body)
        v.addStretch(1)
        v = QtWidgets.QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("Add"))
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        self.elements = {}
        for k, s in enumerate(COMMON):
            b = self.elements[s] = QtWidgets.QPushButton(s, checkable=True, accessibleName=f"Element {s}")
            b.setMinimumWidth(36)
            b.clicked.connect(lambda _=False, s=s: self.choose(s))
            grid.addWidget(b, k // 6, k % 6)
        v.addLayout(grid)
        self.other, self.group = QtWidgets.QComboBox(accessibleName="Any element"), QtWidgets.QComboBox(accessibleName="Group")
        self.other.addItems(["Other element…", *ELEMENTS])
        self.group.addItems(["Group…", *B.GROUPS])
        for c in (self.other, self.group):
            c.activated.connect(lambda i, c=c: i and self.choose(c.currentText()))
        v.addLayout(self._row(self.other, self.group))
        self.tool = QtWidgets.QPushButton("Build with clicks in the 3D view", checkable=True,
                                          toolTip="Off (or Esc in the view): clicks select atoms again")
        self.tool.clicked.connect(self.set_tool)
        v.addWidget(self.tool)
        self.hint = QtWidgets.QLabel(wordWrap=True, objectName="hintLabel")
        v.addWidget(self.hint)
        self.fill = QtWidgets.QCheckBox("Keep hydrogens filled", checked=True,
                                        toolTip="Every atom you touch gets the hydrogens its bonds and its charge leave room for.\n"
                                                "Metals and atoms with unusual valences get none.")
        self.b_fill = QtWidgets.QPushButton("Add missing hydrogens", toolTip="On the selected atoms, or on all")
        self.b_fill.clicked.connect(lambda: self._edit("hydrogens", B.fill, self.view.selected or range(len(self.mol.z))))
        v.addLayout(self._row(self.fill, self.b_fill))

        v.addSpacing(6)
        v.addWidget(heading("Selected atoms"))
        self.sel = QtWidgets.QLabel(wordWrap=True, objectName="hintLabel")
        v.addWidget(self.sel)
        self.orders = {o: QtWidgets.QPushButton(t, checkable=True, accessibleName=f"Bond: {t.lower()}") for t, o in B.ORDERS}
        for o, b in self.orders.items():
            b.setMinimumWidth(40)
            b.clicked.connect(lambda _=False, o=o: self.set_bond(o))
        v.addLayout(self._row(*self.orders.values()))
        self.charge = QtWidgets.QSpinBox(minimum=-4, maximum=4, prefix="Charge ", accessibleName="Charge of the selected atom")
        self.charge.valueChanged.connect(lambda q: self._edit("charge", B.set_charge, self.view.selected[0], q, self.fill.isChecked()))
        self.a_delete = QtGui.QAction("Delete atoms", self, shortcut=QtGui.QKeySequence("Del"), toolTip="Delete the selected atoms (Del)")
        self.a_delete.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
        self.a_delete.triggered.connect(self.delete)
        self.addAction(self.a_delete)
        view.addAction(self.a_delete)
        self.b_delete = QtWidgets.QPushButton("Delete atoms", toolTip=self.a_delete.toolTip())
        self.b_delete.clicked.connect(self.a_delete.trigger)
        v.addLayout(self._row(self.charge, self.b_delete))

        v.addSpacing(6)
        v.addWidget(heading("Geometry"))
        self.b_clean = QtWidgets.QPushButton()
        self.b_clean.clicked.connect(self.clean_up)
        v.addWidget(self.b_clean)
        self.note = QtWidgets.QLabel(wordWrap=True, objectName="hintLabel")
        v.addWidget(self.note)
        undo, redo = view.undo.createUndoAction(self, "Undo"), view.undo.createRedoAction(self, "Redo")
        both = [QtWidgets.QToolButton(toolButtonStyle=QtCore.Qt.ToolButtonTextOnly) for _ in range(2)]
        for b, a in zip(both, (undo, redo)):
            b.setDefaultAction(a)
        v.addLayout(self._row(*both, stretch=True))

        v.addSpacing(6)
        self.info = QtWidgets.QLabel(wordWrap=True)
        v.addWidget(self.info)
        self.b_use = QtWidgets.QPushButton("Use this molecule…", toolTip="Saves it as an .xyz file and opens that, for DUSK and every task")
        self.b_use.setProperty("primary", True)
        self.b_use.clicked.connect(lambda: self.use())
        v.addWidget(self.b_use)

        view.buildClicked.connect(self.click)
        view.modeChanged.connect(lambda _: self.sync())
        view.atomSelectionChanged.connect(lambda _: self.sync())
        view.objectsChanged.connect(self.sync)
        self.choose("C")

    @staticmethod
    def _row(*widgets, stretch=False):
        row = QtWidgets.QHBoxLayout()
        for w in widgets:
            row.addWidget(w)
        if stretch:
            row.addStretch(1)
        return row

    # ---- what is built, and whether the view shows it ----------------------------------------------------------
    def active(self):
        """The 3D view shows the molecule being built (not a file or a result opened since)."""
        return self.drawn is not None and self.view.structure is self.drawn

    def unsaved(self):
        """What was built since the start or the last "Use this molecule" is in no file."""
        return bool(self.mol.z) and self.mol != self.kept

    def start(self, mol, source):
        """Build on from `mol`. source: a path of no file; its folder and name are what files made of the molecule get."""
        v = self.view
        self.stop()
        if mol != self.mol:  # not built on after something else was shown
            self.kept = mol
        if mol is not self.mol:
            if self.source and not self.mol.z:  # nothing was built under this name
                self.sources.discard(self.source)
            self.base, source = source, free_source(source, self.sources)
            self.sources.add(source)
        self.mol, self.source, self.drawn = mol, source, B.structure(mol, source)
        v.set_structure(self.drawn)
        if len(mol.z) < 8:  # room to build in
            v.frame(B.CORNERS[4] * 12 + (v.structure.xyz.mean(0) if mol.z else 0))
        v.framed = False
        self.note.clear()
        self.edited.emit()
        self.set_tool(True)

    def _put(self, mol):
        """Draws `mol`; the camera and, as far as the atoms are still there, the selection stay."""
        self.stop()
        v, old, at = self.view, self.mol, list(self.view.selected)
        if old is self.handed and mol != old:  # what is computed for it is not for this one
            self.source, self.handed = free_source(self.base, self.sources), None
            self.sources.add(self.source)
        self.mol, self.drawn = mol, B.structure(mol, self.source)
        v._show(self.drawn, still=True)
        self.edited.emit()
        if mol.z != old.z:  # hydrogens came or went: the atoms are known by their places
            where = {x: i for i, x in enumerate(mol.xyz)}
            at = [where[old.xyz[i]] for i in at if old.xyz[i] in where]
        v.select_atoms(at)

    def _set(self, mol, text):
        with step(self.view, text, lambda: self.mol, self._put):
            if mol != self.mol:
                self._put(mol)

    def from_zmatrix(self, text):
        """The molecule of a Z-matrix in place of the one being built, as written; ValueError names the line that is wrong.
        False when the user keeps the unsaved one built before."""
        mol = B.from_zmatrix(text)
        if not self.active():
            self.newRequested.emit()
            if not self.active():
                return False
        self._set(mol, "Z-matrix")
        self.view.reset_view()
        self.view.framed = False
        self.note.setText(f"{mol.formula} from the Z-matrix. Check the bond orders: they are found from the distances.")
        return True

    def ask_zmatrix(self):
        """The window for it, over an example to type over; an error stays under the field until it is mended."""
        d = self.zmatrix = QtWidgets.QDialog(self, windowTitle="From a Z-matrix")
        d.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        d.text = QtWidgets.QPlainTextEdit(ZMATRIX, accessibleName="Z-matrix")
        d.text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        d.text.selectAll()
        d.error = QtWidgets.QLabel(wordWrap=True, objectName="problemLabel")
        d.box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        ok = d.box.addButton("Build", QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setProperty("primary", True)
        lay = QtWidgets.QVBoxLayout(d)
        lay.addWidget(QtWidgets.QLabel("One atom per line: element, atom, distance (Å), atom, angle, atom, dihedral (°). "
                                       "It replaces the molecule being built.", wordWrap=True, objectName="hintLabel"))
        for w in (d.text, d.error, d.box):
            lay.addWidget(w)

        def build():
            try:
                if not self.from_zmatrix(d.text.toPlainText()):
                    return
            except ValueError as e:
                return d.error.setText(str(e))
            d.accept()
        d.box.accepted.connect(build)
        d.box.rejected.connect(d.reject)
        d.resize(460, 340)
        d.open()

    def _edit(self, text, op, *a):
        if self.active():
            try:
                self._set(op(self.mol, *a), text)
            except ValueError as e:
                self.view.notice.emit("info", str(e))

    # ---- the tools ---------------------------------------------------------------------------------------------
    def choose(self, what):
        """The element (its symbol) or group (its name) the next clicks bring."""
        self.what = what
        for s, b in self.elements.items():
            b.setChecked(s == what)
        self.other.setCurrentIndex(0 if what in COMMON else max(0, self.other.findText(what)))
        self.group.setCurrentIndex(max(0, self.group.findText(what)))
        self.hint.setText(HINT.format(
            **dict(what=what, more="; any other atom becomes that element") if what in ELEMENTS else dict(what=f"the group “{what}”", more="")))
        if self.active():
            self.set_tool(True)

    def set_tool(self, on):
        """Clicks in the view build (on) or select."""
        on = on and self.active()
        if on != (self.view.mode == "build"):
            self.view.set_mode("build" if on else "select")
        self.sync()

    def click(self, i, at=None):
        """A click in the view: on atom i, or (i = -1) on the empty spot `at` (bohr)."""
        if i < 0:
            self._edit(f"add {self.what}", B.place, at, self.what, self.fill.isChecked())
        else:
            self._edit(f"change to {self.what}", B.change, i, self.what, self.fill.isChecked())

    def set_bond(self, order):
        if len(self.view.selected) == 2:
            self._edit("bond order", B.set_bond, *self.view.selected, order, self.fill.isChecked())
        self.sync()

    def delete(self):
        self._edit("delete atoms", B.delete, list(self.view.selected), self.fill.isChecked())

    def sync(self):
        """The panel from the state of the view."""
        on, mol, sel = self.active(), self.mol, self.view.selected
        if not on and self.view.mode == "build":  # something else is shown now
            return self.view.set_mode("select")  # which comes back here
        self.body.setEnabled(on)
        self.a_delete.setEnabled(on and bool(sel))
        self.b_edit.setEnabled(not on and self.view.structure is not None)
        self.b_resume.setVisible(not on and bool(mol.z))
        self.b_resume.setText(f"Go on with the {mol.formula} built before")
        self.tool.setChecked(on and self.view.mode == "build")
        if not on:
            return self.sel.clear() or self.info.clear()
        names = ", ".join(self.drawn.labels[i] for i in sel[:6]) + ", …" * (len(sel) > 6)
        self.sel.setText(names or "None. Ctrl + click atoms: two to set their bond, one to set its charge.")
        two, one = len(sel) == 2, len(sel) == 1
        now = mol.around(sel[0]).get(sel[1], 0) if two else None
        for o, b in self.orders.items():
            b.setEnabled(two)
            b.setChecked(o == now)
        self.charge.setEnabled(one)
        self.b_delete.setEnabled(bool(sel))
        with QtCore.QSignalBlocker(self.charge):
            self.charge.setValue(mol.charges[sel[0]] if one else 0)
        n = len(mol.z)
        self.info.setText(f"{mol.formula}, {n} atom{'s' * (n != 1)}, charge {mol.charge:+d}".replace("+0", "0") if n else "Nothing built yet.")
        self.b_use.setEnabled(n > 0)
        self.b_clean.setEnabled(self.run is not None or n > 1 and dusk.LIBRARY is not None)
        field = dusk.library_reads("bonds")
        self.b_clean.setText("Cancel" if self.run is not None else f"Clean up ({'force field' if field else 'quick HF calculation'})")
        self.b_clean.setToolTip("" if field else "This NoSpherA2 library has no force field, so DUSK optimises the geometry with HF/STO-3G:\n"
                                "slower, and with the charge and the lowest multiplicity of the molecule as drawn." if dusk.LIBRARY else
                                "Needs the NoSpherA2 library (File › Locate NoSpherA2 library…)")

    # ---- clean-up ----------------------------------------------------------------------------------------------
    def clean_up(self):
        """Optimises the geometry in a worker process: with the force field where the library has one, else with a small
        HF calculation. Pressed again: cancels. The result is one undo step."""
        from nosgui.runner import Runner
        if self.run is not None:
            self.stop()
            return self.note.setText("Clean-up cancelled.")
        if not self.active() or dusk.LIBRARY is None or len(self.mol.z) < 2:
            return
        field = dusk.library_reads("bonds")
        how = {"method": "uff", "bonds": B.bonds_text(self.mol)} if field else \
            {**QUICK, "charge": self.mol.charge, "multiplicity": self.mol.multiplicity}
        tmp = tempfile.TemporaryDirectory(prefix="nosgui-build-", ignore_cleanup_errors=True)
        folder = Path(tmp.name)
        try:
            write_xyz(self.drawn, folder / "build.xyz", "")
            dusk.write_input(folder / "build.toml", {"input": "build.xyz", "task": "opt", **how})
        except OSError as e:
            return self.note.setText(f"The clean-up could not start: {e.strerror or e}.")
        r = self.run = Runner(self, job_env(dusk.LIBRARY))
        r.finished.connect(lambda j, r=r, sent=self.mol: (self._cleaned(r, j, sent, "UFF" if field else "HF/STO-3G"), tmp.cleanup(), r.deleteLater()))
        r.start(dusk.LIBRARY, folder, ["-occ", "build.toml", "-out", "build.log"], "Clean-up")
        self.note.setText("Cleaning up… You can turn the molecule meanwhile; a change to it cancels this.")
        self.sync()

    def stop(self):
        """Ends a clean-up that runs."""
        if self.run is not None:
            r, self.run = self.run, None
            r.cancel()
            r.proc.waitForFinished(3000)
            self.note.clear()
            self.sync()

    def _cleaned(self, r, j, sent, name):
        if r is not self.run:  # cancelled, or the molecule changed
            return
        self.run = None
        text = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (j["cwd"] / dusk.SCF_LOG, j["log"]) if p.is_file())
        said = dusk.parse_scf_log(text)
        try:
            if j["error"]:
                raise ValueError(j["error"])
            s = load_structure(j["cwd"] / "build.opt.xyz")
            if tuple(s.z) != sent.z:
                raise ValueError("it gave back other atoms")
        except (OSError, ValueError) as e:
            self.note.setText(f"The clean-up with {name} did not work, the molecule is as before: {said['error'] or e}")
            return self.sync()
        if self.active() and self.mol is sent:
            self._set(B.moved(sent, s.xyz), "clean-up")
            self.note.setText(f"{name}: {said['opt_message'] or 'done'}.")
        self.sync()

    # ---- the file ----------------------------------------------------------------------------------------------
    def overwrite(self, path):
        """Asked before an existing file is replaced (tests replace it); the default answer is no."""
        b = QtWidgets.QMessageBox
        return b.question(self, "Use this molecule", f"{path.name} exists already. Replace it?", b.Yes | b.No, b.No) == b.Yes

    def use(self, path=None):
        """Writes the molecule as .xyz (asked for when no path is given) and hands the file over (written)."""
        if not self.active() or not self.mol.z:
            return
        if path is None:
            name = self.mol.formula if re.fullmatch(r"molecule(_\d+)?", self.source.name) else self.source.name
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save the molecule", str(self.source.with_name(f"{name}.xyz")),
                                                            "XYZ files (*.xyz)", options=QtWidgets.QFileDialog.DontConfirmOverwrite)
            if not path:
                return
        path = Path(path)
        if path.suffix.lower() != ".xyz":
            path = path.with_name(f"{path.name}.xyz")
        if path.exists() and not self.overwrite(path):
            return
        try:
            write_xyz(self.drawn, path, f"built with the NoSpherA2 GUI, charge {self.mol.charge}")
        except OSError as e:
            return self.view.notice.emit("error", f"{path.name} could not be written: {e.strerror or e}.")
        self.stop()
        self.kept = self.mol
        self.written.emit(str(path))
