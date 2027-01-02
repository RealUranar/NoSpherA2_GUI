import json, math, os, re, shutil, time
from pathlib import Path
import pytest
from test_worker import DLL, REPO, run_worker
from nosgui.results import (_tables, basins_for, bond_elements, classify, classify_outputs, critical_points_for, error_summary,
                            json_labels, parse_basins, parse_critical_points, parse_dipoles, parse_eqc, parse_fields,
                            parse_force_constants, parse_ibo, parse_igmh, parse_npa, parse_pair_energy, parse_pio, parse_progress,
                            parse_rgbi, parse_rings, read_basins_json, read_bond_profile,
                            read_face_values, read_fingerprint, read_fractal, read_interaction_energies, read_nbo,
                            read_partition_log, read_polarizabilities, read_topology_json, read_xyzq, tensor, tsc_summary)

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


def test_error_summary_of_an_error_line_is_the_sentence_not_the_banner():
    out = ("  _   _       ____\n NoSpherA2 banner\nThis Executable was built on: Dec 22 2026\n"
           "ERROR: -cif/-hkl (scattering factor table) was asked for, but no wavefunction was given.\n"
           "       Name one with -wfn <file.gbw|.wfx|.fchk|.molden|.wfn> or with -occ;\n")
    assert error_summary(out) == ("-cif/-hkl (scattering factor table) was asked for, but no wavefunction was given. "
                                  "Name one with -wfn <file.gbw|.wfx|.fchk|.molden|.wfn> or with -occ;")
    assert error_summary("banner only\n") is None


def test_error_summary():
    assert error_summary(text("error_missing_wfn.log")) == "-wfn: wavefunction does not exist: missing.gbw"
    assert error_summary(text("error_needs_values.log")) == "Option -resolution needs more values than were given after it"
    assert error_summary(text("error_unknown_option.log")).startswith(
        "Unknown option -eli_bogus: it names no ELI-D option this build has.")
    assert error_summary(text("error_cif.log")) == "0 asym atoms is imposible! something is wrong with reading the CIF!"
    assert error_summary(text("topology.log")) is None and error_summary(text("eli_analysis.log")) is None
    console = ("Error in auto __cdecl WFN::read_gbw(const std::filesystem::path &, std::ostream &) const at: "
               "D:\\a\\Src\\core\\wfn\\wfn_io.cpp line: 1046 geometry section points to byte 80 of a 700 byte file\n")
    assert error_summary(console) == "geometry section points to byte 80 of a 700 byte file"  # the worker's stdout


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
        "epoxide.pio_log": ("pio", "Principal interacting orbitals (PIO)"), "epoxide.igmh_log": ("igmh", "Contacts between two fragments (IGMH)"),
        "epoxide_PIO_2_A.cube": ("cube", "PIO 2, fragment A"), "epoxide_PIO_1_beta_B.cube": ("cube", "PIO 1 (beta), fragment B"),
        "epoxide_NOCV_3.cube": ("cube", "NOCV pair 3"), "epoxide_NOCV_alpha_1.cube": ("cube", "NOCV pair 1 (alpha)"),
        "epoxide_IGMH_inter.cube": ("cube", "IGMH: δg between the fragments"), "epoxide_IGMH_signed_rho.cube": ("cube", "IGMH: sign(λ2)ρ"),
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


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("flag", ["-topology", "-qtaim"])
def test_both_analyses_hand_over_the_bond_paths(tmp_path, flag):
    (tmp_path / "in put").mkdir()
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path / "in put")
    r = run_worker(tmp_path, [flag, str(tmp_path / "in put/epoxide.gbw"), *(["0.2", "2.0"] if flag == "-qtaim" else []), "-out", "NoSpherA2.log"])
    assert r.returncode == 0, r.stdout + r.stderr
    written = tmp_path / "in put/epoxide.topology.json"
    if not written.exists() or '"path"' not in written.read_text():
        pytest.skip("this NoSpherA2 does not write bond paths yet")
    outputs = classify_outputs([tmp_path, tmp_path / "in put"], 0)
    assert sum(o["kind"] == "critical_points" for o in outputs) == 1
    cps, src = critical_points_for(outputs)
    bonds = [c for c in cps if c["kind"] == "bond"]
    assert src == written and len(bonds) == 7 and all(len(c["bond_path"]["points"]) > 10 for c in bonds)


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


