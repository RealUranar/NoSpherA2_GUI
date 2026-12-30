import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from nosgui import checks, workflow as W

EX = Path(__file__).parents[1] / "src/nosgui/examples"
DATA = Path(__file__).parent / "data"
DEFS = {d["id"]: d for d in W.load_workflows()}


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_atom_counts_from_cheap_headers_only(tmp_path):
    assert checks.wfn_atoms(EX / "copper_complex/test.wfn") == 18
    assert checks.wfn_atoms(EX / "epoxide_xyz/epoxide.xyz") == 7
    (tmp_path / "m.fchk").write_text("title\nSP RHF STO-3G\nNumber of atoms                            I                5\n")
    assert checks.wfn_atoms(tmp_path / "m.fchk") == 5
    assert checks.wfn_atoms(EX / "epoxide/epoxide.gbw") is None  # binary: not read
    (tmp_path / "bad.xyz").write_text("not a count\n")
    assert checks.wfn_atoms(tmp_path / "bad.xyz") is None
    assert checks.cif_atoms(EX / "disorder_zp2/ZP2.cif") == 50  # both parts
    assert checks.atom_count_note(EX / "copper_complex/test.wfn", EX / "copper_complex/test.cif") is None
    assert checks.atom_count_note(EX / "acetylene_field/zero.wfn", EX / "epoxide/epoxide.cif").startswith(
        "the wavefunction has 4 atoms, the CIF's asymmetric unit 7.")


def test_charge_tables_read_the_run_partition():
    text = (DATA / "epoxide.partition_log").read_text()
    t, = checks.charge_tables(text)
    assert t["scheme"] == "Hirshfeld" and t["sum"] == pytest.approx(0.001) and t["partitioned"] == 23.998665
    t, = checks.charge_tables(text, "tfvc")  # its total is spelt TVFC
    assert t["scheme"] == "TFVC" and t["sum"] == pytest.approx(0.003) and t["partitioned"] == 23.997510
    t, = checks.charge_tables((DATA / "xcw/h2w/SCF.log").read_text())  # labels such as o6 and H13a
    assert t["partitioned"] == 149.999073 and t["electrons"] == 150 and abs(t["sum"]) < 1e-9
    one = "Number of electrons: 10.000\nTable of Charges in electrons\n       Atom      ML\n        O1    -0.40\n        H2" \
          "     0.21\n        H3     0.20\nTotal number of analytical Electrons: 9.9900\n"
    t, = checks.charge_tables(one)
    assert t == {"scheme": "SALTED", "sum": pytest.approx(0.01), "partitioned": 9.99, "electrons": 10.0}


def test_table_check_line():
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tsc", EX / "tsc_tables/epoxide.cif", [DATA / "epoxide.partition_log"])
    assert not warn and text == ("7 scatterers in the table, 7 atoms in the CIF's asymmetric unit. "
                                 "Hirshfeld charges sum to +0.001 e; 23.999 electrons partitioned.")
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tscb", EX / "sucrose_iam/sucrose.cif", [DATA / "gone.log"])
    assert warn and text.startswith("7 scatterers in the table, 45 atoms in the CIF's asymmetric unit: they differ")


def test_a_charge_that_does_not_fit_the_wavefunction_is_reported():
    log, table = DATA / "epoxide.partition_log", EX / "tsc_tables/fixture.tsc"
    for charge in (None, 0):
        assert not checks.table_check(table, None, [log], None, charge)[1]
    text, warn = checks.table_check(table, None, [log], None, 2)
    assert warn and text.startswith("Charge is set to +2, but the electrons of the wavefunction give +0")


def test_step_4_shows_the_check(tmp_path):
    p = W.WorkflowPanel(DEFS["tsc_hkl"])
    out = {"kind": "tsc", "path": EX / "tsc_tables/fixture.tscb", "label": "Form-factor table",
           "cif": str(EX / "p1_xcw/P1_test.cif"), "log": DATA / "xcw/h2w/SCF.log"}
    p.show_results([out], True, "Took 1 s.")
    check = p.findChild(QtWidgets.QLabel, "tableCheck")
    assert check.property("state") == "warning"
    assert check.text().endswith("Hirshfeld charges sum to +0.000 e; 149.999 electrons partitioned of 150.")
    p.show_results([], True, "Took 1 s.")
    assert p.findChild(QtWidgets.QLabel, "tableCheck") is None


