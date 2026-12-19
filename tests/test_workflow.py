import copy, json, os, shutil, tomllib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtCore, QtWidgets
from test_worker import DLL, REPO, run_worker
from nosgui import workflow as W
from nosgui.forms import build_argv

DEFS = {d["id"]: d for d in W.load_workflows()}
TOML = REPO / "tests/tests.toml"


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def flat(chosen):
    """chosen() with argument lists shown as text, for short comparisons."""
    return {k: v if isinstance(v, str) else " ".join(v) for k, v in chosen.items()}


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
@pytest.mark.parametrize("wid", sorted(w for w, d in DEFS.items() if "test" in d["example"]))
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


@pytest.mark.parametrize("wid", sorted(w for w, d in DEFS.items() if "test" not in d["example"]))
def test_example_without_a_tests_toml_case_says_how_it_was_verified(wid):
    ex = DEFS[wid]["example"]
    assert len(ex["verified"]) > 20 and "differs" not in ex
    p = W.WorkflowPanel(DEFS[wid])
    p.load_example(W.EXAMPLES)
    assert p.problems() == [] and p.cwd() == (W.EXAMPLES / ex["folder"]).resolve()


def test_example_needs_a_case_or_a_statement():
    d = copy.deepcopy(DEFS["basins"])
    d["example"].pop("test")
    with pytest.raises(W.WorkflowError, match="either 'test'"):
        W.validate(d, "basins.json")
    d["example"]["verified"] = "Checked by hand against AIMAll."
    W.validate(d, "basins.json")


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
    assert flat(p.chosen())["-wfn"] == str(Path(tmp.name) / "a.gbw")


# ---- option types -> flags -----------------------------------------------------------------

def test_inputs_with_flags_are_relative_to_the_working_folder(toy):
    p, tmp = toy
    p.set_input("cif", tmp / "x.cif")
    assert flat(p.chosen()) == {"-wfn": "a.gbw", "-cif": "x.cif", "-rho": "", "-density_difference": ""}
    (tmp / "my dir").mkdir()
    (tmp / "my dir/c.cif").write_text("x")
    p.set_input("cif", tmp / "my dir/c.cif")
    assert p.chosen()["-cif"] == [str(Path("my dir/c.cif"))]
    assert build_argv({"-cif": p.chosen()["-cif"]}) == ["-cif", str(Path("my dir/c.cif"))]


ODD = ["run#2", "my dir", "a;b", "it's", "say \"hi\"" if os.name != "nt" else "q'q", "Ünïcode", "end\\"]


@pytest.mark.parametrize("name", ODD)
def test_paths_from_inputs_are_one_argument_whatever_they_contain(name, tmp_path):
    """A picked path is never shell-split: # (shlex comment), spaces, ;, quotes, a trailing backslash, cp1252."""
    d = tmp_path / name.rstrip("\\")
    d.mkdir()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", d)
    st = {"wfn": str(d / "epoxide.gbw"), "maps": ["rho"], "res": 0.5}
    assert build_argv(W.chosen_for(DEFS["maps"], st, tmp_path))[:2] == ["-wfn", str(Path(d.name, "epoxide.gbw"))]
    assert build_argv(W.chosen_for(DEFS["maps"], st, tmp_path / "elsewhere"))[:2] == ["-wfn", str(d / "epoxide.gbw")]
    tpl = W.chosen_for(DEFS["basins"], {"wfn": str(d / "epoxide.gbw"), "analysis": "basins", "res": 0.05, "radius": 4.0}, tmp_path)
    assert build_argv(tpl) == ["-eli_analysis", str(Path(d.name, "epoxide.gbw")), "0.05", "4"]


def test_unc_path_is_one_argument():
    unc = r"\\localhost\no_share#2\my dir\epoxide.gbw"
    assert build_argv(W.chosen_for(DEFS["maps"], {"wfn": unc, "maps": ["rho"]}, None))[:2] == ["-wfn", unc]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_a_path_with_a_hash_runs(tmp_path):
    d = tmp_path / "run#2"
    d.mkdir()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", d)
    argv = build_argv(W.chosen_for(DEFS["maps"], {"wfn": str(d / "epoxide.gbw"), "maps": ["rho"], "res": 0.5}, tmp_path))
    r = run_worker(tmp_path, argv)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (d / "epoxide_rho.cube").exists() or (tmp_path / "epoxide_rho.cube").exists()


