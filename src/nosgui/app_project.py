"""The project folder of the main window: File › Folder and the toolbar's folder button. Opening one puts the window on
that folder: its files listed in the Project tree, its last structure and scene back, nothing left of the folder before.
Jobs of another folder keep running; what they made is found in their folder."""
import time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.project import STRUCTURE_EXT
from nosgui.results import classify

LISTED = 200  # files shown of one folder (an XCW scan leaves hundreds)
BUSY = ("queued", "running")


def folder_files(folder):
    """([output dict of each file the window can open], how many more there are): structures first, then what the 3D
    view draws, then tables and logs."""
    out = []
    for p in sorted(Path(folder).iterdir(), key=lambda p: p.name.lower()):
        if p.is_file():
            o = classify(p) or {"kind": "structure" if p.suffix.lower() in STRUCTURE_EXT else "other", "path": p, "label": p.name}
            if p.suffix.lower() == ".hkl":
                o["label"] = "Reflections: a refinement task takes this file in its step 1"
            if o["kind"] != "other" or p.suffix.lower() == ".hkl":
                out.append(o)
    rank = lambda o: 0 if o["path"].suffix.lower() in STRUCTURE_EXT else 1 if o["kind"] in ("cube", "surface") else 2
    out.sort(key=rank)
    return out[:LISTED], max(0, len(out) - LISTED)


def only_structure(folder):
    """The structure file to open with a folder never opened before: its one CIF, else its one structure file."""
    files = [p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in STRUCTURE_EXT]
    cifs = [p for p in files if p.suffix.lower() == ".cif"]
    return cifs[0] if len(cifs) == 1 else files[0] if len(files) == 1 else None


