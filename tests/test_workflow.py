import copy, json, os, shutil, time, tomllib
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
    "outputs": [{"key": "rho", "pattern": "{wfn.stem}_rho.cube", "kind": "cube", "label": "Density", "show_if": {"maps": "rho"}}],
    "next": [{"text": "Go on", "workflow": "maps", "carry": {"wfn": "wfn", "cif": "output:tsc"}}],
}


@pytest.fixture
def toy(tmp_path):
    for n in ("a.gbw", "b.gbw", "x.cif", "r.hkl", "notes.txt"):
        (tmp_path / n).write_text("x" if n != "x.cif" else "_cell_length_a 5")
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
    (lambda d: d.update(display=[{"output": "nope", "as": "isosurface"}]), "['nope'] names no output key"),
    (lambda d: d.update(display=[{"output": "rho", "as": "volume"}]), "'as' is one of"),
    (lambda d: d.update(display=[{"output": "rho", "as": "table", "colour_by": "x"}]), "['x'] names no output key"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "primary": True}] * 2), "only one display entry"),
    (lambda d: d.update(display=[{"output": "rho", "as": "surface", "range": ["{nope}", 1]}]), "['nope'] names no input"),
    (lambda d: d.update(display=[{"output": "rho", "as": "surface", "pick": "middle"}]), "pick is first, last, all"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "layers": [{"isovalue": 1}]}]), "display[0]: a layer has no isovalue"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "layers": [1]}]), "a layer is an object"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "layers": {}}]), "'layers' must be a list"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "style": "wire"}]), "style is solid, mesh or dots"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "opacity": 3}]), "opacity is a number from 0 to 1"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "colours": {"up": "red"}}]), "a layer's colours are"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "layers": [{}, {"colour_by": "x"}]}]), "['x'] names no output key"),
    (lambda d: d.update(display=[{"output": "rho", "as": "surface", "layers": [{"colour_by": "rho"}]}]), "colour_by is for 'as': isosurface"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "cmap": "jet", "range": [0, 1]}]), "['cmap', 'range'] is for 'as': surface"),
    (lambda d: d.update(display=[{"output": "rho", "as": "isosurface", "layers": [{"iso": "x"}]}]), "a layer's iso is a number"),
    (lambda d: d.update(structure_from="xyz"), "structure_from is an input key or 'none'"),
    (lambda d: d["next"][0].update(show_if={"zz": 1}), "show_if names 'zz'"),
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
    with pytest.raises(W.WorkflowError, match="unknown workflow 'salted_check'"):  # the first: SALTED's check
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
    assert W.workflow_flags(DEFS["basins"]) == {"-eli_analysis", "-qtaim", "-topology", "-acc", "-eli_contributions", "-no_spin_eli", "-SALTED"}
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
    if p.example() is None:
        pytest.skip("the example takes the SALTED model of NoSpherA2's tests, which is not here")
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
    (tmp_path / "e.wfn").write_text("x")  # refused, and the note on the slot that says why comes with it
    n = W.WorkflowPanel(DEFS["nbo"])
    n.set_input("wfn", tmp_path / "e.wfn")
    assert n.problems()[0].endswith("takes .gbw, .fchk, .fch, .molden, .mp2nat, .nat. Needs the basis set of the calculation: "
                                    "ORCA .gbw, Gaussian .fchk or .molden, or ORCA's natural orbitals of a correlated run "
                                    "(.mp2nat, .mdci.nat). A .wfn or .wfx file cannot be used.")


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