@pytest.mark.parametrize("text, args", [
    (r'-wfn D:\run#2\x.gbw', ["-wfn", r"D:\run#2\x.gbw"]),
    (r'"D:\my dir\" -x', [r"D:\my dir" + "\\", "-x"]),
    ('"D:\\a;b\\it\'s.gbw"', ["D:\\a;b\\it's.gbw"]),
    (r'"\\srv\share\run#2\x y.gbw"', [r"\\srv\share\run#2\x y.gbw"]),
    ("Ünïcode.gbw 1;2", ["Ünïcode.gbw", "1", "2"])])
def test_free_text_extra_arguments_keep_hash_and_backslashes(text, args):
    from nosgui.forms import split_args
    assert split_args(text) == args


def test_bool(toy):
    p, _ = toy
    p.set_option("b", True)
    assert flat(p.chosen())["-old_tsc"] == ""


def test_int_and_float_only_when_not_default(toy):
    p, _ = toy
    assert "-acc" not in flat(p.chosen()) and "-resolution" not in flat(p.chosen())
    p.set_option("n", 4)
    p.set_option("x", 0.25)
    assert flat(p.chosen())["-acc"] == "4" and flat(p.chosen())["-resolution"] == "0.25"
    assert p.findChild(QtWidgets.QSpinBox, "option_n").value() == 4


def test_text(toy):
    p, _ = toy
    p.findChild(QtWidgets.QLineEdit, "option_t").setText("rhf")
    assert flat(p.chosen())["-method"] == "rhf"


def test_choice_flags_and_emit_default(toy):
    p, tmp = toy
    assert "-becke" not in flat(p.chosen())
    p.findChild(QtWidgets.QComboBox, "option_part").setCurrentIndex(1)
    assert flat(p.chosen())["-becke"] == ""
    # emit_default: the default choice still writes its flags; the [..] group stays out while x is default
    p.set_input("other", tmp / "b.gbw")
    assert flat(p.chosen())["-density_difference"] == "b.gbw"
    p.set_option("x", 0.2)
    assert flat(p.chosen())["-density_difference"] == "b.gbw 0.2"
    p.set_option("always", "n")
    assert "-density_difference" not in flat(p.chosen())


def test_checks_and_show_if(toy):
    p, _ = toy
    assert "-rho" in flat(p.chosen()) and "-lap" not in flat(p.chosen())
    p.set_option("lap_only", True)
    assert "-cubeb" not in flat(p.chosen())  # hidden until Lap is ticked
    lap =next(c for c in p.findChildren(QtWidgets.QCheckBox) if c.text() == "Lap")
    lap.setChecked(True)
    assert {"-rho", "-lap", "-cubeb"} <= set(flat(p.chosen()))
    form, field, _ = p.rows["lap_only"]
    assert form.isRowVisible(field)


def test_file_option(toy):
    p, tmp = toy
    p.set_option("f", str(tmp / "r.hkl"))
    assert flat(p.chosen())["-hkl"] == "r.hkl"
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
    assert p.values["atoms"] == [0, 4] and flat(p.chosen())["-group"] == "1,5"
    edit = p.findChild(QtWidgets.QLineEdit, "option_atoms")
    assert edit.text() == "1, 5"  # shown counted from 1, like the labels, whatever the flag's base
    edit.setText("2, x")
    assert "“Atoms”: x is not an atom (type labels like C1, or numbers counted from 1)." in p.problems()
    edit.setText("2 3")
    assert flat(p.chosen())["-group"] == "2,3" and p.problems() == []


def test_atoms_show_labels_and_emit_the_flags_numbering(toy):
    p, _ = toy
    p.set_atom_labels(["O1", "C2", "C3", "H4", "H5"])
    edit = p.findChild(QtWidgets.QLineEdit, "option_atoms")
    p.add_picked_atom(0)
    p.add_picked_atom(2)
    assert edit.text() == "O1, C3" and flat(p.chosen())["-group"] == "1,3"  # base 1
    edit.setText("c2, 4")
    assert p.values["atoms"] == [1, 3]
    edit.setText("C1")  # atom 1 is an oxygen
    assert "“Atoms”: C1 is not an atom" in p.problems()[0]
    edit.setText("C2-H4")
    assert p.values["atoms"] == [1, 2, 3]
    p.set_atom_labels([])
    assert edit.text() == "2, 3, 4"


