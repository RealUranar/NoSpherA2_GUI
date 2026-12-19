import copy, json, os, shutil, tomllib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, REPO, run_worker
from nosgui import workflow as W
from nosgui.forms import build_argv

DEFS = {d["id"]: d for d in W.load_workflows()}
TOML = REPO / "tests/tests.toml"


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def num(t):
    try:
        return repr(float(t))
    except ValueError:
        return t


def argv_map(argv):
    """-flag -> value tokens (numbers normalised; a repeated flag's values joined by ';')."""
    out, cur = {}, None
    for t in argv:
        if t.startswith("-") and num(t) == t:
            cur = t
            out[cur] = out[cur] + [";"] if cur in out else []
        else:
            out[cur].append(num(t))
    return {k: " ".join(v) for k, v in out.items()}


def case_map(args):
    return argv_map([x for k, v in args.items() for x in
                     [f"-{k}", *([] if v is True or v == "" else map(str, v) if isinstance(v, list) else [str(v)])]])


# toy definition: one option of every type, kept valid by validate() below
TOY = {
    "id": "toy", "title": "Toy", "summary": "s", "when": "w", "group": "Tools", "order": 1,
    "inputs": [
        {"key": "wfn", "label": "Wavefunction", "flag": "-wfn", "ext": [".gbw", ".wfx"], "required": True,
         "missing": "Choose a wavefunction file first."},
        {"key": "cif", "label": "CIF", "flag": "-cif", "ext": [".cif"]},
        {"key": "other", "label": "Other", "ext": [".gbw"]},
    ],
    "options": [
        {"key": "b", "label": "B", "type": "bool", "flag": "-old_tsc"},
        {"key": "n", "label": "N", "type": "int", "flag": "-acc", "default": 2, "min": 0, "max": 4},
        {"key": "x", "label": "X", "type": "float", "flag": "-resolution", "default": 0.1, "min": 0.01, "max": 1},
        {"key": "t", "label": "T", "type": "text", "flag": "-method"},
        {"key": "part", "label": "Part", "type": "choice", "choices": [
            {"value": "h", "label": "Hirshfeld"}, {"value": "b", "label": "Becke", "flags": {"-becke": ""}}]},
        {"key": "always", "label": "Always", "type": "choice", "emit_default": True, "choices": [
            {"value": "d", "label": "Diff", "flags": {"-density_difference": "{other} [{x}]"}},
            {"value": "n", "label": "None"}]},
        {"key": "maps", "label": "Maps", "type": "checks", "default": ["rho"], "items": [
            {"value": "rho", "label": "Rho", "flags": {"-rho": ""}}, {"value": "lap", "label": "Lap", "flags": {"-lap": ""}}]},
        {"key": "lap_only", "label": "Only with lap", "type": "bool", "flag": "-cubeb", "show_if": {"maps": "lap"}},
        {"key": "f", "label": "F", "type": "file", "flag": "-hkl", "ext": [".hkl"]},
        {"key": "atoms", "label": "Atoms", "type": "atoms", "flag": "-group", "base": 1, "sep": ","},
        {"key": "mo", "label": "MO", "type": "repeat", "flag": "-MO", "match": "\\d+|all"},
        {"key": "frag", "label": "Fragments", "type": "rows", "flag": "-mtc", "advanced": True, "columns": [
            {"key": "wfn", "label": "Wavefunction", "type": "file"}, {"key": "parts", "label": "Parts"},
            {"key": "mult", "label": "Mult", "flag": "-mtc_mult"}]},
    ],
    "outputs": [{"pattern": "{wfn.stem}_rho.cube", "kind": "cube", "label": "Density", "show_if": {"maps": "rho"}}],
    "next": [{"text": "Go on", "workflow": "maps", "carry": {"wfn": "wfn", "cif": "output:tsc"}}],
}


@pytest.fixture
def toy(tmp_path):
    for n in ("a.gbw", "b.gbw", "x.cif", "r.hkl", "notes.txt"):
        (tmp_path / n).write_text("x")
    p = W.WorkflowPanel(W.validate(copy.deepcopy(TOY)))
    p.set_input("wfn", tmp_path / "a.gbw")
    return p, tmp_path


# ---- schema ---------------------------------------------------------------------------------

def test_every_definition_loads_and_is_ordered():
    assert {"tsc_hkl", "maps", "basins"} <= set(DEFS)
    orders = [d["order"] for d in W.load_workflows()]
    assert orders == sorted(orders)


