"""The Display tab's view of the 3D scene: LayerList ("In the view": the molecule and every object with its layers)
and Inspector (the controls of the layer chosen there, in fold-away sections), plus the toolbar's Look button.
Everything is set through SceneView.edit, so every change is an undo step and is saved with the scene."""
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import looks
from nosgui.decimals import DecimalValidator
from nosgui.scene_framework import COMPONENTS
from nosgui.scene_style import LOOK_LAYER, MOL, NAMES, colormap, load_presets, save_preset
from nosgui.scene_tools import PALETTE
from nosgui.scene_undo import step
from nosgui.viewer import HI, LO, default_iso

Qt = QtCore.Qt
# a layer's material and outline (scene_style.LAYER); None: as the look has it
MATERIALS = [("As the look has it", None), *((text, name) for name, text in looks.MATERIAL_NAMES.items())]
LAYERS_SEEN = [("Front only over a cartoon", None), ("Front only", True), ("Front and back", False)]
OUTLINES = [("As the look has it", None), ("Dark outline", True), ("No outline", False)]


_strips = {}


def strip(cmap, reverse=False, w=72, h=12):
    """A painted strip of a colour scale (a matplotlib name or a list of colours); grey for one that does not exist."""
    k = (repr(cmap), reverse, w, h)
    if k not in _strips:
        pm = QtGui.QPixmap(w, h)
        pm.fill(QtGui.QColor("#b0b0b0"))
        try:
            from matplotlib import colormaps
            c = colormap(cmap, reverse)
            rgba = ((colormaps[c] if isinstance(c, str) else c)(np.linspace(0, 1, w)) * 255).astype(np.uint8)
            img = QtGui.QImage(np.tile(rgba[None], (h, 1, 1)).tobytes(), w, h, 4 * w, QtGui.QImage.Format_RGBA8888)
            pm = QtGui.QPixmap.fromImage(img.copy())
        except (KeyError, ValueError):
            pass
        _strips[k] = pm
    return _strips[k]


def swatch(*colours, size=14):
    """Squares of the colours side by side (two for a both-sign layer)."""
    pm = QtGui.QPixmap(size * len(colours), size)
    p = QtGui.QPainter(pm)
    for i, c in enumerate(colours):
        p.fillRect(i * size, 0, size, size, QtGui.QColor(c))
        p.setPen(QtGui.QColor(0, 0, 0, 90))
        p.drawRect(i * size, 0, size - 1, size - 1)
    p.end()
    return pm


def born(o, l):
    """The colour scale and range a surface mesh came with (the task's choice): noted the first time the layer is
    seen (LayerList.refresh), so a later change of them can be reset."""
    return dict.setdefault(o, "born", {}).setdefault(l["id"], {k: deepcopy(l[k]) for k in ("cmap", "clim")}
                                                     if l["type"] == "surf" else {})


def defaults(o, l):
    """What "Reset to default" gives layer l: the look fields as a new layer has them, the customary isovalue; a
    surface mesh keeps the colour scale and range it came with (the task's choice)."""
    if l["type"] == "slice":
        return dict(cmap=None, reversed=False, slim=None)
    d = dict(opacity=None, style="solid", colours={"+": None, "-": None}, cmap=None, reversed=False, clim=None,
             symmetric=True, clip=True, material=None, outline=None, front=None) | deepcopy(born(o, l))
    return d | {"iso": default_iso(o, l)} if l["type"] == "iso" else d


def mapped(o, l):
    """Layer l is drawn in a colour scale (not in one colour, not in colours the mesh brings)."""
    if l["type"] == "slice":
        return True
    return bool(l["colour_by"]) and (o["has_values"] if l["type"] == "surf" else True)


class Palette(QtWidgets.QFrame):
    """A small pop-up of colours: scene_tools.PALETTE, the look's own colour, and More… for any colour. on_pick gets
    "#rrggbb", or None for the look's own."""
    def __init__(self, parent, on_pick):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.on_pick = on_pick
        g = QtWidgets.QGridLayout(self)
        g.setSpacing(2)
        for i, c in enumerate(PALETTE):
            b = QtWidgets.QToolButton(icon=QtGui.QIcon(swatch(c, size=18)), autoRaise=True)
            b.setAccessibleName(f"Colour {c}")
            b.clicked.connect(lambda _=False, c=c: self.pick(c))
            g.addWidget(b, i // 5, i % 5)
        own = QtWidgets.QPushButton("Default", toolTip="The colour the look gives it")
        own.clicked.connect(lambda: self.pick(None))
        more = QtWidgets.QPushButton("More…")
        more.clicked.connect(self._more)
        g.addWidget(own, 2, 0, 1, 3)
        g.addWidget(more, 2, 3, 1, 2)

    def pick(self, c):
        self.close()
        self.on_pick(c)

    def _more(self):
        dlg = QtWidgets.QColorDialog(self.parentWidget())
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.colorSelected.connect(lambda c, f=self.on_pick: f(c.name()))  # not through self: it is gone by then
        self.close()
        dlg.show()


class Histogram(QtWidgets.QWidget):
    """How often each |value| of the cube occurs (log count), on the isovalue slider's log axis; negative values
    tinted. Every isosurface of the cube has a marker that can be dragged to set its isovalue."""
    BINS = 120

    def __init__(self, view):
        super().__init__()
        self.view, self.key, self._for, self._hist, self._drag = view, "", None, None, None
        self.setFixedHeight(60)
        self.setAccessibleName("Histogram of the values")
        self.setToolTip("How often each value occurs in the map (log scale; negative values in the second colour).\n"
                        "Drag a marker to set that surface's isovalue.")

    def show_object(self, key):
        self.key = key
        self.update()

    def markers(self):
        """[(layer id, isovalue)] of the cube's isosurfaces."""
        o = self.view.objs.get(self.key)
        return [(l["id"], l["iso"]) for l in o["layers"] if l["type"] == "iso"] if o and o["kind"] == "cube" else []

    def _span(self):
        """(left, width) of the value axis in this widget: where the isovalue slider's handle travels when the slider
        is shown under it, so a marker stands above the handle; else the whole width."""
        s = self.view.c_iso
        if s.isVisible() and s.window() is self.window() and s.width() > 30:
            return s.mapTo(self.window(), QtCore.QPoint(0, 0)).x() - self.mapTo(self.window(), QtCore.QPoint(0, 0)).x() + 7, s.width() - 14
        return 0, max(self.width() - 1, 1)

    def x_of(self, iso):
        x0, w = self._span()
        return x0 + (np.log10(iso) - LO) / (HI - LO) * w

    def iso_at(self, x):
        x0, w = self._span()
        return float(10 ** (LO + (HI - LO) * min(max((x - x0) / w, 0.0), 1.0)))

    def _counts(self, o):
        if self._for is not o["grid"]:
            v, edges = np.asarray(o["grid"]["values"]), np.linspace(LO, HI, self.BINS + 1)
            self._hist = [np.log1p(np.histogram(np.log10(s * v[s * v > 0]), edges)[0]) for s in (1, -1)]
            self._for = o["grid"]
        return self._hist

    def paintEvent(self, _):
        p, pal = QtGui.QPainter(self), self.palette()
        p.fillRect(self.rect(), pal.base())
        o = self.view.objs.get(self.key)
        if not o or o["kind"] != "cube":
            return
        pos, neg = self._counts(o)
        (x0, span), h = self._span(), self.height() - 2
        top, w = max(pos.max(), neg.max(), 1e-9), span / self.BINS
        text, tint = QtGui.QColor(pal.text().color()), QtGui.QColor(self.view.theme["lobe_neg"])
        text.setAlpha(110)
        tint.setAlpha(130)
        for counts, colour in ((pos, text), (neg, tint)):
            for i, c in enumerate(counts):
                if c:
                    p.fillRect(QtCore.QRectF(x0 + i * w, 1 + h * (1 - c / top), w, h * c / top), colour)
        for i, iso in self.markers():
            l = o.layer(i)
            p.setPen(QtGui.QPen(QtGui.QColor(l["colours"]["+"] or self.view.theme["lobe_pos"]), 3 if i == o["active"] else 1.5))
            x = self.x_of(iso)
            p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))

    def mousePressEvent(self, e):
        ms = self.markers()
        if not ms or e.button() != Qt.LeftButton:
            return
        x = e.position().x()
        self._drag = min(ms, key=lambda m: abs(self.x_of(m[1]) - x))[0]  # the nearest marker comes along
        self.view.settle()
        self.view._coarse = True  # as the slider's drag: coarse previews, the refined surface on release
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.view.edit(self.key, self._drag, iso=self.iso_at(e.position().x()))

    def mouseReleaseEvent(self, e):
        if self._drag is None:
            return
        i, self._drag, self.view._coarse = self._drag, None, False
        self.view.edit(self.key, i, iso=self.view.objs[self.key].layer(i)["iso"])
        self.view.settle()


