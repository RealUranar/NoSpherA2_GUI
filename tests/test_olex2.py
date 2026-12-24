"""Olex2 beside the app: finding and checking installations, the chain of a refinement, and (where an Olex2 is found, or
NOSGUI_TEST_OLEX2 names its folder) real runs through the window."""
import json, os, re, shutil, subprocess, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
from PySide6 import QtCore, QtWidgets
from test_worker import DLL
from nosgui import olex2 as O
from nosgui import workflow as W
from nosgui.runner import methods_sentence

DEFS = {d["id"]: d for d in W.load_workflows()}
CIF = W.EXAMPLES / "epoxide_cif/epoxide.cif"


@pytest.fixture(scope="module", autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def installation(root, revision=O.NEEDS, lacks=()):
    for f, text in O.FILES.items():
        if f not in lacks:
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_text(text)
    (root / "version.txt").write_text(f"SVN Revision No. {revision}")
    (root / "olex2.tag").write_text("1.5-dev\n")
    (root / ("olex2c.exe" if os.name == "nt" else "olex2c")).write_text("not a program")
    return root


def test_the_gate_takes_revision_and_functions(tmp_path):
    ok = O.Olex2(installation(tmp_path / "a"), tmp_path)
    assert ok.name == f"1.5-dev r{O.NEEDS}" and ok.why == "not checked yet"
    assert "7982 or newer" in O.Olex2(installation(tmp_path / "b", 7903), tmp_path).why
    # the branches of Olex2 share the numbers: a newer one can lack the functions
    branch = O.Olex2(installation(tmp_path / "c", 9000, lacks=["util/pyUtil/PyToolLib/cif_block.py"]), tmp_path)
    assert "a branch without" in branch.why and "cif_block.py" in branch.why
    assert "did not run a test script" in ok.try_out(5).why and ok.console is None  # its console is no program


def test_the_newer_of_two_version_records_counts(tmp_path):
    # svn update leaves version.txt behind, Olex2's own updater leaves .svn behind
    import sqlite3
    root = installation(tmp_path / "a", 6815)
    (root / ".svn").mkdir()
    with sqlite3.connect(root / ".svn/wc.db") as con:
        con.execute("create table nodes (local_relpath, op_depth, revision)")
        con.execute("insert into nodes values ('', 0, 8020)")
    con.close()
    assert O.revision(root) == 8020
    (root / "version.txt").write_text("SVN Revision No. 8031")
    assert O.revision(root) == 8031


@pytest.mark.skipif(os.name != "nt", reason="olex2c.dll is Windows'")
def test_a_released_console_is_driven_through_its_server(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "python_home", lambda *a: "home")
    root = installation(tmp_path / "a")
    (root / "olex2c.dll").write_text("a program all the same")
    x = O.Olex2(root, tmp_path / "data")
    assert [c.name for c in x.consoles] == ["olex2c.exe", "olex2c.dll"]  # the script mode first: it needs no server
    argv = O.write_step(tmp_path, "s", do="probe")
    for x.console in x.consoles:
        cmd, env = x.command(argv), x.env(tmp_path, argv)
        serves = x.console.suffix == ".dll"
        assert cmd[-2:] == ([str(x.console), "s.txt"] if serves else ["script", "s.txt"])
        assert ("PYTHONHOME" in env) != serves  # it would break this app's Python, which runs the driver


@pytest.mark.skipif(os.name != "nt", reason="job objects are Windows'")
def test_cancel_ends_the_server_with_its_driver(tmp_path):
    import subprocess, sys
    code = ("import subprocess, sys, time; from nosgui.olex2_serve import tie; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); j = tie(p); print(p.pid, flush=True); time.sleep(60)")
    d = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    pid = int(d.stdout.readline())
    alive = lambda: str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    assert alive()
    d.kill()
    d.wait()
    end = time.time() + 10
    while alive() and time.time() < end:
        time.sleep(0.1)
    assert not alive()


def test_added_folders_are_found_and_a_check_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "_registered", lambda: [])
    root, known, tried = installation(tmp_path / "Mine"), {}, []
    monkeypatch.setattr(O.Olex2, "try_out", lambda self: tried.append(self.root) or setattr(self, "why", "") or self)
    mine = lambda: next(x for x in O.survey([str(root), str(root)], known, tmp_path) if x.root == root)
    assert mine().why == "" and mine().why == "" and tried.count(root) == 1
    os.utime(next(root.glob("olex2c*")), (1, 1))  # another console: checked again
    assert mine().why == "" and tried.count(root) == 2
    known.clear()
    monkeypatch.setattr(O.Olex2, "try_out", lambda self: tried.append(self.root) or setattr(self, "slow", True) or self)
    assert mine().why and mine().why and tried.count(root) == 4 and str(root) not in known  # out of time: tried again


