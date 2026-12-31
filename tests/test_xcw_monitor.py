import os, shutil
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtTest, QtWidgets
from test_worker import DLL
from nosgui.xcw_monitor import Tail, XcwLog, XcwMonitor, is_xcw_log, read_fcalc, tag

pv.OFF_SCREEN = True
DATA = Path(__file__).parent / "data/xcw"
EXAMPLE = Path(__file__).parents[1] / "src/nosgui/examples/p1_xcw"


@pytest.fixture(autouse=True)
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def parsed(case, files=("SCF.log", "NoSpherA2.log")):
    m = XcwLog()
    for f in files:
        m.feed((DATA / case / f).read_text())
    return m


def test_tag_is_lambda_in_millionths():
    assert tag(0.01) == "NA2_0010000" and tag(0) == "NA2_0000000" and tag(2.0) == "NA2_2000000"


def test_a_logged_lambda_finds_the_file_named_from_more_digits(tmp_path):
    """The logs print 5 decimals, the files are named from 6: a step halved four times, 0.020625, is logged 0.02063."""
    from nosgui.app_results import ResultsHost
    from nosgui.xcw_monitor import step_stem
    for n in ("NA2_0020625", "NA2_0020000", "NA2_12500000"):
        (tmp_path / f"{n}.wfn").write_text("x")
    assert step_stem(tmp_path, 0.02063) == "NA2_0020625" and step_stem(tmp_path, 0.02) == "NA2_0020000"
    assert step_stem(tmp_path, 12.5) == "NA2_12500000" and step_stem(tmp_path, 0.03) == tag(0.03) == "NA2_0030000"
    row = "XCW lambda row: {}\t20.2\t4.5269\t0.02346\t-1961.9\t0.202\t-1961.7\t19.56\t0.02386\t0.03990\t0.03992\n"
    (tmp_path / "SCF.log").write_text(row.format("0.02063") + row.format("12.50000").replace("4.5269", "3.1"))
    w = XcwMonitor(tmp_path)
    w.select(0)
    assert w._file(".wfn") == tmp_path / "NA2_0020625.wfn" and w.buttons["density"].isEnabled()
    outs = [{"kind": "wavefunction", "path": tmp_path / f"{n}.wfn"} for n in ("NA2_0020625", "NA2_12500000")]
    ResultsHost.xcw_groups(None, {"argv": ["-do_XCW"], "log": tmp_path / "SCF.log", "cwd": tmp_path}, outs)
    assert [(o["group"], o["group_note"]) for o in outs] == [("λ = 0.020625", "GooF 4.53"), ("λ = 12.5", "GooF 3.10")]


def test_plain_scan_from_either_log():
    for files in (("SCF.log",), ("NoSpherA2.log",), ("SCF.log", "NoSpherA2.log")):
        m = parsed("printF", files)
        rows = m.table()
        assert [r["lam"] for r in rows] == [0, 0.01, 0.02, 0.03, 0.04, 0.05]
        assert rows[-1]["goof"] == 3.5186 and rows[-1]["r1_all"] == 0.02124 and rows[-1]["wr2_all"] == 0.03103
        assert m.final["GooF"] == 3.5186 and m.final["scale"] == 5.250588 and m.cif == "P1_test.cif"
        assert m.finished and not m.stopped and m.running() is None
    m = parsed("printF")
    assert m.fit == (394, 402)
    assert {k: len(v) for k, v in m.iters.items()} == {0.0: 18, 0.01: 5, 0.02: 6, 0.03: 5, 0.04: 5, 0.05: 5}
    assert m.iters[0.01][1]["target"] == pytest.approx(-1961.683204765) and m.scf_end[0.01].startswith("SCF converged in 5")
    assert "a2" not in m.table()[0]


def test_gaussian_halt_with_extension():
    m = parsed("halt")
    assert len(m.rows) == 12 and m.table()[0]["a2"] == 20.6435
    assert m.extra == [0.06, 0.07, 0.08, 0.09, 0.1, 0.11]
    assert m.lam_star == (0.11, 8.1425, True)
    assert m.halt[0.0] == ["resolution-binned <z^2> trend", "|F|-binned <z^2> trend"]
    assert any("extending the scan to lambda 0.06000" in n for n in m.notes)
    assert len(m.notes) == len(set(m.notes))  # the two logs repeat each other


