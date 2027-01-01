"""Runs on a compute cluster instead of on this computer, through JobDesk (the group's interface to Slurm; its package
`jobdesk` logs in with the user's own ssh). "Cluster" is the computer here, never a cluster of molecules.

ClusterRunner is the Runner of one such job. Every JobDesk call is one login and blocks, so it runs in a thread
(project.Call); the rest is on the GUI thread. The job's record (<request number>.job in the data folder) is written
before anything is sent: after a restart JobQueue.restore finds the job by it and never submits it again."""
import contextlib, hashlib, json, os, re, secrets, shutil, sys, threading, time
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui import external
from nosgui.project import STRUCTURE_EXT, Call
from nosgui.runner import Runner, free_name, log_path, merge_copies, set_aside, stamp, there, writes

KIND = "nosphera2"  # JobDesk's job type: one NoSpherA2 command, its options in "args", its input files in "data"
OURS = ("args", "data")  # the fields the program fills in; the user sets the others once (ClusterDialog)
LOG = "NoSpherA2.log"  # what the job type shows while the job runs
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")  # file names JobDesk takes
EVERY = 30  # s between two questions; JobDesk itself looks at Slurm's queue once a minute
UNKNOWN_FOR = 600  # s to wait for Slurm to say how a job ended
MISSING_FOR = 60  # s until a finished job's absent log counts as lost: the cluster shows new files late
WHY = {"TIMEOUT": "The job reached its time limit on the cluster. Set a longer one in File > Compute cluster… and run it again.",
       "NODE_FAIL": "The cluster's computer failed during the job. Run it again.",
       "OUT_OF_MEMORY": "The job needed more memory than it had asked for on the cluster. Set more in File > Compute cluster… and run it again.",
       "CANCELLED": "The job was cancelled on the cluster.",
       "UNKNOWN": "The cluster does not say how the job ended; its log may."}
ABSENT_FOR = 180  # s a job must be missing from the cluster's list to count as never arrived: JobDesk's list may be a minute old
LOST = ("The cluster says the job has finished, but its results are not there: copying them from the computer it ran on must have failed. "
        "Run it again.")
NO_DUSK = "The NoSpherA2 chosen on the cluster has no DUSK, so it cannot calculate this. Choose a version with DUSK in File > Compute cluster…, or run the task on this computer."
_clients = {}


def client(where):
    """The JobDesk connection for these settings, one for the whole program (it limits the logins at one time)."""
    try:
        import jobdesk
    except ImportError:
        raise ValueError("This program lacks the package “jobdesk”, so nothing can run on the cluster. Ask whoever looks after the cluster "
                         f"for the JobDesk folder and to install the package in it (client) for this Python: {sys.executable}") from None
    key = where["host"], where.get("program") or None
    return _clients.get(key) or _clients.setdefault(key, jobdesk.Cluster(key[0], program=key[1]))  # called from several threads


def seconds(elapsed):
    """Slurm's running time ("1-02:03:04", "02:03") in seconds; None for anything else."""
    m = re.fullmatch(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)", str(elapsed))
    return m and sum(int(n or 0) * f for n, f in zip(m.groups(), (86400, 3600, 60, 1)))


def again(error):
    """A JobDesk error where trying later helps (no connection)."""
    return type(error).__name__ == "Unreachable"


def plain(error):
    """An error in words, without a full stop; one of this computer's disk (JobDesk wraps it) by the file's name and reason."""
    e = error if isinstance(error, OSError) else error.__cause__
    if not isinstance(e, OSError):
        return str(error).rstrip(". ")
    name = Path(e.filename2 or e.filename or "").name
    return (f"{name}: " if name else "") + (e.strerror or str(e)).rstrip(". ")


def stopped(error):
    return type(error).__name__ == "Stopped"


def companions(path, argv):
    """What NoSpherA2 reads by itself beside a wavefunction file: the CI of DUSK, ORCA's output, and for NBO the .gbw."""
    if path.suffix.lower() in STRUCTURE_EXT - {".xyz", ".cif"}:
        names = {path.with_suffix(e) for e in (".ci_dets", ".ci_rdm2", ".out", ".log")}
        if any(str(a).startswith("-nbo") for a in argv):
            stem = path
            while stem.suffix:  # job.mdci.nat: job.mdci.gbw, job.gbw
                names.add(stem.with_suffix(".gbw"))
                stem = stem.with_suffix("")
        yield from sorted(p for p in names if p.is_file() and p.name != LOG)


