"""What a task checks before Run and says after it, how its files get in, and how the start page finds it."""
import os, shutil, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import numpy as np
import pytest
from PySide6 import QtCore, QtGui, QtWidgets
from test_app import make, needs_dll, wait  # noqa: F401 (make is a fixture)
from nosgui import checks, workflow as W
from nosgui.start import StartPage
from nosgui.structure import load_structure

EX = Path(__file__).parents[1] / "src/nosgui/examples"
ZP2 = EX / "disorder_zp2"
DEFS = {d["id"]: d for d in W.load_workflows()}


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def panel(wid, **inputs):
    p = W.WorkflowPanel(DEFS[wid])
    for k, v in inputs.items():
        p.set_input(k, str(v))
    return p


def said(p):
    return p.findChild(QtWidgets.QLabel, "problemLabel").text()


def drop(widget, *paths):
    data = QtCore.QMimeData()
    data.setUrls([QtCore.QUrl.fromLocalFile(str(p)) for p in paths])
    widget.dropEvent(QtGui.QDropEvent(QtCore.QPointF(5, 5), QtCore.Qt.CopyAction, data, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))


def fchk(path, shells="0 -2", alpha=5, beta=0):
    text = f"t\nSP\nNumber of atoms                            I                1\nShell types                                I   N=           2\n {shells}\n" \
           f"Primitives\n 9 9\nAlpha Orbital Energies                     R   N=           {alpha}\n -1.0\n"
    if beta:
        text += f"Beta Orbital Energies                      R   N=           {beta}\n -1.0\n"
    path.write_text(text + "Alpha MO coefficients                      R   N=           9\n 1.0\n")
    return path


# ---- the start page's search
def test_search_finds_a_task_by_the_words_people_use():
    page = StartPage(list(DEFS.values()))
    def found(q):
        page.search.setText(q)
        return [c.wf["id"] for c in page.cards if c.shown]
    assert found("HAR")[0] == "har" and "tsc_hkl" in found("HAR") and not {"charges", "nbo", "esp_surface"} & set(found("HAR"))  # not c-har-ge, s-har-e
    assert {"tsc_hkl", "tsc_dmin", "tsc_disorder"} <= set(found("tsc"))
    assert "basins" in found("Bader") and "charges" in found("NPA") and "rgbi" in found("bond order")
    for q in ("ORCA", "cif", "xyz", ".hkl", "packing", "Hirshfeld", "ESP", "topology"):  # the last three: the box's own examples
        assert found(q), q
    got = []
    page.whichTaskRequested.connect(lambda: got.append(1))
    assert not found("qqq")
    next(b for b in page.nomatch.findChildren(QtWidgets.QPushButton) if b.text() == "Which task do I need?").click()
    assert got


# ---- files into a task
def test_files_dropped_on_one_slot_are_sorted_into_the_right_ones(tmp_path):
    f = [EX / "copper_complex" / f"test.{e}" for e in ("cif", "hkl", "wfn")]
    p = panel("tsc_hkl")
    drop(p.slots["wfn"], *f)
    assert [Path(p.files[k]).name for k in ("cif", "hkl", "wfn")] == ["test.cif", "test.hkl", "test.wfn"]
    p = panel("tsc_hkl")
    drop(p.slots["wfn"], f[0])  # one file, of another slot
    assert not p.files["wfn"] and Path(p.files["cif"]).name == "test.cif"
    (bad := tmp_path / "a.docx").write_text("")
    drop(p.slots["wfn"], bad)  # no slot's: the slot says what it takes
    assert Path(p.files["wfn"]).name == "a.docx"


def test_wavefunctions_dropped_on_the_disorder_task_become_rows():
    p = panel("tsc_disorder")
    drop(p, ZP2 / "ZP2_part1.gbw", ZP2 / "ZP2.cif", ZP2 / "ZP2_part2.gbw")
    assert [(Path(r["wfn"]).name, r["parts"]) for r in p.values["frag"]] == [("ZP2_part1.gbw", ""), ("ZP2_part2.gbw", "")]
    assert Path(p.files["cif"]).name == "ZP2.cif" and p.drop_note.isHidden() and any("Fill in every cell" in x for x in p.problems())
    p = panel("tsc_disorder")
    p.set_option("mode", "own_cif")  # then the CIF belongs in the row too, not in the hidden slot
    drop(p, ZP2 / "ZP2_part1.gbw", ZP2 / "ZP2_part2.gbw", ZP2 / "ZP2.cif")
    assert [(Path(r["wfn"]).name, Path(r["cif"]).name) for r in p.values["cfrag"]] == [("ZP2_part1.gbw", "ZP2.cif"), ("ZP2_part2.gbw", "")]
    assert not p.files["cif"]