def test_a_label_two_atoms_have_is_refused(toy):
    p, _ = toy
    p.set_atom_labels(["O1", "C1", "C1", "Ca1", "CA1", "C1-A"])
    edit = p.findChild(QtWidgets.QLineEdit, "option_atoms")
    edit.setText("C1")
    assert "“Atoms”: 2 atoms are called C1. Pick the atom in 3D, or type its number (2 or 3)." in p.problems()
    p.set_option("atoms", [0, 2])
    assert edit.text() == "O1, 3"  # a number names it for certain
    edit.setText("CA1, C1-A, 3")
    assert p.values["atoms"] == [4, 5, 2] and not p.errors["atoms"]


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
    assert "“Orbital numbers (closed shell: HOMO = N/2)”: 0 is not allowed here." in p.problems()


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
    p.nextRequested.connect(nexts.append)
    outs = [{"kind": "cube", "path": str(tmp / "a_rho.cube"), "label": "Density"},
            {"kind": "tsc", "path": str(tmp / "experimental.tscb"), "label": "Table"}]
    p.show_results(outs, True, "Took 2 s.")
    assert "Finished." in p.findChild(QtWidgets.QLabel, "resultStatus").text()
    buttons = p.findChildren(QtWidgets.QPushButton, "showButton")
    assert len(buttons) == 2
    buttons[1].click()
    assert shown == [outs[1]]
    assert [l.text() for l in p.findChildren(QtWidgets.QLabel, "outputLabel")] == \
        ["Density (a_rho.cube)", "Table (experimental.tscb)"]  # the definition's words where it declares the file
    p.findChild(QtWidgets.QPushButton, "nextButton").click()
    # the .tscb cannot go into the maps CIF slot: only what the target takes is carried
    assert nexts == [{"target": "maps", "inputs": {"wfn": str(tmp / "a.gbw")}, "options": {}}]
    p.show_results([], False, "Wavefunction does not exist")
    assert "The run failed." in p.findChild(QtWidgets.QLabel, "resultStatus").text()
    assert not p.findChildren(QtWidgets.QPushButton, "nextButton")


def test_run_emits_the_job_and_shows_the_command(toy):
    p, tmp = toy
    jobs = []
    p.runRequested.connect(jobs.append)
    p.findChild(QtWidgets.QPushButton, "runButton").click()
    assert jobs == [{"workflow": "toy", "argv": p.argv(), "cwd": tmp.resolve(), "title": "Toy", "before": [], "now": False, "stage": []}]
    assert p.findChild(QtWidgets.QCheckBox, "startNow").isHidden()  # shown only while another job runs
    p.set_job_state("idle")
    p.set_queue_busy(True)
    p.now.setChecked(True)
    p.run_btn.click()
    assert jobs[-1]["now"] is True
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
    assert p.carry(p.wf["next"][0])["inputs"] == {"a": str(tmp / "x_0003.cube"), "b": str(tmp / "y.cube"), "c": str(tmp / "x_0003.cube")}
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
@pytest.mark.parametrize("wid", sorted(w for w, d in DEFS.items() if "olex2" not in d))  # those: test_olex2.py
def test_example_runs_and_makes_the_declared_outputs(wid, tmp_path):
    from nosgui.results import classify_outputs
    d = DEFS[wid]
    shutil.copytree(W.EXAMPLES / d["example"]["folder"], tmp_path / d["example"]["folder"])
    p = W.WorkflowPanel(d)
    if p.example() is None:
        pytest.skip("the example takes the SALTED model of NoSpherA2's tests, which is not here")
    p.load_example(tmp_path)
    p.run_btn.click()  # the panel remembers what this run used
    t0 = time.time()
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])  # the runner's default log name
    assert r.returncode == 0, r.stdout + r.stderr + (p.cwd() / "NoSpherA2.log").read_text(errors="replace")[-2000:]
    outs = W.expected_outputs(d, p.state())
    assert outs
    for o in outs:
        assert list(p.cwd().glob(W.output_name(o, d, p.state()))), o
    # what is drawn first and which tables open, from the files this run really made
    made = classify_outputs([p.cwd()], t0 - 1)
    p.show_results(made, True, "Took 1 s.")
    plan = p.display_plan(made)
    primary, tables = SHOWN[wid]
    assert [Path(e["path"]).name for e in plan if e["primary"]] == ([primary] if primary else [])
    assert [Path(e["path"]).name for e in plan if e["as"] == "table"] == tables
    assert all(Path(e["path"]).is_file() and Path(e.get("colour_by") or e["path"]).is_file() for e in plan)
    # every suggestion offered leads to a task that only lacks what its button says
    for x, carry in p.offered:
        q = W.WorkflowPanel(DEFS[carry["target"]])
        q.apply_carry(carry)
        hinted = {i.get("missing") or f"Choose the {i['label'].lower()} file first." for i in q.wf["inputs"]
                  if i["label"].lower() in W.next_missing(x, carry)}
        if x.get("options") == {"maps": []}:  # "give the HOMO and LUMO numbers"
            hinted |= {r["message"] for r in q.wf["requires"]}
        assert set(q.problems()) <= hinted, (x["text"], q.problems())
        assert all(Path(v).exists() for v in carry["inputs"].values())  # a SALTED model can be a folder


