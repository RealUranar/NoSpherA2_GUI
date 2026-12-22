"""Regenerates the user guide's screenshots by driving the real application, fills the guide's shortcut table and
glossary, and copies the guide into the package (Help › User guide reads it from there).

    uv run python tools/make_guide.py                      # every screenshot, on the real desktop
    uv run python tools/make_guide.py --only dusk,crystal   # some of them
    uv run python tools/make_guide.py --out some/folder    # elsewhere than docs/user-guide
    uv run python tools/make_guide.py --text               # only the shortcut table, glossary and packaged copy
    uv run python tools/make_guide.py --list               # the screenshots and what each shows

It needs a desktop with OpenGL (Qt's offscreen platform cannot show the 3D view) and the NoSpherA2 library (most
pictures show results of the bundled examples). The window runs at 1400 x 900 with a throw-away settings scope
(NOSGUI_SETTINGS in a temporary folder, deleted afterwards), so the owner's settings, presets and recent files are
untouched; examples are copied into that folder too. Every job is waited for through the queue's jobFinished signal
with a timeout; at the end every job is cancelled, the window closed, and the script checks that no worker process
is left. The 3D view is composited from SceneView.image(): a plain grab of the window leaves an OpenGL view blank.

The screenshots, as the guide uses them (docs/user-guide/<name>.png):

| Name | State captured |
| --- | --- |
| start | Start page on a first start: task cards, the tour offer above them |
| tour | The first tour's first step: the spotlight on a card and its bubble |
| maps-inputs | Maps task with the example filled in: step 1 and the molecule in 3D |
| maps-settings | Maps task scrolled to step 2 (presets row, settings) and step 3 (Run) |
| presets | Maps step 2 after choosing the preset "Every field at once": the note of what changed |
| maps-result | Maps after its run: density in 3D, steps 1-2 folded, step 4 with Show / Adjust the look / What next? |
| display | Display tab: In the view and the chosen row's controls on top, Molecule and crystal below |
| window | The whole window after a run, with numbered marks on toolbar, Project, 3D view, Task, bottom panel |
| queue | Jobs tab with one job running and two queued; the task's step 3 shows Cancel |
| help | Help pane opened with F1 on the grid-spacing setting |
| failure | A failed job: the red banner with Show details and What does this mean? |
| tsc-result | Form factors for a refinement: the table summary under Results |
| basins-result | Critical points (molecule drawn thin) and the critical-point table |
| delocalisation | The basins result switched to its QTAIM atoms part (charges, localisation and delocalisation indices) |
| nbo-result | NBO result: natural charges and the orbital tables |
| charges-result | MBIS charges with atomic dipole arrows and atoms coloured by charge |
| rgbi-result | Roby-Gould bond indices of NH3BH3, atoms and groups |
| eqc-result | EQC of ethane's C-C bond: the bar and the terms |
| interaction-result | Interaction energies in the epoxide crystal, with the lattice energy |
| polarizability-result | Atomic polarisabilities of acetylene, with the molecule's tensor card |
| profile-result | Laplacian along a bond of the epoxide |
| fractal-result | Fractal plot of the sucrose residual map |
| fingerprint-result | Hirshfeld surface (d_norm) and the fingerprint plot |
| crystal | The epoxide crystal packed, with hydrogen bonds, Display on the crystal controls |
| ellipsoids | The same crystal as 50 % displacement ellipsoids |
| measure | Complete molecules with labels and two measured distances |
| dusk | The DUSK panel before a run |
| dusk-result | DUSK after a quick-look run: convergence plot, energies, orbital levels, What next? |
| source-dusk | Maps with Density from: Calculate it now (DUSK), alanine.xyz filled in, method and basis set under it |
| source-dusk-result | The same after Run: DUSK's wavefunction listed with its SCF, the density coloured by the ESP |
| source-salted-result | Maps of alanine predicted by SALTED (NoSpherA2's test model); What next? offers the check |
| salted-check-result | Check a SALTED model on alanine: the novelty table and the atoms coloured by it |
| expert | The All options page |
| xcw-result | The XCW monitor after the example's lambda scan: GooF against lambda, the step's numbers, the tabs (last: it leaves the bottom panel tall) |
"""
import argparse, os, re, shutil, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "user-guide.md"
IMAGES = ROOT / "docs" / "user-guide"
PACKAGED = ROOT / "src" / "nosgui" / "help" / "user-guide.md"
SIZE = (1400, 900)
JOB_TIMEOUT = 300  # seconds one example job may take
SHOTS = [r for r in re.findall(r"^\| ([a-z-]+) \| (.+) \|$", __doc__, re.M) if r[0] != "---"]  # the table above


