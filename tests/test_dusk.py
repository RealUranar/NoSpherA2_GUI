import json, os, shutil, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6 import QtWidgets

from nosgui import dusk
from nosgui.cube import ANGSTROM
from nosgui.structure import Structure, load_structure
from test_worker import DLL, REPO, run_worker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_dusk  # noqa: E402

DATA = Path(__file__).with_name("data")
WATER_XYZ = REPO / "tests/ccsd_water/water.xyz"
live = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
repo = pytest.mark.skipif(not (REPO / "dusk/data/basis").is_dir() or not (REPO / "Src/basis_data.cpp").is_file(),
                          reason="needs a built NoSpherA2 dusk-bite clone: Src/basis_data.cpp is written by its build")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def water():
    return Structure(np.array([8, 1, 1]), np.array([[0, 0, 0.1173], [0, 0.7572, -0.4692], [0, -0.7572, -0.4692]]) * ANGSTROM,
                     None, Path("water.xyz"))


def oh():
    return Structure(np.array([8, 1]), np.array([[0, 0, 0], [0, 0, 0.97 * ANGSTROM]]), None, Path("oh.xyz"))


def log(name):
    return (DATA / f"dusk_{name}.log").read_text()


@repo
def test_committed_data_is_current():
    assert gen_dusk.build() == dusk.data(), "rerun tools/gen_dusk.py"


def test_toml_round_trip_writes_what_dusk_reads(tmp_path):
    s = {"threads": 4, "input": "C:/a b/w.xyz", "method": "pbe0", "basis": "def2-svp", "charge": -1, "multiplicity": 2,
         "spherical": True, "output": "fchk", "df-basis": "def2-universal-jkfit", "ccsd_tol": 1e-7}
    dusk.write_input(tmp_path / "x.toml", s)
    text = (tmp_path / "x.toml").read_text()
    assert text.startswith("threads = 4\n\n[scf]\n") and 'output = "fchk"' in text and "[" not in text.split("[scf]")[1]
    assert dusk.read_input(tmp_path / "x.toml") == s
    with pytest.raises(ValueError):
        (tmp_path / "bad.toml").write_text("[cube]\nx = 1\n")
        dusk.read_input(tmp_path / "bad.toml")


def test_load_leaves_out_what_dusk_does_not_read(app, tmp_path):
    shutil.copy(WATER_XYZ, tmp_path / "w.xyz")
    (tmp_path / "y.toml").write_text('threads = 2\nverbosity = "high"\n\n[scf]\ninput = "w.xyz"\nmethod = "b3lyp"\n'
                                     'basis = "def2-tzvp"\nspherical = true\nccsd_tol = 1e-7\nunrestricted = true\n'
                                     'output = ["fchk"]\ndft_grid_max_angular = 110\n')
    p = dusk.DuskPanel()
    p.load_input(tmp_path / "y.toml")
    s = p.settings()
    assert s["method"] == "b3lyp" and s["basis"] == "def2-tzvp" and s["threads"] == 2 and s["ccsd_tol"] == 1e-7
    assert "unrestricted" not in s and "verbosity" not in s and s["output"] == "fchk" and p.grid.currentIndex() == 0
    assert "unrestricted, verbosity" in p.banner.text() and set(s) <= dusk.toml_keys()


def test_fixture_input_reads():
    s = dusk.read_input(REPO / "tests/alanine_integrated_occ/alanine.toml")
    assert s["method"] == "r2scan" and s["df-basis"] == "def2-universal-jkfit" and s["threads"] == 8
    assert set(s) <= dusk.toml_keys()


def test_methods_and_basis_sets_are_grouped():
    groups = dict(dusk.methods())
    assert [m["key"] for m in groups["Recommended DFT"]] == ["r2scan", "pbe0", "b3lyp", "wb97x", "pbe"]
    fam = {m["key"]: m["family"] for g in groups.values() for m in g}
    assert fam["r2scan"] == "meta-GGA" and fam["pbe0"] == "hybrid GGA" and fam["wb97x"] == "range-separated hybrid"
    assert fam["lda"] == "LDA" and fam["blyp"] == "GGA" and fam["wb97mv"] == fam["hse06"] == fam["m11"] == "range-separated hybrid"
    assert fam["b97mv"] == fam["m11l"] == "meta-GGA" and "pbeh" not in fam and "svwn" not in fam  # aliases of pbe0 and lda
    assert {"mp2", "ccsd(t)", "casci", "tddft", "hf"} <= set(fam)
    b = dict(dusk.basis_sets())
    assert "6-31g(d,p)" in b["Pople"] and b[dusk.X2C] == ["x2c-svpall", "x2c-tzvpall", "x2c-tzvppall"]
    assert "def2-svp" in b["def2 (Karlsruhe)"] and "def2-universal-jkfit" in b[dusk.AUX] and b["Minimal"] == ["sto-3g"]
    every = sum(b.values(), [])
    assert not any(n in every for n in ("ptb-vdzp", "jorge-dzp-dkh", "minao", "admm-1", "cc-pvdz-f12-optri"))
    assert [dusk.kind(m) for m in ("uhf", "df-ccsd", "pbe", "cis", "fci")] == ["hf", "correlated", "dft", "td", "ci"]


def test_dashes_in_a_functional_name_do_not_matter():
    for m in ("wb97m-v", "wb97mv", "m06-2x", "cam-b3lyp", "gga_x_pbe,gga_c_pbe"):
        assert dusk.known_functional(m), m
    assert not dusk.known_functional("m06-3x")
    assert dusk.exact_exchange("M06-2X") and not dusk.exact_exchange("b97m-v")
    label = {m["key"]: m["label"] for _, g in dusk.methods() for m in g}
    assert label["m062x"].startswith("M06-2X") and label["wb97mv"].startswith("ωB97M-V")


@pytest.mark.parametrize("task", ["opt", "freq", "opt+freq"])
def test_d4_has_a_gradient(task):
    assert not any("D4" in p for p in dusk.validate({"method": "pbe", "basis": "def2-svp", "spherical": True, "dispersion": "d4", "task": task}, water()))


def test_validate_in_plain_words():
    ok = {"method": "pbe", "basis": "def2-svp", "spherical": True}
    assert dusk.validate(ok, water()) == []
    assert any("Choose a molecule" in p for p in dusk.validate(ok, None))
    assert any("cannot have multiplicity 2" in p for p in dusk.validate({**ok, "multiplicity": 2}, water()))
    assert dusk.validate({**ok, "multiplicity": 2}, oh()) == []  # unrestricted by itself
    assert dusk.validate({**ok, "method": "ccsd(t)", "multiplicity": 2}, oh()) == []  # UHF reference
    assert any("closed shell" in p for p in dusk.validate({**ok, "method": "fci", "multiplicity": 2}, oh()))
    assert dusk.validate({**ok, "method": "cis", "multiplicity": 2}, oh()) == []  # UHF/UKS response
    assert any("Triplet" in p for p in dusk.validate({**ok, "method": "tda", "multiplicity": 2, "td_triplet": True}, oh()))
    assert any("Local CCSD" in p for p in dusk.validate({**ok, "method": "ccsd(t)", "ccsd_local": True}, water()))
    assert any("Cartesian" in p for p in dusk.validate({**ok, "spherical": False}, water()))
    assert any("no basis set 'def2-xyz'" in p for p in dusk.validate({**ok, "basis": "def2-xyz"}, water()))
    assert dusk.validate({**ok, "basis": "6-31g(d,p)"}, water()) == []
    assert "ptb-vdzp stops with an error with this NoSpherA2 version; choose another basis set." in dusk.validate({**ok, "basis": "ptb-vdzp"}, water())
    assert any("made for X2C" in p for p in dusk.validate({**ok, "basis": "x2c-svpall"}, water()))
    assert dusk.validate({**ok, "basis": "x2c-svpall", "relativistic": "x2c"}, water()) == []
    assert "jorge-dzp-dkh gives a wrong energy with this NoSpherA2 version; choose another basis set." in dusk.validate({**ok, "basis": "jorge-dzp-dkh"}, water())
    xe = Structure(np.array([54]), np.zeros((1, 3)))
    assert any("sto-3g has no functions for Rn" in p for p in dusk.validate({**ok, "basis": "sto-3g"}, Structure(np.array([86]), np.zeros((1, 3)))))
    assert dusk.validate({**ok, "basis": "sto-3g"}, xe) == []  # all-electron
    assert any("Xe needs an ECP" in p for p in dusk.validate({**ok, "basis": "def2-tzvpp"}, xe))
    assert dusk.validate({**ok, "basis": "def2-tzvp"}, xe) == []
    assert any("does not know the method 'pbe7'" in p for p in dusk.validate({**ok, "method": "pbe7"}, water()))
    assert dusk.validate({**ok, "method": "gga_x_pbe,gga_c_pbe"}, water()) == []
    fit = {**ok, "df-basis": "def2-svp-rifit"}
    assert any("density-fitted correlation only for" in p for p in dusk.validate({**fit, "method": "df-ccsd(t)"}, water()))
    assert any("needs a fitting basis" in p for p in dusk.validate({**ok, "method": "ri-mp2"}, water()))
    assert any("needs a fitting basis" in p for p in dusk.validate({**ok, "method": "ri-b2plyp"}, water()))
    for m in ("ri-mp2", "df-mp2", "df-ccsd", "b2plyp", "b2gp-plyp", "ri-dsd-pbep86"):
        assert dusk.validate({**fit, "method": m}, water()) == [], m
    assert dusk.validate({**ok, "method": "df-ccsd"}, water()) == dusk.validate({**ok, "method": "b2plyp"}, water()) == []
    assert dusk.validate({**ok, "method": "ccsd", "ccsd_backend": "df"}, water()) == []
    assert any("only with the method CCSD" in p for p in dusk.validate({**ok, "method": "mp2", "ccsd_backend": "df"}, water()))
    assert any("exact or df" in p for p in dusk.validate({**ok, "method": "ccsd", "ccsd_backend": "ri"}, water()))
    assert any("unrelaxed canonical" in p for p in dusk.validate({**ok, "method": "df-ccsd", "ccsd_local": True}, water()))
    assert any("unrelaxed canonical" in p for p in dusk.validate({**ok, "method": "df-ccsd", "ccsd_density": "relaxed"}, water()))
    assert any("fitting basis sarc2-qzv-dkh2-jkfit has no functions" in p
               for p in dusk.validate({**ok, "method": "ri-mp2", "df-basis": "sarc2-qzv-dkh2-jkfit"}, water()))
    assert [dusk.kind(m) for m in ("b2plyp", "ri-b2gp-plyp", "pbe0")] == ["correlated", "correlated", "dft"]
    assert [dusk.fit_used(m) for m in ("pbe", "mp2", "ri-mp2", "ccsd", "df-ccsd", "ccsd(t)", "pwpb95", "fci")] == [
        True, False, True, False, True, False, True, False]
    assert any("CASCI needs" in p for p in dusk.validate({**ok, "method": "casci"}, water()))
    assert any("one of the states" in p for p in dusk.validate({**ok, "method": "cis", "td_roots": 2, "td_root": 2}, water()))
    assert any("does not read solvent_name" in p for p in dusk.validate({**ok, "solvent_name": "water"}, water()))
    assert any("fitting basis sarc2-qzv-dkh2-jkfit has no functions for H, O" in p
               for p in dusk.validate({**ok, "df-basis": "sarc2-qzv-dkh2-jkfit"}, water()))
    assert dusk.spin_text(10, 1) == "10 electrons, closed shell"
    cas = {**ok, "method": "casci", "ci_active_orbitals": 4, "ci_active_electrons": 4}
    assert dusk.validate({**cas, "ci_multiplicity": 3}, water()) == dusk.validate({**cas, "ci_multiplicity": 0}, water()) == []
    assert any("odd multiplicity" in p for p in dusk.validate({**cas, "ci_multiplicity": 2}, water()))
    assert any("no states of multiplicity 7: make the active space larger" in p for p in dusk.validate({**cas, "ci_multiplicity": 7}, water()))
    assert dusk.validate({**ok, "method": "fci", "ci_multiplicity": 3}, water()) == []
    assert any("auto, dense or davidson" in p for p in dusk.validate({**ok, "method": "tda", "td_solver": "lanczos"}, water()))
    assert any("auto or sad" in p for p in dusk.validate({**ok, "guess": "core"}, water()))


