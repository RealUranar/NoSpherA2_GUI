"""The main window's glue around the 3D scene: structures, cubes and surfaces read off the GUI thread, the scene kept
per structure between sessions, crystal contacts and Hirshfeld inputs, atoms picked for a task, DUSK's molecule."""
import json, time
import numpy as np
import shiboken6
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui.app_results import face_values, surface_values
from nosgui.crystal import cartesian, complete_molecules, molecule_part, part_choices, site_labels, sites
from nosgui.dusk import free_xyz, xyz_text
from nosgui.project import Call
from nosgui.results import start_in
from nosgui.structure import Structure, load_structure, same_atoms
from nosgui.workflow import BUSY, ext_ok, required, sourced, visible

ASYNC_BYTES = 3_000_000  # bigger cubes and surfaces are read in a thread (a 60 MB 162^3 text cube: 0.7 s)
SCENES = 12  # structures whose scene (camera, objects, display) is remembered


def read_with_crystal(path, dll):
    s = load_structure(path, dll)
    if s.bio is not None:
        from nosgui import biomol
        biomol.cartoon(s)  # kept with it: the longest part of showing it, done here on the reading thread
    from nosgui.scene_crystal import read_cif_crystal  # pyvista: only once the 3D view is wanted
    return s, read_cif_crystal(s)


