"""The main window's results: what a job made shown in the 3D view, as a table or plot in the Results tab, and the
Project tree's clicks and menus."""
import itertools, os, re, subprocess
from pathlib import Path
import numpy as np
import shiboken6
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.crystal import sites
from nosgui.reaction import STATIONARY
from nosgui.results import LOG_TAIL, critical_points_for, cube_ending, esp_surface_values, parse_scf, read_face_values, read_log
from nosgui.runner import copy_methods
from nosgui.structure import Structure
from nosgui.workflow import command_line

VIEWABLE = {"salted_distance", "nbo", "fingerprint", "tsc", "table", "log", "charges", "bond_indices", "eqc", "interaction", "frequencies",
            "polarizability", "disorder", "bond_profile", "fractal", "critical_points", "basins", "pda", "reaction", "scan"}
POINTS = ("log", "critical_points", "basins")  # outputs whose critical points the 3D view draws
VECTORS = "Atomic dipole arrows"  # the scene key of the arrows a table asks for
ELECTRONS = "Electrons"  # the scene key of the arrangement a PDA table asks for
FRAMEWORK = "Energy framework"  # the scene key of the cylinders a pair-energy table asks for
REMOVE = "Remove from this list"  # Project tree menu: the files stay on disk


def points_of(o):
    """Critical points with positions of an output (its results JSON first, else its log)."""
    try:
        return [c for c in critical_points_for([o], o.get("since"))[0] if c.get("xyz")]
    except (OSError, ValueError):
        return []


