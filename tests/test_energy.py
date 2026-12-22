"""Energy densities (G, V, H, LOL maps; G, V, H, |V|/G, H/rho and the Espinosa energy at critical points) and energy
frameworks (pair energies as JSON, cylinders between molecules). The fixtures in data/energy are real output of the
task examples: -topology epoxide.gbw, and -ri_fit combo_basis_fit -interaction_energies crystal.job (epoxide_pairs)."""
import json, os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtWidgets
from test_app import finished, make, wait  # noqa: F401 (make is a fixture)
from test_worker import DLL, run_worker
from nosgui import results as R, views, workflow as W
from nosgui.cube import ANGSTROM, read_cube
from nosgui.scene_framework import COMPONENTS, RADIUS, REPULSIVE
from nosgui.viewer import SceneView, cp_card, preset

pv.OFF_SCREEN = True
DATA = Path(__file__).parent / "data"
E = DATA / "energy"
needs_dll = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
DEFS = {i: W.validate(json.loads((W.WORKFLOWS / f"{i}.json").read_text(encoding="utf-8")), f"{i}.json")
        for i in ("maps", "interaction_energy", "basins")}


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def scene():
    v = SceneView()
    v.resize(500, 400)
    yield v
    v.close()


def regions(mesh):
    return len(np.unique(mesh.connectivity()["RegionId"]))


# ---- critical points ---------------------------------------------------------------------------------------------
def test_topology_json_of_the_new_build_has_the_energy_densities():
    cps = R.read_topology_json(E / "epoxide.topology.json")
    assert [c["kind"] for c in cps] == ["nuclear"] * 7 + ["bond"] * 7 + ["ring"]
    assert cps[0]["atoms"] == [0] and cps[0]["non_nuclear"] is False and R.json_labels(E / "epoxide.topology.json")[4] == "C5"
    b = cps[7]  # the C2-O1 bond point
    assert b["nearest_atoms"] == [0, 1] and b["near"] == 1 and b["ellipticity"] == pytest.approx(0.65744402)
    m = b["more"]
    assert m["G"] == pytest.approx(0.21497077) and m["V"] == pytest.approx(-0.50927824)
    assert m["H"] == pytest.approx(m["G"] + m["V"]) and m["V_over_G"] == pytest.approx(-m["V"] / m["G"])
    assert m["H_over_rho"] == pytest.approx(m["H"] / b["rho"])
    assert m["E_espinosa_hartree"] == pytest.approx(m["V"] / 2) and m["E_espinosa_kJ_mol"] == pytest.approx(-668.5549, abs=1e-3)
    assert "E_espinosa_hartree" not in cps[14]["more"] and cps[14]["more"]["H"] == pytest.approx(-0.12533, abs=1e-5)  # the ring point
    # the log of the same run: the second table, to its printed digits
    log = R.parse_critical_points((E / "topology.log").read_text())
    assert len(log) == 15 and log[7]["rho"] == pytest.approx(0.24624)
    for c, l in zip(cps, log):
        assert set(l["more"]) == {k for k in R.CP_ENERGY if k in c["more"]}
        assert all(l["more"][k] == pytest.approx(c["more"][k], rel=2e-4) for k in l["more"])
    # the format with a version line, and a log, of before: read as they were, no energy densities
    old = R.read_topology_json(DATA / "json/epoxide.topology.json")
    assert len(old) == 15 and "G" not in old[7]["more"]
    assert all("more" not in c for c in R.parse_critical_points((DATA / "json/topology.log").read_text()))


