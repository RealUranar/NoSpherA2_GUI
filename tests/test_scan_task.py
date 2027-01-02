"""The task "Energy scan": what moves out of the atoms clicked (scan.py), its page (scan_panel.py), the barrier in words
(reaction.py) and a run through the window."""
import json, os, shutil, tomllib
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6 import QtWidgets

from nosgui import dusk, reaction as R, scan
from nosgui.cube import ANGSTROM
from nosgui.reaction_view import ScanView
from nosgui.scan_panel import EXAMPLES
from nosgui.scene_export import AnimationDialog
from nosgui.structure import Structure, load_structure
from test_app import finished, make, needs_dll, wait  # noqa: F401

DATA = Path(__file__).parent / "data/reaction"
BUNDLED = Path(scan.__file__).parent / "examples"
KNOWN = lambda *without: lambda key: key in dusk.toml_keys() and key not in without


def mol(name):
    return load_structure(BUNDLED / name)


def atoms(z, xyz):
    return Structure(np.array(z), np.array(xyz, float) * ANGSTROM)


HCN = atoms([1, 6, 7], [[0, 0, 0], [0, 0, 1.07], [0, 0, 2.22]])
ETHANE = atoms([6, 6] + [1] * 6, [[0, 0, 0], [0, 0, 1.53]] + [[1.03 * np.cos(a), 1.03 * np.sin(a), -0.39] for a in np.radians([0, 120, 240])]
               + [[1.03 * np.cos(a), 1.03 * np.sin(a), 1.92] for a in np.radians([60, 180, 300])])
BUTYNE = atoms([6] * 4 + [1] * 6, [[0, 0, z] for z in (0, 1.46, 2.67, 4.13)] + [[1.02 * np.cos(a), 1.02 * np.sin(a), z] for z in (-0.4, 4.53) for a in np.radians([0, 120, 240])])


def refusal(s, kind, clicked):
    with pytest.raises(ValueError) as e:
        scan.plan(s, kind, clicked)
    return str(e.value)


def test_a_turn_takes_the_heavy_outer_atoms_and_what_a_turn_repeats():
    p = scan.plan(mol("energy_scan/biphenyl.xyz"), "turn", [0, 6])
    assert p["atoms"] == [1, 0, 6, 7] and p["to"] - p["from"] == 180 and p["points"] == 13 and "Half a turn: after it" in p["text"]
    values = np.linspace(p["from"], p["to"], p["points"])
    assert {90, 180} <= set(values) and "C7 and all that hangs on it turn about the bond C1–C7" in p["text"]
    s = mol("alanine/alanine.xyz")
    assert scan.plan(s, "turn", [0, 2])["atoms"][0] == s.labels.index("N6")  # nitrogen before carbon before hydrogen
    p = scan.plan(ETHANE, "turn", [0, 1])
    assert p["to"] - p["from"] == 120 and p["points"] == 13 and "A turn by 120°" in p["text"]
    peroxide = atoms([8, 8, 1, 1], [[0, 0, 0], [1.45, 0, 0], [-0.2, 0.95, 0], [1.65, 0, 0.95]])
    p = scan.plan(peroxide, "turn", [0, 1])
    assert (p["from"], p["to"], p["points"]) == (90, 450, 25) and "A full turn." in p["text"]


def test_what_cannot_move_is_refused_in_one_sentence():
    s = mol("energy_scan/biphenyl.xyz")
    assert "part of a ring" in refusal(s, "turn", [0, 1]) and "not bonded" in refusal(s, "turn", [0, 8]) and "not bonded" in refusal(s, "stretch", [0, 8])
    assert "no other neighbour" in refusal(s, "turn", [1, 12]) and "in line with the bond" in refusal(BUTYNE, "turn", [1, 2])
    assert "lie in a line" in refusal(HCN, "bend", [0, 1, 2]) and "do not hang together" in refusal(s, "bend", [0, 2, 8])
    assert "C1 has 4 neighbours" in refusal(ETHANE, "invert", [0]) and "H13 has 1 neighbour:" in refusal(s, "invert", [12])


