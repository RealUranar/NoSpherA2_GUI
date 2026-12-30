"""The XCW monitor: what an X-ray constrained wavefunction fit (-do_XCW) writes, read line by line from SCF.log and the
run log while it runs (only appended text is parsed), and the view of it in the Results tab.

NoSpherA2 has no target GooF and no stop on one: the scan runs the planned lambdas (gaussian_halt may add steps).
The target line here is the window's own reference; a stop on it (or after a step) ends the worker once the next step
has started, which is after the finished step's files are written."""
import csv, os, re, time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QLocale, QTimer, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMenu, QPushButton, QSplitter,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .decimals import DecimalSpinBox
from .views import DataTable, Plot, _note, ask_save_figure, save_or_say

ROW = ("lam", "crit", "goof", "r1", "energy", "pert", "target", "crit_all", "r1_all", "wr2", "wr2_all", "a2")
ITER = ("it", "crit", "goof", "r1", "wr2", "energy", "pert", "target")
NEXT = [("maps", "Draw maps of this step's wavefunction"), ("basins", "Bond critical points and charges of this step")]


def tag(lam):
    """The file stem of a lambda step: NA2_0010000 for 0.01 (lambda in millionths)."""
    return f"NA2_{round(lam * 1e6):07d}"


HALF = 5.01e-6  # half the last of the 5 decimals the logs print lambda with (a hair over, for rounding)


def step_stem(folder, lam):
    """The stem of the files of the step logged as lam: the NA2_<millionths> in folder nearest to it within HALF (the
    files are named from 6 decimals: 0.020625 is logged 0.02063), else tag(lam)."""
    near = min(((abs(int(m[1]) / 1e6 - lam), m[0]) for p in Path(folder).glob("NA2_*")
                if (m := re.match(r"NA2_(\d{7,})", p.name))), default=None)
    return near[1] if near and near[0] <= HALF else tag(lam)


def _nums(s):
    try:
        return [float(x) for x in s.split()]
    except ValueError:
        return None


