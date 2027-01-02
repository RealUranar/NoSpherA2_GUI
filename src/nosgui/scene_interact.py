"""Direct manipulation of the 3D view: the selection chip and the element colours in the molecule panel, saved views
with thumbnails, the orientation gizmo, the right-click menus, the hover tooltip, double-click (centre; on a colour bar
its range) and the quick toggles on the view.

A SceneView has one Interact (view.interact). Everything is a plain method (tests call those); the mouse only routes
to them through an event filter on the render widget, which never takes an event away from VTK."""
import itertools
import json

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import isValid

from nosgui import scene_many
from nosgui.cube import ANGSTROM
from nosgui.decimals import DecimalSpinBox, DecimalValidator
from nosgui.scene_tools import STYLES, SURFACES, part_of
from nosgui.scene_undo import step
from nosgui.structure import BY_Z, ELEMENTS, UNKNOWN

STYLE_NAMES = ("Ball and stick", "Sticks", "Space filling", "Wireframe")  # STYLES[:4]: what a single atom can have
STRIP = (("hydrogens", "H"), ("labels", "Labels"), ("crystal_cell", "Cell"), ("axes", "Axes"), ("parallel", "Ortho"))
HOVER_MS, THUMB, NEAR = 300, (96, 72), 4.0  # tooltip delay; thumbnail size (px); "within" distance (Å)


def ask_colour(parent, initial="#808080"):
    """A colour from the user as "#rrggbb", None when cancelled."""
    c = QtWidgets.QColorDialog.getColor(QtGui.QColor(initial), parent, "Colour")
    return c.name() if c.isValid() else None


def _submenu(menu, title):
    """A submenu that lives as long as its menu (PySide lets the one addMenu(title) makes go with its wrapper)."""
    sub = QtWidgets.QMenu(title, menu)
    menu.addMenu(sub)
    return sub


def _swatch(button, colour):
    button.setStyleSheet(f"background: {colour}; border: 1px solid palette(mid); min-width: 28px; min-height: 16px")


class _Toggle(QtWidgets.QToolButton):
    """One of the view's actions as a button with a short name: checked with the action, whoever changes it."""
    def __init__(self, action, text, parent):
        super().__init__(parent, autoRaise=True)
        self.short = text
        self.setDefaultAction(action)
        self.setText(text)
        self.setAccessibleName(action.text())

    def actionEvent(self, e):
        super().actionEvent(e)
        self.setText(self.short)  # the action's own text is a sentence


class ElementColours(QtWidgets.QDialog):
    """The colour of each element the structure has: a swatch to change it and Reset for the usual one."""
    def __init__(self, view):
        super().__init__(view, QtCore.Qt.Tool, windowTitle="Element colours")
        self.view, self.rows = view, {}
        self.grid = QtWidgets.QGridLayout(self)
        view.undo.indexChanged.connect(lambda *_: isValid(self) and self.isVisible() and self.fill())
        self.fill()

    def fill(self):
        while (it := self.grid.takeAt(0)) is not None:
            it.widget().hide()
            it.widget().deleteLater()
        self.rows = {}
        s = self.view.structure
        present = sorted(set(s.symbols), key=lambda e: ELEMENTS.get(e, (999,))[0]) if s is not None else []
        if not present:
            self.grid.addWidget(QtWidgets.QLabel("No structure is shown.", objectName="hintLabel"), 0, 0)
        for r, sym in enumerate(present):
            swatch = QtWidgets.QPushButton(accessibleName=f"Colour of {sym}", toolTip=f"Change the colour of {sym}")
            _swatch(swatch, self.colour(sym))
            reset = QtWidgets.QPushButton("Reset", accessibleName=f"Reset the colour of {sym}",
                                          enabled=sym in self.view.elem_colours)
            swatch.clicked.connect(lambda _=False, sym=sym: self.set(sym, ask_colour(self, self.colour(sym))))
            reset.clicked.connect(lambda _=False, sym=sym: self.view.set_element_colour(sym) or self.fill())
            for c, w in enumerate((QtWidgets.QLabel(sym), swatch, reset)):
                self.grid.addWidget(w, r, c)
            self.rows[sym] = (swatch, reset)

    def colour(self, sym):
        return self.view.elem_colours.get(sym, ELEMENTS.get(sym, UNKNOWN)[1])

    def set(self, sym, colour):
        if colour:
            self.view.set_element_colour(sym, colour)
            self.fill()