class ResultsHost:
    """Mixin of main.Main: outputs to scene objects (keys), result tables, the tree's double-click and menu."""

    def points_once(self, outs):
        """The outputs without the critical-points JSON when the task's own row for its log already shows those points."""
        logged = any(points_of(o) for o in outs if o["kind"] == "log" and o.get("declared"))
        return [o for o in outs if not logged or o["kind"] != "critical_points"]

    def can_show(self, o):
        """True for what the 3D view draws: cubes, surfaces, logs and results JSON with critical points."""
        if o["kind"] in ("cube", "surface"):
            return True
        return o["kind"] in POINTS and bool(points_of(o))

    def key(self, o):
        """The scene name of an output: its file name (the Display panel shows it), with the folder when taken."""
        cp = o["kind"] in POINTS
        path = str(o["path"]) + ("#cp" if cp else "")
        if path not in self.keys:
            p, name = Path(o["path"]), Path(o["path"]).name + (" critical points" if cp else "")
            taken, k, n = set(self.keys.values()), name, 1
            while k in taken:
                k, n = f"{name} ({p.parent.name}{f' {n}' if n > 1 else ''})", n + 1
            self.keys[path] = k
        return self.keys[path]

    def shown_structure(self):
        """The structure file in the 3D view (resolved), or None."""
        s = self.scene.structure
        return str(Path(s.source).resolve()) if s is not None and s.source else None

    def display(self, o, on=True):
        """Shows (or hides) one output in the 3D view; returns its scene key. An output belongs to the structure its
        job ran on (o["structure"]; else the one shown when it is first drawn): drawn over another one, it says so."""
        key, path, cur = self.key(o), Path(o["path"]), self.shown_structure()
        opened = o.pop("opened", False) or not o.get("structure")  # an opened file: compared with the atoms once drawn
        o["structure"] = o.get("structure") or (str(Path(self.reading).resolve()) if self.reading else cur)
        if on and self.reading and o["structure"] == str(Path(self.reading).resolve()):  # drawn once its atoms are there
            o["opened"] = opened
            self._pending.append(o)
            self.tree.set_checked(o["path"], True)
            return key
        if on and cur and o["structure"] != cur:
            other = Path(o["structure"])
            self.banner.say(f"{path.name} was made for {other.name}, not for {Path(cur).name} shown now: it may not line "
                            "up with these atoms.", "info", f"Show {other.name}", lambda: self.open_path(other), "foreign")
        if on and key in self.scene.keys() and self.scene.stale(key):  # a rerun rewrote the file: draw it anew
            old = self.scene.objs[key]  # its layers (isovalues, colours, a second surface) are the user's: carry_layers
            look = o.get("look") or old.get("look") or {}
            o = {**o, "look": look, "colour_by": o.get("colour_by") or look.get("colour_by") or (old["drawn"] or old["layers"])[0]["colour_by"],
                 "_old": users_look(old)}
            self.scene.remove(key)
            self.statusBar().showMessage(f"{path.name} was rewritten by the last run: the 3D view shows the new one.", 15000)
        look = o.get("look", {})  # how the task's definition wants it drawn (WorkflowPanel.display_plan)
        how = {k: look[k] for k in ("layers", "opacity", "style", "colours") if k in look}
        if "both_signs" in look:
            how["pm"] = look["both_signs"]
        if key in self.scene.keys():
            self.scene.set_visible(key, on)
        elif on:
            mesh = self._meshes.pop(str(path), None)
            try:
                if o["kind"] in ("cube", "surface") and mesh is None and self._big(o):
                    self._load_async(o | {"opened": opened})  # shows it when read; the tick follows now
                elif o["kind"] == "cube":
                    self.scene.add_cube(key, path, colour_by=o.get("colour_by") or look.get("colour_by"), iso=look.get("iso"), **how)
                elif o["kind"] == "surface":
                    m, values, title = mesh or (None, *surface_values(o))
                    try:
                        # "centre" alone: the middle colour pinned there, the range the values' own (d_norm)
                        pin = {"centre": float(look["centre"]), "symmetric": False} if "centre" in look and "range" not in look else {}
                        self.scene.add_surface(key, path, values, title, mesh=m, cmap=look.get("cmap"), **pin,
                                               clim=not pin and values is not None and colour_range(values, look) or None, **how)
                    except (ValueError, IndexError):  # values that do not fit the mesh: draw it plain
                        self.scene.add_surface(key, path, mesh=m)
                elif o["kind"] in POINTS:
                    cps = points_of(o)
                    self.scene.add_points(key, [c["xyz"] for c in cps], [c["kind"] for c in cps], path=path, cps=cps)
                if key in self.scene.keys():
                    self.scene.objs[key]["look"] = look
                    if old := o.pop("_old", None):
                        self.scene.carry_layers(key, old)
            except Exception as e:  # unreadable file: say so, keep the window
                self.tree.set_checked(o["path"], False)
                self.tree.drop_unread(o["path"])
                return self.banner.say(f"Could not show {path.name}: {e}", "error", tag="file")
            self._show_scene()
            if opened and cur and key in self.scene.keys() and not self.scene.fits(key):
                n, m = self.scene.objs[key]["natoms"], len(self.scene.structure.z)
                self.banner.say((f"The atoms of {path.name} lie in other places than those of {Path(cur).name} shown now" if n == m else
                                 f"{path.name} holds {n} atoms, {Path(cur).name} shown now {m}") +
                                ": it may not line up with these atoms.", "info", tag="foreign")
        if key in self.scene.keys():
            self._opened(path)
            if cur is None and self.scene.structure is not None:  # a cube opened alone brings its own atoms
                self.tree.set_structure(self.scene.structure.source, len(self.scene.structure.z))
        self.owner[key] = o["structure"] or self.shown_structure()
        self.tree.set_checked(o["path"], on)
        self._offer_potential()
        return key

    def point_picked(self, row):
        """A critical point clicked in the 3D view: its row selected in every critical-point table open in Results."""
        from nosgui.views import CriticalPointsView
        for i in range(self.results.count()):
            w = self.results.widget(i)
            for t in [w] * isinstance(w, CriticalPointsView) + w.findChildren(CriticalPointsView):
                t.select_point(row["xyz"])

    def adjust_look(self, o):
        """Step 4's "Adjust the look": the output shown and selected, its controls on top of the Display tab."""
        if self.newer_instead(o):
            return
        key = self.display(o)
        if key in self.scene.keys():
            self.scene.select(key)
        self.side.setCurrentIndex(1)
        self.display_scroll.verticalScrollBar().setValue(0)

    def replace_earlier(self, j, outs):
        """A finished run: what earlier runs of the same task in the same folder show leaves the view, files this run
        rewrote are redrawn. A job without a task (All options, a step of the monitor) replaces none: they are any jobs."""
        meta, new = self.meta.get(j["id"], {}), {str(o["path"]) for o in outs}
        plan = p.display_plan(outs) if (p := meta.get("panel")) is not None and not meta.get("then_task") else None
        drawn = next((str(e["path"]) for e in plan or [] if e["primary"]), None)
        for e in self.queue.jobs:
            em = self.meta.get(e["id"], {})
            if e is j or e["cwd"] != j["cwd"] or (em.get("workflow"), em.get("part")) != (meta.get("workflow"), meta.get("part")) \
                    or not (meta.get("workflow") or meta.get("part")):
                continue
            if drawn and (was := em.pop("drew", drawn)) != drawn and was in new:  # what that run drew by itself makes room
                self.display({"kind": "cube", "path": Path(was)}, False)
            for o in e.get("outputs", []):
                key = self.keys.get(str(o["path"]) + ("#cp" if o["kind"] in POINTS else ""))
                if key in self.scene.keys() and str(o["path"]) not in new:
                    end = o["kind"] == "cube" and cube_ending(Path(o["path"]).stem)  # a DUSK job run again: its map has a new name
                    if end and (twin := next((x for x in outs if x["kind"] == "cube" and cube_ending(Path(x["path"]).stem) == end), None)):
                        twin["_old"] = users_look(self.scene.objs[key])
                    self.scene.remove(key)
                    self.tree.set_checked(o["path"], False)
        if plan is not None:  # what this run asks for, before anything is redrawn
            self._set_looks(plan)
        else:
            self._density_pair(outs)
        for o in outs:
            key = self.keys.get(str(o["path"]))
            if key in self.scene.keys() and self.scene.objs[key]["visible"] and self.scene.stale(key):
                self.display(o)

    def _density_pair(self, outs):
        """The density among the cubes of a run, to be coloured by the ESP when both were made; None without one."""
        cubes = [o for o in outs if o["kind"] == "cube"]
        rho = next((o for o in cubes if re.search(r"_rho(_WFN)?\.cubeb?$", str(o["path"]))), None)
        esp = next((o for o in cubes if re.search(r"_esp\.cubeb?$", str(o["path"]))), None)
        if rho and esp:
            rho["colour_by"] = str(esp["path"])
        return rho

    def _set_looks(self, plan):
        for e in plan:  # "Show" on any of them later draws it the same way
            e["output"]["look"] = {k: e[k] for k in ("colour_by", "values", "iso", "range", "cmap", "centre", "both_signs", "opacity", "style", "colours",
                                                        "layers") if k in e}

    def auto_show(self, outs):
        """For a job without a task definition (DUSK and its maps, All options): the density (coloured by the ESP when
        both were made), else the first map, surface or critical points; and the first table or plot in Results."""
        self.scene.pick_point()  # the card of an earlier run's point goes
        if first := self._density_pair(outs) or next((o for o in outs if self.can_show(o)), None):
            self.display(first)
        for o in sorted(outs, key=lambda o: o["kind"] != "reaction"):  # a path, not the vibrations of its first minimum
            if o["kind"] in VIEWABLE - {"table"} and self.open_view(o, quiet=True):
                break

    def show_plan(self, plan, meta=None):
        """A finished task as its definition says (WorkflowPanel.display_plan): the primary entry drawn with its look
        and selected in Display, every "table" entry opened in Results (the first one in front), without one the table of the
        "points" drawn; the rest stays listed."""
        self.scene.pick_point()  # the card of an earlier run's point goes
        self._set_looks(plan)
        if p := next((e for e in plan if e["primary"]), None):
            self.display(p["output"])
            if meta is not None:
                meta["drew"] = str(p["path"])  # see replace_earlier
        first, seen = None, set()
        shown = "table" if any(e["as"] == "table" for e in plan) else "points"
        for e in plan:
            if e["as"] == shown and e["path"] not in seen:
                seen.add(e["path"])
                w = self.open_view(e["output"], quiet=True, text=e["output"]["kind"] == "table")
                first = first or w
        if first is not None:
            self.results.setCurrentIndex(self.results.indexOf(first))

    def newer_instead(self, o):
        """True for an output whose file a later run wrote over: says so and offers that run's result, instead of showing
        its data under the old title. A job's log, no output of it, carries the job ("job"), which has the mark."""
        for j in self.queue.running_jobs():  # a long fit writes over the earlier one hours before it ends
            if not j.get("where"):  # one on the cluster writes here only at its end
                self.queue.mark_overwritten(j)
        if not (by := o.get("job", o).get("overwritten")):
            self.banner.clear("overwritten")
            return False
        self.tree.mark_overwritten()
        p = Path(o["path"])
        new = next((x for j in reversed(self.queue.ended) for x in j["outputs"] if Path(x["path"]) == p and not x.get("overwritten")), None)

        def show():
            self.banner.clear("overwritten")
            self.show_output(new) if new else self.open_path(p, remember=False)
        self.banner.say(f"“{o.get('declared') or o.get('label') or p.name}” of this run is gone: “{by}” ran later in the same folder "
                        f"and wrote over {p.name}.", "info", "Open the newer result", show, "overwritten")
        return True

    def show_output(self, o):
        if self.newer_instead(o):
            return
        if o["kind"] == "structure":  # an optimised geometry: shown as the structure
            return self.load_structure(o["path"])
        if self.can_show(o):
            self.display(o)
            self.tree.setCurrentItem([None, *self.tree.items_for(o["path"])][-1])  # the newest run's row
            if o["kind"] not in VIEWABLE and not o.get("scf_log"):
                return
        if o.get("scf_log"):  # the wavefunction a task's DUSK stage made: its SCF convergence in Results
            log, name = Path(o["scf_log"]), Path(o["path"]).name
            scf = {"kind": "scf", "path": log, "label": f"SCF convergence of {name}"}
            if log.is_file() and parse_scf(text_of(log, None) or "").get("toml") != name.removesuffix(".owf.fchk") + ".toml":
                scf["overwritten"] = next((j["title"] for j in [*(r for r in self.queue.running_jobs() if not r.get("where")), *reversed(self.queue.ended)]
                                           if j["argv"][:1] == ["-occ"] and Path(j["cwd"]) == log.parent), "Another DUSK calculation")
            return self.open_view(scf)
        self.open_view(o, quiet=self.can_show(o), text=True)

    def open_view(self, o, quiet=False, text=False):
        """Opens a table or plot of the output in the Results tab, in place of one of the same file opened before;
        quiet: no message when there is no view for it (one that cannot be read always says so); text: without a
        view, a text file opens as its text."""
        if not o.get("text") and self.newer_instead(o):
            return None
        mons = [] if o.get("plain") else [*getattr(self, "_xcw_lives", {}).values(), getattr(self, "_xcw_live", None)]  # running fits', the latest
        for live in [w for w in mons if w is not None and shiboken6.isValid(w)]:
            if live.tails[1].path == Path(o["path"]) and not any(j["id"] == live.job_id and j.get("overwritten") for j in self.queue.ended):
                break  # the monitor of a fit: kept, its selection too
        else:
            live = None
        if live is not None:
            if (i := self.results.indexOf(live)) < 0:  # closed while the fit ran
                i = self.results.addTab(live, "XCW monitor")
                self.results.setTabToolTip(i, str(o["path"]))
                live.show()
                self._results_empty()
            self.results.setCurrentIndex(i)
            self._reveal(self.bottom_dock)
            self.show_bottom(2)
            return live
        if o["kind"] == "frequencies":
            self.freq_geometry(Path(o["path"]))
        if o["kind"] == "tsc" and not o.get("cif") and str(self.shown_structure()).lower().endswith(".cif"):
            o = {**o, "cif": self.shown_structure()}  # ids it does not match stay ids
        try:
            w = None if o.get("plain") or o.get("as_text") else self._disorder_view(o["path"]) if o["kind"] == "disorder" else self.view_for(o)
        except Exception as e:  # a result file the parser cannot read: say so (quiet or not), keep the window
            self.banner.say(f"Could not read {Path(o['path']).name}: {e}", "error", tag="file")
            return None
        title = o.get("declared") or o.get("label") or Path(o["path"]).name  # the task's words when a task made it
        end = False
        if w is None and (text or o["kind"] in ("table", "log") and not quiet) and (body := o.get("text") or text_of(o["path"])) is not None:
            title = f"{title} (text)"
            size = 0 if o.get("text") else Path(o["path"]).stat().st_size
            if size > TEXT and Path(o["path"]).suffix.lower().endswith("log"):  # what matters is at a log's end
                body, end = read_log(o["path"]), True
                title += f", shortened: the last {LOG_TAIL >> 20} MB" if size > LOG_TAIL else ""
            elif size > TEXT:
                title += f", shortened: the first {TEXT // 1000} kB"
            w = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
            w.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
            w.setPlainText(body)
            if end or o.get("plain"):
                w.moveCursor(QtGui.QTextCursor.End)
        if w is None:
            if not quiet:
                self.banner.say(f"There is no table or plot for {Path(o['path']).name}, and it is not a text file.", "info", tag="file")
            return None
        of = self.table_molecule(o)  # views send 0-based atoms of this file: the 3D view may show another one (_table_atoms)
        for name, slot in (("atomsSelected", lambda idx, w=w: self._mark_table(w, of, idx)),
                           ("colourAtomsRequested", lambda *a, w=w: self._colour_table(w, of, *a)),
                           ("pointSelected", self.scene.centre_on), ("pointSelected", self.scene.mark_point),
                           ("outputRequested", self.show_output),
                           ("frameworkRequested", lambda spec, w=w: self.show_framework(spec, w)),
                           ("electronsRequested", self.show_electrons),
                           ("partsMarked", lambda pairs, over, w=w: self._mark_parts(w, pairs, over)), ("disorderRunRequested", self.run_disorder),
                           ("taskRequested", lambda wid, carry: (self.show_workflow(wid, carry=carry), carry.get("note") and
                                                                self.task_banner.say(carry["note"], "warning", tag="rerun"))),
                           ("vectorsRequested", lambda xyz, v, t, w=w: self.show_vectors(xyz, v, t, w, of)),
                           ("animateRequested", lambda v, t: self.scene._ask_animation(v, t)),
                           ("pathRequested", lambda xs, t: self.scene._ask_animation(title=t, path=xs)),
                           ("geometryRequested", lambda z, xyz, t: self.show_geometry(o["path"], z, xyz, t))):
            if hasattr(w, name):  # each view has the signals it needs
                getattr(w, name).connect(slot)
        w.destroyed.connect(lambda *_: self._table_gone(w))
        if hasattr(w, "stepRequested"):  # the XCW monitor
            w.stepRequested.connect(lambda action, path, w=w: self.xcw_step(w, action, path))
            w.use_settings(self.settings)
            w.roomRequested.connect(self.xcw_room)
            if not getattr(self, "_xcw_watch", False):  # the last monitor closed: the dock's height goes back
                self._xcw_watch = True
                self.results.closed.connect(lambda: not any(hasattr(self.results.widget(i), "stepRequested")
                                                            for i in range(self.results.count())) and self.xcw_room(None))
        tip = f"{o['path']}{' (text)' if o.get('plain') else ''}{' of the run at ' + o['run'] if 'run' in o else ''}"
        for i in range(self.results.count() - 1, -1, -1):  # the same file again (a rerun): its old view goes
            if self.results.list.item(i).toolTip() == tip:
                self.results.removeTab(i, delete=True)
        self.results.setCurrentIndex(self.results.addTab(w, title))
        self.results.setTabToolTip(self.results.currentIndex(), tip)
        self._results_empty()
        self._reveal(self.bottom_dock)
        self.show_bottom(2)
        if hasattr(w, "electronsRequested"):  # closing the table takes its electrons away, not those a later table drew
            mine = self._electrons_of = object()
            w.destroyed.connect(lambda *_: self._electrons_of is mine and shiboken6.isValid(self.scene.undo) and self.show_electrons(None))
            w.start()
        if hasattr(w, "geometryRequested"):  # its structures are of the file, not of the molecule shown
            w.start()
            QtCore.QTimer.singleShot(0, lambda: self.bottom_dock.height() < 0.45 * self.height() and self.xcw_room(0.5))
        return w

    def table_molecule(self, o):
        """The file whose atoms a table numbers (resolved): the wavefunction its job read, else the structure it belongs to, else,
        for a file opened on its own, the structure shown (or being read) now."""
        j = o.get("job", {})
        it = o["path"] if o["kind"] == "disorder" else o.get("molecule") or job_wavefunction(j) or o.get("structure") or \
            self.meta.get(j.get("id"), {}).get("structure") or self.reading or self.shown_structure()
        return it and str(Path(it).resolve())

    # ---- XCW: the monitor follows a running fit; a clicked step is drawn or carried on ----------------------------
    def xcw_started(self, j):
        if "-do_XCW" not in j["argv"] or j.get("where"):  # on the cluster: its files come at the end
            return
        self._xcw_live = None  # a new run gets a new monitor
        for path, key in list(self.keys.items()):  # an earlier run's step drawings in this folder are out of date
            p = Path(path)
            if p.name.startswith("NA2_") and p.parent.resolve() == Path(j["cwd"]).resolve() and key in self.scene.keys():
                self.scene.remove(key)
                self.tree.set_checked(p, False)
        w = self.open_view({"kind": "log", "path": j["log"], "view": "xcw_lambda", "label": "XCW monitor", "since": j["started"],
                            **xcw_files(j)}, quiet=True)
        if w is not None:
            w.job_id = j["id"]
            w.follow(True)
            w.progress.connect(lambda text, frac, id=j["id"]: self._xcw_progress(id, text, frac))
            w.stopRequested.connect(lambda reason, id=j["id"]: self.queue.stop(id, reason))
            w.targetReached.connect(lambda text, title=j["title"]: self.notify(title, text + "."))
            self._xcw_live = w  # the latest; every running fit's own in _xcw_lives
            self._xcw_lives = {**getattr(self, "_xcw_lives", {}), j["id"]: w}
            # after open_view's own sizing (queued as well): half the window, unless the user gave it more already
            QtCore.QTimer.singleShot(0, lambda: self.bottom_dock.height() < 0.45 * self.height() and self.xcw_room(0.5))

    def freq_geometry(self, path):
        """The modes' arrows start at the geometry of the Hessian ([FR-COORD]): show the run's <stem>.opt.xyz when it is
        that geometry (an optimisation's), and leave the view alone otherwise (a frequency run at its input). The minima
        and transition states of a search are in no other file: their own coordinates are shown."""
        from nosgui.results import read_freq_molden
        from nosgui.structure import ELEMENTS, load_structure
        opt = path.with_name(path.name.removesuffix(".freq.molden") + ".opt.xyz")
        try:
            if STATIONARY.search(path.name):
                d = read_freq_molden(path)
                return self.show_geometry(path, [ELEMENTS[s][0] for s in d["symbols"]], d["xyz"])
            if not opt.is_file() or Path(str(self.shown_structure())).resolve() == opt.resolve():
                return
            xyz, s = read_freq_molden(path)["xyz"], load_structure(opt)
            if s.xyz.shape == xyz.shape and float(abs(s.xyz - xyz).max()) < 1e-3:  # both in bohr
                self.load_structure(opt)
        except (OSError, ValueError, KeyError):  # open_view says so
            pass

    def show_geometry(self, path, z, xyz, title=""):
        """A structure out of a result file (a point of a path or scan, xyz in bohr) in the 3D view, seen from where the
        one before of the same file was."""
        cam = self.scene.camera_state() if self.shown_structure() == str(Path(path).resolve()) else None
        self._loading = self.reading = None  # a file still being read would replace it
        self.save_scene()
        s = Structure(np.asarray(z), np.asarray(xyz, float), None, Path(path), picked=True)
        self.scene.set_structure(s)
        if cam:
            self.scene.set_camera_state(cam)
        self._drop_foreign()
        self._show_scene()
        self.tree.set_structure(path, len(s.z))
        self.labelled = s
        self._view_changed()
        if title:
            self.statusBar().showMessage(f"{title} of {Path(path).name}", 15000)

    def xcw_room(self, frac):
        """The Results dock at frac of the window's height for the XCW monitor; None gives back the height it had."""
        prev = getattr(self, "_xcw_prev", None)
        if frac is None:
            self._xcw_prev = None
            return prev is not None and self.resizeDocks([self.bottom_dock], [prev], QtCore.Qt.Vertical)
        self._xcw_prev = self.bottom_dock.height() if prev is None else prev
        self.resizeDocks([self.bottom_dock], [int(self.height() * frac)], QtCore.Qt.Vertical)

    def xcw_groups(self, j, outs):
        """An XCW job's files of one lambda step under one node in the Project tree, with the step's GooF; its logs
        carry the settings and CIF of the command line."""
        if "-do_XCW" not in j["argv"]:
            return self._xcw_difference(j, outs)
        from nosgui.xcw_monitor import HALF, XcwLog
        m = XcwLog()
        m.feed(text_of(j["log"], None) or "")  # the rows are near the end
        for o in outs:
            if o["kind"] == "log":  # its monitor, opened later from the tree, knows the planned scan and the cell
                o.update(xcw_files(j))
            if t := re.match(r"NA2_(\d{7,})", Path(o["path"]).name):
                lam = int(t[1]) / 1e6  # the row's lambda is logged with fewer digits than the file's name has
                r = min(((abs(k - lam), r) for k, r in m.rows.items() if abs(k - lam) <= HALF), default=(0, None),
                        key=lambda d: d[0])[1]
                o["group"], o["group_note"] = f"λ = {lam:g}", f"GooF {r['goof']:.2f}" if r else ""

    def _xcw_difference(self, j, outs):
        """The map of xcw_step's difference job names its lambda; the densities of its two copies are the steps' own again."""
        cube = getattr(self, "_xcw_draw", {}).get(j["id"])
        if cube is None or not cube.stem.endswith("_diff"):
            return
        twins = [cube.with_name(cube.name.replace("_diff", "_rho")), cube.with_name(cube.name.split("_minus_")[0] + "_copy_rho.cube")]
        for twin in twins:
            try:
                twin.unlink(missing_ok=True)
            except OSError:
                pass
        for some in (outs, j["outputs"]):
            some[:] = [o for o in some if Path(o["path"]).name not in {t.name for t in twins}]
        for o in outs:
            if Path(o["path"]).name == cube.name:
                o["look"] = {"iso": 0.003}
                o["label"] = f"Density change, λ = {int(cube.name.split('_')[1]) / 1e6:g}"

    def _xcw_progress(self, id, text, frac):
        """A fit's progress to its task; to the Log tab's bar only for the queue's job (one beside it has none)."""
        if not any(j["id"] == id for j in self.queue.running_jobs()):
            return
        if (j := self.queue.current) and j["id"] == id:
            self._progress(text, frac)
        if (p := self.meta.get(id, {}).get("panel")) is not None and p.job == "running":
            p.set_job_state("running", text, frac)

    def xcw_finished(self, j):
        """The live monitor of this job stops reading; a density job of a clicked step draws its map."""
        w = getattr(self, "_xcw_lives", {}).pop(j["id"], None)
        if w is not None and shiboken6.isValid(w):
            if j["status"] == "cancelled":
                w.refresh()
                at = "" if (run := w.model.running()) is None else f" at λ = {run:g}"
                w.stop_note = f"Cancelled{at}. " + ("The finished steps keep their files." if w.model.rows else "No step was finished.")
            w.follow(False)
        cube = getattr(self, "_xcw_draw", {}).pop(j["id"], None)
        if cube is None or j["status"] != "done" or not self._here(self.meta.get(j["id"], {})):
            return
        for o in j["outputs"]:
            if o["kind"] == "cube":
                self.display(o, Path(o["path"]).resolve() == cube.resolve())
        if cube.stem.endswith("_diff"):  # not under the step's density
            rho = cube.with_name(cube.name.split("_minus_")[0] + "_rho.cube")
            if self.keys.get(str(rho)) in self.scene.keys():
                self.display({"kind": "cube", "path": rho}, False)
        self.show_bottom(2)  # back to the monitor the step was chosen in

    def xcw_step(self, w, action, path):
        """A step chosen in the XCW monitor: its density or its change against lambda 0 in the 3D view (computed in the
        job folder first), its form-factor table, or another task on its wavefunction."""
        p = Path(path)
        if action == "table":
            return self.open_view({"kind": "tsc", "path": p, "cif": w.cif or self.shown_structure()})
        if action.startswith("next:"):
            return self.show_workflow(action[5:], carry={"inputs": {"wfn": str(p)}, "options": {}})
        ref = p.with_name("NA2_0000000.wfn")
        # NoSpherA2 names the difference after the reference alone: a copy of that per step gives each step its own map. It
        # writes both densities too: the step is copied as well, so that its own _rho.cube, a result of its own, stays
        copy = p.with_name(f"{p.stem}_minus_{ref.stem.removeprefix('NA2_')}.wfn")
        cube = p.with_name(f"{p.stem}_rho.cube" if action == "density" else f"{copy.stem}_diff.cube")
        wfn, extra, stage = (p, ["-rho"], ()) if action == "density" else \
            (own := p.with_name(f"{p.stem}_copy.wfn"), ["-density_difference", copy.name], [(ref, copy), (p, own)])
        what = "Density" if action == "density" else "Density change against λ = 0"
        title = f"{what} of XCW step {p.stem}"
        if any(j["title"] == title and Path(j["cwd"]) == p.parent and j["status"] in ("queued", "running") for j in self.queue.jobs):
            return self.banner.say(f"“{title}” is already in the job queue: its map is drawn when it is done.", "info", tag="job")
        if action == "density" and cube.is_file() and cube.stat().st_mtime >= p.stat().st_mtime:
            return self.display({"kind": "cube", "path": cube})
        if id := self._queue(p.parent, ["-wfn", wfn.name, *extra, "-resolution", "0.2", "-radius", "2", "-out", "xcw_maps.log"],
                             title, stage=stage, where=False):
            self.meta[id].update({"workflow": None, "inputs": {}, "here": True})
            self._xcw_draw = {**getattr(self, "_xcw_draw", {}), id: cube}
            if next(j for j in self.queue.jobs if j["id"] == id)["status"] == "queued":
                self.banner.say(f"“{title}” waits in the job queue: it starts when the running job has ended.", "info", tag="job")

    def show_vectors(self, xyz, vectors, title, view=None, of=None):
        """A table's arrows (atomic dipoles) in the 3D view; vectors None removes them. They belong to the molecule
        shown (another one replaces them away, _drop_foreign) and to the table that drew them (closing it removes them).
        xyz None: they start at the atoms of the table's molecule `of`."""
        self._late.pop("arrows", None)
        if vectors is None:
            return VECTORS in self.scene.keys() and self.scene.remove(VECTORS)
        if xyz is None and of not in (None, self.shown_structure()) and self.scene.structure is not None:
            at = self._table_atoms(of)
            if at is None:
                self._late["arrows"] = lambda: shiboken6.isValid(view) and self.show_vectors(None, vectors, title, view, of)
                return
            if isinstance(at, str):
                self._untick(view, "arrows")
                return self._table_refused(at, of)
            if hasattr(own := self._own_atoms(of), "xyz") and len(own.xyz) == len(vectors):
                xyz = own.xyz
        self.scene.add_vectors(VECTORS, xyz, vectors, title)
        if VECTORS in self.scene.keys():
            self.owner[VECTORS] = self.shown_structure()
            if view is not None:
                self._vectors_of = mine = id(view)
                view.destroyed.connect(lambda *_: self._vectors_of == mine and shiboken6.isValid(self.scene.undo) and self.show_vectors(None, None, ""))
        self._show_scene()

    # ---- disorder: two parts compared ------------------------------------------------------------------------------
    def compare_parts(self):
        """The Crystal box's "Compare parts…": the comparison of the CIF shown, in Results."""
        if (c := self.scene.crystal) is None or not any(len(s) > 1 for s in sites(c)):
            return self.banner.say("There are no disorder parts to compare: open a CIF whose atoms carry PART numbers "
                                   "(_atom_site_disorder_group).", "info")
        if self.scene.part is not None:  # both parts in sight
            self.scene.set_crystal_view(part=None)
        if (w := self.open_view({"kind": "disorder", "path": Path(c.source), "label": f"Disorder parts of {Path(c.source).name}"})) is not None:
            # after open_view's own sizing (activate: until then the height is the one before it): its settings and tables need more
            QtCore.QTimer.singleShot(0, lambda: (self.layout().activate(), self.bottom_dock.height() < 0.4 * self.height() and self.xcw_room(0.45)))
        return w

    def _disorder_view(self, path):
        from nosgui.disorder_view import DisorderView
        w = DisorderView(path, self.dll)
        self._parts_of = mine = object()  # closing it takes its lines away, not a later one's (its colours: _table_gone)
        w.destroyed.connect(lambda *_: self._parts_of is mine and shiboken6.isValid(self.scene.undo) and self.scene.mark_parts())
        return w

    def _mark_parts(self, w, pairs, over):
        if self.shown_structure() == str(Path(w.c.source).resolve()):  # not over another molecule
            self.scene.mark_parts(pairs, over)

    def run_disorder(self, chains):
        """Each part's runs one after another (disorder.jobs); the open comparison reads them as they finish."""
        cif = self.sender_cif()
        for chain in chains:
            first, *then = chain
            if id := self._queue(first["cwd"], first["argv"], first["title"], where=False):  # one part needs the other's files
                self.meta[id].update({"disorder": cif, "part": first["title"], "then": then, "structure": cif})
        self._disorder_follow()

    def sender_cif(self):
        w = next((w for w in self._disorder_views() if w is self.sender()), None) or next(iter(self._disorder_views()), None)
        return str(Path(w.c.source).resolve()) if w is not None else self.shown_structure()

    def _disorder_views(self):
        from nosgui.disorder_view import DisorderView
        return [w for i in range(self.results.count()) if isinstance(w := self.results.widget(i), DisorderView)]

    def _disorder_follow(self, j=None):
        """The comparisons open: what has been made is read, what is still to come counted."""
        for w in self._disorder_views():
            cif = str(Path(w.c.source).resolve())
            left = sum(1 + len(self.meta[x["id"]].get("then") or []) for x in self.queue.jobs
                       if x["status"] in ("queued", "running") and self.meta.get(x["id"], {}).get("disorder") == cif)
            if j is not None and self.meta.get(j["id"], {}).get("disorder") == cif:
                w.refresh()
                failed = j["status"] not in ("done", "cancelled")
                w.set_busy(left, f"{j['title']} failed; the log says why." if failed else "")
                if not left and not failed:  # the runs had put the log in front
                    self.results.setCurrentIndex(self.results.indexOf(w))
                    self.show_bottom(2)
            elif left:
                w.set_busy(left)

    def show_electrons(self, a):
        """The electrons of an arrangement a PDA table has chosen, its cores left out; None removes them. Like the arrows
        they belong to the molecule shown and to the table that drew them."""
        if a is None:
            return ELECTRONS in self.scene.keys() and self.scene.remove(ELECTRONS)
        keep = [i for i, e in enumerate(a["electrons"]) if e["kind"] != "core"]
        new = {i: k for k, i in enumerate(keep)}
        self.scene.add_electrons(ELECTRONS, [a["electrons"][i] for i in keep], [(new[i], new[j]) for i, j in a["coupled"] if i in new and j in new],
                                 f"Arrangement {a['nr']}: {a['percent']:.1f} %", a["spot"])
        self.owner[ELECTRONS] = self.shown_structure()
        self._show_scene()

    def show_framework(self, spec, view=None):
        """A pair-energy table's energy framework in the 3D view (InteractionView.frameworkRequested); None removes it.
        Like the arrows it belongs to the structure shown and to the table that drew it."""
        if spec is None:
            return FRAMEWORK in self.scene.keys() and self.scene.remove(FRAMEWORK)
        new = FRAMEWORK not in self.scene.keys()
        self.scene.add_framework(FRAMEWORK, spec["pairs"], spec["component"], spec["scale"], spec["cutoff"])
        self.scene.pick_pair(FRAMEWORK, spec.get("pick"))
        self.owner[FRAMEWORK] = self.shown_structure()
        if view is not None and new:
            self._framework_of = mine = id(view)
            view.destroyed.connect(lambda *_: self._framework_of == mine and shiboken6.isValid(self.scene.undo) and self.show_framework(None))
            self._show_scene()

    def _results_empty(self):
        self.results_stack.setCurrentIndex(1 if self.results.count() else 0)

    def _tree_clicked(self, it, col):
        d = it.data(0, QtCore.Qt.UserRole)
        if d and d[0] == "output" and not d[1].get("overwritten"):
            key = self.key(d[1])
            if key in self.scene.keys():
                self.scene.select(key)
                self.side.setCurrentIndex(1)

    def _tree_double(self, it, col):
        d = it.data(0, QtCore.Qt.UserRole)
        if d and d[0] == "output":
            self.show_output(d[1])
        elif d and d[0] == "file":
            self.open_path(d[1], remember=False)
        elif d and d[0] == "job":
            self.show_bottom(1)

    def _tree_remove(self, it):
        """A finished job or an opened file leaves the Project tree, the 3D view and the job list; its files stay."""
        d = it.data(0, QtCore.Qt.UserRole)
        for o in self.tree.remove_node(it):
            if not self.tree.items_for(o["path"], own=True) and (key := self.key(o)) in self.scene.keys():
                self.scene.remove(key)
        if d[0] == "job" and (j := next((x for x in self.queue.jobs if x["id"] == d[1]), None)):
            self.queue.jobs.remove(j)
            self.queue.changed.emit()
        self.refresh_folder(True)  # its files are the folder's again

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        d = it and it.data(0, QtCore.Qt.UserRole)
        if not d:
            return
        m = QtWidgets.QMenu(self)
        if d[0] == "job":
            j = next((x for x in [*self.queue.jobs, *self.queue.ended] if x["id"] == d[1]), None)  # ended: also after "Clear finished"
            if j is not None:
                m.addAction("Show in folder", lambda: show_in_folder(j["cwd"]))
                m.addAction("Open log", lambda: self.show_job_log(j) if j.get("where") and (j["status"] == "running" or not Path(j["log"]).is_file()) else self.open_view({"kind": "log", "path": j["log"], "label": "Log", "job": j}) if j.get("log") else None)
                m.addAction("Run again with these settings…", lambda: self._job_rerun(j))
                m.addAction("Copy command", lambda: QtWidgets.QApplication.clipboard().setText(command_line(j["argv"])))
                if j["status"] in ("done", "stopped") and j.get("record"):
                    m.addAction("Copy for methods", lambda: copy_methods(j["record"]) or self.statusBar().showMessage(
                        f"The run record {j['record'].name} could not be read.", 15000))
            if j is not None and j["status"] in ("queued", "running"):
                m.addAction("Cancel", lambda: self.queue.cancel(j["id"]))
            else:
                m.addAction(REMOVE, lambda: self._tree_remove(it))
        else:
            o = d[1] if d[0] == "output" else {"path": d[1]}
            if d[0] == "file" and Path(o["path"]).is_file():
                m.addAction("Open", lambda: self.open_path(o["path"], remember=False))
            m.addAction("Show in folder", lambda: show_in_folder(o["path"]))
            if d[0] == "output":
                key = self.key(o)
                if key in self.scene.keys():
                    m.addAction("Remove from view", lambda: (self.scene.remove(key), self.tree.set_checked(o["path"], False)))
                m.addAction("Open table or text", lambda: self.open_view(o, text=True))
                m.addAction("Open as text", lambda: self.open_view({**o, "as_text": True}, text=True))  # the file itself, table or not
                if it.parent() is self.tree.opened:
                    m.addAction(REMOVE, lambda: self._tree_remove(it))
        m.exec(self.tree.viewport().mapToGlobal(pos))


