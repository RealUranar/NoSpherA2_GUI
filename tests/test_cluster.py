"""Tasks on the compute cluster, against a stand-in for JobDesk: no network, no Slurm."""
import json, os, shutil, sys, threading, types
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6 import QtCore, QtWidgets
from nosgui import cluster
from nosgui.project import example_root
from nosgui.workflow import EXAMPLES
from test_app import wait

LOG = "This Executable was built on: Dec 15 2026 16:02:23 from git commit 5322d3de\nProperties calculation done!\n"


class JobDeskError(Exception):
    pass


class Unreachable(JobDeskError):
    pass


class Stopped(JobDeskError):
    pass


class FakeCluster:
    """What JobDesk's Cluster does, with a folder for the cluster; `fail` is raised by the next calls of that name."""
    def __init__(self, root):
        self.lock = threading.Lock()
        self.root, self.made, self.fail, self.calls, self.lose_answer = root, {}, {}, [], False

    def _call(self, name):
        self.calls.append(name)
        if e := self.fail.get(name):
            raise e

    def job_types(self):
        self._call("job_types")
        return [{"id": "nosphera2", "fields": [
            {"name": "args", "label": "Options", "type": "text"}, {"name": "data", "label": "Files", "type": "files"},
            {"name": "version", "label": "Version", "type": "choice", "choices": ["12_26", "10_26"], "default": "12_26"},
            {"name": "cpus", "label": "CPUs", "type": "int", "default": 8, "min": 1, "max": 92},
            {"name": "time", "label": "Time limit", "type": "time", "default": "04:00:00"}]}]

    def submit(self, *a, **k):
        with self.lock:
            return self._submit(*a, **k)

    def _submit(self, kind, name, values, request=None, progress=None, stop=None):
        self._call("submit")
        if stop.is_set():
            raise Stopped("Stopped.")
        for n, j in self.made.items():
            if j["request"] == request:
                return n
        n = str(100 + len(self.made))
        d = self.root / n
        d.mkdir(parents=True)
        for k, p in values["data"].items():
            shutil.copy(p, d / k)
        self.made[n] = {"id": n, "request": request, "state": "PENDING", "finished": False, "args": values["args"], "values": values, "dir": d}
        if self.lose_answer:
            self.lose_answer = False
            raise Unreachable("The connection broke.")
        return n

    def jobs(self, everybody=False, days=30):
        self._call("jobs")
        return list(self.made.values())

    def status(self, numbers):
        self._call("status")
        return {n: self.made[n] for n in numbers if n in self.made}

    def tail(self, numbers):
        return {n: "line one\nline two\n" for n in numbers}

    def cancel(self, n):
        self._call("cancel")
        self.made[n].update(state="CANCELLED", finished=True)

    def files(self, n):
        self._call("files")
        return [{"name": p.name, "size": p.stat().st_size} for p in self.made[n]["dir"].iterdir()]

    def fetch(self, n, folder, names=None, stop=None):
        self._call("fetch")
        Path(folder).mkdir(parents=True, exist_ok=True)
        for x in names:
            shutil.copy2(self.made[n]["dir"] / x, folder)

    def end(self, n, state="COMPLETED", **files):
        for k, text in {"NoSpherA2.log": LOG, **files}.items():
            p = self.made[n]["dir"] / k
            p.write_text(text)
            os.utime(p, (1e9, 1e9))  # another computer's clock
        (self.made[n]["dir"] / "job.sh").write_text("")
        self.made[n].update(state=state, finished=True, elapsed="1:05")


WHERE = {"host": "somewhere", "program": "", "values": {"version": "12_26", "cpus": 8, "time": "04:00:00"}}


@pytest.fixture
def far(tmp_path, monkeypatch):
    c = FakeCluster(tmp_path / "far")
    monkeypatch.setitem(sys.modules, "jobdesk", types.SimpleNamespace(Cluster=lambda host, program=None: c))
    monkeypatch.setattr(cluster, "_clients", {})
    monkeypatch.setattr(cluster, "EVERY", 0.2)
    return c


@pytest.fixture
def window(tmp_path, far):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    dll = tmp_path / "NoSpherA2.dll"
    dll.write_bytes(b"MZ")  # no job here runs on this computer
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    s.setValue("cluster", json.dumps(WHERE))
    s.setValue("cluster_on", True)
    made = []

    def make():
        w = Main(s, tmp_path / "data", dll)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "my müsli project"
    shutil.copytree(EXAMPLES / "epoxide", d)
    return d


