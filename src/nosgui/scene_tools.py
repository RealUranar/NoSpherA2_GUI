"""SceneView tools: atom selection, measurements, camera, display options, clipping, field probe, actions.

A mixin of viewer.SceneView: every tool is a plain method (tests call those); mouse and keys only route to them.
"""
import re
from copy import deepcopy

import numpy as np
import pyvista as pv
import vtk
from vtkmodules.util.numpy_support import vtk_to_numpy
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import looks, scene_many, theme
from nosgui.cube import ANGSTROM
from nosgui.scene_many import MANY
from nosgui.scene_style import ATOM, THEME
from nosgui.scene_undo import step, tag, undoable
from nosgui.structure import by_element

ANNOT, SELECT = THEME["annotation"], THEME["select"]  # the defaults; a view draws from its own theme
HEAVY_PICK = 100_000  # triangles: a mesh of more is not left to VTK's picker (_mesh_at)
SURFACES = ("+", "-", "surf")  # the actors the clip plane cuts and the camera frames


def part_of(name):
    """("+", 2) for the actor "key:+#2": what it shows, and of which layer (0 when no number follows)."""
    p, _, i = name.rsplit(":", 1)[-1].partition("#")
    return p, int(i or 0)


COLOURINGS = ("element", "fragment", "part", "chain")
PALETTE = ["#4e79a7", "#f28e2b", "#59a14f", "#e15759", "#76b7b2", "#edc948", "#b07aa1", "#ff9da7", "#9c755f", "#bab0ac"]
MODES = {"select": 0, "distance": 2, "angle": 3, "dihedral": 4, "probe": 0, "build": 0, "move": 0}  # atoms one measurement consumes
STYLES = ("ball-stick", "sticks", "spacefill", "wireframe", "ellipsoids")
LABEL_MODES = ("all", "heavy", "selected")
AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}


