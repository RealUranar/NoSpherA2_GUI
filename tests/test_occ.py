import os, shutil
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6 import QtWidgets

from nosgui import occ
from nosgui.cube import ANGSTROM
from nosgui.structure import Structure, load_structure
from test_worker import DLL, REPO, run_worker

DATA = Path(__file__).with_name("data")
SHARE = REPO / "occ" / "share"
WATER_XYZ = REPO / "tests/ccsd_water/water.xyz"
live = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")


@pytest.fixture(autouse=True)
def share(monkeypatch):
    monkeypatch.setenv("OCC_DATA_PATH", str(SHARE))  # also what run_worker hands the library


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def water():
    return load_structure(WATER_XYZ)


def oh():
    return Structure(np.array([8, 1]), np.array([[0, 0, 0], [0, 0, 0.97 * ANGSTROM]]), None, Path("oh.xyz"))


def log(name):
    return (DATA / f"occ_{name}.log").read_text()


def test_toml_round_trip_keeps_unknown_keys(app, tmp_path):
    s = {"threads": 4, "input": "a b.xyz", "method": "pbe0", "basis": "def2-svp", "charge": -1, "multiplicity": 2,
         "unrestricted": True, "spherical": True, "output": ["fchk", "json"], "df-basis": "def2-universal-jkfit",
         "dft_grid_radial_precision": 1e-4, "ccsd_tol": 1e-7, "some_future_key": 'say "hi" \\ there'}
    occ.write_input(tmp_path / "x.toml", s)
    text = (tmp_path / "x.toml").read_text()
    assert text.startswith("threads = 4\n\n[scf]\n") and 'output = ["fchk", "json"]' in text
    back = occ.read_input(tmp_path / "x.toml")
    assert {k: v for k, v in back.items() if k != "_top"} == s
    # a top-level key occ does not know stays top-level through the panel
    (tmp_path / "y.toml").write_text('threads = 2\nverbosity = "high"\nmystery = 3\n\n[scf]\ninput = "w.xyz"\nmethod = "b3lyp"\n'
                                     'basis = "def2-tzvp"\nspherical = true\nccsd_tol = 1e-7\nxyz_note = "kept"\n')
    shutil.copy(WATER_XYZ, tmp_path / "w.xyz")
    p = occ.OccPanel(SHARE)
    p.load_input(tmp_path / "y.toml")
    s2 = p.settings()
    assert s2["method"] == "b3lyp" and s2["basis"] == "def2-tzvp" and s2["threads"] == 2
    assert s2["ccsd_tol"] == 1e-7 and s2["xyz_note"] == "kept" and s2["verbosity"] == "high"
    p.save_input(tmp_path / "z.toml")
    z = occ.read_input(tmp_path / "z.toml")
    assert z["mystery"] == 3 and "mystery" in z["_top"] and z["xyz_note"] == "kept"
    with pytest.raises(ValueError):
        (tmp_path / "bad.toml").write_text("[cube]\nx = 1\n")
        occ.read_input(tmp_path / "bad.toml")


def test_fixture_input_reads():
    s = occ.read_input(REPO / "tests/alanine_integrated_occ/alanine.toml")
    assert s["method"] == "r2scan" and s["df-basis"] == "def2-universal-jkfit" and s["threads"] == 8