def test_critical_point_table_and_card_show_them():
    cps = R.read_topology_json(E / "epoxide.topology.json")
    v = views.CriticalPointsView(cps, R.json_labels(E / "epoxide.topology.json"))
    heads = v.table.headings()
    assert heads[-6:] == ["Kinetic G / Eh/bohr³", "Potential V / Eh/bohr³", "Total H / Eh/bohr³", "|V|/G", "H/ρ / Eh/e",
                          "Bond energy estimate / kJ/mol"]
    tips = [v.table.model.headerData(c, views.Qt.Horizontal, views.Qt.ToolTipRole) for c in range(len(heads))][-6:]
    assert all(tips) and "covalent" in tips[2] and "Espinosa" in tips[5]
    bond = [r for r in v.table.visible_rows() if r["kind"] == "bond"][0]
    assert bond["H"] < 0 and bond["V_over_G"] > 2 and bond["E_espinosa_kJ_mol"] == pytest.approx(bond["V"] / 2 * views.HARTREE["kJ/mol"], rel=1e-6)
    assert all(r.get("E_espinosa_kJ_mol") is None for r in v.table.visible_rows() if r["kind"] != "bond")
    old = views.CriticalPointsView(R.read_topology_json(DATA / "json/epoxide.topology.json"))
    assert not {"|V|/G", "Total H / Eh/bohr³"} & set(old.table.headings())  # nothing to show: no empty columns
    gv = views.CriticalPointsView([{**cps[7], "more": {"G": 0.2, "V": -0.5}}])  # a file with G and V only: H from them
    assert gv.table.visible_rows()[0]["H"] == pytest.approx(-0.3)
    card = cp_card(cps[7], lambda i: f"X{i + 1}").splitlines()
    assert "H = G + V -0.29431 hartree/bohr³" in card and "|V|/G 2.3691" in card and "H/ρ -1.1952 hartree per electron" in card
    assert "Bond energy estimate E = V/2 -0.25464 hartree (-668.6 kJ/mol)" in card
    assert sum(l.startswith("H ") or l.startswith("H =") for l in card) == 1  # H once, not again as "every other value"
    assert not any("Bond energy" in l for l in cp_card(cps[14]).splitlines())
    assert "G kinetic" not in cp_card(R.read_topology_json(DATA / "json/epoxide.topology.json")[7])


def test_the_log_finds_the_json_the_new_build_names(tmp_path):
    shutil.copy(E / "topology.log", tmp_path / "NoSpherA2.log")
    shutil.copy(E / "epoxide.topology.json", tmp_path)
    assert "Wrote epoxide.topology.json" in (tmp_path / "NoSpherA2.log").read_text()
    cps, src = R.critical_points_for(tmp_path / "NoSpherA2.log")
    assert src.name == "epoxide.topology.json" and "hessian" in cps[7] and cps[7]["more"]["G"] == pytest.approx(0.21497077)
    (tmp_path / "epoxide.topology.json").write_text('{"critical_points": [{"type": "bond"}]}')  # broken: the log's table
    cps, src = R.critical_points_for(tmp_path / "NoSpherA2.log")
    assert src.name == "NoSpherA2.log" and cps[7]["more"]["G"] == pytest.approx(0.21497)


# ---- the four maps -------------------------------------------------------------------------------------------------
def test_new_maps_are_declared_named_and_drawn_with_their_own_values(tmp_path):
    d = DEFS["maps"]
    new = ["ked", "ped", "ted", "lol"]
    items = {i["value"]: i for o in d["options"] if o["key"] == "maps" for i in o["items"]}
    assert all(items[k]["needs"] == "orbitals" and items[k]["flags"] == {f"-{k}": ""} and items[k]["help"] for k in new)
    assert "covalent" in items["ted"]["help"] and "0.5" in items["lol"]["help"]
    st = {"wfn": str(tmp_path / "e.gbw"), "maps": new, "format": "cube", "mo": []}
    outs = [{"kind": "cube", "path": tmp_path / f"e_{k}.cube"} for k in new]
    plan = {Path(e["path"]).name: e for e in W.display_plan_for(d, st, outs)}
    assert {n: (e["as"], e["iso"]) for n, e in plan.items()} == {
        "e_ked.cube": ("isosurface", 0.1), "e_ped.cube": ("isosurface", 0.3), "e_ted.cube": ("isosurface", 0.1),
        "e_lol.cube": ("isosurface", 0.55)}
    assert [preset(f"mol_{k}.cube")[:2] for k in new] == [("ked", 0.1), ("ped", 0.3), ("ted", 0.1), ("lol", 0.55)]
    assert preset("salted_rho.cube")[0] == "rho" and preset("fitted.cube")[0] == "other"  # "ted" inside a word is not H
    assert [R.classify(f"mol_{k}.cube")["label"] for k in new] == [
        "Kinetic energy density G", "Potential energy density V", "Total energy density H", "LOL (localised orbital locator)"]