class XcwLog:
    """What the lines of SCF.log and the run log say. planned: the lambdas the settings ask for."""
    def __init__(self, planned=(), clock=time.time, single=False):
        self.planned, self.clock, self.single = list(planned), clock, single  # single: an excited-state fit, no scan
        self.reset()

    def reset(self):
        self.rows, self.iters, self.scf_end, self.halt, self.casci, self.digits = {}, {}, {}, {}, {}, {}
        self.notes, self.extra = [], []
        self.current = self.lam_star = self.final = self.excited = self.fit = self.stopped = self.cif = None
        self.weighted = self.finished = self.ended = False  # ended: the job is over, however it ended
        self.retried = set()  # lambdas tried after a step that did not converge
        self.done = []  # when each finished step's files were written, ascending (XcwMonitor._step_times)
        self._halt_at = None

    def feed(self, text):
        for line in text.splitlines():
            self.line(line)

    def _note(self, s):
        if s not in self.notes:
            self.notes.append(s)

    def line(self, line):
        s = line.strip()
        if not s:
            return
        if s.startswith("XCW lambda row:"):
            return self._row(s[15:])
        if s.startswith("Starting XCW SCF solver with lambda ="):
            self.current = float(s.split("=")[1])
            self.iters[self.current], self._halt_at = [], None
            self.scf_end.pop(self.current, None)
            return
        if s.startswith("***SCF "):
            if self.current is not None:
                self.scf_end[self.current] = s.strip("* ")
            return
        if m := re.match(r"XCW lambda ([\d.]+) to all digits: criterion (\S+) GooF2 (\S+) energy (\S+) target (\S+)", s):
            self.digits[round(float(m[1]), 8)] = dict(zip(("crit", "goof", "energy", "target"), map(float, m.groups()[1:])))
        elif m := re.match(r"XCW: I/sigma.*?: (\d+) of (\d+) reflections", s):
            self.fit = int(m[1]), int(m[2])
        elif s.startswith("XCW: fitting against the 1/|H|^2-weighted"):
            self.weighted = True
        elif m := re.match(r"XCW: retrying lambda ([\d.]+) .*with step ([\d.]+)", s):  # worded differently in the two logs
            self._note(f"Retrying λ {float(m[1]):g} with a step of {float(m[2]):g}: the step before did not converge.")
            self.retried.add(round(float(m[1]), 8))
        elif s.startswith(("XCW: unable", "XCW: A^2 is still", "WARNING: A^2", "XCW excited state:")):
            self._note(s.removeprefix("XCW: "))
            if (m := re.search(r"extending the scan to lambda ([\d.]+)", s)) and float(m[1]) not in self.extra:
                self.extra.append(float(m[1]))
            if s.startswith("XCW: unable"):
                self.stopped = s.removeprefix("XCW: ")
        elif m := re.match(r"Recommended halting lambda\* = ([\d.]+) \(A\^2=([\d.]+)\)", s):
            self.lam_star = float(m[1]), float(m[2]), "WARNING" in s
            self._note(s)
        elif m := re.match(r"Gaussian halting criterion at lambda=([\d.]+):", s):
            self._halt_at = float(m[1])
            self.halt[self._halt_at] = []
        elif self._halt_at is not None and s.endswith("[FLAGGED]"):
            self.halt[self._halt_at].append(s.split(":")[0])
        elif s.startswith("XCW final model:"):
            self.final = {k: float(v) for k, v in re.findall(r"(\S+) ([-+\d.eE]+)(?=\s|$)", s[16:])}
            self.finished = True  # SCF.log ends here; the run log adds "Finished XCW fitting procedure."
        elif s.startswith("Finished XCW fitting procedure"):
            self.finished = True
        elif m := re.match(r"XCW CASCI lambda ([\d.]+): \|c\|\^2 (.*), active natural occupations (.*)", s):
            self.casci[float(m[1])] = {"weights": {int(d): float(w) for w, d in re.findall(r"([\d.]+) \(det (\d+)\)", m[2])},
                                       "occ": [float(x) for x in m[3].split()]}
        elif s.startswith("XCW excited-state population p"):
            self.excited = {k: float(v) for k, v in re.findall(r"([A-Za-z0-9()]+) ([-\d.]+)", s.replace(",", " "))}
        elif m := re.match(r'Reading:\s+"(.+\.cif)" done', s):
            self.cif = m[1]
        elif s[0].isdigit() or s[0] in "-.":
            n = _nums(s)
            if n and len(n) >= 11:  # a row of the run log's table
                self._row(s)
            elif n and len(n) == 8 and self.current is not None and n[0].is_integer() and self.current not in self.scf_end:
                self.iters[self.current].append(dict(zip(ITER, n)))

    def _row(self, s):
        n = _nums(s)
        if n and len(n) >= 11:
            self.rows[round(n[0], 8)] = dict(zip(ROW, n))

    def time_left(self):
        """(seconds left, seconds per step, seconds the running step has taken) or None: the median time between the
        last ten finished steps (from `done`; the first step, which carries the setup, left out) times the planned
        steps still to come, less what the running step has had (never below the steps after it). None without a
        planned scan, before three steps past the first, or once the run is over.
        shortcut: a flat median, no trend: steps that keep slowing make it an underestimate (on the one long scan
        measured the median was 9 % off on average, a linear trend 17 %); refit if that changes."""
        if not self.planned or self.finished or self.stopped or self.ended:
            return None
        d = np.diff(self.done)[1:]
        left = len(self.scan()) - len(self.rows)
        if len(d) < 3 or left <= 0:
            return None
        per = float(np.median(d[-10:]))
        run = max(0.0, self.clock() - self.done[-1])
        return max(left * per - run, (left - 1) * per), per, run

    def ends_near(self, seconds):
        """The clock time `seconds` from now: with the weekday when that is not today, with the date beyond six days."""
        t, now = time.localtime(self.clock() + seconds), time.localtime(self.clock())
        same = (t.tm_year, t.tm_yday) == (now.tm_year, now.tm_yday)
        return time.strftime("%H:%M" if same else "%a %H:%M" if seconds < 6 * 86400 else "%a %d %b %H:%M", t)

    def table(self):
        """The converged steps in lambda order."""
        return [self.rows[k] for k in sorted(self.rows)]

    def scan(self):
        """Every lambda of the scan as known now: planned, added by gaussian_halt, or run."""
        return sorted({round(x, 8) for x in [*self.planned, *self.extra, *self.rows]})

    def running(self):
        """The lambda being solved, or None."""
        return None if self.current is None or round(self.current, 8) in self.rows or self.finished or self.stopped \
            or self.ended else self.current

    def has_files(self, name):
        """False for a file NA2_<lambda>... of a step that may not have written it whole: complete are the steps before the
        running one, or before the last one when none runs."""
        if not (lam := re.match(r"NA2_(\d{7,})", name)) or self.finished:
            return True
        end = self.running() if self.running() is not None else max(self.rows, default=0)
        return any(abs(k - int(lam[1]) / 1e6) <= HALF for k in self.rows if k < end)

    def progress(self, target=False, ending=False):
        """(text, fraction done) for the progress bar and the task, or None before the first step. target: the scan
        may stop early on its target; ending: it stops after the running step (no time for the whole scan then)."""
        if self.current is None:
            return None
        if self.single:
            return ("Excited-state fit: Hartree-Fock, the excited states, then their population" +
                    (" · done" if self.excited else ""), 1.0 if self.excited else 0.0)
        n, k = len(self.scan()), len(self.rows)
        lam = self.running()
        text = f"Step {min(k + 1, n)} of {n}, λ = {lam:g}" if lam is not None else f"{k} of {n} steps done"
        if ending:
            text += " · stops after this step"
        elif (left := self.time_left()) is not None:
            text += f" · about {duration(left[0])} left (ends near {self.ends_near(left[0])}{', sooner at the target' if target else ''})"
        return text, k / max(n, 1)


def duration(s):
    """3 h 05 min (minutes rounded), 12 min, 4 min 20 s, 40 s."""
    s = int(round(s))
    if s >= 3600 - 30:
        m = (s + 30) // 60
        return f"{m // 60} h {m % 60:02d} min"
    if s >= 600:
        return f"{(s + 30) // 60} min"
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


class Tail:
    """New complete lines of a growing file; None once it shrank (a new run started over)."""
    def __init__(self, path, since=None):
        self.path, self.since, self.pos, self.part = Path(path), since, 0, ""

    def read(self):
        try:
            st = self.path.stat()
        except OSError:
            return []
        if self.since and st.st_mtime < self.since - 1:  # an earlier run's file, not rewritten yet (1 s: coarse clocks)
            return []
        if st.st_size < self.pos:
            return None
        if st.st_size == self.pos:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read()
        self.pos += len(data)
        *lines, self.part = (self.part + data.decode(errors="replace")).split("\n")
        return lines