def parse_args(argv=None):
    names = [n for n, _ in SHOTS]
    a = argparse.ArgumentParser(description="Regenerate the user guide's screenshots (see the table in this file).")
    a.add_argument("--only", default="", help="comma-separated screenshot names, e.g. dusk,crystal (default: all)")
    a.add_argument("--out", type=Path, default=IMAGES, help=f"folder for the PNGs (default: {IMAGES})")
    a.add_argument("--text", action="store_true", help="only update the shortcut table, glossary and packaged guide")
    a.add_argument("--list", action="store_true", help="print the screenshots and what each shows, then stop")
    args = a.parse_args(argv)
    args.only = [n.strip() for n in args.only.split(",") if n.strip()] or names
    if bad := [n for n in args.only if n not in names]:
        a.error(f"unknown screenshot(s): {', '.join(bad)}; --list names them")
    return args


def write_text(shortcuts):
    from nosgui.help import glossary, shortcut_table
    terms = "".join(f"**{t}**: {' '.join(text.split())}\n\n" for t, text in glossary().values())
    md = GUIDE.read_text(encoding="utf-8")
    for marker, text in (("shortcuts", shortcut_table(shortcuts).lstrip()), ("glossary", terms)):
        md = re.sub(rf"(<!-- {marker} -->\n).*?(<!-- /{marker} -->)", lambda m: m.group(1) + text + m.group(2), md, flags=re.S)
    GUIDE.write_text(md, encoding="utf-8", newline="\n")
    PACKAGED.write_text(md, encoding="utf-8", newline="\n")
    pics = PACKAGED.parent / "user-guide"  # the package's copy of the screenshots (Help shows them from there)
    pics.mkdir(exist_ok=True)
    for png in IMAGES.glob("*.png"):
        shutil.copy2(png, pics / png.name)