def test_casci_excited_weighted():
    c = parsed("casci")
    assert len(c.rows) == 4 and c.casci[0.001]["weights"] == {0: 0.952544, 3: 0.047316, 1: 0.00007, 2: 0.00007}
    assert c.casci[0.003]["occ"] == [1.957369, 0.042631]
    e = parsed("excited")
    assert not e.rows and e.excited == {"p": 0.314095, "E(p)": -0.739879958, "Criterion": 0.9885, "GooF(F2)": 0.9959,
                                        "R1": 0.00411, "wR2": 0.0112}
    assert parsed("h2w").weighted and not parsed("printF").weighted


def test_retried_steps_add_their_rows_and_one_note_each():
    m = parsed("retry")  # settings: 0 to 2 in one step; NoSpherA2 halved its way there
    assert [r["lam"] for r in m.table()] == [0, 0.5, 1.0, 2.0]
    assert [n for n in m.notes if n.startswith("Retrying")] == [
        "Retrying λ 1 with a step of 1: the step before did not converge.",
        "Retrying λ 0.5 with a step of 0.5: the step before did not converge.",
        "Retrying λ 1 with a step of 0.5: the step before did not converge."]
    assert m.scf_end[1.0].startswith("SCF converged in 17")  # the failed try at 1.0 started over


def test_tail_keeps_a_cut_line_and_starts_over_when_the_file_shrinks(tmp_path):
    f, text = tmp_path / "SCF.log", (DATA / "printF/SCF.log").read_text()
    cut = text.index("XCW lambda row: 0.01000") + 30  # inside the row
    f.write_text(text[:cut])
    t, m = Tail(f), XcwLog()
    for l in t.read():
        m.line(l)
    assert list(m.rows) == [0.0] and m.running() == 0.01
    with open(f, "a") as fh:
        fh.write(text[cut:])
    for l in t.read():
        m.line(l)
    assert len(m.rows) == 6 and t.read() == []
    f.write_text(text[:200])  # a new run truncates it
    assert t.read() is None
    old = tmp_path / "old.log"
    old.write_text("x\n")
    os.utime(old, (1, 1))
    assert Tail(old, since=1000).read() == []  # an earlier run's file is not read


def test_progress_counts_the_planned_scan():
    m = XcwLog([0, 0.01, 0.02, 0.03, 0.04, 0.05])
    m.feed((DATA / "printF/SCF.log").read_text().split("XCW lambda row: 0.02000")[0])
    assert m.progress() == ("Step 3 of 6, λ = 0.02", 2 / 6)


def _rows(m, lams):
    for lam in lams:
        m.line(f"XCW lambda row: {lam:.5f}\t5.0\t2.0\t0.03\t0.03\t-100.0\t1.0\t-99.0\t3.0\t0.05\t0.03\t0.036")


def test_time_left_counts_down_from_the_median_step_after_the_first():
    now = [1000.0]
    m = XcwLog([round(0.01 * i, 2) for i in range(10)], clock=lambda: now[0])
    m.ended = False
    m.current = 0.0
    _rows(m, [0, 0.01, 0.02])
    m.done = [0, 90, 120, 150]  # the first interval carries the setup and is left out
    assert m.time_left() is None and "left" not in m.progress()[0]  # two intervals past the first: too early
    _rows(m, [0.03])
    m.done.append(180)
    now[0] = 180.0
    assert m.time_left() == (180.0, 30.0, 0.0)  # six planned steps to come at 30 s
    now[0] = 200.0
    left, per, run = m.time_left()
    assert (left, run) == (160.0, 20.0)  # counts down while the step runs ...
    assert m.ends_near(left) == m.ends_near(180.0 - 20.0)
    now[0] = 260.0
    assert m.time_left()[0] == 150.0  # ... but never below the steps after the running one
    assert "about 2 min 30 s left" in m.progress()[0] and "sooner at the target" in m.progress(target=True)[0]
    assert "stops after this step" in m.progress(ending=True)[0] and "left" not in m.progress(ending=True)[0]
    m.finished = True
    assert m.time_left() is None