class ProjectFolder:
    """Mixin of main.Main."""
    project = None  # the folder (resolved, str); None until one is opened
    switched = 0    # counts the switches: a cube read for the folder before is not drawn

    # ---- the menu ------------------------------------------------------------------------------------------
    def _folder_actions(self):
        self.a_folder = self._act("Open folder…", self._pick_project, "folder", "Ctrl+Shift+O", "Work in another folder")
        self.folder_menu = QtWidgets.QMenu("&Folder", self, toolTipsVisible=True)
        self.folder_menu.aboutToShow.connect(self._fill_folder_menu)
        self.folder_btn = QtWidgets.QToolButton(autoRaise=True, toolButtonStyle=QtCore.Qt.ToolButtonTextBesideIcon,
                                                popupMode=QtWidgets.QToolButton.InstantPopup)
        self.folder_btn.setMenu(self.folder_menu)
        self.folder_btn.setAccessibleName("Project folder")
        self.icons.append((self.folder_btn, "folder"))
        self._fill_folder_menu()
        self._folder_label()

    def _fill_folder_menu(self):
        self.folder_menu.clear()
        self.folder_menu.addAction(self.a_folder)
        self.folder_menu.addSeparator()
        for r in self._load("recent_folders"):
            p = Path(r["path"])
            a = self.folder_menu.addAction(f"{p.name or p}  ({p.parent})".replace("&", "&&"), lambda p=p: self.open_folder(p))
            a.setToolTip(str(p))
            a.setCheckable(True)
            a.setChecked(str(p) == self.project)

    def _folder_label(self):
        name = Path(self.project).name or self.project if self.project else "Folder"
        self.folder_btn.setText(self.fontMetrics().elidedText(name, QtCore.Qt.ElideMiddle, 160).replace("&", "&&"))
        self.folder_btn.setToolTip(f"{self.project}\nClick to work in another folder" if self.project else
                                   "Work in a folder: its files, structure and results")
        self.setWindowTitle(f"{name} – NoSpherA2" if self.project else "NoSpherA2")

    def _pick_project(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Open folder", self.project or self.settings.value("last_dir", str(Path.home())))
        if path:
            self.open_folder(path)

    # ---- switching -----------------------------------------------------------------------------------------
    def _here(self, meta):
        """The job belongs to the folder shown."""
        return meta.get("project", self.project) == self.project

    def _keep_folder(self):
        """The folder and the structure shown in it, for the next time it is opened. An example's copy is no project."""
        if self.project and self.data_dir.resolve() not in Path(self.project).parents:
            shown = self.reading or self.scene.structure is not None and self.shown_structure()  # one still being read counts too
            self._remember("recent_folders", {"title": "Folder", "path": self.project, "time": time.time(), "structure": str(shown or "")})

    def open_folder(self, folder, structure=None):
        """Puts the window on `folder`; structure: the file to show, else the one last shown there, else its only one."""
        if self.scene is None:
            return self.when_scene(lambda: self.open_folder(folder, structure))
        folder = Path(folder).resolve()
        try:
            files, more = folder_files(folder)
            first = only_structure(folder)
        except OSError as e:
            return self.banner.say(f"The folder {folder} cannot be opened: {e.strerror or e}", "error")
        new, shown = str(folder), self.shown_structure()
        if self.project is None:  # what was done before any folder was opened belongs to the structure's folder
            old = str(Path(shown).parent) if shown else next((str(Path(j["cwd"]).resolve()) for j in reversed(self.queue.jobs)), None)
            for m in self.meta.values():
                for d in (m, m.get("then_task", {}).get("snap", {})):
                    if d.get("project", old) is None:
                        d["project"] = old
            self.project = old
        same = self.project == new
        if not same:
            self._keep_folder()
            self._leave_folder()
        self.project = new
        for p in self.panels.values():
            p.home = new
        self.settings.setValue("project", new)
        self.settings.setValue("last_dir", new)
        last = next((r.get("structure") for r in self._load("recent_folders") if r["path"] == new), None)
        self._folder_label()
        self.start.set_recent(self._recent())
        if not same:
            self._return_to_folder()
        self.tree.set_folder(files, more, folder)
        self._reveal(self.project_dock)
        show = next((p for p in (structure, last, first) if p and Path(p).is_file()), None)
        if show and not (same and shown):
            self.open_path(show, remember=False)
            self.settings.setValue("last_dir", new)
        self._keep_folder()
        return folder

    def _leave_folder(self):
        """Everything of the folder before leaves the window: 3D view, results, tree, tasks. The panel of a job that
        still runs is only put aside (its meta holds it)."""
        self.switched += 1
        self.save_scene()
        self.settings.setValue("last_structure", "")  # else the next start shows it in the new folder (_session_start)
        self.go_home()
        self._loading = self.reading = None
        self._pending = []
        for k in list(self.scene.keys()):
            self.scene.remove(k)
        if self.scene.structure is not None:
            self.scene.set_structure(None)
        self.file_labels = []
        self.centre.setCurrentIndex(0)
        lives = list(getattr(self, "_xcw_lives", {}).values())  # monitors of running fits stay: Stop is there
        for i in range(self.results.count() - 1, -1, -1):
            if self.results.widget(i) not in lives:
                self.results.removeTab(i, delete=True)
        self._results_empty()
        for tag in ("foreign", "loading", "job", "overwritten", "kept"):
            self.banner.clear(tag)
        self.task_banner.clear("rerun")
        busy = [self.meta.get(j["id"], {}) for j in self.queue.jobs if j["status"] in BUSY]
        aside = [m.get("panel") for m in busy]
        for p in self.panels.values():
            self.pages.removeWidget(p)
            if p not in aside:
                p.deleteLater()
        self.panels, self.panel_jobs = {}, {}
        if self.dusk is not None:
            self.pages.removeWidget(self.dusk)
            if m := next((self.meta[j["id"]] for j in self.queue.jobs if j["id"] == self.dusk_job and j["status"] in BUSY), None):
                m["dusk_panel"] = self.dusk
            else:
                self.dusk.deleteLater()
        self.dusk = self.dusk_job = None
        self.tree.forget({j["id"] for j in self.queue.jobs if j["status"] in BUSY})
        self.tree.set_structure(None)
        self.tree.set_inputs({})

    def _return_to_folder(self):
        """The jobs this session ran in the folder now shown: their results listed, the panel of a running one back."""
        for j in self.queue.jobs:
            m = self.meta.get(j["id"], {})
            if not self._here(m):
                continue
            if j["status"] not in BUSY:
                self.tree.set_outputs(j, j.get("outputs", []), self.can_show)
                continue
            if (p := m.get("panel")) is not None:
                self.panels[m["workflow"]], self.panel_jobs[m["workflow"]] = p, j["id"]
                self.pages.addWidget(p)
            if (d := m.pop("dusk_panel", None)) is not None:
                self.dusk, self.dusk_job = d, j["id"]
                self.pages.addWidget(d)
        self._sync_panels()

    def _finished_elsewhere(self, j, meta, more):
        """A job of another folder has ended: its files are listed when that folder is opened; more: a job follows it."""
        if (it := self.tree.jobs.get(j["id"])) is not None:
            self.tree.remove_node(it)
        if (d := meta.pop("dusk_panel", None)) is not None:
            d.deleteLater()
        if more:
            return
        if meta.get("panel") is not None:
            meta.pop("panel").deleteLater()
        if (home := meta.get("project")) and j["status"] in ("done", "stopped"):
            self.banner.say(f"{j['title']} finished in the folder {Path(home).name}.", "info", f"Open {Path(home).name}",
                            lambda: self.open_folder(home), "job")