def test_atoms_max_ranges_and_templates(tmp_path):
    d = W.validate({**copy.deepcopy(TOY), "options": [
        {"key": "one", "label": "One", "type": "atoms", "flag": "-hirsh", "max": 1},
        {"key": "two", "label": "Two", "type": "atoms", "ranges": True},
        {"key": "s", "label": "S", "type": "choice", "emit_default": True, "choices": [
            {"value": "a", "label": "A", "flags": {"-calc_dens_1D": "{two} 100"}}]}], "outputs": []})
    p = W.WorkflowPanel(d)
    p.set_input("wfn", tmp_path / "a.gbw")
    p._pick("one")
    p.add_picked_atom(3)
    p.add_picked_atom(5)  # one atom at most: the new pick replaces the old
    assert p.values["one"] == [5] and flat(p.chosen())["-hirsh"] == "5"
    p.findChild(QtWidgets.QLineEdit, "option_one").setText("1 2")
    assert "“One”: pick at most 1 atom." in p.problems()
    p.set_option("two", [0, 2, 3, 4, 7, 8])
    assert flat(p.chosen())["-calc_dens_1D"] == "0,2-4,7,8 100"  # runs of three or more as ranges


def test_repeat_repeats_the_flag(toy):
    p, _ = toy
    p.findChild(QtWidgets.QLineEdit, "option_mo").setText("3, 5")
    assert flat(p.chosen())["-MO"] == "3;5"
    assert build_argv({"-MO": flat(p.chosen())["-MO"]}) == ["-MO", "3", "-MO", "5"]
    p.findChild(QtWidgets.QLineEdit, "option_mo").setText("3 homo")
    assert "“MO”: homo is not allowed here." in p.problems()


def test_orbitals_are_typed_from_1_in_every_task_and_written_in_the_flags_numbering(tmp_path):
    st = {"wfn": str(tmp_path / "e.gbw"), "maps": [], "mo": ["12", "all"]}
    assert build_argv(W.chosen_for(DEFS["maps"], st, tmp_path))[2:] == ["-MO", "11", "-MO", "all"]  # -MO counts from 0
    p = W.WorkflowPanel(DEFS["maps"])
    p.findChild(QtWidgets.QLineEdit, "option_mo").setText("0")
    assert "“Orbital numbers (HOMO = N/2 for N electrons)”: 0 is not allowed here." in p.problems()


def test_rows_fill_the_main_flag_and_per_column_flags(toy):
    p, tmp = toy
    p.set_option("frag", [{"wfn": str(tmp / "a.gbw"), "parts": "0.1", "mult": "1"},
                          {"wfn": str(tmp / "b.gbw"), "parts": "0.2", "mult": "2"}])
    c = flat(p.chosen())
    assert c["-mtc"] == "a.gbw 0.1 b.gbw 0.2" and c["-mtc_mult"] == "1 2"
    assert p.findChild(QtWidgets.QTableWidget, "option_frag").rowCount() == 2
    p.findChild(QtWidgets.QPushButton, "addRowButton").click()
    assert "Fill in every cell of “Fragments”, or remove the empty row." in p.problems()


ROWS = {**TOY, "outputs": [], "options": [
    {"key": "frag", "label": "Fragments", "type": "rows", "flag": "-eqc_frag", "columns": [
        {"key": "atoms", "label": "Atoms", "type": "atoms", "ranges": True, "help": "Atoms of the fragment."},
        {"key": "charge", "label": "Charge", "type": "int", "default": 0},
        {"key": "ecp", "label": "ECP", "type": "choice", "choices": [{"value": "0", "label": "None"}, {"value": "2", "label": "xTB"}]},
        {"key": "wfn", "label": "File", "type": "file", "flag": "-mtc_mult"}]}]}