def alive(pid):
    """True while the process exists (a worker the window started and should have ended)."""
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class Guide:
    """Brings the window into the state of each screenshot (PREPARE) and takes it (shot). Jobs of the examples run
    once and are reused by later screenshots."""

    def __init__(self, app, m, out):
        self.app, self.m, self.out, self.ran, self.pids, self.taken = app, m, Path(out), {}, set(), []
        m.queue.jobStarted.connect(lambda j: self.pids.add(int(m.queue.runner.proc.processId())))

    # -- waiting
    def settle(self, secs=0.8):
        from PySide6 import QtCore
        end = time.time() + secs
        while time.time() < end:
            self.app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)

    def wait_for(self, cond, what, secs=60):
        from PySide6 import QtCore
        end = time.time() + secs
        while not cond():
            if time.time() > end:
                raise TimeoutError(f"waited {secs} s for {what}")
            self.app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)

    def wait_jobs(self, what, secs=JOB_TIMEOUT):
        """Until the queue is empty: an event loop that ends on jobFinished of the last job, or on the timeout."""
        from PySide6 import QtCore
        q, start = self.m.queue, time.time()
        if not any(j["status"] in ("queued", "running") for j in q.jobs):
            return
        loop, timer = QtCore.QEventLoop(), QtCore.QTimer(singleShot=True)
        done = lambda *_: not any(j["status"] in ("queued", "running") for j in q.jobs) and loop.quit()
        q.jobFinished.connect(done)
        timer.timeout.connect(loop.quit)
        timer.start(secs * 1000)
        loop.exec()
        q.jobFinished.disconnect(done)
        if timer.isActive():
            timer.stop()
        else:
            raise TimeoutError(f"{what} did not finish within {secs} s")
        if failed := [j for j in q.jobs if j["status"] == "failed" and (j.get("ended") or 0) >= start]:
            raise RuntimeError(f"{what} failed: {failed[-1].get('error') or failed[-1]['title']}")
        self.settle(2)  # cubes and crystals are read in threads

    # -- driving
    def hide_results(self):
        m = self.m
        self.settle(1)  # big cubes are read in threads and drawn when read
        for j in m.queue.jobs:
            for o in j["outputs"]:
                if m.key(o) in m.scene.keys():
                    m.display(o, False)
        for k in m.scene.keys():  # anything drawn under another key (a surface coloured by a cube)
            m.scene.set_visible(k, False)

    def structure_ready(self):
        """Until the structure being read is drawn (a grab taken earlier shows an empty 3D view)."""
        self.wait_for(lambda: self.m.scene.structure is not None and not self.m.reading, "the structure in 3D")
        self.m.scene.reset_view()  # another molecule was framed before
        self.settle(0.5)

    def run_example(self, wid, options=None):
        """The task with its example (and options) run once; later calls show the panel again."""
        m = self.m
        if wid in self.ran:
            return m.show_workflow(wid)
        self.hide_results()
        p = m.show_workflow(wid, example=True)
        for k, v in (options or {}).items():
            p.set_option(k, v)
        self.settle()
        p.run_btn.click()
        self.wait_jobs(f"the {wid} example")
        self.ran[wid] = p
        return p

    def sourced_panel(self, wid, source):
        """The task with "Density from" set to source and that source's example filled in, not run."""
        p = self.m.show_workflow(wid)
        p.set_option("source", source)
        if p.example() is None:
            raise RuntimeError(f"{wid} has no {source} example here (SALTED: NoSpherA2's tests/SALTED/Model, NOS_REPO)")
        self.m.load_example(p)
        return p

    def run_sourced(self, wid, source):
        """The task run once on the density of its example's molecule from source ("dusk", "salted")."""
        key = f"{wid}@{source}"
        if key in self.ran:
            return self.m.show_workflow(wid)
        self.hide_results()
        p = self.sourced_panel(wid, source)
        self.settle()
        p.run_btn.click()
        self.wait_jobs(f"the {key} example")
        self.ran[key] = p
        return p

    def page(self):
        from nosgui.tour import _page
        return _page(self.m)

    def segment(self, text):
        from nosgui.tour import _segment
        _segment(self.m, text)
        self.settle(0.3)

    def tick(self, prefix):
        """Ticks the box of the Results page whose text starts with prefix (Colour atoms…, Show dipole arrows)."""
        from PySide6 import QtWidgets
        if (page := self.page()) is not None:
            for c in page.findChildren(QtWidgets.QCheckBox):
                if c.text().startswith(prefix) and c.isEnabled():
                    c.setChecked(True)
        self.settle(0.5)

    def reset(self):
        """Between screenshots: no tour, no help pane, no banner, Task tab, the scene's tools off."""
        m = self.m
        self.wait_jobs("jobs of the screenshot before")
        if m.tours.tour is not None:
            m.tours.tour.close()
        m.help_dock.hide()
        m.banner.hide()
        m.side.setCurrentIndex(0)
        m.scene.set_mode("select")
        m.a_labels.setChecked(False)  # the measure picture turns them on
        m.scene.clear_measurements()
        m.show_bottom(0)  # not the Results page of the picture before

    # -- the picture
    def scene_image(self):
        """The 3D view as an array; tests replace it (no OpenGL offscreen)."""
        return self.m.scene.image(scale=1)

    def shot(self, name, tour=None, marks=()):
        from PySide6 import QtCore, QtGui
        from nosgui import theme
        m = self.m
        self.app.processEvents()
        img = m.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)
        p = QtGui.QPainter(img)
        if m.centre.currentWidget() is m.scene and m.scene.isVisible():
            a = self.scene_image()
            h, w, c = a.shape
            q = QtGui.QImage(a.tobytes(), w, h, c * w, QtGui.QImage.Format_RGB888 if c == 3 else QtGui.QImage.Format_RGBA8888)
            p.drawImage(QtCore.QRect(m.scene.mapTo(m, QtCore.QPoint()), m.scene.size()), q)
        if tour is not None:
            p.drawPixmap(0, 0, tour.dim.grab())
            p.drawPixmap(tour.bubble.pos() - m.geometry().topLeft(), tour.bubble.grab())
        accent = QtGui.QColor(theme.tokens()["accent"])
        f = p.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.3)
        p.setFont(f)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        for n, widget in enumerate(marks, 1):  # numbered circles for the annotated window
            r = QtCore.QRect(widget.mapTo(m, QtCore.QPoint()), widget.size())
            c = QtCore.QRect(r.center().x() - 15, r.top() + 6, 30, 30)  # top middle: clear of titles and tabs
            p.setPen(QtGui.QPen(QtGui.QColor("white"), 2))
            p.setBrush(accent)
            p.drawEllipse(c)
            p.drawText(c, QtCore.Qt.AlignCenter, str(n))
        p.end()
        self.out.mkdir(parents=True, exist_ok=True)
        img.save(str(self.out / f"{name}.png"), "PNG", 0)
        self.taken.append(name)
        print("wrote", name, flush=True)

    def capture(self, names):
        for name in names:
            self.reset()
            tour = PREPARE[name](self)
            self.settle()
            self.shot(name, **(tour or {}))


