"""Guided tours: a spotlight over the main window that dims everything but one control, with a callout bubble
(title, text, "3 of 13", Back / Next / Skip tour). A step advances by itself when the expected thing happens.

A tour is data, `TOURS[id] = {"title", "steps": [step, ...]}`. A step:
    anchor   what to spotlight: a name for `anchor(main, name)` (Main.tour_anchor); none: the bubble sits in the middle
    title, text   the bubble; **bold** is allowed
    before   action run when the step starts (ACTIONS, "open:<task id>", "show:<crystal view>", "style:<style>",
             "segment:<button text>")
    wait     what moves on to the next step: an event (Tours.fire: "task:<id>", "input:<key>", "structure",
             "job_started", "job_done", "iso", "tab:display", "mode:distance", "selected", "style") or a condition
             of CONDITIONS, polled, which moves on once its value is true and differs from the step's start
    do       action for Next when the wait has not happened (it usually makes it happen)
    must     True: Next stays disabled while waiting (for Run: the user presses it)
    running, failed, nolib   texts that replace `text` while the job runs, after it failed, without a library
A waiting step never traps the user: "Skip this step" moves on without its action, and after WAIT_HINT seconds the
bubble says so; a failed job ends the wait for it with an explanation.
The overlay and the bubble are frameless tool windows above the main window: the dimming lets every click through,
so the spotlighted control (and everything else) stays usable. Esc in the bubble ends the tour; F6 moves the keyboard
between the bubble and the window."""
import re
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import theme
from nosgui.project import example_root

WAIT_HINT = 45  # seconds a step may wait before the bubble points at "Skip this step"
JOB_STEPS = [  # Run and wait for the job; shared by the tours that run a task
    {"anchor": "panel:runButton", "wait": "job_started", "must": True, "title": "Press Run",
     "text": "Click **Run**. The tour waits while NoSpherA2 computes; with the example this takes seconds.",
     "nolib": "Run needs the NoSpherA2 library, which was not found (File › Locate NoSpherA2 library…). "
              "Press Next to see the rest of the tour without a result."},
    {"anchor": "dock:bottom_dock", "wait": "job_done", "must": True, "title": "Running",
     "text": "The job has finished.",
     "running": "The **Log** shows NoSpherA2's output and a progress bar; in the task, Run has turned into **Cancel**. "
                "The tour goes on when the job ends.",
     "failed": "The job failed: the red message above the 3D view says why, and **What does this mean?** opens "
               "its help. Press Next to go on without the result."}]