def job_wavefunction(j):
    """The wavefunction file a job's command line reads (its tables number the atoms as this file does), or None."""
    a = j.get("argv", [])
    p = Path(j["cwd"], a[a.index("-wfn") + 1]) if "-wfn" in a[:-1] else None
    return p if p is not None and p.is_file() else None


def eqc_fragments(j):
    """The atoms (0-based) of each fragment of an EQC job's command line, "-eqc_frag 0,2-4 0 2 1,5-7 0 2"."""
    a = j["argv"]
    if "-eqc_frag" not in a:
        return []
    ends = lambda part: [int(x) for x in part.split("-")]
    rows = itertools.takewhile(lambda x: re.fullmatch(r"-?\d[\d,-]*", x), a[a.index("-eqc_frag") + 1:])
    return [[i for part in atoms.split(",") for i in range(ends(part)[0], ends(part)[-1] + 1)] for atoms in list(rows)[::3]]


def xcw_files(j):
    """The settings file and the CIF named in an XCW job's command line."""
    a = j["argv"]
    arg = lambda f: str(Path(j["cwd"], a[a.index(f) + 1])) if f in a[:-1] else None
    return {"settings": arg("-XCW_settings"), "cif": arg("-cif"), "excited": "-xcw_excited" in a}


TEXT = 400_000  # bytes of a text file that are shown