class Section(QtWidgets.QWidget):
    """A part of the inspector: a heading that folds the form under it."""
    def __init__(self, title):
        super().__init__()
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = QtWidgets.QToolButton(text=title, objectName="groupHeading", checkable=True, checked=True,
                                          autoRaise=True, arrowType=Qt.DownArrow, toolButtonStyle=Qt.ToolButtonTextBesideIcon)
        self.head.setAccessibleName(f"{title}: show or fold")
        self.body = QtWidgets.QWidget()
        self.form = QtWidgets.QFormLayout(self.body)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.head.toggled.connect(lambda on: (self.body.setVisible(on),
                                              self.head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)))
        v.addWidget(self.head)
        v.addWidget(self.body)


def _line(*items):
    h = QtWidgets.QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    for x in items:
        if x is None:
            h.addStretch(1)
        else:
            h.addWidget(QtWidgets.QLabel(x) if isinstance(x, str) else x, int(isinstance(x, (QtWidgets.QSlider, QtWidgets.QComboBox))))
    return h


class Inspector(QtWidgets.QWidget):
    """The controls of the layer chosen in the view (view.sel and its active layer), in sections shown only when they
    apply. It takes the view's own controls (c_iso, c_opacity, the slice row, ...) into its sections and stands for
    view.controls from then on."""
    def __init__(self, view):
        super().__init__()
        self.view, self._resets = view, []
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        old = view.controls
        for w in (view.c_title, view.c_iso, view.c_iso_box, view.c_pm, view.c_opacity, view.c_cb, view.c_nuclear,
                  view.c_paths, view.c_slice, view.c_axis, view.c_contours, view.c_every, view.c_interval,
                  view.c_log, view.c_handle):
            w.setParent(None)  # out of the flat form
        view.controls = self
        old.deleteLater()
        v.addWidget(view.c_title)
        number = DecimalValidator()

        s = self.s_surface = Section("Surface")
        self.hist = Histogram(view)
        s.form.addRow(self.hist)
        self.unit = QtWidgets.QToolButton(text="e/bohr³", toolTip="Show the isovalue in e/bohr³ or in e/Å³")
        self.unit.setAccessibleName("Unit of the isovalue")
        self.unit.clicked.connect(lambda: self.set_unit(view.iso_unit == 1.0))
        self.unit_slice = QtWidgets.QToolButton(toolTip="Show the range and the colour bar in e/bohr³ or in e/Å³")  # a slice has no isovalue row
        self.unit_slice.setAccessibleName("Unit of the colour range")
        self.unit_slice.clicked.connect(lambda: self.set_unit(view.theme["bar"]["density"] == "au"))
        self.row(s, "Isovalue", _line(view.c_iso, view.c_iso_box, self.unit), lambda o, l: {"iso": default_iso(o, l)} if l["type"] == "iso" else {})
        view.c_pm.setText("Both signs")
        view.c_pm.setToolTip("Show the negative lobe too (orbitals, difference maps)")
        self.row(s, None, view.c_pm)

        s = self.s_colour = Section("Colour")
        self.one, self.by = QtWidgets.QRadioButton("One colour"), QtWidgets.QRadioButton("By property")
        self.one.clicked.connect(lambda: self.set(colour_by=None))
        self.by.clicked.connect(lambda: view.c_cb.setCurrentIndex(1) if view.c_cb.count() > 1 else self.sync())
        both = QtWidgets.QButtonGroup(self)  # one choice, though each sits in its own row
        both.addButton(self.one)
        both.addButton(self.by)
        self.sw = {}
        for sign, name in (("+", "Colour of the positive lobe"), ("-", "Colour of the negative lobe")):
            b = self.sw[sign] = QtWidgets.QToolButton(autoRaise=True)
            b.setAccessibleName(name)
            b.setToolTip(name)
            b.clicked.connect(lambda _=False, sign=sign: self.pick_colour(sign))
        self.r_one = self.row(s, None, _line(self.one, self.sw["+"], self.sw["-"]), {"colours": {"+": None, "-": None}}, "the colour")
        view.c_cb.setAccessibleName("Property to colour by")
        self.r_by = self.row(s, None, _line(self.by, view.c_cb))
        self.cmap, self._cmaps = QtWidgets.QComboBox(), [None]
        self.cmap.setAccessibleName("Colour scale")
        self.cmap.setIconSize(QtCore.QSize(72, 12))
        self.cmap.addItem("Automatic")
        for group, entries in looks.CMAPS.items():
            self.cmap.addItem(group)  # a heading, not a choice
            self.cmap.model().item(self.cmap.count() - 1).setFlags(Qt.NoItemFlags)
            self._cmaps.append(...)
            for c in entries:
                self.cmap.addItem(QtGui.QIcon(strip(c)), c)
                self._cmaps.append(c)
        self.cmap.currentIndexChanged.connect(lambda i: self.set(cmap=self._cmaps[i]))
        self.rev = QtWidgets.QCheckBox("Reverse")
        self.rev.setAccessibleName("Reverse the colour scale")
        self.rev.toggled.connect(lambda on: self.set(reversed=on))
        self.r_cmap = self.row(s, "Colour scale", _line(self.cmap, self.rev), {"cmap": None, "reversed": False})
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["Automatic", "Symmetric about zero", "Fixed"])
        self.mode.setAccessibleName("Colour range")
        self.mode.currentIndexChanged.connect(self._mode)
        self.r_mode = self.row(s, "Range", _line(self.mode, self.unit_slice), lambda o, l: {"slim": None} if l["type"] == "slice"
                               else {"clim": defaults(o, l)["clim"], "symmetric": True})
        self.lo, self.hi = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        for w, name in ((self.lo, "Lowest value of the colour range"), (self.hi, "Highest value of the colour range")):
            w.setValidator(number)
            w.setAccessibleName(name)
            w.editingFinished.connect(self._typed_range)
        self.keep = QtWidgets.QPushButton("Keep this range", toolTip="Fix the colours to the range shown now: it no longer "
                                                                     "follows the isovalue or the data")
        self.keep.clicked.connect(lambda: self.mode.setCurrentIndex(2))
        self.r_range = self.row(s, None, _line(self.lo, "to", self.hi, self.keep))

        s = self.s_style = Section("Style")
        self.style = QtWidgets.QComboBox()
        for text, data in (("Solid", "solid"), ("Mesh", "mesh"), ("Dots", "dots")):
            self.style.addItem(text, data)
        self.style.setAccessibleName("Surface style")
        self.style.currentIndexChanged.connect(lambda i: self.set(style=self.style.itemData(i)))
        self.r_style = self.row(s, "Style", self.style, {"style": "solid"})
        self.op_box = QtWidgets.QSpinBox(minimum=5, maximum=100, suffix=" %")
        self.op_box.setAccessibleName("Opacity in per cent")
        self.op_box.valueChanged.connect(lambda v: view._typed(opacity=v / 100))
        self.row(s, "Opacity", _line(view.c_opacity, self.op_box), {"opacity": None})
        self.material, self.outline = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for text, data in MATERIALS:
            self.material.addItem(text, data)
        for text, data in OUTLINES:
            self.outline.addItem(text, data)
        self.material.setAccessibleName("Material")
        self.outline.setAccessibleName("Outline")
        self.material.currentIndexChanged.connect(lambda i: self.set(material=self.material.itemData(i)))
        self.outline.currentIndexChanged.connect(lambda i: self.set(outline=self.outline.itemData(i)))
        self.r_material = self.row(s, "Material", self.material, {"material": None})
        self.r_outline = self.row(s, "Outline", self.outline, {"outline": None})
        self.front = QtWidgets.QComboBox(accessibleName="What a see-through surface shows", toolTip="Front only: the nearest layer "
                                         "of the surface alone, so that what lies inside a folded one stays clear")
        for text, data in LAYERS_SEEN:
            self.front.addItem(text, data)
        self.front.currentIndexChanged.connect(lambda i: self.set(front=self.front.itemData(i)))
        self.r_front = self.row(s, "See-through", self.front, {"front": None})
        self.clip = QtWidgets.QCheckBox("Cut by the clip plane", toolTip="Off: this layer stays whole while Clip surfaces is on")
        self.clip.toggled.connect(lambda on: self.set(clip=on))
        self.r_clip = self.row(s, None, self.clip, {"clip": True}, "clipping")

        s = self.s_slice = Section("Slice")
        view.c_slice.setText("Show the plane")
        self.through = QtWidgets.QPushButton("Through atoms", toolTip="Lay the plane through the selected atoms (three or more).\n"
                                             "With three, “View onto plane” in the atoms' panel shows it face on.")
        self.through.clicked.connect(view.slice_through_atoms)
        self.row(s, None, _line(view.c_slice, "along", view.c_axis))
        self.row(s, None, _line(self.through, view.c_handle, None))
        self.row(s, None, _line(view.c_contours, view.c_every, view.c_interval, view.c_log, None))

        s = self.s_points = Section("Critical points")
        self.row(s, None, view.c_nuclear)
        self.row(s, None, view.c_paths)
        self.sections = (self.s_surface, self.s_colour, self.s_style, self.s_slice, self.s_points)
        for s in self.sections:
            v.addWidget(s)
        for sig in (view.selectionChanged, view.layersChanged, view.themeChanged, view.objectsChanged):
            sig.connect(lambda *_: self.sync())
        view._sync()
        self.sync()

    def row(self, section, label, w, default=None, what=None):
        """One row of a section: `w` (a widget or a layout) under `label` (None: across the form). With `default`
        ({layer field: value}, or a function of (object, layer) giving that) a small reset arrow stands beside it
        whenever the layer differs from it. Returns the row's widget (QFormLayout.setRowVisible takes it)."""
        host = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(host)
        h.setContentsMargins(0, 0, 0, 0)
        h.addLayout(w, 1) if isinstance(w, QtWidgets.QLayout) else h.addWidget(w, 1)
        if default is not None:
            b = QtWidgets.QToolButton(text="↺", autoRaise=True, toolTip="Back to the default")
            b.setAccessibleName(f"Reset {what or label.lower()}")
            sp = b.sizePolicy()
            sp.setRetainSizeWhenHidden(True)  # the row does not jump when the arrow comes and goes
            b.setSizePolicy(sp)
            b.clicked.connect(lambda: self.reset(default))
            h.addWidget(b)
            self._resets.append((b, default))
        section.form.addRow(label, host) if label else section.form.addRow(host)
        return host

    def cur(self):
        """(key, object, layer) the controls stand for; the layer is None for points and arrows, all None for nothing."""
        o = self.view.objs.get(self.view.sel)
        return (self.view.sel, o, o.layer() if o is not None and "layers" in o else None) if o is not None else ("", None, None)

    def set(self, **kw):
        """Fields of the shown layer, as one undo step each."""
        key, o, l = self.cur()
        if l is None:
            return
        self.view.settle()
        self.view.edit(key, l["id"], **kw)
        self.view.settle()

    def reset(self, default):
        key, o, l = self.cur()
        if l is not None:
            self.set(**deepcopy(default(o, l) if callable(default) else default))

    def set_unit(self, angstrom):
        """Densities in e/Å³ (True) or e/bohr³: the isovalue box here and the colour bars (theme["bar"]["density"])
        alike; the scene keeps atomic units."""
        self.view.set_theme(bar={"density": "A" if angstrom else "au"})

    def _show_unit(self, unit):
        v = self.view
        v.iso_unit = unit
        v.c_iso_box.validator().setTop(10.0**HI * unit)
        v._sync()

    def pick_colour(self, sign):
        """The palette for one lobe's colour, under its swatch; returns it."""
        key, o, l = self.cur()
        p = Palette(self, lambda c: self.view.edit(key, l["id"], colours={**l["colours"], sign: c}))
        p.move(self.sw[sign].mapToGlobal(QtCore.QPoint(0, self.sw[sign].height())))
        p.show()
        return p

    def shown_range(self):
        """(low, high) of the colours as drawn now, None when the layer is in one colour or hidden."""
        key, o, l = self.cur()
        if l is None or not mapped(o, l):
            return None
        if l["type"] == "slice":
            return tuple(l["slim"] or o["slim0"])
        sfx = f"#{l['id']}" if l["id"] else ""
        a = next((a for part in ("surf", "+", "-") if (a := self.view.pl.actors.get(f"{key}:{part}{sfx}")) is not None), None)
        return tuple(a.mapper.scalar_range) if a is not None else l["clim"] and tuple(l["clim"])

    def _mode(self, i):
        key, o, l = self.cur()
        fixed = list(self.shown_range() or ()) or None
        if l is None:
            return
        if l["type"] == "slice":
            self.set(slim=tuple(fixed) if i == 2 and fixed else None)
        elif i == 2:
            self.set(clim=fixed) if fixed else self.sync()
        else:
            self.set(clim=None, symmetric=i == 1)

    def _typed_range(self):
        key, o, l = self.cur()
        try:
            lo, hi = float(self.lo.text()), float(self.hi.text())
        except ValueError:
            return self.sync()
        if l is not None:
            lo, hi = (x / self.view.bar_factor(o, l) for x in (lo, hi))  # typed in the unit of the colour bar
        if l is None or not lo < hi or l["type"] == "slice" and lo <= 0 and (o["slog0"] if l["slog"] is None else l["slog"]):
            return self.sync()  # not a range (a log scale starts above 0): the boxes show the one in use again
        self.set(slim=(lo, hi)) if l["type"] == "slice" else self.set(clim=[lo, hi])

    def sync(self):
        """Sections and values from the view."""
        key, o, l = self.cur()
        t = l and l["type"]
        cube = o is not None and o["kind"] == "cube"
        dens = t == "iso" and "e/bohr³" in o["title"]
        unit = self.view.iso_factor(o) if t == "iso" else 1.0  # no density: atomic units
        if self.view.iso_unit != unit:
            self._show_unit(unit)
        fourier = t == "iso" and "e/Å³" in o["title"]  # an Olex2 map: its own unit, nothing to switch
        self.unit.setText("e/Å³" if unit != 1.0 or fourier else "e/bohr³")
        self.unit.setEnabled(not fourier)
        self.unit_slice.setVisible(t == "slice" and "e/bohr³" in o["title"])
        self.unit_slice.setText("e/Å³" if self.view.theme["bar"]["density"] == "A" else "e/bohr³")
        for s, on in zip(self.sections, (t == "iso", t is not None, o is not None and t != "slice", cube,
                                         o is not None and o["kind"] == "points")):
            s.setVisible(on)
        ws = (self.one, self.by, self.cmap, self.rev, self.mode, self.lo, self.hi, self.style, self.op_box, self.material,
              self.outline, self.front, self.clip)
        blocks = [QtCore.QSignalBlocker(w) for w in ws]
        self.hist.show_object(key if t == "iso" else "")
        self.unit.setVisible(dens or fourier)
        self.op_box.setValue(self.view.c_opacity.value())
        for r in (self.r_style, self.r_material, self.r_outline, self.r_front, self.r_clip):
            self.s_style.form.setRowVisible(r, t in ("iso", "surf"))
        if l is not None:
            scale = mapped(o, l)
            self.one.setChecked(not l.get("colour_by"))
            self.by.setChecked(bool(l.get("colour_by")))
            for r in (self.r_one, self.r_by):
                self.s_colour.form.setRowVisible(r, t != "slice")
            self.by.setEnabled(self.view.c_cb.count() > 1)
            for sign, b in self.sw.items():
                b.setVisible(t == "iso" and not scale and (sign == "+" or l["pm"]))
                if t == "iso":
                    b.setIcon(QtGui.QIcon(swatch(l["colours"][sign] or self.view.theme["lobe_pos" if sign == "+" else "lobe_neg"])))
            i = next((i for i, c in enumerate(self._cmaps) if c == l["cmap"]), -1)
            if i < 0:  # a scale the task or a saved look brought
                self.cmap.addItem(QtGui.QIcon(strip(l["cmap"])), str(l["cmap"]) if isinstance(l["cmap"], str) else "Custom")
                self._cmaps.append(l["cmap"])
                i = len(self._cmaps) - 1
            self.cmap.setCurrentIndex(i)
            self.rev.setChecked(l["reversed"])
            fixed = l["slim"] if t == "slice" else l["clim"]
            self.mode.setCurrentIndex(2 if fixed else int(t != "slice" and l["symmetric"]))
            self.mode.model().item(1).setEnabled(t != "slice")
            r = self.shown_range()
            f = self.view.bar_factor(o, l) if r else 1.0
            for w, x in zip((self.lo, self.hi), r or ("", "")):
                w.setText(f"{f * x:.4g}" if r else "")
                w.setEnabled(bool(fixed))
            for row in (self.r_cmap, self.r_mode, self.r_range):  # nothing to set while the layer has one colour
                self.s_colour.form.setRowVisible(row, scale)
            self.style.setCurrentIndex(max(self.style.findData(l.get("style")), 0))
            self.material.setCurrentIndex(max(self.material.findData(l.get("material")), 0))
            self.outline.setCurrentIndex([None, True, False].index(l.get("outline")))
            self.front.setCurrentIndex([None, True, False].index(l.get("front")))
            self.clip.setChecked(l.get("clip", True))
        for b, default in self._resets:
            d = (default(o, l) if callable(default) else default) if l is not None else {}
            b.setVisible(any(k in l and l[k] != v for k, v in d.items()))
        del blocks


