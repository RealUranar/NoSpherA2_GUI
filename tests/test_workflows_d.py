"""Tools and smaller analyses (convert_wfn, cube_tools, xcw, interaction_energy, properties, polarizability): flags known to the schema,
commands the generic tests do not see, non-default settings run through the library, and the interaction energies,
which tests.toml does not cover, checked against each other."""
import json, os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, REPO, run_worker
from nosgui import workflow as W
from test_workflow import flat
from nosgui.cube import read_cube
from nosgui import source as SRC
from nosgui.dusk import write_xyz
from nosgui.structure import gbw_structure

IDS = ["convert_wfn", "cube_tools", "xcw", "interaction_energy", "properties", "polarizability", "hirshfeld_surface"]
DEFS = {i: W.validate(json.loads((W.WORKFLOWS / f"{i}.json").read_text(encoding="utf-8")), f"{i}.json") for i in IDS}
SCHEMA = {f["flag"] for f in json.loads((W.HERE / "flags.json").read_text(encoding="utf-8"))}
needs_dll = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
MODEL = SRC.example_model()
needs_model = pytest.mark.skipif(not DLL.exists() or MODEL is None, reason="no DLL or no SALTED model of NoSpherA2's tests")


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def panel(wid, tmp_path, folder=None, inputs=None, **options):
    """The workflow on a copy of an example folder; inputs and options on top of the example's."""
    d = DEFS[wid]
    folder = folder or d["example"]["folder"]
    shutil.copytree(W.EXAMPLES / folder, tmp_path / folder, dirs_exist_ok=True)
    p = W.WorkflowPanel(d)
    p.load_example(tmp_path)
    for k, v in (inputs or {}).items():
        p.set_input(k, tmp_path / folder / v if v else "")
    for k, v in options.items():
        p.set_option(k, str(tmp_path / folder / v) if k == "points" else v)
    return p


def run(p):
    """Runs the panel's command like the end-to-end test; returns the log. Every declared output must appear."""
    assert p.problems() == []
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr + log[-2000:]
    for o in W.expected_outputs(p.wf, p.state()):
        assert list(p.cwd().glob(W.output_name(o, p.wf, p.state()))), o
    return log


@pytest.mark.parametrize("wid", IDS)
def test_every_flag_is_in_the_schema(wid):
    assert W.workflow_flags(DEFS[wid]) <= SCHEMA  # build_argv silently drops the others


def test_commands_put_what_the_parser_reads_first_before_the_one_shot(tmp_path):
    c = panel("convert_wfn", tmp_path, inputs={"wfn2": "DFT.gbw"}, make="combine", mos1=["5", "6"], mos2=["7"])
    assert "DFT.gbw is a .gbw file" in c.problems()[0]  # the second fragment takes .wfn only
    assert c.argv() == ["-cmos1", "5", "-cmos1", "6", "-cmos2", "7", "-combine_mos", "DFT.gbw", "DFT.gbw"]
    q = panel("cube_tools", tmp_path, inputs={"cube": "", "wfn": "x"}, task="line", atom1=[0], atom2=[1])
    assert "-wfn" in flat(q.chosen()) and flat(q.chosen())["-calc_dens_1D"] == "0 1 1000 2"  # the parser reads all four, always
    assert q.argv()[-5:] == ["-calc_dens_1D", "0", "1", "1000", "2"] and q.argv().index("-ri_fit") < q.argv().index("-calc_dens_1D")
    i = panel("interaction_energy", tmp_path, inputs={"job": "", "a": "epoxide.gbw", "b": "epoxide_b.xyz"}, mode="pair")
    assert flat(i.chosen())["-interaction_energy"] == "epoxide.gbw epoxide_b.xyz"
    i.set_option("coef_a", str(tmp_path / "epoxide_pairs/epoxide.npy"))
    i.set_option("coef_b", str(tmp_path / "epoxide_pairs/epoxide.npy"))
    assert flat(i.chosen())["-interaction_energy"] == "epoxide.gbw epoxide.npy epoxide_b.xyz epoxide.npy"
    i.set_option("exchange", "pbe")
    i.set_option("repulsion", "overlap")  # the exchange functional is only read by the density-based model
    assert flat(i.chosen())["-repulsion_overlap"] == "0.1" and "-repulsion_exchange" not in flat(i.chosen())


def test_inputs_follow_the_task(tmp_path):
    c = panel("cube_tools", tmp_path, task="binary")
    assert c.problems() == [] and not c.slots["wfn"].isVisibleTo(c)
    (tmp_path / "sucrose_residual/sucrose_diff.cubeb").write_text("x")
    c.set_input("cube", tmp_path / "sucrose_residual/sucrose_diff.cubeb")  # a binary cube cannot go to binary
    assert c.problems() == ["“Text cube to binary (.cubeb)” needs a .cube file as “Cube file”."]
    c.set_option("task", "line")
    assert c.problems() == ["Choose the wavefunction file.", "Fill in “First atom”.", "Fill in “Second atom”."]
    i = panel("interaction_energy", tmp_path, mode="pair")
    assert i.problems() == ["Choose the first molecule.", "Choose the second molecule."]
    w = panel("convert_wfn", tmp_path)
    assert not w.slots["wfn2"].isVisibleTo(w)
    w.set_option("make", "combine")
    assert "Choose the second fragment's .wfn." in w.problems()


