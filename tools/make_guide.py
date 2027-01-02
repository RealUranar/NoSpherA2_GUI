"""Regenerates the user guide's screenshots by driving the real application and copies the guide with its pictures into
the package (Help › User guide reads it from there).

    uv run python tools/make_guide.py                      # every screenshot, on the real desktop
    uv run python tools/make_guide.py --only dusk,open      # some of them
    uv run python tools/make_guide.py --out some/folder    # elsewhere than docs/user-guide
    uv run python tools/make_guide.py --text               # only the packaged copy of the guide and its pictures
    uv run python tools/make_guide.py --list               # the screenshots and what each shows

It needs the NoSpherA2 library (most pictures show results of the bundled examples). The window runs at 1400 x 900,
shown without taking the keyboard focus, with a throw-away settings scope (NOSGUI_SETTINGS in a temporary folder,
deleted afterwards), so the owner's settings, presets and recent files are untouched; examples are copied into that
folder too. Every job is waited for through the queue's jobFinished signal with a timeout; at the end every job is
cancelled, the window closed, and the script checks that no worker process is left. The 3D view is composited from
SceneView.image(), which draws off screen: a plain grab of the window leaves an OpenGL view blank. For the same
reason QT_QPA_PLATFORM=offscreen gives the same pictures without a window (to try a change).

The screenshots, as the guide uses them (docs/user-guide/<name>.png), in the guide's order:

| Name | State captured |
| --- | --- |
| start | Start page on a first start: the task cards, the tour offer above them |
| open | A CIF (the copper complex of the first task's example) as it opens: complete molecules in the cell |
| build-empty | The molecule builder with nothing built yet: the panel, the empty 3D view |
| build | A molecule put together with it and cleaned up, two atoms selected: their bond in the panel |
| first-task | Form factors for a refinement after Try example and Run, with numbered marks on the parts of the window |
| results | Atomic charges of the example: the table under Results, atoms coloured by charge, dipole arrows |
| critical-points | Critical points and bond paths of the epoxide, one bond point clicked: its card in the view, the table below |
| electrons | Electron arrangements of water from a CASCI: the most frequent one in 3D, the table below |
| density | Density of the copper complex, see-through; Display with its row chosen and the controls under it |
| deformation | Deformation density of the copper complex, both signs, at the isovalue and opacity the step sets |
| slice | Laplacian of the epoxide on a plane with logarithmic contour lines, the Slice section beside it |
| look | The Look pop-up over that scene: the scene in every look |
| ellipsoids | The same crystal as 50 % displacement ellipsoids with an octant cut out |
| export | The Export image window: preview on the left, a journal's column width, the Publication look |
| dusk | DUSK after a quick-look run: convergence plot, energies, orbital levels, What next? |
| har | A refinement of the epoxide example (HAR) after its last round: R1 before and after, the refined structure |
| har-check | What to look at in the refined epoxide, before and after, one line explained |
| har-compare | The epoxide refined with one setting changed at a time: the table of all of them |
| installations | The window that lists the NoSpherA2 and Olex2 installations found |
| scan | Energy scan of biphenyl: the turn about its central bond chosen, the four atoms lit in the 3D view |
| scan-result | The inversion of ammonia after its run: the barrier in words, the curve, its top in the 3D view |
| search-with | DUSK set up for transition states, the search with a machine-learned potential |
| potentials | The installation of a machine-learned potential: models, folder, licences not yet ticked |
| queue | Jobs tab with one job running and two queued; the toolbar counts them |
| assistant | MCP switched on: the command for the assistant above the view, a job it started, the button at the bottom right |
| failure | A failed job: the red banner with Show details and What does this mean? |
| xcw | The XCW monitor after the example's lambda scan |
"""
import argparse, contextlib, os, re, shutil, sys, tempfile, time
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
    a.add_argument("--only", default="", help="comma-separated screenshot names, e.g. dusk,open (default: all)")
    a.add_argument("--out", type=Path, default=IMAGES, help=f"folder for the PNGs (default: {IMAGES})")
    a.add_argument("--text", action="store_true", help="only update the packaged copy of the guide and its pictures")
    a.add_argument("--list", action="store_true", help="print the screenshots and what each shows, then stop")
    args = a.parse_args(argv)
    args.only = [n.strip() for n in args.only.split(",") if n.strip()] or names
    if bad := [n for n in args.only if n not in names]:
        a.error(f"unknown screenshot(s): {', '.join(bad)}; --list names them")
    return args


