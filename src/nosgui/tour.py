"""Guided tours: a spotlight over the main window that dims everything but one control, with a callout bubble
(title, text, "3 of 13", Back / Next / Skip tour). A step advances by itself when the expected thing happens.

A tour is data, `TOURS[id] = {"title", "steps": [step, ...]}`. A step:
    anchor   what to spotlight: a name for `anchor(main, name)` (Main.tour_anchor); none: the bubble sits in the middle
    title, text   the bubble; **bold** is allowed
    before   action run when the step starts (ACTIONS, or "open:<task id>")
    wait     event that moves on to the next step (Tours.fire): "task:<id>", "input:<key>", "structure",
             "job_started", "job_done", "iso", "tab:display", "mode:distance", "selected", "style"
    do       action for Next when the event has not happened (it usually makes the event happen)
    must     True: Next stays disabled while waiting (for Run: the user presses it)
    running, failed, nolib   texts that replace `text` while the job runs, after it failed, without a library
The overlay and the bubble are frameless tool windows above the main window: the dimming lets every click through,
so the spotlighted control (and everything else) stays usable. Esc in the bubble ends the tour; F6 moves the keyboard
between the bubble and the window."""
import re
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import theme
from nosgui.project import example_root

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
        {"anchor": "panel:runButton", "wait": "job_started", "must": True, "title": "Press Run",
         "text": "Click **Run**. The tour waits while NoSpherA2 computes; with the example this takes seconds.",
         "nolib": "Run needs the NoSpherA2 library, which was not found (File › Locate NoSpherA2 library…). "
                  "Press Next to see the rest of the tour without a result."},
        {"anchor": "dock:bottom_dock", "wait": "job_done", "must": True, "title": "Running",
         "text": "The job has finished.",
         "running": "The **Log** shows NoSpherA2's output and a progress bar. The tour goes on when the job ends.",
         "failed": "The job failed: the red message above the 3D view says why, and **What does this mean?** opens "
                   "its help. Press Next to go on."},
        {"anchor": "scene", "title": "The result",
         "text": "The density is drawn as a surface around the atoms. Everything denser than the **isovalue** lies "
                 "inside it."},
        {"anchor": "isovalue", "before": "tab:display", "wait": "iso", "title": "Change the isovalue",
         "text": "Under **Display**, drag the isovalue slider or type **0.1** and press Enter: the surface shrinks "
                 "towards the atoms. Smaller values give larger surfaces."},
        {"anchor": "dock:project_dock", "before": "project", "title": "Your results",
         "text": "Every job gets an entry with the files it made. **Tick** a map to draw it, **click** it to adjust "
                 "it under Display, **double-click** a table to open it, **right-click** for its folder."},
        {"anchor": "dock:bottom_dock", "before": "bottom", "title": "Log, jobs and tables",
         "text": "**Log**: what NoSpherA2 writes. **Jobs**: every run, to cancel or rerun. **Results**: tables and "
                 "plots such as charges or fingerprint plots."},
        {"anchor": "panel:resultBox", "before": "tab:task", "title": "What next?",
         "text": "Step 4 lists the files and suggests follow-up tasks that take them over, e.g. critical points and "
                 "basins from this wavefunction. **‹ Home** goes back to all tasks."},
        {"anchor": "dock:help_dock", "before": "help", "title": "Help is always here",
         "text": "Press **F1** for help on whatever you are doing. The Help menu has the user guide and two more tours: "
                 "the 3D viewer, and computing a wavefunction with OCC."},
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
         "text": "Ball and stick, sticks, space filling, wireframe or displacement ellipsoids (keys **1** to **5**), "
                 "atom and bond size, labels and colours. Your measurements are listed here too."},
        {"anchor": "crystal", "before": "tab:display", "title": "Crystal packing",
         "text": "For a CIF: the asymmetric unit, whole molecules, the unit cell, a packing of cells or a cluster, "
                 "with hydrogen bonds and short contacts. The **3D view** menu has the same under Crystal."},
        {"anchor": "tool:save_image", "title": "Save a picture",
         "text": "**Ctrl+Shift+S** saves the view as a PNG at twice its size; Ctrl+Shift+C copies it. "
                 "3D view › Export 3D scene writes glTF, OBJ, VRML or POV-Ray."},
    ]},
    "occ": {"title": "Running a calculation with OCC", "steps": [
        {"anchor": "card:occ", "before": "home", "wait": "task:occ", "do": "open:occ", "title": "Compute a wavefunction",
         "text": "Every task needs a wavefunction. Without ORCA or Gaussian, the bundled **OCC** computes one. "
                 "Click this card."},
        {"anchor": "occ:inputSlot", "title": "1 The molecule",
         "text": "Choose an **.xyz** file, or open a structure in the 3D view and let OCC use it. Then set the "
                 "charge and multiplicity below it and check the electron count."},
        {"anchor": "occ:card", "title": "2 The method",
         "text": "**Quick look** checks the setup in seconds. **Standard DFT for HAR** (r²SCAN/def2-TZVP) is the "
                 "usual choice for a refinement."},
        {"anchor": "occ:followMaps", "title": "Afterwards",
         "text": "Tick what should run on the new wavefunction right away: maps, form factors for a refinement, "
                 "or the bonding analysis."},
        {"anchor": "occ:runButton", "title": "3 Run",
         "text": "**Run** starts OCC; the panel shows the SCF converging. HF and DFT write **<name>.owf.fchk** next "
                 "to the .xyz, ready for every other task."},
    ]},
}


