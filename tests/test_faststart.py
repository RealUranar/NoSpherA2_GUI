"""run() shows the window before the 3D view exists (pyvista/VTK take ~2.7 s to import) and installs it afterwards;
what needs the view in the gap waits for it (Main.when_scene)."""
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


def test_direct_construction_has_the_scene(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", None)
    try:
        assert w.scene is not None and w.when_scene(lambda: 42) == 42 and not w._scene_waiting
        assert w.centre.indexOf(w.scene) == 1 and w.centre.count() == 2
    finally:
        w.close()
