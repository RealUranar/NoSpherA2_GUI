import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
import pyvista as pv
from pathlib import Path
from PySide6 import QtCore, QtWidgets
from test_worker import DLL, REPO

pv.OFF_SCREEN = True
DATA = Path(__file__).parent / "data"
needs_dll = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")


@pytest.fixture
def make(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    made = []

    def make(library=DLL if DLL.exists() else None, ini="s.ini"):
        s = QtCore.QSettings(str(tmp_path / ini), QtCore.QSettings.IniFormat)
        w = Main(s, tmp_path / "data", library)  # 1500 x 950 unless the settings hold a geometry
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()


def wait(cond, ms=120000):
    app = QtWidgets.QApplication.instance()
    t = QtCore.QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 50)
    return cond()


def finished(w, n=1):
    return wait(lambda: sum(bool(j.get("ended")) for j in w.queue.jobs) >= n)


def test_start_page_first_then_task_and_back(make):
    w = make()
    assert w.pages.currentWidget() is w.start and not w.crumbs.isVisibleTo(w)
    w.start.workflowChosen.emit("maps")
    p = w.current_panel()
    assert p is not None and p.wf["id"] == "maps" and "Maps" in w.crumb.text()
    assert not p.findChild(QtWidgets.QToolButton, "backButton").isVisibleTo(p)  # the breadcrumb replaces it
    w.home_link.click()
    assert w.pages.currentWidget() is w.start


def test_example_is_a_writable_working_copy(make, tmp_path):
    w = make()
    p = w.show_workflow("maps", example=True)
    wfn = Path(p.files["wfn"])
    assert wfn.is_file() and wfn.parent == tmp_path / "data/examples/epoxide"
    assert wait(lambda: w.scene.structure is not None, 30000)  # structure: true input shown (gbw via the library)
    assert w.tree.structure.child(0).text(1) == "7 atoms"


@needs_dll
@pytest.mark.parametrize("wid", ["maps", "tsc_hkl", "basins"])
def test_example_run_fills_project_scene_and_panel(make, wid):
    w = make()
    p = w.show_workflow(wid, example=True)
    assert not p.problems(), p.problems()
    p.run_btn.click()
    assert finished(w)
    j = w.queue.jobs[0]
    assert j["status"] == "done", w.log.toPlainText()[-2000:]
    node = w.tree.jobs[j["id"]]
    names = {node.child(i).toolTip(0).split("\n")[-1] for i in range(node.childCount())}
    assert {str(o["path"]) for o in j["outputs"]} <= names
    assert p.result_box is not None and p.ran
    if wid == "maps":
        assert any(k.endswith("epoxide_rho.cube") for k in w.scene.keys())
        assert w.centre.currentWidget() is w.scene
    else:  # a table or plot of the result
        assert w.results.count() >= 1 or w.scene.keys()


@needs_dll
def test_density_is_coloured_by_the_esp(make):
    w = make()
    p = w.show_workflow("maps", example=True)
    p.set_option("maps", ["rho", "esp"])
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    key = next(k for k in w.scene.keys() if k.endswith("_rho.cube"))
    assert w.scene.objs[key]["colour_by"].endswith("_esp.cube")


@needs_dll
def test_failure_shows_the_plain_error(make, tmp_path):
    w = make()
    bad = tmp_path / "broken.wfn"
    bad.write_text("not a wavefunction\n")
    p = w.show_workflow("basins")
    p.set_input("wfn", str(bad))
    p.run_btn.click()
    assert finished(w)
    j = w.queue.jobs[0]
    assert j["status"] == "failed" and j["error"]
    assert w.banner.isVisibleTo(w) and j["error"] in w.banner.text.text()
    assert w.banner.property("kind") == "error"
    assert p.result_box.findChild(QtWidgets.QLabel, "resultStatus").property("state") == "problem"


