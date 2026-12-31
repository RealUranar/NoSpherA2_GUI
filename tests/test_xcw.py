import os, re, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from test_worker import REPO, DLL, run_worker
from nosgui.xcw import (CONV_PRESETS, DEFAULT, XcwEditor, format_settings, parse_settings, read_settings, resolve,
                        steps_text, write_settings)

P1 = REPO / "tests/P1_test"
FIXTURES = sorted(P1.glob("*settings*.txt"))
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_fixture_round_trip(path, tmp_path):
    v = read_settings(path)
    write_settings(tmp_path / "s.txt", v)
    assert read_settings(tmp_path / "s.txt") == v
    assert v["basis_set"] == "sto-3g" and v["params"] == 177


def test_grammar():
    v = parse_settings('NORMAL F2 Basis_Set def2-SVP\nextinction 1e-3 fix SHELX aniso grown broken_symmetry uhf '
                       'weight robust shelx 0.1 0 4 weight_rescale 0 basis_overrides "my bases.json"')
    assert v == {"convergence": "normal", "target": "f2", "basis_set": "def2-SVP", "extinction": "shelx aniso fixed 1e-3",
                 "grown": True, "broken_symmetry": 45.0, "method": "uhf", "weight": "robust shelx 0.1 0 4",
                 "weight_rescale": "off", "basis_overrides": "my bases.json"}
    assert parse_settings(format_settings(v)) == v
    for bad in ("basis_set a # comment", "params 177", "basis_set a mult 1.5", "basis_set a extinction 1e-3",
                "basis_set a weight shelx 0.1", "basis_set a broken_symmetry 120",
                "basis_set a broken_symmetry -5"):
        with pytest.raises(ValueError):
            parse_settings(bad)


def test_cluster_symmetry_and_the_angle_of_0(tmp_path):
    v = parse_settings("basis_set sto-3g uhf grown broken_symmetry 0 nocluster_symmetry hessian_df_basis none")
    assert v == {"basis_set": "sto-3g", "method": "uhf", "grown": True, "broken_symmetry": 0.0, "cluster_symmetry": False,
                 "hessian_df_basis": "none"}
    assert parse_settings("basis_set a broken_symmetry nocluster_symmetry")["cluster_symmetry"] is False
    e = XcwEditor()
    box = e.fields["cluster_symmetry"]
    assert box.isChecked() and not box.isEnabled()
    write_settings(tmp_path / "s.txt", v)
    e.load(tmp_path / "s.txt")
    assert e.values() == v and e.problems() == [] and not box.isChecked() and box.isEnabled()
    box.setChecked(True)
    assert e.values()["cluster_symmetry"] is True and "\ncluster_symmetry\n" in format_settings(e.values())  # the file had the keyword
    (tmp_path / "s.txt").write_text("basis_set sto-3g grown")
    e.load(tmp_path / "s.txt")
    e.write_all.setChecked(True)
    assert "cluster_symmetry" not in e.values()  # an older library stops at it
    box.setChecked(False)
    assert "nocluster_symmetry" in format_settings(e.values())


def test_resolve_presets_and_steps():
    r = resolve({"basis_set": "x", "convergence": "tight", "damping": "slow_conv", "gradient": 1e-4})
    assert (r["conv"], r["gradient"], r["damp"], r["shift"]) == (5e-7, 1e-4, 0.8, 1.0)
    assert len(r["lambdas"]) == 101 and r["lambdas"][-1] == pytest.approx(1)
    assert steps_text({"start": 0.0, "end": 0.05, "step_size": 0.01}) == "This runs 6 steps: 0.00, 0.01, 0.02, …, 0.05"
    assert steps_text({"end": 0.02}) == "This runs 3 steps: 0.00, 0.01, 0.02"
    assert steps_text({"end": 0.5, "step_size": 0.005}).startswith("This runs 101 steps: 0.000, 0.005")


def wiki_defaults():
    text = (REPO / "docs/wiki/Command-Reference.md").read_text(encoding="utf-8").split("### Settings-file keywords")[1]
    return {m[1].lower(): m[2] for m in re.finditer(r"^\| `(\w+)[^|]*\| [^|]* \| `?([^|`]*?)`? \|", text, re.M)}


