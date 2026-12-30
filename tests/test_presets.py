import copy, json, os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, run_worker
from test_workflow import TOY, flat
from nosgui import presets as P, workflow as W

DEFS = {d["id"]: d for d in W.load_workflows()}
BUILTINS = [(wid, p["name"]) for wid in sorted(DEFS) for p in P.list_presets(wid) if p["builtin"]]


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def scope(tmp_path, monkeypatch):
    """A throw-away settings scope: presets and last-used settings go to tmp_path/data."""
    monkeypatch.setenv("NOSGUI_SETTINGS", str(tmp_path / "s.ini"))
    return tmp_path / "data"


@pytest.fixture
def toy(tmp_path, scope):
    (tmp_path / "a.gbw").write_text("x")
    d = W.validate(copy.deepcopy(TOY))
    W._definitions()  # so check() can name other tasks
    p = W.WorkflowPanel(d)
    p.set_input("wfn", tmp_path / "a.gbw")
    return p, d, tmp_path


def test_no_storage_without_a_scope_outside_the_app(monkeypatch):
    monkeypatch.delenv("NOSGUI_SETTINGS", raising=False)
    assert P.data_dir() is None and P.load_last(DEFS["maps"]) is None
    with pytest.raises(P.PresetError, match="no folder"):
        P.save(P.make(DEFS["maps"], "x", {"res": 0.5}))
    monkeypatch.setenv("NOSGUI_SETTINGS", "nosgui-test")
    assert P.data_dir().parts[-2:] == ("AKL", "nosgui-test")


def test_storage_round_trip(scope):
    d = DEFS["maps"]
    values = {**{o["key"]: W.default(o) for o in d["options"]}, "res": 0.25, "maps": ["rho", "lap"]}
    p = P.make(d, "  Mine  ", values, note="for figures")
    assert p["values"] == {"res": 0.25, "maps": ["rho", "lap"]} and p["name"] == "Mine" and p["schema"] == P.SCHEMA
    path = P.save(p)
    assert path.parent == scope / "presets" / "maps"
    mine = P.find("maps", "Mine")
    assert not mine["builtin"] and mine["values"] == p["values"] and mine["note"] == "for figures"
    assert [q["name"] for q in P.list_presets("maps")][-1] == "Mine"  # after the built-in ones
    P.save({**p, "values": {"res": 0.3}})  # same name: replaced, not a second file
    assert len(list(path.parent.glob("*.json"))) == 1 and P.find("maps", "Mine")["values"] == {"res": 0.3}
    P.rename("maps", "Mine", "Ours")
    assert P.find("maps", "Mine") is None and P.find("maps", "Ours")["values"] == {"res": 0.3}
    out = scope / "shared.json"
    P.export(P.find("maps", "Ours"), out)
    assert "builtin" not in json.loads(out.read_text(encoding="utf-8"))
    P.delete("maps", "Ours")
    assert P.find("maps", "Ours") is None
    q, notes = P.import_file(d, out)
    assert notes == [] and P.find("maps", "Ours")["values"] == {"res": 0.3}
    builtin = P.list_presets("maps")[0]["name"]
    for f in (lambda: P.delete("maps", builtin), lambda: P.rename("maps", builtin, "x"), lambda: P.save({**p, "name": builtin})):
        with pytest.raises(P.PresetError, match="built"):
            f()
    (path.parent / "broken.json").write_text("{", encoding="utf-8")  # a damaged file is left out, not fatal
    assert "Ours" in [q["name"] for q in P.list_presets("maps")]


def test_file_options_only_when_asked(scope):
    d = DEFS["interaction_energy"]
    values = {o["key"]: W.default(o) for o in d["options"]} | {"coef_a": "C:/x/a.npy", "aux": "def2"}
    assert P.make(d, "a", values)["values"] == {"aux": "def2"}
    assert P.make(d, "b", values, include_files=True)["values"] == {"aux": "def2", "coef_a": "C:/x/a.npy"}


def _write(tmp_path, preset):
    f = tmp_path / "in.json"
    f.write_text(json.dumps(preset), encoding="utf-8")
    return f


