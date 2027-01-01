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

    def fetch(self, n, folder, names=None, overwrite=False, stop=None):
        self._call("fetch")
        Path(folder).mkdir(parents=True, exist_ok=True)
        for x in names:
            shutil.copy2(self.made[n]["dir"] / x, folder)

    def end(self, n, state="COMPLETED", **files):
        for k, text in {k: v for k, v in {"NoSpherA2.log": LOG, **files}.items() if v is not None}.items():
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
    monkeypatch.setattr(cluster, "ABSENT_FOR", 0.5)
    monkeypatch.setattr(cluster, "MISSING_FOR", 0.5)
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


def test_a_potential_of_this_computer_is_not_sent(tmp_path):
    (tmp_path / "m.xyz").write_text("1\n\nH 0 0 0\n")
    (tmp_path / "m.toml").write_text('input = "m.xyz"\n[scf]\npath_external = "python forces.py"\n')
    with pytest.raises(ValueError, match="only on this computer"):
        cluster.command(tmp_path, ["-occ", "m.toml"])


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
    w.meta[id].update({"workflow": "maps", "inputs": {"wfn": str(folder / "epoxide.gbw")}, "then_task": {"title": "Maps"}})
    assert wait(lambda: job(w, id).get("number"), 5000)
    w.close()
    far.end("100", **{"epoxide_rho.dat": "new"})
    w = window()
    assert wait(lambda: w.queue.jobs, 5000)
    assert ended(w, w.queue.jobs[0]["id"]) and w.queue.jobs[0]["status"] == "done", w.queue.jobs[0]["error"]
    assert w.meta[w.queue.jobs[0]["id"]]["workflow"] == "maps" and "Open the task and press Run" in w.banner.text.text()
    assert len(far.made) == 1 and (folder / "epoxide_rho.dat").read_text() == "new"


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
    assert ended(w, id) and "lacks the package" in job(w, id)["error"]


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


