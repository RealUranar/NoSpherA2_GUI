"""Main's choice of programs: which NoSpherA2 (library or program) and which Olex2 the tasks run with, and the window
that lists what is on this computer (File › NoSpherA2 and Olex2 installations…, or a click on "Olex2: …")."""
import json, os
from pathlib import Path
from PySide6 import QtWidgets

from nosgui import olex2 as O
from nosgui.forms import build_argv
from nosgui.project import DEV_LIB, Call, is_library
from nosgui.results import classify_outputs
from nosgui.worker import is_program
from nosgui.workflow import chosen_for, declared


class Programs:
    olex2, olex2s, looking, _programs = None, (), False, None  # in use, all found, a search runs, the window

    # ---- Olex2 -------------------------------------------------------------------------------------------
    def find_olex2(self, again=False):
        """Looks for installations in a thread; what was checked before and has not changed is not checked again."""
        if self.looking:
            return
        self.looking = True
        added, known = self._saved("olex2_added", []), {} if again else self._saved("olex2_known", {})
        Call(lambda: (O.survey(added, known, self.data_dir / "olex2"), known), self._olex2_found, self)
        self._show_olex2()

    def _saved(self, key, default):
        try:
            return json.loads(self.settings.value(key, "") or json.dumps(default))
        except (TypeError, ValueError):  # a damaged settings file
            return default

    def _olex2_found(self, got, error):
        self.looking = False
        if error:
            self.banner.say(f"Looking for Olex2 failed: {error}", "warning")
        else:
            self.olex2s, known = got
            self.settings.setValue("olex2_known", json.dumps(known))
        usable = [x for x in self.olex2s if not x.why]
        chosen = self.settings.value("olex2", "")
        self.olex2 = next((x for x in usable if str(x.root) == chosen), usable[0] if usable else None)
        self._show_olex2()

    def use_olex2(self, x):
        self.settings.setValue("olex2", str(x.root))
        self.olex2 = x
        self._show_olex2()

    def _show_olex2(self):
        x = self.olex2
        name = x.name if x else "none"
        if [y.name for y in self.olex2s].count(name) > 1:  # two of one version: the folder tells them apart
            name += f" ({x.root.name})"
        self.olex2_btn.setText("Olex2: looking…" if self.looking else f"Olex2: {name}")
        self.olex2_btn.setToolTip((f"{self.olex2.root}\n" if self.olex2 else "") + "The Olex2 that refines and solves structures here. "
                                  "Click for all installations.")
        for p in self.panels.values():
            self._block(p)
        if self._programs is not None:
            self._programs.fill()

    def olex2_problem(self, routine):
        if not routine:
            return None
        if self.looking:
            return "Looking for Olex2 on this computer…"
        if not self.olex2:
            return (f"This task needs Olex2, revision {O.NEEDS} or newer, on this computer. "
                    "File › “NoSpherA2 and Olex2 installations…” lists what was found and lets you add one.")
        if routine == "flint" and not self.olex2.flint:
            return f"Olex2 {self.olex2.name} does not contain FLINT."

    # ---- a task's chain of jobs --------------------------------------------------------------------------
    def olex2_job(self, p, job):
        """The panel's job as a chain in a new folder beside the input: "steps" (the generator) and its first step, "next"."""
        st, wf = dict(p.run_state), p.wf
        folder = O.new_folder(job["cwd"], Path(st["cif"]).stem, wf["olex2"])

        def table(density, cif, hkl, **changed):
            return build_argv(chosen_for(wf, {**st, **changed, "wfn": str(folder / density), "cif": str(folder / cif)}, folder)) + hkl
        steps = O.ROUTINES[wf["olex2"]](st, self.olex2, folder, table)
        return {**job, "cwd": folder, "steps": steps, "next": next(steps)}

    def olex2_step(self, j, chain, ok):
        """A job of the chain ended: (the chain with its next step or None, ok). At its end, good or bad, the job's outputs
        are the files the task declares."""
        if j["status"] != "cancelled":
            try:  # a failed job ends the chain, unless the chain can go on without it (olex2.compare)
                nxt = chain["steps"].send(j) if ok else chain["steps"].throw(ValueError(
                    j["error"] or f"NoSpherA2 stopped with code {j['code']}; the last lines of the log may say why."))
                j["outputs"].clear()
                return {**chain, "next": nxt}, True
            except StopIteration as e:
                ok, j["note"] = True, e.value
                if j["status"] == "failed":  # only this setting: the note counts it, the table names it
                    j["status"], j["error"] = "done", None
            except Exception as e:  # whatever the chain stumbles over ends this run, not the window
                ok, j["error"] = False, str(e) or repr(e)
        wf, st = self.workflows[chain["workflow"]], {"cif": chain["snap"]["inputs"]["cif"]}
        j["outputs"][:] = [{**o, "kind": d["kind"], "label": d["label"]} for o in classify_outputs([chain["cwd"]], 0)
                           if (d := declared(wf, st, o["path"]))]
        return None, ok

    # ---- the window --------------------------------------------------------------------------------------
    def libraries(self):
        """Every NoSpherA2 known here: the one in use, the bundle's, the development build, added ones, those inside an Olex2."""
        paths = [self.dll, os.environ.get("NOSGUI_LIB"), DEV_LIB, *self._saved("dll_added", []),
                 *(x.root / n for x in self.olex2s for n in ("NoSpherA2.dll", "NoSpherA2.exe", "libNoSpherA2.so", "NoSpherA2"))]
        return list({os.path.normcase(os.path.realpath(p)): Path(p) for p in reversed(paths) if p and Path(p).is_file()}.values())[::-1]

    def show_programs(self):
        if self._programs is None:
            self._programs = ProgramsWindow(self)
        if not self.olex2s:
            self.find_olex2()
        self._programs.fill()
        self._programs.show()
        self._programs.raise_()