TOURS = {
    "first": {"title": "Your first task: maps of the density", "steps": [
        {"anchor": "card:maps", "before": "home", "wait": "task:maps", "do": "open:maps", "title": "Pick a task",
         "text": "Each card is one task. Click **Maps of the density and related fields**."},
        {"anchor": "panel:exampleButton", "wait": "input:wfn", "do": "example", "title": "Fill in the example",
         "text": "Click **Try with example data**. It copies a small molecule (an epoxide, computed with ORCA) to "
                 "your user folder and fills in the task."},
        {"anchor": "panel:inputSlot", "title": "The input",
         "text": "Step 1 holds the files. Here: the wavefunction, the result of a quantum-chemical calculation. "
                 "Your own comes from ORCA (.gbw) or Gaussian (.fchk); F1 says where to find it."},
        {"anchor": "scene", "title": "Your molecule in 3D",
         "text": "Drag with the left mouse button to rotate, use the wheel to zoom, press **R** to reset the view. "
                 "Click an atom to see its name below the window."},
        {"anchor": "option:maps", "title": "Setting 1: which maps",
         "text": "The example asks for the **electron density**. Tick more if you like: they share one grid, so "
                 "several cost little more than one. Each **?** explains its setting."},
        {"anchor": "option:res", "title": "Setting 2: grid spacing",
         "text": "The distance between grid points. The example uses **0.5 Å** for a result in seconds; 0.1 Å gives "
                 "smooth pictures for a paper, with files 125 times larger."},
        *JOB_STEPS,
        {"anchor": "scene", "title": "The result",
         "text": "The density is drawn as a surface around the atoms. Everything denser than the **isovalue** lies "
                 "inside it."},
        {"anchor": "isovalue", "before": "tab:display", "wait": "iso", "title": "Change the isovalue",
         "text": "**Display** lists what is in the view; the controls of the row you click are below it. Drag the "
                 "isovalue slider or type **0.1** and press Enter: the surface shrinks towards the atoms. Smaller values give larger surfaces."},
        {"anchor": "dock:project_dock", "before": "project", "title": "Your results",
         "text": "Every job gets an entry with the files it made. **Tick** a map to draw it, **click** it to adjust "
                 "it under Display, **double-click** a table to open it, **right-click** to run it again."},
        {"anchor": "dock:bottom_dock", "before": "bottom", "title": "Log, jobs and results",
         "text": "**Log**: what NoSpherA2 writes. **Jobs**: every run, to cancel or run again. **Results**: one list "
                 "of tables and plots such as charges or fingerprint plots."},
        {"anchor": "panel:resultBox", "before": "tab:task", "title": "What next?",
         "text": "Step 4 lists the files: **Show** draws one, **Adjust the look** opens its colours. Steps 1 and 2 "
                 "are folded into one line each (click to open). **What next?** starts a follow-up task with these "
                 "files, e.g. critical points and basins. **‹ Home** goes back to all tasks."},
        {"anchor": "dock:help_dock", "before": "help", "title": "Help is always here",
         "text": "Press **F1** for help on whatever you are doing. **Help › Tours** has four more: the 3D viewer, a "
                 "crystal, reading results, and computing a wavefunction with DUSK."},
    ]},
    "viewer": {"title": "The 3D viewer", "steps": [
        {"anchor": "scene", "before": "crystal", "title": "Move the view",
         "text": "This is an example crystal. Left-drag rotates, the wheel zooms, Shift-drag moves; **R** resets. "
                 "Click into the view first so its keys work."},
        {"anchor": "scene", "wait": "selected", "title": "Select atoms",
         "text": "Click an atom to select it. **Ctrl+click** adds or removes one, **Shift+click** takes the whole "
                 "molecule. Ctrl+H hides the selection, Ctrl+Shift+H shows all again."},
        {"anchor": "tool:distance", "wait": "mode:distance", "title": "Measure",
         "text": "Press **M** or this button, then click two atoms. Shift+M measures angles, Ctrl+Shift+M dihedrals; "
                 "Esc ends the tool."},
        {"anchor": "molecule", "before": "tab:display", "wait": "style", "title": "Styles",
         "text": "Under **Display**, below the list of what is in the view, **Molecule and crystal**: ball and stick, sticks, "
                 "space filling, wireframe or displacement ellipsoids (keys **1** to **5**), sizes, labels, colours "
                 "and your measurements."},
        {"anchor": "selectionChip", "before": "tab:display", "title": "The selected atoms",
         "text": "While atoms are selected, this box gives them a style of their own: **Style**, size, **Colour…**, "
                 "**Label**, **Hide**; **Reset atoms** takes it back. **Select** widens the selection: by element, the whole "
                 "molecule, one bond further (**Ctrl+G**), within 4 Å."},
        {"anchor": "scene", "title": "Right-click, hover, double-click",
         "text": "**Right-click** an atom, a surface or the empty view for what can be done there. Rest the mouse on "
                 "an atom or a surface to read its name or the value under the cursor. **Double-click** centres "
                 "the view there; on a colour bar it sets the range of the colour scale."},
        {"anchor": "quickStrip", "title": "Quick toggles and views",
         "text": "Hydrogens, labels, the unit cell, the orientation axes (click an axis end to look along it) and "
                 "the orthographic projection. **Views** keeps camera positions with a small picture each: "
                 "**Ctrl+B** saves the one you see. They are kept with the scene."},
        {"anchor": "crystal", "before": "tab:display", "title": "Crystal packing",
         "text": "For a CIF: the asymmetric unit, whole molecules, the unit cell, a packing of cells or a cluster, "
                 "with hydrogen bonds and short contacts. The **3D view** menu has the same under Crystal."},
        {"anchor": "tool:save_image", "title": "Save a picture",
         "text": "This button (Ctrl+Alt+S) opens **Export image**: size, DPI, background, a preview. Ctrl+Shift+C copies the view. "
                 "3D view › Export 3D scene writes glTF, OBJ, VRML or POV-Ray."},
    ]},
    "crystal": {"title": "Looking at a crystal", "steps": [
        {"anchor": "scene", "before": "crystal", "title": "A crystal from its CIF",
         "text": "This is a crystal opened from its CIF (**File › Open**). A CIF opens as "
                 "**complete molecules** in the frame of the unit cell: no task and no library needed."},
        {"anchor": "crystal", "before": "tab:display", "title": "The crystal controls",
         "text": "**Display › Molecule and crystal › Crystal**: the space group, what to show, disorder parts, "
                 "ellipsoids and contacts. The **3D view › Crystal** menu has the same."},
        {"anchor": "crystal", "before": "tab:display", "wait": "show:packing", "do": "show:packing",
         "title": "Pack the cells", "text": "Set **Show** to **Packing**. **Cells** sets how many along a, b and c; "
                                           "press **A**, **B** or **C** in the view to look along an axis."},
        {"anchor": "molecule", "before": "tab:display", "wait": "style:ellipsoids", "do": "style:ellipsoids",
         "title": "Displacement ellipsoids",
         "text": "Set **Style** to **Displacement ellipsoids** (key **5**). **Ellipsoids** under Crystal sets the "
                 "probability: 50 % is the usual choice for a paper."},
        {"anchor": "crystal", "before": "tab:display", "wait": "hbonds", "do": "hbonds", "title": "Hydrogen bonds",
         "text": "Tick **hydrogen bonds** (dashed blue) and, if you like, **short contacts** (dashed red). "
                 "3D view › Crystal › **Table of contacts** lists them with distances and angles."},
        {"anchor": "tool:distance", "wait": "measured", "do": "measure", "title": "Measure a distance",
         "text": "Press **M** (or this button) and click two atoms, also symmetry copies. The distance appears in "
                 "the view and in Display's list of measurements; **Esc** ends the tool."},
        {"anchor": "tool:save_image", "title": "Save an image",
         "text": "This button (Ctrl+Alt+S) opens **Export image**: size, DPI, background. **Look** in the toolbar puts on a whole look, **3D view › Scene extras** adds axes and a "
                 "scale bar. F1 › *Making figures* has more."},
    ]},
    "results": {"title": "Reading results", "steps": [
        {"anchor": "card:basins", "before": "home", "wait": "task:basins", "do": "open:basins",
         "title": "A bonding analysis",
         "text": "Click **Critical points and basins (QTAIM, ELI-D)**. Its tables are typical of every analysis task."},
        {"anchor": "panel:exampleButton", "wait": "input:wfn", "do": "example", "title": "Fill in the example",
         "text": "Click **Try with example data**: the epoxide again."},
        *JOB_STEPS,
        {"anchor": "scene", "title": "Critical points",
         "text": "The critical points of the density are drawn as small spheres; while they are shown the molecule "
                 "turns into thin sticks so none hides inside an atom."},
        {"anchor": "results", "before": "bottom:results", "title": "One list of results",
         "text": "**Results** lists every table and plot you opened. The buttons above a table switch between its "
                 "parts, here critical points, QTAIM atoms, delocalisation and ELI-D basins."},
        {"anchor": "results:view", "before": "segment:QTAIM atoms", "wait": "halo", "do": "select-row",
         "title": "Rows and atoms", "text": "Click a row of **QTAIM atoms**: its atom lights up in 3D. Ctrl+click "
                                            "selects more; a click on a column title sorts."},
        {"anchor": "results:colour", "before": "segment:QTAIM atoms", "wait": "coloured", "do": "colour",
         "title": "Colour atoms by charge",
         "text": "Tick **Colour atoms by QTAIM charge**: negative atoms turn red, positive ones blue, with a colour "
                 "bar in the view."},
        {"anchor": "results:view", "title": "Take the numbers along",
         "text": "Right-click the table: **Copy selection**, **Copy whole table**, **Export CSV…** for a "
                 "spreadsheet. **F1** on a table explains how to read it."},
    ]},
    "dusk": {"title": "Running a calculation with DUSK", "steps": [
        {"anchor": "card:dusk", "before": "home", "wait": "task:dusk", "do": "open:dusk", "title": "Compute a wavefunction",
         "text": "Every task needs a density. Without ORCA or Gaussian, NoSpherA2's own **DUSK** computes the "
                 "wavefunction: a task can run it for you (**Density from** in its step 1), and this panel offers "
                 "every method. Click this card."},
        {"anchor": "dusk:inputSlot", "wait": "molecule", "do": "dusk-example", "title": "1 The molecule",
         "text": "Choose an **.xyz** file, open a structure in the 3D view and let DUSK use it, or click "
                 "**Try with example data**. Then set the charge and multiplicity below it and check the electron count."},
        {"anchor": "dusk:card", "title": "2 The method",
         "text": "**Quick look** checks the setup in seconds. **Standard DFT for HAR** (r²SCAN/def2-TZVP) is the "
                 "usual choice for a refinement. The line under the methods says how many basis functions that is "
                 "and roughly how long it takes."},
        {"anchor": "dusk:followMaps", "title": "Afterwards",
         "text": "Tick what should run on the new wavefunction: maps, form factors for a refinement, or the bonding "
                 "analysis. They start only if DUSK succeeded."},
        {"anchor": "dusk:runButton", "title": "3 Run",
         "text": "**Run** starts DUSK; the panel plots the SCF converging. HF and DFT write **<name>.owf.fchk** next "
                 "to the .xyz, ready for every other task."},
    ]},
}