def test_no_time_left_without_a_planned_scan_or_after_the_last_step():
    m = XcwLog([], clock=lambda: 500.0)
    m.ended, m.current = False, 0.0
    _rows(m, [0, 0.01, 0.02, 0.03, 0.04])
    m.done = [0, 100, 130, 160, 190]
    assert m.time_left() is None  # "0 s left" would be wrong: the end is not known
    m.planned = [0, 0.01, 0.02, 0.03, 0.04]
    assert m.time_left() is None  # every planned step is in


def test_the_end_shows_its_weekday_when_it_is_not_today():
    import time
    now = time.mktime((2026, 12, 21, 20, 0, 0, 0, 0, -1))
    m = XcwLog(clock=lambda: now)
    assert m.ends_near(3600) == "21:00" and m.ends_near(30 * 3600).startswith(time.strftime("%a", time.localtime(now + 30 * 3600)))
    assert m.ends_near(10 * 86400) == time.strftime("%a %d %b %H:%M", time.localtime(now + 10 * 86400))  # a weekday alone would mislead


def test_durations_round_to_what_they_say():
    from nosgui.xcw_monitor import duration
    assert [duration(s) for s in (40, 100, 119, 599, 600, 629, 631, 3570, 3600, 7200 + 89)] == \
        ["40 s", "1 min 40 s", "1 min 59 s", "9 min 59 s", "10 min", "10 min", "11 min", "1 h 00 min", "1 h 00 min", "2 h 01 min"]


def test_step_times_come_from_this_runs_files(app, tmp_path):
    import os
    for name, t in (("NA2_0000000.fchk", 900), ("NA2_0000000.tscb", 1000), ("NA2_0000000.wfn", 1001), ("NA2_0010000.tscb", 1030),
                    ("NA2_0010000.fchk", 1031), ("earlier_NA2_0020000_1.fchk", 1040), ("NA2_0500000.fchk", 10)):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (t, t))
    w = XcwMonitor(tmp_path, since=950)
    assert w._step_times() == [1000, 1030]  # earliest file per step, nothing older than the run, no set-aside copies
    w.timer.stop()


def test_xcw_logs_are_recognised():
    assert is_xcw_log(DATA / "printF/SCF.log") and is_xcw_log(DATA / "halt/NoSpherA2.log")
    assert not is_xcw_log(Path(__file__).parent / "data/npa.log")


def folder(tmp_path, case):
    d = tmp_path / case
    shutil.copytree(DATA / case, d)
    return d


def test_monitor_plots_selection_target_and_click(tmp_path):
    d = folder(tmp_path, "printF")
    (d / f"{tag(0.03)}.wfn").write_text("x")
    w = XcwMonitor(d, settings=d / "test_settings.txt")
    w.resize(1200, 800)
    w.show()
    assert len(w.fit.lines[0]["x"]) == 6 and w.fit.xlim[0] < 0 < 0.05 < w.fit.xlim[1]
    assert len(w.cost.lines[0]["x"]) == 6 and w.cost.lines[0]["y"][0] == 0
    assert w.cost.lines[0]["y"][-1] == pytest.approx((-1961.690125272 + 1961.925589591) * 1000)
    assert [l["name"] for l in w.rf.lines] == ["R1(gt)", "R1(all)", "wR2"]
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == ["Cost against gain", "R factors", "SCF of the step", "Reflections"]
    assert w.status.text() == ("GooF 3.52 at λ 0.05. Target 1 not reached in this scan. A straight line through the last "
                               "three points meets it at λ ≈ 0.2; the curve flattens, so later.")
    w.target.setValue(3.7)
    assert w.status.text() == "GooF 3.52 at λ 0.05. Target 3.7 reached at λ 0.04 (GooF 3.66)."
    # a click on the λ 0.03 point selects it everywhere
    got = []
    w.stepRequested.connect(lambda a, p: got.append((a, Path(p).name)))
    w.fit.repaint()
    r, px, py = w.fit._frame()
    QtTest.QTest.mouseClick(w.fit, QtCore.Qt.LeftButton, pos=QtCore.QPoint(round(px(0.03)), round(py(3.852))))
    assert w.selected()["lam"] == 0.03 and w.fit.marks[0][:2] == (0.03, 3.852)
    assert w.lcurve.marks[0][0] == 3.852 and w.rf.rules[-1][0] == 0.03
    assert "λ 0.03" in w.details.text() and "GooF 3.8520" in w.details.text()
    assert w.buttons["density"].isEnabled() and not w.buttons["table"].isEnabled() and not w.buttons["difference"].isEnabled()
    w.buttons["density"].click()
    assert got == [("density", "NA2_0030000.wfn")]
    assert "λ = 0.03" in w.scf_title.text() and len(w.scf_crit.lines[0]["x"]) == 5


