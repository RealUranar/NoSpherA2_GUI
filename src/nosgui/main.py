"""The main window: a 3D scene in the middle, the task on the right (start page -> guided workflow -> all options),
the project tree on the left, log / jobs / result tables at the bottom."""
import json, os, re, shlex, subprocess, sys, time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import theme
from nosgui.forms import SCHEMA, FlagForm, build_argv
from nosgui.project import (REPO, STATUS_ICON, STRUCTURE_EXT, Call, ProjectTree, duration, example_root, find_library,
                            job_env)
from nosgui.results import _classify, parse_critical_points, read_face_values
from nosgui.runner import JobQueue
from nosgui.start import StartPage
from nosgui.structure import load_structure
from nosgui.viewer import SceneView
from nosgui.workflow import WorkflowPanel, command_line, load_workflows

ONE_SHOT = {f["flag"] for f in SCHEMA if f["one_shot"]}
VIEWABLE = {"nbo", "fingerprint", "tsc", "table", "log"}
OCC_CARD = {"id": "occ", "title": "Run a quantum-chemical calculation (OCC)", "group": "Tools", "order": 5,
            "icon": "wavefunction", "inputs": [],
            "summary": "Compute a wavefunction for a molecule with the bundled OCC program; the other tasks take it from there."}
SHORTCUTS = [("Ctrl+O", "Open a file"), ("Alt+Home", "Back to all tasks"), ("Ctrl+E", "All options (expert page)"),
             ("Alt+R", "Run the task (in the panel)"), ("Esc", "Stop picking atoms"), ("Ctrl+Shift+S", "Save an image of the 3D view"),
             ("Ctrl+L", "Show the log"), ("F1", "Getting started")]


def _optional(name, attr):
    """A module another agent may not have written yet: the attribute, or None."""
    try:
        return getattr(__import__(f"nosgui.{name}", fromlist=[attr]), attr)
    except Exception:  # absent or broken: the window works without it
        return None


def _git_hash():
    try:
        head = (REPO / ".git" / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head[:8]
        ref = REPO / ".git" / head[5:]
        if ref.is_file():
            return ref.read_text().strip()[:8]
        packed = (REPO / ".git" / "packed-refs").read_text()
        return next(l.split()[0][:8] for l in packed.splitlines() if l.endswith(head[5:]))
    except (OSError, StopIteration):
        return ""


class Banner(QtWidgets.QFrame):
    """One message above the 3D view in plain words, with an optional button."""

    def __init__(self):
        super().__init__(objectName="banner", visible=False, minimumWidth=200)
        self.text = QtWidgets.QLabel(wordWrap=True, textInteractionFlags=QtCore.Qt.TextSelectableByMouse)
        self.button = QtWidgets.QPushButton(visible=False)
        self.button.clicked.connect(lambda: self.action and self.action())
        close = QtWidgets.QToolButton(autoRaise=True, icon=self.style().standardIcon(QtWidgets.QStyle.SP_TitleBarCloseButton))
        close.setAccessibleName("Close the message")
        close.clicked.connect(self.hide)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 6, 6)
        self.text.setMinimumWidth(120)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.button)
        lay.addWidget(close)
        self.action, self.tag = None, ""

    def say(self, text, kind="info", button="", action=None, tag=""):
        self.text.setText(text)
        self.action, self.tag = action, tag
        self.button.setText(button)
        self.button.setVisible(bool(button))
        theme.set_prop(self, "kind", kind)
        self.show()

    def clear(self, tag):
        if self.tag == tag:
            self.hide()