def test_xcw_carries_the_last_lambda_and_asks_for_its_editor(tmp_path):
    p = panel("xcw", tmp_path)
    got = []
    p.editRequested.connect(lambda k, e: got.append((k, e)))
    p._changed()
    p.findChild(QtWidgets.QPushButton, "editButton").click()
    assert got == [("settings", "xcw")]
    outs = [{"kind": "wavefunction", "path": str(tmp_path / f"NA2_{n:07d}.{x}")} for n in (0, 10000, 2000) for x in ("wfn", "fchk")]
    p.show_results(outs, True, "")
    assert p.carry(p.wf["next"][0]) == {"target": "maps", "inputs": {"wfn": str(tmp_path / "NA2_0010000.wfn")}, "options": {}}


@needs_dll
def test_convert_to_checkpoint_nbo_and_combined_orbitals(tmp_path):
    p = panel("convert_wfn", tmp_path, make="fchk", fchk_name="formate.fchk")
    run(p)
    assert (p.cwd() / "DFT.cif").is_file()
    run(panel("convert_wfn", tmp_path, make="nbo"))
    w = panel("convert_wfn", tmp_path, cif=False)
    run(w)
    c = panel("convert_wfn", tmp_path, inputs={"wfn": "converted.wfn", "wfn2": "occupied.wfn"}, make="combine", mos1=["11", "12"], mos2=["12"])
    run(c)
    assert len(list(c.cwd().glob("converted_*occupied_12.cube"))) == 4


@needs_dll
def test_cube_round_trip_grid_points_and_line(tmp_path):
    b = panel("cube_tools", tmp_path, task="binary")
    run(b)
    t = panel("cube_tools", tmp_path, inputs={"cube": "sucrose_diff.cubeb"}, task="text")
    (b.cwd() / "sucrose_diff.cube").rename(b.cwd() / "original.cube")
    run(t)
    back, orig = read_cube(b.cwd() / "sucrose_diff.cube"), read_cube(b.cwd() / "original.cube")
    assert back.values.shape == orig.values.shape and abs(back.values - orig.values).max() <= 1e-5 * abs(orig.values).max()
    shutil.copy(W.EXAMPLES / "epoxide/epoxide.gbw", tmp_path / "sucrose_residual")
    (tmp_path / "sucrose_residual/points.txt").write_text("2\n0.746372 13.189575 1.517635\n0.7 14.0 2.5\n")  # O nucleus, then a bond region
    g = panel("cube_tools", tmp_path, inputs={"cube": "", "wfn": "epoxide.gbw"}, task="density", res=0.4)
    run(g)
    run(panel("cube_tools", tmp_path, inputs={"cube": "", "wfn": "epoxide.gbw"}, task="points", points="points.txt"))
    rho = [float(x) for x in (g.cwd() / "points.txt.rho").read_text().split()]
    assert rho[0] > 100 and 0.01 < rho[1] < 10  # bohr in, e/bohr^3 out
    run(panel("cube_tools", tmp_path, inputs={"cube": "", "wfn": "epoxide.gbw"}, task="line", atom1=[0], atom2=[4], npoints=200))
    assert (g.cwd() / "WFN_density_O0_C4.dat").is_file()


@needs_dll
def test_xcw_at_low_accuracy_on_two_cores(tmp_path):
    log = run(panel("xcw", tmp_path, acc="1", cpus=2))
    assert "Finished XCW fitting procedure." in log


@needs_dll
def test_two_molecules_from_coefficients_match_the_same_pair_in_the_crystal(tmp_path):
    """epoxide_b.xyz is the epoxide moved by -a: the crystal mode's pair 'x-1,y,z' must have the same energy."""
    c = panel("interaction_energy", tmp_path)
    run(c)
    table = (c.cwd() / "interaction_energies.txt").read_text()
    row = next(l.split() for l in table.splitlines() if " x-1,y,z -1 0 0 " in l)
    lattice = next(l.split() for l in table.splitlines() if l.startswith("# lattice 12"))
    assert -60 < float(lattice[-1]) < -20  # kJ/mol per molecule
    npy = str(tmp_path / "epoxide_pairs/epoxide.npy")
    p = panel("interaction_energy", tmp_path, inputs={"job": "", "a": "epoxide.gbw", "b": "epoxide_b.xyz"}, mode="pair",
              coef_a=npy, coef_b=npy)
    log = run(p)
    total = next(float(l.split()[1]) for l in log.splitlines() if l.strip().startswith("total "))
    assert total * 2625.4996 == pytest.approx(float(row[-1]), abs=0.01)  # Eh -> kJ/mol, the table's 3 decimals
    p.set_option("repulsion", "overlap")
    assert "repulsion K*S" in run(p)