def test_unrelaxed_is_refused_where_atoms_would_stay_behind(tmp_path, monkeypatch):
    s = mol("energy_scan/biphenyl.xyz")
    assert scan.moves_whole(s, [1, 0, 6, 7]) and scan.moves_whole(s, [0, 6]) and not scan.moves_whole(s, [0, 1]) and not scan.moves_whole(s, [0, 1, 2, 3])
    nh3, amine = mol("energy_scan/ammonia.xyz"), atoms([7, 1, 1, 6, 1, 1, 1], [[0, 0, 0], [0.94, 0, 0.38], [-0.47, 0.81, 0.38], [-0.7, -1.2, 0.4],
                                                                             [-0.1, -2.1, 0.3], [-1.6, -1.3, -0.2], [-1, -1.1, 1.4]])
    assert scan.moves_whole(nh3, scan.plan(nh3, "invert", [0])["atoms"]) and not scan.moves_whole(amine, scan.plan(amine, "invert", [0])["atoms"])
    assert scan.moves_whole(amine, [1, 0, 3, 4]) and scan.moves_whole(amine, [1, 0, 3])
    dimer = atoms([8, 1, 1, 8, 1, 1], [[0, 0, 0], [0.96, 0, 0], [-0.24, 0.93, 0], [2.9, 0, 0], [3.2, 0.5, 0.76], [3.2, 0.5, -0.76]])
    assert scan.moves_whole(dimer, [1, 3]) and not scan.moves_whole(dimer, [0, 3])
    monkeypatch.setattr(dusk, "library_reads", KNOWN())
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    p = dusk.DuskPanel()
    p.set_xyz(tmp_path / "amine.xyz", amine)
    p.task.setCurrentIndex(p.task.findData("scan"))
    p.set_scan_atoms(scan.plan(amine, "invert", [0])["atoms"])
    assert dusk.NOT_RIGID not in p.problems()
    p.rigid.setChecked(True)
    assert dusk.NOT_RIGID in p.problems()
    p.set_xyz(tmp_path / "biphenyl.xyz", s)
    p.set_scan_atoms([6, 0, 1])  # an angle at the ring: the other order moves the substituent, not the ring
    assert dusk.NOT_RIGID not in p.problems() and p.settings()["scan_atoms"] == "2,1,7"
    p.relaxed.setChecked(True)
    assert p.settings()["scan_atoms"] == "7,1,2"


def test_an_inversion_goes_through_the_plane_to_the_mirror_image():
    s = mol("energy_scan/ammonia.xyz")
    p = scan.plan(s, "invert", [0])
    assert p["atoms"][1] == 0 and sorted(p["atoms"]) == [0, 1, 2, 3] and p["from"] + p["to"] == pytest.approx(360) and p["points"] == 13
    values = np.linspace(p["from"], p["to"], 13)
    assert values[6] == 180 and values[1] == pytest.approx(scan.geometry(s.xyz, p["atoms"]) % 360, abs=0.5)  # the present shape is a point
    flat = atoms([7, 1, 1, 1], [[0, 0, 0]] + [[np.cos(a), np.sin(a), 0] for a in np.radians([0, 120, 240])])
    p = scan.plan(flat, "invert", [0])
    assert (p["from"], p["to"], p["points"]) == (140, 220, 9) and "flat already" in p["text"]


def test_stretch_and_bend_start_around_the_present_shape():
    s = mol("energy_scan/ammonia.xyz")
    p, now = scan.plan(s, "stretch", [0, 1]), scan.geometry(s.xyz, [0, 1])
    assert p["from"] == pytest.approx(now - 0.2, abs=1e-3) and p["to"] == pytest.approx(now + 0.8, abs=1e-3) and p["points"] == 11
    p = scan.plan(s, "bend", [1, 2, 0])  # in whatever order they were clicked
    assert p["atoms"][1] == 0 and p["to"] - p["from"] == pytest.approx(60)


@pytest.mark.parametrize("name, kind, clicked", [("biphenyl", "turn", [0, 6]), ("biphenyl", "stretch", [0, 6]), ("ammonia", "bend", [1, 0, 2]), ("ammonia", "invert", [0])])
def test_the_preview_moves_what_the_scan_moves(name, kind, clicked):
    s = mol(f"energy_scan/{name}.xyz")
    p = scan.plan(s, kind, clicked)
    values = np.linspace(p["from"], p["to"], p["points"])
    xs = scan.frames(s, p["atoms"], values)
    off = [(scan.geometry(x, p["atoms"]) - v + 180) % 360 - 180 for x, v in zip(xs, values)]
    assert len(xs) == p["points"] and np.abs(off).max() < (5 if kind == "invert" else 1e-6)
    bonded = [sorted(map(sorted, scan.bonds(Structure(s.z, x)).tolist())) for x in xs[1:4]]
    assert bonded[0] == bonded[1] == bonded[2] == sorted(map(sorted, scan.bonds(s).tolist()))
    assert scan.frames(s, [1, 2, 3, 4], [0, 10]) == [] if name == "biphenyl" else True  # a ring: all else has to follow


