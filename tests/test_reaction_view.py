import os, shutil
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6 import QtCore, QtTest, QtWidgets

from nosgui import reaction as R
from nosgui.reaction_view import PathView, ScanView, number
from nosgui.views import view_for
from test_app import make, wait  # noqa: F401

DATA = Path(__file__).parent / "data/reaction"
EXAMPLE = Path(R.__file__).parent / "examples/reaction_path/vinylalcohol.path.json"


@pytest.fixture
def view():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = view_for({"kind": "reaction", "path": EXAMPLE})
    w.resize(640, 480)
    w.got = {n: [] for n in ("geometryRequested", "vectorsRequested", "animateRequested", "pathRequested", "outputRequested")}
    for n, got in w.got.items():
        getattr(w, n).connect(lambda *a, got=got: got.append(a))
    yield w
    w.deleteLater()


def row(w, k):
    return next(i for i, r in enumerate(w.table.visible_rows()) if r["ts"] == k)


def test_levels_routes_units_and_free_energies(view):
    assert isinstance(view, PathView) and [view.profile.name(x) for x in view.profile.levels] == ["M1", "TS5", "M2"]
    assert view.route.itemText(0) == "1: M1 → TS5 → M2, 74.1" and view.route.count() == 2
    view.route.setCurrentIndex(1)
    assert [view.profile.name(x) for x in view.profile.levels] == ["M1", "TS11", "M7", "TS10", "M2"]
    view.unit.setCurrentText("kJ/mol")
    assert view.profile.levels[1][2] == pytest.approx(310.1, abs=0.05) and view.route.currentIndex() == 1 and view.route.currentText().endswith(", 310.1")
    view.kind.setCurrentIndex(1)
    assert view.kind.currentText() == "ΔG" and view.profile.ylabel == "ΔG(298 K) / kJ/mol" and view.profile.levels[1][2] == pytest.approx(292, abs=1)
    assert "TS11 29" in view.profile.accessibleDescription()
    assert number(-0.01) == "0.0" and number(-12.84) == "−12.8"


def test_a_level_a_row_and_a_key_choose_the_same_structure(view):
    view.start()
    z, xyz, title = view.got["geometryRequested"][-1]
    assert title == "Minimum M1" and list(z) == list(view.d["z"]) and view.got["vectorsRequested"][-1] == (None, None, "")
    assert not view.mode.isEnabled() and not view.vibrations.isEnabled()
    view.profile.grab()  # the levels know their places once painted
    QtTest.QTest.mouseClick(view.profile, QtCore.Qt.LeftButton, pos=view.profile.hits[1][1].center().toPoint())
    assert view.got["geometryRequested"][-1][2] == "Transition state TS5" and view.table.selected()[0]["ts"] == 4
    assert np.allclose(view.got["vectorsRequested"][-1][0], view.d["transition_states"][4]["xyz"]) and view.mode.isEnabled() and view.vibrations.isEnabled()
    QtTest.QTest.keyClick(view.profile, QtCore.Qt.Key_Right)
    assert view.now == ("min", 1) and not view.table.selected()
    view.table.select_row(row(view, 10))  # not on this route: the one over it is shown
    assert view.now == ("ts", 10) and view.route.currentIndex() == 1 and view.profile.at == 1
    n = len(view.got["geometryRequested"])
    view.unit.setCurrentText("kJ/mol")  # another unit asks for nothing, and keeps the choice
    assert len(view.got["geometryRequested"]) == n and view.table.selected()[0]["ts"] == 10


def test_the_rows_left_out_come_with_show_all(view):
    assert len(view.table.visible_rows()) == 8 and view.every.text() == "Show all 11"
    view.every.click()
    assert len(view.table.visible_rows()) == 11
    texts = [view.table.model.data(view.table.model.index(i, 1)) for i in range(11)]
    assert "74.1" in texts and not any(t.startswith("-") for t in texts)


def test_buttons_ask_for_animations_and_the_vibrations(view):
    view.show_structure("ts", 4)
    view.mode.click()
    v, title = view.got["animateRequested"][-1]
    assert v.shape == (7, 3) and title == "TS5, -2537 cm⁻¹"
    view.vibrations.click()
    o = view.got["outputRequested"][-1][0]
    assert o["kind"] == "frequencies" and o["path"].name == "vinylalcohol.ts4.freq.molden" and o["label"] == "Vibrations of transition state TS5"
    view.play.click()
    path, _ = view.got["pathRequested"][-1]
    assert len(path) == 13 and np.allclose(view.got["geometryRequested"][-1][1], path[0])