@needs_dll
def test_energy_density_maps_run_through_the_library_and_are_drawn(tmp_path, scene):
    shutil.copytree(W.EXAMPLES / "epoxide", tmp_path / "epoxide")
    p = W.WorkflowPanel(DEFS["maps"])
    p.load_example(tmp_path)
    p.set_option("maps", ["rho", "ked", "ped", "ted", "lol"])
    assert p.problems() == [] and {"-ked", "-ped", "-ted", "-lol"} <= set(p.argv())
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr + (p.cwd() / "NoSpherA2.log").read_text(errors="replace")[-2000:]
    made = {W.output_name(o, p.wf, p.state()) for o in W.expected_outputs(p.wf, p.state())}
    assert made == {f"epoxide_{k}.cube" for k in ("rho", "ked", "ped", "ted", "lol")}
    assert all((p.cwd() / n).is_file() for n in made)
    v = {k: read_cube(p.cwd() / f"epoxide_{k}.cube").values for k in ("rho", "ked", "ped", "ted", "lol")}
    assert v["ked"].min() >= 0 and v["ped"].max() <= 0 and 0 <= v["lol"].min() and v["lol"].max() < 1
    assert np.allclose(v["ted"], v["ked"] + v["ped"], rtol=1e-4, atol=1e-5)  # H = G + V, to the cube's digits
    plan = W.display_plan_for(p.wf, p.state(), [R.classify(p.cwd() / n) for n in sorted(made)])
    assert [Path(e["path"]).name for e in plan if e["primary"]] == ["epoxide_rho.cube"] and len(plan) == 5
    for e in plan:
        if e["primary"]:
            continue
        key = Path(e["path"]).name
        scene.add_cube(key, e["path"], iso=e["iso"], pm=e.get("both_signs", False))
        o = scene.objs[key]
        drawn = {a.rsplit(":", 1)[-1]: scene.pl.actors[a].mapper.dataset.n_points for a in o["actors"] if a in scene.pl.actors}
        assert drawn and all(n > 0 for n in drawn.values()), key  # a surface at the default isovalue, not an empty view
        assert ("-" in drawn) == (key in ("epoxide_ped.cube", "epoxide_ted.cube")), key  # V and H show their negative side


# ---- pair energies as JSON ---------------------------------------------------------------------------------------
def test_pair_energies_json_agrees_with_the_table():
    d, t = R.read_pair_energies(E / "interaction_energies.json"), R.read_interaction_energies(E / "interaction_energies.txt")
    assert len(d["pairs"]) == 9 and d["energies"] == t["energies"] == ["E_elst", "E_pol", "E_disp", "E_rep", "E_xc", "E_total"]
    for a, b in zip(d["pairs"], t["pairs"]):
        assert (a["A"], a["B"], a["symop"], a["n"]) == (b["A"], b["B"], b["symop"], b["n"])
        assert a["R"] == pytest.approx(b["R"], abs=6e-5) and np.allclose(a["a"], b["a"], atol=6e-5) and np.allclose(a["b"], b["b"], atol=6e-5)
        assert all(a[k] == pytest.approx(b[k], abs=6e-4) for k in d["energies"])
        assert sum(a[k] for k in d["energies"][:-1]) == pytest.approx(a["E_total"], abs=1e-9)
    assert [p["weight"] for p in d["pairs"]] == [1, 1, 2, 2, 2, 2, 2, 1, 1]  # 14 neighbours touch the molecule
    v = views.InteractionView(d)
    assert "Neighbours" in v.table.headings() and "Neighbours" not in views.InteractionView(t).table.headings()
    p = d["pairs"][0]
    assert p["symop"] == "-x,-y+2,-z" and p["E_total"] == pytest.approx(-17.31245015) and p["a"][1] == pytest.approx(7.53571623)
    assert d["lattice"]["R"] == 12.0 and d["lattice"]["pairs"] == 72 and d["lattice"]["E_total"] == pytest.approx(-43.5603711)
    assert d["lattice"]["E_total+dE_dip"] == pytest.approx(t["lattice"]["E_total+dE_dip"], abs=6e-4)
    assert d["model"]["d4"] == "pbe" and set(d["model"]["scale"].values()) == {1.0}