def write_text():
    """The guide and its pictures into the package, byte for byte (the guide's line ends stay as they are)."""
    shutil.copyfile(GUIDE, PACKAGED)
    pics = PACKAGED.parent / "user-guide"  # the package's copy of the screenshots (Help shows them from there)
    pics.mkdir(exist_ok=True)
    for old in pics.glob("*.png"):
        if not (IMAGES / old.name).exists():
            old.unlink()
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
    potentials = None  # the window of the installation, once it was shown
    low = 270  # the bottom panel's height in every picture that does not ask for more (else it depends on the one before)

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
            for o in j.get("outputs", ()):  # a queued job has none yet
                if m.key(o) in m.scene.keys():
                    m.display(o, False)
        for k in m.scene.keys():  # anything drawn under another key (a surface coloured by a cube)
            m.scene.set_visible(k, False)

    def structure_ready(self):
        """Until the structure being read is drawn (a grab taken earlier shows an empty 3D view)."""
        self.wait_for(lambda: self.m.scene.structure is not None and not self.m.reading, "the structure in 3D")
        self.m.scene.reset_view()  # another molecule was framed before
        self.settle(0.5)

    def run_example(self, wid, options=None, secs=JOB_TIMEOUT):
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
        self.wait_jobs(f"the {wid} example", secs)
        self.ran[wid] = p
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
        if m.mcp_btn.isChecked():
            m.mcp_btn.click()
        m.banner.hide()
        m.side.setCurrentIndex(0)
        m.scene.set_mode("select")
        m.scene.pick_point()  # the critical-point card
        m.scene.colour_atoms()  # atoms coloured by a table's values
        m.scene.set_style("ball-stick")
        m.scene.apply_look("Default")
        if self.potentials is not None:
            self.potentials.close()
        if (d := getattr(m.scene, "_export_dlg", None)) is not None:
            d.close()
        m.show_bottom(0)  # not the Results page of the picture before
        self.bottom(self.low)

    def bottom(self, height):
        """The bottom panel that high (a table or the XCW monitor needs room; reset() gives the view its room back)."""
        from PySide6 import QtCore
        self.m.resizeDocks([self.m.bottom_dock], [height], QtCore.Qt.Vertical)

    # -- the picture: what draws in 3D off screen; tests replace these three
    def scene_image(self):
        """The 3D view as an array."""
        return self.m.scene.image(scale=1)

    def thumbnails(self, button):
        """Every picture of the Look pop-up, at once (the pop-up makes them one by one while it is open)."""
        while button._todo:
            button._next()

    def preview(self, dialog):
        """The export window's preview, now (the window makes it 0.2 s after the last change)."""
        dialog._preview()

    def shot(self, name, marks=(), widget=None, popup=None):
        """The window as a picture; widget: that window alone (a dialog); popup: (a menu, the button it opens under),
        drawn where it would open, without opening it (an open menu takes the keyboard)."""
        from PySide6 import QtCore, QtGui
        from nosgui import theme
        m = self.m
        m.statusBar().clearMessage()  # "results of another structure were hidden": not this picture's subject
        self.app.processEvents()
        img = (widget or m).grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)
        p = QtGui.QPainter(img)
        if widget is None and m.centre.currentWidget() is m.scene and m.scene.isVisible():
            a = self.scene_image()
            h, w, c = a.shape
            q = QtGui.QImage(a.tobytes(), w, h, c * w, QtGui.QImage.Format_RGB888 if c == 3 else QtGui.QImage.Format_RGBA8888)
            p.drawImage(QtCore.QRect(m.scene.mapTo(m, QtCore.QPoint()), m.scene.size()), q)
            strip = m.scene.interact.strip  # the quick toggles lie on the view: the 3D picture covered them
            if strip.isVisible():
                p.drawPixmap(strip.mapTo(m, QtCore.QPoint()), strip.grab())
        if popup is not None:
            menu, button = popup
            p.drawPixmap(button.mapTo(m, QtCore.QPoint(0, button.height())), menu.grab())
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
            how = PREPARE[name](self)
            self.settle()
            self.shot(name, **(how or {}))


# -- one function per screenshot: the window into that state; may return shot() keywords
def _start(g):
    g.m.go_home()
    g.m.settings.setValue("tour/seen", False)
    g.m.tours.declined = False
    g.m.tours.offer()
    g.settle(1.5)