def test_import_checks_against_the_current_definition(scope, tmp_path):
    d = DEFS["maps"]
    p = {"workflow": "maps", "name": "From a colleague", "schema": 1, "values": {
        "res": 5.0, "radius": 0.1, "gone": 1, "maps": ["rho", "old"], "cpus": 2.5, "format": "png", "mo": ["3", "x y"]}}
    q, notes = P.import_file(d, _write(tmp_path, p))
    assert q["values"] == {"res": 1.0, "radius": 0.5, "maps": ["rho"]}
    text = " ".join(notes)
    for part in ("“gone” is not a setting", "5 is outside 0.01 to 1, set to 1", "0.1 is outside 0.5 to 30, set to 0.5",
                 "old left out", "2.5 is not a whole number", "\"png\" is not one of its choices", "Orbital numbers"):
        assert part in text, (part, text)
    assert P.find("maps", "From a colleague")["values"] == q["values"]
    with pytest.raises(P.PresetError, match="for the task “Critical points and basins.*not for “Maps"):
        P.import_file(d, _write(tmp_path, {**p, "workflow": "basins"}))
    for bad in ("[1]", "{", json.dumps({"name": "x"})):
        (tmp_path / "bad.json").write_text(bad, encoding="utf-8")
        with pytest.raises(P.PresetError, match="bad.json"):
            P.import_file(d, tmp_path / "bad.json")
    q, notes = P.import_file(d, _write(tmp_path, {**p, "name": "Newer", "schema": 99, "values": {"res": 0.2}}))
    assert notes[0].startswith("It was made by a newer version")


def test_rows_import_fills_missing_columns_and_drops_unknown(scope):
    d = DEFS["rgbi"]
    vals, notes = P.check_values(d, {"groups": [{"atoms": [0, 1], "extra": 1}]})
    cols = [c["key"] for c in next(o for o in d["options"] if o["key"] == "groups")["columns"]]
    assert list(vals["groups"][0]) == cols and vals["groups"][0]["atoms"] == [0, 1] and "extra left out" in notes[0]


def test_diff_names_what_a_preset_changes():
    d = DEFS["basins"]
    vals = {o["key"]: W.default(o) for o in d["options"]} | {"acc": "4", "res": 0.1}
    assert P.diff(d, vals) == [("Accuracy", "Normal", "Very high (slow)"), ("Grid spacing", "0.05 Å", "0.1 Å")]


@pytest.mark.parametrize("wid,name", BUILTINS)
def test_builtin_presets_fit_their_workflows(wid, name):
    p = P.find(wid, name)
    assert p["workflow"] == wid and p["note"] and "Wiki: Use cases" in p["note"]
    vals, notes = P.check(DEFS[wid], p)
    assert notes == [] and vals == p["values"] and P.diff(DEFS[wid], vals)
    assert not any(P.file_valued(o) for o in DEFS[wid]["options"] if o["key"] in vals)


def test_there_are_enough_builtin_presets():
    assert 6 <= len(BUILTINS) <= 10


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid,name", BUILTINS)
def test_builtin_preset_runs_with_the_example(wid, name, tmp_path):
    d = DEFS[wid]
    shutil.copytree(W.EXAMPLES / d["example"]["folder"], tmp_path / d["example"]["folder"])
    p = W.WorkflowPanel(d)
    p.load_example(tmp_path)
    p.apply_preset(name)
    assert p.current_preset() == name and not p.problems()
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr + (p.cwd() / "NoSpherA2.log").read_text(errors="replace")[-2000:]
    for o in W.expected_outputs(d, p.state()):
        assert list(p.cwd().glob(W.output_name(o, d, p.state()))), o


# ---- the panel --------------------------------------------------------------------------------

