"""SceneView export and session state: images, clipboard, 3D scene files, state() / restore(). A mixin of SceneView."""
import re
from copy import deepcopy
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk
from PySide6 import QtGui, QtWidgets

from nosgui.cube import ANGSTROM
from nosgui.scene_style import THEME, upgrade

SCENE_FORMATS = {".gltf": "glTF", ".glb": "glTF", ".obj": "Wavefront OBJ", ".wrl": "VRML", ".vrml": "VRML", ".pov": "POV-Ray"}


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
    if not nv or top > nv:
        raise ValueError(f"{Path(path).name} is not a complete surface (.obj) file" + (
            f": a face names vertex {top} of {nv}" if nv else ": it has no vertices"))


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
    def _offscreen(self, publication=False, scale=1, _warm=True):
        """An off-screen plotter showing the same props and camera: exports never disturb the live view, and work
        before the widget has ever been painted (and under Qt's offscreen platform, which has no OpenGL)."""
        p = pv.Plotter(off_screen=True, window_size=(max(self.width(), 200) * scale, max(self.height(), 150) * scale))
        if publication:
            p.set_background("white")
        else:
            bottom, top, _ = self.theme["background"][self.bg]
            p.set_background(bottom, top=top)
        self.look(p, export=True)
        props = self.pl.renderer.GetViewProps()
        for i in range(props.GetNumberOfItems()):
            p.renderer.AddViewProp(props.GetItemAsObject(i))
        p.camera = self.pl.camera.copy()
        if self.ssao:
            p.enable_ssao(radius=0.5 * ANGSTROM, kernel_size=128)
        if self.depth_cue:
            p.enable_eye_dome_lighting()
        # Mesa llvmpipe (Linux): the first off-screen window that draws a new vtkLegendBoxActor (the critical-point
        # legend) comes out black or without the legend; a throw-away window of the same scene takes that frame
        if _warm and any(isinstance(props.GetItemAsObject(i), vtk.vtkLegendBoxActor) for i in range(props.GetNumberOfItems())):
            w = self._offscreen(publication, 1, _warm=False)
            w.render()
            w.close()
        return p

    def image(self, scale=2, transparent=False, publication=False, path=None):
        """The view as an (h, w, 3|4) uint8 array (also written to `path`); `publication`: white background, dark text."""
        dark = publication and self.bg != "light"
        if dark:
            self.set_background("light")
        self._px = int(scale)  # rendered at full size: fonts and lines grow with it instead of staying thin
        self._redraw_all()
        try:
            p = self._offscreen(publication, self._px)
            vector = path is not None and Path(path).suffix.lower() in (".svg", ".pdf", ".eps")
            img = p.screenshot(str(path) if path and not vector else None, transparent_background=transparent, return_img=True)
            if vector:  # VTK (GL2PS) embeds the 3D part as a picture; labels, legends and the scale bar stay text
                p.save_graphic(str(path), title=Path(path).stem)
            p.close()
        finally:
            self._px = 1
            self._redraw_all()
            if dark:
                self.set_background("dark")
        return img

    def _redraw_all(self):
        self._draw_structure()
        for k in self.objs:
            self._draw(k)
        self._style_bars()
        self._update_scale_bar()

    def save_image(self, path, scale=2, transparent=False, publication=False):
        """PNG (or any format pyvista writes; .svg, .pdf, .eps with text kept as text) at `scale` times the view size (1-4)."""
        self.image(scale, transparent, publication, path)

    def copy_image(self, scale=2, publication=False):
        img = np.ascontiguousarray(self.image(scale, False, publication))
        h, w, c = img.shape
        q = QtGui.QImage(img.data, w, h, c * w, QtGui.QImage.Format_RGB888 if c == 3 else QtGui.QImage.Format_RGBA8888).copy()
        QtWidgets.QApplication.clipboard().setImage(q)
        return q

    def export_scene(self, path):
        """The 3D scene as glTF (.gltf/.glb), OBJ (.obj + .mtl), VRML (.wrl) or POV-Ray (.pov)."""
        path = Path(path)
        ext = path.suffix.lower()
        if ext not in SCENE_FORMATS:
            raise ValueError(f"{path.name}: scenes are exported as {', '.join(SCENE_FORMATS)}")
        p = self._offscreen()
        p.render()
        if ext in (".gltf", ".glb"):
            p.export_gltf(str(path))
        elif ext == ".obj":
            p.export_obj(str(path))
        elif ext in (".wrl", ".vrml"):
            p.export_vrml(str(path))
        else:
            e = vtk.vtkPOVExporter()
            e.SetRenderWindow(p.ren_win)
            e.SetFileName(str(path))
            e.Write()
        p.close()

    def _ask_save_image(self):
        """The "Export image…" dialog (toolbar and 3D view menu): size, transparent, publication, clipboard, 3D scene."""
        dlg = ExportDialog(self)
        dlg.open()
        return dlg

    def _ask_export(self):
        filters = ";;".join(f"{n} (*{e})" for e, n in SCENE_FORMATS.items())
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export 3D scene", "scene.glb", filters)
        if path:
            self.export_scene(path)

    # ---- session state ---------------------------------------------------------------------------------------
    def state(self):
        """JSON-ready description of the scene: structure file, objects, display settings, camera and saved views."""
        objs = []
        for k, o in self.objs.items():
            if o["kind"] == "vectors":  # arrows belong to the open table that drew them
                continue
            d = dict(key=k, kind=o["kind"], visible=o["visible"])
            if o["kind"] in ("cube", "surface"):
                d |= dict(path=o["path"], active=o["active"],
                          layers=[{f: list(v) if isinstance(v, tuple) else v for f, v in deepcopy(l).items()} for l in o["layers"]])
                if o["kind"] == "surface":
                    d |= dict(title=o["title"], values=o["mesh"]["values"].tolist() if o["has_values"] else None)
            elif o["kind"] == "framework":
                d |= self._framework_state(o)
            else:
                d |= dict(opacity=o["opacity"], xyz=o["mesh"].points.tolist(), kinds=o["kinds"], labels=o["labels"], nuclear=o["nuclear"],
                          path=o.get("path"), cps=o.get("cps"))
            objs.append(d)
        s = self.structure
        return dict(
            version=2, structure=str(s.source) if s is not None and s.source else None, objects=objs, selected=self.sel,
            theme={k: deepcopy(v) for k, v in self.theme.items() if v != THEME[k]},  # what differs from the defaults
            atoms={str(i): dict(a) for i, a in sorted(self.atom_over.items())},  # single atoms' own look (set_atoms)
            display=dict(style=self.style, labels=self.labels_on, label_mode=self.label_mode, background=self.bg,
                         atom_scale=self.atom_scale, bond_scale=self.bond_scale, colouring=self.colouring,
                         element_colours=dict(self.elem_colours), hydrogens=self.hydrogens, hidden=sorted(self.hidden),
                         selection=list(self.selected), measurements=[m["atoms"] for m in self.meas], clip=self.clip,
                         axes=self.axes_on, scale_bar=self.scale_bar_on, depth_cue=self.depth_cue, ssao=self.ssao,
                         hbonds=self.hbonds_on, contacts=self.contacts_on),
            crystal=None if self.crystal is None else dict(
                mode=self.show_mode, part=self.part, n=list(self.pack_n), whole=self.whole, radius=self.cluster_radius,
                probability=self.probability, h_spheres=self.h_spheres, codes=self.sym_codes),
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
            self.set_crystal_view(x["mode"], x["part"], x["n"], x["whole"], x["radius"], wait=True)
        else:
            self._update_contacts(draw=False)
        for o in d.get("objects", []):
            k = o["key"]
            try:
                if o["kind"] == "cube":
                    self.add_cube(k, o["path"])
                    self.set_layers(k, o["layers"], o.get("active"))
                elif o["kind"] == "surface":
                    self.add_surface(k, o["path"], values=o["values"], title=o["title"])
                    self.set_layers(k, o["layers"], o.get("active"))
                elif o["kind"] == "framework":
                    self._framework_restore(k, o)
                else:
                    self.add_points(k, o["xyz"], o["kinds"], o["labels"], o.get("nuclear", False), o.get("path"), o.get("cps"))
            except (OSError, ValueError):
                missing.append(o.get("path", k))
                continue
            if not o["visible"]:
                self.set_visible(k, False)
        self.style, self.labels_on = v.get("style", self.style), v.get("labels", self.labels_on)
        self.label_mode, self.colouring = v.get("label_mode", "all"), v.get("colouring", "element")
        self.atom_scale, self.bond_scale = v.get("atom_scale", 1.0), v.get("bond_scale", 1.0)
        self.elem_colours, self.hydrogens = dict(v.get("element_colours", {})), v.get("hydrogens", True)
        n = len(self.structure.z) if self.structure is not None else 0
        self.hidden = {i for i in v.get("hidden", []) if i < n}
        self.atom_over = {int(i): dict(a) for i, a in d.get("atoms", {}).items() if 0 <= int(i) < n}
        self.meas = []
        self.set_background(v.get("background", self.bg))  # redraws the structure with all of the above
        for atoms in v.get("measurements", []):
            if max(atoms) < n:
                self.add_measurement(atoms)
        self.select_atoms(v.get("selection", []))
        for name, fn in (("axes", self.set_axes), ("scale_bar", self.set_scale_bar), ("depth_cue", self.set_depth_cue),
                         ("ssao", self.set_ssao)):
            if v.get(name, False) != getattr(self, "axes_on" if name == "axes" else
                                              "scale_bar_on" if name == "scale_bar" else name):
                fn(v.get(name, False))
        clip = v.get("clip")
        self.set_clip(bool(clip), **(clip or {}))
        self.views = dict(d.get("views", {}))
        if d.get("camera"):
            self.set_camera_state(d["camera"])
        self.select(d.get("selected", ""))
        self._check_actions()
        self.undo.clear()  # a restored scene starts without a history
        return missing



IMAGE_FILES_3D = ("PNG image (*.png);;SVG drawing, 3D part as a picture (*.svg);;PDF document, 3D part as a picture (*.pdf);;"
                  "EPS, 3D part as a picture (*.eps)")


class ExportDialog(QtWidgets.QDialog):
    """Picture of the 3D view at 1-4 times its size, on a transparent or a plain white (publication) background, as
    a PNG (or SVG / PDF / EPS) file or on the clipboard; or the 3D scene itself for other programs (glTF, OBJ, ...)."""
    def __init__(self, view):
        super().__init__(view, windowTitle="Export image")
        self.view = view
        self.scale = QtWidgets.QComboBox(accessibleName="Image size")
        for n in range(1, 5):
            self.scale.addItem(f"{n}x  ({view.width() * n} x {view.height() * n} px)", n)
        self.scale.setCurrentIndex(1)
        self.transparent = QtWidgets.QCheckBox("Transparent background (PNG file only)")
        self.publication = QtWidgets.QCheckBox("Publication: plain white background, dark text")
        form = QtWidgets.QFormLayout(self)
        form.addRow("Size", self.scale)
        form.addRow("", self.transparent)
        form.addRow("", self.publication)
        row = QtWidgets.QHBoxLayout()
        for text, fn in (("Save image…", self.save), ("Copy to clipboard", self.copy), ("Export 3D scene…", view._ask_export)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        form.addRow(row)
        self.note = QtWidgets.QLabel(objectName="hintLabel", wordWrap=True)
        form.addRow(self.note)
        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, rejected=self.reject)
        form.addRow(close)

    def save(self, path=None):
        if not path:
            path, kind = QtWidgets.QFileDialog.getSaveFileName(self, "Save image", "view", IMAGE_FILES_3D)
            if path and not Path(path).suffix:
                path += m[1] if (m := re.search(r"\*(\.\w+)", kind)) else ".png"
        if path:
            self.view.save_image(path, self.scale.currentData(), self.transparent.isChecked(), self.publication.isChecked())
            self.note.setText(f"Saved {Path(path).name}.")
        return path

    def copy(self):
        q = self.view.copy_image(self.scale.currentData(), self.publication.isChecked())
        self.note.setText(f"Copied a {q.width()} x {q.height()} px picture.")
        return q
