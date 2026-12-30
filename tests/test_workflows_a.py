"""Form-factor workflows (tsc_dmin, tsc_disorder, tsc_rifit, tsc_salted, tsc_tools): flags known to the schema,
parser details the generic tests do not see, and non-default settings run through the library."""
import json, os, re, shutil
import numpy as np
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, REPO, run_worker
from nosgui import workflow as W
from test_workflow import flat

IDS = ["tsc_dmin", "tsc_disorder", "tsc_rifit", "tsc_salted", "tsc_tools"]
TWIN = ["tsc_hkl", "tsc_dmin", "tsc_iam"]
DEFS = {i: W.validate(json.loads((W.WORKFLOWS / f"{i}.json").read_text(encoding="utf-8")), f"{i}.json")
        for i in [*IDS, "tsc_hkl", "tsc_iam"]}
SCHEMA = {f["flag"] for f in json.loads((W.HERE / "flags.json").read_text(encoding="utf-8"))}
MODEL = REPO / "tests/SALTED/Model/model.salted"


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def panel(wid, tmp_path, **options):
    d = DEFS[wid]
    shutil.copytree(W.EXAMPLES / d["example"]["folder"], tmp_path / d["example"]["folder"])
    p = W.WorkflowPanel(d)
    p.load_example(tmp_path)
    for k, v in options.items():
        p.set_option(k, v)
    return p


@pytest.mark.parametrize("wid", IDS)
def test_every_flag_is_in_the_schema(wid):
    assert W.workflow_flags(DEFS[wid]) <= SCHEMA  # build_argv silently drops the others


def test_index_box_is_six_numbers_and_stays_six_tokens(tmp_path):
    p = panel("tsc_dmin", tmp_path)
    p.findChild(QtWidgets.QLineEdit, "option_box").setText("-3 3 -3 3")
    assert "“Index range h k l”: -3 3 -3 3 does not look right." in p.problems()
    p.findChild(QtWidgets.QLineEdit, "option_box").setText("-3 3 -3 3 0 4")
    i = p.argv().index("-hkl_min_max")
    assert p.argv()[i:i + 7] == ["-hkl_min_max", "-3", "3", "-3", "3", "0", "4"]


LAW1, LAW2 = "1 0 0 0 -1 0 0 1 -2", "0 1 0 1 0 0 0 0 -1"  # LAW1 is tests.toml's sucrose_twin


@pytest.mark.parametrize("wid", TWIN)
def test_each_twin_law_is_a_flag_of_its_own(wid, tmp_path):
    p = panel(wid, tmp_path)
    box = p.findChild(QtWidgets.QLineEdit, "option_twin")
    box.setText("1 0 0 0 -1 0 0 1")
    assert "“Twin laws”: 1 0 0 0 -1 0 0 1 does not look right." in p.problems()
    box.setText(f"{LAW1}; {LAW2}")
    assert p.problems() == []
    a = p.argv()
    i = a.index("-twin")
    # NoSpherA2 reads nine numbers per -twin: one -twin with eighteen would silently drop the second law
    assert a[i:i + 20] == ["-twin", *LAW1.split(), "-twin", *LAW2.split()]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid, twin, n", [("tsc_hkl", f"{LAW1}; {LAW2}", 43), ("tsc_iam", LAW1, 6364)])
def test_twin_laws_add_their_reflections_to_the_table(wid, twin, n, tmp_path):
    p = panel(wid, tmp_path, twin=twin)  # without twin laws: 23 and 3318 reflections, LAW1 alone in tsc_hkl: 42
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, " ".join(p.argv()) + "\n" + r.stdout + r.stderr + log[-2000:]
    assert re.search(rf"reflections to be used:\s+{n}\b", log), log[-2000:]
    assert (p.cwd() / "experimental.tscb").exists()