@needs_dll
def test_the_open_folders_files_are_offered_to_a_task(make, tmp_path):
    (d := tmp_path / "work").mkdir()
    for e in ("cif", "hkl", "wfn"):
        shutil.copy(EX / "copper_complex" / f"test.{e}", d)
    w = make()
    w.open_folder(d)
    assert "test.hkl" in [w.tree.folder.child(i).text(0) for i in range(w.tree.folder.childCount())]
    w.show_workflow("tsc_hkl")
    p, b = w.current_panel(), w.task_banner
    assert b.isVisibleTo(w) and b.tag == "files" and all(x in b.text.text() for x in ("test.wfn", "test.cif", "test.hkl"))
    assert not any(p.files.values())  # offered, not filled in
    b.button.click()
    assert {Path(p.files[k]).name for k in ("wfn", "cif", "hkl")} == {"test.wfn", "test.cif", "test.hkl"} and b.isHidden()
    p.reset()
    w._task_hints()
    assert b.isVisibleTo(w)
    w.go_home()
    assert b.tag != "files" or b.isHidden()  # it speaks of a task that is not shown
    w.show_workflow("tsc_hkl")
    assert b.isVisibleTo(w) and b.tag == "files"
    b.hide()
    w._task_hints()
    assert b.isHidden()  # closed by the user
    p.set_option("source", "dusk")  # the molecule comes from the CIF: no .xyz is asked for
    shutil.copy(EX / "epoxide_xyz/epoxide.xyz", d)
    p.set_option("source", "file")
    b.hide()
    p.set_option("source", "dusk")  # another source: other files are wanted
    assert b.isVisibleTo(w) and "test.cif, test.hkl" in b.text.text() and ".xyz" not in b.text.text()
    p.reset()
    p.set_input("cif", str(EX / "epoxide/epoxide.cif"))  # another structure: its reflections are not this folder's
    assert "test.hkl" not in b.text.text() or b.isHidden()
    shutil.copy(d / "test.wfn", d / "second.wfn")  # two that fit: no guess
    p.reset()
    w._task_hints()
    assert "test.cif" in b.text.text() and ".wfn" not in b.text.text() or w.shown_structure().endswith(".wfn")


# ---- before Run
def test_fragment_rows_are_checked_against_the_cif(tmp_path):
    p = panel("tsc_disorder", cif=ZP2 / "ZP2.cif")
    row = lambda n, parts, f=None: {"wfn": str(f or ZP2 / f"ZP2_part{n}.gbw"), "parts": parts, "mult": "1", "charge": "0", "ecp": "0"}
    def first(*rows):
        p.set_option("dmin", 1.5)
        p.set_option("frag", list(rows))
        return next(iter(p.problems()), None)
    assert first(row(1, "0,1"), row(2, "0.2")) is None
    assert first(row(1, "9"), row(2, "0,2")) == "Row 1: part 9 is not in ZP2.cif (parts there: 1, 2)."
    assert first(row(1, "0,1"), row(2, "0 2")) == "Row 2: give the parts as numbers joined by a comma, such as 0,1, not 0 2."
    assert "write 0,-1" in first(row(1, "-1"))
    assert "gone.gbw for “File” does not exist" in first(row(1, "0,1", tmp_path / "gone.gbw"))
    p.set_option("mode", "own_cif")  # each row's own CIF counts
    p.set_option("cfrag", [{**row(1, "0,3"), "cif": str(ZP2 / "ZP2.cif")}])
    assert p.problems()[0].startswith("Row 1: part 3 is not in ZP2.cif")


