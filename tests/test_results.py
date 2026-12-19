import math, os, shutil, time
from pathlib import Path
import pytest
from test_worker import DLL, REPO, run_worker
from nosgui.results import (bond_elements, classify, classify_outputs, error_summary, parse_basins, parse_critical_points,
                            parse_dipoles, parse_eqc, parse_npa, parse_pair_energy, parse_progress, parse_rgbi,
                            read_bond_profile, read_face_values, read_fingerprint, read_fractal, read_interaction_energies,
                            read_nbo, read_partition_log, read_polarizabilities, read_xyzq, tensor, tsc_summary)

DATA = Path(__file__).parent / "data"
IDS = ["06a5b42400ef8df80008000000fe37df", "078255b0012fad6d00060000025e3fbc", "0728f5c3021bda5100010000036a7efa",
       "086bb98c0158adac00010000021f8a09", "06eaed14feed09180006000001bf23cd", "075e9e1bfdb020c500010000010f5c29",
       "0636e2ebfe6c8b440001000002581062"]
LABELS = ["O1", "C2", "H2a", "H2b", "C3", "H3a", "H3b"]


def text(name):
    return (DATA / name).read_text(errors="replace")


@pytest.mark.parametrize("name,scatterers,reflections,title", [
    ("ids.tsc", IDS, 69, "epoxide"), ("ids.tscb", IDS, 33, ""),
    ("labels.tsc", LABELS, 56, "table"), ("labels.tscb", LABELS, 56, "")])
def test_tsc_summary(name, scatterers, reflections, title):
    assert tsc_summary(DATA / name) == {"scatterers": scatterers, "reflections": reflections, "title": title}


def test_read_nbo():
    d = read_nbo(DATA / "epoxide.native.nbo.json")
    assert [len(d[k]) for k in ("npa", "nbos", "e2")] == [7, 62, 29] and d["nrt"]["present"] is False
    assert d["npa"][0]["element"] == "O" and d["npa"][0]["charge"] == pytest.approx(-0.560974768)
    assert d["e2"][0]["donor"] == "LP ( 1) O 1" and d["e2"][0]["energy_kcal"] == pytest.approx(1.610872385)
    nrt = read_nbo(DATA / "ozone.nbo.json")["nrt"]
    assert nrt["present"] and nrt["weights"][0]["weight_percent"] == pytest.approx(25.03)


def test_fingerprint_and_face_values():
    di, de = read_fingerprint(DATA / "Hirshfeld_surface.dat")
    assert len(di) == len(de) == 40 and (di[0], de[0]) == (1.75279, 2.1279)
    v = read_face_values(DATA / "Hirshfeld_surface.dat")
    assert list(v) == ["d_i", "d_e", "d_norm", "shape_index", "curvedness"] and v["curvedness"][1] == 0.369104
    nci = read_face_values(DATA / "unit_surrounding_nci.dat")
    assert list(nci) == ["signed_rho"] and len(nci["signed_rho"]) == 20 and nci["signed_rho"][0] == 3.263109e-03


def test_utf8_and_latin1_files_are_read(tmp_path):
    for enc in ("utf-8", "latin-1"):
        p = tmp_path / f"{enc}.nbo.json"
        p.write_text('{"npa": [{"element": "O", "note": "Łódź Ábel"}]}' if enc == "utf-8" else '{"npa": [{"note": "Ábel"}]}',
                     encoding=enc)
        assert read_nbo(p)["npa"][0]["note"].endswith("Ábel")
        q = tmp_path / f"{enc}.dat"
        q.write_text("# d_i d_e Ábel\n1 2 3\n", encoding=enc)
        assert list(read_face_values(q)) == ["d_i", "d_e", "Ábel"]


@pytest.mark.parametrize("cut", [0, 3, 10, 40])
def test_a_cut_tscb_is_a_value_error(cut, tmp_path):
    p = tmp_path / "cut.tscb"
    p.write_bytes((DATA / "ids.tscb").read_bytes()[:cut])
    with pytest.raises(ValueError, match="not a complete .tscb"):
        tsc_summary(p)


