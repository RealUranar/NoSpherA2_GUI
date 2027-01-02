"""run() shows a start picture, then the finished window; the 3D view (pyvista/VTK take ~2.7 s to import) comes after the
rest of the window, and what needs it in the gap waits for it (Main.when_scene)."""
import os, subprocess, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6 import QtCore, QtWidgets
from test_app import wait
from test_worker import REPO


def test_importing_the_window_does_not_import_the_viewer():
    code = ("import sys, nosgui.main, nosgui.tour, nosgui.app_scene, nosgui.app_results, nosgui.views; "
            "print(sorted({m.split('.')[0] for m in sys.modules} & {'pyvista', 'vtk', 'vtkmodules', 'matplotlib'}))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


def test_the_start_shows_one_picture_and_then_the_finished_window_once(tmp_path):
    code = """
from PySide6 import QtCore, QtWidgets
import nosgui.main as M
class Shown(QtCore.QObject):
    def eventFilter(self, o, e):
        if e.type() == QtCore.QEvent.Show and isinstance(o, QtWidgets.QWidget) and o.isWindow():
            print("shown", type(o).__name__, getattr(o, "scene", None) is not None, flush=True)
        return False
shown, apply = Shown(), M.theme.apply
M.theme.apply = lambda app, mode: (app.installEventFilter(shown), apply(app, mode))
M.run()
"""
    env = {**os.environ, "NOSGUI_SETTINGS": str(tmp_path), "NOSGUI_STARTUP_TIMING": "1"}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, env=env)
    assert [x for x in r.stdout.splitlines() if x.startswith("shown")] == ["shown QSplashScreen False", "shown Main True"], r.stdout + r.stderr
    assert "window ready" in r.stdout


@pytest.fixture
def deferred(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = Main(s, tmp_path / "data", None, defer_scene=True)
    w.resize(1500, 950)
    w.show()
    yield w
    w.close()


def arrive(w):
    QtCore.QTimer.singleShot(0, w.install_scene)
    assert wait(lambda: w.scene is not None, 60000)


def test_start_page_and_placeholder_before_the_scene(deferred):
    w = deferred
    assert w.scene is None and w.pages.currentWidget() is w.start
    assert w.centre.currentWidget() is w.placeholder and "3D view" in w.placeholder.text()
    assert "&3D view" not in [m.title() for m in w.menuBar().findChildren(QtWidgets.QMenu)]
    arrive(w)
    assert w.centre.currentWidget() is not w.scene  # the empty state until something is shown
    assert w.display_scroll.widget().isAncestorOf(w.scene.controls)
    assert w.a_labels in w.toolbar.actions() and w.a_save in w.file_menu.actions()


def test_file_and_task_chosen_in_the_gap_are_applied_once_the_scene_arrives(deferred):
    w = deferred
    xyz = REPO / "tests/intermolecular_nci/unit.xyz"
    w.open_path(xyz)
    w.start.workflowChosen.emit("maps")
    assert w.scene is None and w.current_panel() is None
    arrive(w)
    assert w.current_panel() is not None and w.current_panel().wf["id"] == "maps"
    assert wait(lambda: w.scene.structure is not None, 60000)
    assert w.scene.structure.source and "unit" in str(w.scene.structure.source)


def test_a_tour_started_before_the_scene_waits_for_it(deferred):
    w = deferred
    assert w.tours.start("viewer") is None and w.tours.tour is None
    arrive(w)
    assert w.tours.tour is not None
    w.tours.tour.close(False)


def test_a_damaged_settings_file_starts_like_a_first_start_with_one_decimal_point_and_named_fields(tmp_path):
    from nosgui.main import Main
    from nosgui.dusk import DuskPanel
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    QtCore.QLocale.setDefault(QtCore.QLocale("de_DE"))
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    s.setValue("geometry", "@ByteArray(\\x1\\xd9")  # cut off mid-write: comes back as a str, "state" as None
    w = Main(s, tmp_path / "data", None, defer_scene=True)
    try:
        assert not w.bottom_dock.isVisibleTo(w) and not w.project_dock.isVisibleTo(w)
        s.setValue("geometry", w.saveGeometry())  # a good geometry beside a lost state must start too
        s.remove("state")
        Main(s, tmp_path / "data2", None, defer_scene=True).close()
        d = DuskPanel()
        assert (d.res.text(), d.temp.text(), d.eps.text()) == ("0.10 Å", "298.15 K", "78.355")
        assert QtWidgets.QDoubleSpinBox(value=0.5).text() == "0.50"  # dialogs are windows: they take the default locale
        unnamed = [f for f, (b, e) in w.form.rows.items() if e is not None and f not in e.accessibleName()]
        assert not unnamed, unnamed[:5]
        from nosgui import tour
        names = {s["title"] for t in tour.TOURS.values() for s in (t["steps"] if isinstance(t, dict) else t) if s.get("before") == "bottom"}
        assert names == {w.bottom_dock.windowTitle()} == {"Log, jobs and results"}, names
    finally:
        w.close()


def test_direct_construction_has_the_scene(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", None)
    try:
        assert w.scene is not None and w.when_scene(lambda: 42) == 42 and not w._scene_waiting
        assert w.centre.indexOf(w.scene) == 1 and w.centre.count() == 2
    finally:
        w.close()
