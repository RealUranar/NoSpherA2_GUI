import sys
from pathlib import Path
import pytest
from nosgui.forms import SCHEMA, build_argv

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gen_flags  # noqa: E402


@pytest.mark.skipif(not gen_flags.REPO.exists(), reason="NoSpherA2 repo not found")
def test_every_parser_flag_is_in_the_schema():
    have = {gen_flags.norm(n) for f in SCHEMA for n in [f["flag"], *f["aliases"]]}
    assert gen_flags.parser_literals() - have == set()


@pytest.mark.skipif(not gen_flags.REPO.exists(), reason="NoSpherA2 repo not found")
def test_committed_schema_is_current():
    assert gen_flags.build() == SCHEMA, "rerun tools/gen_flags.py"


def test_flags_are_unique():
    names = [f["flag"] for f in SCHEMA]
    assert len(names) == len(set(names))


def test_one_shot_goes_last_and_globals_first():
    argv = build_argv({"-topology": "A.wfx", "-acc": "3", "-wfn": "a.gbw"})
    assert argv == ["-wfn", "a.gbw", "-acc", "3", "-topology", "A.wfx"]


def test_nbo_sub_options_follow_their_parent_and_plain_options_precede_it():
    argv = build_argv({"-nrt": "", "-nbo_native": "x.gbw", "-cpus": "4", "-nbo_cube": "1"})
    assert argv == ["-nbo_cube", "1", "-cpus", "4", "-nbo_native", "x.gbw", "-nrt"]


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
