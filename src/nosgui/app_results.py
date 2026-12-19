"""The main window's results: what a job made shown in the 3D view, as a table or plot in the Results tab, and the
Project tree's clicks and menus."""
import os, re, subprocess
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.results import parse_critical_points, read_face_values, read_log
from nosgui.workflow import command_line

VIEWABLE = {"nbo", "fingerprint", "tsc", "table", "log"}


class ResultsHost:
    """Mixin of main.Main: outputs to scene objects (keys), result tables, the tree's double-click and menu."""

    def can_show(self, o):
        """True for what the 3D view draws: cubes, surfaces, logs with critical points."""
        if o["kind"] in ("cube", "surface"):
            return True
        if o["kind"] == "log":
            try:
                return any(c.get("xyz") for c in parse_critical_points(read_log(o["path"])))
            except OSError:
                return False
        return False

    def key(self, o):
        """The scene name of an output: its file name (the Display panel shows it), with the folder when taken."""
        path = str(o["path"]) + ("#cp" if o["kind"] == "log" else "")
        if path not in self.keys:
            p, name = Path(o["path"]), Path(o["path"]).name + (" critical points" if o["kind"] == "log" else "")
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
        opened = cur and not o.get("structure")  # an opened file: compared with the atoms once drawn
        o["structure"] = o.get("structure") or cur
        if on and self.reading and o["structure"] == str(Path(self.reading).resolve()):  # drawn once its atoms are there
            self._pending.append(o)
            self.tree.set_checked(o["path"], True)
            return key
        if on and cur and o["structure"] != cur:
            other = Path(o["structure"])
            self.banner.say(f"{path.name} was made for {other.name}, not for {Path(cur).name} shown now: it may not line "
                            "up with these atoms.", "info", f"Show {other.name}", lambda: self.open_path(other), "foreign")
        if on and key in self.scene.keys() and self.scene.stale(key):  # a rerun rewrote the file: draw it anew
            o = {**o, "colour_by": o.get("colour_by") or self.scene.objs[key]["colour_by"]}
            self.scene.remove(key)
            self.statusBar().showMessage(f"{path.name} was rewritten by the last run: the 3D view shows the new one.", 15000)
        if key in self.scene.keys():
            self.scene.set_visible(key, on)
        elif on:
            mesh = self._meshes.pop(str(path), None)
            try:
                if o["kind"] in ("cube", "surface") and mesh is None and self._big(o):
                    self._load_async(o)  # shows it when read; the tick follows now
                elif o["kind"] == "cube":
                    self.scene.add_cube(key, path, colour_by=o.get("colour_by"))
                elif o["kind"] == "surface":
                    m, values, title = mesh or (None, *face_values(path))
                    try:
                        self.scene.add_surface(key, path, values, title, mesh=m)
                    except (ValueError, IndexError):  # values that do not fit the mesh: draw it plain
                        self.scene.add_surface(key, path, mesh=m)
                elif o["kind"] == "log":
                    cps = [c for c in parse_critical_points(read_log(path)) if c.get("xyz")]
                    self.scene.add_points(key, [c["xyz"] for c in cps], [c["kind"] for c in cps], path=path)
            except Exception as e:  # unreadable file: say so, keep the window
                self.tree.set_checked(o["path"], False)
                return self.banner.say(f"Could not show {path.name}: {e}", "error")
            self._show_scene()
            if opened and key in self.scene.keys() and not self.scene.fits(key):
                self.banner.say(f"{path.name} holds {self.scene.objs[key]['natoms']} atoms, {Path(cur).name} shown now "
                                f"{len(self.scene.structure.z)}: it may not line up with these atoms.", "info", tag="foreign")
        self.owner[key] = o["structure"] or self.shown_structure()  # a cube opened alone brings its own atoms
        self.tree.set_checked(o["path"], on)
        return key

    def adjust_look(self, o):
        """Step 4's "Adjust the look": the output shown and selected, its controls on top of the Display tab."""
        key = self.display(o)
        if key in self.scene.keys():
            self.scene.select(key)
        self.side.setCurrentIndex(1)
        self.display_scroll.verticalScrollBar().setValue(0)

    def replace_earlier(self, j, outs):
        """A finished run: what earlier runs of the same task in the same folder show leaves the view, files this run
        rewrote are redrawn."""
        meta, new = self.meta.get(j["id"], {}), {str(o["path"]) for o in outs}
        for e in self.queue.jobs:
            if e is j or e["cwd"] != j["cwd"] or self.meta.get(e["id"], {}).get("workflow") != meta.get("workflow"):
                continue
            for o in e.get("outputs", []):
                key = self.keys.get(str(o["path"]) + ("#cp" if o["kind"] == "log" else ""))
                if key in self.scene.keys() and str(o["path"]) not in new:
                    self.scene.remove(key)
                    self.tree.set_checked(o["path"], False)
        for o in outs:
            key = self.keys.get(str(o["path"]))
            if key in self.scene.keys() and self.scene.objs[key]["visible"] and self.scene.stale(key):
                self.display(o)

    def auto_show(self, outs):
        """The first thing worth seeing: the density (coloured by the ESP when both were made), else the first map,
        surface or critical points; and the first table or plot in Results."""
        cubes = [o for o in outs if o["kind"] == "cube"]
        rho = next((o for o in cubes if re.search(r"_rho(_WFN)?\.cubeb?$", str(o["path"]))), None)
        esp = next((o for o in cubes if re.search(r"_esp\.cubeb?$", str(o["path"]))), None)
        if rho and esp:
            self.display({**rho, "colour_by": str(esp["path"])})
        elif first := rho or next((o for o in outs if self.can_show(o)), None):
            self.display(first)
        for o in outs:
            if o["kind"] in VIEWABLE - {"table"} and self.open_view(o, quiet=True):
                break

    def show_output(self, o):
        if self.can_show(o):
            self.display(o)
            self.tree.setCurrentItem((self.tree.items_for(o["path"]) or [None])[0])
        if o["kind"] in VIEWABLE:
            self.open_view(o, quiet=self.can_show(o))

    def open_view(self, o, quiet=False):
        """Opens a table or plot of the output in the Results tab; quiet: no message when there is none."""
        try:
            w = self.view_for(o) if self.view_for else None
        except Exception as e:  # a result file the parser cannot read: say so, keep the window
            if not quiet:
                self.banner.say(f"Could not read {Path(o['path']).name}: {e}", "error")
            return None
        if w is None and o["kind"] in ("table", "log") and not quiet:
            w = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
            w.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
            with open(o["path"], errors="replace") as f:
                w.setPlainText(f.read(400_000))
        if w is None:
            if not quiet:
                self.banner.say(f"There is no table or plot for {Path(o['path']).name}.", "info")
            return None
        # views send 0-based atoms of the file: a crystal shows each of them (as copies) at several displayed indices
        for name, slot in (("atomsSelected", lambda idx: self.scene.highlight_atoms(self.scene.displayed(idx))),
                           ("colourAtomsRequested", self.scene.colour_atoms),
                           ("pointSelected", getattr(self.scene, "centre_on", None))):
            if slot and hasattr(w, name):
                getattr(w, name).connect(slot)
        self.results.setCurrentIndex(self.results.addTab(w, o["label"]))
        self.results.setTabToolTip(self.results.currentIndex(), str(o["path"]))
        self._results_empty()
        self._reveal(self.bottom_dock)
        self.show_bottom(2)
        return w

    def _results_empty(self):
        self.results_stack.setCurrentIndex(1 if self.results.count() else 0)

    def _tree_clicked(self, it, col):
        d = it.data(0, QtCore.Qt.UserRole)
        if d and d[0] == "output":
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

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        d = it and it.data(0, QtCore.Qt.UserRole)
        if not d:
            return
        m = QtWidgets.QMenu(self)
        if d[0] == "job":
            j = next((x for x in self.queue.jobs if x["id"] == d[1]), None)
            if j is None:
                return
            m.addAction("Show in folder", lambda: show_in_folder(j["cwd"]))
            m.addAction("Open log", lambda: self.open_view({"kind": "log", "path": j["log"], "label": "Log"}) if j.get("log") else None)
            m.addAction("Rerun with these settings", lambda: self._job_rerun(j))
            m.addAction("Copy command", lambda: QtWidgets.QApplication.clipboard().setText(command_line(j["argv"])))
            if j["status"] in ("queued", "running"):
                m.addAction("Cancel", lambda: self.queue.cancel(j["id"]))
        else:
            o = d[1] if d[0] == "output" else {"path": d[1]}
            m.addAction("Show in folder", lambda: show_in_folder(o["path"]))
            if d[0] == "output":
                key = self.key(o)
                if key in self.scene.keys():
                    m.addAction("Remove from view", lambda: (self.scene.remove(key), self.tree.set_checked(o["path"], False)))
                if o["kind"] in VIEWABLE:
                    m.addAction("Open table or text", lambda: self.open_view(o))
        m.exec(self.tree.viewport().mapToGlobal(pos))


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
    if not dat.is_file():
        return None, ""
    try:
        cols = read_face_values(dat)
    except (OSError, ValueError):
        return None, ""
    name = col if col in cols else next(iter(cols), None)
    return (cols[name], name.replace("_", " ")) if name else (None, "")


def show_in_folder(path):
    p = Path(path)
    if os.name == "nt" and p.is_file():
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))