class _Tree(QtWidgets.QTreeWidget):
    """The list's tree: a cube dragged onto an isosurface row (from here or from the Project tree) colours it."""
    def dragEnterEvent(self, e):
        e.acceptProposedAction() if isinstance(e.source(), QtWidgets.QTreeWidget) else e.ignore()

    def dragMoveEvent(self, e):
        ok = self.parent().drop_target(e.source(), self.itemAt(e.position().toPoint())) is not None
        e.acceptProposedAction() if ok else e.ignore()

    def dropEvent(self, e):
        hit = self.parent().drop_target(e.source(), self.itemAt(e.position().toPoint()))
        if hit is not None:
            e.acceptProposedAction()
            self.parent().colour_by(*hit)


class LayerList(QtWidgets.QWidget):
    """"In the view": the molecule and every object of the scene with its layers. A row has a tick (shown), a colour
    swatch, the name and a menu; the row chosen is the one the Inspector shows. Rows carry ("mol",), ("obj", key) or
    ("layer", key, id) under Qt.UserRole."""
    visibilityChanged = QtCore.Signal(str, bool)  # an object was shown, hidden or removed (False) from here

    def __init__(self, view):
        super().__init__()
        self.view = view
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.add = QtWidgets.QToolButton(text="+ Add", popupMode=QtWidgets.QToolButton.InstantPopup,
                                         toolTip="Another isosurface, a slice or a surface coloured by another map")
        self.add.setAccessibleName("Add a layer")
        self.add.setMenu(QtWidgets.QMenu(self.add))
        self.add.menu().aboutToShow.connect(self.fill_add)
        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("In the view", objectName="groupHeading"), 1)
        head.addWidget(self.add)
        v.addLayout(head)
        t = self.tree = _Tree(self)
        t.setAccessibleName("In the view")
        t.setColumnCount(4)  # tick, swatch, name, menu
        t.setHeaderHidden(True)
        t.setIndentation(14)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)  # F2 and the menu rename
        t.setTextElideMode(Qt.ElideMiddle)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.setDragDropMode(QtWidgets.QAbstractItemView.DragDrop)
        hd = t.header()
        hd.setStretchLastSection(False)
        hd.setMinimumSectionSize(20)
        for c in range(4):
            hd.setSectionResizeMode(c, QtWidgets.QHeaderView.Stretch if c == 2 else QtWidgets.QHeaderView.ResizeToContents)
        v.addWidget(t)
        for text, key, fn in (("Rename", "F2", self.rename), ("Duplicate", "Ctrl+D", self.duplicate), ("Delete", "Del", self.delete)):
            a = QtGui.QAction(text, t)
            a.setShortcut(QtGui.QKeySequence(key))
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(lambda _=False, fn=fn: self.tree.currentItem() and fn(self.id(self.tree.currentItem())))
            t.addAction(a)
        t.itemChanged.connect(self._changed)
        t.currentItemChanged.connect(lambda it, _: it and self._chosen(self.id(it)))
        t.customContextMenuRequested.connect(lambda pos: (it := t.itemAt(pos)) and self.menu(self.id(it)).exec(t.viewport().mapToGlobal(pos)))
        t.viewport().installEventFilter(self)
        for sig in (view.selectionChanged, view.layersChanged, view.themeChanged, view.objectsChanged):
            sig.connect(lambda *_: self.refresh())
        self.refresh()

    # ---- rows --------------------------------------------------------------------------------------------------
    @staticmethod
    def id(it):
        return tuple(it.data(0, Qt.UserRole))

    def items(self):
        it, out = QtWidgets.QTreeWidgetItemIterator(self.tree), []
        while it.value():
            out.append(it.value())
            it += 1
        return out

    def item(self, *d):
        """The row of ("mol",), ("obj", key) or ("layer", key, id); None when there is none."""
        return next((it for it in self.items() if self.id(it) == d), None)

    def layer(self, d):
        """(object, layer) of a row; the layer is None for an object's own row."""
        o = self.view.objs[d[1]]
        return o, o.layer(d[2]) if d[0] == "layer" else None

    @staticmethod
    def _unnamed(l):
        """An isosurface that was never renamed: its name says its isovalue."""
        return l["type"] == "iso" and l["name"] in ("", NAMES["iso"])

    def text(self, o, l):
        """A layer's name; one that was never renamed says its isovalue, so two isosurfaces can be told apart."""
        return f"{NAMES['iso']} {self.view.iso_text(o, l['iso'])}" if self._unnamed(l) else l["name"] or NAMES[l["type"]]

    def _swatch(self, o, l):
        th = self.view.theme
        if l["type"] == "slice":
            return strip(l["cmap"] or th["cmap_diverging" if o["signed"] else "cmap_sequential"], l["reversed"], 28, 14)
        if mapped(o, l):
            nci = l["type"] == "iso" and o["preset"] == "nci"
            return strip(l["cmap"] or th["cmap_nci" if nci else "cmap_diverging"], l["reversed"], 28, 14)
        if l["type"] == "surf":
            return swatch(th["surface_plain"])
        return swatch(*(l["colours"][s] or th[n] for s, n in (("+", "lobe_pos"), ("-", "lobe_neg")) if s == "+" or l["pm"]))

    def refresh(self):
        """The rows as the view has them now: built anew only when objects or layers came or went."""
        v, t = self.view, self.tree
        want = [("mol",)] + [d for k, o in v.objs.items()
                             for d in [("obj", k), *(("layer", k, l["id"]) for l in dict.get(o, "layers", ()))]]
        block = QtCore.QSignalBlocker(t)
        if [self.id(it) for it in self.items()] != want:
            t.clear()
            parent = None
            for d in want:
                it = QtWidgets.QTreeWidgetItem(parent if d[0] == "layer" else t)
                it.setData(0, Qt.UserRole, d)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | (Qt.ItemIsEditable if d[0] == "layer" else Qt.NoItemFlags))
                if d[0] == "obj":
                    parent = it
                b = QtWidgets.QToolButton(text="…", autoRaise=True, minimumWidth=26)
                b.clicked.connect(lambda _=False, d=d, b=b: self.menu(d).exec(b.mapToGlobal(QtCore.QPoint(0, b.height()))))
                t.setItemWidget(it, 3, b)
            t.expandAll()
        for it in self.items():
            d = self.id(it)
            if d[0] == "mol":
                name, on = "Molecule", v.structure is not None and v.molecule_shown()
            else:
                o, l = self.layer(d)
                if l:
                    born(o, l)
                name, on = (self.text(o, l), l["visible"]) if l else (d[1], o["visible"])
                it.setIcon(1, QtGui.QIcon(self._swatch(o, l) if l else swatch(COMPONENTS[o["component"]][1]))
                           if l or o["kind"] == "framework" else QtGui.QIcon())
                it.setToolTip(2, f"{name} of {d[1]}" if l else str(o.get("path") or d[1]))
            it.setText(2, name)
            it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
            it.setData(0, Qt.AccessibleTextRole, f"Show {name}")
            t.itemWidget(it, 3).setAccessibleName(f"Actions for {name}")
        o = v.objs.get(v.sel)
        cur = t.currentItem() and self.id(t.currentItem())
        if o is None:
            if cur and cur != ("mol",):
                t.setCurrentItem(None)
        elif not cur or cur[1:2] != (v.sel,) or cur[0] == "layer" and cur[2] != o["active"]:
            t.setCurrentItem(self.item("layer", v.sel, o["active"]) if "layers" in o else self.item("obj", v.sel), 2)
        rows = min(max(len(want), 3), 9)
        t.setFixedHeight(rows * max(t.sizeHintForRow(0), t.fontMetrics().height() + 6) + 2 * t.frameWidth())
        del block

    def _changed(self, it, col):
        d = self.id(it)
        if col == 2 and d[0] == "layer":  # renamed
            o, l = self.layer(d)
            if it.text(2).strip() and it.text(2) != self.text(o, l):
                self.view.edit(d[1], d[2], name=it.text(2).strip())
            return self.refresh()
        if col != 0:
            return
        on = it.checkState(0) == Qt.Checked
        if d[0] == "mol":
            n = len(self.view.structure.z) if self.view.structure is not None else 0
            with self._step("showing the molecule" if on else "hiding the molecule"):
                self.view.show_atoms() if on else self.view.hide_atoms(range(n))
            self.view.pl.render()
        elif d[0] == "obj":
            with self._step(f"{'showing' if on else 'hiding'} {d[1]}"):
                self.set_shown(d[1], on)
        else:
            self.view.edit(d[1], d[2], visible=on)

    def _shown(self):
        """What the ticks, Show only and Show all change, as their undo step keeps it."""
        v = self.view
        return dict(look=v._look_state(), objs={k: o["visible"] for k, o in v.objs.items()}, atoms=v._atom_look())

    def _put_shown(self, s):
        v = self.view
        for k, on in s["objs"].items():
            if k in v.objs:
                self.set_shown(k, on)  # the Project tree's tick follows
        if s["atoms"] != v._atom_look():
            v._put_atom_look(s["atoms"])
        v._put_look(s["look"])
        self.refresh()

    def _step(self, text):
        """One undo step for what is shown: objects, layers and the molecule's atoms."""
        return step(self.view, text, self._shown, self._put_shown)

    def set_shown(self, key, on):
        if self.view.objs[key]["visible"] != on:
            self.view.set_visible(key, on)
            self.visibilityChanged.emit(key, on)

    def _chosen(self, d):
        """A row was chosen: its object is the selected one, its layer the active one."""
        v = self.view
        if d[0] == "mol":
            return v.select("") if v.sel else None
        if v.sel != d[1]:
            v.select(d[1])
        if d[0] == "layer" and v.objs[d[1]]["active"] != d[2]:
            v.set_active(d[1], d[2])

    def eventFilter(self, obj, e):
        """A click on a swatch opens the palette for that colour (the right half of two: the negative lobe's)."""
        if e.type() == QtCore.QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
            pos = e.position().toPoint()
            it = self.tree.itemAt(pos)
            if it is not None and self.tree.columnAt(pos.x()) == 1 and self.id(it)[0] == "layer":
                r = self.tree.visualRect(self.tree.indexFromItem(it, 1))
                self.pick_colour(self.id(it), "-" if pos.x() > r.center().x() else "+", self.tree.viewport().mapToGlobal(r.bottomLeft()))
        return False

    def pick_colour(self, d, sign="+", at=None):
        """The palette for an isosurface row's colour (the "-" one only when both signs are shown); None for a row
        drawn in a colour scale, whose colours the Inspector's Colour section sets."""
        o, l = self.layer(d)
        if l is None or l["type"] != "iso" or mapped(o, l):
            return None
        sign = sign if l["pm"] else "+"
        p = Palette(self, lambda c: self.view.edit(d[1], d[2], colours={**l["colours"], sign: c}))
        p.move(at or self.mapToGlobal(QtCore.QPoint(0, self.height())))
        p.show()
        return p

    # ---- the row menu ------------------------------------------------------------------------------------------
    def menu(self, d):
        """The row's menu (the … button and the right click)."""
        m = QtWidgets.QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        obj, l = d[0] != "mol", d[0] == "layer" and self.layer(d)[1]
        layered = obj and "layers" in self.view.objs[d[1]]
        entries = [("Rename\tF2", self.rename, bool(l)), ("Duplicate\tCtrl+D", self.duplicate, self._source(d) is not None),
                   ("Delete\tDel", self.delete, obj and (not l or self._removable(d))), None,
                   ("Show only this", self.show_only, True), ("Show all", lambda _: self.show_all(), True), None,
                   ("Reset to default", self.reset, layered),
                   ("Apply this style to all of this kind", self.apply_to_kind, bool(l) and l["type"] != "slice"), None,
                   ("Remove from view", self.remove, obj)]
        for e in entries:
            if e is None:
                m.addSeparator()
            else:
                m.addAction(e[0], lambda fn=e[1]: fn(d)).setEnabled(e[2])
        return m

    def _source(self, d):
        """The layer Duplicate copies: the row's, or the object's active one; None for a slice (one at most)."""
        if d[0] == "mol" or "layers" not in self.view.objs[d[1]]:
            return None
        o, l = self.layer(d)
        l = l or o.layer()
        return l if l["type"] != "slice" else None

    def _removable(self, d):
        o, l = self.layer(d)
        return l["type"] == "slice" or sum(x["type"] != "slice" for x in o["layers"]) > 1

    def rename(self, d):
        if d[0] == "layer":
            self.tree.editItem(self.item(*d), 2)

    def duplicate(self, d):
        """A second layer like this one (an object's row: like its active layer)."""
        l = self._source(d)
        if l is not None:
            name = l["name"] if self._unnamed(l) else f"{l['name'] or NAMES[l['type']]} copy"  # unnamed: its isovalue goes on naming it
            self._try(lambda: self.view.add_layer(d[1], l["type"], **deepcopy({k: v for k, v in l.items() if k not in ("id", "type")})
                                                  | {"name": name}))

    def delete(self, d):
        """Del: a layer goes (the last surface of an object stays); an object's row leaves the view."""
        if d[0] == "layer" and self._removable(d):
            self.view.remove_layer(d[1], d[2])
        elif d[0] == "obj":
            self.remove(d)

    def remove(self, d):
        """The object out of the 3D view (its file stays; tick it in the Project tree to bring it back)."""
        if d[0] != "mol":
            self.view.remove(d[1])
            self.visibilityChanged.emit(d[1], False)

    def show_only(self, d):
        with self._step(f"show only {self.item(*d).text(2)}"):
            for k in list(self.view.objs):
                self.set_shown(k, d[0] != "mol" and k == d[1])
            if d[0] == "layer":
                for l in list(self.view.layers(d[1])):
                    if l["visible"] != (l["id"] == d[2]):
                        self.view.edit(d[1], l["id"], visible=l["id"] == d[2])

    def show_all(self):
        """Everything shown again; a slice plane that is off stays off."""
        with self._step("show all"):
            for k, o in list(self.view.objs.items()):
                self.set_shown(k, True)
                for l in dict.get(o, "layers", ()):
                    if l["type"] != "slice" and not l["visible"]:
                        self.view.edit(k, l["id"], visible=True)
            self.view.show_atoms()
        self.view.pl.render()
        self.refresh()

    def reset(self, d):
        o, l = self.layer(d)
        with step(self.view, f"reset of {d[1]}", self.view._look_state, self.view._put_look):
            for x in [l] if l else list(o["layers"]):
                self.view.edit(d[1], x["id"], **defaults(o, x))

    def apply_to_kind(self, d):
        """This layer's look (opacity, style, colours, colour scale, material) on every layer of the same type whose
        object holds the same kind of data. One undo step."""
        o, l = self.layer(d)
        look = deepcopy({k: l[k] for k in LOOK_LAYER})
        with step(self.view, "look for all of this kind", self.view._look_state, self.view._put_look):
            for k, x in self.view.objs.items():
                if x["kind"] == o["kind"] and x.get("preset") == o.get("preset"):
                    for y in x["layers"]:
                        if y is not l and y["type"] == l["type"]:
                            self.view.edit(k, y["id"], **deepcopy(look))

    # ---- adding and colouring ------------------------------------------------------------------------------------
    def _try(self, fn):
        try:
            return fn()
        except Exception as e:  # a cube that cannot be read: say so, keep the window
            self.view.notice.emit("error", f"That could not be added: {e}")

    def fill_add(self):
        """The + Add menu: what the chosen object's data can be drawn as."""
        m, v = self.add.menu(), self.view
        m.clear()
        cur = self.tree.currentItem() and self.id(self.tree.currentItem())
        key = cur[1] if cur and cur[0] != "mol" else v.sel
        o = v.objs.get(key)
        if o is not None and o["kind"] == "cube":
            m.addAction("Isosurface", lambda: v.add_layer(key))
            m.addAction("Slice", lambda: v.add_layer(key, "slice"))
            sub = m.addMenu("Surface coloured by")
            for k, x in v.objs.items():
                if x["kind"] == "cube" and k != key:
                    sub.addAction(k, lambda p=x["path"]: self._try(lambda: v.add_layer(key, colour_by=p)))
            sub.setEnabled(bool(sub.actions()))
        elif o is not None and o["kind"] == "surface":
            m.addAction("Surface", lambda: v.add_layer(key, "surf", colour_by="own" if o["has_values"] else None))
        else:
            m.addAction("Tick a map or a surface in the Project tree first").setEnabled(False)

    def drop_target(self, source, it):
        """(cube path, key, layer id) when what `source` (this list or the Project tree) drags is a cube and row
        `it` an isosurface of another cube (a cube's own row: its active isosurface); else None."""
        cur = source.currentItem() if isinstance(source, QtWidgets.QTreeWidget) else None
        d = cur and cur.data(0, Qt.UserRole)
        if not d or it is None:
            return None
        if source is self.tree:
            o = self.view.objs.get(d[1]) if d[0] != "mol" else None
            path = o["path"] if o is not None and o["kind"] == "cube" else None
        else:  # the Project tree: ("output", {kind, path, ...})
            path = str(d[1]["path"]) if d[0] == "output" and d[1].get("kind") == "cube" else None
        t = self.id(it)
        if path is None or t[0] == "mol" or self.view.objs[t[1]]["kind"] != "cube" or self.view.objs[t[1]]["path"] == path:
            return None
        o, l = self.layer(t)
        l = l or o.layer(field="iso")
        return (path, t[1], l["id"]) if l["type"] == "iso" else None

    def colour_by(self, path, key, layer):
        """Isosurface `layer` of `key` coloured by the cube at `path`."""
        self._try(lambda: self.view.edit(key, layer, colour_by=str(path)))


