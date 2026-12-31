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


def test_a_bar_being_drawn_is_reported_as_progress(tmp_path):
    # as progress_bar.cpp writes it: a title line, then "[" + fill rewritten in place, flushed per step
    r = Runner()
    bars, chunks = [], []
    r.progress.connect(lambda t, f: bars.append((t, f)))
    r.output.connect(chunks.append)
    r.log, r.old, r.pos, r.bar, r.job = tmp_path / "job.log", None, 0, None, {"started": time.time()}
    head = "Reading sucrose.gbw\n[" + "Calculating Scattering Factors".center(61) + "]\n"
    for n in (10, 40):
        r.log.write_bytes((head + "[" + "=" * n).encode())
        r._poll()
    assert bars == [("Calculating Scattering Factors", 9 / 60), ("Calculating Scattering Factors", 39 / 60)]
    assert "".join(chunks) == head  # the bar's line only once it ends


def test_the_log_comes_in_clean_lines(tmp_path):
    # ri_fit on sucrose. dusk-bite 9202b109 no longer draws the Eri3c bar this test used to catch, and its table bars
    # ("Generating scattering factors...", "Calculating Scattering Factors") reach the log complete on an idle machine
    # (traced at 10 ms: nothing is written during the 0.5 s Fourier transform of d_min 0.3 -acc 4, then title and full
    # bar at once), as no job tried does with an open bar; the progress itself is tested above
    for f in ("sucrose.gbw", "sucrose.cif"):
        shutil.copy(REPO / "tests/RI_Test_2" / f, tmp_path)
    r = Runner()
    r.proc.readyReadStandardOutput.disconnect()  # keep the worker's stdout out of the comparison with the file
    r.proc.readyReadStandardOutput.connect(r.proc.readAllStandardOutput)
    chunks, records = [], []
    r.output.connect(chunks.append)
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
    assert "[               Generating scattering factors...              ]\r\n[" + "#" * 61 + "] 100%" in text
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
    assert ja["crashed"] and ja["log"] == long / "NoSpherA2.log" and ja["outputs"] == []  # a cancelled cube is cut short
    assert jb["code"] == 0 and any(Path(o["path"]).name == "epoxide_rho.cube" for o in jb["outputs"])
    assert not any(Path(o["path"]).name == "epoxide_rho.cube" for o in jc["outputs"])
    assert jc["code"] != 0 and not jc["crashed"] and "does not exist" in jc["error"]
    q.clear_finished()
    assert q.jobs == []


def test_a_missing_folder_is_refused_before_queueing(tmp_path):
    q = JobQueue()
    with pytest.raises(ValueError, match="does not exist"):
        q.add(DLL, tmp_path / "missing", ["-wfn", "epoxide.gbw", "-rho"], "first")
    with pytest.raises(ValueError, match="does not exist"):
        q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-out", "nofolder/job.log"], "log")
    assert q.jobs == []


