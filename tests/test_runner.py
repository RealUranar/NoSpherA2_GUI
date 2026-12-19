import os, shutil, sys, time, types
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6 import QtCore, QtWidgets
from test_worker import DLL, REPO
from nosgui.runner import JobQueue, Runner

pytestmark = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
EPOXIDE = REPO / "tests/epoxide_gbw/epoxide.gbw"


def _fake_results():
    """Stand-in until results.py lands: bar = last line under a "[ title ]" line, error = last log line."""
    def parse_progress(tail):
        lines = tail.splitlines()
        if len(lines) > 1 and lines[-1].startswith("[") and "]" not in lines[-1] and lines[-2].endswith("]"):
            return lines[-2].strip("[] "), (len(lines[-1]) - 1) / (len(lines[-2]) - 2)

    def error_summary(log):
        return next((l.strip() for l in reversed(log.splitlines()) if l.strip()), None)

    def classify_outputs(folders, since):
        return [{"kind": "other", "path": p, "label": p.name} for d in folders for p in Path(d).iterdir()
                if p.is_file() and p.stat().st_mtime >= since]
    return types.SimpleNamespace(parse_progress=parse_progress, error_summary=error_summary,
                                 classify_outputs=classify_outputs)


@pytest.fixture(autouse=True)
def app(monkeypatch):
    try:
        import nosgui.results  # noqa: F401
    except ImportError:
        monkeypatch.setitem(sys.modules, "nosgui.results", _fake_results())
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # a later GUI test in the same process needs widgets


def wait(cond, ms):
    end = time.time() + ms / 1000
    while not cond() and time.time() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
    return cond()


def test_bar_is_reported_as_progress_and_the_log_comes_in_clean_lines(tmp_path):
    # ri_fit on sucrose: the Eri3c bar is drawn for ~1.5 s on a fast GPU machine, the whole job ~2-4 s
    for f in ("sucrose.gbw", "sucrose.cif"):
        shutil.copy(REPO / "tests/RI_Test_2" / f, tmp_path)
    r = Runner()
    r.proc.readyReadStandardOutput.disconnect()  # keep the worker's stdout out of the comparison with the file
    r.proc.readyReadStandardOutput.connect(r.proc.readAllStandardOutput)
    chunks, bars, records = [], [], []
    r.output.connect(chunks.append)
    r.progress.connect(lambda t, f: bars.append((t, f)))
    r.finished.connect(records.append)
    r.start(DLL, tmp_path, ["-wfn", "sucrose.gbw", "-cif", "sucrose.cif", "-dmin", "0.8", "-ri_fit", "combo_basis_fit",
                            "-out", "job.log"], title="sucrose")
    assert wait(lambda: records, 120000)
    rec, text = records[0], "".join(chunks)
    assert rec["code"] == 0 and not rec["crashed"] and rec["error"] is None and rec["title"] == "sucrose"
    assert rec["log"] == tmp_path / "job.log" and rec["started"] <= rec["ended"]
    assert text == (tmp_path / "job.log").read_bytes().decode(errors="replace")
    assert all(c.endswith("\n") for c in chunks[:-1])
    assert all(l.count("[") < 2 for l in text.splitlines()), "a bar drawn twice on one line"
    assert any(0 < f < 1 for _, f in bars), bars
    assert any("experimental.tscb" in str(o["path"]) for o in rec["outputs"])


def test_queue_runs_one_at_a_time_and_survives_cancel_and_failure(tmp_path):
    long, quick = tmp_path / "long", tmp_path / "quick"
    for d in (long, quick):
        d.mkdir()
        shutil.copy(EPOXIDE, d)
    q = JobQueue(env={"OMP_NUM_THREADS": "2"})  # the long job must not finish before the cancel
    started, finished, overlaps = [], [], []
    q.jobStarted.connect(lambda j: (started.append(j["title"]), overlaps.append(sum(x["status"] == "running" for x in q.jobs))))
    q.jobFinished.connect(lambda j: finished.append((j["title"], j["status"])))
    a = q.add(DLL, long, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.03", "-radius", "5"], "long")
    b = q.add(DLL, quick, ["-wfn", "epoxide.gbw", "-rho", "-out", "job.log"], "quick")
    c = q.add(DLL, quick, ["-wfn", "does_not_exist.gbw", "-rho", "-out", "bad.log"], "bad")
    d = q.add(DLL, quick, ["-wfn", "epoxide.gbw", "-elf"], "dropped")
    assert [j["status"] for j in q.jobs] == ["running", "queued", "queued", "queued"]
    q.cancel(d)
    assert [j["id"] for j in q.jobs] == [a, b, c]
    with pytest.raises(ValueError):
        q.add(DLL, quick, ["-wfn", "epoxide.gbw", "-out"], "no name")
    assert len(q.jobs) == 3
    QtCore.QTimer.singleShot(1500, lambda: q.cancel(a))
    assert wait(lambda: len(finished) == 3, 120000), finished
    assert started == ["long", "quick", "bad"] and overlaps == [1, 1, 1]
    assert finished == [("long", "cancelled"), ("quick", "done"), ("bad", "failed")]
    ja, jb, jc = q.jobs
    assert ja["crashed"] and ja["log"] == long / "NoSpherA2.log"
    assert jb["code"] == 0 and any(Path(o["path"]).name == "epoxide_rho.cube" for o in jb["outputs"])
    assert not any(Path(o["path"]).name == "epoxide_rho.cube" for o in jc["outputs"])
    assert jc["code"] != 0 and not jc["crashed"] and "does not exist" in jc["error"]
    q.clear_finished()
    assert q.jobs == []


def test_env_is_merged_into_the_childs_environment():
    r = Runner(env={"OCC_DATA_PATH": "x/share"})
    e = r.proc.processEnvironment()
    assert e.value("OCC_DATA_PATH") == "x/share" and e.contains("PATH")
