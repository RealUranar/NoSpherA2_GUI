import math, os, shutil, time
from pathlib import Path
import pytest
from test_worker import DLL, REPO, run_worker
from nosgui.results import (classify_outputs, error_summary, parse_basins, parse_critical_points, parse_progress,
                            read_face_values, read_fingerprint, read_nbo, tsc_summary)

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
        "epoxide_bond_path_1_2.dat": ("table", "Bond path 1-2"),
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