def command(cwd, argv, stage=()):
    """(the options as one line, {name on the cluster: file here}) of a command: the job has one flat folder of its own, so
    each file goes by its bare name, with those named in its text inputs. ValueError when it cannot run there."""
    files = {}

    def send(path, name=None):
        name = name or path.name
        if not NAME.fullmatch(name) or name == "job.sh":
            raise ValueError(f"The cluster cannot take the file name “{name}”: use only letters without accents, digits and _ . + - "
                             "(rename the file), or run the task on this computer.")
        if name in files and not os.path.samefile(files[name], path):
            raise ValueError(f"Two different files of this task are called {name}, and on the cluster they lie in one folder: rename one.")
        files[name] = path
        return name

    for source, target in stage:
        send(Path(source), Path(target() if callable(target) else target).name)
    args, before, skip = [], "", False
    for a in map(str, argv):
        if skip or a in ("-out", "-cpus"):  # the log has a fixed name there, and the CPUs are the job's
            skip = not skip
            continue
        p = Path(cwd, a)
        if a.startswith("-"):
            pass
        elif p.is_file():
            a = send(p)
            for c in companions(p, argv):
                send(c)
        elif p.is_dir() and before.startswith("-SALTED"):  # its folder holds one file, which the job finds in its own
            models = [m for m in p.iterdir() if m.suffix == ".salted"]
            if len(models) != 1:
                raise ValueError(f"The SALTED model in {p} cannot be sent to the cluster: only a folder with one .salted file can.")
            send(models[0])
            a = "."
        elif Path(a).is_absolute():
            raise ValueError(f"The command names {a}, which the cluster cannot reach: run this task on this computer.")
        if not a or re.search(r"\s", a):
            raise ValueError(f"The cluster cannot take the option value “{a}” (spaces): run this task on this computer.")
        args.append(a)
        before = a
    for p in [p for p in files.values() if p.suffix.lower() in (".toml", ".job", ".txt")]:  # DUSK's input, molecules of a crystal, XCW settings
        if p.suffix.lower() == ".toml" and external.split_command(p.read_bytes().decode("utf-8", "replace"))[1]:
            raise ValueError("The search uses a machine-learned potential, which is installed only on this computer. Run the task on this "
                             "computer, or choose DUSK’s own forces for the search.")
        text = p.read_text(encoding="utf-8", errors="replace")
        quoted = re.findall(r'"([^"\n]*)"', text) if p.suffix.lower() == ".toml" else []  # a name with spaces
        for word in {*re.split(r"[\s\"'=,;\[\]]+", text), *quoted} - {"", "."}:
            if Path(p.parent, word).is_file():
                if Path(word).name != word:
                    raise ValueError(f"{p.name} names the file {word} by its folder, which the cluster does not have: put the file "
                                     f"beside {p.name} and give only its name.")
                send(Path(p.parent, word))
    return " ".join(args), files


def job_name(title):
    return re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:50] or "NoSpherA2"