def _open(m, wid):
    m.show_workflow(wid)


def _example(m):
    if (p := m.current_panel()) is not None and p.wf.get("example"):
        m.load_example(p)


def _crystal(m):
    if m.scene.crystal is None:
        m.open_path(example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.cif", remember=False)


def _page(m):
    """The page of the Results tab shown, or None."""
    return m.results.stack.currentWidget() if m.results_stack.currentIndex() == 1 else None


def _segment(m, text):
    if (page := _page(m)) is not None:
        b = next((b for b in page.findChildren(QtWidgets.QToolButton, "segment") if b.text().endswith(text)), None)
        if b is not None and not b.isChecked():
            b.click()


def _table(m):
    page = _page(m)
    return next((t for t in page.findChildren(QtWidgets.QTableView, "dataTable") if t.isVisibleTo(page)), None) if page else None


def _colour_box(m):
    page = _page(m)
    return next((c for c in page.findChildren(QtWidgets.QCheckBox) if c.text().startswith("Colour atoms")
                 and c.isVisibleTo(page)), None) if page else None


def _select_row(m):
    if (t := _table(m)) is not None and t.model().rowCount():
        t.selectRow(0)


def _measure(m):
    if m.scene.structure is not None and len(m.scene.structure.z) > 1:
        m.scene.add_measurement([0, 1])


ACTIONS = {"home": lambda m: m.go_home(), "example": _example, "crystal": _crystal,
           "tab:task": lambda m: m.side.setCurrentIndex(0), "tab:display": lambda m: m.side.setCurrentIndex(1),
           "bottom": lambda m: m.show_bottom(0), "bottom:results": lambda m: m.show_bottom(2),
           "project": lambda m: m.project_dock.show(), "dusk-example": lambda m: m.dusk.xyz or m.dusk_example(), "help": lambda m: m.show_help("overview"),
           "hbonds": lambda m: m.scene.set_hbonds(True), "measure": _measure, "select-row": _select_row,
           "colour": lambda m: (c := _colour_box(m)) is not None and c.setChecked(True)}
CONDITIONS = {  # polled waits: the value at the start of the step is remembered, a new true value moves on
    "molecule": lambda m: str(m.dusk.xyz or ""),
    "show:packing": lambda m: m.scene.crystal is not None and m.scene.show_mode == "packing",
    "style:ellipsoids": lambda m: m.scene.style == "ellipsoids",
    "hbonds": lambda m: m.scene.hbonds_on,
    "measured": lambda m: len(m.scene.meas),
    "halo": lambda m: tuple(m.scene.halo),
    "coloured": lambda m: m.scene.atom_values is not None}


def run_action(m, name):
    kind, _, arg = (name or "").partition(":")
    if kind == "open":
        _open(m, arg)
    elif kind == "show":
        m.scene.crystal is not None and m.scene.set_crystal_view(arg)
    elif kind == "style":
        m.scene.set_style(arg)
    elif kind == "segment":
        _segment(m, arg)
    elif name:
        ACTIONS[name](m)


def anchor(m, name):
    """The widget (or QRect in window coordinates) a tour step points at, or None when it is not there now."""
    kind, _, arg = name.partition(":")
    p = m.current_panel()
    if kind == "card":
        return next((c for c in m.start.cards if c.wf["id"] == arg), None)
    if kind == "option":
        return p.rows[arg][1] if p is not None and arg in p.rows else None
    if kind == "panel":
        found = p.findChildren(QtWidgets.QWidget, arg) if p is not None else []
        return next((c for c in found if c.isVisibleTo(p)), found[0] if found else None)  # a source not chosen hides its slot
    if kind == "dusk":
        return m.dusk.findChild(QtWidgets.QWidget, arg) if m.dusk is not None else None
    if kind == "dock":
        return getattr(m, arg, None)
    if kind == "tool":
        a = m.scene.actions().get(arg)
        return m.toolbar.widgetForAction(a) if a is not None else None
    if name == "scene":
        return m.centre
    if name == "isovalue":
        ws = [m.scene.c_iso, m.scene.c_iso_box]
        if not ws[0].isVisible():  # no map chosen: the list it is chosen in
            ws = [m.layer_list] if getattr(m, "layer_list", None) is not None and m.layer_list.isVisible() else []
        if not ws:
            return None
        r = QtCore.QRect()
        for w in ws:
            r |= QtCore.QRect(w.mapTo(m, QtCore.QPoint()), w.size())
        return r
    if name == "results":
        return m.results.list if _page(m) is not None else None
    if name == "results:view":
        return _page(m)
    if name == "results:colour":
        return _colour_box(m)
    if name == "molecule":
        return m.scene.mol_controls
    if name == "crystal":
        return m.scene.crystal_box
    return m.findChild(QtWidgets.QWidget, name)


def global_rect(m, t):
    """t's visible part in screen coordinates (clipped by scroll areas and docks), or None."""
    if isinstance(t, QtCore.QRect):
        return QtCore.QRect(m.mapToGlobal(t.topLeft()), t.size())
    if t is None or not t.isVisible():
        return None
    r, w = QtCore.QRect(t.mapToGlobal(QtCore.QPoint()), t.size()), t.parentWidget()
    while w is not None and not t.isWindow():
        r &= QtCore.QRect(w.mapToGlobal(QtCore.QPoint()), w.size())
        if w.isWindow():
            break
        w = w.parentWidget()
    return r if r.width() > 4 and r.height() > 4 else None


def reveal(t):
    """Scrolls every scroll area around t so it is in view."""
    if not isinstance(t, QtWidgets.QWidget):
        return
    w = t.parentWidget()
    while w is not None:
        if isinstance(w, QtWidgets.QScrollArea) and w.widget() is not None and w.widget().isAncestorOf(t):
            w.ensureWidgetVisible(t, 20, 40)
        w = w.parentWidget()


def _rich(text):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text.replace("<name>", "&lt;name&gt;"))


