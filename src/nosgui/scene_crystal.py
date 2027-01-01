"""SceneView crystal tools: what of a CIF is shown (asymmetric unit, molecules, cell, packing, cluster), disorder
parts, displacement ellipsoids, hydrogen bonds and short contacts, symmetry codes, Hirshfeld-surface inputs.

A mixin of viewer.SceneView; the crystallography itself is crystal.py's. Picked atoms map back to the asymmetric
unit through crystal.Origin, so workflows always get file indices.
"""
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pyvista as pv
import vtk
from PySide6 import QtCore, QtWidgets

from nosgui import crystal as X
from nosgui.cube import ANGSTROM
from nosgui.decimals import DecimalSpinBox
from nosgui.scene_style import THEME
from nosgui.scene_tools import PALETTE, lines_mesh, segments
from nosgui.scene_undo import undoable
from nosgui.structure import BY_Z, UNKNOWN, Structure, bonds

SHOW = {"asu": "Asymmetric unit", "molecules": "Complete molecules", "cell": "Unit cell contents",
        "packing": "Packing", "cluster": "Cluster around the molecule"}
PROBABILITIES = (0.3, 0.5, 0.7, 0.9)
ELLIPSOIDS = {"plain": "Plain", "rings": "With principal ellipses", "cut": "Octant cut out, with ellipses"}
H_RADIUS = 0.12 * ANGSTROM  # riding hydrogens: small fixed spheres (ORTEP convention)
CUBE_HALF = 0.22 * ANGSTROM  # marker of a non-positive-definite ADP
NO_ADP = 0.25 * ANGSTROM
HBOND, CONTACT = THEME["hbond"], THEME["contact"]  # the defaults; a view draws from its own theme
THREADED = ("cell", "packing", "cluster")  # modes that can be big: built off the GUI thread on screen


def read_cif_crystal(s):
    """The Crystal behind a structure read from a CIF, else None."""
    if s is None or s.bio is not None or s.source is None or Path(s.source).suffix.lower() != ".cif":
        return None
    try:
        return X.read_crystal(s.source)
    except (OSError, ValueError):
        return None


def build(c, mode="molecules", part=None, n=(1, 1, 1), whole=True, radius=4.0):
    """(Structure, Origin) of what `mode` shows."""
    if mode == "asu":
        return X.asymmetric_unit(c, part)
    if mode == "molecules":
        return X.complete_molecules(c, part)
    if mode == "cell":
        return X.unit_cell(c, whole, part)
    if mode == "packing":
        return X.packing(c, *n, whole_molecules=whole, part=part)
    if mode == "cluster":
        return X.cluster(c, radius, part=part)
    raise ValueError(f"unknown crystal view '{mode}'")


def ellipsoid_frames(U, z, probability=0.5, h_spheres=True):
    """(n,3,3) maps from the unit sphere onto each atom's ellipsoid (columns: principal axes times radii, bohr), and
    each atom's kind: 0 ellipsoid (or sphere for U_iso), 1 small fixed hydrogen, 2 non-positive-definite, 3 no ADP."""
    U = np.asarray(U, float)
    r, R = X.ellipsoid_axes(U, probability)
    R[np.linalg.det(R) < 0, :, 2] *= -1  # a proper rotation keeps the sphere's faces outward
    M = R * np.nan_to_num(r)[:, None, :]
    kind = np.zeros(len(U), int)
    kind[np.isnan(r).any(1)] = 3
    kind[X.non_positive_definite(U)] = 2
    kind[(np.asarray(z) == 1) & (kind != 2) & (h_spheres | (kind == 3))] = 1
    M[kind == 1] = np.eye(3) * H_RADIUS
    M[kind == 2] = np.eye(3) * CUBE_HALF
    M[kind == 3] = np.eye(3) * NO_ADP
    return M, kind


def _instances(geom, centres, M):
    """geom (triangles) copied onto each centre through each 3x3 map; point data 'n' = which copy."""
    p = centres[:, None, :] + np.einsum("nij,kj->nki", M, geom.points)
    f = np.tile(geom.faces.reshape(-1, 4), (len(centres), 1, 1))
    f[:, :, 1:] += (np.arange(len(centres)) * geom.n_points)[:, None, None]
    m = pv.PolyData(p.reshape(-1, 3), f.ravel())
    m["n"] = np.repeat(np.arange(len(centres)), geom.n_points)
    return m