def test_apply_modify_reset(toy):
    p, d, _ = toy
    seen = []
    p.presetChanged.connect(seen.append)
    c = p.preset_combo
    assert c.objectName() == "presetCombo" and c.parent().objectName() == "presetRow"
    assert c.currentText() == "Default settings" and p.current_preset() is None and c.itemText(0) == "Default settings"
    p.save_preset("Fine", note="n")
    assert p.current_preset() == "Fine" and seen == ["Fine"]  # same values as the defaults: nothing to save but the name
    p.set_option("n", 4)
    assert c.currentText() == "Fine (modified)" and p.current_preset() is None and seen == ["Fine", ""]
    p.save_preset("Fine")  # replaces it with the current values
    assert P.find("toy", "Fine")["values"] == {"n": 4} and c.currentText() == "Fine"
    p.apply_preset(None)
    assert p.values["n"] == 2 and c.currentText() == "Default settings" and "Changed: N." in p.preset_note.text()
    assert p.rows["n"][1].styleSheet()  # briefly highlighted
    notes = p.apply_preset({"workflow": "toy", "name": "Shared", "values": {"x": 9.0, "frag": [{"wfn": "w.gbw", "parts": "1", "mult": "1"}]}})
    assert p.values["x"] == 1 and "set to 1" in notes[0] and p.adv_toggle.isChecked()  # frag is under Advanced: opened
    p.set_option("x", 0.5)
    p.apply_preset("Fine")
    assert p.values["n"] == 4 and p.values["x"] == 0.1 and len(p.values["frag"]) == 1  # a file option keeps its files
    with pytest.raises(P.PresetError):
        p.apply_preset({"workflow": "maps", "name": "x", "values": {}})
    p.rename_preset("Fine", "Finer")
    assert c.currentText() == "Finer" and p.current_preset() == "Finer" and p.preset_note.text() == "Renamed to “Finer”."
    p.delete_preset("Finer")
    assert p.preset_note.text() == "Deleted “Finer”. The settings below stay as they are."
    assert c.currentText() == "Default settings (modified)" and c.findData("Finer") < 0


def test_file_options_keep_their_file_when_a_preset_is_applied(toy):
    p, _, tmp = toy
    p.set_option("f", str(tmp / "r.hkl"))
    p.apply_preset({"workflow": "toy", "name": "N", "values": {"n": 3}})
    assert p.values["f"] == str(tmp / "r.hkl") and p.values["n"] == 3 and p.current_preset() == "N"
    p.save_preset("With file", include_files=True)
    assert P.find("toy", "With file")["values"]["f"] == str(tmp / "r.hkl")


def test_summary_names_the_preset(toy):
    p, _, _ = toy
    p.set_option("n", 4)
    p.save_preset("Four")
    p.show_results([], True, "Took 1 s.")
    summary = p.steps[1][-1]
    assert summary.full.startswith("“Four” · 1 setting changed: N")
    p.set_option("n", 3)
    p.show_results([], True, "Took 1 s.")
    assert summary.full.startswith("“Four” (modified) · 1 setting changed: N")
    summary.resize(W.StepSummary.INDENT + 120, 30)
    summary._fit()  # a hidden widget gets its resize event when shown; too narrow: cut with an ellipsis, the arrow stays
    assert summary.text().endswith("…   ▸") and summary.text() != summary.full + "   ▸"


def test_export_import_through_the_panel(toy):
    p, _, tmp = toy
    p.set_option("n", 3)
    p.export_preset(tmp / "mine.json")  # unsaved settings go out as a preset of their own
    q = json.loads((tmp / "mine.json").read_text(encoding="utf-8"))
    assert q["workflow"] == "toy" and q["values"] == {"n": 3}
    p.apply_preset(None)
    q["name"] = "Theirs"
    (tmp / "mine.json").write_text(json.dumps(q), encoding="utf-8")
    p.import_preset(tmp / "mine.json")
    assert p.current_preset() == "Theirs" and p.values["n"] == 3 and p.preset_note.text().startswith("Imported “Theirs”.")