# primary 3D result and the tables opened, per example run (M2 of docs/e2e-report.md: the right thing first)
SHOWN = {
    "basins": ("NoSpherA2.log", ["epoxide.qtaim_log", "epoxide.eli_log"]),
    "charges": (None, ["epoxide.xyzq"]),
    "convert_wfn": (None, []),
    "cube_tools": (None, ["sucrose_diff.cube_fractal_plot"]),
    "deformation": ("epoxide_HDEF_1.cube", []),  # the atom the example picked (C2), not atom 1
    "density_difference": ("HF_diff.cube", []),
    "eqc": (None, ["ethane.eqc_log"]),
    "igmh": ("epoxide_IGMH_inter.cube", ["epoxide.igmh_log"]),
    "pio": ("epoxide_PIO_1_A.cube", ["epoxide.pio_log"]),
    "pda": (None, ["water_casci.pda.json"]),
    "esp_surface": ("epoxide_rho_esp.obj", []),
    "fba": ("NoSpherA2.log", ["epoxide.qtaim_log", "epoxide.eli_log", "epoxide.native.nbo.json", "epoxide.rgbi_log",
                               "epoxide.partition_log", "epoxide.gbw_bondwise_laplacian_0_1.dat"]),
    "flint": (None, []),
    "fukui": ("epoxide_fukui_plus.cube", ["epoxide_fukui.dat"]),
    "har": (None, ["epoxide_har.log"]),
    "har_compare": (None, ["epoxide_compare.log"]),
    "hirshfeld_surface": ("Hirshfeld_surface_norm.obj", ["Hirshfeld_surface.dat"]),
    "ibo": ("epoxide_IBO_10.cube", ["NoSpherA2_cube.log"]),
    "interaction_energy": (None, ["interaction_energies.txt"]),
    "maps": ("epoxide_rho.cube", []),
    "nbo": (None, ["epoxide.native.nbo.json"]),
    "nci": ("unit_surrounding_nci.obj", ["unit_surrounding_values.dat"]),
    "polarizability": (None, ["polarizabilities.dat"]),
    "properties": (None, ["NoSpherA2.log"]),
    "rgbi": (None, ["nh3bh3.rgbi_log"]),
    "salted_check": (None, ["epoxide_salted_distance.json"]),
    "tsc_disorder": (None, ["experimental.tscb"]),
    "tsc_dmin": (None, ["experimental.tsc"]),
    "tsc_hkl": (None, ["experimental.tscb"]),
    "tsc_iam": (None, ["experimental.tscb"]),
    "tsc_rifit": (None, ["experimental.tscb"]),
    "tsc_salted": (None, ["experimental.tscb"]),
    "tsc_tools": (None, ["fixture.tsc"]),
    "xcw": (None, ["NoSpherA2.log", "NA2_0050000.tscb"]),  # the lambda table, then the last step's form factors
}


def test_every_definition_says_what_to_show():
    assert set(SHOWN) == set(DEFS)
    for d in DEFS.values():
        assert d.get("display"), d["id"]
        assert all("key" in o for o in d["outputs"]), d["id"]


def test_display_plan_resolves_against_the_files_made(tmp_path):
    d = DEFS["maps"]
    st = {"wfn": str(tmp_path / "e.gbw"), "maps": ["rho", "esp", "rdg"], "format": "cube", "mo": []}
    outs = [{"kind": "cube", "path": tmp_path / n} for n in ("e_esp.cube", "e_rdg.cube", "e_rho.cube", "e_signed_rho.cube")]
    plan = W.display_plan_for(d, st, outs)
    assert [(Path(e["path"]).name, e["as"], e["primary"]) for e in plan] == [
        ("e_rho.cube", "isosurface", True), ("e_esp.cube", "isosurface", False), ("e_rdg.cube", "isosurface", False)]
    assert Path(plan[0]["colour_by"]).name == "e_esp.cube" and Path(plan[2]["colour_by"]).name == "e_signed_rho.cube"
    assert plan[2]["iso"] == 0.5 and "range" not in plan[2]  # a cube's colour scale is the viewer's
    # without the ESP the density is drawn on its own; an output the run did not make is left out
    assert "colour_by" not in W.display_plan_for(d, {**st, "maps": ["rho"]}, outs[2:3])[0]
    assert W.display_plan_for(d, st, []) == []
    # how it is drawn: passed on, a layer's colouring output as its file (left out when the run made none)
    two = copy.deepcopy(d)
    two["display"][0] |= {"opacity": 0.4, "style": "mesh", "colours": {"+": "#00ff00"}, "both_signs": False,
                          "layers": [{}, {"iso": 0.01, "colour_by": "esp"}, {"colour_by": "eli"}]}
    first = W.display_plan_for(W.validate(two), st, outs)[0]
    assert (first["opacity"], first["style"], first["colours"], first["both_signs"]) == (0.4, "mesh", {"+": "#00ff00"}, False)
    assert first["layers"] == [{}, {"iso": 0.01, "colour_by": str(tmp_path / "e_esp.cube")}, {}]
    # a range taken from an option, a per-face column
    n = DEFS["nci"]
    st = {"unit": "u.xyz", "surround": "s.xyz", "method": "promol", "colour_max": 0.02}
    plan = W.display_plan_for(n, st, [{"kind": "surface", "path": "u_s_nci.obj"}, {"kind": "table", "path": "u_s_nci.dat"}])
    assert plan[0]["range"] == [-0.02, 0.02] and plan[0]["values"] == {"path": "u_s_nci.dat", "column": "signed_rho"}