class Dim(QtWidgets.QWidget):
    """Darkens the window except a hole around the target; every mouse event goes through."""

    def __init__(self, m):
        super().__init__(m, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowTransparentForInput |
                         QtCore.Qt.WindowDoesNotAcceptFocus | QtCore.Qt.NoDropShadowWindowHint)
        for a in (QtCore.Qt.WA_TranslucentBackground, QtCore.Qt.WA_ShowWithoutActivating, QtCore.Qt.WA_TransparentForMouseEvents):
            self.setAttribute(a)
        self.hole = None

    def paintEvent(self, e):
        t = theme.tokens()
        dark = t["bg"] == theme.TOKENS["dark"]["bg"]
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        path = QtGui.QPainterPath()
        path.addRect(QtCore.QRectF(self.rect()))
        if self.hole is not None:
            path.addRoundedRect(QtCore.QRectF(self.hole), 8, 8)
        path.setFillRule(QtCore.Qt.OddEvenFill)
        p.fillPath(path, QtGui.QColor(0, 0, 0, 150 if dark else 105))
        if self.hole is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(t["accent"]), 3))
            p.drawRoundedRect(QtCore.QRectF(self.hole).adjusted(-1.5, -1.5, 1.5, 1.5), 9, 9)


class Bubble(QtWidgets.QWidget):
    WIDTH = 360

    def __init__(self, tour):
        super().__init__(tour.m, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.NoDropShadowWindowHint)
        self.tour = tour
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)  # rounded corners: the window is clear, the box painted
        self.setFixedWidth(self.WIDTH)
        self.count = QtWidgets.QLabel(objectName="tourCount")
        self.title = QtWidgets.QLabel(objectName="tourTitle", wordWrap=True)
        self.text = QtWidgets.QLabel(objectName="tourText", wordWrap=True, textFormat=QtCore.Qt.RichText)
        self.hint = QtWidgets.QLabel("Esc ends the tour. F6 moves the keyboard between this box and the window.",
                                     objectName="tourCount", wordWrap=True)
        self.waiting = QtWidgets.QLabel(objectName="tourCount", wordWrap=True, visible=False)
        self.skip = QtWidgets.QPushButton("&Skip tour", objectName="tourSkip", flat=True)
        self.skip_step = QtWidgets.QPushButton("Skip this ste&p", objectName="tourSkip", flat=True)
        self.skip_step.setToolTip("Go on without doing this step")
        self.back = QtWidgets.QPushButton("&Back")
        self.next = QtWidgets.QPushButton("&Next", default=True)
        self.next.setProperty("primary", True)
        self.skip.clicked.connect(lambda: tour.close(False))
        self.skip_step.clicked.connect(tour.skip_step)
        self.back.clicked.connect(tour.back)
        self.next.clicked.connect(tour.next)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.skip)
        row.addWidget(self.skip_step)
        row.addStretch()
        row.addWidget(self.back)
        row.addWidget(self.next)
        box = QtWidgets.QFrame(objectName="tourBubble")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)
        for w in (self.count, self.title, self.text, self.waiting, self.hint):
            lay.addWidget(w)
        lay.addSpacing(4)
        lay.addLayout(row)

    def restyle(self):
        t = theme.tokens()
        self.setStyleSheet(f"""
            #tourBubble {{ background: {t['surface']}; border: 2px solid {t['accent']}; border-radius: {t['radius_lg']}px; }}
            #tourCount {{ color: {t['text_muted']}; font-size: {t['font_small']}pt; }}
            #tourTitle {{ color: {t['text']}; font-size: {t['font_title']}pt; font-weight: bold; }}
            #tourText {{ color: {t['text']}; font-size: {t['font']}pt; }}
            #tourSkip {{ color: {t['text_muted']}; border: none; padding: 4px 2px; }}
            #tourSkip:hover, #tourSkip:focus {{ color: {t['accent']}; text-decoration: underline; }}""")

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Escape:
            self.tour.close(False)
        elif e.key() == QtCore.Qt.Key_Right and self.next.isEnabled():
            self.tour.next()
        elif e.key() == QtCore.Qt.Key_Left and self.back.isEnabled():
            self.tour.back()
        else:
            super().keyPressEvent(e)