# -- one function per screenshot: the window into that state; may return shot() keywords
def _start(g):
    g.m.go_home()
    g.m.settings.setValue("tour/seen", False)
    g.m.tours.declined = False
    g.m.tours.offer()
    g.settle(1.5)


def _tour(g):
    t = g.m.tours.start("first")
    g.settle()
    return {"tour": t}


def _maps_inputs(g):
    g.m.show_workflow("maps", example=True)
    g.wait_for(lambda: g.m.scene.structure is not None, "the epoxide in 3D")


def _maps_settings(g):
    from PySide6 import QtWidgets
    p = g.m.show_workflow("maps", example=True)
    p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(p.run_btn, 0, 200)


def _presets(g):
    from PySide6 import QtWidgets
    p = g.m.show_workflow("maps", example=True)
    p.apply_preset("Every field at once (0.5 Å grid)")
    p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(p.preset_combo, 0, 200)


def _maps_result(g):
    p = g.run_example("maps")
    if p.outputs:
        g.m.display(p.outputs[0])


def _display(g):
    _maps_result(g)
    g.m.side.setCurrentIndex(1)


def _window(g):
    _maps_result(g)
    m = g.m
    return {"marks": [m.toolbar, m.project_dock, m.centre, m.task_dock, m.bottom_dock]}


def _queue(g):
    m = g.m
    g.hide_results()
    for wid, opts in (("maps", {"maps": ["rho", "esp"], "res": 0.06}), ("esp_surface", {}), ("fukui", {})):
        p = m.show_workflow(wid, example=True)
        for k, v in opts.items():
            p.set_option(k, v)
        p.run_btn.click()
    m.show_bottom(1)  # shot while the first still runs; the next reset() waits for the three


def _help(g):
    g.hide_results()  # what the queue picture's jobs drew
    g.m.show_workflow("maps", example=True)
    g.m.show_help("maps", "grid-spacing")