def test_groups_name_the_missing_or_doubled_atom(monkeypatch):
    p = panel("eqc")
    labels = ["C1", "C2", "H3", "H4", "H5", "H6", "H7", "H8"]
    monkeypatch.setattr(p, "structure", lambda: "ethane.gbw")
    p.set_atom_labels(labels, "ethane.gbw")
    def group(*rows):
        p.set_option("frags", [{"atoms": a, "charge": str(c), "mult": str(m)} for a, c, m in rows])
        return p._atom_problem()
    A, B = [0, 2, 3, 4], [1, 5, 6, 7]
    assert group((A, 0, 2), (B, 0, 2)) == "" and group((A, 1, 1), (B, -1, 1)) == ""
    assert "at least two rows" in group((A, 0, 2))
    assert group((A, 0, 2), (B[:-1], 0, 1)).startswith("H8 is in no row")
    assert group((A, 0, 2), ([0, *B], 0, 2)).startswith("C1 is in row 1 and row 2")
    assert "row 1: an odd number of electrons cannot have multiplicity 1" in group((A, 0, 1), (B, 0, 1))
    r = panel("rgbi")
    r.set_option("groups", [{"atoms": [0, 1]}, {"atoms": [2, 0]}])  # not every atom has to be in a group
    assert r._atom_problem().startswith("1 is in row 1 and row 2")
    r.set_option("groups", [{"atoms": [0, 1]}, {"atoms": [2]}])
    assert r._atom_problem() == ""


def test_orbital_numbers_against_the_file(tmp_path):
    p = panel("maps", wfn=fchk(tmp_path / "m.fchk", alpha=49, beta=49))
    p.set_option("mo", ["54", "98"])
    assert not p.problems()
    p.set_option("mo", ["99"])
    assert p.problems() == ["There is no orbital 99: m.fchk has 98, 49 alpha and then 49 beta."]
    assert checks.orbital_name(tmp_path / "m_MO_53.cube", tmp_path / "m.fchk") == "Orbital 54 (beta 5)"
    assert checks.orbital_name(tmp_path / "m_MO_4.cube", tmp_path / "m.fchk") == "Orbital 5 (alpha 5)"
    assert checks.orbital_name(tmp_path / "m_MO_4.cube", EX / "epoxide/epoxide.gbw") == "Orbital 5"  # not read: no spin claimed
    assert checks.orbital_head(EX / "copper_complex/test.wfn")["alpha"] > 0


def test_nbo_labels_need_a_type():
    ok = lambda s: W.CHECKS["nbo_labels"](s, None, None)
    assert not any(map(ok, ("12,13", "lewis", "LP:O1", "BD:C2-C5,BD*:O1-C2", "BD:C5-C2", "LP:O1,7")))
    assert "BD:C2-C5" in ok("C5:C2")


def test_an_xyz_needs_its_coefficients(tmp_path):
    a, b = EX / "epoxide_xyz/epoxide.xyz", EX / "epoxide/epoxide.gbw"
    p = panel("interaction_energy", a=a, b=b)
    assert p.problems() == ["Fill in “Coefficients of the first molecule” under Advanced settings."]
    p.set_input("a", str(b))
    assert not p.problems()


def test_index_range_the_wrong_way_round_and_an_empty_table(tmp_path):
    p = panel("tsc_dmin", wfn=EX / "epoxide/epoxide.gbw", cif=EX / "epoxide/epoxide.cif")
    p.set_option("box", "-3 3 -3 3 0 3")
    assert not p.problems()
    p.set_option("box", "-3 3 3 -3 0 3")
    assert "the smallest k comes before the largest" in p.problems()[0]
    (t := tmp_path / "t.tsc").write_text("TITLE: x\nSCATTERERS: O1 C2\nDATA:\n")
    text, warn = checks.table_check(t)
    assert warn and text.startswith("The table holds no reflections")
    t.write_text("TITLE: x\nSCATTERERS: O1 C2\nDATA:\n1 0 0 1,0 1,0\n")
    assert checks.table_check(t) == ("2 scatterers in the table.", False)