def test_last_used_settings_come_back(toy):
    p, d, tmp = toy
    p.apply_preset({"workflow": "toy", "name": "N", "values": {"n": 3}})
    p.save_preset("Three")
    p.set_option("x", 0.5)
    (tmp / "r.hkl").write_text("x")
    p.set_option("f", str(tmp / "r.hkl"))  # files are per job: not remembered
    assert not p.problems()
    p.run_btn.click()
    q = W.WorkflowPanel(d)
    assert q.values["n"] == 3 and q.values["x"] == 0.5 and q.values["f"] == ""
    assert q.preset_combo.currentText() == "Three (modified)" and not q.preset_note.isHidden()
    assert "settings from last time" in q.preset_note.text()
    q.preset_note.linkActivated.emit("reset")
    assert q.values == {o["key"]: W.default(o) for o in d["options"]} and q.preset_combo.currentText() == "Default settings"
    q.reset()
    assert q.preset_note.isHidden()


def test_values_round_trip_for_every_option_type(toy):
    p, d, tmp = toy
    every = {"b": True, "n": 3, "x": 0.25, "t": "pbe", "part": "b", "always": "n", "maps": ["rho", "lap"],
             "lap_only": True, "f": str(tmp / "r.hkl"), "atoms": [0, 4], "mo": ["3", "all"],
             "frag": [{"wfn": str(tmp / "a.gbw"), "parts": "1", "mult": "2"}]}
    assert {o["type"] for o in d["options"]} == set(W.TYPES)
    assert p.set_values(every) == []
    v = p.values()
    assert v == every and type(v) is dict
    argv = p.argv()
    q = W.WorkflowPanel(d)
    q.set_input("wfn", tmp / "a.gbw")
    q.apply_carry({"inputs": {"wfn": str(tmp / "a.gbw")}})
    q.set_values(v)
    assert q.values() == every and q.argv() == argv and flat(q.chosen())["-group"] == "1,5"


def test_set_values_recognises_a_preset(toy):
    p, d, _ = toy
    p.apply_preset({"workflow": "toy", "name": "N", "values": {"n": 3}})
    p.save_preset("Three")
    q = W.WorkflowPanel(d)
    q.set_values({"n": 3})
    assert q.current_preset() == "Three"


def test_preset_row_is_reachable_by_keyboard(toy):
    p, _, _ = toy
    row = p.findChild(QtWidgets.QWidget, "presetRow")
    for name in ("presetCombo", "presetSave", "presetMenu"):
        w = row.findChild(QtWidgets.QWidget, name)
        assert w.accessibleName() and w.focusPolicy() & 0x1  # Tab focus
    label = next(l for l in row.findChildren(QtWidgets.QLabel) if l.buddy())
    assert label.buddy() is p.preset_combo and "&" in label.text()
    assert {a.text().replace("&", "") for a in p.findChild(QtWidgets.QToolButton, "presetMenu").menu().actions() if a.text()} == \
        {"Rename…", "Delete", "Export…", "Import…", "Reset to defaults"}


def test_default_settings_fits_the_preset_box_at_380_px(toy):
    from nosgui import theme
    theme.apply(QtWidgets.QApplication.instance())  # the real padding and font
    p, _, _ = toy
    p.resize(380, 800)
    p.show()
    QtWidgets.QApplication.processEvents()
    c, opt = p.preset_combo, QtWidgets.QStyleOptionComboBox()
    c.initStyleOption(opt)
    field = c.style().subControlRect(QtWidgets.QStyle.CC_ComboBox, opt, QtWidgets.QStyle.SC_ComboBoxEditField, c)
    assert c.currentText() == "Default settings" and field.width() >= c.fontMetrics().horizontalAdvance(c.currentText())


def test_a_task_without_settings_has_no_preset_row(scope):
    d = next(d for d in DEFS.values() if not d.get("options")) if any(not d.get("options") for d in DEFS.values()) else None
    d = d or W.validate({**copy.deepcopy(TOY), "options": [], "outputs": [], "next": []})
    p = W.WorkflowPanel(d)
    assert p.findChild(QtWidgets.QWidget, "presetRow") is None and p.values() == {} and p.current_preset() is None