def cut_sphere(res=24):
    """The unit sphere without its +x +y +z octant, the cut closed by three quarter discs (point data 'light' = 1 on
    them: they are drawn lighter, as ORTEP shades the cut). res: a multiple of 4, so the cut runs along the mesh."""
    s = pv.Sphere(radius=1, theta_resolution=res, phi_resolution=res + 1)
    f = s.faces.reshape(-1, 4)
    body = pv.PolyData(s.points, f[~(s.points[f[:, 1:]].mean(1) > 1e-9).all(1)].ravel()).clean()
    t = np.linspace(0, np.pi / 2, res // 4 + 1)
    c, sn, o, k = np.cos(t), np.sin(t), np.zeros_like(t), len(t) - 1
    pts, faces, n = [body.points], [body.faces.reshape(-1, 4)], body.n_points
    for arc in (np.c_[c, sn, o], np.c_[o, c, sn], np.c_[sn, o, c]):  # each a fan from the centre, facing the octant
        pts += [np.zeros((1, 3)), arc]
        faces.append(np.c_[np.full(k, 3), np.full(k, n), n + 1 + np.arange(k), n + 2 + np.arange(k)])
        n += k + 2
    m = pv.PolyData(np.vstack(pts), np.vstack(faces).ravel())
    m["light"] = (np.arange(m.n_points) >= body.n_points).astype(np.uint8)
    return m


def _facing(M, toward):
    """The frames M with each principal axis turned to the side `toward` points to (an axis has no sign), so the
    octant between them faces the viewer; still proper rotations (two axes swapped where one flip would mirror)."""
    sign = np.where(np.einsum("nij,i->nj", M, np.asarray(toward, float)) < 0, -1.0, 1.0)
    M = M * sign[:, None, :]
    odd = np.linalg.det(M) < 0
    M[odd] = M[odd][:, :, [1, 0, 2]]
    return M


def ellipsoid_mesh(xyz, M, kind, fine=True, style="rings", toward=None):
    """(surfaces, rings): one mesh of every atom's ellipsoid, sphere or cube (point data 'atom' = its index in xyz)
    and the three principal ellipses of each true ellipsoid as lines. style: "plain" (no ellipses), "rings", or "cut":
    an octant cut out of each true ellipsoid (the one facing `toward`, a direction to the viewer), its faces marked
    by point data 'light'."""
    xyz = np.asarray(xyz, float)
    res, cut = 24 if fine else 12, style == "cut"
    shapes = [(pv.Sphere(radius=1, theta_resolution=res, phi_resolution=res), (kind != 2) & ~(cut & (kind == 0)), M),
              (pv.Cube(x_length=2, y_length=2, z_length=2).triangulate(), kind == 2, M)]
    if cut:
        shapes.append((cut_sphere(res), kind == 0, M if toward is None else _facing(M, toward)))
    parts = []
    for geom, sel, frames in shapes:
        idx = np.flatnonzero(sel)
        if len(idx):
            m = _instances(geom, xyz[idx], frames[idx])
            m["atom"] = idx[m["n"]]
            if cut:  # on every part: merging keeps only the arrays all of them have
                m["light"] = np.tile(geom["light"], len(idx)) if "light" in geom.point_data else np.zeros(m.n_points, np.uint8)
            parts.append(m)
    surf = pv.merge(parts, merge_points=False) if len(parts) > 1 else parts[0]
    t = np.linspace(0, 2 * np.pi, 49)
    c, s, o = np.cos(t), np.sin(t), np.zeros_like(t)
    ring = np.concatenate([np.c_[c, s, o], np.c_[o, c, s], np.c_[c, o, s]]) * 1.01  # just above the surface
    idx = np.flatnonzero(kind == 0)
    pts = (xyz[idx, None, :] + np.einsum("nij,kj->nki", M[idx], ring)).reshape(-1, 3)
    starts = np.arange(len(idx) * 3) * len(t)
    lines = np.column_stack([np.full(len(starts), len(t)), starts[:, None] + np.arange(len(t))]).ravel()
    return surf, pv.PolyData(pts, lines=lines) if len(idx) and style != "plain" else None


class _Lines(QtWidgets.QLabel):
    """Wrapped text that is never cut: deep in the panel's layouts Qt keeps the old height when a line is added."""
    def setText(self, text):
        super().setText(text)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        self.setMinimumHeight(0)  # heightForWidth counts it
        self.setMinimumHeight(self.heightForWidth(self.width()))


class CrystalTools:
    def _init_crystal(self):
        self.crystal, self.origin, self._U, self.show_mode, self.part = None, None, None, "molecules", None
        self.ghosts, self.part_marks = False, None  # the parts not chosen, drawn faintly; compared parts (mark_parts)
        self.pack_n, self.whole, self.cluster_radius = [1, 1, 1], True, 4.0
        self.probability, self.h_spheres, self.sym_codes = 0.5, True, False
        self.hbonds_on, self.contacts_on, self.contacts, self._contact_cells, self._hover = False, False, [], None, -1
        self.npd, self._npd_told = [], set()  # files whose non-positive-definite ADPs were mentioned this session
        self._build_id, self._built_how, self.threaded_builds = 0, None, self.pl.iren is not None
        self._built.connect(self._apply_build, QtCore.Qt.QueuedConnection)
        self._cut_dir = None  # the direction to the viewer the cut-out octants were drawn for
        self._cut_timer = QtCore.QTimer(self, singleShot=True, interval=200, timeout=self._recut)
        self.pl.renderer.AddObserver("EndEvent", lambda *_: self._cut_stale() and self._cut_timer.start())

    # ---- what is shown ---------------------------------------------------------------------------------------
    def set_crystal_view(self, mode=None, part=..., n=None, whole=None, radius=None, wait=False):
        """Change what of the crystal is shown (see SHOW); part None = every part; n = (na, nb, nc) for packing."""
        if mode is not None:
            self.show_mode = mode
        if part is not ...:
            self.part = tuple(part) if isinstance(part, list) else part  # a list: from a saved scene
        if n is not None:
            self.pack_n = [max(1, int(k)) for k in n]
        if whole is not None:
            self.whole = bool(whole)
        if radius is not None:
            self.cluster_radius = float(radius)
        if self.crystal is not None:
            self.rebuild(wait)
        self._check_actions()

    def rebuild(self, wait=False):
        """Build what show_mode asks for; big modes on screen in a thread (the last request wins)."""
        c = self.crystal
        args = (c, self.show_mode, self.part, tuple(self.pack_n), self.whole, self.cluster_radius)
        self._build_id += 1
        bid = self._build_id
        if self.threaded_builds and not wait and self.show_mode in THREADED:
            self.pl.add_text("Building…", position="upper_left", font_size=self._pt(11), color=self._fg(), name="building")
            self.pl.render()
            threading.Thread(target=lambda: self._built.emit(bid, *self._try_build(args)), daemon=True).start()
        else:
            self._apply_build(bid, *self._try_build(args))

    @staticmethod
    def _try_build(args):
        try:
            return build(*args), None
        except Exception as e:  # a CIF the builders cannot handle: say so, keep the view
            return None, e

    def _apply_build(self, bid, res, err):
        if bid != self._build_id:  # a later request is on its way
            return
        self.pl.remove_actor("building", reset_camera=False, render=False)
        if self.crystal is None:
            return self.pl.render()
        if err is not None:
            self.notice.emit("error", f"Could not build the {SHOW[self.show_mode].lower()}: {err}")
            return self.pl.render()
        s, o = res
        was = self._atoms_kept() if self.origin is not None else None  # None: a structure just opened
        how, before = (self.show_mode, *self.pack_n, self.whole, self.cluster_radius), self._built_how
        self.origin, self._U, self._built_how = o, X.adp_cartesian(self.crystal, o), how
        npd = sorted({self.crystal.labels[a] for a in o.atom[X.non_positive_definite(self._U)]})
        if npd and str(self.crystal.source) not in self._npd_told:
            self._npd_told.add(str(self.crystal.source))
            self.notice.emit("info", "Non-positive-definite displacement parameters, cubes in the style Displacement ellipsoids: " + ", ".join(npd))
        self.npd = npd
        self._show(s, was, was is not None and how == before)  # another disorder part only: the camera stays
        self.crystalChanged.emit()

    # ---- picking back to the asymmetric unit ----------------------------------------------------------------
    def asu_index(self, i):
        """The asymmetric-unit (file) index of displayed atom i."""
        return int(self.origin.atom[i]) if self.origin is not None else int(i)

    def displayed(self, asu):
        """Displayed atoms that are copies of the given asymmetric-unit atoms."""
        if self.origin is None:
            return [int(i) for i in asu]
        return [int(i) for i in np.flatnonzero(np.isin(self.origin.atom, list(asu)))]

    def atom_info(self, i):
        """{'index', 'label', 'atom' (asymmetric-unit index), 'parent' (its label), 'code'} of displayed atom i."""
        lab = self.atom_labels(np.array([i]))[0]
        if self.origin is None:
            return dict(index=i, label=lab, atom=i, parent=lab, code="")
        a, code = int(self.origin.atom[i]), X.symmetry_code(self.origin.op[i], self.origin.cell[i])
        return dict(index=i, label=lab, atom=a, parent=self.crystal.labels[a], code=code)

    def atom_labels(self, atoms=None):
        """The labels of all atoms, or of `atoms` (an index array)."""
        s = self.structure
        if atoms is not None:
            if s.bio is not None:
                return s.bio.labels(atoms)
            lab = self.atom_labels()
            return [lab[i] for i in atoms]
        if self.origin is None or len(self.origin.atom) != len(s.z):
            return s.labels
        return X.site_labels(self.crystal, self.origin) if self.sym_codes else [self.crystal.labels[a] for a in self.origin.atom]

    @undoable("symmetry codes", "sym_codes")
    def set_symmetry_codes(self, on):
        self.sym_codes = bool(on)
        self._draw_labels()
        self._check_actions()
        self.pl.render()

    # ---- disorder ----------------------------------------------------------------------------------------------
    def set_ghosts(self, on):
        """Draw the parts that are not chosen faintly beside the chosen one."""
        self.ghosts = bool(on)
        self._draw_structure()
        self._check_actions()
        self.pl.render()

    def mark_parts(self, pairs=None, overlay=None):
        """pairs: (asymmetric-unit atom, asymmetric-unit atom) of two parts, each joined by a dashed line; overlay: a
        molecule (Structure) laid over the one shown in one colour. Drawn until called again or another crystal comes."""
        self.part_marks = (list(pairs or ()), overlay) if pairs or overlay is not None else None
        self._draw_parts()
        self.pl.render()

    def part_colours(self):
        return {p: PALETTE[k % len(PALETTE)] for k, p in enumerate(X.parts(self.crystal))} if self.crystal is not None else {}

    def _sticks(self, name, s, atoms, colours, opacity):
        """Thin sticks and small balls of the atoms (mask) of s and the bonds they take part in; not pickable."""
        x, b = np.asarray(s.xyz, float), bonds(s)
        b = b[atoms[b].any(1)] if len(b) else b
        rgb = np.array([pv.Color(k).int_rgb for k in colours], np.uint8).reshape(-1, 3)
        pts = pv.PolyData(x[atoms])
        pts["rgb"] = rgb[atoms]
        meshes = [pts.glyph(scale=False, orient=False, geom=pv.Sphere(radius=0.2 * ANGSTROM, theta_resolution=14, phi_resolution=14))]
        if len(b):
            h, mid = b.T.ravel(), (x[b[:, 0]] + x[b[:, 1]]) / 2
            k = np.arange(len(h))
            seg = pv.PolyData(np.concatenate([x[h], np.r_[mid, mid]]), lines=np.column_stack([np.full(len(h), 2), k, len(h) + k]).ravel())
            seg["rgb"] = np.tile(rgb[h], (2, 1))
            meshes.append(seg.tube(radius=0.1 * ANGSTROM, n_sides=10))
        self.pl.add_mesh(pv.merge(meshes, merge_points=False), scalars="rgb", rgb=True, name=name, opacity=opacity, pickable=False,
                         reset_camera=False, render=False)

    def _draw_parts(self):
        """The faint parts, the lines between matching atoms and the molecule laid over."""
        for n in ("ghosts", "part-lines", "part-overlay"):
            self.pl.remove_actor(n, reset_camera=False, render=False)
        c, o = self.crystal, self.origin
        if c is None or o is None or self.structure is None:
            return
        elem = lambda s: [self.elem_colours.get(sym, BY_Z.get(int(z), UNKNOWN)[1]) for sym, z in zip(s.symbols, s.z)]
        # shortcut: ghosts in the two views of single molecules only; a packing with every part is unreadable
        if self.ghosts and self.part is not None and self.show_mode in ("asu", "molecules"):
            shown = np.isin(np.arange(len(c.z)), o.atom)
            hide = self.hydrogens is False
            meshes = []
            for site in X.sites(c):
                for p, atoms in site.items():
                    if not shown[atoms].any():
                        meshes.append(p)
            if meshes:
                s, g = build(c, self.show_mode, None)
                faint = ~shown[g.atom] & ~(hide & (s.z == 1))
                col = self.part_colours()
                self._sticks("ghosts", s, faint, [col[int(c.part[a])] if self.colouring == "part" and c.part[a] else e
                                                  for a, e in zip(g.atom, elem(s))], 0.3)
        if self.part_marks is None or self.show_mode not in ("asu", "molecules"):  # both are where the file lists the atoms
            return
        pairs, overlay = self.part_marks
        if overlay is not None:
            self._sticks("part-overlay", overlay, np.ones(len(overlay.z), bool), [PALETTE[1]] * len(overlay.z), 0.55)
        elif pairs:
            x = X.cartesian(c, c.frac)
            seg = [segments(x[[i, j]], 0.08 * ANGSTROM) for i, j in pairs if i != j]
            if seg:
                self.pl.add_mesh(lines_mesh(np.concatenate(seg)), color=self._fg(), line_width=2 * self._px, name="part-lines",
                                 lighting=False, pickable=False, reset_camera=False, render=False)

    # ---- ellipsoids ------------------------------------------------------------------------------------------
    @undoable("ellipsoid probability", "probability")
    def set_probability(self, p):
        """The probability the ellipsoids enclose: 0.01 to 0.99 (0.5 is the usual figure)."""
        self.probability = float(np.clip(p, 0.01, 0.99))
        self._redraw_atoms()

    @undoable("small hydrogens", "h_spheres")
    def set_h_spheres(self, on):
        self.h_spheres = bool(on)
        self._redraw_atoms()

    def _frames(self):
        s = self.structure
        if self._U is None or s is None or len(self._U) != len(s.z):
            return None
        return ellipsoid_frames(self._U, s.z, self.probability, self.h_spheres)

    def _adp_radii(self):
        f = self._frames()
        if f is None:
            return None
        M, kind = f
        r = np.linalg.norm(M, axis=1).max(1)
        r[kind == 2] *= np.sqrt(3)
        return r

    def _to_viewer(self):
        cam = self.pl.camera
        d = np.subtract(cam.position, cam.focal_point)
        return d / max(np.linalg.norm(d), 1e-30)

    def _cut_stale(self):
        """The cut-out octants were drawn for another direction of view than the camera has now."""
        return (self._cut_dir is not None and self.style == "ellipsoids" and "atoms" in self.pl.actors
                and not np.allclose(self._cut_dir, self._to_viewer(), atol=1e-3))

    def _recut(self):
        """The camera has come to rest: the cut-out octants face the viewer again."""
        # shortcut: the whole molecule is drawn again; for a packing of thousands of atoms turn only the glyphs
        if self._cut_stale():
            self._draw_structure()
            self.pl.render()

    def _draw_ellipsoids(self, vis, rgb, look):
        f = self._frames()
        if f is None:
            return None
        M, kind = f
        idx = np.flatnonzero(vis)
        self._cut_dir = self._to_viewer() if self.theme["ellipsoids"] == "cut" else None
        surf, rings = ellipsoid_mesh(np.asarray(self.structure.xyz, float)[idx], M[idx], kind[idx], len(idx) < 500,
                                     self.theme["ellipsoids"], self._cut_dir)
        surf["atom"] = idx[surf["atom"]]
        surf["rgb"] = rgb[surf["atom"]]
        if "light" in surf.point_data:  # the faces of the cut: the atom's colour, lighter
            c, cutface = surf["rgb"].astype(float), surf["light"] > 0
            c[cutface] += 0.55 * (255 - c[cutface])
            surf["rgb"] = c.astype(np.uint8)
        a = self.pl.add_mesh(surf, scalars="rgb", rgb=True, name="atoms", **look)
        if rings is not None:
            self.pl.add_mesh(rings, color=self.theme["ring"], line_width=1.2 * self._px, name="rings", pickable=False,
                             lighting=False, reset_camera=False, render=False)
        return a

    # ---- contacts --------------------------------------------------------------------------------------------
    @undoable("hydrogen bonds", "hbonds_on")
    def set_hbonds(self, on):
        self.hbonds_on = bool(on)
        self._update_contacts()

    @undoable("short contacts", "contacts_on")
    def set_contacts(self, on):
        self.contacts_on = bool(on)
        self._update_contacts()

    def _update_contacts(self, draw=True):
        s, rows = self.structure, []
        if s is not None and len(s.z) and (self.hbonds_on or self.contacts_on):
            lab = X.site_labels(self.crystal, self.origin) if self.origin is not None else s.labels
            if self.hbonds_on:
                for d, h, a, dha, ang in X.hbonds(s, origin=self.origin):
                    rows.append(dict(kind="H-bond", atoms=[d, h, a], ends=(h, a), distance=dha, angle=ang,
                                     label=f"{lab[d]}–{lab[h]}···{lab[a]}"))
            if self.contacts_on:
                for i, j, d in X.short_contacts(s, self.origin if self.origin is not None else SimpleNamespace(mol=self.fragments())):
                    rows.append(dict(kind="contact", atoms=[i, j], ends=(i, j), distance=d, angle=None,
                                     label=f"{lab[i]}···{lab[j]}"))
        self.contacts, self._hover = rows, -1
        self.contactsChanged.emit()
        if draw:
            self._draw_contacts()
            self._check_actions()
            self.pl.render()

    def contacts_table(self):
        """Rows for a table: kind, label, distance (Å), angle (°, H-bonds), atoms (displayed indices)."""
        return [dict(r) for r in self.contacts]

    def _draw_contacts(self):
        for n in ("contacts", "contact-hover-labels"):
            self.pl.remove_actor(n, reset_camera=False, render=False)
        self._contact_cells = None
        if not self.contacts or self.structure is None:
            return
        x, vis = np.asarray(self.structure.xyz, float), self.visible_mask()
        seg, ids, rgb = [], [], []
        for k, r in enumerate(self.contacts):
            i, j = r["ends"]
            if vis[i] and vis[j]:
                sg = segments(x[[i, j]], 0.12 * ANGSTROM)
                seg.append(sg)
                ids += [k] * len(sg)
                rgb += [pv.Color(self.theme["hbond" if r["kind"] == "H-bond" else "contact"]).int_rgb] * len(sg)
        if not seg:
            return
        m = lines_mesh(np.concatenate(seg))
        m.cell_data["rgb"] = np.array(rgb, np.uint8)
        self._contact_cells = np.array(ids)
        self.pl.add_mesh(m, scalars="rgb", rgb=True, line_width=2.5 * self._px, render_lines_as_tubes=True, name="contacts",
                         reset_camera=False, render=False)

    def _pick_contact(self, x, y):
        a = self.pl.actors.get("contacts")
        if a is None or self._contact_cells is None:
            return -1
        p = vtk.vtkCellPicker()
        p.SetTolerance(0.004)
        p.PickFromListOn()
        p.AddPickList(a)
        return int(self._contact_cells[p.GetCellId()]) if p.Pick(x, y, 0, self.pl.renderer) else -1

    def hover_contact(self, k):
        """Show contact k's distance at its middle (-1 hides it)."""
        if k == self._hover:
            return
        self._hover = k
        self.pl.remove_actor("contact-hover-labels", reset_camera=False, render=False)
        if k >= 0:
            r, x = self.contacts[k], np.asarray(self.structure.xyz, float)
            text = f"{r['distance']:.2f} Å" + (f"  {r['angle']:.0f}°" if r["angle"] else "")
            a = self.pl.add_point_labels(x[list(r["ends"])].mean(0, keepdims=True), [text], name="contact-hover",
                                         font_size=self._pt(int(np.clip(self.height() / 36, 12, 22))), bold=True,
                                         text_color=self.theme["hbond" if r["kind"] == "H-bond" else "contact"], shape=None,
                                         show_points=False, always_visible=True, reset_camera=False, render=False,
                                         pickable=False)
            a.GetMapper().PlaceAllLabelsOn()
        self.pl.render()

    def pick_contact(self, k):
        """A click on contact k: its atoms are selected and contactPicked carries its row."""
        r = self.contacts[k]
        self.select_atoms(r["atoms"])
        self.hover_contact(k)
        self.contactPicked.emit(dict(r))

    # ---- Hirshfeld-surface inputs ----------------------------------------------------------------------------
    def hirshfeld_inputs(self, folder, radius=4.0):
        """Write asu.xyz (the whole molecule) and pack.xyz (the molecules with an atom within `radius` Å of it,
        without the molecule itself) into folder; returns (asu, pack). Disorder: the part of crystal.molecule_part."""
        c = self.crystal
        if c is None:
            raise ValueError("No crystal structure is shown.")
        part = X.molecule_part(c, self.part)
        n = len(X.complete_molecules(c, part)[0].z)
        s, _ = X.cluster(c, radius, part=part)
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / "asu.xyz", folder / "pack.xyz"
        X.write_xyz(Structure(s.z[:n], s.xyz[:n], None, c.source), out[0])
        X.write_xyz(Structure(s.z[n:], s.xyz[n:], None, c.source), out[1])
        return out

    # ---- panel -----------------------------------------------------------------------------------------------
    def _build_crystal_controls(self):
        box = self.crystal_box = QtWidgets.QGroupBox("Crystal", visible=False)
        f = QtWidgets.QFormLayout(box)
        self.x_info = _Lines(wordWrap=True, objectName="hintLabel")
        self.x_show = QtWidgets.QComboBox()
        for k, text in SHOW.items():
            self.x_show.addItem(text, k)
        self.x_n = [QtWidgets.QSpinBox(minimum=1, maximum=6, prefix=f"{a} × ", accessibleName=f"Cells along {a}") for a in "abc"]
        self.x_whole = QtWidgets.QCheckBox("whole molecules")
        n = QtWidgets.QHBoxLayout()
        for w in self.x_n:
            w.setMinimumWidth(80)  # enough for one digit; Qt's own is too wide for three in a small window
            n.addWidget(w)
        self.x_pack = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(self.x_pack)
        v.setContentsMargins(0, 0, 0, 0)
        v.addLayout(n)
        v.addWidget(self.x_whole)
        self.x_radius = DecimalSpinBox(minimum=1.0, maximum=20.0, singleStep=0.5, decimals=1, suffix=" Å", keyboardTracking=False)
        self.x_radius.setToolTip("Molecules with an atom closer than this to the central molecule")
        self.x_part = QtWidgets.QComboBox()
        self.x_part.setToolTip("Disorder: which PART is shown with the ordered atoms (with its share of the molecules).\n"
                               "Other disordered sites then show their most occupied part.")
        self.x_ghosts = QtWidgets.QCheckBox("show the other parts faintly")
        self.x_compare = QtWidgets.QPushButton("Compare parts…")
        self.x_compare.setToolTip("Two parts side by side: how far each atom moves, bonds and angles, and the energy, charges\n"
                                  "and density calculated for each part")
        more = QtWidgets.QWidget()
        h = QtWidgets.QVBoxLayout(more)  # side by side they are wider than the panel of a small window
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.x_ghosts)
        h.addWidget(self.x_compare)
        self.x_prob = QtWidgets.QComboBox()
        for p in PROBABILITIES:
            self.x_prob.addItem(f"{p:.0%} probability", p)
        self.x_prob.addItem("Other", None)
        self.x_prob.setToolTip("Ellipsoid size (style “Displacement ellipsoids”)")
        self.x_prob.setAccessibleName("Ellipsoid probability")
        self.x_pc = QtWidgets.QSpinBox(minimum=1, maximum=99, suffix=" %", keyboardTracking=False,
                                       accessibleName="Ellipsoid probability in per cent")
        self.x_pc.setToolTip("Any probability from 1 to 99 %")
        prob = QtWidgets.QHBoxLayout()
        prob.addWidget(self.x_prob, 1)
        prob.addWidget(self.x_pc)
        self.x_ell = QtWidgets.QComboBox(accessibleName="Ellipsoid style")
        for k, text in ELLIPSOIDS.items():
            self.x_ell.addItem(text, k)
        self.x_ell.setToolTip("The cut-out octant shows an ellipsoid's shape in print, as ORTEP draws it (style “Displacement ellipsoids”)")
        self.x_h = QtWidgets.QCheckBox("hydrogens as small spheres")
        self.x_hb, self.x_sc = QtWidgets.QCheckBox("hydrogen bonds"), QtWidgets.QCheckBox("short contacts")
        self.x_hb.setToolTip("D–H···A with H···A ≤ 2.7 Å and angle ≥ 110°, dashed blue. D and A are N, O or F")
        self.x_sc.setToolTip("Atoms of different molecules closer than the sum of their van der Waals radii, dashed red")
        self.x_codes = QtWidgets.QCheckBox("symmetry codes in labels")
        contacts = QtWidgets.QHBoxLayout()
        contacts.addWidget(self.x_hb)
        contacts.addWidget(self.x_sc)
        f.addRow(self.x_info)
        self.x_rows = {}
        for key, label, w in (("show", "Show", self.x_show), ("pack", "Cells", self.x_pack), ("radius", "Radius", self.x_radius),
                              ("part", "Disorder", self.x_part), ("parts", "", more), ("prob", "Ellipsoids", prob), ("ell", "", self.x_ell),
                              ("h", "", self.x_h),
                              ("contacts", "Contacts", contacts), ("codes", "", self.x_codes)):
            f.addRow(label, w)
            self.x_rows[key] = w
        self.mol_controls.layout().addRow(box)
        self.x_show.currentIndexChanged.connect(lambda i: self.set_crystal_view(self.x_show.itemData(i)))
        for w in self.x_n:
            w.valueChanged.connect(lambda _: self.set_crystal_view(n=[s.value() for s in self.x_n]))
        self.x_whole.toggled.connect(lambda on: self.set_crystal_view(whole=on))
        self.x_radius.valueChanged.connect(lambda r: self.set_crystal_view(radius=r))
        self.x_part.currentIndexChanged.connect(lambda i: self.set_crystal_view(part=([None] + [p for p, _ in X.part_choices(self.crystal)])[i]))
        self.x_ghosts.toggled.connect(self.set_ghosts)
        self.x_compare.clicked.connect(self.comparePartsRequested)
        self.x_prob.currentIndexChanged.connect(self._pick_probability)
        self.x_pc.valueChanged.connect(lambda v: self.set_probability(v / 100))
        self.x_ell.currentIndexChanged.connect(lambda i: self.set_theme(ellipsoids=self.x_ell.itemData(i)))
        shown = lambda _: self.style == "ellipsoids" or self.set_style("ellipsoids")  # these three show in this style only
        self.x_prob.activated.connect(lambda i: self.x_prob.itemData(i) and shown(i))
        self.x_pc.valueChanged.connect(shown)
        self.x_ell.activated.connect(shown)
        self.x_h.toggled.connect(self.set_h_spheres)
        self.x_hb.toggled.connect(self.set_hbonds)
        self.x_sc.toggled.connect(self.set_contacts)
        self.x_codes.toggled.connect(self.set_symmetry_codes)

    def _pick_probability(self, i):
        p = self.x_prob.itemData(i)
        if p:
            self.set_probability(p)
        else:  # "Other": the box beside the list is where the level is typed
            self.x_pc.setFocus()
            self.x_pc.selectAll()

    def _sync_crystal(self):
        c = self.crystal
        self.crystal_box.setVisible(c is not None)
        ws = (self.x_show, *self.x_n, self.x_whole, self.x_radius, self.x_part, self.x_prob, self.x_h, self.x_hb,
              self.x_sc, self.x_codes, self.x_pc, self.x_ell, self.x_ghosts)
        for w in ws:
            w.blockSignals(True)
        self.x_hb.setChecked(self.hbonds_on)
        self.x_sc.setChecked(self.contacts_on)
        if c is not None:
            self.x_info.setText(" · ".join(x for x in (c.spacegroup, f"Z = {c.formula_z}" if c.formula_z else "",
                                                       f"{len(c.z)} atoms in the asymmetric unit") if x) +
                                 (f"\nNon-positive-definite ADPs (cubes in the ellipsoid style): {', '.join(self.npd)}" if self.npd else "") +
                                 "".join(f"\n{t}." for t in (*c.warnings, *c.notes)))
            self.x_show.setCurrentIndex(list(SHOW).index(self.show_mode))
            for w, k in zip(self.x_n, self.pack_n):
                w.setValue(k)
            self.x_whole.setChecked(self.whole)
            self.x_radius.setValue(self.cluster_radius)
            self.x_part.clear()
            choices = X.part_choices(c)
            if self.part is not None and self.part not in dict(choices):  # an older scene: one number for sites that are apart now
                choices.append((self.part, f"PART {self.part}"))
            for p, name in [(None, "all parts"), *choices]:
                self.x_part.addItem(name, p)
            self.x_part.setCurrentIndex(next((k + 1 for k, (p, _) in enumerate(choices) if p == self.part), 0))
            self.x_ghosts.setChecked(self.ghosts)
            self.x_ghosts.setEnabled(self.part is not None and self.show_mode in ("asu", "molecules"))
            self.x_compare.setEnabled(any(len(s) > 1 for s in X.sites(c)))
            self.x_prob.setCurrentIndex(next((i for i, p in enumerate(PROBABILITIES) if abs(p - self.probability) < 5e-3),
                                             len(PROBABILITIES)))  # "Other": the box beside it says which
            self.x_pc.setValue(round(self.probability * 100))
            self.x_ell.setCurrentIndex(max(self.x_ell.findData(self.theme["ellipsoids"]), 0))
            self.x_h.setChecked(self.h_spheres)
            self.x_codes.setChecked(self.sym_codes)
            for key, on in (("pack", self.show_mode in ("cell", "packing")), ("radius", self.show_mode == "cluster"),
                            ("part", bool(X.parts(c))), ("parts", bool(X.parts(c)))):
                w = self.x_rows[key]
                w.setVisible(on)
                if label := self.crystal_box.layout().labelForField(w):
                    label.setVisible(on)
            for w in self.x_n:
                w.setVisible(self.show_mode == "packing")
        for w in ws:
            w.blockSignals(False)