@pytest.mark.parametrize("change, message", [
    (lambda d: d.pop("when"), "missing when"),
    (lambda d: d["options"][0].update(flgs={}), "unknown field flgs"),
    (lambda d: d.update(group="Misc"), "group 'Misc' is not one of"),
    (lambda d: d["options"][1].update(type="integer"), "type 'integer' is not one of"),
    (lambda d: d["options"][1].update(default="2"), "default must be an int"),
    (lambda d: d["options"][1].update(default=9), "default 9 is outside min/max"),
    (lambda d: d["options"][4].update(default="m"), "is not among"),
    (lambda d: d["options"][5]["choices"][0]["flags"].update({"-x": "{nope}"}), "{nope} names no input or option"),
    (lambda d: d["options"][2].update(show_if={"zz": 1}), "show_if names 'zz'"),
    (lambda d: d["inputs"][0].update(ext=["gbw"]), "start with a dot"),
    (lambda d: d["inputs"][1].update(key="wfn"), "key used twice: wfn"),
    (lambda d: d["options"][3].pop("flag"), "no flag and no template uses it"),
    (lambda d: d["inputs"][0].update(required="yes"), "'required' must be a bool"),
    (lambda d: d["next"][0]["carry"].update(wfn="nothing"), "neither inputs nor"),
])
def test_broken_definitions_are_refused_with_a_readable_message(change, message):
    d = copy.deepcopy(TOY)
    change(d)
    with pytest.raises(W.WorkflowError) as e:
        W.validate(d, "toy.json")
    assert message in str(e.value) and str(e.value).startswith("toy.json")


def test_loader_checks_files_and_cross_references(tmp_path):
    d = copy.deepcopy(DEFS["basins"])
    (tmp_path / "basins.json").write_text(json.dumps(d))
    with pytest.raises(W.WorkflowError, match="unknown workflow 'maps'"):
        W.load_workflows(tmp_path)
    (tmp_path / "basins.json").write_text("{ nope")
    with pytest.raises(W.WorkflowError, match="basins.json: not valid JSON"):
        W.load_workflows(tmp_path)
    d["id"] = "other"
    d.pop("next")
    (tmp_path / "basins.json").write_text(json.dumps(d))
    with pytest.raises(W.WorkflowError, match="must match the file name"):
        W.load_workflows(tmp_path)


def test_workflow_flags_lists_every_flag():
    assert W.workflow_flags(DEFS["basins"]) == {"-eli_analysis", "-qtaim", "-topology", "-acc", "-eli_contributions", "-no_spin_eli"}
    assert {"-wfn", "-cif", "-hkl", "-all_charges", "-becke", "-old_tsc", "-ECP"} <= W.workflow_flags(DEFS["tsc_hkl"])
    assert {"-mtc", "-mtc_mult", "-density_difference"} <= W.workflow_flags(TOY)


# ---- examples reproduce tests.toml ----------------------------------------------------------

@pytest.mark.skipif(not TOML.exists(), reason=f"no {TOML}")
@pytest.mark.parametrize("wid", sorted(DEFS))
def test_example_reproduces_its_tests_toml_case(wid):
    d = DEFS[wid]
    case = tomllib.loads(TOML.read_text(encoding="utf-8"))[d["example"]["test"]]
    p = W.WorkflowPanel(d)
    p.load_example(W.EXAMPLES)
    assert p.problems() == []
    assert p.cwd() == (W.EXAMPLES / d["example"]["folder"]).resolve()
    ours, theirs = argv_map(p.argv()), case_map(case["args"])
    differs = d["example"].get("differs", {})
    assert all((f in ours) != (f in theirs) or ours[f] != theirs[f] for f in differs), "a 'differs' entry that does not differ"
    drop = lambda m: {k: v for k, v in m.items() if k not in differs}
    assert drop(ours) == drop(theirs)


# ---- problems -------------------------------------------------------------------------------

def test_problems_name_missing_and_wrong_inputs(tmp_path):
    p = W.WorkflowPanel(DEFS["tsc_hkl"])
    assert p.problems()[0] == "Choose a wavefunction file first."
    assert not p.findChild(QtWidgets.QPushButton, "runButton").isEnabled()
    assert p.findChild(QtWidgets.QLabel, "problemLabel").text() == "Choose a wavefunction file first."
    (tmp_path / "m.xyz").write_text("x")
    p.set_input("wfn", tmp_path / "m.xyz")
    p.set_input("cif", tmp_path / "gone.cif")
    assert p.problems() == ["m.xyz is a .xyz file; “Wavefunction” takes .gbw, .fchk, .fch, .wfx, .wfn, .molden, .ffn, .xtb.",
                            "gone.cif for “Structure (CIF)” does not exist (any more).",
                            "Choose the reflection file (.hkl)."]
    assert p.slots["wfn"].property("state") == "problem"
    m = W.WorkflowPanel(DEFS["maps"])
    m.set_option("maps", [])
    assert "Tick at least one map, or give an orbital number." in m.problems()
    m.set_option("mo", ["3"])
    assert "Tick at least one map, or give an orbital number." not in m.problems()