def test_rows_columns_have_types_defaults_help_and_grow(tmp_path):
    (tmp_path / "f.gbw").write_text("x")
    p = W.WorkflowPanel(W.validate(copy.deepcopy(ROWS)))
    p.set_input("wfn", tmp_path / "f.gbw")
    t = p.findChild(QtWidgets.QTableWidget, "option_frag")
    add = p.findChild(QtWidgets.QPushButton, "addRowButton")
    assert add.accessibleName() == "Add a row to Fragments"
    assert p.findChild(QtWidgets.QPushButton, "removeRowButton").accessibleName() == "Remove the selected row from Fragments"
    assert t.horizontalHeaderItem(0).toolTip() == "Atoms of the fragment."
    h0 = t.height()
    for _ in range(4):
        add.click()
    assert t.height() > h0 and p.values["frag"][0] == {"atoms": [], "charge": "0", "ecp": "0", "wfn": ""}
    p.set_option("frag", [{"atoms": [0, 1, 2], "charge": "x", "ecp": "2", "wfn": str(tmp_path / "f.gbw")}])
    assert "“Fragments”, row 1: “Charge” must be a whole number, not x." in p.problems()
    t.cellWidget(0, 2).setCurrentIndex(0)
    t.item(0, 1).setText("-1")
    assert flat(p.chosen()) == {"-wfn": "f.gbw", "-eqc_frag": "0-2 -1 0", "-mtc_mult": "f.gbw"}
    p.set_atom_labels(["C1", "C2", "C3", "H4"])
    assert t.item(0, 0).text() == "C1, C2, C3"
    t.selectRow(0)
    asked = []
    p.pickRequested.connect(asked.append)
    p.findChild(QtWidgets.QPushButton, "pickButton").click()
    p.add_picked_atom(3)
    assert asked == ["frag"] and p.values["frag"][0]["atoms"] == [0, 1, 2, 3]
    t.item(0, 0).setText("C1, Q9")
    assert "“Fragments”: Q9 is not an atom" in p.problems()[0]


def test_positional_templates_drop_default_tails(tmp_path):
    d = DEFS["basins"]
    st = {"wfn": str(tmp_path / "e.gbw"), "analysis": "basins", "res": 0.05, "radius": 3.0}
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-eli_analysis": "e.gbw"}
    assert flat(W.chosen_for(d, {**st, "radius": 4.0}, tmp_path))["-eli_analysis"] == "e.gbw 0.05 4"
    assert flat(W.chosen_for(d, {**st, "analysis": "topology", "acc": "4"}, tmp_path)) == {"-topology": "e.gbw"}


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


def test_run_checks_again_on_click_and_says_what_went_missing(toy):
    p, tmp = toy
    jobs = []
    p.runRequested.connect(jobs.append)
    assert p.run_btn.isEnabled()
    os.remove(tmp / "a.gbw")
    p.run_btn.click()
    assert jobs == [] and not p.run_btn.isEnabled()
    assert p.problem.text() == "a.gbw for “Wavefunction” does not exist (any more)."


# ---- conditions, folders, editors, carry ---------------------------------------------------------

MODES = {**TOY, "inputs": [
    {"key": "wfn", "label": "Wavefunction", "ext": [".gbw", ".cube", ".cubeb"], "required": {"mode": "wfn"},
     "show_if": {"mode": ["wfn", "bin"]}, "editor": "xcw"},
    {"key": "xyz", "label": "Molecule", "ext": [".xyz"], "required": True, "show_if": {"mode": "xyz"}},
    {"key": "model", "label": "Model folder", "kind": "folder", "flag": "-SALTED", "show_if": {"mode": "xyz"}}],
    "options": [
        {"key": "mode", "label": "Mode", "type": "choice", "emit_default": True, "choices": [
            {"value": "wfn", "label": "From the wavefunction", "flags": {"-rdg": "{wfn} [{coef}]"}},
            {"value": "xyz", "label": "Quick", "flags": {"-promol_nci": "{xyz}"}},
            {"value": "bin", "label": "To binary", "flags": {"-cube_convert": "{wfn}"}, "show_if": {"wfn": {"ext": [".cube"]}}}]},
        {"key": "coef", "label": "Coefficients", "type": "file", "ext": [".npy"]}],
    "requires": [{"any": ["model"], "message": "Choose the model folder."}],
    "outputs": [{"pattern": "{wfn.stem}.cubeb", "kind": "cube", "label": "Binary", "show_if": {"wfn": {"ext": [".cube"]}}},
                {"pattern": "{wfn.stem}_rdg.cube", "kind": "cube", "label": "RDG", "show_if": {"mode": "wfn"}}],
    "next": [{"text": "Go on", "workflow": "maps", "carry": {"a": "output:cube", "b": "output:cube:last", "c": "output:cube:x_*.cube"}}]}


@pytest.fixture
def modes(tmp_path):
    for n in ("a.gbw", "m.xyz", "c.npy", "r.cube", "r.cubeb"):
        (tmp_path / n).write_text("x")
    (tmp_path / "model").mkdir()
    return W.WorkflowPanel(W.validate(copy.deepcopy(MODES))), tmp_path