ARGS = ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"]


def job(w, id):
    return next(j for j in w.queue.jobs if j["id"] == id)


def ended(w, id):
    return wait(lambda: job(w, id)["status"] not in ("queued", "running"), 10000)


def test_a_command_becomes_bare_names(tmp_path):
    for n in ("a.gbw", "b.cif", "m.xyz", "in.toml"):
        (tmp_path / n).write_text("")
    (tmp_path / "in.toml").write_text('[molecule]\nxyz = "m.xyz"\n')
    args, files = cluster.command(tmp_path, ["-wfn", str(tmp_path / "a.gbw"), "-cif", "b.cif", "-cpus", "4", "-out", "x.log", "-acc", "2"])
    assert args == "-wfn a.gbw -cif b.cif -acc 2" and set(files) == {"a.gbw", "b.cif"}
    assert set(cluster.command(tmp_path, ["-occ", "in.toml"])[1]) == {"in.toml", "m.xyz"}  # named in its text
    args, files = cluster.command(tmp_path, ["-rho"], [(tmp_path / "a.gbw", lambda: tmp_path / "NA2_0.fchk")])
    assert files == {"NA2_0.fchk": tmp_path / "a.gbw"}


def test_files_read_without_being_named_go_along(tmp_path):
    for n in ("ci.molden", "ci.ci_dets", "ci.out", "job.mdci.nat", "job.gbw", "m.xyz", "m.out"):
        (tmp_path / n).write_text("")
    sent = lambda *argv: set(cluster.command(tmp_path, argv)[1])
    assert sent("-wfn", "ci.molden", "-pda") == {"ci.molden", "ci.ci_dets", "ci.out"}
    assert sent("-wfn", "job.mdci.nat", "-nbo") == {"job.mdci.nat", "job.gbw"} and sent("-wfn", "job.mdci.nat") == {"job.mdci.nat"}
    assert sent("-wfn", "m.xyz") == {"m.xyz"}


def test_what_cannot_run_there_is_said_before_anything_is_sent(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "mein molekül.gbw").write_text("")
    for n in ("a.gbw", "sub/a.gbw"):
        (tmp_path / n).write_text(n)
    for argv, why in ((["-wfn", "mein molekül.gbw"], "rename the file"), (["-wfn", "a.gbw", "-density_difference", "sub/a.gbw"], "Two different"),
                      (["-wfn", str(tmp_path / "gone.gbw")], "cannot reach"), (["-SALTED", str(tmp_path / "sub")], "SALTED")):
        with pytest.raises(ValueError, match=why):
            cluster.command(tmp_path, argv)


def test_a_job_runs_there_and_its_results_open_here(window, far, folder):
    w = window()
    (folder / "epoxide_rho.cube").write_text("old")
    id = w._queue(folder, [*ARGS, "-out", "mine.log"], "Maps")
    assert job(w, id)["status"] == "queued" and not w.queue.current
    assert wait(lambda: far.made, 5000) and far.made["100"]["args"] == "-wfn epoxide.gbw -rho -resolution 0.5"
    assert far.made["100"]["values"]["version"] == "12_26"
    far.made["100"]["state"] = "RUNNING"
    assert wait(lambda: job(w, id)["status"] == "running", 5000)
    assert wait(lambda: "line two" in w.log.toPlainText(), 5000)
    assert not w.queue.busy_folder(folder)  # a job here may work in the folder meanwhile
    far.end("100", **{"epoxide_rho.cube": "new", "slurm-100.out": "x", "v.vmd": 'mol new "/scratch/job_100/epoxide_rho.cube" type cube'})
    assert ended(w, id)
    j = job(w, id)
    assert j["status"] == "done", j["error"]
    assert (folder / "epoxide_rho.cube").read_text() == "new" and (folder / "mine.log").read_text() == LOG
    assert {o["path"].name for o in j["outputs"]} == {"epoxide_rho.cube", "mine.log", "v.vmd"}
    assert (folder / "epoxide_rho.cube").as_posix() in (folder / "v.vmd").read_text(encoding="utf-8")
    assert 65 <= j["ended"] - j["started"] < 70  # not the wait
    assert not [p for p in folder.iterdir() if p.name.startswith((".cluster", "slurm", "job.sh"))]
    assert not list(w.queue.cluster_dir.glob("*.job"))
    rec = json.loads(j["record"].read_text())
    assert "somewhere" in rec["library"] and rec["library_sha256"] is None and rec["cluster"]["job"] == "100" and "5322d3de" in rec["library_build"]