def _crystal(g, style="ball-stick", ellipsoids="rings"):
    """test.cif (the copper complex of the first task's example) opened as a user opens a CIF: its complete
    molecules, zoomed in on them; Display beside it."""
    from nosgui.project import example_root
    m, s = g.m, g.m.scene
    g.hide_results()
    m.go_home()
    cif = example_root("copper_complex", m.data_dir) / "copper_complex" / "test.cif"
    here = lambda: s.crystal is not None and not m.reading and m.shown_structure() == str(cif.resolve())
    if not here():
        m.open_path(cif, remember=False)
        g.wait_for(here, "the crystal of the copper complex")
        g.settle(1.5)  # the scene kept for this file (style, view) comes back after the structure
    s.set_crystal_view("molecules", wait=True)  # as a CIF opens
    s.set_style(style)
    s.set_theme(ellipsoids=ellipsoids)
    s.select_all()
    s.fit_selection()  # F
    s.select_none()
    if ellipsoids == "cut":
        s.zoom(1.35)  # near enough to see the octants
    m.side.setCurrentIndex(1)
    g.settle(2)


def _build_empty(g):
    g.hide_results()
    g.m.show_workflow("build")
    g.m.start_building()


def _build(g):
    """4-Nitrobenzoic acid from clicks: benzene, then two groups on opposite hydrogens; cleaned up by the library."""
    import numpy as np
    m = g.m
    _build_empty(g)
    b, s = m.builder, m.scene
    b.choose("Phenyl C₆H₅")
    b.click(-1, (0, 0, 0))
    for at, group in ((0, "Carboxy COOH"), (3, "Nitro NO₂")):
        b.choose(group)
        carbon = [i for i, z in enumerate(b.mol.z) if z == 6][at]
        b.click(next(i for i in b.mol.around(carbon) if b.mol.z[i] == 1))
    b.clean_up()
    g.wait_for(lambda: b.run is None, "the clean-up", JOB_TIMEOUT)
    x = np.array(b.mol.xyz)
    s.view_along(np.linalg.svd(x - x.mean(0))[2][2])  # onto the ring's plane
    s.rotate(12, 18)
    c, o = next((i, j) for i, j, order in b.mol.bonds if order == 2)
    s.select_atoms([c, o])


def _first_task(g):
    m = g.m
    _view("tsc_hkl", bottom=g.low)(g)
    m.scene.view_along("y")  # Y: the complex side by side, not end on
    return {"marks": [m.toolbar, m.project_dock, m.centre, m.task_dock, m.bottom_dock]}


def _view(wid, segment=None, options=None, boxes=(), bottom=380):
    def prepare(g):
        g.run_example(wid, options)
        g.bottom(bottom)  # before the view is framed: the table gets some rows
        g.structure_ready()
        g.m.show_bottom(2)
        if segment:
            g.segment(segment)
        for b in boxes:
            g.tick(b)
    return prepare


def _critical(g):
    import numpy as np
    from PySide6 import QtWidgets
    _view("basins", "Critical points", bottom=260)(g)
    s = g.m.scene
    for c in g.page().findChildren(QtWidgets.QComboBox) if g.page() is not None else ():
        if c.findText("bond") >= 0:
            c.setCurrentText("bond")  # Show: the table's rows of the kind that is clicked next
    x = np.asarray(s.structure.xyz)[[0, 1, 4]]  # the three-membered ring face on: its bond paths bend outwards
    s.view_along(np.cross(x[1] - x[0], x[2] - x[0]))
    c = s.pl.camera  # the molecule down and to the left: the card fills the upper right corner
    up = np.array(c.up)
    shift = 1.1 * up + 1.4 * np.cross(c.direction, up)
    c.position, c.focal_point = tuple(np.add(c.position, shift)), tuple(np.add(c.focal_point, shift))
    bend = lambda c: p["length"] - p["geometric_length"] if (p := c.get("bond_path")) else -1
    for k, o in s.objs.items():  # a click on the bond critical point of the most bent path: its card
        if cps := dict.get(o, "cps"):
            s.pick_point(k, max(range(len(cps)), key=lambda i: bend(cps[i])))
            break


def _electrons(g):
    _view("pda")(g)
    s = g.m.scene
    s.view_along("z")  # the molecule's plane, turned until both lone pairs are apart
    s.rotate(35, 25)


