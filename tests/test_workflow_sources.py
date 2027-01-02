"""Where the density comes from: a wavefunction file, DUSK now, or a SALTED prediction (inputs with "sources")."""
import copy, json, os, shutil, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, run_worker
from nosgui import source as SRC
from nosgui import workflow as W
from nosgui.results import classify_outputs, read_log

DEFS = {d["id"]: d for d in W.load_workflows()}
MODEL = SRC.example_model()
CASES = sorted((w, s) for w, d in DEFS.items() if (slot := W.source_slot(d)) for s in slot["sources"]
               if "olex2" not in d)  # those run in test_olex2.py


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def raw(wid):
    return json.loads((W.WORKFLOWS / f"{wid}.json").read_text(encoding="utf-8"))


# ---- schema ---------------------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    (lambda d: d["inputs"][0].update(sources=["orca"]), "sources is a list of 'dusk' and/or 'salted'"),
    (lambda d: d["inputs"][0].update(sources=["file", "dusk"]), "the file is always offered"),
    (lambda d: d["inputs"][1].update(sources=["dusk"]), "only one input can have sources"),
    (lambda d: d["options"].append({"key": "xyz", "label": "x", "type": "bool", "flag": "-rho"}), "keys of the density sources"),
    (lambda d: d["outputs"][0].update(needs="gpu"), "needs is 'orbitals'"),
    (lambda d: d["inputs"][0].update(sources=["dusk"]), "only in a task whose density can come from SALTED"),
    (lambda d: d["source_examples"].update(xtb=d["source_examples"]["dusk"]), "offers no such source"),
    (lambda d: d["source_examples"]["salted"]["inputs"].update(salted_model="alanine.xyz"), "comes from NoSpherA2's tests"),
])
def test_sources_and_markers_are_checked(change, message):
    d = raw("maps")
    change(d)
    if message is None:
        W.validate(d, "maps.json")
        return
    with pytest.raises(W.WorkflowError, match=message):
        W.validate(d, "maps.json")


def test_expansion_adds_the_sources_once():
    d = W.validate(raw("maps"), "maps.json")
    assert [i["key"] for i in d["inputs"]] == ["xyz", "salted_model", "wfn", "cif"]
    assert [o["key"] for o in d["options"][:6]] == ["source", "dusk_method", "dusk_basis", "dusk_charge", "dusk_mult", "dusk_solvent"]
    assert [c["value"] for c in d["options"][0]["choices"]] == ["file", "dusk", "salted"]
    assert W.validate(copy.deepcopy(d), "maps.json") == d
    only = raw("charges")
    assert [c["value"] for c in W.validate(only)["options"][0]["choices"]] == ["file", "dusk"]
    assert "salted_model" not in [i["key"] for i in W.validate(only)["inputs"]]
    mol = lambda d: d["inputs"][0]["help"]
    assert "(DUSK)" in mol(W.validate(only)) and "SALTED" not in mol(W.validate(only))
    assert "(DUSK) or predicted (SALTED)" in mol(d)
    # the source follows its slot: NCI's wavefunction is only there for the wavefunction method
    assert DEFS["nci"]["options"][0]["show_if"] == {"method": "wfn"}


# ---- the command per source -----------------------------------------------------------------

def state(d, **kw):
    return {**{o["key"]: W.default(o) for o in d["options"]}, **{i["key"]: "" for i in d["inputs"]}, **kw}


def test_the_slot_path_is_what_the_source_makes(tmp_path):
    d, cwd = DEFS["maps"], tmp_path
    st = state(d, wfn=str(tmp_path / "old.gbw"), xyz=str(tmp_path / "ala.xyz"), salted_model=str(tmp_path / "Model"),
               maps=["rho", "elf"], mo=["5"])
    argv = lambda st: W.build_argv(W.chosen_for(d, W.effective(d, st, cwd), cwd))
    assert argv(st) == ["-wfn", "old.gbw", "-rho", "-elf", "-MO", "4"]
    dusk = {**st, "source": "dusk"}
    assert argv(dusk) == ["-wfn", "ala_r2scan_def2-svp.owf.fchk", "-rho", "-elf", "-MO", "4"]
    assert [W.output_name(o, d, W.effective(d, dusk, cwd)) for o in W.expected_outputs(d, dusk)] == \
        ["ala_r2scan_def2-svp.owf_rho.cube", "ala_r2scan_def2-svp.owf_elf.cube", "ala_r2scan_def2-svp.owf_MO_*.cube"]
    salted = {**st, "source": "salted"}  # no orbitals: ELF and the orbitals are neither written nor expected
    assert argv(salted) == ["-wfn", "ala.xyz", "-rho", "-SALTED", "Model"]
    assert [o["key"] for o in W.expected_outputs(d, salted)] == ["rho"]
    assert W.structure_for(d, W.effective(d, salted, cwd)) == str(tmp_path / "ala.xyz")
    assert W.structure_for(d, W.effective(d, dusk, cwd)) == str(tmp_path / "ala.xyz")  # not the wavefunction to come
    # positional templates take the same path, and the choices that need orbitals are refused
    b = DEFS["basins"]
    sb = state(b, xyz=str(tmp_path / "ala.xyz"), salted_model=str(tmp_path / "Model"), source="salted", analysis="qtaim")
    assert W.build_argv(W.chosen_for(b, W.effective(b, sb, cwd), cwd)) == ["-qtaim", "ala.xyz", "-SALTED", "Model"]
    (tmp_path / "ala.xyz").write_text("x")
    (tmp_path / "Model").mkdir()
    (tmp_path / "Model/m.salted").write_bytes(b"")
    assert W.problems_for(b, {**sb, "analysis": "topology"}) == \
        ["“Critical points only” needs orbitals, which a density predicted by SALTED does not have."]