def test_ibo_list_from_the_log():
    # sample: `-wfn epoxide.gbw -ibo_cube C2:C5 -resolution 0.5` (ibo example), banner cut off
    assert "   10    -0.53345   C5    0.50073 [0.52389]   C2    0.49584 [0.51316]" in text("ibo_cube.log")
    d = parse_ibo(text("ibo_cube.log"))
    assert [c["label"] for c in d["charges"]] == ["O1", "C2", "H3", "H4", "C5", "H6", "H7"]
    assert d["charges"][0] == {"atom": 1, "element": "O", "label": "O1", "charge": -0.40698}
    assert [o["ibo"] for o in d["orbitals"]] == list(range(1, 13))
    assert [o["kind"] for o in d["orbitals"]] == ["core"] * 3 + ["lone pair"] * 2 + ["bond"] * 7
    b = d["orbitals"][9]
    assert b["energy"] == -0.53345 and b["_atoms"] == [4, 1]
    assert b["atoms"][0] == {"label": "C5", "atom": 5, "share": 0.50073, "mulliken": 0.52389}
    assert d["drawn"] == [10]
    assert parse_ibo(text("npa.log")) == {"charges": [], "orbitals": [], "drawn": []}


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
    assert p["electrons"]["Becke"] == 24.000371 and p["electrons"]["TFVC"] == 23.99751  # the log spells it TVFC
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
    assert "  Delta E               -3.694453" in log and "  Covalency (%)         59.479403" in log
    d = parse_eqc(log)
    assert [w["name"] for w in d["wavefunctions"]] == ["parent", "fragment 1", "fragment 2"]
    assert d["wavefunctions"][1] == {"name": "fragment 1", "n": 9, "E": -1075.383066, "nX": -732.470244,
                                     "Vnn": 261.375641, "Eee": 604.288463, "iter": 15,
                                     "source": "DUSK HF, seeded from the parent"}
    t = d["terms"]
    assert (t["dE"], t["dnX"], t["dV"], t["covalency"], t["ionicity"], t["Q"]) == (
        -3.694453, -2.197439, -1.497015, 59.479403, 40.520597, 0.189588)
    assert t["dnX"] + t["dV"] == pytest.approx(t["dE"], abs=1.5e-6) and len(t) == 12  # three values rounded to 1e-6
    assert d["title"].startswith("EQC analysis, Mode 1: ethane.gbw")
    if REPO.exists():  # NoSpherA2's own reference: its last digits change with the integrals, so they are read from it
        ref = (REPO / "tests/eqc_water_fg/eqc_water_fg.good").read_text()
        good = parse_eqc(ref)
        said = next(l for l in ref.splitlines() if "Covalency (%)" in l).split()[-1]
        assert good["terms"]["covalency"] == float(said) == pytest.approx(6.81, abs=0.01) and good["wavefunctions"][2]["n"] == 1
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
    d = parse_dipoles(text("dipoles.log"))  # electrons counted as positive there: turned round, as .xyzq has it
    assert len(d) == 7 and d[0] == {"atom": 1, "element": "O", "dipole": [-0.09095873, 0.06979635, 0.1453471]}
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


# Results JSON of the patched NoSpherA2 (docs/nosphera2-patches/results-json). tests/data/json holds the log and the JSON
# of one run each (patched library, -no_date): -topology and -eli_analysis -no_spin_eli on tests/epoxide_gbw/epoxide.gbw,
# -eli_analysis on tests/RGBI_groups/nh3li.gbw (open shell: the spin-resolved tables).
SAMPLES = Path(__file__).parents[1] / "docs/nosphera2-patches/samples"
PAIR = DATA / "json"