def _surface(kind, **look):
    """The copper complex of the first task with one map of it, started as that task's What next? starts it (its
    wavefunction carried over) with density and deformation density ticked; Display with the map's row chosen."""
    def prepare(g):
        m = g.m
        if "maps@copper" not in g.ran:
            first = g.run_example("tsc_hkl")
            g.hide_results()
            p = m.show_workflow("maps", carry={"inputs": {"wfn": first.files["wfn"]}, "options": {}})
            p.set_option("maps", ["rho", "def"])
            g.settle()
            p.run_btn.click()
            g.wait_jobs("the maps of the copper complex")
            g.ran["maps@copper"] = p
        p = m.show_workflow("maps")
        g.hide_results()
        for o in p.outputs:
            if str(o["path"]).endswith(f"_{kind}.cube"):
                m.display(o)
                g.settle(1)
                m.scene.select(m.key(o))
                if look:
                    m.scene.edit(m.key(o), **look)
        g.structure_ready()
        m.scene.view_along("y")
        m.side.setCurrentIndex(1)
    return prepare


DEFORMATION = dict(iso=0.015, opacity=0.7)  # as the guide's step sets them: the lobes apart, the molecule seen through


def _slice(g):
    from PySide6 import QtWidgets
    m, s = g.m, g.m.scene
    g.run_example("maps", {"maps": ["lap"], "res": 0.1})
    p = m.show_workflow("maps")
    g.hide_results()
    for o in p.outputs:
        if not str(o["path"]).endswith("_lap.cube"):
            continue
        m.display(o)
        g.settle(1)
        k = m.key(o)
        s.select(k)
        s.edit(k, visible=False)  # the isosurface; the plane has its own row
        g.structure_ready()
        s.set_style("wireframe")
        s.select_atoms([i for i, z in enumerate(s.structure.z) if z > 1])  # the ring
        s.slice_through_atoms()
        s._edit(k, contours=True, clog=True, interval=0.002)
        s.view_along(s.objs[k]["normal"])
        s.select_none()
    m.side.setCurrentIndex(1)
    g.settle(1)
    w = s.c_log
    while w is not None and not isinstance(w, QtWidgets.QScrollArea):
        w = w.parentWidget()
    if w is not None:
        w.ensureWidgetVisible(s.c_log)


def _look(g):
    _surface("def", **DEFORMATION)(g)
    b = g.m.look_btn
    b.fill()
    b._timer.stop()
    g.thumbnails(b)
    b.menu().adjustSize()
    return {"popup": (b.menu(), b)}


def _export(g):
    from PySide6 import QtCore
    from nosgui.scene_export import ExportDialog
    _surface("def", **DEFORMATION)(g)
    s = g.m.scene
    if getattr(s, "_export_dlg", None) is None:  # as Export image… makes it, but shown without taking the keyboard
        s._export_dlg = ExportDialog(s)
        s._export_dlg.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
    d = s._export_dlg
    d.show()
    d.preset.setCurrentIndex(d.preset.findText("RSC single column", QtCore.Qt.MatchStartsWith))
    d.look.setCurrentText("Publication")
    d._timer.stop()
    g.preview(d)
    return {"widget": d}


def _scan(g):
    m = g.m
    m.show_workflow("scan").exampleRequested.emit("biphenyl.xyz")
    g.structure_ready()
    m.dusk.guide.choose("turn", (0, 6), pick=True)
    m.scene.view_along("y")
    m.scene.rotate(0, 25)
    _scroll(g, m.dusk.guide.head)


def _scan_result(g):
    m = g.m
    p = m.show_workflow("scan", example=True)
    g.structure_ready()
    p.run_btn.click()
    g.wait_jobs("the scan of ammonia")
    m.show_bottom(2)
    g.bottom(400)
    if (i := m.results.currentIndex()) >= 0:  # not in the offscreen test
        m.results.widget(i).show_point(6)
    m.scene.rotate(0, -70)
    _scroll(g, p.steps[3][0])


