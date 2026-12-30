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
    assert "-wfn" in flat(q.chosen()) and flat(q.chosen())["-calc_dens_1D"] == "0 1 1000 3.8"  # the parser reads all four, always
    assert q.argv()[-5:] == ["-calc_dens_1D", "0", "1", "1000", "3.8"] and q.argv().index("-ri_fit") < q.argv().index("-calc_dens_1D")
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
    c.set_input("cube", tmp_path / "sucrose_residual/sucrose_diff.cubeb")
    assert c.values["task"] == "text" and c.problems() == []  # a binary cube can only go to text
    c.set_option("task", "binary")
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


def _settings(p, extra):
    s = Path(p.files["settings"])
    s.write_text(s.read_text() + extra)
    p.set_input("settings", s)  # a new version of the file: the slots it decides on follow


def test_xcw_passes_the_grown_molecule_and_the_solvent_mask_when_the_settings_ask(tmp_path):
    p = panel("xcw", tmp_path)
    assert "-xyz" not in p.argv() and "-mask" not in p.argv()
    assert "-cpu_itensor_fp32" in p.argv()  # I-tensor in single unless the settings say i_double
    shown = lambda k: W.visible(p.wf, next(i for i in p.wf["inputs"] if i["key"] == k), p.state())
    assert not shown("xyz") and not shown("mask") and not shown("restart")  # nothing in the settings asks for them
    (p.cwd() / "grown.xyz").write_text("1\n\nO 0 0 0\n")
    (p.cwd() / "mask.fab").write_text("0 0 0 0 0\n")
    _settings(p, "\ngrown\nmask\n")
    assert shown("xyz") and shown("mask")
    assert "“Grown molecule” is ticked in the settings: choose the grown molecule as an .xyz file." in p.problems()
    assert "“Solvent mask” is ticked in the settings: choose the .fab file of the mask." in p.problems()
    p.set_input("xyz", p.cwd() / "grown.xyz")
    p.set_input("mask", p.cwd() / "mask.fab")
    a = p.argv()
    assert a[a.index("-xyz") + 1].endswith("grown.xyz") and a[a.index("-mask") + 1].endswith("mask.fab")


def _fchk(path, z, nbf=5, shells=(0, 0, 1), mo=True):
    path.write_text(f"title\nSP RHF STO-3G\nNumber of atoms                            I           {len(z)}\n"
                    f"Number of basis functions                  I           {nbf}\n"
                    f"Atomic numbers                             I   N=           {len(z)}\n" + "".join(f"{v:12d}" for v in z) + "\n"
                    f"Shell types                                I   N=           {len(shells)}\n" + "".join(f"{v:12d}" for v in shells) + "\n"
                    + ("Alpha MO coefficients                      R   N=           1\n  1.0E+00\n" if mo else ""))
    return path