@pytest.mark.parametrize("content", [b"\xff\xfe{", b"[" * 100000, b"{}", b"[]", b'{"name": "x", "values": {}, "note": 1}' + b" " * (P.MAX_BYTES + 1)],
                         ids=["not utf-8", "nested", "no name", "not an object", "too large"])
def test_a_broken_file_in_the_preset_folder_is_skipped_and_named_once(scope, content):
    d = DEFS["eqc"]
    P.save(P.make(d, "Good", {"method": "pbe0"}))
    (scope / "presets" / "eqc" / "zz.json").write_bytes(content)
    (scope / "presets" / "_last").mkdir(parents=True)
    (scope / "presets" / "_last" / "eqc.json").write_bytes(content)
    assert [p["name"] for p in P.list_presets("eqc") if not p["builtin"]] == ["Good"] and P.load_last(d) is None
    panel = W.WorkflowPanel(d)  # the task still opens
    assert "1 preset file could not be read: zz.json" in panel.preset_note.text()
    (scope / "presets" / "eqc" / "zz.json").unlink()
    P.list_presets("eqc")
    assert P.unreadable_note("eqc") == ""  # gone once the file is


@pytest.mark.parametrize("wid, key", [("eqc", "frags"), ("tsc_disorder", "frag")])
def test_table_rows_survive_the_check_of_their_own_values(scope, wid, key):
    p = W.WorkflowPanel(DEFS[wid])
    p.load_example(W.EXAMPLES)
    p.findChild(QtWidgets.QTableWidget, f"option_{key}").item(1, [c["key"] for c in p.opts[key]["columns"]].index("charge")).setText("-1")
    rows = p.values[key]
    assert len(rows) == 2 and rows[1]["charge"] == "-1"  # the table gives text
    assert p.set_values(p.values) == [] and p.values[key] == rows  # as "Run again with these settings" does
    p.save_preset("Mine")
    assert p.current_preset() == "Mine" and p.values[key] == rows


def test_a_hostile_preset_is_checked_down_to_each_cell_and_applies_cleanly(scope, tmp_path):
    d = DEFS["eqc"]
    hostile = {"workflow": "eqc", "name": "Hostile", "schema": 1, "note": {"x": 1}, "values": {
        "frags": [{"atoms": "abc", "charge": "1; rm", "mult": 1}, {"atoms": [0, 1], "charge": 1e400, "mult": 1},
                  {"atoms": [0, 1, 2], "charge": 0, "mult": 1}, "row"], "method": "-cif"}}
    q, notes = P.import_file(d, _write(tmp_path, {**hostile, "values": {**hostile["values"], "frags": hostile["values"]["frags"][:3]}}))
    assert q["values"]["frags"] == [{"atoms": [0, 1, 2], "charge": 0, "mult": 1}] and "note" not in q
    assert "2 rows left out" in " ".join(notes)
    _, notes = P.check_values(d, hostile["values"])  # a row that is not a table row: the whole option is skipped
    assert "“Fragments”" in " ".join(notes)
    panel = W.WorkflowPanel(d)
    panel.apply_preset("Hostile")
    panel.argv()  # never left in a throwing state
    assert panel.values["frags"] == [{"atoms": [0, 1, 2], "charge": 0, "mult": 1}]
    for bad in ({"res": float("inf")}, {"res": 10 ** 400}, {"cpus": float("nan")}):
        vals, notes = P.check_values(DEFS["maps"], bad)
        assert vals == {} and "skipped" in notes[0], (bad, notes)
    with pytest.raises(P.PresetError, match="not a preset"):
        P.import_file(d, _write(tmp_path, {**hostile, "schema": "2"}))