def test_electron_count_leaves_out_the_ecp_core(app):
    hi = Structure(np.array([1, 53]), np.array([[0, 0, 0], [0, 0, 3.0]]), None, Path("hi.xyz"))
    assert dusk.electrons(hi) == 54 and dusk.electrons(hi, basis="def2-svp") == 26  # I: 28-electron ECP
    assert dusk.electrons(water(), basis="def2-svp") == 10
    assert not dusk.validate({"method": "hf", "basis": "def2-svp", "spherical": True}, hi)
    p = dusk.DuskPanel()
    p.set_structure(hi)
    assert p.electrons.text().startswith("26 electrons")


def test_estimate():
    assert dusk.basis_functions(water(), "def2-svp") == 24 and dusk.basis_functions(water(), "cc-pvdz") == 24
    big = Structure(np.full(60, 6), np.zeros((60, 3)))
    assert dusk.estimate(water(), "def2-svp", "pbe")["cost"] == "seconds"
    assert dusk.estimate(big, "def2-tzvp", "ccsd(t)")["cost"] == "a long time (hours)"


def test_parse_scf_log():
    r = dusk.parse_scf_log(log("pbe_df"))
    assert r["converged"] and len(r["iterations"]) == 7 and r["error"] is None
    assert r["iterations"][-1] == (7, -76.2720277996, 2.852e-11, 2.667e-07, False) and r["iterations"][0][2] == 76.16
    assert (r["total"], r["method"], r["basis"], r["aux"], r["grid"]) == (-76.2720277996, "pbe", "def2-svp", "def2-universal-jkfit", 3)
    m = dusk.parse_scf_log(log("mp2"))
    assert m["total"] == -76.0267720534 and m["correlation"] == {"mp2": -76.2284380195, "MP2 correlation": -0.2016659661}
    assert m["occupations"].startswith("Natural occupations: 2.000003 1.987065")
    t = dusk.parse_scf_log(log("tddft"))
    assert [x["ev"] for x in t["excitations"]] == [7.6101, 9.4738, 9.9377] and [x["density"] for x in t["excitations"]] == [False, True, False]
    assert t["excitations"][2]["f"] == 0.080324 and "tddft, root 1" in t["correlation"]
    c = dusk.parse_scf_log(log("casci"))
    assert [x["hartree"] for x in c["states"]] == [-76.0273190219, -75.676221448] and c["states"][0]["density"]
    assert c["occupations"].startswith("Active natural occupations: 1.999780")
    f = dusk.parse_scf_log(log("failed"))
    assert f["error"].startswith('method = "df-ccsd" needs density-fitted correlation') and not f["iterations"]


def test_parse_running_log():
    text = log("pbe_df")
    r = dusk.parse_scf_log(text[:text.index("   5 ") + 20])  # the 5th line cut short while written
    assert not r["converged"] and r["total"] is None and len(r["iterations"]) == 4


def test_wavefunction_path(tmp_path):
    t = tmp_path / "w.toml"
    assert dusk.wavefunction_path({"method": "pbe", "output": "fchk"}, t) == tmp_path / "w.owf.fchk"
    assert dusk.wavefunction_path({"method": "mp2", "output": "fchk"}, t) == tmp_path / "w.owf.fchk"
    assert dusk.wavefunction_path({"method": "pbe"}, t) is None
    assert dusk.wavefunction_path({"method": "tda"}, t) == dusk.wavefunction_path({"method": "fci"}, t) == tmp_path / "w.molden"


def _block(text, title):
    lines = text.splitlines()
    i = next(i for i, l in enumerate(lines) if l.startswith(title))
    n, vals = int(lines[i].split()[-1]), []
    while len(vals) < n:
        i += 1
        vals += [float(x) for x in lines[i].split()]
    return vals


def _run(tmp, xyz, toml):
    (tmp / "m.xyz").write_text(xyz)
    (tmp / "m.toml").write_text(toml)
    r = run_worker(tmp, ["-occ", "m.toml", "-out", "job.log"])
    assert r.returncode == 0, r.stdout + r.stderr + (tmp / "job.log").read_text(errors="replace")


@live
def test_orbital_energies_against_the_fchk(tmp_path):
    _run(tmp_path, WATER_XYZ.read_text(), 'threads = 2\n[scf]\ninput = "m.xyz"\nmethod = "hf"\nbasis = "sto-3g"\noutput = "fchk"\n')
    e = _block((tmp_path / "m.owf.fchk").read_text(), "Alpha Orbital Energies")
    assert len(e) == 7 == dusk.basis_functions(load_structure(WATER_XYZ), "sto-3g")
    d = dusk.orbital_energies(tmp_path / "m.owf.fchk")
    assert d["beta"] is None and d["n_alpha"] == 5
    assert d["homo"] == pytest.approx(e[4], abs=1e-8) and d["lumo"] == pytest.approx(e[5], abs=1e-8)
    assert d["gap_ev"] == pytest.approx((e[5] - e[4]) * 27.211386245988, abs=1e-6)
    assert dusk.parse_scf_log((tmp_path / dusk.SCF_LOG).read_text())["total"] == pytest.approx(-74.9630231629, abs=1e-8)


@live
def test_orbital_energies_open_shell(tmp_path):
    _run(tmp_path, "2\nOH\nO 0 0 0\nH 0 0 0.97\n", '[scf]\ninput = "m.xyz"\nmethod = "hf"\nbasis = "def2-svp"\n'
         'multiplicity = 2\noutput = "fchk"\n')
    text = (tmp_path / "m.owf.fchk").read_text()
    a, b = _block(text, "Alpha Orbital Energies"), _block(text, "Beta Orbital Energies")
    d = dusk.orbital_energies(tmp_path / "m.owf.fchk")
    assert (d["n_alpha"], d["n_beta"]) == (5, 4)
    assert d["homo"] == pytest.approx(max(a[4], b[3])) and d["lumo"] == pytest.approx(min(a[5], b[4]))
    assert dusk.basis_functions(oh(), "def2-svp") == len(a)


def panel(tmp_path, method="pbe", basis="def2-svp"):
    shutil.copy(WATER_XYZ, tmp_path / "water.xyz")
    p = dusk.DuskPanel()
    p.set_xyz(tmp_path / "water.xyz")
    p.method.set_key(method)
    p.basis.set_key(basis)
    p._changed()
    return p


def test_jobs_for_each_follow_up(app, tmp_path):
    p = panel(tmp_path)
    assert p.problems() == [] and p.run_btn.isEnabled()
    (j,) = p.jobs()
    assert j["argv"] == ["-occ", "water.toml", "-out", "water_dusk.log"] and j["cwd"] == tmp_path
    s = dusk.read_input(tmp_path / "water.toml")
    assert s["input"] == "water.xyz" and s["output"] == "fchk" and s["spherical"] is True and "df-basis" not in s
    p.do_maps.setChecked(True)
    p.res.setValue(0.2)
    p.radius.setValue(2.5)
    p.do_basins.setChecked(True)
    jobs = p.jobs()
    assert [x["argv"] for x in jobs[1:]] == [
        ["-wfn", "water.owf.fchk", "-rho", "-esp", "-resolution", "0.2", "-radius", "2.5", "-out", "water_maps.log"],
        ["-eli_analysis", "water.owf.fchk", "-acc", "2", "-out", "water_basins.log"]]
    p.do_ff.setChecked(True)
    assert any("crystal structure" in x for x in p.problems())
    shutil.copy(REPO / "tests/ccsd_water/water.cif", tmp_path)
    p.cif.setText(str(tmp_path / "water.cif"))
    assert p.jobs()[0]["argv"] == ["-occ", "water.toml", "-cif", "water.cif", "-dmin", "0.8", "-out", "water_dusk.log"]
    p.hkl.setText(str(tmp_path / "water.hkl"))
    assert any("water.hkl does not exist" in x for x in p.problems())
    (tmp_path / "water.hkl").write_text("")
    assert p.jobs()[0]["argv"][4:6] == ["-hkl", "water.hkl"]
    p.method.set_key("mp2")
    p.basis.set_key("cc-pvdz")
    p._changed()
    assert p.jobs()[1]["argv"][:2] == ["-wfn", "water.owf.fchk"]  # the natural orbitals
    p.method.set_key("cis")
    p._changed()
    assert p.jobs()[1]["argv"][:2] == ["-wfn", "water.molden"] and "output" not in p.settings()


def test_panel_spin_and_presets(app, tmp_path):
    p = panel(tmp_path)
    assert p.electrons.text() == "10 electrons, closed shell"
    p.charge.setValue(1)
    assert any("multiplicity" in x for x in p.problems())
    p.mult.setValue(2)
    assert p.problems() == [] and "Unrestricted" in p.spin_note.text()
    p.preset_group.button(3).click()
    assert (p.method.key(), p.basis.key()) == ("ccsd", "cc-pvtz") and p.sections["correlated"].isVisibleTo(p)
    assert p.problems() == []  # CCSD on a UHF reference
    p.preset_group.button(0).click()
    assert (p.method.key(), p.basis.key()) == ("hf", "def2-svp")
    p.basis.set_key("cc-pvtz")
    p._picked()
    assert p.preset_group.checkedId() == len(dusk.PRESETS)


def test_every_offered_choice_writes_only_keys_dusk_reads(app, tmp_path):
    p = panel(tmp_path)
    for g, items in dusk.methods():
        for m in items:
            p.method.set_key(m["key"])
            p.local.setChecked(m["key"] == "ccsd")
            p._changed()
            assert set(p.settings()) <= dusk.toml_keys(), m["key"]


def test_set_structure_writes_an_xyz(app, tmp_path):
    s = load_structure(REPO / "tests/alanine_integrated_occ/alanine.xyz")
    s.source = tmp_path / "alanine.fchk"
    p = dusk.DuskPanel()
    p.set_structure(s)
    assert p.xyz == tmp_path / "alanine_dusk.xyz" and not p.xyz.exists()  # written with the jobs, on Run
    p.jobs()
    back = load_structure(p.xyz)
    assert np.allclose(back.xyz, s.xyz, atol=1e-6) and list(back.z) == list(s.z)
    assert p.electrons.text() == "48 electrons, closed shell"


def test_structure_signal_and_accessor(app, tmp_path):
    p = dusk.DuskPanel()
    got = []
    p.structureChanged.connect(got.append)
    assert p.structure() is None
    p.set_xyz(WATER_XYZ)
    assert got and got[-1] is p.structure() and len(p.structure().z) == 3
    bad = tmp_path / "bad.xyz"
    bad.write_text("not a molecule\n")
    p.set_xyz(bad)
    assert got[-1] is None and p.structure() is None


def _run_panel(p):
    from nosgui.results import classify_outputs
    import time
    p.started = time.time()
    jobs = p.jobs()
    p.cwd = jobs[0]["cwd"]
    for j in jobs:
        t0 = time.time()
        r = run_worker(j["cwd"], j["argv"])
        assert r.returncode == 0, r.stdout + r.stderr + Path(j["cwd"], j["argv"][-1]).read_text(errors="replace")
        if j["argv"][0] == "-occ":
            p.update_from_log("")
            assert p.plot.its and p.parsed["converged"]
        p.show_results({**j, "log": j["cwd"] / j["argv"][-1], "code": 0, "crashed": False, "started": t0,
                        "ended": time.time(), "outputs": classify_outputs([j["cwd"]], t0)})