def test_a_step_without_files_says_why_and_the_mark_label_hides_no_point(tmp_path):
    w = XcwMonitor(folder(tmp_path, "retry"), settings=tmp_path / "retry/s.txt")
    assert [round(x, 8) for x in w.model.planned] == [0, 2.0]
    w.select(1)  # λ 0.5: a halved step after λ 1 failed
    assert "halved step" in w.details.text() and not w.buttons["density"].isEnabled()
    w.select(3)  # λ 2: a step of the settings whose files are gone
    assert "NA2_2000000.wfn is not there" in w.details.text()
    w.timer.start(3600000)  # while the run goes: the newest step's files are on their way
    w.redraw()
    assert "are being written" in w.details.text()
    for ext in (".tscb", ".wfn"):  # in NoSpherA2's order, read between the two
        (tmp_path / f"retry/NA2_2000000{ext}").write_text("x")
        w.refresh()  # no new line in the log
    assert "being written" not in w.details.text() and w.buttons["table"].isEnabled() and w.buttons["density"].isEnabled()
    w.timer.stop()
    w = XcwMonitor(folder(tmp_path, "printF"))
    w.resize(700, 400)
    for i in (5, 0):  # the last point (the curve's end) and the first one (the top left)
        w.select(i)
        w.fit.grab()
        r, px, py = w.fit._frame()
        x, y, text = w.fit.marks[0]
        box = w.fit._place(QtCore.QPointF(px(x), py(y)), text, w.fit.fontMetrics(), r, w.fit._pixels(px, py))
        pts = w.fit._pixels(px, py)
        assert r.contains(box) and not any(box.contains(QtCore.QPointF(*p)) for p in pts), (i, box)


def test_export_the_table_to_all_digits_and_the_graphs(tmp_path, monkeypatch):
    import csv
    from nosgui import xcw_monitor
    w = XcwMonitor(folder(tmp_path, "printF"))
    w.resize(900, 700)
    acts = {a.text(): a for a in w.export.menu().actions()}
    for name, text in (("t.csv", "Lambda table as CSV…"), ("g.png", "GooF graph as image…"), ("g.svg", "GooF graph as image…")):
        monkeypatch.setattr(xcw_monitor.QFileDialog, "getSaveFileName", lambda *a, n=name: (str(tmp_path / n), ""))
        acts[text].trigger()
    rows = list(csv.DictReader(open(tmp_path / "t.csv", encoding="utf-8")))
    assert len(rows) == 6 and "A^2" not in rows[0]  # no gaussian_halt in this scan
    assert float(rows[1]["criterion"]) == 20.23937995235 and float(rows[1]["energy/Eh"]) == -1961.885978726
    assert float(rows[1]["R1(all)"]) == 0.02386 and float(rows[1]["lambda"]) == 0.01
    assert (tmp_path / "g.png").stat().st_size > 1000 and "GooF" in (tmp_path / "g.svg").read_text(encoding="utf-8")


def test_target_is_remembered(tmp_path):
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = XcwMonitor(folder(tmp_path, "printF"))
    w.use_settings(s)
    w.target.setValue(2.5)
    w2 = XcwMonitor(tmp_path / "printF")
    w2.use_settings(s)
    assert w2.target.value() == 2.5