# ---- the toolbar's Look button -----------------------------------------------------------------------------------
def current_look(view):
    """The view's look as scene_style.save_preset takes it: its theme (not the font file, which is this machine's),
    the molecule settings, and the look of the chosen surface layer. Left out is what belongs to the data and not to the
    drawing: the colour scale, the units of the colour bars, the labels."""
    d = dict(theme={k: deepcopy(v) for k, v in view.theme.items() if k != "font"},
             mol={k: getattr(view, k) for k in MOL if k not in ("labels", "label_mode")})
    for k in ("density", "potential"):
        del d["theme"]["bar"][k]
    o = view.objs.get(view.sel)
    l = o.layer() if o is not None and "layers" in o else None
    if l is not None and l["type"] != "slice":
        d["layer"] = {k: deepcopy(l[k]) for k in LOOK_LAYER if k not in ("cmap", "reversed")}
    return d


def _pixmap(x):
    """A thumbnail as looks.thumbnail gives it (an (h, w, 3) uint8 array) as a pixmap."""
    a = np.ascontiguousarray(x[..., :3], np.uint8)
    return QtGui.QPixmap.fromImage(QtGui.QImage(a.tobytes(), a.shape[1], a.shape[0], 3 * a.shape[1], QtGui.QImage.Format_RGB888).copy())