@live
def test_panel_jobs_run_end_to_end(app, tmp_path):
    p = panel(tmp_path, "hf", "def2-svp")
    p.do_maps.setChecked(True)
    p.res.setValue(0.3)
    _run_panel(p)
    for f in ("water.owf.fchk", "water.owf_rho.cube", "water.owf_esp.cube"):
        assert (tmp_path / f).stat().st_size > 1000
    assert "SCF converged in" in p.banner.text() and p.levels.d["n_alpha"] == 5
    assert p.table.item(0, 0).text() == "Total SCF energy"
    assert {Path(o["path"]).name for o in p.files} >= {"water.owf.fchk", "water.owf_rho.cube", "water.owf_esp.cube"}
    got = []
    p.nextRequested.connect(lambda wf, carry: got.append((wf, carry)))
    next(b for b in p.findChildren(QtWidgets.QPushButton, "nextButton") if "form factors" in b.text()).click()
    assert got == [("tsc_hkl", {"wfn": str(tmp_path / "water.owf.fchk")})]


@live
@pytest.mark.parametrize("method,basis,extra", [("mp2", "cc-pvdz", {}), ("ccsd", "cc-pvdz", {"local": True}),
                                                ("casci", "cc-pvdz", {"ci_orb": 4, "ci_el": 4, "ci_roots": 2}),
                                                ("tddft", "def2-svp", {"td_roots": 3, "td_root": 1}),
                                                ("b3lyp", "def2-svp", {"df": "def2-universal-jkfit"}),
                                                ("ri-mp2", "def2-svp", {"df": "def2-svp-rifit"}), ("df-ccsd", "def2-svp", {}),
                                                ("b2plyp", "def2-svp", {})])
def test_each_method_family_runs_with_its_follow_ups(app, tmp_path, method, basis, extra):
    p = panel(tmp_path, method, basis)
    for name, v in extra.items():
        w = getattr(p, name)
        w.setChecked(v) if isinstance(v, bool) else w.set_key(v) if isinstance(w, dusk.Picker) else w.setValue(v)
    p.do_maps.setChecked(True)
    p.res.setValue(0.3)
    assert p.problems() == []
    _run_panel(p)
    wfn = p.wavefunction()
    assert wfn.is_file() and (tmp_path / f"{wfn.name.removesuffix(wfn.suffix)}_rho.cube").stat().st_size > 1000
    k = dusk.kind(method)
    assert p.levels.isVisibleTo(p) == (k == "dft")
    assert p.states.isVisibleTo(p) == (k in ("ci", "td")) and p.spectrum.isVisibleTo(p) == (k == "td")
    assert p.occupations.isVisibleTo(p) == (k != "dft")
    if k == "td":
        assert p.states.rowCount() == 3 and p.states.item(1, 0).text() == "1 · density"
    if k == "correlated":
        assert any("correlation" in p.table.item(i, 0).text() or "PT2" in p.table.item(i, 0).text() for i in range(p.table.rowCount()))
    # isHidden: not offered (the picker sits in the folded Advanced box, so isVisibleTo is false either way)
    assert p.df.isHidden() != dusk.fit_used(method) and ("df-basis" in p.settings()) == ("df" in extra)


@live
def test_presets_run(app, tmp_path):
    for i, (title, *_rest) in enumerate(dusk.PRESETS):
        d = tmp_path / str(i)
        d.mkdir()
        p = panel(d)
        p.preset_group.button(i).click()
        assert p.problems() == [], title
        _run_panel(p)
        assert p.wavefunction().is_file() and "SCF converged" in p.banner.text(), title


def test_scf_log_is_read_from_where_the_last_poll_stopped(app, tmp_path):
    p = panel(tmp_path)
    p.started, p.cwd = 1, tmp_path
    text = log("pbe_df").encode()
    f = tmp_path / dusk.SCF_LOG
    f.write_bytes(text[:300])
    for _ in range(30):
        p.update_from_log()
    assert p.scf_read == 300  # nothing read twice
    with open(f, "ab") as h:
        h.write(text[300:])
    p.update_from_log()
    assert p.scf_read == len(text) and p.scf_text == text.decode()
    assert p.parsed["iterations"] == dusk.parse_scf_log(text.decode())["iterations"]


def test_job_env_points_dusk_at_the_basis_files_beside_the_library(monkeypatch, tmp_path):
    from nosgui.project import job_env
    monkeypatch.delenv("DUSK_BASIS_DIR", raising=False)
    lib = tmp_path / "NoSpherA2.dll"
    assert job_env(lib) == {} and job_env(None) == {}
    (tmp_path / "basis").mkdir()
    assert job_env(lib) == {"DUSK_BASIS_DIR": str(tmp_path / "basis")}
    monkeypatch.setenv("DUSK_BASIS_DIR", "mine")
    assert job_env(lib) == {}  # the user's own choice stays


OPTFREQ = DATA / "dusk_optfreq"
OPT_LIB = REPO.parent / ".nos-bin/win-optfreq/NoSpherA2.dll"


def test_parse_an_optimisation_with_frequencies():
    r = dusk.parse_scf_log((OPTFREQ / "NoSpherA2_OCC.log").read_text() + "\n" + (OPTFREQ / "water_dusk.log").read_text())
    assert r["converged"] and r["total"] == pytest.approx(r["opt"][-1]["energy"], abs=1e-8)
    assert [x["step"] for x in r["opt"]] == list(range(len(r["opt"]))) and r["opt"][0]["energy"] > r["opt"][-1]["energy"]
    assert r["opt_message"].startswith("optimised in")
    assert [n for n, _, _ in r["frequencies"]] == [1, 2, 3] and all(f > 1000 for _, f, _ in r["frequencies"])
    t = r["thermo"]
    assert r["temperature"] == 298.15 and set(t) == {"zero-point energy", "E0 + ZPE", "U", "H", "T*S", "G"}
    assert t["G"] == pytest.approx(t["H"] - t["T*S"], abs=1e-8) and t["E0 + ZPE"] == pytest.approx(r["total"] + t["zero-point energy"], abs=1e-8)
    assert not r["correlation"]  # no "E(...)" line among the new ones


def test_freq_molden_reads_and_the_view_draws_the_chosen_mode(app):
    from nosgui.results import classify, read_freq_molden
    from nosgui.views import FrequenciesView, view_for
    path = OPTFREQ / "water.freq.molden"
    assert classify(path)["kind"] == "frequencies" and classify(OPTFREQ / "water.opt.xyz")["kind"] == "structure"
    d = read_freq_molden(path)
    assert d["symbols"] == ["O", "H", "H"] and d["xyz"].shape == (3, 3) and d["modes"].shape == (3, 3, 3)
    assert np.allclose(np.linalg.norm(d["modes"].reshape(3, -1), axis=1), 1, atol=1e-3)  # columns normalised
    w = view_for({"kind": "frequencies", "path": path})
    assert isinstance(w, FrequenciesView)
    got = []
    w.vectorsRequested.connect(lambda xyz, v, t: got.append((xyz, v, t)))
    w.table.view.selectRow(0)
    assert got and np.allclose(got[-1][1], d["modes"][0]) and got[-1][2].startswith("Mode 1:")


def test_optimisation_is_offered_only_with_a_library_that_has_it(app, tmp_path, monkeypatch):
    p = panel(tmp_path, "hf", "def2-svp")
    p.task.setCurrentIndex(p.task.findData("opt+freq"))
    monkeypatch.setattr(dusk, "can_opt", lambda: False)
    p._changed()
    assert p.sections["task"].isHidden() and "task" not in p.settings()
    assert dusk.validate({**p.settings(), "task": "opt"}, water())[0].startswith("This NoSpherA2 library cannot optimise")
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    p.opt_conv.setCurrentIndex(p.opt_conv.findData("tight"))
    p.temp.setValue(350)
    p._changed()
    s = p.settings()
    assert not p.sections["task"].isHidden() and (s["task"], s["opt_convergence"], s["freq_temperature"]) == ("opt+freq", "tight", 350)
    assert set(s) <= dusk.toml_keys() and dusk.validate(s, water()) == []
    assert "optimised geometry" in p.produce.text() and "freq.molden" in p.produce.text()
    assert "HF or DFT" in " ".join(dusk.validate({**s, "method": "mp2", "basis": "cc-pvdz"}, water()))
    p.method.set_key("mp2")
    p._changed()
    assert p.sections["task"].isHidden() and "task" not in p.settings()
    toml = tmp_path / "again.toml"
    dusk.write_input(toml, {**s, "input": "water.xyz"})
    q = dusk.DuskPanel()
    q.load_input(toml)
    assert (q.task.currentData(), q.opt_conv.currentData(), q.temp.value()) == ("opt+freq", "tight", 350)


@pytest.fixture
def reacts(monkeypatch):
    """A library that knows the reaction tasks, whichever one is installed."""
    monkeypatch.setattr(dusk, "can_run", lambda task: True)


def choose(p, task):
    p.task.setCurrentIndex(p.task.findData(task))
    return p.settings()


def test_reactions_are_offered_only_with_a_library_that_knows_them(app, tmp_path, monkeypatch):
    p = panel(tmp_path, "hf", "def2-svp")
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    known = {"xyz_end", "ts_max_barrier"}
    monkeypatch.setattr(dusk, "library_reads", lambda k: k in known)
    p._changed()
    assert [p.task.itemData(i) for i in range(4, p.task.count())] == ["path", "ts", "explore"]
    choose(p, "path")
    known.clear()
    p._changed()
    assert p.task.count() == 4 and p.task.currentData() == "energy" and p.settings()["output"] == "fchk"
    assert dusk.validate({**p.settings(), "task": "scan"}, water())[0] == "This NoSpherA2 library does not know task = scan: it needs a newer build."
    dusk.write_input(tmp_path / "s.toml", {"input": "water.xyz", "method": "hf", "basis": "def2-svp", "task": "scan", "scan_atoms": "1,2"})
    p.load_input(tmp_path / "s.toml")
    assert "task = scan, because this NoSpherA2 library cannot run it" in p.banner.text() and "scan_atoms" not in p.settings()


def test_a_path_needs_a_second_structure_that_fits(app, tmp_path, reacts):
    p = panel(tmp_path, "hf", "def2-svp")
    choose(p, "path")
    assert not p.end_row.isHidden() and p.barrier.isHidden() and p.atoms_row.isHidden() and "needs a second structure" in p.problem.text()
    assert p.do_maps.isEnabled() and p.do_basins.isEnabled() and not p.do_ff.isEnabled()  # its wavefunction is not of the crystal's geometry
    x = water()
    for z, xyz, says in (([8, 1], x.xyz[:2], "has 2 atoms"), ([1, 8, 1], x.xyz, "in the same order"), ([8, 1, 1], x.xyz, "is the same structure")):
        dusk.write_xyz(Structure(np.array(z), xyz, None, Path("b.xyz")), tmp_path / "b.xyz")
        p.end.setText("")
        p.end.setText(str(tmp_path / "b.xyz"))
        assert says in p.problem.text()
    p.end.setText("b.xyz")  # a bare name: beside the molecule
    assert says in p.problem.text()
    p.end.setText(str(tmp_path / "gone.xyz"))
    assert "gone.xyz is not there" in p.problem.text() and not p.run_btn.isEnabled()
    dusk.write_xyz(Structure(x.z, x.xyz * 1.1, None, Path("b.xyz")), tmp_path / "b.xyz")
    p.end.setText(str(tmp_path / "b.xyz"))
    p.starts.setValue(3)
    s = p.settings()
    assert not p.problems() and (s["task"], s["xyz_end"], s["path_explore"]) == ("path", "b.xyz", 3) and s["output"] == "fchk" and "ts_max_barrier" not in s
    assert "the way from water.xyz to b.xyz" in p.produce.text() and "water.path.json" in p.produce.text() and "about a hundred" in p.estimate.text()
    assert "water.owf.fchk is the wavefunction of the highest transition state on the best route" in p.produce.text()
    p.do_maps.setChecked(True)
    jobs = p.jobs()
    assert [j.get("needs") for j in jobs] == [None, tmp_path / "water.owf.fchk"] and 'task = "path"' in jobs[0]["toml"]
    assert dusk.read_input(tmp_path / "water.toml")["xyz_end"] == "b.xyz"
    p.save_input(tmp_path / "s.toml")
    (tmp_path / "o").mkdir()
    p.save_input(tmp_path / "o/s.toml")  # it finds both structures from there
    assert dusk.read_input(tmp_path / "s.toml")["xyz_end"] == "b.xyz"
    q = dusk.DuskPanel()
    q.load_input(tmp_path / "o/s.toml")
    assert q.end_path() == tmp_path / "b.xyz" and not q.problems()