class ProgramsWindow(QtWidgets.QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("NoSpherA2 and Olex2 installations")
        self.resize(900, 700)
        lay = QtWidgets.QVBoxLayout(self)
        self.lists = {}
        for kind, title, note in (
                ("dll", "NoSpherA2", "Computes everything. A library (.dll, .so, .dylib) or the program (.exe) of any version."),
                ("olex2", "Olex2", f"Refines and solves structures. Needs revision {O.NEEDS} or newer; each one is tried out once.")):
            box = QtWidgets.QGroupBox(title)
            v = QtWidgets.QVBoxLayout(box)
            v.addWidget(QtWidgets.QLabel(note, wordWrap=True, objectName="hintLabel"))
            t = self.lists[kind] = QtWidgets.QTreeWidget(rootIsDecorated=False, objectName=f"{kind}List")
            t.setHeaderLabels(["Name", "State", "Folder" if kind == "olex2" else "File"])
            t.setAccessibleName(title)
            t.itemDoubleClicked.connect(lambda *_, k=kind: self.use(k))
            v.addWidget(t)
            row = QtWidgets.QHBoxLayout()
            for text, fn in (("Use", self.use), ("Add…", self.add), ("Remove", self.remove)):
                b = QtWidgets.QPushButton(text)
                b.clicked.connect(lambda _=False, fn=fn, k=kind: fn(k))
                row.addWidget(b)
            row.addStretch()
            if kind == "olex2":
                b = QtWidgets.QPushButton("Check again")
                b.clicked.connect(lambda: main.find_olex2(again=True))
                row.addWidget(b)
            v.addLayout(row)
            lay.addWidget(box)
        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        close.rejected.connect(self.close)
        lay.addWidget(close)

    def fill(self):
        m = self.main
        rows = {"dll": [(p, p.name, "in use" if p == m.dll else "program" if is_program(p) else "library", p) for p in m.libraries()],
                "olex2": [(x, x.name, x.why and f"cannot be used: {x.why}" or ("in use" if x is m.olex2 else "ready") + ", with FLINT" * x.flint, x.root)
                          for x in m.olex2s] or [(None, "Looking…" if m.looking else "None found", "", "")]}
        for kind, t in self.lists.items():
            t.clear()
            for what, *texts in rows[kind]:
                it = QtWidgets.QTreeWidgetItem(t, [str(x) for x in texts])
                it.setData(0, 256, what)  # Qt.UserRole
                it.setToolTip(1, texts[1])
            for c in range(3):
                t.resizeColumnToContents(c)
                t.setColumnWidth(c, min(t.columnWidth(c), 380))

    def _chosen(self, kind):
        it = self.lists[kind].currentItem()
        return it and it.data(0, 256)

    def use(self, kind):
        if (x := self._chosen(kind)) is None:
            return
        if kind == "dll":
            self.main.set_library(x)
            self.fill()
        elif x.why:
            QtWidgets.QMessageBox.information(self, "Olex2", f"Olex2 {x.name} cannot be used here: {x.why}.")
        else:
            self.main.use_olex2(x)

    def add(self, kind):
        if kind == "dll":
            p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "NoSpherA2 library or program", "", "NoSpherA2 (*.dll *.so *.dylib *.exe);;All files (*)")
        else:
            p = QtWidgets.QFileDialog.getExistingDirectory(self, "The folder Olex2 is installed in")
        if p and (why := self.add_path(kind, p)):
            QtWidgets.QMessageBox.warning(self, "Not added", why)

    def add_path(self, kind, p):
        """Adds and remembers an installation; returns why not, or ""."""
        if kind == "dll" and not (is_library(p) and b"NoSpherA2" in Path(p).read_bytes()):
            return f"{Path(p).name} is not a NoSpherA2 library or program."
        if kind == "olex2" and not (Path(p) / "util" / "pyUtil").is_dir():
            return f"{p} is not an Olex2 folder (it has no util/pyUtil)."
        added = self.main._saved(f"{kind}_added", [])
        if str(p) not in added:
            self.main.settings.setValue(f"{kind}_added", json.dumps([*added, str(p)]))
        if kind == "olex2":
            self.main.find_olex2()
        self.fill()
        return ""

    def remove(self, kind):
        """Takes back what the user added; what is found by itself stays. Nothing is deleted."""
        x = self._chosen(kind)
        path = str(getattr(x, "root", x))
        added = self.main._saved(f"{kind}_added", [])
        if path not in added:
            return QtWidgets.QMessageBox.information(self, "Remove", "Only entries you added can be removed from the list.")
        self.main.settings.setValue(f"{kind}_added", json.dumps([a for a in added if a != path]))
        if kind == "olex2":
            self.main.find_olex2()
        self.fill()