def _failure(g):
    m = g.m
    j = {"id": 10 ** 6, "title": "Form factors for a refinement", "status": "failed", "started": time.time() - 3,
         "ended": time.time(), "outputs": [], "code": 1, "cwd": Path(tempfile.gettempdir()), "argv": [],
         "error": "0 asym atoms is imposible! something is wrong with reading the CIF!"}
    m.show_workflow("tsc_hkl", example=True)
    g.structure_ready()
    m._job_finished(j)


def _view(wid, segment=None, options=None, boxes=()):
    def prepare(g):
        g.run_example(wid, options)
        g.structure_ready()
        g.m.show_bottom(2)
        if segment:
            g.segment(segment)
        for b in boxes:
            g.tick(b)
    return prepare


def _xcw(g):
    from PySide6 import QtCore
    _view("xcw")(g)
    g.m.resizeDocks([g.m.bottom_dock], [560], QtCore.Qt.Vertical)  # room for the monitor
    if (i := g.m.results.currentIndex()) >= 0 and hasattr(w := g.m.results.widget(i), "select"):  # not in the offscreen test
        w.select(5)  # the last step, its numbers under the plot
    g.settle(0.5)


def _crystal(g, mode="packing", style="ball-stick"):
    from nosgui.project import example_root
    m = g.m
    g.hide_results()
    m.go_home()
    if m.scene.crystal is None:
        m.open_path(example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.cif", remember=False)
        g.wait_for(lambda: m.scene.crystal is not None, "the epoxide crystal")
    m.scene.set_crystal_view(mode, wait=True)
    m.scene.set_style(style)
    m.scene.set_hbonds(mode == "packing")
    m.scene.reset_view()
    m.side.setCurrentIndex(1)
    g.settle(2)
    if mode == "molecules":  # one molecule in its cell: frame the molecule, not the cell (after the redraw)
        m.scene.pl.set_focus(m.scene.structure.xyz.mean(axis=0))
        m.scene.pl.camera.zoom(2.5)


def _measure(g):
    _crystal(g, "molecules")
    s = g.m.scene
    s.clear_measurements()
    s.set_labels(True)
    for pair in ([0, 1], [0, 2]):
        s.add_measurement(pair)


def _dusk_molecule(g):
    """The DUSK panel with the epoxide as its molecule (copied into the data folder)."""
    panel = g.m.show_workflow("dusk")
    if panel is None:
        raise RuntimeError("the DUSK panel did not open")
    folder = g.m.data_dir / "dusk_example"
    folder.mkdir(parents=True, exist_ok=True)
    panel.set_xyz(shutil.copy(ROOT / "src" / "nosgui" / "examples" / "epoxide_pairs" / "epoxide_b.xyz", folder / "epoxide.xyz"))
    return panel


def _dusk(g):
    g.hide_results()
    _dusk_molecule(g)
    g.structure_ready()


def _dusk_result(g):
    from PySide6 import QtWidgets
    m = g.m
    panel = m.show_workflow("dusk")
    if panel is None:
        raise RuntimeError("the DUSK panel did not open")
    if "dusk" not in g.ran:
        _dusk_molecule(g)
        panel.preset_group.button(0).click()  # Quick look
        g.settle()
        panel.run_btn.click()
        g.wait_jobs("the DUSK quick look")
        g.ran["dusk"] = panel
    sa = panel.findChild(QtWidgets.QScrollArea)
    sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())  # the results at the panel's end
    m.show_bottom(0)


def _source_dusk(g):
    g.hide_results()
    g.sourced_panel("maps", "dusk")
    g.structure_ready()


def _source_result(source):
    def prepare(g):
        from PySide6 import QtWidgets
        p = g.run_sourced("maps", source)  # the run draws the density coloured by the ESP by itself
        g.structure_ready()
        if p.result_box is not None:  # step 4 with What next? in view
            p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(p.result_box, 0, 0)
    return prepare