class RangeEditor(QtWidgets.QFrame):
    """The range of one colour bar, opened by a double-click on it: automatic, symmetric about 0, or fixed ends;
    "Keep this range" fixes the ends shown now, so the next result is coloured alike."""
    def __init__(self, ia, bar):
        super().__init__(ia.v, QtCore.Qt.Popup)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.view, self.bar = ia.v, bar
        self.key, l = ia.bar_layer(bar)
        self.layer, self.slice = l["id"], l["type"] == "slice"
        fixed = l["slim" if self.slice else "clim"]
        self.auto, self.sym, self.fixed = (QtWidgets.QRadioButton(t) for t in ("Automatic", "Symmetric about zero", "Fixed"))
        self.sym.setToolTip("Automatic, with 0 in the middle")
        self.sym.setVisible(not self.slice)  # a slice's automatic range follows the sign of its data
        (self.fixed if fixed else self.sym if not self.slice and l["symmetric"] else self.auto).setChecked(True)
        val = DecimalValidator()
        self.lo = QtWidgets.QLineEdit(accessibleName="Lowest value of the colour range", validator=val, maximumWidth=90)
        self.hi = QtWidgets.QLineEdit(accessibleName="Highest value of the colour range", validator=val, maximumWidth=90)
        self.keep = QtWidgets.QPushButton("Keep this range", toolTip="Fix the range shown now")
        self.note = QtWidgets.QLabel(objectName="hintLabel", wordWrap=True, visible=False)
        f = QtWidgets.QFormLayout(self)
        f.addRow(QtWidgets.QLabel(f"Colour range of {self.key}", objectName="groupHeading"))
        for b in (self.auto, self.sym, self.fixed):
            f.addRow(b)
            b.clicked.connect(self.apply)
        f.addRow("from", self.lo)
        f.addRow("to", self.hi)
        f.addRow(self.keep)
        f.addRow(self.note)
        self.show_range()
        for w in (self.lo, self.hi):
            w.editingFinished.connect(lambda: (self.fixed.setChecked(True), self.apply()))
        self.keep.clicked.connect(self.keep_range)

    def shown(self):
        """The ends as the bar shows them: in its unit, not the data's."""
        return self.view.bars[self.bar].GetLookupTable().GetRange()

    def show_range(self):
        if self.bar in self.view.bars:
            self.lo.setText(f"{self.shown()[0]:.6g}")
            self.hi.setText(f"{self.shown()[1]:.6g}")

    def keep_range(self):
        self.show_range()
        self.fixed.setChecked(True)
        self.apply()

    def apply(self):
        """The choice put on the layer: one undo step."""
        kw = {} if self.slice or self.fixed.isChecked() else {"symmetric": self.sym.isChecked()}
        ends = None
        if self.fixed.isChecked():
            try:
                ends = [float(self.lo.text()), float(self.hi.text())]
            except ValueError:
                ends = None
            o = self.view.objs[self.key]
            f = self.view.bar_factor(o, o.layer(self.layer))
            ends = ends and [x / f for x in ends]
            log = self.slice and (o["slog0"] if o.layer(self.layer)["slog"] is None else o.layer(self.layer)["slog"])
            bad = ends is None or not ends[0] < ends[1] or bool(log and ends[0] <= 0)
            self.note.setText("The range needs two numbers, the first one smaller" + (", both above 0." if log else "."))
            self.note.setVisible(bad)
            if bad:
                return
        self.view.settle()  # typed numbers: a step of their own
        self.view.edit(self.key, self.layer, **{"slim" if self.slice else "clim": ends}, **kw)
        self.view.settle()
        self.show_range()