def test_defaults_match_the_wiki():
    wiki = wiki_defaults()
    for k in ("params", "charge", "mult", "start", "end", "step_size", "i_sigma", "strong_cutoff", "max_iter", "diis_size"):
        assert float(wiki[k]) == DEFAULT[k], k
    assert wiki["basis_set"] == "required" and DEFAULT["basis_set"] is None


def test_defaults_match_the_source():
    h = (REPO / "Src/core/options.h").read_text(encoding="utf-8")
    cpp = (REPO / "Src/core/options_parse.cpp").read_text(encoding="utf-8")
    num = lambda pattern, text: float(re.search(pattern, text)[1])
    assert num(r"i_sigma_cutoff = ([\d.e-]+);", h) == DEFAULT["i_sigma"]
    assert num(r"xcw_strong_cutoff = ([\d.e-]+);", h) == DEFAULT["strong_cutoff"]
    assert num(r"max_scf_iterations = (\d+);", h) == DEFAULT["max_iter"]
    assert num(r"int diis_size = (\d+);", h) == DEFAULT["diis_size"]
    assert num(r"xcw_step_size = \(step_size != 32768\) \? step_size : ([\d.]+);", cpp) == DEFAULT["step_size"]
    for name, values in CONV_PRESETS.items():
        block = re.search(rf'conv_preset == "{name}"\) \{{(.*?)\}}', cpp, re.S)[1]
        assert [num(rf"\.{k} = ([\d.e-]+);", block) for k in ("quant_diff", "max_diis_error", "gradient", "MaxP_diff", "RMSP_diff")] == list(values)


def test_editor_load_values_save(tmp_path):
    e = XcwEditor()
    seen = []
    e.changed.connect(lambda: seen.append(1))
    e.load(P1 / "test_settings_read.txt")
    assert seen and e.problems() == []
    assert e.values() == read_settings(P1 / "test_settings_read.txt")
    e.save(tmp_path / "s.txt")
    assert read_settings(tmp_path / "s.txt") == read_settings(P1 / "test_settings_read.txt")
    assert e.steps.text() == "This runs 6 steps: 0.00, 0.01, 0.02, …, 0.05"


def test_editor_defaults_problems_and_write_all():
    e = XcwEditor()
    assert e.problems()[0].startswith("Choose a basis set")
    e.fields["basis_set"].setEditText("def2-SVP")
    e.fields["charge"].setText("0")
    e.fields["step_size"].setText("-0.01")
    assert e.problems() == ["The lambda step must be above 0."]
    e.fields["step_size"].setText("0.02")
    e.fields["mult"].setText("two")
    assert e.problems() == ["Spin multiplicity: 'two' is not a whole number."]
    e.fields["mult"].setText("")
    assert e.values() == {"basis_set": "def2-SVP", "step_size": 0.02}  # charge 0 is the default and not written
    assert "This runs 51 steps" in e.steps.text()
    e.write_all.setChecked(True)
    v = e.values()
    assert v["charge"] == 0 and v["convergence"] == "normal" and v["method"] == "rhf" and "grown" not in v
    assert resolve(parse_settings(format_settings(v)))["lambdas"] == resolve({"step_size": 0.02})["lambdas"]


def table(log):
    return [l.split()[:4] for l in log.splitlines() if re.match(r" \d\.\d{5}\t", l)]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_rewritten_fixture_runs_like_the_original(tmp_path):
    for f in ("P1_test.cif", "P1_subset.hkl", "test_settings.txt"):
        shutil.copy(P1 / f, tmp_path)
    write_settings(tmp_path / "rewritten.txt", read_settings(P1 / "test_settings.txt"))
    logs = []
    for s in ("test_settings.txt", "rewritten.txt"):
        r = run_worker(tmp_path, ["-do_XCW", "-no_gpu", "-cif", "P1_test.cif", "-hkl", "P1_subset.hkl", "-XCW_settings", s,
                                  "-no_date", "-out", s + ".log"])
        assert r.returncode == 0, r.stderr
        logs.append((tmp_path / (s + ".log")).read_text(errors="replace"))
    assert len(table(logs[0])) == 6 and table(logs[0]) == table(logs[1])  # lambda, criterion, GooF, R1 of every step
    assert [l for l in logs[0].splitlines() if l.startswith("XCW")] == [l for l in logs[1].splitlines() if l.startswith("XCW")]
