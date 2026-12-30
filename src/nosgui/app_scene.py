"""The main window's glue around the 3D scene: structures, cubes and surfaces read off the GUI thread, the scene kept
per structure between sessions, crystal contacts and Hirshfeld inputs, atoms picked for a task, DUSK's molecule."""
import itertools, json
import numpy as np
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui.app_results import face_values, surface_values
from nosgui.crystal import complete_molecules, molecule_part, part_choices, site_labels, sites
from nosgui.dusk import xyz_text
from nosgui.project import Call
from nosgui.structure import Structure, load_structure, same_atoms
from nosgui.workflow import BUSY, ext_ok, required, sourced, visible

ASYNC_BYTES = 3_000_000  # bigger cubes and surfaces are read in a thread (a 60 MB 162^3 text cube: 0.7 s)
SCENES = 12  # structures whose scene (camera, objects, display) is remembered


def read_with_crystal(path, dll):
    s = load_structure(path, dll)
    from nosgui.scene_crystal import read_cif_crystal  # pyvista: only once the 3D view is wanted
    return s, read_cif_crystal(s)


class SceneGlue:
    """Mixin of main.Main."""

    def _init_glue(self):
        self.file_labels, self._picked, self._made, self._meshes, self._contacts_tab = [], [], set(), {}, None
        self._calls, self._handing, self._handed, self._reads = [], False, None, {}  # _reads: file -> the output it is being read for
        self._offered = None  # the panel the "files" banner was last made for
        self._own = {}  # _own_key of a structure file -> its atoms, the error, or None while it is read
        self.owner = {}  # scene key -> the structure file its output belongs to
        self.reading, self._pending = None, []  # the structure file being read; outputs of it waiting to be drawn

    def _glue_scene(self):
        sc = self.scene
        sc.notice.connect(self._notice)
        sc.atomClicked.connect(self._atom_clicked)
        sc.crystalChanged.connect(self._view_changed)
        sc.atomSelectionChanged.connect(self._selection_changed)
        sc.atomSelectionChanged.connect(lambda _: self._dusk_offer())
        sc.pointPicked.connect(self.point_picked)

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
        self._call = Call(lambda: read_with_crystal(path, self.dll), lambda r, e: self._structure_read(path, r, e), self)

    def _structure_read(self, path, r, e):
        self.statusBar().clearMessage()
        if path != self._loading:  # a later file was asked for meanwhile
            return
        self.reading, pending, self._pending = None, self._pending, []
        self._own[self._own_key(path)] = r[0] if e is None else e
        if e is not None:
            self._task_hints()
            self.banner.say(f"Could not read {path.name}: {e}", "error")
            return [self.display(o) for o in pending]
        s, crystal = r
        if not len(s.z):
            return self.banner.say(f"{path.name} holds no atoms, so the 3D view keeps what it shows.", "warning")
        self.save_scene()
        self.file_labels = crystal.labels if crystal is not None else s.labels
        self.scene.set_structure(s, crystal)
        self._drop_foreign()
        self._show_scene()
        self.tree.set_structure(path, len(s.z))
        self._reveal(self.project_dock)
        self.settings.setValue("last_structure", str(path))
        for p in self.panels.values():
            self._atom_labels(p)
        self._view_changed()
        if self.picking:
            self._pick_prompt()
        self.restore_scene(path)
        for o in pending:
            self.display(o)
        self.structureLoaded.emit(str(path))

    def _drop_foreign(self):
        """A new structure: results of other structures leave the view (unticked); its own saved scene comes back
        with it (restore_scene), theirs with theirs."""
        cur, paths = self.shown_structure(), {k: p.removesuffix("#cp") for p, k in self.keys.items()}
        gone = [k for k in self.scene.keys() if self.owner.get(k, cur) != cur]
        for k in gone:
            self.scene.remove(k)
            if k in paths:
                self.tree.set_checked(paths[k], False)
        self.banner.clear("foreign")
        if gone:
            self.statusBar().showMessage(f"Results of another structure were hidden ({', '.join(gone)}); they come back "
                                         "with their structure, or tick them in the Project tree.", 15000)

    def _view_changed(self):
        """Another structure, or another part or packing of the crystal, is shown."""
        self._picked = []  # displayed atoms: they are others now
        self._dusk_offer()
        self._task_hints()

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
        self._call_restore = Call(lambda: [self.scene.preload(p) for p in cubes], lambda r, e: self._restored(path, st), self)

    def _restored(self, path, st):
        if self.scene.structure is None or Path(self.scene.structure.source) != Path(path) or self.scene.keys():
            return []  # another structure, or results, arrived meanwhile
        missing = self.scene.restore(st)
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
        return missing

    def open_session_image(self, path=None):
        """File › Open session from image…: the scene kept in a PNG or TIFF picture exported with "Embed session".
        Its structure is read as any other (so a CIF brings its crystal), then objects, display and camera follow."""
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open session from image", "",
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
            return self.banner.say(f"Could not show {Path(o['path']).name}: {e}", "error")
        items = self.tree.items_for(o["path"], own=True)
        if items and all(it.checkState(0) != QtCore.Qt.Checked for it in items):
            return  # unticked while it was read
        if o["kind"] == "surface":
            self._meshes[str(o["path"])] = r
        self.display(o)

    # ---- crystal: contacts and Hirshfeld inputs --------------------------------------------------------------
    def contacts_table(self):
        """The hydrogen bonds and short contacts of the 3D view as a table in the Results tab."""
        rows = self.scene.contacts_table()
        if not rows:
            return self.banner.say("No contacts to list: tick “hydrogen bonds” or “short contacts” in the Display tab "
                                   "(Crystal), or in the 3D view menu.", "info")
        t = QtWidgets.QTableWidget(len(rows), 4, editTriggers=QtWidgets.QAbstractItemView.NoEditTriggers,
                                   selectionBehavior=QtWidgets.QAbstractItemView.SelectRows, sortingEnabled=False)
        t.setHorizontalHeaderLabels(["Kind", "Atoms", "Distance (Å)", "Angle (°)"])
        for i, r in enumerate(rows):
            for j, v in enumerate((r["kind"], r["label"], f"{r['distance']:.3f}", f"{r['angle']:.1f}" if r["angle"] else "")):
                it = QtWidgets.QTableWidgetItem(v)
                it.setData(QtCore.Qt.UserRole, r["atoms"])
                t.setItem(i, j, it)
        t.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        t.verticalHeader().hide()
        t.setSortingEnabled(True)

        def picked():
            it = t.item(t.currentRow(), 0)
            if it is not None:
                self.scene.select_atoms(it.data(QtCore.Qt.UserRole))
                self.scene.fit_selection()
        t.itemSelectionChanged.connect(picked)
        if self._contacts_tab is not None and self.results.indexOf(self._contacts_tab) >= 0:
            self.results.removeTab(self.results.indexOf(self._contacts_tab))
        self._contacts_tab = t
        self.results.setCurrentIndex(self.results.addTab(t, "Contacts"))
        self._results_empty()
        self._reveal(self.bottom_dock)
        self.show_bottom(2)
        return t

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
            shown = self.shown_structure()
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
        self.picking, self._picked = p, []
        self._show_scene()
        self._pick_prompt()

    def _pick_prompt(self):
        self.banner.say("Click atoms in the 3D view (or select them, then “Use selection”); press Esc when done.", "info",
                        "Done", self.stop_pick, "pick", ("Use selection", self.use_selection))
        self._selection_changed(self.scene.selected_atoms())

    def stop_pick(self):
        if self.picking:
            self.picking, self._picked = None, []
            self.scene.highlight_atoms([])
            self.banner.clear("pick")

    def _atom_picked(self, i):
        self._take_atoms([i])

    def use_selection(self):
        """The atoms selected in the 3D view go to the task's atom field."""
        self._take_atoms(self.scene.selected_atoms())

    def _take_atoms(self, shown):
        """Displayed atoms for the task's atom field, as atoms of the task's own structure: the one of the same element at the
        same place. When that structure is the one shown (a CIF: any symmetry copy stands for the file's atom), or there is
        none to compare with, the atom's index in the file shown."""
        p, sc = self.picking, self.scene
        if not p:
            return
        s, path = sc.structure, p.structure()
        if path is None and any(i.get("structure") for i in p.wf["inputs"]):  # the file chosen later may number its atoms otherwise
            return self._pick_refused(f"“{p.wf['title']}” has no molecule yet: choose its file in step 1 first, then click the atoms.")
        own = self._own_atoms(path) if path and s is not None and self.shown_structure() != str(Path(path).resolve()) else False
        name = path and Path(path).name
        if own is None:
            return self._pick_refused(f"{name} is still being read: click again in a moment.")
        if isinstance(own, Structure):
            at = same_atoms(Structure(np.asarray(s.z)[shown], np.asarray(s.xyz)[shown]), own)
            lost = [i for i, a in zip(shown, at) if a < 0]
            atoms, marks = [int(a) for a in at if a >= 0], [i for i, a in zip(shown, at) if a >= 0]
        else:
            lost, atoms = [], list(dict.fromkeys(sc.asu_index(i) for i in shown))
            marks = sc.displayed(atoms)
        for a in atoms:
            p.add_picked_atom(a)
        self._picked = list(dict.fromkeys([*self._picked, *marks]))
        sc.highlight_atoms(self._picked)
        if lost:
            lab = sc.atom_labels()
            what = f"{lab[lost[0]]} was" if len(lost) == 1 else f"{len(lost)} atoms ({', '.join(lab[i] for i in lost[:3])}{', …' * (len(lost) > 3)}) were"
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

    # ---- DUSK's molecule --------------------------------------------------------------------------------------
    def _dusk_wire(self, panel):
        panel.structureChanged.connect(self._dusk_structure)
        self.dusk_use = QtWidgets.QPushButton("Use the molecule shown in the 3D view", visible=False)
        self.dusk_use.setToolTip("Uses the selected atoms, or the whole molecule of the structure shown; written as an "
                                ".xyz file next to its source when you press Run.")
        self.dusk_use.clicked.connect(self._dusk_use_view)
        lay = panel.slot.parentWidget().layout()
        lay.insertWidget(lay.indexOf(panel.slot) + 1, self.dusk_use, 0, QtCore.Qt.AlignLeft)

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
        return s, f"{len(s.z)} atoms from {name}"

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
        src, text = Path(s.source), xyz_text(s)
        if src.suffix.lower() == ".xyz" and not self.scene.selected_atoms():
            return p.set_input("xyz", str(src), f"From the 3D view: {note}.")
        for folder in dict.fromkeys(f for f in (p.cwd(), src.parent, self.data_dir / "molecules") if f):
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
                path = next(q for n in itertools.count(1) if not (q := Path(folder) / f"{src.stem}_molecule{f'_{n}' * (n > 1)}.xyz")
                            .is_file() or q.read_text(encoding="utf-8", errors="replace") == text)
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
        return (Path(sc.structure.source), sc.crystal and molecule_part(sc.crystal, sc.part), set(sc.selected_atoms())) if sc.structure is not None else None

    def _dusk_offer(self):
        if self.dusk is not None:
            s, mine = self.scene.structure, self.dusk.structure()
            self.dusk_use.setVisible(s is not None and (mine is None or Path(mine.source) != Path(s.source)
                                                       or self._view_choice() != self._handed))

    def _dusk_inputs(self):
        """The Project tree's Inputs while the DUSK panel is shown: its molecule, not the last task's files."""
        if self.dusk is not None and self.pages.currentWidget() is self.dusk:
            self.tree.set_inputs({"Molecule": self.dusk.xyz if self.dusk.xyz and self.dusk.xyz.is_file() else None})

    def _dusk_use_view(self):
        try:
            self._handing = True
            self.dusk.set_structure(*self._view_molecule(), whole=not self.scene.selected_atoms())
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
            self.file_labels = s.labels
        self._handed = self._view_choice()
        self._dusk_offer()
        self._dusk_inputs()