def test_what_a_file_lacks_is_said_before_the_run(tmp_path):
    assert O.cif_problem(CIF, "har") == O.cif_problem(CIF, "flint") == ""
    text = CIF.read_text()
    (p := tmp_path / "x.cif").write_text(text.replace("_shelx_res_file", "_other_res").replace("_iucr_refine_instructions_details", "_other_ins"))
    assert "no refinement instructions" in O.cif_problem(p, "har") and O.cif_problem(p, "flint") == ""
    assert "no reflections" in O.cif_problem(W.EXAMPLES / "epoxide_xyz/epoxide.cif", "har")
    p.write_text("_diffrn_radiation_probe  'electron'\n" + text)
    assert "electron diffraction" in O.cif_problem(p, "har")
    (p := tmp_path / "x.ins").write_text("TITL")
    assert "x.hkl is not beside" in O.cif_problem(p, "flint")


def play(folder, results, task="har", **options):
    """A chain with every job played: results are Olex2's answers to the refinements, an exception is a job that failed.
    Returns (titles, note, commands)."""
    o = {**{x["key"]: W.default(x) for x in DEFS[task]["options"]}, "cif": str(CIF), **options}
    g = O.ROUTINES[DEFS[task]["olex2"]](o, "olex2", folder, lambda *a, **changed: ["table", *map(str, a), *changed.values()])
    titles, commands, step, results = [], [], next(g), iter(results)
    try:
        while True:
            titles.append(step["title"])
            commands.append(step["argv"])
            job = {"cwd": folder, "argv": step["argv"], "started": time.time()}
            if "program" in step:
                ask = json.loads((folder / step["argv"][1]).with_suffix(".json").read_text())
                out = {"r1": 0.04, "wr2": 0.1, "hkl_args": ["-dmin", "0.8"]} if ask["do"] == "prepare" else next(results)
                if isinstance(out, Exception):
                    step = g.throw(out)
                    continue
                shutil.copy(W.EXAMPLES / "epoxide_xyz/epoxide.cif", folder / "har_model.cif")
                for e in ("cif", "res", "hkl"):
                    (folder / f"har.{e}").write_text(str(out["r1"]))
                (folder / step["argv"][1]).with_suffix(".json.out").write_text(json.dumps({"ok": True, **out}))
            elif step["argv"][0] == "-occ":
                (folder / step["argv"][1].replace(".toml", ".owf.fchk")).write_text("x")
            else:
                (folder / "experimental.tscb").write_text("x")
            step = g.send(job)
    except StopIteration as e:
        return titles, e.value, commands


def R(shift, r1=0.03):
    return {"r1": r1, "wr2": 0.08, "shift": shift, "shift_of": "C1.x", "weight": ["0.02", "0.1"]}


def test_a_refinement_repeats_until_the_atoms_stay(tmp_path):
    titles, note, commands = play(tmp_path, [R(5), R(0.3), R(-0.004)])
    assert len(titles) == 1 + 3 * 3 and note.startswith("Converged after 3 cycles: R1 4.00 % → 3.00 %")
    assert commands[2] == ["table", "har_r2scan_def2-svp_water.owf.fchk", "har_model.cif", "['-dmin', '0.8']"]
    assert {p.name for p in tmp_path.glob("epoxide_har.*")} == {f"epoxide_har.{e}" for e in ("cif", "res", "hkl", "log", "tscb")}
    assert len((tmp_path / "epoxide_har.log").read_text().splitlines()) == 5


def test_olex2s_suggested_weights_go_into_the_next_round(tmp_path):
    asked = lambda: json.loads((tmp_path / "refine.json").read_text())["weight"]
    play(tmp_path, [R(0.001)])
    assert asked() == []  # the first round refines with the CIF's own
    play(tmp_path, [R(5), R(0.001)])
    assert asked() == ["0.02", "0.1"]
    play(tmp_path, [R(5, r1=0.13), R(5, r1=0.16), R(0.001, r1=0.16)])
    assert asked() == []  # the model is not good enough yet