class Main(QtWidgets.QMainWindow):
    structureLoaded = QtCore.Signal(str)

    def __init__(self, settings=None, data_dir=None, library=""):
        """library: path, None for none, "" to look it up (NOSGUI_LIB > saved > development build)."""
        super().__init__()
        self.setWindowTitle("NoSpherA2")
        self.setAcceptDrops(True)
        self.settings = settings or QtCore.QSettings("AKL", "nosgui")
        self.data_dir = Path(data_dir or QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation))
        self.dll = find_library(self.settings.value("dll", "")) if library == "" else library and Path(library)
        self.workflows = {w["id"]: w for w in load_workflows()}
        self.OccPanel = _optional("occ", "OccPanel")
        self.view_for = _optional("views", "view_for")
        self.panels, self.meta, self.icons, self.keys = {}, {}, [], {}
        self.picking, self.occ, self.build_line, self._revealed = None, None, "", set()
        self.queue = JobQueue(self, job_env())
        self.scene = SceneView()
        self._centre()
        self._task_dock()
        self._project_dock()
        self._bottom_dock()
        self._actions()
        self._wire()
        self.default_state = self.saveState(1)
        if self.settings.value("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
            self.restoreState(self.settings.value("state"), 1)
        else:
            self.resize(1500, 950)
            self.project_dock.hide()  # first start: only what a new user needs; both appear once there is something in them
            self.bottom_dock.hide()
        self.set_library(self.dll)
        self._session_start()

    # ---- layout ------------------------------------------------------------------------------------------
    def _centre(self):
        self.banner = Banner()
        empty = QtWidgets.QWidget(objectName="emptyScene")
        v = QtWidgets.QVBoxLayout(empty)
        v.addStretch(2)
        self.empty_icon = QtWidgets.QLabel(alignment=QtCore.Qt.AlignCenter)
        title = QtWidgets.QLabel("Open a structure or pick a task to begin", alignment=QtCore.Qt.AlignCenter)
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.5)
        f.setBold(True)
        title.setFont(f)
        hint = QtWidgets.QLabel("Molecules, wavefunctions, CIFs, cubes and result files open here in 3D.\n"
                                "Drop a file anywhere on this window, or choose a task on the right.",
                                alignment=QtCore.Qt.AlignCenter, objectName="hintLabel")
        self.empty_open = QtWidgets.QPushButton("Open a file…")
        self.empty_open.setProperty("primary", True)
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        row.addWidget(self.empty_open)
        row.addStretch()
        for w in (self.empty_icon, title, hint):
            v.addWidget(w)
        v.addSpacing(8)
        v.addLayout(row)
        v.addStretch(3)
        self.centre = QtWidgets.QStackedWidget(minimumWidth=320)  # the empty-state text must not set the window's width
        self.centre.addWidget(empty)
        self.centre.addWidget(self.scene)
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.banner)
        lay.addWidget(self.centre, 1)
        self.setCentralWidget(w)

    def _dock(self, title, name, widget, area):
        d = QtWidgets.QDockWidget(title, self, objectName=name)
        d.setWidget(widget)
        d.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetClosable |
                      QtWidgets.QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, d)
        return d

    def _task_dock(self):
        self.start = StartPage(self._cards(), self._recent())
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self.start)
        self.crumbs = QtWidgets.QWidget(objectName="breadcrumb", visible=False)
        h = QtWidgets.QHBoxLayout(self.crumbs)
        h.setContentsMargins(8, 4, 8, 0)
        self.home_link = QtWidgets.QPushButton("‹ Home", flat=True)
        self.home_link.setProperty("link", True)
        self.home_link.setCursor(QtCore.Qt.PointingHandCursor)
        self.home_link.setAccessibleName("Back to all tasks")
        self.crumb = QtWidgets.QLabel(objectName="hintLabel")
        h.addWidget(self.home_link)
        h.addWidget(self.crumb, 1)
        self.expert = self._expert_page()
        self.pages.addWidget(self.expert)
        task = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(task)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.crumbs)
        v.addWidget(self.pages, 1)
        body = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(body)
        if mol := getattr(self.scene, "mol_controls", None):  # the viewer's molecule panel, when it has one
            v.addWidget(QtWidgets.QLabel("Molecule", objectName="groupHeading"))
            v.addWidget(mol)
            v.addSpacing(10)
        v.addWidget(QtWidgets.QLabel("Selected result", objectName="groupHeading"))
        self.display_hint = QtWidgets.QLabel("Tick a result in the Project tree, then click it: its isovalue, colours "
                                             "and slice are set here.", wordWrap=True, objectName="hintLabel")
        v.addWidget(self.display_hint)
        v.addWidget(self.scene.controls)
        v.addStretch()
        display = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        display.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        display.setWidget(body)
        self.side = QtWidgets.QTabWidget(documentMode=True, minimumWidth=340)
        self.side.addTab(task, "Task")
        self.side.addTab(display, "Display")
        self.task_dock = self._dock("Task", "taskDock", self.side, QtCore.Qt.RightDockWidgetArea)
        self.task_dock.setTitleBarWidget(QtWidgets.QWidget())  # the tabs name it; a second title is chrome

    def _expert_page(self):
        page = QtWidgets.QWidget()
        self.form = FlagForm()
        self.lib_edit = QtWidgets.QLineEdit(placeholderText="NoSpherA2 library (.dll / .so)")
        self.folder_edit = QtWidgets.QLineEdit(placeholderText="Working folder (default: folder of -wfn)")
        self.extra = QtWidgets.QLineEdit(placeholderText="Extra arguments, passed verbatim")
        self.preview = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
        self.preview.setFixedHeight(self.preview.fontMetrics().lineSpacing() * 3 + 14)
        self.expert_note = QtWidgets.QLabel(objectName="problemLabel", wordWrap=True)
        self.expert_run = QtWidgets.QPushButton("Run", objectName="runButton")
        self.expert_run.setProperty("primary", True)
        intro = QtWidgets.QLabel("Every NoSpherA2 option. Tick a flag and give its values; the command below is what runs.",
                                 wordWrap=True, objectName="hintLabel")
        opts = QtWidgets.QFormLayout()
        for label, edit, pick in (("Library", self.lib_edit, self._pick_library), ("Folder", self.folder_edit, self._pick_folder)):
            row = QtWidgets.QHBoxLayout()
            row.addWidget(edit)
            b = QtWidgets.QToolButton(text="…")
            b.setAccessibleName(f"Choose the {label.lower()}")
            b.clicked.connect(pick)
            row.addWidget(b)
            opts.addRow(label, row)
        opts.addRow("Extra", self.extra)
        opts.addRow("Command", self.preview)
        run = QtWidgets.QHBoxLayout()
        run.addWidget(self.expert_note, 1)
        run.addWidget(self.expert_run)
        lay = QtWidgets.QVBoxLayout(page)
        lay.addWidget(intro)
        lay.addWidget(self.form, 1)
        lay.addLayout(opts)
        lay.addLayout(run)
        return page

    def _project_dock(self):
        self.tree = ProjectTree()
        self.project_dock = self._dock("Project", "projectDock", self.tree, QtCore.Qt.LeftDockWidgetArea)

    def _bottom_dock(self):
        log = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(log)
        v.setContentsMargins(6, 6, 6, 6)
        row = QtWidgets.QHBoxLayout()
        self.step = QtWidgets.QLabel("No job running.", minimumWidth=80)
        self.step.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.bar = QtWidgets.QProgressBar(textVisible=False, visible=False, maximumWidth=260)
        self.elapsed = QtWidgets.QLabel(objectName="hintLabel")
        self.cancel_btn = QtWidgets.QPushButton("Cancel", enabled=False)
        row.addWidget(self.step, 2)
        row.addWidget(self.bar, 1)
        row.addWidget(self.elapsed)
        row.addWidget(self.cancel_btn)
        self.last_line = QtWidgets.QLabel(objectName="hintLabel")
        self.last_line.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.log = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
        self.log.setMaximumBlockCount(50000)
        self.log.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.log.setPlaceholderText("The output of the running job appears here.")
        v.addLayout(row)
        v.addWidget(self.last_line)
        v.addWidget(self.log, 1)

        jobs = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(jobs)
        v.setContentsMargins(6, 6, 6, 6)
        self.jobs = QtWidgets.QTreeWidget(rootIsDecorated=False, uniformRowHeights=True)
        self.jobs.setHeaderLabels(["Job", "Status", "Started", "Duration"])
        self.jobs.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        row = QtWidgets.QHBoxLayout()
        self.job_buttons = {}
        for name, fn in (("Cancel", self._job_cancel), ("Remove", self._job_remove), ("Rerun", self._job_rerun),
                         ("Clear finished", self.queue.clear_finished)):
            b = self.job_buttons[name] = QtWidgets.QPushButton(name)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        v.addWidget(self.jobs, 1)
        v.addLayout(row)

        self.results = QtWidgets.QTabWidget(tabsClosable=True, documentMode=True)
        self.results.tabCloseRequested.connect(lambda i: self.results.widget(i).deleteLater() or self.results.removeTab(i)
                                               or self._results_empty())
        self.results_stack = QtWidgets.QStackedWidget()
        self.results_stack.addWidget(QtWidgets.QLabel("Tables and plots of a result open here: double-click a charge, "
                                                      "NBO, basin, fingerprint or form-factor result in the Project tree.",
                                                      wordWrap=True, alignment=QtCore.Qt.AlignCenter, objectName="hintLabel"))
        self.results_stack.addWidget(self.results)
        self.bottom = QtWidgets.QTabWidget(documentMode=True)
        self.bottom.addTab(log, "Log")
        self.bottom.addTab(jobs, "Jobs")
        self.bottom.addTab(self.results_stack, "Results")
        self.bottom_dock = self._dock("Output", "bottomDock", self.bottom, QtCore.Qt.BottomDockWidgetArea)
        self.bottom_dock.setTitleBarWidget(QtWidgets.QWidget())
        self.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)
        self.setCorner(QtCore.Qt.BottomLeftCorner, QtCore.Qt.LeftDockWidgetArea)
        self.tick = QtCore.QTimer(self, interval=1000, timeout=self._tick)

    def _act(self, text, fn, icon=None, key=None, tip=None, checkable=False):
        a = QtGui.QAction(text, self, checkable=checkable)
        a.triggered.connect(fn)
        if key:
            a.setShortcut(QtGui.QKeySequence(key))
        if tip:
            a.setToolTip(tip)
        if icon:
            self.icons.append((a, icon))
            a.setIcon(theme.icon(icon))
        return a

    def _actions(self):
        A = self._act
        self.a_home = A("Home", self.go_home, "home", "Alt+Home", "All tasks")
        self.a_open = A("Open file…", self.open_dialog, "open", QtGui.QKeySequence.Open, "Open a structure, cube or result file")
        self.a_expert = A("All options (expert)", self.show_expert, "settings", "Ctrl+E")
        self.a_lib = A("Locate NoSpherA2 library…", self._pick_library)
        self.a_save = A("Save image…", self.save_image, "save-image", "Ctrl+Shift+S", "Save the 3D view as an image")
        self.a_labels = A("Atom labels", lambda on: self.scene.set_labels(on), "labels", tip="Show atom labels", checkable=True)
        self.a_bg = A("Dark 3D background", lambda on: self.scene.set_background("dark" if on else "light"), checkable=True)
        self.a_dark = A("Dark mode", self._set_dark, "background", tip="Dark mode for the whole window", checkable=True)
        self.a_dark.setChecked(theme.tokens()["bg"] == theme.TOKENS["dark"]["bg"])
        self.a_help = A("Getting started", self.getting_started, "help", "F1")
        self.a_keys = A("Keyboard shortcuts", self.show_shortcuts)
        self.a_about = A("About", self.about)
        self.a_reset = A("Reset layout", self.reset_layout)
        self.a_log = A("Log", lambda: self.show_bottom(0), key="Ctrl+L")
        self.a_restore = A("Reopen the last structure on start", lambda on: self.settings.setValue("restore_structure", on),
                           checkable=True)
        self.a_restore.setChecked(self.settings.value("restore_structure", True, bool))
        self.a_stop_pick = A("Stop picking", self.stop_pick, key="Esc")
        self.addAction(self.a_stop_pick)
        self.style_menu = QtWidgets.QMenu("Style", self)
        group = QtGui.QActionGroup(self)
        for style, text in (("ball-stick", "Ball and stick"), ("sticks", "Sticks"), ("spacefill", "Space filling")):
            a = self.style_menu.addAction(text, lambda s=style: self.scene.set_style(s))
            a.setCheckable(True)
            a.setChecked(style == "ball-stick")
            group.addAction(a)
        self.a_style = self.style_menu.menuAction()
        self.icons.append((self.a_style, "style"))
        self.a_style.setIcon(theme.icon("style"))

        tb = self.addToolBar("Main")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        tb.setIconSize(QtCore.QSize(18, 18))
        tb.addAction(self.a_home)
        tb.addAction(self.a_open)
        tb.addSeparator()
        sa = self.scene.actions()
        sa = sa if isinstance(sa, dict) else {}  # the viewer's own tools when it has them; QWidget.actions() is a list
        if sa:
            self.style_menu.clear()
            for k, a in sa.items():
                if k.startswith("style_"):
                    self.style_menu.addAction(a)
            self.a_labels, self.a_save = sa.get("labels", self.a_labels), sa.get("save_image", self.a_save)
            if "escape" in sa:  # one Esc: the view's own also ends picking
                self.removeAction(self.a_stop_pick)
                sa["escape"].triggered.connect(self.stop_pick)
        tb.addAction(self.a_style)
        tb.widgetForAction(self.a_style).setPopupMode(QtWidgets.QToolButton.InstantPopup)
        for a in [self.a_labels, *[sa[k] for k in ("distance", "reset_view") if k in sa], self.a_save]:
            tb.addAction(a)
            if not a.icon().isNull():
                tb.widgetForAction(a).setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.queue_btn = QtWidgets.QToolButton(autoRaise=True, toolButtonStyle=QtCore.Qt.ToolButtonTextBesideIcon)
        self.queue_btn.setAccessibleName("Jobs")
        self.queue_btn.clicked.connect(lambda: self.show_bottom(1))
        self.icons.append((self.queue_btn, "queue"))
        self.queue_btn.setIcon(theme.icon("queue"))
        tb.addWidget(self.queue_btn)
        tb.addAction(self.a_dark)
        tb.widgetForAction(self.a_dark).setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        tb.addAction(self.a_help)
        self.toolbar = tb

        m = self.menuBar().addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &recent")
        m.addSeparator()
        m.addAction(self.a_save)
        m.addAction(self.a_lib)
        m.addSeparator()
        m.addAction("&Quit", self.close, QtGui.QKeySequence.Quit)
        m = self.menuBar().addMenu("&View")
        m.addAction(self.a_home)
        m.addAction(self.a_expert)
        m.addSeparator()
        m.addMenu(self.style_menu)
        m.addAction(self.a_labels)
        m.addAction(self.a_bg)
        m.addAction(self.a_dark)
        m.addSeparator()
        for d, name in ((self.task_dock, "Task panel"), (self.project_dock, "Project"), (self.bottom_dock, "Log, jobs and results")):
            a = d.toggleViewAction()
            a.setText(name)
            m.addAction(a)
        m.addAction(self.a_log)
        m.addAction(self.a_reset)
        m.addSeparator()
        m.addAction(self.a_restore)
        if sa:
            m = self.menuBar().addMenu("&3D view")
            groups = [("Camera", ("reset_view", "fit_selection", "parallel", "spin", "rock", "zoom_", "rotate_", "view_")),
                      ("Atoms", ("select_", "invert_", "hide_", "show_", "hydrogens")),
                      ("Measure", ("distance", "angle", "dihedral", "probe", "clear_measurements")),
                      ("Look", ("axes", "scale_bar", "depth_cue", "ssao", "clip"))]
            used = set()
            m.addMenu(self.style_menu)
            m.addAction(self.a_labels)
            for title, prefixes in groups:
                sub = m.addMenu(title)
                for k, a in sa.items():
                    if k.startswith(prefixes) and k not in used:
                        sub.addAction(a)
                        used.add(k)
            m.addSeparator()
            for k in ("save_image", "copy_image", "export_scene"):
                if k in sa:
                    m.addAction(sa[k])
        m = self.menuBar().addMenu("&Help")
        for a in (self.a_help, self.a_keys, self.a_about):
            m.addAction(a)
        self._fill_recent_menu()

    def _wire(self):
        s = self.start
        s.workflowChosen.connect(self.show_workflow)
        s.exampleChosen.connect(lambda wid: self.show_workflow(wid, example=True))
        s.fileOpened.connect(self.open_path)
        s.recentChosen.connect(self._recent_chosen)
        s.expertRequested.connect(self.show_expert)
        s.guideRequested.connect(self.getting_started)
        self.home_link.clicked.connect(self.go_home)
        self.empty_open.clicked.connect(self.open_dialog)
        self.form.changed.connect(self._update_expert)
        self.extra.textChanged.connect(self._update_expert)
        self.lib_edit.editingFinished.connect(lambda: self.set_library(self.lib_edit.text().strip() or None))
        self.expert_run.clicked.connect(self.run_expert)
        self.cancel_btn.clicked.connect(self._cancel_current)
        q = self.queue
        q.changed.connect(self._jobs_changed)
        q.jobStarted.connect(self._job_started)
        q.output.connect(self._append)
        q.progress.connect(self._progress)
        q.jobFinished.connect(self._job_finished)
        self.tree.toggled.connect(self.display)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemDoubleClicked.connect(self._tree_double)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.scene.atomPicked.connect(self._atom_picked)
        self.scene.selectionChanged.connect(lambda key: self.display_hint.setVisible(not key))
        self.display_hint.setVisible(not getattr(self.scene, "sel", ""))
        theme.changed.connect(self._retheme)
        self._retheme()
        self._update_expert()
        self._jobs_changed()

    # ---- session -----------------------------------------------------------------------------------------
    def _load(self, key):
        try:
            return json.loads(self.settings.value(key, "[]"))
        except (TypeError, ValueError):
            return []

    def _remember(self, key, entry):
        same = lambda r: r["path"] == entry["path"] and r.get("workflow") == entry.get("workflow")
        items = [entry] + [r for r in self._load(key) if not same(r)]
        self.settings.setValue(key, json.dumps(items[:10]))
        self.start.set_recent(self._recent())
        self._fill_recent_menu()

    def _recent(self):
        both = self._load("recent_jobs") + self._load("recent_files")
        return sorted(both, key=lambda r: -r["time"])[:8]

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        files = self._load("recent_files")
        for r in files:
            self.recent_menu.addAction(Path(r["path"]).name, lambda p=r["path"]: self.open_path(p)).setToolTip(r["path"])
        self.recent_menu.setEnabled(bool(files))

    def _recent_chosen(self, r):
        if r.get("workflow") in self.workflows or r.get("workflow") == "occ":
            gone = [p for p in r.get("inputs", {}).values() if p and not Path(p).is_file()]
            self.show_workflow(r["workflow"], {k: p for k, p in r.get("inputs", {}).items() if p and Path(p).is_file()})
            if gone:
                self.banner.say(f"Some files of that job are gone: {', '.join(Path(p).name for p in gone)}.", "warning")
        else:
            self.open_path(r["path"])

    def _session_start(self):
        last = self.settings.value("last_structure", "")
        if self.a_restore.isChecked() and last and Path(last).is_file():
            self.open_path(last, remember=False)

    def closeEvent(self, e):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState(1))
        if self.queue.runner.running():
            self.queue.jobs = [j for j in self.queue.jobs if j["status"] != "queued"]
            self.queue.runner.cancel()
            self.queue.runner.proc.waitForFinished(3000)
        super().closeEvent(e)

    def reset_layout(self):
        self.restoreState(self.default_state, 1)
        for d in (self.task_dock, self.project_dock, self.bottom_dock):
            d.setFloating(False)
            d.show()
        self._sizes()

    def _task_width(self):
        """While the 3D view is empty the task gets the room (two columns of start cards); then the view does."""
        frac = 0.36 if self.centre.currentWidget() is self.scene else 0.62 if self.pages.currentWidget() is self.start else 0.42
        self.resizeDocks([self.task_dock], [max(420, int(self.width() * frac))], QtCore.Qt.Horizontal)

    def _show_scene(self):
        if self.centre.currentWidget() is not self.scene:
            self.centre.setCurrentWidget(self.scene)
            self._task_width()

    def _sizes(self):
        w, h = self.width(), self.height()
        self._task_width()
        if self.project_dock.isVisible():
            self.resizeDocks([self.project_dock], [max(200, int(w * 0.16))], QtCore.Qt.Horizontal)
        if self.bottom_dock.isVisible():
            self.resizeDocks([self.bottom_dock], [max(170, int(h * 0.24))], QtCore.Qt.Vertical)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.settings.value("geometry") and not getattr(self, "_sized", False):
            self._sized = True
            QtCore.QTimer.singleShot(0, self._sizes)

    def _reveal(self, dock):
        """Show a dock the first time it has something in it this session; after that it is the user's."""
        if dock not in self._revealed:
            self._revealed.add(dock)
            if not dock.isVisible():
                dock.show()
                QtCore.QTimer.singleShot(0, self._sizes)

    def _retheme(self, *_):
        for obj, name in self.icons:
            obj.setIcon(theme.icon(name))
        self.empty_icon.setPixmap(theme.icon("molecule", "text_muted", 72).pixmap(72, 72))
        self.tree.retheme()
        self._jobs_changed()
        dark = theme.tokens()["bg"] == theme.TOKENS["dark"]["bg"]
        self.a_dark.setChecked(dark)
        self.a_bg.setChecked(dark)
        self.scene.set_background("dark" if dark else "light")

    def _set_dark(self, on):
        mode = "dark" if on else "light"
        self.settings.setValue("theme", mode)
        theme.apply(QtWidgets.QApplication.instance(), mode)

    # ---- library -----------------------------------------------------------------------------------------
    def set_library(self, path):
        self.dll = Path(path) if path and Path(path).is_file() else None
        if path and self.dll:
            self.settings.setValue("dll", str(self.dll))
        self.lib_edit.setText(str(self.dll or path or ""))
        if self.dll:
            self.banner.clear("library")
        else:
            self.banner.say("The NoSpherA2 library was not found, so tasks cannot run yet. You can still open and look "
                            "at files.", "warning", "Locate NoSpherA2 library…", self._pick_library, "library")
        for p in self.panels.values():
            p._changed()
        self._update_expert()

    def _pick_library(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "NoSpherA2 library", str(self.dll or REPO),
                                                        "Library (*.dll *.so *.dylib)")
        if path:
            self.set_library(path)

    # ---- navigation --------------------------------------------------------------------------------------
    def _cards(self):
        return list(self.workflows.values()) + ([OCC_CARD] if self.OccPanel else [])

    def _crumb(self, text):
        self.crumbs.setVisible(bool(text))
        self.crumb.setText(f"›  {text}")
        self.side.setCurrentIndex(0)
        self.task_dock.show()
        if self.centre.currentWidget() is not self.scene:
            self._task_width()

    def go_home(self):
        self.pages.setCurrentWidget(self.start)
        self._crumb("")
        self.stop_pick()

    def show_expert(self):
        self.pages.setCurrentWidget(self.expert)
        self._crumb("All options (expert)")

    def current_panel(self):
        w = self.pages.currentWidget()
        return w if w in self.panels.values() else None

    def show_workflow(self, wid, inputs=None, example=False):
        if wid == "occ":
            return self._show_occ()
        if wid not in self.workflows:
            return self.banner.say(f"There is no task called “{wid}”.", "error")
        p = self.panels.get(wid) or self._make_panel(self.workflows[wid])
        self.pages.setCurrentWidget(p)
        self._crumb(self.workflows[wid]["title"])
        for k, path in (inputs or {}).items():
            if k in p.files:
                p.set_input(k, path)
        if example:
            self.load_example(p)
        self._show_inputs(p)
        return p

    def _make_panel(self, wf):
        p = self.panels[wf["id"]] = Panel(wf)
        self.pages.addWidget(p)
        if back := p.findChild(QtWidgets.QToolButton, "backButton"):
            back.hide()  # the breadcrumb above does it
        if ex := p.findChild(QtWidgets.QPushButton, "exampleButton"):
            ex.clicked.disconnect()  # the panel's own copies into a temp folder; ours keeps one per-user working copy
            ex.clicked.connect(lambda: self.load_example(p))
            ex.setToolTip("Fills in a small bundled example (a working copy in your user folder).")
        p.blocked = lambda: None if self.dll else \
            "Run needs the NoSpherA2 library: use “Locate NoSpherA2 library…” in the File menu."
        p.runRequested.connect(lambda job: self._run_panel(p, job))
        p.inputChanged.connect(lambda key, path: self._input_changed(p, key, path))
        p.pickRequested.connect(lambda key: self.start_pick(p))
        p.nextRequested.connect(lambda wid, carry: self.show_workflow(wid, carry))
        p.backRequested.connect(self.go_home)
        p.showRequested.connect(self.show_output)
        if wf["id"] == "xcw":
            self._xcw_button(p)
        p._changed()
        return p

    def load_example(self, p):
        try:
            p.load_example(example_root(p.wf["example"]["folder"], self.data_dir))
        except OSError as e:
            self.banner.say(f"Could not copy the example: {e}", "error")

    def _show_inputs(self, p):
        self.tree.set_inputs({i["label"]: p.files[i["key"]] for i in p.wf["inputs"]})

    def _input_changed(self, p, key, path):
        if p is self.current_panel():
            self._show_inputs(p)
        spec = next(i for i in p.wf["inputs"] if i["key"] == key)
        if spec.get("structure") and path and Path(path).is_file():
            self.load_structure(path)

    # ---- XCW and OCC (modules of their own) ---------------------------------------------------------------
    def _xcw_button(self, p):
        key = next((i["key"] for i in p.wf["inputs"] if "setting" in (i["key"] + i["label"]).lower()), None)
        slot = p.slots.get(key)
        if slot is None:
            return
        b = QtWidgets.QPushButton("Edit settings…")
        b.clicked.connect(lambda: self.edit_xcw(p, key))
        lay = slot.parentWidget().layout()
        lay.insertWidget(lay.indexOf(slot) + 1, b, 0, QtCore.Qt.AlignLeft)

    def edit_xcw(self, p, key):
        from nosgui.xcw import XcwEditor
        dlg = QtWidgets.QDialog(self, windowTitle="XCW settings")
        ed = XcwEditor()
        path = p.files.get(key)
        if path and Path(path).is_file():
            ed.load(path)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(ed, 1)
        lay.addWidget(box)
        dlg.resize(560, 700)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        if not path:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save XCW settings", str((p.cwd() or Path.home()) / "xcw_settings.txt"))
        if path:
            ed.save(path)
            p.set_input(key, path)

    def _show_occ(self):
        if self.occ is None:
            self.occ = self.OccPanel()
            self.pages.addWidget(self.occ)
            for name, fn in (("runRequested", self._run_occ), ("showRequested", lambda *a: a and isinstance(a[0], dict) and self.show_output(a[0])),
                             ("nextRequested", lambda *a: a and self.show_workflow(*a[:2])), ("backRequested", self.go_home)):
                if hasattr(self.occ, name):
                    getattr(self.occ, name).connect(fn)
            self.occ_timer = QtCore.QTimer(self, interval=1000, timeout=self._poll_occ)
        if self.scene.structure is not None and getattr(self.occ, "xyz", True) is None and hasattr(self.occ, "set_structure"):
            try:
                self.occ.set_structure(self.scene.structure)  # the molecule on screen is the one to compute
            except OSError as e:
                self.banner.say(f"Could not hand the structure to OCC: {e}", "warning")
        self.pages.setCurrentWidget(self.occ)
        self._crumb(OCC_CARD["title"])
        return self.occ

    def _run_occ(self, jobs):
        for job in jobs:
            if id := self._queue(job["cwd"], job["argv"], job.get("title") or "OCC"):
                self.meta[id] = {"occ": True, "workflow": "occ", "inputs": {}}

    def _poll_occ(self):
        j = self.queue.current
        if j and self.meta.get(j["id"], {}).get("occ") and hasattr(self.occ, "update_from_log"):
            try:
                self.occ.update_from_log((Path(j["cwd"]) / "NoSpherA2_OCC.log").read_text(errors="replace"))
            except OSError:
                pass

    # ---- running -----------------------------------------------------------------------------------------
    def _queue(self, cwd, argv, title):
        if not self.dll:
            self.banner.say("Run needs the NoSpherA2 library.", "warning", "Locate NoSpherA2 library…", self._pick_library, "library")
            return None
        try:
            return self.queue.add(self.dll, cwd, argv, title)
        except ValueError as e:
            self.banner.say(str(e), "error")

    def _run_panel(self, p, job):
        if id := self._queue(job["cwd"], job["argv"], job["title"]):
            self.meta[id] = {"panel": p, "workflow": p.wf["id"], "inputs": dict(p.files)}

    def _expert_folder(self):
        if self.folder_edit.text().strip():
            return Path(self.folder_edit.text().strip()).resolve()
        wfn = self.form.value("-wfn")
        return Path(wfn[0]).parent if wfn and Path(wfn[0]).is_absolute() else Path.cwd()

    def _pick_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Working folder", str(self._expert_folder()))
        if path:
            self.folder_edit.setText(path)

    def expert_argv(self):
        return build_argv(self.form.chosen(), self.extra.text())

    def _update_expert(self):
        argv = self.expert_argv()
        self.preview.setPlainText(command_line(argv))
        shots = ONE_SHOT & set(self.form.chosen())
        note = "Choose the NoSpherA2 library first." if not self.dll else \
            f"Several one-shot flags ({', '.join(sorted(shots))}): only the first runs." if len(shots) > 1 else \
            "Tick at least one option." if not argv else ""
        self.expert_note.setText(note)
        self.expert_run.setEnabled(bool(self.dll and argv))

    def run_expert(self):
        cwd = self._expert_folder()
        if not cwd.is_dir():
            return self.banner.say(f"The working folder does not exist: {cwd}", "error")
        argv = self.expert_argv()
        if id := self._queue(cwd, argv, "All options: " + " ".join(a for a in argv if a.startswith("-"))[:60]):
            self.meta[id] = {"workflow": None, "inputs": {}}
        return id

    def _job_started(self, j):
        self.log.clear()
        self.started = time.time()
        self.step.setText(f"Running: {j['title']}")
        self.bar.setRange(0, 0)
        self.bar.show()
        self.cancel_btn.setEnabled(True)
        self.last_line.setText("")
        self._reveal(self.bottom_dock)
        self._reveal(self.project_dock)
        self.show_bottom(0)
        self.banner.clear("job")
        self.tick.start()
        self._tick()
        if self.meta.get(j["id"], {}).get("occ"):
            self.occ_timer.start()

    def _append(self, text):
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.ensureCursorVisible()
        if m := re.search(r"This Executable was built on: (.*)", text):
            self.build_line = m.group(0).strip()
        if lines := [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("[#", "[=", "[-"))]:
            self.last_line.setText(lines[-1][:200])

    def _progress(self, title, frac):
        self.step.setText(title or self.step.text())
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(frac * 1000))

    def _tick(self):
        if self.queue.current:
            self.elapsed.setText(duration(time.time() - self.started))
        for i in range(self.jobs.topLevelItemCount()):
            it = self.jobs.topLevelItem(i)
            j = it.data(0, QtCore.Qt.UserRole)
            if j.get("started"):
                it.setText(3, duration((j.get("ended") or time.time()) - j["started"]))

    def _cancel_current(self):
        if self.queue.current:
            self.queue.cancel(self.queue.current["id"])

    def _job_finished(self, j):
        self.tick.stop()
        if self.meta.get(j["id"], {}).get("occ"):
            self.occ_timer.stop()
            self._poll_occ()
        ok, secs = j["status"] == "done", (j["ended"] or time.time()) - j["started"]
        self.bar.hide()
        self.cancel_btn.setEnabled(False)
        self.elapsed.setText(duration(secs))
        outs = j["outputs"]
        self.tree.set_outputs(j, outs, self.can_show)
        meta = self.meta.get(j["id"], {})
        if ok:
            made = [o for o in outs if o["kind"] != "log"]
            msg = f"Took {duration(secs)}." + (f" Made {len(made)} file{'s' * (len(made) != 1)}." if made else "")
            self.step.setText(f"Finished: {j['title']}")
        elif j["status"] == "cancelled":
            msg = "Cancelled."
            self.step.setText(f"Cancelled: {j['title']}")
        else:
            msg = j.get("error") or f"NoSpherA2 stopped with code {j['code']}; the last lines of the log may say why."
            self.step.setText(f"Failed: {j['title']}")
            self.banner.say(f"<b>{j['title']} failed.</b> {_html(msg)}", "error", "Show details", lambda: self.show_bottom(0, True), "job")
        if p := meta.get("panel"):
            p.show_results(outs, ok, msg)
            scroll = p.findChild(QtWidgets.QScrollArea)
            QtCore.QTimer.singleShot(50, lambda: p.result_box and scroll.ensureWidgetVisible(p.result_box, 0, 0))
        if meta.get("occ") and hasattr(self.occ, "show_results"):
            self.occ.show_results(j)
        if ok:
            self.auto_show(outs)
        if meta.get("workflow"):
            first = next((v for v in meta["inputs"].values() if v), str(j["cwd"]))
            self._remember("recent_jobs", {"title": j["title"], "path": first, "time": time.time(),
                                           "workflow": meta["workflow"], "inputs": meta["inputs"]})

    def _jobs_changed(self):
        sel = self._selected_job()
        self.jobs.clear()
        for j in self.queue.jobs:
            self.tree.update_job(j)
            started = time.strftime("%H:%M:%S", time.localtime(j["started"])) if j.get("started") else ""
            it = QtWidgets.QTreeWidgetItem(self.jobs, [j["title"], j["status"], started, ""])
            it.setData(0, QtCore.Qt.UserRole, j)
            it.setIcon(1, theme.icon(STATUS_ICON.get(j["status"], "queue")))
            if sel and j["id"] == sel["id"]:
                self.jobs.setCurrentItem(it)
        self._tick()
        running = sum(j["status"] == "running" for j in self.queue.jobs)
        queued = sum(j["status"] == "queued" for j in self.queue.jobs)
        self.queue_btn.setText("No jobs running" if not running else f"1 running" + (f", {queued} queued" if queued else ""))

    def _selected_job(self):
        it = self.jobs.currentItem()
        return it.data(0, QtCore.Qt.UserRole) if it else None

    def _job_cancel(self):
        if j := self._selected_job():
            self.queue.cancel(j["id"])

    def _job_remove(self):
        j = self._selected_job()
        if j and j["status"] == "queued":
            self.queue.cancel(j["id"])
        elif j and j["status"] != "running":
            self.queue.jobs.remove(next(x for x in self.queue.jobs if x["id"] == j["id"]))
            self.queue.changed.emit()

    def _job_rerun(self, j=None):
        j = j or self._selected_job()
        id = j and self._queue(j["cwd"], j["argv"], j["title"])
        if id:
            self.meta[id] = dict(self.meta.get(j["id"], {"workflow": None, "inputs": {}}))
        return id

    # ---- showing results ---------------------------------------------------------------------------------
    def can_show(self, o):
        """True for what the 3D view draws: cubes, surfaces, logs with critical points."""
        if o["kind"] in ("cube", "surface"):
            return True
        if o["kind"] == "log":
            try:
                return any(c.get("xyz") for c in parse_critical_points(Path(o["path"]).read_text(errors="replace")))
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

    def display(self, o, on=True):
        """Shows (or hides) one output in the 3D view; returns its scene key."""
        key, path = self.key(o), Path(o["path"])
        if key in self.scene.keys():
            self.scene.set_visible(key, on)
        elif on:
            try:
                if o["kind"] == "cube":
                    self.scene.add_cube(key, path, colour_by=o.get("colour_by"))
                elif o["kind"] == "surface":
                    values, title = face_values(path)
                    try:
                        self.scene.add_surface(key, path, values, title)
                    except (ValueError, IndexError):  # values that do not fit the mesh: draw it plain
                        self.scene.add_surface(key, path)
                elif o["kind"] == "log":
                    cps = [c for c in parse_critical_points(path.read_text(errors="replace")) if c.get("xyz")]
                    self.scene.add_points(key, [c["xyz"] for c in cps], [c["kind"] for c in cps])
            except Exception as e:  # unreadable file: say so, keep the window
                self.tree.set_checked(o["path"], False)
                return self.banner.say(f"Could not show {path.name}: {e}", "error")
            self._show_scene()
        self.tree.set_checked(o["path"], on)
        return key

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
        for name, slot in (("atomsSelected", self.scene.highlight_atoms), ("colourAtomsRequested", self.scene.colour_atoms),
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

    def show_bottom(self, tab, end=False):
        self.bottom_dock.show()
        self.bottom.setCurrentIndex(tab)
        if end:
            self.log.moveCursor(QtGui.QTextCursor.End)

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

    # ---- picking -----------------------------------------------------------------------------------------
    def start_pick(self, p):
        self.picking = p
        self._show_scene()
        self.banner.say("Click atoms in the 3D view; press Esc when done.", "info", "Done", self.stop_pick, "pick")

    def stop_pick(self):
        if self.picking:
            self.picking = None
            self.scene.highlight_atoms([])
            self.banner.clear("pick")

    def _atom_picked(self, i):
        if self.picking:
            self.picking.add_picked_atom(i)
            self.scene.highlight_atoms([*self.scene.halo, i] if i not in self.scene.halo else self.scene.halo)

    # ---- files -------------------------------------------------------------------------------------------
    def open_dialog(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Open", self.settings.value("last_dir", str(Path.home())),
            "Structures and results (*.xyz *.molden *.fchk *.fch *.wfn *.wfx *.cif *.gbw *.cube *.cubeb *.obj *.json *.tsc "
            "*.tscb *.dat *.log *.eli_log *.qtaim_log);;All files (*)")
        for p in paths:
            self.open_path(p)

    def open_path(self, path, remember=True):
        """Shows a file by its kind: a structure, a cube or surface in 3D, a result as its table or plot."""
        p = Path(path)
        if not p.is_file():
            return self.banner.say(f"The file {p} is not there.", "error")
        self.settings.setValue("last_dir", str(p.parent))
        kind, label = _classify(p)
        if remember:
            self._remember("recent_files", {"title": "Opened file", "path": str(p), "time": time.time()})
        if kind in ("cube", "surface") or kind in VIEWABLE | {"fingerprint", "nbo", "tsc"} and p.suffix.lower() not in STRUCTURE_EXT:
            o = {"kind": kind, "path": p, "label": label if label != p.stem else p.name}
            show = self.can_show(o)
            self.tree.add_opened(o, show)
            self._reveal(self.project_dock)
            if show:
                self.display(o)
            if kind in VIEWABLE:
                self.open_view(o, quiet=show)
            return o
        if p.suffix.lower() in STRUCTURE_EXT:
            return self.load_structure(p)
        self.banner.say(f"{p.name}: NoSpherA2's window cannot open {p.suffix or 'this kind of'} files. It reads "
                        "structures (.xyz .cif .gbw .fchk .wfn .wfx .molden), cubes, surfaces (.obj) and result files.", "warning")

    def load_structure(self, path):
        """Reads the structure in a thread (a .gbw goes through the library) and shows it."""
        path = Path(path)
        self.statusBar().showMessage(f"Reading {path.name}…")
        self._loading = path
        self._call = Call(lambda: load_structure(path, self.dll), lambda s, e: self._structure_read(path, s, e), self)

    def _structure_read(self, path, s, e):
        self.statusBar().clearMessage()
        if e is not None:
            return self.banner.say(f"Could not read {path.name}: {e}", "error")
        if path != self._loading:  # a later file was asked for meanwhile
            return
        if not len(s.z):
            return self.banner.say(f"{path.name} holds no atoms, so the 3D view keeps what it shows.", "warning")
        self.scene.set_structure(s)
        self._show_scene()
        self.tree.set_structure(path, len(s.z))
        self._reveal(self.project_dock)
        self.settings.setValue("last_structure", str(path))
        self.structureLoaded.emit(str(path))

    def save_image(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save image", self.settings.value("last_dir", str(Path.home())) +
                                                        "/view.png", "PNG image (*.png)")
        if path:
            self.scene.save_image(path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())
        e.acceptProposedAction()

    # ---- help --------------------------------------------------------------------------------------------
    def getting_started(self):
        QtWidgets.QMessageBox.information(self, "Getting started", (
            "<h3>Four steps</h3><ol>"
            "<li><b>Pick a task</b> on the right, e.g. <i>Maps of the density</i>. Not sure? "
            "<b>Try with example data</b> fills everything in.</li>"
            "<li><b>Give the files</b> the task asks for: Browse, or drop them on the panel.</li>"
            "<li><b>Check the settings</b>: the defaults are sensible; every setting has a <b>?</b> that says when to change it.</li>"
            "<li><b>Run.</b> The log at the bottom shows progress. Results appear in the <b>Project</b> tree on the left: "
            "tick one to draw it in 3D, click it to adjust its look under <b>Display</b>, double-click a table to open it.</li></ol>"
            "<p>Any structure, cube or result file can also be opened directly (File &gt; Open, or drop it on the window). "
            "Every NoSpherA2 option is under View &gt; All options.</p>"))

    def show_shortcuts(self):
        view = self.scene.shortcuts() if hasattr(self.scene, "shortcuts") else []
        rows = lambda pairs: "".join(f"<tr><td><b>{_html(k)}</b>&nbsp;&nbsp;</td><td>{_html(t)}</td></tr>" for k, t in pairs)
        dlg = QtWidgets.QDialog(self, windowTitle="Keyboard shortcuts")
        text = QtWidgets.QTextBrowser(openExternalLinks=False)
        text.setHtml("<table>" + rows(SHORTCUTS) + "</table>" + (
            "<p><b>In the 3D view</b> (click it first)</p><table>" + rows(view) + "</table>" if view else ""))
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, rejected=dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(text)
        lay.addWidget(box)
        dlg.resize(460, 560)
        dlg.open()

    def about(self):
        try:
            from importlib.metadata import version
            v = version("nosgui")
        except Exception:
            v = "development copy"
        h = _git_hash()
        QtWidgets.QMessageBox.about(self, "About", (
            f"<h3>NoSpherA2</h3><p>Graphical interface {v}" + (f" (git {h})" if h else "") + "</p>"
            f"<p>Library: {_html(str(self.dll)) if self.dll else 'not found'}</p>" +
            (f"<p>{_html(self.build_line)}</p>" if self.build_line else "<p>The library's build appears here after the first run.</p>")))


class Panel(WorkflowPanel):
    """WorkflowPanel that also refuses to run for a reason of the window's (no library)."""
    blocked = staticmethod(lambda: None)

    def _changed(self):
        super()._changed()
        if why := self.blocked():
            self.run_btn.setEnabled(False)
            self.problem.setText(why)
            theme.set_prop(self.problem, "state", "problem")


def _html(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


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


def run():
    app = QtWidgets.QApplication(sys.argv)
    app.setOrganizationName("AKL")
    app.setApplicationName("nosgui")
    settings = QtCore.QSettings("AKL", "nosgui")
    theme.apply(app, settings.value("theme", "auto"))
    w = Main(settings)
    w.show()
    for a in sys.argv[1:]:
        w.open_path(a)
    sys.exit(app.exec())