def test_a_cancel_outlives_the_program(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.fail["cancel"] = Unreachable("No connection to somewhere.")
    w.queue.cancel(id)
    assert wait(lambda: "not cancelled yet" in job(w, id)["note"], 5000) and w.banner.tag == "connection"
    w.close()
    far.fail.clear()
    w = window()
    assert wait(lambda: w.queue.jobs and w.queue.jobs[0]["status"] == "cancelled", 5000) and far.made["100"]["state"] == "CANCELLED"


def test_a_job_whose_cancel_cannot_arrive_can_be_given_up(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.fail["cancel"] = far.fail["status"] = Unreachable("No connection to somewhere.")
    w.queue.cancel(id)
    assert wait(lambda: "cancel once more" in job(w, id)["note"], 5000)
    w.queue.cancel(id)
    assert job(w, id)["status"] == "failed" and "job 100 may still run there" in job(w, id)["error"]


def test_a_full_disk_is_tried_again(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    e = JobDeskError("[Errno 28] No space left on device")
    e.__cause__ = OSError(28, "No space left on device")
    far.fail["fetch"] = e
    far.end("100", **{"epoxide_rho.cube": "x"})
    assert wait(lambda: "cannot be copied" in (job(w, id).get("note") or ""), 5000) and "No space left" in w.banner.text.text()
    far.fail.clear()
    assert ended(w, id) and job(w, id)["status"] == "done" and (folder / "epoxide_rho.cube").is_file()
    assert w.banner.isHidden() or w.banner.tag != "connection"


def test_jobs_of_one_second_mark_each_others_files(window, far, folder):
    w = window()
    a, b = w._queue(folder, ARGS, "A"), w._queue(folder, [*ARGS, "-lap"], "B")
    assert wait(lambda: len(far.made) == 2 and job(w, a).get("number") and job(w, b).get("number"), 5000)
    far.end("100"), far.end("101")
    assert ended(w, a) and ended(w, b)
    first, last = sorted((job(w, a), job(w, b)), key=lambda j: j["ended"])
    assert first.get("overwritten") == last["title"] and not last.get("overwritten")


def test_the_record_holds_the_input_that_was_sent(window, far, folder):
    w = window()
    (folder / "a.toml").write_text('[scf]\nbasis = "sto-3g"\n')
    id = w._queue(folder, ["-occ", "a.toml"], "DUSK")
    (folder / "a.toml").write_text('[scf]\nbasis = "def2-svp"\n')
    assert wait(lambda: job(w, id).get("number"), 5000) and "sto-3g" in (far.root / "100/a.toml").read_text()
    far.end("100", **{"NoSpherA2.log": LOG + "DUSK\n"})
    assert ended(w, id) and "sto-3g" in json.loads(Path(job(w, id)["record"]).read_text(encoding="utf-8"))["dusk_toml"]


def test_a_file_of_the_users_is_kept_and_a_lost_folder_is_said(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    (folder / "epoxide_rho.cube").write_text("mine")
    far.end("100", **{"epoxide_rho.cube": "x"})
    assert ended(w, id) and (folder / "epoxide_rho_1.cube").read_text() == "mine" and (folder / "epoxide_rho.cube").read_text() == "x"
    id = w._queue(folder, ARGS, "Again")
    assert wait(lambda: job(w, id).get("number"), 5000)
    folder.rename(folder.with_name("moved"))
    far.end("101")
    assert ended(w, id) and "was gone" in w.banner.text.text()


def test_the_same_job_twice_is_asked_and_closing_early_too(window, far, folder, monkeypatch):
    w, asked = window(), []
    monkeypatch.setattr(w, "_ask", lambda title, text: asked.append(text))
    far.fail["submit"] = Unreachable("No connection to somewhere.")
    id = w._queue(folder, ARGS, "Maps")
    assert w._queue(folder, ARGS, "Maps") is None and "once more" in asked[0]
    assert not w.close() and "has not reached the cluster" in asked[1]
    far.fail.clear()
    assert wait(lambda: job(w, id).get("number"), 5000) and w.close() and len(asked) == 2


def test_the_window_says_what_waits_and_runs(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000) and w.queue_btn.text() == "1 queued"
    far.made["100"].update(state="RUNNING")
    assert wait(lambda: "line two" in w.log.toPlainText(), 5000) and w.queue_btn.text() == "1 running"
    w.close()
    w = window()
    assert wait(lambda: "line two" in w.log.toPlainText(), 5000) and "Maps" in w.step.text()


def test_the_dialog_says_what_it_changed_and_checks_the_time(window, far):
    d = cluster.ClusterDialog({**WHERE, "values": {**WHERE["values"], "version": "gone", "cpus": 200}})
    assert wait(lambda: d.fields, 5000)
    assert "gone is not offered" in d.note.text() and "200 is not offered" in d.note.text()
    assert d.box.button(QtWidgets.QDialogButtonBox.Ok).isDefault()
    d.fields["time"].setText("2 h")
    d._ok()
    assert not d.result() and "02:30:00" in d.note.text()
    d.host.setText("other")
    assert not d.fields and "Press Connect" in d.note.text() and d.where["values"]["time"] == "2 h"
    d.program.setText("jobdesk.py")
    d.connect_now()
    assert "full path" in d.note.text()


MERGE = ["-merge", "combined.tscb", "b.tscb"]


@pytest.fixture
def tables(folder):
    for n in ("combined.tscb", "b.tscb", "combined.tsc", "b.tsc"):
        (folder / n).write_text("mine " + n)
    return folder


def test_a_result_under_an_inputs_name_comes_back(window, far, tables):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.end("100", **{"combined.tscb": "merged"})
    assert ended(w, id) and job(w, id)["status"] == "done", job(w, id)["error"]
    assert (tables / "combined.tscb").read_text() == "merged" and (tables / "combined_1.tscb").read_text() == "mine combined.tscb"
    assert (tables / "b.tscb").read_text() == "mine b.tscb" and not (tables / "b_1.tscb").exists()


def test_files_stay_when_the_results_cannot_be_put_there(window, far, tables, monkeypatch):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    assert wait(lambda: job(w, id).get("number"), 5000)
    before = {p.name: p.read_bytes() for p in tables.iterdir() if p.is_file()}
    rename = Path.rename

    def held(self, to):
        if self.name == "b.tsc":  # the last to be set aside
            raise PermissionError(13, "in use", str(self))
        return rename(self, to)
    monkeypatch.setattr(Path, "rename", held)
    far.end("100", **{"combined.tscb": "merged"})
    assert ended(w, id) and "could not be put into the folder" in job(w, id)["error"]
    assert {p.name: p.read_bytes() for p in tables.iterdir() if p.is_file() and not p.name.endswith(".json")} == before


def test_one_cancel_reaches_a_job_whose_answer_was_lost(window, far, folder):
    w = window()
    far.lose_answer = True
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: far.made, 5000)
    far.fail["submit"] = far.fail["jobs"] = Unreachable("No connection to somewhere.")
    w.queue.cancel(id)
    assert wait(lambda: "cancel once more" in job(w, id)["note"], 5000)
    far.fail.clear()
    assert ended(w, id) and job(w, id)["status"] == "cancelled" and far.made["100"]["state"] == "CANCELLED"


@pytest.mark.parametrize("closed", [False, True])
def test_a_job_that_may_have_arrived_is_kept_whatever_the_cluster_says(window, far, folder, closed):
    w = window()
    far.lose_answer = True
    far.fail["jobs"] = JobDeskError("somewhere did not accept the login.")
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: far.made, 5000)
    far.fail["submit"] = far.fail["jobs"]
    if closed:
        w.close()
        w = window()
        assert wait(lambda: w.queue.jobs, 5000)
        id = w.queue.jobs[0]["id"]
    assert wait(lambda: "did not accept" in job(w, id)["note"], 5000) and job(w, id)["status"] == "queued"
    far.fail.clear()
    assert wait(lambda: job(w, id).get("number") == "100", 5000) and len(far.made) == 1


def test_a_users_file_under_an_earlier_results_name_is_kept(window, far, folder):
    w = window()
    a, b = w._queue(folder, ARGS, "A"), w._queue(folder, [*ARGS, "-lap"], "B")
    assert wait(lambda: job(w, a).get("number") and job(w, b).get("number"), 5000)
    first = job(w, a)["number"]
    far.end(first, **{"epoxide_rho.cube": "a"})
    assert ended(w, a)
    (folder / "epoxide_rho.cube").write_text("MINE")
    far.end("101" if first == "100" else "100", **{"epoxide_rho.cube": "b"})
    assert ended(w, b) and (folder / "epoxide_rho_1.cube").read_text() == "MINE" and (folder / "epoxide_rho.cube").read_text() == "b"


@pytest.mark.parametrize("state", ["COMPLETED", "FAILED"])
def test_an_earlier_table_is_followed_not_marked(window, far, folder, state):
    w, argv = window(), ["-wfn", "epoxide.gbw", "-cif", "s.cif", "-dmin", "0.8"]
    (folder / "s.cif").write_text("data_x")
    a = w._queue(folder, argv, "A")
    assert wait(lambda: job(w, a).get("number"), 5000)
    far.end("100", **{"experimental.tscb": "a"})
    assert ended(w, a)
    b = w._queue(folder, argv, "B")
    assert wait(lambda: job(w, b).get("number"), 5000)
    far.end("101", state, **{"experimental.tscb": "b"})
    assert ended(w, b)
    o = next(o for o in job(w, a)["outputs"] if Path(o["path"]).suffix == ".tscb")
    assert Path(o["path"]).read_text() == "a" and not o.get("overwritten")
    if state == "FAILED":
        assert (folder / "experimental_failed.tscb").read_text() == "b"


def test_a_job_without_a_log_is_not_explained_with_an_old_one(window, far, folder):
    w = window()
    (folder / "NoSpherA2.log").write_text("ERROR: the old problem of another run")
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.end("100", "FAILED", **{"NoSpherA2.log": None, "slurm-100.out": "module: NoSpherA2 cannot be loaded"})
    assert ended(w, id) and "cannot be loaded" in job(w, id)["error"] and "old problem" not in job(w, id)["error"]
    assert "old problem" in (folder / "NoSpherA2.log").read_text() and "cannot be loaded" in Path(job(w, id)["log"]).read_text()


def test_cancel_ends_a_job_whose_results_do_not_come(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.fail["fetch"] = Unreachable("No connection to somewhere.")
    far.end("100", **{"epoxide_rho.cube": "x"})
    assert wait(lambda: "Cancel gives up" in (job(w, id).get("note") or ""), 5000)
    w.queue.cancel(id)
    assert ended(w, id)


def test_another_question_for_other_settings(window, far, folder, monkeypatch):
    w, asked = window(), []
    monkeypatch.setattr(w, "_ask", lambda title, text: asked.append(text))
    (folder / "a.toml").write_text('basis = "sto-3g"')
    id = w._queue(folder, ["-occ", "a.toml"], "DUSK")
    assert wait(lambda: job(w, id).get("number"), 5000)
    (folder / "a.toml").write_text('basis = "def2-svp"')
    assert w._queue(folder, ["-occ", "a.toml"], "DUSK") is None and "other settings" in asked[0]


def test_start_now_is_offered_again_after_a_cancel(window):
    w = window()
    p = w.show_workflow("maps")
    p.set_queue_busy(True)
    p.set_job_state("queued")
    assert p.now.isHidden()
    p.set_job_state("cancelled")
    assert not p.now.isHidden()


def test_a_dusk_job_without_a_log_says_its_own_reason(window, far, folder):
    w = window()
    (folder / "a.toml").write_text('basis = "sto-3g"')
    id = w._queue(folder, ["-occ", "a.toml"], "DUSK")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.end("100", "FAILED", **{"NoSpherA2.log": None, "slurm-100.out": "error: No space left on device"})
    assert ended(w, id) and "No space left" in job(w, id)["error"]


def test_tables_of_another_folder_leave_the_files_here_alone(window, far, folder, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    for n in ("a.tscb", "b.tscb"):
        (other / n).write_text(n)
    (folder / "a.tsc").write_text("mine")
    w = window()
    id = w._queue(folder, ["-merge", str(other / "a.tscb"), str(other / "b.tscb")], "Merge")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.end("100", **{"combined.tscb": "merged", "a.tsc": "copy", "b.tsc": "copy"})
    assert ended(w, id) and (folder / "a.tsc").read_text() == "mine" and not (folder / "b.tsc").exists()
    id = w._queue(folder, ["-tscb", str(other / "a.tscb")], "Convert")
    assert wait(lambda: job(w, id).get("number"), 5000)
    far.end("101", **{"a.tsc": "converted"})
    assert ended(w, id) and (folder / "a.tsc").read_text() == "converted" and (folder / "a_1.tsc").read_text() == "mine"


def test_an_input_changed_here_meanwhile_stays(window, far, tables):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    assert wait(lambda: job(w, id).get("number"), 5000)
    (tables / "combined.tscb").write_text("newer")
    far.end("100", "FAILED")
    assert ended(w, id) and (tables / "combined.tscb").read_text() == "newer" and not (tables / "combined_failed.tscb").exists()


# ---- from the review against main ------------------------------------------------------------------------------------
DUSK = LOG + "DUSK\n"


def sent(w, far, id):
    """Its number, once the cluster has the job."""
    assert wait(lambda: job(w, id).get("number"), 5000)
    return job(w, id)["number"]


def dusk_run(w, folder, method, *then):
    (folder / "m.toml").write_text(f'[scf]\ninput = "m.xyz"\nmethod = "{method}"\n')
    wfn = folder / "m.owf.fchk"
    w._run_dusk([{"title": method, "argv": ["-occ", "m.toml", "-out", "m.log"], "cwd": folder, "toml": "x", "method": method},
                 *({"title": t, "cwd": folder, "needs": wfn, "argv": ["-wfn", wfn.name, f"-{t}", "-out", f"{t}.log"]} for t in then)])
    return w.queue.jobs[-1]["id"]


def test_a_later_step_never_reads_another_runs_wavefunction(window, far, folder):
    w = window()
    (folder / "m.xyz").write_text("1\n\nHe 0 0 0\n")
    w._show_dusk()
    first = dusk_run(w, folder, "hf", "rho", "elf")
    far.end(sent(w, far, first), **{"m.owf.fchk": "of hf", "NoSpherA2.log": DUSK})
    assert wait(lambda: w.queue.jobs[-1]["title"] == "rho" and w.queue.jobs[-1].get("number"), 5000)
    maps = w.queue.jobs[-1]["id"]
    second = dusk_run(w, folder, "pbe")
    far.end(sent(w, far, second), **{"m.owf.fchk": "of pbe", "NoSpherA2.log": DUSK})
    assert ended(w, second)
    far.end(job(w, maps)["number"], **{"m_rho.cube": "x"})
    assert ended(w, maps) and "elf was not started" in w.banner.text.text()
    assert [j["title"] for j in w.queue.jobs] == ["hf", "rho", "pbe"]


def test_a_search_carried_on_from_its_own_geometry_brings_the_new_one(window, far, folder):
    w = window()
    (folder / "m.opt.xyz").write_text("old")
    (folder / "m.toml").write_text('threads = 4\ninput = "m.opt.xyz"\n')
    id = w._queue(folder, ["-occ", "m.toml"], "DUSK")
    far.end(sent(w, far, id), **{"m.opt.xyz": "new", "NoSpherA2.log": DUSK})
    assert ended(w, id) and job(w, id)["status"] == "done"
    assert (folder / "m.opt.xyz").read_text() == "new" and (folder / "m.opt_1.xyz").read_text() == "old" and not (folder / "m_1.toml").exists()


def test_a_structure_whose_name_has_a_space_is_not_forgotten(tmp_path):
    for n in ("a.xyz", "second end.xyz"):
        (tmp_path / n).write_text("")
    (tmp_path / "a.toml").write_text('input = "a.xyz"\nxyz_end = "second end.xyz"\n')
    with pytest.raises(ValueError, match="rename the file"):
        cluster.command(tmp_path, ["-occ", "a.toml"])


@pytest.mark.parametrize("state", ["FAILED", "TIMEOUT"])
def test_results_that_appear_late_are_waited_for(window, far, folder, state):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    n = sent(w, far, id)
    (far.made[n]["dir"] / "slurm-100.out").write_text("printed")
    far.made[n].update(state=state, finished=True, elapsed="1:05")
    assert wait(lambda: job(w, id)["note"].startswith("waiting for the results"), 5000)
    far.end(n, state, **{"step1.cube": "x"})
    assert ended(w, id) and job(w, id)["status"] == "failed" and (folder / "step1.cube").exists()


def test_a_users_file_renamed_to_a_results_name_is_kept(window, far, folder):
    (folder / "precious.cube").write_text("mine")
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    n = sent(w, far, id)
    (folder / "precious.cube").rename(folder / "epoxide_rho.cube")
    far.end(n, **{"epoxide_rho.cube": "x"})
    assert ended(w, id) and (folder / "epoxide_rho_1.cube").read_text() == "mine"


def test_one_list_without_the_job_proves_nothing(window, far, folder, monkeypatch):
    monkeypatch.setattr(cluster, "ABSENT_FOR", 60)
    w, jobs = window(), far.jobs
    far.lose_answer, far.jobs = True, lambda **k: []
    id = w._queue(folder, ARGS, "Maps")
    assert wait(lambda: far.made, 5000)
    w.queue.cancel(id)
    far.fail["submit"] = Unreachable("No connection.")
    assert wait(lambda: job(w, id)["note"].startswith("checking whether"), 5000)
    far.jobs = jobs
    assert ended(w, id) and far.made["100"]["state"] == "CANCELLED"


def test_a_cancel_that_came_late_stops_the_steps_after_it(window, far, folder):
    w = window()
    (folder / "m.xyz").write_text("1\n\nHe 0 0 0\n")
    w._show_dusk()
    id = dusk_run(w, folder, "hf", "rho")
    n = sent(w, far, id)
    far.cancel = lambda n: far.calls.append("cancel")  # it has ended there: nothing to cancel
    far.end(n, **{"m.owf.fchk": "x", "NoSpherA2.log": DUSK})
    w.queue.cancel(id)
    assert ended(w, id) and job(w, id)["status"] == "done" and (folder / "m.owf.fchk").exists()
    wait(lambda: False, 500)
    assert len(w.queue.jobs) == 1 and "were not started" in w.statusBar().currentMessage()


def test_a_log_that_cannot_be_read_hides_no_other_job(window, far, folder):
    w = window()
    a, b = w._queue(folder, ARGS, "One"), w._queue(folder, [*ARGS, "-acc", "1"], "Two")
    na, nb = sent(w, far, a), sent(w, far, b)

    def gone(numbers):
        raise JobDeskError("its folder is gone")
    far.tail = gone
    far.made[na]["state"] = "RUNNING"
    far.end(nb)
    assert ended(w, b) and job(w, b)["status"] == "done" and wait(lambda: job(w, a)["status"] == "running", 5000)


def test_results_wait_for_the_steps_of_a_run_here(window, far, folder, monkeypatch):
    """One on the cluster ends while the same calculation runs here: the steps after that read their own wavefunction."""
    w, read = window(), []
    q, r, wfn = w.queue, w.queue.runner, folder / "m.owf.fchk"
    (folder / "m.xyz").write_text("1\n\nHe 0 0 0\n")
    w._show_dusk()
    hf = dusk_run(w, folder, "hf")
    n = sent(w, far, hf)
    w.where_box.setCurrentIndex(0)

    def start(dll, cwd, argv, title="", stage=()):
        r.job = {"title": title, "argv": argv, "cwd": Path(cwd), "log": Path(cwd, f"{title}.log"), "started": cluster.time.time(), "ended": None,
                 "code": 0, "crashed": False, "outputs": [], "error": None, "stopped": None}
        if title != "pbe":
            read.append((title, wfn.read_text()))
            QtCore.QTimer.singleShot(1200, over)  # longer than the time between two looks at the folder

    def over():
        r.job["ended"] = cluster.time.time()
        r.finished.emit(r.job)
    monkeypatch.setattr(r, "start", start)
    dusk_run(w, folder, "pbe", "rho", "elf")
    far.end(n, **{"m.owf.fchk": "of hf", "NoSpherA2.log": DUSK})
    assert wait(lambda: job(w, hf)["note"].startswith("waits for a running job"), 5000)
    wfn.write_text("of pbe")
    over()
    assert ended(w, hf) and read == [("rho", "of pbe"), ("elf", "of pbe")] and wfn.read_text() == "of hf"


def crash(monkeypatch, r, after):
    """The window dies when it puts the file number `after` of the job's results into the folder."""
    replace, n = os.replace, []

    def dies(a, b):
        if ".cluster-" in str(a):
            n.append(b)
            if len(n) == after:
                cluster.leave([r])
                raise OSError("dead")
        return replace(a, b)
    monkeypatch.setattr(cluster.os, "replace", dies)
    assert wait(lambda: len(n) == after, 8000)
    monkeypatch.setattr(cluster.os, "replace", replace)


def test_a_job_given_up_after_a_crash_names_the_kept_files(window, far, tables, monkeypatch):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    far.end(sent(w, far, id), "FAILED", **{"combined.tscb": "far", "y.cube": "y"})
    crash(monkeypatch, w.queue.side[id], 3)
    w.close()
    far.fail["fetch"] = JobDeskError("its folder is gone")
    w = window()
    w._cluster_restore()
    id = w.queue.jobs[-1]["id"]
    assert ended(w, id) and job(w, id)["status"] == "failed"
    assert "combined_1.tscb" in job(w, id)["error"] and (tables / "combined_1.tscb").read_text() == "mine combined.tscb"
    assert (tables / "combined.tscb").read_text() == "far"  # nothing is deleted unasked


def test_a_crash_before_the_first_file_leaves_no_copy(window, far, tables, monkeypatch):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    far.end(sent(w, far, id), **{"combined.tscb": "merged", "y.cube": "y"})
    crash(monkeypatch, w.queue.side[id], 1)
    w.close()
    w = window()
    w._cluster_restore()
    id = w.queue.jobs[-1]["id"]
    assert ended(w, id) and job(w, id)["status"] == "done" and (tables / "combined.tscb").read_text() == "merged"
    assert [p.read_text() for p in tables.glob("combined_*.tscb")] == ["mine combined.tscb"]


def test_results_that_are_no_longer_on_the_cluster_stay(window, far, folder, monkeypatch):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    n = sent(w, far, id)
    far.end(n, **{"a.cube": "a", "b.cube": "b", "c.cube": "c"})
    crash(monkeypatch, w.queue.side[id], 4)
    w.close()
    there = {p.name for p in folder.glob("?.cube")}
    for name in there:
        (far.made[n]["dir"] / name).unlink()
    w = window()
    w._cluster_restore()
    assert ended(w, w.queue.jobs[-1]["id"]) and there and {p.name for p in folder.glob("?.cube")} == {"a.cube", "b.cube", "c.cube"}


def test_a_file_written_after_a_crash_is_kept(window, far, tables, monkeypatch):
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    n = sent(w, far, id)
    (tables / "r.cube").write_text("mine")
    far.end(n, **{"combined.tscb": "merged", "r.cube": "r", "y.cube": "y"})
    crash(monkeypatch, w.queue.side[id], 4)
    w.close()
    (tables / "r.cube").write_text("mine, later")
    w = window()
    w._cluster_restore()
    assert ended(w, w.queue.jobs[-1]["id"])
    there = {p.read_text() for p in tables.glob("r*.cube")}
    assert there == {"mine", "mine, later", "r"}


@pytest.mark.parametrize("state", ["COMPLETED", "FAILED"])
def test_a_crash_while_the_results_are_put_there(window, far, tables, monkeypatch, state):
    """The window dies between two files: the next one finishes, and every earlier file is where it belongs."""
    w = window()
    id = w._queue(tables, MERGE, "Merge")
    far.end(sent(w, far, id), state, **{"combined.tscb": "merged", "x.cube": "x", "y.cube": "y"})
    crash(monkeypatch, w.queue.side[id], 3)
    w.close()
    w = window()
    w._cluster_restore()
    id = w.queue.jobs[-1]["id"]
    assert ended(w, id) and job(w, id)["status"] == ("done" if state == "COMPLETED" else "failed"), job(w, id)["error"]
    ok = state == "COMPLETED"
    assert (tables / "combined.tscb").read_text() == ("merged" if ok else "mine combined.tscb")
    assert (tables / ("combined_1.tscb" if ok else "combined_failed.tscb")).read_text() == ("mine combined.tscb" if ok else "merged")
    assert {p.name for p in tables.iterdir()} & {"x.cube", "x_1.cube", "y.cube", "y_1.cube", "combined_2.tscb"} == {"x.cube", "y.cube"}
    assert not list(tables.glob(".cluster-*")) and not list(w.queue.cluster_dir.glob("*.job"))


def test_a_cancel_while_copying_outlives_the_program(window, far, folder):
    w, go = window(), threading.Event()

    def fetch(n, folder, names=None, overwrite=False, stop=None):
        far.calls.append("fetch")
        go.wait(5)
        raise Stopped("Stopped.")
    was, far.fetch = far.fetch, fetch
    id = w._queue(folder, ARGS, "Maps")
    far.end(sent(w, far, id), **{"a.cube": "x"})
    assert wait(lambda: "fetch" in far.calls, 5000)
    w.queue.cancel(id)
    w.close()
    go.set()
    far.fetch = was
    far.cancel = lambda n: None  # an ended job is left alone
    far.fail["status"] = Unreachable("No connection to somewhere.")
    w = window()
    w._cluster_restore()
    id = w.queue.jobs[-1]["id"]
    w.queue.cancel(id)  # once more
    far.fail.clear()
    assert ended(w, id) and job(w, id)["status"] == "cancelled" and not (folder / "a.cube").exists()


def test_results_go_before_the_next_job_in_their_folder(window, far, folder, monkeypatch):
    w, busy, order = window(), [True], []
    monkeypatch.setattr(w.queue, "busy_folder", lambda *a: busy[0])
    id = w._queue(folder, ARGS, "Maps")
    far.end(sent(w, far, id), **{"a.cube": "x"})
    assert wait(lambda: job(w, id)["note"].startswith("waits for a running job"), 5000)
    monkeypatch.setattr(w.queue, "_next", lambda: order.append(job(w, id)["status"]))
    busy[0] = False
    w.queue._go_on()
    assert order[0] == "done" and (folder / "a.cube").exists() and 65 <= job(w, id)["ended"] - job(w, id)["started"] < 66


def test_the_log_stays_where_it_is_read(window, far, folder):
    w, n = window(), [200]
    w.show()
    far.tail = lambda numbers: {x: "".join(f"line {i}\n" for i in range(n[0])) for x in numbers}
    id = w._queue(folder, ARGS, "Maps")
    far.made[sent(w, far, id)]["state"] = "RUNNING"
    assert wait(lambda: "line 199" in w.log.toPlainText(), 5000)
    bar = w.log.verticalScrollBar()
    assert w.log_end
    bar.setValue(5)
    n[0] = 210
    assert wait(lambda: "line 209" in w.log.toPlainText(), 5000) and bar.value() == 5
    bar.setValue(bar.maximum())
    n[0] = 220
    assert wait(lambda: "line 219" in w.log.toPlainText(), 5000) and bar.value() == bar.maximum()


def test_cancelling_shows_and_a_kept_trouble_is_said_again(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    far.made[sent(w, far, id)]["state"] = "RUNNING"
    assert wait(lambda: job(w, id)["status"] == "running", 5000)
    far.fail["cancel"] = far.fail["status"] = Unreachable("No connection to somewhere.")
    w.queue.cancel(id)
    assert wait(lambda: w.jobs.topLevelItem(0).text(1) == "Cancelling (cluster)", 5000)
    assert wait(lambda: not w.banner.isHidden() and "No connection" in w.banner.text.text(), 5000)
    w.close()
    w = window()
    w._cluster_restore()
    assert wait(lambda: not w.banner.isHidden() and "No connection" in w.banner.text.text(), 5000)


def test_run_again_stays_where_the_job_belongs(window, far, folder, monkeypatch):
    w, where = window(), []
    monkeypatch.setattr(w, "_queue", lambda cwd, argv, title, **k: where.append(k["where"]))
    for id, meta in ((1, {"disorder": "a.cif"}), (2, {"here": True}), (3, {})):
        w.meta[id] = {"workflow": None, "inputs": {}, **meta}
        w._job_rerun({"id": id, "cwd": folder, "argv": ARGS, "title": "x"})
    assert where == [False, False, None]


def test_run_again_takes_the_file_as_it_is_now(window, far, folder):
    w, wfn = window(), folder / "epoxide.gbw"
    id = w._queue(folder, ARGS, "Maps")
    w.meta[id].update(workflow=None, inputs={}, then_beside=[{"title": "elf", "cwd": folder, "needs": wfn, "argv": ["-wfn", wfn.name], "was": [1, 1]}])
    far.end(sent(w, far, id))
    assert ended(w, id)
    again = w._job_rerun(job(w, id))
    assert w.meta[again]["then_beside"][0]["was"] == cluster.stamp(wfn)
    w.meta[id].update(structure="m.owf.fchk", profile="m.scan.json")
    w.queue._next = lambda: None
    w.where_box.setCurrentIndex(0)
    w.shown_structure = lambda: "m.scan.json"
    assert w.meta[w._job_rerun(job(w, id))]["structure"] == "m.owf.fchk"


def test_run_again_here_counts_as_a_run_of_its_own(window, far, folder):
    w = window()
    id = w._queue(folder, ARGS, "Maps")
    w.meta[id].update(run=id, workflow=None, inputs={})
    w.where_box.setCurrentIndex(0)
    w.queue._next = lambda: None  # nothing runs on this computer
    again = w._job_rerun(job(w, id))
    assert not job(w, again).get("where") and w.meta[again]["run"] is None


def test_a_program_of_this_computer_is_refused_without_a_question(window, far, folder, monkeypatch):
    from nosgui import external_view
    monkeypatch.setattr(external_view, "confirm", lambda *a: pytest.fail("asked"))
    w = window()
    (folder / "m.toml").write_text('input = "epoxide.gbw"\n[scf]\npath_external = "python forces.py"\n')
    assert w._queue(folder, ["-occ", "m.toml"], "Path") is None and "only on this computer" in w.banner.text.text()


def test_the_page_shows_no_old_log_for_a_job_that_never_ran(window, far, folder):
    from nosgui.dusk import SCF_LOG
    w = window()
    w._show_dusk()
    shutil.copy(Path(__file__).parent / "data" / "dusk_failed.log", folder / SCF_LOG)
    os.utime(folder / SCF_LOG, (1e9, 1e9))
    (folder / "m.xyz").write_text("1\n\nHe 0 0 0\n")
    far.fail["submit"] = JobDeskError("somewhere did not accept the login.")
    id = dusk_run(w, folder, "hf")
    assert ended(w, id) and "did not accept the login" in w.dusk.banner.text()


def test_maps_leave_the_profile_of_another_molecule_alone(window, far, folder, monkeypatch):
    w = window()
    shown, loaded = [str(folder / "other.scan.json")], []
    monkeypatch.setattr(w, "shown_structure", lambda: shown[0])
    monkeypatch.setattr(w, "load_structure", lambda p: loaded.append(str(p)))
    monkeypatch.setattr(w, "can_show", lambda o: o["kind"] == "cube")
    monkeypatch.setattr(w, "auto_show", lambda outs: None)
    for profile, title in (("other", "One"), ("m", "Two")):
        shown[0] = str(folder / f"{profile}.scan.json")
        id = w._queue(folder, [*ARGS, "-out", f"{title}.log"], title)
        w.meta[id].update(dusk=True, workflow=None, inputs={}, structure=str(folder / "m.owf.fchk"), profile=str(folder / "m.scan.json"))
        far.end(sent(w, far, id), **{"m_rho.cube": "x"})
        assert ended(w, id)
        assert loaded == ([] if profile == "other" else [str(folder / "m.owf.fchk")])


def test_a_built_molecule_changed_since_is_shown_as_it_ran(window, far, folder, monkeypatch):
    w, loaded = window(), []
    (folder / "molecule_dusk.xyz").write_text("1\n\nHe 0 0 0\n")
    monkeypatch.setattr(w, "shown_structure", lambda: str(folder / "molecule_2"))
    monkeypatch.setattr(w, "load_structure", lambda p: loaded.append(Path(p).name))
    monkeypatch.setattr(w, "can_show", lambda o: o["kind"] == "cube")
    monkeypatch.setattr(w, "auto_show", lambda outs: None)
    id = w._queue(folder, ARGS, "Maps")
    w.meta[id].update(dusk=True, workflow=None, inputs={}, structure=str(folder / "molecule"), dusk_of=folder / "molecule_dusk.xyz")
    far.end(sent(w, far, id), **{"m_rho.cube": "x"})
    assert ended(w, id) and "molecule_dusk.xyz" in w.banner.text.text()
    w.banner.button.click()
    assert loaded == ["molecule_dusk.xyz"]