def test_topology_json():
    cps = read_topology_json(SAMPLES / "epoxide.topology.json")
    assert [c["kind"] for c in cps] == ["nuclear"] * 7 + ["bond"] * 7 + ["ring"]
    assert cps[0]["atoms"] == [0] and cps[0]["non_nuclear"] is False and cps[0]["rho"] == pytest.approx(279.38819136)
    b = cps[7]
    assert b["atoms"] == [] and "bond_path" not in b and b["nearest_atoms"] == [1, 0] and b["near"] == 1
    assert b["ellipticity"] == pytest.approx(0.65744402) and b["hessian"][2] == pytest.approx(0.44714330)
    assert b["d_near"] == pytest.approx(1.01095592) and b["xyz"][1] == pytest.approx(14.26374722)
    assert cps[14]["kind"] == "ring" and cps[14]["laplacian"] == pytest.approx(0.26898622) and cps[14]["atoms"] == []
    assert json_labels(SAMPLES / "epoxide.topology.json")[4] == "C5"


def test_basins_json():
    b = read_basins_json(SAMPLES / "epoxide.basins.json")
    q = b["qtaim"][0]
    assert (q["index"], q["label"], q["atom"], q["non_nuclear"]) == (1, "O0", 0, False)
    assert q["electrons"] == pytest.approx(8.88197455) and q["charge"] == pytest.approx(-0.88197455)
    assert q["li"] == pytest.approx(7.79619759) and math.isnan(q["di"]) and q["maximum"] == pytest.approx(279.38810039)
    pairs = b["delocalisation"]["pairs"]
    assert b["delocalisation"]["threshold"] == 0.01 and len(pairs) == 17
    assert pairs[0] == {"a": "O0", "b": "C1", "atoms": [0, 1], "di": pytest.approx(0.94887491)}
    e = b["eli"]
    assert len(e) == 12 and (e[8]["label"], e[8]["type"], e[8]["atoms"]) == ("O0 LP(1)", "lone_pair", [0])
    assert e[7]["atoms"] == [4, 1] and e[7]["maximum"] == pytest.approx(e[7]["maximum"]) and e[0]["volume"] == pytest.approx(0.79725376)
    c = {r["from"]: r for r in e[7]["contributions"]}  # the C4-C1 bond basin
    assert c["C1"]["QTAIM (Raub-Jansen)"] == pytest.approx(0.85075644) and c["BD C1-C4"]["PM-IBO"] == pytest.approx(1.22277793)
    assert c["BD C1-C4"]["NLMO"] == pytest.approx(1.21836380) and "PM-IBO" not in c["C1"]
    assert "eli_spin" not in b and len(read_topology_json(SAMPLES / "epoxide.basins.json")) == 15
    only = read_basins_json(SAMPLES / "epoxide.qtaim.basins.json")
    assert only["eli"] == [] and len(only["qtaim"]) == 7 and len(only["delocalisation"]["pairs"]) == 17
    spin = read_basins_json(PAIR / "nh3li.basins.json")["eli_spin"]
    assert {k: len(v) for k, v in spin.items()} == {"alpha-alpha": 11, "beta-beta": 10, "triplet": 11}
    r = spin["alpha-alpha"][1]
    assert r["label"] == "Li4 LP(1)" and r["n_alpha"] == pytest.approx(0.64576933) and r["spin"] == pytest.approx(0.60162536)


def test_basin_run_points_name_the_traced_bond_path():
    cps = read_topology_json(SAMPLES / "epoxide.basins.json")
    b = cps[7]
    assert b["atoms"] == [4, 5] and b["bond_path"] == {"atoms": [4, 5], "length": pytest.approx(1.80775507),
                                                   "geometric_length": pytest.approx(1.80381310)}
    assert all(c["non_nuclear"] is False and c["atoms"] == [c["near"]] for c in cps if c["kind"] == "nuclear")
    assert sum("bond_path" in c for c in cps) == 7 and "nearest_atoms" not in b


def _same(json_value, log_value, fmt):
    return format(json_value, fmt) == format(log_value, fmt)