def test_working_folder_defaults_to_the_main_input_and_can_be_changed(toy):
    p, tmp = toy
    assert p.cwd() == tmp.resolve()
    p.folder.setText(str(tmp / "missing"))
    assert "The working folder under Advanced settings does not exist." in p.problems()
    p.folder.setText(str(tmp.parent))
    assert p.chosen()["-wfn"] == str(Path(tmp.name) / "a.gbw")


# ---- option types -> flags -----------------------------------------------------------------

def test_inputs_with_flags_are_relative_to_the_working_folder(toy):
    p, tmp = toy
    p.set_input("cif", tmp / "x.cif")
    assert p.chosen() == {"-wfn": "a.gbw", "-cif": "x.cif", "-rho": "", "-density_difference": ""}
    (tmp / "my dir").mkdir()
    (tmp / "my dir/c.cif").write_text("x")
    p.set_input("cif", tmp / "my dir/c.cif")
    assert p.chosen()["-cif"] == f'"{Path("my dir/c.cif")}"'
    assert build_argv({"-cif": p.chosen()["-cif"]}) == ["-cif", str(Path("my dir/c.cif"))]


def test_bool(toy):
    p, _ = toy
    p.set_option("b", True)
    assert p.chosen()["-old_tsc"] == ""


def test_int_and_float_only_when_not_default(toy):
    p, _ = toy
    assert "-acc" not in p.chosen() and "-resolution" not in p.chosen()
    p.set_option("n", 4)
    p.set_option("x", 0.25)
    assert p.chosen()["-acc"] == "4" and p.chosen()["-resolution"] == "0.25"
    assert p.findChild(QtWidgets.QSpinBox, "option_n").value() == 4


def test_text(toy):
    p, _ = toy
    p.findChild(QtWidgets.QLineEdit, "option_t").setText("rhf")
    assert p.chosen()["-method"] == "rhf"


def test_choice_flags_and_emit_default(toy):
    p, tmp = toy
    assert "-becke" not in p.chosen()
    p.findChild(QtWidgets.QComboBox, "option_part").setCurrentIndex(1)
    assert p.chosen()["-becke"] == ""
    # emit_default: the default choice still writes its flags; the [..] group stays out while x is default
    p.set_input("other", tmp / "b.gbw")
    assert p.chosen()["-density_difference"] == "b.gbw"
    p.set_option("x", 0.2)
    assert p.chosen()["-density_difference"] == "b.gbw 0.2"
    p.set_option("always", "n")
    assert "-density_difference" not in p.chosen()


def test_checks_and_show_if(toy):
    p, _ = toy
    assert "-rho" in p.chosen() and "-lap" not in p.chosen()
    p.set_option("lap_only", True)
    assert "-cubeb" not in p.chosen()  # hidden until Lap is ticked
    lap =next(c for c in p.findChildren(QtWidgets.QCheckBox) if c.text() == "Lap")
    lap.setChecked(True)
    assert {"-rho", "-lap", "-cubeb"} <= set(p.chosen())
    form, field, _ = p.rows["lap_only"]
    assert form.isRowVisible(field)


def test_file_option(toy):
    p, tmp = toy
    p.set_option("f", str(tmp / "r.hkl"))
    assert p.chosen()["-hkl"] == "r.hkl"
    p.set_option("f", str(tmp / "notes.txt"))
    assert "notes.txt is a .txt file; “F” takes .hkl." in p.problems()


def test_atoms_picked_in_3d_and_typed(toy):
    p, _ = toy
    asked = []
    p.pickRequested.connect(asked.append)
    p.findChild(QtWidgets.QPushButton, "pickButton").click()
    assert asked == ["atoms"]
    p.add_picked_atom(0)
    p.add_picked_atom(4)
    p.add_picked_atom(4)
    assert p.values["atoms"] == [0, 4] and p.chosen()["-group"] == "1,5"
    edit = p.findChild(QtWidgets.QLineEdit, "option_atoms")
    assert edit.text() == "1,5"
    edit.setText("2, x")
    assert "“Atoms”: x is not an atom number (numbers start at 1)." in p.problems()
    edit.setText("2 3")
    assert p.chosen()["-group"] == "2,3" and p.problems() == []


def test_repeat_repeats_the_flag(toy):
    p, _ = toy
    p.findChild(QtWidgets.QLineEdit, "option_mo").setText("3, 5")
    assert p.chosen()["-MO"] == "3;5"
    assert build_argv({"-MO": p.chosen()["-MO"]}) == ["-MO", "3", "-MO", "5"]
    p.findChild(QtWidgets.QLineEdit, "option_mo").setText("3 homo")
    assert "“MO”: homo is not allowed here." in p.problems()


