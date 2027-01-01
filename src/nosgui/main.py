"""The main window: a 3D scene in the middle, the task on the right (start page -> guided workflow -> all options),
the project tree on the left, log / jobs / result tables at the bottom.

The bottom dock is app_log.LogPane, showing results app_results.ResultsHost, the glue around the 3D scene
app_scene.SceneGlue, the project folder app_project.ProjectFolder; all four are mixins of Main."""
import functools, html, json, os, re, sys, time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import external, theme, tour
from nosgui.app_log import LogPane
from nosgui.app_project import ProjectFolder, menu_name
from nosgui.app_results import VIEWABLE, ResultsHost, eqc_fragments, job_wavefunction
from nosgui.app_scene import SceneGlue
from nosgui.forms import SCHEMA, FlagForm, build_argv
from nosgui.help import HelpPane, context as help_context, for_error, shortcut_table
from nosgui.dusk import DuskPanel
from nosgui.project import (REPO, STRUCTURE_EXT, ProjectTree, duration, example_root, find_library, is_library,
                            job_env, settings_for)
from nosgui.results import classify
from nosgui.runner import JobQueue, stamp
from nosgui.start import GALLERY, StartPage
from nosgui.structure import extension
from nosgui.views import view_for
from nosgui.workflow import WorkflowPanel, command_line, declared, input_problem, load_workflows, output_label

ONE_SHOT = {f["flag"] for f in SCHEMA if f["one_shot"]}
DUSK_CARD = {"id": "dusk", "title": "Run a quantum-chemical calculation (DUSK)", "group": "Tools", "order": 5,
            "icon": "wavefunction", "inputs": [],
            "example": {"folder": "epoxide_xyz", "file": "epoxide.xyz"},
            "summary": "Compute a wavefunction for a molecule with DUSK, NoSpherA2's own quantum chemistry; the other tasks "
                       "take it from there."}
BUILD_CARD = {"id": "build", "title": "Build a molecule", "group": "Tools", "order": 4, "icon": "molecule", "inputs": [],
              "keywords": ["draw", "sketch", "editor", "structure", "force field", "avogadro"],
              "summary": "Put a molecule together with clicks in the 3D view, or change the one shown, and clean up its geometry; "
                         "DUSK and the other tasks take it from there."}
SCAN_CARD = {"id": "scan", "title": "Energy scan: turn, stretch, bend", "group": "Analysis", "order": 48, "icon": "chart",
             "inputs": [{"label": "a molecule (.xyz), or the one shown", "required": True, "ext": [".xyz"]}],
             "keywords": ["barrier", "rotation", "torsion", "dihedral", "inversion", "conformation", "PES", "potential", "relaxed", "DUSK"],
             "example": {"folder": "energy_scan", "file": "ammonia.xyz"},
             "summary": "How the energy changes when a bond turns or stretches, an angle bends or an atom turns inside out, and how high the "
                        "barrier is."}
SHORTCUTS = [("Ctrl+O", "Open a file"), ("Ctrl+Shift+O", "Work in another folder"), ("Alt+Home", "Back to all tasks"), ("Ctrl+E", "All options (expert page)"),
             ("Ctrl+Enter", "Run the task shown"), ("Alt+R / Alt+C", "Run / cancel (in the panel)"),
             ("Ctrl+1 / Ctrl+2 / Ctrl+3", "Task, Display, Help"), ("Esc", "Stop picking atoms; end a tour"),
             ("Ctrl+Alt+S", "Export an image of the 3D view"),
             ("Ctrl+Shift+S", "Export again with the last settings (the first time: the export window)"),
             ("Ctrl+Z", "Undo a change of the 3D view"), ("Ctrl+Y / Ctrl+Shift+Z", "Redo it"),
             ("F2 / Ctrl+D / Del", "Rename / duplicate / delete the row chosen in the list on the Display tab"),
             ("Del", "Delete the selected atoms while you build a molecule"),
             ("Ctrl+L", "Show the log"), ("F1", "Help for what you are doing")]

HINTS = {  # what to do with a file the window cannot open itself
    ".hkl": "Reflections are an input: open the task “Form factors for a refinement” and drop the file there.",
    **dict.fromkeys((".res", ".ins"), "Open the CIF of this structure instead."),
    ".npy": "The coefficients of a fitted density are an input: open the task “Form factors from a fitted density (RI)” and drop the file there.",
    ".salted": "A SALTED model is an input: open the task “Form factors from a machine-learned density (SALTED)” and drop the file there.",
    ".toml": "An input of DUSK: open “Run a quantum-chemical calculation (DUSK)” and load it there."}


def first_geometry(avail):
    """The window on first start: 1500 x 950 where the screen has room, else 94 % of its free area (a 1366 x 768
    laptop), centred on it so nothing starts off-screen."""
    size = QtCore.QSize(min(1500, int(avail.width() * 0.94)), min(950, int(avail.height() * 0.94)))
    return QtWidgets.QStyle.alignedRect(QtCore.Qt.LeftToRight, QtCore.Qt.AlignCenter, size, avail)