def read_run(folder, run_log, since):
    """The XcwLog of a run that has ended."""
    m = XcwLog()
    for path in (Path(folder, "SCF.log"), run_log):
        m.feed("\n".join(Tail(path, since).read() or []))
    return m


def is_xcw_log(path):
    """True for SCF.log or a run log of an XCW fit."""
    try:
        with open(path, "rb") as f:
            return b"XCW orbital basis set:" in f.read(400_000)
    except OSError:
        return False


def read_fcalc(path, cif=None):
    """Rows of an NA2_<lambda>_Fcalc.txt (-print_F): h k l, F_obs, sigma, scale*|F_calc|, z = (F_obs - F_calc)/sigma
    and sin(theta)/lambda in 1/Å when the CIF's cell is known."""
    a = np.loadtxt(path, comments="#", ndmin=2)
    rows = [{"hkl": f"{int(h)} {int(k)} {int(l)}", "fo": fo, "sig": sg, "fc": fc, "z": (fo - fc) / sg if sg else np.nan}
            for h, k, l, fo, sg, fc, *_ in a]
    if cif:
        from .crystal import read_crystal, reciprocal_axes
        from .cube import ANGSTROM
        q = a[:, :3] @ reciprocal_axes(read_crystal(cif)) * ANGSTROM  # |h a* + k b* + l c*| = 1/d in 1/Å
        for r, s in zip(rows, np.linalg.norm(q, axis=1) / 2):
            r["stl"] = s
    return rows


def _pct(v):
    return f"{100 * v:.2f} %"