def test_json_and_log_of_one_run_agree_to_the_printed_digits():
    """Guards the log fallback (and the patch): every field both carry, at the digits the log prints."""
    topo_log = parse_critical_points(text("json/topology.log"))
    topo = read_topology_json(PAIR / "epoxide.topology.json")
    assert len(topo) == len(topo_log) == 15
    for j, l in zip(topo, topo_log):
        assert (j["kind"], j["atoms"], j["near"]) == (l["kind"], l["atoms"], l["near"])
        assert all(_same(a, b, ".5f") for a, b in zip(j["xyz"], l["xyz"]))
        assert _same(j["rho"], l["rho"], ".4e") and _same(j["laplacian"], l["laplacian"], ".4e")
        assert _same(j["d_near"], l["d_near"], ".4f")
    eli_log = text("json/eli.log")
    cps, cps_log = read_topology_json(PAIR / "epoxide.basins.json"), parse_critical_points(eli_log)
    assert len(cps) == len(cps_log) == 15
    for j, l in zip(cps, cps_log):
        assert j["kind"] == l["kind"] and set(j["atoms"]) == set(l["atoms"])  # the log names a bond "H5-C4", its path C4-H5
        assert all(_same(a, b, ".4f") for a, b in zip(j["xyz"], l["xyz"]))
        assert _same(j["rho"], l["rho"], ".4f") and _same(j["laplacian"], l["laplacian"], ".4f")
    paths = re.findall(r"Bond Path :\s+(\S+)\s+BPL :\s+(\S+)", eli_log)
    assert [(c["bond_path"]["atoms"], f"{c['bond_path']['length']:.4f}") for c in cps if "bond_path" in c] == [
        ([int(n) for n in re.findall(r"\d+", a)], l) for a, l in paths] and len(paths) == 7  # "C4-H5": counted from 0
    for name, log in (("epoxide.basins.json", eli_log), ("nh3li.basins.json", text("json/eli_spin.log"))):
        b, bl = read_basins_json(PAIR / name), parse_basins(log)
        for kind, keys in (("qtaim", ("electrons", "charge", "volume", "maximum", "li")), ("eli", ("electrons", "volume", "maximum"))):
            assert len(b[kind]) == len(bl[kind]) > 0
            for j, l in zip(b[kind], bl[kind]):
                assert (j["index"], j["label"]) == (l["index"], l["label"])
                assert all(_same(j[k], l[k], ".4f") for k in keys), (name, j, l)
                assert all(_same(j[k], l[k], ".3f") for k in "xyz")
        # the δ(A,B) pair table, only in the log's text
        pairs = re.findall(r"^  (\S+)\s+(\S+)\s+(\d+\.\d{4})$", log[log.index("delta(A,B)"):], re.M)
        assert sorted((p["a"], p["b"], f"{p['di']:.4f}") for p in b["delocalisation"]["pairs"]) == sorted(pairs)
        # the spin-resolved tables, which parse_basins leaves out
        spin = {t.split()[1]: rows for t, _, rows in _tables(log.splitlines()) if "-D " in t and "Analysis" in t
                and t.split()[1] != "Analysis"}
        assert set(spin) == set(b.get("eli_spin", {}))
        for k, rows in spin.items():
            assert len(rows) == len(b["eli_spin"][k])
            for j, l in zip(b["eli_spin"][k], rows):
                assert j["label"] == l["label"] and all(_same(j[a], l[c], ".4f") for a, c in (
                    ("electrons", "electrons"), ("n_alpha", "N_alpha"), ("n_beta", "N_beta"), ("spin", "spin"),
                    ("volume", "volume"), ("maximum", "maximum")))


@pytest.mark.parametrize("content,match", [
    ("{", "not a JSON file"), ("[1, 2]", "not a NoSpherA2"), ('{"format": "nosphera2.nbo", "version": 1}', "not a NoSpherA2"),
    ('{"format": "nosphera2.topology"}', "no format version"),
    ('{"format": "nosphera2.topology", "version": 2}', "newer NoSpherA2 \\(format version 2\\); this program reads version 1"),
    ('{"format": "nosphera2.topology", "version": "2.1"}', "newer"),
    ('{"format": "nosphera2.topology", "version": 1, "critical_points": [{"kind": "bond"}]}', "critical point without"),
    ('{"format": "nosphera2.topology", "version": 1, "critical_points": [{"kind": "blob", "xyz": [0,0,0], "rho": 1, '
     '"laplacian": 1}]}', "critical point without")])
def test_bad_topology_json_is_a_value_error(tmp_path, content, match):
    p = tmp_path / "x.topology.json"
    p.write_text(content)
    with pytest.raises(ValueError, match=match):
        read_topology_json(p)


