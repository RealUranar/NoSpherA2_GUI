import os, shutil, sys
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
    assert fam["lda"] == "LDA" and fam["blyp"] == "GGA" and fam["wb97m-v"] == "range-separated hybrid"
    assert fam["b97m-v"] == "meta-GGA" and "pbeh" not in fam and "svwn" not in fam  # aliases of pbe0 and lda
    assert {"mp2", "ccsd(t)", "casci", "tddft", "hf"} <= set(fam)
    b = dict(dusk.basis_sets())
    assert "def2-svp" in b["def2 (Karlsruhe)"] and "def2-universal-jkfit" in b[dusk.AUX] and b["Minimal"] == ["sto-3g"]
    every = sum(b.values(), [])
    assert not any(n in every for n in ("6-31g(d,p)", "x2c-svpall", "minao", "admm-1", "cc-pvdz-f12-optri"))
    assert [dusk.kind(m) for m in ("uhf", "df-ccsd", "pbe", "cis", "fci")] == ["hf", "correlated", "dft", "td", "ci"]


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
    assert "6-31g(d,p) stops with an error with this NoSpherA2 version; choose another basis set." in dusk.validate({**ok, "basis": "6-31g(d,p)"}, water())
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
    for j in p.jobs():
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
    p.started = 1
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