def test_the_second_structure_is_read_again_beside_another_molecule(app, tmp_path, reacts):
    x, p = water(), dusk.DuskPanel()
    for folder, s in (("a", x), ("b", oh())):
        (tmp_path / folder).mkdir()
        dusk.write_xyz(s, tmp_path / folder / "m.xyz")
        dusk.write_xyz(Structure(s.z, s.xyz * 1.1, None, Path("end.xyz")), tmp_path / folder / "end.xyz")
    choose(p, "path")
    p.end.setText("end.xyz")
    assert "end.xyz is not there" in p.problem.text()
    for folder in ("a", "b"):
        p.set_xyz(tmp_path / folder / "m.xyz")
        p.mult.setValue(1 if folder == "a" else 2)
        assert not p.problems() and len(p.end_mol.z) == len(p.mol.z)


def test_searches_take_a_barrier_and_exploring_an_end_or_none(app, tmp_path, reacts):
    p = panel(tmp_path, "hf", "def2-svp")
    p.barrier.setValue(80)
    s = choose(p, "ts")
    assert s["ts_max_barrier"] == 80 and not {"ts_trivial", "path_explore", "xyz_end"} & set(s) and p.end_row.isHidden() and not p.problems()
    p.trivial.setChecked(True)
    s = choose(p, "explore")
    assert s["ts_trivial"] is True and "xyz_end" not in s and not p.problems() and "the lowest transition state found" in p.produce.text()
    for task in ("path", "ts", "explore"):  # all three compute free energies
        p.temp.setValue(400)
        assert choose(p, task)["freq_temperature"] == 400 and not p.temp.isHidden() and "free energies at 400 K" in p.produce.text()
    assert "freq_temperature" not in choose(p, "scan") and p.temp.isHidden()
    p.method.set_key("mp2")
    p._changed()
    assert p.sections["task"].isHidden() and "task" not in p.settings() and p.do_maps.isEnabled()


def test_a_scan_takes_its_atoms_from_the_3d_view_and_starts_where_the_molecule_is(app, tmp_path, reacts):
    p = panel(tmp_path, "hf", "def2-svp")
    choose(p, "scan")
    assert "needs the atoms of a distance" in p.problem.text()
    for i in (1, 0, 2):
        p.picker.add_picked_atom(i, True)
    assert p.atoms.text() == "H2, O1, H3" and p.scan_from.value() == pytest.approx(104.5, abs=0.2) and p.scan_from.suffix() == "°" and not p.problems()
    s = p.settings()
    assert (s["scan_atoms"], s["scan_points"]) == ("2,1,3", 11) and s["scan_to"] == pytest.approx(s["scan_from"] + 30)
    p.picker.add_picked_atom(2, True)  # a second click takes it out
    assert p.atoms.text() == "H2, O1" and p.scan_from.value() == pytest.approx(0.957, abs=0.01) and p.scan_from.suffix() == " Å"
    p.scan_to.setValue(p.scan_from.value())
    assert "ends where it starts" in p.problem.text()
    p.scan_to.setValue(-1)
    assert "A distance is larger than 0" in p.problem.text()
    p.atoms.setText("H2, X9")
    assert "“X9” is not an atom" in p.problem.text()
    assert dusk._validate_scan({"scan_atoms": "1,9", "scan_to": 2.0}, water()) == ["There is no atom 9 to scan: the structure has 3."]
    bent = {"scan_atoms": "2,1,3", "scan_from": 104.0}
    assert "just below 175°" in dusk._validate_scan({**bent, "scan_to": 175.0}, water())[0] and not dusk._validate_scan({**bent, "scan_to": 170.0}, water())
    hcn = Structure(np.array([1, 6, 7]), np.array([[0, 0, -1.07], [0, 0, 0], [0, 0, 1.15]]) * ANGSTROM, None, Path("hcn.xyz"))
    assert "H1, C2, N3 lie in a line" in dusk._validate_scan({"scan_atoms": "1,2,3", "scan_from": 170.0, "scan_to": 150.0}, hcn)[0]
    assert not dusk._validate_scan({"scan_atoms": "2,3", "scan_from": 1.1, "scan_to": 1.3}, hcn)


def test_reaction_settings_round_trip_with_the_keys_that_have_no_control(app, tmp_path, reacts):
    x = water()
    dusk.write_xyz(Structure(x.z, x.xyz * 1.1, None, Path("b.xyz")), tmp_path / "b.xyz")
    panel(tmp_path)
    base = {"input": "water.xyz", "method": "hf", "basis": "def2-svp"}
    for keys, others in (({"task": "path", "xyz_end": "b.xyz", "path_explore": 40, "path_images": 15, "path_start": "p.xyz", "path_relax": True,
                           "freq_temperature": 400.125}, {"ts_directions": 8, "opt_max_steps": 300}),
                         ({"task": "ts", "ts_max_barrier": 72.25, "ts_trivial": False, "path_workers": 4, "path_explore": 6, "freq_temperature": 400},
                          {"scan_back": True, "path_images": 15, "path_relax": True}),
                         ({"task": "explore", "explore_depth": 2, "path_frequencies": False, "path_rough": False, "saddle_along": "1,2", "path_seed": 3},
                          {"path_start": "p.xyz", "saddle_from": "minimum"}),
                         ({"task": "scan", "scan_atoms": "2,1,3", "scan_from": 100.0, "scan_to": 60.5125, "scan_points": 9, "scan_back": True,
                           "opt_max_steps": 300}, {"path_images": 15, "freq_temperature": 400})):
        dusk.write_input(tmp_path / "r.toml", {**base, **keys, **others})
        q = dusk.DuskPanel()
        q.load_input(tmp_path / "r.toml")
        s = q.settings()
        assert {k: s.get(k) for k in keys} == keys and not set(others) & set(s) and set(s) <= dusk.toml_keys() and not q.problems(), q.problems()
        assert q.banner.text() == (f"Left out of r.toml: {', '.join(sorted(others))}, because task = {keys['task']} does not use "
                                   f"{'it' if len(others) == 1 else 'them'}.")
    dusk.write_input(tmp_path / "r.toml", {**base, "task": "path", "xyz_end": "b.xyz", "path_explore": 40})
    q.load_input(tmp_path / "r.toml")
    assert q.starts.value() == 40  # the box shows what runs, and its usual limit can be chosen
    q.starts.setValue(20)
    assert q.settings()["path_explore"] == 20
    dusk.write_input(tmp_path / "r.toml", {**base, "task": "path", "xyz_end": "b.xyz", "path_images": 15, "path_relax": True, "path_workers": 2})
    q.load_input(tmp_path / "r.toml")
    assert {k for k in choose(q, "ts") if k.startswith("path_")} == {"path_workers"}  # NoSpherA2 stops at another task's key
    assert {k for k in choose(q, "explore") if k.startswith("path_")} == {"path_workers", "path_images"}
    dusk.write_input(tmp_path / "r.toml", {**base, "task": "path+freq", "xyz_end": "b.xyz"})
    q.load_input(tmp_path / "r.toml")
    assert "task = path+freq, for which this panel has no settings" in q.banner.text()


def test_a_finished_search_says_what_it_found(app, tmp_path, reacts):
    from nosgui.results import classify
    p, ex = panel(tmp_path, "hf", "def2-svp"), Path(dusk.__file__).parent / "examples/reaction_path"
    for f in ex.iterdir():
        shutil.copy(f, tmp_path)
    job = {"argv": ["-occ", "water.toml"], "cwd": tmp_path, "code": 0, "title": "DUSK", "method": "hf", "outputs": [classify(f) for f in sorted(tmp_path.glob("vinyl*"))]}
    p.show_results(job)
    assert p.banner.property("kind") == "success" and "2 routes" in p.banner.text() and "wavefunction" not in p.banner.text()
    p.show_results({**job, "outputs": [*job["outputs"], {"kind": "wavefunction", "path": tmp_path / "water.owf.fchk"}]})
    assert "The wavefunction is that of TS5" in p.banner.text()
    assert [b.text() for b in p.findChildren(QtWidgets.QPushButton, "nextButton")] == ["Draw maps of this wavefunction", "Bonding analysis of this wavefunction"]
    p.show_results(job)
    assert [b.accessibleName() for b in p.findChildren(QtWidgets.QPushButton, "showButton")] == ["Show vinylalcohol.path.json"]
    p.show_results({**job, "code": 1})  # DUSK's code when the ends were not connected: what it found is there all the same
    assert p.banner.property("kind") == "warning" and "2 routes" in p.banner.text()
    f = tmp_path / "vinylalcohol.path.json"
    f.write_text(f.read_text().replace('"message": "transition state found"', '"message": "limit of evaluations or minima reached; ended early: SCF not converged"'))
    p.show_results(job)
    assert p.banner.property("kind") == "warning" and "Limit of evaluations or minima reached; ended early: SCF not converged. 2 routes" in p.banner.text()
    f.write_text("{")
    p.show_results({**job, "code": 1, "error": "stopped"})
    assert p.banner.text() == "The calculation failed: stopped"


def test_a_scan_that_ended_early_says_why(app, tmp_path):
    from nosgui.results import classify
    p, d = panel(tmp_path, "hf", "def2-svp"), json.loads((Path(__file__).parent / "data/reaction/formamide.scan.json").read_text())
    for k in ("values", "energies", "converged", "geometries"):
        d[k] = d[k][:2]
    f = tmp_path / "water.scan.json"
    f.write_text(json.dumps(d))
    says = 'task = "scan" ended early: SCF not converged; what was computed before, 2 of 13 points, is in water.scan.json'
    p.show_results({"argv": ["-occ", "water.toml"], "cwd": tmp_path, "code": 1, "title": "DUSK", "error": says, "outputs": [classify(f)]})
    assert p.banner.property("kind") == "warning" and f"{says}. O1–C2–N3–H5 from 0 to 15°" in p.banner.text()


def test_a_running_search_says_how_far_it_is(app, tmp_path):
    p = panel(tmp_path, "hf", "def2-svp")
    p.started, p.cwd = 1, tmp_path
    text = "DUSK SCF of water.toml: hf, def2-svp, grid level 3\npath: uphill from minimum 0, E -1.000000, 60 evaluations\n"
    (tmp_path / dusk.SCF_LOG).write_text(text)
    p.update_from_log()
    assert p.banner.text() == "Running… uphill from M1, E -1.000000, 60 evaluations"
    (tmp_path / dusk.SCF_LOG).write_text(text + "   1      -91.5445773095  -9.154e+01   6.180e-02\n")  # the wavefunction's own SCF
    p.update_from_log()
    assert p.banner.text().startswith("Iteration 1")
    r = dusk.parse_scf_log("path: ends minimised, E -1.0 and -1.1, 13 evaluations\npath: round 2, 21 evaluations, 3 open, model error 5.4e-02; saddle of band 0: E -1\n")
    assert r["search"] == "round 2, 21 evaluations, 3 open, model error 5.4e-02"


@pytest.mark.skipif(not (REPO / "Src/core/wfn/reaction_path.cpp").is_file(), reason="needs a NoSpherA2 clone with the reaction tasks")
def test_the_reaction_keys_are_those_nosphera2_reads():
    import re
    text = (REPO / "Src/core/wfn/reaction_path.cpp").read_text(encoding="utf-8")
    assert set(re.findall(r'(?:text|real|integer|yes)\("(\w+)"', text)) | {"scan_relax", "path_external"} == dusk.REACTION_KEYS  # newer than some sources


