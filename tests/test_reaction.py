import json, shutil
from pathlib import Path
import numpy as np
import pytest

from nosgui import reaction as R
from nosgui.cube import ANGSTROM
from nosgui.results import classify, read_freq_molden
from nosgui.structure import Structure

DATA = Path(__file__).parent / "data/reaction"
EXAMPLE = Path(R.__file__).parent / "examples/reaction_path/vinylalcohol.path.json"


def bond(x, i, j):
    return np.linalg.norm(x[i] - x[j]) / ANGSTROM


def test_the_files_of_a_search_are_recognised():
    kinds = {n: classify(n) for n in ("a.path.json", "a.scan.json", "a.min0.freq.molden", "a.ts4.freq.molden", "a.freq.molden")}
    assert [k["kind"] for k in kinds.values()] == ["reaction", "scan", *["frequencies"] * 3]
    assert "minimum M1" in kinds["a.min0.freq.molden"]["label"] and "TS5" in kinds["a.ts4.freq.molden"]["label"]


def test_routes_levels_and_transitions_of_an_exploration():
    d = R.read_path(EXAMPLE)
    assert [[s["saddle"] for s in r] for r in R.routes(d)] == [[4], [10, 9]]
    lv = R.levels(d, R.routes(d)[1])
    assert [x[:2] for x in lv] == [("min", 0), ("ts", 10), ("min", 6), ("ts", 9), ("min", 1)]
    assert R.top(lv)[1] == 10 and R.top(lv)[2] * R.KCAL == pytest.approx(74.1, abs=0.05)
    assert R.levels(d, R.routes(d)[0], free=True)[1][2] * R.KCAL == pytest.approx(69.8, abs=0.05)
    rows = R.transitions(d)
    assert [r["first"] for r in rows] == [True] * 8 + [False] * 3 and rows[0]["name"] == "TS2: M1 → M3" and rows[0]["change"] == "no bond changes"
    best = next(r for r in rows if r["ts"] == 4)
    assert best["change"] == "forms C1–H7; breaks O3–H7" and best["count"] == 1 and best["reaction"] * R.KCAL == pytest.approx(-12.8, abs=0.05)
    assert R.summary(d).startswith("2 routes from start to end, the best over TS5, 74.1 kcal/mol; 11 transition states")


def test_every_structure_lies_on_the_start_and_the_mode_turns_along():
    d, raw = R.read_path(EXAMPLE), json.loads(EXAMPLE.read_text())
    t, was = d["transition_states"][4], raw["transition_states"][4]
    assert bond(t["xyz"], 2, 6) == pytest.approx(bond(np.array(was["geometry"]) * ANGSTROM, 2, 6))
    along = lambda x, v: [(x[i] - x[2]) @ v[i] for i in range(7)]  # turned together: the same angles between bonds and arrows
    assert along(t["xyz"] / ANGSTROM, t["mode"]) == pytest.approx(along(np.array(was["geometry"]), np.array(was["mode"])))
    heavy = [np.linalg.norm(m["xyz"][:3] - d["minima"][0]["xyz"][:3], axis=1).max() for m in d["images"]]
    assert max(heavy) < 1.5 * ANGSTROM and max(abs(a - b) for a, b in zip(heavy, heavy[1:])) < 0.3 * ANGSTROM  # no jump on the way


def test_the_mode_comes_from_the_frequencies_else_from_the_json(tmp_path):
    p = shutil.copy(EXAMPLE, tmp_path)
    f = EXAMPLE.with_name("vinylalcohol.ts4.freq.molden")
    t = R.read_path(p)["transition_states"][4]
    own = t["mode"]
    assert R.imaginary_mode(p, t) is own
    shutil.copy(f, tmp_path)
    m = R.imaginary_mode(p, t)
    assert m is not own and abs(np.sum(m * own)) / np.linalg.norm(m) / np.linalg.norm(own) == pytest.approx(1, abs=1e-3)
    assert min(read_freq_molden(f)["freq"]) == pytest.approx(t["imaginary_frequency"], abs=0.1)
    (tmp_path / f.name).write_text(f.read_text()[:900])  # cut short
    assert R.imaginary_mode(p, t) is own
    assert R.imaginary_mode(p, {**t, "mode": None}) is None