@pytest.mark.parametrize("content", ["", "1.0 2.0", "# d_i d_e x\n1 2\n", "# a b\n1 2\n", "# d_i d_e\n"])
def test_broken_surface_tables_are_value_errors(content, tmp_path):
    p = tmp_path / "Hirshfeld_surface.dat"
    p.write_text(content)
    with pytest.raises(ValueError):
        read_fingerprint(p)


def test_nbo_json_that_is_not_an_object_is_a_value_error(tmp_path):
    (tmp_path / "x.nbo.json").write_text("[1, 2]")
    with pytest.raises(ValueError):
        read_nbo(tmp_path / "x.nbo.json")


def test_parse_progress_survives_bars_without_width():
    assert parse_progress("[x]\n[##") is None and parse_progress("[]\n[##") is None


def test_logs_cut_mid_table_give_the_complete_rows():
    full = text("eli_analysis.log")
    rows = parse_basins(full)
    for n in range(0, len(full), max(1, len(full) // 400)):
        b, cps = parse_basins(full[:n]), parse_critical_points(full[:n])
        assert len(b["qtaim"]) <= len(rows["qtaim"]) and len(b["eli"]) <= len(rows["eli"]) and isinstance(cps, list)


def test_a_200_mb_log_is_read_from_its_tail_only(tmp_path):
    """The tables and the error sit at the end; only the last LOG_TAIL bytes are read and parsed.
    (Bounded size, not wall time, is asserted; the time is printed: ~0.1 s here, 16 s before.)"""
    from nosgui.results import LOG_TAIL, read_log
    real = (DATA / "eli_analysis.log").read_bytes()
    p = tmp_path / "big.log"
    with open(p, "wb") as f:
        f.write(b"[ Calculating ]\n[" + b"=" * 50 + b"] 100%\n" + b"x" * 1000 + b"\n")
        f.seek(200 << 20)  # sparse filler
        f.write(b"\n" + real)
    t = time.perf_counter()
    log = read_log(p)
    cps, basins, err = parse_critical_points(log), parse_basins(log), error_summary(log)
    print(f"200 MB log: {time.perf_counter() - t:.2f} s")
    full = text("eli_analysis.log")
    assert len(log.encode()) <= LOG_TAIL and log == full
    assert cps == parse_critical_points(full) and basins == parse_basins(full) and err is None
    assert read_log(DATA / "topology.log") == text("topology.log")


def test_parse_progress():
    # a live tail of -promol_nci: the rho bar finished, the RDG bar at 31 of 51 characters
    assert parse_progress(text("progress_half.txt")) == ("Calculating promolecular RDG", 0.6)
    assert parse_progress("[   Calculating Rho   ]\n[" + "=" * 21) == ("Calculating Rho", 1.0)
    assert parse_progress("[   Calculating Rho   ]\r\n[=") == ("Calculating Rho", 0.0)
    assert parse_progress(text("progress_done.txt")) is None  # every bar ended with "] 100%"
    assert parse_progress(text("topology.log")) is None


def test_error_summary():
    assert error_summary(text("error_missing_wfn.log")) == "-wfn: wavefunction does not exist: missing.gbw"
    assert error_summary(text("error_needs_values.log")) == "Option -resolution needs more values than were given after it"
    assert error_summary(text("error_unknown_option.log")).startswith(
        "Unknown option -eli_bogus: it names no ELI-D option this build has.")
    assert error_summary(text("error_cif.log")) == "0 asym atoms is imposible! something is wrong with reading the CIF!"
    assert error_summary(text("topology.log")) is None and error_summary(text("eli_analysis.log")) is None


def test_critical_points_from_topology():
    cps = parse_critical_points(text("topology.log"))
    assert [c["kind"] for c in cps].count("nuclear") == 7 and [c["kind"] for c in cps].count("bond") == 7
    assert cps[0] == {"kind": "nuclear", "xyz": [0.74636, 13.18959, 1.51765], "rho": 279.39, "laplacian": -1.1652e6,
                      "atoms": [0], "near": 0, "d_near": 0.0}
    assert cps[2]["atoms"] == [2] and cps[2]["d_near"] == 0.0665  # an H maximum slightly off its nucleus
    assert cps[7]["kind"] == "bond" and cps[7]["rho"] == 0.24624 and cps[7]["atoms"] == [] and cps[7]["near"] == 1
    assert cps[-1]["kind"] == "ring" and cps[-1]["laplacian"] == 0.26899


def test_critical_points_from_eli_analysis():
    cps = parse_critical_points(text("eli_analysis.log"))
    assert len(cps) == 15 and cps[0]["atoms"] == [0] and cps[0]["rho"] == 279.3882
    assert cps[7] == {"kind": "bond", "xyz": [-2.3874, 14.2986, 2.0034], "rho": 0.3697, "laplacian": -1.8229,
                      "atoms": [5, 4]}
    assert cps[-1]["kind"] == "ring" and cps[-1]["atoms"] == []


def test_basins():
    b = parse_basins(text("eli_analysis.log"))
    assert [r["label"] for r in b["qtaim"]] == ["O0", "C1", "H2", "H3", "C4", "H5", "H6"]
    assert b["qtaim"][0] == {"index": 1, "label": "O0", "electrons": 8.882, "charge": -0.882, "volume": 175.6639,
                             "maximum": 279.3881, "x": 0.746, "y": 13.19, "z": 1.518, "li": 7.7962, "di": 1.0858}
    assert len(b["eli"]) == 12 and b["eli"][8]["label"] == "O0 LP(1)" and b["eli"][8]["electrons"] == 2.6883
    assert "charge" not in b["eli"][0] and b["eli"][-1]["volume"] == 7.1284


def test_basins_ignore_the_spin_resolved_tables():
    b = parse_basins(text("eli_spin.log"))
    assert len(b["qtaim"]) == 5 and b["qtaim"][4]["li"] == 2.4801
    assert len(b["eli"]) == 8 and b["eli"][0] == {"index": 1, "label": "Li4 core", "electrons": 2.0219,
                                                  "volume": 16.7635, "maximum": 43.7858, "x": -10.574, "y": 13.777,
                                                  "z": 2.315}


def test_classify_outputs(tmp_path):
    names = {
        "epoxide_rho.cube": ("cube", "Electron density"), "epoxide_lap.cubeb": ("cube", "Laplacian"),
        "epoxide_eli.cube": ("cube", "ELI-D"), "epoxide_esp.cube": ("cube", "ESP"),
        "epoxide_def.cube": ("cube", "Deformation density"), "epoxide_MO_5.cube": ("cube", "MO 5"),
        "epoxide_HDEF_0.cube": ("cube", "Deformation density of atom 1"),
        "unit_surrounding_signed_rho.cube": ("cube", "sign(λ2)ρ"),
        "unit_surrounding_rdg.cube": ("cube", "Reduced density gradient"),
        "epoxide_61_diff.cube": ("cube", "Density difference"),
        "Hirshfeld_surface_norm.obj": ("surface", "Hirshfeld surface (d_norm)"),
        "Hirshfeld_surface_i.obj": ("surface", "Hirshfeld surface (d_i)"),
        "epoxide_rho_esp.obj": ("surface", "ESP on the density surface"),
        "epoxide_rho_esp_shape.obj": ("surface", "Density surface (no colours)"),
        "unit_surrounding_nci.obj": ("surface", "NCI surface"),
        "experimental.tsc": ("tsc", "Form factors"), "experimental.tscb": ("tsc", "Form factors (binary)"),
        "epoxide.native.nbo.json": ("nbo", "NBO analysis"), "Hirshfeld_surface.dat": ("fingerprint", "Fingerprint plot"),
        "unit_surrounding_nci.dat": ("table", "NCI surface values"),
        "epoxide.gbw_bond_path_1_2.dat": ("bond_profile", "Bond path, atoms 2-3"),
        "epoxide.gbw_bondwise_laplacian_0_4.dat": ("bond_profile", "Laplacian along the bond, atoms 1-5"),
        "epoxide.xyzq": ("charges", "Atomic charges, dipoles and quadrupoles"),
        "epoxide.partition_log": ("charges", "Atomic charges of five partitions"),
        "nh3bh3.rgbi_log": ("bond_indices", "Bond indices (Roby-Gould)"), "ethane.eqc_log": ("eqc", "Bond energy split (EQC)"),
        "interaction_energies.txt": ("interaction", "Interaction energies of the crystal's pairs"),
        "polarizabilities.dat": ("polarizability", "Atomic polarisabilities"),
        "sucrose_diff.cube_fractal_plot": ("fractal", "Fractal dimension plot"),
        "converted.wfx": ("wavefunction", "Wavefunction (wfx)"), "job.log": ("log", "Log"),
        "epoxide.eli_log": ("log", "ELI-D report"), "Hirshfeld_surface_e.mtl": ("other", "Hirshfeld_surface_e.mtl"),
    }
    for n in names:
        (tmp_path / n).touch()
    old = tmp_path / "epoxide.gbw"
    old.touch()
    os.utime(old, (1000, 1000))
    since = time.time() - 60
    got = classify_outputs([tmp_path, tmp_path], since)
    assert {o["path"].name: (o["kind"], o["label"]) for o in got} == names  # the old input is left out, no duplicates
    assert len(got) == len(names)


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_fresh_logs_still_parse(tmp_path):
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    since = time.time() - 1
    r = run_worker(tmp_path, ["-topology", "epoxide.gbw", "-out", "topology.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr
    r = run_worker(tmp_path, ["-eli_analysis", "epoxide.gbw", "-no_spin_eli", "-out", "eli.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr
    topo = parse_critical_points((tmp_path / "topology.log").read_text())
    assert [c["kind"] for c in topo] == ["nuclear"] * 7 + ["bond"] * 7 + ["ring"]
    log = (tmp_path / "eli.log").read_text()
    assert sum(c["kind"] == "bond" and len(c["atoms"]) == 2 for c in parse_critical_points(log)) == 7
    b = parse_basins(log)
    assert len(b["qtaim"]) == 7 and sum(r["electrons"] for r in b["qtaim"]) == pytest.approx(24, abs=0.05)
    assert all(not math.isnan(r["di"]) for r in b["qtaim"]) and len(b["eli"]) >= 7
    assert error_summary(log) is None
    kinds = {o["path"].name: o["kind"] for o in classify_outputs([tmp_path], since)}
    assert kinds["eli.log"] == kinds["epoxide.eli_log"] == "log"


def test_classify_is_public():
    from nosgui import results
    assert results.classify("x/epoxide_rho.cube") == {"kind": "cube", "path": Path("x/epoxide_rho.cube"),
                                                      "label": results.classify("epoxide_rho.cube")["label"]}
    assert results.classify("a.nbo.json")["kind"] == "nbo" and results.classify("notes.txt") is None


def test_npa_from_the_log():
    # samples: `-wfn epoxide.gbw -npa` (charges example) and `-npa -npa_summary` on tests/ch3_occ/ch3.owf.fchk
    assert "  O1       -0.56097   1.99997   6.54988   0.01113   8.56097" in text("npa.log")
    rows = parse_npa(text("npa.log"))
    assert len(rows) == 7 and rows[0] == {"atom": 1, "element": "O", "charge": -0.56097, "core": 1.99997,
                                          "valence": 6.54988, "rydberg": 0.01113, "total": 8.56097}
    assert sum(r["charge"] for r in rows) == pytest.approx(0, abs=1e-4) and "spin_density" not in rows[0]
    assert "  C1       -0.48709    -1.08348" in text("npa_spin.log")
    spin = parse_npa(text("npa_spin.log"))
    assert [r["atom"] for r in spin] == [1, 2, 3, 4] and spin[0]["spin_density"] == -1.08348 and spin[0]["charge"] == -0.48709
    assert parse_npa(text("topology.log")) == []


def test_xyzq_and_partition_charges():
    assert "O1            0.394963      6.979622      0.803098   -0.364593   -0.027864" in text("epoxide.xyzq")
    d = read_xyzq(DATA / "epoxide.xyzq")
    o = d["atoms"][0]
    assert d["scheme"] == "MBIS" and len(d["atoms"]) == 7 and d["debye"] == 2.125962
    assert (o["label"], o["atom"], o["xyz"], o["charge"]) == ("O1", 1, [0.394963, 6.979622, 0.803098], -0.364593)
    assert o["dipole"] == [-0.027864, 0.025912, 0.038531] and o["quadrupole"][-1] == 0.086354
    assert sum(a["charge"] for a in d["atoms"]) == pytest.approx(0.0011, abs=1e-4)  # as the e2e check found
    assert "        O0    -0.058    -0.199    -1.020    -0.365    -0.414" in text("epoxide.partition_log")
    p = read_partition_log(text("epoxide.partition_log"))
    assert p["schemes"] == ["Becke", "Hirshfeld", "TFVC", "MBIS", "EMBIS"] and len(p["atoms"]) == 7
    assert p["atoms"][0] == {"label": "O1", "element": "O", "atom": 1, "Becke": -0.058, "Hirshfeld": -0.199,
                             "TFVC": -1.02, "MBIS": -0.365, "EMBIS": -0.414}  # counted from 1, like the other tables
    assert p["electrons"]["Becke"] == 24.000371
    with pytest.raises(ValueError, match="not a complete .xyzq"):
        read_xyzq(DATA / "npa.log")
    with pytest.raises(ValueError, match="No table of charges"):
        read_partition_log(text("npa.log"))


def test_rgbi():
    # `-rgbi -rgbi_groups 0,4,5,7 1,2,3,6 -rgbi_basis nao -rgbi_theta -rgbi_EVs` on nh3bh3.gbw (the rgbi example)
    assert "   0 -   1    N -  B   9.296   8.244  16.336   1.204   1.016   0.612   1.186  73.412  65.511" in text("nh3bh3.rgbi_log")
    d = parse_rgbi(text("nh3bh3.rgbi_log"))
    assert len(d["pairs"]) == 7 and d["pairs"][0] == {"a": 0, "b": 1, "elements": "N-B", "n_a": 9.296, "n_b": 8.244,
                                                      "n_ab": 16.336, "s_ab": 1.204, "covalent": 1.016, "ionic": 0.612,
                                                      "total": 1.186, "pyth": 73.412, "arak": 65.511}
    assert d["pairs"][4]["ionic"] == -0.011  # a negative index read through the theta and eigenvalue reports
    assert d["groups"] == {"G0": {"atoms": [0, 4, 5, 7], "formula": "NH3"}, "G1": {"atoms": [1, 2, 3, 6], "formula": "BH3"}}
    g = d["group_pairs"][0]
    assert (g["a"], g["b"], g["covalent"], g["ionic"], g["total"], g["pyth"]) == ("G0", "G1", 1.140, 1.121, 1.599, 50.804)
    assert d["electrons"] == 18.0 and d["accounted"] == 99.7649
    with pytest.raises(ValueError, match="No bond index table"):
        parse_rgbi(text("npa.log"))


def test_eqc():
    # the eqc example (tests.toml case eqc_ethane): -eqc ethane.gbw -eqc_frag 0,2-4 0 2 1,5-7 0 2
    log = text("ethane.eqc_log")
    assert "  Delta E               -3.694453" in log and "  Covalency (%)         59.479440" in log
    d = parse_eqc(log)
    assert [w["name"] for w in d["wavefunctions"]] == ["parent", "fragment 1", "fragment 2"]
    assert d["wavefunctions"][1] == {"name": "fragment 1", "n": 9, "E": -1075.383066, "nX": -732.470244,
                                     "Vnn": 261.375641, "Eee": 604.288463, "iter": 16,
                                     "source": "occ HF, seeded from the parent"}
    t = d["terms"]
    assert (t["dE"], t["dnX"], t["dV"], t["covalency"], t["ionicity"], t["Q"]) == (
        -3.694453, -2.19744, -1.497013, 59.47944, 40.52056, 0.189589)
    assert t["dnX"] + t["dV"] == pytest.approx(t["dE"], abs=1e-6) and len(t) == 12
    assert d["title"].startswith("EQC analysis, Mode 1: ethane.gbw")
    good = parse_eqc((REPO / "tests/eqc_water_fg/eqc_water_fg.good").read_text()) if REPO.exists() else None
    assert good is None or good["terms"]["covalency"] == 6.807593 and good["wavefunctions"][2]["n"] == 1
    with pytest.raises(ValueError, match="No EQC energy terms"):
        parse_eqc(text("npa.log"))


def test_interaction_energies():
    # the interaction_energy example (crystal.job, epoxide crystal, lattice 12)
    raw = text("interaction_energies.txt")
    assert "0 0 -x,-y+2,-z 0 2 0 3.7108 -0.2461 7.5357 1.6233 0.2461 9.2643 -1.6233 -12.171 -2.406 -7.050 16.934 -12.620 -17.313" in raw
    d = read_interaction_energies(DATA / "interaction_energies.txt")
    p = d["pairs"][0]
    assert len(d["pairs"]) == 9 and d["energies"] == ["E_elst", "E_pol", "E_disp", "E_rep", "E_xc", "E_total"]
    assert (p["symop"], p["n"], p["R"], p["a"], p["b"], p["E_total"]) == (
        "-x,-y+2,-z", [0, 2, 0], 3.7108, [-0.2461, 7.5357, 1.6233], [0.2461, 9.2643, -1.6233], -17.313)
    assert sum(p[k] for k in d["energies"][:-1]) == pytest.approx(p["E_total"], abs=2e-3)
    assert "# lattice 12.000 72 -17.883 -6.193 -25.790 40.862 -34.560 -43.564 -43.564" in raw
    assert d["lattice"] == {"R": 12.0, "pairs": 72, "E_elst": -17.883, "E_pol": -6.193, "E_disp": -25.79,
                            "E_rep": 40.862, "E_xc": -34.56, "E_total": -43.564, "E_total+dE_dip": -43.564}
    with pytest.raises(ValueError, match="no pair energies"):
        read_interaction_energies(DATA / "npa.log")


def test_pair_energy_from_the_log():
    # -interaction_energy epoxide.gbw epoxide.npy epoxide_b.xyz epoxide.npy (the example's pair mode; GridManager lines cut)
    log = text("pair_energy.log")
    assert "  total                 -0.001793 Eh     -1.1251 kcal/mol" in log
    d = parse_pair_energy(log)
    terms = dict(d["terms"])
    assert len(terms) == 13 and terms["total"] == -0.001793 and terms["electrostatic"] == -0.000607
    assert terms["total"] * 2625.4996 == pytest.approx(-4.706, abs=2e-3)  # the crystal table's x-1,y,z pair
    m = d["atom_pairs"]
    assert m["a"] == m["b"] == ["O", "C", "H", "H", "C", "H", "H"] and m["values"][0][:2] == [54.082, 28.144]
    assert parse_pair_energy(text("npa.log")) == {}


def test_polarizabilities():
    # the polarizability example (acetylene, fields of 0.005 a.u.)
    d = read_polarizabilities(DATA / "polarizabilities.dat")
    assert len(d) == 40 and {(r["scheme"], r["boundary"]) for r in d} >= {("Becke", "frozen"), ("MBIS", "moving")}
    c1 = d[0]
    assert (c1["scheme"], c1["atom"], c1["label"], c1["Q"]) == ("Becke", 1, "C1", -0.122877388)
    assert c1["a"][2] == 12.1190166 and c1["p"][2] + c1["c"][2] == pytest.approx(c1["a"][2])  # α = α_p + α_c
    t = tensor(c1["a"])
    assert t[0, 1] == t[1, 0] == c1["a"][3] and t[2, 2] == 12.1190166
    becke = [r for r in d if r["scheme"] == "Becke" and r["boundary"] == "frozen"]
    assert sum(tensor(r["a"]).trace() / 3 for r in becke) == pytest.approx(20.9119, abs=1e-3)  # log: "sum ... 20.9119"
    with pytest.raises(ValueError, match="not a polarisability table"):
        read_polarizabilities(DATA / "npa.log")


def test_dipoles_from_the_log():
    assert "  0 (O) |   9.095873e-02,  -6.979635e-02,  -1.453471e-01" in text("dipoles.log")
    d = parse_dipoles(text("dipoles.log"))
    assert len(d) == 7 and d[0] == {"atom": 1, "element": "O", "dipole": [0.09095873, -0.06979635, -0.1453471]}
    assert d[6]["element"] == "H" and parse_dipoles(text("npa.log")) == []


def test_bond_profiles():
    # -laplacian_bonds epoxide.gbw (properties example) and a bond path of the fba example
    b = read_bond_profile(DATA / "bonds/epoxide.gbw_bondwise_laplacian_0_1.dat")
    assert b["atoms"] == (0, 1) and len(b["s"]) == 1001 and b["rho"] is None and b["bcp"] is None
    assert (b["s"][-1], b["laplacian"][0], b["laplacian"][-1]) == (2.708802, -1.165249e+06, -2.553539e+05)
    assert bond_elements(text("bonds/NoSpherA2.log")) == {0: 8, 1: 6, 2: 1, 3: 1, 4: 6, 5: 1, 6: 1}
    p = read_bond_profile(DATA / "epoxide.gbw_bond_path_0_1.dat")
    assert p["bcp"] == 171 and len(p["s"]) == 272 and p["rho"][0] == 279.3881 and p["laplacian"][1] == -5.965347e+05
    with pytest.raises(ValueError, match="not a bond profile"):
        read_bond_profile(DATA / "npa.log")


def test_fractal():
    # -fractal sucrose_diff.cube (cube_tools example); first line: steps, map min and max, e_gross, e_net
    assert text("sucrose_diff.cube_fractal_plot").startswith(
        "      35 -1.65305000e-01  1.26519000e-01  9.80727348e+00 -1.10699148e-01")
    f = read_fractal(DATA / "sucrose_diff.cube_fractal_plot")
    assert (f["rho_min"], f["rho_max"], f["e_gross"], f["e_net"]) == (-0.165305, 0.126519, 9.80727348, -0.110699148)
    assert len(f["rho"]) == 35 and f["rho"][0] == -0.19 and f["df"][3] == 0.678274776
    assert f["df"].max() == pytest.approx(2.658, abs=1e-3) and f["rho"][f["df"].argmax()] == pytest.approx(0, abs=1e-9)
    with pytest.raises(ValueError, match="not a fractal"):
        read_fractal(DATA / "npa.log")


def test_fba_outputs_classify_to_their_views():
    names = ["NoSpherA2.log", "NoSpherA2_MBIS.log", "epoxide.eli_log", "epoxide.qtaim_log", "epoxide.nbo_log",
             "epoxide.native.nbo.json", "epoxide.partition_log", "epoxide.rgbi_log", "epoxide.gbw_bond_path_0_1.dat",
             "epoxide.gbw_bondwise_laplacian_4_6.dat", "epoxide.gbw", "epoxide.cif"]
    kinds = [(classify(n) or {}).get("kind") for n in names]
    assert kinds == ["log", "log", "log", "log", "log", "nbo", "charges", "bond_indices", "bond_profile", "bond_profile",
                     None, None]