@live
def test_nosphera2_takes_what_the_panel_writes_and_the_wavefunction_is_the_one_named(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "LIBRARY", DLL)
    if not dusk.can_run("path"):
        pytest.skip("this library has no reaction tasks")
    from nosgui import reaction
    from nosgui.results import classify
    for name, h in (("hcn", -1.07), ("hnc", 2.16)):
        (tmp_path / f"{name}.xyz").write_text(f"3\n\nC 0 0 0\nN 0 0 1.15\nH 0 0 {h}\n")
    dusk.write_input(tmp_path / "hcn.toml", {"input": "hcn.xyz", "method": "hf", "basis": "def2-svp", "task": "path", "xyz_end": "hnc.xyz", "path_error": 2e-3,
                                             "path_rough": True, "freq_temperature": 400})
    p = dusk.DuskPanel()
    p.load_input(tmp_path / "hcn.toml")
    for task in ("path", "scan"):
        choose(p, task)
        p.atoms.setText("C1, N2")
        p.points.setValue(3)
        p.scan_to.setValue(1.3)
        assert not p.problems()
        r = run_worker(tmp_path, p.jobs()[0]["argv"])
        assert r.returncode == 0, r.stdout + r.stderr
        at = load_structure(tmp_path / "hcn.owf.fchk").xyz
        if task == "path":
            d = reaction.read_path(tmp_path / "hcn.path.json")
            assert reaction.wavefunction_of(d) == "TS1" and d["temperature"] == 400
            assert np.allclose(at, np.array(d["transition_states"][0]["geometry"]) * ANGSTROM, atol=1e-3)
        else:
            assert np.linalg.norm(at[1] - at[0]) / ANGSTROM == pytest.approx(1.3, abs=1e-3)
        assert classify(tmp_path / f"hcn.{task}.json")["kind"] in ("reaction", "scan")


@pytest.mark.parametrize("name", ["PBE0", "pbe1pbe", "gga_x_pbe,gga_c_pbe"])
def test_a_loaded_td_functional_is_kept_and_a_missing_one_is_dusks_default(app, tmp_path, name):
    p = panel(tmp_path)
    dusk.write_input(tmp_path / "td.toml", {"input": "water.xyz", "method": "tda", "basis": "sto-3g", "td_functional": name})
    p.load_input(tmp_path / "td.toml")
    assert p.settings()["td_functional"] == name.lower()  # as DUSK reads it
    dusk.write_input(tmp_path / "td.toml", {"input": "water.xyz", "method": "tda", "basis": "sto-3g"})
    p.load_input(tmp_path / "td.toml")  # over the one of the file before
    assert p.settings()["td_functional"] == "hf"


def test_run_keeps_a_copy_of_the_users_own_input(app, tmp_path):
    p, toml = panel(tmp_path, "hf"), tmp_path / "water.toml"
    own = '# my own notes\n[scf]\ninput = "water.xyz"\nmethod = "pbe"\nbasis = "sto-3g"\n'
    toml.write_text(own)
    assert p.jobs()[0]["kept"] == tmp_path / "earlier_water_1.toml"
    assert (tmp_path / "earlier_water_1.toml").read_text() == own and dusk.read_input(toml)["method"] == "hf"
    p.method.set_key("pbe")
    assert p.jobs()[0]["kept"] is None  # the panel's own file of the run before
    toml.write_text(own)
    p.load_input(toml)
    assert p.jobs()[0]["kept"] == tmp_path / "earlier_water_2.toml"  # a loaded one too, and never over an earlier copy
    p.save_input(toml)
    assert p.jobs()[0]["kept"] is None  # the same settings: nothing is lost
    p.method.set_key("hf")
    assert p.jobs()[0]["kept"] == tmp_path / "earlier_water_3.toml"  # and the saved one is still the user's own
    assert dusk.read_input(tmp_path / "earlier_water_3.toml")["method"] == "pbe"