class XcwMonitor(QWidget):
    """The fit against lambda (large, on top) and below it the energy cost, R factors, A² (gaussian_halt), the running
    step's SCF, the reflections of a step and CASCI weights. Clicking a lambda point selects that step everywhere.
    stepRequested(action, path): "density" / "difference" (path: the step's .wfn), "table" (its .tscb),
    "next:<task id>" (its .wfn). stopRequested(reason): the scan should end now (the target or the chosen step reached)."""
    stepRequested = Signal(str, str)
    progress = Signal(str, float)
    stopRequested = Signal(str)
    roomRequested = Signal(float)  # the share of the window's height the monitor's dock should get
    targetReached = Signal(str)  # once per followed run: "Target GooF 1.00 reached at λ 0.37"

    def __init__(self, folder, run_log=None, settings=None, cif=None, since=None, parent=None, excited=False):
        super().__init__(parent, objectName="xcwMonitor")
        self.folder = Path(folder)
        planned = []
        if settings:
            from .xcw import lambdas, read_settings
            try:
                planned = lambdas(read_settings(settings))
            except (OSError, ValueError):
                pass
        self.model, self.cif, self.sel, self.qsettings = XcwLog([0.0] if excited else planned, single=excited), cif, None, None
        self.since, self._seen, self._look_until, self._shown = since, -1, 0.0, None  # step files: this run's, after a row
        self.stop_note = None  # why the window ended the scan
        self._told = True  # targetReached sent for this run (a log opened on its own sends none)
        self.model.ended = True  # a log opened on its own: nothing runs unless follow() says so
        self.tails = [Tail(self.folder / "SCF.log", since), Tail(run_log or self.folder / "NoSpherA2.log", since)]
        self.timer = QTimer(self, interval=1000, timeout=self.refresh)
        self._build()
        self.redraw()
        self.refresh()

    # ---- reading -------------------------------------------------------------------------------------------
    def follow(self, on):
        """Reads the files every second while on (a running job)."""
        self.timer.start() if on else self.timer.stop()
        self.model.ended = not on
        self.follows = on  # closing it in Results only hides it (ResultList)
        if on:
            self.stop_note, self._told = None, False
        else:
            self.stop_btn.setChecked(False)
        self.refresh()
        self.redraw()

    def refresh(self):
        lines = [t.read() for t in self.tails]
        if None in lines:  # a new run truncated SCF.log: read both files again from the start
            self.model.reset()
            for t in self.tails:
                t.pos, t.part = 0, ""
            lines = [t.read() or [] for t in self.tails]
        if any(lines):
            for ls in lines:
                for l in ls:
                    self.model.line(l)
            self.redraw()
            self._check_stop()
            self._tell_target()
        if any(lines) or self.timer.isActive():  # while it runs: the time left counts down
            if len(self.model.rows) != self._seen:  # a step's files follow its row (a big table can take a while)
                self._seen, self._look_until, self._had = len(self.model.rows), time.time() + 600, len(self.model.done)
            if time.time() < self._look_until:
                self.model.done = self._step_times()
                if len(self.model.done) > self._had:  # the new step's files are there
                    self._look_until = 0.0
            if self.timer.isActive() and self.selected() and not self.buttons["density"].isEnabled():  # its files (the table first) may be there now
                self._details(self.selected())
            ending = self.stop_btn.isChecked() and self._after is not None
            p = self.model.progress(self.stop_at.isChecked(), ending)
            if (self.status_text(), p) != self._shown:  # the 250 ms ticks of a pending stop change nothing most times
                self._shown = (self.status_text(), p)
                self.status.setText(self._shown[0])
                if p:
                    self.progress.emit(*p)

    def _step_times(self):
        """When each step of this run had its files written: the earliest mtime of each NA2_<lambda> stem (no files
        older than the run's start: an earlier scan's, or a start wavefunction copied in for a restart)."""
        first = {}
        try:
            entries = list(os.scandir(self.folder))
        except OSError:
            return self.model.done
        for e in entries:
            if m := re.match(r"NA2_(-?\d{7,})", e.name):
                try:
                    t = e.stat().st_mtime  # from the folder listing on Windows: no extra call per file
                except OSError:
                    continue
                if self.since is None or t >= self.since - 1:
                    first[m[1]] = min(t, first.get(m[1], t))
        return sorted(first.values())

    def _check_stop(self):
        """Asks for the stop once a step after the one that met the target (or was chosen) has started: by then
        NoSpherA2 has written that step's files."""
        m, run = self.model, self.model.running()
        rows = m.table()
        if self.stop_note or not self.timer.isActive() or run is None or not rows:
            return
        last, t = rows[-1], self.target.value()
        hit = next((r for r in rows if r["goof"] <= t), None) if self.stop_at.isChecked() else None
        after = self.stop_btn.isChecked() and self._after is not None and round(self._after, 8) in m.rows
        if not (hit or after) or run <= last["lam"]:
            return
        why = f"Stopped after λ = {last['lam']:g} as asked (GooF {last['goof']:.2f})." if not hit else \
            f"Stopped at λ = {last['lam']:g}: GooF {hit['goof']:.2f} reached the target {t:g}." if hit is last else \
            f"Stopped at λ = {last['lam']:g}: the target {t:g} was reached at λ = {hit['lam']:g} (GooF {hit['goof']:.2f})."
        self.stop_note = f"{why} The step that was running (λ = {run:g}) was ended and has no files."
        self.stopRequested.emit(self.stop_note)
        self.redraw()

    def _tell_target(self):
        t = self.target.value()
        if self._told or not self.timer.isActive() or self.model.excited or self.model.single:
            return
        if hit := next((r for r in self.model.table() if r["goof"] <= t), None):
            self._told = True
            self.targetReached.emit(f"Target GooF {t:.2f} reached at λ {hit['lam']:g}")

    def _stop_after(self, on):
        self._after = self.model.running() if on else None
        self.redraw()

    # ---- layout --------------------------------------------------------------------------------------------
    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        self.status = QLabel(wordWrap=True, objectName="xcwStatus")
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.target = DecimalSpinBox(decimals=2, minimum=0.0, maximum=1000.0, singleStep=0.1, value=1.0, prefix="Target GooF ")
        self.target.setLocale(QLocale.c())  # the same decimal point as the plots and the sentence
        self.target.setToolTip("A reference line for the goodness of fit. NoSpherA2 itself has no target: it runs the "
                               "lambda steps of its settings unless you tick “Stop when the target is reached”.")
        self.target.valueChanged.connect(self._target_changed)
        self.stop_at = QCheckBox("Stop when the target is reached")
        self.stop_at.setToolTip("Ends the scan once a step reaches a GooF at or below the target. The step running then is "
                                "ended and leaves no files; the steps before keep theirs.")
        self.stop_at.toggled.connect(self._stop_at_changed)
        self.stop_btn, self._after = QPushButton("Stop after this step", checkable=True), None
        self.stop_btn.setToolTip("Ends the scan as soon as the running step has converged and written its files. The next "
                                 "step, already begun by then, is ended and leaves no files. Press again to go on.")
        self.stop_btn.toggled.connect(self._stop_after)
        self.show_crit = QCheckBox("Criterion too")
        self.show_crit.setToolTip("Also plot the Criterion the fit minimises (GooF² for the plain fit, a weighted sum with "
                                  "“weighted”).")
        self.show_crit.toggled.connect(self.redraw)
        top, stops = QHBoxLayout(), QHBoxLayout()  # two short rows: the Results dock is often narrow
        top.addWidget(self.target)
        top.addWidget(self.show_crit)
        top.addStretch(1)
        stops.addWidget(self.stop_at)
        stops.addWidget(self.stop_btn)
        stops.addStretch(1)
        self.larger = QToolButton(text="Larger", checkable=True, toolTip="Gives the monitor nearly the whole height of the "
                                  "window; “Smaller” gives it half again.")
        self.larger.toggled.connect(lambda on: (self.larger.setText("Smaller" if on else "Larger"),
                                                self.roomRequested.emit(0.85 if on else 0.5)))
        top.addWidget(self.larger)
        exp = self.export = QToolButton(text="Export…", popupMode=QToolButton.InstantPopup)
        exp.setToolTip("Saves the numbers or a picture of the graphs, e.g. for a notebook or a paper draft.")
        menu = QMenu(exp)
        menu.addAction("Lambda table as CSV…", lambda: self._save("Lambda table", "xcw_lambda.csv", "CSV (*.csv)", self.export_csv))
        menu.addAction("GooF graph as image…", lambda: ask_save_figure(self.fit, "xcw_goof", self.folder))
        tab = menu.addAction("", lambda: ask_save_figure(self.tabs.currentWidget(), "xcw_tab", self.folder))
        menu.aboutToShow.connect(lambda: tab.setText(f"“{self.tabs.tabText(self.tabs.currentIndex())}” as image…"))
        exp.setMenu(menu)
        top.addWidget(exp)
        v.addWidget(self.status)
        v.addLayout(top)
        v.addLayout(stops)
        self.fit = Plot("λ (lambda)", "GooF", zoomable=True)
        self.fit.setAccessibleName("Goodness of fit against lambda")
        self.details = QLabel(wordWrap=True, objectName="xcwDetails")
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.buttons = {}
        row = QHBoxLayout()
        for key, text, tip in (("density", "Density", "Computes this step's electron density on a grid and shows it in the 3D view."),
                               ("difference", "Change from λ = 0", "Computes this step's density minus the plain Hartree-Fock "
                                "density (λ = 0) and shows it as a +/− isosurface in the 3D view."),
                               ("table", "Form factors", "Opens this step's form-factor table (.tscb) for Olex2.")):
            b = self.buttons[key] = QPushButton(text, toolTip=tip)
            b.clicked.connect(lambda _=False, k=key: self._request(k))
            row.addWidget(b)
        nxt = self.buttons["next"] = QToolButton(text="What next?", popupMode=QToolButton.InstantPopup)
        nxt.setToolTip("Continue with this step's wavefunction in another task.")
        menu = QMenu(nxt)
        for wid, text in NEXT:
            menu.addAction(text, lambda w=wid: self._request(f"next:{w}"))
        nxt.setMenu(menu)
        row.addWidget(nxt)
        row.addStretch(1)
        upper = QWidget()
        u = QVBoxLayout(upper)
        u.setContentsMargins(0, 0, 0, 0)
        u.addWidget(self.fit, 1)
        u.addWidget(self.details)
        u.addLayout(row)
        self.tabs = QTabWidget()
        self.cost, self.lcurve = Plot("λ (lambda)", "Cost / mEh", zoomable=True), Plot("GooF", "Cost / mEh", zoomable=True)
        self.rf = Plot("λ (lambda)", "R / %", zoomable=True)
        self.a2 = Plot("λ (lambda)", "A²", zoomable=True)
        self.halt_notes = QListWidget(wordWrap=True)
        self.scf_dt, self.scf_crit = Plot("Iteration", "|ΔT| / Eh", logy=True), Plot("Iteration", "Criterion")
        self.scf_title = _note("")
        self.fofc, self.zres = Plot("F_calc (scaled)", "F_obs", zoomable=True), Plot("sin θ/λ / Å⁻¹", "(Fo − Fc)/σ", zoomable=True)
        self.refl_note = _note("")
        self.worst = DataTable([], [("hkl", "h k l", "", ""), ("fo", "F_obs", ".2f", ""), ("fc", "F_calc", ".2f", ""),
                                    ("z", "(F_obs − F_calc)/σ", ".2f", ""), ("stl", "sin θ/λ", ".3f", "Å⁻¹")], filter_box=False)
        self.ci_w, self.ci_occ = Plot("λ (lambda)", "|c|²"), Plot("λ (lambda)", "Occupation")
        for p in (self.fit, self.cost, self.lcurve, self.rf, self.a2):
            p.clicked.connect(self._clicked)
        for p in (self.cost, self.lcurve, self.rf, self.a2, self.scf_dt, self.scf_crit, self.fofc, self.zres, self.ci_w, self.ci_occ):
            # the Results dock is short: the plots share it
            p.setMinimumSize(180, 120)
        self.fit.setMinimumHeight(150)
        self.pages = {}
        for key, title, ws, note in (
                ("cost", "Cost against gain", (self.cost, self.lcurve),
                 "How much energy each step pays for its better fit: E(λ) − E(0). Where the curve against GooF turns steep, "
                 "more agreement with the data costs much energy and may be fitting noise."),
                ("r", "R factors", (self.rf,), "R1 over the reflections in the fit, R1 over all and wR2, in percent."),
                ("a2", "A² (gaussian_halt)", (self.a2, self.halt_notes),
                 "Anderson-Darling A² of the residuals against a normal distribution: lower is more noise-like. The dashed "
                 "line is gaussian_halt's recommended λ*; the list says what NoSpherA2 noted."),
                ("scf", "SCF of the step", (self.scf_dt, self.scf_crit), ""),
                ("refl", "Reflections", (self.fofc, self.zres, self.worst), ""),
                ("casci", "CASCI", (self.ci_w, self.ci_occ), "The CI weights of the determinants and the natural "
                                                             "occupations of the active orbitals at each step.")):
            w = QWidget()
            g = QVBoxLayout(w)
            g.setContentsMargins(4, 4, 4, 4)
            if key in ("scf", "refl"):
                g.addWidget(self.scf_title if key == "scf" else self.refl_note)
            h = QHBoxLayout()
            for x in ws:
                h.addWidget(x, 1)
            g.addLayout(h, 1)
            self.pages[key] = (w, title, note)
        self.split = QSplitter(Qt.Vertical)
        self.split.addWidget(upper)
        self.split.addWidget(self.tabs)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.split.setChildrenCollapsible(False)
        self.excited = QLabel(wordWrap=True, objectName="xcwExcited")
        self.excited.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.excited.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        v.addWidget(self.split, 1)
        v.addWidget(self.excited, 1)
        self.excited.hide()

    def _save(self, what, name, kinds, write):
        path, _ = QFileDialog.getSaveFileName(self, f"Export {what}", str(self.folder / name), kinds)
        if path:
            save_or_say(self, path, write)

    def export_csv(self, path):
        """The converged steps, all columns; criterion, GooF², energy and target to all digits where the log has them."""
        cols = [("lam", "lambda"), ("crit", "criterion"), ("goof", "GooF(F^2)"), ("r1", "R1(gt)"), ("energy", "energy/Eh"),
                ("pert", "perturbation"), ("target", "target quantity"), ("crit_all", "criterion(all)"), ("r1_all", "R1(all)"),
                ("wr2", "wR2"), ("wr2_all", "wR2(all)"), ("a2", "A^2")]
        rows = [{**r, **self.model.digits.get(round(r["lam"], 8), {})} for r in self.model.table()]
        cols = [c for c in cols if any(c[0] in r for r in rows)]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([t for _, t in cols])
            w.writerows([repr(r[k]) if k in r else "" for k, _ in cols] for r in rows)

    def use_settings(self, qsettings):
        """Remembers the target and the stop on it in the window's settings."""
        self.qsettings = qsettings
        for w in (self.target, self.stop_at):
            w.blockSignals(True)
        self.target.setValue(float(qsettings.value("xcw/target_goof", 1.0)))
        self.stop_at.setChecked(qsettings.value("xcw/stop_at_target", False, type=bool))
        for w in (self.target, self.stop_at):
            w.blockSignals(False)
        self.redraw()

    def _target_changed(self, v):
        if self.qsettings is not None:
            self.qsettings.setValue("xcw/target_goof", v)
        self.redraw()
        self._check_stop()

    def _stop_at_changed(self, on):
        if self.qsettings is not None:
            self.qsettings.setValue("xcw/stop_at_target", on)
        self.redraw()
        self._check_stop()

    # ---- selection -----------------------------------------------------------------------------------------
    def _clicked(self, line, i):
        self.select(i)

    def select(self, i):
        """Selects the i-th converged step (lambda order) in every plot and the details strip."""
        self.sel = i
        self.redraw()

    def selected(self):
        rows = self.model.table()
        return rows[self.sel] if self.sel is not None and self.sel < len(rows) else None

    def _file(self, ext, row=None):
        row = row or self.selected()
        return row and self.folder / f"{step_stem(self.folder, row['lam'])}{ext}"

    def _request(self, action):
        p = self._file(".tscb" if action == "table" else ".wfn")
        if p:
            self.stepRequested.emit(action, str(p))

    # ---- drawing -------------------------------------------------------------------------------------------
    def _status(self):
        m, rows = self.model, self.model.table()
        if m.excited:
            return "Excited-state fit: one result, no lambda scan."
        if m.single:
            return "Excited-state fit: Hartree-Fock at lambda 0, then the excited states and the fit of their population (no lambda scan)."
        if self.stop_note:
            return self.stop_note
        if not rows and m.stopped:
            return f"The fit stopped before its first step was done: {m.stopped}"
        if not rows and m.ended:
            return "The run ended before a step converged."
        if not rows:
            lam = m.running()
            return "Waiting for the first step to converge" + (f" (λ = {lam:g})." if lam is not None else ".")
        last, t = rows[-1], self.target.value()
        s = f"GooF {last['goof']:.2f} at λ {last['lam']:g}."
        hit = next((r for r in rows if r["goof"] <= t), None)
        if hit:
            return s + f" Target {t:g} reached at λ {hit['lam']:g} (GooF {hit['goof']:.2f})."
        done = m.finished or m.stopped or m.ended or m.running() is None and m.final
        s += f" Target {t:g} not reached {'in this scan' if done else 'yet'}."
        if (lam := self.extrapolate()) is not None:
            s += f" A straight line through the last three points meets it at λ ≈ {lam:.2g}; the curve flattens, so later."
        return s

    def status_text(self):
        s = self._status()
        if not self.stop_note and self.stop_btn.isChecked() and self._after is not None:
            s += f" The scan stops once λ {self._after:g} has converged."
        elif not self.stop_note and self.stop_at.isChecked() and self.timer.isActive():
            s += " It stops when a step reaches the target."
        return s + self.time_text()

    def time_text(self):
        """The time left, for the sentence: while the scan runs only."""
        m = self.model
        if not self.timer.isActive() or self.stop_note or m.finished or m.stopped or m.excited or m.single:
            return ""
        if self.stop_btn.isChecked() and self._after is not None:
            return ""  # "The scan stops once λ … has converged" says it
        if not m.planned:
            return " The settings could not be read, so the end of the scan is not known."
        if (left := m.time_left()) is None:
            return " The time left is known after three steps past the first." if len(m.scan()) > len(m.rows) else ""
        total, per, run = left
        s = (f" About {duration(total)} left at {duration(per)} per step (median of the last {min(10, len(m.done) - 2)}); "
             f"the scan ends near {m.ends_near(total)}" + (", sooner if a step reaches the target." if self.stop_at.isChecked() else "."))
        if run > 2 * per and (lam := m.running()) is not None:
            s += f" λ {lam:g} has been running for {duration(run)}, longer than the steps before."
        return s

    def extrapolate(self):
        """λ where a straight line through the last three GooF values meets the target, when they fall steadily."""
        rows = [r for r in self.model.table() if r["lam"] > 0][-3:]  # the jump off λ = 0 is far from linear
        if len(rows) < 3:
            return None
        x, y = np.array([r["lam"] for r in rows]), np.array([r["goof"] for r in rows])
        t = self.target.value()
        if not (np.all(np.diff(y) < 0) and y[-1] > t):
            return None
        b, a = np.polyfit(x, y, 1)
        return float((t - a) / b) if b < 0 else None

    def redraw(self):
        m, rows = self.model, self.model.table()
        if m.excited:
            return self._show_excited()
        lam = np.array([r["lam"] for r in rows])
        col = lambda k: np.array([r.get(k, np.nan) for r in rows])
        scan = m.scan() or list(lam)
        lo, hi = (min(scan), max(scan)) if scan else (0.0, 1.0)
        pad = (hi - lo) * 0.04 or 0.01
        xlim = (lo - pad, hi + pad)
        sel, run = self.selected(), m.running()
        tips = [f"λ {r['lam']:g}\nGooF {r['goof']:.4f}\nCriterion {r['crit']:.4f}\nR1(gt) {_pct(r['r1'])}" for r in rows]
        p = self.fit
        p.clear()
        p.xlim = xlim
        p.line(lam, col("goof"), "GooF", 0, dots=True, tips=tips)
        if self.show_crit.isChecked():
            p.line(lam, col("crit"), "Criterion", 1, dots=True, tips=tips)
        y = [v for v in (*col("goof"), *(col("crit") if self.show_crit.isChecked() else []), self.target.value()) if np.isfinite(v)]
        p.ylim = (min(y) - 0.05 * (max(y) - min(y) or 1), max(y) + 0.05 * (max(y) - min(y) or 1))  # the target in view
        p.rule(y=self.target.value(), text=f"target {self.target.value():g} (yours)")
        if run is not None:
            p.rule(x=run, text=f"running: λ {run:g}")
        if sel:
            p.mark(sel["lam"], sel["goof"], f"λ {sel['lam']:g}")
        if (x := self.extrapolate()) is not None and xlim[0] <= x <= xlim[1]:
            p.mark(x, self.target.value(), "straight-line guess")
        e0 = (m.rows.get(0.0) or (rows[0] if rows else {})).get("energy", np.nan)
        cost = (col("energy") - e0) * 1000
        ctips = [f"λ {r['lam']:g}\nGooF {r['goof']:.4f}\ncost {c:+.2f} mEh" for r, c in zip(rows, cost)]
        for p, x in ((self.cost, lam), (self.lcurve, col("goof"))):
            p.clear()
            p.line(x, cost, "", 0, dots=True, tips=ctips)
            if sel:
                p.mark(sel["lam"] if p is self.cost else sel["goof"], (sel["energy"] - e0) * 1000, f"λ {sel['lam']:g}")
        self.cost.xlim = xlim
        self.rf.clear()
        self.rf.xlim = xlim
        for k, name, c in (("r1", "R1(gt)", 0), ("r1_all", "R1(all)", 1), ("wr2", "wR2", 2)):
            self.rf.line(lam, col(k) * 100, name, c, dots=True,
                         tips=[f"λ {r['lam']:g}\n{name} {_pct(r[k])}" for r in rows])
        for p in (self.rf, self.a2):
            if sel:
                p.rule(x=sel["lam"], text=f"λ {sel['lam']:g}")
        self._a2(rows, lam, col, xlim)
        self._scf()
        self._refl()
        self._casci(xlim)
        self.status.setText(self.status_text())
        self.stop_btn.setVisible(self.timer.isActive())
        if self.stop_at.isChecked() or self.stop_btn.isChecked():  # the stop should come before the next step is done
            self.timer.setInterval(min(self.timer.interval(), 250))
        self.stop_btn.setEnabled(not self.stop_note and (run is not None or self.stop_btn.isChecked()))
        self._details(sel)
        self._tabs()

    def _a2(self, rows, lam, col, xlim):
        m, p = self.model, self.a2
        p.clear()
        p.xlim = xlim
        flags = [", ".join(m.halt.get(r["lam"], [])) for r in rows]
        p.line(lam, col("a2"), "A²", 0, dots=True,
               tips=[f"λ {r['lam']:g}\nA² {r.get('a2', np.nan):.4f}" + (f"\nflagged: {f}" if f else "") for r, f in zip(rows, flags)])
        if m.lam_star:
            p.rule(x=m.lam_star[0], text=f"λ* {m.lam_star[0]:g}")
        self.halt_notes.clear()
        self.halt_notes.addItems(m.notes)
        self.halt_notes.setVisible(bool(m.notes))

    def _scf(self):
        m, sel = self.model, self.selected()
        lam = m.running() if m.running() is not None else sel["lam"] if sel else m.current
        its = m.iters.get(lam, []) if lam is not None else []
        n = np.array([i["it"] for i in its])
        t = np.array([i["target"] for i in its])
        dt = np.abs(np.diff(t)) if len(t) > 1 else np.zeros(0)
        self.scf_dt.clear()
        self.scf_dt.line(n[1:], dt, "", 0, dots=True)
        self.scf_crit.clear()
        self.scf_crit.line(n, [i["crit"] for i in its], "", 1, dots=True)
        end = m.scf_end.get(lam, "running" if lam is not None and lam == m.running() else "")
        self.scf_title.setText(f"SCF of the step λ = {lam:g}: change of the target quantity (E + λ·Criterion) and the "
                               f"Criterion per iteration. {end}." if lam is not None else "No SCF step yet.")

    def _refl(self):
        sel = self.selected() or (self.model.table() or [None])[-1]
        f = self._file("_Fcalc.txt", sel) if sel else None
        for p in (self.fofc, self.zres):
            p.clear()
        if not f or not f.is_file():
            self.worst.set_rows([])
            self.refl_note.setText("No reflection list for this step. Tick “Write F_obs and F_calc of every step” in the "
                                   "task before running to see each reflection here.")
            return
        cif = self.cif or (self.model.cif and str(self.folder / self.model.cif))
        try:
            rows = read_fcalc(f, cif if cif and Path(cif).is_file() else None)
        except (OSError, ValueError) as e:
            return self.refl_note.setText(f"Could not read {f.name}: {e}")
        fo, fc, z = (np.array([r[k] for r in rows]) for k in ("fo", "fc", "z"))
        tips = [f"{r['hkl']}\nF_obs {r['fo']:.2f}  F_calc {r['fc']:.2f}\n(F_obs − F_calc)/σ {r['z']:.2f}" for r in rows]
        top = max(fo.max(), fc.max()) if len(fo) else 1
        self.fofc.line([0, top], [0, top], "", "text_muted")
        self.fofc.line(fc, fo, "", 0, tips=tips, join=False)
        if "stl" in rows[0]:
            self.zres.line([r["stl"] for r in rows], z, "", 0, tips=tips, join=False)
        else:
            self.zres.line(np.arange(len(rows)), z, "", 0, tips=tips, join=False)
            self.zres.xlabel = "Reflection (no CIF for the resolution)"
        self.zres.rule(y=0)
        self.worst.set_rows(sorted(rows, key=lambda r: -abs(r["z"]))[:15])
        self.refl_note.setText(f"Step λ = {sel['lam']:g} ({f.name}): observed against calculated amplitude, the diagonal is "
                               "a perfect fit; the residual in units of σ against resolution; the 15 worst reflections.")

    def _casci(self, xlim):
        m = self.model
        lams = sorted(m.casci)
        for p in (self.ci_w, self.ci_occ):
            p.clear()
            p.xlim = xlim
        dets = sorted({d for c in m.casci.values() for d, w in c["weights"].items() if w > 0})
        for i, d in enumerate(dets):
            self.ci_w.line(lams, [m.casci[l]["weights"].get(d, 0) for l in lams], f"det {d}", i, dots=True)
        for i in range(max((len(c["occ"]) for c in m.casci.values()), default=0)):
            self.ci_occ.line(lams, [m.casci[l]["occ"][i] for l in lams], f"orbital {i + 1}", i, dots=True)

    def _details(self, sel):
        for b in self.buttons.values():
            b.setEnabled(bool(sel))
        if not sel:
            self.details.setText("Click a point to select that step.")
            return
        e0 = (self.model.rows.get(0.0) or sel)["energy"]
        a2 = f" · A² {sel['a2']:.3f}" if "a2" in sel else ""
        self.details.setText(f"<b>λ {sel['lam']:g}</b> ({self._file('').name}) · GooF {sel['goof']:.4f} · Criterion {sel['crit']:.4f} "
                             f"· R1(gt) {_pct(sel['r1'])} · R1(all) {_pct(sel['r1_all'])} · wR2 {_pct(sel['wr2'])} · "
                             f"E {sel['energy']:.6f} Eh · cost {(sel['energy'] - e0) * 1000:+.2f} mEh{a2}")
        wfn, tsc = self._file(".wfn"), self._file(".tscb")
        for k in ("density", "difference", "next"):
            self.buttons[k].setEnabled(wfn.is_file())
        self.buttons["difference"].setEnabled(wfn.is_file() and sel["lam"] != 0 and (self.folder / f"{tag(0)}.wfn").is_file())
        self.buttons["table"].setEnabled(tsc.is_file())
        if not wfn.is_file():
            m, lam = self.model, round(sel["lam"], 8)
            extra = lam in m.retried and lam not in {round(x, 8) for x in m.planned + m.extra}
            self.details.setText(self.details.text() + "<br><i>" + (
                "No files for this step: NoSpherA2 reached it with a halved step after a step that did not converge, and "
                "keeps files only of the steps in the settings." if extra else
                "The files of this step are being written." if self.timer.isActive() and sel is [*m.rows.values()][-1] else
                f"No files for this step in {self.folder.name}: {wfn.name} is not there (any more).") + "</i>")

    def _tabs(self):
        m = self.model
        want = ["cost", "r"] + (["a2"] if any("a2" in r for r in m.rows.values()) else []) + ["scf"] \
            + (["casci"] if m.casci else []) + ["refl"]
        have = [self.tabs.widget(i) for i in range(self.tabs.count())]
        if have != [self.pages[k][0] for k in want]:
            cur = self.tabs.currentWidget()
            self.tabs.clear()
            for k in want:
                w, title, note = self.pages[k]
                self.tabs.setTabToolTip(self.tabs.addTab(w, title), note)
            if cur in have:
                self.tabs.setCurrentWidget(cur)

    def _show_excited(self):
        e, m = self.model.excited, self.model
        self.split.hide()
        for w in (self.show_crit, self.target, self.stop_at, self.stop_btn):
            w.hide()
        self.excited.show()
        self.status.setText(self.status_text())
        notes = "".join(f"<br>{n}" for n in m.notes)
        self.excited.setText(
            f"<b>Excited-state population fit</b> (no lambda scan): the density is mixed from the ground and one excited "
            f"state, and the share p of the excited state is fitted to the data.<br><br>"
            f"p = {e.get('p', np.nan):.4f} · E(p) {e.get('E(p)', np.nan):.6f} Eh · Criterion {e.get('Criterion', np.nan):.4f} · "
            f"GooF {e.get('GooF(F2)', np.nan):.4f} · R1 {_pct(e.get('R1', np.nan))} · wR2 {_pct(e.get('wR2', np.nan))}{notes}")