def test_panel_shows_the_chosen_source_in_step_1(tmp_path):
    p = W.WorkflowPanel(DEFS["maps"])
    radios = {s: p.findChild(QtWidgets.QRadioButton, f"source_{s}") for s in ("file", "dusk", "salted")}
    p.show()
    shown = lambda: {k for k, s in p.slots.items() if s.isVisible()}
    assert radios["file"].isChecked() and shown() == {"wfn", "cif"}
    assert not p.findChild(QtWidgets.QWidget, "duskBox").isVisible()
    assert p.problems() == ["Choose a wavefunction file first."]
    radios["dusk"].click()
    assert p.values["source"] == "dusk" and shown() == {"xyz", "cif"} and p.findChild(QtWidgets.QWidget, "duskBox").isVisible()
    assert p.problems() == ["Choose the molecule (an .xyz file) first."]
    shutil.copy(W.EXAMPLES / "alanine/alanine.xyz", tmp_path)
    p.set_input("xyz", tmp_path / "alanine.xyz")
    assert p.problems() == [] and p.cwd() == tmp_path.resolve() and p.structure() == str(tmp_path / "alanine.xyz")
    assert p.argv()[:2] == ["-wfn", "alanine_r2scan_def2-svp.owf.fchk"] and p.steps[0][0].property("state") == "done"
    elf = p.checks["maps"]["elf"]
    assert elf.isVisible() and p.rows["mo"][1].isVisible()
    radios["salted"].click()
    assert shown() == {"xyz", "salted_model", "cif"} and not elf.isVisible() and not p.rows["mo"][1].isVisible()
    assert p.problems() == ["Choose the SALTED model: a folder of models or one .salted file."]
    (tmp_path / "m.salted").write_text("x")
    p.set_input("salted_model", tmp_path / "m.salted")  # a .salted file or a folder
    assert p.problems() == [] and p.argv()[-2:] == ["-SALTED", "m.salted"]
    # a wavefunction dropped while a source is chosen means: use this file
    (tmp_path / "w.fchk").write_text("x")
    p.drop_files([str(tmp_path / "w.fchk")])
    assert p.values["source"] == "file" and p.argv()[:2] == ["-wfn", "w.fchk"] and radios["file"].isChecked()


def test_salted_moves_a_choice_that_needs_orbitals():
    p = W.WorkflowPanel(DEFS["basins"])
    assert p.values["analysis"] == "basins"
    p.findChild(QtWidgets.QRadioButton, "source_salted").click()
    assert p.values["analysis"] == "qtaim"
    combo = p.findChild(QtWidgets.QComboBox, "option_analysis")
    assert [combo.view().isRowHidden(n) for n in range(combo.count())] == [True, False, True]


def test_source_settings_travel_with_values_and_presets_but_files_do_not(tmp_path):
    p = W.WorkflowPanel(DEFS["maps"])
    p.set_option("source", "dusk")
    p.set_option("dusk_basis", "def2-tzvp")
    p.set_input("xyz", W.EXAMPLES / "alanine/alanine.xyz")
    v = p.values()
    assert v["source"] == "dusk" and v["dusk_basis"] == "def2-tzvp" and "xyz" not in v
    q = W.WorkflowPanel(DEFS["maps"])
    assert q.set_values(v) == [] and q.values["dusk_basis"] == "def2-tzvp"
    assert q.findChild(QtWidgets.QRadioButton, "source_dusk").isChecked()
    from nosgui import presets as P
    pre = P.make(DEFS["maps"], "tzvp", p.values)
    assert pre["values"] == {"source": "dusk", "dusk_basis": "def2-tzvp"}
    q.apply_preset(None)
    assert q.values["source"] == "file"
    q.apply_preset(pre)
    assert q.values["source"] == "dusk" and q.values["dusk_basis"] == "def2-tzvp" and not q.files["xyz"]