def _salted_check(g):
    """As What next? does it after the SALTED maps: the check with the same molecule and model, then Run."""
    m = g.m
    p = g.run_sourced("maps", "salted")
    g.hide_results()
    if "salted_check" not in g.ran:
        q = m.show_workflow("salted_check", carry={"inputs": {"xyz": p.files["xyz"], "model": p.files["salted_model"]},
                                                   "options": {}})
        g.settle()
        q.run_btn.click()
        g.wait_jobs("the SALTED check")
        g.ran["salted_check"] = q
    m.show_workflow("salted_check")
    g.structure_ready()
    m.show_bottom(2)


def _expert(g):
    g.m.show_expert()


PREPARE = {
    "start": _start, "tour": _tour, "maps-inputs": _maps_inputs, "maps-settings": _maps_settings, "presets": _presets,
    "maps-result": _maps_result, "display": _display, "window": _window, "queue": _queue, "help": _help,
    "failure": _failure,
    "tsc-result": _view("tsc_hkl"),
    "basins-result": _view("basins", "Critical points"),
    "delocalisation": _view("basins", "QTAIM atoms"),
    "nbo-result": _view("nbo"),
    "charges-result": _view("charges", boxes=("Colour atoms", "Show dipole arrows")),
    "rgbi-result": _view("rgbi"),
    "eqc-result": _view("eqc"),
    "interaction-result": _view("interaction_energy"),
    "polarizability-result": _view("polarizability"),
    "profile-result": _view("properties", options={"what": "bonds"}),
    "fractal-result": _view("cube_tools"),
    "fingerprint-result": _view("hirshfeld_surface"), "xcw-result": _xcw,
    "crystal": _crystal, "ellipsoids": lambda g: _crystal(g, "molecules", "ellipsoids"), "measure": _measure,
    "dusk": _dusk, "dusk-result": _dusk_result, "source-dusk": _source_dusk, "source-dusk-result": _source_result("dusk"),
    "source-salted-result": _source_result("salted"), "salted-check-result": _salted_check, "expert": _expert}


def main(argv=None):
    args = parse_args(argv)
    if args.list:
        for n, what in SHOTS:
            print(f"{n:22} {what}")
        return 0
    tmp = Path(tempfile.gettempdir())
    if Path.home() in tmp.parents:  # the pictures ship: no user name in a file field or log
        tmp = Path(ROOT.anchor) / "Temp"
        tmp.mkdir(exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="nosgui-guide-", dir=tmp))
    os.environ["NOSGUI_SETTINGS"] = str(scratch / "settings.ini")  # read by settings_for and the presets
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # screenshots at exactly SIZE pixels
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    from nosgui import theme
    from nosgui.main import Main
    from nosgui.project import settings_for
    theme.apply(app, "light")
    settings, data = settings_for()
    m = Main(settings, data)
    write_text(m.scene.shortcuts())
    code = 0
    g = Guide(app, m, args.out)
    if not args.text:
        if m.dll is None:
            print("The NoSpherA2 library was not found: result screenshots will fail (set NOSGUI_LIB).", file=sys.stderr)
        m.resize(*SIZE)
        m.show()
        try:
            g.capture(args.only)
        except Exception as e:  # report it, close the window and its jobs anyway
            print(f"failed after {len(g.taken)} of {len(args.only)}:", type(e).__name__, e, file=sys.stderr)
            code = 1
    for j in m.queue.jobs:
        if j["status"] in ("queued", "running"):
            m.queue.cancel(j["id"])
    m.confirm_quit = lambda: True  # its jobs were just cancelled: no question on the real desktop
    m.close()
    app.processEvents()
    left = [pid for pid in g.pids if alive(pid)]
    if left:
        print("worker processes still running:", left, file=sys.stderr)
        code = 1
    shutil.rmtree(scratch, ignore_errors=True)
    if not args.text:
        pngs = list(Path(args.out).glob("*.png"))
        print(f"{len(g.taken)} of {len(args.only)} screenshots; {len(pngs)} images in {args.out}, "
              f"{sum(f.stat().st_size for f in pngs) / 1e6:.1f} MB")
    return code


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    sys.exit(main())
