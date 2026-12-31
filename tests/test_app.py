import json, os, shutil
import numpy as np
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
import pyvista as pv
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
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
        w = Main(s, tmp_path / "data", library)
        if not s.value("geometry"):  # the offscreen screen is 800 x 800: the size a 1920 x 1080 screen gets
            w.resize(1500, 950)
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
    assert p is not None and p.wf["id"] == "maps" and w.crumbs.isVisibleTo(w) and not w.crumb.text()
    assert not p.findChild(QtWidgets.QToolButton, "backButton").isVisibleTo(p)  # the breadcrumb replaces it
    styles = {a.text(): w.toolbar.widgetForAction(a).toolButtonStyle() for a in w.toolbar.actions()
              if a.text() and isinstance(w.toolbar.widgetForAction(a), QtWidgets.QToolButton)}  # + the Jobs button
    assert {k for k, v in styles.items() if v != QtCore.Qt.ToolButtonIconOnly} == {"Home", "Open file…", "Style", "Help"}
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
    assert {str(o["path"]) for o in j["outputs"] if o["kind"] != "critical_points"} <= names
    assert not any(n.endswith(".topology.json") for n in names)  # its points are the row of the run log, not two rows
    assert p.result_box is not None and p.ran
    assert json.loads(j["record"].read_text(encoding="utf-8"))["task"]["id"] == wid
    p.findChild(QtWidgets.QPushButton, "methodsButton").click()
    said = QtWidgets.QApplication.clipboard().text()
    assert said.endswith(".") and "library SHA-256" in said
    if wid == "tsc_hkl":
        assert said.startswith("Aspherical form factors were computed with NoSpherA2") and "EMBIS partition" in said
    if wid == "maps":
        assert wait(lambda: any(k.endswith("epoxide_rho.cube") for k in w.scene.keys()), 30000)  # big cubes: read in a thread
        assert w.centre.currentWidget() is w.scene
    else:  # a table or plot of the result
        assert w.results.count() >= 1 or w.scene.keys()


