"""SceneView's proteins and nucleic acids: the cartoon, which atoms are drawn beside it, and the potential on the density
surface as the usual picture of a macromolecule. A mixin of viewer.SceneView; reading and geometry are biomol.py's."""
import numpy as np
import pyvista as pv
import vtk
from PySide6 import QtCore, QtGui, QtWidgets
from vtkmodules.util.numpy_support import numpy_to_vtk

from nosgui import looks, scene_many
from nosgui.scene_many import MANY
from nosgui.scene_undo import step, undoable
from nosgui.structure import Structure, bonds, same_atoms

CARTOONS = {"chain": "By chain", "ss": "Helix, strand, coil", "one": "One colour", "off": "Off"}
ATOMS = {"ligands": "Ligands and ions", "all": "All", "none": "None"}
DITHER = """  if (fract(52.9829189 * fract(dot(floor(gl_FragCoord.xy), vec2(0.06711056, 0.00583715)))) >= share) discard;
"""
EVEN = "//VTK::Color::Impl\n  float share = %.4f;\n" + DITHER
# denser where the surface turns away from the eye, as a thin skin is: its outlines show and the ribbons stay clear
RIM = """//VTK::Light::Impl
  vec3 toEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : normalize(-vertexVC.xyz);
  float share = %.4f;
  if (gl_FrontFacing) share += 0.75 * (1.0 - share) * pow(1.0 - min(abs(dot(normalVCVSOutput, toEye)), 1.0), 3.0);
""" + DITHER


def front_only(actor, opacity):
    """`actor` see-through with only its nearest face shown, whatever lies behind it in the same surface: it is drawn
    opaque, but on that share of the pixels only (the same ones for every layer), and the smoothing of the picture
    blends them. `opacity` is that of a part seen straight on. None: as usual."""
    sp = actor.GetShaderProperty()
    sp.ClearAllFragmentShaderReplacements()
    if opacity is not None:
        actor.prop.opacity = 1.0
        at, code = ("//VTK::Light::Impl", RIM) if actor.prop.lighting else ("//VTK::Color::Impl", EVEN)  # unlit: no normals there
        sp.AddFragmentShaderReplacement(at, True, code % opacity, False)