@needs_dll
def test_laplacian_along_bonds_and_bond_paths(tmp_path):
    run(panel("properties", tmp_path, what="bonds"))
    log = run(panel("properties", tmp_path, what="paths"))
    assert "BPL" in log


@needs_dll
def test_polarisabilities_need_the_field_they_were_made_with(tmp_path):
    p = panel("polarizability", tmp_path, efield=0.01)
    assert flat(p.chosen())["-e_field"] == "0.01"
    a = [float(l.split()[-1]) for l in run(p).splitlines() if l.lstrip().startswith("sum")]
    b = [float(l.split()[-1]) for l in run(panel("polarizability", tmp_path)).splitlines() if l.lstrip().startswith("sum")]
    assert a and a == pytest.approx([x / 2 for x in b], rel=1e-3)  # twice the field, half the polarisability


@needs_dll
def test_dispersion_takes_the_chosen_functionals_d4_parameters(tmp_path):
    npy = str(tmp_path / "epoxide_pairs/epoxide.npy")
    p = panel("interaction_energy", tmp_path, inputs={"job": "", "a": "epoxide.gbw", "b": "epoxide_b.xyz"}, mode="pair",
              coef_a=npy, coef_b=npy)
    assert "-d4" not in p.argv()  # PBE is NoSpherA2's own default
    disp = lambda log: next(l for l in log.splitlines() if l.strip().startswith("dispersion D4"))
    pbe = disp(run(p))
    p.set_option("d4", "pbe0")
    a = p.argv()
    assert a[a.index("-d4") + 1] == "pbe0" and a.index("-d4") < a.index("-interaction_energy")  # it must come first
    assert disp(run(p)) != pbe


@needs_model
def test_a_salted_prediction_gives_both_densities_of_a_pair(tmp_path):
    p = panel("interaction_energy", tmp_path, inputs={"job": "", "a": "epoxide.gbw", "b": "epoxide_b.xyz"}, mode="salted")
    p.set_input("salted_model", MODEL)
    assert p.problems() == ["“Two molecules, densities predicted by a SALTED model” needs a .xyz file as “First molecule”."]
    a = tmp_path / "epoxide_pairs/epoxide_a.xyz"
    write_xyz(gbw_structure(tmp_path / "epoxide_pairs/epoxide.gbw", DLL), a)  # the same molecule, as atoms only
    p.set_input("a", a)
    p.set_option("charge_b", 1)
    argv = p.argv()
    assert argv[argv.index("-interaction_energy"):] == ["-interaction_energy", "epoxide_a.xyz", "epoxide_b.xyz", "1"]
    assert argv[argv.index("-SALTED") + 1] == str(MODEL) and "-ri_fit" not in argv
    p.set_option("charge_b", 0)
    log = run(p)
    assert log.count("SALTED charge correction") == 2 and "-> 24.0000 electrons on 7 atoms" in log
    total = next(float(l.split()[1]) for l in log.splitlines() if l.strip().startswith("total "))
    assert -0.01 < total < 0  # an attractive contact, as from the wavefunction (-0.0018 Eh)


@needs_model
def test_hirshfeld_surface_takes_its_potential_from_a_prediction(tmp_path):
    p = panel("hirshfeld_surface", tmp_path, esp_from="salted")
    assert Path(p.files["salted_model"]) == MODEL and not p.problems()  # the example gets the tests' model
    p.set_input("salted_model", "")
    assert p.problems() == ["Choose the SALTED model: a folder of models or one .salted file."]
    p.set_input("salted_model", MODEL)
    a = p.argv()
    assert a[a.index("-SALTED") + 1] == str(MODEL) and a[a.index("-hirshfeld_surface"):][:3] == ["-hirshfeld_surface", "asu.xyz", "pack.xyz"]
    assert "esp_salted" in [o["key"] for o in W.expected_outputs(p.wf, p.state())]
    assert "ESP on the surface from" in run(p)  # run() checks every expected output, the potential's surface too


def test_xcw_passes_the_grown_molecule_and_the_solvent_mask(tmp_path):
    p = panel("xcw", tmp_path)
    assert "-xyz" not in p.argv() and "-mask" not in p.argv()  # both optional: the settings decide
    assert "-cpu_itensor_fp32" in p.argv()  # I-tensor in single unless the settings say i_double
    (p.cwd() / "grown.xyz").write_text("1\n\nO 0 0 0\n")
    (p.cwd() / "mask.fab").write_text("0 0 0 0 0\n")
    p.set_input("xyz", p.cwd() / "grown.xyz")
    p.set_input("mask", p.cwd() / "mask.fab")
    a = p.argv()
    assert a[a.index("-xyz") + 1].endswith("grown.xyz") and a[a.index("-mask") + 1].endswith("mask.fab")
