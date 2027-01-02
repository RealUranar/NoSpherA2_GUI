"""The mouse of the molecule builder, after Avogadro's tools: a stroke that starts on an atom draws (mode "build" of the
SceneView) or moves it (mode "move"); any other one is left to the view, which turns, shifts and zooms as ever. Nothing
changes before the button is let go: what would come is drawn as a ghost."""
import numpy as np
import pyvista as pv
from PySide6 import QtCore, QtWidgets

from nosgui import build as B
from nosgui.cube import ANGSTROM
from nosgui.structure import BY_Z, UNKNOWN

CLICK, NEAR = 3, 7  # pixels: a press that moves no farther is a click; how close to a bond or a small atom counts as on it
ATOM = 0.3  # of a ghost: bohr, and a share of the covalent radius
Ev = QtCore.QEvent


class Hand(QtCore.QObject):
    def __init__(self, builder):
        super().__init__(builder)
        self.b, self.v = builder, builder.view
        self.drag = None  # the stroke: atom, start, button, whether it has moved, the molecule it makes
        self.bond = None  # the bond pressed: a click on it is told from a turn of the view by the view itself (Builder.click)
        self.over = None  # the atom or bond lit under the mouse
        self.v.pl.installEventFilter(self)  # the last one installed is asked first
        self.v.right_click = self.right_click

    # ---- the picture and the molecule ----------------------------------------------------------------------------
    def _matrix(self):
        pl = self.v.pl
        m = pl.camera.GetCompositeProjectionTransformMatrix(pl.width() / max(pl.height(), 1), -1, 1)
        return np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])

    def axes(self):
        """The directions right, up and towards the viewer (rows)."""
        c = self.v.pl.camera
        d = np.array(c.GetDirectionOfProjection())
        up = np.array(c.GetViewUp())
        right = np.cross(d, up)
        right /= np.linalg.norm(right)
        return np.array([right, np.cross(right, d), -d])

    def pixels(self, x):
        """(n,3) points (bohr) as x, y in the widget and depth; infinite behind the camera."""
        p = np.c_[np.asarray(x, float).reshape(-1, 3), np.ones(len(x))] @ self._matrix().T
        p = np.where(p[:, 3:] > 0, p[:, :3], np.inf) / np.where(p[:, 3:] > 0, p[:, 3:], 1)  # behind the camera: nowhere
        return np.c_[(p[:, 0] + 1) / 2 * self.v.pl.width(), (1 - p[:, 1]) / 2 * self.v.pl.height(), p[:, 2]]

    def point(self, q, like):
        """The point (bohr) under q of the widget, as deep as the point `like`."""
        p = np.linalg.inv(self._matrix()) @ [2 * q.x() / self.v.pl.width() - 1, 1 - 2 * q.y() / self.v.pl.height(), self.pixels([like])[0, 2], 1]
        return p[:3] / p[3]

    def hit(self, q, but=()):
        """(atom,), (atom, atom) of a bond or () at q of the widget: the nearest atom drawn there, else a bond, else an atom
        close by."""
        mol = self.b.mol
        if not mol.z:
            return ()
        x, q = np.array(mol.xyz), np.array([q.x(), q.y()], float)
        p = self.pixels(x)
        seen = np.isfinite(p).all(1)
        p[~seen] = 0
        r = np.linalg.norm(self.pixels(x + self.v.atom_r[:, None] * self.axes()[0])[:, :2] - p[:, :2], axis=1)
        r = np.where(seen & np.isfinite(r), r, 0)
        d = np.where(seen, np.linalg.norm(p[:, :2] - q, axis=1), np.inf)
        d[[*but, *np.flatnonzero(~self.v.visible_mask())]] = np.inf
        if (on := np.flatnonzero(d <= r)).size:
            return (int(on[np.argmin(p[on, 2])]),)
        if mol.bonds and not but:
            i, j = np.array([b[:2] for b in mol.bonds]).T
            a, w = p[i, :2], p[j, :2] - p[i, :2]
            t = np.clip(((q - a) * w).sum(1) / np.maximum((w * w).sum(1), 1e-9), 0, 1)
            far = np.linalg.norm(a + t[:, None] * w - q, axis=1)
            far[~np.isfinite(d[i]) | ~np.isfinite(d[j])] = np.inf
            k = int(far.argmin())
            if far[k] <= NEAR:
                return int(i[k]), int(j[k])
        k = int(d.argmin())
        return (k,) if d[k] <= r[k] + NEAR else ()

    # ---- the mouse -----------------------------------------------------------------------------------------------
    def eventFilter(self, obj, e):
        t = e.type()
        if t not in (Ev.MouseButtonPress, Ev.MouseButtonDblClick, Ev.MouseMove, Ev.MouseButtonRelease, Ev.Leave):
            return False
        v = self.v
        if v.mode not in ("build", "move") or not self.b.active():
            self.cancel()
            return False
        if t == Ev.Leave:
            self.light(())
            return False
        q = e.position().toPoint()
        if t == Ev.MouseMove:
            if self.drag is None:
                if e.buttons() == QtCore.Qt.NoButton:
                    hit = self.hit(q)
                    self.light(hit if v.mode == "build" else hit[:1] if len(hit) == 1 else ())
                return False
            self.stroke(q)
            return True
        if t == Ev.MouseButtonRelease:
            if self.drag is None or e.button() != self.drag["button"]:
                return self.drag is not None
            self.stroke(q)
            d, self.drag = self.drag, None
            self.ghost()
            if not d["moved"]:
                v.click_atom(d["atom"])
            elif d["mol"] is not None:
                self.b.drawn_by_hand(d["mol"], d["text"], d["joined"])
            return True
        if self.drag is not None:  # a second button during a stroke
            return True
        self.bond = None
        keys, button = e.modifiers(), e.button()
        move = v.mode == "move"
        if button not in ((QtCore.Qt.LeftButton, QtCore.Qt.RightButton) if move else (QtCore.Qt.LeftButton,)) \
                or e.buttons() != button or keys & (QtCore.Qt.AltModifier | QtCore.Qt.ControlModifier) or keys & QtCore.Qt.ShiftModifier and not move:
            return False
        hit = self.hit(q)
        if len(hit) != 1:
            self.bond = hit if len(hit) == 2 and not move else None
            return t == Ev.MouseButtonDblClick and not hit and not move  # the first click placed something here already
        self.light(())
        i, mol = hit[0], self.b.mol
        atoms = v.fragment_of(i) if keys & QtCore.Qt.ShiftModifier else v.selected if i in v.selected else [i]
        if button == QtCore.Qt.RightButton and len(atoms) == 1:
            atoms = v.fragment_of(i)
        self.drag = dict(atom=i, start=q, button=button, moved=False, mol=None, text="", joined=None, atoms=B.with_hydrogens(mol, atoms))
        v.framed = False
        v.setFocus()
        return True

    def stroke(self, q):
        """The mouse of a stroke is at q: what it would make, shown."""
        d, mol, v = self.drag, self.b.mol, self.v
        if not d["moved"] and (q - d["start"]).manhattanLength() <= CLICK:
            return
        d.update(moved=True, mol=None, joined=None)
        x, i = np.array(mol.xyz), d["atom"]
        if v.mode == "move":
            at = d["atoms"]
            if d["button"] == QtCore.Qt.RightButton:
                way, axes = q - d["start"], self.axes()
                axis = way.x() * axes[1] + way.y() * axes[0]
                d.update(mol=B.turn(mol, at, axis, np.hypot(way.x(), way.y()) / 100), text="turn atoms")
            else:
                x[at] += self.point(q, x[i]) - self.point(d["start"], x[i])
                d.update(mol=B.at(mol, x), text="move atoms")
            self.ghost(d["mol"], at)
            links = [b for b in mol.around(i) if b not in at]
            return self.b.say(", ".join(f"{B.measure(d['mol'], (i, j)):.2f} Å" for j in links[:3]))
        i, keep = B.base(mol, i), self.b.fill.isChecked()
        hit = self.hit(q, but=[i, *(j for j in mol.around(i) if B.base(mol, j) == i)])
        j = B.base(mol, hit[0]) if hit else None
        if j is not None and j != i:
            now = mol.around(i).get(j)
            try:
                new = B.join(mol, i, j, keep) if now is None else B.cycle(mol, i, j, keep)
            except ValueError as e:
                self.ghost()
                return self.b.say(str(e))
            d.update(mol=new, text="bond", joined=(i, j))
            self.ghost(mol, (i, j), [(i, j)])
            return self.b.say(f"Bond of {B.measure(mol, (i, j)):.2f} Å")
        way = self.point(q, x[i]) - x[i]
        if hit or np.linalg.norm(way) < 1.2 * v.atom_r[i]:  # back where it started: nothing
            self.ghost()
            return self.b.say("")
        try:
            new = B.grow(mol, i, self.b.what, way, keep, self.axes())
        except ValueError as e:
            self.ghost()
            return self.b.say(str(e))
        if new is mol:
            self.ghost()
            return self.b.say("")
        d.update(mol=new, text=f"draw {self.b.what_name()}")
        old, hydrogen = set(mol.xyz), self.b.what == "H"  # the start atom's own, set anew, would only clutter the picture
        added = [k for k, p in enumerate(new.xyz) if p not in old and (hydrogen or new.xyz[B.base(new, k)] != mol.xyz[i])]
        self.ghost(new, added)
        far = [np.linalg.norm(np.subtract(new.xyz[k], mol.xyz[i])) / ANGSTROM for k in added if hydrogen or new.z[k] != 1]
        self.b.say(f"{self.b.what_name()}, {min(far):.2f} Å" if far else "")

    def right_click(self, q):
        """A right-click in the view: in the drawing mode it deletes the atom or the bond there. False: the menu opens."""
        if self.v.mode != "build" or not self.b.active() or not (hit := self.hit(q)):
            return False
        self.light(())
        self.b.erase(hit)
        return True

    def cancel(self):
        """Ends a stroke without a change; what is lit goes out."""
        if self.drag is not None:
            self.drag = None
            self.ghost()
            self.b.say("")
        self.light(())

    # ---- what is shown -------------------------------------------------------------------------------------------
    def light(self, hit):
        """The atom or bond a click would change."""
        if hit == (self.over or ()):
            return
        self.over = hit
        self.ghost(self.b.mol if hit else None, hit, [hit] if len(hit) == 2 else [], "hover")

    def ghost(self, mol=None, atoms=(), bonds=None, name="ghost"):
        """`atoms` of mol and their bonds (or only `bonds`), see-through; None: nothing."""
        pl = self.v.pl
        had = name in pl.actors
        pl.remove_actor(name, reset_camera=False, render=False)
        if mol is not None and len(atoms):
            x, on = np.array(mol.xyz), set(atoms)
            lit = self.v.theme["select"] if name == "hover" else None
            bonds = [(i, j) for i, j, _ in mol.bonds if i in on or j in on] if bonds is None else bonds
            rgb = lambda c: np.array(pv.Color(c).int_rgb, np.uint8)
            m = pv.MultiBlock()
            if not (name == "hover" and bonds):
                p = pv.PolyData(x[list(atoms)])
                p["r"] = [(self.v.atom_r[i] + 0.15 if lit else ATOM + 0.35 * B._radius(mol.z[i])) for i in atoms]
                p["rgb"] = np.array([rgb(lit or BY_Z.get(mol.z[i], UNKNOWN)[1]) for i in atoms])
                m.append(p.glyph(scale="r", orient=False, geom=pv.Sphere(radius=1, theta_resolution=16, phi_resolution=16)))
            for i, j in bonds:
                t = pv.Tube(pointa=x[i], pointb=x[j], radius=(0.2 if lit else 0.13) * ANGSTROM, n_sides=12)
                t["rgb"] = np.tile(rgb(lit or self.v.theme["select"]), (t.n_points, 1))
                m.append(t)
            if (mesh := m.combine().extract_surface(algorithm=None) if len(m) else None) is not None:
                pl.add_mesh(mesh, scalars="rgb", rgb=True, opacity=0.45 if lit else 0.6, name=name, pickable=False, reset_camera=False, render=False)
                had = True
        if had:
            pl.render()
