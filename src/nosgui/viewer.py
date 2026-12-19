"""SceneView: the always-visible 3D centre. Contract in docs/design.md. Scene units are bohr."""
import re
import sys
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk
from pyvistaqt import QtInteractor
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.cube import ANGSTROM, read_cube, to_grid
from nosgui.structure import BY_Z, UNKNOWN, Structure, bonds

LO, HI, STEPS = -5, 1, 600  # iso slider spans 1e-5..1e1
BACKGROUNDS = {"light": ("#dde3ea", "white", "#202428"), "dark": ("#07080b", "#272c36", "#e8e8e8")}  # bottom, top, text
CP_COLOURS = {"nuclear": "#8a8a8a", "bond": "#2ca02c", "ring": "#d62728", "cage": "#1f77b4"}
SURF = dict(smooth_shading=True, specular=0.5, specular_power=30, ambient=0.15, diffuse=0.85)
DIVERGING = "RdBu"  # red negative, blue positive: the ESP convention


def _prop(path):
    return Path(path).stem.split("_", 1)[-1]  # epoxide_esp -> esp


def _symmetric(v):
    v = np.abs(v[np.isfinite(v)])
    lim = float(np.percentile(v, 98)) if v.size else 0.0
    return (-lim, lim) if lim > 0 else (-1.0, 1.0)