class Tour(QtCore.QObject):
    ended = QtCore.Signal(str, bool)  # tour id, completed

    def __init__(self, m, tid):
        super().__init__(m)
        self.m, self.id, self.steps = m, tid, TOURS[tid]["steps"]
        self.i, self.state, self.active = -1, "", False
        self.dim, self.bubble = Dim(m), Bubble(self)
        self.timer = QtCore.QTimer(self, interval=150, timeout=self._tick)
        self.clock = QtCore.QElapsedTimer()  # how long the step has waited
        self._last, self._start_value = None, None

    def start(self):
        self.active = True
        QtWidgets.QApplication.instance().installEventFilter(self)
        self.go(0)
        self.timer.start()

    def step(self):
        return self.steps[self.i]

    def go(self, i):
        if i >= len(self.steps):
            return self.close(True)
        self.i, self.state = max(0, i), ""
        s = self.step()
        run_action(self.m, s.get("before"))
        if s.get("anchor"):
            reveal(anchor(self.m, s["anchor"]))
        self.clock.start()
        self._start_value = self._condition()
        self.update_bubble()
        self.place()

    def _condition(self):
        """The value of the step's polled wait (CONDITIONS), or None for an event or no wait."""
        cond = CONDITIONS.get(self.step().get("wait"))
        try:
            return cond(self.m) if cond else None
        except (AttributeError, TypeError):  # the thing it looks at is not there yet
            return None

    def _tick(self):
        """Polled waits, the hint on a long wait, and the spotlight following the window."""
        if not self.active:
            return
        v = self._condition()
        if v and v != self._start_value:
            return self.go(self.i + 1)
        b, long = self.bubble, self.waiting_long()
        text = ("The job is still running. “Skip this step” goes on; its result appears when it ends."
                if self.m.queue.current else "Still waiting? “Skip this step” goes on without it.") if long else ""
        if text != b.waiting.text():
            b.waiting.setText(text)
            b.waiting.setVisible(long)
            b.adjustSize()
        self.place()

    def waiting_long(self):
        s = self.step()
        return bool(s.get("wait")) and self.state != "failed" and self.clock.isValid() and self.clock.elapsed() > WAIT_HINT * 1000

    def skip_step(self):
        """Moves on without the step's action: nothing a tour waits for can trap the user."""
        if self.active:
            self.go(self.i + 1)

    def update_bubble(self):
        s, b = self.step(), self.bubble
        text = s.get(self.state) or (s.get("nolib") if s.get("wait") == "job_started" and not self.m.dll else None) or s["text"]
        if s.get("wait") == "job_done" and not self.state:
            text = s["running"] if self.m.queue.current else s["text"]
        b.restyle()
        b.count.setText(f"{self.i + 1} of {len(self.steps)}  ·  {TOURS[self.id]['title']}")
        b.title.setText(s["title"])
        b.text.setText(_rich(text))
        b.hint.setVisible(self.i == 0)
        b.skip_step.setVisible(bool(s.get("wait")) and self.i < len(self.steps) - 1)
        b.waiting.setText("")
        b.waiting.setVisible(False)  # _tick shows it once the step has waited long
        b.back.setEnabled(self.i > 0)
        b.next.setText("&Finish" if self.i == len(self.steps) - 1 else "&Next")
        b.next.setEnabled(self.can_next())
        b.setAccessibleName(f"Tour step {self.i + 1} of {len(self.steps)}: {s['title']}")
        b.setAccessibleDescription(re.sub(r"<[^>]+>", "", _rich(text)))
        b.adjustSize()
        if b.isActiveWindow() and not b.next.hasFocus():
            (b.next if b.next.isEnabled() else b.skip).setFocus()

    def can_next(self):
        s = self.step()
        if not s.get("must"):
            return True
        if s["wait"] == "job_started":
            return not self.m.dll
        return self.state != "running" and not (self.m.queue.current and not self.state)

    def fire(self, event):
        if not self.active:
            return
        s = self.step()
        if s.get("wait") == "job_done" and event in ("job_started", "job_failed"):
            self.state = "running" if event == "job_started" else "failed"
            return self.update_bubble()
        if event == s.get("wait"):
            self.go(self.i + 1)

    def next(self):
        before, s = self.i, self.step()
        if s.get("wait") and s.get("do"):
            run_action(self.m, s["do"])
        if self.active and self.i == before:
            self.go(before + 1)

    def back(self):
        if self.i > 0:
            self.go(self.i - 1)

    def close(self, completed=False):
        if not self.active:
            return
        self.active = False
        self.timer.stop()
        QtWidgets.QApplication.instance().removeEventFilter(self)
        for w in (self.dim, self.bubble):
            w.hide()
            w.deleteLater()
        self.ended.emit(self.id, completed)

    def eventFilter(self, obj, e):
        if e.type() == QtCore.QEvent.KeyPress and e.key() == QtCore.Qt.Key_F6 and self.active:
            b = self.bubble
            if b.isActiveWindow():
                self.m.activateWindow()
            else:
                b.activateWindow()
                (b.next if b.next.isEnabled() else b.skip).setFocus()
            return True
        return False

    def place(self):
        """Follows the window, the docks and the target: repaints the hole and moves the bubble when they moved."""
        if not self.active:
            return
        m, b = self.m, self.bubble
        hidden = not m.isVisible() or m.isMinimized() or QtWidgets.QApplication.activeModalWidget() is not None
        s = self.step()
        target = global_rect(m, anchor(m, s["anchor"])) if s.get("anchor") else None
        g = m.geometry()
        key = (hidden, g, target, b.sizeHint())
        if key == self._last:
            return
        self._last = key
        if hidden:
            self.dim.hide()
            b.hide()
            return
        self.dim.setGeometry(g)
        self.dim.hole = target.translated(-g.topLeft()).adjusted(-6, -6, 6, 6) if target else None
        self.dim.update()
        self.dim.show()
        b.adjustSize()
        b.move(bubble_pos(g, target, b.size()))
        b.show()
        b.raise_()