class SceneGlue:
    """Mixin of main.Main."""

    def _init_glue(self):
        self.labelled, self._made, self._meshes, self._contacts_tab = None, set(), {}, None  # labelled: the crystal or structure of the file shown
        self._potential = None  # the (density, potential) last offered to be drawn as one surface
        self._coloured = self._marked = None  # (table, its molecule's file, values, title, sequential) of the atom colours; (table, file, atoms) of the marks
        self._late = {}  # "marks", "arrows" -> what a table asked for while its molecule's file was being read
        self._calls, self._handing, self._reads = [], False, {}  # _reads: file -> the output it is being read for
        self._opening = set()  # files the user opened that join "Open recent" once they could be read
        self._offered = None  # the panel the "files" banner was last made for
        self._own = {}  # _own_key of a structure file -> its atoms, the error, or None while it is read
        self.owner = {}  # scene key -> the structure file its output belongs to
        self.reading, self._pending = None, []  # the structure file being read; outputs of it waiting to be drawn

    @property
    def file_labels(self):
        """The labels of the atoms of the file shown. Put together when asked for: a virus has millions."""
        return self.labelled.labels if self.labelled is not None else []

    def _glue_scene(self):
        sc = self.scene
        sc.notice.connect(self._notice)
        sc.atomClicked.connect(self._atom_clicked)
        sc.bond_wanted = lambda: getattr(self.picking, "guide", None) is not None and self.picking.guide.kind in ("turn", "stretch")
        sc.bondPicked.connect(self._bond_picked)
        sc.crystalChanged.connect(self._view_changed)
        sc.atomSelectionChanged.connect(self._selection_changed)
        sc.atomSelectionChanged.connect(lambda _: self._dusk_offer())
        # a click into empty space, Select none; not another crystal view without the selected atoms (its halo is empty by then)
        sc.atomSelectionChanged.connect(lambda sel: sel or not sc.halo or self._unmark())
        sc.valuesDropped.connect(self._values_dropped)
        sc.pointPicked.connect(self.point_picked)
        sc.contactsChanged.connect(self._fill_contacts)

    def _notice(self, kind, text):
        """The 3D view's messages: problems in the banner, information quietly in the status bar."""
        if kind == "info":
            return self.statusBar().showMessage(text, 20000)
        self.banner.say(text, kind, tag="scene")

    # ---- structures ------------------------------------------------------------------------------------------
    def load_structure(self, path):
        """Reads the structure (and a CIF's crystal) in a thread (a .gbw goes through the library) and shows it."""
        path = Path(path)
        self.statusBar().showMessage(f"Reading {path.name}…")
        self._loading = self.reading = path
        stamp = self._own_key(path)
        self._call = Call(lambda: read_with_crystal(path, self.dll), lambda r, e: self._structure_read(path, r, e, stamp), self)

    def _structure_read(self, path, r, e, stamp=None):
        self.statusBar().clearMessage()
        if e is None:
            self._opened(path)
        if path != self._loading:  # a later file was asked for meanwhile
            return
        self.reading, pending, self._pending = None, self._pending, []
        self._own[self._own_key(path)] = r[0] if e is None else e
        if e is not None or not len(r[0].z):  # what was opened with it belongs to the structure that stays
            for o in pending:
                if o.pop("opened", False):
                    o["structure"] = self.shown_structure()
                self.display(o)  # first: why the structure is missing stays in the banner
        if e is not None:
            self._task_hints()
            say = f"Could not read {path.name}: {e}"
            if self.banner.tag == "job" and not self.banner.isHidden():  # why a run failed stays
                self.statusBar().showMessage(say, 20000)
            else:
                self.banner.say(say, "error", tag="file")
            if (p := self.current_panel()) is not None:  # its slot says so too
                p._changed()
            return
        s, crystal = r
        if not len(s.z):
            return self.banner.say(f"{path.name} holds no atoms, so the 3D view keeps what it shows.", "warning", tag="file")
        self.banner.clear("scene")  # both spoke of the structure shown until now
        self.banner.clear("table")
        if str(path) == self._done_for:  # the molecule of the job that ended meanwhile
            self.banner.clear("done")
        self.banner.clear("potential")
        self._potential = None
        self._stamp = stamp
        self.save_scene()
        self.labelled = crystal if crystal is not None else s
        self.scene.set_structure(s, crystal)
        hidden = self._drop_foreign()
        self._show_scene()
        self.tree.set_structure(path, len(s.z))
        self._reveal(self.project_dock)
        self.settings.setValue("last_structure", str(path))
        for p in self.panels.values():
            self._atom_labels(p)
        self._view_changed()
        if crystal is not None and crystal.notes:
            self.statusBar().showMessage(f"{path.name}: {'. '.join(crystal.notes)}.", 20000)
        if s.bio is not None and s.bio.notes:
            self.statusBar().showMessage(f"{path.name}: {'. '.join(s.bio.notes)}. {hidden}", 20000)
        if self.picking:
            self._pick_prompt()
        elif crystal is not None and crystal.warnings:
            self.banner.say(f"{path.name}: {'. '.join(crystal.warnings)}.", "warning", tag="scene")
        self.restore_scene(path)
        for o in pending:
            self.display(o)
        self._offer_potential()
        self.structureLoaded.emit(str(path))

    def _opened(self, path):
        if str(path) in self._opening:
            self._opening.discard(str(path))
            self._remember("recent_files", {"title": "Opened file", "path": str(path), "time": time.time()})

    def _drop_foreign(self):
        """A new structure: results of other structures leave the view (unticked); its own saved scene comes back
        with it (restore_scene), theirs with theirs. Returns what the status bar says of it."""
        cur, paths = self.shown_structure(), {k: p.removesuffix("#cp") for p, k in self.keys.items()}
        gone = [k for k in self.scene.keys() if self.owner.get(k, cur) != cur]
        if self.scene.bio is not None:  # a protein read after its density: the two belong together
            stay = {k for k in gone if self.scene.objs[k]["kind"] == "cube" and self.scene.fits(k)
                    and (self.scene.objs[k]["natoms"] or Path(self.owner[k]).suffix.lower() in (".cube", ".cubeb"))}
            self.owner.update(dict.fromkeys(stay, cur))
            gone = [k for k in gone if k not in stay]
        for k in gone:
            self.scene.remove(k)
            if k in paths:
                self.tree.set_checked(paths[k], False)
        self.banner.clear("foreign")
        if not gone:
            return ""
        say = (f"Results of another structure were hidden ({', '.join(gone)}); they come back "
               "with their structure, or tick them in the Project tree.")
        self.statusBar().showMessage(say, 15000)
        return say

    def _offer_potential(self):
        """A protein's density and potential are both shown: the banner offers the picture they are usually wanted for,
        once for each pair."""
        pair = self.scene.potential_pair()
        if pair is None:
            self.banner.clear("potential")
        was, self._potential = self._potential, pair
        if pair is None or pair == was:
            return

        def draw():
            self.banner.clear("potential")
            if self.scene.potential_pair() != pair:  # one of them went meanwhile
                return
            self.scene.potential_surface(*pair)
            self._list_shown(pair[1], False)
        self.banner.say("The density and the electrostatic potential of this structure are both shown.", "info",
                        "Colour the surface by the potential", draw, "potential")

    def _view_changed(self):
        """Another structure, or another part or packing of the crystal, is shown."""
        self._dusk_offer()
        self._task_hints()
        self._recolour(quiet=True)
        if self._marked and not self.picking:  # the row is still selected: its atoms are lit again where they are now
            self._mark_table(*self._marked, quiet=True)
        self._mark_picked()

    # ---- atoms of a task -------------------------------------------------------------------------------------
    def _own_key(self, path):
        path = Path(path).resolve()
        return path, path.stat().st_mtime_ns if path.is_file() else 0, self.dll  # a .gbw is read by the library

    def _own_atoms(self, path):
        """The atoms of a task's structure file: Structure, the error reading it gave, or None while a thread reads it
        (the labels follow when it is done)."""
        key = self._own_key(path)
        if key not in self._own:
            self._own[key] = None

            def read(s, e):
                self._own[key] = s if e is None else e
                self._task_hints()
                self._recolour()
                late, self._late = self._late, {}
                for again in late.values():
                    again()
                self._mark_picked()
                if (p := self.current_panel()) is not None:  # its warning about two different molecules
                    p._changed()
            Call(lambda: load_structure(path, self.dll), read, self)
        return self._own[key]

    def _atom_labels(self, p):
        """A task's atom fields speak of its own structure, with the labels the 3D view gives those atoms; without a
        structure of its own that can be read, of the one shown."""
        if self.scene is None or not any("atoms" in (o["type"], *(c.get("type") for c in o.get("columns", []))) for o in p.opts.values()):
            return
        path, sc = p.structure(), self.scene
        if path is not None and self.shown_structure() == str(Path(path).resolve()):
            return p.set_atom_labels(self.file_labels, path)
        if path is not None and (p is not self.current_panel() or self.reading and Path(self.reading).resolve() == Path(path).resolve()):
            return  # comes again when it is shown, or read
        own = None if path is None else self._own_atoms(path)
        if path is not None and own is None:
            return
        if not isinstance(own, Structure):
            return self.file_labels and p.set_atom_labels(self.file_labels)
        at, labels = same_atoms(own, sc.structure) if sc.structure is not None else np.zeros(0), own.labels
        if 2 * (at >= 0).sum() > len(at):  # the same molecule
            shown = site_labels(sc.crystal, sc.origin) if sc.origin is not None else sc.structure.labels
            labels = [shown[k] if k >= 0 else str(n + 1) for n, k in enumerate(at)]
        p.set_atom_labels(labels, path)

    # ---- atoms of a table ------------------------------------------------------------------------------------
    def _table_atoms(self, of, w=None):
        """For every atom shown: which atom of a table's own molecule (the file `of`) it is, -1 for none. It is the one of the
        same element at the same place, for a copy by symmetry the one its original is. A sentence when the molecule is not
        the one shown, None while its file is read. w: the table; a comparison of disorder parts holds values of one refinement
        (occupancy, Ueq), so it goes with its own file only."""
        s, o, c = self.scene.structure, self.scene.origin, self.scene.crystal
        asu = np.arange(len(s.z)) if o is None else o.atom
        if of is None or of == self.shown_structure():
            return asu
        name, shown = Path(of).name, Path(s.source).name
        if hasattr(w, "partsMarked"):
            return f"This comparison was made for {name}, not for {shown}, shown now, so it cannot mark or colour its atoms."
        own = self._own_atoms(of)
        if own is None:
            return None
        if not isinstance(own, Structure):
            self.banner.say(f"{name}, which this table was made for, cannot be read here, so its atoms were taken by their numbers in {shown}: "
                            "check that both files have the same atoms in the same order.", "warning", tag="table")
            return asu
        at = same_atoms(s, own)
        if o is not None:
            first, k = same_atoms(Structure(c.z, cartesian(c, c.frac)), own), np.flatnonzero(at >= 0)
            k = k[first[o.atom[k]] < 0]  # an original that is not at the place of the file's line
            first[o.atom[k]] = at[k]
            at = np.where(at >= 0, at, first[o.atom])
        if 2 * len(np.unique(at[at >= 0])) > min(len(own.z), len(s.z)):
            return at
        return (f"This table was made for {name}. {shown}, shown now, is another molecule or lies elsewhere, so the table cannot mark or "
                "colour its atoms.")

    def _table_refused(self, text, of):
        self.banner.say(text, "warning", f"Show {Path(of).name}", lambda: self.load_structure(of), "table")

    def _mark_table(self, w, of, idx, quiet=False):
        """Rows chosen in a table: a halo around their atoms. idx: 0-based atoms of the table's own molecule. quiet: without
        saying why there is none."""
        if self.scene.structure is None:
            return
        if not idx and not (self._marked and self._marked[0] is w):  # the marks shown are another table's, or those of picking
            return
        self.banner.clear("table")
        self._late.pop("marks", None)
        at, self._marked = self._table_atoms(of, w) if idx else np.zeros(0), (w, of, idx) if idx else None
        if at is None:
            self._late["marks"] = lambda: shiboken6.isValid(w) and self._mark_table(w, of, idx, quiet)
        elif isinstance(at, str) and not quiet:
            self._table_refused(at, of)
        marks = np.flatnonzero(np.isin(at, idx)) if isinstance(at, np.ndarray) else []
        self.scene.highlight_atoms(marks)
        if idx and isinstance(at, np.ndarray) and not len(marks) and not quiet:
            self.statusBar().showMessage("The atoms of this row are not among those shown.", 8000)

    def _unmark(self):
        """The marks of a table's rows go; those of picking stay."""
        self._late.pop("marks", None)
        if self._marked is not None:
            self._marked = None
            self.scene.highlight_atoms([])

    def _values_dropped(self):
        """Another colouring was chosen under Display: the table's tick goes with its colours."""
        if self._coloured:
            w, self._coloured = self._coloured[0], None
            self._untick(w, "colour")

    def _colour_table(self, w, of, values, title="", sequential=False):
        """A table's values as atom colours; None takes them away again, if they are still this table's."""
        mine = self._coloured is not None and self._coloured[0] is w
        if values is None and not mine:
            return
        if self._coloured and not mine:
            self._untick(self._coloured[0], "colour")
        self.banner.clear("table")
        self._coloured = None if values is None else (w, of, np.asarray(values, float), title, sequential)
        self._recolour() if values is not None else self.scene.colour_atoms()

    def _recolour(self, quiet=False):
        """The table's colours on the atoms shown now; when that cannot be, they and the table's tick go. quiet: without saying why."""
        if self._coloured is None:
            return
        (w, of, v, title, seq), sc = self._coloured, self.scene
        at = self._table_atoms(of, w) if sc.structure is not None else ""
        if at is None:  # comes again once the file is read
            return
        if isinstance(at, str):
            if at and not quiet:
                self._table_refused(at, of)
            sc.colour_atoms()
        else:
            asu = np.arange(len(at)) if sc.origin is None else sc.origin.atom
            if not np.array_equal(at, asu):
                k, was = np.flatnonzero((at >= 0) & (at < len(v))), v
                v = np.full(len(at) if sc.origin is None else len(sc.crystal.labels), np.nan)  # nan: no value, grey
                v[asu[k]] = was[at[k]]
            sc.colour_atoms(v, title, seq)
        if sc.atom_values is None:
            self._coloured = None
            self._untick(w, "colour")

    @staticmethod
    def _untick(w, name):
        """A table's tick box (or its list of colours) back to off, without asking for anything."""
        for v in [w, *w.findChildren(QtWidgets.QWidget)] if shiboken6.isValid(w) else []:
            box = getattr(v, name, None)
            if isinstance(box, (QtWidgets.QCheckBox, QtWidgets.QComboBox)):
                with QtCore.QSignalBlocker(box):
                    box.setChecked(False) if isinstance(box, QtWidgets.QCheckBox) else box.setCurrentIndex(0)

    def _table_gone(self, w):
        """A table was closed or replaced: its colours and marks go with it."""
        if not shiboken6.isValid(self.scene.undo):  # the window closes
            return
        if self._coloured and self._coloured[0] is w:
            self._coloured = None
            self.scene.colour_atoms()
        if self._marked and self._marked[0] is w:
            self._marked = None
            self.scene.highlight_atoms([])

    def _atom_clicked(self, info):
        code = info.get("code", "")
        self.statusBar().showMessage(info["label"] + (f": a copy of {info['parent']} by symmetry {code}"
                                                      if code and code != "1_555" else ""), 8000)

    # ---- scene kept between sessions -------------------------------------------------------------------------
    def _scenes(self):
        try:
            return json.loads(self.settings.value("scenes", "{}"))
        except (TypeError, ValueError):
            return {}

    def save_scene(self):
        """Remember the scene of the structure shown (camera, objects, display) under its file."""
        s = self.scene.structure
        if s is None or not s.source:
            return
        st = self.scene.state()
        st["objects"] = [o for o in st["objects"] if o["kind"] != "framework"]  # belongs to the open table that drew it
        for o in st["objects"]:
            if o["kind"] == "surface":  # per-face values come back from the .dat beside the .obj
                o["values"] = None
        scenes = self._scenes()
        scenes.pop(str(Path(s.source).resolve()), None)
        scenes[str(Path(s.source).resolve())] = st
        self.settings.setValue("scenes", json.dumps(dict(list(scenes.items())[-SCENES:])))

    def restore_scene(self, path):
        """The scene last seen with this structure, when nothing else is shown yet; files that are gone are left out.
        Cubes are read in a thread first."""
        st = self._scenes().get(str(Path(path).resolve()))
        if not st or self.scene.keys():
            return
        from nosgui.scene_style import upgrade  # a scene kept by an earlier version: cubes had no layers
        st = upgrade(st)
        objs = [o for o in st["objects"] if o["kind"] == "points" and not o.get("path") or Path(o["path"]).is_file()]
        cubes = [p for o in objs if o["kind"] == "cube" for p in (o["path"], *(l.get("colour_by") for l in o["layers"]))
                 if p and Path(p).is_file()]
        for o in objs:
            if o["kind"] == "surface":
                v, title = face_values(o["path"])
                o["values"], o["title"] = v, title or o["title"]
        st = {**st, "objects": objs, "structure": str(path)}
        self._call_restore = Call(lambda: [self.scene.preload(p) for p in cubes], lambda r, e: self._restored(path, st, cubes), self)

    def _restored(self, path, st, cubes=()):
        if self.scene.structure is None or Path(self.scene.structure.source) != Path(path) or self.scene.keys():
            self.scene.unread(cubes)
            return []  # another structure, or results, arrived meanwhile
        missing = self.scene.restore(st)
        if self.scene.bio is None and self.scene.molecule_shown() and "atoms are not drawn" in self.statusBar().currentMessage():
            self.statusBar().clearMessage()  # they are, in this scene
        for o in st["objects"]:
            self.owner[o["key"]] = self.shown_structure()
            if o.get("path") and o["key"] in self.scene.keys():  # cubes, surfaces, the log critical points came from
                kind = "log" if o["kind"] == "points" else o["kind"]
                self.keys[str(o["path"]) + ("#cp" if kind == "log" else "")] = o["key"]
                out = {"kind": kind, "path": Path(o["path"]), "label": Path(o["path"]).name,
                       "structure": self.shown_structure()}
                if not self.tree.items_for(o["path"]):
                    self.tree.add_opened(out, True)
                self.tree.set_checked(o["path"], o["visible"])
        self._offer_potential()
        return missing

    def open_session_image(self, path=None):
        """File › Open session from image…: the scene kept in a PNG or TIFF picture exported with "Embed session".
        Its structure is read as any other (so a CIF brings its crystal), then objects, display and camera follow."""
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open session from image", start_in(self),
                                                            "Pictures with a session (*.png *.tif *.tiff)")
        if not path:
            return
        from nosgui.scene_export import read_session
        try:
            st = read_session(path)
        except (OSError, ValueError) as e:
            return self.banner.say(str(e), "error")
        src = st.get("structure")
        if src and not Path(src).is_file():  # the picture holds file paths, not the data
            return self.banner.say(f"The structure of this session, {src}, is not there any more.", "error")

        def show():
            for k in list(self.scene.keys()):
                self.scene.remove(k)
            for p in self.keys:
                self.tree.set_checked(p.removesuffix("#cp"), False)
            missing = self._restored(Path(src), st) if src else self.scene.restore(st)
            self._show_scene()
            if missing:  # the picture holds file paths, not the data
                return self.banner.say(f"Opened the session of {Path(path).name}. Not found, left out: "
                                       + ", ".join(Path(str(m)).name for m in missing), "warning")
            self.statusBar().showMessage(f"Opened the session of {Path(path).name}.", 15000)

        if g := st.get("geometry"):  # a point of a path or scan: its atoms are in the picture
            self.show_geometry(src, g["z"], g["xyz"])
            return show()
        if not src or self.shown_structure() == str(Path(src).resolve()):
            return show()
        scenes = self._scenes()  # the scene remembered for this structure would come back first: the session replaces it
        if scenes.pop(str(Path(src).resolve()), None):
            self.settings.setValue("scenes", json.dumps(scenes))

        def once(p):
            self.structureLoaded.disconnect(once)
            if Path(p) == Path(src):
                show()
        self.structureLoaded.connect(once)
        self.load_structure(src)

    # ---- cubes and surfaces off the GUI thread ---------------------------------------------------------------
    def _big(self, o):
        paths = [o["path"]] + ([o["colour_by"]] if o.get("colour_by") else [])
        return sum(Path(p).stat().st_size for p in paths if Path(p).is_file() and not self.scene.cached(p)) > ASYNC_BYTES

    def _load_async(self, o):
        """Read a big cube (and the cube that colours it) or surface in a thread, then show it. Asked for again meanwhile
        (a rerun redraws its files, then shows its plan), the last request counts, with what the first one kept of the old look."""
        path = Path(o["path"])
        if "_old" in (first := self._reads.get(str(path), {})):
            o = {**first, **{k: v for k, v in o.items() if v}}
        if not self.picking:  # another message would end it, and the map may be a finished job's; the status bar says it too
            self.banner.say(f"Loading {path.name}…", "info", tag="loading")
        self.statusBar().showMessage(f"Loading {path.name}…")
        if o["kind"] == "cube":
            old = o.get("_old", {}).get("layers", ())  # a rewritten cube takes its old layers over (display)
            fn = lambda: [self.scene.preload(p) for p in (o["path"], o.get("colour_by"), *(l.get("colour_by") for l in old)) if p]
        else:
            from nosgui.scene_io import read_obj
            fn = lambda: (read_obj(path), *surface_values(o))
        self._reads[str(path)] = o
        n = self.switched
        self._calls.append(Call(fn, lambda r, e: self._loaded(o, r, e, n), self))

    def _loaded(self, o, r, e, n):
        if self._reads.get(str(o["path"])) is not o:  # asked for again since
            return
        del self._reads[str(o["path"])]
        if n != self.switched:
            return
        self.banner.clear("loading")
        self.statusBar().clearMessage()
        if e is not None:
            self.tree.set_checked(o["path"], False)
            self.tree.drop_unread(o["path"])
            return self.banner.say(f"Could not show {Path(o['path']).name}: {e}", "error", tag="file")
        items = self.tree.items_for(o["path"], own=True)
        if items and all(it.checkState(0) != QtCore.Qt.Checked for it in items):
            return  # unticked while it was read
        if o["kind"] == "surface":
            self._meshes[str(o["path"])] = r
        self.display(o)

    # ---- crystal: contacts and Hirshfeld inputs --------------------------------------------------------------
    def contacts_table(self):
        """The hydrogen bonds and short contacts of the 3D view as a table in the Results tab."""
        if not self.scene.contacts:
            return self.banner.say("No contacts to list: tick “hydrogen bonds” or “short contacts” in the Display tab "
                                   "(Crystal), or in the 3D view menu.", "info")
        t = QtWidgets.QTableWidget(0, 4, editTriggers=QtWidgets.QAbstractItemView.NoEditTriggers,
                                   selectionBehavior=QtWidgets.QAbstractItemView.SelectRows, sortingEnabled=False)
        t.setHorizontalHeaderLabels(["Kind", "Atoms", "Distance (Å)", "Angle (°)"])
        t.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        t.verticalHeader().hide()

        def picked():
            it = t.item(t.currentRow(), 0)
            if it is not None:
                self.scene.select_atoms(it.data(QtCore.Qt.UserRole))
                self.scene.fit_selection()
        t.itemSelectionChanged.connect(picked)
        if self._contacts_tab is not None and self.results.indexOf(self._contacts_tab) >= 0:
            self.results.removeTab(self.results.indexOf(self._contacts_tab), delete=True)
        self._contacts_tab = t
        self.results.setCurrentIndex(self.results.addTab(t, "Contacts"))
        self._fill_contacts()
        self._results_empty()
        self._reveal(self.bottom_dock)
        self.show_bottom(2)
        return t

    def _fill_contacts(self):
        """The open table of contacts follows the view: its rows name displayed atoms. Without contacts it closes."""
        t, rows = self._contacts_tab, self.scene.contacts_table()
        if t is None or not shiboken6.isValid(t) or self.results.indexOf(t) < 0:
            return
        if not rows:
            self._contacts_tab = None
            self.results.removeTab(self.results.indexOf(t), delete=True)
            return self._results_empty()
        with QtCore.QSignalBlocker(t):
            t.setSortingEnabled(False)
            t.setRowCount(0)
            t.setRowCount(len(rows))
            for i, r in enumerate(rows):
                for j, v in enumerate((r["kind"], r["label"], f"{r['distance']:.3f}", f"{r['angle']:.1f}" if r["angle"] else "")):
                    it = QtWidgets.QTableWidgetItem(v)
                    it.setData(QtCore.Qt.UserRole, r["atoms"])
                    t.setItem(i, j, it)
            t.setSortingEnabled(True)

    def _task_hints(self):
        """The banner above a task panel: for a Hirshfeld surface with a crystal open, make its inputs from it."""
        p = self.current_panel()
        if p is not None:
            p.offer_view_molecule(self.scene.structure is not None)
            self._atom_labels(p)
        if p is not None and p.wf["id"] == "hirshfeld_surface" and self.scene.crystal is not None:
            self.task_banner.say(f"The crystal {Path(self.scene.crystal.source).name} is open: its molecule and the "
                                 "molecules around it can be the inputs.", "info", "Make asu.xyz and pack.xyz",
                                 lambda: self.hirshfeld_from_crystal(p), "hirshfeld")
        else:
            self.task_banner.clear("hirshfeld")
            if p is not None:
                self._offer_files(p)
            elif not self.task_banner.isHidden():  # the start page and the like: the offer comes back with its task
                self.task_banner.clear("files")
                self._offered = None

    def _offer_files(self, p):
        """The banner "Use a.cif, a.hkl" for the empty places a task needs filled: the file on screen, else the only fitting
        one of the project folder. Offered, never filled in: a wrong pair would give wrong results."""
        b, st, got = self.task_banner, p.state(), {}
        if not b.isHidden() and b.tag != "files":
            return
        needed = {k for r in p.wf.get("requires", []) for k in r["any"]}
        try:
            here = [f for f in Path(self.project).iterdir() if f.is_file()] if self.project else []
        except OSError:
            here = []
        if any(f and Path(self.project or "").resolve() not in Path(f).resolve().parents for f in p.files.values()):
            here = []  # the task's files are from elsewhere: this folder's are another structure's
        for i in p.wf["inputs"]:
            if p.files[i["key"]] or i.get("kind") == "folder" or sourced(i, st) or i["key"] == "xyz" and p.cif_mode() \
                    or not visible(p.wf, i, st) or not (
                    required(p.wf, i, st) or i["key"] in needed):
                continue
            used = {Path(f).resolve() for f in [*p.files.values(), *got.values()] if f}
            shown = self.shown_structure() if self.scene is None or self.scene.bio is None else None  # a protein is no crystal's CIF
            fits = [f for f in here if ext_ok(i["ext"], f) and f.resolve() not in used]
            if shown and ext_ok(i["ext"], shown) and Path(shown) not in used:
                got[i["key"]] = shown
            elif len(fits) == 1:
                got[i["key"]] = str(fits[0])
        if not got or p.job in BUSY:
            self._offered = None
            return b.clear("files")
        text = f"This task can use {', '.join(Path(f).name for f in got.values())} " + (
            "from the open folder." if any(Path(f) in here for f in got.values()) else "from the 3D view.")
        if b.isHidden() and b.tag == "files" and b.text.text() == text and p is self._offered:
            return  # closed by the user
        self._offered = p
        b.say(text, "info", "Use " + ("it" if len(got) == 1 else "them"), lambda: self._take_offer(p, got), "files")

    def _take_offer(self, p, got):
        self.task_banner.clear("files")
        for k, f in got.items():
            p.set_input(k, f)

    def hirshfeld_from_crystal(self, p, radius=4.0):
        """Write asu.xyz / pack.xyz from the crystal shown (next to the CIF, else in the user folder) into the panel."""
        src = Path(self.scene.crystal.source)
        for folder in (src.parent / f"{src.stem}_hirshfeld", self.data_dir / "hirshfeld" / src.stem):
            try:
                asu, pack = self.scene.hirshfeld_inputs(folder, radius)
                break
            except OSError as e:
                err = e
        else:
            return self.banner.say(f"Could not write the Hirshfeld inputs: {err}", "error")
        self._made |= {str(asu), str(pack)}  # the 3D view keeps the crystal instead of showing these
        p.set_input("asu", str(asu))
        p.set_input("pack", str(pack))
        self.task_banner.say(f"Wrote {asu.name} and {pack.name} ({radius:g} Å around the molecule{self._part_text()}) to {asu.parent}.",
                             "info", tag="hirshfeld")
        return asu, pack

    # ---- picking ---------------------------------------------------------------------------------------------
    def start_pick(self, p):
        if self.picking not in (None, p):
            self.stop_pick()
        self.picking = p
        p.show_picking(True)
        self._show_scene()
        self._pick_prompt()
        self._mark_picked()

    def _pick_prompt(self):
        self.banner.say(getattr(self.picking, "prompt", None) or "Click atoms in the 3D view (or select them, then “Use selection”); a second click "
                        "takes an atom out. Press Esc when done.", "info",
                        "Done", self.stop_pick, "pick", ("Use selection", self.use_selection))
        self._selection_changed(self.scene.selected_atoms())

    def stop_pick(self):
        if self.picking:
            p, self.picking = self.picking, None
            p.show_picking(False)
            self.scene.highlight_atoms([])
            self.banner.clear("pick")

    def _atom_picked(self, i):
        self._take_atoms([i], toggle=True)

    def _bond_picked(self, i, j):
        self.picking.guide.clicked = []
        self._take_atoms([i, j])

    def use_selection(self):
        """The atoms selected in the 3D view go to the task's atom field."""
        self._take_atoms(self.scene.selected_atoms())

    def _own_of(self, p):
        """_own_atoms of the task's structure file, or False when the numbers of the file shown are its own: that file is shown, or it has none."""
        path = p.structure()
        return self._own_atoms(path) if path and self.scene.structure is not None and self.shown_structure() != str(Path(path).resolve()) else False

    def _mark_picked(self):
        """The marks of picking are the atoms in the task's field (or row), whatever put them there."""
        p, sc = self.picking, self.scene
        if not p or sc.structure is None:
            return
        own, atoms = self._own_of(p), p.picked_atoms()
        if isinstance(own, Structure):
            marks = np.flatnonzero(np.isin(same_atoms(sc.structure, own), atoms))
        else:  # none while the file is read, or before the task has one
            marks = [] if own is None or p.structure() is None and any(i.get("structure") for i in p.wf["inputs"]) else sc.displayed(atoms)
        self._marked = None
        sc.highlight_atoms(marks)

    def _take_atoms(self, shown, toggle=False):
        """Displayed atoms for the task's atom field, as atoms of the task's own structure: the one of the same element at the
        same place. When that structure is the one shown (a CIF: any symmetry copy stands for the file's atom), or there is
        none to compare with, the atom's index in the file shown. toggle: an atom already in the field is taken out."""
        p, sc = self.picking, self.scene
        if not p:
            return
        s, path = sc.structure, p.structure()
        if path is None and any(i.get("structure") for i in p.wf["inputs"]):  # the file chosen later may number its atoms otherwise
            return self._pick_refused(f"“{p.wf['title']}” has no molecule yet: choose its file in step 1 first, then click the atoms.")
        own = self._own_of(p)
        name = path and Path(path).name
        if own is None:
            return self._pick_refused(f"{name} is still being read: click again in a moment.")
        if isinstance(own, Structure):
            at = same_atoms(Structure(np.asarray(s.z)[shown], np.asarray(s.xyz)[shown]), own)
            lost = [i for i, a in zip(shown, at) if a < 0]
            atoms = [int(a) for a in at if a >= 0]
        else:
            lost, atoms = [], list(dict.fromkeys(sc.asu_index(i) for i in shown))
        for a in atoms:
            p.add_picked_atom(a, toggle)
        self._mark_picked()
        if lost:
            lab = sc.atom_labels(np.array(lost[:3]))
            what = f"{lab[0]} was" if len(lost) == 1 else f"{len(lost)} atoms ({', '.join(lab)}{', …' * (len(lost) > 3)}) were"
            return self._pick_refused(f"{what} not taken: {name}, which this task uses, has no such atom at this place. The 3D view shows "
                                      "another molecule, or its atoms have moved.", (f"Show {name}", lambda: self.load_structure(path)))
        if isinstance(own, Exception):
            return self._pick_refused(f"{name} cannot be read here, so the atom's number in {Path(s.source).name} was taken: check that "
                                      "both files have the same atoms in the same order.", ("Use selection", self.use_selection))
        if self.banner.tag == "pick" and self.banner.property("kind") == "warning":  # an earlier refusal
            self._pick_prompt()

    def _pick_refused(self, text, extra=None):
        self.banner.say(text, "warning", "Done", self.stop_pick, "pick", extra)

    def _selection_changed(self, sel):
        if self.picking and self.banner.tag == "pick" and self.banner.extra_action == self.use_selection:
            self.banner.extra.setEnabled(bool(sel))

    # ---- the molecule builder ---------------------------------------------------------------------------------
    def start_building(self, what=""):
        """The builder with an empty molecule, the one "shown" (chosen as for DUSK) or the one it had "before". What was
        shown leaves the view with its maps; it comes back with its file, which is never written to."""
        from nosgui import build as B
        b = self.builder
        if what != "before" and b.unsaved() and not self.confirm_discard():
            return
        if what == "shown":
            s, _ = self._view_molecule()
            src = Path(s.source)
            mol, source = B.from_structure(s), src.with_name(f"{src.stem.removesuffix('_edited').replace('.', '_')}_edited")  # DUSK cuts a name at its last dot
        elif what == "before":
            mol, source = b.mol, b.source
        else:
            folder = Path(self.project or self.data_dir / "molecules")
            folder.mkdir(parents=True, exist_ok=True)
            mol, source = B.Molecule(), folder / "molecule"
        self._clear_view()
        self._show_scene()
        b.start(mol, source)

    def _built(self):
        """The builder drew its molecule anew: maps ticked since belong to another one."""
        sc = self.scene
        for k in [k for k in sc.keys() if sc.objs[k]["visible"]]:
            sc.set_visible(k, False)
            self._list_shown(k, False)
        self.file_labels = sc.structure.labels
        self._view_changed()

    def _builder_page(self, _):
        """Clicks build only while the builder's page is shown; an empty molecule is not left behind for other tasks."""
        if (b := self.builder) is None:
            return
        here = self.pages.currentWidget() is b
        b.set_tool(here)
        if not here and b.active() and not b.mol.z:
            self._clear_view()
            self.centre.setCurrentIndex(0)

    def _hand_built(self):
        if self.builder is not None and self.builder.active():
            self.builder.handed = self.builder.mol

    def _use_built(self, path):
        q = self.builder.mol.charge
        self.open_path(path)
        self.banner.say(f"{Path(path).name} is saved and open: DUSK and every task can use it."
                        + (f" The file does not say its charge, {q:+d}: set it there." if q else ""), "info",
                        "Compute it with DUSK", lambda: self.show_workflow("dusk"), "built")

    # ---- DUSK's molecule --------------------------------------------------------------------------------------
    @property
    def dusk_use(self):
        """The button of the page shown now: every folder keeps a DUSK page of its own."""
        return self.dusk.use_view

    def _dusk_wire(self, panel):
        panel.structureChanged.connect(self._dusk_structure)
        panel.handed = None  # _view_choice when it got its molecule
        panel.use_view = QtWidgets.QPushButton("Use the molecule shown in the 3D view", visible=False)
        self.dusk_use.setToolTip("Uses the selected atoms, or the whole molecule of the structure shown; written as an "
                                ".xyz file next to its source when you press Run.")
        self.dusk_use.clicked.connect(self._dusk_use_view)
        lay = panel.slot.parentWidget().layout()
        lay.insertWidget(lay.indexOf(panel.slot) + 1, self.dusk_use, 0, QtCore.Qt.AlignLeft)

    def _dusk_pick(self, panel):
        """Atoms for DUSK's scan: numbered as in its own molecule, which may not be written yet."""
        if panel.mol is not None:
            self._own[self._own_key(panel.xyz)] = panel.mol
        self.start_pick(panel.picker)

    def _dusk_preview(self, xyz):
        """A motion of DUSK's molecule played in the animation window."""
        s, m = self.scene.structure, self.dusk.mol
        if s is None or s.xyz.shape != m.xyz.shape or not np.allclose(s.xyz, m.xyz, atol=1e-3):
            self._dusk_structure(m)
        self.scene._ask_animation(title="This motion", path=xyz).play()

    def _view_molecule(self):
        """DUSK's molecule from the view and how it was chosen: the selected atoms; else for a crystal the complete
        molecule(s) of its asymmetric unit (never a cell, packing or cluster) with one part of a disorder; else the
        structure shown. Whole molecules no longer carry the cell (which makes DUSK warn about an incomplete asymmetric unit)."""
        s, sc = self.scene.structure, self.scene
        name, sel = Path(s.source).name, sc.selected_atoms()
        if sel:
            return Structure(s.z[sel], s.xyz[sel], None, s.source), f"{len(sel)} selected atoms from {name}"
        if sc.crystal is not None:
            m, o = complete_molecules(sc.crystal, molecule_part(sc.crystal, sc.part))
            k = len(set(o.mol.tolist()))
            return (Structure(m.z, m.xyz, None, s.source),
                    f"{len(m.z)} atoms from {name}, {'one molecule' if k == 1 else f'{k} molecules'}{self._part_text()}")
        return s, f"{len(s.z)} atoms from {name}" + (
            ". It has no hydrogen atoms: add them, or the density is not your molecule's" if s.bio is not None and 1 not in s.z else "")

    def _part_text(self):
        """', PART 1, 70%': the disorder part a molecule of the crystal shown is made with (crystal.molecule_part)."""
        c = self.scene.crystal
        part = molecule_part(c, self.scene.part)
        if part is None:
            return ""
        rest = "; the other disordered sites: their most occupied part" if len(sites(c)) > 1 else ""
        return f", {dict(part_choices(c)).get(part, f'PART {part}')}{rest}"

    def molecule_to_panel(self, p):
        """A task's molecule slot from the view, chosen as for DUSK: an .xyz shown whole is taken as it is, anything else
        is written as <stem>_molecule.xyz into the task's working folder (else next to its source, else the user folder);
        a file of that name with other content (edited, or still to be read by a queued run) is kept: _2, _3, ..."""
        if self.scene.structure is None:
            return
        s, note = self._view_molecule()
        self._hand_built()
        src, text = Path(s.source), xyz_text(s)
        if src.suffix.lower() == ".xyz" and not self.scene.selected_atoms():
            return p.set_input("xyz", str(src), f"From the 3D view: {note}.")
        for folder in dict.fromkeys(f for f in (p.cwd(), src.parent, self.data_dir / "molecules") if f):
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
                path = free_xyz(Path(folder) / f"{src.stem}_molecule.xyz", text)
                if not path.is_file():
                    path.write_text(text, encoding="utf-8")
                break
            except OSError as e:
                err = e
        else:
            return self.banner.say(f"Could not write the molecule: {err}", "error")
        self._made.add(str(path))  # the 3D view keeps the structure it was made from
        p.set_input("xyz", str(path), f"Written from the 3D view: {note}.")

    def _view_choice(self):
        """What _view_molecule goes by: file, disorder part, selected atoms (building the molecule can take seconds)."""
        sc = self.scene
        s = sc.structure
        return (Path(s.source), sc.crystal and molecule_part(sc.crystal, sc.part), set(sc.selected_atoms()),
                s.links and (s.links, s.xyz.tobytes())) if s is not None else None  # links: one being built has no file that tells it

    def _dusk_offer(self):
        if self.dusk is not None:
            s, mine = self.scene.structure, self.dusk.structure()
            self.dusk_use.setVisible(s is not None and (mine is None or Path(mine.source) != Path(s.source)
                                                       or self._view_choice() != self.dusk.handed))

    def _dusk_inputs(self):
        """The Project tree's Inputs while the DUSK panel is shown: its molecule, not the last task's files."""
        if self.dusk is not None and self.pages.currentWidget() is self.dusk:
            self.tree.set_inputs({"Molecule": self.dusk.xyz if self.dusk.xyz and self.dusk.xyz.is_file() else None})

    def _dusk_use_view(self):
        try:
            self._handing = True
            self._hand_built()
            self.dusk.set_structure(*self._view_molecule(), whole=not self.scene.selected_atoms(),
                                    fresh=self.builder is not None and self.builder.active())
            if self.builder is not None and self.builder.active() and not self.scene.selected_atoms():
                self.dusk.charge.setValue(self.builder.mol.charge)
                self.dusk.mult.setValue(self.builder.mol.multiplicity)
        except OSError as e:
            self.banner.say(f"Could not hand the structure to DUSK: {e}", "warning")
        finally:
            self._handing = False
        self._dusk_offer()
        self._dusk_inputs()

    def _dusk_structure(self, s):
        """DUSK's molecule changed (an .xyz chosen there): the 3D view shows it."""
        if s is not None and not self._handing and s is not self.scene.structure and len(s.z):
            self.save_scene()
            self.scene.set_structure(s)
            self._drop_foreign()
            self._show_scene()
            self.tree.set_structure(s.source, len(s.z))
            self.labelled = s
            self._recolour(quiet=True)
        self.dusk.handed = self._view_choice()
        self._dusk_offer()
        self._dusk_inputs()
