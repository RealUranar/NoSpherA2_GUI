import contextlib, datetime, filecmp, functools, hashlib, json, os, re, shutil, subprocess, time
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
TABLES = ("experimental.tsc", "experimental.tscb", "experimental.tshb")  # NoSpherA2's fixed output names: a second run would overwrite


def makes_table(argv):
    """True for a command that writes experimental.tsc(b): a structure (-cif) with reflections (-hkl) or a resolution
    (-dmin), and no one-shot tool (they stop before the table)."""
    from nosgui.forms import SCHEMA
    one_shot = {f["flag"] for f in SCHEMA if f["one_shot"]}
    return "-cif" in argv and ("-hkl" in argv or "-dmin" in argv) and not one_shot & set(argv)


def output_folders(cwd, argv):
    """The folders a job writes into: its own, its -wfn's and that of its -occ input."""
    argv = list(argv)
    return [Path(os.path.abspath(f)) for f in
            [cwd, *(Path(cwd, argv[argv.index(x) + 1]).parent for x in ("-wfn", "-occ") if x in argv[:-1])]]


def job_folders(cwd, argv):
    """output_folders as they compare."""
    return {os.path.normcase(f) for f in output_folders(cwd, argv)}


def _named(cwd, argv):
    """The files a command names (as they compare)."""
    return {os.path.normcase(os.path.abspath(Path(cwd, a))) for a in map(str, argv) if not a.startswith("-")}


def merge_copies(cwd, argv):
    """The text copies NoSpherA2 (libraries before 29 Dec 2026) writes beside the .tscb files it merges, for its own reading."""
    if not {"-merge", "-merge_nocheck"} & set(argv):
        return []
    return [Path(cwd, a).with_suffix(".tsc") for a in map(str, argv) if a.lower().endswith(".tscb")]


def writes(cwd, argv):
    """The tables and coefficients a command writes under a name the user does not choose."""
    out = [Path(cwd, n) for n in TABLES] if makes_table(argv) else []
    if "-write_ri_coefs" in argv:
        out.append(Path(cwd, "RI_COEFS.npy"))
    if "-tscb" in argv[:-1]:
        p = Path(cwd, argv[argv.index("-tscb") + 1])
        out.append(p.with_suffix(".tsc" if p.suffix.lower() == ".tscb" else ".tscb"))
    if "-tsc_labels" in argv[:-1]:
        out.append(Path(cwd, argv[argv.index("-tsc_labels") + 1]).with_suffix(".labels.tsc"))
    if {"-merge", "-merge_nocheck"} & set(argv):
        out += [Path(cwd, f"combined{x}") for x in (".tsc", ".tscb", ".tshb")]
    return out + merge_copies(cwd, argv)


def there(path):
    """A path in the one form that compares."""
    return os.path.normcase(os.path.abspath(path))