def bubble_pos(area, target, size, gap=14):
    """Top-left of the bubble: beside the target (right, left, below, above) where it fits inside `area`; inside a
    target too big for any of those; centred when there is no target."""
    w, h = size.width(), size.height()
    inner = area.adjusted(8, 8, -8, -8)
    if target is None:
        return QtCore.QPoint(area.center().x() - w // 2, area.center().y() - h // 2)
    c = target.center()
    clamp_x = lambda x: min(max(x, inner.left()), inner.right() - w)  # slide along the side rather than give it up
    clamp_y = lambda y: min(max(y, inner.top()), inner.bottom() - h)
    for x, y in ((target.right() + gap, clamp_y(c.y() - h // 2)), (target.left() - gap - w, clamp_y(c.y() - h // 2)),
                 (clamp_x(c.x() - w // 2), target.bottom() + gap), (clamp_x(c.x() - w // 2), target.top() - gap - h)):
        r = QtCore.QRect(x, y, w, h)
        if inner.contains(r) and not r.intersects(target):
            return r.topLeft()
    return QtCore.QPoint(clamp_x(target.left() + 16), clamp_y(target.bottom() - h - 16))  # inside: the target is huge


class Tours(QtCore.QObject):
    """Turns the window's signals into tour events, starts tours, offers the first one on the start page."""

    def __init__(self, m):
        super().__init__(m)
        self.m, self.tour, self.panels, self.declined = m, None, set(), False
        m.pages.currentChanged.connect(self._page)
        m.structureLoaded.connect(lambda _: self.fire("structure"))
        m.queue.jobStarted.connect(lambda j: self.fire("job_started"))
        m.queue.jobFinished.connect(lambda j: self.fire("job_done" if j["status"] in ("done", "stopped") else "job_failed"))
        m.side.currentChanged.connect(lambda i: self.fire("tab:" + m.side.tabText(i).lower()))
        m.when_scene(self._scene_events)

    def _scene_events(self):
        sc = self.m.scene
        sc.c_iso.valueChanged.connect(lambda _: self.fire("iso"))
        sc.c_iso_box.editingFinished.connect(lambda: self.fire("iso"))
        sc.modeChanged.connect(lambda mode: self.fire(f"mode:{mode}"))
        sc.atomSelectionChanged.connect(lambda sel: sel and self.fire("selected"))
        for k, a in sc.actions().items():
            if k.startswith("style_"):
                a.toggled.connect(lambda on: on and self.fire("style"))

    def fire(self, event):
        if self.tour is not None:
            self.tour.fire(event)

    def _page(self, i):
        m, w = self.m, self.m.pages.widget(i)
        if w in m.panels.values():
            if w not in self.panels:
                self.panels.add(w)
                w.inputChanged.connect(lambda key, path: path and self.fire(f"input:{key}"))
            self.fire(f"task:{w.wf['id']}")
        elif w is not None and w is m.dusk:
            self.fire("task:dusk")
        if w is m.start:
            self.offer()
        else:
            m.task_banner.clear("tour")

    def offer(self):
        """The dialog-free invitation above the start page, until the user took the tour or said "Not now"."""
        m = self.m
        if self.tour is None and not self.declined and not m.settings.value("tour/seen", False, bool):
            m.task_banner.say("<b>New here?</b> The 3-minute tour runs one real task with example data.", "info",
                              "Take the tour", lambda: self.start("first"), "tour", ("Not now", self.not_now))

    def not_now(self):
        self.declined = True
        self.m.settings.setValue("tour/seen", True)
        self.m.task_banner.clear("tour")

    def start(self, tid):
        """Waits for the 3D view (the steps point into it)."""
        return self.m.when_scene(lambda: self._start(tid))

    def _start(self, tid):
        if self.tour is not None:
            self.tour.close(False)
        self.m.task_banner.clear("tour")
        self.m.settings.setValue("tour/seen", True)
        self.tour = Tour(self.m, tid)
        self.tour.ended.connect(self._ended)
        self.tour.start()
        return self.tour

    def _ended(self, tid, completed):
        self.tour = None


def install(m, menu):
    """Help › Tours, the events, and the first-start invitation."""
    m.tours = Tours(m)
    sub = menu.addMenu("&Tours")
    for tid, t in TOURS.items():
        sub.addAction(t["title"], lambda tid=tid: m.tours.start(tid))
    m.tours.offer()
    return m.tours
