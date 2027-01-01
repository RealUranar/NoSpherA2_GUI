"""SceneView export and session state: images, clipboard, 3D scene files, state() / restore(). A mixin of SceneView."""
import re
from copy import deepcopy
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk
from PySide6 import QtGui, QtWidgets

from nosgui import scene_many
from nosgui.cube import ANGSTROM
from nosgui.scene_style import THEME, plain_layers, upgrade

SCENE_FORMATS = {".gltf": "glTF", ".obj": "Wavefront OBJ", ".wrl": "VRML", ".vrml": "VRML", ".pov": "POV-Ray",
                 ".x3d": "X3D"}


def _check_obj(path):
    """Faces that name vertices the file does not have crash VTK's reader (the whole program): refuse them first."""
    nv, top = 0, 0
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(b"v "):
                nv += 1
            elif line.startswith(b"f "):
                for t in line.split()[1:]:
                    try:
                        i = int(t.split(b"/")[0])
                    except ValueError:
                        i = 0
                    if i == 0 or -i > nv:
                        top = max(top, nv + 1)
                    top = max(top, i)
    if not nv or not top or top > nv:
        raise ValueError(f"{Path(path).name} is not a complete surface (.obj) file" + (
            f": a face names vertex {top} of {nv}" if top else ": it has no triangles" if nv else ": it has no vertices"))


def read_obj(path):
    _check_obj(path)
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
    return m.compute_normals(cell_normals=False, auto_orient_normals=False, split_vertices=False)