# -- the barrier in words
def stored(tmp_path, values, energies, scan_atoms, s, **more):
    """A .scan.json with energies in kcal/mol above the lowest."""
    f = tmp_path / "x.scan.json"
    f.write_text(json.dumps({"format": "dusk-scan-1", "atoms": s.symbols, "scan_atoms": scan_atoms, "unit": "degree", "values": [float(v) for v in values],
                             "energies": [-40 + e / R.KCAL for e in energies], "converged": [True] * len(energies),
                             "geometries": [(s.xyz / ANGSTROM).tolist()] * len(energies), **more}))
    return R.read_scan(f)


def test_the_barrier_in_words(tmp_path):
    s = mol("energy_scan/ammonia.xyz")
    d = stored(tmp_path, [100, 120, 140, 160, 180, 200, 220, 240, 260], [2, 0, 2.5, 4.8, 5.8, 4.8, 2.5, 0, 2], [3, 0, 1, 2], s)
    assert "The highest point is 5.8 kcal/mol (24.3 kJ/mol) above the lowest, at 180°." in R.scan_summary(d)
    assert R.turning_points(d) == ([4], [1, 7]) and not R.scan_doubts(d) and "barriers" not in R.scan_summary(d)
    b = mol("energy_scan/biphenyl.xyz")
    turn = np.arange(45, 226, 15)
    d = stored(tmp_path, turn, [0, 0.5, 1.2, 1.5, 1.2, 0.5, 0, 1, 2, 3, 2, 1, 0], [1, 0, 6, 7], b)
    assert "There are 2 barriers, counted from the lowest point: 3.0 kcal/mol (12.6 kJ/mol) at 180°, 1.5 kcal/mol (6.3 kJ/mol) at 90°." in R.scan_summary(d)
    assert R.turning_points(d) == ([3, 9], [0, 6]) and R.closed(d)  # the last point is the first again
    d = stored(tmp_path, turn, [0, 0.5, 1.2, 1.5, 1.2, 0.5, 0, 1, 2, 3, 2, 1, 0.9], [1, 0, 6, 7], b)
    assert "The first and the last point should be the same but differ by 0.9 kcal/mol" in R.scan_summary(d)
    d = stored(tmp_path, [100, 120, 140], [3, 1, 0], [3, 0, 1, 2], s, converged=[True, False, True])
    assert "an end of the scan" in R.scan_summary(d) and R.scan_summary(d).endswith("1 point not converged.")


def test_a_jump_is_told_from_a_steep_way(tmp_path):
    d = R.read_scan(DATA / "formamide.scan.json")  # its NH2 falls over after 120 degrees
    assert R.jumps(d) == [8] and "Between 120 and 135° the energy jumps by 16.0 kcal/mol" in R.scan_summary(d)
    s, r, k = HCN, np.arange(0.9, 2.0, 0.1), 1.9
    morse = lambda r: 100 * (1 - np.exp(-k * (r - 1.07))) ** 2
    d = stored(tmp_path, r, morse(r), [0, 1], s, unit="angstrom",
               forces=(2 * 100 * k * np.exp(-k * (r - 1.07)) * (1 - np.exp(-k * (r - 1.07))) / R.KCAL / ANGSTROM).tolist())
    assert R.jumps(d) == []


# -- the page
@pytest.fixture
def page(tmp_path, monkeypatch):
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(dusk, "library_reads", KNOWN("scan_relax"))
    shutil.copytree(BUNDLED / "energy_scan", tmp_path / "e")
    p = dusk.DuskPanel()
    p.set_guided(True)
    p.set_xyz(tmp_path / "e/ammonia.xyz")
    yield p
    p.deleteLater()


def written(p):
    assert p.problems() == [], p.problems()
    return tomllib.loads(p.jobs(write=False)[0]["toml"])["scf"]