def test_atom_count_warns_before_run_without_blocking():
    p = W.WorkflowPanel(DEFS["tsc_hkl"])
    p.set_input("wfn", EX / "acetylene_field/zero.wfn")
    p.set_input("cif", EX / "epoxide_xyz/epoxide.cif")
    p.set_input("hkl", EX / "epoxide_xyz/epoxide.hkl")
    label = p.findChild(QtWidgets.QLabel, "problemLabel")
    assert p.problems() == [] and p.findChild(QtWidgets.QPushButton, "runButton").isEnabled()
    assert label.text().startswith("Ready to run, but the wavefunction has 4 atoms") and label.property("state") == "warning"
    for k, f in (("wfn", "test.wfn"), ("cif", "test.cif"), ("hkl", "test.hkl")):
        p.set_input(k, EX / "copper_complex" / f)
    assert label.text() == "Ready to run." and label.property("state") == "ok"
    # SALTED's own "source" (model, folder, coef) is not a density source: its positions are still the wfn slot
    st = {"source": "model", "wfn": str(EX / "epoxide_xyz/epoxide.xyz"), "cif": str(EX / "copper_complex/test.cif")}
    assert W.atom_count_warning(DEFS["tsc_salted"], st).startswith("the .xyz file has 7 atoms")
    assert W.atom_count_warning(DEFS["tsc_iam"], {"xyz": st["wfn"], "cif": st["cif"]}).startswith("the .xyz file has 7 atoms")
    assert W.atom_count_warning(DEFS["tsc_tools"], st) is None


def test_dummy_atoms_are_no_atoms_and_one_is_singular(tmp_path):
    cif = tmp_path / "du.cif"
    cif.write_text("data_t\n_cell_length_a 10\n_cell_length_b 10\n_cell_length_c 10\n_cell_angle_alpha 90\n"
                   "_cell_angle_beta 90\n_cell_angle_gamma 90\nloop_\n_atom_site_label\n_atom_site_type_symbol\n"
                   "_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\n_atom_site_calc_flag\n"
                   "C1 C 0 0 0 .\nDu1 Du 0.1 0.1 0.1 .\nX2 C 0.2 0.2 0.2 dum\nQ1 Q 0.3 0.3 0.3 .\nD1 D 0.4 0.4 0.4 .\n")
    assert checks.cif_atoms(cif) == 2  # C1 and the deuterium D1
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tsc", cif)
    assert warn and text.startswith("7 scatterers in the table, 2 atoms in the CIF's")
    cif.write_text(cif.read_text().replace("D1 D", "Du2 Du"))
    assert checks.table_check(EX / "tsc_tables/fixture.tsc", cif)[0].startswith("7 scatterers in the table, 1 atom in the")


def test_table_check_never_raises(monkeypatch):
    def boom(*a, **k):
        raise KeyError("broken header")
    monkeypatch.setattr(checks, "tsc_summary", boom)
    monkeypatch.setattr(checks, "cif_atoms", boom)
    monkeypatch.setattr(checks, "charge_tables", boom)
    assert checks.table_check(EX / "tsc_tables/fixture.tsc", EX / "tsc_tables/epoxide.cif", [DATA / "epoxide.partition_log"]) == ("", False)


def test_atoms_a_salted_model_left_spherical_are_a_warning(tmp_path):
    bar, log = "!" * 100, tmp_path / "NoSpherA2.log"
    log.write_text(f"WARNING: the prediction misses the electron count by more than 0.5 e; check\n{bar}\n"
                   "!!! WARNING: 1 atom(s) are NOT described by the SALTED model but by spherical (Thakkar) densities\n"
                   "!!! their form factors are IAM quality; use a model that covers these elements and environments\n"
                   f"!!! atoms (charge): Se1(-0.029)\n!!! a note\n{bar}\n")
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tsc", None, [log, log])
    assert warn and text.count("does not describe 1 atom: Se1. Its form factor is spherical (IAM)") == 1 and "electron count" in text, text
    names = [f"Co{i}" for i in range(1, 31)]
    log.write_text(f"{bar}\n!!! WARNING: 30 atom(s) are NOT described by the SALTED model but by spherical (Thakkar) densities\n"
                   "!!! their form factors are IAM quality; use a model that covers these elements and environments\n"
                   f"!!! atoms: {' '.join(names[:18])}\n!!!       {' '.join(names[18:])}\n{bar}\n")
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tsc", None, [log])
    assert warn and f"30 atoms: {', '.join(names[:12])} and 18 more. Their" in text, text