def test_a_restart_needs_a_start_wavefunction_of_this_molecule(tmp_path):
    from nosgui.structure import load_structure
    from nosgui.xcw import lambda_tag
    p = panel("xcw", tmp_path)
    _settings(p, "\nload_wfn\nstart 0.03\n")
    assert "“Restart from a wavefunction” is ticked in the settings: choose the .fchk to start from." in p.problems()
    z = [int(v) for v in load_structure(p.files["cif"]).z]
    other = _fchk(tmp_path / "other.fchk", [8, 1, 1])
    p.set_input("restart", other)
    assert any("is a wavefunction of H2O, but the fit runs on" in x for x in p.problems())
    if len(set(z)) > 1:
        p.set_input("restart", _fchk(tmp_path / "order.fchk", sorted(z)))
        assert any("in another order than the fit" in x for x in p.problems()) or sorted(z) == z
    p.set_input("restart", _fchk(tmp_path / "cart.fchk", z, shells=(0, 2)))
    assert any("Cartesian d or f functions" in x for x in p.problems())
    p.set_input("restart", _fchk(tmp_path / "nomo.fchk", z, mo=False))
    assert any("holds no orbitals" in x for x in p.problems())
    p.set_input("restart", _fchk(tmp_path / "nbf.fchk", z, nbf=99999))
    assert any("has 99999 basis functions, but sto-3g gives" in x for x in p.problems())
    assert lambda_tag(0) == "0000000" and lambda_tag(0.01) == "0010000" and lambda_tag(0.94) == "0940000" and lambda_tag(10) == "10000000"


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_a_restart_starts_from_the_chosen_wavefunction(tmp_path):
    import time
    from PySide6 import QtCore
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    first = panel("xcw", tmp_path / "a")
    run(first)
    src = first.cwd() / "NA2_0050000.fchk"
    assert src.is_file()
    p = panel("xcw", tmp_path / "b")
    _settings(p, "\nload_wfn\nstart 0.05\nend 0.06\n")
    (p.cwd() / "NA2_0050000.fchk").write_text("an earlier run's file")
    p.set_input("restart", src)
    assert p.problems() == [] and "-XCW_settings" in p.argv() and str(src) not in p.argv()  # copied, not passed
    stage = W.stage_files(p.wf, p.state(), p.cwd())
    assert len(stage) == 1 and stage[0][0] == str(src) and Path(stage[0][1]()) == p.cwd() / "NA2_0050000.fchk"
    r, done = Runner(), []
    r.finished.connect(done.append)
    r.start(DLL, p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"], "restart", stage)
    end = time.time() + 300
    while not done and time.time() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert done and done[0]["code"] == 0, log[-2000:]
    assert (p.cwd() / "earlier_NA2_0050000_1.fchk").read_text() == "an earlier run's file"  # kept, not overwritten
    assert (p.cwd() / "NA2_0060000.tscb").is_file() and not (p.cwd() / "NA2_0000000.tscb").exists()  # began at 0.05
    assert src.is_file()  # the chosen file itself is untouched


def test_a_failed_restart_takes_its_copy_back_and_returns_the_earlier_file(tmp_path):
    import time
    from PySide6 import QtCore
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    src = _fchk(tmp_path / "start.fchk", [8, 1, 1])
    (tmp_path / "NA2_0000000.fchk").write_text("earlier")
    r, done = Runner(), []
    r.finished.connect(done.append)
    r.start(tmp_path / "no_such_library.dll", tmp_path, ["-wfn", "x.wfn"], "fails", [(src, "NA2_0000000.fchk")])
    end = time.time() + 120
    while not done and time.time() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
    assert done and done[0]["code"] != 0
    assert (tmp_path / "NA2_0000000.fchk").read_text() == "earlier" and not list(tmp_path.glob("earlier_*"))
    r2, done2 = Runner(), []
    r2.finished.connect(done2.append)
    r2.start(DLL, tmp_path, ["-wfn", "x.wfn"], "gone", [(tmp_path / "missing.fchk", "NA2_0000000.fchk")])
    end = time.time() + 30
    while not done2 and time.time() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
    assert done2 and "missing.fchk is gone" in done2[0]["error"]


def test_a_restart_keeps_the_chosen_file_and_a_failed_one_keeps_what_it_converged(tmp_path):
    import time
    from PySide6 import QtCore
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    src = _fchk(tmp_path / "NA2_0940000.fchk", [8, 1, 1])
    src.write_text(src.read_text() + "the chosen file\n")
    r = Runner()
    r.job = {"title": "t", "argv": [], "cwd": tmp_path}
    r.log, r.old, r.stdout = tmp_path / "NoSpherA2.log", None, ""
    r.kept, r.staged, r.stage_kept = {}, [], {}
    # what start() does for the same file as source and target, then a run that rewrote it and failed later
    k = tmp_path / "earlier_NA2_0940000_1.fchk"
    src.rename(k)
    r.stage_kept[src] = k
    import shutil
    shutil.copy2(k, src)
    st = src.stat()
    r.staged.append((src, st.st_mtime_ns, st.st_size))
    time.sleep(0.05)
    src.write_text("converged again by the run")
    r._put_back(failed=True)
    assert src.read_text() == "converged again by the run" and "the chosen file" in k.read_text()  # both kept
    assert r.kept_starts == [k]


def test_the_start_file_name_follows_the_settings_at_job_start(tmp_path):
    p = panel("xcw", tmp_path)
    _settings(p, "\nload_wfn\nstart 0.05\n")
    p.set_input("restart", _fchk(tmp_path / "x.fchk", [8, 1, 1]))
    target = W.stage_files(p.wf, p.state(), p.cwd())[0][1]
    s = Path(p.files["settings"])
    s.write_text(s.read_text().replace("start 0.05", "start 0.1"))
    assert Path(target()).name == "NA2_0100000.fchk"  # edited while the job waited

def test_xcw_variants_give_their_flags(tmp_path):
    p = panel("xcw", tmp_path)
    new = ("-xcw_casci", "-xcw_excited", "-xcw_partition", "-xcw_incremental", "-xcw_int_precision")
    assert not set(new) & set(p.argv())  # the usual orbital fit adds none
    p.set_option("partition", "ri")
    p.set_option("incremental", True)
    a = p.argv()
    assert a[a.index("-xcw_partition"):][:2] == ["-xcw_partition", "ri"] and "-xcw_incremental" in a
    assert a[a.index("-xcw_int_precision") + 1] == "1e-12"
    p.set_option("fit", "casci")
    p.set_option("casci_orbitals", 4)
    a = p.argv()
    assert a[a.index("-xcw_casci"):][:3] == ["-xcw_casci", "4", "2"]
    assert not {"-xcw_partition", "-xcw_incremental", "-xcw_excited"} & set(a)  # orbital-fit options are hidden
    p.set_option("fit", "excited")
    p.set_option("excited_root", 1)
    a = p.argv()
    assert a[a.index("-xcw_excited"):][:2] == ["-xcw_excited", "1"] and "-xcw_casci" not in a


H2 = REPO / "tests/ci_xcw_h2"  # tests.toml's ci_xcw_h2 and ci_xcw_h2_excited: stretched H2, sto-3g


@needs_dll
@pytest.mark.skipif(not H2.is_dir(), reason=f"no {H2}")
@pytest.mark.parametrize("fit, hkl", [("casci", "h2.hkl"), ("excited", "h2_exc.hkl")])
def test_xcw_casci_and_excited_state_on_h2(tmp_path, fit, hkl):
    p = panel("xcw", tmp_path, fit=fit)
    for k, f in (("cif", "h2.cif"), ("hkl", hkl), ("settings", "casci_settings.txt")):
        shutil.copy(H2 / f, p.cwd() / f)
        p.set_input(k, p.cwd() / f)
    log = run(p)
    if fit == "casci":  # the CI weights of lambda 0.001 as in ci_xcw_h2.good
        assert "XCW CASCI lambda 0.00100: |c|^2 0.952544 (det 0)" in log
    else:  # one population, the files of lambda 0 only
        assert "XCW excited-state population p 0.3140" in log
        assert [f.name for f in p.cwd().glob("NA2_*.tscb")] == ["NA2_0000000.tscb"]


@needs_dll
@pytest.mark.parametrize("option", ["partition", "incremental"])
def test_xcw_ri_partition_and_incremental_fock_build_run(tmp_path, option):
    log = run(panel("xcw", tmp_path, **{option: "ri" if option == "partition" else True}))
    assert "Finished XCW fitting procedure." in log
    assert ("XCW partition: RI fit" in log) == (option == "partition")


def test_casci_and_excited_fits_are_refused_before_run_when_the_settings_cannot_take_them(tmp_path):
    p = panel("xcw", tmp_path)
    p.set_option("fit", "casci")
    assert not any("CASCI fit" in x for x in p.problems())
    _settings(p, "\ngaussian_halt\n")
    assert any("A CASCI fit cannot run with “Suggest where to stop”" in x for x in p.problems())
    q = panel("xcw", tmp_path / "q")
    q.set_option("fit", "excited")
    _settings(q, "\nuhf\n")
    assert any("An excited-state fit needs a closed shell" in x for x in q.problems())
    q.set_option("fit", "orbitals")
    assert not any("closed shell" in x for x in q.problems())


def test_a_staged_copy_the_job_only_read_is_removed_after_success_too(tmp_path):
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    dst = tmp_path / "NA2_0940000.fchk"
    dst.write_text("copy")
    k = tmp_path / "earlier_NA2_0940000_1.fchk"
    k.write_text("earlier")
    r = Runner()
    st = dst.stat()
    r.staged, r.stage_kept, r.kept = [(dst, st.st_mtime_ns, st.st_size)], {dst: k}, {}
    r._put_back(failed=False)  # an excited-state fit: read the copy, wrote NA2_0000000 only
    assert dst.read_text() == "earlier" and not k.exists() and r.kept_starts == []