def segments(p, dash=None):
    """(k,2,3) segments along polyline p; with `dash`, only every other piece of that arc length (VTK has no stipple)."""
    p = np.asarray(p, float)
    if len(p) < 2:
        return np.zeros((0, 2, 3))
    keep = slice(None)
    if dash:
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        t = np.union1d(s, np.arange(0, s[-1], dash))
        p = np.column_stack([np.interp(t, s, p[:, k]) for k in range(3)])
        keep = ((t[:-1] + t[1:]) / 2 // dash) % 2 == 0
    return np.stack([p[:-1], p[1:]], 1)[keep]


def level_lines(m, levels, dash):
    """(k,2,3) segments where the triangles m reach the ascending `levels` of their "values"; a negative level is dotted,
    every other `dash` of its arc length."""
    t, p, val, levels = m.regular_faces, np.asarray(m.points, float), np.asarray(m["values"], float), np.asarray(levels, float)
    v = val[t]
    x, y, z = v.T  # quicker than min(1) and max(1) of half a million short rows
    first = np.searchsorted(levels, np.minimum(np.minimum(x, y), z), "right")
    n = np.searchsorted(levels, np.maximum(np.maximum(x, y), z), "right") - first
    k = np.repeat(np.arange(len(t)), n)  # a triangle once for every level that crosses it
    lev = np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n) + first[k]
    up = v[k] >= levels[lev, None]
    one = np.where(up.sum(1) == 1, up.argmax(1), (~up).argmax(1))  # the corner on its own side: the line crosses its two edges
    a, b = t[k, one], np.stack([t[k, (one + 1) % 3], t[k, (one + 2) % 3]], 1)
    f = (levels[lev] - val[a])[:, None] / (val[b] - val[a, None])
    seg = p[a, None] + f[..., None] * (p[b] - p[a, None])
    neg = levels[lev] < 0
    if not neg.any():
        return seg
    a, b, lev = np.broadcast_to(a[neg, None], b[neg].shape), b[neg], lev[neg, None]
    key = (lev * len(p) + np.minimum(a, b)) * len(p) + np.maximum(a, b)  # the same point in the next triangle
    _, at, ids = np.unique(key, return_index=True, return_inverse=True)
    ids = ids.reshape(-1, 2)
    c = pv.PolyData(seg[neg].reshape(-1, 3)[at], lines=np.column_stack([np.full(len(ids), 2), ids]).ravel()).strip(join=True)
    ids, start = vtk_to_numpy(c.GetLines().GetConnectivityArray()), vtk_to_numpy(c.GetLines().GetOffsetsArray())
    x = np.asarray(c.points, float)[ids]
    d = np.linalg.norm(np.diff(x, axis=0), axis=1)
    d[start[1:-1] - 1] = 0  # from one line to the next
    s = np.r_[0, np.cumsum(d)]
    s0 = s[:-1] - np.repeat(s[start[:-1]], np.diff(start))[:-1]
    i = np.flatnonzero(d > 0)
    q = (s0[i] // dash).astype(int)
    n = ((s0[i] + d[i]) // dash).astype(int) - q + 1
    j = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + np.repeat(q, n)
    i = np.repeat(i, n)[j % 2 == 0]
    j = j[j % 2 == 0]
    ends = np.clip((np.stack([j, j + 1], 1) * dash - s0[i, None]) / d[i, None], 0, 1)
    return np.concatenate([seg[~neg], x[i, None] + ends[..., None] * (x[i + 1] - x[i])[:, None]])


def lines_mesh(seg):
    k = np.arange(len(seg))
    return pv.PolyData(seg.reshape(-1, 3), lines=np.column_stack([np.full(len(seg), 2), 2 * k, 2 * k + 1]).ravel())


def geometry(x):
    """Distance (Å), angle or dihedral (degrees) of 2, 3 or 4 points given in bohr."""
    x = np.asarray(x, float) / ANGSTROM
    if len(x) == 2:
        return float(np.linalg.norm(x[1] - x[0]))
    if len(x) == 3:
        u, v = x[0] - x[1], x[2] - x[1]
        return float(np.degrees(np.arccos(np.clip(u @ v / np.linalg.norm(u) / np.linalg.norm(v), -1, 1))))
    if len(x) == 4:
        b0, b1, b2 = x[0] - x[1], x[2] - x[1], x[3] - x[2]
        b1 = b1 / np.linalg.norm(b1)
        v, w = b0 - (b0 @ b1) * b1, b2 - (b2 @ b1) * b1
        return float(np.degrees(np.arctan2(np.cross(b1, v) @ w, v @ w)))
    raise ValueError("a measurement takes 2, 3 or 4 atoms")


class Tools:
    cell_on = True  # the unit cell's box and axes are drawn (set_cell)

    def _init_tools(self):
        self.mode, self.pending, self.selected, self.hidden, self.hydrogens = "select", [], [], set(), True
        self.meas, self.label_mode, self.colouring, self.elem_colours = [], "all", "element", {}
        self.atom_over = {}  # shown atom -> what it alone is drawn with (ATOM; set_atoms)
        self.atom_scale, self.bond_scale, self.clip, self.views, self.parallel = 1.0, 1.0, None, {}, False
        self.spin, self.axes_on, self.scale_bar_on = None, False, False
        self._frag, self._fly, self._press, self._actions, self._clip_widget, self._phase = None, None, None, {}, None, 0.0
        self._timer = QtCore.QTimer(self, interval=30, timeout=self._tick)
        if self.pl.iren is not None:  # None when pyvista renders off screen
            self.pl.iren.add_observer("LeftButtonPressEvent", self._on_press)
            self.pl.iren.add_observer("LeftButtonReleaseEvent", self._on_release)
            self.pl.iren.add_observer("MouseMoveEvent", self._on_move)
        self.pl.renderer.AddObserver("StartEvent", lambda *_: (self._update_scale_bar(), self._place_labels()))
        self._labels = None  # (points the label actor reads, atom indices) while labels are shown
        self._build_mol_controls()

    def _reset_atoms_state(self):
        self.selected, self.hidden, self.pending, self.meas, self._frag = [], set(), [], [], None
        self.atom_over = {}

    # ---- mouse -----------------------------------------------------------------------------------------------
    def _on_press(self, *_):
        self._press = self.pl.iren.get_event_position()

    def _on_release(self, *_):
        p, self._press = self._press, None
        x, y = self.pl.iren.get_event_position()
        if p is None or abs(x - p[0]) + abs(y - p[1]) > 3:  # a drag rotates, it does not pick
            return
        mods = QtWidgets.QApplication.keyboardModifiers()
        if self.mode == "probe":
            hit = self._pick(x, y, atoms=False)
            if hit is not None:
                self.probe(hit)
            return
        if self.mode == "select" and (p := self._pick_cp(x, y)) is not None and self.click_point(p):
            return
        hit = self._pick(x, y, atoms=True)
        i = self._atom_at(hit) if hit is not None else -1
        if i >= 0:
            self.click_atom(i, ctrl=bool(mods & QtCore.Qt.ControlModifier), shift=bool(mods & QtCore.Qt.ShiftModifier))
        elif self.mode == "build" and not mods:
            self.buildClicked.emit(-1, self.at_depth(x, y))
        elif hit is not None and self.bond_wanted() and (b := self._bond_at(hit)):
            self.bondPicked.emit(*b)
        elif self.mode == "select" and (k := self._pick_contact(x, y)) >= 0:
            self.pick_contact(k)
        elif self.mode in ("select", "move") and not mods:
            self.select_atoms([])
            self.pick_point()  # the critical-point card goes too

    def _on_move(self, *_):
        if self._press is not None:
            return
        if self.mode == "probe":
            hit = self._pick(*self.pl.iren.get_event_position(), atoms=False)
            if hit is not None:
                self.probe(hit)
        elif self.contacts:
            self.hover_contact(self._pick_contact(*self.pl.iren.get_event_position()))

    def _pick(self, x, y, atoms):
        if atoms and (many := self._many_at(x, y)) is not None:
            return many[1]
        a = getattr(self, "atoms_actor", None)
        found = self._mesh_at(x, y, only=a) if atoms and a is not None else None if atoms else self._mesh_at(x, y, skip=a)
        return found and found[1]

    def _mesh_at(self, x, y, only=None, skip=None):
        """(actor, world point, point id, cell id) of the first mesh under display point (x, y), else None. VTK's picker
        tries every triangle, 0.3 s for each million of them: heavy ones are asked with _meet instead."""
        r, heavy, off = self.pl.renderer, [], []
        for n, a in self.pl.actors.items():
            if not isinstance(a, vtk.vtkActor) or not (a.GetPickable() and a.GetVisibility()):
                continue
            if scene_many.drawn(a):
                off.append(a)
                continue
            big = isinstance(d := a.GetMapper() and a.GetMapper().GetInput(), vtk.vtkPolyData) and d.GetNumberOfCells() > HEAVY_PICK
            if a is skip or only not in (None, a) or big:
                off.append(a)
                if big and a is not skip and only in (None, a):
                    heavy.append((n, a, d))
        picker, best, at = vtk.vtkCellPicker(), None, np.inf
        picker.SetTolerance(0.0005)
        for a in off:
            a.SetPickable(False)
        try:
            if picker.Pick(x, y, 0, r):
                best = picker.GetActor(), picker.GetPickPosition(), picker.GetPointId(), picker.GetCellId()
                at = scene_many.depth(r, x, y, best[1])
        finally:
            for a in off:
                a.SetPickable(True)
        if heavy:
            start, along = scene_many.ray(r, x, y)
            near, far = r.GetActiveCamera().GetClippingRange()
        for n, a, d in heavy:
            t0, t1 = 0.0, min(at, 2 * (far - near))
            for p in a.GetMapper().GetClippingPlanes() or ():
                s, v = np.dot(p.GetNormal(), along), np.dot(p.GetNormal(), start - p.GetOrigin())
                if abs(s) > 1e-12:
                    t0, t1 = (max(t0, -v / s), t1) if s > 0 else (t0, min(t1, -v / s))
                elif v < 0:
                    t1 = t0
            if t0 < t1 and (m := self._meet(n, d, start + t0 * along, start + t1 * along)):
                at = t0 + m[0] * (t1 - t0)
                best = a, tuple(start + at * along), m[1], m[2]
        return best

    def _many_at(self, x, y):
        """(atom, world point, distance from the camera's near plane) under display point (x, y) when the atoms are drawn by
        scene_many, which have no faces for a picker; None when they are not, or none is there."""
        if getattr(self, "atoms_actor", None) is None or not scene_many.drawn(self.atoms_actor):
            return None
        start, d = scene_many.ray(self.pl.renderer, x, y)
        k, t = scene_many.hit(self._many[1], self._many[2], start, d)
        return None if k < 0 else (int(self._many[0][k]), start + t * d, t)

    def at_depth(self, x, y):
        """The point (bohr) under display point (x, y) at the depth of the view's centre."""
        ren = self.pl.renderer
        ren.SetWorldPoint(*self.pl.camera.GetFocalPoint(), 1.0)
        ren.WorldToDisplay()
        ren.SetDisplayPoint(x, y, ren.GetDisplayPoint()[2])
        ren.DisplayToWorld()
        p = np.array(ren.GetWorldPoint())
        return p[:3] / p[3]

    def _atom_at(self, p):
        """Index of the visible atom whose drawn sphere contains world point p (bohr), else -1."""
        if self.structure is None or not len(self.atom_r):
            return -1
        d = np.linalg.norm(np.asarray(self.structure.xyz, float) - np.asarray(p, float), axis=1)
        d[~self.visible_mask()] = np.inf
        i = int(np.argmin(d))
        return i if d[i] <= 1.2 * self.atom_r[i] + 0.1 else -1

    right_click = staticmethod(lambda q: False)  # takes a right-click at q of the widget, or leaves it to the menu (builder_hand)
    bond_wanted = staticmethod(lambda: False)  # whether a click on a bond is asked for now (SceneGlue)

    def _bond_at(self, p):
        """The two displayed atoms of the bond at world point p, None when there is none."""
        ab = self._bonds
        if not len(ab):
            return None
        a, b = (np.asarray(self.structure.xyz, float)[ab[:, k]] for k in (0, 1))
        d, w = b - a, np.asarray(p, float) - a
        t = np.clip((w * d).sum(1) / (d * d).sum(1), 0, 1)[:, None]
        far = np.linalg.norm(w - t * d, axis=1)
        k = int(far.argmin())
        return tuple(int(i) for i in ab[k]) if far[k] < 1.0 else None

    def click_atom(self, i, ctrl=False, shift=False):
        """What a click on atom i does in the current mode (Ctrl adds/removes, Shift takes its whole molecule)."""
        self.atomPicked.emit(i)
        self.atomClicked.emit(self.atom_info(i))
        n = MODES[self.mode]
        if n:
            self.pending.append(i)
            if len(self.pending) == n:
                self.add_measurement(self.pending)
                self.pending = []
            self._draw_selection()
            self.pl.render()
        elif self.mode == "build" and not ctrl and not shift:
            self.buildClicked.emit(i, None)
        else:
            new = self.fragment_of(i) if shift else [i]
            if ctrl:
                cur = list(self.selected)
                new = [j for j in cur if j not in new] + [j for j in new if j not in cur] if not shift else cur + [j for j in new if j not in cur]
            self.select_atoms(new)

    def set_mode(self, mode):
        """'select', 'distance', 'angle', 'dihedral' (clicks build measurements until Esc), 'probe', 'build' or 'move'
        (the molecule builder's: builder_hand.py; Ctrl and Shift select as ever)."""
        self.mode, self.pending = mode if mode in MODES else "select", []
        if self.mode != "probe":
            self.pl.remove_actor("probe", reset_camera=False, render=False)  # the text goes with its tool
        self._draw_selection()
        self._check_actions()
        self.modeChanged.emit(self.mode)
        self.pl.render()

    # ---- selection -------------------------------------------------------------------------------------------
    def selected_atoms(self):
        return list(self.selected)

    def select_atoms(self, indices, add=False):
        n = len(self.structure.z) if self.structure is not None else 0
        new = np.array(indices if isinstance(indices, np.ndarray) else list(indices), int)
        new = new[(new >= 0) & (new < n)].tolist()
        self.selected = list(dict.fromkeys((self.selected if add else []) + new))
        self._draw_selection()
        if self.label_mode == "selected":
            self._draw_labels()
        self.atomSelectionChanged.emit(list(self.selected))
        self.pl.render()

    def select_element(self, symbol, add=False):
        vis = self.visible_mask()
        self.select_atoms(np.flatnonzero(vis & by_element(self.structure.z, lambda e: e[0] == symbol)) if len(vis) else [], add)

    def select_all(self):
        self.select_atoms(np.flatnonzero(self.visible_mask()))

    def select_none(self):
        self.select_atoms([])

    def invert_selection(self):
        vis = self.visible_mask()
        vis[self.selected] = False
        self.select_atoms(np.flatnonzero(vis))

    def _n(self):
        return len(self.structure.z) if self.structure is not None else 0

    def fragments(self):
        """Molecule (bonded fragment) index of every atom."""
        if self._frag is None:
            lab, (a, b) = np.arange(self._n()), self._bonds.T
            while len(a):  # every atom points at a smaller one of its molecule: whole molecules join, not atom by atom
                np.minimum.at(lab, np.maximum(a, b), np.minimum(a, b))
                while ((up := lab[lab]) != lab).any():
                    lab = up
                a, b = lab[a], lab[b]
                a, b = a[a != b], b[a != b]
            self._frag = (np.cumsum(lab == np.arange(len(lab))) - 1)[lab]
        return self._frag

    def fragment_of(self, i):
        return [int(j) for j in np.flatnonzero(self.fragments() == self.fragments()[i])]

    # ---- hide / show -----------------------------------------------------------------------------------------
    def visible_mask(self):
        n = len(self.structure.z) if self.structure is not None else 0
        m = np.ones(n, bool)
        m[list(self.hidden)] = False
        m[[i for i, v in self._over("hidden").items() if v]] = False
        if not self.hydrogens and n:
            m &= np.asarray(self.structure.z) != 1
        if n and (chosen := self._chosen_atoms()) is not None:
            m &= chosen
        return m

    def hide_atoms(self, indices=None):
        with step(self, "hiding atoms", self._atom_look, self._put_atom_look):
            self.hidden |= set(self.selected if indices is None else map(int, indices))
            self._redraw_atoms()
        self._unselect_hidden()

    def show_atoms(self, indices=None):
        with step(self, "showing atoms", self._atom_look, self._put_atom_look):
            self.hidden = set() if indices is None else self.hidden - set(map(int, indices))
            for i in list(self.atom_over) if indices is None else map(int, indices):  # "show" means every way of hiding
                if i in self.atom_over and not (self.atom_over[i].pop("hidden", None), self.atom_over[i])[1]:
                    del self.atom_over[i]
            self._redraw_atoms()

    def show_only(self, indices=None):
        keep = set(self.selected if indices is None else map(int, indices))
        if not keep:
            return self.notice.emit("info", "Select the atoms to keep first, then choose Show only selected atoms (Shift+H) again.")
        with step(self, "showing only some atoms", self._atom_look, self._put_atom_look):
            self.hidden = set(range(self._n())) - keep
            self._redraw_atoms()
        self._unselect_hidden()

    def _unselect_hidden(self):
        """Nothing unseen stays selected."""
        vis = self.visible_mask()
        if not vis[self.selected].all():
            sel = np.array(self.selected)
            self.select_atoms(sel[vis[sel]])

    @undoable("hydrogens", "hydrogens")
    def set_hydrogens(self, on):
        self.hydrogens = bool(on)
        self._redraw_atoms()

    @undoable("unit cell", "cell_on")
    def set_cell(self, on):
        """The unit cell's box and axes, for a structure that has a cell."""
        self.cell_on = bool(on)
        self._redraw_atoms()

    def _redraw_atoms(self):
        self._draw_structure()
        self._check_actions()
        self.objectsChanged.emit()
        self.pl.render()

    # ---- display ---------------------------------------------------------------------------------------------
    def atom_rgb(self):
        s, table = self.structure, lambda cols: np.array([pv.Color(c).int_rgb for c in cols], np.uint8).reshape(-1, 3)
        if self.colouring == "fragment":
            rgb = table(PALETTE)[self.fragments() % len(PALETTE)]
        elif self.colouring == "part" and self.origin is not None and len(self.origin.atom) == len(s.z):
            col = self.part_colours()  # the ordered atoms in one quiet grey, so the parts stand out
            parts, at = np.unique(self.crystal.part[self.origin.atom], return_inverse=True)
            rgb = table([col.get(int(p), "#b8bcc2") for p in parts])[at]
        elif self.colouring == "chain" and s.bio is not None:
            from nosgui.biomol import residue_rgb
            rgb = residue_rgb(s.bio, "chain")[s.bio.res]
        else:
            rgb = by_element(s.z, lambda e: pv.Color(self.elem_colours.get(e[0], e[1])).int_rgb).astype(np.uint8)
        for i, c in self._over("colour").items():
            rgb[i] = pv.Color(c).int_rgb
        return rgb

    # ---- single atoms ----------------------------------------------------------------------------------------
    def _over(self, field):
        """{atom: value} of one thing set for single atoms, for the atoms there are."""
        n = self._n()
        return {i: d[field] for i, d in self.atom_over.items() if i < n and field in d}

    def set_atoms(self, indices, **kw):
        """Draw the shown atoms `indices` their own way: style (ball-stick, sticks, spacefill, wireframe), colour,
        scale (times the radius), hidden, label (True: always, False: never, a text: that text). None takes one of
        these back. Among ellipsoids only colour, hidden and label count. One undo step."""
        if bad := sorted(set(kw) - set(ATOM)):
            raise ValueError(f"an atom has no {', '.join(bad)} (it has {', '.join(ATOM)})")
        if kw.get("style") not in (None, *STYLES[:4]):
            raise ValueError(f"a single atom's style is one of {', '.join(STYLES[:4])}")
        if kw.get("colour"):
            kw["colour"] = pv.Color(kw["colour"]).hex_rgb
        f = kw.get("scale")
        if f is not None and (isinstance(f, bool) or not isinstance(f, (int, float)) or not f > 0):
            raise ValueError(f"a single atom's scale is a number above 0, not {f!r}")
        idx = [int(i) for i in indices]
        if min(idx, default=0) < 0:  # -1 would be the last atom
            raise ValueError(f"atoms are counted from 0: there is no atom {min(idx)}")
        with step(self, "atom look", self._atom_look, self._put_atom_look, tag("atoms", *idx, **kw)):
            for i in idx:
                self.atom_over[i] = {k: v for k, v in {**self.atom_over.get(i, {}), **kw}.items() if v is not None}
                if not self.atom_over[i]:
                    del self.atom_over[i]
            self._redraw_atoms()

    def clear_atoms(self, indices=None):
        """The atoms `indices` (None: all) drawn like the others again."""
        with step(self, "atom look", self._atom_look, self._put_atom_look):
            for i in list(self.atom_over) if indices is None else map(int, indices):
                self.atom_over.pop(i, None)
            self._redraw_atoms()

    def _sites(self):
        """What each shown atom goes by when another part of a crystal is shown, where its number is another one: the
        atom of the file and the place; its number in a structure that is no crystal."""
        n = self._n()
        if self.origin is None or len(self.origin.atom) != n:
            return range(n)
        return [(int(a), *p) for a, p in zip(self.origin.atom, np.round(np.asarray(self.structure.xyz, float), 3).tolist())]

    def _at_site(self):
        """{site: atom shown there}."""
        s = self._sites()
        return s if isinstance(s, range) else {k: i for i, k in enumerate(s)}  # a range is its own: s[k] == k

    def _atom_look(self):
        """The single atoms' own look and the hidden ones, by site: an undo step never means another atom."""
        at = self._sites()
        return dict(over={at[i]: d for i, d in self.atom_over.items() if i < len(at)}, hidden={at[i] for i in self.hidden if i < len(at)})

    def _put_atom_look(self, s, draw=True):
        at = self._at_site()
        self.atom_over = {at[k]: d for k, d in s["over"].items() if k in at}
        self.hidden = {at[k] for k in s["hidden"] if k in at}
        if draw:
            self._redraw_atoms()
            self._unselect_hidden()

    def _atoms_kept(self):
        """What _keep_atoms puts back when another part of the crystal is shown."""
        look = deepcopy(self._atom_look())
        if not self.visible_mask().any():  # a molecule hidden as a whole comes back, not the new atoms alone
            own = {k: {f: v for f, v in d.items() if f != "hidden"} for k, d in look["over"].items()}
            look = dict(over={k: d for k, d in own.items() if d}, hidden=set())
        return dict(sites=self._sites(), look=look, meas=self.meas, selected=self.selected)

    def _keep_atoms(self, was):
        """Selection, measurements, hidden atoms and own looks on the atoms that are still shown; says what went with
        the others."""
        self._put_atom_look(was["look"], draw=False)
        now = self._at_site()
        to = {i: now[k] for i, k in enumerate(was["sites"]) if k in now}
        self.selected = [to[i] for i in was["selected"] if i in to]
        self.meas = [{**m, "atoms": [to[i] for i in m["atoms"]]} for m in was["meas"] if all(i in to for i in m["atoms"])]
        gone = len(was["meas"]) - len(self.meas), sum(k not in now and set(d) != {"hidden"} for k, d in was["look"]["over"].items())
        what = [t + "s" * (n > 1) for n, t in zip(gone, (f"{gone[0]} measurement", f"the look of {gone[1]} atom")) if n]
        if what:
            self.notice.emit("info", f"Dropped with atoms that are not shown any more: {' and '.join(what)}.")

    @undoable("atom colouring", "colouring")
    def set_colouring(self, mode):
        """'element', 'fragment' (one colour per molecule), 'part' (one per disorder part) or 'chain' (as the cartoon); per-atom values go through colour_atoms."""
        self.colouring = mode
        self._redraw_atoms()

    def _pick_colouring(self, i):
        """A colouring chosen in the panel takes the place of the values (charges, ...) the atoms are coloured by."""
        if self.atom_values is not None:
            self.colour_atoms()
            self.valuesDropped.emit()
        self.set_colouring(COLOURINGS[i])

    def set_element_colour(self, symbol, colour=None):
        """Override (or with None restore) one element's colour."""
        with step(self, "element colour", lambda: self.elem_colours, lambda d: (setattr(self, "elem_colours", d), self._redraw_atoms())):
            if colour is None:
                self.elem_colours.pop(symbol, None)
            else:
                self.elem_colours[symbol] = pv.Color(colour).hex_rgb
            self._redraw_atoms()

    @undoable("atom size", "atom_scale", merge=True)
    def set_atom_scale(self, f):
        self.atom_scale = float(f)
        self._redraw_atoms()

    @undoable("bond width", "bond_scale", merge=True)
    def set_bond_scale(self, f):
        self.bond_scale = float(f)
        self._redraw_atoms()

    @undoable("label choice", "label_mode")
    def set_label_mode(self, mode):
        """Which atoms get labels when labels are on: 'all', 'heavy' (no H) or 'selected'."""
        self.label_mode = mode
        self._draw_labels()
        self._check_actions()
        self.pl.render()

    def _draw_labels(self):
        self.pl.remove_actor("labels-labels", reset_camera=False, render=False)
        self._labels = None
        s = self.structure
        if s is None or not len(s.z):
            return
        vis = self.visible_mask()
        m = vis.copy() if self.labels_on else np.zeros(len(vis), bool)
        if self.label_mode == "heavy":
            m &= np.asarray(s.z) != 1
        elif self.label_mode == "selected":
            m &= np.isin(np.arange(len(m)), self.selected)
        own = self._over("label")
        for i, v in own.items():  # an atom's own: shown or not whatever the choice above, or its text
            m[i] = vis[i] and bool(v)
        idx = np.flatnonzero(m)
        if not len(idx):
            return
        if len(idx) > 10 * MANY:
            return self.notice.emit("info", f"{len(idx):,} labels are too many to draw. Label the selected atoms only "
                                            "(Display › Molecule › Labels).")
        text = [own[i] if isinstance(own.get(i), str) else t for i, t in zip(idx.tolist(), self.atom_labels(idx))]
        # labels that would collide are left out by VTK's label placer; size follows the view height
        t = self.theme["label"]
        a = self.pl.add_point_labels(np.asarray(s.xyz, float)[idx], text, name="labels",
                                 font_size=self._pt(int(np.clip(self.height() / 42, 11, 20)) * t["size"]), bold=t["bold"],
                                 text_color=t["colour"] or self._fg(), shape=None, show_points=False, always_visible=True,
                                 reset_camera=False, render=False, pickable=False, justification_horizontal="left",
                                 justification_vertical="center")
        a.GetMapper().SetMaximumLabelFraction(1.0)  # the default (5 % of the view) drops most labels
        hier = a.GetMapper().GetInputAlgorithm()
        while hier.GetInputDataObject(0, 0) is None:  # through the always-visible filter to the label points
            hier = hier.GetInputAlgorithm()
        self._labels = (pv.wrap(hier.GetInputDataObject(0, 0)), idx)
        if t["plate"]:  # behind the text itself: the mapper's own shape sits beside a left-justified label
            text = a.GetMapper().GetInputAlgorithm()
            while not hasattr(text, "GetTextProperty"):
                text = text.GetInputAlgorithm()
            text.GetTextProperty().SetBackgroundColor(pv.Color(self._bg()[1]).float_rgb)
            text.GetTextProperty().SetBackgroundOpacity(0.85)
        self._place_labels()

    def _place_labels(self):
        """Each label starts beside its atom, outside its sphere or ellipsoid, towards the right of the screen;
        moved again before every render, so it stays there whatever the camera does."""
        if self._labels is None:
            return
        pts, idx = self._labels
        cam = self.pl.camera
        right = np.cross(np.subtract(cam.focal_point, cam.position), cam.up)
        right /= np.linalg.norm(right) or 1.0
        new = np.asarray(self.structure.xyz, float)[idx] + np.outer(self.atom_r[idx] + 0.1 * ANGSTROM, right)
        if pts.n_points == len(idx) and not np.allclose(pts.points, new):
            pts.points = new
            pts.Modified()

    def _fg(self):
        return self._bg()[2]

    def _draw_selection(self):
        self.pl.remove_actor("selection", reset_camera=False, render=False)
        s = self.structure
        if s is None or not len(self.atom_r):
            return
        vis = self.visible_mask()
        idx, pend = (np.array(v, int) for v in (self.selected, self.pending))
        idx, pend = idx[vis[idx]], pend[vis[pend]]
        at = np.r_[idx, pend]
        if not len(at):
            return
        h = pv.PolyData(np.asarray(s.xyz, float)[at])
        h["r"] = self.atom_r[at] * 1.25 + 0.3
        h["rgb"] = np.where(np.arange(len(at))[:, None] < len(idx), *(np.array(pv.Color(self.theme[c]).int_rgb, np.uint8) for c in ("select", "annotation")))
        if len(at) > 2000:
            a = self.pl.add_mesh(h, scalars="rgb", rgb=True, opacity=0.4, name="selection", pickable=False, reset_camera=False, render=False)
            return scene_many.spheres(a, "rgb")
        g = h.glyph(scale="r", orient=False, geom=pv.Sphere(radius=1, theta_resolution=20, phi_resolution=20))
        self.pl.add_mesh(g, scalars="rgb", rgb=True, opacity=0.4, name="selection", pickable=False, smooth_shading=True,
                         reset_camera=False, render=False)

    # ---- measurements ----------------------------------------------------------------------------------------
    def measure(self, indices):
        """Distance (Å), angle or dihedral (°) of 2, 3 or 4 atoms."""
        return geometry(np.asarray(self.structure.xyz, float)[list(indices)])

    def add_measurement(self, indices):
        atoms = [int(i) for i in indices]
        v = self.measure(atoms)
        kind = {2: "distance", 3: "angle", 4: "dihedral"}[len(atoms)]
        lab = self.atom_labels(np.array(atoms))
        m = dict(atoms=atoms, kind=kind, value=v, text=f"{v:.3f} Å" if kind == "distance" else f"{v:.1f}°",
                 label="–".join(lab))
        with step(self, "measurement", self._meas_at, self._put_meas):
            self.meas.append(m)
            self._show_meas()
        return m

    def measurements(self):
        return [dict(m) for m in self.meas]

    def remove_measurement(self, i):
        with step(self, "removed measurement", self._meas_at, self._put_meas):
            del self.meas[i]
            self._show_meas()

    def clear_measurements(self):
        with step(self, "cleared measurements", self._meas_at, self._put_meas):
            self.meas = []
            self._show_meas()

    def _meas_at(self):
        """The measurements with their atoms by site, as _atom_look: an undo step never means another atom."""
        at = self._sites()
        return [{**m, "atoms": [at[i] for i in m["atoms"]]} for m in self.meas]

    def _put_meas(self, s):
        at = self._at_site()
        self.meas = [{**m, "atoms": [at[k] for k in m["atoms"]]} for m in s if all(k in at for k in m["atoms"])]
        self._show_meas()

    def _show_meas(self):
        self._draw_measurements()
        self.measurementsChanged.emit()
        self.pl.render()

    def _draw_measurements(self):
        for n in ("meas", "meas-labels"):
            self.pl.remove_actor(n, reset_camera=False, render=False)
        if not self.meas or self.structure is None:
            return
        x = np.asarray(self.structure.xyz, float)
        seg, at = [], []
        for m in self.meas:
            p = x[m["atoms"]]
            seg.append(segments(p, 0.12 * ANGSTROM))
            if len(p) == 2:
                at.append(p.mean(0))
            elif len(p) == 3:  # outside the angle, just clear of the vertex atom
                u = 2 * p[1] - p[0] - p[2]
                at.append(p[1] + u / (np.linalg.norm(u) or 1) * (self.atom_r[m["atoms"][1]] + 0.3 * ANGSTROM))
            else:  # on the first arm: the central bond often carries a distance already
                at.append((p[0] + p[1]) / 2)
        a = self.pl.add_mesh(lines_mesh(np.concatenate(seg)), color=self.theme["annotation"], line_width=3 * self._px, name="meas",
                             pickable=False, lighting=False, reset_camera=False, render=False)
        a.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -66000)  # drawn over the atoms and bonds
        a = self.pl.add_point_labels(np.array(at), [m["text"] for m in self.meas], name="meas", text_color=self.theme["annotation"], bold=True,
                                 font_size=self._pt(int(np.clip(self.height() / 36, 12, 22))), shape=None, show_points=False,
                                 always_visible=True, reset_camera=False, render=False, pickable=False)
        a.GetMapper().SetMaximumLabelFraction(1.0)
        a.GetMapper().PlaceAllLabelsOn()  # a measurement is never hidden behind another label

    # ---- camera ----------------------------------------------------------------------------------------------
    def reset_view(self):
        """Frame the visible atoms, the cell with its axis labels and the scene objects, keeping the viewing
        direction, with room around them. Until the user moves the camera, a resized view is framed again."""
        self.framed = True
        self.frame(self._scene_points(), margin=1.35)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_legend()
        if getattr(self, "framed", False):  # the window's docks appear after the first structure: keep it framed
            self.reset_view()

    def eventFilter(self, obj, e):
        if obj is self.pl and e.type() in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.Wheel):
            self.framed = False  # the user's own camera from here on
        return super().eventFilter(obj, e)

    def _scene_points(self):
        pts = []
        if self.structure is not None and len(self.atom_r):
            seen = np.flatnonzero(self.visible_mask())
            pts.append(self._padded(seen[:: max(1, len(seen) // 50_000)]))
            if self._ribbon_key and (a := self.pl.actors.get("cartoon")) is not None:
                a.mapper.Update()
                x = np.asarray(a.mapper.dataset.points)[self._shown_residues()[self._ribbons[3]]]  # the mesh keeps hidden ones
                pts.append(x[:: max(10, len(x) // 100_000)])
            if self.structure.cell is not None and self.cell_on:  # the cell box and its a, b, c labels (6 % beyond the axis ends)
                cell = np.asarray(self.structure.cell, float)
                pts += [np.array([i * cell[0] + j * cell[1] + k * cell[2] for i in (0, 1) for j in (0, 1) for k in (0, 1)]),
                        cell * 1.06]
        for o in self.objs.values():
            for n in o["actors"] if o["visible"] else ():
                a = self.pl.actors.get(n)
                if a is not None and a.GetVisibility() and part_of(n)[0] in (*SURFACES, "pts"):  # not a hidden layer's
                    a.mapper.Update()  # pyvista feeds mappers through a pipeline that is only current after a render
                    p = a.mapper.dataset.points
                    pts.append(p[:: max(1, len(p) // 5000)].reshape(-1, 3))
        return np.concatenate(pts) if pts else np.zeros((0, 3))

    def _padded(self, m):
        """The atoms `m` (a mask or indices) as points: their centres moved by their drawn radius to every side."""
        x, r = np.asarray(self.structure.xyz, float)[m], self.atom_r[m][:, None]
        return np.concatenate([x + r * e for e in np.vstack([np.eye(3), -np.eye(3)])])

    def frame(self, points, margin=1.08):
        """Point the camera at `points` and fit their projection (VTK's reset fits the bounding sphere, which
        leaves a flat or long molecule small)."""
        c = self.pl.camera
        if not len(points):
            self.pl.reset_camera()
            return self.pl.render()
        d = np.asarray(c.GetDirectionOfProjection())
        up = np.asarray(c.GetViewUp())
        up = up - (up @ d) * d
        up /= np.linalg.norm(up)
        right = np.cross(d, up)
        q = points @ np.column_stack([right, up, d])
        lo, hi = q.min(0), q.max(0)
        centre = np.column_stack([right, up, d]) @ ((lo + hi) / 2)
        aspect = max(self.width(), 1) / max(self.height(), 1)
        mid = (lo + hi) / 2
        ext = np.maximum(np.abs(q[:, 1] - mid[1]), np.abs(q[:, 0] - mid[0]) / aspect) * margin + 0.5
        if c.GetParallelProjection():
            dist = (hi[2] - lo[2]) + 10.0
            c.SetParallelScale(ext.max())
        else:  # every point inside the 30 degree cone, the near ones (seen larger) included
            c.SetViewAngle(30.0)
            dist = float(np.max(ext / np.tan(np.radians(15.0)) + (mid[2] - q[:, 2])))
        c.SetFocalPoint(*centre)
        c.SetPosition(*(centre - d * dist))
        c.SetViewUp(*up)
        self.pl.renderer.ResetCameraClippingRange()
        self.pl.render()

    def axis_vector(self, axis):
        """Unit vector of 'x' 'y' 'z', cell axes 'a' 'b' 'c' or reciprocal 'a*' 'b*' 'c*' (a leading '-' flips it);
        a direction given as three numbers is that direction."""
        if not isinstance(axis, str):
            return np.asarray(axis, float) / np.linalg.norm(axis)
        sign, name = (-1, axis[1:]) if axis.startswith("-") else (1, axis)
        if name in AXES:
            v = np.array(AXES[name], float)
        else:
            cell = None if self.structure is None else self.structure.cell
            if cell is None or name[0] not in "abc":
                raise ValueError(f"no axis '{axis}' here: cell axes need a periodic structure")
            cell = np.asarray(cell, float)
            v = (np.linalg.inv(cell).T if name.endswith("*") else cell)["abc".index(name[0])]
        return sign * v / np.linalg.norm(v)

    def view_along(self, axis):
        """Look down an axis (it points at the viewer)."""
        d = self.axis_vector(axis)
        up = min((np.array(u, float) for u in ((0, 0, 1), (0, 1, 0), (1, 0, 0))), key=lambda u: abs(u @ d))
        c = self.pl.camera
        f = np.asarray(c.GetFocalPoint())
        c.SetPosition(*(f + d))
        c.SetViewUp(*(up - (up @ d) * d))
        self.reset_view()

    def fit_selection(self):
        s = self.structure
        if s is None or not self.selected:
            return self.reset_view()
        self.framed = False
        self.frame(self._padded(self.selected), margin=1.4)

    def set_parallel(self, on):
        self.parallel = bool(on)
        c = self.pl.camera
        if self.parallel:  # same size on screen at the focal plane
            c.SetParallelScale(c.GetDistance() * np.tan(np.radians(c.GetViewAngle() / 2)))
        c.SetParallelProjection(self.parallel)
        self._check_actions()
        self.pl.render()

    def rotate(self, azimuth=0.0, elevation=0.0):
        self.framed = False
        c = self.pl.camera
        c.Azimuth(azimuth)
        c.Elevation(elevation)
        c.OrthogonalizeViewUp()
        self.pl.render()

    def zoom(self, f):
        self.framed = False
        c = self.pl.camera
        c.Zoom(f) if c.GetParallelProjection() else c.Dolly(f)  # Zoom would widen the lens in perspective
        self.pl.renderer.ResetCameraClippingRange()
        self.pl.render()

    def set_spin(self, mode=None):
        """None, 'spin' (turn about the vertical) or 'rock' (swing back and forth)."""
        self.spin = mode
        self._check_actions()
        self._timer.start() if mode or self._fly else self._timer.stop()

    def camera_state(self):
        c = self.pl.camera
        return dict(position=list(c.GetPosition()), focal_point=list(c.GetFocalPoint()), up=list(c.GetViewUp()),
                    parallel=bool(c.GetParallelProjection()), scale=c.GetParallelScale(), angle=c.GetViewAngle())

    def set_camera_state(self, d):
        self.framed = False
        c = self.pl.camera
        c.SetPosition(d["position"])
        c.SetFocalPoint(d["focal_point"])
        c.SetViewUp(d["up"])
        c.SetParallelProjection(d["parallel"])
        c.SetParallelScale(d["scale"])
        c.SetViewAngle(d["angle"])
        self.parallel = d["parallel"]
        self.pl.renderer.ResetCameraClippingRange()
        self._check_actions()
        self.pl.render()

    def save_view(self, name):
        self.views[name] = self.camera_state()

    def restore_view(self, name):
        self.set_camera_state(self.views[name])

    def centre_on(self, xyz, fly=True):
        """Move the view centre to xyz (bohr), in a short flight when the view is on screen."""
        c = self.pl.camera
        d = np.asarray(xyz, float) - np.asarray(c.GetFocalPoint())
        n = 12 if fly and self.pl.iren is not None else 1
        self._fly = [d / n, n]
        self._fly_step() if n == 1 else self._timer.start()

    def _fly_step(self):
        step, n = self._fly
        c = self.pl.camera
        c.SetFocalPoint(*(np.asarray(c.GetFocalPoint()) + step))
        c.SetPosition(*(np.asarray(c.GetPosition()) + step))
        self._fly = [step, n - 1] if n > 1 else None
        self.pl.renderer.ResetCameraClippingRange()
        self.pl.render()

    def _tick(self):
        if self._fly:
            self._fly_step()
        if self.spin == "spin":
            self.pl.camera.Azimuth(1.0)
        elif self.spin == "rock":
            self._phase += 0.06
            self.pl.camera.Azimuth(1.2 * np.cos(self._phase))
        if not self.spin and not self._fly:
            self._timer.stop()
        self.pl.render()

    # ---- extras ----------------------------------------------------------------------------------------------
    @undoable("axes", "axes_on")
    def set_axes(self, on):
        """Orientation gizmo in the corner, clickable: a click on an axis end looks along it (needs the on-screen
        interactor). Where this OpenGL cannot make it, the plain triad."""
        self.axes_on = bool(on)
        if self.pl.iren is not None:
            if not on:
                self.interact.gizmo(False)
                self.pl.hide_axes()
            elif not self.interact.gizmo(True):
                self.pl.show_axes()
        self._check_actions()
        self.pl.render()

    @undoable("scale bar", "scale_bar_on")
    def set_scale_bar(self, on):
        self.scale_bar_on = bool(on)
        if not hasattr(self, "_sb"):
            line, text = vtk.vtkActor2D(), vtk.vtkTextActor()
            m = vtk.vtkPolyDataMapper2D()
            c = vtk.vtkCoordinate()
            c.SetCoordinateSystemToNormalizedViewport()
            m.SetTransformCoordinate(c)
            line.SetMapper(m)
            text.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
            text.GetTextProperty().BoldOn()
            self._sb = (line, text)
        for a in self._sb:
            self.pl.remove_actor(a, reset_camera=False, render=False)
            if on:
                self.pl.add_actor(a, reset_camera=False, render=False, pickable=False)
        self._update_scale_bar()
        self._check_actions()
        self.pl.render()

    def scale_bar_length(self):
        """(length in Å, fraction of the view width) of the scale bar for the current camera."""
        c, (w, h) = self.pl.camera, getattr(self, "_frame", None) or (max(self.width(), 1), max(self.height(), 1))  # _frame: a picture's size
        view_h = 2 * c.GetParallelScale() if c.GetParallelProjection() else \
            2 * c.GetDistance() * np.tan(np.radians(c.GetViewAngle() / 2))
        width_a = view_h * w / h / ANGSTROM  # Å across the view at the focal plane
        nice = [x * 10.0**e for e in range(-2, 4) for x in (1, 2, 5)]
        length = max([x for x in nice if x <= 0.2 * width_a] or [nice[0]])
        return length, length / width_a

    def _update_scale_bar(self):
        if not self.scale_bar_on or not hasattr(self, "_sb"):
            return
        length, frac = self.scale_bar_length()
        line, text = self._sb
        line.GetProperty().SetLineWidth(3 * self._px)
        text.GetTextProperty().SetFontSize(self._pt(15))
        line.GetMapper().SetInputData(pv.PolyData(np.array([[0.04, 0.05, 0], [0.04 + frac, 0.05, 0]]), lines=[2, 0, 1]))
        fg = pv.Color(self._fg()).float_rgb
        line.GetProperty().SetColor(fg)
        text.SetInput(f"{length:g} Å")
        text.GetTextProperty().SetColor(fg)
        text.SetPosition(0.04, 0.065)

    # ---- clipping --------------------------------------------------------------------------------------------
    def set_clip(self, on, normal=None, origin=None):
        """Clip plane for surfaces only (the molecule stays whole); default: through the view centre, facing the
        viewer, so the near half is cut away and the inside of a density shows."""
        with step(self, "clip plane", lambda: self.clip, lambda c: self._put_clip(bool(c), **(c or {}))):
            self._put_clip(on, normal, origin)

    def _put_clip(self, on, normal=None, origin=None):
        c = self.pl.camera
        self.clip = None if not on else dict(
            normal=[float(x) for x in (normal if normal is not None else c.GetDirectionOfProjection())],
            origin=[float(x) for x in (origin if origin is not None else c.GetFocalPoint())])
        if self._clip_widget is not None:
            self._clip_widget.Off()
            self.pl.widgets.plane_widgets.remove(self._clip_widget)
            self._clip_widget = None
            self.pl.renderer.SetUseDepthPeeling(True)  # taken away while held: see _light_drag
        if on and self.pl.iren is not None:
            self._clip_widget = self.pl.add_plane_widget(
                lambda n, p: self.set_clip_plane(n, p), normal=self.clip["normal"], origin=self.clip["origin"],
                bounds=self.pl.bounds, interaction_event="always", outline_opacity=0.1, color=self.theme["select"],
                test_callback=False)
            self._light_drag(self._clip_widget)
        self._reclip()
        self._check_actions()

    def _light_drag(self, widget, dropped=lambda: None):
        """While the handle of a plane is held, see-through surfaces are drawn without sorting them by depth: that takes
        most of a frame (108 of 124 ms with a million triangles). Then all is drawn in full."""
        r = self.pl.renderer

        def full(*_):
            r.SetUseDepthPeeling(True)  # looks.apply_render has it on always
            dropped()
            self.pl.render()
        widget.AddObserver("StartInteractionEvent", lambda *_: r.SetUseDepthPeeling(False))
        widget.AddObserver("EndInteractionEvent", full)

    def set_clip_plane(self, normal, origin):
        self.clip = dict(normal=[float(x) for x in normal], origin=[float(x) for x in origin])
        self._reclip()

    def _reclip(self):
        if self._held:
            self._turning(False)
        for o in self.objs.values():
            for n in o["actors"]:
                p, i = part_of(n)
                if p in SURFACES and n in self.pl.actors:
                    self._apply_clip(self.pl.actors[n], (o.layer(i) or {}).get("clip", True))
                    if ":outline:" not in n:
                        self._faces(self.pl.actors[n], o.layer(i) or {"opacity": 1.0})  # the inside of a cut lobe
        self.pl.render()

    def _apply_clip(self, actor, on=True):
        """The clip plane on a surface's actor; on False: a layer that is left whole."""
        actor.mapper.RemoveAllClippingPlanes()
        if self.clip and on:
            p = vtk.vtkPlane()
            p.SetNormal(*self.clip["normal"])
            p.SetOrigin(*self.clip["origin"])
            actor.mapper.AddClippingPlane(p)

    # ---- field probe -----------------------------------------------------------------------------------------
    def probe(self, xyz):
        """Values of every visible cube (and the property mapped on it) at xyz (bohr); shown and emitted."""
        pt = pv.PolyData(np.asarray(xyz, float).reshape(1, 3))
        values, mapped = {}, {}
        for k, o in self.objs.items():
            if o["kind"] != "cube" or not o["visible"]:
                continue
            s = pt.sample(o["fine"])
            if s["vtkValidPointMask"][0]:
                values[k] = float(s["values"][0])
            if (g := o["maps"].get(o["colour_by"])) is not None:
                t = pt.sample(g)
                if t["vtkValidPointMask"][0]:
                    mapped[k] = float(t["values"][0])
        d = dict(xyz=[float(x) for x in np.ravel(xyz)], xyz_angstrom=[float(x) / ANGSTROM for x in np.ravel(xyz)],
                 values=values, mapped=mapped)
        unit = lambda o: looks.bar_unit(o["title"], self.theme["bar"])[0]  # the text is in the units of the colour bars
        shown = {k: self.bar_factor(self.objs[k], self.objs[k].layer(field="colour_by")) * v for k, v in mapped.items()}
        lines = [f"{k}: {unit(self.objs[k]) * v:.4g}" + (f"   mapped {shown[k]:.4g}" if k in shown else "") for k, v in values.items()]
        lines.append("at ({:.2f}, {:.2f}, {:.2f}) Å".format(*d["xyz_angstrom"]))
        self.pl.add_text("\n".join(lines), position="lower_left", font_size=self._pt(10), color=self._fg(), name="probe")
        self.probed.emit(d)
        self.pl.render()
        return d

    # ---- actions ---------------------------------------------------------------------------------------------
    def _action_table(self):
        """name: (text, icon or None, shortcut, checkable, slot taking the checked state)."""
        t = {
            "reset_view": ("Reset view", "reset-view", "R", False, lambda _: self.reset_view()),
            "fit_selection": ("Fit to selection", None, "F", False, lambda _: self.fit_selection()),
            "parallel": ("Orthographic projection", None, "O", True, self.set_parallel),
            "spin": ("Spin", None, "Space", True, lambda on: self.set_spin("spin" if on else None)),
            "rock": ("Rock", None, "Shift+Space", True, lambda on: self.set_spin("rock" if on else None)),
            "zoom_in": ("Zoom in", None, "+", False, lambda _: self.zoom(1.15)),
            "zoom_out": ("Zoom out", None, "-", False, lambda _: self.zoom(1 / 1.15)),
            "rotate_left": ("Rotate left", None, "Left", False, lambda _: self.rotate(azimuth=-5)),
            "rotate_right": ("Rotate right", None, "Right", False, lambda _: self.rotate(azimuth=5)),
            "rotate_up": ("Rotate up", None, "Up", False, lambda _: self.rotate(elevation=5)),
            "rotate_down": ("Rotate down", None, "Down", False, lambda _: self.rotate(elevation=-5)),
            "labels": ("Atom labels", "labels", "L", True, self.set_labels),
            "hydrogens": ("Show hydrogens", None, "H", True, self.set_hydrogens),
            "distance": ("Measure distance", "tools", "M", True, lambda on: self.set_mode("distance" if on else "select")),
            "angle": ("Measure angle", None, "Shift+M", True, lambda on: self.set_mode("angle" if on else "select")),
            "dihedral": ("Measure dihedral", None, "Ctrl+Shift+M", True,
                         lambda on: self.set_mode("dihedral" if on else "select")),
            "probe": ("Probe field values", "search", "P", True, lambda on: self.set_mode("probe" if on else "select")),
            "escape": ("End tool", None, "Esc", False, lambda _: self.set_mode("select")),
            "clear_measurements": ("Clear measurements", None, "Ctrl+Shift+Del", False, lambda _: self.clear_measurements()),
            "select_all": ("Select all atoms", None, "Ctrl+A", False, lambda _: self.select_all()),
            "select_none": ("Select none", None, "Ctrl+Shift+A", False, lambda _: self.select_none()),
            "invert_selection": ("Invert selection", None, "Ctrl+I", False, lambda _: self.invert_selection()),
            "select_grow": ("Grow selection by one bond", None, "Ctrl+G", False, lambda _: self.interact.grow()),
            "view_save": ("Save this view", None, "Ctrl+B", False, lambda _: self.interact.save_view()),
            "crystal_cell": ("Unit cell", None, "", True, self.set_cell),
            "hide_selection": ("Hide selected atoms", None, "Ctrl+H", False, lambda _: self.hide_atoms()),
            "show_only_selection": ("Show only selected atoms", None, "Shift+H", False, lambda _: self.show_only()),
            "show_all": ("Show all atoms", None, "Ctrl+Shift+H", False, lambda _: self.show_atoms()),
            "axes": ("Axes triad", None, "", True, self.set_axes),
            "scale_bar": ("Scale bar", None, "", True, self.set_scale_bar),
            "ssao": ("Ambient occlusion", None, "", True, self.set_ssao),
            "save_legend": ("Save colour bar…", None, "", False, lambda _: self._ask_save_legend()),
            "clip": ("Clip surfaces", "slice", "K", True, self.set_clip),
            "save_image": ("Export image…", "save-image", "Ctrl+Alt+S", False, lambda _: self._ask_save_image()),
            "export_again": ("Export image again", None, "Ctrl+Shift+S", False, lambda _: self.export_again()),
            "copy_image": ("Copy image", None, "Ctrl+Shift+C", False, lambda _: self._copy_image()),
            "export_scene": ("Export 3D scene…", None, "", False, lambda _: self._ask_export()),
            "crystal_hbonds": ("Hydrogen bonds", None, "", True, self.set_hbonds),
            "crystal_contacts": ("Short contacts", None, "", True, self.set_contacts),
            "crystal_codes": ("Symmetry codes in labels", None, "", True, self.set_symmetry_codes),
        }
        from nosgui.scene_crystal import SHOW
        for mode, text in SHOW.items():
            t[f"crystal_show_{mode}"] = (f"Show: {text.lower()}", None, "", True,
                                         lambda on, mode=mode: on and self.set_crystal_view(mode))
        for k, st in enumerate(STYLES, 1):
            t[f"style_{st}"] = ({"ball-stick": "Ball and stick", "sticks": "Sticks", "spacefill": "Space filling",
                                 "wireframe": "Wireframe", "ellipsoids": "Displacement ellipsoids"}[st], "style" if k == 1 else None, str(k), True,
                                lambda on, st=st: on and self.set_style(st))
        for a in ("x", "y", "z", "a", "b", "c", "a*", "b*", "c*"):
            key = a.upper() if len(a) == 1 else "Shift+" + a[0].upper()
            t[f"view_{a}"] = (f"View along {a}", None, key, False, lambda _, a=a: self._view_action(a))
        return t

    def _view_action(self, axis):
        try:
            self.view_along(axis)
        except ValueError:  # a, b, c without a cell: nothing to look along
            pass

    def actions(self):
        """QActions for a toolbar or menu: checkable where they are modes, shortcuts active while the view has focus."""
        if not self._actions:
            styles, modes, shows = QtGui.QActionGroup(self), QtGui.QActionGroup(self), QtGui.QActionGroup(self)
            modes.setExclusionPolicy(QtGui.QActionGroup.ExclusionPolicy.ExclusiveOptional)
            for name, (text, icon, key, check, slot) in self._action_table().items():
                a = QtGui.QAction(text, self)
                if icon and (theme.ICONS / f"{icon}.svg").exists():
                    a.setIcon(theme.icon(icon))
                if key:
                    a.setShortcut(QtGui.QKeySequence(key))
                    a.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
                a.setToolTip(f"{text} ({key})" if key else text)
                a.setCheckable(check)
                a.setIconVisibleInMenu(not check)  # there the icon would hide the tick
                (a.toggled if check else a.triggered).connect(slot)
                if name.startswith("style_"):
                    styles.addAction(a)
                if name.startswith("crystal_show_"):
                    shows.addAction(a)
                if name in ("distance", "angle", "dihedral", "probe"):
                    modes.addAction(a)
                self.addAction(a)
                self._actions[name] = a
            self._check_actions()
        return dict(self._actions)

    def shortcuts(self):
        """(key, description) pairs for the help page, mouse first."""
        mouse = [("Left drag", "rotate"), ("Right drag / wheel", "zoom"), ("Middle drag / Shift+drag", "pan"),
                 ("Click", "select an atom"), ("Ctrl+Click", "add or remove an atom"),
                 ("Shift+Click", "select the whole molecule")]
        return mouse + [(k, text) for text, _, k, _, _ in self._action_table().values() if k]

    def _check_actions(self):
        """Checked state of the actions and the molecule panel from the view's state."""
        state = dict(parallel=self.parallel, spin=self.spin == "spin", rock=self.spin == "rock", labels=self.labels_on,
                     hydrogens=self.hydrogens, distance=self.mode == "distance", angle=self.mode == "angle",
                     dihedral=self.mode == "dihedral", probe=self.mode == "probe", axes=self.axes_on,
                     scale_bar=self.scale_bar_on, ssao=self.ssao, clip=self.clip is not None,
                     crystal_hbonds=self.hbonds_on, crystal_contacts=self.contacts_on, crystal_codes=self.sym_codes,
                     crystal_cell=self.cell_on,
                     **{f"style_{s}": self.style == s for s in STYLES},
                     **{f"crystal_show_{m}": self.crystal is not None and self.show_mode == m
                        for m in ("asu", "molecules", "cell", "packing", "cluster")})
        for k, on in state.items():
            a = self._actions.get(k)
            if a is not None and a.isChecked() != on:
                a.blockSignals(True)
                a.setChecked(on)
                a.blockSignals(False)
        for k, a in self._actions.items():
            if k.startswith(("crystal_show_", "crystal_codes")):
                a.setEnabled(self.crystal is not None)
            elif k == "crystal_cell" or re.fullmatch(r"view_[abc]\*?", k):  # nothing to show or look along without a cell
                a.setEnabled(self.structure is not None and self.structure.cell is not None)
            elif k.startswith(("select_", "invert_", "hide_", "show_", "crystal_hbonds", "crystal_contacts")):
                a.setEnabled(self.structure is not None)
        if hasattr(self, "m_style"):
            self._sync_mol()

    # ---- molecule panel --------------------------------------------------------------------------------------
    def _build_mol_controls(self):
        c = self.mol_controls = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(c)
        self._build_bio_controls(f)
        self.m_style = QtWidgets.QComboBox()
        self.m_style.addItems(["Ball and stick", "Sticks", "Space filling", "Wireframe", "Displacement ellipsoids"])
        self.m_style.setItemData(4, "ADPs of a CIF; other structures are drawn as ball and stick", QtCore.Qt.ToolTipRole)
        self.m_atom = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=40, maximum=200)
        self.m_bond = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=40, maximum=250)
        self.m_labels = QtWidgets.QComboBox()
        self.m_labels.addItems(["Off", "All atoms", "Non-hydrogen", "Selected"])
        self.m_colour = QtWidgets.QComboBox()
        self.m_colour.addItems(["Element", "Molecule", "Disorder part", "Chain"])
        self.m_h = QtWidgets.QCheckBox("Show hydrogens")
        self.m_bond_one = QtWidgets.QCheckBox("Bonds in one colour")
        self.m_bond_one.setToolTip("Grey bonds instead of each half in its atom's colour")
        self.m_label_size = QtWidgets.QSpinBox(minimum=50, maximum=300, singleStep=10, suffix=" %", keyboardTracking=False,
                                               accessibleName="Label size")
        self.m_label_colour = QtWidgets.QComboBox(accessibleName="Label colour")
        self.m_label_colour.addItems(["Automatic colour", "Black", "White", "Other…"])
        self.m_label_bold, self.m_label_plate = QtWidgets.QCheckBox("Bold"), QtWidgets.QCheckBox("Backing plate")
        self.m_label_plate.setToolTip("A plate in the background's colour behind each label: readable on a surface")
        lab, lab2 = QtWidgets.QHBoxLayout(), QtWidgets.QHBoxLayout()
        lab.addWidget(self.m_label_size)
        lab.addWidget(self.m_label_colour, 1)
        lab2.addWidget(self.m_label_bold)
        lab2.addWidget(self.m_label_plate, 1)
        for label, w in (("Style", self.m_style), ("Atom size", self.m_atom), ("Bond size", self.m_bond),
                         ("Labels", self.m_labels), ("Label style", lab), ("", lab2), ("Colour", self.m_colour),
                         ("", self.m_bond_one), ("", self.m_h)):
            f.addRow(label, w)
        self.m_bond_one.toggled.connect(lambda on: self.set_theme(bond_one=on))
        self.m_label_size.valueChanged.connect(lambda v: self.set_theme(label={"size": v / 100}))
        self.m_label_bold.toggled.connect(lambda on: self.set_theme(label={"bold": on}))
        self.m_label_plate.toggled.connect(lambda on: self.set_theme(label={"plate": on}))
        self.m_label_colour.activated.connect(self._label_colour)
        self.themeChanged.connect(self._check_actions)  # a look, or undo: the panel and the menu follow
        self.m_style.currentIndexChanged.connect(lambda i: self.set_style(STYLES[i]))
        for s, fn in ((self.m_atom, self.set_atom_scale), (self.m_bond, self.set_bond_scale)):  # redraw on release
            s.sliderReleased.connect(lambda s=s, fn=fn: (fn(s.value() / 100), self.settle()))
            s.valueChanged.connect(lambda v, s=s, fn=fn: None if s.isSliderDown() else fn(v / 100))
        self.m_labels.currentIndexChanged.connect(self._labels_combo)
        self.m_colour.currentIndexChanged.connect(self._pick_colouring)
        self.m_h.toggled.connect(self.set_hydrogens)
        self.m_meas = QtWidgets.QListWidget(maximumHeight=110, visible=False)
        self.m_meas.setAccessibleName("Measurements")
        hint = QtWidgets.QLabel("None yet: press M, then click two atoms in the 3D view (Shift+M: an angle).",
                                wordWrap=True, objectName="hintLabel")
        delete, clear = QtWidgets.QPushButton("Delete"), QtWidgets.QPushButton("Clear")
        buttons = QtWidgets.QWidget(visible=False)
        row = QtWidgets.QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(delete)
        row.addWidget(clear)
        box = QtWidgets.QVBoxLayout()
        for w in (hint, self.m_meas, buttons):
            box.addWidget(w)
        f.addRow("Measurements", box)
        delete.clicked.connect(lambda: self.m_meas.currentRow() >= 0 and self.remove_measurement(self.m_meas.currentRow()))
        clear.clicked.connect(self.clear_measurements)

        def listed():  # the list and its buttons only once there is something in it
            self.m_meas.clear()
            self.m_meas.addItems([f"{m['label']}  {m['text']}" for m in self.meas])
            for w, on in ((self.m_meas, bool(self.meas)), (buttons, bool(self.meas)), (hint, not self.meas)):
                w.setVisible(on)
        self.measurementsChanged.connect(listed)
        self._sync_mol()

    def _labels_combo(self, i):
        with step(self, "labels", lambda: (self.label_mode, self.labels_on),
                  lambda s: (self.set_label_mode(s[0]), self.set_labels(s[1]))):
            if i:
                self.set_label_mode(LABEL_MODES[i - 1])
            self.set_labels(i > 0)

    def _label_colour(self, i):
        """The label colour chosen from the list: automatic (the background's text colour), black, white or picked."""
        c = (None, "#000000", "#ffffff", None)[i]
        if i == 3:
            q = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.theme["label"]["colour"] or self._fg()), self, "Label colour")
            if not q.isValid():
                return self._sync_mol()
            c = q.name()
        self.set_theme(label={"colour": c})

    def _sized(self):
        """The atom size counts for an atom shown: not for sticks, lines, ellipsoids, nor while critical points are shown."""
        s = self.structure
        if s is None or self._cp_on():
            return s is None
        if self.style == "ellipsoids":  # without ADPs they are balls
            return self._U is None or len(self._U) != len(s.z)
        st = self._atom_styles() if self._over("style") else [self.style]
        return bool(np.isin(st, ("ball-stick", "spacefill")).any())

    def _sync_mol(self):
        self._sync_bio()
        ws = (self.m_style, self.m_atom, self.m_bond, self.m_labels, self.m_colour, self.m_h, self.m_bond_one,
              self.m_label_size, self.m_label_colour, self.m_label_bold, self.m_label_plate)
        for w in ws:
            w.blockSignals(True)
        t = self.theme["label"]
        self.m_bond_one.setChecked(self.theme["bond_one"])
        self.m_label_size.setValue(round(t["size"] * 100))
        self.m_label_colour.setCurrentIndex({None: 0, "#000000": 1, "#ffffff": 2}.get(t["colour"], 3))
        self.m_label_bold.setChecked(t["bold"])
        self.m_label_plate.setChecked(t["plate"])
        self.m_style.setCurrentIndex(STYLES.index(self.style) if self.style in STYLES else 0)
        self.m_atom.setValue(round(self.atom_scale * 100))
        self.m_atom.setEnabled(self._sized())
        self.m_atom.setToolTip("" if self.m_atom.isEnabled() else "Only for Ball and stick and Space filling, and not while critical points are shown")
        self.m_bond.setValue(round(self.bond_scale * 100))
        self.m_labels.setCurrentIndex(1 + LABEL_MODES.index(self.label_mode) if self.labels_on else 0)
        by = "atoms" in self.bars  # coloured by charge or the like: listed only then, any other choice ends it
        if by != (self.m_colour.count() > len(COLOURINGS)):
            self.m_colour.addItem("By value") if by else self.m_colour.removeItem(len(COLOURINGS))
        self.m_colour.setCurrentIndex(len(COLOURINGS) if by else COLOURINGS.index(self.colouring) if self.colouring in COLOURINGS else 0)
        self.m_h.setChecked(self.hydrogens)
        for w in ws:
            w.blockSignals(False)
        if hasattr(self, "crystal_box"):
            self._sync_crystal()