def test_dusk_source_and_its_task_keep_a_run_record_each(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    shutil.copy(Path(__file__).parents[1] / "src/nosgui/examples/alanine/alanine.xyz", tmp_path)
    w = make()
    w.show()
    p = w.show_workflow("charges")
    p.set_option("source", "dusk")
    p.set_input("xyz", tmp_path / "alanine.xyz")
    assert not p.problems(), p.problems()
    p.run_btn.click()
    q = w.queue
    scf = q.jobs[0]
    assert scf["argv"][0] == "-occ" and scf["status"] == "running"
    Path(w.meta[scf["id"]]["makes"]).write_text("wavefunction")  # what DUSK would write
    q.runner.end(0)
    assert wait(lambda: len(q.jobs) == 2 and q.jobs[1]["status"] == "running", 5000)
    task = q.jobs[1]
    q.runner.end(0)
    assert wait(lambda: task.get("record"), 5000) and scf["record"] != task["record"]  # one log, two records
    assert scf["record"].exists() and task["record"].exists()
    toml = Path(tmp_path, scf["argv"][1]).read_text(encoding="utf-8")
    rec = json.loads(task["record"].read_text(encoding="utf-8"))
    assert rec["task"]["id"] == "charges" and rec["task"]["dusk_toml"] == toml
    assert json.loads(scf["record"].read_text(encoding="utf-8"))["dusk_toml"] == toml
    # the Project tree's Copy for methods of the SCF job says what DUSK did, not the task's sentence
    menus = []

    class Menu(QtWidgets.QMenu):
        def exec(self, *a):
            menus.append(self)
    monkeypatch.setattr(QtWidgets, "QMenu", Menu)
    tree = w.tree
    for j, says in ((scf, "The wavefunction was computed at the r²SCAN/def2-svp level with DUSK"),
                    (task, "with NoSpherA2 (")):
        item = tree.jobs[j["id"]]
        tree.scrollToItem(item)
        w._tree_menu(tree.visualItemRect(item).center())
        next(a for a in menus[-1].actions() if a.text() == "Copy for methods").trigger()
        assert says in QtWidgets.QApplication.clipboard().text()
    assert "r²SCAN/def2-svp wavefunction computed with DUSK" in QtWidgets.QApplication.clipboard().text()


@needs_dll
def test_density_is_coloured_by_the_esp(make):
    w = make()
    p = w.show_workflow("maps", example=True)
    p.set_option("maps", ["rho", "esp"])
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    assert wait(lambda: any(k.endswith("_rho.cube") for k in w.scene.keys()), 30000)  # big cubes: read in a thread
    key = next(k for k in w.scene.keys() if k.endswith("_rho.cube"))
    assert w.scene.objs[key]["colour_by"].endswith("_esp.cube")
    sc = w.scene  # the Display tab shows the object as drawn: mapped isovalue, ESP, translucent over visible atoms
    assert sc.sel == key and sc.c_iso_box.text() == "0.002" and sc.c_cb.currentText().endswith("_esp.cube")
    assert sc.c_opacity.value() == round(sc.objs[key]["opacity"] * 100) < 100 and "atoms" in sc.pl.actors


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
    assert any(r["path"].endswith("unit.xyz") for r in w._recent())  # the narrow start page shows the newest three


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


def test_notification_flashes_the_taskbar_without_a_tray_and_the_setting_turns_it_off(make, monkeypatch):
    from nosgui.main import job_note
    assert job_note("done", True, 125) == "Finished after 2 min 05 s."
    assert job_note("stopped", True, 3) == "Stopped after 3 s."
    assert job_note("done", False, 3) == job_note("failed", False, 3) == "Failed after 3 s."
    w = make(library=None)
    flashed = []
    monkeypatch.setattr(QtWidgets.QApplication, "alert", lambda win, ms=0: flashed.append(win))
    assert not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()  # offscreen
    assert w.notify("Maps", "Finished after 3 s.") == "alert" and flashed == [w]
    assert w.a_notify in w.view_menu.actions()
    w.a_notify.trigger()
    assert w.settings.value("notify", True, bool) is False
    assert w.notify("Maps", "Finished after 3 s.") is None and flashed == [w]
    assert not make(library=None, ini="s.ini").a_notify.isChecked()  # remembered


def test_a_cancelled_job_and_dusks_scf_step_send_no_notification(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    shutil.copy(Path(__file__).parents[1] / "src/nosgui/examples/alanine/alanine.xyz", tmp_path)
    w = make()
    told = []
    w.notify = lambda title, text: told.append((title, text))
    p = w.show_workflow("charges")
    p.set_option("source", "dusk")
    p.set_input("xyz", tmp_path / "alanine.xyz")
    p.run_btn.click()
    q = w.queue
    Path(w.meta[q.jobs[0]["id"]]["makes"]).write_text("wavefunction")
    q.runner.end(0)  # DUSK's SCF: the task follows, nothing to tell yet
    assert wait(lambda: len(q.jobs) == 2 and q.jobs[1]["status"] == "running", 5000) and told == []
    q.runner.end(0)
    assert wait(lambda: told, 5000) and len(told) == 1 and told[0][1].startswith("Finished after")
    p.run_btn.click()  # the wavefunction is there now: the task runs at once, and is cancelled
    assert wait(lambda: q.jobs[-1]["status"] == "running", 5000)
    q.cancel(q.jobs[-1]["id"])
    assert wait(lambda: q.jobs[-1]["status"] == "cancelled", 5000) and len(told) == 1


def test_the_tray_icon_goes_when_the_window_is_activated(make, monkeypatch):
    w = make(library=None)
    monkeypatch.setattr(QtWidgets.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    flashed = []
    monkeypatch.setattr(QtWidgets.QApplication, "alert", lambda win, ms=0: flashed.append(win))
    assert w.notify("Maps", "Finished after 3 s.") == "tray" and flashed == [w] and w._tray.isVisible()
    monkeypatch.setattr(w, "isActiveWindow", lambda: True)
    QtWidgets.QApplication.sendEvent(w, QtCore.QEvent(QtCore.QEvent.ActivationChange))
    assert not w._tray.isVisible()


def test_no_library_disables_run_with_the_reason(make):
    w = make(library=None)
    assert w.banner.isVisibleTo(w) and "library" in w.banner.text.text()
    p = w.show_workflow("maps", example=True)
    assert not p.run_btn.isEnabled() and "library" in p.problem.text()
    assert not w.expert_run.isEnabled() and "library" in w.expert_note.text()
    if DLL.exists():
        w.set_library(DLL)
        assert p.run_btn.isEnabled() and "library" not in w.expert_note.text()


def test_dusk_and_xcw_are_wired_when_present(make, tmp_path):
    w = make()
    if w.DuskPanel:
        assert any(c.wf["id"] == "dusk" for c in w.start.cards)
        w.start.workflowChosen.emit("dusk")
        assert w.pages.currentWidget() is w.dusk and not w.crumb.text()
    if "xcw" in w.workflows:
        p = w.show_workflow("xcw")
        edit = p.findChild(QtWidgets.QPushButton, "editButton")  # the panel's own button once the window listens
        assert (edit and edit.isVisibleTo(p)) or [b for b in p.findChildren(QtWidgets.QPushButton) if b.text() == "Edit settings…"]


# ---- crystal, scene state and the glue between the scene and the tasks ---------------------------------------
SUCROSE = REPO / "tests/sucrose_fchk_SF/sucrose.cif"
PICK_WF = {"id": "pick", "title": "Pick", "summary": "s", "when": "w", "group": "Tools", "order": 1,
           "inputs": [{"key": "wfn", "label": "Wavefunction", "ext": [".gbw"]}],
           "options": [{"key": "atoms", "label": "Atoms", "type": "atoms", "flag": "-atoms"}], "outputs": []}


def cif(tmp_path):
    """A copy of sucrose.cif: the window writes next to it, and the clone is read-only."""
    p = tmp_path / "cif" / "sucrose.cif"
    p.parent.mkdir(exist_ok=True)
    shutil.copy(SUCROSE, p)
    return p


def open_cif(w, path):
    w.open_path(path)
    assert wait(lambda: w.scene.crystal is not None, 20000)


def test_cif_crystal_view_and_atoms_picked_for_a_task(make, tmp_path):
    w = make()
    open_cif(w, cif(tmp_path))
    sc = w.scene
    assert w.tree.structure.child(0).text(1) == "45 atoms" and len(sc.structure.z) == 45
    assert sc.crystal_box.isVisibleTo(w.side.widget(1)) and "H11" in w.statusBar().currentMessage()  # NPD hydrogens of the HAR: quiet
    assert not w.banner.isVisibleTo(w) or "H11" not in w.banner.text.text()
    assert [a.text() for a in w.menuBar().actions()].count("&3D view") == 1 and w.a_contacts.text() == "Table of contacts"
    w.workflows["pick"] = PICK_WF
    p = w.show_workflow("pick")
    if hasattr(p, "labels"):
        assert p.labels[:2] == ["O1", "O2"]  # the file's atoms
    sc.set_crystal_view("cell")
    i = int(np.flatnonzero(sc.origin.op == 1)[0])
    parent = int(sc.origin.atom[i])
    p.pickRequested.emit("atoms")
    p.picking = "atoms"
    assert w.banner.extra.text() == "Use selection" and not w.banner.extra.isEnabled()
    sc.click_atom(i)  # a symmetry copy: the task gets the file's atom, the view rings every copy of it
    assert p.values["atoms"] == [parent] and sorted(sc.halo) == sorted(sc.displayed([parent])) and len(sc.halo) == 2
    assert "by symmetry 2_" in w.statusBar().currentMessage()
    sc.select_atoms([int(np.flatnonzero(sc.origin.atom == 5)[0]), int(np.flatnonzero(sc.origin.atom == 7)[-1])])
    assert w.banner.extra.isEnabled()
    w.banner.extra.click()
    assert p.values["atoms"] == [parent, 5, 7]
    w.stop_pick()
    assert sc.halo == []
    sc.set_hbonds(True)
    t = w.contacts_table()
    assert t.rowCount() == len(sc.contacts) > 0 and w.results.tabText(w.results.currentIndex()) == "Contacts"
    t.selectRow(0)
    assert sorted(sc.selected_atoms()) == sorted(t.item(0, 0).data(QtCore.Qt.UserRole))


def test_scene_kept_between_sessions(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    path = cif(tmp_path)
    cube = write_grid_cube(tmp_path / "cif" / "s_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w = make(ini="r.ini")
    open_cif(w, path)
    w.scene.set_crystal_view("packing", n=(1, 1, 2))
    w.scene.set_style("ellipsoids")
    w.open_path(cube)
    w.scene._edit("s_rho.cube", iso=0.07)
    w.scene.rotate(30, 10)
    cam = w.scene.camera_state()
    w.close()
    w2 = make(ini="r.ini")  # a new session: the last structure comes back with its scene
    assert wait(lambda: "s_rho.cube" in w2.scene.keys(), 20000)
    sc = w2.scene
    assert (sc.show_mode, sc.pack_n, sc.style, len(sc.structure.z)) == ("packing", [1, 1, 2], "ellipsoids", 180)
    assert sc.objs["s_rho.cube"]["iso"] == pytest.approx(0.07) and np.allclose(sc.camera_state()["position"], cam["position"])
    assert w2.tree.items_for(cube) and w2.tree.items_for(cube)[0].checkState(0) == QtCore.Qt.Checked
    w2.close()
    cube.unlink()  # gone: the structure and its view still come back, without it
    w3 = make(ini="r.ini")
    assert wait(lambda: w3.scene.show_mode == "packing", 20000)
    assert not w3.scene.keys() and len(w3.scene.structure.z) == 180


def test_big_cubes_load_in_a_thread(make, tmp_path, monkeypatch):
    import nosgui.app_scene
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr(nosgui.app_scene, "ASYNC_BYTES", 0)
    w = make()
    cube = write_grid_cube(tmp_path / "t_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w.open_path(cube)
    assert "Loading t_rho.cube" in w.banner.text.text() and "t_rho.cube" not in w.scene.keys()
    assert wait(lambda: "t_rho.cube" in w.scene.keys())
    assert not w.banner.isVisibleTo(w) and w.tree.items_for(cube)[0].checkState(0) == QtCore.Qt.Checked


def test_dusk_and_the_3d_view_share_the_molecule(make, tmp_path):
    w = make()
    if not w.DuskPanel:
        pytest.skip("no DUSK panel")
    open_cif(w, cif(tmp_path))
    o = w.show_workflow("dusk")
    assert len(o.structure().z) == 45 and o.structure().cell is None  # the grown molecule, whole
    assert not w.dusk_use.isVisibleTo(o)
    o.set_xyz(REPO / "tests/ccsd_water/water.xyz")  # chosen in the panel: the view shows it
    assert len(w.scene.structure.z) == 3 and w.tree.structure.child(0).text(0) == "water.xyz"
    assert w.tree.inputs.child(0).text(0) == "water.xyz"  # the DUSK panel's molecule, not a task's files
    open_cif(w, cif(tmp_path))
    w.show_workflow("dusk")
    assert w.dusk_use.isVisibleTo(o)
    w.dusk_use.click()
    assert len(o.structure().z) == 45 and not w.dusk_use.isVisibleTo(o) and w.scene.crystal is not None


def test_molecule_slot_takes_the_molecule_of_the_view(make, tmp_path):
    w = make()
    p = w.show_workflow("maps")
    p.set_option("source", "dusk")
    b = p.findChild(QtWidgets.QPushButton, "viewMoleculeButton")
    assert not b.isVisibleTo(p)  # nothing shown yet
    open_cif(w, cif(tmp_path))
    w.show_workflow("maps")
    assert b.isVisibleTo(p)
    b.click()
    xyz = Path(p.files["xyz"])
    assert xyz == tmp_path / "cif/sucrose_molecule.xyz" and xyz.read_text().split("\n")[0] == "45"  # the whole molecule
    assert "Written from the 3D view: 45 atoms from sucrose.cif, one molecule." in p.slots["xyz"].state.text()
    assert w.scene.crystal is not None and not p.problems(), p.problems()  # the view keeps the crystal
    p.set_input("xyz", xyz)
    assert p.slots["xyz"].state.text() == "Ready."
    b.click()  # the same molecule again: the same file
    assert Path(p.files["xyz"]) == xyz and not (tmp_path / "cif/sucrose_molecule_2.xyz").exists()
    xyz.write_text("1\nedited by the user\nH 0 0 0\n")
    b.click()  # never written over a file with other content
    assert xyz.read_text() == "1\nedited by the user\nH 0 0 0\n"
    assert Path(p.files["xyz"]) == tmp_path / "cif/sucrose_molecule_2.xyz" and \
        Path(p.files["xyz"]).read_text().split("\n")[0] == "45"


def test_hirshfeld_inputs_made_from_the_crystal(make, tmp_path):
    w = make()
    open_cif(w, cif(tmp_path))
    p = w.show_workflow("hirshfeld_surface")
    assert w.task_banner.isVisibleTo(w) and w.task_banner.button.text() == "Make asu.xyz and pack.xyz"
    w.task_banner.button.click()
    assert Path(p.files["asu"]).name == "asu.xyz" and Path(p.files["pack"]).parent == tmp_path / "cif/sucrose_hirshfeld"
    assert w.scene.crystal is not None  # the view keeps the crystal
    p.set_option("res", 0.8)
    assert not p.problems(), p.problems()
    if not DLL.exists():
        return
    p.run_btn.click()
    assert finished(w)
    j = w.queue.jobs[0]
    assert j["status"] == "done", w.log.toPlainText()[-2000:]
    assert any(Path(o["path"]).name == "Hirshfeld_surface_norm.obj" for o in j["outputs"])


def test_results_of_another_structure_leave_the_view(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    a, b = REPO / "tests/intermolecular_nci/unit.xyz", REPO / "tests/intermolecular_nci/surrounding.xyz"
    cube = write_grid_cube(tmp_path / "u_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w = make()
    w.open_path(a)
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.open_path(cube)
    item = w.tree.items_for(cube)[0]
    assert "u_rho.cube" in w.scene.keys() and item.checkState(0) == QtCore.Qt.Checked
    w.open_path(b)
    assert wait(lambda: w.tree.structure.child(0).text(0) == "surrounding.xyz", 10000)
    assert "u_rho.cube" not in w.scene.keys() and item.checkState(0) == QtCore.Qt.Unchecked
    w.open_path(a)  # back to its structure: its scene comes back with it
    assert wait(lambda: "u_rho.cube" in w.scene.keys(), 10000) and item.checkState(0) == QtCore.Qt.Checked
    w.open_path(b)
    assert wait(lambda: "u_rho.cube" not in w.scene.keys(), 10000)
    item.setCheckState(0, QtCore.Qt.Checked)  # ticked again over the other structure: allowed, with a note
    assert "u_rho.cube" in w.scene.keys() and "made for unit.xyz" in w.banner.text.text()


def test_adjust_the_look_opens_display_with_the_object_first(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    cube = write_grid_cube(tmp_path / "v_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w = make()
    w.show()
    p = w.show_workflow("maps")
    p.show_results([{"kind": "cube", "path": cube, "label": "Density"}], True, "Took 1 s.")
    assert w.side.currentIndex() == 0
    p.findChild(QtWidgets.QPushButton, "adjustButton").click()
    assert w.side.currentIndex() == 1 and w.scene.sel == "v_rho.cube" and w.scene.controls.isVisible()
    assert w.scene.controls.y() < w.scene.mol_controls.y()  # the selected object's controls come first
    w.mol_toggle.click()
    assert not w.scene.mol_controls.isVisible()


def test_results_tab_is_one_list_with_segments(make):
    w = make()
    w.open_path(DATA / "epoxide.native.nbo.json")
    page = w.results.stack.currentWidget()
    assert w.results.count() == 1 and w.results.list.count() == 1
    assert not [t for t in page.findChildren(QtWidgets.QTabBar) if t.isVisibleTo(page)]  # no nested tab bars
    segs = page.findChildren(QtWidgets.QToolButton, "segment")
    assert [s.text() for s in segs] == ["Charges", "Orbitals", "Donor-acceptor", "Resonance"]
    segs[2].click()
    view = w.results.widget(0)
    assert view.currentIndex() == 1 and view.currentWidget().currentIndex() == 1
    assert "NBO" in page.title.text() and page.file.text() == "epoxide.native.nbo.json"
    close = [b for b in page.findChildren(QtWidgets.QToolButton) if b.toolTip() == "Close this result"][0]
    close.click()
    assert w.results.count() == 0 and w.results_stack.currentIndex() == 0


def test_project_tree_elides_in_the_middle_and_follows_its_width():
    from nosgui.project import ProjectTree
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    t = ProjectTree()
    title = "Topology and basins of a rather long structure name"
    it = t.update_job({"id": 1, "title": title, "status": "done", "started": 0})
    t.show()
    widths = []
    for wd in (200, 420):
        t.resize(wd, 300)
        QtWidgets.QApplication.processEvents()
        widths.append(t.columnWidth(0))
    assert t.textElideMode() == QtCore.Qt.ElideMiddle and title in it.toolTip(0)
    assert widths[1] - widths[0] == 220
    t.close()


def test_outputs_with_a_group_sit_under_one_folded_node():
    from nosgui.project import ProjectTree
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    t = ProjectTree()
    outs = [{"kind": "wavefunction", "path": Path(f"/x/NA2_00{i}0000.wfn"), "label": "Wavefunction (wfn)",
             "group": f"λ = 0.0{i}", "group_note": f"GooF {5 - i}.00"} for i in (1, 2)]
    outs.append({"kind": "log", "path": Path("/x/SCF.log"), "label": "Log"})
    t.set_outputs({"id": 1, "title": "XCW", "status": "done", "started": 0}, outs, lambda o: False)
    job = t.jobs[1]
    kids = [job.child(i) for i in range(job.childCount())]
    assert [(k.text(0), k.text(1), k.childCount(), k.isExpanded()) for k in kids] == [
        ("λ = 0.01", "GooF 4.00", 1, False), ("λ = 0.02", "GooF 3.00", 1, False), ("SCF.log", "", 0, False)]
    assert t.items_for(outs[1]["path"]) == [kids[1].child(0)]


# ---- review 2 ----------------------------------------------------------------------------------------------------
@needs_dll
def test_a_rerun_shows_the_new_cube_and_replaces_the_earlier_run(make):
    from nosgui.cube import read_cube
    w = make()
    p = w.show_workflow("maps", example=True)
    assert wait(lambda: w.scene.structure is not None, 30000)
    p.set_option("res", 0.5)
    p.set_option("maps", ["rho", "esp"])
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    rho = next(o["path"] for o in w.queue.jobs[0]["outputs"] if str(o["path"]).endswith("_rho.cube"))
    key = w.keys[str(rho)]
    first = w.scene.objs[key]["grid"].dimensions
    w.scene.edit(key, 0, iso=0.01)  # the user's look: another isovalue and a second surface, which is the active one
    second = w.scene.add_layer(key, "iso", iso=0.2)
    p.set_option("res", 0.25)
    p.set_option("maps", ["rho"])
    p.run_btn.click()
    assert finished(w, 2) and w.queue.jobs[1]["status"] == "done"
    shown = w.scene.objs[key]["grid"].dimensions
    assert shown == read_cube(rho).values.shape != first
    ls = w.scene.layers(key)
    assert [(l["id"], l["iso"]) for l in ls] == [(0, 0.01), (second, 0.2)] and w.scene.objs[key]["active"] == second
    assert ls[0]["colour_by"].endswith("_esp.cube") and f"{key}:+" in w.scene.bars  # the look stays, the ESP colours too
    assert "rewritten" in w.statusBar().currentMessage()
    w.scene.remove(key)  # remove and show again: still the new file
    w.display(next(o for o in w.queue.jobs[1]["outputs"] if o["path"] == rho))
    assert w.scene.objs[key]["grid"].dimensions == shown


def test_jobs_get_dusks_basis_folder_beside_the_library(make, tmp_path, monkeypatch):
    monkeypatch.delenv("DUSK_BASIS_DIR", raising=False)
    lib = tmp_path / "lib" / "NoSpherA2.dll"
    (lib.parent / "basis").mkdir(parents=True)
    lib.write_bytes(b"MZ")
    w = make()
    w.set_library(lib)
    assert w.queue.runner.proc.processEnvironment().value("DUSK_BASIS_DIR") == str(lib.parent / "basis")


@needs_dll
@pytest.mark.parametrize("first", ["fails", "cancelled", "writes no new wavefunction", "ok"])
def test_dusk_follow_ups_run_only_on_the_wavefunction_of_this_run(make, tmp_path, first):
    w = make()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    old = tmp_path / "epoxide_rho.cube"  # stands for the .owf.fchk an earlier run left
    old.write_text("old")
    os.utime(old, (1e9, 1e9))
    argv = {"fails": ["-wfn", "nope.gbw", "-rho"], "cancelled": ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.01", "-radius", "8"],
            "writes no new wavefunction": ["-wfn", "epoxide.gbw", "-MO", "5", "-resolution", "0.5"],
            "ok": ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"]}[first]
    w._run_dusk([{"title": "DUSK", "cwd": tmp_path, "argv": argv + ["-out", "dusk.log"]},
                {"title": "Maps", "cwd": tmp_path, "needs": old,
                 "argv": ["-wfn", "epoxide.gbw", "-esp", "-resolution", "0.5", "-out", "maps.log"]}])
    if first == "cancelled":
        assert wait(lambda: w.queue.jobs[0]["status"] == "running")
        QtCore.QTimer.singleShot(1000, lambda: w.queue.cancel(w.queue.jobs[0]["id"]))
    assert finished(w)
    wait(lambda: len(w.queue.jobs) > 1, 2000)  # a follow-up would be queued at once
    if first == "ok":
        assert finished(w, 2) and [(j["title"], j["status"]) for j in w.queue.jobs] == [("DUSK", "done"), ("Maps", "done")]
    else:
        status = {"fails": "failed", "cancelled": "cancelled", "writes no new wavefunction": "done"}[first]
        assert [(j["title"], j["status"]) for j in w.queue.jobs] == [("DUSK", status)]
    if first == "writes no new wavefunction":
        assert "epoxide_rho.cube" in w.banner.text.text() and "not started" in w.banner.text.text()


def test_dusk_log_poll_passes_no_text_and_only_runs_for_the_dusk_job(make, tmp_path):
    w = make()
    o = w.show_workflow("dusk")
    o.set_xyz(REPO / "tests/ccsd_water/water.xyz")
    shutil.copy(DATA / "dusk_pbe_df.log", tmp_path / "NoSpherA2_OCC.log")
    o.started, o.cwd = 1, tmp_path
    w.queue.current = {"id": 99, "cwd": tmp_path, "argv": ["-occ", "water.toml"]}
    w.meta[99], w.dusk_job = {"dusk": True}, 99
    for _ in range(60):
        w._poll_dusk()
    assert o.outlog == "" and o.parsed["iterations"]
    w.queue.current = {"id": 97, "cwd": tmp_path, "argv": ["-occ", "alanine_hf.toml"]}  # a task's own DUSK step in this folder
    (tmp_path / "NoSpherA2_OCC.log").write_text("")
    w._poll_dusk()
    assert o.parsed["iterations"]
    w.queue.current = {"id": 98, "cwd": tmp_path, "argv": ["-wfn", "water.owf.fchk", "-rho"], "title": "Maps"}
    w.meta[98] = {"dusk": True}
    w._job_started(w.queue.current)
    assert not w.dusk_timer.isActive()  # the maps after DUSK leave the panel's banner alone
    w.queue.current = None


@needs_dll
def test_results_of_a_run_started_before_its_structure_was_read_stay(make, monkeypatch):
    import threading
    import nosgui.app_scene
    go, real = threading.Event(), nosgui.app_scene.read_with_crystal
    monkeypatch.setattr(nosgui.app_scene, "read_with_crystal", lambda path, dll: go.wait(60) and real(path, dll))
    w = make()
    p = w.show_workflow("maps", example=True)
    p.set_option("res", 0.5)
    p.run_btn.click()  # at once: the .gbw is still being read
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    go.set()
    assert wait(lambda: w.scene.structure is not None and w.scene.structure.source.suffix == ".gbw", 30000)
    wait(lambda: False, 300)
    rho = next(o["path"] for o in w.queue.jobs[0]["outputs"] if str(o["path"]).endswith("_rho.cube"))
    assert w.keys[str(rho)] in w.scene.keys() and w.tree.items_for(rho)[0].checkState(0) == QtCore.Qt.Checked
    assert "another structure" not in w.statusBar().currentMessage()
    assert not (w.banner.isVisibleTo(w) and "was made for" in w.banner.text.text())
    assert w.owner[w.keys[str(rho)]] == str(Path(p.files["wfn"]).resolve())



def test_a_table_highlights_every_copy_of_its_atom_in_a_crystal(make, tmp_path):
    from PySide6.QtCore import Signal
    centro = REPO / "tests/xcw_chemspace/cases/031_centro_00/model.cif"

    class View(QtWidgets.QWidget):
        atomsSelected = Signal(list)
        colourAtomsRequested = Signal(object, str)
    w = make()
    shutil.copy(centro, tmp_path / "c.cif")
    open_cif(w, tmp_path / "c.cif")
    v = View()
    w.view_for = lambda o: v
    w.open_view({"kind": "nbo", "path": tmp_path / "c.nbo.json", "label": "charges"})
    v.atomsSelected.emit([2])
    assert sorted(w.scene.halo) == w.scene.displayed([2]) and len(w.scene.halo) == 2
    v.colourAtomsRequested.emit(np.arange(3.0), "q")
    assert w.scene.atom_values is not None and len(w.scene.atom_values) == 6



def test_dusk_gets_the_molecule_not_the_packing_and_writes_nothing_before_run(make, tmp_path):
    w = make()
    path = cif(tmp_path)
    open_cif(w, path)
    w.scene.set_crystal_view("packing", n=(2, 2, 2), wait=True)
    assert len(w.scene.structure.z) > 45
    o = w.show_workflow("dusk")
    assert len(o.structure().z) == 45 and o.structure().cell is None
    assert "45 atoms from sucrose.cif, one molecule" in o.slot_label.text()
    xyz = path.with_name("sucrose_dusk.xyz")
    assert not xyz.exists()  # written when Run is pressed, not on opening the panel
    o.jobs()
    assert xyz.is_file() and xyz.read_text().splitlines()[0] == "45"
    w.scene.select_atoms(list(range(5)))  # a selection is what the user means
    w.dusk_use.click()
    assert len(o.structure().z) == 5 and "5 selected atoms from sucrose.cif" in o.slot_label.text()


def test_a_big_cube_unticked_while_it_is_read_stays_hidden(make, tmp_path, monkeypatch):
    import nosgui.app_scene
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr(nosgui.app_scene, "ASYNC_BYTES", 0)
    w = make()
    cube = write_grid_cube(tmp_path / "t_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w.open_path(cube)
    w.tree.items_for(cube)[0].setCheckState(0, QtCore.Qt.Unchecked)
    assert wait(lambda: not w.banner.isVisibleTo(w))
    assert "t_rho.cube" not in w.scene.keys() and w.tree.items_for(cube)[0].checkState(0) == QtCore.Qt.Unchecked


@needs_dll
def test_a_queued_job_taken_out_leaves_the_project_tree(make, tmp_path):
    w = make()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w.folder_edit.setText(str(tmp_path))
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.01 -radius 8")
    first = w.run_expert()
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.5")
    middle, last = w.run_expert(), w.run_expert()
    w.queue.cancel(middle)
    assert middle not in w.tree.jobs and {first, last} <= set(w.tree.jobs)
    w.queue.cancel(last)
    w.queue.cancel(first)
    assert finished(w)


def test_a_file_that_is_no_library_is_not_saved(make, tmp_path):
    w = make(library=None)
    fake = tmp_path / "NoSpherA2.dll"
    fake.write_text("not a library")
    w.set_library(fake)
    assert w.dll is None and not w.settings.value("dll") and "not a NoSpherA2 library" in w.banner.text.text()


def test_a_cube_of_another_molecule_opened_over_a_structure_says_so(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    w = make()
    w.open_path(REPO / "tests/ccsd_water/water.xyz")
    assert wait(lambda: w.scene.structure is not None, 10000)
    same = write_grid_cube(tmp_path / "w_rho.cube", 0.3 * gauss(n=16, h=0.6), z=(8, 1, 1), xyz=((0, 0, 0),) * 3)
    w.open_path(same)
    assert not (w.banner.isVisibleTo(w) and "line up" in w.banner.text.text())
    other = write_grid_cube(tmp_path / "o_rho.cube", 0.3 * gauss(n=16, h=0.6))  # one atom
    w.open_path(other)
    assert w.banner.isVisibleTo(w) and "o_rho.cube" in w.banner.text.text() and "line up" in w.banner.text.text()


@needs_dll
def test_closing_during_a_job_records_it_as_cancelled(make, tmp_path):
    w = make()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w.folder_edit.setText(str(tmp_path))
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.01 -radius 8")
    w.run_expert()
    assert wait(lambda: w.queue.jobs[0]["status"] == "running")
    wait(lambda: False, 800)
    w.close()
    assert finished(w, 1) and w.queue.jobs[0]["status"] == "cancelled"
    assert not json.loads(w.settings.value("recent_jobs", "[]"))



def test_a_new_contacts_table_deletes_the_old_one(make, tmp_path):
    import shiboken6
    w = make()
    open_cif(w, cif(tmp_path))
    w.scene.set_hbonds(True)
    first = w.contacts_table()
    w.contacts_table()
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert not shiboken6.isValid(first) and w.results.count() == 1



def test_critical_points_restored_in_a_new_session_are_ticked(make, tmp_path):
    shutil.copy(REPO / "tests/ccsd_water/water.xyz", tmp_path)
    shutil.copy(DATA / "topology.log", tmp_path)
    w = make(ini="cp.ini")
    w.open_path(tmp_path / "water.xyz")
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.open_path(tmp_path / "topology.log")
    key = w.keys[str(tmp_path / "topology.log") + "#cp"]
    assert key in w.scene.keys()
    w.close()
    w2 = make(ini="cp.ini")
    assert wait(lambda: key in w2.scene.keys(), 20000)
    items = w2.tree.items_for(tmp_path / "topology.log")
    assert items and items[0].checkState(0) == QtCore.Qt.Checked
    items[0].setCheckState(0, QtCore.Qt.Unchecked)  # and the tick works both ways
    assert not w2.scene.objs[key]["visible"]


def test_a_picked_critical_point_and_its_table_row_follow_each_other(make):
    from nosgui.views import CriticalPointsView
    w = make()
    o = {"kind": "critical_points", "path": DATA / "json/epoxide.topology.json"}
    key = w.display(o)
    t = w.open_view(o)
    assert isinstance(t, CriticalPointsView) and key in w.scene.keys()
    ring = w.scene.objs[key]["mesh"].points[14]
    assert w.scene.click_point(ring)  # a click in 3D selects its row
    assert [r["kind"] for r in t.table.selected()] == ["ring"] and np.allclose(t.table.selected()[0]["xyz"], ring)
    bond = next(i for i, r in enumerate(t.table.visible_rows()) if r["kind"] == "bond")
    t.table.select_row(bond)  # a row chosen in the table marks its point
    pick = w.scene._cp_pick
    assert pick[0] == key and np.allclose(w.scene.objs[key]["mesh"].points[pick[1]], t.table.visible_rows()[bond]["xyz"])
    assert "Bond critical point" in w.scene.pl.actors[f"{key}:card"].GetText(3)




# ---- wiring pass: the panel's host API ----------------------------------------------------------------------------
@needs_dll
def test_each_panel_shows_its_own_job_queued_running_and_cancelled(make):
    w = make()
    p1 = w.show_workflow("maps", example=True)
    p1.set_option("res", 0.02)
    p1.set_option("radius", 8.0)
    p1.run_btn.click()
    assert wait(lambda: p1.job == "running", 10000)
    p2 = w.show_workflow("charges", example=True)
    p2.run_btn.click()
    assert p2.job == "queued" and p2.problem.text() == "Queued: 1 job ahead." and p2.run_btn.text() == "&Cancel"
    assert p1.problem.text().startswith("Running") and p1.run_btn.isEnabled()
    p2.run_btn.click()  # Cancel of a queued job: it leaves the queue, the panel says so
    assert p2.job == "cancelled" and "cancelled" in p2.problem.text() and len(w.queue.jobs) == 1
    p1.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "cancelled"
    assert p1.job == "cancelled" and p1.result_box is None and "cancelled" in p1.problem.text()


@needs_dll
def test_the_definition_decides_what_is_drawn_and_which_tables_open(make):
    w = make()
    p = w.show_workflow("density_difference", example=True)
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    diff = next(e for e in p.display_plan(w.queue.jobs[0]["outputs"]) if e["primary"])
    key = w.keys[diff["path"]]
    assert wait(lambda: key in w.scene.keys(), 30000)
    assert w.scene.sel == key and w.scene.objs[key]["iso"] == 0.003 and len(w.scene.keys()) == 1
    q = w.show_workflow("charges", example=True)
    q.run_btn.click()
    assert finished(w, 2) and w.queue.jobs[1]["status"] == "done"
    assert w.results.count() == 1 and type(w.results.widget(0)).__name__ == "AtomValuesView"
    view = w.results.widget(0)
    view.arrows.setChecked(True)  # the table's arrows go to the 3D view, and away again
    from nosgui.app_results import VECTORS
    assert VECTORS in w.scene.keys()
    view.arrows.setChecked(False)
    assert VECTORS not in w.scene.keys()
    q.run_btn.click()  # the same run again: its table is replaced, not added
    assert finished(w, 3) and w.results.count() == 1


def test_task_structure_replaces_another_tasks_and_keeps_the_users(make, tmp_path):
    w = make(library=None)
    w.show_workflow("tsc_tools", example=True)  # a table's own CIF, by "structure_from"
    assert wait(lambda: w.scene.structure is not None and w.scene.structure.source.name == "epoxide.cif", 10000)
    p = w.show_workflow("maps")  # nothing chosen yet: the other task's molecule leaves
    assert p.structure() is None and w.scene.structure is None and w.centre.currentWidget() is not w.scene
    shutil.copy(REPO / "tests/ccsd_water/water.xyz", tmp_path)
    w.open_path(tmp_path / "water.xyz")
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.show_workflow("rgbi")  # a molecule the user opened stays (a task may start from it)
    assert w.scene.structure is not None and w.scene.structure.source.name == "water.xyz"


@needs_dll
@pytest.mark.parametrize("wid, option, value", [("maps", "res", 0.15), ("charges", "scheme", "hirshfeld")])
def test_run_again_with_these_settings_opens_the_task_as_it_ran(make, wid, option, value):
    w = make()
    p = w.show_workflow(wid, example=True)
    p.set_option(option, value)
    files, values = dict(p.files), p.values()
    p.run_btn.click()
    assert finished(w)
    j = w.queue.jobs[0]
    p.reset()  # the panel moved on
    assert p.values() != values
    w.show_workflow("rgbi")
    q = w._job_rerun(j)
    assert q is p and w.current_panel() is p and len(w.queue.jobs) == 1  # opened, not run
    assert p.values() == values and {k: v for k, v in p.files.items() if v} == {k: v for k, v in files.items() if v}
    assert not p.problems() and p.job == "idle"


def test_next_step_opens_the_target_with_only_what_was_carried(make):
    w = make(library=None)
    t = w.show_workflow("tsc_tools", example=True)
    m = w.show_workflow("maps", example=True)
    w.show_workflow("basins")
    w.current_panel().nextRequested.emit({"target": "maps", "inputs": {}, "options": {"res": 0.3}})
    assert w.current_panel() is m and not any(m.files.values()) and m.values["res"] == 0.3
    assert any(t.files.values())  # other panels keep theirs


def test_any_text_file_opens_as_text_and_a_table_once(make, tmp_path):
    w = make(library=None)
    f = tmp_path / "x_nci.mtl"
    f.write_text("newmtl a\nKd 1 0 0\n")
    w.show_output({"kind": "other", "path": f, "label": f.name})
    assert w.results.count() == 1 and w.results.tabText(0) == "x_nci.mtl (text)"
    w.open_path(DATA / "epoxide.xyzq")
    w.open_path(DATA / "epoxide.xyzq")
    assert w.results.count() == 2


def test_reopened_job_keeps_folders_and_names_the_files_that_are_gone(make, tmp_path):
    w = make(library=None)
    (tmp_path / "model").mkdir()
    shutil.copy(REPO / "tests/ccsd_water/water.xyz", tmp_path)
    p = w.reopen_task("tsc_salted", {"wfn": str(tmp_path / "water.xyz"), "model_dir": str(tmp_path / "model"),
                                     "cif": str(tmp_path / "gone.cif")}, {"source": "folder"})
    assert p.files["model_dir"] == str(tmp_path / "model") and p.files["wfn"] and not p.files["cif"]
    assert "gone.cif" in w.task_banner.text.text() and p.values["source"] == "folder"


def test_an_old_job_reopens_in_vacuum(make):
    w = make()  # recorded before there were surroundings to choose: it ran in vacuum, whatever the default is now
    assert w.reopen_task("tsc_hkl", {}, {"source": "dusk", "partition": "hirshfeld"}).values["dusk_solvent"] == "none"
    assert w.reopen_task("tsc_hkl", {}, {"source": "dusk", "dusk_solvent": "water"}).values["dusk_solvent"] == "water"


def test_a_structure_the_user_opens_stays_although_a_task_showed_it_first(make, tmp_path):
    w = make(library=None)
    own = w.show_workflow("tsc_tools", example=True).structure()
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.go_home()
    w.open_path(own)
    assert wait(lambda: not w.reading, 10000)
    w.show_workflow("maps")  # nothing chosen there: a task's molecule would leave, the user's stays
    assert w.scene.structure is not None


def test_a_planned_table_that_cannot_be_read_says_so(make, tmp_path):
    w = make(library=None)
    bad = tmp_path / "x.nbo.json"
    bad.write_text("{not json")
    w.show_plan([{"key": "t", "path": str(bad), "as": "table", "label": "Table", "primary": False,
                  "output": {"kind": "nbo", "path": bad, "label": "Table"}}])
    assert "x.nbo.json" in w.banner.text.text()


def test_a_planned_table_without_a_view_opens_as_text_and_any_log_can(make, tmp_path):
    w = make(library=None)
    f = tmp_path / "p.dat.rho"
    f.write_text("0 0 0 1.5\n")
    w.show_plan([{"key": "t", "path": str(f), "as": "table", "label": "Density at each point", "primary": False,
                  "output": {"kind": "table", "path": f, "label": "Density at each point"}}])
    assert w.results.count() == 1 and "1.5" in w.results.widget(0).toPlainText()
    log = shutil.copy(DATA / "epoxide.eli_log", tmp_path / "e.eli_log")
    o = {"kind": "log", "path": Path(log), "label": "ELI-D table"}
    assert hasattr(w.open_view(o), "atomsSelected")
    assert "atoms numbered from 0" in w.open_view({**o, "as_text": True}, text=True).toPlainText()


def test_a_plan_with_two_layers_draws_two_surfaces(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    w = make(library=None)
    c = write_grid_cube(tmp_path / "d_diff.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0))))
    out = {"kind": "cube", "path": c, "label": "Difference"}
    w.show_plan([{"key": "diff", "path": str(c), "as": "isosurface", "label": "Difference", "primary": True, "both_signs": False,
                  "opacity": 0.5, "layers": [{}, {"iso": 0.02, "style": "mesh", "pm": True}], "output": out}])
    key, s = w.key(out), w.scene
    assert {f"{key}:+", f"{key}:+#1", f"{key}:-#1"} <= set(s.pl.actors) and f"{key}:-" not in s.pl.actors  # both_signs: false
    assert [(l["opacity"], l["style"]) for l in s.layers(key)] == [(0.5, "solid"), (None, "mesh")]
    s.remove(key)
    w.display(out)  # shown again later: drawn the same way
    assert len(s.layers(key)) == 2


@needs_dll
def test_ctrl_enter_runs_the_task_shown_and_never_cancels_it(make):
    w = make()
    w.run_current()  # the start page: nothing to run
    w.show_workflow("maps", example=True)
    w.run_current()
    w.run_current()  # its button says Cancel now: not pressed
    assert len(w.queue.jobs) == 1 and w.queue.jobs[0]["status"] != "cancelled"
    assert finished(w)


def test_esc_ends_picking_wherever_the_focus_is(make):
    w = make(library=None)
    w.picking = w.show_workflow("basins")
    w.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
    assert w.picking is None


@pytest.mark.parametrize("screen, size", [((1920, 1040), (1500, 950)), ((1366, 728), (1284, 684))])
def test_first_window_fits_the_screen(screen, size):
    from nosgui.main import first_geometry
    avail = QtCore.QRect(0, 40, *screen)
    g = first_geometry(avail)
    assert (g.width(), g.height()) == size and avail.contains(g)


def test_dipole_arrows_leave_with_their_molecule_and_their_table(make, tmp_path):
    w = make(library=None)
    w.load_structure(DATA.parent.parent / "src/nosgui/examples/epoxide/epoxide.cif")
    assert wait(lambda: w.scene.structure is not None, 10000)
    t = w.open_view({"kind": "charges", "path": DATA / "epoxide.xyzq", "label": "q"})
    t.arrows.setChecked(True)
    assert "Atomic dipole arrows" in w.scene.keys()
    w.results.removeTab(w.results.indexOf(t), delete=True)
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert "Atomic dipole arrows" not in w.scene.keys()
    t = w.open_view({"kind": "charges", "path": DATA / "epoxide.xyzq", "label": "q"})
    t.arrows.setChecked(True)
    shutil.copy(REPO / "tests/ccsd_water/water.xyz", tmp_path)
    w.load_structure(tmp_path / "water.xyz")
    assert wait(lambda: w.scene.structure is not None and w.scene.structure.source.name == "water.xyz", 10000)
    assert "Atomic dipole arrows" not in w.scene.keys()


def test_closing_while_a_job_waits_asks_first_and_stays_on_no(make):
    w = make()
    w.queue.jobs.append({"id": 99, "status": "queued", "title": "x", "argv": [], "cwd": Path(".")})
    asked = []
    w.confirm_quit = lambda: asked.append(1) or False
    e = QtGui.QCloseEvent()
    w.closeEvent(e)
    assert asked and not e.isAccepted() and w.queue.jobs[-1]["status"] == "queued"
    w.queue.jobs.clear()


def test_a_node_taken_out_of_the_project_tree_gives_back_its_outputs():
    from nosgui.project import ProjectTree
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    t = ProjectTree()
    outs = [{"kind": "cube", "path": Path("/x/a.cube"), "label": "Density"},
            {"kind": "log", "path": Path("/x/N.log"), "label": "Log", "group": "Details"}]
    t.set_outputs({"id": 1, "title": "Maps", "status": "failed", "started": 0}, outs, lambda o: True)
    opened = t.add_opened(outs[0], True)
    assert sorted(str(o["path"]) for o in t.remove_node(t.jobs[1])) == sorted(str(o["path"]) for o in outs)
    assert 1 not in t.jobs and t.items_for(outs[0]["path"]) == [opened] and not t.items_for(outs[1]["path"])
    t.remove_node(opened)
    assert t.opened is None and not t.items_for(outs[0]["path"])
    t.add_opened(outs[0], True)  # the heading comes back with the next opened file
    assert t.opened is not None and len(t.items_for(outs[0]["path"])) == 1


@needs_dll
def test_a_finished_job_removed_from_the_tree_leaves_view_and_job_list_but_keeps_its_files(make, tmp_path):
    w = make()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w.folder_edit.setText(str(tmp_path))
    w.extra.setText("-wfn epoxide.gbw -rho -resolution 0.5")
    j = w.run_expert()
    assert finished(w)
    cube = tmp_path / "epoxide_rho.cube"
    w.display({"kind": "cube", "path": cube, "label": "Density"})
    assert "epoxide_rho.cube" in w.scene.keys()
    w._tree_remove(w.tree.jobs[j])
    assert j not in w.tree.jobs and all(x["id"] != j for x in w.queue.jobs) and not w.jobs.topLevelItemCount()
    assert "epoxide_rho.cube" not in w.scene.keys() and cube.exists()


def test_a_scene_kept_before_cubes_had_layers_comes_back_with_its_structure(make, tmp_path):
    from test_viewer import v1_scene
    old = v1_scene(tmp_path)
    w = make()
    w.settings.setValue("scenes", json.dumps({str((tmp_path / "w.xyz").resolve()): old}))
    w.open_path(tmp_path / "w.xyz")
    assert wait(lambda: "rho" in w.scene.keys(), 20000)
    sc = w.scene
    assert sc.keys() == ["mo", "rho", "t", "cp"] and sc.objs["mo"]["iso"] == 0.03 and sc.objs["mo"]["slice"]
    assert sc.objs["rho"]["cb"] == "same" and sc.pl.actors["rho:+"].prop.opacity == 0.5 and "t:surf" in sc.pl.actors
    w.save_scene()
    assert json.loads(w.settings.value("scenes"))[str((tmp_path / "w.xyz").resolve())]["version"] == 2


def test_no_shortcut_is_bound_twice(make):
    """Menus, toolbar, the 3D view's actions (scene_tools._action_table) and the window's own shortcuts together; the
    keys of one widget (the layer list's F2, Ctrl+D, Del) count too: with the focus there both would answer."""
    w = make()
    w.show()
    assert wait(lambda: w.scene is not None, 30000)
    keys = {}
    for a in [*w.findChildren(QtGui.QAction), *w.findChildren(QtGui.QShortcut)]:
        for k in a.shortcuts() if isinstance(a, QtGui.QAction) else [a.key()]:
            if not k.isEmpty():
                keys.setdefault(k.toString(), []).append(a.text() if isinstance(a, QtGui.QAction) else "shortcut")
    assert {k: v for k, v in keys.items() if len(v) > 1} == {}
    table = w.scene._action_table()
    assert {"Ctrl+Z", "Ctrl+Y", "Ctrl+B", "Ctrl+G", "Ctrl+Alt+S", "Ctrl+Shift+S"} <= set(keys)
    assert all(keys[t[2]] == [t[0]] for t in table.values() if t[2] and len(t[2]) > 1 and t[2] in keys)


def _water(folder):
    xyz = folder / "water.xyz"
    xyz.write_text("3\nwater\nO 0 0 0.12\nH 0 1.05 -0.47\nH 0 -1.05 -0.47\n")
    return xyz


@needs_dll
def test_dusk_follow_ups_belong_to_the_optimised_geometry_and_keep_each_others_picture(make, tmp_path, monkeypatch):
    """Optimise first, then maps and bonding analysis: the view goes to <stem>.opt.xyz, the maps are that geometry's
    (no "made for water.xyz" banner), and the bonding analysis is no rerun of the maps (their cube stays drawn)."""
    from test_runner import FakeRunner
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    xyz, opt, wfn = _water(tmp_path), tmp_path / "water.opt.xyz", tmp_path / "water.owf.fchk"
    w.open_path(xyz)
    assert wait(lambda: w.shown_structure() == str(xyz.resolve()), 10000)
    w._run_dusk([{"title": "DUSK", "cwd": tmp_path, "argv": ["-occ", "water.toml", "-out", "d.log"]},
                 {"title": "Maps", "cwd": tmp_path, "needs": wfn, "argv": ["-wfn", wfn.name, "-rho", "-out", "m.log"]},
                 {"title": "Bonding", "cwd": tmp_path, "needs": wfn, "argv": ["-eli_analysis", wfn.name, "-out", "b.log"]}])
    q = w.queue
    opt.write_text("3\nopt\nO 0 0 0.1\nH 0 0.758 -0.47\nH 0 -0.758 -0.47\n")
    wfn.write_text("fchk")
    q.runner.job["outputs"] = [{"kind": "structure", "path": opt, "label": "Optimised geometry"}]
    q.runner.end(0)
    assert wait(lambda: w.shown_structure() == str(opt.resolve()) and q.current is not None and q.current["title"] == "Maps", 10000)
    assert [w.meta[j["id"]]["structure"] for j in q.jobs] == [str(opt.resolve())] * 3
    cube = write_grid_cube(tmp_path / "water.owf_rho.cube", 0.3 * gauss(n=16, h=0.6))
    q.runner.job["outputs"] = [{"kind": "cube", "path": cube, "label": "Electron density"}]
    q.runner.end(0)
    assert wait(lambda: w.keys.get(str(cube)) in w.scene.keys() and q.current is not None and q.current["title"] == "Bonding", 10000)
    assert w.owner[w.keys[str(cube)]] == str(opt.resolve()) and "made for" not in w.banner.text.text()
    q.runner.end(0)
    assert wait(lambda: q.jobs[2]["status"] == "done", 10000)
    assert w.keys[str(cube)] in w.scene.keys()  # the bonding analysis did not take the maps' cube out


@needs_dll
def test_a_dusk_job_run_again_has_its_own_settings_and_files(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    (tmp_path / "water.toml").write_text("# mine\n")
    d = w.show_workflow("dusk")
    d.set_xyz(_water(tmp_path))
    d.do_maps.setChecked(True)
    q, wfn = w.queue, tmp_path / "water.owf.fchk"
    for m in ("hf", "pbe"):
        d.method.set_key(m)
        d.run_btn.click()
        assert ("earlier_water_1.toml" in w.banner.text.text()) == (m == "hf")
        q.runner.end(-1)  # its maps do not follow
    assert (tmp_path / "earlier_water_1.toml").read_text() == "# mine\n"
    newer = (tmp_path / "water.toml").read_text()
    wfn.write_text("pbe's")
    w.jobs.setCurrentItem(w.jobs.topLevelItem(0))
    w.job_buttons["Run again…"].click()
    j = q.jobs[-1]
    assert wait(lambda: j["status"] == "running", 5000)
    assert j["title"] == q.jobs[0]["title"] and j["argv"] == ["-occ", "water_rerun1.toml", *q.jobs[0]["argv"][2:]]
    assert 'method = "hf"' in (tmp_path / "water_rerun1.toml").read_text() and (tmp_path / "water.toml").read_text() == newer
    (tmp_path / "water_rerun1.owf.fchk").write_text("hf's")
    q.runner.end(0)
    assert wait(lambda: q.jobs[-1]["argv"][:2] == ["-wfn", "water_rerun1.owf.fchk"], 5000)  # the maps of this one's
    assert w.meta[q.jobs[-1]["id"]]["part"] == "Density and ESP maps: water.owf.fchk"  # take the first run's out of the view
    assert w._job_rerun(j) and q.jobs[-1]["argv"][1] == "water_rerun2.toml" and w.meta[q.jobs[-1]["id"]]["then"][0]["argv"][1] == "water_rerun2.owf.fchk"
    assert wfn.read_text() == "pbe's"


@needs_dll
def test_a_page_opened_while_a_job_runs_offers_start_now_and_dusks_run_is_its_cancel(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    from nosgui.main import SHORTCUTS
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    w.show_workflow("maps", example=True).run_btn.click()
    assert w.queue.current is not None and w.jobs.topLevelItem(0).text(1) == "Running"
    assert not w.show_workflow("basins").now.isHidden()  # first opened now: no queue change has told it yet
    d = w.show_workflow("dusk")
    assert not d.now.isHidden()
    d.set_xyz(_water(tmp_path))
    d.run_btn.click()
    assert len(w.queue.jobs) == 2 and d.run_btn.text() == "&Cancel" and d.run_btn.isEnabled()
    assert d.banner.text() == "Waiting in the queue, 1 job ahead."
    w.run_current()  # Ctrl+Enter never cancels, and queues no second copy
    assert len(w.queue.jobs) == 2
    d.run_btn.click()  # Cancel: the waiting job leaves the queue
    assert len(w.queue.jobs) == 1 and d.run_btn.text() == "&Run" and d.banner.text() == "Cancelled."
    d.run_btn.click()
    w.queue.cancel(w.queue.current["id"])
    w.queue.runner.end(1)
    assert wait(lambda: w.queue.current is not None, 10000) and d.banner.text() == "Running…"
    assert w.expert_run.text() == "&Run" and ("Alt+R / Alt+C", "Run / cancel (in the panel)") in SHORTCUTS


@needs_dll
def test_rdg_with_the_deformation_density_runs_apart_and_its_files_are_the_tasks(make, monkeypatch):
    """NoSpherA2 writes a signed density into _rho.cube when -rdg and -def share a call: two calls, one result."""
    from test_runner import FakeRunner
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    p = w.show_workflow("maps", example=True)
    p.set_option("maps", ["rho", "def", "rdg"])
    folder = Path(p.files["wfn"]).parent
    p.run_btn.click()
    q = w.queue
    first = q.current
    assert "-rdg" in first["argv"] and not {"-def", "-rho"} & set(first["argv"])
    made = {n: write_grid_cube(folder / f"epoxide_{n}.cube", 0.3 * gauss(n=16, h=0.6)) for n in ("rdg", "signed_rho", "rho", "def")}
    q.runner.job["outputs"] = [{"kind": "cube", "path": made[n], "label": n} for n in ("rdg", "signed_rho", "rho")]
    q.runner.end(0)
    assert wait(lambda: q.current is not None and q.current is not first, 10000)
    assert {"-def", "-rho"} <= set(q.current["argv"]) and "-rdg" not in q.current["argv"]
    q.runner.job["outputs"] = [{"kind": "cube", "path": made[n], "label": n} for n in ("rho", "def")]
    q.runner.end(0)
    assert wait(lambda: p.job == "done", 10000)
    assert sorted(Path(o["path"]).name for o in p.outputs) == sorted(f"epoxide_{n}.cube" for n in made)
    assert p.result_box.findChild(QtWidgets.QLabel, "missingOutputs") is None


@needs_dll
def test_a_task_whose_molecule_run_writes_from_the_cif_shows_it(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    ex = Path(__file__).parents[1] / "src/nosgui/examples/epoxide_xyz"
    for f in ("epoxide.cif", "epoxide.hkl"):
        shutil.copy(ex / f, tmp_path)
    w = make()
    p = w.show_workflow("tsc_hkl")
    p.set_option("source", "dusk")
    p.set_input("cif", tmp_path / "epoxide.cif")
    p.set_input("hkl", tmp_path / "epoxide.hkl")
    assert p.cif_mode() and not p.problems()
    assert wait(lambda: w.shown_structure() == str((tmp_path / "epoxide.cif").resolve()), 10000)  # nothing else is there yet
    p.run_btn.click()
    assert wait(lambda: w.shown_structure() == str((tmp_path / "epoxide_from_cif.xyz").resolve()), 10000)


def test_pda_draws_the_most_frequent_arrangement_and_takes_it_away_again(make):
    from nosgui.app_results import ELECTRONS
    w = make()
    p = w.show_workflow("pda", example=True)
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    v = w.results.widget(0)
    assert type(v).__name__ == "PdaView" and wait(lambda: ELECTRONS in w.scene.keys(), 10000)
    o = w.scene.objs[ELECTRONS]
    assert sum(2 if k == "both" else 1 for k in o["kinds"]) == 10 - 2  # water without the core of its oxygen
    v.table.select_row(1)
    assert w.scene.objs[ELECTRONS]["title"].startswith("Arrangement 2")
    p.run_btn.click()  # the same run again: one table, one set of electrons
    assert finished(w, 2) and w.results.count() == 1 and wait(lambda: ELECTRONS in w.scene.keys(), 10000)
    w.results.removeTab(0, delete=True)
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert wait(lambda: ELECTRONS not in w.scene.keys(), 10000)


# ---- project folder (app_project) ----------------------------------------------------------------------------------
XYZ = "3\nwater\nO 0 0 0.1173\nH 0 0.7572 -0.4692\nH 0 -0.7572 -0.4692\n"


def _folders(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, name in ((a, "one.xyz"), (b, "two.xyz")):
        d.mkdir()
        (d / name).write_text(XYZ)
    r = np.linalg.norm(np.stack(np.meshgrid(*[np.linspace(-3, 3, 13)] * 3, indexing="ij")), axis=0)
    (a / "map.cube").write_text("t\nt\n3 -3 -3 -3\n13 0.5 0 0\n13 0 0.5 0\n13 0 0 0.5\n8 8 0 0 0.22\n1 1 0 1.43 -0.89\n1 1 0 -1.43 -0.89\n"
                                + "\n".join(f"{v:.5e}" for v in np.exp(-r).ravel()) + "\n")
    (b / "notes.txt").write_text("no file the window opens")
    return a, b


def _rows(w):
    return [w.tree.folder.child(i).text(0) for i in range(w.tree.folder.childCount())]


def test_a_folder_is_opened_left_and_found_again(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    w.open_folder(a)
    assert _rows(w)[0] == "one.xyz" and len(_rows(w)) == 2 and w.folder_btn.text() == "a" and "a" in w.windowTitle()
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)  # its only structure
    w.show_workflow("maps").set_input("wfn", str(a / "one.xyz"))
    w.tree.folder.child(1).setCheckState(0, QtCore.Qt.Checked)
    assert wait(lambda: len(w.scene.keys()) == 1, 30000)
    w.open_path(b)  # as dropped on the window
    assert not w.scene.keys() and not w.panels and w.pages.currentWidget() is w.start and _rows(w) == ["two.xyz"]
    assert wait(lambda: w.shown_structure() == str(b / "two.xyz"), 30000)
    assert w.show_workflow("maps").home == str(b) and not any(w.current_panel().files.values())
    w._fill_folder_menu()
    acts = [x for x in w.folder_menu.actions() if x.toolTip() == str(a)]
    assert len(acts) == 1 and not acts[0].isChecked()
    acts[0].trigger()
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz") and len(w.scene.keys()) == 1, 30000)  # the scene comes back
    w.close()
    w = make()
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000) and w.project == str(a)


def test_a_folder_with_several_structures_or_none_opens_none(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    (a / "other.xyz").write_text(XYZ)
    w.open_folder(a)
    assert w.reading is None and w.scene.structure is None
    (tmp_path / "empty").mkdir()
    w.open_folder(tmp_path / "empty")
    assert "No file" in _rows(w)[0]
    assert w.open_folder(tmp_path / "gone") is None and w.project == str(tmp_path / "empty")
    from nosgui.app_project import LISTED
    for i in range(LISTED + 3):
        (b / f"NA2_{i:07d}.wfn").write_text("")
    w.open_folder(b)
    assert len(_rows(w)) == LISTED + 1 and "4 more" in _rows(w)[-1]


def _job(w, folder, id, status, **meta):
    j = {"id": id, "title": f"Job {id}", "cwd": str(folder), "argv": ["-wfn", "x"], "dll": "", "status": status, "outputs": [], "started": 1.0,
         "ended": None, "log": None, "code": 0}
    w.queue.jobs.append(j)
    w.meta[id] = {"structure": None, "project": w.project, **meta}
    return j


def test_a_running_job_goes_on_while_another_folder_is_open(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    w.open_folder(a)
    p = w.show_workflow("maps")
    old, run = _job(w, a, 1, "done"), _job(w, a, 2, "running", panel=p, workflow="maps", inputs={}, values={})
    w.panel_jobs["maps"] = 2
    w.queue.changed.emit()
    assert set(w.tree.jobs) == {1, 2} and p.job == "running"
    w.open_folder(b)
    assert set(w.tree.jobs) == {2} and w.show_workflow("maps") is not p  # its Run is free for this folder
    w.open_folder(a)
    assert w.show_workflow("maps") is p and p.job == "running" and set(w.tree.jobs) == {1, 2}  # its page is back
    w.open_folder(b)
    shutil.copyfile(a / "map.cube", a / "new.cube")
    run.update(status="done", ended=2.0, outputs=[{"kind": "cube", "path": a / "new.cube", "label": "New"}])
    w._job_finished(run)
    w.queue.changed.emit()
    assert not w.scene.keys() and not w.tree.jobs and "finished in the folder a" in w.banner.text.text()
    w.banner.button.click()
    assert w.project == str(a) and set(w.tree.jobs) == {1, 2}
    assert w.tree.items_for(a / "new.cube") and "new.cube" not in _rows(w)  # listed once, under its job


def test_work_before_the_first_folder_belongs_to_the_structures_folder(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    w.open_path(a / "one.xyz")
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    _job(w, a, 1, "done")
    w.open_folder(b)
    assert not w.tree.jobs
    assert str(a) in [r["path"] for r in w._load("recent_folders")]
    w.open_folder(a)
    assert set(w.tree.jobs) == {1}


def test_after_a_restart_a_folder_without_a_structure_does_not_show_another_folders(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    (b / "other.xyz").write_text(XYZ)
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    w.open_folder(b)
    w.close()
    w = make()
    wait(lambda: False, 500)
    assert w.project == str(b) and w.reading is None and w.shown_structure() is None
    (a / "two.xyz").write_text(XYZ)
    w.open_folder(a)
    assert w.reading == a / "one.xyz"
    w.close()  # before the file is read: it is still the folder's
    w = make()
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)


def test_the_scf_of_a_wavefunction_whose_log_another_calculation_wrote_over_is_not_shown_as_its_own(make, tmp_path):
    w = make()
    log = tmp_path / "NoSpherA2_OCC.log"
    log.write_text("DUSK SCF of m_pbe_sto-3g.toml: pbe, sto-3g\n   1   -1.0   0.0   1.0\n")
    w.queue.ended = [{"argv": ["-occ", "m_pbe_sto-3g.toml"], "cwd": tmp_path, "title": "PBE", "log": tmp_path / "x.log", "started": 1, "ended": 2, "outputs": []}]
    row = lambda name: {"kind": "wavefunction", "path": tmp_path / name, "label": "", "scf_log": log}
    w.show_output(row("m_hf_sto-3g.owf.fchk"))
    assert not w.results.count() and "“PBE” ran later" in w.banner.text.text()
    w.show_output(row("m_pbe_sto-3g.owf.fchk"))
    assert w.results.count() == 1 and not w.banner.isVisibleTo(w)


def test_the_log_of_a_job_says_so_while_a_later_one_writes_over_it(make, tmp_path):
    w = make()
    log = tmp_path / "NoSpherA2.log"
    log.write_text("the later run's")
    old = {"argv": [], "cwd": tmp_path, "title": "first", "log": log, "started": 1, "ended": 2, "outputs": []}
    w.queue.ended = [old]
    w.queue.running_jobs = lambda: [{"argv": [], "cwd": tmp_path, "title": "second", "log": log, "started": 3}]
    assert w.open_view({"kind": "log", "path": log, "label": "Log", "job": old}, text=True) is None and "“second” ran later" in w.banner.text.text()
    del w.queue.running_jobs


@needs_dll
def test_an_entry_a_later_run_wrote_over_says_so_and_offers_the_newer_result(make):
    w = make()
    p = w.show_workflow("charges", example=True)
    p.set_option("scheme", "mbis")
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done", w.log.toPlainText()[-2000:]
    old = next(o for o in w.queue.jobs[0]["outputs"] if o["kind"] == "log")
    title = w.queue.jobs[0]["title"]
    w.queue.clear_finished()  # the node stays, and so does what it must say
    p = w.show_workflow("maps", example=True)
    p.set_option("res", 0.5)
    p.run_btn.click()
    assert wait(lambda: len(w.queue.ended) == 2) and w.queue.ended[1]["status"] == "done"
    new = next(o for o in w.queue.ended[1]["outputs"] if o["kind"] == "log")
    assert old["path"] == new["path"] and old["overwritten"] == w.queue.ended[1]["title"] != title and "overwritten" not in new
    rows = w.tree.items_for(old["path"])
    assert [r.text(1) for r in rows] == ["overwritten", ""] and f"Overwritten by {old['overwritten']}" in rows[0].toolTip(0)
    assert not rows[0].flags() & QtCore.Qt.ItemIsUserCheckable
    n = w.results.count()
    w._tree_double(rows[0], 0)
    assert w.results.count() == n and "wrote over NoSpherA2.log" in w.banner.text.text(), w.banner.text.text()
    shown = []
    w.open_view = lambda o, **k: shown.append(o)
    w.banner.button.click()
    assert shown == [new] and not w.banner.isVisibleTo(w)


# ---- a rerun in the 3D view ----------------------------------------------------------------------------
def test_a_rewritten_surface_is_drawn_anew_with_the_users_look_and_the_runs_new_range(make, tmp_path):
    from test_looks import strip_obj
    w = make(library=None)
    obj = tmp_path / "a_nci.obj"

    def run(n, lim):
        strip_obj(obj, n)
        obj.with_suffix(".dat").write_text("# signed_rho\n" + "\n".join(f"{v:.4f}" for v in np.linspace(-0.01, 0.01, n)) + "\n")
        o = {"kind": "surface", "path": obj, "label": "NCI"}
        w.show_plan([{"key": "s", "path": str(obj), "as": "surface", "label": "NCI", "primary": True, "range": [-lim, lim], "cmap": "NCI", "output": o}])
        return w.key(o)
    key = run(8, 0.015)
    layer = lambda: w.scene.layers(key)[0]
    assert layer()["clim"] == [-0.015, 0.015]
    w.scene.edit(key, 0, opacity=0.3, clim=[-0.02, 0.02])
    run(12, 0.015)  # the same settings: the file's new faces, the user's look
    assert w.scene.objs[key]["mesh"].n_cells == 12 and (layer()["opacity"], layer()["clim"]) == (0.3, [-0.02, 0.02])
    run(16, 0.05)  # another limit asked for: it wins
    assert w.scene.objs[key]["mesh"].n_cells == 16 and (layer()["opacity"], layer()["clim"]) == (0.3, [-0.05, 0.05])
    assert w.scene.pl.actors[f"{key}:surf"].mapper.scalar_range == (-0.05, 0.05) and "rewritten" in w.statusBar().currentMessage()


def test_reruns_of_big_files_show_the_new_file_with_the_users_look(make, tmp_path, monkeypatch):
    import nosgui.app_scene
    from test_looks import strip_obj
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr(nosgui.app_scene, "ASYNC_BYTES", 0)  # every file is read in a thread
    w = make(library=None)
    esp = write_grid_cube(tmp_path / "a_esp.cube", 0.1 * gauss(n=16, h=0.6))

    def run(kind, n, **look):
        path = strip_obj(tmp_path / "a_nci.obj", n) if kind == "surface" else write_grid_cube(tmp_path / "a_rho.cube", 0.1 * n * gauss(n=16, h=0.6))
        o = {"kind": kind, "path": path, "label": "x"}
        e = {"key": "s", "path": str(path), "as": kind, "label": "x", "primary": True, "output": o, **look}
        w._set_looks([e])  # as replace_earlier and show_plan do it when a job has finished
        if (key := w.key(o)) in w.scene.keys():
            assert w.scene.stale(key)
            w.display(o)
        w.show_plan([e])
        assert wait(lambda: not w._reads and key in w.scene.keys()) and not w._meshes
        return key
    for n in (8, 12, 16, 20):
        key = run("surface", n)
        assert w.scene.objs[key]["mesh"].n_cells == n and w.scene.layers(key)[0]["opacity"] == (None if n == 8 else 0.3)
        w.scene.edit(key, 0, opacity=0.3)
    for n in (3, 4, 5):  # the last run makes no ESP: the colours stay, as with a small file
        key = run("cube", n, **({"colour_by": str(esp)} if n < 5 else {}))
        l = w.scene.layers(key)[0]
        assert w.scene.objs[key]["grid"]["values"].max() == pytest.approx(0.0763 * n, rel=0.01)  # the new file
        assert (l["opacity"], l["colour_by"]) == (None if n == 3 else 0.4, str(esp))
        w.scene.edit(key, 0, opacity=0.4)


@needs_dll
def test_a_rerun_with_the_esp_too_colours_the_density(make):
    w = make()
    p = w.show_workflow("maps", example=True)
    assert wait(lambda: w.scene.structure is not None, 30000)
    p.set_option("res", 0.5)
    p.set_option("maps", ["rho"])
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    key = next(k for k in w.scene.keys() if k.endswith("_rho.cube"))
    assert w.scene.objs[key]["colour_by"] is None
    w.scene.edit(key, 0, opacity=0.4)
    p.set_option("maps", ["rho", "esp"])
    p.run_btn.click()
    assert finished(w, 2) and w.queue.jobs[1]["status"] == "done"
    l = w.scene.layers(key)[0]
    assert l["colour_by"].endswith("_esp.cube") and (l["iso"], l["opacity"]) == (0.002, 0.4) and f"{key}:+" in w.scene.bars


@needs_dll
def test_a_rerun_after_a_folder_switch_keeps_the_users_look(make, tmp_path):
    w = make()
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    gbw = Path(shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", a))
    w.open_folder(a, gbw)
    assert wait(lambda: w.scene.structure is not None, 30000)
    p = w.show_workflow("maps", carry={"inputs": {"wfn": str(gbw)}, "options": {}})
    p.set_option("res", 0.5)
    p.set_option("maps", ["rho", "esp"])
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    key = next(k for k in w.scene.keys() if k.endswith("_rho.cube"))
    w.scene.edit(key, 0, iso=0.01, opacity=0.4, clim=(-0.03, 0.03))
    w.open_folder(b)
    assert wait(lambda: not w.scene.keys(), 10000)
    w.open_folder(a)
    assert wait(lambda: key in w.scene.keys(), 30000)
    w._job_rerun(w.queue.jobs[0]).run_btn.click()
    assert finished(w, 2) and w.queue.jobs[1]["status"] == "done"
    l = w.scene.layers(key)[0]
    assert (l["iso"], l["opacity"], list(l["clim"])) == (0.01, 0.4, [-0.03, 0.03]) and l["colour_by"].endswith("_esp.cube")


def test_a_big_map_read_for_the_newer_result_is_shown_beside_an_overwritten_row(make, tmp_path):
    w = make(library=None)
    o = {"kind": "cube", "path": tmp_path / "t_rho.cube", "label": "Density"}
    w.tree.add_opened({**o, "overwritten": "Maps"}, False)
    assert w.tree.items_for(o["path"]) and not w.tree.items_for(o["path"], own=True)
    w._reads[str(o["path"])] = o
    drawn = []
    w.display = lambda x: drawn.append(x)
    w._loaded(o, None, None, w.switched)
    assert drawn == [o]


def test_a_map_of_a_dusk_job_run_again_takes_the_look_of_the_first(make, tmp_path):
    from test_viewer import gauss, write_grid_cube
    w = make(library=None)
    first, new = ({"kind": "cube", "path": write_grid_cube(tmp_path / n, gauss(n=16, h=0.6)), "label": "Density"} for n in ("w.owf_rho.cube", "w_rerun1.owf_rho.cube"))
    jobs = [{"id": i, "cwd": tmp_path, "title": "Maps", "status": "done", "outputs": [o]} for i, o in ((901, first), (902, new))]
    w.queue.jobs += jobs
    for j in jobs:
        w.meta[j["id"]] = {"workflow": "dusk", "part": "Maps"}
    key = w.display(first)
    w.scene.edit(key, 0, iso=0.02, opacity=0.4)
    w.replace_earlier(jobs[1], [new])
    w.auto_show([new])
    assert key not in w.scene.keys()
    l = w.scene.layers(w.keys[str(new["path"])])[0]
    assert (l["iso"], l["opacity"]) == (0.02, 0.4) and "_old" not in new
    w.queue.jobs.clear()


@needs_dll
def test_a_rerun_of_the_esp_surface_shows_the_new_surface(make):
    w = make()
    p = w.show_workflow("esp_surface", example=True)
    assert wait(lambda: w.scene.structure is not None, 30000)
    p.set_option("res", 0.5)
    drawn = []
    for n, iso in enumerate((0.002, 0.04), 1):
        p.set_option("iso", iso)
        assert not p.problems(), p.problems()
        p.run_btn.click()
        assert finished(w, n) and w.queue.jobs[-1]["status"] == "done"
        key = next(k for k in w.scene.keys() if k.endswith("_rho_esp.obj"))
        o = w.scene.objs[key]
        faces = sum(l.startswith("f ") for l in Path(o["path"]).read_text().splitlines())
        assert o["mesh"].n_cells == faces and o["has_values"]
        drawn.append(faces)
    assert drawn[0] != drawn[1]


def test_the_contacts_table_follows_the_view(make, tmp_path):
    w = make()
    open_cif(w, cif(tmp_path))
    sc = w.scene
    sc.set_hbonds(True)
    sc.set_crystal_view("cluster", wait=True)
    t, many = w.contacts_table(), len(sc.contacts)
    t.selectRow(0)
    sc.set_crystal_view("molecules", wait=True)
    assert t.rowCount() == len(sc.contacts) < many
    for i in range(t.rowCount()):
        t.selectRow(i)
        lab, names = sc.atom_labels(), t.item(i, 1).text()
        assert all(lab[k] in names for k in sc.selected_atoms()) and len(sc.selected_atoms()) == 3
    (tmp_path / "w.xyz").write_text("3\n\nO 0 0 0\nH 0.76 0.59 0\nH -0.76 0.59 0\n")
    w.load_structure(tmp_path / "w.xyz")
    assert wait(lambda: len(sc.structure.z) == 3) and w.results.indexOf(t) < 0  # nothing to list: closed


def test_what_a_cif_lacks_is_said_when_it_is_opened(make, tmp_path):
    w = make()
    path = cif(tmp_path)
    lines, out, skip = path.read_text(errors="replace").splitlines(), [], False
    for l in lines:  # without the loop of symmetry operations
        if l.strip() in ("_symmetry_equiv_pos_as_xyz", "_space_group_symop_operation_xyz"):
            out.pop() if out[-1].strip() == "loop_" else None
            skip = True
            continue
        skip = skip and l.strip() != "" and not l.startswith(("_", "loop_"))
        if not skip and "_symop_id" not in l and "_pos_site_id" not in l:
            out.append(l)
    path.write_text("\n".join(out))
    open_cif(w, path)
    assert len(w.scene.crystal.rot) == 1 and w.banner.isVisibleTo(w)
    assert "lists no symmetry operations, although its space group is" in w.banner.text.text() and "shown as P1" in w.scene.x_info.text()
    (tmp_path / "w.xyz").write_text("1\n\nO 0 0 0\n")
    w.load_structure(tmp_path / "w.xyz")
    assert wait(lambda: len(w.scene.structure.z) == 1) and not w.banner.isVisibleTo(w)  # it spoke of the CIF


def test_the_tree_names_no_input_the_task_does_not_use(make, tmp_path):
    w = make()
    (tmp_path / "m.salted").write_text("x")
    p = w.show_workflow("interaction_energy", example=True)
    p.set_input("salted_model", str(tmp_path / "m.salted"))  # as the example does where NoSpherA2's test model is
    names = lambda: [w.tree.inputs.child(i).text(0) for i in range(w.tree.inputs.childCount())]
    assert names() == ["crystal.job"]
    p = w.show_workflow("hirshfeld_surface", example=True)
    p.set_input("salted_model", str(tmp_path / "m.salted"))
    assert names() == ["asu.xyz", "pack.xyz"]
    p.set_option("esp_from", "salted")
    assert names() == ["asu.xyz", "pack.xyz", "m.salted"]
    p.set_option("esp_from", "file")
    assert names() == ["asu.xyz", "pack.xyz"]


@needs_dll
def test_a_critical_points_run_opens_its_table(make):
    w = make()
    p = w.show_workflow("basins", example=True)
    p.set_values({**p.values(), "analysis": "topology"})
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[0]["status"] == "done"
    assert w.results.count() == 1 and w.results.widget(0).tabText(0) == "Critical points"


def test_file_dialogs_start_in_the_open_folder(make, tmp_path):
    from nosgui.results import start_in
    w = make()
    w.open_folder(tmp_path)
    assert start_in(w.scene, "a.png") == str(Path(w.project) / "a.png")
    assert start_in(None, "a.png") == "a.png"


def test_marks_of_a_tables_rows_go(make, tmp_path):
    (tmp_path / "own.xyz").write_text(XYZ)
    w = make()
    w.load_structure(tmp_path / "own.xyz")
    assert wait(lambda: w.scene.structure is not None)
    from nosgui.views import CriticalPointsView
    t = CriticalPointsView([{"kind": "bond", "xyz": [0, 0, 0], "rho": 0.3, "laplacian": -1.0, "atoms": [0, 1]}])
    got = []
    t.atomsSelected.connect(got.append)
    t._picked([])
    assert got == [[]]
    w._marked = t
    w.scene.highlight_atoms([0, 1])
    w.scene.actions()["escape"].trigger()
    assert w.scene.halo == [] and w._marked is None
    w._marked = t
    w.scene.highlight_atoms([0, 1])
    w.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))  # Esc in the table itself
    assert w.scene.halo == [] and w._marked is None
    w._marked = t
    w.scene.highlight_atoms([0, 1])
    w.scene.select_atoms([0])
    w.scene.select_atoms([])  # a click into empty space
    assert w.scene.halo == []


def test_every_line_of_the_crystals_text_is_readable(make, tmp_path):
    w = make()
    w.show()
    w.side.setCurrentIndex(1)
    i = w.scene.x_info
    for p in (REPO / "tests/epoxide_gbw/epoxide.cif", SUCROSE):  # the second has another line: atoms drawn as cubes
        w.load_structure(shutil.copy(p, tmp_path))
        assert wait(lambda: w.shown_structure() and w.shown_structure().endswith(p.name) and w.scene.crystal is not None)
        assert wait(lambda: i.isVisible() and i.height() >= i.heightForWidth(i.width()), 5000)
    assert "\n" in i.text()


def test_the_background_tick_follows_undo_and_the_next_result_ends_the_card(make):
    w = make()
    w.a_bg.trigger()
    assert w.scene.bg == "dark" and w.a_bg.isChecked()
    w.scene.undo.undo()
    assert w.scene.bg == "light" and not w.a_bg.isChecked()
    w.scene.add_points("cp", [[0, 0, 0]], ["bond"], cps=[{"kind": "bond", "xyz": [0, 0, 0], "rho": 0.3, "laplacian": -1.0, "atoms": []}])
    for show in (w.auto_show, w.show_plan):
        w.scene.pick_point("cp", 0)
        assert w.scene._cp_pick
        show([])
        assert w.scene._cp_pick is None