@needs_dll
def test_cancel_and_a_queue_of_two(make, tmp_path):
    w = make()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w.folder_edit.setText(str(tmp_path))
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.01 -radius 8")
    slow = w.run_expert()
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.5")
    quick = w.run_expert()
    assert [j["status"] for j in w.queue.jobs] == ["running", "queued"]
    assert "1 queued" in w.queue_btn.text()
    QtCore.QTimer.singleShot(1500, w.cancel_btn.click)
    assert finished(w, 2)
    status = {j["id"]: j["status"] for j in w.queue.jobs}
    assert status == {slow: "cancelled", quick: "done"}
    assert w.jobs.topLevelItemCount() == 2
    w.queue.clear_finished()
    assert w.jobs.topLevelItemCount() == 0


@needs_dll
def test_open_file_dispatch(make, cubes):
    w = make()
    w.open_path(REPO / "tests/intermolecular_nci/unit.xyz")
    assert wait(lambda: w.scene.structure is not None, 10000)
    assert w.tree.structure.child(0).text(0) == "unit.xyz"
    w.open_path(cubes["rho"])
    assert cubes["rho"].name in w.scene.keys()
    n = w.results.count()
    w.open_path(DATA / "epoxide.native.nbo.json")
    w.open_path(DATA / "labels.tsc")
    assert w.results.count() == n + 2 and w.bottom.currentIndex() == 2
    w.open_path(DATA / "../conftest.py")
    assert w.banner.property("kind") == "warning" and "cannot open .py" in w.banner.text.text()
    assert any("unit.xyz" in w.start.recent.item(i).text() for i in range(w.start.recent.count()))


def test_pick_mode_forwards_atoms(make):
    w = make()
    wf = {"id": "pick", "title": "Pick", "summary": "s", "when": "w", "group": "Tools", "order": 1,
          "inputs": [{"key": "wfn", "label": "Wavefunction", "ext": [".gbw"]}],
          "options": [{"key": "atoms", "label": "Atoms", "type": "atoms", "flag": "-atoms"}], "outputs": []}
    w.workflows["pick"] = wf
    p = w.show_workflow("pick")
    p.pickRequested.emit("atoms")
    p.picking = "atoms"
    assert w.picking is p and "Esc" in w.banner.text.text()
    w.scene.atomPicked.emit(2)
    w.scene.atomPicked.emit(0)
    assert p.values["atoms"] == [2, 0]
    w.stop_pick()
    assert w.picking is None and not w.banner.isVisibleTo(w)
    w.scene.atomPicked.emit(1)
    assert p.values["atoms"] == [2, 0]


def test_layout_round_trip(make):
    w = make()
    w.show()
    w.bottom_dock.show()
    w.project_dock.hide()
    w.resize(700, 600)  # the offscreen screen is 800 px wide and restoreGeometry clamps to it: compare the height
    w.close()
    w2 = make()
    assert w2.height() == 600
    assert w2.bottom_dock.isVisibleTo(w2) and not w2.project_dock.isVisibleTo(w2)
    w2.reset_layout()
    assert w2.project_dock.isVisibleTo(w2)


def test_no_library_disables_run_with_the_reason(make):
    w = make(library=None)
    assert w.banner.isVisibleTo(w) and "library" in w.banner.text.text()
    p = w.show_workflow("maps", example=True)
    assert not p.run_btn.isEnabled() and "library" in p.problem.text()
    assert not w.expert_run.isEnabled() and "library" in w.expert_note.text()
    if DLL.exists():
        w.set_library(DLL)
        assert p.run_btn.isEnabled() and "library" not in w.expert_note.text()


def test_occ_and_xcw_are_wired_when_present(make, tmp_path):
    w = make()
    if w.OccPanel:
        assert any(c.wf["id"] == "occ" for c in w.start.cards)
        w.start.workflowChosen.emit("occ")
        assert w.pages.currentWidget() is w.occ and "OCC" in w.crumb.text()
    if "xcw" in w.workflows:
        p = w.show_workflow("xcw")
        assert [b for b in p.findChildren(QtWidgets.QPushButton) if b.text() == "Edit settings…"]