def test_next_suggestions_are_checked_against_their_targets():
    d, maps = copy.deepcopy(DEFS["tsc_dmin"]), DEFS["maps"]
    assert W.carry_problems(d, {"text": "x", "workflow": "maps", "carry": {"wfn": "output:tsc"}}, maps) == \
        ["'output:tsc' (.tsc, .tscb) cannot go into 'wfn' (.gbw, .fchk, .fch, .wfx, .wfn, .molden, .ffn, .xtb)"]
    assert W.carry_problems(d, {"text": "x", "workflow": "maps", "carry": {"nope": "wfn"}}, maps) == ["carries into unknown input 'nope'"]
    assert W.carry_problems(d, {"text": "x", "workflow": "maps", "carry": {}, "options": {"format": "png"}}, maps) == \
        ['option \'format\' has no choice "png"']
    h = DEFS["hirshfeld_surface"]
    bare = {"text": "x", "workflow": "nci", "carry": {"unit": "asu", "surround": "pack"}}
    assert "which the target hides" in W.carry_problems(h, bare, DEFS["nci"])[0]  # nci opens in wavefunction mode
    assert W.carry_problems(h, {**bare, "options": {"method": "promol"}}, DEFS["nci"]) == []


def test_next_offers_only_what_this_run_can_give(tmp_path):
    for n in ("a.gbw", "u.xyz", "s.xyz", "experimental.tsc"):
        (tmp_path / n).write_text("x")
    p = W.WorkflowPanel(DEFS["nci"])
    p.set_input("wfn", tmp_path / "a.gbw")  # stale: hidden once the quick method is chosen
    p.set_option("method", "promol")
    p.set_input("unit", tmp_path / "u.xyz")
    p.set_input("surround", tmp_path / "s.xyz")
    p.run_btn.click()
    p.show_results([], True, "Took 1 s.")
    assert [c["target"] for _, c in p.offered] == ["hirshfeld_surface"]  # basins needs the wavefunction: not offered
    assert p.offered[0][1]["inputs"] == {"asu": str(tmp_path / "u.xyz"), "pack": str(tmp_path / "s.xyz")}
    t = W.WorkflowPanel(DEFS["tsc_dmin"])
    t.set_input("wfn", tmp_path / "a.gbw")
    t.set_option("table", "tsc")
    t.show_results([{"kind": "tsc", "path": str(tmp_path / "experimental.tsc")}], True, "")
    assert [(c["target"], c["options"]) for _, c in t.offered] == [("maps", {"maps": ["rho", "def"]})]  # no conversion to binary: that file is there
    texts = [b.text() for b in t.findChildren(QtWidgets.QPushButton, "nextButton")]
    assert texts == ["Look at the density and the deformation density as maps"]