def test_file_option_without_flag_feeds_its_template(modes):
    p, tmp = modes
    p.set_input("wfn", tmp / "a.gbw")
    p.set_option("coef", str(tmp / "c.npy"))  # used to raise KeyError
    assert flat(p.chosen()) == {"-rdg": "a.gbw c.npy"}


def test_inputs_follow_the_chosen_mode(modes):
    p, tmp = modes
    assert p.problems() == ["Choose the wavefunction file first."]
    assert not p.slots["xyz"].isVisibleTo(p) and p.slots["wfn"].isVisibleTo(p)
    p.set_input("wfn", tmp / "a.gbw")
    p.set_option("mode", "xyz")
    # the wavefunction is hidden now: not emitted, not the working folder, not asked for; the requirement counts now
    assert p.problems() == ["Choose the molecule file first.", "Choose the model folder."]
    assert p.cwd() is None and "-rdg" not in flat(p.chosen())
    p.set_input("xyz", tmp / "m.xyz")
    p.set_input("model", tmp / "nothing")
    assert p.problems() == ["The folder nothing for “Model folder” does not exist (any more)."]
    assert p.drop_files([str(tmp / "model")]) == {"model": str(tmp / "model")}
    assert p.problems() == [] and flat(p.chosen()) == {"-SALTED": "model", "-promol_nci": "m.xyz"}


def test_run_needs_a_working_folder_when_no_input_gives_one(tmp_path):
    d = W.validate({**copy.deepcopy(TOY), "inputs": [{"key": "cif", "label": "CIF", "ext": [".cif"], "flag": "-cif"}],
                    "options": [], "outputs": [], "next": []})
    p = W.WorkflowPanel(d)
    assert p.problems() == ["Choose a working folder under Advanced settings: no input file says where to run."]
    assert not p.run_btn.isEnabled()
    p.folder.setText(str(tmp_path))
    assert p.problems() == [] and p.cwd() == tmp_path


def test_choices_and_outputs_can_test_a_file_extension(modes):
    p, tmp = modes
    p.set_input("wfn", tmp / "r.cubeb")
    p.set_option("mode", "bin")
    assert p.problems() == ["“To binary” needs a .cube file as “Wavefunction”."] and "-cube_convert" not in flat(p.chosen())
    p.set_input("wfn", tmp / "r.cube")
    assert flat(p.chosen()) == {"-cube_convert": "r.cube"}
    assert [o["label"] for o in W.expected_outputs(p.wf, p.state())] == ["Binary"]


def test_editor_button_asks_the_host(modes):
    p, _ = modes
    edit = p.findChild(QtWidgets.QPushButton, "editButton")
    assert not edit.isVisibleTo(p)  # nobody listens yet
    got = []
    p.editRequested.connect(lambda k, e: got.append((k, e)))
    p._changed()
    assert edit.isVisibleTo(p)
    edit.click()
    assert got == [("wfn", "xcw")]


def test_carry_picks_first_last_or_by_pattern(modes):
    p, tmp = modes
    outs = [{"kind": "cube", "path": str(tmp / n)} for n in ("x_0003.cube", "x_0001.cube", "x_0002.cube", "y.cube")]
    p.show_results(outs, True, "Took 0 s.")
    assert p.carry(p.wf["next"][0]) == {"a": str(tmp / "x_0003.cube"), "b": str(tmp / "y.cube"), "c": str(tmp / "x_0003.cube")}
    assert "Took under a second." in p.findChild(QtWidgets.QLabel, "resultStatus").text()


def test_example_files_and_rows_are_found_in_the_example_folder():
    p = W.WorkflowPanel(DEFS["tsc_disorder"])
    p.load_example(W.EXAMPLES)
    folder = W.EXAMPLES / "disorder_zp2"
    assert {r["wfn"] for r in p.values["frag"]} == {str(folder / "ZP2_part1.gbw"), str(folder / "ZP2_part2.gbw")}
    assert flat(p.chosen())["-mtc"] == "ZP2_part1.gbw 0.1 ZP2_part2.gbw 0.2"


# ---- host hooks -----------------------------------------------------------------------------------

def test_example_root_and_signal_for_the_host(tmp_path):
    shutil.copytree(W.EXAMPLES / "epoxide", tmp_path / "epoxide")
    p = W.WorkflowPanel(DEFS["basins"], examples_root=tmp_path)
    asked = []
    p.exampleRequested.connect(lambda: asked.append(1))
    p.findChild(QtWidgets.QPushButton, "exampleButton").click()
    assert asked == [1] and p.cwd() == (tmp_path / "epoxide").resolve()
    p.set_examples_root(None)
    p.findChild(QtWidgets.QPushButton, "exampleButton").click()
    assert p.cwd() != (tmp_path / "epoxide").resolve()  # a fresh temporary copy