class ClusterRunner(Runner):
    """One job on the cluster. `began` when it starts to run; `news` when its state or log changed; `finished` with the record
    as from Runner, once the results are in the job's folder here."""
    began = QtCore.Signal()
    news = QtCore.Signal()

    def __init__(self, queue, record, lock=None):
        super().__init__(queue)
        self.queue, self.rec, self.lock, self.stdout = queue, record, lock, ""
        self.path = queue.cluster_dir / f"{record['request']}.job"
        # wanted: the user cancelled it, maybe before the program was closed
        self.halt, self.wanted, self.doubt = threading.Event(), bool(record.get("wanted")), bool(record.get("doubt"))
        self.missing = self.refused = None  # refused: why the last try to send it failed
        self.absent = self.ran = None  # since when the cluster's list lacks it; the seconds it ran, as Slurm says
        self.ending = False  # it has ended there: from now on Cancel drops its results
        self.held, self.retry = None, QtCore.QTimer(self, interval=1000, timeout=self.resume)  # results that wait for the folder
        self.lost = ""  # why a further Cancel gives the job up: the cluster cannot be asked, or its results not be copied
        self.folder = ""  # where it is on the cluster
        self.busy, self.over, self.reason, self.unknown = False, False, None, None  # busy: a call of this job is under way
        cwd = Path(record["cwd"])
        self.placed, self.given_back = set(), set()  # its files, as they were put into the folder; earlier ones put back there
        self.logged = False  # NoSpherA2 wrote its log
        self.theirs = set()  # files that somebody else wrote there while it was away, kept under another name
        self.cubes = self.log = None  # log: this run's, once it is here
        self.stage = cwd / f".cluster-{record['request'][:8]}"  # on the disk of the results: they only have to be renamed
        self.job = {"title": record["title"], "argv": record["argv"], "cwd": cwd, "log": self.path.with_suffix(".log"),
                    "started": record.get("started"), "ended": None, "code": None, "crashed": False, "outputs": [], "error": None,
                    "stopped": None, "note": "", "texts": record["texts"]}
        self.done.connect(self._over)

    def _call(self, fn, then):
        self.busy = True

        def back(result, error):
            self.busy = False
            if not self.over:
                then(result, error)
        Call(fn, back, self)

    def say(self, note):
        if note != self.job["note"]:
            self.job["note"] = note
            self.news.emit()

    def save(self):
        """The record, whole or not at all: it is all that finds the job again."""
        self.rec.update(self.queue.keep(self.rec["id"]))
        self.rec.update(started=self.job["started"], doubt=self.doubt, wanted=self.wanted)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(self.rec, default=str), encoding="utf-8")
        os.replace(new, self.path)

    def data(self):
        """What is sent. DUSK's input goes without "threads": it is this computer's number and would beat the job's CPUs."""
        out = dict(self.rec["files"])
        if text := self.rec["texts"].get("-occ"):
            name = Path(self.job["argv"][self.job["argv"].index("-occ") + 1]).name
            out[name] = str(self.path.with_name(f"{self.rec['request']}-{name}"))
            Path(out[name]).write_text(re.sub(r"(?m)^[ \t]*threads[ \t]*=.*\n?", "", text), encoding="utf-8")
        return out

    def changed(self):
        """The first input that is no longer the file Run was pressed for."""
        return next((n for n, was in self.rec["stamps"].items() if stamp(self.rec["files"][n]) != was), None)

    # ---- handing over ------------------------------------------------------------------------------------
    def submit(self):
        if self.over:
            return
        if self.wanted:
            return self.look() if self.doubt else self.end(1)
        r = self.rec
        if name := self.changed():
            self.refused = f"{name} was changed or removed after Run was pressed, so the job was not sent. Run it again."
            return self.look() if self.doubt else self.end(1, self.refused)
        try:
            data = self.data()
            self.save()
        except (OSError, ValueError) as e:
            self.refused = f"The job was not sent, because a file could not be read or written: {plain(e)}. Run it again."
            return self.look() if self.doubt else self.end(1, self.refused)
        self.say("sending the files")
        self._call(lambda: client(r["where"]).submit(KIND, job_name(r["title"]), {**r["where"]["values"], "args": r["args"], "data": data},
                                                     request=r["request"], stop=self.halt), self._submitted)

    def _submitted(self, number, error):
        if error is None:
            return self._found(number)
        if again(error):  # it may have arrived all the same: the same request number is never started twice
            self.doubt = True
            self.say(f"no connection, trying again: {error}")
            return QtCore.QTimer.singleShot(EVERY * 1000, self.submit)
        if self.doubt:  # an earlier try may have become a job
            self.refused = None if stopped(error) else str(error)
            return self.look()
        self.end(1, None if stopped(error) else str(error))

    def _found(self, number):
        self.rec["number"], self.doubt, self.lost = str(number), False, ""
        try:
            self.save()
        except OSError:  # the record has the request number, which finds the job as well
            pass
        self.say("waiting in the cluster's queue")
        if self.wanted:
            self.cancel()

    def look(self):
        """Whether a request whose answer never came has become a job."""
        r = self.rec
        if self.over:
            return

        def then(number, error):
            if error is None and number:
                self._found(number)
                return
            self.lost = self.wanted and f"If the job had arrived there, it runs on under the name {job_name(r['title'])}."
            if error is not None:  # whatever it is: the job may be there, so it is not given up unasked
                self.absent = None
                self.say(f"{'no connection' if again(error) else 'the cluster does not answer'}, trying again{' (cancel once more to give the job up)' if self.lost else ''}: {error}")
                QtCore.QTimer.singleShot(EVERY * 1000, self.look)
            elif time.monotonic() - (since := self.absent or time.monotonic()) < ABSENT_FOR:  # one list without it proves nothing
                self.absent = since
                self.say(f"checking whether the job has arrived{' (cancel once more to give it up)' if self.lost else ''}")
                QtCore.QTimer.singleShot(EVERY * 1000, self.look)
            else:
                self.end(1, None if self.wanted else self.refused or
                         "The program was closed before the cluster had the job, so it was not started. Run it again.")
        self._call(lambda: next((j["id"] for j in client(r["where"]).jobs() if j.get("request") == r["request"]), None), then)

    # ---- following ---------------------------------------------------------------------------------------
    def follows(self):
        """Its state is to be asked for."""
        return bool(self.rec.get("number")) and not self.busy and not self.over

    def silent(self, error):
        """The cluster could not be asked."""
        if not self.over:
            self.say(f"{'not cancelled yet (cancel once more to give the job up)' if self.lost and self.wanted else 'the cluster does not answer'}: {error}")

    def seen(self, row, text):
        """What the cluster says: JobDesk's row of this job (None: not known there), the end of its output."""
        if self.busy or self.over:
            return
        if row is None:
            return self.end(1, f"The cluster no longer knows the job {self.rec['number']}. Run it again.")
        state, self.lost, self.folder = row["state"], "", row.get("folder") or ""
        if text:
            try:
                self.job["log"].write_text(text, encoding="utf-8")
            except OSError:
                pass
        if not row["finished"]:
            if self.wanted:
                return self.cancel()
            if state in ("RUNNING", "COMPLETING") and not self.job["started"]:
                self.job["started"] = time.time()
                self.job["note"] = f"running as job {self.rec['number']}"
                try:
                    self.save()
                except OSError:
                    pass
                self.began.emit()
            elif not self.job["started"]:
                self.say(f"job {self.rec['number']} waits in the cluster's queue")
            else:
                self.say(f"running as job {self.rec['number']}")
            return self.news.emit() if text else None
        if self.rec.get("drop") or self.wanted and state == "CANCELLED":  # drop: cancelled while its results were copied
            return self.end(1, None)
        if state == "UNKNOWN":
            self.unknown = self.unknown or time.monotonic()
            if time.monotonic() - self.unknown < UNKNOWN_FOR:
                return
        self.job["cancel_late"] = self.job.get("cancel_late") or self.wanted  # no step after it starts then
        self.wanted = False  # it had ended before the cancelling reached it: its results count
        if (ran := seconds(row.get("elapsed"))) is not None:  # not the wait before it, nor the time until it was seen
            self.ran, self.job["started"] = ran, time.time() - ran
        self._fetch(state)

    def _fetch(self, state):
        r = self.rec
        self.halt.clear()  # a Cancel that came too late must not stop the copying
        self.ending, cwd = True, self.job["cwd"]
        # it is made again, now or at the last try: the window says so
        self.job["made_folder"] = not cwd.is_dir() or self.job.get("made_folder", False) and not any(p != self.stage for p in cwd.iterdir())
        waited = self.missing is not None and time.monotonic() - self.missing >= MISSING_FOR
        self.say("copying the results")

        def get():
            c = client(r["where"])
            names = [f["name"] for f in c.files(r["number"]) if (f["name"] not in r["files"] or f["name"] in r["rewrites"]) and f["name"] != "job.sh"
                     and not re.fullmatch(r"dusk-.*\.tmp", f["name"])]  # DUSK's, left behind when it was killed
            if LOG in names or names and waited and state != "COMPLETED":
                c.fetch(r["number"], self.stage, names, overwrite=True, stop=self.halt)  # the folder is this job's alone
            return names

        def then(names, error):
            if error is None:
                if LOG not in names and not waited:
                    self.missing = self.missing or time.monotonic()
                    return self.say("waiting for the results to appear on the cluster")  # the next look at the state asks again
                if LOG not in names and state == "COMPLETED":
                    return self.end(1, LOST)
                return self._install(state, names)
            if stopped(error) or self.halt.is_set() and self.wanted:
                return self.end(1, None)
            place = f"(job {r['number']}{', folder ' + self.folder if self.folder else ''})"
            if again(error):  # the next look at the state fetches again
                self.lost = f"The results are still on the cluster {place}."
                return self.say(f"no connection, trying again (Cancel gives up): {error}")
            if isinstance(error, OSError) or isinstance(error.__cause__, OSError):  # a full disk, a locked file: the user can help it
                self.lost = f"The results are still on the cluster {place}."
                return self.say(f"the results cannot be copied, trying again (Cancel gives up): {plain(error)}")
            self.end(1, f"The job has ended, but its results could not be copied: {plain(error)}. They are on the cluster {place}.")
        self._call(get, then)

    def _install(self, state, names):
        """The results from the hidden folder into the job's own, as NoSpherA2 would have written them here."""
        if self.over:
            return
        if self.halt.is_set() and self.wanted:
            return self.end(1, None)
        cwd, argv = self.job["cwd"], self.job["argv"]
        if self.queue.busy_folder(cwd, argv) or self.queue.step_waits(cwd, argv):  # that run would take these files for its own
            self.busy, self.held = True, (state, names)
            self.say("waits for a running job in the same folder")
            return self.retry.start()
        said = f"slurm-{self.rec['number']}.out"
        now = time.time()
        self.since = now - 0.5
        self.job["started"] = self.job["started"] or self.rec["sent"]
        if self.ran is not None:  # without the wait for the folder
            self.job["started"] = now - self.ran
        try:
            self._undo()
            self.kept.update(set_aside(cwd, argv))
            self._note_kept()
            self.job["set_aside"] = dict(self.kept)
            self.log = self.job["log"]  # from here on there is something to collect; without a log of NoSpherA2's, what the job printed
            if LOG in names:
                self.logged = True
                with contextlib.suppress(OSError):
                    self.log.unlink(missing_ok=True)  # the copy of its end
                self.job["log"] = self.log = log_path(cwd, argv) or cwd / LOG
            fixed = {p.name for p in writes(cwd, argv)}  # the cluster has one folder: a table made beside an input of another one comes here
            copies = {p.name for p in merge_copies(cwd, argv)} - {"combined.tsc", *self.rec["files"]}  # not results
            moves = []
            for name in names:
                source = self.stage / name
                if name in copies:
                    continue
                if name == said:
                    self.stdout = source.read_text(encoding="utf-8", errors="replace")
                    if LOG not in names:
                        self.log.write_text(self.stdout, encoding="utf-8")
                    continue
                if self.rec["rewrites"].get(name) == digest(source):
                    continue  # only read there
                target = self.log if name == LOG else cwd / name
                if source.suffix == ".vmd":  # the one result that names files by their full path, the cluster's
                    text = source.read_text(encoding="utf-8", errors="replace")
                    here = lambda m: f'"{(cwd / m[1]).as_posix()}"' if m[1] in names or m[1] in self.rec["files"] else m[0]
                    source.write_text(re.sub(r'"/[^"]*/([^"/]+)"', here, text), encoding="utf-8")
                os.utime(source, (now, now))  # this computer's clock: results are told from older files by their time
                moves.append((name, source, target))
            self.rec["placing"] = {str(target): [name, stamp(source)] for name, source, target in moves}
            self._note_kept()
            for name, source, target in moves:
                target.parent.mkdir(parents=True, exist_ok=True)
                theirs = target not in self.kept and self.not_ours(target)  # somebody wrote it while the job was away
                if theirs or (name in self.rec["rewrites"] or name in fixed) and target not in self.kept and target.is_file():
                    if theirs:
                        self.theirs.add(target)
                    self.job["set_aside"][target] = k = free_name(target)
                    target.rename(k)
                    self.kept[target] = k
                    self._note_kept()
                os.replace(source, target)
                self.placed.add(target)
        except OSError as e:
            return self.end(1, f"The job has ended, but its results could not be put into the folder ({plain(e)}). Another program may "
                               f"have a file open. They are in {self.stage}.")
        shutil.rmtree(self.stage, ignore_errors=True)
        self.end(0 if state == "COMPLETED" else 1, WHY.get(state) or (None if state in ("COMPLETED", "FAILED") else f"The cluster ended the job ({state})."))

    def resume(self):
        """Puts the results that wait into the folder, if it is free now."""
        self.retry.stop()
        if self.held:
            held, self.held, self.busy = self.held, None, False
            self._install(*held)

    def _undo(self):
        """The folder as it was before a program that ended while it put the results there; only once they are all here again."""
        for p, (name, was) in self.rec.pop("placing", {}).items():
            if stamp(p) == was and (self.stage / name).is_file():
                with contextlib.suppress(OSError):
                    os.unlink(p)
        for p, k in self.rec.pop("kept", {}).items():
            with contextlib.suppress(OSError):
                if os.path.isfile(k) and not os.path.exists(p):
                    os.rename(k, p)
                elif os.path.isfile(k) and stamp(k) == stamp(p):  # the copy of a file that the job reads as well
                    os.unlink(k)

    def _note_kept(self):
        """What was set aside, and what comes in its place, for a start after a crash."""
        self.rec["kept"] = {str(p): str(k) for p, k in self.kept.items()}
        with contextlib.suppress(OSError):
            self.save()

    def not_ours(self, target):
        """A file there that is another than at Run and is not, as it is now, a job's result."""
        if target == self.log or not target.is_file():
            return False
        now = stamp(target)
        return now != self.rec.get("had", {}).get(os.path.normcase(target.name)) and now != self.queue.made.get(there(target))

    # ---- the end -----------------------------------------------------------------------------------------
    def end(self, code, reason=None):
        """reason: why it failed; without one the log says it, or it was cancelled."""
        if self.over:
            return
        self.over, self.reason = True, reason
        self.job["cancelled"] = self.wanted and not reason
        self.job["note"] = ""
        self.job["started"] = self.job["started"] or time.time()
        if reason and self.log is None and (kept := [Path(k).name for k in self.rec.get("kept", {}).values() if os.path.isfile(k)]):
            self.reason = reason = f"{reason} A part of its results is in the folder already; the earlier files are kept as {', '.join(kept)}."
        if self.job["cancelled"]:
            shutil.rmtree(self.stage, ignore_errors=True)
        self._finished(code, QtCore.QProcess.NormalExit)

    def _over(self, *_):
        """Its results are collected: the record goes, before anything that follows starts."""
        for p in (self.path, *self.path.parent.glob(f"{self.rec['request']}-*.toml")):
            forget(p)
        if self.lock:
            self.lock.unlock()

    def _collect(self, code, crashed):
        outputs = super()._collect(code, crashed) if self.log else []  # no log: nothing came back
        mine = self.placed | set(self.job.get("set_aside", {}).values())
        outputs = [o for o in outputs if Path(o["path"]) in mine]  # another job's may have come within the same second
        for o in [o for o in outputs if o["path"] in self.given_back]:  # the earlier file is back under this name (_put_back)
            o["path"] = (p := Path(o["path"])).with_name(f"{p.stem}_failed{p.suffix}")
            if not o["path"].exists():
                outputs.remove(o)
        if self.logged and "-occ" in self.job["argv"] and self.log.is_file() and "DUSK" not in self.log.read_text(errors="replace"):
            self.reason = self.reason or NO_DUSK  # NoSpherA2 without it reads the same option for OCC, and ends well
        if self.reason:
            self.job["error"] = self.reason
        elif code and not self.job["error"]:
            self.job["error"] = "The job failed on the cluster without a reason in its log."
        return outputs

    def _poll(self, final=False):
        """The log is not followed here (seen); at the end it is this run's."""
        self.old = None

    def cancel(self):
        if self.lost:
            shutil.rmtree(self.stage, ignore_errors=True)
            return self.end(1, f"Given up. {self.lost}")
        self.wanted = True
        if self.over:
            return
        self.rec["drop"] = self.rec.get("drop") or self.ending
        if self.ending and not self.busy:  # between two tries
            return self.end(1, None)
        with contextlib.suppress(OSError):
            self.save()  # a program closed now cancels it at its next start
        if self.rec.get("number"):
            self.say("cancelling")
            number, where = self.rec["number"], self.rec["where"]
            if self.busy:  # results on their way: stop copying
                return self.halt.set()

            def then(_, error):
                if error is not None:
                    self.lost = f"The cluster was not told, so job {number} may still run there."
                    self.silent(error)
            self._call(lambda: client(where).cancel(number), then)
        else:
            self.say("cancelling")
            self.halt.set()  # an upload under way ends with Stopped; a waiting retry looks for the job first (submit)

    def stop(self, reason):
        """NoSpherA2 has no stop of its own, and a cancelled job's files stay on the cluster."""
        self.cancel()