class Cartoon:
    def _init_cartoon(self):
        self.cartoon, self.cartoon_colour, self.atoms_shown = "chain", "#7fb2dc", "all"
        self._ribbons = self._ribbon_key = self._ribbon_colour = None  # biomol.cartoon() of the structure; what the actor was drawn for
        self._held = []  # (actor, its own mapper) while the camera moves (_turning)
        self._light = {}  # actor's name: (the full mesh, the lighter one, the mapper that draws it)
        self._fronts = {}  # surface actor drawn by front_only -> its opacity

    @property
    def bio(self):
        s = getattr(self, "structure", None)  # the look is set up before there is one
        return s.bio if s is not None else None

    def _init_bio(self, s):
        """A structure is about to be shown: which of its atoms are drawn at first. A crystal draws what was asked for."""
        self._ribbons = None  # the actor of the ones before goes when these are drawn
        self._ribbon_key = self._ribbon_key and "old"
        big = s is not None and self.crystal is None and len(s.z) > MANY
        self.atoms_shown = "ligands" if s is not None and s.bio is not None else "none" if big else "all"
        if big and s.bio is None:
            self.notice.emit("info", f"{len(s.z):,} atoms are not drawn, to keep the view quick: Display › Molecule › Atoms shows them.")

    def _chosen_atoms(self):
        """Mask of the atoms the choice "Atoms" draws; None for all."""
        n = len(self.structure.z)
        if self.atoms_shown == "ligands" and self.bio is not None:
            return self.bio.ligand_atoms
        return np.zeros(n, bool) if self.atoms_shown == "none" else None

    def _find_bonds(self):
        """Other atoms are drawn: their bonds are looked for when something asks for them."""
        self._bonds = self._frag = None

    @property
    def _bonds(self):
        """The bonds among the atoms that can be seen. Found when first needed: a million atoms take seconds, and drawn as
        space-filling balls they need none."""
        if self._bond_list is None:
            s, m = self.structure, None
            if s is not None and len(s.z):
                m = self._chosen_atoms()
            if s is None or not len(s.z) or m is not None and not m.any():
                self._bond_list = np.zeros((0, 2), int)
            elif m is None:
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)  # shortcut: 5 s for 5 million atoms, a thread once that is too long
                try:
                    self._bond_list = bonds(s)
                finally:
                    QtWidgets.QApplication.restoreOverrideCursor()
            else:
                i = np.flatnonzero(m)
                self._bond_list = i[bonds(Structure(s.z[i], s.xyz[i]))]
        return self._bond_list

    @_bonds.setter
    def _bonds(self, b):
        self._bond_list = b

    @undoable("cartoon", "cartoon")
    def set_cartoon(self, by):
        """"chain", "ss" (helix, strand, coil), "one" (cartoon_colour) or "off"."""
        if by not in CARTOONS:
            raise ValueError(f"a cartoon is one of {', '.join(CARTOONS)}, not {by!r}")
        self.cartoon = by
        self._redraw_atoms()

    @undoable("cartoon colour", "cartoon_colour")
    def set_cartoon_colour(self, c):
        self.cartoon_colour = pv.Color(c).hex_rgb
        self._redraw_atoms()

    @undoable("atoms shown", "atoms_shown")
    def set_atoms_shown(self, which):
        """"ligands" (and ions; of a protein or nucleic acid), "all" or "none"."""
        if which not in ATOMS:
            raise ValueError(f"the atoms shown are one of {', '.join(ATOMS)}, not {which!r}")
        # nothing was there to aim the camera at, and the user has not turned it either
        blank = not self.objs and self.bio is None and not self.visible_mask().any() and getattr(self, "framed", True)
        self.atoms_shown = which
        self._find_bonds()
        self._redraw_atoms()
        if blank:
            self.reset_view()
        self._unselect_hidden()

    def _shown_residues(self):
        """Mask of the residues whose ribbon is drawn: all but those whose every atom was hidden."""
        r = self.bio.res
        if not self.hidden:
            return np.ones(len(self.bio.resname), bool)
        seen = np.ones(len(r), bool)
        seen[list(self.hidden)] = False
        return np.bincount(r, seen, len(self.bio.resname)) > 0

    def molecule_shown(self):
        """Something of the molecule is drawn: an atom or a ribbon."""
        return bool(self.visible_mask().any()) or bool(self._ribbon_key)

    def _draw_cartoon(self):
        """The ribbons, drawn anew only when something about them changed: a ribosome's are 1.5 million triangles."""
        on = self.bio is not None and self.cartoon != "off"
        shown = self._shown_residues() if on else None
        colour, key = (self.cartoon, self.cartoon_colour), on and (shown.tobytes(), repr(self._material()))
        if key and key == self._ribbon_key and (a := self.pl.actors.get("cartoon")) is not None:
            if colour != self._ribbon_colour:  # the same ribbons in other colours
                a.mapper.Update()
                a.mapper.dataset["rgb"][:] = self._ribbon_rgb()
                a.mapper.dataset.GetPointData().GetArray("rgb").Modified()
                a.mapper.dataset.Modified()
                self._ribbon_colour = colour
            return
        if self._ribbon_key:  # remove_actor lists every actor of the scene
            self.pl.remove_actor("cartoon", reset_camera=False, render=False)
        self._ribbon_key, self._ribbon_colour = key, colour
        if not on or not shown.any():
            self._ribbon_key = None
            return
        if self._ribbons is None:
            from nosgui import biomol
            self._ribbons = biomol.cartoon(self.structure) or ()
        if not self._ribbons:
            self._ribbon_key = None
            return
        pts, nor, tri, res = self._ribbons
        tri = tri if shown.all() else tri[shown[res[tri[:, 0]]]]
        if not len(tri):
            self._ribbon_key = None
            return
        faces = vtk.vtkCellArray()
        faces.SetData(3, numpy_to_vtk(tri.ravel(), deep=True))  # in 32 bits as they are: half the memory
        m = pv.PolyData()
        m.points = pts
        m.SetPolys(faces)
        m["rgb"] = self._ribbon_rgb()
        m.point_data.active_normals = nor
        look = dict(self._material(), smooth_shading=False)  # it brings its normals: sharp edges, smooth faces
        if self._material() in (looks.MATERIALS["matt"], looks.MATERIALS["soft"]):  # brighter than surfaces: it is seen through one
            look |= dict(ambient=0.35, diffuse=1.0, specular=0.35)
        a = self.pl.add_mesh(m, scalars="rgb", rgb=True, name="cartoon", pickable=False, reset_camera=False, render=False, **look)
        a.prop.interpolation = "Phong"

    def _ribbon_rgb(self):
        from nosgui import biomol
        return biomol.residue_rgb(self.bio, self.cartoon, self.cartoon_colour)[self._ribbons[3]]

    # ---- a surface over the ribbons ----------------------------------------------------------------------------
    def _front(self, name, actor, l):
        """Only the front of a see-through surface: the layer's choice, else wherever a cartoon lies inside it (every
        layer behind the first would cover the ribbons)."""
        op = self._opacity(l)
        want = self.bio is not None if l.get("front") is None else l["front"]
        on = bool(want and op < 1 and l.get("style", "solid") == "solid")
        if on or name in self._fronts:
            front_only(actor, op if on else None)
            self._fronts.pop(name, None)
        if on:
            self._fronts[name] = op
        return on

    def same_place(self, key):
        """Whether cube `key` was made for the structure shown, going by where its heavy atoms lie: the cube of a protein
        has the hydrogens its file lacks, and may lack its waters."""
        a = self.objs[key].get("atoms")
        i = np.flatnonzero(np.asarray(a.z) > 1) if a is not None else []
        if not len(i) or self.structure is None:
            return True
        i = i[:: max(1, len(i) // 300)]
        return bool((same_atoms(Structure(a.z[i], a.xyz[i]), self.structure) >= 0).mean() > 0.8)

    def potential_pair(self):
        """(density, potential): two shown cubes of this protein where the one could colour the other's surface; else None."""
        if self.bio is None:
            return None
        cubes = {kind: [k for k, o in self.objs.items() if o["kind"] == "cube" and o["visible"] and o["preset"] == kind and self.same_place(k)]
                 for kind in ("rho", "esp")}
        rho = [k for k in cubes["rho"] if self.objs[k]["colour_by"] is None]
        return (rho[0], cubes["esp"][0]) if rho and cubes["esp"] else None

    def potential_surface(self, rho, esp):
        """The picture of a protein's potential: the density's 0.002 au surface, a clear skin, red to blue by the
        potential over a round symmetric range, over the cartoon in the Soft look. One undo step."""
        from nosgui.viewer import MAPPED_ISO, nice

        def get():
            return dict(look=self._look_state(), shown={k: o["visible"] for k, o in self.objs.items()})

        def put(s):
            for k, on in s["shown"].items():
                if k in self.objs and self.objs[k]["visible"] != on:
                    self.set_visible(k, on)
            self._put_look(s["look"])
        with step(self, "potential on the surface", get, put):
            self.apply_look("Soft")
            many = self._ribbons and len(self._ribbons[2]) > self.HEAVY / 10  # thin ones: they would blacken a ribosome
            self.set_theme(bar={"place": "bottom"}, render={"outline": True, "outline_width": 0.4 if many else 1.0})  # of ribbons and atoms
            self.set_visible(esp, False)
            by = self.objs[esp]["path"]
            self.edit(rho, colour_by=by, iso=MAPPED_ISO, pm=False, opacity=0.2, outline=False, cmap="bwr", reversed=True, clim=None, symmetric=True)
            a = self.pl.actors.get(f"{rho}:+")
            if a is not None:
                self.edit(rho, clim=[-(top := float(nice(a.mapper.scalar_range[1]))), top])
        self.select(rho)

    # ---- quick while it turns ----------------------------------------------------------------------------------
    HEAVY = 2_000_000  # triangles: above this a surface is drawn coarser while the camera moves

    def _watch_turning(self):
        if self.pl.iren is not None:
            style = self.pl.iren.interactor.GetInteractorStyle()
            still = QtCore.QTimer(self, singleShot=True, interval=200)  # each notch of the wheel is a start and an end
            still.timeout.connect(lambda: self._turning(False))
            style.AddObserver("StartInteractionEvent", lambda *_: (still.stop(), self._turning(True)))
            style.AddObserver("EndInteractionEvent", lambda *_: still.start())

    def _turning(self, on):
        """Heavy surfaces of cubes: cut from the thinned-out grid while the camera moves, in full afterwards; the outlines
        of many ribbons come back when it stands."""
        line = self.pl.actors.get("cartoon-outline")
        if line is not None and len(self._ribbons[2]) > self.HEAVY / 10:
            line.SetVisibility(not on)
        if not on:
            for a, full in self._held:
                a.SetMapper(full)
            if self._held or line is not None:
                self._held = []
                self.pl.render()
            return
        if self._held:
            return
        shown = self.pl.actors
        self._light = {n: k for n, k in self._light.items() if n in shown}

        def hold(n, thin):
            a = shown[n]
            full, kept = a.mapper.dataset, self._light.get(n, (None,) * 3)
            m = kept[1] if kept[0] is full else thin(full)
            if m.n_points:
                old, new = scene_many.lighter(a, m, kept[2])
                self._held.append((a, old))
                self._light[n] = full, m, new
        for n in ("atoms", "bonds"):  # millions of atoms: every n-th while the camera moves, the larger for it
            if n in shown and scene_many.drawn(shown[n]) and shown[n].mapper.dataset.n_points > scene_many.TURNING:
                hold(n, scene_many.thinned)
        for k, o in self.objs.items():
            if o["kind"] != "cube" or not o["visible"] or o["grid"] is o["fine"]:
                continue
            for (i, sign), c in list(o.get("lobes", {}).items()):
                l, n = o.layer(i), f"{k}:{'+' if sign > 0 else '-'}" + (f"#{i}" if i else "")
                by = l and l["colour_by"]
                if n not in shown or l is None or c[3].n_cells < self.HEAVY or by and by not in o["grid"].point_data:
                    continue
                shown[n].mapper.Update()  # its dataset is only current then
                hold(n, lambda _: self._thin_lobe(o, l, sign))

    def _thin_lobe(self, o, l, sign):
        made = (sign * l["iso"], l["colour_by"])
        kept = o.setdefault("thin_lobes", {})
        if kept.get((l["id"], sign), (None,))[0] != made:
            m = self.contoured(o["grid"], made[0])
            if m.n_points and made[1] in m.point_data:
                m["mapped"] = m[made[1]]
                m.set_active_scalars("mapped")
            kept[l["id"], sign] = (made, m)
        return kept[l["id"], sign][1]

    # ---- the panel ---------------------------------------------------------------------------------------------
    def _build_bio_controls(self, form):
        """The rows "Cartoon" and "Atoms" on top of the molecule's; shown for the structures they are for."""
        self.m_cartoon, self.m_atoms = QtWidgets.QComboBox(accessibleName="Cartoon"), QtWidgets.QComboBox(accessibleName="Atoms shown")
        for w, d in ((self.m_cartoon, CARTOONS), (self.m_atoms, ATOMS)):
            for k, text in d.items():
                w.addItem(text, k)
        self.m_cartoon.setToolTip("Ribbons for helices, arrows for strands, tubes between; a plate for every base of RNA and DNA")
        self.m_atoms.setToolTip("Which atoms are drawn. All atoms of a large structure can take a while.")
        self.m_cartoon_colour = QtWidgets.QToolButton(accessibleName="Colour of the cartoon", toolTip="Colour of the cartoon")
        self.m_cartoon_row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(self.m_cartoon_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.m_cartoon, 1)
        h.addWidget(self.m_cartoon_colour)
        form.addRow("Cartoon", self.m_cartoon_row)
        form.addRow("Atoms", self.m_atoms)
        self.m_cartoon.currentIndexChanged.connect(lambda i: self.set_cartoon(self.m_cartoon.itemData(i)))
        self.m_atoms.currentIndexChanged.connect(lambda i: self.set_atoms_shown(self.m_atoms.itemData(i)))
        self.m_cartoon_colour.clicked.connect(self._ask_cartoon_colour)

    def _ask_cartoon_colour(self):
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.cartoon_colour), self, "Colour of the cartoon")
        if q.isValid():
            self.set_cartoon_colour(q.name())

    def _sync_bio(self):
        f, bio, s = self.mol_controls.layout(), self.bio is not None, self.structure
        f.setRowVisible(self.m_cartoon_row, bio)
        f.setRowVisible(self.m_atoms, bio or s is not None and self.crystal is None and len(s.z) > MANY)
        blocks = [QtCore.QSignalBlocker(w) for w in (self.m_cartoon, self.m_atoms)]
        self.m_atoms.model().item(0).setEnabled(bio)
        self.m_colour.model().item(3).setEnabled(bio)
        self.m_cartoon.setCurrentIndex(list(CARTOONS).index(self.cartoon))
        self.m_atoms.setCurrentIndex(list(ATOMS).index(self.atoms_shown))
        self.m_cartoon_colour.setVisible(self.cartoon == "one")
        self.m_cartoon_colour.setStyleSheet(f"background-color: {self.cartoon_colour}")
        del blocks