def test_stop_at_the_target_or_after_a_step_waits_for_the_next_step(tmp_path):
    d = folder(tmp_path, "printF")
    (d / "NoSpherA2.log").unlink()  # it holds the whole scan
    lines = (DATA / "printF/SCF.log").read_text().splitlines(keepends=True)
    upto = lambda n: "".join(lines[:n])  # SCF.log up to line n (1-based, inclusive)
    (d / "SCF.log").write_text(upto(192))  # λ 0.02 converged (GooF 4.11), the next step not begun
    w = XcwMonitor(d)
    got = []
    w.stopRequested.connect(got.append)
    w.follow(True)
    w.target.setValue(4.2)
    w.stop_at.setChecked(True)
    assert got == []
    (d / "SCF.log").write_text(upto(203))  # λ 0.03 has started (its first iteration flushed the head)
    w.refresh()
    assert got == ["Stopped at λ = 0.02: GooF 4.11 reached the target 4.2. The step that was running (λ = 0.03) was "
                   "ended and has no files."]
    assert w.status.text() == got[0] and not w.stop_btn.isEnabled()
    w.follow(False)
    assert w.model.running() is None and not w.fit.rules[-1][2].startswith("running")
    # "Stop after this step": the chosen step converges, the stop comes when the next one starts
    d2 = folder(tmp_path / "b", "printF")
    (d2 / "NoSpherA2.log").unlink()
    (d2 / "SCF.log").write_text(upto(185))
    w = XcwMonitor(d2)
    got = []
    w.stopRequested.connect(got.append)
    w.follow(True)
    assert w.model.running() == 0.02 and w.stop_btn.isEnabled()
    w.stop_btn.click()
    assert "stops once λ 0.02 has converged" in w.status.text()
    (d2 / "SCF.log").write_text(upto(192))
    w.refresh()
    assert got == []
    (d2 / "SCF.log").write_text(upto(203))
    w.refresh()
    assert got == ["Stopped after λ = 0.02 as asked (GooF 4.11). The step that was running (λ = 0.03) was ended and has "
                   "no files."]


def test_target_reached_is_told_once_per_followed_run(tmp_path):
    d = folder(tmp_path, "printF")
    (d / "NoSpherA2.log").unlink()
    lines = (DATA / "printF/SCF.log").read_text().splitlines(keepends=True)
    (d / "SCF.log").write_text("".join(lines[:185]))
    w = XcwMonitor(d)
    got = []
    w.targetReached.connect(got.append)
    w.target.setValue(4.2)
    w.refresh()
    assert got == []  # not followed: a log opened on its own tells nothing
    w.follow(True)
    (d / "SCF.log").write_text("".join(lines[:192]))  # λ 0.02 converged, GooF 4.11
    w.refresh()
    (d / "SCF.log").write_text("".join(lines[:203]))
    w.refresh()
    assert got == ["Target GooF 4.20 reached at λ 0.02"]


def test_halt_casci_and_excited_views(tmp_path):
    w = XcwMonitor(folder(tmp_path, "halt"))
    assert "A² (gaussian_halt)" in [w.tabs.tabText(i) for i in range(w.tabs.count())]
    assert len(w.a2.lines[0]["x"]) == 12 and w.a2.rules[0][0] == 0.11 and w.halt_notes.count() > 3
    assert w.fit.xlim[1] > 0.11  # the extended scan
    c = XcwMonitor(folder(tmp_path, "casci"))
    assert "CASCI" in [c.tabs.tabText(i) for i in range(c.tabs.count())]
    assert [l["name"] for l in c.ci_w.lines] == ["det 0", "det 1", "det 2", "det 3"] and len(c.ci_occ.lines) == 2
    e = XcwMonitor(folder(tmp_path, "excited"))
    assert e.split.isHidden() and "p = 0.3141" in e.excited.text() and "GooF 0.9959" in e.excited.text()


def test_reflections_of_a_step_from_print_f(tmp_path):
    d = folder(tmp_path, "printF")
    shutil.copy(EXAMPLE / "P1_test.cif", d)
    rows = read_fcalc(d / "NA2_0050000_Fcalc.txt", d / "P1_test.cif")
    assert len(rows) == 402 and rows[0]["hkl"] == "-6 -5 -5"
    assert rows[0]["z"] == pytest.approx((14.1195 - 13.5133) / 0.8665)
    assert 0.05 < min(r["stl"] for r in rows) < max(r["stl"] for r in rows) < 1.0
    w = XcwMonitor(d)
    w.select(5)
    assert len(w.fofc.lines[1]["x"]) == 402 and not w.fofc.lines[1]["join"] and "-6 -5 -5" in w.fofc.lines[1]["tips"][0]
    assert w.zres.xlabel.startswith("sin θ/λ") and len(w.worst.visible_rows()) == 15
    assert min(abs(r["z"]) for r in w.worst.visible_rows()) == sorted(abs(r["z"]) for r in rows)[-15]
    w.select(0)  # a step without a list
    assert "No reflection list" in w.refl_note.text()


