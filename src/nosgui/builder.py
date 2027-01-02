"""The molecule builder: the panel beside the 3D view, in whose modes "build" and "move" the mouse draws and moves atoms
(builder_hand.py). The chemistry is build.py, the fragments are fragments.py and fragment_list.py; the clean-up of the geometry is a DUSK job in a worker process of its own, in a
temporary folder, so it is no result and the job list does not show it."""
import itertools, re, tempfile, time
from pathlib import Path

import numpy as np

from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import build as B, dusk
from nosgui.builder_hand import Hand
from nosgui.crystal import write_xyz
from nosgui.cube import ANGSTROM
from nosgui.decimals import DecimalSpinBox
from nosgui.fragment_list import Library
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
TOOLS = {  # the view's mode: (name, cursor, what it does)
    "build": ("Draw", QtCore.Qt.CrossCursor,
              "Click an empty spot to place {what}, a hydrogen to put it there{more}. Drag from an atom to draw a bond, onto another "
              "atom to join the two. Click a bond: {bond}. Right-click deletes."),
    "move": ("Move", QtCore.Qt.SizeAllCursor,
             "Drag an atom or the selected ones to move them; with the right button to turn them. Shift + drag moves the whole molecule."),
    "select": ("Select", None, "Click an atom to select it. Ctrl adds one, Shift takes the whole molecule.")}
