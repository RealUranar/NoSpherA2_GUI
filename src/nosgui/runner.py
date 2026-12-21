import json, os, shutil, time
from pathlib import Path
from PySide6 import QtCore


def log_path(cwd, argv):
    """The job's -out log; ValueError for an -out without a file name."""
    if "-out" not in argv:
        return None
    i = argv.index("-out")
    if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
        raise ValueError("-out needs a file name")
    return Path(cwd, argv[i + 1])


def folder_problem(cwd, log):
    """A plain sentence when the job's folder or its log's folder is missing; QProcess cannot start in a missing
    folder and NoSpherA2 writes no log into one."""
    if not Path(cwd).is_dir():
        return f"The working folder {cwd} does not exist (any more)."
    if log is not None and not log.parent.is_dir():
        return f"The folder for the log, {log.parent}, does not exist."


START_TIMEOUT = 30  # s; a worker still "Starting" after this is given up
TABLES = ("experimental.tsc", "experimental.tscb")  # NoSpherA2's fixed output names: a second run would overwrite


def makes_table(argv):
    """True for a command that writes experimental.tsc(b): a structure (-cif) with reflections (-hkl) or a resolution
    (-dmin), and no one-shot tool (they stop before the table)."""
    from nosgui.forms import SCHEMA
    one_shot = {f["flag"] for f in SCHEMA if f["one_shot"]}
    return "-cif" in argv and ("-hkl" in argv or "-dmin" in argv) and not one_shot & set(argv)


def set_aside(cwd, argv):
    """Rename the form-factor tables in cwd that a table-writing job does not read to experimental_<n>.<ext> (first
    free n), so that no run silently destroys an earlier result. Returns {original: kept}."""
    if not makes_table(argv):
        return {}
    named = {os.path.normcase(os.path.abspath(Path(cwd, a))) for a in argv if not a.startswith("-")}
    moved = {}
    for name in TABLES:
        p = Path(cwd, name)
        if p.is_file() and os.path.normcase(os.path.abspath(p)) not in named:
            n = 1
            while (k := p.with_name(f"{p.stem}_{n}{p.suffix}")).exists():
                n += 1
            p.rename(k)
            moved[p] = k
    return moved