def test_pair_energies_are_taken_from_the_json_beside_the_table(tmp_path):
    for n in ("interaction_energies.txt", "interaction_energies.json"):
        shutil.copy(E / n, tmp_path)
    txt = tmp_path / "interaction_energies.txt"
    assert R.pair_energies_for(txt)["pairs"][0]["E_total"] == pytest.approx(-17.31245015)  # full precision: the JSON
    assert R.classify(tmp_path / "interaction_energies.json")["kind"] == R.classify(tmp_path / "x.pairs.json")["kind"] == "interaction"
    assert isinstance(views.view_for(R.classify(tmp_path / "interaction_energies.json")), views.InteractionView)
    (tmp_path / "interaction_energies.json").write_text('{"pairs": [{"A": 0}]}')
    with pytest.raises(ValueError, match="without centroids"):
        R.read_pair_energies(tmp_path / "interaction_energies.json")
    assert R.pair_energies_for(txt)["pairs"][0]["E_total"] == -17.312  # unreadable: the table
    (tmp_path / "interaction_energies.json").write_text("{}")
    with pytest.raises(ValueError, match="no pair energies"):
        R.read_pair_energies(tmp_path / "interaction_energies.json")
    os.remove(tmp_path / "interaction_energies.json")
    assert R.pair_energies_for(txt)["pairs"][0]["E_total"] == -17.312
    # a table that is itself called .json has its pairs in <stem>.pairs.json
    shutil.copy(txt, tmp_path / "x.json")
    shutil.copy(E / "interaction_energies.json", tmp_path / "x.pairs.json")
    assert len(R.pair_energies_for(tmp_path / "x.json")["pairs"]) == len(R.pair_energies_for(tmp_path / "x.pairs.json")["pairs"]) == 9


def test_the_task_declares_the_json():
    d = DEFS["interaction_energy"]
    st = {"mode": "crystal", "job": "crystal.job"}
    assert [W.output_name(o, d, st) for o in W.expected_outputs(d, st)] == ["interaction_energies.txt", "interaction_energies.json"]
    plan = W.display_plan_for(d, st, [R.classify(E / "interaction_energies.txt"), R.classify(E / "interaction_energies.json")])
    assert [Path(e["path"]).name for e in plan if e["as"] == "table"] == ["interaction_energies.txt"]  # one table, not two


@needs_dll
def test_the_crystal_example_writes_the_json_the_fixture_was_made_from(tmp_path):
    shutil.copytree(W.EXAMPLES / "epoxide_pairs", tmp_path / "epoxide_pairs")
    p = W.WorkflowPanel(DEFS["interaction_energy"])
    p.load_example(tmp_path)
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr
    new, old = R.pair_energies_for(p.cwd() / "interaction_energies.txt"), R.read_pair_energies(E / "interaction_energies.json")
    assert "weight" in new["pairs"][0] and len(new["pairs"]) == 9  # from the JSON
    for a, b in zip(new["pairs"], old["pairs"]):
        assert a["symop"] == b["symop"] and np.allclose(a["b"], b["b"], atol=1e-6)
        assert all(a[k] == pytest.approx(b[k], abs=1e-3) for k in old["energies"])  # kJ/mol; threads move the last digits