def test_fragments_put_mult_charge_ecp_after_the_whole_list(tmp_path):
    p = panel("tsc_disorder", tmp_path)
    a = p.argv()
    assert a[a.index("-mtc"):] == ["-mtc", "ZP2_part1.gbw", "0.1", "ZP2_part2.gbw", "0.2",
                                   "-mtc_mult", "1", "1", "-mtc_charge", "0", "0", "-mtc_ECP", "0", "0"]
    p.set_option("frag", [{**r, "charge": c} for r, c in zip(p.values["frag"], ("-1", "2"))])
    assert p.problems() == [] and p.argv()[-6:-3] == ["-mtc_charge", "n1", "2"]  # a '-' would end the list
    p.set_option("mode", "own_cif")
    assert "-mtc" not in p.argv()
    p.set_option("frag", [])
    assert "Add one row per wavefunction under Fragments." in p.problems()


def test_choices_that_need_more_ask_for_it(tmp_path):
    r = panel("tsc_rifit", tmp_path, aux="other")
    assert "Fill in “Fitting basis names”." in r.problems()
    r.findChild(QtWidgets.QLineEdit, "option_aux_names").setText("auto_aux H def2-universal-jkfit")
    a = r.argv()
    assert a[a.index("-ri_fit"):a.index("-ri_fit") + 4] == ["-ri_fit", "auto_aux", "H", "def2-universal-jkfit"]
    s = panel("tsc_salted", tmp_path / "s", source="model")
    assert "-SALTED" in s.argv() and "-coef" not in s.argv()


def test_tables_labels_and_merge_order(tmp_path):
    p = panel("tsc_tools", tmp_path, task="merge", merged="tsc")
    p.set_input("table2", p.files["table"])
    a = p.argv()
    assert a == ["-old_tsc", "-merge", "fixture.tscb", "fixture.tscb"]  # -old_tsc must come before the one-shot


def test_table_tools_refuse_what_would_do_nothing_or_the_wrong_thing(tmp_path):
    p = panel("tsc_tools", tmp_path, task="labels")
    p.set_input("cif", "")  # the example gives it, so that the 3D view shows the table's molecule
    assert any("CIF" in s for s in p.problems()), p.argv()  # without it NoSpherA2 prints the help and exits 0
    p = panel("tsc_tools", tmp_path / "b", task="to_binary")  # the example table is already binary
    assert any("needs a .tsc file" in s for s in p.problems()), p.argv()
    p.set_input("table", tmp_path / "b/tsc_tables/fixture.tsc")
    p.set_option("task", "to_text")
    assert any("needs a .tscb file" in s for s in p.problems()), p.argv()
    p.set_input("table", tmp_path / "b/tsc_tables/fixture.tsc")  # the only way this file can go
    assert p.values["task"] == "to_binary" and p.problems() == [] and p.slots["table"].state.text() == "Ready. “Task” was set to “Text to binary”."
    p = panel("tsc_tools", tmp_path / "c", task="merge")
    assert "Choose the second table to merge." in p.problems(), p.argv()


# ---- non-default settings through the library ------------------------------------------------