def test_plot_log_axis_zoom_and_click(tmp_path):
    from nosgui.views import Plot
    p = Plot("x", "y", logy=True, zoomable=True)
    p.resize(400, 300)
    p.line([1, 2, 3], [1e-1, 1e-4, 0], dots=True)
    assert p._range(1)[0] < -4 < -1 < p._range(1)[1]  # log10 of the positive values; 0 is left out
    assert [t for _, t in p._yticks(-4.2, -0.8)][:2] == ["10⁻⁴", "10⁻³"]
    p.grab()
    got = []
    p.clicked.connect(lambda n, i: got.append((n, i)))
    r, px, py = p._frame()
    QtTest.QTest.mouseClick(p, QtCore.Qt.LeftButton, pos=QtCore.QPoint(round(px(2)), round(py(1e-4))))
    assert got == [(0, 1)]
    before = p._range(0)
    QtWidgets.QApplication.sendEvent(p, QtGui_wheel(p, QtCore.QPointF(200, 150), 120))
    assert p._range(0)[1] - p._range(0)[0] < before[1] - before[0]
    QtTest.QTest.mouseDClick(p, QtCore.Qt.LeftButton, pos=QtCore.QPoint(200, 150))
    assert p.view is None and p._range(0) == before


def QtGui_wheel(w, pos, delta):
    from PySide6.QtGui import QWheelEvent
    return QWheelEvent(pos, w.mapToGlobal(pos), QtCore.QPoint(), QtCore.QPoint(0, delta), QtCore.Qt.NoButton,
                       QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False)