# ---- the framework in 3D -----------------------------------------------------------------------------------------
PAIRS = R.read_pair_energies(E / "interaction_energies.json")["pairs"]


def tubes(scene, key="fw", part="tubes"):
    return scene.pl.actors[f"{key}:{part}"].mapper.dataset


def test_framework_draws_one_cylinder_per_pair_above_the_cutoff(scene):
    scene.add_framework("fw", PAIRS)
    o = scene.objs["fw"]
    assert o["kind"] == "framework" and scene.framework_shown("fw") == list(range(9))
    m = tubes(scene)
    assert regions(m) == 3 * 9  # a side and two caps each
    # from centre to centre, in bohr; radius RADIUS Å per kJ/mol
    lo, hi = np.array(m.bounds[::2]), np.array(m.bounds[1::2])
    ends = np.array([p[k] for p in PAIRS for k in "ab"]) * ANGSTROM
    thick = max(abs(p["E_total"]) for p in PAIRS) * RADIUS * ANGSTROM
    assert np.all(lo <= ends.min(0) + 1e-6) and np.all(lo >= ends.min(0) - thick - 1e-6) and np.all(hi <= ends.max(0) + thick + 1e-6)
    assert float(m["r"].max()) == pytest.approx(17.31245015 * RADIUS * ANGSTROM, rel=1e-5)
    assert {tuple(c) for c in m["rgb"]} == {pv.Color(COMPONENTS["E_total"][1]).int_rgb}  # all attractive: blue
    assert o["legend"] == "Energy framework, total: radius 0.1 Å per 10 kJ/mol"
    # a cut-off, another component and scale: the same object, edited (one undo step)
    n0 = scene.undo.count()
    scene.add_framework("fw", PAIRS, "E_elst", scale=2.0, cutoff=4.0)
    strong = [i for i, p in enumerate(PAIRS) if abs(p["E_elst"]) >= 4.0]
    assert scene.framework_shown("fw") == strong == [0, 4, 6] and regions(tubes(scene)) == 3 * 3
    assert {tuple(c) for c in tubes(scene)["rgb"]} == {pv.Color(COMPONENTS["E_elst"][1]).int_rgb}
    assert scene.objs["fw"]["legend"] == "Energy framework, electrostatic: radius 0.2 Å per 10 kJ/mol; pairs weaker than 4 kJ/mol left out"
    assert scene.undo.count() == n0 + 1
    scene.undo.undo()
    assert scene.objs["fw"]["component"] == "E_total" and scene.framework_shown("fw") == list(range(9))
    scene.edit("fw", cutoff=100.0)  # nothing left: no cylinders, the legend still says why
    assert scene.framework_shown("fw") == [] and "fw:tubes" not in scene.pl.actors and "weaker than 100" in scene.objs["fw"]["legend"]
    scene.set_visible("fw", False)
    assert not scene.objs["fw"]["actors"]
    scene.remove("fw")
    assert "fw" not in scene.keys() and "fw:legend" not in scene.pl.actors
    with pytest.raises(ValueError, match="E_pol"):
        scene.add_framework("fw", PAIRS, "E_pol")


def test_framework_colours_repulsive_totals_yellow_and_marks_the_picked_pair(scene):
    pairs = [dict(PAIRS[0]), {**PAIRS[1], "E_total": 5.0}]
    scene.add_framework("fw", pairs)
    rgb = tubes(scene)["rgb"]
    assert {tuple(c) for c in rgb} == {pv.Color(COMPONENTS["E_total"][1]).int_rgb, pv.Color(REPULSIVE).int_rgb}
    scene.add_framework("fw", pairs, "E_disp")
    assert {tuple(c) for c in tubes(scene)["rgb"]} == {pv.Color(COMPONENTS["E_disp"][1]).int_rgb}
    scene.pick_pair("fw", 1)
    pick = tubes(scene, part="pick")
    assert regions(pick) == 3 and np.allclose(pick.center, (np.array(pairs[1]["a"]) + pairs[1]["b"]) / 2 * ANGSTROM, atol=1e-6)
    scene.pick_pair("fw", None)
    assert "fw:pick" not in scene.pl.actors
    scene.pick_pair("fw", 0)
    scene.edit("fw", cutoff=6.0)  # pair 0 (dispersion -7.05) stays, pair 1 (-5.18) goes; the mark stays on pair 0
    assert scene.framework_shown("fw") == [0] and "fw:pick" in scene.pl.actors


