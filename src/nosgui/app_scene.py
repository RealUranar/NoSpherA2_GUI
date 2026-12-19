"""The main window's glue around the 3D scene: structures, cubes and surfaces read off the GUI thread, the scene kept
per structure between sessions, crystal contacts and Hirshfeld inputs, atoms picked for a task, OCC's molecule."""
import json
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui.app_results import face_values
from nosgui.crystal import complete_molecules
from nosgui.project import Call
from nosgui.scene_crystal import read_cif_crystal
from nosgui.scene_io import read_obj
from nosgui.structure import Structure, load_structure

ASYNC_BYTES = 3_000_000  # bigger cubes and surfaces are read in a thread (a 60 MB 162^3 text cube: 0.7 s)
SCENES = 12  # structures whose scene (camera, objects, display) is remembered


def read_with_crystal(path, dll):
    s = load_structure(path, dll)
    return s, read_cif_crystal(s)


class SceneGlue:
    """Mixin of main.Main."""

    def _init_glue(self):
        self.file_labels, self._picked, self._made, self._meshes, self._contacts_tab = [], [], set(), {}, None
        self.owner = {}  # scene key -> the structure file its output belongs to
        self.reading, self._pending = None, []  # the structure file being read; outputs of it waiting to be drawn
        sc = self.scene
        for name, slot in (("notice", self._notice),
                           ("atomClicked", self._atom_clicked), ("crystalChanged", self._task_hints),
                           ("atomSelectionChanged", self._selection_changed)):
            if hasattr(sc, name):
                getattr(sc, name).connect(slot)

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
        if e is not None:
            self.banner.say(f"Could not read {path.name}: {e}", "error")
            return [self.display(o) for o in pending]
        s, crystal = r
        if not len(s.z):
            return self.banner.say(f"{path.name} holds no atoms, so the 3D view keeps what it shows.", "warning")
        self.save_scene()
        self.scene.set_structure(s, crystal)
        self._drop_foreign()
        self._show_scene()
        self.tree.set_structure(path, len(s.z))
        self._reveal(self.project_dock)
        self.settings.setValue("last_structure", str(path))
        self.file_labels = s.labels
        for p in self.panels.values():
            self._atom_labels(p)
        self._occ_offer()
        self._task_hints()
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

    def _atom_labels(self, p):
        if hasattr(p, "set_atom_labels") and self.file_labels:
            p.set_atom_labels(self.file_labels)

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
        objs = [o for o in st["objects"] if o["kind"] == "points" or Path(o["path"]).is_file()]
        cubes = [p for o in objs if o["kind"] == "cube" for p in (o["path"], o.get("colour_by")) if p and Path(p).is_file()]
        for o in objs:
            if o["kind"] == "surface":
                v, title = face_values(o["path"])
                o["values"], o["title"] = v, title or o["title"]
        st = {**st, "objects": objs, "structure": str(path)}
        self._call_restore = Call(lambda: [self.scene.preload(p) for p in cubes], lambda r, e: self._restored(path, st), self)

    def _restored(self, path, st):
        if self.scene.structure is None or Path(self.scene.structure.source) != Path(path) or self.scene.keys():
            return  # another structure, or results, arrived meanwhile
        self.scene.restore(st)
        for o in st["objects"]:
            self.owner[o["key"]] = self.shown_structure()
            if o["kind"] in ("cube", "surface") and o["key"] in self.scene.keys():
                self.keys[str(o["path"])] = o["key"]
                out = {"kind": o["kind"], "path": Path(o["path"]), "label": Path(o["path"]).name,
                       "structure": self.shown_structure()}
                if not self.tree.items_for(o["path"]):
                    self.tree.add_opened(out, True)
                self.tree.set_checked(o["path"], o["visible"])
            elif log := next((p for p, k in self.keys.items() if k == o["key"] and p.endswith("#cp")), None):
                self.tree.set_checked(log.removesuffix("#cp"), o["visible"])  # critical points shown earlier this session

    # ---- cubes and surfaces off the GUI thread ---------------------------------------------------------------
    def _big(self, o):
        paths = [o["path"]] + ([o["colour_by"]] if o.get("colour_by") else [])
        return sum(Path(p).stat().st_size for p in paths if Path(p).is_file() and not self.scene.cached(p)) > ASYNC_BYTES

    def _load_async(self, o):
        """Read a big cube (and the cube that colours it) or surface in a thread, then show it."""
        path = Path(o["path"])
        self.banner.say(f"Loading {path.name}…", "info", tag="loading")
        self.statusBar().showMessage(f"Loading {path.name}…")
        if o["kind"] == "cube":
            fn = lambda: [self.scene.preload(p) for p in (o["path"], o.get("colour_by")) if p]
        else:
            fn = lambda: (read_obj(path), *face_values(path))
        self._calls = getattr(self, "_calls", [])
        self._calls.append(Call(fn, lambda r, e: self._loaded(o, r, e), self))

    def _loaded(self, o, r, e):
        self.banner.clear("loading")
        self.statusBar().clearMessage()
        if e is not None:
            self.tree.set_checked(o["path"], False)
            return self.banner.say(f"Could not show {Path(o['path']).name}: {e}", "error")
        items = self.tree.items_for(o["path"])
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
        if p is not None and p.wf["id"] == "hirshfeld_surface" and getattr(self.scene, "crystal", None) is not None:
            self.task_banner.say(f"The crystal {Path(self.scene.crystal.source).name} is open: its molecule and the "
                                 "molecules around it can be the inputs.", "info", "Make asu.xyz and pack.xyz",
                                 lambda: self.hirshfeld_from_crystal(p), "hirshfeld")
        else:
            self.task_banner.clear("hirshfeld")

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
        self.task_banner.say(f"Wrote {asu.name} and {pack.name} ({radius:g} Å around the molecule) to {asu.parent}.",
                             "info", tag="hirshfeld")
        return asu, pack

    # ---- picking ---------------------------------------------------------------------------------------------
    def start_pick(self, p):
        self.picking, self._picked = p, []
        self._show_scene()
        self.banner.say("Click atoms in the 3D view (or select them, then “Use selection”); press Esc when done.", "info",
                        "Done", self.stop_pick, "pick", ("Use selection", self.use_selection))
        self._selection_changed(self.scene.selected_atoms())

    def stop_pick(self):
        if self.picking:
            self.picking, self._picked = None, []
            self.scene.highlight_atoms([])
            self.banner.clear("pick")

    def _atom_picked(self, i):
        if self.picking:
            self.picking.add_picked_atom(i)
            self._picked += [i] if i not in self._picked else []
            self.scene.highlight_atoms(self.scene.displayed(self._picked))

    def use_selection(self):
        """The atoms selected in the 3D view (as file / asymmetric-unit indices) go to the task's atom field."""
        for i in dict.fromkeys(self.scene.asu_index(i) for i in self.scene.selected_atoms()):
            self._atom_picked(i)

    def _selection_changed(self, sel):
        if self.picking and self.banner.tag == "pick":
            self.banner.extra.setEnabled(bool(sel))

    # ---- OCC's molecule --------------------------------------------------------------------------------------
    def _occ_wire(self, occ):
        if hasattr(occ, "structureChanged"):
            occ.structureChanged.connect(self._occ_structure)
        if hasattr(occ, "slot"):
            self.occ_use = QtWidgets.QPushButton("Use the molecule shown in the 3D view", visible=False)
            self.occ_use.setToolTip("Uses the selected atoms, or the whole molecule of the structure shown; written as an "
                                    ".xyz file next to its source when you press Run.")
            self.occ_use.clicked.connect(self._occ_use_view)
            lay = occ.slot.parentWidget().layout()
            lay.insertWidget(lay.indexOf(occ.slot) + 1, self.occ_use, 0, QtCore.Qt.AlignLeft)

    def _view_molecule(self):
        """OCC's molecule from the view and how it was chosen: the selected atoms; else for a crystal the complete
        molecule(s) of its asymmetric unit (never a cell, packing or cluster); else the structure shown. Whole
        molecules no longer carry the cell (which makes OCC warn about an incomplete asymmetric unit)."""
        s, sc = self.scene.structure, self.scene
        name, sel = Path(s.source).name, sc.selected_atoms()
        if sel:
            return Structure(s.z[sel], s.xyz[sel], None, s.source), f"{len(sel)} selected atoms from {name}"
        if sc.crystal is not None:
            m, o = complete_molecules(sc.crystal, sc.part)
            k = len(set(o.mol.tolist()))
            return (Structure(m.z, m.xyz, None, s.source),
                    f"{len(m.z)} atoms from {name}, {'one molecule' if k == 1 else f'{k} molecules'}")
        return s, f"{len(s.z)} atoms from {name}"

    def _occ_offer(self):
        if self.occ is not None and hasattr(self, "occ_use"):
            s, mine, sel = self.scene.structure, self.occ.structure(), self.scene.selected_atoms()
            self.occ_use.setVisible(s is not None and (mine is None or Path(mine.source) != Path(s.source)
                                                       or bool(sel) and len(sel) != len(mine.z)))

    def _occ_use_view(self):
        try:
            self._handing = True
            self.occ.set_structure(*self._view_molecule(), whole=not self.scene.selected_atoms())
        except OSError as e:
            self.banner.say(f"Could not hand the structure to OCC: {e}", "warning")
        finally:
            self._handing = False
        self._occ_offer()

    def _occ_structure(self, s):
        """OCC's molecule changed (an .xyz chosen there): the 3D view shows it."""
        if s is not None and not getattr(self, "_handing", False) and s is not self.scene.structure and len(s.z):
            self.save_scene()
            self.scene.set_structure(s)
            self._drop_foreign()
            self._show_scene()
            self.tree.set_structure(s.source, len(s.z))
            self.file_labels = s.labels
        self._occ_offer()