def test_a_search_without_an_end_has_a_step_for_every_transition_state():
    d = R.read_path(DATA / "formamide_ts.path.json")
    assert [r[0]["saddle"] for r in R.routes(d)] == d["selection"] == [5, 1, 3] and R.energy(d, d["minima"][0], free=True) is None
    assert R.summary(d) == "7 transition states, the lowest 16.4 kcal/mol above the start"
    d.update(connected=False, message="limit of evaluations reached", trivial_left_out=1, unconnected=[4])
    assert R.summary(d) == ("Not connected: limit of evaluations reached. 7 transition states, the lowest 16.4 kcal/mol above the start; "
                            "1 trivial one left out; M5 reached without a transition state")
    d["routes"] = [{"steps": [{"from": 0, "to": 1, "saddle": -1}]}]
    assert [x[:2] for x in R.levels(d, R.routes(d)[0])] == [("min", 0), ("min", 1)] and "no barrier found" in R.summary(d)


def test_a_search_that_ended_early_says_so_and_knows_no_more_than_it_found():
    d = R.read_path(EXAMPLE)
    d["message"] = "connected; no transition state found between minima 0 and 4; minimum 3 is minimum 2 with equivalent end atoms exchanged"
    assert R.summary(d).startswith("No transition state found between M1 and M5; M4 is M3 with equivalent end atoms exchanged. 2 routes") and R.wavefunction_of(d) == "TS5"
    assert R.incomplete(d)
    d["message"] = "connected; minimum 3 is minimum 2 with equivalent end atoms exchanged; minima 0 and 1 are the same separate molecules in two arrangements"
    assert "M4 is M3" in R.summary(d) and not R.incomplete(d)  # nothing is missing
    d["transition_states"][0].update({"from": -1, "to": -1})
    r = next(r for r in R.transitions(d) if r["ts"] == 0)
    assert r["name"] == "TS1: M? → M?" and r["barrier"] is None and r["reaction"] is None
    assert [x[:2] for x in R.levels(d, [{"from": -1, "to": -1, "saddle": 0}])] == [("ts", 0)]
    d.update(routes=[], selection=[], connected=False, task="ts", message="no transition state found")  # all it met was trivial or too high
    assert R.shown(d) == [] and R.routes(d) == [] and not any(r["first"] for r in R.transitions(d))
    assert R.summary(d) == "Not connected: no transition state found. 11 transition states, none of them worth listing"


def test_scan():
    d = R.read_scan(DATA / "formamide.scan.json")
    assert R.scan_summary(d).startswith("O1–C2–N3–H5 from 0 to 180°. The highest point is 18.7 kcal/mol (78.3 kJ/mol) above the lowest, at 120°. ")
    assert len(d["xyz"]) == 13 and all(x.shape == (6, 3) for x in d["xyz"])
    d["converged"][3] = False
    assert R.scan_summary(d).endswith("1 point not converged.")


@pytest.mark.parametrize("edit, says", [(lambda d: d.update(format="dusk-path-2"), "dusk-path-2"), (lambda d: d["atoms"].pop(), "does not have 6 atoms"),
                                        (lambda d: d["atoms"].__setitem__(0, "Qq"), "no element"), (lambda d: d.update(minima=[]), "no minimum")])
def test_a_file_it_cannot_use_is_refused_in_plain_words(tmp_path, edit, says):
    d = json.loads(EXAMPLE.read_text())
    edit(d)
    (tmp_path / "x.path.json").write_text(json.dumps(d))
    with pytest.raises(ValueError, match=says):
        R.read_path(tmp_path / "x.path.json")
    (tmp_path / "x.path.json").write_text(json.dumps(d)[:500])
    with pytest.raises(ValueError, match="not complete"):
        R.read_path(tmp_path / "x.path.json")


def test_the_other_end_needs_the_same_atoms_in_the_same_order():
    x = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]]) * ANGSTROM
    make = lambda z, xyz=x, name="b.xyz": Structure(np.array(z), np.array(xyz, float), None, Path(name))
    a = make([8, 1, 6], name="a.xyz")
    assert "b.xyz has 2 atoms and a.xyz 3" in R.end_problem(a, make([8, 1], x[:2]))
    assert R.end_problem(a, make([8, 6, 1])) == ("Atom 2 is H in a.xyz and C in b.xyz: both ends need the same atoms in the same order. "
                                                 "The atoms are the same; sort one of the files.")
    assert R.end_problem(a, make([8, 1, 7])).endswith("in the same order.")
    assert "same structure" in R.end_problem(a, make([8, 1, 6], x[:, [1, 2, 0]] + 3))  # turned and moved
    assert R.end_problem(a, make([8, 1, 6], x * 1.5)) == ""