def _search_with(g):
    """The page only: the installation in the list consists of empty files, no search is run."""
    from nosgui import external
    m = g.m
    home = m.local_dir / "potentials" / "mace-omol-0"
    home.mkdir(parents=True, exist_ok=True)
    for f in ("python.exe", "MACE-omol-0-extra-large-1024.model"):
        (home / f).touch()
    external.store([{"name": "MACE-OMOL-0", "python": str(home / "python.exe"), "model": str(home / "MACE-omol-0-extra-large-1024.model"), "device": "cpu"}])
    p = m.show_workflow("dusk")
    m.dusk_example()
    g.structure_ready()
    p.preset_group.button(1).click()
    p.task.setCurrentIndex(p.task.findData("ts"))
    p.search.setCurrentIndex(p.search.findText("MACE-OMOL-0"))
    _scroll(g, p.sections["task"])


def _potentials(g):
    from PySide6 import QtCore
    from nosgui import external
    from nosgui.external_view import Install
    external.store([])
    d = g.potentials = Install(g.m, r"C:\NoSpherA2\potentials")
    d.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
    d.show()
    g.wait_for(lambda: d.ways, "the ways to an environment")
    d.way.setCurrentIndex(next(i for i, w in enumerate(d.ways) if w[0] == "download"))  # the others show this computer's folders
    g.settle(0.5)
    return {"widget": d}


def _scroll(g, w):
    """The DUSK page from this widget on."""
    from PySide6 import QtCore
    g.settle(0.3)  # laid out
    g.m.dusk.scroll.verticalScrollBar().setValue(w.mapTo(g.m.dusk.body, QtCore.QPoint()).y() - 8)


def _dusk(g):
    """DUSK with the epoxide as its molecule (copied into the data folder), after a Quick look run."""
    from PySide6 import QtCore, QtWidgets
    m = g.m
    panel = m.show_workflow("dusk")
    if panel is None:
        raise RuntimeError("the DUSK panel did not open")
    if "dusk" not in g.ran:
        g.hide_results()
        folder = m.data_dir / "dusk_example"
        folder.mkdir(parents=True, exist_ok=True)
        panel.set_xyz(shutil.copy(ROOT / "src" / "nosgui" / "examples" / "epoxide_pairs" / "epoxide_b.xyz", folder / "epoxide.xyz"))
        panel.preset_group.button(0).click()  # Quick look
        g.settle()
        panel.run_btn.click()
        g.wait_jobs("the DUSK quick look")
        g.ran["dusk"] = panel
    g.structure_ready()
    sa = panel.findChild(QtWidgets.QScrollArea)
    g.settle(0.3)  # the results are laid out
    sa.verticalScrollBar().setValue(panel.plot.mapTo(sa.widget(), QtCore.QPoint()).y() - 8)  # the results, from the plot on
    m.show_bottom(0)


def _har(g):
    m = g.m
    if not m.olex2:
        m.find_olex2()
        g.wait_for(lambda: not m.looking, "the search for Olex2", 600)
    g.run_example("har", {"acc": "1"}, secs=1500)
    g.structure_ready()
    m.show_bottom(2)


def _har_check(g):
    _har(g)
    from nosgui.views import view_for
    shown = g.m.results.list.currentItem()
    if shown is None:  # the test's window runs nothing
        return None
    g.check = w = view_for({"kind": "log", "path": shown.toolTip()})  # the same view with room for all of it
    w.resize(840, 390)
    w.show()
    w.table.select_row([r["what"] for r in w.table.visible_rows()].index("X–H against neutron data"))
    g.settle()
    return {"widget": w}


def _har_compare(g):
    m = g.m
    if not m.olex2:
        m.find_olex2()
        g.wait_for(lambda: not m.looking, "the search for Olex2", 600)
    g.run_example("har_compare", {"acc": "2", "bases": ["def2-tzvp"]}, secs=5400)
    from nosgui.views import view_for
    if (shown := m.results.list.currentItem()) is None:  # the test's window runs nothing
        return None
    g.compare = w = view_for({"kind": "log", "path": shown.toolTip()})
    w.resize(980, 250)
    w.show()
    g.settle()
    return {"widget": w}


def _installations(g):
    m = g.m
    m.show_programs()
    g.wait_for(lambda: not m.looking, "the search for Olex2", 600)
    for t in m._programs.lists.values():  # the guide is public: no other folders of this computer
        for it in map(t.topLevelItem, range(t.topLevelItemCount())):
            it.setHidden(not (it.text(1).startswith("in use") or "Program Files" in it.text(2)))
    return {"widget": m._programs}


