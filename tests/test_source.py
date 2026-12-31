import os, re, shutil, time
from pathlib import Path
import pytest
from test_worker import DLL, REPO, run_worker
from nosgui import source as SRC
from nosgui.results import parse_scf, read_log

WATER = REPO / "tests/reading_SALTED/water_monomer.xyz"


def stage(tmp, xyz="mol.xyz", **kw):
    return SRC.dusk_stage(tmp / xyz, kw.get("method", "pbe0"), kw.get("basis", "def2-svp"), kw.get("charge", 0),
                          kw.get("mult", 1), tmp, kw.get("solvent", "none"))


def test_the_lists_offer_only_what_the_dusk_panel_offers():
    from nosgui import dusk
    methods = {m["key"] for _, g in dusk.methods() for m in g}
    bases = {n for g, names in dusk.basis_sets() if g != dusk.AUX for n in names}  # only sets whose check ran right
    assert {v for _, v in SRC.DUSK_METHODS} <= methods and {v for _, v in SRC.DUSK_BASES} <= bases
    assert all(dusk.checked()[v]["verdict"] == "fine" for _, v in SRC.DUSK_BASES)
    assert {v for _, v in SRC.DUSK_SOLVENTS} <= {n for n, _ in dusk.SOLVENTS} | {"none"}


def test_stage_writes_an_input_the_reader_takes(tmp_path):
    s = stage(tmp_path)
    assert s["path"] == tmp_path / "mol_pbe0_def2-svp.toml" and s["argv"] == ["-occ", "mol_pbe0_def2-svp.toml"]
    assert s["wfn"] == tmp_path / "mol_pbe0_def2-svp.owf.fchk"
    assert s["toml"].startswith(SRC.MARK) and 'input = "mol.xyz"' in s["toml"] and "charge = 0" in s["toml"]
    # only keys the strict [scf] reader knows, no arrays
    keys = re.findall(r"^(\S+) = ", s["toml"], re.M)
    assert set(keys) <= {"input", "method", "basis", "df-basis", "jk", "charge", "multiplicity", "output", "spherical"}
    wet = stage(tmp_path, solvent="water")["toml"]
    assert wet == s["toml"] + 'solvent = "water"\nsolvent_model = "cpcm"\n'  # vacuum: the input as before, a finished SCF is reused
    away = SRC.dusk_stage(tmp_path / "far away/mol.xyz", "hf", "sto-3g", -1, 2, tmp_path)
    assert f'input = "{(tmp_path / "far away/mol.xyz").resolve().as_posix()}"' in away["toml"] and "multiplicity = 2" in away["toml"]


def test_the_stage_names_cosx_where_the_library_picks_it(tmp_path, monkeypatch):
    from nosgui import dusk
    named = lambda: {m for _, m in SRC.DUSK_METHODS if 'jk = "cosx"' in stage(tmp_path, method=m)["toml"]}
    monkeypatch.setattr(dusk, "library_reads", lambda key: True)
    assert named() == {"pbe0", "b3lyp", "wb97x", "hf"}
    monkeypatch.setattr(dusk, "library_reads", lambda key: key != "nosym")  # an older one: its files stay as they were
    assert named() == set()


def test_other_settings_never_share_a_file(tmp_path):
    names = {stage(tmp_path, **kw)["path"].name for kw in ({}, {"method": "r2scan"}, {"basis": "cc-pvdz"}, {"charge": -1},
                                                            {"charge": 1}, {"mult": 3}, {"charge": 1, "mult": 2}, {"solvent": "water"})}
    assert len(names) == 8 and "mol_pbe0_def2-svp_q-1.toml" in names and "mol_pbe0_def2-svp_q1_m2.toml" in names
    assert SRC.dusk_name("a b.xyz", "hf", "6-31g*", 0, 1) == "a_b_hf_6-31g_"  # file-name-safe
    assert all(stage(tmp_path, **kw)["wfn"].name == stage(tmp_path, **kw)["path"].stem + ".owf.fchk" for kw in ({}, {"mult": 3}))


def test_reuse_only_the_wavefunction_of_the_same_input(tmp_path):
    (tmp_path / "mol.xyz").write_text("x")
    s = stage(tmp_path)
    assert not SRC.reusable(s, tmp_path / "mol.xyz")
    SRC.write_stage(s)
    time.sleep(0.05)
    s["wfn"].write_text("fchk")
    assert SRC.reusable(s, tmp_path / "mol.xyz")
    assert not SRC.reusable(stage(tmp_path, basis="def2-tzvp"), tmp_path / "mol.xyz")  # another basis: run again
    os.utime(tmp_path / "mol.xyz", (time.time() + 5, time.time() + 5))  # the molecule changed since
    assert not SRC.reusable(s, tmp_path / "mol.xyz")