def test_search_without_an_end_or_frequencies(view):
    w = PathView(DATA / "formamide_ts.path.json")
    assert w.kind.count() == 1 and w.play.isHidden() and [w.route.itemText(i) for i in range(3)][0] == "M1 → TS6 → M2, 16.4"
    w.show_structure("ts", 3)
    assert w.route.currentIndex() == 2 and not w.mode.isEnabled() and not w.vibrations.isEnabled()
    w.route.activated.emit(1)
    assert w.now == ("ts", 1)


def test_a_missing_free_energy_is_no_missing_barrier(view, tmp_path):
    import json
    d = json.loads(EXAMPLE.read_text())
    d["transition_states"][4]["free_energy"] = None
    (tmp_path / "x.path.json").write_text(json.dumps(d))
    w = PathView(tmp_path / "x.path.json")
    assert w.route.itemText(0) == "1: M1 → TS5 → M2, 74.1"
    w.kind.setCurrentIndex(1)
    assert w.route.itemText(0) == "1: M1 → TS5 → M2, ΔG not computed"
    d.update(task="ts", routes=[], selection=[], connected=False)
    (tmp_path / "x.path.json").write_text(json.dumps(d))
    w = PathView(tmp_path / "x.path.json")
    assert w.route.count() == 0 and not w.table.visible_rows() and not w.every.isHidden()
    w.every.click()
    w.show_structure("ts", 4)
    assert len(w.table.visible_rows()) == 11 and w.now == ("ts", 4)


def test_scan_shows_the_point_clicked(view):
    w, got = view_for({"kind": "scan", "path": DATA / "formamide.scan.json"}), []
    assert isinstance(w, ScanView) and w.plot.xlabel == "Dihedral O1–C2–N3–H5 / °"
    w.geometryRequested.connect(lambda *a: got.append(a))
    w.start()
    w.plot.clicked.emit(0, 8)
    assert [g[2] for g in got] == ["Point 1 of the scan", "Point 9 of the scan"] and w.plot.marks[0][2] == "18.7"
    w.unit.setCurrentText("kJ/mol")
    assert w.plot.marks[0][2] == "78.3" and w.plot.ylabel == "ΔE / kJ/mol"


def test_the_window_shows_the_structure_chosen_and_plays_the_path(make, tmp_path):  # noqa: F811
    w = make(library=None)
    folder = shutil.copytree(EXAMPLE.parent, tmp_path / "ex")
    w.open_path(folder / EXAMPLE.name)
    v = w.results.widget(w.results.currentIndex())
    assert isinstance(v, PathView) and np.allclose(w.scene.structure.xyz, v.d["minima"][0]["xyz"]) and v.now == ("min", 0)
    cam = w.scene.camera_state()
    v.show_structure("ts", 4)
    assert np.allclose(w.scene.structure.xyz, v.d["transition_states"][4]["xyz"]) and "Atomic dipole arrows" in w.scene.keys()
    assert np.allclose(w.scene.camera_state()["position"], cam["position"])
    v.show_structure("min", 1)
    assert "Atomic dipole arrows" not in w.scene.keys()
    v.play.click()
    dlg = w.scene.findChildren(QtWidgets.QDialog)[-1]
    assert dlg.kind.currentData() == "path" and dlg.kind.currentText() == "Reaction path, there and back"
    dlg.n.setValue(6)
    dlg.width_.setValue(120)
    assert dlg.save(tmp_path / "p.gif") and np.allclose(w.scene.structure.xyz, v.d["images"][0]["xyz"])
    dlg.close()
    v.show_structure("ts", 4)
    v.vibrations.click()  # the vibrations are those of the file's own coordinates
    from nosgui.results import read_freq_molden
    f = folder / "vinylalcohol.ts4.freq.molden"
    assert w.shown_structure() == str(f.resolve()) and np.allclose(w.scene.structure.xyz, read_freq_molden(f)["xyz"])
    f.write_text(f.read_text()[:900])  # still being written
    assert w.open_view({"kind": "frequencies", "path": f}) is None and f"Could not read {f.name}" in w.banner.text.text()