def stamp(path):
    """What tells one version of a file from the next; None for one that is not there."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def set_aside(cwd, argv):
    """Rename what a job would write over (writes) to <name>_<n>.<ext> (first free n), so that no run silently destroys
    an earlier result or a file of the user's; one the command reads as well stays in place and is copied.
    Returns {original: kept}. One that cannot be renamed (held open) raises, with the others back in their places."""
    named, moved = _named(cwd, argv), {}
    try:
        for p in dict.fromkeys(writes(cwd, argv)):
            if p.is_file():
                k = free_name(p)
                shutil.copy2(p, k) if there(p) in named else p.rename(k)
                moved[p] = k
    except OSError:
        for p, k in moved.items():
            with contextlib.suppress(OSError):
                k.unlink() if p.exists() else k.rename(p)
        raise
    return moved


def free_name(p):
    """<name>_<n>.<ext> beside p, the first that is free."""
    n = 1
    while (k := p.with_name(f"{p.stem}_{n}{p.suffix}")).exists():
        n += 1
    return k


_sha = {}


def library_sha256(path):
    """SHA-256 of the library, hashed once per file version (85 MB take about 0.05 s); None when it cannot be read."""
    try:
        st = os.stat(path)
        key = (os.path.normcase(os.path.abspath(path)), st.st_mtime_ns, st.st_size)
        if key not in _sha:
            with open(path, "rb") as f:
                _sha[key] = hashlib.file_digest(f, "sha256").hexdigest()
        return _sha[key]
    except OSError:
        return None


@functools.cache
def gui_version():
    """`git describe` of a source checkout, else the installed package's version."""
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists():
        try:
            out = subprocess.run(["git", "describe", "--always", "--dirty", "--tags"], cwd=root, capture_output=True,
                                 text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        from importlib.metadata import version
        return version("nosgui")
    except Exception:
        return None


def record_path(j):
    """<log stem>.<start time>-<job id>.run.json: two jobs sharing a log (DUSK's SCF, then the task) keep a record each."""
    t = datetime.datetime.fromtimestamp(j.get("started") or time.time()).strftime("%Y%m%d-%H%M%S")
    return Path(j["log"]).with_name(f"{Path(j['log']).stem}.{t}-{j.get('id', 0)}.run.json")


def run_record(j):
    """What a finished queue job ran, with what, and how it ended: the record behind "Copy for methods"."""
    argv, cwd = j["argv"], Path(j["cwd"])

    def text(flag):  # an input file the run read, kept verbatim: the record holds what the run saw
        if flag in j.get("texts", {}):  # a job for the cluster: the file here may be another run's by now
            return j["texts"][flag]
        if flag in argv[:-1]:
            try:
                return Path(cwd, argv[argv.index(flag) + 1]).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None

    def when(t):
        return t and datetime.datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")
    try:
        with open(j["log"], "rb") as f:
            build = re.search(r"This Executable was built on: *(.*\S)", f.read(16384).decode(errors="replace"))
    except (OSError, TypeError):
        build = None
    rec = {"title": j["title"], "argv": list(argv), "cwd": str(cwd), "status": j["status"], "code": j.get("code"),
           "error": j.get("error"), "stopped": j.get("stopped"), "started": when(j.get("started")),
           "ended": when(j.get("ended")), "gui_version": gui_version(), "library": str(j["dll"]),
           "library_sha256": library_sha256(j["dll"]), "library_build": build and build.group(1)}
    if where := j.get("where"):  # the cluster's own NoSpherA2 ran, not the library here
        rec.update(library=f"NoSpherA2 on the cluster {where['host']}", library_sha256=None, cluster={**where, "job": j.get("number")})
    if j.get("task"):
        rec["task"] = j["task"]
    for key, flag in (("xcw_settings", "-XCW_settings"), ("dusk_toml", "-occ")):
        if (t := text(flag)) is not None:
            rec[key] = t
    if "dusk_toml" in rec:  # how the exchange was made, from the SCF's own log
        from nosgui.dusk import SCF_LOG, parse_scf_log
        with contextlib.suppress(OSError):
            if (cwd / SCF_LOG).stat().st_mtime >= (j.get("started") or 0) - 1:
                rec["dusk_options"] = parse_scf_log((cwd / SCF_LOG).read_text(errors="replace"))["options"]
    return rec


def write_record(j):
    """Writes the job's own record (record_path) next to its log; returns its path, or None when there is no log folder."""
    if not j.get("log"):
        return None
    p = record_path(j)
    p.write_text(json.dumps(run_record(j), indent=1, default=str), encoding="utf-8")
    return p


PARTITIONS = {"-becke": "Becke", "-tfvc": "TFVC", "-mbis": "MBIS", "-embis": "EMBIS"}


def methods_sentence(rec):
    """One sentence for a paper's methods section, from what the record holds and nothing else."""
    argv, task = rec["argv"], rec.get("task") or {}
    opts = task.get("options") or {}
    arg = lambda f: argv[argv.index(f) + 1] if f in argv[:-1] else None
    lib = [x for x in (rec.get("library_build"), rec.get("library_sha256") and f"library SHA-256 {rec['library_sha256'][:16]}") if x]
    nos = f"NoSpherA2 ({', '.join(lib)})" if lib else "NoSpherA2"
    from nosgui.dusk import fitting_text, method_name
    if (toml := rec.get("dusk_toml")) is not None:
        m = {k: v.strip() for k, v in re.findall(
            r'^\s*(method|basis|td_functional|df-basis|jk|cosx_grid|task|ccsd_backend)\s*=\s*"?([^"#\r\n]*)', toml, re.M)}
        if ran := re.search(r"cosx grid (\d)", rec.get("dusk_options") or ""):
            m.update(jk="cosx", cosx_grid=ran[1])
        fit = " and ".join(fitting_text(m, new=False))  # an automatic COSX is in the options; a record without them is an older library's
        level = f" at the {method_name(m['method'], m.get('td_functional'))}/{m['basis']} level" if "method" in m and "basis" in m else ""
        return f"The wavefunction was computed{level} with DUSK in {nos}{', with ' + fit if fit else ''}."
    table = makes_table(argv)
    parts = []
    if model := arg("-SALTED"):  # -wfn is then only the molecule the density was predicted for
        # the Hirshfeld surface itself is cut from spherical atoms: only its potential is the model's
        parts.append(("with the electrostatic potential " if "-hirshfeld_surface" in argv else "")
                     + f"from an electron density predicted by the SALTED model {Path(model).name}"
                     + (f" for {Path(w).name}" if (w := arg("-wfn")) else ""))
    elif opts.get("source") == "dusk" and opts.get("dusk_method") and opts.get("dusk_basis"):
        cosx = "COSX exchange, " if 'jk = "cosx"' in (task.get("dusk_toml") or "") else ""
        parts.append(f"from a {method_name(opts['dusk_method'])}/{opts['dusk_basis']} wavefunction computed with DUSK ({cosx}density fitting)")
    elif w := arg("-wfn"):
        parts.append(f"from the wavefunction {Path(w).name}")
    predicted = table and model  # its table holds the model's own atoms: partition and grid accuracy do not enter
    if not predicted and (part := next((v for f, v in PARTITIONS.items() if f in argv), None)):
        parts.append(f"{part} partition")
    elif table and not predicted and opts.get("partition") == "hirshfeld":  # Hirshfeld has no flag: only the task's choice says it
        parts.append("Hirshfeld partition")
    if (acc := arg("-acc")) and not predicted:
        parts.append(f"integration accuracy {acc}")
    if "-twin" in argv:
        parts.append("with twin laws")
    if "-ED" in argv:
        parts.append("for electron diffraction")
    what = "Aspherical form factors were computed" if table else f"“{task.get('title') or rec['title']}” was run"
    return f"{what} with {nos}" + "".join(f", {p}" for p in parts) + "."


def copy_methods(path):
    """Puts the methods sentence of the record at path on the clipboard; returns it (None: the record is unreadable)."""
    from PySide6 import QtGui
    try:
        text = methods_sentence(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    QtGui.QGuiApplication.clipboard().setText(text)
    return text


class Runner(QtCore.QObject):
    """One NoSpherA2 job in a worker process; streams the -out log, Cancel kills the worker.

    NoSpherA2 draws a progress bar by seeking back to the start of its line in the log and rewriting it
    ("[###" grows to "[######" in place, ending in "] 100% " and a newline). `output` therefore gets complete
    lines only; the unfinished last line is re-read on every poll and sent once its newline is there (or at the
    end of the job), so the concatenated output equals the final file. `progress` reports the bar being drawn,
    parsed from the last 2 KB of the file."""
    output = QtCore.Signal(str)
    detail = QtCore.Signal(str)  # what the job writes into NoSpherA2_cube.log: maps say there what they compute
    progress = QtCore.Signal(str, float)
    done = QtCore.Signal(int, bool)  # exit code, crashed or killed
    finished = QtCore.Signal(dict)  # the job record
    cubes = None  # the NoSpherA2_cube.log of the job
    since = None  # its outputs are the files written from here on; None: from its start on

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
        self.cubes = Path(cwd, "NoSpherA2_cube.log")
        self.cubes_old, self.cubes_pos = self._stamp(self.cubes), 0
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
            return self._fail(f"An earlier result could not be set aside, so the job was not started: {e}")
        self.proc.setWorkingDirectory(START_DIR)  # not the job folder: the worker changes there after its imports
        exe, *args = command()
        self.proc.start(exe, args)
        if self.proc.state() != QtCore.QProcess.NotRunning:
            self.proc.write(json.dumps({"dll": str(dll), "cwd": str(cwd), "argv": argv}).encode())
            self.proc.closeWriteChannel()
        self.timer.start()

    def cancel(self):
        if self.running():
            self.job["cancelled"] = True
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
        """Files set aside go back unless the job wrote a new, different one; returns those kept under numbered names.
        After a failed job the earlier table always goes back; what it wrote is kept as experimental_failed.<ext>."""
        kept, self.kept_starts, self.given_back = [], [], set()
        for dst, mtime, size in self.staged:
            k = self.stage_kept.get(dst)
            try:
                if (st := dst.stat()).st_mtime_ns == mtime and st.st_size == size:
                    dst.unlink()  # the job never rewrote the copy: it was only read, so it goes again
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
                if p.exists() and filecmp.cmp(p, k, shallow=False):  # the same again (or only read): one is enough
                    k.unlink()
                    continue
                if failed and p.exists():
                    p.replace(p.with_name(f"{p.stem}_failed{p.suffix}"))
                if not p.exists():
                    k.rename(p)
                    self.given_back.add(p)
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

    def _stamp(self, path=None):
        try:
            s = os.stat(path or self.log)
            return s.st_mtime_ns, s.st_size
        except OSError:
            return None

    def _poll(self, final=False):
        from nosgui.results import parse_progress
        if self.proc.state() == QtCore.QProcess.Starting and time.time() - self.job["started"] > START_TIMEOUT:
            self.proc.kill()
            return self._fail(f"The worker process did not start within {START_TIMEOUT} s.")
        self._poll_cubes(final)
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

    def _poll_cubes(self, final):
        """NoSpherA2_cube.log, once this job writes it: its new complete lines go to `detail`."""
        if self.cubes is None or (now := self._stamp(self.cubes)) in (None, self.cubes_old):  # none, or an earlier run's
            return
        self.cubes_old = None
        try:
            with open(self.cubes, "rb") as f:
                f.seek(self.cubes_pos if now[1] >= self.cubes_pos else 0)
                data = f.read()
                end = f.tell()
        except OSError:
            return
        text = data if final else data[:data.rfind(b"\n") + 1]
        if text:
            self.cubes_pos = end - len(data) + len(text)
            self.detail.emit(text.decode(errors="replace"))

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
            for p in merge_copies(j["cwd"], argv):  # not results; one that was there before had been set aside
                if os.path.normcase(os.path.abspath(p)) not in _named(j["cwd"], argv) and p.name != "combined.tsc":
                    with contextlib.suppress(OSError):
                        p.unlink(missing_ok=True)
            xcw = None
            if "-do_XCW" in argv:
                from nosgui.xcw_monitor import read_run
                xcw = read_run(j["cwd"], self.log, self.since or j["started"])
            steps = xcw is not None and j.get("cancelled")  # a cancelled fit keeps the steps it had finished
            outputs = [] if crashed and not steps else \
                classify_outputs(list(dict.fromkeys(output_folders(j["cwd"], argv))), self.since or j["started"])
            if steps:
                outputs = [o for o in outputs if xcw.has_files(Path(o["path"]).name)]
        finally:
            kept = self._put_back(failed)  # the earlier table goes back even if collecting failed
        outputs += [{"kind": "tsc" if k.suffix in (".tsc", ".tscb") else "other", "path": k,
                     "label": f"Earlier {'coefficients' if k.suffix == '.npy' else 'table' if k.suffix in ('.tsc', '.tscb') else 'file'}, kept as {k.name}"} for k in kept]
        outputs += [{"kind": "wavefunction", "path": k, "label": f"Earlier wavefunction, kept as {k.name}"}
                    for k in getattr(self, "kept_starts", [])]
        if not failed and not self.job["stopped"] and (self.old is not None or self._stamp() is None):
            # the library opens its log first: none (or the earlier run's, untouched) means it could not write here
            self.job["error"] = (f"NoSpherA2 ended without writing its log ({self.log.name}), so nothing was computed. "
                                 f"Check that files can be written in {self.job['cwd']}.")
        elif not failed and not self.job["stopped"] and xcw is not None and xcw.stopped and not xcw.rows and not xcw.excited:
            self.job["error"] = f"The fit has no result, its first step did not converge: {xcw.stopped}"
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
    with now=True while another runs starts at once in a Runner of its own (side; its record has "beside"). So does a job
    for the compute cluster (its record has "where", the cluster's settings): it is "queued" while it waits there, holds up
    no job here and outlives the window (cluster.ClusterRunner)."""
    changed = QtCore.Signal()
    jobStarted = QtCore.Signal(dict)
    jobFinished = QtCore.Signal(object)  # not dict: that hands each slot a copy, and what the window adds would be lost
    output = QtCore.Signal(str)
    progress = QtCore.Signal(str, float)  # the queue's job (the Log tab's bar)
    jobProgress = QtCore.Signal(int, str, float)  # any running job, by id (its task panel)
    clusterNews = QtCore.Signal(object)  # a job on the cluster has another state, or more of its log is here
    cluster_dir = None  # where the records of jobs on the cluster are kept (Main)
    keep = staticmethod(lambda id: {})  # what else goes into the record of job `id` (Main)

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.runner = Runner(self, env)
        self.runner.output.connect(self.output)
        self.runner.detail.connect(self.output)
        self.runner.progress.connect(self.progress)
        self.runner.progress.connect(lambda t, f: self.current and self.jobProgress.emit(self.current["id"], t, f))
        self.runner.finished.connect(self._finished)
        self.jobs, self.current, self.next_id, self.finishing, self.side = [], None, 0, False, {}
        self.ended = []  # every job that ran, also those taken off the list: their nodes stay in the Project tree
        self.made = {}  # {path: stamp} of what these jobs wrote: a file that is another now is the user's
        self.requests_over = set()  # jobs on the cluster that ended here; their record may still be on the disk (restore)
        self.asking, self.cluster_timer = set(), QtCore.QTimer(self, timeout=self._ask_cluster)

    def add(self, dll, cwd, argv, title="", first=False, now=False, stage=(), where=None):
        """Raises ValueError for an -out without a file name or a missing folder, before queueing. first: ahead of
        every waiting job (a task after the SCF that made its wavefunction); now: start at once, beside a running job;
        where: the settings of the cluster it is to run on (ValueError when it cannot)."""
        if problem := folder_problem(cwd, log_path(cwd, argv)):
            raise ValueError(problem)
        if where:
            from nosgui.cluster import new_record
            return self._to_cluster(new_record(where, cwd, argv, title, stage), dll).rec["id"]
        self.next_id += 1
        at = next((i for i, j in enumerate(self.jobs) if j["status"] == "queued"), len(self.jobs)) if first else len(self.jobs)
        self.jobs.insert(at, {"id": self.next_id, "dll": dll, "cwd": Path(cwd), "argv": list(argv), "title": title,
                              "status": "queued", "stage": list(stage), "step": first})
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
        mine = job_folders(cwd, argv)
        return any(mine & job_folders(j["cwd"], j["argv"]) for j in self.running_jobs() if not j.get("where"))

    def step_waits(self, cwd, argv=()):
        """The next step of a run here waits for its turn in this folder: nothing may come between it and the file it reads."""
        mine = job_folders(cwd, argv)
        return any(j["status"] == "queued" and j.get("step") and not j.get("where") and mine & job_folders(j["cwd"], j["argv"]) for j in self.jobs)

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

    def _to_cluster(self, record, dll=None, lock=None):
        """A job for the cluster into the list: a new one is sent, one with "restored" looked for."""
        from nosgui.cluster import EVERY, ClusterRunner
        self.cluster_dir.mkdir(parents=True, exist_ok=True)
        lock = lock or QtCore.QLockFile(str(self.cluster_dir / f"{record['request']}.lock"))  # a second window leaves it alone
        lock.setStaleLockTime(0)
        if not lock.isLocked() and not lock.tryLock(0):
            return None
        self.next_id += 1
        record.update(id=self.next_id, dll=str(dll or ""))
        r = self.side[self.next_id] = ClusterRunner(self, record, lock)
        j = {"id": self.next_id, "dll": record["dll"], **r.job, "status": "running" if record.get("started") else "queued", "beside": True, "stage": [],
             "where": record["where"], "number": record.get("number")}
        if record.get("task"):
            j["task"] = record["task"]
        self.jobs.append(j)

        def news(status=None):
            j.update({k: r.job[k] for k in ("note", "log", "started")}, number=r.rec.get("number"))
            if status:
                j["status"] = status
                self.jobStarted.emit(j)
            self.clusterNews.emit(j)
        r.news.connect(news)
        r.began.connect(lambda: news("running"))
        r.finished.connect(lambda rec: self._finished(rec, j))
        if not self.cluster_timer.isActive():
            self.cluster_timer.start(EVERY * 1000)
        self.changed.emit()
        if not record.get("restored"):
            QtCore.QTimer.singleShot(0, r.submit)  # once the caller has noted what belongs to it (keep)
        elif not record.get("number"):
            QtCore.QTimer.singleShot(0, r.look)
        else:
            QtCore.QTimer.singleShot(0, self._ask_cluster)
        return r

    def restore(self):
        """The jobs an earlier window left on the cluster, back in the list as they were sent; returns [(id, record)].
        damaged: the records that could not be read; they stay where they are."""
        found, out, self.damaged = [], [], []
        for p in self.cluster_dir.glob("*.job") if self.cluster_dir and self.cluster_dir.is_dir() else ():
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
                if rec["request"] != p.stem or not {"where", "cwd", "argv", "title", "args", "files", "sent", "texts", "stamps", "rewrites"} <= set(rec):
                    raise ValueError("incomplete")
                found.append(rec)
            except FileNotFoundError:  # another window's job has just ended
                continue
            except (OSError, ValueError, KeyError, TypeError):
                self.damaged.append(p)
        for p in self.cluster_dir.glob("*") if self.cluster_dir and self.cluster_dir.is_dir() else ():
            with contextlib.suppress(OSError):  # the log and the run record of a job that brought nothing back
                if p.name.endswith((".log", ".run.json")) and p.name[:32] not in self.requests_over and not p.with_name(p.name[:32] + ".job").exists() and time.time() - p.stat().st_mtime > 86400:
                    p.unlink()
        for rec in sorted((r for r in found if r["request"] not in self.requests_over), key=lambda r: r["sent"]):
            if r := self._to_cluster({**rec, "restored": True}, rec.get("dll")):
                out.append((r.rec["id"], r.rec))
        return out

    def _ask_cluster(self):
        """The state of every job on a cluster, and the logs of those that run: two logins for all of them together."""
        from nosgui.cluster import client
        from nosgui.project import Call
        live = [r for r in self.side.values() if hasattr(r, "rec")]
        if not live:
            return self.cluster_timer.stop()
        groups = {}
        for r in live:
            if r.follows():
                groups.setdefault((r.rec["where"]["host"], r.rec["where"].get("program")), []).append(r)
        for key, rs in groups.items():
            if key in self.asking:
                continue
            self.asking.add(key)

            def ask(where=rs[0].rec["where"], numbers=[r.rec["number"] for r in rs]):
                c = client(where)
                rows = c.status(numbers)
                on = [n for n, row in rows.items() if row["state"] in ("RUNNING", "COMPLETING")]
                try:
                    return rows, c.tail(on) if on else {}
                except Exception:  # one folder that is gone must not hide the state of the other jobs
                    return rows, {}

            def told(answer, error, key=key, rs=rs):
                self.asking.discard(key)
                for r in rs:
                    if error is None:
                        r.seen(answer[0].get(r.rec["number"]), answer[1].get(r.rec["number"], ""))
                    else:
                        r.silent(error)
            Call(ask, told, self)

    def running_jobs(self):
        """The queue's job first, then the ones beside it."""
        out = [j for j in self.jobs if j["status"] == "running" and j is not self.current]
        return [self.current, *out] if self.current else out

    def cancel(self, id):
        j = next(j for j in self.jobs if j["id"] == id)
        if j.get("where"):  # the list says "cancelled" once the cluster has said so
            if j["id"] in self.side:
                self.side[j["id"]].cancel()
        elif j["status"] == "queued":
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
        if j := next((j for j in self.jobs if j["status"] == "queued" and not j.get("where")), None):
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
            r = self.side.pop(j["id"])
            r.deleteLater()
        status = j["status"]
        j.update(record)
        j["status"] = "cancelled" if status == "cancelled" or record.get("cancelled") else "failed" if record["error"] or record["crashed"] or \
            record["code"] and not record["stopped"] else "stopped" if record["stopped"] else "done"
        if j["status"] == "cancelled":  # what it had printed is no reason
            j["error"] = None
        self._repoint({k: p for p, k in record.get("set_aside", {}).items() if p.exists() and not k.exists()}, j)  # put back
        if j.get("where"):  # it wrote here only at its end, maybe in the same second as another: by name, not by time
            self.requests_over.add(r.rec["request"])
            self._repoint({p: k for p, k in record.get("set_aside", {}).items() if k.exists() and p not in r.theirs}, j)
            wrote = [p.with_name(f"{p.stem}_failed{p.suffix}") if p in r.given_back else p for p in r.placed]
            now = {there(p) for p in wrote}
            for other in self.ended:
                for o in [*other["outputs"], *([other] if there(other.get("log") or "") in now else [])]:
                    if o is other or there(o["path"]) in now:
                        o["overwritten"] = j["title"]
        else:
            self.mark_overwritten(j)
            wrote = [p for p in [*(o["path"] for o in j["outputs"]), j["log"]] if (stamp(p) or [0, 0])[1] >= (j["started"] - 1) * 1e9]
        self.made.update({there(p): stamp(p) for p in wrote})
        self.ended.append(j)
        try:
            j["record"] = None if j.get("where") and not wrote else write_record(j)
        except OSError:  # a read-only or vanished folder: the job's own result counts, not its record
            j["record"] = None
        self.finishing = True
        try:
            self.jobFinished.emit(j)
        finally:
            self.finishing = False
        self.changed.emit()
        QtCore.QTimer.singleShot(0, self._go_on)  # not from inside the QProcess's own finished handler

    def _go_on(self):
        """The next job; results from the cluster that waited for the folder come before it."""
        for r in list(self.side.values()):
            if hasattr(r, "rec"):
                r.resume()
        self._next()

    def _repoint(self, moved, job):
        """A later job set an earlier job's table aside (or gave it back): the earlier job's outputs follow the file,
        so its result never shows the later job's table."""
        key = lambda p: os.path.normcase(os.path.abspath(p))
        moved = {key(a): Path(b) for a, b in moved.items()}
        for o in (o for other in self.ended if other is not job for o in other["outputs"]):
            if (to := moved.get(key(o["path"]))) is not None:
                o["path"], o["note"] = to, f"renamed to {to.name}: a later run in this folder wrote a file of this name"

    def mark_overwritten(self, job):
        """What earlier jobs made and `job` (ended, or still running) wrote anew gets "overwritten": the title of `job`,
        so that an old entry never shows another run's numbers as its own; an earlier job's log is marked on the job.
        Told by the file's time: one set aside keeps its old time, and a cancelled job may list no outputs."""
        mine = job_folders(job["cwd"], job["argv"]) | {os.path.normcase(os.path.abspath(Path(job["log"]).parent))}

        def hit(path):
            try:
                return os.path.normcase(os.path.abspath(Path(path).parent)) in mine and os.stat(path).st_mtime > job["started"]
            except OSError:  # gone
                return False
        for other in self.ended:
            if other["ended"] > job["started"]:  # itself, or a job that ran beside it
                continue
            for o in other["outputs"]:
                if hit(o["path"]):
                    o["overwritten"] = job["title"]
            if other.get("log") and hit(other["log"]):
                other["overwritten"] = job["title"]