def job_note(status, ok, secs):
    """The text of a job's system notification: how it ended and how long it took."""
    return f"{'Stopped' if status == 'stopped' else 'Finished' if ok else 'Failed'} after {duration(secs)}."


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
    """One message in plain words, with up to two buttons."""
    gone = QtCore.Signal(str)  # the tag of a message the user closed or another one replaced

    def __init__(self):
        super().__init__(objectName="banner", visible=False, minimumWidth=200)
        self.text = QtWidgets.QLabel(wordWrap=True, textInteractionFlags=QtCore.Qt.TextSelectableByMouse)
        self.button = QtWidgets.QPushButton(visible=False)
        self.button.clicked.connect(lambda: self.action and self.action())
        self.extra = QtWidgets.QPushButton(visible=False)
        self.extra.clicked.connect(lambda: self.extra_action and self.extra_action())
        close = QtWidgets.QToolButton(autoRaise=True, icon=self.style().standardIcon(QtWidgets.QStyle.SP_TitleBarCloseButton))
        close.setAccessibleName("Close the message")
        close.clicked.connect(lambda: (self.hide(), self.gone.emit(self.tag)))
        self.buttons = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.extra)
        row.addWidget(self.button)
        lay = self.grid = QtWidgets.QGridLayout(self)
        lay.setContentsMargins(10, 6, 6, 6)
        self.text.setMinimumWidth(120)
        lay.addWidget(self.text, 0, 0)
        lay.addWidget(close, 0, 2, QtCore.Qt.AlignTop)
        lay.setColumnStretch(0, 1)
        self.narrow = None
        self._place(False)
        self.action, self.extra_action, self.tag = None, None, ""

    def _place(self, narrow):
        """Buttons beside the text, or under it when the banner is narrow (a side panel): never clipped."""
        if narrow != self.narrow:
            self.narrow = narrow
            self.grid.addWidget(self.buttons, *((1, 0, 1, 2, QtCore.Qt.AlignRight) if narrow else (0, 1)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place(e.size().width() < 560)

    def say(self, text, kind="info", button="", action=None, tag="", extra=None):
        """extra: (text, action) of a second button."""
        self.text.setText(text)
        old, self.action, self.tag = self.tag, action, tag
        self.button.setText(button)
        self.button.setVisible(bool(button))
        self.extra_action = extra and extra[1]
        self.extra.setText(extra[0] if extra else "")
        self.extra.setVisible(bool(extra))
        self.extra.setEnabled(True)
        theme.set_prop(self, "kind", kind)
        self.show()
        if old != tag:
            self.gone.emit(old)

    def clear(self, tag):
        if self.tag == tag:
            self.hide()


class Row(QtWidgets.QWidget):
    """Buttons side by side in the middle, or one below the other where the row is too narrow for them."""
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.row = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setAlignment(QtCore.Qt.AlignCenter)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        items = [self.row.itemAt(i).widget().sizeHint().width() for i in range(self.row.count())]
        fits = sum(items) + self.row.spacing() * (len(items) - 1) <= e.size().width()
        self.row.setDirection(QtWidgets.QBoxLayout.LeftToRight if fits else QtWidgets.QBoxLayout.TopToBottom)


def needs_scene(f):
    """An entry point that can be reached before the 3D view exists (run() builds it after the first paint): it waits
    for the scene through Main.when_scene, and runs at once (returning its result) when the scene is there."""
    @functools.wraps(f)
    def g(self, *a, **k):
        return self.when_scene(lambda: f(self, *a, **k))
    return g


class Main(LogPane, ResultsHost, SceneGlue, ProjectFolder, QtWidgets.QMainWindow):
    _session = False  # the last session's jobs were looked for
    _done_for = None  # the structure file the banner "finished on the cluster" speaks of
    _project_was = 0  # the Project tree's width before Help opened beside the task
    dusk_job = None  # the DUSK page's own job (its Run is Cancel while that waits or runs)
    structureLoaded = QtCore.Signal(str)

    def __init__(self, settings=None, data_dir=None, library="", defer_scene=False):
        """library: path, None for none, "" to look it up (NOSGUI_LIB > saved > development build).
        defer_scene: the 3D view (pyvista/VTK, ~2.7 s to import) is left out; the caller installs it later with
        install_scene(); until then a placeholder shows and when_scene() queues what needs it."""
        QtCore.QLocale.setDefault(QtCore.QLocale.c())  # one decimal point in every number box, as in tables and commands
        super().__init__()
        self.setWindowTitle("NoSpherA2")
        self.setAcceptDrops(True)
        self.settings = external.SETTINGS = settings or settings_for()[0]
        self.data_dir = Path(data_dir or QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation))
        self.local_dir = Path(data_dir or QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppLocalDataLocation))  # for gigabytes: not roaming
        self.dll = find_library(self.settings.value("dll", "")) if library == "" else library and Path(library)
        self.workflows = {w["id"]: w for w in load_workflows()}
        self.DuskPanel, self.view_for = DuskPanel, view_for
        self.panels, self.meta, self.icons, self.keys = {}, {}, [], {}
        self.panel_jobs, self._task_structures = {}, set()  # task id -> its latest job; structures tasks showed
        self.picking, self.dusk, self.builder, self.build_line, self._revealed = None, None, None, "", set()
        self.queue = JobQueue(self)
        self.queue.cluster_dir, self.queue.keep, self._damaged = self.data_dir / "cluster", self._cluster_keep, set()
        self.dusk_timer = QtCore.QTimer(self, interval=1000, timeout=self._poll_dusk)
        self.scene, self._scene_waiting = None, []
        self._centre()
        self._task_dock()
        self._project_dock()
        self._bottom_dock()
        self._help_dock()
        self._actions()
        self._wire()
        self._init_glue()
        self.default_state = self.saveState(1)
        geometry, state = self.settings.value("geometry"), self.settings.value("state")
        if geometry and isinstance(geometry, QtCore.QByteArray):  # a damaged settings file gives a str or None
            self.restoreGeometry(geometry)
            if isinstance(state, QtCore.QByteArray):
                self.restoreState(state, 1)
        else:
            self.setGeometry(first_geometry(self.screen().availableGeometry()))
            self.project_dock.hide()  # first start: only what a new user needs; both appear once there is something in them
            self.bottom_dock.hide()
        self.set_library(self.dll)
        tour.install(self, self.help_menu)
        if not defer_scene:
            self.install_scene()
        self.when_scene(self._session_start)

    # ---- the 3D view, which may arrive after the first paint ---------------------------------------------
    def when_scene(self, fn):
        """Runs fn now if the 3D view exists (returning its result), else once it is installed."""
        if self.scene is not None:
            return fn()
        self._scene_waiting.append(fn)

    def install_scene(self):
        """Imports the viewer (pyvista, VTK, matplotlib) and installs it; on the GUI thread."""
        from nosgui.viewer import SceneView
        self._install_scene(SceneView())

    def _install_scene(self, scene):
        """Everything of the window that needs the 3D view: centre, Display tab, its actions in the toolbar and
        menus, signals, the glue, the shortcuts in Help; then what waited for it (when_scene), in order."""
        self.scene = scene
        self.centre.addWidget(scene)
        self.centre.removeWidget(self.placeholder)
        self.placeholder.deleteLater()
        self.centre.setCurrentIndex(0)
        self.display_scroll.setWidget(self._display_body())
        self._scene_actions()
        self.help.add_text("viewer", shortcut_table(scene.shortcuts()))
        scene.atomPicked.connect(self._atom_picked)
        scene.comparePartsRequested.connect(self.compare_parts)
        scene.selectionChanged.connect(lambda key: self.display_hint.setVisible(not key))
        self.display_hint.setVisible(not scene.sel)
        self._glue_scene()
        self._retheme()
        waiting, self._scene_waiting = self._scene_waiting, []
        for fn in waiting:
            fn()

    # ---- layout ------------------------------------------------------------------------------------------
    def _centre(self):
        self.banner = Banner()
        empty = QtWidgets.QWidget(objectName="emptyScene")
        v = QtWidgets.QVBoxLayout(empty)
        v.addStretch(2)
        self.empty_icon = QtWidgets.QLabel(alignment=QtCore.Qt.AlignCenter)
        title = QtWidgets.QLabel("Open a structure or pick a task to begin", wordWrap=True, alignment=QtCore.Qt.AlignCenter)
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.5)
        f.setBold(True)
        title.setFont(f)
        hint = QtWidgets.QLabel("Molecules, wavefunctions, CIFs, cubes and result files open here in 3D.\n"
                                "Drop a file anywhere on this window, or choose a task on the right.", wordWrap=True,
                                alignment=QtCore.Qt.AlignCenter, objectName="hintLabel")
        self.empty_open = QtWidgets.QPushButton("Open a file…")
        self.empty_open.setProperty("primary", True)
        self.empty_build = QtWidgets.QPushButton("Build a molecule")
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        row.addWidget(self.empty_open)
        row.addWidget(self.empty_build)
        row.addStretch()
        for w in (self.empty_icon, title, hint):
            v.addWidget(w)
        v.addSpacing(8)
        v.addLayout(row)
        v.addSpacing(8)
        v.addWidget(QtWidgets.QLabel("Drop a file here, or open an example:", wordWrap=True, alignment=QtCore.Qt.AlignCenter,
                                     objectName="hintLabel"))
        examples = Row()
        row = examples.row
        self.empty_examples = []
        for g in (g for i in ("packing", "residual", "esp") for g in GALLERY if g["id"] == i):
            b = QtWidgets.QPushButton(g["title"], toolTip=g["summary"], accessibleName=f"Example: {g['title']}")
            b.clicked.connect(lambda _=False, i=g["id"]: self.open_gallery(i))
            row.addWidget(b)
            self.empty_examples.append(b)
        v.addWidget(examples)
        v.addStretch(3)
        # nor, with its row of examples, how small the centre can get: the monitor's "Larger" takes all but the 3D view
        empty.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Ignored)
        self.centre = QtWidgets.QStackedWidget(minimumWidth=320)  # the empty-state text must not set the window's width
        self.centre.addWidget(empty)
        self.placeholder = QtWidgets.QLabel("Preparing the 3D view…", alignment=QtCore.Qt.AlignCenter,
                                            objectName="hintLabel")
        self.centre.addWidget(self.placeholder)
        self.centre.setCurrentWidget(self.placeholder)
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
        self.task_banner = Banner()
        v.addWidget(self.task_banner)
        v.addWidget(self.pages, 1)
        self.where_row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(self.where_row)
        h.setContentsMargins(8, 2, 8, 4)
        self.where_box = QtWidgets.QComboBox(accessibleName="Where tasks run")
        self.where_box.activated.connect(lambda i: self.settings.setValue("cluster_on", bool(i)))
        h.addWidget(QtWidgets.QLabel("Run tasks on"))
        h.addWidget(self.where_box, 1)
        v.addWidget(self.where_row)
        self._fill_where()
        display = self.display_scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        display.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        display.setWidget(QtWidgets.QLabel("Preparing the 3D view…", alignment=QtCore.Qt.AlignCenter,
                                           objectName="hintLabel"))
        self.side = QtWidgets.QTabWidget(documentMode=True, minimumWidth=360)  # the widest panel (DUSK) fits beside Help
        self.side.addTab(task, "Task")
        self.side.addTab(display, "Display")
        self.task_dock = self._dock("Task", "taskDock", self.side, QtCore.Qt.RightDockWidgetArea)
        self.task_dock.setTitleBarWidget(QtWidgets.QWidget())  # the tabs name it; a second title is chrome

    def _display_body(self):
        """The Display tab: the 3D view's controls."""
        body = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(body)
        from nosgui.scene_panel import Inspector, LayerList
        self.layer_list = LayerList(self.scene)  # what a user changes most: first
        self.layer_list.visibilityChanged.connect(self._list_shown)
        self.tree.setDragEnabled(True)  # a cube dropped on an isosurface row of the list colours it
        v.addWidget(self.layer_list)
        self.display_hint = QtWidgets.QLabel("Tick a result in the Project tree: it appears in this list. Click its row "
                                             "to set its isovalue, colours and slice here.", wordWrap=True, objectName="hintLabel")
        v.addWidget(self.display_hint)
        self.inspector = Inspector(self.scene)  # takes the view's flat controls: scene.controls is the inspector now
        v.addWidget(self.inspector)
        mol = self.scene.mol_controls  # the viewer's molecule (and crystal) panel
        v.addSpacing(10)
        self.mol_toggle = QtWidgets.QToolButton(text="Molecule and crystal", objectName="groupHeading", checkable=True,
                                                checked=True, autoRaise=True, arrowType=QtCore.Qt.DownArrow,
                                                toolButtonStyle=QtCore.Qt.ToolButtonTextBesideIcon)
        self.mol_toggle.toggled.connect(lambda on: (mol.setVisible(on), self.mol_toggle.setArrowType(
            QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)))
        v.addWidget(self.mol_toggle)
        v.addWidget(mol)
        v.addStretch()
        return body

    def _list_shown(self, key, on):
        """An object shown, hidden or removed in the Display tab's list: the Project tree's tick follows."""
        if path := next((p for p, k in self.keys.items() if k == key), None):
            self.tree.set_checked(path.removesuffix("#cp"), on)

    def _expert_page(self):
        page = QtWidgets.QWidget()
        self.form = FlagForm()
        self.lib_edit = QtWidgets.QLineEdit(placeholderText="NoSpherA2 library (.dll / .so)")
        self.folder_edit = QtWidgets.QLineEdit(placeholderText="Working folder (default: folder of -wfn, else the open folder)")
        self.extra = QtWidgets.QLineEdit(placeholderText="Extra arguments, passed verbatim")
        self.preview = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
        self.preview.setFixedHeight(self.preview.fontMetrics().lineSpacing() * 3 + 14)
        self.expert_note = QtWidgets.QLabel(objectName="problemLabel", wordWrap=True)
        self.expert_run = QtWidgets.QPushButton("&Run", objectName="runButton")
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
        self.expert_clear = QtWidgets.QPushButton("Clear", toolTip="Unticks every option and empties the values and Extra")
        self.expert_clear.clicked.connect(lambda: (self.extra.clear(), self.form.clear()))
        run.addWidget(self.expert_clear)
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
        a.setIconVisibleInMenu(not checkable)  # there the icon would hide the tick
        return a

    def _actions(self):
        A = self._act
        self.a_home = A("Home", self.go_home, "home", "Alt+Home", "All tasks")
        self.a_open = A("Open file…", self.open_dialog, "open", QtGui.QKeySequence.Open, "Open a structure, cube or result file")
        self._folder_actions()
        self.a_build = A("Build a molecule", lambda: self.show_workflow("build"), "molecule", tip="Build a molecule in the 3D view, or change the one shown")
        self.a_expert = A("All options (expert)", self.show_expert, "settings", "Ctrl+E")
        self.a_lib = A("Locate NoSpherA2 library…", self._pick_library)
        self.a_cluster = A("Compute cluster…", self.set_up_cluster, tip="Run tasks on a cluster with Slurm and JobDesk")
        self.a_potentials = A("Machine-learned potentials…", self.show_potentials, tip="Models such as MACE for DUSK's searches of reaction paths")
        self.a_bg = A("Dark 3D background", lambda on: self.when_scene(lambda: self.scene.dark_background(on)), checkable=True)
        self.a_dark = A("Dark mode", self._set_dark, "background", tip="Dark mode for the whole window", checkable=True)
        self.a_dark.setChecked(theme.tokens()["bg"] == theme.TOKENS["dark"]["bg"])
        self.a_auto = A("Follow the system's dark mode", self._set_auto, checkable=True)
        self.a_help = A("Help", self.context_help, "help", "F1", "Help for what you are doing (F1)")
        self.a_guide = A("User guide", lambda: self.show_help("user-guide"))
        self.a_keys = A("Keyboard shortcuts", self.show_shortcuts)
        self.a_about = A("About", self.about)
        self.a_reset = A("Reset layout", self.reset_layout)
        self.a_log = A("Log", lambda: self.show_bottom(0), key="Ctrl+L")
        self.a_restore = A("Reopen the last structure on start", lambda on: self.settings.setValue("restore_structure", on),
                           checkable=True)
        self.a_restore.setChecked(self.settings.value("restore_structure", True, bool))
        self.a_notify = A("Notify when a job ends", lambda on: self.settings.setValue("notify", on), checkable=True,
                          tip="A system notification when a job ends or an XCW scan reaches its target while the "
                              "window is in the background")
        self.a_notify.setChecked(self.settings.value("notify", True, bool))
        self.mcp, self.mcp_btn = None, QtWidgets.QToolButton(text="MCP: off", checkable=True, objectName="mcpButton")
        self.mcp_btn.setToolTip("Lets an AI assistant of yours that speaks MCP (Claude, for example) run tasks in this window.\n"
                                "Click to switch it on or off.")
        self.mcp_btn.setAccessibleName("Let an AI assistant run jobs (MCP)")
        self.mcp_btn.clicked.connect(self.set_mcp)
        self.statusBar().addPermanentWidget(self.mcp_btn)
        self._tray = None
        for key, fn in (("Ctrl+Return", self.run_current), ("Ctrl+Enter", self.run_current),
                        ("Ctrl+1", lambda: self._side(0)), ("Ctrl+2", lambda: self._side(1)),
                        ("Ctrl+3", lambda: self.show_help(*help_context(self.pages.currentWidget())))):
            QtGui.QShortcut(QtGui.QKeySequence(key), self, fn)
        self.style_menu = QtWidgets.QMenu("Style", self)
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
        tb.addWidget(self.folder_btn)
        tb.addAction(self.a_build)
        tb.widgetForAction(self.a_build).setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        tb.addSeparator()
        tb.addAction(self.a_style)
        tb.widgetForAction(self.a_style).setPopupMode(QtWidgets.QToolButton.InstantPopup)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self._tb_spacer = tb.addWidget(spacer)  # the 3D view's tools go before it (_scene_actions)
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

        m = self.file_menu = self.menuBar().addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &recent")
        self.recent_menu.setToolTipsVisible(True)
        m.addMenu(self.folder_menu)
        m.addAction(self.a_build)
        m.addSeparator()
        m.addAction(self.a_lib)
        m.addAction(self.a_cluster)
        m.addAction(self.a_potentials)
        m.addSeparator()
        m.addAction("&Quit", self.close, QtGui.QKeySequence.Quit)
        m = self.view_menu = self.menuBar().addMenu("&View")
        m.addAction(self.a_home)
        m.addAction(self.a_expert)
        m.addSeparator()
        m.addMenu(self.style_menu)
        m.addAction(self.a_bg)
        m.addAction(self.a_dark)
        m.addAction(self.a_auto)
        m.addSeparator()
        for d, name in ((self.task_dock, "Task panel"), (self.project_dock, "Project"), (self.bottom_dock, "Log, jobs and results")):
            a = d.toggleViewAction()
            a.setText(name)
            m.addAction(a)
        m.addAction(self.a_log)
        m.addAction(self.a_reset)
        m.addSeparator()
        m.addAction(self.a_restore)
        m.addAction(self.a_notify)
        m = self.help_menu = self.menuBar().addMenu("&Help")
        for a in (self.a_help, self.a_guide, self.a_keys, self.a_about):
            m.addAction(a)
        self._fill_recent_menu()

    def _scene_actions(self):
        """The 3D view's own tools in the toolbar, File, View and the 3D view menu."""
        sa = self.scene.actions()  # the viewer's own tools (a dict, not QWidget's list)
        self.icons += [(sa[k], t[1]) for k, t in self.scene._action_table().items()  # recoloured with the theme
                       if t[1] and k in sa and not sa[k].icon().isNull()]
        for k, a in sa.items():
            if k.startswith("style_"):
                self.style_menu.addAction(a)
        self.a_labels, self.a_save = sa["labels"], sa["save_image"]
        sa["escape"].triggered.connect(self.stop_pick)  # one Esc: the view's own also ends picking
        sa["escape"].triggered.connect(self._unmark)  # and takes the marks of a table's rows
        self.scene.undo.indexChanged.connect(lambda: [self._list_shown(k, o["visible"]) for k, o in self.scene.objs.items()])
        self.scene.themeChanged.connect(lambda: self.a_bg.setChecked(self.scene.bg == "dark"))  # undone: the tick follows
        tb = self.toolbar
        from nosgui.scene_panel import LookButton
        self.a_undo, self.a_redo = self.scene.undo.createUndoAction(self, "Undo"), self.scene.undo.createRedoAction(self, "Redo")
        self.a_undo.setShortcuts([QtGui.QKeySequence("Ctrl+Z")])
        self.a_redo.setShortcuts([QtGui.QKeySequence("Ctrl+Y"), QtGui.QKeySequence("Ctrl+Shift+Z")])
        m = self.edit_menu = QtWidgets.QMenu("&Edit", self)
        self.menuBar().insertMenu(self.view_menu.menuAction(), m)
        for a, icon in ((self.a_undo, "undo"), (self.a_redo, "redo")):  # of the 3D view: looks, layers, atom styles
            m.addAction(a)
            self.icons.append((a, icon))
            a.setIcon(theme.icon(icon))
            tb.insertAction(self._tb_spacer, a)
            tb.widgetForAction(a).setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        self.look_btn = LookButton(self.scene, self.data_dir / "looks")
        tb.insertWidget(self._tb_spacer, self.look_btn)
        for a in [self.a_labels, *[sa[k] for k in ("distance", "reset_view") if k in sa], self.a_save]:
            tb.insertAction(self._tb_spacer, a)  # icon only with a tooltip; icon + text is for the primary actions
            tb.widgetForAction(a).setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        self.file_menu.insertAction(self.a_lib, self.a_save)
        self.a_session = QtGui.QAction("Open session from image…", self, triggered=lambda: self.open_session_image())
        self.a_session.setToolTip("The 3D scene kept in a PNG or TIFF picture that was exported with Embed session")
        self.file_menu.insertAction(self.a_lib, self.a_session)
        self.view_menu.insertAction(self.a_bg, self.a_labels)
        m = QtWidgets.QMenu("&3D view", self)
        self.menuBar().insertMenu(self.help_menu.menuAction(), m)
        groups = [("Camera", ("reset_view", "fit_selection", "parallel", "spin", "rock", "zoom_", "rotate_", "view_")),
                  ("Atoms", ("select_", "invert_", "hide_", "show_", "hydrogens")),
                  ("Measure", ("distance", "angle", "dihedral", "probe", "clear_measurements")),
                  ("Crystal", ("crystal_",)),
                  ("Scene extras", ("axes", "scale_bar", "ssao", "clip", "save_legend"))]
        used = set()
        m.addMenu(self.style_menu)
        m.addAction(self.a_labels)
        for title, prefixes in groups:
            sub = m.addMenu(title)
            for k, a in sa.items():
                if k.startswith(prefixes) and k not in used:
                    sub.addAction(a)
                    used.add(k)
            if title == "Crystal":
                self.a_contacts = sub.addAction("Table of contacts", self.contacts_table)
                self.a_parts = sub.addAction("Compare disorder parts…", self.compare_parts)
        m.addSeparator()
        for k in ("save_image", "export_again", "copy_image", "export_scene"):
            if k in sa:
                m.addAction(sa[k])

    def _wire(self):
        s = self.start
        s.workflowChosen.connect(self.show_workflow)
        s.exampleChosen.connect(lambda wid: self.show_workflow(wid, example=True))
        s.galleryChosen.connect(self.open_gallery)
        self.structureLoaded.connect(self._gallery_loaded)
        s.fileOpened.connect(self.open_path)
        s.recentChosen.connect(self._recent_chosen)
        s.expertRequested.connect(self.show_expert)
        s.guideRequested.connect(self.getting_started)
        s.whichTaskRequested.connect(lambda: self.show_help("which-task"))
        self.home_link.clicked.connect(self.go_home)
        self.help.taskRequested.connect(lambda wid, ex: self.show_workflow(wid, example=ex))
        self.pages.currentChanged.connect(self._help_follow)
        # picking ends with its message and with its task's page: no click goes into a field nobody sees
        self.pages.currentChanged.connect(lambda _: self.picking not in (None, self.pages.currentWidget()) and self.stop_pick())
        self.banner.gone.connect(lambda tag: tag == "pick" and self.stop_pick())
        self.pages.currentChanged.connect(lambda: self.current_panel() is None and self._task_hints())
        self.pages.currentChanged.connect(self._home_first)
        self.empty_open.clicked.connect(self.open_dialog)
        self.empty_build.clicked.connect(self.a_build.trigger)
        self.pages.currentChanged.connect(self._builder_page)
        self.form.changed.connect(self._update_expert)
        self.extra.textChanged.connect(self._update_expert)
        self.lib_edit.editingFinished.connect(lambda: self.set_library(self.lib_edit.text().strip() or None))
        self.expert_run.clicked.connect(self.run_expert)
        self.cancel_btn.clicked.connect(self._cancel_current)
        q = self.queue
        q.changed.connect(self._jobs_changed)
        q.changed.connect(self._sync_panels)
        q.jobStarted.connect(self._job_started)
        q.output.connect(self._append)
        q.progress.connect(self._progress)
        q.jobProgress.connect(self._panel_progress)
        q.clusterNews.connect(self._cluster_news)
        q.jobFinished.connect(self._job_finished)
        q.jobStarted.connect(self.xcw_started)
        q.jobFinished.connect(self.xcw_finished)  # after _job_finished: draws over what auto_show drew
        self.tree.toggled.connect(self.display)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemDoubleClicked.connect(self._tree_double)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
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
        self.settings.setValue(key, json.dumps(items[:40]))  # the start page shows those of the folder worked in
        self.start.set_recent(self._recent())
        self._fill_recent_menu()

    def _recent(self):
        both = self._load("recent_jobs") + self._load("recent_files")
        if self.project:
            both = [r for r in both if Path(self.project) in Path(r["path"]).parents]
        return sorted(both, key=lambda r: -r["time"])[:8]

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        files = self._load("recent_files")[:10]
        for r in files:
            self.recent_menu.addAction(menu_name(Path(r["path"])), lambda p=r["path"]: self.open_path(p)).setToolTip(r["path"])
        self.recent_menu.setEnabled(bool(files))

    def _recent_chosen(self, r):
        if r.get("workflow") in self.workflows or r.get("workflow") in ("dusk", "scan"):
            self.reopen_task(r["workflow"], r.get("inputs", {}), r.get("values", {}))
        else:
            self.open_path(r["path"])

    @needs_scene
    def reopen_task(self, wid, inputs, values):
        """A job's task with its files and settings, not run (the user looks first): "Run again with these settings"
        and recent jobs. Files that are gone are left out; the task banner names them and the settings it skipped."""
        gone = [p for p in inputs.values() if p and not Path(p).exists()]  # exists: an input may be a folder
        p = self.show_workflow(wid, carry={"inputs": {k: v for k, v in inputs.items() if v and Path(v).exists()},
                                           "options": {}})
        if wid not in self.workflows:
            return p
        notes = p.set_values(values or {})
        if gone:
            notes = [f"Files of that job that are gone: {', '.join(Path(x).name for x in gone)}; choose them again.", *notes]
        if notes:
            self.task_banner.say(" ".join(notes), "warning" if gone else "info", tag="rerun")
        return p

    # ---- the compute cluster ---------------------------------------------------------------------------------
    def _cluster(self):
        """The settings of the compute cluster ({"host", "program", "values"}), or None when none is set up."""
        try:
            return json.loads(self.settings.value("cluster", "null") or "null")
        except (TypeError, ValueError):
            return None

    def _fill_where(self):
        """"Run tasks on" shows only once a cluster is set up; this computer is the default."""
        w = self._cluster()
        self.where_box.clear()
        self.where_box.addItems(["This computer", f"Cluster {w['host']}"] if w else ["This computer"])
        self.where_box.setCurrentIndex(int(bool(w) and self.settings.value("cluster_on", False, bool)))
        self.where_row.setVisible(bool(w))

    def set_up_cluster(self):
        from nosgui.cluster import ClusterDialog
        d = ClusterDialog(self._cluster(), self)
        if d.exec():
            where = d.result_settings()
            self.settings.setValue("cluster", json.dumps(where))
            if where is None:
                self.settings.setValue("cluster_on", False)
            self._fill_where()
            if where and not self.where():
                self.banner.say("The cluster is set up. To use it, choose it under “Run tasks on” below a task.", tag="cluster")

    def where(self):
        """The cluster's settings when tasks are to run there, else False."""
        return self.where_box.currentIndex() == 1 and self._cluster() or False

    def _cluster_keep(self, id):
        """What a job's record keeps of the window's own notes, for the window that finds the job after a restart."""
        m = self.meta.get(id, {})
        j = next((j for j in self.queue.jobs if j["id"] == id), {})
        return {"meta": {**{k: m[k] for k in ("workflow", "inputs", "values", "structure", "project", "atoms", "dusk", "method", "toml", "part", "ran", "then", "then_beside", "dusk_of", "profile") if k in m},
                         "more": bool(m.get("then_task") or m.get("more"))}, "task": j.get("task")}

    def _cluster_restore(self):
        """The jobs on the cluster that no other window follows: those of the last session, or of a window closed since."""
        back = self.queue.restore()
        for id, rec in back:
            self.meta[id] = {"workflow": None, "inputs": {}, **rec.get("meta", {})}
        if back:
            self._jobs_changed()
        if run := next((j for j in reversed(self.queue.jobs) if j.get("where") and j["status"] == "running"), None) if back else None:
            self.tick.start()
            if not self.queue.current:
                self._cluster_log(run)
        if new := [p for p in self.queue.damaged if p not in self._damaged]:
            self._damaged.update(new)
            self.banner.say(f"The notes about {len(new)} job{'s' * (len(new) != 1)} on the cluster cannot be read ({html.escape(new[0].name)}"
                            f"{' …' if len(new) > 1 else ''} in {html.escape(str(new[0].parent))}): look for them on the cluster itself.", "warning", tag="cluster")

    def _session_start(self):
        self._session = True
        self._cluster_restore()
        last, folder = self.settings.value("last_structure", ""), self.settings.value("project", "")
        if self.a_restore.isChecked() and folder and Path(folder).is_dir():
            self.open_folder(folder, last)
        elif self.a_restore.isChecked():
            if last and Path(last).is_file():
                self.open_path(last, remember=False)
            if folder:
                self.open_folder(folder)  # it is gone: this says so

    def confirm_quit(self):
        """Asked before closing while a job runs or waits (tests replace it); the default answer is to stay."""
        away = any(j.get("where") and j["status"] in ("queued", "running") for j in self.queue.jobs)
        return self._ask("Quit", "A calculation is still running. Stop it and quit?\n\nIt cannot keep running "
                         "in the background once the app is closed." + ("\n\nJobs on the cluster go on; the next start finds them." if away else ""))

    def _ask(self, title, text):
        """A question whose default answer is No (tests replace it)."""
        if QtGui.QGuiApplication.platformName() == "offscreen":  # no one to ask
            return True
        b = QtWidgets.QMessageBox
        return b.question(self, title, text, b.Yes | b.No, b.No) == b.Yes

    def confirm_unsaved(self):
        """Asked before closing with a built molecule that is in no file (tests replace it); the default answer is to stay."""
        if QtGui.QGuiApplication.platformName() == "offscreen":  # no one to ask
            return True
        b = QtWidgets.QMessageBox
        return b.question(self, "Quit", f"The molecule you are building ({self.builder.mol.formula}) is not saved. Quit without it?\n\n"
                          "“Use this molecule…” on the page “Build a molecule” saves it.", b.Yes | b.No, b.No) == b.Yes

    def confirm_discard(self):
        """Asked before another molecule takes the place of a built one that is in no file (tests replace it)."""
        if QtGui.QGuiApplication.platformName() == "offscreen":  # no one to ask
            return True
        b = QtWidgets.QMessageBox
        return b.question(self, "Build a molecule", f"The molecule you were building ({self.builder.mol.formula}) is not saved. Discard it?\n\n"
                          "“Use this molecule…” saves it.", b.Yes | b.No, b.No) == b.Yes

    def closeEvent(self, e):
        if any(j["status"] in ("queued", "running") and not j.get("where") for j in self.queue.jobs) and not self.confirm_quit():
            e.ignore()
            return
        if (j := next((j for j in self.queue.jobs if j.get("where") and j["status"] == "queued" and not j.get("number")), None)) and not self._ask(
                "Quit", f"{j['title']} has not reached the cluster yet. If you close now, it may not start.\n\nClose anyway?"):
            e.ignore()
            return
        if self.builder is not None and self.builder.unsaved() and not self.confirm_unsaved():
            e.ignore()
            return
        self.when_scene(self.save_scene)  # (before the 3D view there is nothing to save; queued, never run)
        self.when_scene(self._keep_folder)
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState(1))
        self._keep_project_width()
        if self.queue.current:
            self.queue.jobs = [j for j in self.queue.jobs if j["status"] != "queued"]
            self.queue.cancel(self.queue.current["id"])  # "cancelled", not "failed"
            self.queue.runner.proc.waitForFinished(3000)
        if self.builder is not None:
            self.builder.stop()
        if far := [r for r in self.queue.side.values() if hasattr(r, "rec")]:  # on the cluster: they go on without the window
            from nosgui.cluster import leave
            leave(far)
        for id, r in list(self.queue.side.items()):
            if r in far:
                continue
            self.queue.cancel(id)  # "cancelled", not "failed"
            r.proc.waitForFinished(3000)
        super().closeEvent(e)

    def reset_layout(self):
        self.restoreState(self.default_state, 1)
        self.settings.remove("project_width")
        for d in (self.task_dock, self.project_dock, self.bottom_dock):
            d.setFloating(False)
            d.show()
        self._sizes()

    def _task_width(self, project=False):
        """While the 3D view is empty the task gets the room (two columns of start cards); then the view does. project: the
        Project dock, narrowed for the wide task, gets its width back (in one call: a second one finds no room left)."""
        frac = 0.36 if self.centre.currentWidget() is self.scene else 0.62 if self.pages.currentWidget() is self.start else 0.42
        docks, widths = [self.task_dock], [max(420, int(self.width() * frac))]
        if project and self.project_dock.isVisible():  # the width the user gave it last, else room for a result's name
            docks.append(self.project_dock)
            widths.append(int(self.settings.value("project_width", max(240, int(self.width() * 0.18)))))
        self.resizeDocks(docks, widths, QtCore.Qt.Horizontal)

    def _widen_project(self):
        """The Project tree gets back the room a help page beside the task took from it in a small window."""
        if self.help_dock.isHidden() and self.project_dock.isVisible() and self.project_dock.width() < (w := self._project_own()):
            self.resizeDocks([self.project_dock], [w], QtCore.Qt.Horizontal)

    def _project_own(self):
        """The Project tree's width without Help; one that is open since the start, or was opened before the tree, has no width before it."""
        return self._project_was or int(self.settings.value("project_width", max(240, int(self.width() * 0.18))))

    def _keep_project_width(self):
        if self.project_dock.isVisible() and self.centre.currentWidget() is self.scene:  # else the wide task narrows it
            w = self.project_dock.width()
            self.settings.setValue("project_width", w if self.help_dock.isHidden() else max(w, self._project_own()))

    def _show_scene(self):
        if self.centre.currentWidget() is not self.scene:
            self.centre.setCurrentWidget(self.scene)
            self._task_width(project=True)

    def _sizes(self):
        self._task_width(project=True)
        if self.bottom_dock.isVisible():
            self.resizeDocks([self.bottom_dock], [max(170, int(self.height() * 0.3))], QtCore.Qt.Vertical)  # a table shows ~6 rows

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
        self.a_auto.setChecked(self.settings.value("theme", "auto") == "auto")
        self.a_bg.setChecked(dark)
        self.when_scene(lambda: self.scene.set_background("dark" if dark else "light"))

    def _set_dark(self, on):
        mode = "dark" if on else "light"
        self.settings.setValue("theme", mode)
        theme.apply(QtWidgets.QApplication.instance(), mode)

    def _set_auto(self, on):
        if not on:  # as it is now, for good
            return self._set_dark(self.a_dark.isChecked())
        self.settings.setValue("theme", "auto")
        theme.apply(QtWidgets.QApplication.instance(), "auto")

    def set_mcp(self, on, quiet=False):
        """Takes an assistant's jobs (nosgui.mcp), or stops to; remembered. quiet: no message when another window has them."""
        from nosgui.mcp import Listener, command
        self.settings.setValue("mcp", on)
        if self.mcp is not None:
            self.mcp.close()
        self.mcp = self.mcp or Listener(self)
        why = on and self.mcp.start()
        self.mcp_btn.setChecked(on and not why)
        self.mcp_btn.setText("MCP: on" if on and not why else "MCP: off")
        if why and not quiet:
            self.banner.say(why, "warning")
        elif on and not quiet:
            self.banner.say(f"An assistant can now run tasks in this window. Give it this command once:\n{command()}", "info", "Copy",
                            lambda: QtWidgets.QApplication.clipboard().setText(command()), tag="mcp")
        elif self.banner.tag == "mcp":
            self.banner.hide()

    # ---- library -----------------------------------------------------------------------------------------
    def set_library(self, path):
        self.dll = Path(path) if path and Path(path).is_file() and is_library(path) else None
        from nosgui import dusk
        dusk.LIBRARY = self.dll
        if self.dusk is not None:
            self.dusk._changed()
        if path and self.dll:
            self.settings.setValue("dll", str(self.dll))
        self.queue.runner.set_env(job_env(self.dll))
        self.lib_edit.setText(str(self.dll or path or ""))
        if self.dll:
            self.banner.clear("library")
            self.banner.clear("job")  # a run that failed without it
        else:
            why = (f"{Path(path).name} is not a NoSpherA2 library" if path and Path(path).is_file()
                   else "The NoSpherA2 library was not found")
            self.banner.say(f"{why}, so tasks cannot run yet. You can still open and look at files.", "warning",
                            "Locate NoSpherA2 library…", self._pick_library, "library")
        for p in self.panels.values():
            self._block(p)
        self._update_expert()

    def _block(self, p):
        p.set_blocked(None if self.dll else "Run needs the NoSpherA2 library: use “Locate NoSpherA2 library…” in the File menu.")

    def _pick_library(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "NoSpherA2 library", str(self.dll or REPO),
                                                        "Library (*.dll *.so *.dylib)")
        if path:
            self.set_library(path)

    def show_potentials(self):
        from nosgui.external_view import Potentials
        Potentials(self, self.local_dir / "potentials").exec()
        if self.dusk is not None:
            self.dusk._changed()

    # ---- navigation --------------------------------------------------------------------------------------
    def _cards(self):
        return list(self.workflows.values()) + [BUILD_CARD] + ([DUSK_CARD, SCAN_CARD] if self.DuskPanel else [])

    def _crumb(self, text=None):
        """None hides the bar (start page); a task's title is not repeated: the page shows it in large type."""
        self.crumbs.setVisible(text is not None)
        self.crumb.setText(f"›  {text}" if text else "")
        self.side.setCurrentIndex(0)
        self.task_dock.show()
        if self.centre.currentWidget() is not self.scene:
            self._task_width()

    def _home_first(self, _):
        """Tab goes from “‹ Home” to the page under it: the link was made long before the task pages."""
        before = self.pages.currentWidget().previousInFocusChain()
        while before.focusPolicy() == QtCore.Qt.NoFocus:  # Qt orders only widgets that take the focus
            before = before.previousInFocusChain()
        if before is not self.home_link:
            self.setTabOrder(before, self.home_link)

    def go_home(self):
        self.pages.setCurrentWidget(self.start)
        self._crumb()
        self.stop_pick()

    def _side(self, tab):
        self.task_dock.show()
        self.side.setCurrentIndex(tab)

    @needs_scene
    def run_current(self):
        """Ctrl+Enter: Run on the page shown (task, DUSK or All options); never its Cancel."""
        b = self.pages.currentWidget().findChild(QtWidgets.QPushButton, "runButton")
        if b is not None and b.isEnabled() and b.text().replace("&", "").startswith("Run"):
            b.click()

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Escape and self.picking:  # Esc nothing else took (the 3D view has its own)
            return self.stop_pick()
        if e.key() == QtCore.Qt.Key_Escape:  # pressed in the table whose rows are marked
            self._unmark()
        super().keyPressEvent(e)

    def show_expert(self):
        self.pages.setCurrentWidget(self.expert)
        self._crumb("All options (expert)")

    def current_panel(self):
        w = self.pages.currentWidget()
        return w if w in self.panels.values() else None

    @needs_scene
    def show_workflow(self, wid, inputs=None, example=False, carry=None):
        """Opens a task; inputs: files set into it (as dropped), carry: the panel is cleared and given only these
        (WorkflowPanel.apply_carry: "What next?", "Run again with these settings")."""
        if wid in ("dusk", "scan"):
            d = self._show_dusk(wid == "scan")
            if example:
                self.dusk_example()
            return d
        if wid == "build":
            return self._show_builder()
        if wid not in self.workflows:
            return self.banner.say(f"There is no task called “{wid}”.", "error")
        p = self.panels.get(wid) or self._make_panel(self.workflows[wid])
        if p is not self.pages.currentWidget():
            self.xcw_room(None)  # another task: the Results dock's height from before the XCW monitor
        self.pages.setCurrentWidget(p)
        self._crumb("")
        self.task_banner.clear("rerun")
        if carry is not None:
            p.apply_carry(carry)
        for k, path in (inputs or {}).items():
            if k in p.files:
                p.set_input(k, path)
        if example:
            self.load_example(p)
        self._show_inputs(p)
        self._panel_structure(p, p.structure())
        self._task_hints()
        return p

    def _make_panel(self, wf):
        p = self.panels[wf["id"]] = Panel(wf)
        p.home = self.project or ""
        self.pages.addWidget(p)
        if back := p.findChild(QtWidgets.QToolButton, "backButton"):
            back.hide()  # the breadcrumb above does it
        ex = p.findChild(QtWidgets.QPushButton, "exampleButton")
        if "example" in wf:  # the panel's own copies into a temp folder; ours keeps one per-user working copy
            p.exampleRequested.connect(lambda: p.set_examples_root(example_root(p.example()["folder"], self.data_dir)))
        if ex:
            ex.setToolTip("Fills in a small bundled example (a working copy in your user folder). Its files are reset\n"
                          "to the bundled ones each time, also those you edited (e.g. XCW settings); results stay.")
        p.editRequested.connect(lambda key, editor: editor == "xcw" and self.edit_xcw(p, key))
        p.logRequested.connect(lambda: self.show_job_log(next((j for j in [*self.queue.jobs, *self.queue.ended]
                                                               if j["id"] == self.panel_jobs.get(p.wf["id"])), None)))
        self._block(p)
        self._atom_labels(p)
        p.runRequested.connect(lambda job: self._run_panel(p, job))
        p.cancelRequested.connect(lambda: self._cancel_panel(p))
        p.inputChanged.connect(lambda key, path: p is self.current_panel() and (self._show_inputs(p), self._offer_files(p)))
        p.structureRequested.connect(lambda path: (self._panel_structure(p, path), self._atom_labels(p)))
        p.pickRequested.connect(lambda key: self.start_pick(p) if key else self.stop_pick())
        p.pickedChanged.connect(lambda: p is self.picking and self._mark_picked())
        p.nextRequested.connect(lambda carry: self.show_workflow(carry["target"], carry=carry))
        p.backRequested.connect(self.go_home)
        p.showRequested.connect(self.show_output)
        p.adjustRequested.connect(self.adjust_look)
        p.viewMoleculeRequested.connect(lambda: self.molecule_to_panel(p))
        p.atoms_of = self._own_atoms
        p.read_error = lambda path: e if isinstance(e := self._own.get(self._own_key(path)), Exception) else None
        p.set_queue_busy(self.queue.current is not None)  # opened while a job runs: "Start now" is offered at once
        p._changed()
        return p

    def load_example(self, p):
        try:
            p.load_example(example_root(p.example()["folder"], self.data_dir))
        except OSError as e:
            self.banner.say(f"Could not copy the example: {e}", "error")

    @needs_scene
    def open_gallery(self, gid):
        """An example of the start page's gallery (start.GALLERY): a task's bundled example run here, whose display
        plan draws the result, or a bundled file opened as its picture."""
        g = next(g for g in GALLERY if g["id"] == gid)
        if "task" in g:
            self._clear_view()
            self._forget_scene(self.show_workflow(g["task"], example=True).structure())
            return self.run_current()
        try:
            path = example_root(g["folder"], self.data_dir) / g["folder"] / g["file"]
        except OSError as e:
            return self.banner.say(f"Could not copy the example: {e}", "error")
        show = g.get("show")
        if show and self.shown_structure() == str(path.resolve()) and self.scene.crystal is not None:
            return self.scene.set_crystal_view(show)
        self._clear_view()
        if show:
            self._forget_scene(path)
        self._gallery_show = (path, show)
        self.open_path(path, remember=False)

    def _forget_scene(self, path):
        """The scene kept for an example's structure would come back over the picture the example promises."""
        scenes = self._scenes()
        if path and scenes.pop(str(Path(path).resolve()), None):
            self.settings.setValue("scenes", json.dumps(scenes))

    def _clear_view(self):
        """An empty 3D view, for a picture of its own; what was shown comes back with its structure."""
        self.save_scene()
        self._loading = self.reading = None
        self._pending = []
        for k in list(self.scene.keys()):
            self.scene.remove(k)
        for p in self.keys:
            self.tree.set_checked(p.removesuffix("#cp"), False)
        if self.scene.structure is not None:
            self.scene.set_structure(None)
        self.tree.set_structure(None)
        self.banner.clear("potential")

    def _gallery_loaded(self, path):
        """A gallery example's structure has arrived: the crystal view the example asks for."""
        p, show = getattr(self, "_gallery_show", (None, None))
        self._gallery_show = (None, None)
        if show and Path(path) == p and self.scene.crystal is not None:
            self.scene.set_crystal_view(show)

    def _show_inputs(self, p):
        """The Project tree's inputs: the files the task will use (a refused one stays only in its slot)."""
        used = p.used_files()
        self.tree.set_inputs({i["label"]: used[i["key"]] for i in p.wf["inputs"]
                              if used[i["key"]] and not input_problem(i, used[i["key"]])})

    def _panel_structure(self, p, path):
        """The task's own structure in the 3D view (structureRequested). None: a molecule another task put there
        leaves (one the user opened stays: a task may start from it, as Hirshfeld from a crystal)."""
        if p is not self.current_panel():
            return
        if path is None:
            if self.scene.structure is not None and self.shown_structure() in self._task_structures and not self.reading:
                self.save_scene()
                self.scene.set_structure(None)
                self._recolour()
                self._drop_foreign()
                self.tree.set_structure(None)
                self._task_hints()
                self.centre.setCurrentWidget(self.centre.widget(0))
                self.statusBar().showMessage(f"“{p.wf['title']}” has no molecule to show until its input files are "
                                             "chosen.", 15000)
            return
        full = str(Path(path).resolve())
        if path in self._made or not Path(path).is_file() or self.reading and full == str(Path(self.reading).resolve()) \
                or full == self.shown_structure() and getattr(self, "_stamp", None) in (None, self._own_key(path)):  # not written anew since
            return
        self.banner.clear("file")
        self._task_structures.add(full)
        self.load_structure(path)

    # ---- XCW and DUSK (modules of their own) ---------------------------------------------------------------
    def edit_xcw(self, p, key):
        from nosgui.xcw import XcwEditor
        dlg = QtWidgets.QDialog(self, windowTitle="XCW settings")
        ed = XcwEditor()
        path = p.files.get(key)
        if path and Path(path).is_file():
            ed.load(path)

        def save():  # the window closes only once the settings are on the disk
            to = path or QtWidgets.QFileDialog.getSaveFileName(dlg, "Save XCW settings", str((p.cwd() or Path.home()) / "xcw_settings.txt"))[0]
            if to:
                try:
                    ed.save(to)
                except OSError as e:
                    return QtWidgets.QMessageBox.warning(dlg, "XCW settings", f"{Path(to).name} could not be written: {e.strerror or e}.")
                p.set_input(key, to)
                dlg.accept()
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(save)
        box.rejected.connect(dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(ed, 1)
        lay.addWidget(box)
        dlg.resize(560, 700)
        dlg.exec()

    def _show_builder(self):
        if self.builder is None:
            from nosgui.builder import Builder
            b = self.builder = Builder(self.scene)
            self.pages.addWidget(b)
            b.newRequested.connect(self.start_building)
            b.editRequested.connect(lambda: self.start_building("shown"))
            b.resumeRequested.connect(lambda: self.start_building("before"))
            b.edited.connect(self._built)
            b.written.connect(self._use_built)
        self.pages.setCurrentWidget(self.builder)
        self._crumb("")
        if self.scene.structure is None:
            self.start_building("before" if self.builder.mol.z else "")
        return self.builder

    def _show_dusk(self, scan=False):
        """The DUSK page; scan: as the task "Energy scan"."""
        if self.dusk is None:
            self.dusk = self.DuskPanel()
            self.pages.addWidget(self.dusk)
            self.dusk.runRequested.connect(self._run_dusk)
            self.dusk.structureChanged.connect(self._dusk_moved_on)
            self.dusk.showRequested.connect(self.show_output)
            self.dusk.exampleRequested.connect(self.dusk_example)
            self.dusk.nextRequested.connect(lambda wid, inputs: self.show_workflow(wid, carry={"inputs": inputs, "options": {}}))
            self.dusk.cancelRequested.connect(self._cancel_dusk)
            self.dusk.pickRequested.connect(lambda on, p=self.dusk: self._dusk_pick(p) if on else self.stop_pick())
            self.dusk.pickedChanged.connect(lambda p=self.dusk: self.picking is p.picker and self._mark_picked())
            self.dusk.previewRequested.connect(self._dusk_preview)
            self.dusk.potentialsRequested.connect(self.show_potentials)
            self._dusk_wire(self.dusk)
            self.dusk.set_queue_busy(self.queue.current is not None)
        if self.scene.structure is not None and self.dusk.xyz is None:
            self._dusk_use_view()  # the molecule on screen is the one to compute
        if scan:
            self.dusk.set_guided(True)
        elif self.dusk.guided:
            self.dusk.guide.leave()
        self._dusk_offer()
        self.pages.setCurrentWidget(self.dusk)
        self._dusk_inputs()
        self._crumb("")
        return self.dusk

    def dusk_example(self, file=""):
        ex = (SCAN_CARD if self.dusk.guided else DUSK_CARD)["example"]
        try:
            self.dusk.set_xyz(example_root(ex["folder"], self.data_dir) / ex["folder"] / (file or ex["file"]))
            if self.dusk.guided:
                self.dusk.guide.example(file or ex["file"])
        except OSError as e:
            self.banner.say(f"Could not copy the example: {e}", "error")

    def _run_dusk(self, jobs):
        """The DUSK job now; the jobs on its wavefunction once it ended well and wrote that file anew (_job_finished)."""
        first, *then = jobs
        self.banner.clear("kept")
        said = not self.banner.isHidden() and self.banner.text.text()
        if id := self._queue(first["cwd"], first["argv"], first.get("title") or "DUSK", now=first.get("now", False)):
            self.meta[id].update({"dusk": True, "workflow": first.get("workflow", "dusk"), "inputs": {}, "then": then, "toml": first.get("toml"),
                                  "method": first.get("method")})
            if self.builder is not None and (m := self.dusk.mol) is not None and m.source in self.builder.sources:  # it may have been changed since
                self.meta[id]["structure"] = str(Path(m.source).resolve())
            self.dusk_job = id
            # which run of the page it and the jobs after it belong to, and the page's molecule then
            self.meta[id].update(run=id, dusk_of=self.dusk and self.dusk.xyz)
            if kept := first.get("kept"):
                self.banner.say(f"{first['argv'][1]} was not written by this program: your file is kept as {kept.name} beside it.", tag="kept")
            self._sync_panels()
        else:  # no library, a bad folder: the window's banner says why
            self.dusk._banner("warning", "Not started." if self.banner.isHidden() or self.banner.text.text() == said else "Not started: the message at the top of the window says why.")

    def _dusk_moved_on(self, *_):
        """Another molecule while the page's job is on the cluster: that job goes on, the page is free for the next."""
        j = next((j for j in self.queue.jobs if j["id"] == self.dusk_job), None)
        if j and j.get("where") and j["status"] in ("queued", "running") and self.dusk is not None and self.dusk.xyz not in (None, self.meta[j["id"]].get("dusk_of")):
            self.dusk.waiting, self.dusk_job = False, None
            self.dusk._banner("info", f"{j['title']} goes on on the cluster; its state is in the Jobs list.")
            self._sync_panels()

    def _cancel_dusk(self):
        if j := next((j for j in self.queue.jobs if j["id"] == self.dusk_job and j["status"] in ("queued", "running")), None):
            self.queue.cancel(j["id"])

    def _follow_up(self, j, then):
        project = self.meta[j["id"]].get("project")
        where = j.get("where") or False
        if j["status"] != "done":
            return self.statusBar().showMessage(f"{j['title']} did not finish: the jobs on its wavefunction were not "
                                                "started.", 15000)
        old = [p for p in dict.fromkeys(Path(x["needs"]) for x in then if x.get("needs"))
               if not p.is_file() or p.stat().st_mtime < j["started"] - 1]  # 1 s: coarse file-system clocks
        if old:
            return self.banner.say(f"{j['title']} finished but did not write a new {old[0].name}, so the jobs on it were "
                                   "not started (they would have used an earlier run's file).", "warning", tag="job")
        structure = self.meta[j["id"]].get("structure")  # the geometry the wavefunction is for (an optimised one)
        if j.get("beside"):  # beside the queue too, but one after another: the first, then the rest from its end
            return self._then_beside([{**x, "was": stamp(x["needs"])} if x.get("needs") else x for x in then], self.meta[j["id"]], where)
        for x in reversed(then):  # each ahead of what waits, so they run next and in their order
            if id := self._queue(x["cwd"], x["argv"], x["title"], first=True, where=False):
                kind = {"disorder": cif} if (cif := self.meta[j["id"]].get("disorder")) else {"dusk": True, "workflow": "dusk", "inputs": {}}
                self.meta[id].update({**kind, "part": x.get("part", x["title"]), "structure": structure, "project": project,
                                      "run": self.meta[j["id"]].get("run"), "profile": self.meta[j["id"]].get("profile")})

    def _then_beside(self, then, of, where=False):
        """The first of these jobs, the rest from its end. of: the notes of the job before. part: maps and bonding analysis
        are different jobs to replace_earlier, not reruns of one another."""
        x, *rest = then
        if x.get("was") and stamp(x["needs"]) != x["was"]:  # the page may run again while these are on the cluster
            return self.banner.say(html.escape(f"{x['title']} was not started: another run has written {Path(x['needs']).name} anew since. "
                                               "Run the calculation again for it."), "warning", tag="job")
        if id := self._queue(x["cwd"], x["argv"], x["title"], first=True, now=True, where=where):
            self.meta[id].update({"dusk": True, "workflow": "dusk", "part": x.get("part", x["title"]), "inputs": {}, "then_beside": rest,
                                  **{k: of.get(k) for k in ("structure", "project", "run", "dusk_of", "profile")}})

    def _poll_dusk(self):
        if self.dusk is not None and any(j["id"] == self.dusk_job and not j.get("where") for j in self.queue.running_jobs()):  # not a task's own DUSK step
            self.dusk.update_from_log()  # the panel reads NoSpherA2_OCC.log of its own run, from where it stopped

    # ---- running -----------------------------------------------------------------------------------------
    def _queue(self, cwd, argv, title, first=False, now=False, stage=(), where=None):
        """where: the cluster's settings, False for this computer, None for what “Run tasks on” says."""
        if not self.dll:
            self.banner.say("Run needs the NoSpherA2 library.", "warning", "Locate NoSpherA2 library…", self._pick_library, "library")
            return None
        where = self.where() if where is None else where
        for name, command in () if where else external.foreign(cwd, argv):  # an input file not written by the DUSK page (All options)
            from nosgui import external_view
            if not external_view.confirm(self, name, command, "Run it", "Do not run"):
                self.banner.say(f"{title} was not started: {name} names a program for its search that you did not allow.", "warning", tag="job")
                return None
            external.trust(command, cwd)
        try:
            if where and (j := next((j for j in self.queue.jobs if j.get("where") and j["status"] in ("queued", "running") and j["argv"] == [str(a) for a in argv]
                                     and Path(j["cwd"]) == Path(cwd)), None)):
                from nosgui.cluster import texts_of
                number = f" as job {j['number']}" if j.get("number") else ""
                same = j["texts"] == texts_of(cwd, j["argv"]) and not self.queue.side[j["id"]].changed()
                if not self._ask(title, f"This is already on the cluster{number}, with the same files and options.\n\nSend it once more?" if same else
                                 f"A job that writes the same files is on the cluster{number}, with other settings or inputs. Whichever ends last "
                                 "replaces the results of the other.\n\nSend this one too?"):
                    return None
            id = self.queue.add(self.dll, cwd, argv, title, first, now, stage, where)
            if where:
                self.statusBar().showMessage(f"{title} goes to the cluster {where['host']}; its state is in the Jobs list.", 15000)
                self._reveal(self.bottom_dock)
                self._reveal(self.project_dock)
            self.meta[id] = {"structure": self.shown_structure(), "project": self.project}  # what its results belong to (see display)
            if now and not where and next(j for j in self.queue.jobs if j["id"] == id)["status"] == "queued" and self.queue.busy_folder(cwd, argv):
                self.banner.say(f"{title} waits in the queue instead of starting now: a running job works in the same folder "
                                f"({Path(cwd).name}), and the two would write over each other's log and files.", "info", tag="job")
            return id
        except ValueError as e:
            self.banner.say(str(e), "error")

    def _run_panel(self, p, job):
        """A task's job; one with "before" (DUSK's SCF) runs that first and the task once it ended well (_job_finished),
        next, ahead of whatever else waits (a later Run must not come between them), recorded as the panel was at Run."""
        shown = self.panels.get(p.wf["id"]) is p  # not put aside with another folder (app_project)
        if shown:
            self.panel_jobs.pop(p.wf["id"], None)  # its earlier job no longer speaks for the panel (_sync_panels)
        if not (snap := job.get("snap")):
            # the results belong to the structure file the job reads, not to whatever the view shows (or is reading);
            # one made from the view (Hirshfeld inputs) belongs to the view's crystal
            src = p.structure()
            snap = {"inputs": p.used_files(), "values": p.values(), "project": self.project, "atoms": p.labels if p.labels_of else [],
                    "structure": str(Path(src).resolve()) if src and src not in self._made else self.shown_structure()}
        first, *later = job.get("before") or [None]
        where = job.get("where", self.where())  # every step of a run in one place
        if first:
            id = self._queue(job["cwd"], first["argv"], f"{first['title'].rstrip('…')} for “{job['title']}”", "snap" in job, job.get("now", False), where=where)
        else:
            id = self._queue(job["cwd"], job["argv"], job["title"], "snap" in job, job.get("now", False), job.get("stage", ()), where)
        if not id:
            return p.set_job_state("idle")  # not queued (no library, a bad folder): the banner says why
        if shown:
            self.panel_jobs[p.wf["id"]] = id
        if p.cif_mode() and "snap" not in job or self.scene.structure is None and not self.reading:  # the CIF's molecule exists only from this Run on
            self._panel_structure(p, p.structure())
        self.meta[id].update({"panel": p, "workflow": p.wf["id"], **snap})
        if not first:  # the run record names the task; DUSK's SCF before it is described by its own .toml
            next(j for j in self.queue.jobs if j["id"] == id)["task"] = {
                "id": p.wf["id"], "title": p.wf["title"], "inputs": snap["inputs"], "options": snap["values"],
                **({"dusk_toml": job["dusk_toml"]} if job.get("dusk_toml") else {})}
        if first:
            self.meta[id].update({"step": first["title"], "makes": first.get("makes"), "keep": first.get("keep"),
                                  "then_task": {**job, "before": later, "snap": snap, "where": where}})
        else:
            self.meta[id]["carried"] = job.get("carried", [])  # files of a step before it that are the task's own
        self._jobs_changed()  # its row names its files, which are known only now
        self._sync_panels()

    def _cancel_panel(self, p):
        j = next((j for j in self.queue.jobs if j["id"] == self.panel_jobs.get(p.wf["id"])), None)
        if j and j["status"] in ("queued", "running"):
            self.queue.cancel(j["id"])
        elif p.job in ("queued", "running"):  # its job is gone already
            p.set_job_state("cancelled")

    def _sync_panels(self):
        """Every task panel shows its own job: queued (how many ahead), running, or cancelled when it left the queue
        before it ran (a finished job reaches its panel through show_results)."""
        live = {j["id"]: j for j in self.queue.jobs}
        busy = [j["id"] for j in self.queue.jobs if j["status"] in ("queued", "running") and not j.get("where")]
        for p in [*self.panels.values(), *([self.dusk] if self.dusk is not None else [])]:
            p.set_queue_busy(self.queue.current is not None)
        if self.dusk is not None:
            n = busy.index(self.dusk_job) if self.dusk_job in busy else 0
            there = live.get(self.dusk_job, {}).get("where") and live[self.dusk_job].get("note")
            self.dusk.set_busy(live.get(self.dusk_job, {}).get("status") in ("queued", "running"), "" if not str(there).startswith(self.CANCELLING) and live.get(self.dusk_job, {}).get("status") != "queued" else
                               f"On the cluster: {there}" if there else "Waiting in the queue" + (f", {n} job{'s' * (n != 1)} ahead." if n else "."))
        for wid, id in self.panel_jobs.items():
            p, j = self.panels[wid], live.get(id)
            if j is None:
                if p.job in ("queued", "running"):
                    p.set_job_state("cancelled")
            elif j["status"] == "queued" and j.get("where"):
                p.set_job_state("queued", j.get("note") or "")
            elif j["status"] == "queued":
                n = busy.index(id)
                p.set_job_state("queued", f"{n} job{'s' * (n != 1)} ahead" if n else "")
            elif j["status"] == "running":
                m, note = self.meta[id], j.get("note") or "" if j.get("where") else ""
                info = note if note and not note.startswith("running as") else m.get("step", "")  # cancelling, no connection
                if p.job != "running" or not m.get("shown"):
                    m["shown"] = True  # once per job: DUSK's step, then the task's own (timed from the first)
                    start = m.get("since") or (j.get("started") or time.time()) - m.get("ran", 0)
                    p.set_job_state("running", info, elapsed=time.time() - start)
                elif j.get("where") and p.job_info != info:
                    p.set_job_state("running", info)

    def _panel_progress(self, id, title, frac):
        p = self.meta.get(id, {}).get("panel")
        if p is not None and p.job == "running":
            p.set_job_state("running", title, frac)

    def _expert_folder(self):
        if self.folder_edit.text().strip():
            return Path(self.folder_edit.text().strip()).resolve()
        argv = self.expert_argv()  # Extra may name it too
        wfn = Path(argv[argv.index("-wfn") + 1]) if "-wfn" in argv[:-1] else None
        return wfn.parent if wfn and wfn.is_absolute() else Path(self.project) if self.project else Path.cwd()

    def _pick_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Working folder", str(self._expert_folder()))
        if path:
            self.folder_edit.setText(path)

    def expert_argv(self):
        # a command copied from a task (“Show command”) starts with the program's name
        return build_argv(self.form.chosen(), re.sub(r"^\s*NoSpherA2(\.exe)?(\s+|$)", "", self.extra.text()))

    def _update_expert(self):
        argv, wrong = self.expert_argv(), ""
        self.preview.setPlainText(command_line(argv))
        shots = [a for a in dict.fromkeys(argv) if a in ONE_SHOT]
        note = "Choose the NoSpherA2 library first." if not self.dll else \
            f"Only {shots[0]} runs; {', '.join(shots[1:])} {'is' if len(shots) == 2 else 'are'} ignored: a one-shot flag ends the command." if len(shots) > 1 else \
            "Tick at least one option." if not argv else (wrong := self.form.problem())
        self.expert_note.setText(note)
        self.expert_run.setEnabled(bool(self.dll and argv and not wrong))

    @needs_scene
    def run_expert(self):
        cwd = self._expert_folder()
        if not cwd.is_dir():
            return self.banner.say(f"The working folder does not exist: {cwd}", "error")
        argv = self.expert_argv()
        if id := self._queue(cwd, argv, "All options: " + " ".join(a for a in argv if a.startswith("-"))[:60]):
            self.meta[id].update({"workflow": None, "inputs": {}})
        return id

    def _job_finished(self, j):
        running = self.queue.running_jobs()
        if not running:
            self.tick.stop()
        if self.meta.get(j["id"], {}).get("dusk"):
            self._poll_dusk()
            if not any(r["argv"][:1] == ["-occ"] and not r.get("where") for r in running):
                self.dusk_timer.stop()
        ok, secs = j["status"] in ("done", "stopped"), (j["ended"] or time.time()) - (self.meta.get(j["id"], {}).get("since") or j["started"])
        secs += self.meta.get(j["id"], {}).get("ran", 0)  # steps before it on the cluster: without the waiting between them
        if not j.get("beside"):
            self.bar.hide()
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.hide()
            self.elapsed.setText(duration(secs))
        if j.get("where") and self.log_job == j["id"]:  # the Log tab has only the end of it: the file is here now
            self.log_job = None
            self.step.setText("No job running.")
            self.elapsed.setText("")
            if not self.queue.current and (run := next((x for x in running if x.get("where")), None)):
                self._cluster_log(run)
        self._answered(j)
        said = self.banner.text.text()
        outs, meta = j["outputs"], self.meta.get(j["id"], {})
        # a job from the cluster may end hours later: it must not take the view from another molecule
        away = j.get("where") and self.shown_structure() not in (None, meta.get("structure"))
        p, task = meta.get("panel"), meta.get("then_task")  # task: DUSK's SCF ran first, the task's job comes next
        here = self._here(meta)  # else the window has moved on to another folder: nothing of it is drawn
        late = j.get("cancel_late") and (task or meta.get("then") or meta.get("then_beside"))  # Cancel came after this step had ended: none follows
        made = task and meta.get("makes") and Path(meta["makes"])
        if ok and made and not (made.is_file() and made.stat().st_mtime >= j["started"] - 1):  # 1 s: coarse clocks
            ok, j["error"] = False, f"DUSK finished but wrote no new {made.name}, so the task did not run."
        if not task and meta.get("carried"):
            outs[:0] = [o for o in meta["carried"] if all(str(o["path"]) != str(x["path"]) for x in outs)]
        if ok and meta.get("dusk") and (opt := next((o for o in outs if o["kind"] == "structure"), None)):
            # an optimisation: its files and the jobs on its wavefunction are for <stem>.opt.xyz, not for the input shown
            was, meta["structure"] = meta.get("structure"), str(Path(opt["path"]).resolve())
            if here and self.shown_structure() == was:  # the view still shows what Run started from (an earlier .opt.xyz: rewritten)
                self.load_structure(opt["path"])
        elif ok and meta.get("dusk") and (seen := next((o for o in outs if o["kind"] in ("reaction", "scan")), None)) and (wfn := next((o for o in outs if o["kind"] == "wavefunction"), None)):
            meta["structure"] = str(Path(wfn["path"]).resolve())  # a transition state or the last point: the jobs on it are for that geometry
            meta["profile"] = str(Path(seen["path"]).resolve())
        cif =next((v for v in meta.get("inputs", {}).values() if v and str(v).lower().endswith(".cif")), None)
        for o in outs:
            o["structure"], o["since"], o["molecule"] = meta.get("structure"), j["started"], job_wavefunction(j)
            if cif and o["kind"] == "tsc":
                o["cif"] = cif  # a table's hashed scatterer ids are shown as this CIF's labels
            if o["kind"] == "tsc":
                o["log"] = j.get("log")  # its charge table, for the check in step 4
            if o["kind"] == "eqc":  # its log names no atoms
                o["fragments"], o["atoms"] = eqc_fragments(j), meta.get("atoms", [])
            if o["kind"] == "log" and "-wfn" in j["argv"][:-1]:
                o["wfn"] = Path(j["cwd"], j["argv"][j["argv"].index("-wfn") + 1])  # the orbital cubes are named after it
            if task and not meta.get("keep"):
                o["step"] = True  # of the step before the task: its log is not the task's, whatever its name
            elif p is not None and (decl := declared(p.wf, p.run_state or p.state(), o["path"])):
                o["declared"] = output_label(decl, o, p.run_state or p.state(), meta.get("atoms", []))  # the task's own words for it, in the Project tree as in step 4
        outs = self.points_once(outs)
        self.xcw_groups(j, outs)
        if here:
            self.tree.set_outputs(j, outs, self.can_show)
            self.refresh_folder(True)  # files listed while it ran are now under the job
        self.tree.mark_overwritten()
        beside = j.get("beside")  # the Log tab's label belongs to the queue's job; this one's log is its own file
        say = (lambda t: self.statusBar().showMessage(t, 15000)) if beside else self.step.setText
        if ok:
            msg = f"Took {duration(secs)}." + (f" Made {len(outs)} file{'s' * (len(outs) != 1)}." if outs else "")
            msg = f"{j['stopped']} {msg}" if j.get("stopped") else msg
            say(f"{'Stopped' if j.get('stopped') else 'Finished'}: {j['title']}")
        elif j["status"] == "cancelled":
            msg = "Cancelled."
            say(f"Cancelled: {j['title']}")
        else:
            msg = j.get("error") or f"NoSpherA2 stopped with code {j['code']}; the last lines of the log may say why."
            say(f"Failed: {j['title']}")
            page = for_error(msg)
            if "asym atoms is imposible" in msg:  # NoSpherA2 blames the CIF, but only the places do not match
                msg = ("No atom of the CIF lies where the wavefunction or molecule has one: check that both have the same geometry "
                       "(in the disorder task also the parts of each row).")
            if not beside:  # the next run in this folder writes over the file
                meta["log_text"] = self.log.toPlainText() or msg  # it never started: the file is an earlier run's
            self.banner.say(f"<b>{j['title']} failed.</b> {_html(msg)}", "error", "Show details", lambda: self.show_job_log(j), "job",
                            page and ("What does this mean?", lambda: self.show_help(*page.split("#"))))
        if j["status"] != "cancelled" and not (task and ok):  # cancelled: the user was there; after DUSK's SCF the task follows
            self.notify(j["title"], job_note(j["status"], ok, secs))
        # without a run: "Run again" here, by its time; on the cluster one of the last session, which the page knows nothing of
        own = meta["run"] == self.dusk_job if meta.get("run") else not j.get("where") and not (self.dusk and self.dusk.started and j["started"] < self.dusk.started - 1)
        if here and meta.get("dusk") and self.dusk is not None and own:
            self.dusk.show_results({**j, "method": meta.get("method")})  # not a run the panel has since been started again over
        if late and task:
            p.show_results([], False, "Cancelled.")
        elif p is not None and not (task and ok):
            p.record = j.get("record")
            p.show_results(outs, ok, msg if not task or msg == "Cancelled." else f"{meta['step'].rstrip('…')} failed: {msg}")
        if ok:
            self.replace_earlier(j, outs)
            if not task and here:
                if meta.get("dusk") and any(self.can_show(o) for o in outs) and meta.get("profile") and self.shown_structure() == meta["profile"]:
                    self.load_structure(meta["structure"])  # maps after a search: over their own atoms, not those of the profile's structure
                    away = False

                plan = p.display_plan(outs) if p is not None else None  # as it ran: the task may have been started again since

                def show(load=False):
                    if load:
                        self.banner.clear("done")
                        if file:
                            self.load_structure(file)
                    self.show_plan(plan, meta) if p is not None else None if meta.get("disorder") else self.auto_show(outs)
                if away:
                    if any(self.can_show(o) for o in outs):
                        file = meta.get("structure")
                        if file and not Path(file).is_file() and meta.get("dusk_of"):  # from the builder, and changed since: the file it ran on
                            file = str(Path(meta["dusk_of"]).resolve())
                            for o in outs:
                                o["structure"] = file
                        self._done_for = file
                        self.banner.say(html.escape(f"{j['title']} finished on the cluster. It belongs to {Path(file or j['cwd']).name}, not to the molecule shown."),
                                        "info", "Show it", lambda: show(True), "done")
                else:
                    show()
        if task and ok and p is not None and not late:
            if meta.get("keep"):
                task = {**task, "carried": [*task.get("carried", []), *outs]}
            self._run_panel(p, task)
            if here and (nxt := self.panel_jobs.get(p.wf["id"])) in self.meta:
                if j.get("where"):
                    self.meta[nxt]["ran"] = secs
                else:
                    self.meta[nxt]["since"] = meta.get("since") or j["started"]  # one run to the user: its time counts from the first step
        if late:
            self.statusBar().showMessage(f"{j['title']} had ended before it could be cancelled. The steps after it were not started.", 15000)
        elif meta.get("more") and ok:
            self.banner.say(f"{j['title']} finished on the cluster. The steps after it were not started, because the program was closed "
                            "meanwhile. " + ("Open the task and press Run for them." if meta.get("workflow") in self.workflows else "Start them from their tasks."),
                            "warning", *(("Open the task", lambda: self._job_rerun(j)) if meta.get("workflow") in self.workflows else ()), tag="job")
        if meta.get("then") and not late:
            self._follow_up(j, meta["then"])
        if meta.get("disorder"):
            self._disorder_follow(j)
        if meta.get("then_beside") and not late:
            if j["status"] == "done":
                self._then_beside(meta["then_beside"], meta, j.get("where") or False)
            else:
                self.statusBar().showMessage(f"{j['title']} did not finish: the jobs after it were not started.", 15000)
        if meta.get("workflow") and not task:
            first = next((v for v in meta["inputs"].values() if v), str(j["cwd"]))
            self._remember("recent_jobs", {"title": j["title"], "path": first, "time": time.time(),
                                           "workflow": meta["workflow"], "inputs": meta["inputs"],
                                           "values": meta.get("values", {})})
        if not here:
            self._finished_elsewhere(j, meta, bool(task and ok))
        if j.get("made_folder"):
            gone = html.escape(f"The folder of {j['title']} was gone. It was made again for the results: {j['cwd']}")
            if self.banner.isHidden() or self.banner.text.text() == said:
                self.banner.say(gone, "warning", tag="folder")
            else:  # beside what was just said about the job, which may have a button
                self.banner.text.setText(f"{gone}<br>{self.banner.text.text()}")

    def notify(self, title, text):
        """A system notification while the window is in the background; the taskbar entry flashes where there is no
        system tray. Returns how it told ("tray", "alert") or None."""
        if not self.a_notify.isChecked() or (self.isActiveWindow() and not self.isMinimized()):
            return None
        QtWidgets.QApplication.alert(self)  # the taskbar entry flashes until the window is activated
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return "alert"
        if self._tray is None:
            icon = self.windowIcon()
            self._tray = QtWidgets.QSystemTrayIcon(theme.icon("queue") if icon.isNull() else icon, self)
            self._tray.messageClicked.connect(lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        self._tray.show()  # until the window is next activated (changeEvent): hiding it removes its toast
        self._tray.showMessage(title, text, self._tray.icon(), 10000)
        return "tray"

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self.refresh_folder()
            if self._session:
                self._cluster_restore()  # a window closed since may have left some
            if self._tray is not None:
                self._tray.hide()  # the user is back: the program keeps no icon in the tray

    # ---- files -------------------------------------------------------------------------------------------
    def open_dialog(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Open", self.settings.value("last_dir", str(Path.home())),
            "Structures and results (*.xyz *.molden *.fchk *.fch *.wfn *.wfx *.cif *.mmcif *.pdb *.ent *.gz *.gbw *.mp2nat *.nat *.cube *.cubeb *.obj *.json *.tsc "
            "*.tscb *.dat *.log *.eli_log *.qtaim_log);;All files (*)")
        self.open_together(paths)

    def open_together(self, paths):
        """Structures first: the cubes opened with one are drawn over it, in whatever order the files were named."""
        for n, p in enumerate(sorted(paths, key=lambda p: extension(p) not in STRUCTURE_EXT)):
            self.open_path(p, keep=n > 0)

    @needs_scene
    def open_path(self, path, remember=True, keep=False):
        """Shows a file by its kind: a structure, a cube or surface in 3D, a result as its table or plot.
        keep: a message about a file opened before stays (one of several opened together)."""
        p = Path(path)
        if not keep:
            self.banner.clear("file")
        if p.is_dir():  # dropped on the window
            return self.open_folder(p)
        if not p.is_file():
            return self.banner.say(f"The file {p} is not there.", "error", tag="file")
        self.settings.setValue("last_dir", str(p.parent))
        c = classify(p) or {"kind": "other", "label": p.name}
        kind, label = c["kind"], c["label"]
        if remember:
            self._opening.add(str(p))
        if kind in ("cube", "surface") or kind in VIEWABLE | {"fingerprint", "nbo", "tsc"} and (extension(p) not in STRUCTURE_EXT or kind == "frequencies"):
            o = {"kind": kind, "path": p, "label": f"{p.name} ({label})" if label not in (p.stem, p.name) else p.name}
            show = self.can_show(o)
            self.tree.add_opened(o, show)
            self._reveal(self.project_dock)
            if show:
                self.display(o)
            if kind in VIEWABLE and self.open_view(o, quiet=show) is not None:
                self._opened(p)
            return o
        if extension(p) in STRUCTURE_EXT:
            self._task_structures.discard(str(p.resolve()))  # the user's now: another task leaves it in the view
            return self.load_structure(p)
        if hint := HINTS.get(p.suffix.lower()):
            return self.banner.say(f"{p.name}: {hint}", "warning", tag="file")
        self.banner.say(f"{p.name}: NoSpherA2's window cannot open {p.suffix or 'this kind of'} files. It reads "
                        "structures (.xyz .cif .pdb .gbw .mp2nat .nat .fchk .wfn .wfx .molden), cubes, surfaces (.obj) and result files.", "warning", tag="file")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.open_together([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    # ---- help --------------------------------------------------------------------------------------------
    def _help_dock(self):
        self.help = HelpPane(list(self.workflows.values()))
        self.help_dock = self._dock("Help", "helpDock", self.help, QtCore.Qt.RightDockWidgetArea)
        self.splitDockWidget(self.task_dock, self.help_dock, QtCore.Qt.Horizontal)
        self.help_dock.hide()
        self.help_dock.visibilityChanged.connect(lambda on: not on and QtCore.QTimer.singleShot(0, self, self._widen_project))

    def show_help(self, page, anchor=None):
        if self.help_dock.isHidden():
            self._project_was = self.project_dock.width() if self.project_dock.isVisible() else 0
        self.help_dock.show()
        self.help_dock.raise_()
        if self.help.width() < 300:  # narrower on a small window: the task beside it keeps the width its panel needs
            self.resizeDocks([self.help_dock], [380 if self.width() >= 1500 else 320], QtCore.Qt.Horizontal)
        return self.help.show_page(page, anchor)

    def context_help(self):
        """F1: help for the focused control's task and setting, the 3D view, the results; else for the page shown."""
        w = QtWidgets.QApplication.focusWidget()
        if w is None or w is self or self.help.isAncestorOf(w):
            w = self.pages.currentWidget()
        self.show_help(*help_context(w))

    def _help_follow(self):
        if self.help_dock.isVisible() and self.help.current[0] in ("user-guide", "which-task"):
            return  # read step by step while the window follows its steps
        w = self.pages.currentWidget()
        self.help.show_page(*help_context(w))

    def tour_anchor(self, name):
        """The widget or rectangle (window coordinates) a tour step points at; see tour.anchor."""
        return tour.anchor(self, name)

    def getting_started(self):
        self.show_help("user-guide")

    def show_shortcuts(self):
        view = self.scene.shortcuts() if self.scene is not None else []  # before the 3D view: the window's own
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
        from nosgui.debug import version
        v = version()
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



def run():
    app = QtWidgets.QApplication(sys.argv)
    app.setOrganizationName("AKL")
    app.setApplicationName("nosgui")
    settings, data_dir = settings_for()
    from nosgui import debug
    debug.install(debug.data_folder())
    theme.apply(app, settings.value("theme", "auto"))
    w = Main(settings, data_dir, defer_scene=True)
    w.show()
    if settings.value("mcp", False, bool):
        w.set_mcp(True, quiet=True)
    for a in sys.argv[1:]:
        w.open_path(a)  # waits for the 3D view
    timing = os.environ.get("NOSGUI_STARTUP_TIMING")  # measurement only: print first paint and scene ready, then quit
    if timing:
        app.processEvents()
        print(f"first paint {time.time():.3f}", flush=True)

    def scene():
        w.install_scene()
        if timing:
            app.processEvents()
            print(f"scene ready {time.time():.3f}", flush=True)
            QtCore.QTimer.singleShot(0, app.quit)
    QtCore.QTimer.singleShot(50, scene)  # after the window has painted; input meanwhile is queued
    sys.exit(app.exec())