class ViewsPopup(QtWidgets.QFrame):
    """The saved views as pictures: a click goes there; they are kept with the scene."""
    def __init__(self, ia):
        super().__init__(ia.v, QtCore.Qt.Popup)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.ia = ia
        self.list = QtWidgets.QListWidget(viewMode=QtWidgets.QListView.IconMode, iconSize=QtCore.QSize(*THUMB),
                                          movement=QtWidgets.QListView.Static, resizeMode=QtWidgets.QListView.Adjust,
                                          minimumWidth=3 * THUMB[0] + 60, minimumHeight=THUMB[1] + 50)
        self.list.setAccessibleName("Saved views")
        self.hint = QtWidgets.QLabel("No view saved yet. Turn the molecule the way you want it, then save the view.",
                                     objectName="hintLabel", wordWrap=True)
        self.save = QtWidgets.QPushButton("Save this view", toolTip="Save this view (Ctrl+B)")
        self.delete = QtWidgets.QPushButton("Delete", toolTip="Delete the chosen view")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.save)
        row.addWidget(self.delete)
        row.addStretch()
        v = QtWidgets.QVBoxLayout(self)
        for w in (self.hint, self.list):
            v.addWidget(w)
        v.addLayout(row)
        self.list.itemClicked.connect(lambda it: ia.v.restore_view(it.text()))
        self.list.itemActivated.connect(lambda it: ia.v.restore_view(it.text()))
        self.list.currentItemChanged.connect(lambda *_: self.delete.setEnabled(self.list.currentItem() is not None))
        self.save.clicked.connect(lambda: (ia.save_view(), self.fill()))
        self.delete.clicked.connect(self.remove)
        self.fill()

    def fill(self):
        self.list.clear()
        for name in self.ia.v.views:
            self.list.addItem(QtWidgets.QListWidgetItem(QtGui.QIcon(self.ia.thumbnail(name)), name))
        self.list.setVisible(bool(self.ia.v.views))
        self.hint.setVisible(not self.ia.v.views)
        self.delete.setEnabled(False)

    def remove(self):
        if (it := self.list.currentItem()) is not None:
            self.ia.v.views.pop(it.text(), None)
            self.fill()