@pytest.mark.parametrize("shifts, n", [
    # the last decimal of the .ins keeps it there for ever: sucrose riding / distances refined / free with RIGU, a Co complex
    ((10.918, 0.975, 0.125, 0.018, 0.015, 0.015, 0.015), 6), ((10.893, 1.803, 0.445, 0.056, 0.015, 0.012, 0.013, 0.013), 7),
    ((10.621, -1.849, 0.433, 0.108, 0.027, -0.014, 0.014, 0.014), 7),
    ((2.776, 0.314, 0.066, 0.053, 0.053, 0.053), 5)])
def test_a_shift_that_no_longer_falls_is_rounding(tmp_path, shifts, n):
    assert play(tmp_path, [R(s) for s in shifts])[1].startswith(f"Converged after {n} cycles")


def test_the_rounds_are_limited(tmp_path):
    assert play(tmp_path, [R(0.012), R(0.045)], cycles=2)[1].startswith("NOT converged")  # small, but rising
    assert play(tmp_path, [R(1), R(1)], cycles=2)[1].startswith("NOT converged after 2 cycles")


def test_a_diverging_refinement_keeps_the_last_sound_model(tmp_path):
    with pytest.raises(ValueError, match="diverged in cycle 2 .* cycle 1 is kept"):
        play(tmp_path, [R(5), R(50, r1=0.2)])
    assert (tmp_path / "epoxide_har.res").read_text() == "0.03"


def compared(folder):
    return [(r["setting"], r["note"]) for r in json.loads((folder / "epoxide_compare.json").read_text(encoding="utf-8"))]