def test_methods_and_basis_sets_are_grouped():
    groups = dict(occ.methods(SHARE))
    assert [m["key"] for m in groups["Recommended DFT"]] == ["r2scan", "pbe0", "b3lyp", "wb97x", "pbe"]
    fam = {m["key"]: m["family"] for g in groups.values() for m in g}
    assert fam["r2scan"] == "meta-GGA" and fam["pbe0"] == "hybrid GGA" and fam["wb97x"] == "range-separated hybrid"
    assert fam["lda"] == "LDA" and fam["blyp"] == "GGA" and fam["m062x"] == "hybrid meta-GGA"
    assert "pbe1pbe" not in fam and "vwn5" not in fam and "r2scan-3c" not in fam  # alias, correlation-only, missing basis
    assert {"mp2", "ccsd(t)", "casci", "tddft", "hf"} <= set(fam)
    b = dict(occ.basis_sets(SHARE))
    assert "def2-svp" in b["def2 (Karlsruhe)"] and "cc-pvdz-rifit" in b[occ.AUX] and "sto-3g" in b["Minimal"]
    assert not any(n in sum(b.values(), []) for n in ("fitting_defaults", "sap_grasp_small", "thakkar_original"))
    assert occ.aux_default("cc-pvtz", "pbe", SHARE) == "cc-pvtz-jkfit"
    assert occ.aux_default("def2-svp", "hf", SHARE) == "def2-universal-jkfit"
    assert occ.aux_default("cc-pvdz", "mp2", SHARE) == "cc-pvdz-rifit"
    assert occ.aux_default("cc-pvdz", "mp2", SHARE, elements=[1, 8]) == "def2-tzvp-rifit"  # cc-pvdz-rifit lacks O
    assert "water" in occ.solvents(SHARE)
    assert [occ.kind(m) for m in ("uhf", "df-ccsd", "pbe", "cis", "fci")] == ["hf", "correlated", "dft", "td", "ci"]


def test_validate_in_plain_words():
    ok = {"method": "pbe", "basis": "def2-svp", "spherical": True, "_share": SHARE}
    assert occ.validate(ok, water()) == []
    assert any("Choose a molecule" in p for p in occ.validate(ok, None))
    assert any("cannot have multiplicity 2" in p for p in occ.validate({**ok, "multiplicity": 2, "unrestricted": True}, water()))
    assert any("needs an unrestricted" in p for p in occ.validate({**ok, "multiplicity": 2}, oh()))
    assert occ.validate({**ok, "multiplicity": 2, "unrestricted": True}, oh()) == []
    assert any("closed shell" in p for p in occ.validate({**ok, "method": "ccsd", "multiplicity": 2, "unrestricted": True}, oh()))
    assert any("Cartesian" in p for p in occ.validate({**ok, "spherical": False}, water()))
    assert any("no basis set 'def2-xyz'" in p for p in occ.validate({**ok, "basis": "def2-xyz"}, water()))
    assert any("cc-pvdz-rifit has no functions for O" in p for p in
               occ.validate({**ok, "method": "mp2", "basis": "cc-pvdz", "ccsd_backend": "df", "ri-basis": "cc-pvdz-rifit"}, water()))
    xe = Structure(np.array([54]), np.zeros((1, 3)))
    assert any("6-31g(d,p) has no functions for Xe" in p for p in occ.validate({**ok, "basis": "6-31g(d,p)"}, xe))
    assert any("does not know the method 'pbe7'" in p for p in occ.validate({**ok, "method": "pbe7"}, water()))
    assert any("CASCI needs" in p for p in occ.validate({**ok, "method": "casci"}, water()))
    assert any("crash" in p for p in occ.validate({**ok, "solvent_name": "water"}, water()))
    assert occ.spin_text(10, 1) == "10 electrons, closed shell"


@pytest.mark.parametrize("name,basis,mol", [("hf_sto3g", "sto-3g", water), ("pbe_df", "def2-svp", water),
                                            ("uhf_oh", "def2-svp", oh), ("mp2", "cc-pvdz", water),
                                            ("alanine_pbe0", "def2-tzvp", lambda: load_structure(REPO / "tests/alanine_integrated_occ/alanine.xyz"))])
def test_basis_function_count_matches_occ(name, basis, mol):
    n = occ.parse_occ_log(log(name))["functions"]
    assert occ.basis_functions(mol(), basis, SHARE) == n
    e = occ.estimate(mol(), basis, "pbe", SHARE)
    assert e["functions"] == n and e["text"].startswith(f"{n} basis functions") and "rough" in e["text"]


def test_estimate_classes():
    big = Structure(np.full(60, 6), np.zeros((60, 3)))
    assert occ.estimate(water(), "def2-svp", "pbe", SHARE)["cost"] == "seconds"
    assert occ.estimate(big, "def2-tzvp", "ccsd(t)", SHARE)["cost"] == "a long time (hours)"