def test_a_prediction_goes_on_as_molecule_and_model():
    p = W.WorkflowPanel(DEFS["maps"])
    p.set_option("source", "salted")
    p.set_input("xyz", W.EXAMPLES / "alanine/alanine.xyz")
    if MODEL:
        p.set_input("salted_model", MODEL)
    p.run_state = dict(p.state())
    nxt = {x["workflow"]: x for x in DEFS["maps"]["next"]}
    c = p.carry(nxt["basins"])
    assert c["options"] == {"source": "salted"} and set(c["inputs"]) == {"xyz", "salted_model"}
    assert W.next_missing(nxt["basins"], c) == []
    check = p.carry(nxt["salted_check"])
    assert check["inputs"]["xyz"].endswith("alanine.xyz") and W.next_missing(nxt["salted_check"], check) == []
    assert DEFS["maps"]["next"][0]["workflow"] == "salted_check"  # offered first, and only after a prediction
    p.run_state["source"] = "dusk"
    assert W.lacks({"needs": "orbitals"}, p.run_state) is False


def test_dusk_writes_its_input_and_says_when_it_reuses_the_wavefunction(tmp_path):
    shutil.copy(W.EXAMPLES / "alanine/alanine.xyz", tmp_path)
    p = W.WorkflowPanel(DEFS["maps"])
    jobs = []
    p.runRequested.connect(jobs.append)
    p.set_option("source", "dusk")
    p.set_input("xyz", tmp_path / "alanine.xyz")
    p.run_btn.click()
    assert jobs[0]["before"] == [{"argv": ["-occ", "alanine_r2scan_def2-svp.toml"], "title": "Calculating the wavefunction (DUSK)…",
                                  "makes": str(tmp_path.resolve() / "alanine_r2scan_def2-svp.owf.fchk")}]
    assert (tmp_path / "alanine_r2scan_def2-svp.toml").read_text().startswith(SRC.MARK)
    time.sleep(0.05)
    (tmp_path / "alanine_r2scan_def2-svp.owf.fchk").write_text("made")
    (tmp_path / "NoSpherA2_OCC.log").write_text("DUSK SCF of alanine_r2scan_def2-svp.toml: r2scan\n   1  -323.1  -323.1  0.1\n"
                                                "converged in 1 iterations, E = -323.1\n")
    p.show_results([], True, "Took 1 s.")
    row = [l.text() for l in p.findChildren(QtWidgets.QLabel, "outputLabel")][0]
    assert row.startswith("Wavefunction calculated with DUSK (r2SCAN/def2-SVP, density fitting): converged in 1 iterations, E = -323.100000 Eh")
    p.run_btn.click()  # nothing changed: the SCF is not run again
    assert jobs[1]["before"] == [] and p.reused
    p.show_results([], True, "Took 1 s.")
    assert p.findChildren(QtWidgets.QLabel, "outputLabel")[0].text().startswith("Using the wavefunction calculated before.")
    p.set_option("dusk_charge", 1)
    assert p.problems() == ["47 electrons cannot have multiplicity 1: an odd count needs an even multiplicity (2, 4, 6 …). "
                            "Set Charge or Multiplicity."] and not p.run_btn.isEnabled()  # DUSK would refuse it after Run
    p.set_option("dusk_mult", 2)
    p.run_btn.click()
    assert jobs[2]["before"] and "charge = 1" in (tmp_path / "alanine_r2scan_def2-svp_q1_m2.toml").read_text()


def test_a_users_own_toml_blocks_the_run(tmp_path):
    shutil.copy(W.EXAMPLES / "alanine/alanine.xyz", tmp_path)
    (tmp_path / "alanine_r2scan_def2-svp.toml").write_text("[scf]\nmethod = \"ccsd\"\n")
    p = W.WorkflowPanel(DEFS["maps"])
    p.set_option("source", "dusk")
    p.set_input("xyz", tmp_path / "alanine.xyz")
    assert p.problems()[0].startswith("alanine_r2scan_def2-svp.toml in the working folder is not one this app wrote")


# ---- HAR in one click: the molecule comes from the CIF on every Run ------------------------------

def har_panel(folder, wid="tsc_hkl", **options):
    """The form-factor task on a copy of the epoxide's CIF and .hkl (no .xyz), density from DUSK."""
    for f in ("epoxide.cif", "epoxide.hkl"):
        shutil.copy(W.EXAMPLES / "epoxide_xyz" / f, folder)
    p = W.WorkflowPanel(DEFS[wid])
    p.set_option("source", "dusk")
    for k, v in options.items():
        p.set_option(k, v)
    p.set_input("cif", folder / "epoxide.cif")
    if "hkl" in p.files:
        p.set_input("hkl", folder / "epoxide.hkl")
    return p


def xyz_atoms(path):
    return [(l.split()[0], *map(float, l.split()[1:])) for l in Path(path).read_text().splitlines()[2:]]


def move_o1(cif, dx):
    """The CIF as a refinement cycle leaves it: O1 moved along x, the file rewritten (newer)."""
    text = cif.read_text()
    old = next(l for l in text.splitlines() if l.startswith(" O1 O "))
    x = float(old.split()[2].split("(")[0])
    cif.write_text(text.replace(old, old.replace(old.split()[2], f"{x + dx:.5f}")))
    t = time.time() + 2
    os.utime(cif, (t, t))