def test_example_without_a_host_uses_one_temporary_copy_removed_with_the_panel():
    p = W.WorkflowPanel(DEFS["basins"])
    button = p.findChild(QtWidgets.QPushButton, "exampleButton")
    button.click()
    first = p.cwd()
    button.click()
    assert p.cwd() == first and first.is_dir()
    p.deleteLater()
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert not first.parent.exists()


def test_the_example_copy_follows_the_bundled_files(tmp_path):
    from nosgui.project import example_root
    root = example_root("epoxide", tmp_path)
    cif = root / "epoxide/epoxide.cif"
    cif.write_text("stale")
    (root / "epoxide/epoxide_rho.cube").write_text("a result")
    example_root("epoxide", tmp_path)
    assert cif.read_bytes() == (W.EXAMPLES / "epoxide/epoxide.cif").read_bytes()
    assert (root / "epoxide/epoxide_rho.cube").read_text() == "a result"  # results are never touched


def test_host_can_block_run_and_ready_is_not_a_problem(toy):
    p, _ = toy
    label = p.findChild(QtWidgets.QLabel, "problemLabel")
    assert label.text() == "Ready to run." and label.property("state") == "ok"
    p.set_blocked("The NoSpherA2 library was not found.")
    assert not p.run_btn.isEnabled() and label.text() == "The NoSpherA2 library was not found."
    assert label.property("state") == "problem"
    p.set_blocked(None)
    assert p.run_btn.isEnabled()


def test_failed_run_marks_run_failed_and_offers_the_log(toy):
    p, _ = toy
    logs = []
    p.logRequested.connect(lambda: logs.append(1))
    p.run_btn.click()
    p.show_results([], False, "Wavefunction does not exist.")
    head, badge, _, status, *_ = p.steps[2]
    assert head.property("state") == "problem" and badge.text() == "!" and status.text() == "Failed"
    assert p.run_btn.isEnabled()
    p.findChild(QtWidgets.QPushButton, "logButton").click()
    assert logs == [1]
    p.show_results([], True, "Took 3 s.")
    assert p.steps[2][0].property("state") == "done"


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


def test_finished_run_says_so_until_something_changes(toy):
    p, tmp = toy
    p.findChild(QtWidgets.QPushButton, "runButton").click()
    assert p.problem.text() == "Ready to run." and "again" not in p.run_btn.text()  # running: no result yet
    p.show_results([{"kind": "cube", "path": str(tmp / "a_rho.cube"), "label": "Density"}], True, "Took 2 s.")
    assert p.problem.text().startswith("Finished just now.") and p.run_btn.text() == "&Run again"
    p.finished -= 75
    p._changed()
    assert p.problem.text() == "Finished 1 min ago. Run again to recompute."
    p.set_input("cif", tmp / "x.cif")
    assert p.problem.text() == "Ready to run." and p.run_btn.text() == "&Run"


def test_adjust_the_look_per_drawn_output(toy):
    p, tmp = toy
    asked = []
    p.adjustRequested.connect(asked.append)
    outs = [{"kind": "cube", "path": str(tmp / "a_rho.cube"), "label": "Density"},
            {"kind": "tsc", "path": str(tmp / "experimental.tscb"), "label": "Table"}]
    p.show_results(outs, True, "Took 2 s.")
    buttons = p.findChildren(QtWidgets.QPushButton, "adjustButton")
    assert len(buttons) == 1
    buttons[0].click()
    assert asked == [outs[0]]


def test_a_finished_run_without_its_declared_outputs_says_which_are_missing(toy):
    p, tmp = toy
    p.set_option("maps", ["rho"])
    p.show_results([{"kind": "log", "path": str(tmp / "NoSpherA2.log"), "label": "Log"}], True, "Took 3 s.")
    miss = p.findChild(QtWidgets.QLabel, "missingOutputs")
    assert miss is not None and "Density (a_rho.cube)" in miss.text()
    p.show_results([{"kind": "cube", "path": str(tmp / "a_rho.cube"), "label": "Density"}], True, "Took 3 s.")
    assert p.findChild(QtWidgets.QLabel, "missingOutputs") is None