def _open(m, wid):
    m.show_workflow(wid)


def _example(m):
    if (p := m.current_panel()) is not None and p.wf.get("example"):
        m.load_example(p)


def _crystal(m):
    if getattr(m.scene, "crystal", None) is None:
        m.open_path(example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.cif", remember=False)


ACTIONS = {"home": lambda m: m.go_home(), "example": _example, "crystal": _crystal,
           "tab:task": lambda m: m.side.setCurrentIndex(0), "tab:display": lambda m: m.side.setCurrentIndex(1),
           "bottom": lambda m: m.show_bottom(0), "project": lambda m: m.project_dock.show(),
           "help": lambda m: m.show_help("overview")}


def run_action(m, name):
    if name and name.startswith("open:"):
        _open(m, name[5:])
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
        return p.findChild(QtWidgets.QWidget, arg) if p is not None else None
    if kind == "occ":
        return m.occ.findChild(QtWidgets.QWidget, arg) if m.occ is not None else None
    if kind == "dock":
        return getattr(m, arg, None)
    if kind == "tool":
        a = m.scene.actions().get(arg) if isinstance(m.scene.actions(), dict) else None
        return m.toolbar.widgetForAction(a) if a is not None else None
    if name == "scene":
        return m.centre
    if name == "isovalue":
        ws = [w for w in (getattr(m.scene, "c_iso", None), getattr(m.scene, "c_iso_box", None)) if w is not None]
        if not ws or not ws[0].isVisible():
            return None
        r = QtCore.QRect()
        for w in ws:
            r |= QtCore.QRect(w.mapTo(m, QtCore.QPoint()), w.size())
        return r
    if name == "molecule":
        return getattr(m.scene, "mol_controls", None)
    if name == "crystal":
        return getattr(m.scene, "crystal_box", None)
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
        self.skip = QtWidgets.QPushButton("&Skip tour", objectName="tourSkip", flat=True)
        self.back = QtWidgets.QPushButton("&Back")
        self.next = QtWidgets.QPushButton("&Next", default=True)
        self.next.setProperty("primary", True)
        self.skip.clicked.connect(lambda: tour.close(False))
        self.back.clicked.connect(tour.back)
        self.next.clicked.connect(tour.next)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.skip)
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
        for w in (self.count, self.title, self.text, self.hint):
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
        self.timer = QtCore.QTimer(self, interval=150, timeout=self.place)
        self._last = None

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
        self.update_bubble()
        self.place()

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

    def grab(self):
        """The window with the overlay and the bubble painted on, as the user sees it (for screenshots)."""
        img = self.m.grab()
        p = QtGui.QPainter(img)
        g = self.m.geometry()
        p.drawPixmap(0, 0, self.dim.grab())
        p.drawPixmap(self.bubble.pos() - g.topLeft(), self.bubble.grab())
        p.end()
        return img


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
        m.queue.jobFinished.connect(lambda j: self.fire("job_done" if j["status"] == "done" else "job_failed"))
        m.side.currentChanged.connect(lambda i: self.fire("tab:" + m.side.tabText(i).lower()))
        sc = m.scene
        if hasattr(sc, "c_iso"):
            sc.c_iso.valueChanged.connect(lambda _: self.fire("iso"))
            sc.c_iso_box.editingFinished.connect(lambda: self.fire("iso"))
        if hasattr(sc, "modeChanged"):
            sc.modeChanged.connect(lambda mode: self.fire(f"mode:{mode}"))
        if hasattr(sc, "atomSelectionChanged"):
            sc.atomSelectionChanged.connect(lambda sel: sel and self.fire("selected"))
        for k, a in (sc.actions() if isinstance(sc.actions(), dict) else {}).items():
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
        elif w is not None and w is m.occ:
            self.fire("task:occ")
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