class Interact(QtCore.QObject):
    def __init__(self, view):
        super().__init__(view)
        self.v, self._down, self._at, self._thumbs, self._gizmo, self._elements = view, None, None, {}, None, None
        self._timer = QtCore.QTimer(self, singleShot=True, interval=HOVER_MS, timeout=self._hover)
        view.pl.setMouseTracking(True)
        view.pl.installEventFilter(self)
        self._build_chip()
        self._build_strip()
        view.atomSelectionChanged.connect(lambda *_: self.sync())
        view.undo.indexChanged.connect(lambda *_: self.sync())

    # ---- selecting -------------------------------------------------------------------------------------------
    def grow(self):
        """The atoms bonded to a selected one join the selection."""
        v, b = self.v, self.v._bonds
        if v.selected and len(b):
            new = np.unique(b[np.isin(b, v.selected).any(1)])
            v.select_atoms(new[v.visible_mask()[new]], add=True)

    def select_molecules(self):
        """Every atom of the molecules that have a selected atom."""
        v = self.v
        if v.selected:
            f = v.fragments()
            v.select_atoms(np.flatnonzero(np.isin(f, f[v.selected]) & v.visible_mask()))

    def select_within(self, r=NEAR):
        """The shown atoms within r Å of a selected one join the selection."""
        v = self.v
        if v.selected:
            x = np.asarray(v.structure.xyz, float)
            d = np.min([np.linalg.norm(x - p, axis=1) for p in x[v.selected]], axis=0)
            v.select_atoms(np.flatnonzero((d <= r * ANGSTROM) & v.visible_mask()), add=True)

    def elements(self):
        """The elements the structure has, lightest first."""
        s = self.v.structure
        return sorted(set(s.symbols), key=lambda e: ELEMENTS.get(e, (999,))[0]) if s is not None else []

    def select_menu(self, parent):
        """The "Select" menu: by element, whole molecule, grow, invert, hydrogens, near the selection."""
        v, m = self.v, QtWidgets.QMenu("Select", parent)
        sub = QtWidgets.QMenu("Element", m)  # one for the menu's life: clear() would not delete a new one each time

        def fill():  # when it opens: the elements and the selection of that moment
            m.clear()
            sub.clear()
            m.addMenu(sub)
            for sym in self.elements():
                sub.addAction(sym, lambda sym=sym: v.select_element(sym))
            m.addAction("Whole molecule", self.select_molecules).setEnabled(bool(v.selected))
            m.addAction(v.actions()["select_grow"])
            m.addAction(v.actions()["invert_selection"])
            m.addAction("Hydrogens", lambda: v.select_element("H"))
            m.addAction(f"Within {NEAR:g} Å of the selection", self.select_within).setEnabled(bool(v.selected))
        m.aboutToShow.connect(fill)
        fill()
        return m

    # ---- the selection chip and the element colours, in the molecule panel ---------------------------------------
    def _build_chip(self):
        v = self.v
        c = self.chip = QtWidgets.QFrame(objectName="selectionChip", frameShape=QtWidgets.QFrame.StyledPanel, visible=False)
        self.c_text = QtWidgets.QLabel(wordWrap=True)
        self.c_text.setStyleSheet("font-weight: bold")
        self.c_select = QtWidgets.QToolButton(text="Select", popupMode=QtWidgets.QToolButton.InstantPopup,
                                              toolTip="Change which atoms are selected")
        self.c_select.setMenu(self.select_menu(self.c_select))
        self.c_style = QtWidgets.QComboBox(accessibleName="Style of the selected atoms")
        self.c_style.addItems(["As the molecule", *STYLE_NAMES])
        self.c_size = DecimalSpinBox(minimum=0.2, maximum=4.0, singleStep=0.1, value=1.0, prefix="× ",
                                               accessibleName="Size of the selected atoms",
                                               toolTip="Size of the selected atoms, times their usual radius")
        self.c_colour = QtWidgets.QPushButton("Colour…", toolTip="A colour for the selected atoms")
        self.c_label = QtWidgets.QPushButton("Label", checkable=True, toolTip="Always label the selected atoms")
        self.c_hide = QtWidgets.QPushButton("Hide", toolTip="Hide the selected atoms")
        self.c_clear = QtWidgets.QPushButton("Reset atoms", toolTip="Draw the selected atoms like the others again")
        self.c_look = QtWidgets.QPushButton("View along bond", visible=False)  # named before it is first shown
        g = QtWidgets.QGridLayout(c)
        g.addWidget(self.c_text, 0, 0, 1, 3)
        g.addWidget(self.c_select, 0, 3)
        g.addWidget(QtWidgets.QLabel("Style"), 1, 0)
        g.addWidget(self.c_style, 1, 1, 1, 2)
        g.addWidget(self.c_size, 1, 3)
        for k, w in enumerate((self.c_colour, self.c_label, self.c_hide, self.c_clear)):
            g.addWidget(w, 2, k)
        g.addWidget(self.c_look, 3, 0, 1, 4)
        sel = lambda: list(v.selected)
        self.c_style.activated.connect(lambda i: v.set_atoms(sel(), style=STYLES[i - 1] if i else None))
        self.c_size.valueChanged.connect(lambda f: v.set_atoms(sel(), scale=None if abs(f - 1) < 1e-9 else f))
        self.c_size.editingFinished.connect(v.settle)
        self.c_colour.clicked.connect(lambda: self.colour_atoms(sel()))
        self.c_label.clicked.connect(lambda on: v.set_atoms(sel(), label=True if on else None))
        self.c_hide.clicked.connect(lambda: self.hide_atoms(sel()))
        self.c_clear.clicked.connect(lambda: v.clear_atoms(sel()))
        self.c_look.clicked.connect(self.look_along)
        self.b_elements = QtWidgets.QPushButton("Element colours…", toolTip="A colour of your own for each element")
        self.b_elements.clicked.connect(self.element_colours)
        f = v.mol_controls.layout()
        f.insertRow(f.getWidgetPosition(v.m_colour)[0] + 1, "", self.b_elements)
        QtWidgets.QWidget.setTabOrder(v.m_colour, self.b_elements)  # Tab goes down the form, not by age
        QtWidgets.QWidget.setTabOrder(self.b_elements, v.m_bond_one)
        f.insertRow(0, c)

    def sync(self):
        """The chip from the selection and the atoms' own look (after a click, an undo, a restored scene)."""
        v, sel = self.v, self.v.selected
        if not isValid(self.chip):  # the view is being taken down: its undo stack empties after the panel went
            return
        self.chip.setVisible(bool(sel))
        if not sel:
            return
        z, first = np.unique(np.asarray(v.structure.z)[sel], return_index=True)
        els = list(dict.fromkeys(BY_Z.get(int(n), UNKNOWN)[0] for n in z[np.argsort(first)]))
        gone = int((~v.visible_mask()[sel]).sum())  # hydrogens switched off: still selected, so that DUSK gets a whole molecule
        self.c_text.setText(f"{len(sel)} atom{'s' if len(sel) > 1 else ''} selected ({', '.join(els[:5])}{', …' if len(els) > 5 else ''})"
                            + (f", {gone} of them hidden" if gone else ""))
        over = [v.atom_over.get(i, {}) for i in sel] if v.atom_over else [{}]

        def own(k, default):  # what all of them have, else the default
            vals = [o.get(k, default) for o in over]
            return vals[0] if all(x == vals[0] for x in vals) else default
        for w in (self.c_style, self.c_size, self.c_label):
            w.blockSignals(True)
        st = own("style", None)
        self.c_style.setCurrentIndex(1 + STYLES.index(st) if st in STYLES[:4] else 0)
        self.c_size.setValue(own("scale", 1.0))
        self.c_label.setChecked(own("label", None) is True)
        for w in (self.c_style, self.c_size, self.c_label):
            w.blockSignals(False)
        self.c_clear.setEnabled(any(over))
        free = v.style != "ellipsoids" and not v._cp_on()
        for w, tip in ((self.c_style, ""), (self.c_size, "Size of the selected atoms, times their usual radius")):
            w.setEnabled(free)
            w.setToolTip(tip if free else "Not for Displacement ellipsoids, nor while critical points are shown")
        self.c_look.setVisible(len(sel) in (2, 3))
        self.c_look.setText("View along bond" if len(sel) == 2 else "View onto plane")
        self.c_look.setToolTip("Look along the line through the two selected atoms" if len(sel) == 2 else
                               "Look straight at the plane of the three selected atoms")

    def colour_atoms(self, indices, colour=None):
        """A colour (asked for when not given) for these atoms alone."""
        if indices and (colour := colour or ask_colour(self.v, self.v.atom_over.get(indices[0], {}).get("colour", "#808080"))):
            self.v.set_atoms(indices, colour=colour)

    def hide_atoms(self, indices):
        """These atoms hidden, and no longer selected: nothing unseen stays selected."""
        self.v.set_atoms(indices, hidden=True)
        self.v.select_atoms([i for i in self.v.selected if i not in set(indices)])

    def element_colours(self):
        """The element-colour window (made on first use), shown."""
        if self._elements is None:
            self._elements = ElementColours(self.v)
        self._elements.fill()
        self._elements.show()
        self._elements.raise_()
        return self._elements

    # ---- camera ----------------------------------------------------------------------------------------------
    def look_along(self):
        """Two atoms selected: look along their bond; three: straight at their plane."""
        v = self.v
        x = np.asarray(v.structure.xyz, float)[v.selected] if v.structure is not None else []
        d = x[1] - x[0] if len(x) == 2 else np.cross(x[1] - x[0], x[2] - x[0]) if len(x) == 3 else np.zeros(3)
        if np.linalg.norm(d) > 1e-9:  # not for three atoms on a line
            v.view_along(d)

    def save_view(self, name=None):
        """The camera kept as a named view ("View 1", "View 2", ... when no name is given); returns the name."""
        v = self.v
        name = name or next(n for k in itertools.count(1) if (n := f"View {k}") not in v.views)
        v.save_view(name)
        v.notice.emit("info", f"Saved as “{name}”: the Views button on the 3D view brings it back.")
        return name

    def thumbnail(self, name):
        """A small picture of the scene from saved view `name` (made off screen, the live camera stays)."""
        v, d = self.v, self.v.views[name]
        key = json.dumps([d, v.undo.index()], sort_keys=True)  # the camera and the scene's last step: an edit makes it anew
        if self._thumbs.get(name, (None,))[0] != key:
            pix = QtGui.QPixmap()
            try:
                p = v._offscreen()
                try:
                    c = p.camera
                    c.SetPosition(d["position"])
                    c.SetFocalPoint(d["focal_point"])
                    c.SetViewUp(d["up"])
                    c.SetParallelProjection(d["parallel"])
                    c.SetParallelScale(d["scale"])
                    c.SetViewAngle(d["angle"])
                    p.renderer.ResetCameraClippingRange()
                    img = np.ascontiguousarray(p.screenshot(return_img=True)[:, :, :3])
                finally:
                    p.close()
                h, w, _ = img.shape
                pix = QtGui.QPixmap.fromImage(QtGui.QImage(img.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).scaled(
                    *THUMB, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
            except Exception:  # shortcut: no off-screen OpenGL here; the view is listed by its name alone
                return pix  # not kept: the next time may work
            self._thumbs[name] = (key, pix)
        return self._thumbs[name][1]

    def views_popup(self, at=None):
        """The saved views, opened under the Views button (or at global point `at`)."""
        p = ViewsPopup(self)
        p.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        p.move(at or self.b_views.mapToGlobal(QtCore.QPoint(0, self.b_views.height() + 2)))
        p.show()
        return p

    def gizmo(self, on):
        """The clickable orientation gizmo shown or hidden; False when it could not be made (the caller shows the
        plain triad). Its ends are named a, b, c for a cell whose axes lie along x, y, z."""
        v = self.v
        try:
            if self._gizmo is None and on:
                self._gizmo = v.pl.add_camera_orientation_widget()
                self._gizmo.GetRepresentation().AnchorToLowerLeft()  # where the triad was; the bars are on the right
            if self._gizmo is not None:
                cell = None if v.structure is None else v.structure.cell
                # shortcut: named when switched on; a structure opened later keeps the names until Axes is toggled
                abc = cell is not None and np.allclose(cell, np.diag(np.diag(cell))) and (np.diag(cell) > 0).all()
                rep = self._gizmo.GetRepresentation()
                for name, text in zip("XYZ", "abc" if abc else "XYZ"):
                    getattr(rep, f"Set{name}PlusLabelText")(text)
                self._gizmo.SetEnabled(bool(on))
            return True
        except Exception:  # an OpenGL without what the widget needs
            self._gizmo = None
            return False

    # ---- the quick toggles on the view -----------------------------------------------------------------------
    def _build_strip(self):
        v, acts = self.v, self.v.actions()
        s = self.strip = QtWidgets.QFrame(v, objectName="quickStrip", frameShape=QtWidgets.QFrame.StyledPanel,
                                          autoFillBackground=True)
        s.setAccessibleName("Quick toggles of the 3D view")
        row = QtWidgets.QHBoxLayout(s)
        row.setContentsMargins(3, 1, 3, 1)
        row.setSpacing(1)
        self.toggles = {k: _Toggle(acts[k], text, s) for k, text in STRIP}
        self.b_views = QtWidgets.QToolButton(s, text="Views", autoRaise=True,
                                             toolTip="Saved views: come back to a camera position (Ctrl+B saves this one)")
        self.b_views.clicked.connect(lambda: self.views_popup())
        for b in (*self.toggles.values(), self.b_views):
            row.addWidget(b)
        s.adjustSize()
        s.move(8, 8)
        s.raise_()

    # ---- what is under the mouse -----------------------------------------------------------------------------
    def _display(self, q):
        """A point of the render widget (Qt: logical pixels, y down) as VTK counts it (device pixels, y up)."""
        f = self.v.pl.devicePixelRatioF()
        return int(q.x() * f), int((self.v.pl.height() - 1 - q.y()) * f)

    def bar_at(self, x, y):
        """Name of the colour bar at display point (x, y), else None."""
        w, h = self.v.pl.renderer.GetSize()
        for name, b in self.v.bars.items():
            (x0, y0), (dx, dy) = b.GetPosition(), b.GetPosition2()
            if b.GetVisibility() and x0 <= x / max(w, 1) <= x0 + dx and y0 <= y / max(h, 1) <= y0 + dy:
                return name
        return None

    def bar_layer(self, name):
        """(key, layer) a colour bar belongs to; None for the atoms' bar."""
        v, key = self.v, name.rsplit(":", 1)[0]
        o = v.objs.get(key)
        if o is None or "layers" not in o:
            return None
        p, i = part_of(name)
        l = o.layer(field="axis") if p == "slice" else o.layer(i)
        return l and (key, l)

    def target(self, x, y):
        """What display point (x, y) is on, as a dict: kind "atom" (atom), "surface" (key, layer id, part "+", "-",
        "surf" or "slice", at: the world point, and where in the mesh), "bar" (bar) or "empty"."""
        v = self.v
        if name := self.bar_at(x, y):
            return dict(kind="bar", bar=name)
        found, many = v._mesh_at(x, y), v._many_at(x, y)
        actor, at, point, cell = found or (None,) * 4
        if many is not None and (not found or many[2] < scene_many.depth(v.pl.renderer, x, y, at)):
            return dict(kind="atom", atom=many[0])
        if not found:
            return dict(kind="empty")
        if actor is not None and actor is getattr(v, "atoms_actor", None):
            i = v._atom_at(at)
            return dict(kind="atom", atom=i) if i >= 0 else dict(kind="empty")
        name = next((n for n, a in v.pl.actors.items() if a is actor), "")
        key, (p, i) = name.rsplit(":", 1)[0], part_of(name) if ":" in name else ("", 0)
        if key in v.objs and "layers" in v.objs[key] and p in (*SURFACES, "slice"):
            if p == "slice":
                i = v.objs[key].layer(field="axis")["id"]
            return dict(kind="surface", key=key, layer=i, part=p, at=at, actor=name, point=point, cell=cell)
        return dict(kind="empty")

    def _mapped(self, t):
        """The bar a surface target's colours are read from, None when it has one colour."""
        o, l = self.v.objs[t["key"]], self.v.objs[t["key"]].layer(t["layer"])
        sfx = f"#{l['id']}" if l["id"] else ""
        if t["part"] == "slice":
            return f"{t['key']}:slice"
        if l["type"] == "surf":
            return f"{t['key']}:surf{sfx}" if l["colour_by"] and o["has_values"] else None
        return f"{t['key']}:+{sfx}" if l["colour_by"] in o["maps"] else None

    def value(self, t):
        """The value a mapped surface shows at target t (None: it has one colour, or no value there)."""
        if self._mapped(t) is None:
            return None
        if t["point"] < 0:  # found in the cube, not on its mesh (_meet): so is the colour's value
            o = self.v.objs[t["key"]]
            return float(self.v.sampled(o["maps"][o.layer(t["layer"])["colour_by"]], [t["at"]])[0])
        a = self.v.pl.actors[t["actor"]]
        a.mapper.Update()
        d = a.mapper.dataset
        name = next((n for n in ("mapped", "raw") if n in d.point_data), "values")  # raw: before a log scale cut it off
        if name in d.point_data and 0 <= t["point"] < d.n_points:
            return float(d.point_data[name][t["point"]])
        if name in d.cell_data and 0 <= t["cell"] < d.n_cells:
            return float(d.cell_data[name][t["cell"]])
        return None

    def hover_text(self, x, y):
        """The tooltip for display point (x, y): an atom's label and element; on a coloured surface the value there;
        on an isosurface its name and isovalue; "" over nothing."""
        v, t = self.v, self.target(x, y)
        if t["kind"] == "atom":
            return f"{v.atom_info(t['atom'])['label']} ({v.structure.symbols[t['atom']]})"
        if t["kind"] != "surface":
            return ""
        o = v.objs[t["key"]]
        if (val := self.value(t)) is not None and np.isfinite(val):
            bar = v.bars.get(self._mapped(t))
            f = v.bar_factor(o, o.layer(t["layer"])) if bar is not None else 1.0
            return f"{bar.GetTitle() if bar is not None else o['title']}: {f * val:.4g}\n{t['key']}"
        if t["part"] in ("+", "-"):
            return f"{t['key']}: isovalue {'−' if t['part'] == '-' else ''}{v.iso_text(o, o.layer(t['layer'])['iso'], 4)}"
        return t["key"]

    # ---- right-click menus -----------------------------------------------------------------------------------
    def menu(self, t):
        """The right-click menu for target t (target()): of an atom, a surface or the empty view."""
        v, m, acts = self.v, QtWidgets.QMenu(self.v), self.v.actions()
        if t["kind"] == "atom":
            i = t["atom"]
            idx = list(v.selected) if i in v.selected else [i]  # a selected atom stands for the selection
            m.addAction("Select molecule", lambda: v.select_atoms(v.fragment_of(i)))
            m.addAction("Hide", lambda: self.hide_atoms(idx))
            sub = _submenu(m, "Style")
            for st, text in zip((None, *STYLES[:4]), ("As the molecule", *STYLE_NAMES)):
                sub.addAction(text, lambda st=st: v.set_atoms(idx, style=st))
            m.addAction("Colour…", lambda: self.colour_atoms(idx))
            a = m.addAction("Label")
            a.setCheckable(True)
            a.setChecked(all(v.atom_over.get(j, {}).get("label") is True for j in idx))
            a.triggered.connect(lambda on: v.set_atoms(idx, label=True if on else None))
            m.addAction("Measure from here", lambda: (v.set_mode("distance"), v.click_atom(i)))
            m.addAction("Centre here", lambda: v.centre_on(np.asarray(v.structure.xyz, float)[i]))
        elif t["kind"] == "surface":
            key, lid = t["key"], t["layer"]
            o, l = v.objs[key], v.objs[key].layer(t["layer"])
            m.addAction("Hide", lambda: v.edit(key, lid, visible=False))
            m.addAction("Show only", lambda: self.show_only(key, lid))
            a = m.addAction("Colour…", lambda: self.colour_surface(key, lid, t["part"]))
            a.setEnabled(l["type"] == "iso" and l["colour_by"] not in o["maps"])  # one colour, not a colour scale
            if l["type"] != "slice":
                sub = _submenu(m, "Opacity")
                for pc in (25, 50, 75, 100):
                    sub.addAction(f"{pc} %", lambda pc=pc: v.edit(key, lid, opacity=pc / 100))
            m.addAction("Select in list", lambda: (v.select(key), v.set_active(key, lid)))
        else:
            sub = _submenu(m, "Look")
            for n in v.look_names():
                sub.addAction(n, lambda n=n: self.put_look(n))
            if v.structure is not None:
                m.addMenu(self.select_menu(m))
            m.addAction(acts["reset_view"])
            m.addAction(acts["save_image"])
        return m

    def put_look(self, name):
        try:
            self.v.apply_look(name)
        except ValueError as e:  # a saved look whose file is gone or no longer a look
            self.v.notice.emit("error", f"That look could not be put on: {e}")

    def show_only(self, key, layer):
        """Every other surface and slice hidden: one undo step."""
        v = self.v
        with step(v, "show only", v._look_state, v._put_look):
            for k, o in v.objs.items():
                for l in dict.get(o, "layers", ()):
                    if l["visible"] != (on := k == key and l["id"] == layer):
                        v.edit(k, l["id"], visible=on)

    def colour_surface(self, key, layer, part="+", colour=None):
        """A colour (asked for when not given) for one lobe of an isosurface."""
        v, l = self.v, self.v.objs[key].layer(layer)
        part = part if part in ("+", "-") else "+"
        if colour := colour or ask_colour(v, l["colours"][part] or v.theme["lobe_pos" if part == "+" else "lobe_neg"]):
            v.edit(key, layer, colours={**l["colours"], part: QtGui.QColor(colour).name()})

    # ---- mouse -----------------------------------------------------------------------------------------------
    def double_click(self, x, y):
        """A double-click at display point (x, y): a colour bar opens its range, an atom or a surface point becomes
        the view's centre. Returns the range editor when it opened one."""
        v, t = self.v, self.target(x, y)
        if v.mode in ("build", "move"):  # there it is two quick clicks: the view must not move away under the third
            return
        if t["kind"] == "bar" and self.bar_layer(t["bar"]):
            e = RangeEditor(self, t["bar"])
            e.setAttribute(QtCore.Qt.WA_DeleteOnClose)
            e.move(QtGui.QCursor.pos())
            e.show()
            return e
        if t["kind"] == "atom":
            v.centre_on(np.asarray(v.structure.xyz, float)[t["atom"]])
        elif t["kind"] == "surface":
            v.centre_on(t["at"])

    def _hover(self):
        if self._at is None or QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton or not self.v.pl.underMouse():
            return
        if text := self.hover_text(*self._display(self._at)):
            QtWidgets.QToolTip.showText(self.v.pl.mapToGlobal(self._at), text, self.v.pl)

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QtCore.QEvent.MouseMove, QtCore.QEvent.MouseButtonPress, QtCore.QEvent.Leave, QtCore.QEvent.Wheel):
            self._timer.stop()
            QtWidgets.QToolTip.hideText()
            if t == QtCore.QEvent.MouseMove and e.buttons() == QtCore.Qt.NoButton:  # never during a drag
                self._at = e.position().toPoint()
                self._timer.start()
            elif t == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.RightButton:
                self._down = e.position().toPoint()
        elif t == QtCore.QEvent.MouseButtonRelease and e.button() == QtCore.Qt.RightButton:
            p, self._down, q = self._down, None, e.position().toPoint()
            if p is not None and (q - p).manhattanLength() <= 3:  # a right-drag zooms, it opens no menu
                at = e.globalPosition().toPoint()
                QtCore.QTimer.singleShot(0, lambda: self._popup(q, at))  # after VTK has seen the release
        elif t == QtCore.QEvent.MouseButtonDblClick and e.button() == QtCore.Qt.LeftButton:
            self.double_click(*self._display(e.position().toPoint()))
        return False

    def _popup(self, q, at):
        if self.v.right_click(q):
            return
        m = self.menu(self.target(*self._display(q)))
        m.aboutToHide.connect(m.deleteLater)
        m.popup(at)