def test_a_predicted_density_with_electrons_too_many_says_so(tmp_path):
    (t := tmp_path / "t.tsc").write_text("TITLE: x\nSCATTERERS: O1 C2\nDATA:\n1 0 0 1,0 1,0\n")
    log = lambda q: (tmp_path / "r.log").write_text(f"Table of Charges in electrons\n       Atom      ML\n        O1  {q}\n        C2  0.000\n"
                                                    "Total number of analytical Electrons: 64.294\n")
    log("-0.294")
    text, warn = checks.table_check(t, logs=[tmp_path / "r.log"])
    assert "0.29 e away from a whole number" in text and not warn
    log("-1.004")
    assert "whole number" not in checks.table_check(t, logs=[tmp_path / "r.log"])[0]


def test_a_folder_without_a_salted_model_is_refused(tmp_path):
    p = panel("maps", xyz=EX / "epoxide_xyz/epoxide.xyz", salted_model=tmp_path)
    p.set_option("source", "salted")
    assert p.problems() == [f"The folder {tmp_path.name} for “SALTED model” holds no .salted file."]
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub/m.salted").write_bytes(b"x")  # NoSpherA2 looks in the folders below too
    assert not p.problems()


def test_dusk_refuses_a_basis_set_without_the_element_before_run(tmp_path):
    (x := tmp_path / "hi.xyz").write_text("2\n\nH 0 0 0\nI 0 0 1.6\n")
    p = panel("maps", xyz=x)
    p.set_option("source", "dusk")
    assert not p.problems()
    p.set_option("dusk_basis", "cc-pvdz")
    assert p.problems() == ["cc-pvdz has no functions for I; choose another basis set."]


def test_npa_needs_a_basis_set_and_spherical_shells(tmp_path):
    p = panel("charges", wfn=EX / "copper_complex/test.wfn")
    assert "needs a .gbw or .fchk or .fch or .molden file" in p.problems()[0]
    p.set_option("scheme", "hirshfeld")
    assert not p.problems()
    p = panel("charges", wfn=fchk(tmp_path / "pure.fchk"))
    assert said(p) == "Ready to run."
    p.set_input("wfn", str(fchk(tmp_path / "cart.fchk", "0 2")))
    assert "cart.fchk has Cartesian d or f shells" in said(p) and p.run_btn.isEnabled()  # a warning, no block
    (own := tmp_path / "own.fchk").write_text("TITLE" + (tmp_path / "cart.fchk").read_text()[1:])  # as “Convert” writes it
    p.set_input("wfn", str(own))
    assert said(p) == "Ready to run."


def test_two_files_that_do_not_belong_together(tmp_path):
    a, b = EX / "epoxide/epoxide.gbw", EX / "acetylene_field/zero.wfn"
    p = panel("density_difference", wfn=a, wfn2=a)
    assert "are the same file" in said(p)
    atoms = {str(a): load_structure(EX / "epoxide_xyz/epoxide.xyz"), str(b): None}
    p.atoms_of = atoms.get
    p.set_input("wfn2", str(b))
    assert said(p) == "Ready to run."  # still being read
    atoms[str(b)] = load_structure(b)
    p._changed()
    assert "do not hold the same atoms" in said(p) and p.run_btn.isEnabled()
    atoms[str(b)] = atoms[str(a)]
    p._changed()
    assert said(p) == "Ready to run."
    for d in "AB":
        (tmp_path / d).mkdir()
        shutil.copy(a, tmp_path / d / "orca.gbw")
    p = panel("density_difference", wfn=tmp_path / "A/orca.gbw", wfn2=tmp_path / "B/orca.gbw")
    assert said(p) == "Ready to run."
    made = [W.declared(p.wf, p.state(), tmp_path / n)["label"] for n in ("orca_rho.cube", "orca_2_rho.cube")]
    assert made == ["Density of the first wavefunction", "Density of the second wavefunction"]
    if os.name == "nt":  # one file name in Windows
        (tmp_path / "B/orca.gbw").rename(tmp_path / "B/Orca.gbw")
        p.set_input("wfn2", tmp_path / "B/Orca.gbw")
        assert W.declared(p.wf, p.state(), tmp_path / "Orca_2_rho.cube")["label"] == "Density of the second wavefunction"


@needs_dll
def test_the_window_reads_both_files_for_that_warning(make):
    w = make()
    w.show_workflow("density_difference")
    p = w.current_panel()
    p.set_input("wfn", str(EX / "epoxide/epoxide.gbw"))
    p.set_input("wfn2", str(EX / "acetylene_field/zero.wfn"))
    assert wait(lambda: "do not hold the same atoms" in said(p), 30000)


