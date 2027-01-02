"""The fragment library in the molecule builder's panel: search, headings, pictures, and the user's own fragments with their
window. What a fragment is and where it is kept: fragments.py."""
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import build as B, fragments as F, theme
from nosgui.structure import BY_Z, ELEMENTS, load_structure

SIZE = (74, 54)  # of a picture in the list


def spots(mol, w, h, margin=9):
    """The atoms of a molecule laid flat, in a picture of w x h."""
    x = np.array(mol.xyz)[:, :2] * [1, -1]
    lo, hi = x.min(0), x.max(0)
    f = min((w - 2 * margin) / max(hi[0] - lo[0], 1e-9), (h - 2 * margin) / max(hi[1] - lo[1], 1e-9), w / 8)
    return (x - (lo + hi) / 2) * f + [w / 2, h / 2]


def picture(mol, binds, size=SIZE, labels=False):
    """The fragment as a sketch: no hydrogens (labels: all atoms, with their names), a ring round the atom that binds."""
    heavy = [i for i, z in enumerate(mol.z) if z != 1 or labels] or list(range(len(mol.z)))
    sub = F.flat(B.take(mol, set(range(len(mol.z))) - set(heavy)))
    w, h = size
    pm = QtGui.QPixmap(2 * w, 2 * h)
    pm.setDevicePixelRatio(2)
    pm.fill(QtCore.Qt.transparent)
    t, at, p = theme.tokens(), spots(sub, w, h, 18 if labels else 9), QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor(t["text"]), 1.3))
    for i, j, o in sub.bonds:
        d = at[j] - at[i]
        n = np.array([-d[1], d[0]]) / (np.linalg.norm(d) or 1) * 1.6
        for s in {2: (-1, 1), 3: (-1.6, 0, 1.6), 1.5: (-1, 1)}.get(o, (0,)):
            p.setPen(QtGui.QPen(QtGui.QColor(t["text"]), 1.3, QtCore.Qt.DotLine if o == 1.5 and s > 0 else QtCore.Qt.SolidLine))
            p.drawLine(QtCore.QPointF(*(at[i] + s * n)), QtCore.QPointF(*(at[j] + s * n)))
    f = p.font()
    f.setPixelSize(11)
    f.setBold(True)
    p.setFont(f)
    m = QtGui.QFontMetrics(f)
    for k, i in enumerate(heavy):
        text = BY_Z[mol.z[i]][0] + str(i + 1) * labels if mol.z[i] != 6 or labels or len(heavy) == 1 else ""
        r = QtCore.QRectF(0, 0, m.horizontalAdvance(text) + 2, 12)
        r.moveCenter(QtCore.QPointF(*at[k]))
        if text:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(t["surface"]))
            p.drawRect(r)
            p.setPen(QtGui.QColor(t["text"]))
            p.drawText(r, QtCore.Qt.AlignCenter, text)
        if i == binds:
            p.setBrush(QtCore.Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(t["accent"]), 1.6))
            s = max(r.width(), 9) / 2 + 2
            p.drawEllipse(QtCore.QPointF(*at[k]), s if text else 5, s if text else 5)
    p.end()
    return pm


class Window(QtWidgets.QDialog):
    """Name and binding atom of one of the user's fragments, new or changed. The atom is chosen in the list or in the picture."""
    def __init__(self, parent, f, title):
        super().__init__(parent, windowTitle=title)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.f = f
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.name = QtWidgets.QLineEdit(f.name, accessibleName="Name of the fragment", maxLength=60)
        self.atom = QtWidgets.QComboBox(accessibleName="Atom that binds")
        m = f.mol
        for i in B.binds(m) or [0]:  # [0]: none can, it is for empty spots
            self.atom.addItem(f"{BY_Z[m.z[i]][0]}{i + 1}", i)
        self.atom.setCurrentIndex(max(0, self.atom.findData(f.binds)))
        form.addRow("Name", self.name)
        form.addRow("Atom that binds", self.atom)
        lay.addLayout(form)
        self.pic = QtWidgets.QLabel(alignment=QtCore.Qt.AlignCenter, accessibleName="Picture of the fragment")
        self.pic.installEventFilter(self)
        lay.addWidget(self.pic)
        lay.addWidget(QtWidgets.QLabel("Click an atom in the picture to bind through it. One of its hydrogens makes way for the bond.",
                                       wordWrap=True, objectName="hintLabel"))
        self.error = QtWidgets.QLabel(wordWrap=True, objectName="problemLabel")
        lay.addWidget(self.error)
        self.box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        self.box.rejected.connect(self.reject)
        lay.addWidget(self.box)
        self.atom.currentIndexChanged.connect(self.draw)
        self.draw()

    def draw(self):
        self.pic.setPixmap(picture(self.f.mol, self.atom.currentData(), (400, 260), labels=True))

    def eventFilter(self, obj, e):
        if obj is self.pic and e.type() == QtCore.QEvent.MouseButtonPress:
            at = spots(F.flat(self.f.mol), 400, 260, 18)
            q = e.position() - QtCore.QPointF((self.pic.width() - 400) / 2, (self.pic.height() - 260) / 2)
            i = min((self.atom.itemData(k) for k in range(self.atom.count())), key=lambda i: np.hypot(*(at[i] - [q.x(), q.y()])))
            self.atom.setCurrentIndex(self.atom.findData(i))
        return super().eventFilter(obj, e)

    def result_(self):
        return replace(self.f, name=self.name.text().strip(), binds=self.atom.currentData())