def test_a_folder_gone_while_queued_fails_the_job_and_the_queue_goes_on(tmp_path):
    gone, good = tmp_path / "gone", tmp_path / "good"
    for d in (gone, good):
        d.mkdir()
        shutil.copy(EPOXIDE, d)
    q = JobQueue()
    fin = []
    q.jobFinished.connect(lambda j: fin.append((j["title"], j["status"], j["error"])))
    q.add(DLL, good, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"], "zero")
    q.add(DLL, gone, ["-wfn", "epoxide.gbw", "-rho"], "first")
    q.add(DLL, good, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"], "second")
    shutil.rmtree(gone)
    assert wait(lambda: len(fin) == 3, 60000), fin
    assert [f[:2] for f in fin] == [("zero", "done"), ("first", "failed"), ("second", "done")]
    assert fin[1][2] == f"The working folder {gone} does not exist (any more)."


def test_a_worker_that_cannot_start_fails_the_job_and_cancel_still_works(tmp_path, monkeypatch):
    import nosgui.worker
    shutil.copy(EPOXIDE, tmp_path)
    monkeypatch.setattr(nosgui.worker, "command", lambda: [str(tmp_path / "no_python.exe"), "-m", "x"])
    q = JobQueue()
    fin = []
    q.jobFinished.connect(lambda j: fin.append((j["title"], j["status"], j["error"])))
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho"], "first")
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho"], "second")
    assert wait(lambda: len(fin) == 2, 20000), fin
    assert [f[:2] for f in fin] == [("first", "failed"), ("second", "failed")]
    assert fin[0][2].startswith("The worker process could not be started")
    c = q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho"], "cancelled")
    q.cancel(c)
    assert wait(lambda: len(fin) == 3, 20000) and fin[2][1] == "cancelled" and q.current is None


def test_a_json_py_in_the_job_folder_is_not_imported(tmp_path):
    from test_worker import plant
    shutil.copy(EPOXIDE, tmp_path)
    marks = plant(tmp_path)
    q = JobQueue()
    fin = []
    q.jobFinished.connect(fin.append)
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"], "shadow")
    assert Path(q.runner.proc.workingDirectory()) != tmp_path  # started outside the job folder
    assert not q.runner.proc.processEnvironment().contains("PYTHONPATH")
    assert wait(lambda: fin, 60000)
    assert fin[0]["status"] == "done", fin[0]["error"]
    assert not any(m.exists() for m in marks)


def test_a_second_table_run_keeps_the_first_table_under_a_numbered_name(tmp_path):
    shutil.copy(EPOXIDE, tmp_path)
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.cif", tmp_path)
    (tmp_path / "experimental_1.tscb").write_bytes(b"older")  # numbers already taken are skipped
    q = JobQueue()
    fin = []
    q.jobFinished.connect(fin.append)
    table = ["-wfn", "epoxide.gbw", "-cif", "epoxide.cif", "-dmin", "1.5", "-acc", "0"]
    q.add(DLL, tmp_path, table, "first")
    assert wait(lambda: fin, 120000) and fin[0]["status"] == "done", fin[0]["error"]
    first = (tmp_path / "experimental.tscb").read_bytes()
    q.add(DLL, tmp_path, [*table, "-becke"], "second")
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"], "no table")
    q.add(DLL, tmp_path, ["-tscb", "experimental.tscb"], "reads the table")
    assert wait(lambda: len(fin) == 4, 120000) and [j["status"] for j in fin] == ["done"] * 4, [j["error"] for j in fin]
    assert (tmp_path / "experimental_2.tscb").read_bytes() == first and (tmp_path / "experimental_1.tscb").read_bytes() == b"older"
    assert (tmp_path / "experimental.tscb").read_bytes() != first
    kept = [o for o in fin[1]["outputs"] if o["path"].name == "experimental_2.tscb"]
    assert kept and kept[0]["label"] == "Earlier table, kept as experimental_2.tscb"
    # the first job's record (the queue's, which Results reads) follows its own table, not the second job's
    tables = [o for o in q.jobs[0]["outputs"] if o["path"].suffix == ".tscb" and o["path"].name != "experimental_1.tscb"]
    assert [o["path"].name for o in tables] == ["experimental_2.tscb"] and "later run" in tables[0]["note"], tables
    assert not (tmp_path / "experimental_3.tscb").exists()  # the -rho job and the converter (input named) moved nothing
    assert (tmp_path / "experimental.tsc").exists() and not any("kept" in o["label"] for j in fin[2:] for o in j["outputs"])


def test_env_is_merged_into_the_childs_environment():
    r = Runner(env={"DUSK_BASIS_DIR": "x/basis"})
    e = r.proc.processEnvironment()
    assert e.value("DUSK_BASIS_DIR") == "x/basis" and e.contains("PATH")


def test_only_jobs_that_write_a_table_set_the_earlier_one_aside(tmp_path):
    from nosgui.runner import set_aside
    (tmp_path / "experimental.tscb").write_bytes(b"old")
    for argv in (["-wfn", "a.gbw", "-rho"], ["-eli_analysis", "a.fchk"], ["-wfn", "a.gbw", "-cif", "a.cif"],
                 ["-tscb", "x.tsc"], ["-merge", "a.tsc", "b.tsc"]):
        assert set_aside(tmp_path, argv) == {}, argv
        assert (tmp_path / "experimental.tscb").read_bytes() == b"old"
    for argv in (["-wfn", "a.gbw", "-cif", "a.cif", "-dmin", "0.8"], ["-occ", "w.toml", "-cif", "a.cif", "-hkl", "a.hkl"]):
        moved = set_aside(tmp_path, argv)
        assert list(moved) == [tmp_path / "experimental.tscb"], argv
        moved[tmp_path / "experimental.tscb"].rename(tmp_path / "experimental.tscb")


def _boom(*a, **k):
    raise PermissionError(13, "file in use")


@pytest.mark.parametrize("fault", ["classify_outputs", "error_summary", "read_log", "log open", "backup rename"])
def test_a_fault_while_collecting_results_still_ends_the_job_and_the_queue_goes_on(tmp_path, monkeypatch, fault):
    import builtins, nosgui.results as results
    shutil.copy(EPOXIDE, tmp_path)
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.cif", tmp_path)
    (tmp_path / "experimental.tscb").write_bytes(b"old")
    q = JobQueue()
    fin, done = [], []
    q.jobFinished.connect(fin.append)
    q.runner.done.connect(lambda *a: done.append(a))
    # error_summary/read_log only run for a failed job: the first job fails (missing cif), the others succeed
    bad = ["-wfn", "epoxide.gbw", "-cif", "missing.cif", "-dmin", "1.5", "-out", "bad.log"]
    q.add(DLL, tmp_path, bad if fault in ("error_summary", "read_log") else
          ["-wfn", "epoxide.gbw", "-cif", "epoxide.cif", "-dmin", "1.5", "-acc", "0"], "faulty")
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5", "-radius", "2.0"], "next")
    assert wait(lambda: q.runner.proc.state() == QtCore.QProcess.Running, 60000)
    if fault == "log open":
        real_open = builtins.open
        monkeypatch.setattr(builtins, "open", lambda f, *a, **k: _boom() if str(f).endswith(".log") else real_open(f, *a, **k))
    elif fault == "backup rename":
        monkeypatch.setattr(Path, "rename", _boom)
        monkeypatch.setattr(Path, "replace", _boom)
        monkeypatch.setattr(q.runner, "_put_back", _boom)
    else:
        monkeypatch.setattr(results, fault, _boom)
    assert wait(lambda: fin, 120000), "the faulty job never ended"
    monkeypatch.undo()
    assert wait(lambda: len(fin) == 2, 120000), "the queue did not move on"
    if fault == "log open":  # a locked log only stops the streaming
        assert fin[0]["status"] == "done" and fin[0]["outputs"], fin[0]
    else:
        assert fin[0]["status"] == "failed" and fin[0]["ended"] and isinstance(fin[0]["error"], str), fin[0]
    assert fin[1]["status"] == "done", fin[1]["error"]
    assert len(done) == 2 and q.current is None and not q.runner.timer.isActive()


def test_a_failed_table_job_gives_the_earlier_table_back(tmp_path):
    from nosgui.runner import Runner, set_aside
    QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    (tmp_path / "experimental.tscb").write_bytes(b"old")
    r = Runner()
    r.kept = set_aside(tmp_path, ["-wfn", "a.gbw", "-cif", "a.cif", "-dmin", "0.8"])
    (tmp_path / "experimental.tscb").write_bytes(b"half")  # written before the job failed
    assert r._put_back(failed=True) == []
    assert (tmp_path / "experimental.tscb").read_bytes() == b"old"
    assert (tmp_path / "experimental_failed.tscb").read_bytes() == b"half" and not (tmp_path / "experimental_1.tscb").exists()


class FakeRunner(QtCore.QObject):
    """Runner without a worker: a job runs until the test calls end()."""
    output = QtCore.Signal(str)
    detail = QtCore.Signal(str)
    progress = QtCore.Signal(str, float)
    done = QtCore.Signal(int, bool)
    finished = QtCore.Signal(dict)

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.job, self.started, self.env = None, [], None
        self.proc = types.SimpleNamespace(waitForFinished=lambda ms: True,  # the window waits on it when closed
                                          processEnvironment=lambda: None, setProcessEnvironment=lambda e: None)

    def set_env(self, env):
        pass

    def running(self):
        return bool(self.job) and self.job["ended"] is None

    def start(self, dll, cwd, argv, title="", stage=()):
        self.started.append(title)
        self.job = {"title": title, "argv": list(argv), "cwd": Path(cwd), "log": Path(cwd, "NoSpherA2.log"),
                    "started": time.time(), "ended": None, "code": None, "crashed": False, "outputs": [], "error": None,
                    "stopped": None}

    def end(self, code=0):
        self.job.update(ended=time.time(), code=code)
        self.done.emit(code, False)
        self.finished.emit(self.job)

    def cancel(self):
        self.end(-1)

    def stop(self, reason):
        self.job["stopped"] = reason
        self.end(0)


def test_a_job_added_first_runs_before_those_waiting(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    q = JobQueue()
    for t in ("scf a", "scf b"):
        q.add(DLL, tmp_path, ["-occ", f"{t}.toml"], t)
    q.jobFinished.connect(lambda j: j["title"] == "scf a" and q.add(DLL, tmp_path, ["-wfn", "a.owf.fchk"], "task a", first=True))
    q.runner.end()
    assert wait(lambda: q.current and q.current["title"] == "task a", 5000), [j["title"] for j in q.jobs]
    assert [j["title"] for j in q.jobs] == ["scf a", "task a", "scf b"]


def test_a_job_added_while_one_finishes_starts_after_every_slot_ran(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    q = JobQueue()
    q.add(DLL, tmp_path, ["-rho"], "a")
    q.add(DLL, tmp_path, ["-do_XCW"], "fit")
    seen = []
    q.jobFinished.connect(lambda j: j["title"] == "a" and q.add(DLL, tmp_path, ["-elf"], "c"))
    q.jobFinished.connect(lambda j: seen.append(q.current))  # a later slot: nothing has started yet
    q.runner.end()
    assert seen == [None]
    assert wait(lambda: q.current and q.current["title"] == "fit", 5000) and q.runner.started == ["a", "fit"]


def test_a_job_started_now_runs_beside_the_running_one(tmp_path):
    long, quick = tmp_path / "long", tmp_path / "quick"
    for d in (long, quick):
        d.mkdir()
        shutil.copy(EPOXIDE, d)
    q = JobQueue(env={"OMP_NUM_THREADS": "2"})
    finished, overlaps = [], []
    q.jobStarted.connect(lambda j: overlaps.append(len(q.running_jobs())))
    q.jobFinished.connect(lambda j: finished.append((j["title"], j["status"], j.get("beside", False))))
    a = q.add(DLL, long, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.03", "-radius", "5"], "long")
    q.add(DLL, quick, ["-wfn", "epoxide.gbw", "-rho", "-out", "job.log"], "quick", now=True)
    q.add(DLL, quick, ["-wfn", "epoxide.gbw", "-elf", "-out", "elf.log"], "queued")  # without now: waits
    q.add(DLL, long, ["-wfn", "epoxide.gbw", "-lap", "-out", "lap.log"], "same folder", now=True)  # would share its files: waits
    assert q.jobs[-1]["status"] == "queued" and q.busy_folder(long) and not q.busy_folder(tmp_path)
    q.cancel(q.jobs[-1]["id"])
    assert [j["status"] for j in q.jobs] == ["running", "running", "queued"] and overlaps == [1, 2]
    assert wait(lambda: finished, 120000) and finished[0] == ("quick", "done", True)
    assert q.current["id"] == a and q.side == {}  # the long one still runs, the side worker is gone
    q.cancel(a)
    assert wait(lambda: len(finished) == 3, 120000), finished
    assert finished[1:] == [("long", "cancelled", False), ("queued", "done", False)]


def test_the_queue_does_not_start_a_job_in_a_folder_where_a_job_beside_it_runs(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    q = JobQueue()
    q.add(DLL, b, ["-wfn", "x.gbw", "-rho"], "queue job in b")
    q.add(DLL, a, ["-wfn", "x.gbw", "-rho"], "beside in a", now=True)
    q.add(DLL, a, ["-wfn", "x.gbw", "-elf"], "queued for a")
    q.add(DLL, tmp_path, ["-wfn", str(a / "x.gbw"), "-lap"], "reads a's folder", now=True)  # its -wfn folder is busy
    assert [j["status"] for j in q.jobs] == ["running", "running", "queued", "queued"]
    q.runner.end(0)
    QtCore.QCoreApplication.processEvents()
    assert [j["status"] for j in q.jobs][:3] == ["done", "running", "queued"]  # waits for the job beside it in a
    q.side[q.jobs[1]["id"]].end(0)
    for _ in range(5):
        QtCore.QCoreApplication.processEvents()
    assert q.jobs[2]["status"] == "running"


def test_a_finished_job_writes_its_run_record(tmp_path, monkeypatch):
    import hashlib, json
    from nosgui.runner import library_sha256, methods_sentence, record_path
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    (tmp_path / "s.txt").write_text("basis def2-svp\n")
    q = JobQueue()
    id = q.add(DLL, tmp_path, ["-XCW_settings", "s.txt", "-cif", "a.cif", "-do_XCW"], "XCW fit")
    q.jobs[0]["task"] = {"id": "xcw", "title": "X-ray constrained wavefunction", "inputs": {"cif": "a.cif"}, "options": {}}
    (tmp_path / "NoSpherA2.log").write_text("banner\nThis Executable was built on: Dec 21 2026 dusk-bite\nrest\n")
    q.runner.end(0)
    j = next(j for j in q.jobs if j["id"] == id)
    assert j["record"] == record_path(j) and j["record"].parent == tmp_path
    assert j["record"].name.startswith("NoSpherA2.") and j["record"].name.endswith(f"-{id}.run.json")
    rec = json.loads(j["record"].read_text(encoding="utf-8"))
    assert rec["argv"][:5] == ["-XCW_settings", "s.txt", "-cif", "a.cif", "-do_XCW"] and rec["cwd"] == str(tmp_path)
    assert rec["status"] == "done" and rec["code"] == 0 and rec["started"] and rec["ended"] and rec["gui_version"]
    assert rec["task"]["id"] == "xcw" and rec["xcw_settings"] == "basis def2-svp\n" and "dusk_toml" not in rec
    assert rec["library"] == str(DLL) and rec["library_build"] == "Dec 21 2026 dusk-bite"
    assert rec["library_sha256"] == library_sha256(DLL) == hashlib.sha256(DLL.read_bytes()).hexdigest()
    assert methods_sentence(rec) == ("“X-ray constrained wavefunction” was run with NoSpherA2 (Dec 21 2026 dusk-bite, "
                                     f"library SHA-256 {rec['library_sha256'][:16]}).")


def test_the_methods_sentence_says_only_what_the_record_holds():
    from nosgui.runner import methods_sentence
    tsc = {"title": "Form factors", "argv": ["-wfn", "m.r2scan.owf.fchk", "-cif", "m.cif", "-hkl", "m.hkl", "-acc", "2"],
           "library_sha256": "ab" * 32, "task": {"title": "Form factors for a refinement", "options": {
               "source": "dusk", "dusk_method": "r2scan", "dusk_basis": "def2-tzvp", "partition": "hirshfeld"}}}
    assert methods_sentence(tsc) == ("Aspherical form factors were computed with NoSpherA2 (library SHA-256 "
                                     "abababababababab), from a r²SCAN/def2-tzvp wavefunction computed with DUSK (density fitting), "
                                     "Hirshfeld partition, integration accuracy 2.")
    # no task (All options): no Hirshfeld claim without the task's choice, the file named instead of DUSK
    bare = {"title": "All options", "argv": ["-wfn", "x/m.gbw", "-cif", "m.cif", "-dmin", "0.8", "-mbis", "-twin", "1 0 0"]}
    assert methods_sentence(bare) == ("Aspherical form factors were computed with NoSpherA2, from the wavefunction m.gbw, "
                                      "MBIS partition, with twin laws.")
    scf = {"title": "DUSK", "argv": ["-occ", "m.toml"], "dusk_toml": '[scf]\nmethod = "pbe0"\nbasis = "def2-svp"\n'}
    assert methods_sentence(scf) == "The wavefunction was computed at the PBE0/def2-svp level with DUSK in NoSpherA2."
    scf["dusk_toml"] += 'df-basis = "def2-universal-jkfit"\n'
    assert methods_sentence(scf).endswith("with DUSK in NoSpherA2, with density fitting (def2-universal-jkfit).")
    cosx = "with COSX exchange (grid 1) and density fitting of the Coulomb part (def2-universal-jkfit)."
    ran = {**scf, "dusk_options": "cosx grid 1, RI-J with def2-universal-jkfit"}
    assert methods_sentence(ran).endswith(cosx)
    assert methods_sentence({**scf, "dusk_toml": scf["dusk_toml"] + 'jk = "cosx"\n'}).endswith(cosx)
    assert methods_sentence({**scf, "dusk_toml": scf["dusk_toml"] + 'jk = "exact"\n'}).endswith("with DUSK in NoSpherA2.")
    assert "COSX" not in methods_sentence({**ran, "dusk_toml": ran["dusk_toml"].replace("pbe0", "r2scan")})  # it has no exact exchange
    tsc["task"]["dusk_toml"] = 'jk = "cosx"\n'
    assert "computed with DUSK (COSX exchange, density fitting)" in methods_sentence(tsc)


def test_an_occ_input_elsewhere_has_its_outputs_collected(tmp_path):
    """The wavefunction is written beside the .toml, not into the working folder."""
    import time
    from nosgui.runner import Runner, job_folders
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    (a / "w.owf.fchk").write_text("made")
    r = Runner()
    r.log, r.old, r.stdout = b / "NoSpherA2.log", None, ""
    r.log.write_text("ran")
    r.job = {"cwd": b, "argv": ["-occ", str(a / "w.toml")], "started": time.time() - 60, "stopped": None}
    r._poll = lambda final=False: None
    assert {Path(o["path"]) for o in r._collect(0, False)} >= {a / "w.owf.fchk"}
    assert job_folders(b, ["-occ", "../a/w.toml"]) == job_folders(a, []) | job_folders(b, [])


def test_a_run_that_ends_well_without_writing_its_log_has_failed(tmp_path, monkeypatch):
    """The library returns 0 from a folder it may not write to: no log, no files. That is not "Finished"."""
    import nosgui.worker
    monkeypatch.setattr(nosgui.worker, "command", lambda: [sys.executable, "-c", "import sys; sys.stdin.read()"])
    q = JobQueue()
    fin = []
    q.jobFinished.connect(fin.append)
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho"], "nothing written")
    assert wait(lambda: fin, 30000)
    assert fin[0]["status"] == "failed" and fin[0]["outputs"] == []
    assert fin[0]["error"].startswith("NoSpherA2 ended without writing its log (NoSpherA2.log)") and str(tmp_path) in fin[0]["error"]
    (tmp_path / "NoSpherA2.log").write_text("an earlier run's")  # left untouched: the same
    q.add(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-rho"], "again")
    assert wait(lambda: len(fin) == 2, 30000) and fin[1]["status"] == "failed"


def test_outputs_and_log_a_later_job_wrote_anew_are_marked_with_its_title(tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    log, xyzq, mine, elsewhere = tmp_path / "NoSpherA2.log", tmp_path / "m.xyzq", tmp_path / "m_rho.cube", tmp_path / "b/m.xyzq"
    elsewhere.parent.mkdir()
    out = lambda p: {"kind": "log", "path": p, "label": p.name}
    q = JobQueue()

    def run(cwd, title, files, code=0, listed=True):
        q.add(DLL, cwd, ["-wfn", "m.wfn"], title)
        assert wait(lambda: q.current is not None and q.current["title"] == title, 5000)
        for f in files:
            f.write_text(title)
            os.utime(f, (time.time() + 0.01,) * 2)  # (a coarse file-system clock)
        time.sleep(0.02)
        q.runner.job["outputs"] = [out(f) for f in files] if listed else []
        q.runner.end(code)
        return q.ended[-1]
    first = run(tmp_path, "MBIS", [log, xyzq, mine])
    other = run(elsewhere.parent, "other folder", [elsewhere])
    assert not any("overwritten" in o for o in first["outputs"] + other["outputs"])
    q.clear_finished()  # their nodes stay in the Project tree
    second = run(tmp_path, "Becke", [log, xyzq])
    assert [o.get("overwritten") for o in first["outputs"]] == ["Becke", "Becke", None] and first["overwritten"] == "Becke"
    assert not any("overwritten" in x for x in [second, *second["outputs"], other, *other["outputs"]])
    run(tmp_path, "failed", [log], code=1, listed=False)  # lists nothing, but wrote the log
    assert [o.get("overwritten") for o in second["outputs"]] == ["failed", None]


def test_the_methods_sentence_names_the_salted_model():
    from nosgui.runner import methods_sentence
    table = {"title": "Form factors", "argv": ["-wfn", "x/cys_from_cif.xyz", "-cif", "c.cif", "-hkl", "c.hkl", "-SALTED", "m/Combo_v5", "-mbis", "-acc", "2"],
             "task": {"title": "Form factors for a refinement", "options": {"source": "salted", "partition": "mbis"}}}
    said = ("Aspherical form factors were computed with NoSpherA2, from an electron density predicted by the SALTED model Combo_v5 "
            "for cys_from_cif.xyz.")
    assert methods_sentence(table) == said
    table["argv"].remove("-mbis")
    table["task"]["options"]["partition"] = "hirshfeld"
    assert methods_sentence(table) == said
    qtaim = {"title": "QTAIM", "argv": ["-qtaim", "a.xyz", "-SALTED", "m/Combo_v5", "-acc", "1"]}
    assert methods_sentence(qtaim) == ("“QTAIM” was run with NoSpherA2, from an electron density predicted by the SALTED model Combo_v5, "
                                       "integration accuracy 1.")
    surface = {"title": "Surface", "argv": ["-hirshfeld_surface", "a.xyz", "b.xyz", "-SALTED", "m/Combo_v5"]}
    assert methods_sentence(surface) == ("“Surface” was run with NoSpherA2, with the electrostatic potential from an electron density predicted by "
                                         "the SALTED model Combo_v5.")