def test_parse_complete_log():
    r = occ.parse_occ_log(log("pbe_df"))
    assert r["converged"] and len(r["iterations"]) == 8
    assert r["iterations"][-1] == (8, -76.272027248006, 9.30929e-07, 2.11560e-06, 8.97e-03)
    assert r["total"] == -76.272027248006 and r["components"]["electronic.dft_xc"] == -9.268287818113
    assert r["method"] == "pbe" and r["basis"] == "def2-svp" and r["guess"] == "soad" and r["spin"] == "restricted"
    assert r["scf_seconds"] == 0.07956 and r["stored"] == ["water.owf.fchk"] and r["error"] is None
    assert "density fitting [def2-universal-jkfit]" in r["fitting"][0]
    u = occ.parse_occ_log(log("uhf_oh"))
    assert u["spin"] == "unrestricted" and u["total"] == -75.325051824755 and len(u["iterations"]) == 9


def test_parse_correlated_and_excited():
    m = occ.parse_occ_log(log("mp2"))
    assert m["total"] == -76.026772053163 and m["correlation"] == {"MP2 correlation": -0.2040035650} and m["stored"] == []
    c = occ.parse_occ_log(log("cis"))
    assert [x["ev"] for x in c["excitations"]] == [13.1877, 15.1445, 16.7707] and c["stored"] == ["cis.molden"]


def test_parse_running_and_failed():
    r = occ.parse_occ_log(log("running"))
    assert not r["converged"] and r["total"] is None and len(r["iterations"]) == 9  # the half-written 10th is not read
    assert r["functions"] == 228
    f = occ.parse_occ_log(log("failed"))
    assert f["error"] == "JsonBasisReader file stream: bad" and not f["iterations"]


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
    xyz = WATER_XYZ.read_text()
    _run(tmp_path, xyz, 'threads = 2\n[scf]\ninput = "m.xyz"\nmethod = "hf"\nbasis = "sto-3g"\nspherical = true\noutput = ["fchk", "json"]\n')
    e = _block((tmp_path / "m.owf.fchk").read_text(), "Alpha Orbital Energies")
    assert len(e) == 7
    for path in (tmp_path / "m.owf.fchk", tmp_path / "m.owf.json"):
        d = occ.orbital_energies(path)
        assert d["beta"] is None and d["n_alpha"] == 5
        assert d["homo"] == pytest.approx(e[4], abs=1e-8) and d["lumo"] == pytest.approx(e[5], abs=1e-8)
        assert d["gap_ev"] == pytest.approx((e[5] - e[4]) * 27.211386245988, abs=1e-6)
    assert occ.parse_occ_log((tmp_path / "NoSpherA2_OCC.log").read_text())["total"] == pytest.approx(-74.963109935622, abs=1e-9)


@live
def test_orbital_energies_open_shell(tmp_path):
    _run(tmp_path, "2\nOH\nO 0 0 0\nH 0 0 0.97\n", 'threads = 2\n[scf]\ninput = "m.xyz"\nmethod = "hf"\nbasis = "def2-svp"\n'
         'multiplicity = 2\nunrestricted = true\nspherical = true\noutput = ["fchk"]\n')
    text = (tmp_path / "m.owf.fchk").read_text()
    a, b = _block(text, "Alpha Orbital Energies"), _block(text, "Beta Orbital Energies")
    d = occ.orbital_energies(tmp_path / "m.owf.fchk")
    assert (d["n_alpha"], d["n_beta"]) == (5, 4)
    assert d["homo"] == pytest.approx(max(a[4], b[3])) and d["lumo"] == pytest.approx(min(a[5], b[4]))
    assert occ.parse_occ_log((tmp_path / "NoSpherA2_OCC.log").read_text())["total"] == pytest.approx(-75.325051824755, abs=1e-8)


def panel(tmp_path, method="pbe", basis="def2-svp"):
    shutil.copy(WATER_XYZ, tmp_path / "water.xyz")
    p = occ.OccPanel(SHARE)
    p.set_xyz(tmp_path / "water.xyz")
    p.method.set_key(method)
    p.basis.set_key(basis)
    p._changed()
    return p