def test_a_failed_job_says_why(window, far, folder):
    w = window()
    a, b = w._queue(folder, ARGS, "One"), w._queue(folder, ARGS, "Two")
    assert wait(lambda: len(far.made) == 2, 5000)
    first, second = sorted(far.made)
    far.end(first, "FAILED", **{"NoSpherA2.log": "ERROR: the basis is unknown\n"})
    far.end(second, "TIMEOUT")
    assert ended(w, a) and ended(w, b)
    assert {job(w, x)["error"] for x in (a, b)} == {"the basis is unknown", cluster.WHY["TIMEOUT"]}
    assert job(w, a)["status"] == job(w, b)["status"] == "failed"


def test_a_version_without_dusk_is_named(window, far, folder):
    w = window()
    (folder / "a.toml").write_text("[scf]\n")
    id = w._queue(folder, ["-occ", "a.toml"], "DUSK")
    assert wait(lambda: far.made, 5000)
    far.end("100", **{"a.owf.json": "{}"})
    assert ended(w, id) and (job(w, id)["status"], job(w, id)["error"]) == ("failed", cluster.NO_DUSK)


def test_dusk_takes_the_cpus_of_the_job(window, far, folder):
    w = window()
    (folder / "a.toml").write_text('threads = 16\n\n[scf]\nmethod = "hf"\n')
    id = w._queue(folder, ["-occ", "a.toml"], "DUSK")
    assert wait(lambda: job(w, id).get("number"), 5000)
    assert "threads" not in (sent := (far.root / "100/a.toml").read_text()) and 'method = "hf"' in sent
    far.end("100", **{"a.owf.fchk": "x", "dusk-1.tmp": "x", "NoSpherA2.log": LOG + "DUSK\n"})
    assert ended(w, id) and job(w, id)["status"] == "done" and not (folder / "dusk-1.tmp").exists()
    assert "threads = 16" in (folder / "a.toml").read_text() and not list((w.data_dir / "cluster").glob("*.toml"))


def test_lost_results_are_no_success(window, far, folder, monkeypatch):
    monkeypatch.setattr(cluster, "MISSING_FOR", 0.5)
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.made["100"].update(state="COMPLETED", finished=True, elapsed="1:05")
    assert ended(w, id) and (job(w, id)["status"], job(w, id)["error"]) == ("failed", cluster.LOST)


def test_two_jobs_that_end_together_keep_their_own_files(window, far, folder):
    w = window()
    ids = [w._queue(folder, [*ARGS, "-out", f"{t}.log"], t) for t in "ab"]
    assert wait(lambda: len(far.made) == 2, 5000)
    for n, m in far.made.items():
        far.end(n, **{f"{n}.cube": ""})
    assert all(ended(w, i) for i in ids)
    for i in ids:
        assert {o["path"].name for o in job(w, i)["outputs"]} == {f"{job(w, i)['number']}.cube", f"{job(w, i)['title']}.log"}


def test_cancel_reaches_the_cluster(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    w.queue.cancel(id)
    assert ended(w, id) and job(w, id)["status"] == "cancelled" and "cancel" in far.calls
    assert not (folder / "NoSpherA2.log").exists()


def test_a_lost_answer_never_makes_a_second_job(window, far, folder):
    w = window()
    far.lose_answer = True
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number") == "100", 5000)
    assert len(far.made) == 1 and far.calls.count("submit") == 2


def test_a_job_that_never_got_an_answer_can_be_given_up(window, far, folder):
    w = window()
    far.fail["submit"] = far.fail["jobs"] = Unreachable("No connection to somewhere.")
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: "No connection" in job(w, id).get("note", ""), 5000)
    w.queue.cancel(id)
    assert wait(lambda: "cancel once more" in job(w, id)["note"], 5000) and job(w, id)["status"] == "queued"
    w.queue.cancel(id)
    assert job(w, id)["status"] == "failed" and "runs on under the name Maps" in job(w, id)["error"]
    assert not list((w.data_dir / "cluster").glob("*.job"))


def test_no_connection_waits_and_a_refused_login_fails(window, far, folder):
    w = window()
    far.fail["submit"] = Unreachable("No connection to somewhere.")
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: "No connection" in job(w, id).get("note", ""), 5000) and job(w, id)["status"] == "queued"
    assert "No connection to somewhere" in w.banner.text.text()
    far.fail["submit"] = JobDeskError("somewhere did not accept the login.")
    far.fail["jobs"] = None
    assert ended(w, id) and job(w, id)["status"] == "failed"
    id = w._queue(folder, ARGS, "Again")
    assert ended(w, id) and "did not accept the login" in job(w, id)["error"] and not far.made