@pytest.mark.parametrize("name, kind, clicked, want", [
    ("ammonia", "invert", [0], ("4,1,2,3", 100.2, 259.8, 13)), ("ammonia", "stretch", [0, 1], ("1,2", 0.814, 1.814, 11)),
    ("ammonia", "bend", [1, 0, 2], ("2,1,3", 76.6, 136.6, 13)), ("biphenyl", "turn", [0, 6], ("2,1,7,8", 30.0, 210.0, 13))])
def test_every_motion_writes_its_input_relaxed_and_unrelaxed(page, monkeypatch, name, kind, clicked, want):
    page.set_xyz(page.xyz.with_name(f"{name}.xyz"))
    page.guide.choose(kind)
    assert not page.run_btn.isEnabled() and page.problem.text().startswith("Click ")
    for i in clicked:
        page.picker.add_picked_atom(i)
    s = written(page)
    assert s["task"] == "scan" and (s["scan_atoms"], s["scan_from"], s["scan_to"], s["scan_points"]) == want and "scan_relax" not in s
    assert s["df-basis"] == "def2-universal-jkfit" and page.run_btn.isEnabled() and page.picker.picked_atoms() == [int(x) - 1 for x in want[0].split(",")]
    assert not page.rigid.isEnabled() and page.no_rigid.isVisibleTo(page) and "needs a newer build" in page.no_rigid.text()
    page.rigid.setChecked(True)  # from an input file: refused, not quietly run relaxed
    assert dusk.NO_RIGID in page.problems()
    monkeypatch.setattr(dusk, "library_reads", KNOWN())
    page._changed()
    s = written(page)
    assert s["scan_relax"] is False and page.rigid.isEnabled() and not page.no_rigid.isVisibleTo(page) and "nothing else changed" in page.produce.text()


def test_clicks_begin_a_new_motion_and_a_refusal_stands_in_the_step(page):
    page.set_xyz(page.xyz.with_name("biphenyl.xyz"))
    g = page.guide
    g.choose("turn")
    g.click(0)
    assert "(1 of 2 chosen)" in page.problems()[0]
    g.click(1)
    assert "part of a ring" in g.wrong.text() and not g.text.isVisibleTo(page) and "part of a ring" in page.problems()[0] and not page.atoms.text() and not g.preview.isVisibleTo(page)
    g.click(0)
    g.click(6)
    assert page.problems() == [] and page.atoms.text() == "C2, C1, C7, C8" and g.preview.isVisibleTo(page) and not page.atoms.isVisibleTo(page)
    got = []
    page.previewRequested.connect(got.append)
    g.preview.click()
    assert len(got) == 1 and len(got[0]) == 13 and got[0][0].shape == (22, 3)
    g.choose("other")
    assert page.atoms.isVisibleTo(page) and "Choose the atoms" in page.problems()[0]
    page.atoms.setText("C1, C7")
    assert written(page)["scan_atoms"] == "1,7"
    page.method.set_key("ccsd")
    assert any("needs Hartree-Fock or DFT" in x for x in page.problems())


def test_the_page_of_dusk_comes_back_as_it_was(page):
    rows = lambda: [page.sections["task"].layout().getWidgetPosition(w)[0] for w in page.reaction_rows["scan"]]
    page.guide.choose("invert", [0])
    assert rows() == [-1] * 5 and [h.layout().itemAt(1).widget().text() for h, _ in page.steps] == ["Molecule", "How", "Run", "Result"]
    page.guide.more.click()  # all settings of DUSK for this scan
    at = rows()
    assert not page.guided and min(at) > 0 and at == sorted(at) and page.settings()["task"] == "scan" and page.relax_row.isVisibleTo(page) and page.atoms.isVisibleTo(page)
    assert page.title.text().startswith("Run a quantum") and [h.layout().itemAt(0).widget().text() for h, _ in page.steps] == ["1", "2", "3", "4"]
    page.set_guided(True)
    assert page.guide.kind == "invert" and page.problems() == []
    page.guide.leave()
    assert rows() == at
    page.atoms.setText("N1, H2")  # another scan, set up here
    page.set_guided(True)
    assert page.guide.kind == "other" and written(page)["scan_atoms"] == "1,2"
    fresh = dusk.DuskPanel()
    fresh.set_guided(True)
    fresh.guide.leave()
    fresh.set_xyz(page.xyz)
    assert "task" not in fresh.settings() and "df-basis" not in fresh.settings() and [
        w.isVisibleTo(fresh) for w in (fresh.after, fresh.do_ff, fresh.details, fresh.sections["env"])] == [True] * 4