def test_framework_state_round_trip(scene):
    scene.add_framework("fw", PAIRS, "E_disp", scale=1.5, cutoff=3.0)
    scene.pick_pair("fw", 0)
    shown = scene.framework_shown("fw")
    st = json.loads(json.dumps(scene.state()))  # as kept on disk
    o = next(o for o in st["objects"] if o["key"] == "fw")
    assert (o["kind"], o["component"], o["scale"], o["cutoff"], o["pick"], o["visible"]) == ("framework", "E_disp", 1.5, 3.0, 0, True)
    scene.remove("fw")
    assert scene.restore(st) == []
    f = scene.objs["fw"]
    assert (f["component"], f["scale"], f["cutoff"], f["pick"]) == ("E_disp", 1.5, 3.0, 0) and f["pairs"] == o["pairs"]
    assert scene.framework_shown("fw") == shown and regions(tubes(scene)) == 3 * len(shown) and "fw:pick" in scene.pl.actors
    st["objects"][0]["visible"] = False
    scene.restore(st)
    assert not scene.objs["fw"]["visible"] and "fw:tubes" not in scene.pl.actors


# ---- the table and the 3D view ---------------------------------------------------------------------------------------
def test_interaction_view_asks_for_the_framework():
    v = views.view_for(R.classify(E / "interaction_energies.json"))
    asked = []
    v.frameworkRequested.connect(asked.append)
    controls = (v.framework, v.component, v.scale, v.cutoff)
    assert [w.accessibleName() for w in controls] == ["Show energy framework", "Energy shown by the framework",
                                                      "Thickness of the framework cylinders", "Leave out pairs weaker than"]
    assert all(w.toolTip() for w in controls) and not any(w.isEnabled() for w in controls[1:])
    assert [v.component.itemData(i) for i in range(v.component.count())] == ["E_total", "E_elst", "E_disp"]
    v.table.select_row(0)  # not shown: selecting asks for nothing
    assert asked == []
    v.framework.setChecked(True)
    strongest = min(range(9), key=lambda i: PAIRS[i]["E_total"])
    assert asked[-1] == dict(pairs=v.d["pairs"], component="E_total", scale=1.0, cutoff=0.0, pick=strongest)
    v.component.setCurrentIndex(2)
    v.scale.setValue(25)
    v.cutoff.setValue(5.0)
    assert (asked[-1]["component"], asked[-1]["scale"], asked[-1]["cutoff"]) == ("E_disp", 2.5, 5.0)
    v.table.select_row(1)
    assert asked[-1]["pick"] == v.table.visible_rows()[1]["rank"] - 1
    v.framework.setChecked(False)
    assert asked[-1] is None and not v.component.isEnabled()