def test_apply_carry_clears_the_panel_first(tmp_path):
    shutil.copytree(W.EXAMPLES / "epoxide", tmp_path / "epoxide")
    p = W.WorkflowPanel(DEFS["maps"])
    p.load_example(tmp_path)
    p.set_input("cif", tmp_path / "epoxide/epoxide.cif")
    p.set_option("maps", ["lap"])
    p.show_results([{"kind": "cube", "path": str(tmp_path / "epoxide/epoxide_lap.cube")}], True, "")
    p.drop_files([str(tmp_path / "nothing.txt")])
    (tmp_path / "w.fchk").write_text("x")
    p.apply_carry({"target": "maps", "inputs": {"wfn": str(tmp_path / "w.fchk")}, "options": {"res": 0.3}})
    assert p.files == {"xyz": "", "salted_model": "", "wfn": str(tmp_path / "w.fchk"), "cif": ""} and p.values["maps"] == ["rho"] and p.values["res"] == 0.3
    assert p.result_box is None and p.job == "idle" and not p.drop_note.isVisible()


def test_job_states_show_in_steps_3_and_4(toy):
    p, tmp = toy
    asked, cancels = [], []
    p.runRequested.connect(asked.append)
    p.cancelRequested.connect(lambda: cancels.append(1))
    p.show_results([{"kind": "cube", "path": str(tmp / "a_rho.cube")}], True, "Took 2 s.")
    p.run_btn.click()
    assert len(asked) == 1 and p.run_btn.text() == "&Cancel" and p.run_btn.isEnabled()
    assert p.steps[2][3].text() == "Queued" and p.steps[3][3].text() == "Waiting for the run"
    note = p.result_box.findChild(QtWidgets.QLabel, "previousNote")
    assert "previous run" in note.text() and not p.findChild(QtWidgets.QPushButton, "showButton").isEnabled()
    p.set_job_state("queued", "1 job ahead")
    assert p.problem.text() == "Queued: 1 job ahead."
    p.run_btn.click()
    assert cancels == [1] and len(asked) == 1  # Cancel, not a second job
    p.set_job_state("running", "Computing the grid", 0.4, elapsed=75)
    assert p.problem.text() == "Running: Computing the grid  ·  1:15" and p.steps[2][3].text() == "Running…"
    assert not p.progress.isHidden() and p.progress.value() == 40
    p.set_job_state("running", "Writing cubes")  # no fraction: a busy bar
    assert p.progress.maximum() == 0
    p.show_results([], False, "Cancelled.")  # how the host reports a stopped job: a cancel, not a failure
    assert p.job == "cancelled" and p.steps[2][3].text() == "Cancelled" and p.steps[2][0].property("state") != "problem"
    assert p.problem.text() == "You cancelled this run. Press Run to start it again." and p.run_btn.text() == "&Run"
    assert p.progress.isHidden() and p.findChild(QtWidgets.QPushButton, "showButton").isEnabled()
    assert "cancelled" in p.result_box.findChild(QtWidgets.QLabel, "previousNote").text()


def test_results_fold_the_first_steps_and_long_lists(tmp_path):
    shutil.copytree(W.EXAMPLES / "epoxide", tmp_path / "epoxide")
    p = W.WorkflowPanel(DEFS["maps"])
    p.resize(420, 640)
    p.show()
    p.load_example(tmp_path)
    p.set_option("mo", ["1", "2", "3", "4", "5", "6", "7"])
    outs = [{"kind": "cube", "path": str(tmp_path / f"epoxide/epoxide_MO_{n}.cube"), "label": "MO"} for n in range(7)]
    outs += [{"kind": "cube", "path": str(tmp_path / "epoxide/epoxide_rho.cube")}, {"kind": "log", "path": str(tmp_path / "epoxide/x.log")}]
    p.run_btn.click()
    p.show_results(outs, True, "Took 1 s.")
    QtWidgets.QApplication.processEvents()
    summaries = [s for *_, s in p.steps[:2]]
    assert [s.full for s in summaries] == ["Wavefunction: epoxide.gbw", "2 settings changed: Orbital numbers (closed shell: HOMO = N/2), Grid spacing"]
    assert all(s.isVisible() for s in summaries) and not p.steps[0][6].isVisible()
    rows = p.findChildren(QtWidgets.QLabel, "outputLabel")
    assert sum(r.isVisible() for r in rows) == 6
    more = p.findChild(QtWidgets.QToolButton, "moreOutputs")
    assert more.text() == "3 more files"
    assert not p.produce.isVisible()  # step 3's plan folds: step 4 lists what was made
    head, first_next = p.steps[3][0], p.findChild(QtWidgets.QPushButton, "nextButton")
    view = p.scroll.viewport().rect()
    for w in (head, first_next):  # results header and the first suggestion in view without scrolling
        assert view.contains(w.mapTo(p.scroll.viewport(), QtCore.QPoint(0, w.height() - 1))), w.objectName()
    summaries[0].click()
    assert p.steps[0][6].isVisible() and not summaries[0].isVisible()