# ---- a real run in the window ------------------------------------------------------------------------------------
def wait(cond, ms=180000):
    app, t = QtWidgets.QApplication.instance(), QtCore.QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 50)
    return cond()


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_a_fit_that_starts_while_a_job_finishes_keeps_its_monitor_following(tmp_path, monkeypatch):
    """Job A ends; a jobFinished slot that runs before xcw_finished queues a job, which used to start the waiting XCW
    fit inside that signal: xcw_finished(A) then stopped the new fit's monitor."""
    from test_runner import FakeRunner
    from nosgui.main import Main
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", DLL)
    try:
        a = w._queue(tmp_path, ["-wfn", "a.wfn", "-rho"], "A")
        p = w.show_workflow("xcw", example=True)
        p.run_btn.click()  # the fit waits behind A
        w.queue.jobFinished.disconnect(w.xcw_finished)
        w.queue.jobFinished.connect(lambda j: j["id"] == a and w._queue(tmp_path, ["-wfn", "a.wfn", "-elf"], "C"))
        w.queue.jobFinished.connect(w.xcw_finished)
        while (j := w.queue.current) is not None and "-do_XCW" not in j["argv"]:
            w.queue.runner.end()
            wait(lambda: w.queue.current is not None and w.queue.current is not j, 5000)
        assert j is not None and isinstance(w._xcw_live, XcwMonitor)
        assert w._xcw_live.timer.isActive() and not w._xcw_live.model.ended
    finally:
        w.close()


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_live_run_in_the_window_then_a_clicked_step_is_drawn(tmp_path):
    from nosgui.main import Main
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", DLL)
    w.resize(1500, 950)
    try:
        p = w.show_workflow("xcw", example=True)
        assert not p.problems(), p.problems()
        assert "-print_F" in p.argv()
        p.run_btn.click()
        assert wait(lambda: w.queue.current is not None, 30000)
        live = w._xcw_live
        assert isinstance(live, XcwMonitor) and w.results.currentIndex() == w.results.indexOf(live)
        live.timer.setInterval(100)
        seen = []  # (rows, job still running, progress text) at every redraw
        live.progress.connect(lambda t, f: seen.append((len(live.model.rows), w.queue.current is not None, t)))
        assert wait(lambda: len(live.model.rows) >= 2 or w.queue.jobs[0].get("ended"))
        live.select(1)  # chosen while it runs: still chosen, on the same tab, once it ended
        live.tabs.setCurrentIndex(1)
        assert wait(lambda: w.queue.jobs[0].get("ended"))
        assert w.queue.jobs[0]["status"] == "done", w.log.toPlainText()[-2000:]
        assert any(n and running for n, running, _ in seen), seen  # rows arrived while the job ran
        assert any(t.startswith("Step ") and t.count(" of 6, λ = ") for *_, t in seen), seen
        mon = next(w.results.widget(i) for i in range(w.results.count()) if isinstance(w.results.widget(i), XcwMonitor))
        assert mon is live and mon.sel == 1 and mon.tabs.currentIndex() == 1 and "λ 0.01" in mon.details.text()
        assert len(mon.model.rows) == 6 and mon.model.finished
        mon.select(5)
        assert mon.buttons["difference"].isEnabled() and mon.buttons["table"].isEnabled()
        assert (mon.folder / "NA2_0050000_Fcalc.txt").is_file() and len(mon.fofc.lines[1]["x"]) == 402
        mon.buttons["density"].click()
        assert wait(lambda: len(w.queue.jobs) == 2 and w.queue.jobs[1].get("ended"))
        rho = next(o for o in w.queue.jobs[1]["outputs"] if Path(o["path"]).name == "NA2_0050000_rho.cube")
        mon.buttons["difference"].click()
        assert wait(lambda: len(w.queue.jobs) == 3 and w.queue.jobs[2].get("ended"))
        assert w.queue.jobs[2]["status"] == "done", w.log.toPlainText()[-2000:]
        assert "overwritten" not in rho and Path(rho["path"]).is_file()  # the difference job leaves the step's density alone
        name = "NA2_0050000_minus_0000000_diff.cube"  # one map per step, named with its lambda
        key = next((k for k in w.scene.keys() if k.startswith(name)), None)
        assert key and w.scene.objs[key]["visible"]
        assert w.scene.objs[key]["layers"][0]["iso"] == 0.003
        o = next(o for o in w.queue.jobs[2]["outputs"] if Path(o["path"]).name == name)
        assert o["label"] == "Density change, λ = 0.05" and w.tree.items_for(o["path"])[0].text(0) == f"{o['label']} ({name})"
        assert sorted(p.name for p in mon.folder.glob("NA2_0050000_*") if p.suffix in (".wfn", ".cube")) == [name, "NA2_0050000_rho.cube"]
        first = (mon.folder / name).read_bytes()
        mon.select(1)
        mon.buttons["difference"].click()
        assert wait(lambda: len(w.queue.jobs) == 4 and w.queue.jobs[3].get("ended"))
        assert (mon.folder / name).read_bytes() == first and "overwritten" not in o  # the older entry still draws its own step
        assert (mon.folder / "NA2_0010000_minus_0000000_diff.cube").read_bytes() != first
        assert not any(w.scene.objs[k]["visible"] for k in w.scene.keys() if "_rho.cube" in k)
        assert (mon.folder / "NoSpherA2.log").read_text().count("Finished XCW") == 1  # the run log was not overwritten
        assert "results of an earlier fit" in p.problem.text() and p.run_btn.isEnabled()
        p.run_btn.click()  # a rerun in the same folder: the earlier step drawing goes
        assert wait(lambda: len(w.queue.jobs) == 5 and w._xcw_live is not mon, 30000)
        assert key not in w.scene.keys()
        assert wait(lambda: w.queue.jobs[4].get("ended"))
        old, new = w.queue.jobs[0], w.queue.jobs[4]
        assert all(o.get("overwritten") == new["title"] for o in old["outputs"] if Path(o["path"]).name.startswith(("NA2_", "NoSpherA2.log")))
        assert not any("overwritten" in o for o in new["outputs"])
    finally:
        w.close()


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_a_scan_stopped_at_the_target_is_finished_with_the_completed_steps(tmp_path):
    from nosgui.main import Main
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    s.setValue("xcw/target_goof", 4.2)  # the example's GooF: 5.60, 4.53, 4.11, 3.85, 3.66, 3.52 at λ 0 … 0.05
    s.setValue("xcw/stop_at_target", True)
    w = Main(s, tmp_path / "data", DLL)
    w.resize(1500, 950)
    w.show()
    try:
        p = w.show_workflow("xcw", example=True)
        wait(lambda: False, 500)
        w.bottom_dock.show()
        w.resizeDocks([w.bottom_dock], [250], QtCore.Qt.Vertical)  # the short default the monitor was cut off in
        wait(lambda: False, 300)
        before = w.bottom_dock.height()
        p.run_btn.click()
        assert wait(lambda: w.queue.current is not None, 30000)
        live = w._xcw_live
        assert live.stop_at.isChecked() and live.target.value() == 4.2
        assert wait(lambda: w.queue.jobs[0].get("ended"))
        j = w.queue.jobs[0]
        assert j["status"] == "stopped", (j["status"], j.get("error"), w.log.toPlainText()[-2000:])
        assert j["stopped"].startswith("Stopped at λ = 0.02: GooF 4.11 reached the target 4.2. The step that was running "
                                       "(λ = 0.03) was ended and has no files."), j["stopped"]
        names = {Path(o["path"]).name for o in j["outputs"]}
        for lam in (0, 0.01, 0.02):
            assert {f"{tag(lam)}{e}" for e in (".wfn", ".tscb", ".fchk", "_Fcalc.txt")} <= names, names
        assert not any(n.startswith(tag(0.03)) for n in names), names
        node = w.tree.jobs[j["id"]]  # one folded node per step, its GooF beside it
        steps = [node.child(i) for i in range(node.childCount()) if node.child(i).text(0).startswith("λ")]
        assert [(s.text(0), s.text(1), s.isExpanded()) for s in steps] == [
            ("λ = 0", "GooF 5.60", False), ("λ = 0.01", "GooF 4.53", False), ("λ = 0.02", "GooF 4.11", False)]
        assert all(s.childCount() == 4 for s in steps)
        scf = next(o["path"] for o in j["outputs"] if Path(o["path"]).name == "SCF.log")
        log = w.tree.items_for(scf)[0].data(0, QtCore.Qt.UserRole)[1]  # opened from the tree: a new monitor
        again = w.open_view(log)
        assert again is not live and len(again.model.planned) == 6, log  # the planned scan from the command line's settings
        assert p.job == "done" and "Stopped at λ = 0.02" in p.findChild(QtWidgets.QLabel, "resultStatus").text()
        assert w.step.text().startswith("Stopped: ")
        mon = next(w.results.widget(i) for i in range(w.results.count()) if isinstance(w.results.widget(i), XcwMonitor))
        assert mon is live and len(mon.model.rows) == 3 and mon.model.running() is None and mon.status.text() == j["stopped"]
        mon.select(2)
        assert mon.buttons["density"].isEnabled() and mon.buttons["table"].isEnabled()
        # room: half the window for the monitor, nearly all with "Larger", the earlier height back for another task
        assert before < 0.45 * w.height() and w.bottom_dock.height() >= 0.45 * w.height(), (before, w.bottom_dock.height())
        mon.larger.click()
        # (all but the 3D view's smallest height, toolbar and status bar: 687 of 950 px)
        assert wait(lambda: w.bottom_dock.height() >= 0.65 * w.height(), 3000) and mon.larger.text() == "Smaller"
        w.show_workflow("maps")
        assert wait(lambda: abs(w.bottom_dock.height() - before) <= 2, 3000), (before, w.bottom_dock.height())
    finally:
        w.close()


def test_an_excited_state_fit_shows_no_lambda_scan():
    m = XcwLog([0.0], single=True)
    m.ended = False
    m.line("Starting XCW SCF solver with lambda = 0.00000")
    assert m.progress() == ("Excited-state fit: Hartree-Fock, the excited states, then their population", 0.0)
    m.line("XCW excited-state population p 0.314095")
    assert m.progress()[1] == 1.0 and m.progress()[0].endswith("done") and m.time_left() is None