class Library(QtWidgets.QWidget):
    chosen = QtCore.Signal(object)  # a Fragment (or an element): the next clicks bring it
    wanted = QtCore.Signal(object)  # Enter or a double-click: put it there now
    said = QtCore.Signal(str, str)  # (kind, text) for the window

    def __init__(self, folder, built):
        """folder: of the user's own fragments, None: nowhere to keep any. built: gives (molecule, binding atom) of what is
        being built, for "From the molecule"."""
        super().__init__()
        self.folder, self.built, self.all, self.window = folder, built, {}, None
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit(placeholderText="Search fragments", clearButtonEnabled=True, accessibleName="Search fragments")
        self.group = QtWidgets.QComboBox(accessibleName="Kind of fragment")
        self.group.addItems(F.GROUPS)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.group)
        row.addWidget(self.search, 1)
        v.addLayout(row)
        self.list = QtWidgets.QListWidget(viewMode=QtWidgets.QListView.IconMode, movement=QtWidgets.QListView.Static, wordWrap=True,
                                          resizeMode=QtWidgets.QListView.Adjust, accessibleName="Fragments")
        self.list.setIconSize(QtCore.QSize(*SIZE))
        self.list.setGridSize(QtCore.QSize(108, SIZE[1] + 50))
        self.list.setFixedHeight(2 * (SIZE[1] + 50) + 20)
        self.list.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        v.addWidget(self.list)
        self.empty = QtWidgets.QLabel(wordWrap=True, objectName="hintLabel")
        v.addWidget(self.empty)
        self.b_own = QtWidgets.QToolButton(text="My fragments", popupMode=QtWidgets.QToolButton.InstantPopup,
                                           toolTip="Add fragments of your own, rename or delete them")
        m = QtWidgets.QMenu(self.b_own)
        self.a_molecule = m.addAction("Add the molecule or the selected atoms…", self.add_built)
        self.a_file = m.addAction("Add from an .xyz file…", lambda: self.add_file())
        m.addSeparator()
        self.a_edit = m.addAction("Rename or change the binding atom…", self.edit)
        self.a_delete = m.addAction("Delete…", self.delete)
        self.b_own.setMenu(m)
        self.b_own.setEnabled(folder is not None)
        v.addWidget(self.b_own)
        m.aboutToShow.connect(self._sync)
        self.list.customContextMenuRequested.connect(lambda p: folder is not None and m.popup(self.list.viewport().mapToGlobal(p)))
        self.search.textChanged.connect(self.fill)
        self.group.currentIndexChanged.connect(lambda _: (self.search.clear(), self.fill()))
        self.list.itemSelectionChanged.connect(lambda: (f := self.now()) and self.chosen.emit(f))
        self.list.itemClicked.connect(lambda it: self.chosen.emit(it.data(QtCore.Qt.UserRole)))  # again after an element
        self.list.itemActivated.connect(lambda it: self.wanted.emit(it.data(QtCore.Qt.UserRole)))
        self.read()

    def read(self):
        """The library anew, the user's folder included."""
        mine, bad = F.own(self.folder)
        self.all = [*F.built_in(), *mine]
        self.fill()
        if bad:
            self.said.emit("warning", f"{len(bad)} of your fragments could not be read: {', '.join(bad)} in {self.folder}.")
        return bad

    def find(self, name):
        return next((f for f in self.all if f.name == name), None)

    def fill(self, *_):
        """The list: a search looks everywhere, else the kind chosen."""
        text, kind, was = self.search.text().strip(), self.group.currentText(), self.now()
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
            for f in self.all:
                if F.matches(f, text) if text else f.group == kind:
                    it = QtWidgets.QListWidgetItem(self.icon(f), f.name)
                    it.setData(QtCore.Qt.UserRole, f)
                    it.setToolTip(f"{f.name}, {f.mol.formula}")
                    it.setData(QtCore.Qt.AccessibleTextRole, f"{f.name}, {f.mol.formula}")
                    self.list.addItem(it)
                    if was is not None and (f.name, f.path) == (was.name, was.path):
                        self.list.setCurrentItem(it)
        self.empty.setVisible(not self.list.count())
        self.empty.setText("No fragment has this name or formula." if text else
                           "Nothing here yet. “My fragments” adds the molecule you are building, the atoms you selected, or a file.")

    def icon(self, f):
        pm = picture(f.mol, f.binds)
        ic = QtGui.QIcon(pm)
        ic.addPixmap(pm, QtGui.QIcon.Selected)  # not tinted
        return ic

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QtCore.QEvent.PaletteChange and hasattr(self, "list"):
            self.fill()

    def now(self):
        it = self.list.selectedItems()
        return it[0].data(QtCore.Qt.UserRole) if it else None

    def clear(self):
        """Nothing chosen: an element is."""
        with QtCore.QSignalBlocker(self.list):
            self.list.clearSelection()

    # ---- the user's own ------------------------------------------------------------------------------------------
    def _sync(self):
        mine = (f := self.now()) is not None and f.path is not None
        self.a_edit.setEnabled(mine)
        self.a_delete.setEnabled(mine)
        self.a_molecule.setEnabled(self.built() is not None)

    def add_built(self):
        if (got := self.built()) is not None:
            self.ask(B.Fragment(got[0].formula, *got), "New fragment")

    def add_file(self, path=None):
        if path is None:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "A fragment from a file", "", "XYZ files (*.xyz)")
        if not path:
            return
        try:
            s = load_structure(path)
            mol = B.from_structure(s)
            if not mol.z:
                raise ValueError("it has no atoms")
        except (OSError, ValueError, IndexError, KeyError) as e:
            return self.said.emit("error", f"{Path(path).name} could not be read: {e}.")
        self.ask(B.Fragment(Path(path).stem, mol, next((i for i in range(len(mol.z)) if B._own_h(mol, i)), 0)), "New fragment")

    def edit(self):
        if (f := self.now()) is not None and f.path is not None:
            self.ask(f, "Change the fragment")

    def ask(self, f, title):
        if len(f.mol.z) > 500:
            return self.said.emit("error", f"{len(f.mol.z)} atoms are too many for a fragment: 500 at most.")
        w = self.window = Window(self, f, title)

        def save():
            new = w.result_()
            if not new.name:
                return w.error.setText("Give the fragment a name.")
            if any(o.name.lower() == new.name.lower() and (o.path is None or o.path != f.path) for o in self.all):
                return w.error.setText(f"There is a fragment called {new.name} already.")
            try:
                new = F.save(self.folder, new)
            except OSError as e:
                return w.error.setText(f"It could not be saved: {e.strerror or e}.")
            w.accept()
            self.search.clear()
            self.group.setCurrentText(F.OWN)
            self.read()
            for k in range(self.list.count()):
                if self.list.item(k).data(QtCore.Qt.UserRole).path == new.path:
                    self.list.setCurrentRow(k)
        w.box.accepted.connect(save)
        w.open()

    def sure(self, f):
        """Asked before a fragment is deleted (tests replace it); the default answer is no."""
        b = QtWidgets.QMessageBox
        return b.question(self, "Delete the fragment", f"Delete {f.name} from your fragments? This cannot be undone.", b.Yes | b.No, b.No) == b.Yes

    def delete(self):
        if (f := self.now()) is None or f.path is None or not self.sure(f):
            return
        try:
            f.path.unlink(missing_ok=True)
        except OSError as e:
            return self.said.emit("error", f"{f.name} could not be deleted: {e.strerror or e}.")
        self.chosen.emit("C")  # not what is gone
        self.read()
