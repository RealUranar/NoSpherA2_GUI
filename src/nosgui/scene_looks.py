"""SceneView looks: one-click looks, the renderer state of the live view and of every off-screen copy, outlines,
which faces of a surface are drawn, the colour bars' numbers and units, the legend as a drawing. A mixin of
viewer.SceneView; the data and the plain functions are looks.py's."""
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk
from PySide6 import QtCore, QtWidgets

from nosgui import looks, scene_many
from nosgui.results import start_in
from nosgui.scene_style import load_presets
from nosgui.scene_tools import part_of
from nosgui.scene_undo import step

OUTLINE_MAX = 300_000  # cells: above this a silhouette, found again for every camera move, would slow the view
LEGEND_FILES = "SVG drawing (*.svg);;PDF document (*.pdf)"


def outline_name(name):
    """The actor that outlines actor `name`: "rho:outline:+#1" for "rho:+#1" (still a "+" of layer 1 to part_of, so
    the clip plane cuts it and its layer's redraw removes it), "atoms-outline" for the molecule's."""
    key, sep, part = name.rpartition(":")
    return f"{key}:outline:{part}" if sep else f"{name}-outline"


def closed_side(m):
    """1 for a closed triangle surface whose faces look outwards, -1 for one that looks inwards (the negative lobe of
    a contour), 0 for an open one (a lobe cut by the cube's edge, an NCI patch): that one has no back to leave out."""
    if not m.n_cells or m.n_cells > 5 * OUTLINE_MAX or not m.is_all_triangles or m.n_open_edges:
        return 0
    f = m.faces.reshape(-1, 4)[:, 1:]
    p = m.points - m.points.mean(0)
    return 1 if np.einsum("ij,ij->i", p[f[:, 0]], np.cross(p[f[:, 1]], p[f[:, 2]])).sum() > 0 else -1