def test_reflections_a_merge_left_out_are_a_warning(tmp_path):
    log = tmp_path / "NoSpherA2.log"
    log.write_text("Reading file number 2: b.tsc\nWARNING: 86 reflection(s) are not in every table and are left out, e.g. 3 -1 2\n")
    text, warn = checks.table_check(EX / "tsc_tables/fixture.tsc", None, [log])
    assert warn and text == ("86 reflections not in every table are missing from the merged one, for example 3 -1 2: make the tables "
                             "again for the same reflections. 7 scatterers in the table.")
    p = W.WorkflowPanel(DEFS["tsc_tools"])
    for task, state in (("merge", "warning"), ("to_text", None)):
        p.set_option("task", task)
        p.show_results([{"kind": "tsc", "path": EX / "tsc_tables/fixture.tsc", "label": "Merged table", "log": log}], True, "Took 1 s.")
        check = p.findChild(QtWidgets.QLabel, "tableCheck")
        assert (check and check.property("state")) == state


def test_charges_that_show_missing_or_doubled_cores_are_a_warning(tmp_path):
    def run(electrons, ecp, charges, counted):
        log = tmp_path / "NoSpherA2.log"
        log.write_text(f"Number of electrons: {electrons}\n" + (f"Number of ECP electrons: {ecp}\n" if ecp else "") +
                       "Table of Charges in electrons\n      Atom Hirshfeld\n" + "".join(f"       {a}   {q}\n" for a, q in charges) +
                       f"Total number of electrons:\n Hirshfeld:  {counted}\n")
        return checks.table_check(EX / "tsc_tables/fixture.tsc", None, [log])
    text, warn = run(70.0, 116, [("Hg1", 0.276), ("I2", -0.139), ("I3", -0.139)], 186.002)
    assert not warn and text.endswith("186.002 electrons partitioned of 70 in the file plus 116 core electrons.")
    text, warn = run(70.0, 0, [("Hg1", 60.276), ("I2", 27.861), ("I3", 27.861)], 70.002)
    assert warn and "add up to +116 e" in text and "“def2 ECPs (ORCA)”" in text
    text, warn = run(18.0, 0, [("O1", 1.761), ("C2", 1.940), ("H2a", 0.09), ("H2b", 0.09), ("C3", 1.941), ("H3a", 0.09), ("H3b", 0.09)], 18.004)
    assert warn and "“Cores of an xTB calculation”" in text
    text, warn = run(186.0, 116, [("Hg1", -59.8), ("I2", -28.1), ("I3", -28.1)], 301.998)
    assert warn and "116 core electrons were added to a wavefunction that has them already" in text
    text, warn = run(10.0, 0, [("N1", -0.5), ("H2", 0.375), ("H3", 0.375), ("H4", 0.375), ("H5", 0.375)], 10.0)
    assert not warn, text  # an ion is no mistake


def test_element_of_a_label():
    assert [checks.element(l) for l in ("Ha", "H2a", "Hg1", "Ca1", "C1A", "Hb", "06a5b4")] == ["H", "H", "Hg", "Ca", "C", "H", None]


def test_a_deformation_map_of_an_ecp_calculation_says_its_holes_are_not_real(tmp_path):
    log = tmp_path / "NoSpherA2_cube.log"
    p = W.WorkflowPanel(DEFS["maps"])
    for text, cube, warns in (("116 core electrons: treating them as ECP atoms, as -ECP would.\n", "m_def", True), ("", "m_def", False),
                              ("treating them as ECP atoms", "m_rho", False)):
        log.write_text(text)
        p.show_results([{"kind": "cube", "path": tmp_path / f"{cube}.cube", "label": "Map"}, {"kind": "log", "path": log, "label": "Log"}], True, "")
        note = p.findChild(QtWidgets.QLabel, "tableCheck")
        assert (note is not None) == warns and (not warns or note.text().startswith("Deformation density: this calculation used core"))