# -- through the window
@needs_dll
def test_ammonia_turns_over_in_the_window_and_leads_to_its_transition_state(make, tmp_path):  # noqa: F811
    if not dusk.can_run("scan"):
        pytest.skip("this library has no scans")
    w = make()
    w.start.exampleChosen.emit("scan")
    p = w.dusk
    assert p.guided and p.guide.kind == "invert" and p.problems() == [], p.problems()
    assert w.scene.structure is not None and len(w.scene.structure.z) == 4
    p.preset_group.button(0).click()  # Quick look: HF/def2-SVP
    p.guide.choose("invert", pick=True)
    assert w.picking is p.picker and "the atom in the middle" in w.banner.text.text()
    w.scene.atomPicked.emit(0)
    assert sorted(w.scene.halo) == [0, 1, 2, 3]
    assert "13 points" in p.estimate.text() and "seconds" in p.estimate.text()
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[-1]["status"] == "done" and not w.picking
    d = R.read_scan(tmp_path / "data/examples/energy_scan/ammonia.scan.json")
    e = np.array(d["energies"])
    assert d["values"][6] == 180 and 5 < (e[6] - e.min()) * R.KCAL < 7 and all(d["converged"])
    assert "above the lowest, at 180°" in p.banner.text() and p.banner.property("kind") == "success"
    view = w.findChild(ScanView)
    assert len(view.plot.marks) >= 2 and w.meta[w.queue.jobs[-1]["id"]]["workflow"] == "scan"
    b = next(b for b in p.findChildren(QtWidgets.QPushButton, "nextButton") if "transition state" in b.toolTip())
    b.click()
    assert finished(w, 2) and w.queue.jobs[-1]["status"] == "done", w.log.toPlainText()[-2000:]
    ts = R.read_path(tmp_path / "data/examples/energy_scan/ammonia_ts.path.json")["transition_states"]
    assert len(ts) == 1 and ts[0]["imaginary"] == 1 and "1 transition state" in p.banner.text()


def test_the_card_the_bond_clicked_and_the_way_back(make):  # noqa: F811
    w = make(None)
    card = next(c for c in w.start.cards if c.wf["id"] == "scan")
    assert card.example is not None and card.matches("rotation barrier")
    p = w.show_workflow("scan", example=True)
    p.exampleRequested.emit("biphenyl.xyz")
    assert p.xyz.name == "biphenyl.xyz" and p.guide.clicked == EXAMPLES["biphenyl.xyz"][1] and len(w.scene.structure.z) == 22
    p.guide.choose("turn", pick=True)
    x = np.asarray(w.scene.structure.xyz)
    assert w.scene.bond_wanted() and sorted(w.scene._bond_at((x[0] + x[6]) / 2)) == [0, 6] and w.scene._bond_at(x[0] + 20) is None
    w.scene.bondPicked.emit(0, 6)
    assert p.scan_atoms()[0] == [1, 0, 6, 7] and sorted(w.scene.halo) == [0, 1, 6, 7]
    p.guide.preview.click()
    film = w.scene.findChild(AnimationDialog)
    assert film.kind.currentText() == "This motion, there and back" and len(film._frames) == film.n.value()
    film.close()
    p.guide.choose("invert", pick=True)
    assert not w.scene.bond_wanted()
    assert w.show_workflow("dusk") is p and not p.guided and p.task.currentData() == "energy"


def test_an_unrelaxed_scan_runs_in_the_window(make, tmp_path):  # noqa: F811
    if not dusk.library_reads("scan_relax"):
        pytest.skip("this library has no unrelaxed scans")
    w = make()
    w.start.exampleChosen.emit("scan")
    p = w.dusk
    p.preset_group.button(0).click()  # HF/def2-SVP
    p.rigid.setChecked(True)
    assert p.problems() == []
    p.run_btn.click()
    assert finished(w) and w.queue.jobs[-1]["status"] == "done"
    d = R.read_scan(tmp_path / "data/examples/energy_scan/ammonia.scan.json")
    e = np.array(d["energies"])
    assert 6 < (e[6] - e.min()) * R.KCAL < 8  # relaxed: 5.9
    x = [np.asarray(g, float).reshape(-1, 3) for g in d["geometries"]]
    nh = np.array([[np.linalg.norm(g[i] - g[0]) for i in (1, 2, 3)] for g in x])
    assert np.ptp(nh, axis=0).max() < 1e-4  # the bonds keep their lengths