def test_jobs_for_each_follow_up(app, tmp_path):
    p = panel(tmp_path)
    assert p.problems() == [] and p.run_btn.isEnabled()
    (j,) = p.jobs()
    assert j["argv"] == ["-occ", "water.toml", "-out", "water_occ.log"] and j["cwd"] == tmp_path
    s = occ.read_input(tmp_path / "water.toml")
    assert s["input"] == "water.xyz" and s["output"] == ["fchk"] and s["spherical"] is True and "df-basis" not in s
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
    assert p.jobs()[0]["argv"] == ["-occ", "water.toml", "-cif", "water.cif", "-dmin", "0.8", "-out", "water_occ.log"]
    p.hkl.setText(str(tmp_path / "water.hkl"))
    assert any("water.hkl does not exist" in x for x in p.problems())
    (tmp_path / "water.hkl").write_text("")
    assert p.jobs()[0]["argv"][4:6] == ["-hkl", "water.hkl"]
    p.method.set_key("mp2")
    p.basis.set_key("cc-pvdz")
    p._changed()
    assert not p.do_maps.isEnabled() and [x["argv"][0] for x in p.jobs()] == ["-occ"]  # MP2 writes no wavefunction
    p.backend.setCurrentIndex(1)
    assert p.settings()["ri-basis"] == "def2-tzvp-rifit"  # not cc-pvdz-rifit, which has no O
    p.method.set_key("cis")
    p._changed()
    assert p.jobs()[1]["argv"][:2] == ["-wfn", "water.molden"]


def test_panel_spin_and_presets(app, tmp_path):
    p = panel(tmp_path)
    assert p.electrons.text() == "10 electrons, closed shell"
    p.charge.setValue(1)
    assert "unrestricted" not in p.settings() and any("multiplicity" in x for x in p.problems())
    p.mult.setValue(2)
    assert p.settings()["unrestricted"] is True and p.problems() == []
    p.preset_group.button(3).click()
    assert (p.method.key(), p.basis.key()) == ("ccsd", "cc-pvtz") and p.sections["correlated"].isVisibleTo(p)
    assert any("closed shell" in x for x in p.problems())
    p.preset_group.button(0).click()
    assert (p.method.key(), p.basis.key()) == ("hf", "def2-svp")
    p.basis.set_key("cc-pvtz")
    p._picked()
    assert p.preset_group.checkedId() == len(occ.PRESETS)


def test_set_structure_writes_an_xyz(app, tmp_path):
    s = load_structure(REPO / "tests/alanine_integrated_occ/alanine.xyz")
    s.source = tmp_path / "alanine.fchk"
    p = occ.OccPanel(SHARE)
    p.set_structure(s)
    assert p.xyz == tmp_path / "alanine_occ.xyz" and not p.xyz.exists()  # written with the jobs, on Run
    p.jobs()
    back = load_structure(p.xyz)
    assert np.allclose(back.xyz, s.xyz, atol=1e-6) and list(back.z) == list(s.z)
    assert p.electrons.text() == "48 electrons, closed shell"


def test_structure_signal_and_accessor(app, tmp_path):
    p = occ.OccPanel(SHARE)
    got = []
    p.structureChanged.connect(got.append)
    assert p.structure() is None
    p.set_xyz(WATER_XYZ)
    assert got and got[-1] is p.structure() and len(p.structure().z) == 3
    bad = tmp_path / "bad.xyz"
    bad.write_text("not a molecule\n")
    p.set_xyz(bad)
    assert got[-1] is None and p.structure() is None


@live
def test_panel_jobs_run_end_to_end(app, tmp_path):
    from nosgui.results import classify_outputs
    import time
    p = panel(tmp_path, "hf", "def2-svp")
    p.do_maps.setChecked(True)
    p.res.setValue(0.3)
    p.started = time.time()
    for j in p.jobs():
        t0 = time.time()
        r = run_worker(j["cwd"], j["argv"])
        assert r.returncode == 0, r.stdout + r.stderr
        if j["argv"][0] == "-occ":
            p.update_from_log("")
            assert p.plot.its and p.parsed["converged"]
        p.show_results({**j, "log": j["cwd"] / j["argv"][-1], "code": 0, "crashed": False, "started": t0,
                        "ended": time.time(), "outputs": classify_outputs([j["cwd"]], t0)})
    for f in ("water.owf.fchk", "water.owf_rho.cube", "water.owf_esp.cube"):
        assert (tmp_path / f).stat().st_size > 1000
    assert "Converged in" in p.banner.text() and p.levels.d["n_alpha"] == 5
    assert p.table.item(p.table.rowCount() - 1, 0).text() == "Total SCF energy"
    assert {Path(o["path"]).name for o in p.files} >= {"water.owf.fchk", "water.owf_rho.cube", "water.owf_esp.cube"}
    got = []
    p.nextRequested.connect(lambda wf, carry: got.append((wf, carry)))
    next(b for b in p.findChildren(QtWidgets.QPushButton, "nextButton") if "form factors" in b.text()).click()
    assert got == [("tsc_hkl", {"wfn": str(tmp_path / "water.owf.fchk")})]