@pytest.mark.parametrize("wid", ["tsc_hkl", "tsc_dmin", "tsc_rifit"])
def test_a_form_factor_task_takes_its_molecule_from_the_cif(wid, tmp_path):
    p = har_panel(tmp_path, wid)
    assert p.cif_mode() and p.problems() == [] and p.slots["xyz"].isHidden() and not p.mol_cif.isHidden()
    assert p.mol_line.text() == "Molecule: from epoxide.cif (7 atoms), rebuilt on every Run."
    assert not (tmp_path / "epoxide_from_cif.xyz").exists()  # written on Run, not while the panel is filled in
    assert p.structure() == str(tmp_path / "epoxide.cif")  # until then the view shows the CIF
    assert p.argv()[:2] == ["-wfn", "epoxide_from_cif_r2scan_def2-svp_water.owf.fchk"]  # refinements: in water by default
    p.run_btn.click()
    assert p.structure() == str(tmp_path / "epoxide_from_cif.xyz")
    assert [x for a in xyz_atoms(tmp_path / "epoxide_from_cif.xyz") for x in a[1:]] == \
        pytest.approx([x for a in xyz_atoms(W.EXAMPLES / "epoxide_xyz/epoxide.xyz") for x in a[1:]], abs=2e-3)
    p.set_option("source", "file")  # a wavefunction file: no molecule, and nothing said about one
    assert not p.cif_mode() and p.mol_cif.isHidden() and p.mol_line.isHidden()


def test_refinements_start_with_embis_in_water_and_the_other_tasks_in_vacuum():
    first = {w: {o["key"]: W.default(o) for o in d.get("options", [])} for w, d in DEFS.items()}
    assert {o["dusk_solvent"] for w, o in first.items() if "dusk_solvent" in o and DEFS[w]["group"] == "Refinement"} == {"water"}
    assert {o["dusk_solvent"] for w, o in first.items() if "dusk_solvent" in o and DEFS[w]["group"] != "Refinement"} == {"none"}
    assert {w for w, o in first.items() if o.get("partition") == "embis"} == {"har", "har_compare", "tsc_hkl", "tsc_dmin", "tsc_disorder"}
    # NoSpherA2's own default is Hirshfeld: the command has to say EMBIS although the option is untouched
    assert all("-embis" in W.chosen_for(DEFS[w], {**o, "wfn": "x.fchk"}) for w, o in first.items() if o.get("partition") == "embis")
    assert first["har_compare"]["solvents"] == ["none"]  # what is compared differs from the first refinement


def test_every_run_rebuilds_the_molecule_from_the_cif(tmp_path):
    p = har_panel(tmp_path)
    jobs = []
    p.runRequested.connect(jobs.append)
    p.run_btn.click()
    xyz, toml = tmp_path / "epoxide_from_cif.xyz", tmp_path / "epoxide_from_cif_r2scan_def2-svp_water.toml"
    first = xyz_atoms(xyz)
    assert jobs[0]["before"][0]["argv"] == ["-occ", toml.name] and toml.read_text().startswith(SRC.MARK)
    time.sleep(0.05)
    (tmp_path / "epoxide_from_cif_r2scan_def2-svp_water.owf.fchk").write_text("made")
    p.show_results([], True, "Took 1 s.")
    p.run_btn.click()  # the CIF did not change: the molecule is not rewritten and the wavefunction is reused
    assert jobs[1]["before"] == [] and p.reused
    p.show_results([], True, "Took 1 s.")
    move_o1(tmp_path / "epoxide.cif", 0.01)  # Olex2 wrote the refined CIF; the user only presses Run
    p.run_btn.click()
    now = xyz_atoms(xyz)
    assert xyz.read_text() == SRC.cif_molecule(tmp_path / "epoxide.cif")[0] and now[0] != first[0] and now[1:] == first[1:]
    # the same toml (so NoSpherA2 starts the SCF from the previous orbitals), but for the new molecule: it runs again
    assert jobs[2]["before"][0]["argv"] == ["-occ", toml.name] and not p.reused


def test_a_molecule_file_of_ones_own_is_kept(tmp_path):
    p = har_panel(tmp_path)
    own = tmp_path / "mine.xyz"
    shutil.copy(W.EXAMPLES / "epoxide_xyz/epoxide.xyz", own)
    p.set_input("xyz", own)  # Browse, a drop, From 3D view or an example
    assert not p.cif_mode() and not p.mol_cif.isChecked() and not p.slots["xyz"].isHidden()
    move_o1(tmp_path / "epoxide.cif", 0.01)
    assert p.problems() == [] and p.state()["xyz"] == str(own) and own.read_bytes() == (W.EXAMPLES / "epoxide_xyz/epoxide.xyz").read_bytes()
    assert "mine_r2scan" in p.argv()[1]
    p.mol_cif.setChecked(True)  # back to the CIF's
    assert p.cif_mode() and p.state()["xyz"] == str(tmp_path / "epoxide_from_cif.xyz")
    p.reset()
    assert not p.mol_own