class Runner(QtCore.QObject):
    """One NoSpherA2 job in a worker process; streams the -out log, Cancel kills the worker.

    NoSpherA2 draws a progress bar by seeking back to the start of its line in the log and rewriting it
    ("[###" grows to "[######" in place, ending in "] 100% " and a newline). `output` therefore gets complete
    lines only; the unfinished last line is re-read on every poll and sent once its newline is there (or at the
    end of the job), so the concatenated output equals the final file. `progress` reports the bar being drawn,
    parsed from the last 2 KB of the file."""
    output = QtCore.Signal(str)
    progress = QtCore.Signal(str, float)
    done = QtCore.Signal(int, bool)  # exit code, crashed or killed
    finished = QtCore.Signal(dict)  # the job record

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.proc = QtCore.QProcess(self)
        self.proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.set_env(env)
        self.proc.readyReadStandardOutput.connect(self._stdout)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._error)
        self.timer = QtCore.QTimer(self, interval=300, timeout=self._poll)
        self.job, self.kept, self.staged, self.stage_kept = None, {}, [], {}

    def set_env(self, env):
        """Variables the next jobs get on top of this process's environment."""
        from nosgui.worker import environment
        e = QtCore.QProcessEnvironment()
        for k, v in {**environment(), **(env or {})}.items():
            e.insert(k, str(v))
        self.proc.setProcessEnvironment(e)

    def running(self):
        return self.proc.state() != QtCore.QProcess.NotRunning

    def start(self, dll, cwd, argv, title="", stage=()):
        """Raises ValueError for an -out without a file name, before anything starts. A missing folder or a worker
        that cannot start ends the job as failed (`finished` comes from the event loop, never from inside start).
        stage: [(source, target)] files copied into place first (XCW's start wavefunction); target is a path or a
        function giving it now (from the settings as they are when the job starts). A file already there, the source
        itself included, is kept as earlier_<name>; it goes back if the job fails before rewriting the copy."""
        from nosgui.worker import START_DIR, command
        self.log = log_path(cwd, argv)
        if self.log is None:
            self.log = Path(cwd, "NoSpherA2.log")
            argv = [*argv, "-out", str(self.log)]
        self.job = {"title": title, "argv": argv, "cwd": Path(cwd), "log": self.log, "started": time.time(),
                    "ended": None, "code": None, "crashed": None, "outputs": [], "error": None, "stopped": None}
        # the previous run's log stays until NoSpherA2 rewrites it; stream only once it has changed
        self.old = self._stamp()
        self.pos, self.stdout, self.bar, self.kept, self.staged, self.stage_kept = 0, "", None, {}, [], {}
        if problem := folder_problem(cwd, self.log):
            return self._fail(problem)
        src = None
        try:
            for src, target in stage:
                src = Path(src)
                if not src.is_file():
                    return self._fail(f"{src.name} is gone, so the job was not started: it was to be copied into its folder.")
                dst = Path(cwd, target() if callable(target) else target)
                if dst.exists():
                    n = 1
                    while (k := dst.with_name(f"earlier_{dst.stem}_{n}{dst.suffix}")).exists():
                        n += 1
                    same = os.path.samefile(src, dst)
                    dst.rename(k)
                    self.stage_kept[dst] = k
                    src = k if same else src  # the run rewrites it: the chosen file itself is kept as earlier_
                shutil.copy2(src, dst)
                st = dst.stat()
                self.staged.append((dst, st.st_mtime_ns, st.st_size))
        except (OSError, ValueError) as e:
            return self._fail(f"{src.name if src else 'A file'} could not be copied into the job's folder, so the job was not started: {e}")
        try:
            self.kept.update(set_aside(cwd, argv))
            self.job["set_aside"] = {**self.kept, **self.stage_kept}  # {original: kept}; the queue repoints earlier jobs' outputs
        except OSError as e:
            return self._fail(f"An earlier form-factor table could not be set aside, so the job was not started: {e}")
        self.proc.setWorkingDirectory(START_DIR)  # not the job folder: the worker changes there after its imports
        exe, *args = command()
        self.proc.start(exe, args)
        if self.proc.state() != QtCore.QProcess.NotRunning:
            self.proc.write(json.dumps({"dll": str(dll), "cwd": str(cwd), "argv": argv}).encode())
            self.proc.closeWriteChannel()
        self.timer.start()

    def cancel(self):
        if self.running():
            self.proc.kill()
        elif self.job and self.job["ended"] is None:
            self._fail("Cancelled before the worker started.")

    def stop(self, reason):
        """Ends the worker like cancel, but the job counts as finished: its outputs are collected, `reason` says why.
        NoSpherA2 has no stop of its own, so what the step running then had begun is lost."""
        if self.running():
            self.job["stopped"] = reason
            self.proc.kill()

    def _error(self, error):
        if error == QtCore.QProcess.FailedToStart:  # no `finished` follows
            self._fail(f"The worker process could not be started: {self.proc.errorString()}")

    def _put_back(self, failed=False):
        """Tables set aside go back unless the job wrote a new one; returns the ones kept under numbered names.
        After a failed job the earlier table always goes back; what it wrote is kept as experimental_failed.<ext>."""
        kept, self.kept_starts = [], []
        for dst, mtime, size in self.staged:
            k = self.stage_kept.get(dst)
            try:
                if failed and (st := dst.stat()).st_mtime_ns == mtime and st.st_size == size:
                    dst.unlink()  # the job never rewrote the copy: only a copy, gone again
                if k and not dst.exists():
                    k.rename(dst)
                    continue
            except OSError:
                pass
            if k:  # the run wrote its own file under the name: the earlier one stays kept
                self.kept_starts.append(k)
        self.staged, self.stage_kept = [], {}
        for p, k in self.kept.items():
            try:
                if failed and p.exists():
                    p.replace(p.with_name(f"{p.stem}_failed{p.suffix}"))
                if not p.exists():
                    k.rename(p)
                    continue
            except OSError:
                pass
            kept.append(k)
        self.kept = {}
        return kept

    def _fail(self, message):
        """End a job whose worker never ran; deferred so that callers of start() see the job running first."""
        def end(job=self.job):
            if job is self.job and job["ended"] is None:
                self.timer.stop()
                self._put_back(failed=True)
                job.update(ended=time.time(), code=-1, crashed=False, error=message)
                self.done.emit(-1, False)
                self.finished.emit(job)
        QtCore.QTimer.singleShot(0, end)

    def _stdout(self):
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        self.stdout += text
        self.output.emit(text)

    def _stamp(self):
        try:
            s = os.stat(self.log)
            return s.st_mtime_ns, s.st_size
        except OSError:
            return None

    def _poll(self, final=False):
        from nosgui.results import parse_progress
        if self.proc.state() == QtCore.QProcess.Starting and time.time() - self.job["started"] > START_TIMEOUT:
            self.proc.kill()
            return self._fail(f"The worker process did not start within {START_TIMEOUT} s.")
        if self.old is not None:
            if self._stamp() in (self.old, None):
                return
            self.old = None
        try:
            with open(self.log, "rb") as f:
                start = min(self.pos, max(f.seek(0, 2) - 2048, 0))
                f.seek(start)
                data = f.read()
        except OSError:
            return
        end = start + (len(data) if final else data.rfind(b"\n") + 1)
        if end > self.pos:
            self.output.emit(data[self.pos - start:end - start].decode(errors="replace"))
            self.pos = end
        if not final and (bar := parse_progress(data[-2048:].decode(errors="replace"))) and bar != self.bar:
            self.bar = bar
            self.progress.emit(*bar)

    def _finished(self, code, status):
        if self.job["ended"] is not None:  # already given up on (start timeout)
            return
        self.timer.stop()
        j = self.job
        if status == QtCore.QProcess.NormalExit:
            j["stopped"] = None  # it ended on its own before the stop reached it
        crashed = status != QtCore.QProcess.NormalExit and not j["stopped"]
        try:
            j["outputs"] = self._collect(0 if j["stopped"] else code, crashed)
        except Exception as e:  # whatever goes wrong here, the job ends and the queue moves on
            j["error"] = f"The job ended (exit code {code}), but its results could not be read: {e!r}"
        finally:
            j.update(ended=time.time(), code=code, crashed=crashed)
            self.done.emit(code, crashed)
            self.finished.emit(j)

    def _collect(self, code, crashed):
        """The job's outputs; sets job["error"] for a failed job. May raise (a locked or vanished file)."""
        from nosgui.results import classify_outputs, error_summary, read_log
        failed = bool(code or crashed)
        try:
            self._poll(final=True)
            j, argv = self.job, self.job["argv"]
            folders = [j["cwd"]]
            if "-wfn" in argv[:-1]:
                folders.append(Path(j["cwd"], argv[argv.index("-wfn") + 1]).parent)
            outputs = [] if crashed else \
                classify_outputs(list(dict.fromkeys(Path(os.path.abspath(f)) for f in folders)), j["started"])
        finally:
            kept = self._put_back(failed)  # the earlier table goes back even if collecting failed
        outputs += [{"kind": "tsc", "path": k, "label": f"Earlier table, kept as {k.name}"} for k in kept]
        outputs += [{"kind": "wavefunction", "path": k, "label": f"Earlier wavefunction, kept as {k.name}"}
                    for k in getattr(self, "kept_starts", [])]
        if failed:
            try:
                log = read_log(self.log) if self.old is None else ""
            except OSError:
                log = ""
            # a refusal before the log opens (worker's own message) is only on stdout
            self.job["error"] = error_summary(log) or error_summary(self.stdout) or self.stdout.strip() or None
        return outputs