def _queue(g):
    m = g.m
    g.hide_results()
    for wid, opts in (("maps", {"maps": ["rho", "esp"], "res": 0.06}), ("esp_surface", {}), ("fukui", {})):
        p = m.show_workflow(wid, example=True)
        for k, v in opts.items():
            p.set_option(k, v)
        p.run_btn.click()
    g.hide_results()  # the epoxide's earlier results came back with it
    g.bottom(380)  # every job of this run in sight
    m.show_bottom(1)  # shot while the first still runs; the next reset() waits for the three
    g.settle(0.3)
    m.jobs.scrollToBottom()  # the running and the queued ones are the list's last


def _assistant(g):
    from nosgui import mcp
    from nosgui.project import example_root
    m = g.m
    m.mcp_btn.click()
    m.banner.text.setText(m.banner.text.text().replace(mcp.command(), r"C:\NoSpherA2-GUI\python\python.exe -m nosgui --mcp"))
    g.hide_results()
    wfn = example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.gbw"
    with contextlib.suppress(mcp.Refused):  # test_help's window starts no job
        mcp.call(m, "run_task", {"task": "esp_surface", "inputs": {"wfn": str(wfn)}})
    g.wait_jobs("the assistant's job")
    m.show_bottom(1)
    m.jobs.scrollToBottom()


def _failure(g):
    m = g.m
    j = {"id": 10 ** 6, "title": "Form factors for a refinement", "status": "failed", "started": time.time() - 3,
         "ended": time.time(), "outputs": [], "code": 1, "cwd": Path(tempfile.gettempdir()), "argv": [],
         "error": "0 asym atoms is imposible! something is wrong with reading the CIF!"}
    m.show_workflow("tsc_hkl", example=True)
    g.structure_ready()
    m._job_finished(j)


def _xcw(g):
    _view("xcw", bottom=560)(g)  # room for the monitor
    if (i := g.m.results.currentIndex()) >= 0 and hasattr(w := g.m.results.widget(i), "select"):  # not in the offscreen test
        w.select(5)  # the last step, its numbers under the plot
    g.settle(0.5)


PREPARE = {
    "start": _start,
    "open": _crystal,
    "build-empty": _build_empty,
    "build": _build,
    "first-task": _first_task,
    "results": _view("charges", boxes=("Colour atoms", "Show dipole arrows")),
    "critical-points": _critical,
    "electrons": _electrons,
    "density": _surface("rho", opacity=0.6),
    "deformation": _surface("def", **DEFORMATION),
    "slice": _slice,
    "look": _look,
    "ellipsoids": lambda g: _crystal(g, "ellipsoids", "cut"),
    "export": _export,
    "dusk": _dusk, "scan": _scan, "scan-result": _scan_result, "search-with": _search_with, "potentials": _potentials, "har": _har, "installations": _installations, "queue": _queue, "assistant": _assistant, "failure": _failure, "xcw": _xcw,
    "har-check": _har_check,
    "har-compare": _har_compare}


def main(argv=None):
    args = parse_args(argv)
    if args.list:
        for n, what in SHOTS:
            print(f"{n:22} {what}")
        return 0
    if args.text:
        write_text()
        return 0
    tmp = Path(tempfile.gettempdir())
    if Path.home() in tmp.parents:  # the pictures ship: no user name in a file field or log
        tmp = Path(ROOT.anchor) / "Temp"
        tmp.mkdir(exist_ok=True)
    scratch = tmp / "nosgui-guide"  # a plain name: file fields of the pictures show the end of this path
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir()
    os.environ["NOSGUI_SETTINGS"] = str(scratch / "settings.ini")  # read by settings_for and the presets
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # screenshots at exactly SIZE pixels
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    from nosgui import theme
    from nosgui.main import Main
    from nosgui.project import settings_for
    theme.apply(app, "light")
    settings, data = settings_for()
    m = Main(settings, data)
    code = 0
    g = Guide(app, m, args.out)
    if m.dll is None:
        print("The NoSpherA2 library was not found: result screenshots will fail (set NOSGUI_LIB).", file=sys.stderr)
    m.resize(*SIZE)
    m.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)  # the owner goes on typing elsewhere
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
    write_text()  # after the pictures: the package gets the new ones
    pngs = list(Path(args.out).glob("*.png"))
    print(f"{len(g.taken)} of {len(args.only)} screenshots; {len(pngs)} images in {args.out}, "
          f"{sum(f.stat().st_size for f in pngs) / 1e6:.1f} MB")
    return code


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    sys.exit(main())