def test_a_cif_newer_than_the_last_table_is_pointed_out(tmp_path):
    p = har_panel(tmp_path)
    (tmp_path / "experimental.tscb").write_text("table")
    p.set_option("acc", "1")
    assert "changed after the last table" not in p.mol_line.text()
    move_o1(tmp_path / "epoxide.cif", 0.01)
    p.set_option("acc", "2")
    assert p.mol_line.text().endswith("The CIF changed after the last table was written: Run makes a new one.")
    assert p.problems() == []  # a warning, Run stays on


def test_a_cif_changed_during_the_run_is_pointed_out(tmp_path):
    p, t = har_panel(tmp_path), time.time()
    p.run_btn.click()
    move_o1(tmp_path / "epoxide.cif", 0.01)
    (tmp_path / "experimental.tscb").write_text("table")
    os.utime(tmp_path / "experimental.tscb", (t + 60, t + 60))  # finished after the change
    p.show_results([], True, "Took 1 s.")
    assert p.problem.text() == "The CIF changed while the last table was being made: Run makes a new one."
    p.run_btn.click()
    p.show_results([], True, "Took 1 s.")
    assert p.problem.text().startswith("Finished ")


def test_the_choice_that_needs_orbitals_comes_back_with_them(tmp_path):
    p = W.WorkflowPanel(DEFS["basins"])
    k = next(o["key"] for o in p.opts.values() if any("needs" in c for c in o.get("choices", [])))
    was = next(c["value"] for c in p.opts[k]["choices"] if "needs" in c)
    p.set_option(k, was)
    p.set_option("source", "salted")
    other = p.values[k]
    assert other != was
    p.set_option("source", "file")
    assert p.values[k] == was
    p.set_option("source", "salted")
    p.apply_preset()  # the defaults: nothing of before comes back
    assert p.source() == "file" and p.values[k] == W.default(p.opts[k])


@pytest.mark.parametrize("cif, message", [
    ("disorder_zp2/ZP2.cif", "ZP2.cif has disorder parts: one molecule cannot hold them all. The task for those is "
                             "“Form factors for disorder and several molecules”."),
    ("copper_complex/test.cif", None),  # half the molecule on a special position: made whole by symmetry
])
def test_what_a_cif_gives_as_its_molecule(cif, message, tmp_path):
    shutil.copy(W.EXAMPLES / cif, tmp_path)
    p = W.WorkflowPanel(DEFS["tsc_dmin"])
    p.set_option("source", "dusk")
    p.set_input("cif", tmp_path / Path(cif).name)
    if message:
        assert p.problems()[0] == message + " Or untick “Take the molecule from the CIF” and give a molecule file."
        assert p.mol_line.text().startswith("Molecule: not from the CIF.")
    else:
        assert p.problems() == [] and p.mol_line.text() == "Molecule: from test.cif (36 atoms, 18 of them placed by symmetry), rebuilt on every Run."


def test_a_task_without_a_density_source_keeps_its_molecule_slot():
    p = W.WorkflowPanel(DEFS["tsc_iam"])  # the IAM table reads the .xyz itself: no CIF box
    assert not p._cif_task() and not p.cif_mode() and not hasattr(p, "mol_cif")


def test_a_cif_without_hydrogens_is_warned_about(tmp_path):
    cif = tmp_path / "noh.cif"
    cif.write_text("".join(l + "\n" for l in (W.EXAMPLES / "epoxide_xyz/epoxide.cif").read_text().splitlines() if not l.startswith(" H")))
    text, note, warn = SRC.cif_molecule(cif)
    assert note == "3 atoms" and warn.startswith("noh.cif has no hydrogen atoms")
    with pytest.raises(ValueError, match="no complete unit cell"):
        (tmp_path / "bad.cif").write_text("data_x\n_atom_site_fract_x 0.1\n")
        SRC.cif_molecule(tmp_path / "bad.cif")


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_har_cycle_from_the_cif_through_the_library(tmp_path):
    """Two cycles of the form-factor task with DUSK from the CIF alone: the second, after the CIF moved, starts its
    SCF from the first one's orbitals and writes a new table."""
    p = har_panel(tmp_path, dusk_basis="sto-3g", acc="1", dusk_method="hf")
    jobs = []
    p.runRequested.connect(jobs.append)
    for cycle in range(2):
        p.run_btn.click()
        (scf,), task = jobs[-1]["before"], jobs[-1]
        r = run_worker(p.cwd(), [*scf["argv"], "-out", "scf.log", "-no_date"])
        assert r.returncode == 0, r.stdout + r.stderr
        assert ("start guess: the orbitals of" in read_log(tmp_path / "NoSpherA2_OCC.log")) == (cycle == 1)
        run(p, task["argv"])
        p.show_results([], True, "Took 1 s.")
        assert (tmp_path / "experimental.tscb").stat().st_size > 100
        move_o1(tmp_path / "epoxide.cif", 0.005)
        p.set_option("acc", "1")
        assert "changed after the last table" in p.mol_line.text()


# ---- end to end through the library, per task and source -------------------------------------