# ---- review 2: M1 (one rule for OCC's data folder) -------------------------------------------------------------
def test_one_rule_for_the_data_folder_and_a_stale_variable_is_passed_over(monkeypatch, tmp_path):
    from nosgui.project import job_env
    stale = tmp_path / "gone" / "share" / "occ"
    monkeypatch.setenv("OCC_DATA_PATH", str(stale))  # the owner's PC: a variable left by another install
    assert occ.share_dir() is not None and occ.share_dir() != stale
    assert job_env()["OCC_DATA_PATH"] == occ.share_dir()  # the job gets what the panel checked against
    bundle = tmp_path / "bundle" / "nosphera2"
    for d in ("occ/basis", "occ/methods"):
        (bundle / d).mkdir(parents=True)
    monkeypatch.setenv("NOSGUI_LIB", str(bundle / "NoSpherA2.dll"))
    assert occ.share_dir() == bundle / "occ"  # the bundle's own data beats the stale variable
    monkeypatch.setenv("OCC_DATA_PATH", str(SHARE))
    assert occ.share_dir() == SHARE  # a valid variable is the user's choice
    assert occ.share_dir(str(bundle / "occ")) == bundle / "occ"  # a folder chosen in the window comes first
    assert occ.share_dir(str(tmp_path)) == SHARE  # ... when it holds basis/ and methods/
    monkeypatch.setenv("OCC_DATA_PATH", str(stale))
    monkeypatch.delenv("NOSGUI_LIB")
    monkeypatch.setenv("NOS_REPO", str(tmp_path / "no clone"))
    monkeypatch.setattr(occ, "DEFAULT_SHARE", tmp_path / "no share")
    assert occ.share_dir() is None and job_env() == {}



def test_iterations_log_is_read_from_where_the_last_poll_stopped(app, tmp_path):
    p = panel(tmp_path)
    p.started = 1
    text = log("alanine_pbe0").encode()
    f = tmp_path / occ.OCC_LOG
    f.write_bytes(text[:2000])
    for _ in range(30):
        p.update_from_log()
    assert p.occ_read == 2000  # nothing read twice
    with open(f, "ab") as h:
        h.write(text[2000:])
    p.update_from_log()
    assert p.occ_read == len(text) and p.occ_text == text.decode()
    assert p.parsed["iterations"] == occ.parse_occ_log(text.decode())["iterations"]


def test_electron_count_leaves_out_the_ecp_core(app):
    hi = Structure(np.array([1, 53]), np.array([[0, 0, 0], [0, 0, 3.0]]), None, Path("hi.xyz"))
    assert occ.electrons(hi) == 54 and occ.electrons(hi, basis="def2-svp", share=SHARE) == 26  # I: 28-electron ECP
    assert occ.electrons(water(), basis="def2-svp", share=SHARE) == 10
    assert not occ.validate({"method": "hf", "basis": "def2-svp", "spherical": True, "_share": SHARE}, hi)
    p = occ.OccPanel(SHARE)
    p.set_structure(hi)
    assert p.electrons.text().startswith("26 electrons")


@pytest.mark.parametrize("name", ["alanine_pbe0", "pbe_df", "hf_sto3g", "mp2"])
def test_energy_table_rows_add_up_to_the_total(name):
    r = occ.parse_occ_log(log(name))  # the indented exchange-correlation row is part of the two-electron term
    rows = [r["components"][k] for k, label in occ.COMPONENTS if k in r["components"] and not label.startswith(" ")]
    assert len(rows) == 4 and sum(rows) == pytest.approx(r["total"], abs=1e-8)