def _cell_box(cell):
    corners = np.array([i * cell[0] + j * cell[1] + k * cell[2] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    edges = [(p, p | b) for p in range(8) for b in (1, 2, 4) if not p & b]
    return pv.PolyData(corners, lines=np.array([(2, p, q) for p, q in edges]).ravel())


def _read_obj(path):
    m = pv.read(path)
    kd = {}
    mtl = Path(path).with_suffix(".mtl")
    if mtl.exists():
        name = None
        for line in mtl.read_text(errors="replace").splitlines():
            t = line.split()
            if t[:1] == ["newmtl"]:
                name = t[1]
            elif t[:1] == ["Kd"] and name:
                kd[name] = [float(x) for x in t[1:4]]
    names = m.field_data["MaterialNames"] if "MaterialNames" in m.field_data else []
    if len(names) and "MaterialIds" in m.cell_data:
        def rgb(n):  # NoSpherA2 names materials by colour, so a missing .mtl still has them
            g = re.search(r"(\d+)_(\d+)_(\d+)$", n)
            return kd.get(n) or ([int(x) / 255 for x in g.groups()] if g else [0.8, 0.8, 0.8])
        table = np.array([rgb(str(n)) for n in names])
        m.cell_data["rgb"] = (255 * table[np.clip(m.cell_data["MaterialIds"], 0, len(table) - 1)]).astype(np.uint8)
    m = m.clean()  # the writer repeats every vertex per face; merged vertices shade smoothly
    if "rgb" in m.cell_data:  # per-vertex colours blend the face colours instead of a patchwork of flat triangles
        m.point_data["rgb"] = m.cell_data_to_point_data()["rgb"].astype(np.uint8)
    return m


class SceneView(QtWidgets.QWidget):
    atomPicked = QtCore.Signal(int)
    selectionChanged = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pl = QtInteractor(self)
        QtWidgets.QVBoxLayout(self).addWidget(self.pl)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.pl.enable_depth_peeling()
        self.pl.enable_anti_aliasing("fxaa")
        vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()  # contour lines drawn on the slice stay in front
        self.structure, self.objs, self.sel, self.bars = None, {}, "", {}
        self.style, self.labels_on, self.halo, self.atom_values, self.atom_title = "ball-stick", False, [], None, ""
        self.atom_r = np.zeros(0)
        self._press = None
        if self.pl.iren is not None:  # None when pyvista renders off screen
            self.pl.iren.add_observer("LeftButtonPressEvent", self._on_press)
            self.pl.iren.add_observer("LeftButtonReleaseEvent", self._on_release)
        self._build_controls()
        self.set_background("light")

    # ---- structure -------------------------------------------------------------------------------------------
    def set_structure(self, s):
        first = self.structure is None
        self.structure, self.halo, self.atom_values = s, [], None
        self._draw_structure()
        if s is not None and (first or not self.objs):
            self.pl.reset_camera()
            self.pl.camera.zoom(1.3)  # reset_camera fits the bounding sphere, which leaves a molecule small
        self.pl.render()

    def set_style(self, style):
        self.style = style
        self._draw_structure()
        self.pl.render()

    def set_labels(self, on):
        self.labels_on = on
        self._draw_structure()
        self.pl.render()

    def highlight_atoms(self, indices):
        self.halo = list(indices)
        self._draw_structure()
        self.pl.render()

    def colour_atoms(self, values=None, title=""):
        self.atom_values, self.atom_title = (None if values is None else np.asarray(values, float)), title
        self._draw_structure()
        self.pl.render()

    def _radii(self, s):
        rc = np.array([BY_Z.get(int(z), UNKNOWN)[2] for z in s.z]) * ANGSTROM
        return {"ball-stick": 0.15 * ANGSTROM + 0.35 * rc, "sticks": np.full(len(rc), 0.2 * ANGSTROM),
                "spacefill": rc + 0.8 * ANGSTROM}[self.style]  # rcov + 0.8 A is close to the vdW radius

    def _draw_structure(self):
        for n in ("atoms", "bonds", "labels-labels", "halo", "cell"):  # add_point_labels appends "-labels"
            self.pl.remove_actor(n, reset_camera=False, render=False)
        self._bar("atoms", None)
        s = self.structure
        if s is None or not len(s.z):
            self.atom_r = np.zeros(0)
            return
        fg = BACKGROUNDS[self.bg][2]
        fine = len(s.z) < 500
        r = self.atom_r = self._radii(s)
        rgb = np.array([pv.Color(BY_Z.get(int(z), UNKNOWN)[1]).int_rgb for z in s.z], dtype=np.uint8)
        pts = pv.PolyData(np.asarray(s.xyz, float))
        pts["r"] = r
        sphere = pv.Sphere(radius=1, theta_resolution=24 if fine else 10, phi_resolution=24 if fine else 10)
        look = dict(smooth_shading=True, specular=0.4, specular_power=25, reset_camera=False, render=False)
        if self.atom_values is None:
            pts["rgb"] = rgb
            a = self.pl.add_mesh(pts.glyph(scale="r", orient=False, geom=sphere), scalars="rgb", rgb=True,
                                 name="atoms", **look)
        else:
            pts["q"] = self.atom_values
            a = self.pl.add_mesh(pts.glyph(scale="r", orient=False, geom=sphere), scalars="q", cmap=DIVERGING,
                                 clim=_symmetric(self.atom_values), show_scalar_bar=False, name="atoms", **look)
            self._bar("atoms", a, self.atom_title or "value")
        self.atoms_actor = a
        b = bonds(s) if self.style != "spacefill" else np.zeros((0, 2), int)
        if len(b):
            i, j = b.T
            m, k = len(i), np.arange(len(i))
            mid = (s.xyz[i] + s.xyz[j]) / 2
            seg = pv.PolyData(np.concatenate([s.xyz[i], mid, s.xyz[j], mid]),
                              lines=np.column_stack([np.full(2 * m, 2), np.r_[k, 2 * m + k], np.r_[m + k, 3 * m + k]]).ravel())
            seg["rgb"] = np.full((4 * m, 3), 190, np.uint8) if self.atom_values is not None else np.concatenate([rgb[i], rgb[i], rgb[j], rgb[j]])
            br = 0.2 * ANGSTROM if self.style == "sticks" else 0.12 * ANGSTROM
            self.pl.add_mesh(seg.tube(radius=br, n_sides=16 if fine else 8, capping=False), scalars="rgb", rgb=True,
                             name="bonds", pickable=False, **look)
        if self.halo:
            h = pv.PolyData(np.asarray(s.xyz, float)[self.halo])
            h["r"] = r[self.halo] * 1.5 + 0.35
            self.pl.add_mesh(h.glyph(scale="r", orient=False, geom=pv.Sphere(radius=1)), color="#ffc400", opacity=0.35,
                             name="halo", pickable=False, **look)
        if self.labels_on:
            self.pl.add_point_labels(np.asarray(s.xyz, float), s.labels, name="labels", font_size=14, bold=True, text_color=fg,
                                     shape=None, show_points=False, always_visible=True, reset_camera=False, render=False)
        if s.cell is not None:
            self.pl.add_mesh(_cell_box(np.asarray(s.cell, float)), color=fg, opacity=0.5, line_width=1.5, name="cell",
                             pickable=False, reset_camera=False, render=False)

    # ---- picking ---------------------------------------------------------------------------------------------
    def _on_press(self, *_):
        self._press = self.pl.iren.get_event_position()

    def _on_release(self, *_):
        p, self._press = self._press, None
        x, y = self.pl.iren.get_event_position()
        if p is None or abs(x - p[0]) + abs(y - p[1]) > 3 or not len(self.atom_r):  # a drag rotates, it does not pick
            return
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0005)
        picker.PickFromListOn()
        picker.AddPickList(self.atoms_actor)
        if picker.Pick(x, y, 0, self.pl.renderer):
            i = self._atom_at(picker.GetPickPosition())
            if i >= 0:
                self.atomPicked.emit(i)

    def _atom_at(self, p):
        """Index of the atom whose drawn sphere contains world point p (bohr), else -1."""
        if self.structure is None or not len(self.atom_r):
            return -1
        d = np.linalg.norm(np.asarray(self.structure.xyz, float) - np.asarray(p, float), axis=1)
        i = int(np.argmin(d))
        return i if d[i] <= 1.2 * self.atom_r[i] + 0.1 else -1

    # ---- scene objects ---------------------------------------------------------------------------------------
    def keys(self):
        return list(self.objs)

    @property
    def grid(self):  # the selected cube's grid (the old CubeViewer attribute)
        o = self.objs.get(self.sel)
        return o["grid"] if o and o["kind"] == "cube" else None

    def _new(self, key, fit=None, **o):
        fit = self.structure is None and not self.objs if fit is None else fit
        self.remove(key)
        self.objs[key] = dict(visible=True, opacity=1.0, actors=set(), widget=None) | o
        self._draw(key)
        if fit:  # first thing in the scene: frame it, later additions keep the camera
            self.pl.reset_camera()
            self.pl.camera.zoom(1.3)
        self.select(key)

    def add_cube(self, key, path, colour_by=None):
        c = read_cube(path)
        c.values = np.nan_to_num(c.values)
        g = to_grid(c)
        v = c.values
        fit = self.structure is None and not self.objs
        if self.structure is None:
            self.set_structure(Structure(c.atoms_z, c.atoms_xyz, source=Path(path)))
        a = np.abs(v)
        signed = bool(v.min() < 0 < v.max())
        if signed:
            slim, slog = _symmetric(v), False
        else:  # one-signed data (densities) spans decades: log colours
            pos = a[a > 0]
            hi = float(np.percentile(pos, 99.5)) if pos.size else 1.0
            slim, slog = (max(float(np.percentile(pos, 5)) if pos.size else 1e-6, hi * 1e-4), hi), True
        self._new(key, fit, kind="cube", path=str(path), grid=g, iso=max(min(0.05, 0.5 * float(a.max())), 10.0**LO),
                  pm=bool(v.min() < 0), opacity=0.6 if colour_by is None else 1.0, colour_by=None, cb_grid=None,
                  slice=False, axis="z", normal=(0.0, 0.0, 1.0), origin=tuple(g.center), contours=True,
                  slim=slim, slog=slog, signed=signed)
        if colour_by:
            self._edit(key, colour_by=str(colour_by))

    def add_surface(self, key, obj_path, values=None, title=""):
        m = _read_obj(obj_path)  # NoSpherA2 writes .obj vertices in bohr (marching cubes on the bohr grid): no scaling
        if values is not None:
            m.cell_data["values"] = np.asarray(values, float)[: m.n_cells]
        self._new(key, kind="surface", mesh=m, title=title or _prop(obj_path), has_values=values is not None)

    def add_points(self, key, xyz_bohr, kinds, labels=None):
        p = pv.PolyData(np.asarray(xyz_bohr, float).reshape(-1, 3))
        p["rgb"] = np.array([pv.Color(CP_COLOURS.get(k, "#ff00ff")).int_rgb for k in kinds], dtype=np.uint8).reshape(-1, 3)
        self._new(key, kind="points", mesh=p, kinds=list(kinds), labels=labels)

    def remove(self, key):
        o = self.objs.pop(key, None)
        if o is None:
            return
        self._clear(key, o)
        if self.sel == key:
            self.select(next(iter(self.objs), ""))
        self.pl.render()

    def set_visible(self, key, on):
        self.objs[key]["visible"] = bool(on)
        self._draw(key)
        self.pl.render()

    def select(self, key):
        self.sel = key if key in self.objs else ""
        self._sync()
        self.selectionChanged.emit(self.sel)

    def _clear(self, key, o, parts=None):
        for n in [n for n in o["actors"] if parts is None or n.split(":")[-1] in parts]:
            self.pl.remove_actor(n, reset_camera=False, render=False)
            o["actors"].discard(n)
        for n in [n for n in self.bars if n.startswith(key + ":") and (parts is None or n.split(":")[-1] in parts)]:
            self._bar(n, None)
        if parts is None or "widget" in parts:
            if o["widget"] is not None:
                o["widget"].Off()
                self.pl.widgets.plane_widgets.remove(o["widget"])
                o["widget"] = None
        if parts is None and o.get("kind") == "points":
            self.pl.remove_legend(render=False)

    def _mesh(self, key, part, mesh, **kw):
        name = f"{key}:{part}"
        self.objs[key]["actors"].add(name)
        return self.pl.add_mesh(mesh, name=name, reset_camera=False, render=False, **kw)

    def _draw(self, key):
        o = self.objs[key]
        self._clear(key, o)
        if not o["visible"]:
            return
        if o["kind"] == "cube":
            self._draw_cube(key, o)
        elif o["kind"] == "surface":
            m = o["mesh"]
            if o["has_values"]:
                a = self._mesh(key, "surf", m, scalars="values", cmap=DIVERGING, clim=_symmetric(m["values"]),
                               show_scalar_bar=False, opacity=o["opacity"], **SURF)
                self._bar(f"{key}:surf", a, o["title"])
            elif "rgb" in m.cell_data:
                self._mesh(key, "surf", m, scalars="rgb", rgb=True, opacity=o["opacity"], **SURF)
            else:
                self._mesh(key, "surf", m, color="#c8c8c8", opacity=o["opacity"], **SURF)
        else:
            m = o["mesh"]
            sphere = pv.Sphere(radius=0.22, theta_resolution=16, phi_resolution=16)
            self._mesh(key, "pts", m.glyph(orient=False, scale=False, geom=sphere), scalars="rgb", rgb=True,
                       opacity=o["opacity"], pickable=False, smooth_shading=True, specular=0.4)
            if o["labels"]:
                fg = BACKGROUNDS[self.bg][2]
                o["actors"].add(f"{key}:lab-labels")
                self.pl.add_point_labels(m.points, list(o["labels"]), name=f"{key}:lab", font_size=10, text_color=fg,
                                         shape=None, show_points=False, always_visible=True, reset_camera=False, render=False)
            kinds = [k for k in CP_COLOURS if k in o["kinds"]]
            if kinds:
                leg = self.pl.add_legend([[k, CP_COLOURS[k]] for k in kinds], bcolor=None, face="circle",
                                         size=(0.1, 0.03 * len(kinds)), loc="upper left")
                leg.GetEntryTextProperty().SetColor(pv.Color(BACKGROUNDS[self.bg][2]).float_rgb)

    def _draw_cube(self, key, o):
        g = o["grid"]
        clim = None  # shared by both lobes, from the first one drawn
        for sign, part, colour in ((1, "+", "#3b6fd8"), (-1, "-", "#e0483a")):
            if sign < 0 and not o["pm"]:
                continue
            m = g.contour([sign * o["iso"]], scalars="values")
            if not m.n_points:
                continue
            if o["cb_grid"] is not None:
                p = m.sample(o["cb_grid"], pass_point_data=False)
                m["mapped"] = np.where(p["vtkValidPointMask"] > 0, p["values"], np.nan)
                clim = clim or _symmetric(m["mapped"])
                a = self._mesh(key, part, m, scalars="mapped", cmap=DIVERGING, clim=clim, nan_color="#b0b0b0",
                               show_scalar_bar=False, opacity=o["opacity"], **SURF)
                self._bar(f"{key}:+", a, _prop(o["colour_by"]))
            else:
                self._mesh(key, part, m, color=colour, opacity=o["opacity"], **SURF)
        if o["slice"]:
            self._draw_slice(key)
            if o["widget"] is None and self.pl.iren is not None:
                free = o["axis"] == "free"
                o["widget"] = self.pl.add_plane_widget(
                    lambda n, p, key=key: self._drag(key, n, p), normal=o["normal"], origin=o["origin"],
                    bounds=g.bounds, factor=1.0, assign_to_axis=None if free else o["axis"], normal_rotation=free,
                    interaction_event="always", outline_opacity=0.15, color="#ffb000", test_callback=False)

    def _drag(self, key, normal, origin):
        o = self.objs[key]
        o["normal"], o["origin"] = tuple(normal), tuple(origin)
        self._draw_slice(key)

    def _draw_slice(self, key):
        o = self.objs[key]
        self._clear(key, o, ("slice", "lines"))
        s = o["grid"].slice(normal=o["normal"], origin=o["origin"])
        if not s.n_points:
            return
        lo, hi = o["slim"]
        if o["slog"]:
            s["values"] = np.clip(s["values"], lo, None)
        a = self._mesh(key, "slice", s, scalars="values", cmap=DIVERGING if o["signed"] else "magma",
                       clim=o["slim"], log_scale=o["slog"], show_scalar_bar=False, pickable=False, ambient=0.4, opacity=0.85)
        self._bar(f"{key}:slice", a, _prop(o["path"]))
        if o["contours"]:
            levels = np.geomspace(lo, hi, 9) if o["slog"] else np.linspace(lo, hi, 12)
            c = s.contour(list(levels), scalars="values")
            if c.n_points:
                self._mesh(key, "lines", c, color="#303030", line_width=1.6, pickable=False, lighting=False)

    # ---- scalar bars -----------------------------------------------------------------------------------------
    def _bar(self, name, actor, title=""):
        """Scalar bar `name` for `actor`'s lookup table; actor None removes it. Bars stack from the right edge."""
        if name in self.bars:
            self.pl.remove_actor(self.bars.pop(name), reset_camera=False, render=False)
        if actor is not None:
            b = vtk.vtkScalarBarActor()
            b.SetLookupTable(actor.mapper.lookup_table)
            b.SetTitle(title)
            b.SetNumberOfLabels(5)
            b.SetLabelFormat("%-#6.2g")
            b.SetBarRatio(0.3)
            b.UnconstrainedFontSizeOn()
            self.bars[name] = b
            self.pl.add_actor(b, reset_camera=False, render=False, pickable=False)
        self._style_bars()

    def _style_bars(self):
        fg = pv.Color(BACKGROUNDS[self.bg][2]).float_rgb
        for i, b in enumerate(reversed(list(self.bars.values()))):
            b.SetPosition(0.89 - 0.095 * i, 0.08)
            b.SetPosition2(0.08, 0.42)
            for t, size in ((b.GetTitleTextProperty(), 15), (b.GetLabelTextProperty(), 13)):
                t.SetColor(fg)
                t.SetFontSize(size)
                t.ShadowOff()
                t.ItalicOff()
                t.SetBold(t is b.GetTitleTextProperty())

    # ---- look ------------------------------------------------------------------------------------------------
    def set_background(self, mode):
        self.bg = mode
        bottom, top, _ = BACKGROUNDS[mode]
        self.pl.set_background(bottom, top=top)
        self._draw_structure()
        for k, o in self.objs.items():
            if o["kind"] == "points":
                self._draw(k)
        self._style_bars()
        self.pl.render()

    def save_image(self, path):
        try:
            self.pl.screenshot(str(path), scale=2)
        except pv.plotting.errors.RenderWindowUnavailable:  # never painted (off screen): render the same props elsewhere
            p = pv.Plotter(off_screen=True, window_size=(self.width(), self.height()))
            p.set_background(*BACKGROUNDS[self.bg][:1], top=BACKGROUNDS[self.bg][1])
            p.enable_depth_peeling()
            p.enable_anti_aliasing("fxaa")
            props = self.pl.renderer.GetViewProps()
            for i in range(props.GetNumberOfItems()):
                p.renderer.AddViewProp(props.GetItemAsObject(i))
            p.camera = self.pl.camera.copy()
            p.screenshot(str(path), scale=2)
            p.close()

    def load(self, path):
        """Kept from CubeViewer: clear the scene and show one cube with its own atoms."""
        for k in list(self.objs):
            self.remove(k)
        self.structure = None
        self.add_cube(Path(path).name, path)

    # ---- property panel --------------------------------------------------------------------------------------
    def _build_controls(self):
        c = self.controls = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(c)
        self.c_title = QtWidgets.QLabel()
        self.c_title.setStyleSheet("font-weight: bold")
        self.c_iso = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=0, maximum=STEPS)
        self.c_iso_box = QtWidgets.QLineEdit(maximumWidth=80)
        v = QtGui.QDoubleValidator(10.0**LO, 10.0**HI, 8)
        v.setLocale(QtCore.QLocale.c())  # float() parses it; a German locale would accept "0,05"
        self.c_iso_box.setValidator(v)
        iso = QtWidgets.QHBoxLayout()
        iso.addWidget(self.c_iso, 1)
        iso.addWidget(self.c_iso_box)
        self.c_pm = QtWidgets.QCheckBox("show the negative lobe too")
        self.c_opacity = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=5, maximum=100)
        self.c_cb = QtWidgets.QComboBox()
        self.c_slice = QtWidgets.QCheckBox("show")
        self.c_axis = QtWidgets.QComboBox()
        self.c_axis.addItems(["x", "y", "z", "free"])
        self.c_contours = QtWidgets.QCheckBox("contour lines")
        sl = QtWidgets.QHBoxLayout()
        for w in (self.c_slice, self.c_axis, self.c_contours):
            sl.addWidget(w)
        f.addRow(self.c_title)
        for label, w in (("Isovalue", iso), ("±", self.c_pm), ("Opacity", self.c_opacity), ("Colour by", self.c_cb),
                         ("Slice plane", sl)):
            f.addRow(label, w)
        self.c_iso.valueChanged.connect(lambda v: self._edit(self.sel, iso=10 ** (LO + (HI - LO) * v / STEPS)))
        self.c_iso_box.editingFinished.connect(lambda: self._edit(self.sel, iso=float(self.c_iso_box.text())))
        self.c_pm.toggled.connect(lambda on: self._edit(self.sel, pm=on))
        self.c_opacity.valueChanged.connect(lambda v: self._edit(self.sel, opacity=v / 100))
        self.c_cb.currentIndexChanged.connect(lambda i: self._edit(self.sel, colour_by=self.c_cb.itemData(i)))
        self.c_slice.toggled.connect(lambda on: self._edit(self.sel, slice=on))
        self.c_axis.currentTextChanged.connect(lambda a: self._edit(self.sel, axis=a))
        self.c_contours.toggled.connect(lambda on: self._edit(self.sel, contours=on))
        self._sync()

    def _edit(self, key, **kw):
        o = self.objs.get(key)
        if o is None:
            return
        if "colour_by" in kw and kw["colour_by"] != o.get("colour_by"):
            p = kw["colour_by"]
            same = [x["grid"] for x in self.objs.values() if x.get("path") == p]
            o["cb_grid"] = (same[0] if same else to_grid(read_cube(p))) if p else None
        if "axis" in kw and kw["axis"] != "free":
            o["normal"] = tuple(float(kw["axis"] == a) for a in "xyz")
        o.update(kw)
        if kw.keys() == {"contours"}:
            if o["slice"]:
                self._draw_slice(key)
        else:
            self._draw(key)
        self._sync()
        self.pl.render()

    def _sync(self):
        o = self.objs.get(self.sel)
        self.controls.setEnabled(o is not None)
        cube = o is not None and o["kind"] == "cube"
        for w in (self.c_iso, self.c_iso_box, self.c_pm, self.c_cb, self.c_slice, self.c_axis, self.c_contours):
            w.setEnabled(cube)
        ws =(self.c_iso, self.c_iso_box, self.c_pm, self.c_opacity, self.c_cb, self.c_slice, self.c_axis, self.c_contours)
        for w in ws:
            w.blockSignals(True)
        self.c_title.setText(self.sel or "Nothing selected")
        self.c_cb.clear()
        self.c_cb.addItem("none", None)
        if o is not None:
            self.c_opacity.setValue(round(o["opacity"] * 100))
        if cube:
            self.c_iso.setValue(round((np.log10(o["iso"]) - LO) / (HI - LO) * STEPS))
            self.c_iso_box.setText(f"{o['iso']:.4g}")
            self.c_pm.setChecked(o["pm"])
            for k, x in self.objs.items():
                if x["kind"] == "cube" and k != self.sel:
                    self.c_cb.addItem(k, x["path"])
            if o["colour_by"] and self.c_cb.findData(o["colour_by"]) < 0:
                self.c_cb.addItem(Path(o["colour_by"]).name, o["colour_by"])
            self.c_cb.setCurrentIndex(max(self.c_cb.findData(o["colour_by"]), 0))
            self.c_slice.setChecked(o["slice"])
            self.c_axis.setCurrentText(o["axis"])
            self.c_contours.setChecked(o["contours"])
        for w in ws:
            w.blockSignals(False)


CubeViewer = SceneView


if __name__ == "__main__":
    # python -m nosgui.viewer [structure] cube [rho.cube@esp.cube] [surface.obj] [--png out.png]
    app = QtWidgets.QApplication(sys.argv)
    args = sys.argv[1:]
    png = args.pop(args.index("--png") + 1) if "--png" in args else None
    args = [a for a in args if a != "--png"]
    pv.OFF_SCREEN = bool(png)
    w = SceneView()
    for a in args:
        path, _, cb = a.partition("@")
        ext = Path(path).suffix.lower()
        if ext in (".cube", ".cubeb"):
            w.add_cube(Path(path).name, path, colour_by=cb or None)
        elif ext == ".obj":
            w.add_surface(Path(path).name, path)
        else:
            from nosgui.structure import load_structure
            w.set_structure(load_structure(path))
    w.resize(1000, 750)
    if png:
        w.save_image(png)
    else:
        win = QtWidgets.QSplitter()
        win.addWidget(w)
        win.addWidget(w.controls)
        win.resize(1300, 750)
        win.show()
        sys.exit(app.exec())