# primary 3D result and the tables opened, per example run (as SHOWN in test_workflow.py)
SHOWN = {
    ("basins", "dusk"): ("NoSpherA2.log", ["alanine_r2scan_def2-svp.owf.qtaim_log", "alanine_r2scan_def2-svp.owf.eli_log"]),
    ("basins", "salted"): (None, ["alanine.qtaim_log"]),
    ("charges", "dusk"): (None, ["alanine_r2scan_def2-svp.owf.xyzq"]),
    ("convert_wfn", "dusk"): (None, []),
    ("deformation", "dusk"): ("alanine_r2scan_def2-svp.owf_HDEF_0.cube", []),
    ("deformation", "salted"): ("alanine_HDEF_0.cube", []),
    ("esp_surface", "dusk"): ("alanine_r2scan_def2-svp.owf_rho_esp.obj", []),
    ("esp_surface", "salted"): ("alanine_rho_esp.obj", []),
    ("fba", "dusk"): ("NoSpherA2.log", ["alanine_r2scan_def2-svp.owf.qtaim_log", "alanine_r2scan_def2-svp.owf.eli_log", "alanine_r2scan_def2-svp.owf.native.nbo.json",
                                        "alanine_r2scan_def2-svp.owf.rgbi_log", "alanine_r2scan_def2-svp.owf.partition_log",
                                        "alanine_r2scan_def2-svp.owf.fchk_bondwise_laplacian_0_1.dat"]),
    ("fukui", "dusk"): ("alanine_r2scan_def2-svp.owf_fukui_plus.cube", ["alanine_r2scan_def2-svp.owf_fukui.dat"]),
    ("igmh", "dusk"): ("alanine_r2scan_def2-svp.owf_IGMH_inter.cube", ["alanine_r2scan_def2-svp.owf.igmh_log"]),
    ("pio", "dusk"): ("alanine_r2scan_def2-svp.owf_PIO_1_A.cube", ["alanine_r2scan_def2-svp.owf.pio_log"]),
    ("maps", "dusk"): ("alanine_r2scan_def2-svp.owf_rho.cube", []),
    ("maps", "salted"): ("alanine_rho.cube", []),
    ("nbo", "dusk"): (None, ["alanine_r2scan_def2-svp.owf.native.nbo.json"]),
    ("nci", "dusk"): ("alanine_r2scan_def2-svp.owf_rdg.cube", []),
    ("nci", "salted"): ("alanine_rdg.cube", []),
    ("pda", "dusk"): (None, ["epoxide_r2scan_def2-svp.owf.pda.json"]),
    ("properties", "dusk"): (None, ["NoSpherA2.log"]),
    ("rgbi", "dusk"): (None, ["alanine_r2scan_def2-svp.owf.rgbi_log"]),
    ("tsc_dmin", "dusk"): (None, ["experimental.tscb"]),
    ("tsc_dmin", "salted"): (None, ["experimental.tscb"]),
    ("tsc_hkl", "dusk"): (None, ["experimental.tscb"]),
    ("tsc_hkl", "salted"): (None, ["experimental.tscb"]),
    ("tsc_rifit", "dusk"): (None, ["experimental.tscb"]),
}


def test_every_source_example_is_pinned():
    assert set(SHOWN) == set(CASES)
    assert all(src in DEFS[w].get("source_examples", {}) for w, src in CASES)