class LookButton(QtWidgets.QToolButton):
    """The toolbar's Look button: a pop-up of the scene in every built-in look (looks.names(); click one to put it
    on), the looks saved in `folder` (scene_style.load_presets), and "Save current look…"."""
    SIZE = 96

    def __init__(self, view, folder):
        super().__init__(text="Look", popupMode=QtWidgets.QToolButton.InstantPopup, autoRaise=True,
                         toolTip="Put a whole look on the scene, or save the current one")
        self.view, self.folder = view, folder
        view.looks_folder = folder  # the export window and the right-click menu offer the saved looks too
        self.setAccessibleName("Look")
        self.setMenu(QtWidgets.QMenu(self))
        self.remove_menu = QtWidgets.QMenu("Delete a saved look", self)
        self._key, self._pix, self._todo, self._failed = None, {}, [], False  # the pictures made for scene _key
        self._timer = QtCore.QTimer(self, interval=0, timeout=self._next)
        self.menu().aboutToShow.connect(self.fill)
        self.menu().aboutToHide.connect(self._timer.stop)

    def fill(self):
        """The pop-up, made when it opens: the thumbnails show the scene as it is now. Those made for this scene
        before are there at once; the others come one by one (_next) while the pop-up is open, so it opens without
        a wait however large the scene is."""
        m = self.menu()
        m.clear()
        if (key := self.view.scene_key()) != self._key:
            self._key, self._pix = key, {}
        grid = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(grid)
        blank = QtGui.QPixmap(self.SIZE, self.SIZE)  # the room a picture takes, until it is there
        blank.fill(Qt.transparent)
        self._todo, self._failed = [], False
        for i, name in enumerate(looks.names()):
            b = QtWidgets.QToolButton(text=name, autoRaise=True, toolButtonStyle=Qt.ToolButtonTextUnderIcon)
            b.setAccessibleName(f"Look: {name}")
            b.setIcon(QtGui.QIcon(self._pix.get(name, blank)))
            b.setIconSize(QtCore.QSize(self.SIZE, self.SIZE))
            if name not in self._pix:
                self._todo.append((name, b))
            b.clicked.connect(lambda _=False, name=name: (m.close(), self.apply(name)))
            g.addWidget(b, i // 3, i % 3)
        a = QtWidgets.QWidgetAction(m)
        a.setDefaultWidget(grid)
        m.addAction(a)
        m.addSeparator()
        saved = load_presets(self.folder)
        for name, d in saved.items():
            m.addAction(name, lambda name=name, d=d: self.apply({**d, "name": name}))
        m.addAction("Save current look…", self.ask_save)
        self.remove_menu.clear()
        for name in saved:
            self.remove_menu.addAction(name, lambda name=name: self.ask_remove(name))
        m.addMenu(self.remove_menu).setVisible(bool(saved))
        self._timer.start()

    def _next(self):
        """One thumbnail made per turn of the event loop."""
        if not self._todo:
            return self._timer.stop()
        name, b = self._todo.pop(0)
        try:
            self._pix[name] = _pixmap(looks.thumbnail(self.view, name, (self.SIZE, self.SIZE)))
            b.setIcon(QtGui.QIcon(self._pix[name]))
        except Exception as e:  # a look that cannot be previewed is offered by name only; said once per pop-up
            if not self._failed:
                self._failed = True
                self.view.notice.emit("warning", f"A look has no preview picture ({name}: {e}).")

    def _try(self, fn):
        try:
            fn()
        except Exception as e:
            self.view.notice.emit("error", f"That look could not be put on: {e}")

    def apply(self, look):
        """A built-in look by its name, or a saved one (its dict)."""
        self._try(lambda: self.view.apply_look(look))

    def ask_save(self):
        name, ok = QtWidgets.QInputDialog.getText(self.window(), "Save current look", "Name of the look:")
        if ok and (name := name.strip()) and (not (Path(self.folder) / f"{name}.json").exists() or QtWidgets.QMessageBox.question(
                self.window(), "Save current look", f"Replace your look “{name}”?") == QtWidgets.QMessageBox.Yes):
            self.save(name)

    def ask_remove(self, name):
        if QtWidgets.QMessageBox.question(self.window(), "Delete a saved look", f"Delete your look “{name}”? This cannot be undone.") \
                == QtWidgets.QMessageBox.Yes:
            try:
                (Path(self.folder) / f"{name}.json").unlink(missing_ok=True)
            except OSError as e:
                self.view.notice.emit("error", f"The look was not deleted: {e}")

    def save(self, name):
        """The current look as <folder>/<name>.json; the path, or None with a notice when the name cannot be a file or is
        a built-in look's."""
        try:
            if name.lower() in (n.lower() for n in looks.names()):
                raise ValueError(f"“{name}” is a built-in look, choose another name")
            p = save_preset(self.folder, name, current_look(self.view))
            self.view.notice.emit("info", f"Saved the look “{name}”: the Look button and the export window offer it.")
            return p
        except (OSError, ValueError) as e:
            self.view.notice.emit("error", f"The look was not saved: {e}")