def test_structure_follows_the_task(tmp_path):
    got = []
    p = W.WorkflowPanel(DEFS["interaction_energy"])
    p.structureRequested.connect(got.append)
    p.load_example(W.EXAMPLES)
    assert got == [str(W.EXAMPLES / "epoxide_pairs/epoxide.cif")] == [p.structure()]  # the CIF the crystal .job names
    t = W.WorkflowPanel(DEFS["tsc_tools"])
    t.structureRequested.connect(got.append)
    t.load_example(W.EXAMPLES)  # a table has no atoms of its own: the CIF it belongs to is shown
    assert got[-1] == str(W.EXAMPLES / "tsc_tables/epoxide.cif")
    t.set_input("cif", "")
    assert got[-1] is None and t.structure() is None  # the host empties the view
    m = W.WorkflowPanel(DEFS["maps"])
    m.set_input("wfn", str(W.EXAMPLES / "tsc_tables/fixture.tscb"))  # refused by the slot: the view does not read it
    assert m.structure() is None
    for d in DEFS.values():  # every example names its structure
        q = W.WorkflowPanel(d)
        q.load_example(W.EXAMPLES)
        assert q.structure() and Path(q.structure()).is_file(), d["id"]


def test_finished_run_says_so_until_something_changes(toy):
    p, tmp = toy
    p.findChild(QtWidgets.QPushButton, "runButton").click()
    assert p.problem.text() == "Queued: waiting to start." and p.run_btn.text() == "&Cancel"  # no result yet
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


def test_a_panel_refilled_while_its_job_runs_keeps_that_jobs_settings(tmp_path):
    shutil.copytree(W.EXAMPLES / "epoxide", tmp_path / "epoxide")
    p = W.WorkflowPanel(DEFS["maps"])
    p.load_example(tmp_path)
    p.show_results([], True, "Took 1 s.")
    p.run_btn.click()
    ran = dict(p.run_state)
    p.set_job_state("running")
    p.apply_carry({"inputs": {}, "options": {"res": 0.3}})  # "Run again" of an older job meanwhile
    assert p.job == "running" and p.run_state == ran


def test_maps_only_salted_less_items_ticked_do_not_count_as_a_map():
    d = DEFS["maps"]
    st = {"source": "salted", "maps": ["s_rho", "eli_spin"], "xyz": "a.xyz", "salted_model": "m"}
    assert "Tick at least one map, or give an orbital number." in W.problems_for(d, st)
    st["maps"] = ["s_rho", "rho"]
    assert "Tick at least one map, or give an orbital number." not in W.problems_for(d, st)


def test_rifit_offers_the_table_tools_only_when_a_table_is_written():
    d = DEFS["tsc_rifit"]
    labels = next(x for x in d["next"] if "atom names of the CIF" in x["text"])
    assert labels["show_if"] == {"coefs_only": False}


def test_nbo_view_says_why_natural_orbitals_have_no_e2(app):
    from nosgui.views import NboView
    from PySide6.QtWidgets import QLabel
    d = {"npa": [], "nbos": [], "e2": [], "nrt": {}, "density_transfer": {"e2_refused": "natural orbitals: no Fock matrix"}}
    w = NboView(d)
    assert any("no single Fock matrix" in l.text() for l in w.findChildren(QLabel))
    d["density_transfer"] = {"e2_refused": "", "fock": "this wavefunction"}  # a native SCF run writes the block too
    w = NboView(d)
    assert any("No donor-acceptor interactions above the threshold" in l.text() for l in w.findChildren(QLabel))


def test_nbo_view_without_a_reference_scf_says_how_to_get_e2d(app):
    from nosgui.views import NboView
    from PySide6.QtWidgets import QLabel
    d = {"npa": [], "nbos": [], "e2": [], "nrt": {}, "density_transfer": {"e2_refused": "natural orbitals", "fock": ""}}
    w = NboView(d)
    text = " ".join(l.text() for l in w.findChildren(QLabel))
    assert "how many electrons each donation moves" in text and "SCF of the same calculation" in text


