"""Analysis workflows (nbo, charges, rgbi, ibo, fba, eqc): settings the generic tests in test_workflow.py do not reach."""
import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6 import QtWidgets
from test_worker import DLL, run_worker
from nosgui import workflow as W
from test_workflow import flat

DEFS = {d["id"]: d for d in W.load_workflows()}


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def panel(wid, root, options):
    p = W.WorkflowPanel(DEFS[wid])
    p.load_example(root)
    for k, v in options.items():
        p.set_option(k, v)
    return p


def test_sub_options_follow_their_parent_and_groups_are_one_flag():
    p = panel("nbo", W.EXAMPLES, {"what": "nrt", "arrows": 3, "e2min": 0.1})
    a = p.argv()
    assert a.index("-nbo") < min(a.index("-nrt"), a.index("-nrt_arrows"), a.index("-nbo_e2min"))
    assert a[a.index("-nrt_arrows") + 1] == "3"  # the parser reads a depth after it, whatever the wiki says
    r = panel("rgbi", W.EXAMPLES, {})
    assert r.argv()[r.argv().index("-rgbi_groups"):][:3] == ["-rgbi_groups", "0,4,5,7", "1,2,3,6"]
    e = panel("eqc", W.EXAMPLES, {})
    assert e.argv()[e.argv().index("-eqc_frag"):][:7] == ["-eqc_frag", "0,2-4", "0", "2", "1,5-7", "0", "2"]
    e.set_atom_labels(["C1", "C2", "H3", "H4", "H5", "H6", "H7", "H8"])
    t = e.findChild(QtWidgets.QTableWidget, "option_frags")
    assert t.item(0, 0).text() == "C1, H3, H4, H5"
    t.selectRow(1)
    e.findChild(QtWidgets.QPushButton, "pickButton").click()
    e.add_picked_atom(2)  # H3 picked in the 3D view joins the second fragment
    assert e.values["frags"][1]["atoms"] == [1, 5, 6, 7, 2] and flat(e.chosen())["-eqc_frag"].startswith("0,2-4 0 2 1,2,5-7 ")
    e.set_option("frags", [])
    assert "Fill in “Fragments”." in e.problems()


def test_cubes_and_analyses_are_separate_runs():
    # -nbo and -ibo end the run before any cube is made, so the cube choices must not write them
    c = panel("nbo", W.EXAMPLES, {"what": "cubes", "orbitals": "lewis"})
    assert "-nbo" not in c.argv() and "-nbo_cube" in c.argv()
    assert "Fill in “Orbitals to draw”." in panel("ibo", W.EXAMPLES, {"orbitals": ""}).problems()
    assert "-ibo" not in panel("ibo", W.EXAMPLES, {}).argv()


COMBOS = [
    ("nbo", {"what": "nbo", "e2min": 0.1, "threads": 2}),
    ("nbo", {"what": "nrt", "arrows": 3, "grow": True, "nrt_max": 500}),
    ("nbo", {"what": "cubes", "orbitals": "1,BD*:C2-C5", "res": 0.5}),
    ("nbo", {"what": "cubes", "draw_as": "nlmo", "orbitals": "LP:O1", "res": 0.5}),
    ("charges", {"scheme": "npa", "summary_only": True}),
    ("charges", {"scheme": "tfvc", "acc": "3"}),
    ("charges", {"scheme": "hirshfeld"}),
    ("rgbi", {"groups": [], "basis": "ano", "reports": ["theta", "evs"]}),
    ("rgbi", {"groups": [], "basis": "nao", "no_sym": True}),
    ("ibo", {"what": "list"}),
    ("ibo", {"what": "cubes", "orbitals": "all", "res": 0.5}),
    ("fba", {"acc": "1", "no_spin_eli": False}),
    ("eqc", {"cold": True}),
    ("eqc", {"frags": [{"atoms": [0, 2, 3, 4], "charge": "1", "mult": "1"}, {"atoms": [1, 5, 6, 7], "charge": "-1", "mult": "1"}]}),
]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid, options", COMBOS, ids=[f"{w}-{i}" for i, (w, _) in enumerate(COMBOS)])
def test_other_settings_run_and_make_the_declared_outputs(wid, options, tmp_path):
    d = DEFS[wid]
    shutil.copytree(W.EXAMPLES / d["example"]["folder"], tmp_path / d["example"]["folder"])
    p = panel(wid, tmp_path, options)
    assert p.problems() == []
    r = run_worker(p.cwd(), [*p.argv(), "-out", "NoSpherA2.log", "-no_date"])
    log = (p.cwd() / "NoSpherA2.log").read_text(errors="replace")
    assert r.returncode == 0, r.stderr + log[-2000:]
    assert "WARNING: ignor" not in r.stderr + log
    for o in W.expected_outputs(d, p.state()):
        assert list(p.cwd().glob(W.output_name(o, d, p.state()))), o