def test_a_comparison_changes_one_setting_at_a_time(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.refcheck.figures", lambda cif: {"r1": float(cif.read_text())})
    asked = []
    monkeypatch.setattr(O, "write_step", lambda *a, _w=O.write_step, **k: (asked.append(k), _w(*a, **k))[1])
    titles, note, commands = play(tmp_path, [R(5), R(0.001), R(0.001, r1=0.02), R(0.001), R(0.001)], "har_compare",
                                  bases=["def2-svp"], partitions=["mbis"])  # def2-SVP is the first one's: not repeated
    assert compared(tmp_path) == [("r2SCAN/def2-SVP, Water, EMBIS", ""), ("Hartree-Fock", ""), ("Vacuum", ""), ("MBIS", "")]
    assert note == "4 refinements of the same data, all converged." and titles[-1] == "4 of 4, MBIS: Cycle 1: Olex2 refines…"
    # the first settles its weights, all others keep them from their first round on
    assert [k["weight"] for k in asked if k["do"] == "refine"] == [[], *[["0.02", "0.1"]] * 4]
    assert [c[4:] for c in commands if c[0] == "table"] == [[], [], ["hf"], ["none"], ["mbis"]]
    assert (tmp_path / "epoxide_compare_02_Hartree-Fock_har.res").read_text() == "0.02"
    assert not list(tmp_path.glob("epoxide_har.*")) and len(list(tmp_path.glob("epoxide_compare_*_har.cif"))) == 4


def test_a_setting_that_fails_does_not_end_the_comparison(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.refcheck.figures", lambda cif: {})
    note = play(tmp_path, [R(0.001), ValueError("no functions for I"), R(9, r1=0.5), R(0.001)], "har_compare", partitions=["mbis"], bases=[])[1]
    assert [n for _, n in compared(tmp_path)] == ["", "failed: no functions for I", "failed: The refinement diverged in cycle 1 (R1 went "
                                                  "from 4.00 % to 50.00 %). Try riding hydrogen atoms.", ""]
    assert note == "4 refinements of the same data; 2 failed or did not converge."
    assert "failed: no functions for I" in (tmp_path / "epoxide_compare.log").read_text(encoding="utf-8")


def test_the_comparison_opens_as_a_table(app, tmp_path):
    from nosgui.views import view_for
    rows = [{"setting": "r2SCAN", "note": "", "r1": 0.0222, "wr2": 0.0458, "peak": 0.2, "hole": -0.1, "xh": -0.01, "xh_ci": 0.02, "xh_n": 4, "rounds": 5},
            {"setting": "Hartree-Fock", "note": "failed: x"}]
    (log := tmp_path / "x_compare.log").write_text(O.compare_text(rows), encoding="utf-8")
    log.with_suffix(".json").write_text(json.dumps(rows), encoding="utf-8")
    assert "2.22 %" in log.read_text(encoding="utf-8") and "-0.010 ± 0.020 (4)" in log.read_text(encoding="utf-8")
    w = view_for({"kind": "log", "path": str(log)})
    w.show()
    assert type(w).__name__ == "CompareView" and [round(r.get("r1", 0), 2) for r in w.table.visible_rows()] == [2.22, 0]


def test_a_comparison_needs_its_first_setting(tmp_path):
    with pytest.raises(ValueError, match="no functions for I"):
        play(tmp_path, [ValueError("no functions for I")], "har_compare")


def test_the_comparison_offers_what_the_refinement_does():
    har, cmp = ({o["key"]: o for o in DEFS[w]["options"]} for w in ("har", "har_compare"))
    for key, (ticked, values) in O.VARIED.items():
        assert {str(v) for _, v in values} == {i["value"] for i in cmp[ticked]["items"]}
        assert key == "dusk_mult" or {v for _, v in values} == {c["value"] for c in har[key]["choices"]}


def test_spin_states_are_compared(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.refcheck.figures", lambda cif: {})
    play(tmp_path, [R(0.001)] * 3, "har_compare", methods=[], bases=[], solvents=[], dusk_mult=3, mults=["1", "3", "5"])
    assert [s for s, _ in compared(tmp_path)] == ["r2SCAN/def2-SVP, Water, EMBIS, multiplicity 3", "Multiplicity 1", "Multiplicity 5"]
    assert "multiplicity = 5" in next(tmp_path.glob("har_*_m5_water.toml")).read_text()


def test_a_failed_job_of_a_chain_says_what_it_said_before(tmp_path):
    def steps():
        yield {"title": "first"}
    from nosgui.app_programs import Programs
    for error, said in (("out of memory", "out of memory"), (None, "stopped with code 3")):
        (g := steps()).send(None)
        j = {"status": "failed", "error": error, "code": 3, "outputs": []}
        app = type("App", (), {"workflows": DEFS})()
        nxt, ok = Programs.olex2_step(app, j, {"steps": g, "workflow": "har", "snap": {"inputs": {"cif": str(CIF)}}, "cwd": str(tmp_path)}, False)
        assert nxt is None and not ok and said in j["error"]


def test_a_chain_that_goes_on_without_its_last_job_is_done(tmp_path):
    from nosgui.app_programs import Programs

    def steps():
        try:
            yield {"title": "1", "argv": ["-occ", "x.toml"]}
        except ValueError as e:
            return f"without it: {e}"
    next(g := steps())
    j = {"status": "failed", "error": "no functions for I", "code": 1, "outputs": []}
    app = type("App", (), {"workflows": DEFS})()
    nxt, ok = Programs.olex2_step(app, j, {"steps": g, "workflow": "har", "snap": {"inputs": {"cif": str(CIF)}}, "cwd": str(tmp_path)}, False)
    assert (nxt, ok, j["status"], j["error"], j["note"]) == (None, True, "done", None, "without it: no functions for I")


def test_a_salted_density_needs_no_scf(tmp_path):
    titles, _, commands = play(tmp_path, [R(0.001)], source="salted")
    assert len(titles) == 3 and commands[1][1] == "har.xyz"


def test_the_solvent_reaches_the_wavefunction_and_the_methods_sentence():
    rec = {"argv": [], "olex2": "1.5-dev r8020", "task": {"id": "har", "options": {"source": "dusk", "dusk_method": "r2scan", "dusk_basis": "def2-svp",
           "dusk_solvent": "water", "partition": "hirshfeld", "acc": "2", "h_pos": "riding"}}}
    assert "wavefunctions computed with DUSK in implicit water (C-PCM), Hirshfeld partition" in methods_sentence(rec)


def test_the_methods_sentence_names_both_programs():
    rec = {"argv": ["script"], "title": "", "olex2": "1.5-dev r8020", "task": {"id": "har", "options": {
        "source": "dusk", "dusk_method": "r2scan", "dusk_basis": "def2-svp", "partition": "hirshfeld", "acc": "2", "h_pos": "riding"}}}
    assert methods_sentence(rec) == (
        "A Hirshfeld atom refinement was carried out with Olex2 (1.5-dev r8020) on form factors computed with NoSpherA2 from "
        "r²SCAN/def2-svp wavefunctions computed with DUSK, Hirshfeld partition, integration accuracy 2; hydrogen atoms were riding at "
        "neutron distances.")


@pytest.mark.skipif(os.name != "nt", reason="released consoles are driven on Windows only")
@pytest.mark.parametrize("quits, says", [(1, None), (9, "did not take the step")])
def test_a_console_that_quits_before_it_has_the_step_is_started_again(tmp_path, quits, says):
    (tmp_path / "fake.py").write_text(f'''
import socket, sys
from pathlib import Path
starts = Path("starts"); n = len(starts.read_text()) + 1 if starts.exists() else 1; starts.write_text("x" * n)
with socket.create_server(("127.0.0.1", int(sys.argv[2]))) as s:
    while True:
        c, _ = s.accept()
        with c:
            text = c.recv(4096).decode()
            c.sendall(b"ready")
        if n <= {quits}:
            break
        if text.startswith("run:"):
            Path("step.xlog").write_text("done\\n"); Path("step.json.out").write_text("{{}}")
''')
    (tmp_path / "console.cmd").write_text(f'@"{sys.executable}" fake.py %*\n')
    (tmp_path / "step.txt").write_text("echo")
    p = subprocess.run([sys.executable, "-m", "nosgui.olex2_serve", str(tmp_path / "console.cmd"), "step.txt"], cwd=tmp_path,
                       env={**os.environ, "PYTHONPATH": str(Path(O.__file__).parents[1])}, capture_output=True, text=True, timeout=60)
    assert (tmp_path / "starts").read_text() == "x" * min(quits + 1, 3)
    assert p.returncode == bool(says) and "starting it again" in p.stdout and (says or "") in p.stderr


# ---- the window ------------------------------------------------------------------------------------------
@pytest.fixture
def window(tmp_path):
    from nosgui.main import Main
    made = []

    def make(scene=False):
        made.append(w := Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data",
                              str(DLL) if DLL.exists() else None, defer_scene=not scene))
        return w
    yield make
    for w in made:
        w.close()


def test_tasks_wait_for_an_olex2_and_the_status_bar_names_it(window, tmp_path):
    w = window()
    assert w.olex2_btn.text() == "Olex2: none" and "revision 7982" in w.cannot_run(DEFS["har"])
    x = O.Olex2(installation(tmp_path / "a"), tmp_path)
    x.why = ""
    w._olex2_found(([x], {}), None)
    assert w.olex2_btn.text() == "Olex2: 1.5-dev r7982"
    w._olex2_found(([x, O.Olex2(installation(tmp_path / "b"), tmp_path)], {}), None)
    assert w.olex2_btn.text() == "Olex2: 1.5-dev r7982 (a)"  # two of one version
    assert "does not contain FLINT" in w.cannot_run(DEFS["flint"])
    x.flint = True
    assert w.cannot_run(DEFS["flint"]) is None and bool(w.cannot_run(DEFS["har"])) == (w.dll is None)


def test_installations_are_added_chosen_and_removed(window, tmp_path, monkeypatch):
    w = window()
    monkeypatch.setattr(w, "find_olex2", lambda again=False: None)
    a, b = (O.Olex2(installation(tmp_path / n), tmp_path) for n in "ab")
    a.why = b.why = ""
    w._olex2_found(([a, b], {}), None)
    w.show_programs()
    d = w._programs
    d.lists["olex2"].setCurrentItem(d.lists["olex2"].topLevelItem(1))
    d.use("olex2")
    assert w.olex2 is b and w.settings.value("olex2") == str(b.root)
    assert "not an Olex2 folder" in d.add_path("olex2", str(tmp_path / "data")) and d.add_path("olex2", str(a.root)) == ""
    assert w._saved("olex2_added", []) == [str(a.root)]
    d.lists["olex2"].setCurrentItem(d.lists["olex2"].topLevelItem(0))
    d.remove("olex2")
    assert w._saved("olex2_added", []) == [] and a.root.is_dir()
    (tmp_path / "x.dll").write_bytes(b"MZ something else")
    assert "is not a NoSpherA2" in d.add_path("dll", str(tmp_path / "x.dll"))
    (tmp_path / "NoSpherA2_old.exe").write_bytes(b"MZ NoSpherA2")
    assert d.add_path("dll", str(tmp_path / "NoSpherA2_old.exe")) == ""
    assert "NoSpherA2_old.exe" in [d.lists["dll"].topLevelItem(i).text(0) for i in range(d.lists["dll"].topLevelItemCount())]


def _real(tmp_path_factory):
    data = tmp_path_factory.mktemp("olex2")
    return next((x for x in O.survey([os.environ.get("NOSGUI_TEST_OLEX2", "")], {}, data) if not x.why), None)


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    return _real(tmp_path_factory) or pytest.skip("no Olex2 that can refine from a CIF (NOSGUI_TEST_OLEX2)")


def run(w, wid, cif, options, seconds=1200):  # 1 min, much longer on a busy computer
    from nosgui import mcp
    out = mcp.run_task(w, wid, {"cif": str(cif)}, options)
    end, titles = time.time() + seconds, set()
    while (s := mcp.job_status(w, out["job"]))["status"] in ("queued", "running") and time.time() < end:
        titles.add(s["title"])
        QtWidgets.QApplication.processEvents()
        time.sleep(0.02)
    return s, titles


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
@pytest.mark.parametrize("wid", ["har", "flint"])
def test_a_real_run_through_the_window(wid, window, real, tmp_path):
    (tmp_path / "my data").mkdir()
    shutil.copy(CIF, cif := tmp_path / "my data" / "épo xide.cif")
    before = cif.read_bytes()
    if wid == "flint" and not real.flint:
        pytest.skip("this Olex2 has no FLINT")
    w = window(scene=True)
    w._olex2_found(([real], {}), None)
    assert not os.environ.get("NOSGUI_TEST_OLEX2") or real.root == Path(os.environ["NOSGUI_TEST_OLEX2"])  # not another one
    s, titles = run(w, wid, cif, {"acc": "1", "h_adp": "iso"} if wid == "har" else {})
    assert s["status"] == "done", s
    assert cif.read_bytes() == before
    assert [i.text(0) for i in w.tree.jobs.values()] == [DEFS[wid]["title"]]  # one entry, not one for every step
    assert not [l.text() for l in w.panels[wid].findChildren(QtWidgets.QLabel) if "Wavefunction calculated" in l.text()]
    names = {Path(o["path"]).suffix for o in s["outputs"]}
    assert names >= {".cif", ".res", ".hkl"} and len({t for t in titles if "Olex2" in t}) >= (2 if wid == "har" else 1)
    if wid == "har":
        assert s["note"].startswith("Converged after"), s["note"]
        log = next(Path(o["path"]) for o in s["outputs"] if o["path"].suffix == ".log").read_text(encoding="utf-8")
        r1 = [float(x) for x in re.findall(r"^ +\d+ +([\d.]+) %", log, re.M)]
        first, last = r1[0], r1[-1]
        assert "X–H against neutron data: -0.116 Å, 4 of 4 off → " in log and "0 of 4 off (usual: within 0.03 Å)" in log
        assert last < 3.2 and last <= first + 0.2  # spherical atoms: 3.55 %
        cif_out = next(o["path"] for o in s["outputs"] if o["path"].suffix == ".cif").read_text(errors="replace")
        assert "_shelx_res_file" in cif_out or "_iucr_refine_instructions_details" in cif_out
    else:
        assert "C2 O1" in s["note"], s["note"]


def test_a_real_comparison_goes_on_after_a_setting_that_fails(window, real, tmp_path, monkeypatch):
    monkeypatch.setitem(O.ROUTINES, "compare", lambda o, *a: O.compare({**o, "bases": ["no-such-set"]}, *a))  # the task offers no such basis set
    shutil.copy(CIF, cif := tmp_path / "x.cif")
    w = window(scene=True)
    w._olex2_found(([real], {}), None)
    s, _ = run(w, "har_compare", cif, {"acc": "1", "methods": [], "solvents": [], "partitions": ["becke"]})
    assert s["status"] == "done", s
    assert s["note"] == "3 refinements of the same data; 1 failed or did not converge."
    log = next(Path(o["path"]) for o in s["outputs"] if Path(o["path"]).name == "x_compare.log")
    rows = json.loads(log.with_suffix(".json").read_text(encoding="utf-8"))
    assert rows[1]["note"].startswith("failed: ") and "r1" not in rows[1] and all(0.02 < r["r1"] < 0.035 and r["xh_n"] == 4 for r in rows[::2])
    assert len({x for f in log.parent.glob("*_har.res") for x in f.read_text(errors="replace").splitlines() if x.startswith("WGHT")}) == 1
    assert [i.text(0) for i in w.tree.jobs.values()] == [DEFS["har_compare"]["title"]] and w.panels["har_compare"].job == "done"