def leave(runners):
    """The window closes: the jobs go on, their records stay. One whose answer has not come yet is looked for at the next start."""
    for r in runners:
        r.over = True
        r.halt.set()
    end = time.monotonic() + 3
    while any(r.busy and not r.rec.get("number") for r in runners) and time.monotonic() < end:  # calls that are just handing a job over
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents, 50)
    for r in runners:
        if r.lock:
            r.lock.unlock()


def forget(path, tries=5):
    """Deletes a file of a job that is over; one another program holds, a little later."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        if tries:
            QtCore.QTimer.singleShot(3000, lambda: forget(path, tries - 1))


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def texts_of(cwd, argv):
    """What the job is sent, whatever becomes of these files later: DUSK's panel writes the same .toml for every run."""
    return {f: Path(cwd, argv[argv.index(f) + 1]).read_text(encoding="utf-8", errors="replace") for f in ("-occ", "-XCW_settings") if f in argv[:-1]
            and Path(cwd, argv[argv.index(f) + 1]).is_file()}


def new_record(where, cwd, argv, title, stage=()):
    args, files = command(cwd, argv, stage)
    argv = [str(a) for a in argv]
    texts = texts_of(cwd, argv)
    # inputs NoSpherA2 may write anew: they come back if they are others then
    rewrites = {p.name for p in writes(cwd, argv)} | {Path(t() if callable(t) else t).name for _, t in stage}
    own = Path(argv[argv.index("-occ") + 1]).name if "-occ" in texts else None
    if own:  # DUSK names all it writes after its input: a search carried on from its own last geometry
        rewrites |= {n for n in files if n != own and n.startswith(f"{Path(own).stem}.")}
    had = {os.path.normcase(p.name): stamp(p) for p in Path(cwd).iterdir() if p.is_file()}  # a file that comes later is the user's
    if not files:
        raise ValueError("The cluster needs at least one input file for a job.")
    return {"request": secrets.token_hex(16), "where": where, "cwd": str(cwd), "argv": argv, "title": title, "args": args,
            "texts": texts, "rewrites": {n: digest(p) for n, p in files.items() if n in rewrites}, "stamps": {n: stamp(p) for n, p in files.items() if n != own},
            "files": {n: str(p.resolve()) for n, p in files.items()}, "had": had, "sent": time.time()}