# ---- settings that do nothing are not offered
def test_settings_without_effect_are_hidden():
    shown = lambda wid, src, k: W.visible(DEFS[wid], next(o for o in DEFS[wid]["options"] if o["key"] == k),
                                          {o["key"]: W.default(o) for o in DEFS[wid]["options"]} | {"source": src})
    for wid in ("tsc_hkl", "tsc_dmin"):
        assert [shown(wid, s, "charge") for s in ("file", "dusk", "salted")] == [True, False, True]
        assert [shown(wid, s, "mult") for s in ("file", "dusk", "salted")] == [True, False, False]
        assert [shown(wid, s, k) for s in ("file", "dusk", "salted") for k in ("partition", "acc")] == [True] * 4 + [False] * 2
    assert shown("tsc_rifit", "file", "charge") and not shown("tsc_rifit", "dusk", "charge")
    src = next(o for o in DEFS["tsc_salted"]["options"] if o["key"] == "source")
    assert {c["value"]: shown("tsc_salted", c["value"], "charge") for c in src["choices"]} == {
        c["value"]: c["value"] in ("model", "folder") for c in src["choices"]}


def test_fukui_hands_over_maps_that_ask_for_an_orbital():
    x = next(x for x in DEFS["fukui"]["next"] if x["workflow"] == "maps")
    p = W.WorkflowPanel(DEFS["maps"])
    p.apply_carry({"inputs": {"wfn": str(EX / "epoxide/epoxide.gbw")}, "options": x["options"]})
    assert p.problems() == ["Tick at least one map, or give an orbital number."]


def test_a_line_goes_on_by_two_angstrom_in_the_unit_the_library_takes():
    o = next(o for o in DEFS["cube_tools"]["options"] if o["key"] == "padding")
    assert o["unit"] == "bohr" and o["default"] == pytest.approx(2 * 1.8897, abs=0.05)


# ---- after a run
def test_missing_results_come_with_the_logs_warning(tmp_path):
    p = panel("fukui", wfn=EX / "copper_complex/test.wfn")
    (log := tmp_path / "NoSpherA2_cube.log").write_text("Calculating\nWARNING: Could not identify a HOMO/LUMO pair. Skipping the Fukui functions.\n")
    p.show_results([{"kind": "log", "path": log, "label": "log"}], True, "")
    text = p.findChild(QtWidgets.QLabel, "missingOutputs").text()
    assert "WARNING: Could not identify a HOMO/LUMO pair" in text and "may say why" not in text
    assert p.findChild(QtWidgets.QLabel, "resultStatus").property("state") == "warning"


def test_nbo_pictures_are_named_by_their_orbital(tmp_path):
    p = panel("nbo", wfn=EX / "epoxide/epoxide.gbw")
    p.set_option("what", "cubes")
    p.set_option("orbitals", "LP:O1,BD:C2-C5")
    (tmp_path / "NoSpherA2_cube.log").write_text("NBO 4 LP O1, atoms (%): O1 100.00, norm lost\nNBO 6 BD C2-C5 beta, atoms (%): C5 50.08 C2 49.87\n"
                                                 "NLMO 4 LP O1, 99.66 % parent NBO, atoms (%): O1 99.66\n")
    out = [{"kind": "cube", "path": tmp_path / f"epoxide_{n}.cube"} for n in ("NBO_4", "NBO_6")]
    p.show_results(out, True, "")
    rows = [x.text() for x in p.findChildren(QtWidgets.QLabel, "outputLabel")]
    assert rows == ["NBO 4, LP O1 (epoxide_NBO_4.cube)", "NBO 6, BD C2-C5 beta (epoxide_NBO_6.cube)"]
    assert checks.orbital_name(tmp_path / "epoxide_NLMO_4.cube", None) == "NLMO 4, LP O1"