def run(p, argv):
    r = run_worker(p.cwd(), [*argv, "-out", "NoSpherA2.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr + (p.cwd() / "NoSpherA2.log").read_text(errors="replace")[-2000:]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid, src", CASES)
def test_source_example_runs_and_shows_its_results(wid, src, tmp_path):
    d = DEFS[wid]
    p = W.WorkflowPanel(d)
    p.set_option("source", src)
    if (ex := p.example()) is None:
        pytest.skip("no SALTED model of NoSpherA2's tests (NOS_REPO/tests/SALTED/Model) on this computer")
    shutil.copytree(W.EXAMPLES / ex["folder"], tmp_path / ex["folder"])
    p.load_example(tmp_path)
    assert p.values["source"] == src and p.problems() == []
    jobs = []
    p.runRequested.connect(jobs.append)
    t0 = time.time()
    p.run_btn.click()
    job = jobs[0]
    assert len(job["before"]) == (src == "dusk")
    for b in job["before"]:  # what the host runs first, as its own job
        run(p, b["argv"])
        assert Path(b["makes"]).stat().st_mtime >= t0 - 1
    t1 = time.time()
    run(p, job["argv"])
    if src == "salted":  # the density really came from the model, not from the bare geometry
        assert "Grisafi" in "".join(read_log(f) for f in p.cwd().glob("NoSpherA2*.log"))
    st = p.run_state
    outs = W.expected_outputs(d, st)
    assert outs
    for o in outs:
        assert list(p.cwd().glob(W.output_name(o, d, st))), o
    made = classify_outputs([p.cwd()], t1 - 1)
    p.show_results(made, True, "Took 1 s.")
    plan = p.display_plan(made)
    primary, tables = SHOWN[wid, src]
    assert [Path(e["path"]).name for e in plan if e["primary"]] == ([primary] if primary else [])
    assert [Path(e["path"]).name for e in plan if e["as"] == "table"] == tables
    assert all(Path(e["path"]).is_file() and Path(e.get("colour_by") or e["path"]).is_file() for e in plan)
    from nosgui.views import view_for  # every table opens as it does for a wavefunction file
    assert all(view_for(e["output"]) is not None for e in plan if e["as"] == "table" and e["path"].endswith(("_log", ".json", ".xyzq")))
    if src == "dusk":
        water = " in water" * (d["group"] == "Refinement")
        assert f"Wavefunction calculated with DUSK (r2SCAN/def2-SVP{water}, density fitting): converged in" in \
            p.findChildren(QtWidgets.QLabel, "outputLabel")[0].text()
    for x, carry in p.offered:  # every suggestion leads to a task that only lacks what its button says
        q = W.WorkflowPanel(DEFS[carry["target"]])
        q.apply_carry(carry)
        hinted = {i.get("missing") or f"Choose the {i['label'].lower()} file first." for i in q.wf["inputs"]
                  if i["label"].lower() in W.next_missing(x, carry)}
        if x.get("options") == {"maps": []}:  # "give the HOMO and LUMO numbers"
            hinted |= {r["message"] for r in q.wf["requires"]}
        assert set(q.problems()) <= hinted, (x["text"], q.problems())


@pytest.mark.skipif(not DLL.exists() or MODEL is None, reason="no DLL or no SALTED model of NoSpherA2's tests")
def test_model_check_colours_the_atoms_by_novelty(tmp_path):
    d = DEFS["salted_check"]
    shutil.copytree(W.EXAMPLES / "epoxide_xyz", tmp_path / "epoxide_xyz")
    p = W.WorkflowPanel(d)
    p.load_example(tmp_path)
    assert p.files["model"] == str(MODEL) and p.argv() == ["-SALTED_distance", str(MODEL), "epoxide.xyz"]
    t0 = time.time()
    run(p, p.argv())
    made = classify_outputs([p.cwd()], t0 - 1)
    p.run_state = dict(p.state())
    plan = p.display_plan(made)
    assert [(Path(e["path"]).name, e["as"], e["output"]["kind"]) for e in plan] == \
        [("epoxide_salted_distance.json", "table", "salted_distance")]
    from nosgui.views import view_for
    w = view_for(plan[0]["output"])
    got = []
    w.colourAtomsRequested.connect(lambda v, t, s: got.append((v, t)))
    QtWidgets.QApplication.processEvents()  # ticked by itself once the host has connected
    assert w.colour.isChecked() and got[-1][1] == "Novelty" and len(got[-1][0]) == 7
    assert [v > 0.1 for v in got[-1][0]] == [True, True, False, False, True, False, False]  # the ring atoms, not the H


# ---- the window chains DUSK's job and the task's -----------------------------------------------

from test_app import finished, make, wait  # noqa: E402,F401  (make is the window fixture)


def dusk_panel(w, **options):
    p = w.show_workflow("maps")
    p.set_option("source", "dusk")
    w.load_example(p)
    for k, v in options.items():
        p.set_option(k, v)
    return p


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_window_runs_dusk_then_the_task_as_one_run(make):
    w = make()
    p = dusk_panel(w)
    assert p.problems() == [] and Path(p.files["xyz"]).parent.name == "alanine"
    p.run_btn.click()
    assert wait(lambda: p.job == "running", 30000) and p.job_info == "Calculating the wavefunction (DUSK)…"
    assert finished(w, 2) and wait(lambda: p.job == "done", 30000), w.log.toPlainText()[-2000:]
    scf, task = w.queue.jobs
    assert scf["argv"][:2] == ["-occ", "alanine_r2scan_def2-svp.toml"] and scf["title"].startswith("Calculating the wavefunction (DUSK) for")
    assert task["argv"][:2] == ["-wfn", "alanine_r2scan_def2-svp.owf.fchk"] and task["status"] == "done"
    assert w.panel_jobs["maps"] == task["id"]
    assert wait(lambda: any(k.endswith("alanine_r2scan_def2-svp.owf_rho.cube") for k in w.scene.keys()), 30000)
    assert "converged in" in p.findChildren(QtWidgets.QLabel, "outputLabel")[0].text()
    p.findChildren(QtWidgets.QPushButton, "showButton")[0].click()  # its Show: the SCF's convergence in Results
    plot = w.results.widget(w.results.currentIndex())
    assert type(plot).__name__ == "ConvergencePlot" and plot.converged and len(plot.its) > 3
    assert w.results.tabText(w.results.currentIndex()) == "SCF convergence of alanine_r2scan_def2-svp.owf.fchk"
    p.run_btn.click()  # again: the wavefunction is reused, one job only
    assert finished(w, 3) and wait(lambda: p.job == "done", 30000) and len(w.queue.jobs) == 3
    assert p.findChildren(QtWidgets.QLabel, "outputLabel")[0].text().startswith("Using the wavefunction calculated before.")


def two_runs(w, folder):
    """Deformation with r2SCAN, then the ESP surface with PBE0, on one molecule: the second Run while the first SCF runs."""
    shutil.copy(W.EXAMPLES / "alanine/alanine.xyz", folder)
    for wid, method in (("deformation", "r2scan"), ("esp_surface", "pbe0")):
        p = w.show_workflow(wid)
        p.set_option("source", "dusk")
        p.set_option("dusk_method", method)
        if wid == "deformation":
            p.set_option("hdef", True)
        p.set_input("xyz", folder / "alanine.xyz")
        assert p.problems() == [], p.problems()
        p.run_btn.click()


def test_a_later_run_never_comes_between_an_scf_and_its_task(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = make()
    two_runs(w, tmp_path)
    d = w.panels["deformation"]  # changed while its SCF runs: the task is recorded as it was at Run
    shutil.copy(tmp_path / "alanine.xyz", tmp_path / "other.xyz")
    d.set_input("xyz", tmp_path / "other.xyz")
    d.set_option("radius", 3.0)
    order = []
    while (j := w.queue.current) is not None:
        order.append(j["argv"][:2])
        if j["argv"][0] == "-occ":  # DUSK names the wavefunction after the toml
            (tmp_path / j["argv"][1]).with_suffix(".owf.fchk").write_text("fchk")
        w.queue.runner.end()
        wait(lambda: w.queue.current is not None and w.queue.current is not j or not w.queue.runner.running() and
             not any(x["status"] == "queued" for x in w.queue.jobs), 5000)
    assert order == [["-occ", "alanine_r2scan_def2-svp.toml"], ["-wfn", "alanine_r2scan_def2-svp.owf.fchk"],
                     ["-occ", "alanine_pbe0_def2-svp.toml"], ["-wfn", "alanine_pbe0_def2-svp.owf.fchk"]], order
    assert [j["status"] for j in w.queue.jobs] == ["done"] * 4
    assert "r2scan" in (tmp_path / "alanine_r2scan_def2-svp.toml").read_text()
    meta = w.meta[w.queue.jobs[1]["id"]]
    assert meta["values"]["radius"] == 2.0 and meta["inputs"]["xyz"] == str(tmp_path / "alanine.xyz")
    assert meta["structure"] == str((tmp_path / "alanine.xyz").resolve())


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_two_dusk_runs_on_one_molecule_each_use_their_own_wavefunction(make, tmp_path):
    w = make()
    two_runs(w, tmp_path)
    assert finished(w, 4), [(j["title"], j["status"]) for j in w.queue.jobs]
    jobs = w.queue.jobs
    assert [j["status"] for j in jobs] == ["done"] * 4, [(j["title"], j.get("error")) for j in jobs]
    assert [j["argv"][:2] for j in jobs] == [["-occ", "alanine_r2scan_def2-svp.toml"], ["-wfn", "alanine_r2scan_def2-svp.owf.fchk"],
                                            ["-occ", "alanine_pbe0_def2-svp.toml"], ["-wfn", "alanine_pbe0_def2-svp.owf.fchk"]]
    names = {p.name for p in tmp_path.iterdir()}
    assert {"alanine_r2scan_def2-svp.owf.fchk", "alanine_pbe0_def2-svp.owf.fchk"} <= names
    assert any(n.startswith("alanine_r2scan_def2-svp.owf") and n.endswith(".cube") for n in names), names
    assert any(n.startswith("alanine_pbe0_def2-svp.owf") and n.endswith(".obj") for n in names), names


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_window_shows_a_failed_scf_as_the_tasks_failure(make):
    w = make()
    p = dusk_panel(w, dusk_charge=1)  # alanine with one electron less is no singlet
    assert p.problems() == ["47 electrons cannot have multiplicity 1: an odd count needs an even multiplicity (2, 4, 6 …). "
                            "Set Charge or Multiplicity."] and not p.run_btn.isEnabled()
    p._spin_problem = lambda: ""  # past the panel's own check: DUSK refuses it too
    p._changed()
    p.run_btn.click()
    assert finished(w) and wait(lambda: p.job == "failed", 30000)
    assert len(w.queue.jobs) == 1 and w.queue.jobs[0]["status"] == "failed"
    status = p.result_box.findChild(QtWidgets.QLabel, "resultStatus").text()
    assert "Calculating the wavefunction (DUSK) failed:" in status and "charge and multiplicity" in status
    # no row for a wavefunction that was never written
    assert not any("Wavefunction calculated" in l.text() for l in p.result_box.findChildren(QtWidgets.QLabel, "outputLabel"))
    assert p.result_box.findChild(QtWidgets.QPushButton, "logButton") is not None


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_window_cancel_during_the_scf_stops_both(make):
    w = make()
    p = dusk_panel(w)
    p.run_btn.click()
    assert p.run_btn.text() == "&Cancel"
    p.run_btn.click()
    assert finished(w) and wait(lambda: p.job == "cancelled", 30000)
    QtWidgets.QApplication.processEvents()
    assert [j["status"] for j in w.queue.jobs] == ["cancelled"]
