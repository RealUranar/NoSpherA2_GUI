import re, shutil, sys
from pathlib import Path
import pytest
from nosgui.forms import SCHEMA, build_argv
from test_worker import DLL, REPO, run_worker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_flags  # noqa: E402


@pytest.mark.skipif(not gen_flags.REPO.exists(), reason="NoSpherA2 repo not found")
def test_every_parser_flag_is_in_the_schema():
    have = {gen_flags.norm(n) for f in SCHEMA for n in [f["flag"], *f["aliases"]]}
    assert gen_flags.parser_literals() - have == set()


@pytest.mark.skipif(not gen_flags.REPO.exists(), reason="NoSpherA2 repo not found")
def test_committed_schema_is_current():
    assert gen_flags.build() == SCHEMA, "rerun tools/gen_flags.py"


def test_dusk_goes_by_the_name_every_library_and_the_program_know():
    f = next(f for f in SCHEMA if "-dusk" in (f["flag"], *f["aliases"]))
    assert f["flag"] == "-occ"


def test_flags_are_unique():
    names = [f["flag"] for f in SCHEMA]
    assert len(names) == len(set(names))


def test_one_shot_goes_last_and_globals_first():
    argv = build_argv({"-topology": "A.wfx", "-acc": "3", "-wfn": "a.gbw"})
    assert argv == ["-wfn", "a.gbw", "-acc", "3", "-topology", "A.wfx"]


def test_nbo_sub_options_follow_their_parent_and_plain_options_precede_it():
    argv = build_argv({"-nrt": "", "-nbo": "x.gbw", "-cpus": "4", "-nrt_max": "5"})
    assert argv == ["-cpus", "4", "-nbo", "x.gbw", "-nrt", "-nrt_max", "5"]


def test_grid_presets_go_before_resolution_and_radius():
    argv = build_argv({"-resolution": "0.4", "-radius": "1", "-qtaim": "", "-wfn": "a.gbw"})
    assert argv[0] == "-qtaim" and argv.index("-resolution") > 0


needs_dll = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")


def run(tmp_path, chosen):
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    r = run_worker(tmp_path, build_argv(chosen) + ["-out", "job.log"])
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stderr, (tmp_path / "job.log").read_text(errors="replace")


@needs_dll
def test_library_reads_nbo_sub_option_where_build_argv_puts_it(tmp_path):
    err, _ = run(tmp_path, {"-nbo_json": "mine.json", "-nbo": "epoxide.gbw", "-cpus": "2"})
    assert (tmp_path / "mine.json").exists() and "WARNING" not in err


@needs_dll
def test_library_reads_grid_where_build_argv_puts_it(tmp_path):
    # before -qtaim the 0.05/3.0 preset wins: a grid of about 166^3 points
    _, log = run(tmp_path, {"-wfn": "epoxide.gbw", "-resolution": "0.4", "-radius": "1.0", "-qtaim": "", "-basin_cube": ""})
    assert max(map(int, re.search(r"grid of size (\d+) x (\d+) x (\d+)", log).groups())) < 20


@needs_dll
def test_library_reads_options_before_a_one_shot(tmp_path):
    err, _ = run(tmp_path, {"-rho_cube": "epoxide.gbw", "-resolution": "0.5", "-radius": "1.0"})
    assert int((tmp_path / "epoxide_rho.cube").read_text().splitlines()[3].split()[0]) < 20 and "ignored" not in err


def test_split_reps_handles_quotes_backslashes_and_trailing_separator():
    assert build_argv({"-MO": "3;"}) == ["-MO", "3"]
    assert build_argv({"-wfn": r'"C:\a;b dir\x.gbw"'}) == ["-wfn", r"C:\a;b dir\x.gbw"]
    assert build_argv({"-tune": 'NAME="a b"'}) == ["-tune", "NAME=a b"]
    assert build_argv({"-wfn": '"unbalanced'}) == ["-wfn", '"unbalanced']


def test_mtc_options_follow_the_list():
    argv = build_argv({"-mtc_mult": "1 2", "-mtc": "a.gbw 0 b.gbw 1"})
    assert argv.index("-mtc") < argv.index("-mtc_mult")


def test_repeat_quotes_and_extra():
    argv = build_argv({"-MO": "3;5", "-wfn": '"C:/my dir/a.gbw"'}, extra="-v -cpus 2")
    assert argv == ["-wfn", "C:/my dir/a.gbw", "-MO", "3", "-MO", "5", "-v", "-cpus", "2"]


def test_extra_args_go_before_one_shot():
    assert build_argv({"-rho_cube": "a.wfn"}, extra="-radius 3") == ["-radius", "3", "-rho_cube", "a.wfn"]