def test_a_picture_of_a_transition_state_opens_with_it(make, tmp_path):  # noqa: F811
    from nosgui import scene_export as X
    w = make(library=None)
    folder = shutil.copytree(EXAMPLE.parent, tmp_path / "ex")
    w.open_path(folder / EXAMPLE.name)
    v = w.results.widget(w.results.currentIndex())
    v.show_structure("ts", 4)
    X.save(w.scene, tmp_path / "ts5.png", size=(200, 150), embed=True)
    v.show_structure("min", 1)
    for win in (w, make(library=None, ini="other.ini")):  # over another structure of the file, and in a new window
        win.open_session_image(str(tmp_path / "ts5.png"))
        assert np.allclose(win.scene.structure.xyz, v.d["transition_states"][4]["xyz"]) and "Opened the session" in win.statusBar().currentMessage()


def test_maps_after_a_search_are_drawn_over_the_atoms_of_its_wavefunction(make, tmp_path, monkeypatch):  # noqa: F811
    from test_runner import FakeRunner
    from test_viewer import gauss, write_grid_cube
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    path, wfn = shutil.copy(EXAMPLE, tmp_path), Path(shutil.copy(DATA / "hcn_ts.owf.fchk", tmp_path))
    w._run_dusk([{"title": "DUSK", "cwd": tmp_path, "argv": ["-occ", "x.toml", "-out", "d.log"]},
                 {"title": "Maps", "cwd": tmp_path, "needs": wfn, "argv": ["-wfn", wfn.name, "-rho", "-out", "m.log"]}])
    q = w.queue
    os.utime(wfn)
    q.runner.job["outputs"] = [{"kind": "reaction", "path": Path(path), "label": ""}, {"kind": "wavefunction", "path": wfn, "label": ""}]
    q.runner.end(0)
    assert wait(lambda: q.current is not None and q.current["title"] == "Maps", 10000) and w.shown_structure() == str(Path(path).resolve())
    cube = write_grid_cube(tmp_path / "x_rho.cube", 0.3 * gauss(n=16, h=0.6))
    q.runner.job["outputs"] = [{"kind": "cube", "path": cube, "label": "Electron density"}]
    q.runner.end(0)
    assert wait(lambda: w.keys.get(str(cube)) in w.scene.keys(), 10000)
    assert w.shown_structure() == str(wfn.resolve()) == w.owner[w.keys[str(cube)]] and "made for" not in w.banner.text.text()


def test_a_finished_search_opens_its_profile_not_a_vibration(make, tmp_path):  # noqa: F811
    from nosgui.results import classify
    w = make(library=None)
    folder = shutil.copytree(EXAMPLE.parent, tmp_path / "ex")
    shutil.copy(folder / "vinylalcohol.ts4.freq.molden", folder / "vinylalcohol.min0.freq.molden")
    w.auto_show([classify(folder / n) for n in ("vinylalcohol.min0.freq.molden", EXAMPLE.name)])
    assert w.results.count() == 1 and isinstance(w.results.widget(0), PathView)


def test_atoms_of_a_scan_are_clicked_in_the_3d_view(make, tmp_path, monkeypatch):  # noqa: F811
    from nosgui import dusk
    monkeypatch.setattr(dusk, "can_run", lambda task: True)
    w = make(library=None)
    xyz = shutil.copy(Path(R.__file__).parent / "examples/alanine/alanine.xyz", tmp_path)
    w.load_structure(xyz)
    assert wait(lambda: w.scene.structure is not None, 10000)
    p = w.show_workflow("dusk")
    p.task.setCurrentIndex(p.task.findData("scan"))
    p.pick_btn.click()
    assert w.picking is p.picker and "Click atoms" in w.banner.text.text()
    for i in (2, 1, 0):
        w.scene.atomPicked.emit(i)
    lab = p.mol.labels
    assert p.atoms.text() == f"{lab[2]}, {lab[1]}, {lab[0]}" and sorted(w.scene.halo) == [0, 1, 2]
    p.atoms.setText(lab[4])  # typed: the marks follow
    assert w.scene.halo == [4]
    w.stop_pick()
    assert not p.pick_btn.isChecked() and w.picking is None
    w.scene.select_atoms([3, 4, 5])  # a part of what is shown: not written yet, its atoms counted anew
    w._dusk_use_view()
    p.atoms.clear()
    p.pick_btn.click()
    w.scene.atomPicked.emit(4)
    assert p.settings()["scan_atoms"] == "2" and w.scene.halo == [4]