def test_bad_basins_json_is_a_value_error(tmp_path):
    d = json.loads((SAMPLES / "epoxide.basins.json").read_text())
    p = tmp_path / "x.basins.json"
    p.write_text(json.dumps({**d, "version": 1.3}))  # a minor version is read
    assert len(read_basins_json(p)["eli"]) == 12
    d["qtaim"]["basins"][0].pop("electrons")
    p.write_text(json.dumps(d))
    with pytest.raises(ValueError, match="missing or unreadable"):
        read_basins_json(p)
    p.write_text(json.dumps({"format": "nosphera2.topology", "version": 1}))
    with pytest.raises(ValueError, match="not a NoSpherA2 basins result"):
        read_basins_json(p)


def test_json_is_preferred_to_the_log_when_fresh(tmp_path):
    for n in ("eli.log", "epoxide.basins.json", "topology.log", "epoxide.topology.json"):
        shutil.copy(PAIR / n, tmp_path)
    log = tmp_path / "eli.log"
    b, src = basins_for(log)
    assert src == tmp_path / "epoxide.basins.json" and b["eli"][3]["atoms"] == [1, 2]
    assert b["qtaim"][0]["di"] == 1.0858  # not in the JSON: from the log
    cps, src = critical_points_for(log)
    assert src == tmp_path / "epoxide.basins.json" and cps[7]["bond_path"]["atoms"] == [4, 5]
    cps, src = critical_points_for(tmp_path / "topology.log")
    assert src == tmp_path / "epoxide.topology.json" and cps[7]["nearest_atoms"] == [1, 0]
    # a job's classified outputs, as the runner keeps them: the JSON among them
    outputs = classify_outputs([tmp_path], 0)
    assert {o["path"].name: o["label"] for o in outputs if o["kind"] in ("basins", "critical_points")} == {
        "epoxide.basins.json": "Atomic and ELI-D basins", "epoxide.topology.json": "Critical points"}
    assert basins_for(outputs)[1].name == "epoxide.basins.json"
    assert basins_for(tmp_path)[1].name == "epoxide.basins.json"
    # stale: written before this job started
    for n in ("epoxide.basins.json", "epoxide.topology.json"):
        os.utime(tmp_path / n, (1000, 1000))
    since = time.time() - 60
    assert basins_for(log, since)[1] == log and critical_points_for(tmp_path / "topology.log", since)[1] == tmp_path / "topology.log"
    assert basins_for(log, since)[0] == parse_basins(text("json/eli.log"))
    # newer format: the log after all
    d = json.loads((PAIR / "epoxide.basins.json").read_text())
    (tmp_path / "epoxide.basins.json").write_text(json.dumps({**d, "version": 2}))
    assert basins_for(log)[1] == log and critical_points_for(log)[1] == log
    # no start time known: a JSON older than its log is from an earlier run, the log wins
    shutil.copy(PAIR / "topology.log", tmp_path / "epoxide.log")
    shutil.copy(PAIR / "epoxide.topology.json", tmp_path)
    old = (tmp_path / "epoxide.log").stat().st_mtime - 86400
    os.utime(tmp_path / "epoxide.topology.json", (old, old))
    assert critical_points_for(tmp_path / "epoxide.log")[1] == tmp_path / "epoxide.log"
    os.utime(tmp_path / "epoxide.topology.json")  # as new as the log: the JSON
    assert critical_points_for(tmp_path / "epoxide.log")[1] == tmp_path / "epoxide.topology.json"
    # absent
    (tmp_path / "epoxide.basins.json").unlink()
    assert basins_for(log)[1] == log and basins_for(tmp_path / "nothing.log") == ({"qtaim": [], "eli": []}, None)


def test_a_section_log_finds_the_json_of_its_stem(tmp_path):
    shutil.copy(PAIR / "epoxide.basins.json", tmp_path)
    (tmp_path / "epoxide.qtaim_log").write_text(text("json/eli.log").replace("wrote epoxide.basins.json", ""))
    assert basins_for(tmp_path / "epoxide.qtaim_log")[1] == tmp_path / "epoxide.basins.json"
    assert basins_for([{"kind": "wavefunction", "path": tmp_path / "epoxide.wfx"}])[1] == tmp_path / "epoxide.basins.json"