CASES = [
    ("tsc_dmin", {"partition": "tfvc", "acc": "1", "box": "-3 3 -3 3 -3 3", "table": "tscb"}, {}),
    ("tsc_dmin", {"partition": "becke", "acc": "1", "mult": 1, "cpus": 2, "dmin": 2.0}, {}),
    ("tsc_disorder", {"frag": [{"wfn": "ZP2_part1.gbw", "parts": "0,1", "mult": "1", "charge": "0", "ecp": "0"},
                               {"wfn": "ZP2_part2.gbw", "parts": "0,2", "mult": "1", "charge": "0", "ecp": "0"}],
                      "acc": "1", "table": "tsc", "partition": "becke", "dmin": 1.2}, {}),
    ("tsc_disorder", {"mode": "own_cif", "acc": "1", "dmin": 1.2,
                      "cfrag": [{"wfn": "ZP2_part1.gbw", "cif": "ZP2.cif", "parts": "0.1", "mult": "1", "charge": "0", "ecp": "0"},
                                {"wfn": "ZP2_part2.gbw", "cif": "ZP2.cif", "parts": "0.2", "mult": "1", "charge": "0", "ecp": "0"}]},
     {"cif": ""}),
    ("tsc_rifit", {"aux": "def2", "restrain": "mulliken", "strength": 0.5, "table": "tshb", "dmin": 1.0}, {}),
    ("tsc_rifit", {"aux": "auto_h", "restrain": "tfvc", "lmax": "1", "coefs_only": True}, {}),
    ("tsc_iam", {"table": "tsc"}, {}),
    ("tsc_rifit", {"table": "tsc", "dmin": 1.0}, {}),
    ("tsc_salted", {"table": "tshb", "no_gpu": True}, {}),
    ("tsc_salted", {"table": "tsc", "dmin": 1.0, "charge": 0}, {}),
    ("tsc_tools", {"task": "labels"}, {"cif": "epoxide.cif"}),
    ("tsc_tools", {"task": "to_binary"}, {"table": "fixture.tsc"}),
    ("tsc_tools", {"task": "merge_nocheck"}, {"table2": "fixture.tscb", "table3": "fixture.tscb"}),
]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid, options, inputs", CASES, ids=[f"{c[0]}-{n}" for n, c in enumerate(CASES)])
def test_settings_run_and_make_the_declared_outputs(wid, options, inputs, tmp_path):
    p = panel(wid, tmp_path, **options)
    folder = tmp_path / DEFS[wid]["example"]["folder"]
    for k, name in inputs.items():
        p.set_input(k, str(folder / name) if name else "")
    for k in {"frag", "cfrag"} & set(options):
        p.set_option(k, [{c: str(folder / v) if c in ("wfn", "cif") else v for c, v in r.items()} for r in options[k]])
    assert p.problems() == [] and p.cwd() == folder.resolve()  # with a CIF for each fragment the rows name it
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, " ".join(p.argv()) + "\n" + r.stdout + r.stderr + log[-2000:]
    if p.values.get("table") == "tsc":
        assert (p.cwd() / "experimental.tscb").is_file()  # the help says so, and no step converts the text to binary
    d = DEFS[wid]
    for o in W.expected_outputs(d, p.state()):
        assert list(p.cwd().glob(W.output_name(o, d, p.state()))), (o, " ".join(p.argv()))


@pytest.mark.skipif(not DLL.exists() or not MODEL.exists(), reason="needs the DLL and the SALTED test model (28 MB, not bundled)")
@pytest.mark.parametrize("options", [{"no_gpu": True}, {"no_gpu": True, "no_correction": True, "table": "tsc", "ecp": "1"}])
def test_salted_model_prediction(options, tmp_path):
    p = panel("tsc_salted", tmp_path, source="model", **options)
    p.set_input("coef", "")
    p.set_input("model", str(MODEL))
    assert p.problems() == []
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, " ".join(p.argv()) + "\n" + r.stdout + r.stderr + log[-2000:]
    for o in W.expected_outputs(DEFS["tsc_salted"], p.state()):
        assert list(p.cwd().glob(W.output_name(o, DEFS["tsc_salted"], p.state()))), o


def test_salted_asks_for_what_the_chosen_source_needs(tmp_path):
    p = panel("tsc_salted", tmp_path, source="folder")
    assert p.problems() == ["Choose the folder of SALTED models."] and "-coef" not in p.argv()
    p.set_input("model_dir", str(p.cwd()))
    assert p.problems() == [] and flat(p.chosen())["-SALTED"] == "."
    p.set_option("source", "model")
    assert p.problems() == ["Choose the SALTED model (.salted)."]