def test_import_never_replaces_a_preset_of_the_same_name(scope, tmp_path):
    d = DEFS["maps"]
    P.save(P.make(d, "Mine", {"res": 0.2}))
    q, notes = P.import_file(d, _write(tmp_path, {"workflow": "maps", "name": "mine", "values": {}}))
    assert q["name"] == "mine (2)" and "already a preset “Mine”" in notes[0]
    assert P.find("maps", "Mine")["values"] == {"res": 0.2}
    q, _ = P.import_file(d, _write(tmp_path, {"workflow": "maps", "name": "Mine", "values": {}}))
    assert q["name"] == "Mine (3)"
    P.import_file(d, _write(tmp_path, {"workflow": "maps", "name": "Mine", "values": {"res": 0.3}}), replace=True)
    assert P.find("maps", "Mine")["values"] == {"res": 0.3}
    builtin = next(p["name"] for p in P.list_presets("maps") if p["builtin"])
    assert P.import_file(d, _write(tmp_path, {"workflow": "maps", "name": builtin, "values": {}}), replace=True)[0]["name"] == f"{builtin} (2)"


@pytest.mark.parametrize("name, stem", [("CON", "CON_"), ("lpt1", "lpt1_"), ("a/b\c", "a_b_c"), ("dots. . ", "dots"),
                                        ("x" * 99, "x" * 60), ("...", "preset")])
def test_preset_file_names_are_safe_on_any_file_system(name, stem):
    assert P.file_name(name) == f"{stem}.json"
    assert P.file_name(name, {f"{stem}.json".upper()}) == f"{stem}_2.json"  # case-insensitive clash


def test_free_text_cannot_smuggle_options(scope, tmp_path):
    d = DEFS["tsc_rifit"]
    vals, notes = P.check_values(d, {"aux_names": "cc-pvqz-jkfit;def2 -cif C:/x.cif"})
    assert vals == {} and "\"-cif\" would be read as an option" in notes[0]
    assert P.check_values(d, {"aux_names": "auto_aux H def2-universal-jkfit"})[0]  # names with '-' inside are fine
    assert P.check_values(DEFS["tsc_dmin"], {"box": "-5 5 -5 5 0 9"})[0]  # an option with a match allows its own '-'
    panel = W.WorkflowPanel(d)
    o = panel.opts["aux_names"]
    panel._parse(o, "def2 -cif x.cif")  # typed: the reason shows next to the field
    assert "would be read as an option" in panel.errors["aux_names"]


def test_example_values_are_not_a_modification(tmp_path, monkeypatch):
    monkeypatch.setenv("NOSGUI_SETTINGS", str(tmp_path / "s.ini"))  # a preset is saved
    wid = next(w for w, d in sorted(DEFS.items()) if d["example"].get("options") and P.list_presets(w))
    p = W.WorkflowPanel(DEFS[wid])
    p.load_example(W.EXAMPLES)
    c = p.preset_combo
    assert c.currentText() == "Example settings" and c.findText("Default settings") == 0
    k = next(k for k, o in p.opts.items() if o["type"] in ("int", "float"))
    p.set_option(k, p.values[k] + 1)
    assert c.currentText() == "Example settings (modified)"
    p._choose(c.itemData(0))
    assert c.currentText() == "Default settings" and p.values == {k: W.default(o) for k, o in p.opts.items()}
    assert c.findText("Example settings") < 0
    p.save_preset("Example settings")  # the user's own preset of that name stays in the list
    p.apply_preset()
    assert c.findData("Example settings") > 0 and c.currentText() == "Default settings"


def test_reset_says_that_files_are_kept(toy):
    p, d, _ = toy
    p.set_option("frag", [{"wfn": "w.gbw", "parts": "1", "mult": "1"}])
    p.apply_preset()
    assert p.values["frag"] and p.preset_note.text() == f"Nothing changed. Your files under {p.opts['frag']['label']} are kept."


def test_saving_over_a_preset_offers_its_note(toy, monkeypatch):
    p, seen = toy[0], []
    def look(d):
        seen.append([e.text() for e in d.findChildren(QtWidgets.QLineEdit)])
        assert d.minimumWidth() >= 400  # the note's own hint fits
        return 0
    monkeypatch.setattr(QtWidgets.QDialog, "exec", look)
    p._save_dialog()
    p.save_preset("Fine", note="for the thesis")
    p.set_option("n", 4)
    p._save_dialog()
    assert seen == [["", ""], ["Fine", "for the thesis"]]