class ClusterDialog(QtWidgets.QDialog):
    """The ssh name of the cluster and, once it has answered, the settings its jobs get."""

    def __init__(self, where, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compute cluster")
        self.where, self.fields = dict(where or {}), {}
        self.host = QtWidgets.QLineEdit(self.where.get("host", ""), placeholderText="the name you use with ssh")
        self.program = QtWidgets.QLineEdit(self.where.get("program") or "", placeholderText="empty: where it is normally installed")
        self.connect_btn = QtWidgets.QPushButton("Connect", clicked=self.connect_now)
        self.note = QtWidgets.QLabel("Logging in with ssh must work in a terminal without any question. An empty name switches the cluster off.",
                                     wordWrap=True, textFormat=QtCore.Qt.PlainText)
        self.note.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse | QtCore.Qt.TextSelectableByKeyboard)  # it may hold commands
        self.setMinimumWidth(480)
        self.form = QtWidgets.QFormLayout()
        self.form.addRow("Cluster", self.host)
        self.form.addRow("JobDesk's place there", self.program)
        self.form.addRow("", self.connect_btn)
        self.box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.box.accepted.connect(self._ok)
        self.box.rejected.connect(self.reject)
        v = QtWidgets.QVBoxLayout(self)
        v.addLayout(self.form)
        v.addWidget(self.note)
        v.addWidget(self.box)
        for e in (self.host, self.program):
            e.textChanged.connect(self._forget)
        self._forget()
        if self.host.text():
            self.connect_now()

    def _forget(self):
        """Another address: the settings read from the one before do not belong to it; what was typed is kept for the next."""
        named = bool(self.host.text().strip())
        if self.fields:
            self.where["values"] = self._values()
            for w in self.fields.values():
                self.form.removeRow(w)
            self.fields = {}
            self._say("Press Connect to read the settings of this cluster." if named else "An empty name switches the cluster off.")
        elif named:
            self._say("Press Connect to read the settings of this cluster.")
        ok = self.box.button(QtWidgets.QDialogButtonBox.Ok)
        ok.setEnabled(not named)
        (self.connect_btn if named else ok).setDefault(True)  # what Enter does

    def _say(self, text):
        """The note, with the dialog as high as it needs then."""
        self.note.setText(text)
        QtCore.QTimer.singleShot(0, self, self._fit)  # new rows count only after the next event loop turn

    def _fit(self):
        self.layout().activate()
        self.resize(self.width(), max(self.minimumSizeHint().height(), self.layout().totalHeightForWidth(self.width())))

    def connect_now(self):
        asked = {"host": self.host.text().strip(), "program": self.program.text().strip()}
        if not asked["host"]:
            return self._say("Give the name of the cluster first.")
        if asked["program"] and not re.fullmatch(r"[~/][A-Za-z0-9_./+-]*", asked["program"]):
            return self._say("JobDesk's place there: give the full path on the cluster, such as /opt/jobdesk/jobdesk.py, or leave it empty.")
        self.host.setFocus()  # else it goes from the button to Cancel, and Enter discards everything
        self.connect_btn.setEnabled(False)
        self._say(f"Asking {asked['host']}…")

        def then(types, error):
            self.connect_btn.setEnabled(True)
            if asked != {"host": self.host.text().strip(), "program": self.program.text().strip()}:
                return self._say("The name was changed: connect again.")
            kind = next((t for t in types or () if t["id"] == KIND), None)
            if error is not None or kind is None or not set(OURS) <= {f["name"] for f in kind["fields"]}:
                self.host.setFocus()
                return self._say(str(error) if error is not None else f"JobDesk on {asked['host']} has no job type for NoSpherA2.")
            self._fill(kind["fields"])
        Call(lambda: client(asked).job_types(), then, self)

    def _fill(self, fields):
        self._forget()
        saved, other, self.types = self.where.get("values", {}), [], {f["name"]: f for f in fields}
        for f in fields:
            if f["name"] in OURS:
                continue
            value = saved.get(f["name"], f.get("default", ""))
            if f["type"] == "int":
                w = QtWidgets.QSpinBox(minimum=f.get("min", 0), maximum=f.get("max", 10**6))
                w.setValue(int(value or 0))
            elif f["type"] == "choice":
                w = QtWidgets.QComboBox()
                w.addItems(f["choices"])
                w.setCurrentText(str(value))
            else:
                w = QtWidgets.QLineEdit(str(value or ""))
            w.setToolTip(f.get("help", ""))
            self.fields[f["name"]] = w
            self.form.addRow(f["label"], w)
            if f["name"] in saved and str(now := self._values()[f["name"]]) != str(saved[f["name"]]):
                other.append(f"{f['label']}: {saved[f['name']]} is not offered there any more, {now} is chosen instead. ")
        self._say("".join(other) + "Connected. These settings count for every job sent from now on. The cluster has its own NoSpherA2: an older version "
                          "may not know every option of this program, and a task then says which file is missing.")
        ok = self.box.button(QtWidgets.QDialogButtonBox.Ok)
        ok.setEnabled(True)
        ok.setDefault(True)
        if self.fields:
            next(iter(self.fields.values())).setFocus()

    def _ok(self):
        for name, value in self._values().items():
            f = self.types[name]
            if f["type"] == "time" and not (re.fullmatch(r"(\d+-)?\d+:\d\d:\d\d", value) and 0 < seconds(value) <= (seconds(f.get("max")) or 1e12)):
                self.fields[name].setFocus()
                return self._say(f"{f['label']}: write it like 02:30:00 or 1-12:00:00 (days-hours:minutes:seconds)"
                                 + (f", at most {f['max']}." if f.get("max") else "."))
        self.accept()

    def _values(self):
        read = lambda w: w.value() if isinstance(w, QtWidgets.QSpinBox) else w.currentText() if isinstance(w, QtWidgets.QComboBox) else w.text().strip()
        return {k: read(w) for k, w in self.fields.items()}

    def result_settings(self):
        """{"host", "program", "values"}, or None for no cluster."""
        if not self.host.text().strip():
            return None
        return {"host": self.host.text().strip(), "program": self.program.text().strip(), "values": self._values()}