def test_table_and_3d_framework_follow_each_other(make, tmp_path):
    from nosgui.app_results import FRAMEWORK
    for n in ("interaction_energies.txt", "interaction_energies.json"):
        shutil.copy(E / n, tmp_path)
    shutil.copy(W.EXAMPLES / "epoxide_pairs/epoxide.cif", tmp_path)
    w = make(library=None)
    w.open_path(tmp_path / "epoxide.cif")
    assert wait(lambda: w.scene.structure is not None, 30000)
    v = w.open_view(R.classify(tmp_path / "interaction_energies.txt"))
    assert isinstance(v, views.InteractionView) and FRAMEWORK not in w.scene.keys()
    v.framework.setChecked(True)
    assert w.scene.framework_shown(FRAMEWORK) == list(range(9)) and w.scene.objs[FRAMEWORK]["pick"] is None
    # the reference molecule's centre is where the 3D view has the molecule: the same frame
    centre = np.asarray(w.scene.structure.xyz)[:7].mean(0)
    assert np.allclose(np.array(PAIRS[0]["a"]) * ANGSTROM, centre, atol=1e-3)
    v.table.select_row(0)  # strongest first
    i = v.table.visible_rows()[0]["rank"] - 1
    assert w.scene.objs[FRAMEWORK]["pick"] == i and f"{FRAMEWORK}:pick" in w.scene.pl.actors
    mid = (np.array(PAIRS[i]["a"]) + PAIRS[i]["b"]) / 2 * ANGSTROM
    assert np.allclose(w.scene.pl.actors[f"{FRAMEWORK}:pick"].mapper.dataset.center, mid, atol=1e-6)
    v.cutoff.setValue(8.0)
    assert w.scene.framework_shown(FRAMEWORK) == [k for k, p in enumerate(PAIRS) if abs(p["E_total"]) >= 8.0]
    v.component.setCurrentIndex(1)
    assert w.scene.objs[FRAMEWORK]["component"] == "E_elst" and "electrostatic" in w.scene.objs[FRAMEWORK]["legend"]
    w.save_scene()  # belongs to the table: not kept with the scene
    kept = json.loads(w.settings.value("scenes"))
    assert all(o["kind"] != "framework" for s in kept.values() for o in s["objects"])
    v.framework.setChecked(False)
    assert FRAMEWORK not in w.scene.keys()


def test_review_fixes(scene, tmp_path):
    # a first-table row whose last number is cut short, then its line in the second table: skipped, not a TypeError
    lines = (E / "topology.log").read_text().splitlines()
    i = next(n for n, l in enumerate(lines) if l.split()[:1] == ["8"] and "(3," in l and len(l.split()) > 10)
    lines[i] = lines[i].rsplit(None, 1)[0] + " 1e-"
    cut = R.parse_critical_points(chr(10).join(lines))
    assert len(cut) == 14 and all("more" in c for c in cut)
    # LOL is bounded by 1: its 0.55 is drawn as asked, not capped at half the cube's maximum like a density
    from test_viewer import write_cube
    v = np.linspace(0.0, 0.9, 216).reshape(6, 6, 6)
    scene.add_cube("lol", write_cube(tmp_path / "x_lol.cube", v))
    scene.add_cube("rho", write_cube(tmp_path / "x_rho.cube", v), iso=0.55)
    assert scene.objs["lol"].layer(0)["iso"] == 0.55 and scene.objs["rho"].layer(0)["iso"] == pytest.approx(0.45)
    src = Path(views.__file__).read_text(encoding="utf-8")
    assert "squeezed, as in a closed-shell" not in src and "electron density changes quickly" in src
    help_ = (Path(views.__file__).parent / "help/views/interaction.md").read_text(encoding="utf-8")
    assert "not between the neighbours" in help_ and "drawn once" in help_


def test_help_pages_say_what_the_new_things_mean():
    root = Path(views.__file__).parent / "help"
    maps, cp = (root / "tasks/maps.md").read_text(encoding="utf-8"), (root / "views/critical-points.md").read_text(encoding="utf-8")
    ie, view = (root / "tasks/interaction_energy.md").read_text(encoding="utf-8"), (root / "views/interaction.md").read_text(encoding="utf-8")
    assert "## Energy densities and LOL" in maps and "covalent character" in maps and "Above 0.5" in maps
    assert "**|V|/G**" in cp and "Espinosa" in cp
    assert "## Energy framework" in view and "yellow" in view and "help:view-interaction#energy-framework" in ie
    assert "interaction_energies.json" in ie