class Looks:
    def _init_looks(self):
        self._outlines = {}  # outline actor's name -> its silhouette filter, which needs the camera that renders
        self._bar_src = {}  # scalar bar -> (the lookup table it stands for, its title in atomic units)
        self._render_key, self._soft_told, self._tries = None, False, 5
        r = self.pl.renderer
        r.AddObserver("StartEvent", lambda *_: self._aim(r.GetActiveCamera()))
        self._first = r.AddObserver("EndEvent", self._first_frame)
        self._render_state()

    # ---- looks -----------------------------------------------------------------------------------------------
    looks_folder = None  # where the user's own looks are saved (the window says: scene_panel.LookButton)

    def saved_looks(self):
        """{name: look} of the looks saved in looks_folder; one named like a built-in look is left out."""
        saved = load_presets(self.looks_folder) if self.looks_folder else {}
        return {n: d for n, d in saved.items() if n not in looks.LOOKS}

    def look_names(self):
        """Every look a chooser offers: the built-in ones, then the saved ones."""
        return [*looks.names(), *self.saved_looks()]

    def apply_look(self, look):
        """Put on a look: a name of look_names() or a look dict (one of scene_style.load_presets).
        A look is complete: what it does not say is as in the Default look. One undo step; saved with the scene
        (theme["look"] names it). Returns the name."""
        if isinstance(look, str) and look not in looks.LOOKS and look in (saved := self.saved_looks()):
            look = {**saved[look], "name": look}
        name, d = looks.resolve(look)
        self.apply_preset(d)
        return name

    def scene_key(self):
        """What the scene shows apart from its look, as text: pictures of it in the looks (the Look button's
        thumbnails) are good until this changes."""
        d = self.state()
        d["theme"] = {k: v for k, v in d["theme"].items() if k not in looks.BASE and k != "look"}  # what every look sets
        return json.dumps([d, id(self.structure), self.width(), self.height()], sort_keys=True, default=str)

    def look_thumbnail(self, name, size=(160, 120)):
        """The scene in look `name` as an (h, w, 3) uint8 picture of `size` pixels, rendered off screen; the view,
        its undo history and what is on screen stay as they are."""
        # shortcut: the scene is drawn twice per picture; the Look button makes them one by one and keeps them
        before, muted, quiet = deepcopy(self._look_state()), self._muted, self.pl.suppress_rendering
        self._muted = self.pl.suppress_rendering = True
        self._px = size[0] / max(self.width(), 200)  # text and lines as small as the picture
        try:
            self.apply_look(name)
            p = self._offscreen()
            p.window_size = [int(size[0]), int(size[1])]
            img = p.screenshot(None, return_img=True)
            p.close()
            return img[..., :3]
        finally:
            self._px = 1
            self._put_theme(before["theme"])  # drawn again at full size, also when the look was the same
            self._put_look(before)
            self._muted, self.pl.suppress_rendering = muted, quiet

    # ---- renderer state --------------------------------------------------------------------------------------
    def _bg(self):
        """[bottom, top, text] colours of the background: the look's, else the light or dark one."""
        return self.theme["render"]["background"] or self.theme["background"][self.bg]

    def dark_background(self, on):
        """The menu's Dark 3D background: a background the look brings gives way to it (an undo step)."""
        with step(self, "background", lambda: (self.theme, self.bg), lambda s: (setattr(self, "bg", s[1]), self._put_theme(s[0]))):
            if self.theme["render"]["background"]:
                self.set_theme(render={"background": None})
            self.set_background("dark" if on else "light")

    def _software(self):
        return looks.software_gl(probe=looks.needs_gpu(self.theme))

    def _material(self, name=None):
        """add_mesh keywords of a material (None: the theme's)."""
        return looks.material(self.theme, name, looks.software_gl())

    def _render_state(self, p=None, export=False):
        """The look's renderer state on the live view, or on an off-screen copy p of it (looks.apply_render)."""
        soft, ribbons = self._software(), self.bio is not None and self.cartoon != "off"
        if p is None:
            ao = self.theme["render"]["ao"] and looks.ao_radius(self.pl.renderer.ComputeVisiblePropBounds(), ribbons)
            key = (deepcopy(self.theme["render"]), self.theme["lights"], soft, ao and round(ao, 1))
            if key != self._render_key:  # a new ambient-occlusion pass only for a new look or a scene of another size
                self._render_key = key
                looks.apply_render(self.pl, self.theme, False, soft, ribbons)
        else:
            looks.apply_render(p, self.theme, export, soft, ribbons)
            r = p.renderer  # the outlines are those of the camera that draws: this copy's while it renders
            r.AddObserver("StartEvent", lambda *_: self._aim(r.GetActiveCamera()))
            r.AddObserver("EndEvent", lambda *_: self._aim(self.pl.renderer.GetActiveCamera()))  # and the view's again
        if soft and looks.needs_gpu(self.theme):
            self._tell_software()

    def _tell_software(self):
        if not self._soft_told:
            self._soft_told = True
            self.notice.emit("info", "This computer draws the 3D view in software (Mesa): ambient occlusion and the "
                                     "metallic material are left out, and see-through surfaces get fewer layers.")

    def _first_frame(self, *_):
        """After the first frames on screen the window can say what draws it: software OpenGL gets fewer peels."""
        soft, self._tries = looks.software_gl(self.pl.ren_win), self._tries - 1
        if looks._software is not None or self._tries <= 0:
            self.pl.renderer.RemoveObserver(self._first)
            if soft:
                QtCore.QTimer.singleShot(0, lambda: (self._tell_software(), self._render_state()))

    @property
    def ssao(self):
        return bool(self.theme["render"]["ao"])

    def set_ssao(self, on):
        """Ambient occlusion: contact shadows where atoms and surfaces meet (slower; not on software OpenGL)."""
        self.set_theme(render={"ao": bool(on)})
        self._check_actions()

    # ---- outlines --------------------------------------------------------------------------------------------
    def _aim(self, camera):
        shown = self.pl.actors if self._outlines else {}  # read once: pyvista builds this dict anew every time
        for n in [n for n in self._outlines if n not in shown]:  # went with its object
            del self._outlines[n]
        for s in self._outlines.values():
            if s.GetCamera() is not camera:
                s.SetCamera(camera)

    def _outline(self, name, actor=None):
        """The dark outline of actor `name` (None: taken away): its silhouette for the camera, as lines."""
        oname = outline_name(name)
        if self._outlines.pop(oname, None) is not None and (old := self.pl.actors.get(oname)) is not None:
            self.pl.renderer.RemoveActor(old)
        if actor is None:
            return None
        if scene_many.drawn(actor):
            return None
        actor.mapper.Update()  # pyvista feeds mappers through a pipeline that is only current after a render
        d = actor.mapper.dataset
        if d is None or not d.n_cells or d.n_cells > OUTLINE_MAX and name != "cartoon":  # that one is hidden while it turns (_turning)
            return None
        if d.n_strips:  # tubes: the filter knows polygons only
            d = d.triangulate()
        if name == "cartoon":  # its points are double where faces meet at an edge: to the filter a border, drawn or not
            c = vtk.vtkStaticCleanPolyData()
            c.SetInputData(d)
            c.SetTolerance(0)
            c.Update()
            d = c.GetOutput()
        r, s = self.theme["render"], vtk.vtkPolyDataSilhouette()
        s.SetInputData(d)
        s.SetCamera(self.pl.renderer.GetActiveCamera())
        a = self.pl.add_mesh(s, color=r["outline_colour"], line_width=r["outline_width"] * self._px,  # named below: by
                             lighting=False, pickable=False, reset_camera=False, render=False)  # name, add_mesh lists all actors
        a.name = oname
        a.mapper.SetScalarVisibility(False)  # the lines would take the surface's colours
        self._outlines[oname] = s
        return a

    def _dress_mol(self):
        """After the molecule is drawn: its outline, and ambient occlusion for the size the scene has now."""
        on = self.theme["render"]["outline"]
        for n in ("atoms", "bonds", *(["cartoon"] if self._ribbon_key or "cartoon-outline" in self._outlines else [])):
            self._outline(n, self.pl.actors.get(n) if on else None)
        if self.theme["render"]["ao"]:
            self._render_state()

    def _dress(self, key, name, actor, l):
        """After a surface of layer l is drawn: its outline (the layer's choice, else the look's) and its faces."""
        if not l:  # no layer of its own: drawn as it is
            return
        on = self.theme["render"]["outline"] if l.get("outline") is None else l["outline"]
        o, oname = self.objs[key], outline_name(name)
        a = self._outline(name, actor if on and l.get("style", "solid") == "solid" else None)
        o["actors"].discard(oname)
        if a is not None:
            o["actors"].add(oname)
            self._apply_clip(a, l.get("clip", True))
        self._faces(actor, l)

    def _faces(self, actor, l):
        """Which faces of a surface are drawn. A see-through closed lobe shows its front only (its far side would
        darken it); a clipped one shows its inside, in a lighter shade."""
        clipped = bool(self.clip) and l.get("clip", True)
        cull = 0
        if not self._front(actor.name, actor, l) and not clipped and l.get("style", "solid") == "solid" and self._opacity(l) < 1:
            actor.mapper.Update()
            d = actor.mapper.dataset
            if "side" not in d.field_data:  # found once for a mesh: a drag of the opacity asks again and again
                d.field_data["side"] = [closed_side(d)]
            cull = int(d.field_data["side"][0])
        actor.prop.culling = {1: "back", -1: "front"}.get(cull, "none")
        inside = None
        if clipped:
            inside = actor.prop.copy()
            inside.ambient = min(1.0, inside.ambient + 0.35)
        actor.SetBackfaceProperty(inside)

    def _restyled(self, key, o, l, acts, fields):
        """After layer l's fields were put on its actors in place: what follows from them."""
        for _, a in acts:
            self._faces(a, l)
        shown = self.pl.actors
        for n in o["actors"]:
            if ":outline:" in n and part_of(n)[1] == l["id"] and n in shown:
                shown[n].SetVisibility(l["visible"])
        if fields & {"clim", "symmetric"}:
            self._style_bars()  # the bar's numbers and their format follow the range

    # ---- colour bars -----------------------------------------------------------------------------------------
    def _dress_bar(self, b, bar):
        """Bar b in the display unit theme["bar"] chooses (a copy of its lookup table with the range scaled), its
        numbers with as many decimals as its range needs."""
        lut, title = self._bar_src.get(b, (b.GetLookupTable(), b.GetTitle()))
        f, text = looks.bar_unit(title, bar)
        shown = lut
        if f != 1.0:
            shown = vtk.vtkLookupTable()
            shown.DeepCopy(lut)
            shown.SetRange(*(f * v for v in lut.GetRange()))
        b.SetLookupTable(shown)
        b.SetTitle(text)
        log = shown.GetScale() == 1  # VTK_SCALE_LOG10: decades, two digits each
        b.SetLabelFormat(bar["format"] or ("%-#6.2g" if log else looks.bar_format(*shown.GetRange(), bar["labels"])))

    def legend(self, name=None):
        """What colour bar `name` (None: the one shown first) shows: dict(title, clim, colours (n, 4), log); None
        when there is no bar."""
        b = self.bars.get(name) if name else next(reversed(list(self.bars.values())), None)
        if b is None:
            return None
        lut = b.GetLookupTable()
        return dict(title=b.GetTitle(), clim=tuple(lut.GetRange()), log=lut.GetScale() == 1,
                    colours=np.array([lut.GetTableValue(i) for i in range(lut.GetNumberOfTableValues())]))

    def save_legend(self, path, name=None):
        """Colour bar `name` (None: the first) alone as a true vector drawing (.svg or .pdf), numbers and unit as
        shown. ValueError when no colour bar is shown."""
        d = self.legend(name)
        if d is None:
            raise ValueError("No colour bar is shown: colour a surface by a property first.")
        bar = self.theme["bar"]
        return looks.save_legend(path, d["colours"], d["clim"], d["title"], d["log"], bar["place"] == "bottom",
                                 bar["labels"], bar["format"])

    def _ask_save_legend(self):
        if not self.bars:
            return self.notice.emit("warning", "No colour bar is shown: colour a surface by a property first.")
        path, kind = QtWidgets.QFileDialog.getSaveFileName(self, "Save colour bar", start_in(self, "colour-bar"), LEGEND_FILES)
        if path:
            if not Path(path).suffix:
                path += ".pdf" if "pdf" in kind else ".svg"
            try:
                self.save_legend(path)
            except OSError as e:
                self.notice.emit("warning", f"{Path(path).name} could not be written: {e.strerror or e}. Is it open in another program?")