def test_the_top_folder_of_a_model_set_stands_for_its_models(tmp_path):
    (tmp_path / "set/model/organometallic").mkdir(parents=True)
    (tmp_path / "set/model/C.salted").touch()
    models = str(tmp_path / "set/model")
    assert W.model_folder(tmp_path / "set") == W.model_folder(models) == models
    (tmp_path / "set/own.salted").touch()  # models of its own: taken as given
    assert W.model_folder(tmp_path / "set") == str(tmp_path / "set")
    assert W.model_folder(tmp_path / "gone") == str(tmp_path / "gone")


def test_an_xcw_folder_with_an_earlier_fit_warns_and_still_runs(tmp_path):
    from nosgui.workflow import xcw_overwrites
    assert xcw_overwrites({"id": "xcw"}, tmp_path) == "" == xcw_overwrites({"id": "xcw"}, None)
    (tmp_path / "NA2_0000000.fchk").write_text("")
    assert "another working folder" in xcw_overwrites({"id": "xcw"}, tmp_path) and xcw_overwrites({"id": "maps"}, tmp_path) == ""


def test_a_range_typed_backwards_is_the_same_range():
    assert W.parse_atoms("N1, H4-H2, 6-5", ["N1", "H2", "H3", "H4", "B5", "B6"]) == ([0, 1, 2, 3, 4, 5], [])


def test_atoms_typed_before_the_molecule_is_known_are_read_again(tmp_path):
    from PySide6.QtTest import QTest
    own = ["O1", "C2", "H3", "H4"]
    d = {**TOY, "outputs": [], "options": [{"key": "one", "label": "One", "type": "atoms", "flag": "-hirsh"}, *ROWS["options"]]}
    p = W.WorkflowPanel(W.validate(copy.deepcopy(d)))
    p.show()
    edit, t = p.findChild(QtWidgets.QLineEdit, "option_one"), p.findChild(QtWidgets.QTableWidget, "option_frag")

    def cell(r, text):
        t.setCurrentCell(r, 0)
        t.editItem(t.item(r, 0))
        w = t.viewport().findChildren(QtWidgets.QLineEdit)[-1]  # the one of the cell before may still wait for its deletion
        w.selectAll()
        QTest.keyClicks(w, text)
        QTest.keyClick(w, QtCore.Qt.Key_Return)
        QtWidgets.QApplication.processEvents()
    add = p.findChild(QtWidgets.QPushButton, "addRowButton")
    add.click()
    cell(0, "C3")
    QTest.keyClicks(edit, "C3")
    add.click()  # keeps what was typed above
    cell(1, "H2a")
    assert t.item(0, 0).text() == "C3"
    p.set_atom_labels(own, "own.xyz")
    assert edit.text() == t.item(0, 0).text() == "C3" and t.item(1, 0).text() == "H2a"
    assert "C3 is not an atom" in p.errors["one"] and "C3, H2a is not an atom" in p.errors["frag"]
    cell(0, "C2")
    cell(1, "h4")
    assert not p.errors["frag"] and [r["atoms"] for r in p.values["frag"]] == [[1], [3]]
    p.pick_buttons["frag"].click()
    assert p.picked_atoms() == [3]
    t.setCurrentCell(0, 0)  # picking goes on in the row selected now
    p.add_picked_atom(0, toggle=True)
    p.add_picked_atom(1, toggle=True)
    assert p.picked_atoms() == [0] and [r["atoms"] for r in p.values["frag"]] == [[0], [3]]
    cell(1, "C9")
    t.setCurrentCell(0, 0)
    p.add_picked_atom(1, toggle=True)  # leaves the refused label of the other row, and its error
    assert t.item(1, 0).text() == "C9" and "C9 is not an atom" in p.errors["frag"] and t.item(0, 0).text() == "O1, C2"
    cell(1, "H3")
    add.click()
    cell(2, "H4")
    t.setCurrentCell(0, 0)
    p.findChild(QtWidgets.QPushButton, "removeRowButton").click()  # picking goes on in the row selected now, the former second
    assert t.currentRow() == 0 and p.picked_atoms() == [2]
    p.add_picked_atom(0)
    assert [r["atoms"] for r in p.values["frag"]] == [[2, 0], [3]]
    p.close()


def test_an_example_that_uses_no_salted_model_needs_none(monkeypatch):
    monkeypatch.setattr(W.SRC, "example_model", lambda: None)  # NoSpherA2's test model is not on this computer
    p = W.WorkflowPanel(DEFS["interaction_energy"])
    assert p.example() is not None
    p.load_example(W.EXAMPLES)
    assert not p.files["salted_model"] and p.problems() == []