def test_esp_surface_values_are_read_back_from_its_colours_and_the_log(tmp_path):
    from nosgui.results import esp_surface_values
    obj = tmp_path / "m_rho_esp.obj"
    faces = ["255_255_255", "255_0_0", "0_0_255", "255_128_128"]
    obj.write_text("mtllib m_rho_esp.mtl\n" + "".join(f"v {i} 0 0\nv {i} 1 0\nv {i} 0 1\n" for i in range(4))
                   + "".join(f"usemtl FaceMaterial_{c}\nf {3 * i + 1} {3 * i + 2} {3 * i + 3}\n" for i, c in enumerate(faces)))
    assert esp_surface_values(obj) is None  # no log: the colours have no scale
    log = tmp_path / "NoSpherA2_cube.log"
    log.write_text('ESP on the surface from -0.06183 to 0.03318 au, coloured red (-0.06183) white (0) blue (+0.06183)\n'
                   'OBJ file written to "m_rho_esp.obj"\n')
    assert list(esp_surface_values(obj)) == pytest.approx([0, -0.06183, 0.06183, -0.06183 * 127 / 255])
    log.write_text(log.read_text().replace("m_rho_esp.obj", "other_rho_esp.obj"))
    assert esp_surface_values(obj) is None  # the log of another run


def test_pda_arrangements_and_bonds(tmp_path):
    from nosgui.results import classify, read_pda
    f = DATA / "json/h2.pda.json"  # DUSK CASCI(2,2)/STO-3G of H2, -pda_samples 6400
    assert classify(f)["kind"] == "pda"
    d = read_pda(f)
    a = d["arrangements"]
    assert [x["text"] for x in a] == ["H1-H2 1:1", "H1-H2 0:2", "H1-H2 2:0"] and sum(x["weight"] for x in a) == pytest.approx(1)
    assert a[0]["coupled"] == [(0, 1)] and [e["spin"] for e in a[0]["electrons"]] == [1, -1] and a[0]["height"] == 0
    assert [(b["first"], b["second"]) for b in d["bonds"]] == [(1, 1), (0, 2), (2, 0)] and d["determinants"] == 2
    for text in (f.read_text()[:900], f.read_text().replace('"weight"', '"w"'), f.read_text().replace("nosphera2.pda", "nosphera2.basins")):
        (tmp_path / "bad.pda.json").write_text(text)
        with pytest.raises(ValueError, match="bad.pda.json"):
            read_pda(tmp_path / "bad.pda.json")