def test_rows_fill_the_main_flag_and_per_column_flags(toy):
    p, tmp = toy
    p.set_option("frag", [{"wfn": str(tmp / "a.gbw"), "parts": "0.1", "mult": "1"},
                          {"wfn": str(tmp / "b.gbw"), "parts": "0.2", "mult": "2"}])
    c = p.chosen()
    assert c["-mtc"] == "a.gbw 0.1 b.gbw 0.2" and c["-mtc_mult"] == "1 2"
    assert p.findChild(QtWidgets.QTableWidget, "option_frag").rowCount() == 2
    p.findChild(QtWidgets.QPushButton, "addRowButton").click()
    assert "Fill in every cell of “Fragments”, or remove the empty row." in p.problems()


def test_positional_templates_drop_default_tails(tmp_path):
    d = DEFS["basins"]
    st = {"wfn": str(tmp_path / "e.gbw"), "analysis": "basins", "res": 0.05, "radius": 3.0}
    assert W.chosen_for(d, st, tmp_path) == {"-eli_analysis": "e.gbw"}
    assert W.chosen_for(d, {**st, "radius": 4.0}, tmp_path)["-eli_analysis"] == "e.gbw 0.05 4"
    assert W.chosen_for(d, {**st, "analysis": "topology", "acc": "4"}, tmp_path) == {"-topology": "e.gbw"}


# ---- drag and drop, results ----------------------------------------------------------------

def test_drop_assigns_by_extension_to_the_first_empty_slot(toy):
    p, tmp = toy
    got = p.drop_files([str(tmp / "b.gbw"), str(tmp / "x.cif"), str(tmp / "notes.txt")])
    assert got == {"other": str(tmp / "b.gbw"), "cif": str(tmp / "x.cif")}
    assert p.files["wfn"] == str(tmp / "a.gbw")
    assert "notes.txt" in p.drop_note.text()
    p.set_input("wfn", "")
    assert p.drop_files([str(tmp / "b.gbw")]) == {"wfn": str(tmp / "b.gbw")}


def test_show_results_lists_outputs_and_next_steps(toy):
    p, tmp = toy
    p.set_input("cif", tmp / "x.cif")
    shown, nexts = [], []
    p.showRequested.connect(shown.append)
    p.nextRequested.connect(lambda w, c: nexts.append((w, c)))
    outs = [{"kind": "cube", "path": str(tmp / "a_rho.cube"), "label": "Density"},
            {"kind": "tsc", "path": str(tmp / "experimental.tscb"), "label": "Table"}]
    p.show_results(outs, True, "Took 2 s.")
    assert "Finished." in p.findChild(QtWidgets.QLabel, "resultStatus").text()
    buttons = p.findChildren(QtWidgets.QPushButton, "showButton")
    assert len(buttons) == 2
    buttons[1].click()
    assert shown == [outs[1]]
    p.findChild(QtWidgets.QPushButton, "nextButton").click()
    assert nexts == [("maps", {"wfn": str(tmp / "a.gbw"), "cif": str(tmp / "experimental.tscb")})]
    p.show_results([], False, "Wavefunction does not exist")
    assert "The run failed." in p.findChild(QtWidgets.QLabel, "resultStatus").text()
    assert not p.findChildren(QtWidgets.QPushButton, "nextButton")


def test_run_emits_the_job_and_shows_the_command(toy):
    p, tmp = toy
    jobs = []
    p.runRequested.connect(jobs.append)
    p.findChild(QtWidgets.QPushButton, "runButton").click()
    assert jobs == [{"workflow": "toy", "argv": p.argv(), "cwd": tmp.resolve(), "title": "Toy"}]
    assert "a.gbw" in p.findChild(QtWidgets.QPlainTextEdit, "commandText").toPlainText()
    assert "Density (a_rho.cube)" in p.findChild(QtWidgets.QLabel, "produceLabel").text()


# ---- end to end through the library ----------------------------------------------------------

@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid", sorted(DEFS))
def test_example_runs_and_makes_the_declared_outputs(wid, tmp_path):
    d = DEFS[wid]
    shutil.copytree(W.EXAMPLES / d["example"]["folder"], tmp_path / d["example"]["folder"])
    p = W.WorkflowPanel(d)
    p.load_example(tmp_path)
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])  # the runner's default log name
    assert r.returncode == 0, r.stdout + r.stderr + (p.cwd() / "NoSpherA2.log").read_text(errors="replace")[-2000:]
    outs = W.expected_outputs(d, p.state())
    assert outs
    for o in outs:
        assert list(p.cwd().glob(W.output_name(o, d, p.state()))), o