def test_the_window_closes_and_finds_its_job_again(window, far, folder):
    w = window()
    w.confirm_quit = lambda: pytest.fail("asked, although nothing here is stopped")
    id = w._queue(folder, ARGS, "Maps")
    w.meta[id].update({"workflow": "maps", "inputs": {"wfn": str(folder / "epoxide.gbw")}, "then": [{}]})
    assert wait(lambda: job(w, id).get("number"), 5000)
    w.close()
    far.end("100", **{"epoxide_rho.cube": "new"})
    w = window()
    assert wait(lambda: w.queue.jobs, 5000)
    assert ended(w, w.queue.jobs[0]["id"]) and w.queue.jobs[0]["status"] == "done", w.queue.jobs[0]["error"]
    assert w.meta[w.queue.jobs[0]["id"]]["workflow"] == "maps" and "press Run again" in w.banner.text.text()
    assert len(far.made) == 1 and (folder / "epoxide_rho.cube").read_text() == "new"


@pytest.mark.parametrize("arrived", [True, False])
def test_closed_before_the_number_came(window, far, folder, arrived):
    w = window()
    far.lose_answer, far.fail["submit"] = arrived, None if arrived else Unreachable("No connection.")
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: "submit" in far.calls and job(w, id).get("note", "").startswith("no connection"), 5000)
    w.close()
    n = far.calls.count("submit")
    w = window()
    assert wait(lambda: w.queue.jobs, 5000)
    j = w.queue.jobs[0]
    assert wait(lambda: j.get("number") == "100", 5000) if arrived else ended(w, j["id"]) and "was not started" in j["error"]
    assert far.calls.count("submit") == n


def test_a_second_window_leaves_the_job_alone(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    other = window()
    other.when_scene(lambda: None)
    assert other.queue.jobs == []


def test_without_jobdesk_the_window_says_so(window, monkeypatch, folder):
    w = window()
    monkeypatch.setitem(sys.modules, "jobdesk", None)
    id = w._queue(folder, ARGS, "Maps")
    assert ended(w, id) and "JobDesk is not installed" in job(w, id)["error"]


def test_the_steps_of_a_run_stay_in_one_place(window, far, tmp_path):
    w = window()
    p = w.show_workflow("maps", example=True)
    p.set_option("source", "dusk")
    p.load_example(example_root(p.example()["folder"], w.data_dir))
    p._emit_run()
    assert wait(lambda: far.made, 5000), p.problems()
    w.where_box.setCurrentIndex(0)  # chosen for the next run, not for this one
    toml = next(n for n in far.made["100"]["values"]["data"] if n.endswith(".toml"))
    far.end("100", **{toml.replace(".toml", ".owf.fchk"): "x", "NoSpherA2.log": LOG + "DUSK"})
    assert wait(lambda: len(far.made) == 2, 10000), [j["error"] for j in w.queue.jobs]
    assert toml.replace(".toml", ".owf.fchk") in far.made["101"]["values"]["data"]


def test_this_computer_is_the_default_and_the_choice_shows_with_a_cluster(window, tmp_path):
    w = window()
    assert w.where()["host"] == "somewhere" and not w.where_row.isHidden()
    w.settings.remove("cluster_on")
    w._fill_where()
    assert w.where() is False
    w.settings.remove("cluster")
    w._fill_where()
    assert w.where() is False and w.where_row.isHidden()


def test_the_settings_come_from_the_cluster(window, far):
    d = cluster.ClusterDialog({**WHERE, "values": {"version": "10_26", "cpus": 4}})
    ok = d.box.button(QtWidgets.QDialogButtonBox.Ok)
    assert wait(lambda: d.fields, 5000) and ok.isEnabled()
    assert d.result_settings() == {"host": "somewhere", "program": "", "values": {"version": "10_26", "cpus": 4, "time": "04:00:00"}}
    d.host.setText("elsewhere")
    assert not ok.isEnabled() and not d.fields
    far.fail["job_types"] = JobDeskError("not installed there")
    d.connect_now()
    assert wait(lambda: "not installed there" in d.note.text(), 5000) and not ok.isEnabled()
    d.host.setText("")
    assert ok.isEnabled() and d.result_settings() is None
    d.deleteLater()