def test_the_folded_lines_follow_the_inputs(tmp_path):
    p = panel("maps", wfn=EX / "epoxide/epoxide.gbw")
    p.show_results([{"kind": "cube", "path": tmp_path / "epoxide_rho.cube"}], True, "")
    line = p.steps[0][-1]
    assert line.isVisibleTo(p) and line.full == "Wavefunction: epoxide.gbw"
    p.set_input("wfn", str(EX / "acetylene_field/zero.wfn"))
    p.set_option("res", 0.5)
    assert line.full == "Wavefunction: zero.wfn" and p.steps[1][-1].full == "1 setting changed: Grid spacing"
    assert p.steps[0][-2].isHidden()  # stays folded


def test_a_newer_cif_is_said_beside_run(tmp_path):
    for f in ("epoxide.gbw", "epoxide.cif", "epoxide.hkl"):
        src = EX / "epoxide" / f
        shutil.copy(src if src.exists() else EX / "epoxide_xyz" / f, tmp_path)
    p = panel("tsc_hkl", wfn=tmp_path / "epoxide.gbw", cif=tmp_path / "epoxide.cif", hkl=tmp_path / "epoxide.hkl")
    (t := tmp_path / "experimental.tscb").write_bytes(b"")
    p.show_results([{"kind": "tsc", "path": t}], True, "")
    assert said(p).startswith("Finished ")
    os.utime(tmp_path / "epoxide.cif", (time.time() + 60,) * 2)
    p._changed()
    assert said(p) == "The CIF changed after the last table was written: Run makes a new one."
    assert p.findChild(QtWidgets.QLabel, "problemLabel").property("state") == "warning"


def test_saving_a_preset_names_the_table_it_leaves_out(tmp_path, monkeypatch):
    monkeypatch.setattr(W.P, "user_dir", lambda *a: tmp_path, raising=False)
    monkeypatch.setattr(W.P, "save", lambda p: None)
    p = panel("tsc_disorder")
    p.set_option("frag", [{"wfn": str(ZP2 / "ZP2_part1.gbw"), "parts": "0,1", "mult": "1", "charge": "0", "ecp": "0"}])
    p.save_preset("dis")
    assert "without Fragments (shared CIF)" in p.preset_note.text()
    p.save_preset("dis", include_files=True)
    assert "without" not in p.preset_note.text()


def test_a_file_that_is_not_what_it_claims_is_marked(tmp_path):
    (tmp_path / "notcif.cif").write_text("just a text")
    (tmp_path / "empty.hkl").write_bytes(b"")
    p = panel("tsc_iam", cif=tmp_path / "notcif.cif", hkl=EX / "epoxide_xyz/epoxide.hkl", xyz=EX / "epoxide_xyz/epoxide.xyz")
    assert p.slots["cif"].state.text().startswith("notcif.cif has no unit cell") and p.slots["cif"].property("state") == "warning"
    assert said(p).startswith("Ready to run, but check this: notcif.cif has no unit cell") and p.run_btn.isEnabled()
    p.set_input("cif", EX / "epoxide_xyz/epoxide.cif")
    assert said(p) == "Ready to run." and p.slots["cif"].state.text() == "Ready."
    p.set_input("hkl", tmp_path / "empty.hkl")
    assert p.slots["hkl"].state.text() == "empty.hkl is empty." and "empty.hkl is empty." in said(p)


def test_atoms_nearly_on_top_of_each_other_are_named(tmp_path):
    (tmp_path / "w.xyz").write_text("4\n\nO 0 0 0\nH 0.96 0 0\nH -0.24 0.93 0\nH 0.96 0 0.2\n")
    p = W.WorkflowPanel(DEFS["maps"])
    p.set_option("source", "dusk")
    p.set_option("dusk_mult", 2)
    p.set_input("xyz", tmp_path / "w.xyz")
    assert "H2 and H4 in w.xyz are only 0.20 Å apart." in said(p) and p.run_btn.isEnabled()
    assert checks.close_atoms(EX / "epoxide_xyz/epoxide.xyz") is None


def test_an_active_space_must_hold_its_electrons():
    p = panel("xcw")
    p.set_option("fit", "casci")
    def problem(orbitals, electrons):
        p.set_option("casci_orbitals", orbitals)
        p.set_option("casci_electrons", electrons)
        return " ".join(x for x in p.problems() if "Active" in x)
    assert problem(2, 2) == problem(2, 4) == ""
    assert problem(2, 6) == "“Active electrons”: 2 active orbitals hold at most 4 electrons, not 6."
    assert "even number, not 3" in problem(2, 3)