@pytest.mark.parametrize("name", ["ids.tscb", "labels.tscb", "ids.tsc", "labels.tsc"])
def test_a_form_factor_table_cut_short_is_refused(name, tmp_path):
    raw = (DATA / name).read_bytes()
    p = tmp_path / name
    p.write_bytes(raw[:len(raw) // 2])
    with pytest.raises(ValueError, match="complete"):
        tsc_summary(p)


def test_basin_logs_give_pairs_contributions_and_spin():
    b = parse_basins(text("eli_spin.log"))
    d = b["delocalisation"]
    assert d["threshold"] == 0.01 and len(d["pairs"]) == 10
    assert d["pairs"][3] == {"a": "N0", "b": "Li4", "atoms": [0, 4], "di": 0.3312}
    assert {k: len(v) for k, v in b["eli_spin"].items()} == {"alpha-alpha": 11, "beta-beta": 10, "triplet": 11}
    assert (b["eli_spin"]["alpha-alpha"][1]["label"], b["eli_spin"]["alpha-alpha"][1]["spin"]) == ("Li4 LP(1)", 0.6016)
    b = parse_basins(text("epoxide.eli_log"))
    c = b["eli"][3]["contributions"]  # C1-H2 bond: the atoms, then the orbitals, then the rest
    assert b["contribution_threshold"] == 0.05 and all("contributions" in r for r in b["eli"])
    assert c[0] == {"from": "C1", "QTAIM (Raub-Jansen)": 1.128} and c[-1]["from"] == "(rest)"
    assert next(x for x in c if x["from"] == "BD C1-H2") == {"from": "BD C1-H2", "PM-IBO": 1.711, "Boys-IBO": 1.715, "NLMO": 1.709}
    for r in b["eli"]:  # every column adds up to the basin
        for t in ("QTAIM (Raub-Jansen)", "PM-IBO", "NLMO"):
            assert sum(x.get(t, 0) for x in r["contributions"]) == pytest.approx(r["electrons"], abs=0.02)
    full = text("epoxide.eli_log")
    for n in range(0, len(full), 211):  # a run cut short
        parse_basins(full[:n])


def test_bond_elements_of_a_run_along_the_bond_paths():
    assert bond_elements("Bond path 0 (6) - 1 (1): BPL 2.0562 GPL 2.0551\nBond path 0 (6) - 2 (8): BPL 2.9\n") == {0: 6, 1: 1, 2: 8}


def test_an_unhandled_error_starts_with_its_reason():
    from nosgui.help import for_error
    out = ("banner\n    [EQC] Rahm & Hoffmann, J. Am. Chem. Soc. 137 (2015) 10282\n\nNoSpherA2 stopped with an unhandled error: charge and "
           "multiplicity do not fit the number of electrons\n\tThis usually means one of the input files is malformed or an option is "
           "missing.\n\tThe last thing that was read is at the end of NoSpherA2.log.\n")
    assert error_summary(out).startswith("charge and multiplicity do not fit the number of electrons. This usually means")
    assert for_error(error_summary(out)) == "problems#dusk-refuses-the-input"
    assert for_error(error_summary(out.replace("charge and multiplicity do not fit the number of electrons", "stoi"))) == \
        "problems#an-input-file-cannot-be-read"


# ---- the descriptors: logs in data/descriptors, written by NoSpherA2 from PBE0 calculations of its own ------------------------

def test_rings_of_borazine_and_ferrocene():
    d = parse_rings(text("descriptors/borazine.qtaim_log"))
    (r,) = d["rings"]
    assert d["basis"] == "IAOs" and r["n"] == 6 and r["ring"] == "B1-N6-B5-N4-B3-N2" and r["atoms"] == [0, 5, 4, 3, 2, 1]  # log: from 0
    assert r["homa"] > 0.95 and r["pdi"] == pytest.approx(0.0162, abs=2e-4) and r["icobi"] == pytest.approx(0.0169, abs=2e-4)
    rings = parse_rings(text("descriptors/ferrocene.qtaim_log"))["rings"]
    assert [x["n"] for x in rings] == 10 * [3] + 2 * [5] and math.isnan(rings[-1]["pdi"]) and math.isnan(rings[0]["flu"])
    assert rings[-1]["ring"] == "C12-C16-C15-C14-C13" and rings[-1]["atoms"] == [11, 15, 14, 13, 12]
    assert parse_rings(text("eli_analysis.log"))["rings"] == []
    log = text("descriptors/borazine.qtaim_log")
    assert parse_rings(re.sub(r"(-[A-Z][a-z]?\d+)\s*$", "-", log, flags=re.M))["rings"] == []  # cut short


def test_fields_at_nuclei_and_bond_points():
    d = parse_fields(text("descriptors/ferrocene.qtaim_log"))
    fe, c, h = d["nuclei"][0], d["nuclei"][1], d["nuclei"][6]
    assert len(d["nuclei"]) == 21 and fe["label"] == "Fe1" and fe["isotope"] == "57Fe" and fe["splitting"] == pytest.approx(3.23, abs=0.01)
    assert "cq" not in fe and "cq" not in c and c["Vzz"] == pytest.approx(0.2294, abs=1e-3)  # 12C has no quadrupole moment
    assert h["isotope"] == "2H" and h["cq"] == pytest.approx(0.214, abs=2e-3) and h["atoms"] == [6]
    assert len(d["bonds"]) == 30 and all(len(b["atoms"]) == 2 and b["E"] >= 0 for b in d["bonds"])
    b = parse_fields(text("descriptors/borazine.qtaim_log"))["nuclei"][0]
    assert b["label"] == "B1" and b["isotope"] == "11B" and b["V"] == pytest.approx(-11.4603, abs=1e-3)
    assert parse_fields(text("topology.log")) == {"nuclei": [], "bonds": []}


def test_force_constants_of_a_frequency_run():
    b = parse_force_constants(text("descriptors/methylenecyclopropane_freq.log"))["bonds"]
    assert len(b) == 10 and b[2] == {"bond": "C1-C4", "atoms": [0, 3], "contact": False, "d": 1.3233, "k": 10.301}
    w = parse_force_constants(text("descriptors/water_dimer_freq.log"))
    assert [(x["bond"], x["k"]) for x in w["bonds"] if x["contact"]] == [("H3···O4", 0.218)] and w["warning"] == ""
    cut = text("descriptors/water_dimer_freq.log").replace("  bond                 d / A", "  WARNING: not a stationary point\n  bond                 d / A")
    assert parse_force_constants(cut)["warning"] == "not a stationary point"
    assert parse_force_constants(text("dusk_mp2.log"))["bonds"] == []


def test_pio_closed_and_open_shell():
    d = parse_pio(text("descriptors/zeise.pio_log"))
    back, don = d["pairs"][:2]
    assert d["fragments"]["A"] == ["C2", "C3", "H4", "H5", "H6", "H7"] and d["charge"] == {"A": -0.0836, "B": -0.9164} and len(d["pairs"]) == 9
    assert don["na"] > 1.6 > 0.4 > don["nb"] and back["nb"] > 1.6 and back["spin"] == ""  # ethylene donates, platinum gives back
    assert d["total"] == 1.3843 and sum(p["index"] for p in d["pairs"]) == pytest.approx(d["total"], abs=0.02)
    assert back["b"] == "Pt1 d 85% Cl10 p 11%" and back["_atoms"] == [0, 1, 2, 9]
    assert d["cubes"] == ["m_PIO_1_A.cube", "m_PIO_1_B.cube", "m_PIO_2_A.cube", "m_PIO_2_B.cube"]
    log = text("descriptors/zeise.pio_log")
    row = next(l for l in log.splitlines() if l.split()[:1] == ["1"] and "|" in l)
    spread = re.sub(r"[A-Z][a-z]?\d+ [a-z] .*?\|", " |", row, count=1)  # no share of 5 % in A: the pair stays
    assert spread != row and [(p["nr"], p["a"]) for p in parse_pio(log.replace(row, spread))["pairs"][:2]] == [(1, ""), (2, don["a"])]
    o = parse_pio(text("descriptors/ethoxy.pio_log"))
    assert [(p["spin"], p["nr"]) for p in o["pairs"]] == [(s, n) for s in ("alpha", "beta") for n in (1, 2, 3, 4)] and o["cubes"] == []
    with pytest.raises(ValueError, match="No principal interacting orbitals"):
        parse_pio(text("npa.log"))


def test_igmh_pairs_and_atoms():
    d = parse_igmh(text("descriptors/water_dimer.igmh_log"))
    assert d["inter"] == 0.0737 and d["total"] == 0.1312 and len(d["pairs"]) == 9 and len(d["atoms"]) == 6
    assert d["pairs"][0] == {"pair": "H3-O4", "atoms": [2, 3], "d": 2.093, "dg": 0.0624, "percent": 47.59, "ibsiw": 1.4252}
    for f in "AB":  # the atoms of each fragment share its whole contact
        assert sum(a["percent"] for a in d["atoms"] if a["label"] in d["fragments"][f]) == pytest.approx(100, abs=0.02)
    assert d["cubes"] == ["m_IGMH_inter.cube", "m_IGMH_signed_rho.cube"]
    with pytest.raises(ValueError, match="No IGMH"):
        parse_igmh(text("npa.log"))


def test_nocv_part_of_an_eqc_log():
    d = parse_eqc(text("descriptors/ethane_nocv.eqc_log"))
    n, t = d["nocv"], d["nocv"]["terms"]
    assert t["elstat"] + t["pauli"] + t["orbital"] == pytest.approx(d["terms"]["dE"], abs=2e-4) and t["dE"] == -5.0179
    a, b = n["pairs"][0], n["pairs"][6]
    assert len(n["pairs"]) == 12 and (a["spin"], b["spin"], b["nr"]) == ("alpha", "beta", 1) and a["E"] == -3.0870
    assert a["flow"] == [-0.3087, 0.3087] and b["flow"] == [0.3087, -0.3087]  # a shared bond: no net transfer
    assert n["cubes"] == ["m_NOCV_alpha_1.cube", "m_NOCV_beta_1.cube"]
    assert parse_eqc(text("ethane.eqc_log"))["nocv"]["pairs"] == []  # a log from before ETS-NOCV