class JobQueue(QtCore.QObject):
    """Queued jobs run one at a time through one Runner; a failed or cancelled job does not stop the queue. A job added
    with now=True while another runs starts at once in a Runner of its own (side; its record has "beside")."""
    changed = QtCore.Signal()
    jobStarted = QtCore.Signal(dict)
    jobFinished = QtCore.Signal(dict)
    output = QtCore.Signal(str)
    progress = QtCore.Signal(str, float)  # the queue's job (the Log tab's bar)
    jobProgress = QtCore.Signal(int, str, float)  # any running job, by id (its task panel)

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.runner = Runner(self, env)
        self.runner.output.connect(self.output)
        self.runner.progress.connect(self.progress)
        self.runner.progress.connect(lambda t, f: self.current and self.jobProgress.emit(self.current["id"], t, f))
        self.runner.finished.connect(self._finished)
        self.jobs, self.current, self.next_id, self.finishing, self.side = [], None, 0, False, {}

    def add(self, dll, cwd, argv, title="", first=False, now=False, stage=()):
        """Raises ValueError for an -out without a file name or a missing folder, before queueing. first: ahead of
        every waiting job (a task after the SCF that made its wavefunction); now: start at once, beside a running job."""
        if problem := folder_problem(cwd, log_path(cwd, argv)):
            raise ValueError(problem)
        self.next_id += 1
        at = next((i for i, j in enumerate(self.jobs) if j["status"] == "queued"), len(self.jobs)) if first else len(self.jobs)
        self.jobs.insert(at, {"id": self.next_id, "dll": dll, "cwd": Path(cwd), "argv": list(argv), "title": title,
                              "status": "queued", "stage": list(stage)})
        self.changed.emit()
        if now and (self.current or self.runner.running()) and not self.busy_folder(cwd, argv):
            self._beside(self.jobs[at])
        elif not self.finishing:  # added from a jobFinished slot: _finished starts the next once every slot has run
            self._next()
        return self.next_id

    def busy_folder(self, cwd, argv=()):
        """A running job works in a folder this job would work in (its own, its -wfn's): the two would share the log
        and the fixed output names (NoSpherA2.log, experimental.tsc, NA2_*) and claim each other's files, so this one
        waits until that job has ended."""
        def folders(c, a):
            a = list(a)
            return {os.path.normcase(os.path.abspath(f)) for f in
                    [c, *([Path(c, a[a.index("-wfn") + 1]).parent] if "-wfn" in a[:-1] else [])]}
        mine = folders(cwd, argv)
        return any(mine & folders(j["cwd"], j["argv"]) for j in self.running_jobs())

    def _beside(self, j):
        r = self.side[j["id"]] = Runner(self)
        r.proc.setProcessEnvironment(self.runner.proc.processEnvironment())
        r.finished.connect(lambda record, j=j: self._finished(record, j))  # its log is its -out file, not the Log tab's
        r.progress.connect(lambda t, f, id=j["id"]: self.jobProgress.emit(id, t, f))
        r.start(j["dll"], j["cwd"], j["argv"], j["title"], j["stage"])
        j.update(r.job, status="running", beside=True)
        self._repoint(j.get("set_aside", {}), j)
        self.jobStarted.emit(j)
        self.changed.emit()

    def running_jobs(self):
        """The queue's job first, then the ones beside it."""
        out = [j for j in self.jobs if j["status"] == "running" and j is not self.current]
        return [self.current, *out] if self.current else out

    def cancel(self, id):
        j = next(j for j in self.jobs if j["id"] == id)
        if j["status"] == "queued":
            self.jobs.remove(j)
            self.changed.emit()
        elif j is self.current or j["id"] in self.side:
            j["status"] = "cancelled"
            self.side.get(j["id"], self.runner).cancel()

    def stop(self, id, reason):
        """Ends the running job `id` as finished ("stopped", with `reason`), not as cancelled."""
        if self.current and self.current["id"] == id:
            self.runner.stop(reason)
        elif id in self.side:
            self.side[id].stop(reason)

    def clear_finished(self):
        self.jobs = [j for j in self.jobs if j["status"] in ("queued", "running")]
        self.changed.emit()

    def _next(self):
        if self.current or self.runner.running():
            return
        if j := next((j for j in self.jobs if j["status"] == "queued"), None):
            if self.busy_folder(j["cwd"], j["argv"]):
                return  # a job beside the queue works there: this one starts when it has ended (its _finished calls _next)
            self.runner.start(j["dll"], j["cwd"], j["argv"], j["title"], j["stage"])
            j.update(self.runner.job, status="running")
            self.current = j
            self._repoint(j.get("set_aside", {}), j)
            self.jobStarted.emit(j)
            self.changed.emit()

    def _finished(self, record, j=None):
        if j is None:
            j, self.current = self.current, None
        else:
            self.side.pop(j["id"]).deleteLater()
        status = j["status"]
        j.update(record)
        j["status"] = "cancelled" if status == "cancelled" else "failed" if record["error"] or record["crashed"] or \
            record["code"] and not record["stopped"] else "stopped" if record["stopped"] else "done"
        self._repoint({k: p for p, k in record.get("set_aside", {}).items() if p.exists() and not k.exists()}, j)  # put back
        self.finishing = True
        try:
            self.jobFinished.emit(j)
        finally:
            self.finishing = False
        self.changed.emit()
        QtCore.QTimer.singleShot(0, self._next)  # not from inside the QProcess's own finished handler

    def _repoint(self, moved, job):
        """A later job set an earlier job's table aside (or gave it back): the earlier job's outputs follow the file,
        so its result never shows the later job's table."""
        key = lambda p: os.path.normcase(os.path.abspath(p))
        moved = {key(a): Path(b) for a, b in moved.items()}
        for o in (o for other in self.jobs if other is not job for o in other.get("outputs") or []):
            if (to := moved.get(key(o["path"]))) is not None:
                o["path"], o["note"] = to, f"renamed to {to.name}: a later run in this folder wrote a file of this name"
