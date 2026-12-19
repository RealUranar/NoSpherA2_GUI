import json, os, sys, time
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
        if env:
            e = QtCore.QProcessEnvironment.systemEnvironment()
            for k, v in env.items():
                e.insert(k, str(v))
            self.proc.setProcessEnvironment(e)
        self.proc.readyReadStandardOutput.connect(self._stdout)
        self.proc.finished.connect(self._finished)
        self.timer = QtCore.QTimer(self, interval=300, timeout=self._poll)
        self.job = None

    def running(self):
        return self.proc.state() != QtCore.QProcess.NotRunning

    def start(self, dll, cwd, argv, title=""):
        """Raises ValueError for an -out without a file name, before anything starts."""
        self.log = log_path(cwd, argv)
        if self.log is None:
            self.log = Path(cwd, "NoSpherA2.log")
            argv = [*argv, "-out", str(self.log)]
        self.job = {"title": title, "argv": argv, "cwd": Path(cwd), "log": self.log, "started": time.time(),
                    "ended": None, "code": None, "crashed": None, "outputs": [], "error": None}
        # the previous run's log stays until NoSpherA2 rewrites it; stream only once it has changed
        self.old = self._stamp()
        self.pos, self.stdout, self.bar = 0, "", None
        self.proc.setWorkingDirectory(str(cwd))
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":  # the worker needs real stdout for NoSpherA2's errors
            exe = exe.with_name("python.exe")
        self.proc.start(str(exe), ["-m", "nosgui.worker"])
        self.proc.write(json.dumps({"dll": str(dll), "cwd": str(cwd), "argv": argv}).encode())
        self.proc.closeWriteChannel()
        self.timer.start()

    def cancel(self):
        self.proc.kill()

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
        from nosgui.results import classify_outputs, error_summary
        self.timer.stop()
        self._poll(final=True)
        crashed = status != QtCore.QProcess.NormalExit
        j, argv = self.job, self.job["argv"]
        folders = [j["cwd"]]
        if "-wfn" in argv[:-1]:
            folders.append(Path(j["cwd"], argv[argv.index("-wfn") + 1]).parent)
        j.update(ended=time.time(), code=code, crashed=crashed,
                 outputs=classify_outputs(list(dict.fromkeys(Path(os.path.abspath(f)) for f in folders)), j["started"]))
        if code or crashed:
            try:
                log = self.log.read_text(errors="replace") if self.old is None else ""
            except OSError:
                log = ""
            # a refusal before the log opens (worker's own message) is only on stdout
            j["error"] = error_summary(log) or self.stdout.strip() or None
        self.done.emit(code, crashed)
        self.finished.emit(j)


class JobQueue(QtCore.QObject):
    """Queued jobs run one at a time through one Runner; a failed or cancelled job does not stop the queue."""
    changed = QtCore.Signal()
    jobStarted = QtCore.Signal(dict)
    jobFinished = QtCore.Signal(dict)
    output = QtCore.Signal(str)
    progress = QtCore.Signal(str, float)

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.runner = Runner(self, env)
        self.runner.output.connect(self.output)
        self.runner.progress.connect(self.progress)
        self.runner.finished.connect(self._finished)
        self.jobs, self.current, self.next_id = [], None, 0

    def add(self, dll, cwd, argv, title=""):
        """Raises ValueError for an -out without a file name, before queueing."""
        log_path(cwd, argv)
        self.next_id += 1
        self.jobs.append({"id": self.next_id, "dll": dll, "cwd": Path(cwd), "argv": list(argv), "title": title,
                          "status": "queued"})
        self.changed.emit()
        self._next()
        return self.next_id

    def cancel(self, id):
        j = next(j for j in self.jobs if j["id"] == id)
        if j["status"] == "queued":
            self.jobs.remove(j)
            self.changed.emit()
        elif j is self.current:
            j["status"] = "cancelled"
            self.runner.cancel()

    def clear_finished(self):
        self.jobs = [j for j in self.jobs if j["status"] in ("queued", "running")]
        self.changed.emit()

    def _next(self):
        if self.current or self.runner.running():
            return
        if j := next((j for j in self.jobs if j["status"] == "queued"), None):
            self.runner.start(j["dll"], j["cwd"], j["argv"], j["title"])
            j.update(self.runner.job, status="running")
            self.current = j
            self.jobStarted.emit(j)
            self.changed.emit()

    def _finished(self, record):
        j, self.current = self.current, None
        status = j["status"]
        j.update(record)
        j["status"] = "cancelled" if status == "cancelled" else "failed" if record["code"] or record["crashed"] else "done"
        self.jobFinished.emit(j)
        self.changed.emit()
        QtCore.QTimer.singleShot(0, self._next)  # not from inside the QProcess's own finished handler