def test_another_molecule_under_the_same_name_is_calculated_again(tmp_path):
    xyz = tmp_path / "mol.xyz"
    xyz.write_text("1\n\nH 0 0 0\n")
    s = stage(tmp_path, mult=2)
    SRC.write_stage(s)
    old = xyz.stat().st_mtime
    time.sleep(0.05)
    s["wfn"].write_text("fchk of H")
    assert SRC.reusable(s, xyz)
    xyz.write_text("3\n\nO 0 0 0\nH 0 0 0.96\nH 0.93 0 -0.24\n")  # water copied over it, keeping H's time (cp -p)
    os.utime(xyz, (old, old))
    assert not SRC.reusable(stage(tmp_path, mult=2), xyz)


def test_a_toml_of_the_users_is_never_taken_over(tmp_path):
    s = stage(tmp_path)
    assert not SRC.foreign_toml(s)
    s["path"].write_text("[scf]\nmethod = \"ccsd\"\n")
    assert SRC.foreign_toml(s)
    SRC.write_stage(s)
    assert not SRC.foreign_toml(s)


def test_scf_log_is_read():
    log = ("DUSK SCF of mol.toml: r2scan, def2-svp, RI with def2-universal-jkfit, grid level 3\n"
           "   1     -322.9963284879  -3.230e+02   1.056e-01\n   2     -323.0324752111  -3.615e-02   7.004e-02\n"
           "converged in 2 iterations, E = -323.0324752111\n")
    d = parse_scf(log)
    assert d["toml"] == "mol.toml" and d["settings"].startswith("r2scan, def2-svp") and d["converged"] == 2
    assert d["energy"] == -323.0324752111 and d["iterations"][1] == (2, -323.0324752111, -0.03615, 0.07004)
    assert parse_scf("DUSK SCF of a.toml: hf\n   1  -1.0  -1.0  0.1\n") == \
        {"toml": "a.toml", "settings": "hf", "iterations": [(1, -1.0, -1.0, 0.1)], "converged": None, "energy": -1.0}
    failed = parse_scf("DUSK SCF of a.toml: hf\n   1  -1.0  -1.0  0.1\nSCF NOT converged in 100 iterations, E = -1.5\n")
    assert failed["converged"] is None and failed["energy"] == -1.5


@pytest.mark.skipif(not DLL.exists() or not WATER.exists(), reason=f"no DLL at {DLL} or no {WATER}")
@pytest.mark.parametrize("method, basis", [(m, "def2-svp") for _, m in SRC.DUSK_METHODS] +
                         [("pbe0", b) for _, b in SRC.DUSK_BASES if b != "def2-svp"])
def test_every_offered_method_and_basis_runs(method, basis, tmp_path):
    """Each entry of the lists, on water: converges, writes the wavefunction, and a sane energy (def2-SVPD gave
    -73.3 Eh here, which is why it is not offered)."""
    shutil.copy(WATER, tmp_path / "mol.xyz")
    s = stage(tmp_path, method=method, basis=basis)
    SRC.write_stage(s)
    r = run_worker(tmp_path, [*s["argv"], "-out", "NoSpherA2.log"])
    assert r.returncode == 0, r.stdout + r.stderr + (tmp_path / "NoSpherA2.log").read_text(errors="replace")[-1500:]
    assert s["wfn"].stat().st_size > 1000
    scf = parse_scf(read_log(tmp_path / "NoSpherA2_OCC.log"))
    assert scf["converged"] and scf["toml"] == s["path"].name
    assert -77 < scf["energy"] < -75, scf["energy"]  # water: -76.0 to -76.4 Eh, -75.2 with STO-3G


@pytest.mark.skipif(not DLL.exists() or not WATER.exists(), reason=f"no DLL at {DLL} or no {WATER}")
def test_every_offered_solvent_lowers_the_energy_with_its_polarity(tmp_path):
    from nosgui import dusk
    shutil.copy(WATER, tmp_path / "mol.xyz")
    e = {}
    for _, solvent in SRC.DUSK_SOLVENTS:
        s = stage(tmp_path, method="hf", solvent=solvent)
        SRC.write_stage(s)
        r = run_worker(tmp_path, [*s["argv"], "-out", "NoSpherA2.log"])
        assert r.returncode == 0 and s["wfn"].is_file(), (solvent, r.stdout + r.stderr)
        e[solvent] = parse_scf(read_log(tmp_path / "NoSpherA2_OCC.log"))["energy"]
    eps = {"none": 1, **dict(dusk.SOLVENTS)}
    assert sorted(e, key=e.get) == sorted(e, key=eps.get, reverse=True)
    assert 0.005 < e["none"] - e["water"] < 0.02  # about 7 kcal/mol for water in water