TURN = " Drag beside the molecule to turn it, or anywhere with Alt."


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

    def __init__(self, view, folder=None):
        """folder: the app's data folder, where the user's own fragments are kept."""
        super().__init__()
        self.view, self.mol, self.source, self.drawn, self.run, self.what = view, B.Molecule(), None, None, None, "C"
        self.kept = self.mol  # as it was started or last written
        self.sources = set()  # all there were: results of any may still be listed
        self.handed = None  # the molecule a task or DUSK took last
        self.typed = ("", 0.0)  # the letter typed last, and when: C, then L within a second is chlorine
        self.last = "build"  # the tool used last: back to it when this page is shown again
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
        self.tools = {m: QtWidgets.QPushButton(name, checkable=True, accessibleName=f"{name} tool", toolTip=tip.split(". ")[0])
                      for (m, (name, _, _)), tip in zip(TOOLS.items(), ("Draw with the mouse in the 3D view", "Move atoms by hand",
                                                                       "Clicks select atoms (Esc in the view)"))}
        for m, b in self.tools.items():
            b.clicked.connect(lambda _=False, m=m: self.set_tool(m))
        v.addLayout(self._row(*self.tools.values()))
        self.hint = QtWidgets.QLabel(wordWrap=True, objectName="hintLabel")
        v.addWidget(self.hint)
        v.addSpacing(6)
        v.addWidget(heading("Elements"))
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        self.elements = {}
        for k, s in enumerate(COMMON):
            b = self.elements[s] = QtWidgets.QPushButton(s, checkable=True, accessibleName=f"Element {s}")
            b.setMinimumWidth(36)
            b.clicked.connect(lambda _=False, s=s: self.choose(s))
            grid.addWidget(b, k // 6, k % 6)
        v.addLayout(grid)
        self.other = QtWidgets.QComboBox(accessibleName="Any element")
        self.other.addItems(["Other element…", *ELEMENTS])
        self.other.activated.connect(lambda i: i and self.choose(self.other.currentText()))
        v.addWidget(self.other)
        v.addSpacing(6)
        v.addWidget(heading("Fragments"))
        self.library = Library(folder and Path(folder) / "fragments", self.own_piece)
        self.library.chosen.connect(self.choose)
        self.library.wanted.connect(lambda f: (self.choose(f), self.add()))
        self.library.said.connect(view.notice)
        v.addWidget(self.library)
        self.b_add = QtWidgets.QPushButton(toolTip="The same without the mouse: on the selected atom, on the bond of two selected ones, or beside the molecule")
        self.b_add.clicked.connect(self.add)
        v.addWidget(self.b_add)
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
        view.addAction(self.a_delete)
        self.b_delete = QtWidgets.QPushButton("Delete atoms", toolTip=self.a_delete.toolTip())
        self.b_delete.clicked.connect(self.a_delete.trigger)
        v.addLayout(self._row(self.charge, self.b_delete))
        self.measure = DecimalSpinBox(decimals=2, keyboardTracking=False, accessibleName="Distance, angle or dihedral of the selected atoms",
                                      toolTip="Of two, three or four bonded atoms. The atom selected last moves, with all that hangs on it.")
        self.measure.valueChanged.connect(lambda x: self._edit("geometry", B.set_measure, self.along(), x))
        v.addWidget(self.measure)

        v.addSpacing(6)
        v.addWidget(heading("Geometry"))
        self.b_tidy = QtWidgets.QPushButton("Tidy up", toolTip="Usual bond lengths and angles, at once. A sketch: Clean up makes it a geometry")
        self.b_tidy.clicked.connect(self.tidy)
        self.b_mirror = QtWidgets.QPushButton("Mirror image", toolTip="Turns every left-handed centre into a right-handed one, and back")
        self.b_mirror.clicked.connect(lambda: self._edit("mirror image", B.mirrored))
        v.addLayout(self._row(self.b_tidy, self.b_mirror))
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

        self.chip = QtWidgets.QLabel(view, objectName="quickStrip", frameShape=QtWidgets.QFrame.StyledPanel, autoFillBackground=True,
                                     margin=4, visible=False, accessibleName="Tool in use")  # the tool and the length drawn, in the view
        self.chip.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        for key, by, add in (("PgDown", 1, False), ("PgUp", -1, False), ("Shift+PgDown", 1, True), ("Shift+PgUp", -1, True)):
            a = QtGui.QAction("Next atom" if by > 0 else "Previous atom", self, shortcut=QtGui.QKeySequence(key))
            a.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(lambda _=False, by=by, add=add: self.step_atom(by, add))
            view.addAction(a)  # not in the panel: there these keys belong to the list
        self.hand = Hand(self)
        view.installEventFilter(self)
        view.pl.installEventFilter(self)
        view.buildClicked.connect(self.click)
        view.modeChanged.connect(lambda _: (self.hand.cancel(), self.sync()))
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
        self.set_tool("build")

    def _put(self, mol):
        """Draws `mol`; the camera and, as far as the atoms are still there, the selection stay."""
        self.stop()
        self.hand.cancel()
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
                self.sync()  # the panel shows what was asked for

    # ---- the tools ---------------------------------------------------------------------------------------------
    def choose(self, what):
        """The element (its symbol) or fragment (itself, or its name) the next clicks bring."""
        if what not in ELEMENTS and isinstance(what, str):
            what = self.library.find(what)
        self.what = what
        for s, b in self.elements.items():
            b.setChecked(s == what)
        self.other.setCurrentIndex(0 if what in COMMON else max(0, self.other.findText(self.what_name())))
        if isinstance(what, str):
            self.library.clear()
        if self.active():
            self.set_tool("build")
        self.sync()

    def what_name(self):
        return self.what if isinstance(self.what, str) else self.what.name

    def set_tool(self, mode):
        """The tool "build", "move" or "select"; True: the one used last; False: clicks select again."""
        if mode is True:
            mode = self.last
        elif mode and self.active():
            self.last = mode
        mode = mode if mode and self.active() else "select"
        if mode != self.view.mode and {mode, self.view.mode} & {"build", "move"}:
            self.view.set_mode(mode)
        self.sync()

    def eventFilter(self, obj, e):
        """Typing an element's symbol in the view chooses it while the drawing tool is in use."""
        if e.type() in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress) and self.view.mode == "build" and self.active() \
                and not e.modifiers() & ~QtCore.Qt.ShiftModifier and (t := e.text().upper()).isalpha():
            before, when = self.typed
            two = (before + t).capitalize()
            s = two if len(two) == 2 and two in COMMON and time.monotonic() - when < 1 else t
            if s not in COMMON:
                return False
            if e.type() == QtCore.QEvent.ShortcutOverride:
                e.accept()  # the key comes as a key, not as a shortcut of the view
            else:
                self.typed = t, time.monotonic()
                self.choose(s)
            return True
        return False

    def say(self, text=""):
        """The tool in use, in a corner of the view, and what a stroke makes."""
        on = self.active() and self.view.mode in ("build", "move")
        self.chip.setVisible(on)
        if on:
            name = TOOLS[self.view.mode][0] + (f" {self.what_name()}" if self.view.mode == "build" else "")
            self.chip.setText(f"{name}: {text}" if text else name)
            self.chip.adjustSize()
            self.chip.move(8, 44)
            self.chip.raise_()

    def click(self, i, at=None):
        """A click in the view: on atom i, or (i = -1) on the bond the mouse went down on or the empty spot `at` (bohr)."""
        if QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.AltModifier:  # held to turn the view
            return
        keep, name = self.fill.isChecked(), self.what_name()
        bond, self.hand.bond = self.hand.bond, None
        if i >= 0:
            self._edit(f"change to {name}", B.change, i, self.what, keep)
        elif bond:
            self._edit("bond", self.on_bond, *bond)
        else:
            self._edit(f"add {name}", self.on_empty, at)

    def on_empty(self, mol, at):
        """An empty spot clicked; not inside what is there, such as the middle of a ring."""
        new = B.place(mol, at, self.what, self.fill.isChecked(), self.hand.axes())
        if B._near(np.array(new.xyz[len(mol.z):]), mol) < 0.9 * ANGSTROM:
            raise ValueError("There is no room here: click farther beside the molecule.")
        return new

    def on_bond(self, mol, i, j):
        """A bond clicked: a ring is fused to it, else its order goes up."""
        if not isinstance(self.what, str) and B.sides(self.what.mol):
            return B.fuse(mol, i, j, self.what)
        return B.cycle(mol, i, j, self.fill.isChecked())

    def drawn_by_hand(self, mol, text, joined=None):
        """A stroke is done: its molecule is the one now, as one step."""
        if mol.z == self.mol.z and mol.xyz == self.mol.xyz and mol.bonds == self.mol.bonds:
            return
        long, kinds = joined and B.measure(self.mol, joined), joined and [self.mol.z[i] for i in joined]
        self._set(mol, text)
        if joined and long * ANGSTROM > 1.3 * sum(B._radius(z) for z in kinds):
            self.note.setText(f"The new bond is {long:.2f} Å long. Tidy up or Clean up gives it its usual length.")

    def erase(self, hit):
        """The atom (i,) or the bond (i, j) deleted."""
        keep = self.fill.isChecked()
        self._edit("delete", *((B.delete, hit, keep) if len(hit) == 1 else (B.cut, *hit, keep)))

    def add(self):
        """What is chosen, without the mouse: on the selected atom, on the bond of two selected ones, else beside the molecule."""
        if not self.active():
            return
        at, mol, keep, view = list(self.view.selected), self.mol, self.fill.isChecked(), self.hand.axes()
        if len(at) == 2:
            return self._edit("bond", self.on_bond, *at)
        if at:
            i = at[0]
            if (own := B._own_h(mol, i)) and self.what != "H":
                op = B.change, own[0], self.what, keep
            elif isinstance(self.what, str):
                op = B.grow, i, self.what, B._open(mol, i), keep
            else:
                op = B.change, i, self.what, keep
        else:
            where = np.array(self.view.pl.camera.GetFocalPoint())
            if mol.z:
                x = np.array(mol.xyz)
                new = B.place(B.Molecule(), (0, 0, 0), self.what, keep, view)
                room = (x @ view[0]).max() - (np.array(new.xyz) @ view[0]).min() + 3 * ANGSTROM
                where = x.mean(0) + view[0] * (room - x.mean(0) @ view[0])
            op = B.place, where, self.what, keep, view
        was = set(mol.xyz)
        self._edit(f"add {self.what_name()}", *op)
        if self.mol is not mol:  # the new atom is selected, for the next one
            new = [i for i, x in enumerate(self.mol.xyz) if x not in was]
            self.view.select_atoms(sorted(new, key=lambda i: self.mol.z[i] == 1)[:1])
            if not at:
                self.view.reset_view()

    def step_atom(self, by, add):
        """The next or the previous atom is selected (add: too)."""
        if self.active() and (n := len(self.mol.z)):
            at = self.view.selected
            self.view.select_atoms([(at[-1] + by) % n if at else 0 if by > 0 else n - 1], add)

    def own_piece(self):
        """(molecule, binding atom) for a new fragment: the selected atoms with their hydrogens, or all there is."""
        if not self.active() or not self.mol.z:
            return None
        mol, at = self.mol, set(B.with_hydrogens(self.mol, self.view.selected)) or set(range(len(self.mol.z)))
        left = sorted(at)
        open_ = [left.index(i) for a, b, _ in mol.bonds for i, j in ((a, b), (b, a)) if i in at and j not in at]  # where it was cut off
        piece = B.fill(B.take(mol, set(range(len(mol.z))) - at), sorted(set(open_)))
        return piece, next(iter(open_), next((i for i in range(len(piece.z)) if B._own_h(piece, i)), 0))

    def along(self):
        """The two to four selected atoms in an order that follows their bonds; None when there is none."""
        at, mol = self.view.selected, self.mol
        if not self.active() or not 2 <= len(at) <= 4:
            return None
        return next((p for p in itertools.permutations(at) if all(b in mol.around(a) for a, b in zip(p, p[1:]))), None)

    def tidy(self):
        if len(self.mol.z) > 1:
            # shortcut: in the window's own thread, 2 s for 300 atoms; a thread when people tidy proteins
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self._edit("tidy up", lambda m: B.moved(m, B.relax(m).xyz))
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

    def set_bond(self, order):
        if len(self.view.selected) == 2:
            self._edit("bond order", B.set_bond, *self.view.selected, order, self.fill.isChecked())
        self.sync()

    def delete(self):
        self._edit("delete atoms", B.delete, list(self.view.selected), self.fill.isChecked())

    def sync(self):
        """The panel from the state of the view."""
        on, mol, sel = self.active(), self.mol, self.view.selected
        if not on and self.view.mode in ("build", "move"):  # something else is shown now
            return self.view.set_mode("select")  # which comes back here
        self.body.setEnabled(on)
        self.a_delete.setEnabled(on and bool(sel))
        self.b_edit.setEnabled(not on and self.view.structure is not None)
        self.b_resume.setVisible(not on and bool(mol.z))
        self.b_resume.setText(f"Go on with the {mol.formula} built before")
        for m, b in self.tools.items():
            b.setChecked(on and self.view.mode == m)
        tool = self.view.mode if self.view.mode in TOOLS else "select"
        ring = not isinstance(self.what, str) and bool(B.sides(self.what.mol))
        self.hint.setText(TOOLS[tool][2].format(
            what=self.what_name(), more="; any other atom becomes that element" if isinstance(self.what, str) else " or on another atom",
            bond="the ring is fused to it" if ring else "single, double, triple") + TURN * (tool != "select"))
        if on and TOOLS[tool][1] is not None:
            self.view.pl.setCursor(TOOLS[tool][1])
        else:
            self.view.pl.unsetCursor()
        self.say()
        self.b_add.setText(f"Add {self.what_name()} " + ("beside the molecule" if not sel and mol.z else "to the view" if not sel else
                           "to the selected atom" if len(sel) != 2 else "to the selected bond"))
        self.b_add.setEnabled(on and len(sel) < 3)
        if not on:
            return self.sel.clear() or self.info.clear()
        names = ", ".join(self.drawn.labels[i] for i in sel[:6]) + ", …" * (len(sel) > 6)
        self.sel.setText(names or "None. Ctrl + click atoms: one for its charge, two for their bond, up to four for a distance, an angle or a dihedral.")
        two, one = len(sel) == 2, len(sel) == 1
        now = mol.around(sel[0]).get(sel[1], 0) if two else None
        for o, b in self.orders.items():
            b.setEnabled(two)
            b.setChecked(o == now)
        self.charge.setEnabled(one)
        self.b_delete.setEnabled(bool(sel))
        with QtCore.QSignalBlocker(self.charge):
            self.charge.setValue(mol.charges[sel[0]] if one else 0)
        path, n = self.along(), len(mol.z)
        self.measure.setEnabled(path is not None)
        with QtCore.QSignalBlocker(self.measure):
            k = len(path) if path else 2
            self.measure.setPrefix({2: "Distance ", 3: "Angle ", 4: "Dihedral "}[k])
            self.measure.setSuffix(" Å" if k == 2 else "°")
            self.measure.setRange(*{2: (0.5, 10), 3: (0, 180), 4: (-180, 180)}[k])
            self.measure.setSingleStep(0.05 if k == 2 else 5)
            self.measure.setValue(B.measure(mol, path) if path else 0)
        for b in (self.b_tidy, self.b_mirror):
            b.setEnabled(n > 1)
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
            first = self.drawn  # without a force field the bonds say nothing: what they ask for comes first
            if not field and B.strained(self.mol):
                first = B.structure(B.relax(self.mol), self.source)
            write_xyz(first, folder / "build.xyz", "")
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