def test_a_line_needs_two_different_atoms():
    p = panel("cube_tools", wfn=EX / "epoxide/epoxide.gbw")
    p.set_option("task", "line")
    p.set_option("atom1", [0])
    p.set_option("atom2", [0])
    assert p.problems() == ["“First atom” and “Second atom” are the same atom: choose two different ones."]
    p.set_option("atom2", [1])
    assert p.problems() == []


def test_a_cube_conversion_says_when_it_writes_over_an_older_file(tmp_path):
    a, b = tmp_path / "s.cube", tmp_path / "s.cubeb"
    a.write_text("x")
    b.write_text("x")
    os.utime(a, (1000, 1000))
    p = panel("cube_tools", cube=b)
    assert p.values["task"] == "text"  # turned round by the file
    assert said(p) == "Ready to run. s.cube exists and will be replaced."
    os.utime(a)  # made from s.cubeb: running again replaces nothing of the user's
    os.utime(b, (2000, 2000))
    p._changed()
    assert said(p) == "Ready to run."


def test_a_folded_step_opens_when_a_file_is_missing_there(tmp_path):
    p = panel("cube_tools", cube=EX / "sucrose_residual/sucrose_diff.cube")
    p.show_results([{"kind": "cube", "path": tmp_path / "sucrose_diff.cubeb"}], True, "")
    assert p.steps[0][-2].isHidden()
    p.set_option("task", "density")
    assert not p.steps[0][-2].isHidden() and p.steps[0][-1].isHidden() and said(p) == "Choose the wavefunction file."


def test_the_last_lambda_step_is_listed_first(tmp_path):
    p = panel("xcw")
    out = [{"kind": k, "path": tmp_path / f"NA2_{n}{e}", "group": f"λ = {g}"} for n, g in (("0000000", "0"), ("0025000", "0.025"), ("0050000", "0.05"))
           for k, e in (("wavefunction", ".fchk"), ("tsc", ".tscb"), ("wavefunction", ".wfn"))]
    p.show_results(out, True, "")
    rows = [x.text() for x in p.findChildren(QtWidgets.QLabel, "outputLabel")]
    assert [r[:8] for r in rows[:3]] == ["λ = 0.05"] * 3 and rows[0].endswith("(NA2_0050000.tscb)") and rows[-1].startswith("λ = 0:")


@needs_dll
def test_a_failed_step_before_the_task_has_no_results_of_the_task(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    shutil.copy(EX / "alanine/alanine.xyz", tmp_path)
    w = make()
    p = w.show_workflow("charges")
    p.set_option("source", "dusk")
    p.set_option("scheme", "npa")
    p.set_input("xyz", tmp_path / "alanine.xyz")
    p.run_btn.click()
    job = w.queue.runner.job
    job["outputs"], job["error"] = [{"kind": "log", "path": tmp_path / "NoSpherA2.log", "label": "Log"}], "the SCF failed"
    w.queue.runner.end(1)
    assert wait(lambda: p.job == "failed", 10000)
    assert [x.text() for x in p.findChildren(QtWidgets.QLabel, "outputLabel")] == ["Log (NoSpherA2.log)"] and "declared" not in job["outputs"][0]


@needs_dll
def test_a_cif_whose_atoms_lie_elsewhere_is_not_blamed(make, tmp_path, monkeypatch):
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    for f in ("epoxide.cif", "epoxide.hkl", "epoxide.xyz"):
        shutil.copy(EX / "epoxide_xyz" / f, tmp_path)
    w = make()
    p = w.show_workflow("tsc_iam", inputs={k: str(tmp_path / f"epoxide.{k}") for k in ("cif", "hkl", "xyz")})
    p.run_btn.click()
    w.queue.runner.job["error"] = "0 asym atoms is imposible! something is wrong with reading the CIF!"
    w.queue.runner.end(1)
    assert wait(lambda: p.job == "failed", 10000)
    text = p.findChild(QtWidgets.QLabel, "resultStatus").text()
    assert "No atom of the CIF lies where the wavefunction or molecule has one" in text and "imposible" not in text