class Export:
    # ---- pictures --------------------------------------------------------------------------------------------
    def _offscreen(self, publication=False, scale=1, _warm=True, size=None):
        """An off-screen plotter showing the same props and camera: exports never disturb the live view, and work
        before the widget has ever been painted (and under Qt's offscreen platform, which has no OpenGL). `size`:
        its (width, height) in pixels, whatever the view's own."""
        if self._held:  # the view was turned a moment ago
            self._turning(False)
        p = pv.Plotter(off_screen=True, window_size=size or (max(self.width(), 200) * scale, max(self.height(), 150) * scale))
        if publication:
            p.set_background("white")
        else:
            bottom, top, _ = self._bg()
            p.set_background(bottom, top=top)
        props = self.pl.renderer.GetViewProps()
        for i in range(props.GetNumberOfItems()):
            p.renderer.AddViewProp(props.GetItemAsObject(i))
        p.camera = self.pl.camera.copy()
        self._render_state(p, export=True)  # after the props: ambient occlusion takes its radius from their size
        # Mesa llvmpipe (Linux): the first off-screen window that draws a new vtkLegendBoxActor (the critical-point
        # legend) comes out black or without the legend; a throw-away window of the same scene takes that frame
        if _warm and any(isinstance(props.GetItemAsObject(i), vtk.vtkLegendBoxActor) for i in range(props.GetNumberOfItems())):
            w = self._offscreen(publication, 1, _warm=False)
            w.render()
            w.close()
        return p

    def image(self, scale=2, transparent=False, publication=False, path=None, **kw):
        """The view as an (h, w, 3|4) uint8 array (also written to `path`, in the format of its suffix); `publication`:
        white background, dark text. `kw`: what scene_export.render takes (size=(w, h) in pixels, ss, crop, ...)."""
        from nosgui import scene_export as X  # here: Pillow is loaded when a picture is made
        o = dict(size=(round(max(self.width(), 200) * scale), round(max(self.height(), 150) * scale)), publication=publication,
                 background="transparent" if transparent else "white" if publication else "shown") | kw
        im = X.render(self, **o)
        if path is not None:
            X.write(im, path, o.get("dpi", 96))
        return np.asarray(im)

    def _redraw_all(self):
        self._draw_structure()
        for k in self.objs:
            self._draw(k)
        self._style_bars()
        self._update_scale_bar()

    def save_image(self, path, scale=2, transparent=False, publication=False, **kw):
        """A picture file (PNG, TIFF, JPEG, WebP or PDF by the suffix) at `scale` times the view size, or at kw's size."""
        self.image(scale, transparent, publication, path, **kw)

    def copy_image(self, scale=2, publication=False, **kw):
        from nosgui import scene_export as X
        o = dict(size=(round(max(self.width(), 200) * scale), round(max(self.height(), 150) * scale)), publication=publication,
                 background="white" if publication else "shown") | kw
        return X.copy(self, **o)

    def _copy_image(self):
        """The menu's Copy image: says that it worked."""
        q = self.copy_image()
        self.notice.emit("info", f"Copied a {q.width()} x {q.height()} px picture.")

    def export_again(self):
        """Ctrl+Shift+S: the last picture saved from the export dialog once more, with the same settings, under the
        next numbered name; the dialog when none was saved yet."""
        from nosgui import scene_export as X
        last = getattr(self, "_last_export", None)
        if last is None:
            return self._ask_save_image()
        path = X.next_name(last[0])
        try:
            X.save(self, path, **last[1])
        except (OSError, ValueError) as e:
            return self.notice.emit("error", f"The picture was not saved: {e}")
        self.notice.emit("info", f"Saved {path.name} with the settings of the last export.")
        return path

    def export_scene(self, path):
        """The 3D scene as glTF (.gltf), OBJ (.obj + .mtl), VRML (.wrl), X3D (.x3d) or POV-Ray (.pov), in ångström
        (the view itself is in bohr). Labels, legends and the scale bar are 2D: they are not part of the file. OSError
        when it cannot be written."""
        path = Path(path)
        ext = path.suffix.lower()
        if ext not in SCENE_FORMATS:
            raise ValueError(f"{path.name}: scenes are exported as {', '.join(SCENE_FORMATS)}")
        path.open("ab").close()  # VTK writes its files without a word when it cannot
        p = self._offscreen()
        c = p.renderer.GetActors()  # shared with the live view: scaled for the writer, then put back
        actors = [c.GetItemAsObject(i) for i in range(c.GetNumberOfItems())]
        was = [(a.GetScale(), a.GetPosition()) for a in actors]
        many = [(a, a.GetMapper()) for a in actors if scene_many.drawn(a)]
        if (n := sum(m.dataset.n_points for _, m in many)) > 20 * scene_many.MANY:
            p.close()
            if not path.stat().st_size:  # made by the check above; a file that was there stays as it is
                path.unlink()
            raise ValueError(f"{n:,} atoms and bonds are too many for a 3D file: show the cartoon only, or fewer atoms (Display › Molecule › Atoms).")
        fronts = [(a, op) for n, op in self._fronts.items() if (a := self.pl.actors.get(n)) is not None]
        try:
            for a, m in many:  # points for the view's shader: a file needs faces
                solid, mesh = pv.DataSetMapper(), scene_many.solid(a)
                solid.ShallowCopy(m)
                solid.dataset = mesh
                a.SetMapper(solid)
            for a, op in fronts:  # opaque for the view's shader, which no file takes along
                a.prop.opacity = op
            for a, (sc, pos) in zip(actors, was):
                a.SetScale(*(x / ANGSTROM for x in sc))
                a.SetPosition(*(x / ANGSTROM for x in pos))
            p.reset_camera()
            p.render()
            if ext == ".gltf":
                p.export_gltf(str(path))
            elif ext == ".obj":
                p.export_obj(str(path))
            elif ext in (".wrl", ".vrml"):
                p.export_vrml(str(path))
            else:
                e = vtk.vtkX3DExporter() if ext == ".x3d" else vtk.vtkPOVExporter()
                e.SetRenderWindow(p.ren_win)
                e.SetFileName(str(path))
                e.Write()
        finally:
            for a, (sc, pos) in zip(actors, was):
                a.SetScale(*sc)
                a.SetPosition(*pos)
            for a, _ in fronts:
                a.prop.opacity = 1.0
            for a, m in many:
                a.SetMapper(m)
            p.close()
        if not path.stat().st_size:
            path.unlink()
            raise OSError(f"nothing could be written to {path}")

    def _ask_save_image(self):
        """The "Export image" window (toolbar, File and 3D view menu, Ctrl+Alt+S): one per view, not modal."""
        from nosgui.scene_export import ExportDialog
        if getattr(self, "_export_dlg", None) is None:
            self._export_dlg = ExportDialog(self)
        self._export_dlg.show()
        self._export_dlg.raise_()
        return self._export_dlg

    def _ask_animation(self, mode=None, title="", path=None):
        """The "Animation" window: turntable, rock, or (mode: one displacement vector per atom) a vibration, or (path: the
        coordinates in bohr of one structure after another) a reaction."""
        from nosgui.scene_export import AnimationDialog
        dlg = AnimationDialog(self, mode, title, path)
        dlg.show()
        return dlg

    def _ask_export(self):
        """Asks for the file and writes it; returns what the window then says, None when cancelled."""
        from nosgui.scene_export import _ask_file
        if not self.objs and (self.structure is None or not len(self.structure.z)):
            text = "There is nothing in the 3D view to export."
            self.notice.emit("info", text)
            return text
        path = _ask_file(self, "Export 3D scene", "scene.gltf", SCENE_FORMATS)
        if not path:
            return None
        try:
            self.export_scene(path)
            kind, text = "info", f"Saved {Path(path).name}."
        except (OSError, ValueError) as e:
            kind, text = "error", f"The 3D scene was not saved: {e}"
        self.notice.emit(kind, text)
        return text

    # ---- session state ---------------------------------------------------------------------------------------
    def state(self):
        """JSON-ready description of the scene: structure file, objects, display settings, camera and saved views."""
        objs = []
        for k, o in self.objs.items():
            if o["kind"] in ("vectors", "electrons"):  # they belong to the open table that drew them
                continue
            d = dict(key=k, kind=o["kind"], visible=o["visible"])
            if o["kind"] in ("cube", "surface"):
                d |= dict(path=o["path"], active=o["active"], layers=plain_layers(o["layers"]), drawn=o["drawn"] and plain_layers(o["drawn"]))
                if o["kind"] == "surface":
                    d |= dict(title=o["title"], values=o["mesh"].cell_data["values"].tolist() if o["has_values"] else None)
            elif o["kind"] == "framework":
                d |= self._framework_state(o)
            else:
                d |= dict(opacity=o["opacity"], xyz=o["mesh"].points.tolist(), kinds=o["kinds"], labels=o["labels"], nuclear=o["nuclear"],
                          path=o.get("path"), cps=o.get("cps"), paths=o["paths"])
            objs.append(d)
        s = self.structure
        return dict(
            version=2, structure=str(s.source) if s is not None and s.source else None, objects=objs, selected=self.sel,
            **({"geometry": dict(z=np.asarray(s.z).tolist(), xyz=s.xyz.tolist())} if s is not None and s.picked else {}),
            theme={k: deepcopy(v) for k, v in self.theme.items() if v != THEME[k]},  # what differs from the defaults
            atoms={str(i): dict(a) for i, a in sorted(self.atom_over.items())},  # single atoms' own look (set_atoms)
            display=dict(style=self.style, labels=self.labels_on, label_mode=self.label_mode, background=self.bg,
                         atom_scale=self.atom_scale, bond_scale=self.bond_scale, colouring=self.colouring,
                         element_colours=dict(self.elem_colours), hydrogens=self.hydrogens, hidden=sorted(self.hidden),
                         selection=list(self.selected), measurements=[m["atoms"] for m in self.meas], clip=self.clip,
                         axes=self.axes_on, scale_bar=self.scale_bar_on,
                         hbonds=self.hbonds_on, contacts=self.contacts_on, **({} if self.cell_on else {"cell": False}),
                         **({"atoms_shown": self.atoms_shown} if self.atoms_shown != "all" or self.bio is not None else {}),
                         **({"cartoon": self.cartoon, "cartoon_colour": self.cartoon_colour} if self.bio is not None else {})),  # the cell: only when hidden
            crystal=None if self.crystal is None else dict(
                mode=self.show_mode, part=self.part, n=list(self.pack_n), whole=self.whole, radius=self.cluster_radius,
                probability=self.probability, h_spheres=self.h_spheres, codes=self.sym_codes, ghosts=self.ghosts),
            camera=self.camera_state(), views=dict(self.views))

    def restore(self, d):
        """Rebuild the scene from state() (of this or an earlier version). Returns the files that could not be shown
        (moved or deleted)."""
        from nosgui.structure import load_structure
        d, missing = upgrade(d), []
        for k in list(self.objs):
            self.remove(k)
        self.theme.clear()  # in place: the scene objects read from this dict
        self.theme.update(deepcopy(THEME))
        self.set_theme(**{k: v for k, v in d.get("theme", {}).items() if k in THEME})  # a newer program's entries: left out
        src = d.get("structure")
        cur = self.structure.source if self.structure is not None else None
        if src and (cur is None or Path(cur) != Path(src)):
            try:
                self.set_structure(load_structure(src))
            except (OSError, ValueError, KeyError):
                missing.append(src)
        v = d.get("display", {})
        self.hbonds_on, self.contacts_on = v.get("hbonds", False), v.get("contacts", False)
        if (x := d.get("crystal")) and self.crystal is not None:  # before anything that counts atoms
            self.probability, self.h_spheres, self.sym_codes = x["probability"], x["h_spheres"], x["codes"]
            self.ghosts = x.get("ghosts", False)
            self._reset_atoms_state()  # nothing of the scene before is carried over
            self.set_crystal_view(x["mode"], x["part"], x["n"], x["whole"], x["radius"], wait=True)
        else:
            self._update_contacts(draw=False)
        for o in d.get("objects", []):
            k = o["key"]
            try:
                if o["kind"] == "cube":
                    self.add_cube(k, o["path"])
                    self.set_layers(k, o["layers"], o.get("active"))
                    self.objs[k]["drawn"] = o.get("drawn")  # None (an older scene): carry_layers then keeps every layer
                elif o["kind"] == "surface":
                    self.add_surface(k, o["path"], values=o["values"], title=o["title"])
                    self.set_layers(k, o["layers"], o.get("active"))
                    self.objs[k]["drawn"] = o.get("drawn")
                elif o["kind"] == "framework":
                    self._framework_restore(k, o)
                else:
                    self.add_points(k, o["xyz"], o["kinds"], o["labels"], o.get("nuclear", False), o.get("path"), o.get("cps"),
                                    o.get("paths", True))
            except (OSError, ValueError):
                missing.append(o.get("path", k))
                continue
            if not o["visible"]:
                self.set_visible(k, False)
        self.style, self.labels_on = v.get("style", self.style), v.get("labels", self.labels_on)
        self.label_mode, self.colouring = v.get("label_mode", "all"), v.get("colouring", "element")
        self.atom_scale, self.bond_scale = v.get("atom_scale", 1.0), v.get("bond_scale", 1.0)
        self.elem_colours, self.hydrogens = dict(v.get("element_colours", {})), v.get("hydrogens", True)
        self.cell_on = v.get("cell", True)
        self.cartoon, self.cartoon_colour = v.get("cartoon", "chain"), v.get("cartoon_colour", self.cartoon_colour)
        if (shown := v.get("atoms_shown", "all" if self.bio is None else self.atoms_shown)) != self.atoms_shown:
            self.atoms_shown = shown
            self._find_bonds()
        n = len(self.structure.z) if self.structure is not None else 0
        self.hidden = {i for i in v.get("hidden", []) if i < n}
        self.atom_over = {int(i): dict(a) for i, a in d.get("atoms", {}).items() if 0 <= int(i) < n}
        self.meas = []
        self.measurementsChanged.emit()  # the panel's list: a scene without measurements empties it
        self.set_background(v.get("background", self.bg))  # redraws the structure with all of the above
        for atoms in v.get("measurements", []):
            if max(atoms) < n:
                self.add_measurement(atoms)
        self.select_atoms(v.get("selection", []))
        for name, fn in (("axes", self.set_axes), ("scale_bar", self.set_scale_bar)):
            if v.get(name, False) != getattr(self, name + "_on"):
                fn(v.get(name, False))
        if v.get("ssao") and not self.ssao:  # a scene from before looks: ambient occlusion was a display setting.
            self.set_ssao(True)  # Its "depth_cue" (eye-dome lighting) is gone: such a scene opens without it
        clip = v.get("clip")
        self.set_clip(bool(clip), **(clip or {}))
        self.views = dict(d.get("views", {}))
        if d.get("camera"):
            self.set_camera_state(d["camera"])
        self.select(d.get("selected", ""))
        self._check_actions()
        self.undo.clear()  # a restored scene starts without a history
        return missing