def test_rifit_cube_draws_saved_coefficients_instead_of_fitting(tmp_path):
    p = panel("tsc_rifit", tmp_path, cube=True)
    assert p.problems() == ["Choose the saved coefficients (.npy)."]
    p.set_input("coefs", str(p.cwd() / "RI_COEFS.npy"))
    a = p.argv()
    assert a[a.index("-ri_fit"):a.index("-ri_fit") + 2] == ["-ri_fit", "combo_basis_fit"]
    assert a[-2:] == ["-ri_cube", "RI_COEFS.npy"]  # one-shot: after the wavefunction and the fitting basis
    assert not {"-dmin", "-multipole_moments", "-write_ri_coefs", "-tshb", "-old_tsc"} & set(a)
    d = DEFS["tsc_rifit"]
    assert [W.output_name(o, d, p.state()) for o in W.expected_outputs(d, p.state())] == ["_PySCF_COEFS_rho.cube"]


def test_salted_cube_from_saved_coefficients_needs_their_basis(tmp_path):
    p = panel("tsc_salted", tmp_path, table="cube")
    assert p.problems() == []  # the example names cc-pvqz-jkfit; no reflections are asked for
    assert p.argv() == ["-wfn", "test_cysteine.xyz", "-cif", "test_cysteine.cif", "-coef", "test_cysteine.npy", "cc-pvqz-jkfit",
                        "-all_charges", "-no_gpu_salted", "-ri_cube", "test_cysteine.npy"]  # -coef names the basis -ri_cube needs
    p.set_option("coef_basis", "")
    p.set_option("table", "tscb")  # an .xyz has no basis set to generate one from
    assert p.problems() == ["Fill in “Fitting basis of the saved coefficients”."]
    p.set_option("table", "cube")
    assert p.problems() == ["Fill in “Fitting basis of the saved coefficients”."]
    p.set_option("source", "model")
    assert "“No table: a density map of the coefficients (.cube)” needs other settings." in p.problems()


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_cubes_of_saved_coefficients_through_the_library(tmp_path):
    p = panel("tsc_rifit", tmp_path, coefs_only=True)  # first the coefficients, then their map
    assert run_worker(p.cwd(), p.argv()).returncode == 0 and (p.cwd() / "RI_COEFS.npy").is_file()
    p.set_option("cube", True)
    p.set_input("coefs", str(p.cwd() / "RI_COEFS.npy"))
    s = panel("tsc_salted", tmp_path / "s", table="cube")
    for q, wid in ((p, "tsc_rifit"), (s, "tsc_salted")):
        assert q.problems() == []
        r = run_worker(q.cwd(), q.argv())
        log = (q.cwd() / "NoSpherA2.log").read_text(errors="replace")
        assert r.returncode == 0, " ".join(q.argv()) + "\n" + r.stdout + r.stderr + log[-2000:]
        n = len(np.load(q.cwd() / ("RI_COEFS.npy" if q is p else "test_cysteine.npy")))
        assert f"{n} vs. {n} ceofficients" in log  # the basis fits the coefficients
        electrons = float(re.search(r"Number of electrons: (\S+)", log)[1])
        assert abs(electrons - (24 if q is p else 64)) < 1.5, electrons  # epoxide, cysteine; the cube's coarse grid
        outs = W.expected_outputs(DEFS[wid], q.state())
        assert [o["key"] for o in outs] == ["cube"] and (q.cwd() / "_PySCF_COEFS_rho.cube").stat().st_size > 100000


@pytest.mark.skipif(not DLL.exists() or not MODEL.exists(), reason="needs the DLL and the SALTED test model (28 MB, not bundled)")
def test_salted_model_folder_prediction(tmp_path):
    p = panel("tsc_salted", tmp_path, source="folder", no_gpu=True)
    p.set_input("model_dir", str(MODEL.parent))
    assert p.problems() == []
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, " ".join(p.argv()) + "\n" + r.stdout + r.stderr + log[-2000:]
    assert (p.cwd() / "experimental.tscb").is_file()