def text_of(path, limit=TEXT):
    """The start of a text file, or None for a binary one (a NUL byte) or one that cannot be read."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit)
    except OSError:
        return None
    return None if b"\0" in data[:4096] else data.decode("utf-8", "replace")


def users_look(obj):
    """What SceneView.carry_layers needs of a scene object that is about to be replaced."""
    return {k: obj[k] for k in ("layers", "active", "drawn")}


def surface_values(o):
    """(per-face values, title) of a surface output: the column its look names ({"path", "column"}), else face_values."""
    v = o.get("look", {}).get("values")
    try:
        return (read_face_values(v["path"])[v["column"]], _title(v["column"])) if v else face_values(o["path"])
    except (OSError, ValueError, KeyError):
        return face_values(o["path"])


def _title(column):
    """The colour bar's title for a column of per-face values: the quantity with its unit where it is known."""
    return {"signed_rho": "sign(λ₂)ρ (e/bohr³)"}.get(column, column.replace("_", " "))  # as the cube of it is titled


def colour_range(values, look):
    """The colour range a look asks for: "range", or symmetric about "centre" (d_norm: white at 0); None: the view's."""
    if "range" in look:
        return tuple(look["range"])
    if "centre" in look and len(values):
        c = float(look["centre"])
        r = float(max(abs(values.max() - c), abs(values.min() - c))) or 1.0
        return c - r, c + r
    return None


def face_values(obj):
    """Per-face values for a surface from the .dat NoSpherA2 writes beside it: (values, title) or (None, "")."""
    obj = Path(obj)
    if obj.stem.startswith("Hirshfeld_surface"):
        col = {"norm": "d_norm", "i": "d_i", "e": "d_e"}.get(obj.stem.rsplit("_", 1)[-1])
        if col is None:  # e.g. the ESP surface carries its own colours
            return None, ""
        dat = obj.with_name("Hirshfeld_surface.dat")
    else:
        col, dat = None, obj.with_suffix(".dat")
    if not dat.is_file():  # the ESP-coloured density surface has colours only: its values are read back from them
        v = esp_surface_values(obj) if obj.stem.endswith("_esp") else None
        return (None, "") if v is None else (v, "ESP (Eh/e)")
    try:
        cols = read_face_values(dat)
    except (OSError, ValueError):
        return None, ""
    name = col if col in cols else next(iter(cols), None)
    return (cols[name], _title(name)) if name else (None, "")


def show_in_folder(path):
    p = Path(path)
    if os.name == "nt" and p.is_file():
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))