def test_results_are_the_jobs_whatever_the_form_shows(app, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    p = panel(a, "hf")
    p._emit_run()
    j = {"argv": ["-occ", "water.toml", "-out", "water_dusk.log"], "cwd": a, "method": "hf",
         "outputs": [{"kind": "wavefunction", "path": a / "water.owf.fchk"}]}
    p.set_xyz(shutil.copy(WATER_XYZ, b / "other.xyz"))  # the next run is prepared meanwhile
    p.method.set_key("ccsd")
    p._changed()
    (b / "other.owf.fchk").write_text("an earlier run's")
    (a / dusk.SCF_LOG).write_text(log("pbe_df"))
    p.update_from_log()
    assert p.parsed["iterations"]
    read = []
    monkeypatch.setattr(dusk, "orbital_energies", lambda f: read.append(Path(f)) or {"homo": -0.4, "lumo": None})
    monkeypatch.setattr(p.levels, "set_data", lambda d: None)
    p.show_results(j)
    assert read == [a / "water.owf.fchk"] and not p.levels.isHidden()


def test_can_opt_looks_into_the_library(tmp_path, monkeypatch):
    old, new = tmp_path / "old.dll", tmp_path / "new.dll"
    old.write_bytes(b"MZ ... scf.guess ...")
    new.write_bytes(b"MZ ... scf.task ...")
    monkeypatch.setattr(dusk, "LIBRARY", old)
    assert not dusk.can_opt()
    monkeypatch.setattr(dusk, "LIBRARY", new)
    assert dusk.can_opt()


@pytest.mark.skipif(not OPT_LIB.exists(), reason=f"no library with -occ task at {OPT_LIB}")
def test_optimisation_and_frequencies_run_end_to_end(app, tmp_path, monkeypatch):
    import time
    from nosgui.results import classify_outputs
    monkeypatch.setattr(dusk, "LIBRARY", OPT_LIB)
    shutil.copy(OPTFREQ / "water.xyz", tmp_path)
    p = dusk.DuskPanel()
    p.set_xyz(tmp_path / "water.xyz")
    p.method.set_key("pbe")
    p.basis.set_key("def2-svp")
    p.task.setCurrentIndex(p.task.findData("opt+freq"))
    p._changed()
    assert not p.problems()
    p.started = t0 = time.time()
    j = p.jobs()[0]
    r = run_worker(j["cwd"], j["argv"], OPT_LIB)
    assert r.returncode == 0, r.stdout + r.stderr
    p.show_results({**j, "log": j["cwd"] / j["argv"][-1], "code": 0, "crashed": False, "started": t0, "ended": time.time(),
                    "outputs": classify_outputs([j["cwd"]], t0)})
    assert p.parsed["opt"] and len(p.parsed["frequencies"]) == 3 and not p.opt_plot.isHidden() and not p.freqs.isHidden()
    assert "Geometry optimised in" in p.banner.text()
    assert any(p.table.item(i, 0).text().startswith("Free energy G") for i in range(p.table.rowCount()))
    kinds = {o["kind"] for o in p.files}
    assert {"structure", "frequencies", "wavefunction"} <= kinds
    opt = load_structure(tmp_path / "water.opt.xyz")
    assert np.linalg.norm(opt.xyz[1] - opt.xyz[0]) / ANGSTROM == pytest.approx(0.97, abs=0.03)  # PBE O-H, not the bent start


def test_start_now_is_offered_while_another_job_runs(app, tmp_path):
    p = panel(tmp_path, "hf", "def2-svp")
    assert p.now.isHidden()
    p.set_queue_busy(True)
    assert not p.now.isHidden()
    got = []
    p.runRequested.connect(got.append)
    p.now.setChecked(True)
    p._emit_run()
    assert got[0][0]["now"] is True
    p.set_queue_busy(False)
    p._emit_run()
    assert got[1][0]["now"] is False  # nothing running: queued as usual


def test_form_factors_are_refused_after_an_optimisation_and_not_offered(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    p = panel(tmp_path, "hf", "def2-svp")
    (tmp_path / "x.cif").write_text("data_x\n")
    p.cif.setText(str(tmp_path / "x.cif"))
    p.do_ff.setChecked(True)
    p.task.setCurrentIndex(p.task.findData("opt"))
    p._changed()
    assert any("Form factors need the crystal's geometry" in x for x in p.problems())
    p.task.setCurrentIndex(p.task.findData("freq"))
    p._changed()
    assert not any("crystal's geometry" in x for x in p.problems())
    p.parsed = dusk.parse_scf_log((OPTFREQ / "NoSpherA2_OCC.log").read_text() + (OPTFREQ / "water_dusk.log").read_text())
    p.files = [{"kind": "wavefunction", "path": tmp_path / "water.owf.fchk", "label": "Wavefunction (fchk)"}]
    p._fill_files()
    texts = [b.text() for b in p.findChildren(QtWidgets.QPushButton, "nextButton")]
    assert texts and not any("form factors" in t for t in texts)  # an optimised molecule is not the crystal's
    assert p.parsed["opt_message"] == "optimised in 5 steps"  # six evaluations: the start and five steps


def test_a_loaded_task_the_library_cannot_run_is_named(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "can_opt", lambda: False)
    shutil.copy(OPTFREQ / "water.xyz", tmp_path)
    shutil.copy(OPTFREQ / "water.toml", tmp_path)
    p = dusk.DuskPanel()
    p.load_input(tmp_path / "water.toml")
    assert "task = opt+freq" in p.banner.text() and "cannot optimise" in p.banner.text()
    assert "task" not in p.settings()


def test_an_unconverged_optimisation_is_named_so(tmp_path):
    from nosgui.results import classify
    (tmp_path / "x.opt.xyz").write_text("1\nNoSpherA2 -occ task=opt, hf/def2-svp, E = -1.0 (not converged)\nH 0 0 0\n")
    assert classify(tmp_path / "x.opt.xyz")["label"].startswith("Last geometry of the optimisation")
    assert classify(OPTFREQ / "water.opt.xyz")["label"] == "Optimised geometry"


def test_opt_keys_of_a_loaded_file_go_out_only_with_their_task(app, tmp_path, monkeypatch):
    shutil.copy(OPTFREQ / "water.xyz", tmp_path)
    (tmp_path / "w.toml").write_text('[scf]\ninput = "water.xyz"\nmethod = "hf"\nbasis = "def2-svp"\ntask = "opt"\n'
                                     'opt_max_steps = 50\nfreq_method = "fd"\n')
    monkeypatch.setattr(dusk, "can_opt", lambda: False)
    p = dusk.DuskPanel()
    p.load_input(tmp_path / "w.toml")
    assert "opt_max_steps" not in p.settings() and not any("cannot optimise" in x for x in p.problems())
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    q = dusk.DuskPanel()
    q.load_input(tmp_path / "w.toml")
    s = q.settings()
    assert s["task"] == "opt" and s["opt_max_steps"] == 50 and "freq_method" not in s  # fd is for frequencies only


def test_one_atom_has_no_vibrations(app, tmp_path):
    from nosgui.results import read_freq_molden
    from nosgui.views import FrequenciesView
    (tmp_path / "ne.freq.molden").write_text("[Molden Format]\n[FREQ]\n[FR-COORD]\nNe 0.0 0.0 0.0\n[FR-NORM-COORD]\n")
    d = read_freq_molden(tmp_path / "ne.freq.molden")
    assert d["freq"] == [] and d["modes"].shape == (0, 1, 3)
    assert "no vibrations" in FrequenciesView(d).findChild(QtWidgets.QLabel).text()


def test_spin_solver_lno_and_fresh_start_round_trip(app, tmp_path, monkeypatch):
    p = panel(tmp_path, "casci", "cc-pvdz")
    assert p.settings()["ci_multiplicity"] == 1
    p.ci_mult.setCurrentIndex(p.ci_mult.findData(3))
    p.ci_orb.setValue(4)
    monkeypatch.setattr(dusk, "library_reads", lambda key: key == "ci_virtuals")
    assert p.settings()["ci_virtuals"] == "valence"
    k_salt = Structure(np.array([87, 1]), np.array([[0, 0, 0], [0, 0, 4.0]]), None, Path("frh.xyz"))
    assert any("MINAO, which has no Fr" in x for x in dusk.validate(p.settings(), k_salt)) and not any("MINAO" in x for x in p.problems())
    monkeypatch.setattr(dusk, "library_reads", lambda key: False)
    assert "ci_virtuals" not in p.settings()  # an older library would stop at the key
    monkeypatch.undo()
    p.method.set_key("tda")
    p.td_solver.setCurrentIndex(p.td_solver.findData("dense"))
    assert p.settings()["td_solver"] == "dense" and "ci_multiplicity" not in p.settings()
    p.method.set_key("ccsd")
    p._changed()
    assert not p.lno.isEnabled() and "lno_threshold" not in p.settings()
    p.local.setChecked(True)
    assert p.lno.isEnabled() and p.settings()["lno_threshold"] == 1e-6
    p.lno.setValue(7)
    assert p.settings()["lno_threshold"] == 1e-7
    p.method.set_key("hf")
    p._changed()
    assert "guess" not in p.settings() and not p.fresh.isHidden()
    p.fresh.setChecked(True)
    assert p.settings()["guess"] == "sad"
    p.method.set_key("mp2")
    p._changed()
    assert p.fresh.isHidden() and "guess" not in p.settings()  # correlated runs never start from old orbitals
    for keys in ({"method": "casci", "ci_active_orbitals": 4, "ci_active_electrons": 4, "ci_multiplicity": 3},
                 {"method": "casci", "ci_active_orbitals": 4, "ci_active_electrons": 4, "ci_virtuals": "valence"},
                 {"method": "tddft", "td_solver": "davidson"}, {"method": "hf", "guess": "sad"},
                 {"method": "ccsd", "ccsd_local": True, "lno_threshold": 1e-8},
                 {"method": "ccsd", "ccsd_local": True, "lno_threshold": 3.3e-7}):  # the box cannot show it: kept as it is
        dusk.write_input(tmp_path / "r.toml", {"input": "water.xyz", "basis": "cc-pvdz", **keys})
        q = dusk.DuskPanel()
        q.load_input(tmp_path / "r.toml")
        s = q.settings()
        assert {k: s.get(k) for k in keys} == keys and set(s) <= dusk.toml_keys(), keys
    q.lno.setValue(5)  # changing the box replaces the kept value
    assert q.settings()["lno_threshold"] == 1e-5
    dusk.write_input(tmp_path / "r.toml", {"input": "water.xyz", "method": "casci", "basis": "cc-pvdz", "ci_multiplicity": 2,
                                               "ci_active_orbitals": 4, "ci_active_electrons": 4})
    q.load_input(tmp_path / "r.toml")
    assert q.settings()["ci_multiplicity"] == 2 and any("odd multiplicity" in x for x in q.problems())


@live
@pytest.mark.parametrize("method,basis,widgets,expect", [
    ("casci", "cc-pvdz", {"ci_orb": 4, "ci_el": 4, "ci_roots": 2, "ci_mult": 3}, r"root 1: E = .*<S\^2> = 2\.000000"),
    ("tda", "def2-svp", {"td_roots": 3, "td_solver": "dense"}, r"pairs, dense\)"),
    ("tda", "def2-svp", {"td_roots": 3, "td_solver": "davidson"}, r"pairs, davidson: \d+ iterations"),
    ("ccsd", "cc-pvdz", {"local": True, "lno": 4}, r"LNO threshold 0\.0001\)")])
def test_new_controls_reach_dusk(app, tmp_path, method, basis, widgets, expect):
    import re
    p = panel(tmp_path, method, basis)
    for name, v in widgets.items():
        w = getattr(p, name)
        w.setChecked(v) if isinstance(v, bool) else w.setCurrentIndex(w.findData(v)) if isinstance(w, QtWidgets.QComboBox) else w.setValue(v)
    assert p.problems() == []
    _run_panel(p)
    assert re.search(expect, (tmp_path / dusk.SCF_LOG).read_text(errors="replace") + (tmp_path / p.jobs(write=False)[0]["argv"][-1]).read_text(errors="replace"))


@live
def test_fresh_start_ignores_the_orbitals_of_the_last_run(app, tmp_path):
    p = panel(tmp_path, "hf", "def2-svp")
    _run_panel(p)
    _run_panel(p)
    assert "start guess: the orbitals of water.owf.fchk" in (tmp_path / dusk.SCF_LOG).read_text()
    p.fresh.setChecked(True)
    _run_panel(p)
    assert "start guess" not in (tmp_path / dusk.SCF_LOG).read_text()


def test_a_fresh_start_is_not_offered_for_an_optimisation(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    p = panel(tmp_path, "hf", "def2-svp")
    p.fresh.setChecked(True)
    p._changed()
    assert not p.fresh.isHidden() and p.settings()["guess"] == "sad"
    p.task.setCurrentIndex(p.task.findData("opt"))
    p._changed()
    assert p.fresh.isHidden() and "guess" not in p.settings()  # an optimisation never starts from old orbitals


def test_fci_states_need_a_spin_the_electrons_allow():
    h2 = Structure(np.array([1, 1]), np.array([[0, 0, 0], [0, 0, 1.4]]), None, Path("h2.xyz"))
    s = {"input": "h2.xyz", "method": "fci", "basis": "def2-svp", "spherical": True, "ci_multiplicity": 5}
    assert "2 electrons have no states of multiplicity 5." in dusk.validate(s, h2)
    assert not any("no states of multiplicity" in x for x in dusk.validate({**s, "ci_multiplicity": 3}, h2))


# -- dispersion, solvent, X2C and COSX (-occ [scf] dispersion, solvent, solvent_model, relativistic, jk, cosx_grid)
@pytest.fixture
def reads_all(monkeypatch):
    monkeypatch.setattr(dusk, "library_reads", lambda key: key in dusk.toml_keys())


@pytest.mark.parametrize("extra,expect", [
    ({"dispersion": "d5"}, "DUSK knows dispersion = none, d3bj, d3zero or d4."),
    ({"method": "mp2", "basis": "cc-pvdz", "dispersion": "d3bj"}, "A dispersion correction is for HF, DFT and double hybrids; MP2 takes none."),
    ({"method": "casci", "dispersion": "d3bj"}, "A dispersion correction is for HF, DFT and double hybrids; CASCI takes none."),
    ({"method": "tda", "dispersion": "d3bj"}, "A dispersion correction is for HF, DFT and double hybrids; TDA takes none."),
    ({"method": "revdsdpbep86d4", "dispersion": "d3bj"}, "revDSD-PBEP86-D4 includes its D4 dispersion already: set the dispersion to none."),
    ({"method": "dsdpbep86", "dispersion": "d4"}, "DUSK's D4 parameters for DSD-PBEP86 may belong to another parametrisation: use revDSD-PBEP86-D4, or D3(BJ)."),
    ({"solvent_model": "cpcm"}, "A solvent model needs a solvent: a name or a dielectric constant."),
    ({"solvent": "water", "solvent_model": "smd"}, "DUSK knows solvent_model = cpcm, iefpcm or cosmo."),
    ({"method": "ccsd", "basis": "cc-pvdz", "solvent": "water"}, "An implicit solvent is for HF, DFT and excited states: the CCSD density does not carry the reaction field."),
    ({"method": "b2plyp", "solvent": "water"}, "An implicit solvent is for HF, DFT and excited states: the B2PLYP density does not carry the reaction field."),
    ({"method": "fci", "solvent": "water"}, "An implicit solvent is for HF, DFT and excited states: the FCI density does not carry the reaction field."),
    ({"solvent": "0.5"}, "The dielectric constant of the solvent must be larger than 1."),
    ({"solvent": "water", "task": "freq", "freq_method": "analytic"}, "Frequencies with a solvent go by finite differences: freq_method must be fd or auto, not analytic."),
    ({"relativistic": "dkh2"}, "DUSK knows relativistic = none or x2c."),
    ({"relativistic": "x2c", "task": "freq", "freq_method": "analytic"},
     "Frequencies with X2C go by finite differences: freq_method must be fd or auto, not analytic."),
    ({"jk": "rijk"}, "This NoSpherA2 library knows jk = auto, cosx, ri or exact."),
    ({"jk": "ri"}, "Fitted exchange needs a fitting basis: choose one under Advanced, e.g. def2-universal-jkfit."),
    ({"method": "mp2", "basis": "cc-pvdz", "jk": "ri", "df-basis": "def2-universal-jkfit"},
     "Fitted exchange is for the SCF of HF, DFT and excited states; MP2 needs exact exchange."),
    ({"method": "mp2", "basis": "cc-pvdz", "jk": "cosx"}, "COSX is semi-numerical exchange for the SCF of HF and DFT; MP2 needs exact exchange."),
    ({"method": "tddft", "jk": "cosx"}, "COSX is semi-numerical exchange for the SCF of HF and DFT; TDDFT needs exact or fitted exchange."),
    ({"jk": "cosx", "task": "freq", "freq_method": "analytic"}, "COSX has no analytic Hessian: freq_method must be fd or auto, not analytic."),
    ({"cosx_grid": 2}, "A COSX grid needs COSX exchange (jk = cosx)."),
    ({"cosx_grid": 2, "df-basis": "def2-universal-jkfit", "task": "opt"}, "A COSX grid needs COSX exchange (jk = cosx)."),
    ({"jk": "cosx", "cosx_grid": 6}, "The COSX grid level is 1 to 5."),
    ({"jk": "cosx", "cosx_grid": 1, "task": "opt"}, "An optimisation or frequencies with COSX need a COSX grid of 2 or more.")])
def test_option_refusals_in_plain_words(reads_all, monkeypatch, extra, expect):
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    s = {"input": "water.xyz", "method": "pbe0", "basis": "def2-svp", "spherical": True, **extra}
    assert expect in dusk.validate(s, water())


def test_options_dusk_accepts_pass(reads_all, monkeypatch):
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    base = {"input": "water.xyz", "method": "pbe0", "basis": "def2-svp", "spherical": True}
    for extra in ({"dispersion": "d3bj", "task": "opt"}, {"dispersion": "d4", "method": "b2plyp"}, {"solvent": "78.4", "solvent_model": "cosmo"},
                  {"solvent": "water", "method": "tda"}, {"solvent": "water", "task": "freq", "freq_method": "fd"},
                  {"relativistic": "x2c", "method": "ccsd", "basis": "cc-pvdz"}, {"jk": "cosx", "cosx_grid": 2, "task": "opt+freq"},
                  {"jk": "cosx", "method": "hf"}, {"jk": "exact"}, {"jk": "exact", "method": "mp2", "basis": "cc-pvdz"},
                  *({"df-basis": "def2-universal-jkfit", **x} for x in ({"cosx_grid": 3}, {"jk": "ri"}, {"jk": "ri", "method": "tddft"},
                                                                       {"nosym": True}))):
        assert dusk.validate({**base, **extra}, water()) == [], extra


def test_x2c_is_refused_with_an_ecp_basis(reads_all):
    hi = Structure(np.array([1, 53]), np.array([[0, 0, 0], [0, 0, 3.0]]), None, Path("hi.xyz"))
    s = {"input": "hi.xyz", "method": "hf", "basis": "def2-svp", "spherical": True, "relativistic": "x2c"}
    for basis in ("def2-svp", "x2c-svpall"):  # one sentence, the same way out for both
        assert dusk.validate({**s, "basis": basis}, hi) == [
            "This version has no X2C basis set for elements beyond Kr (here I): switch X2C off and use def2-svp or def2-tzvp, whose ECPs "
            "include the relativistic effects of the core."], basis
    hbr = Structure(np.array([1, 35]), np.array([[0, 0, 0], [0, 0, 2.67]]), None, Path("hbr.xyz"))
    assert dusk.validate({**s, "input": "hbr.xyz"}, hbr) == []  # def2 is all-electron up to Kr


def test_library_reads_names_or_refusals(tmp_path, monkeypatch):
    lib = tmp_path / "x.dll"
    lib.write_bytes(b"MZ ... scf.task ... -occ: jk must be auto or cosx ... scf.solvent_model ...")
    monkeypatch.setattr(dusk, "LIBRARY", lib)
    assert [x for x in ("task", "jk", "solvent", "solvent_model", "dispersion", "cosx_grid", "relativistic") if dusk.library_reads(x)] \
        == ["task", "jk", "solvent", "solvent_model"]
    assert dusk.env_options("pbe0") == {"jk", "solvent", "solvent_model"}


def test_library_is_read_once_per_text_however_many_options_are_asked(tmp_path, monkeypatch):
    lib = tmp_path / "x.dll"
    lib.write_bytes(b"MZ ... scf.task ...")
    monkeypatch.setattr(dusk, "LIBRARY", lib)
    reads, real = [], Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: reads.append(p) or real(p))
    keys = sorted(dusk.toml_keys())
    assert len(keys) > 8  # more than the old cache held
    first = [dusk.library_reads(k) for k in keys]
    n = len(reads)
    assert [dusk.library_reads(k) for k in keys] == first and len(reads) == n  # asked again: no new read


@live
def test_the_installed_library_reads_every_option(monkeypatch):
    monkeypatch.setattr(dusk, "LIBRARY", DLL)
    assert dusk.env_options("pbe0") == set(dusk.ENV)


FIT = {"df-basis": "def2-universal-jkfit"}


@pytest.mark.parametrize("extra,new,old", [
    ({}, "exact", "exact"), (FIT, "cosx", "ri"), ({**FIT, "method": "hf"}, "cosx", "ri"), ({**FIT, "method": "r2scan"}, "ri", "ri"),
    ({**FIT, "task": "opt"}, "ri", "ri"), ({**FIT, "method": "tddft"}, "ri", "ri"), ({**FIT, "method": "ri-mp2"}, "exact", "exact"),
    ({**FIT, "jk": "ri"}, "ri", "ri"), ({**FIT, "jk": "exact"}, "exact", "exact"), ({"jk": "cosx"}, "cosx", "cosx"),
    ({"jk": "cosx", "method": "pbe"}, "exact", "exact"), ({**FIT, "method": "hyb_gga_xc_b3lyp"}, "cosx", "ri")])
def test_exchange_is_what_the_library_makes_of_jk(extra, new, old):
    s = {"method": "pbe0", **extra}
    assert (dusk.exchange(s, new=True), dusk.exchange(s, new=False)) == (new, old)


def test_the_exchange_of_a_loaded_input_is_kept_and_named(app, tmp_path, reads_all):
    s = {"input": "water.xyz", "method": "pbe0", "basis": "def2-svp", "spherical": True, **FIT}
    (tmp_path / "water.xyz").write_text(WATER_XYZ.read_text())
    p = dusk.DuskPanel()
    for extra, shown, sentence in (
            ({"jk": "ri"}, "Fitted (RI)", "With density fitting (def2-universal-jkfit)."),
            ({"jk": "exact", "nosym": True}, "Exact", "writes w.owf.fchk."),
            ({"cosx_grid": 3}, "Automatic: COSX", "With COSX exchange (grid 3) and density fitting of the Coulomb part (def2-universal-jkfit)."),
            ({}, "Automatic: COSX", "With COSX exchange (grid 1) and density fitting of the Coulomb part (def2-universal-jkfit).")):
        dusk.write_input(tmp_path / "w.toml", {**s, **extra})
        p.load_input(tmp_path / "w.toml")
        now = p.settings()
        assert {k: now[k] for k in ("jk", "cosx_grid", "nosym") if k in now} == extra
        assert "Left out" not in p.banner.text() and p.problems() == [] and p.jk.currentText() == shown
        assert p.produce.text().endswith(sentence), p.produce.text()
        assert p.cosx_grid.isHidden() == ("COSX" not in sentence) and not p.nosym.isHidden()
    for extra in ({"nosym": False}, {"method": "mp2", "jk": "exact"}):  # what the run does without the key too: nothing is lost
        dusk.write_input(tmp_path / "w.toml", {**s, **extra})
        q = dusk.DuskPanel()
        q.load_input(tmp_path / "w.toml")
        assert "Left out" not in q.banner.text() and not {"nosym", "jk"} & set(q.settings())
    p.method.set_key("r2scan")  # no exact exchange: the grid has no use
    p._changed()
    assert p.jk.currentText() == "Automatic: Fitted (RI)" and p.cosx_grid.isHidden()


def test_an_older_library_is_not_offered_what_it_does_not_know(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "library_reads", lambda key: key in dusk.toml_keys() and key != "nosym")
    p = panel(tmp_path, "pbe0", "def2-svp")
    p.df.set_key("def2-universal-jkfit")
    assert [p.jk.itemText(i) for i in range(p.jk.count())] == ["Automatic: Fitted (RI)", "COSX"] and p.nosym.isHidden()
    dusk.write_input(tmp_path / "w.toml", {**p.settings(), "jk": "ri", "nosym": True})
    p.load_input(tmp_path / "w.toml")
    assert p.settings()["jk"] == "ri" and p.problems() == ["This NoSpherA2 library knows jk = auto or cosx."]
    assert "nosym = True, because this NoSpherA2 library does not read it" in p.banner.text()
    td = {"input": "water.xyz", "method": "tddft", "td_functional": "pbe0", "basis": "def2-svp", "jk": "exact", "nosym": False}
    for extra, lost in ((FIT, True), ({}, False)):  # with a fitting basis this library fits, whatever the file asked for
        dusk.write_input(tmp_path / "w.toml", {**td, **extra})
        q = dusk.DuskPanel()
        q.load_input(tmp_path / "w.toml")
        assert ("jk = exact" in q.banner.text()) == lost and "nosym" not in q.banner.text()


def _shown(p):
    return {x for x, w in (("dispersion", p.disp), ("solvent", p.solvent), ("relativistic", p.x2c), ("jk", p.jk))
            if not w.isHidden()} if not p.sections["env"].isHidden() else set()


@pytest.mark.parametrize("method,basis,shown", [
    ("hf", "def2-svp", {"dispersion", "solvent", "relativistic", "jk"}), ("pbe0", "def2-svp", {"dispersion", "solvent", "relativistic", "jk"}),
    ("mp2", "cc-pvdz", {"relativistic"}), ("ccsd", "cc-pvdz", {"relativistic"}), ("b2plyp", "def2-svp", {"dispersion", "relativistic"}),
    ("tda", "def2-svp", {"solvent", "relativistic", "jk"}), ("casci", "cc-pvdz", {"relativistic"})])
def test_options_are_shown_for_the_methods_that_take_them(app, tmp_path, reads_all, method, basis, shown):
    p = panel(tmp_path, method, basis)
    assert _shown(p) == shown
    for w in (p.disp, p.solvent, p.solv_model, p.jk):  # whatever is ticked, what the method does not take stays out
        w.setCurrentIndex(1)
    p.x2c.setChecked(True)
    s = p.settings()
    assert {x for x in ("dispersion", "solvent", "relativistic", "jk") if x in s} == shown
    assert set(s) <= dusk.toml_keys()


def test_options_are_hidden_when_the_library_lacks_them(app, tmp_path, monkeypatch):
    old = tmp_path / "old.dll"
    old.write_bytes(b"MZ ... scf.task ...")
    monkeypatch.setattr(dusk, "LIBRARY", old)
    p = panel(tmp_path, "pbe0", "def2-svp")
    p.disp.setCurrentIndex(p.disp.findData("d3bj"))
    p.x2c.setChecked(True)
    assert p.sections["env"].isHidden() and not {"dispersion", "relativistic"} & set(p.settings())
    s = {"input": "water.xyz", "method": "pbe0", "basis": "def2-svp", "spherical": True, "dispersion": "d3bj", "jk": "cosx"}
    assert dusk.validate(s, water()) == ["This NoSpherA2 library does not read dispersion, jk: it needs a newer build."]
    dusk.write_input(tmp_path / "w.toml", {**s, "input": "water.xyz"})
    q = dusk.DuskPanel()
    q.load_input(tmp_path / "w.toml")
    assert "dispersion = d3bj, because this NoSpherA2 library does not read it" in q.banner.text()


def test_options_round_trip_and_the_sentence(app, tmp_path, reads_all, monkeypatch):
    monkeypatch.setattr(dusk, "can_opt", lambda: True)
    p = panel(tmp_path, "pbe0", "def2-svp")
    assert p.eps.isHidden() and p.solv_model.isHidden() and p.cosx_grid.isHidden()
    p.disp.setCurrentIndex(p.disp.findData("d3bj"))
    p.solvent.setCurrentIndex(p.solvent.findData("custom"))
    p.eps.setValue(4.5)
    p.solv_model.setCurrentIndex(p.solv_model.findData("iefpcm"))
    p.x2c.setChecked(True)
    p.jk.setCurrentIndex(p.jk.findData("cosx"))
    p.cosx_grid.setValue(3)
    s = p.settings()
    assert {k: s[k] for k in dusk.ENV} == {"dispersion": "d3bj", "solvent": "4.5", "solvent_model": "iefpcm",
                                         "relativistic": "x2c", "jk": "cosx", "cosx_grid": 3}
    assert not p.eps.isHidden() and not p.solv_model.isHidden() and not p.cosx_grid.isHidden()
    assert p.problems() == []
    assert "With D3(BJ) dispersion (an energy beside the SCF's), IEF-PCM solvent of dielectric constant 4.5, " \
           "scalar-relativistic X2C and COSX exchange (grid 3)." in p.produce.text()
    p.save_input(tmp_path / "o.toml")
    q = dusk.DuskPanel()
    q.load_input(tmp_path / "o.toml")
    assert {k: q.settings().get(k) for k in dusk.ENV} == {k: s[k] for k in dusk.ENV}
    assert "Left out" not in q.banner.text()
    dusk.write_input(tmp_path / "n.toml", {**s, "solvent": "pyridine", "solvent_model": "cpcm", "jk": "auto", "cosx_grid": None})
    q.load_input(tmp_path / "n.toml")  # a name the list does not offer is kept
    assert q.settings()["solvent"] == "pyridine" and "solvent_model" not in q.settings() and "jk" not in q.settings()
    dusk.write_input(tmp_path / "mp2.toml", {**s, "method": "mp2", "basis": "cc-pvdz"})
    q.load_input(tmp_path / "mp2.toml")
    assert "dispersion = d3bj, because MP2 does not take it" in q.banner.text() and "solvent = 4.5" in q.banner.text()
    assert q.settings()["relativistic"] == "x2c" and "dispersion" not in q.settings()


def test_parse_option_energies(app, tmp_path):
    r = dusk.parse_scf_log(log("options"))
    assert r["options"] == "dispersion d3bj, solvent water (C-PCM, eps = 78.355300), cosx grid 1"
    assert r["solvation"] == -0.0104758557 and r["dispersion"] == ("D3BJ", -0.0002768655) and r["correlation"] == {}
    assert r["total"] == -76.2857462361 and r["converged"]
    p = panel(tmp_path)
    p.parsed = r
    p._fill_tables()
    rows = {p.table.item(i, 0).text(): p.table.item(i, 1).text() for i in range(p.table.rowCount())}
    assert rows == {"Total SCF energy": "-76.28574624", "Solvation (included in the SCF energy)": "-0.01047586",
                    "Dispersion D3BJ (not in the SCF energy)": "-0.00027687", "SCF + dispersion": "-76.28602310"}
    assert p.run_options.text().startswith("DUSK options: dispersion d3bj") and not p.run_options.isHidden()
    assert dusk.parse_scf_log(log("pbe_df"))["options"] is None


def test_an_scf_started_again_counts_its_last_run(app, tmp_path):
    step = "{:4d}   -76.{:02d}00000000  -1.000e-05   1.000e-04\n".format
    text = ("DUSK SCF of w.toml: hf, def2-svp, grid level 3\n" + "".join(step(i, i) for i in range(1, 11)) +
            "symmetry: 8 operations, atoms moved by at most 0 bohr (nosym = true switches it off)\n"
            "the symmetric solution is a saddle point: once more without symmetry\n" + "".join(step(i, 20 + i) for i in range(1, 7)) +
            "converged in 6 iterations, E = -76.2600000000\n")
    from nosgui.results import parse_scf
    r, s = dusk.parse_scf_log(text), parse_scf(text)
    assert [i[0] for i in r["iterations"]] == [i[0] for i in s["iterations"]] == [1, 2, 3, 4, 5, 6] and s["converged"] == 6
    p = panel(tmp_path)
    p.parsed = r
    p._fill_tables()
    assert p.run_options.text() == "Symmetry: the symmetric solution was a saddle point, so the SCF was repeated without symmetry."
    assert dusk.parse_scf_log(text[:text.index("the symmetric")])["symmetry"] == "8 operations used"


def _energy_of(tmp, scf, xyz=None):
    _run(tmp, xyz or WATER_XYZ.read_text(), 'threads = 2\n[scf]\ninput = "m.xyz"\n' + scf)
    return dusk.parse_scf_log((tmp / dusk.SCF_LOG).read_text() + "\n" + (tmp / "job.log").read_text(errors="replace"))


@live
@pytest.mark.parametrize("widget,value,check", [
    ("disp", "d3bj", lambda r: r["dispersion"][0] == "D3BJ" and r["dispersion"][1] == pytest.approx(-2.768655e-4, abs=1e-9)),
    ("solvent", "water", lambda r: r["solvation"] == pytest.approx(-0.0104760805, abs=1e-7) and "C-PCM" in r["options"])])
def test_options_reach_dusk(app, tmp_path, monkeypatch, widget, value, check):
    monkeypatch.setattr(dusk, "LIBRARY", DLL)
    p = panel(tmp_path, "pbe0", "def2-svp")
    getattr(p, widget).setCurrentIndex(getattr(p, widget).findData(value))
    assert p.problems() == []
    _run_panel(p)
    assert check(p.parsed) and p.parsed["correlation"] == {} and not p.run_options.isHidden()


@live
def test_cosx_matches_exact_exchange_and_x2c_shifts_hbr(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    exact = _energy_of(tmp_path / "a", 'method = "pbe0"\nbasis = "def2-svp"\n')["total"]
    cosx = _energy_of(tmp_path / "b", 'method = "pbe0"\nbasis = "def2-svp"\njk = "cosx"\n')
    assert cosx["options"] == "cosx grid 1" and abs(cosx["total"] - exact) < 1e-6
    hbr = "2\nHBr\nH 0 0 0\nBr 0 0 1.414\n"
    (tmp_path / "c").mkdir(), (tmp_path / "d").mkdir()
    nr = _energy_of(tmp_path / "c", 'method = "hf"\nbasis = "def2-svp"\n', hbr)["total"]
    x2c = _energy_of(tmp_path / "d", 'method = "hf"\nbasis = "def2-svp"\nrelativistic = "x2c"\n', hbr)
    assert x2c["options"] == "x2c" and x2c["total"] - nr == pytest.approx(-24.685, abs=0.01)


@live
def test_an_optimisation_with_d3bj_runs(app, tmp_path, monkeypatch):
    monkeypatch.setattr(dusk, "LIBRARY", DLL)
    p = panel(tmp_path, "pbe0", "def2-svp")
    p.task.setCurrentIndex(p.task.findData("opt"))
    p.disp.setCurrentIndex(p.disp.findData("d3bj"))
    p._changed()
    assert p.settings()["task"] == "opt" and p.problems() == []
    _run_panel(p)
    assert p.parsed["opt"] and "optimised in" in p.parsed["opt_message"] and p.parsed["dispersion"][0] == "D3BJ"


def test_load_input_keeps_a_frozen_core_and_resets_what_the_file_lacks(app, tmp_path):
    p, f = panel(tmp_path), tmp_path / "in.toml"
    for n in (1, 2, 0, -1):
        dusk.write_input(f, {"input": "water.xyz", "method": "ccsd", "basis": "cc-pvdz", "ccsd_frozen_core": n})
        p.load_input(f)
        assert p.settings()["ccsd_frozen_core"] == n
    dusk.write_input(f, {"input": "water.xyz", "method": "casci", "basis": "sto-3g", "ci_active_orbitals": 4, "ci_active_electrons": 4,
                         "ci_roots": 3, "ci_root": 2, "td_roots": 7, "td_root": 3})
    p.load_input(f)
    dusk.write_input(f, {"input": "water.xyz", "method": "fci", "basis": "sto-3g"})
    p.load_input(f)
    assert [x.value() for x in (p.ci_orb, p.ci_el, p.ci_roots, p.ci_root, p.td_roots, p.td_root)] == [0, 0, 1, 0, 5, 0]


def test_a_saved_input_finds_its_molecule_from_another_folder(app, tmp_path):
    p, other = panel(tmp_path), tmp_path / "other"
    other.mkdir()
    p.save_input(tmp_path / "here.toml")
    assert dusk.read_input(tmp_path / "here.toml")["input"] == "water.xyz"
    p.save_input(other / "there.toml")
    q = dusk.DuskPanel()
    q.load_input(other / "there.toml")
    assert q.mol is not None and q.xyz == (tmp_path / "water.xyz").resolve()
    s = water()
    s.source = tmp_path / "part.fchk"
    q.set_structure(s)  # taken from the 3D view: its .xyz is not written before Run
    q.save_input(other / "view.toml")
    p.load_input(other / "view.toml")
    assert p.mol is not None and len(p.mol.z) == 3


def test_td_dft_starts_with_a_functional_and_names_it(app, tmp_path):
    from nosgui.runner import methods_sentence
    p = panel(tmp_path, "tddft", "sto-3g")
    p._changed()
    assert p.settings()["td_functional"] == "pbe0"
    job = p.jobs()[0]
    assert job["title"].startswith("DUSK TDDFT(PBE0)/sto-3g") and "TDDFT(PBE0)/sto-3g" in p.produce.text() and p.steps[1][1].text() == "TDDFT(PBE0)/sto-3g"
    assert "at the TDDFT(PBE0)/sto-3g level" in methods_sentence({"argv": job["argv"], "dusk_toml": job["toml"]})
    p.method.set_key("hf")
    assert p.jobs()[0]["title"].startswith("DUSK HF/sto-3g")


def test_a_run_over_an_earlier_wavefunction_says_so_before(app, tmp_path):
    p = panel(tmp_path, "hf")
    assert "replaces" not in p.produce.text()
    p.wavefunction().write_text("")
    p._changed()
    assert "It replaces the file of that name" in p.produce.text()


def test_a_cancelled_run_is_no_failure(app, tmp_path):
    p = panel(tmp_path, "hf")
    p.show_results({"argv": ["-occ", "water.toml"], "cwd": tmp_path, "code": 62097, "status": "cancelled", "outputs": []})
    assert p.banner.text() == "Cancelled."
    p.show_results({"argv": ["-occ", "water.toml"], "cwd": tmp_path, "code": 3, "status": "failed", "outputs": []})
    assert p.banner.text().startswith("The calculation failed")


def test_the_result_names_its_run_and_the_methods_own_energy(app, tmp_path):
    p = panel(tmp_path, "casci")
    title = p.jobs(write=False)[0]["title"]
    (tmp_path / dusk.SCF_LOG).write_text(log("casci"))
    p.show_results({"argv": ["-occ", "water.toml"], "cwd": tmp_path, "title": title, "outputs": []})
    assert p.banner.text().startswith("DUSK CASCI/def2-svp: water.xyz · SCF converged") and "E(casci) = -76.02731902 Eh" in p.banner.text()


def test_full_ci_has_no_active_space(app, tmp_path):
    p = panel(tmp_path, "casci", "sto-3g")
    p.ci_orb.setValue(4), p.ci_el.setValue(4)
    assert p.settings()["ci_active_orbitals"] == 4 and not p.ci_orb.isHidden()
    p.method.set_key("fci")
    p._changed()
    assert p.ci_orb.isHidden() and p.ci_el.isHidden() and p.ci_valence.isHidden() and not p.ci_roots.isHidden()
    assert not {"ci_active_orbitals", "ci_active_electrons", "ci_virtuals"} & set(p.settings())


def test_another_molecule_starts_neutral_and_the_same_one_keeps_its_charge(app, tmp_path):
    (tmp_path / "oh.xyz").write_text(dusk.xyz_text(oh()))
    p = dusk.DuskPanel()
    p.charge.setValue(-1)
    p.set_xyz(tmp_path / "oh.xyz")  # the first molecule: what was set before stays
    p.set_xyz(tmp_path / "oh.xyz")  # chosen again, as after a refinement
    p.set_xyz(shutil.copy(tmp_path / "oh.xyz", tmp_path / "oh.opt.xyz"))  # the same molecule, moved
    assert p.charge.value() == -1 and p.electrons.text() == "10 electrons, closed shell"
    p.mult.setValue(3)
    p.set_xyz(shutil.copy(WATER_XYZ, tmp_path / "water.xyz"))
    assert (p.charge.value(), p.mult.value()) == (0, 1)
    (tmp_path / "c.toml").write_text('[scf]\ninput = "oh.xyz"\nmethod = "hf"\ncharge = -1\n')
    p.load_input(tmp_path / "c.toml")
    assert p.charge.value() == -1
    p.charge.setValue(0)
    assert p.electrons.text().startswith("9 electrons cannot have multiplicity 1")


def test_the_charge_is_that_of_the_ion_or_input_it_was_set_for(app, tmp_path):
    p = dusk.DuskPanel()
    for s in (oh(), water()):  # two selections of one crystal: both are salt_dusk.xyz
        s.source = tmp_path / "salt.cif"
        p.set_structure(s)
        if len(s.z) == 2:
            p.charge.setValue(-1)
    assert p.charge.value() == 0
    (tmp_path / "c.toml").write_text('[scf]\ninput = "gone.xyz"\nmethod = "hf"\ncharge = -1\n')
    p.load_input(tmp_path / "c.toml")
    (tmp_path / "oh.xyz").write_text(dusk.xyz_text(oh()))
    p.set_xyz(tmp_path / "oh.xyz")  # "gone.xyz is not there: choose the molecule."
    assert p.charge.value() == -1


def test_the_cif_of_the_molecule_is_the_form_factors_cif(app, tmp_path):
    p = dusk.DuskPanel()
    for name in ("a.cif", "b.cif"):  # it follows the molecule
        s = water()
        s.source = tmp_path / name
        p.set_structure(s)
        assert p.cif.text() == str(tmp_path / name)
    p.cif.setText("mine.cif")
    s.source = tmp_path / "a.cif"
    p.set_structure(s)
    assert p.cif.text() == "mine.cif"  # the user's own stays
    p.cif.clear()
    p.set_structure(s)
    p.set_xyz(shutil.copy(WATER_XYZ, tmp_path / "water.xyz"))
    assert p.cif.text() == ""  # not the crystal of this one


def test_a_loaded_input_without_its_molecule_says_so(app, tmp_path):
    p = dusk.DuskPanel()
    for line, said in (('input = "nothere.xyz"', "nothere.xyz is not there: choose the molecule."), ("", "The input file names no molecule: choose one.")):
        (tmp_path / "x.toml").write_text(f'[scf]\n{line}\nmethod = "hf"\n')
        p.load_input(tmp_path / "x.toml")
        assert p.slot_label.text() == said and p.structure() is None and p.problems()


def test_too_many_alpha_electrons_for_the_basis_are_refused():
    s = {"input": "water.xyz", "method": "hf", "spherical": True}
    assert dusk.validate({**s, "basis": "sto-3g", "multiplicity": 5}, water()) == []  # 7 alpha electrons, 7 functions
    assert dusk.validate({**s, "basis": "sto-3g", "multiplicity": 9}, water()) == [
        "9 alpha electrons do not fit into 7 basis functions: choose a lower multiplicity or a larger basis set."]
