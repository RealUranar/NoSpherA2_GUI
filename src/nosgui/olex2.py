"""Olex2 beside this app: which installations there are, what each can do, and the tasks it does steps of.

A task with "olex2": "har", "compare" or "flint" in its definition is a chain of queue jobs, some NoSpherA2's, some Olex2's. The
chain is a generator (har, compare, flint): it yields the next step, gets the finished job sent back, and returns one sentence
when it is done. It works in a folder of its own beside the user's file, which is only read.
What Olex2 does in a step is olex2_step.py, run by Olex2's own console program with a settings folder of ours: the
program runs it as a script file, or, where it cannot (the released olex2c.dll), olex2_serve.py has its server do it."""
import functools, json, os, re, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

from nosgui import source as SRC

NEEDS = 7982  # the SVN revision that finished refining from only a CIF
FILES = {"util/pyUtil/PyToolLib/cif_refine.py": "", "util/pyUtil/PyToolLib/cif_block.py": "def refined_block",
         "util/pyUtil/PyToolLib/RunPrg.py": "def AnalyseRefinementSource",
         "util/pyUtil/NoSpherA2/utilities.py": "def nsa2_adopt_tsc_file"}  # branches share the numbers, not the changes
STEP, SERVE = (Path(__file__).with_name(n) for n in ("olex2_step.py", "olex2_serve.py"))
LINE = '@py "import os; exec(compile(open(os.environ[\'NOSGUI_OLEX2_PY\'], encoding=\'utf-8\').read(), \'olex2_step\', \'exec\'))"\n'
CONVERGED = 0.01  # largest shift over its s.u. between two tables, as in Olex2's own HAR
FLOOR = 0.2  # below this a shift that stays the same is the last decimal of the model file (sucrose 0.015, a Co atom 0.053)
BLOWN = 0.1  # R1 risen by this much: diverged, as in Olex2's own HAR
WEIGH = 0.15  # below this R1 the suggested weights are applied, as Olex2 does (update_weight_maxR1)


class Olex2:
    """One installation. It is what a queue job of its kind runs instead of the library (os.fspath: its console)."""

    def __init__(self, root, data):
        """data: Olex2's settings folder for these runs; the user's own stays untouched."""
        self.root, self.data = Path(root), Path(data)
        self.revision, tag = revision(self.root), _read(self.root / "olex2.tag").strip()
        self.name = f"{tag or self.root.name} r{self.revision or '?'}"
        # shortcut: a released Olex2 on Linux or macOS has no script mode either, and is not tried through its server there
        self.consoles = [p for p in sorted(self.root.glob("olex2c*"), key=lambda p: (p.suffix.lower() == ".dll", p.name))
                         if p.suffix.lower() in ((".exe", ".dll") if os.name == "nt" else ("",)) and p.is_file()]
        self.console, self.flint = None, False
        self.why = self._lacks() or "not checked yet"  # why it cannot be used; "" once try_out found that it can

    def __fspath__(self):
        return str(self.console or self.root)

    __str__ = __fspath__

    def _lacks(self):
        if not self.revision:
            return "its version is not known (no version.txt)"
        if self.revision < NEEDS:
            return f"it is revision {self.revision}, and refining from a CIF needs {NEEDS} or newer"
        for f, text in FILES.items():
            if not (self.root / f).is_file() or text not in _read(self.root / f):
                return f"it is revision {self.revision}, but of a branch without what refining from a CIF needs ({Path(f).name})"
        if not self.consoles:
            return "it has no console program (olex2c)"
        return ""

    def stamp(self):
        """Changes when the installation does, so that a check is remembered no longer than it holds."""
        return repr([self.revision, STEP.stat().st_mtime_ns, SERVE.stat().st_mtime_ns, *((p.name, p.stat().st_mtime_ns) for p in self.consoles)])

    slow = False  # the check ran out of time: that may be the computer, so it is not remembered

    def try_out(self, seconds=200):  # 3 s, a minute on a busy computer
        """Starts each console with a harmless step until one answers: some do not run scripts, some wait for ever."""
        if self._lacks():
            return self
        said = ""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for c in self.consoles:
                self.console = c
                argv = write_step(d, "probe", do="probe")
                with open(Path(d, "probe.log"), "wb") as log:
                    try:
                        subprocess.run(self.command(argv), cwd=d, env=self.env(d, argv), stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=log, timeout=seconds, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    except subprocess.TimeoutExpired:
                        said, self.slow = f"no answer in {seconds} s; File › “NoSpherA2 and Olex2 installations…” can check it again", True
                        continue
                    except OSError as e:
                        said = type(e).__name__
                        continue
                if (out := answer(d, argv)) and out["ok"]:
                    self.why, self.flint = "", out["flint"]
                    return self
                said = out["error"] if out else said
        self.console, self.why = None, f"its console program ({', '.join(c.name for c in self.consoles)}) did not run a test script" + \
            f": {said}" * bool(said)
        return self

    def _serves(self):
        return self.console is not None and self.console.suffix.lower() == ".dll"

    def command(self, argv):
        """The command line of a step (write_step's argv), to run in its folder with env()."""
        if not self._serves():
            return [str(self.console), *argv[:2]]
        from nosgui.worker import command
        return [*command()[:-1], "nosgui.olex2_serve", str(self.console), argv[1]]

    def env(self, cwd, argv):
        """The environment its console needs for a step."""
        from nosgui.worker import environment
        e = {**environment(), "OLEX2_DIR": str(self.root), "OLEX2_DATADIR": str(self.data), "NOSGUI_OLEX2_PY": str(STEP),
             "NOSGUI_OLEX2_STEP": str(Path(cwd, argv[1]).with_suffix(".json"))}
        self.data.mkdir(parents=True, exist_ok=True)
        if home := python_home(self.root, self.console):
            # olex2_serve runs in this app's Python and hands the home on
            e.update({"NOSGUI_OLEX2_HOME" if self._serves() else "PYTHONHOME": home, "PATH": home + os.pathsep + e.get("PATH", "")})
        return e


def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def revision(root):
    """The SVN revision of an installation, the newer of two: svn update leaves version.txt behind, and Olex2's own updater
    leaves an .svn folder behind. FILES catches one that claims too much."""
    m = re.search(r"(\d+)", _read(root / "version.txt"))
    found = [int(m[1])] if m else []
    if (db := root / ".svn" / "wc.db").is_file():
        try:
            con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
            try:
                found.append(con.execute("select revision from nodes where local_relpath = '' and op_depth = 0").fetchone()[0] or 0)
            finally:
                con.close()
        except (sqlite3.Error, TypeError):
            pass
    return max(found, default=None)


@functools.cache
def python_home(root, console):
    """The Python the console was built for (its DLL's name is in it): the one the installation brings, else the computer's."""
    if os.name != "nt" or not (m := re.search(rb"python(3)(\d+)\.dll", console.read_bytes(), re.I)):
        return None
    minor = m[2].decode()
    for own in (root / f"Python3{minor}", root / "Python"):
        if (own / "Lib").is_dir():
            return str(own)
    try:
        r = subprocess.run(["py", f"-3.{minor}", "-c", "import sys; print(sys.base_prefix)"], capture_output=True, text=True, timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def find(added=()):
    """The folders of every Olex2 on this computer: the ones the user added, then the registered and the usual ones."""
    roots = [*added, os.environ.get("OLEX2_DIR", "")]
    if os.name == "nt":
        roots += _registered()
        for base in {os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "SystemDrive")} - {None}:
            roots += Path(base + os.sep).glob("Olex2*")
        import ctypes
        for drive in os.listdrives():
            if ctypes.windll.kernel32.GetDriveTypeW(drive) == 3:  # a disk in this computer: a lost network drive takes long to answer
                roots += [*Path(drive).glob("Olex2*"), *Path(drive).glob("devel/*")]
    else:
        for base in (Path.home(), Path("/opt"), Path("/usr/local"), Path("/Applications")):
            roots += base.glob("[Oo]lex2*")
    out = {}
    for r in map(Path, filter(None, roots)):
        if (r / "util" / "pyUtil").is_dir():
            out.setdefault(os.path.normcase(os.path.realpath(r)), r)
    return list(out.values())


def _registered():
    """Where the installers said Olex2 is: the icon of its entry under Uninstall."""
    import winreg
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0, winreg.KEY_READ | view) as k:
                    for n in range(winreg.QueryInfoKey(k)[0]):
                        if "olex2" in (name := winreg.EnumKey(k, n)).lower():
                            try:
                                with winreg.OpenKey(k, name) as entry:
                                    yield Path(winreg.QueryValueEx(entry, "DisplayIcon")[0].strip('"')).parent
                            except OSError:
                                pass
            except OSError:
                pass


def survey(added, known, data):
    """Every installation, checked. known: {folder: [stamp, why, flint, console]} of earlier checks, brought up to date."""
    out = []
    for root in find(added):
        x = Olex2(root, data)
        if (old := known.get(str(root))) and old[0] == x.stamp():
            x.why, x.flint, x.console = old[1], old[2], old[3] and Path(old[3])
        else:
            known[str(root)] = [x.stamp(), x.try_out().why, x.flint, x.console and str(x.console)]
            if x.why and x.slow:
                del known[str(root)]
        out.append(x)
    return sorted(out, key=lambda x: (bool(x.why), -(x.revision or 0)))


# ---- steps ---------------------------------------------------------------------------------------------------
def write_step(folder, stem, **step):
    """The files of one Olex2 step; returns the queue job's argument list (see Runner.start)."""
    folder = Path(folder)
    (folder / f"{stem}.json.out").unlink(missing_ok=True)
    (folder / f"{stem}.json").write_text(json.dumps({"folder": str(folder), **step}), encoding="utf-8")
    (folder / f"{stem}.txt").write_text(LINE, encoding="utf-8")
    return ["script", f"{stem}.txt", "-out", f"{stem}.log"]


def answer(cwd, argv):
    """What the step answered, or None when Olex2 ended without a word."""
    try:
        return json.loads(Path(cwd, argv[1]).with_suffix(".json.out").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cif_problem(path, routine):
    """Why Olex2 could not start from this file, in a sentence, or ""."""
    p = Path(path)
    if p.suffix.lower() == ".ins":
        return "" if p.with_suffix(".hkl").is_file() else f"{p.with_suffix('.hkl').name} is not beside {p.name}: it needs the reflections too."
    text = _read(p)
    if m := re.search(r"^\s*_diffrn_radiation_probe\s+['\"]?(electron|neutron)", text, re.M | re.I):
        return f"{p.name} is {m[1].lower()} diffraction data; this task is for X-ray data."
    if not re.search(r"^\s*(_shelx_hkl_file|_iucr_refine_reflections_details|_diffrn_refln_intensity_net)\b", text, re.M | re.I):
        return f"{p.name} holds no reflections. A CIF written by SHELXL or Olex2 with its .hkl inside does."
    if routine != "flint" and not re.search(r"^\s*(_shelx_res_file|_iucr_refine_instructions_details)\b", text, re.M | re.I):
        return f"{p.name} holds no refinement instructions. A CIF written by SHELXL or Olex2 with its .res inside does."
    return ""


def new_folder(beside, stem, what):
    """<stem>_<what>, or the first free <stem>_<what>_<n>: an earlier result is never overwritten."""
    n, p = 1, Path(beside, f"{stem}_{what}")
    while p.exists():
        n += 1
        p = Path(beside, f"{stem}_{what}_{n}")
    p.mkdir()
    return p


def _percent(x):
    return "?" if x is None else f"{100 * x:.2f} %"


def har(o, olex2, folder, table, weight=None):
    """Hirshfeld atom refinement: a table for the model, a refinement against it, again until the atoms stay.
    o: the task's values. table: (density file, CIF, reflections) -> NoSpherA2's arguments. Olex2 refines.
    weight: the weighting scheme of every round ([]: the CIF's own); None: the CIF's, then the ones Olex2 suggests."""
    name, stem, src = "har", Path(o["cif"]).stem, folder / "source.cif"
    shutil.copyfile(o["cif"], src)

    def ask(title, **step):
        job = yield {"program": olex2, "title": title, "argv": write_step(folder, step["do"], name=name, cif=str(src), **step)}
        return answer(job["cwd"], job["argv"])
    start = yield from ask("Olex2 reads the structure…", do="prepare", h_pos=o["h_pos"], h_adp=o["h_adp"])
    rows, last = [], None
    for n in range(1, o["cycles"] + 1):
        text, _, _ = SRC.cif_molecule(folder / f"{name}_model.cif")
        xyz = folder / f"{name}.xyz"
        xyz.write_text(text, encoding="utf-8", newline="\n")
        density = xyz
        if o["source"] == "dusk":
            stage = SRC.dusk_stage(xyz, o["dusk_method"], o["dusk_basis"], o["dusk_charge"], o["dusk_mult"], folder, o["dusk_solvent"])
            SRC.write_stage(stage)
            job = yield {"title": f"Cycle {n}: calculating the wavefunction (DUSK)…", "argv": stage["argv"]}
            density = Path(stage["wfn"])
            if not density.is_file() or density.stat().st_mtime < job["started"] - 1:  # 1 s: coarse clocks
                raise ValueError(f"DUSK finished but wrote no new {density.name}.")
        yield {"title": f"Cycle {n}: calculating the form factors…", "argv": table(density.name, f"{name}_model.cif", start["hkl_args"])}
        (folder / "experimental.tscb").replace(folder / f"{name}.tscb")
        r = yield from ask(f"Cycle {n}: Olex2 refines…", do="refine", table=f"{name}.tscb", cycles=10,
                           weight=weight if weight is not None else last["weight"] if last and last["r1"] < WEIGH else [])
        was = (last or start)["r1"]
        if r["r1"] is None or was is not None and r["r1"] > was + BLOWN:
            raise ValueError(f"The refinement diverged in cycle {n} (R1 went from {_percent(was)} to {_percent(r['r1'])}). " +
                             (f"The model of cycle {n - 1} is kept as {stem}_har.res. " if last else "") + "Try riding hydrogen atoms.")
        for ext in ("cif", "res", "hkl"):
            shutil.copyfile(folder / f"{name}.{ext}", folder / f"{stem}_har.{ext}")
        done = abs(r["shift"]) <= CONVERGED or last and abs(r["shift"]) < FLOOR and abs(abs(r["shift"]) - abs(last["shift"])) < 0.002
        last = r
        rows.append(f"{n:5d}  {_percent(r['r1']):>8}  {_percent(r['wr2']):>8}  {r['shift']:14.3f}  {r['shift_of']}")
        (folder / f"{stem}_har.log").write_text("Cycle       R1       wR2  Largest shift  of\n" + "".join(x + "\n" for x in rows) +
                                                "(shift over its s.u. against the model the form factors were made for)\n", encoding="utf-8")
        if done:
            break
    shutil.copyfile(folder / f"{name}.tscb", folder / f"{stem}_har.tscb")
    try:
        from .refcheck import compare, text
        found = text(compare(folder / f"{stem}_har.cif", src))
        with open(folder / f"{stem}_har.log", "a", encoding="utf-8") as f:
            f.write(f"\nWhat to look at (before → now)\n{found}\n")
    except Exception as e:  # the refinement is done: a CIF this cannot read must not lose it
        print(f"No check of the refined model: {e}", file=sys.stderr)
    return (f"{'Converged after' if done else 'NOT converged after'} {n} cycle{'s' * (n != 1)}: R1 {_percent(start['r1'])} → {_percent(last['r1'])}, "
            f"wR2 {_percent(start['wr2'])} → {_percent(last['wr2'])}; the last largest shift was {last['shift']:.3f} s.u. ({last['shift_of']}).")


def flint(o, olex2, folder, table=None):
    """Structure solution with FLINT, from the cell, the composition and the reflections."""
    given, stem = Path(o["cif"]), Path(o["cif"]).stem
    src = folder / ("flint.ins" if given.suffix.lower() == ".ins" else "source.cif")
    shutil.copyfile(given, src)
    if src.suffix == ".ins":
        shutil.copyfile(given.with_suffix(".hkl"), folder / "flint.hkl")
    job = yield {"program": olex2, "title": "Olex2 solves the structure (FLINT)…",
                 "argv": write_step(folder, "solve", do="solve", name="flint", cif=str(src))}
    r = answer(job["cwd"], job["argv"])
    for ext in ("cif", "res", "hkl"):
        shutil.copyfile(folder / f"flint.{ext}", folder / f"{stem}_flint.{ext}")
    atoms = " ".join(f"{k}{n}" for k, n in sorted(r["atoms"].items()) if k not in ("H", "D", "Q"))
    return f"Solved in {r['space_group']}: {atoms}; R1 {_percent(r['r1'])}. " + (
        "Check the elements before you go on." if r["geometry"] else
        "The elements come from the density alone, because this Olex2 lacks or could not use FLINT's geometry model: check each one.")


# setting -> (the task's option with the values to try, [(label, value)])
VARIED = {"dusk_method": ("methods", SRC.DUSK_METHODS), "dusk_basis": ("bases", SRC.DUSK_BASES), "dusk_solvent": ("solvents", SRC.DUSK_SOLVENTS),
          "dusk_mult": ("mults", [(f"Multiplicity {m}", m) for m in range(1, 8)]),
          "partition": ("partitions", [("Hirshfeld", "hirshfeld"), ("Becke", "becke"), ("TFVC", "tfvc"), ("MBIS", "mbis"), ("EMBIS", "embis")])}


def compare(o, olex2, folder, table):
    """The HAR of o, then the same with one setting changed at a time, each from the CIF's model. All keep the weights the
    first one ended with: with weights of their own their wR2 could not be compared."""
    from .refcheck import figures
    stem, rows, weight = Path(o["cif"]).stem, [], None
    label = lambda k, v: next((t.split(" (")[0] for t, x in VARIED[k][1] if x == v), v)
    base = f"{label('dusk_method', o['dusk_method'])}/{label('dusk_basis', o['dusk_basis'])}, {label('dusk_solvent', o['dusk_solvent'])}, {label('partition', o['partition'])}"
    if o["mults"] or o["dusk_mult"] != 1:
        base += f", {label('dusk_mult', o['dusk_mult']).lower()}"
    o = {**o, "mults": [int(m) for m in o["mults"]]}
    runs = [(base, {})] + [(label(k, v), {k: v}) for k, (ticked, _) in VARIED.items() for v in o[ticked] if v != o[k]]
    for n, (setting, changed) in enumerate(runs, 1):
        for p in [*folder.glob("har.*"), *folder.glob("har_model.*"), *folder.glob("experimental.*")]:
            p.unlink()  # the setting before must not lend this one a file it failed to make
        row = {"setting": setting, "note": ""}
        try:
            note = yield from _titled(har({**o, **changed}, olex2, folder, lambda *a: table(*a, **changed), weight), f"{n} of {len(runs)}, {setting}: ")
            row.update(figures(folder / f"{stem}_har.cif"), rounds=int(re.search(r"after (\d+)", note)[1]), note="" if note.startswith("Conv") else "not converged")
            if weight is None:
                weight = json.loads((folder / "refine.json").read_text(encoding="utf-8"))["weight"]
        except Exception as e:  # this setting failed: the others still count, but nothing can be compared without the first
            if n == 1:
                raise
            row["note"] = f"failed: {e}"
        kept = f"{stem}_compare_{n:02d}_{re.sub(r'[^A-Za-z0-9]+', '-', setting).strip('-')}_har"
        for ext in ("cif", "res", "hkl", "log", "tscb"):
            if (p := folder / f"{stem}_har.{ext}").is_file():
                p.replace(folder / f"{kept}.{ext}")
        rows.append(row)
        (folder / f"{stem}_compare.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        (folder / f"{stem}_compare.log").write_text(compare_text(rows), encoding="utf-8")
    bad = sum(bool(r["note"]) for r in rows)
    return f"{len(rows)} refinement{'s' * (len(rows) != 1)} of the same data" + (f"; {bad} failed or did not converge." if bad else ", all converged.")


def compare_text(rows):
    wide = max(len(r["setting"]) for r in rows)
    xh = lambda r: "" if "xh" not in r else f"{r['xh']:+.3f}" + (f" ± {r['xh_ci']:.3f}" if "xh_ci" in r else "") + f" ({r['xh_n']})"
    num = lambda r, k: f"{r[k]:+.2f}" if k in r else ""
    line = lambda r: (f"{r['setting']:{wide}}  {_percent(r.get('r1')):>8}  {_percent(r.get('wr2')):>8}  {num(r, 'peak'):>6}  {num(r, 'hole'):>6}  "
                      f"{xh(r):>20}  {r.get('rounds', ''):>6}  {r['note']}").rstrip()
    return "\n".join([f"{'Setting':{wide}}  {'R1':>8}  {'wR2':>8}  {'peak':>6}  {'hole':>6}  {'X-H minus neutron':>20}  {'rounds':>6}", *map(line, rows),
                      "", "One setting changed at a time, the first line's weights in all. Residual peak and hole in e/Å³; X-H in Å: the mean over the",
                      "refined distances (their number in brackets) with its 95 % interval from their spread.", ""])


def _titled(steps, prefix):
    """The jobs of steps with prefix before their titles; results and failures are handed on to steps."""
    job = next(steps)
    try:
        while True:
            try:
                done = yield {**job, "title": prefix + job["title"]}
            except ValueError as e:
                job = steps.throw(e)
            else:
                job = steps.send(done)
    except StopIteration as e:
        return e.value


ROUTINES = {"har": har, "compare": compare, "flint": flint}


if __name__ == "__main__":  # python -m nosgui.olex2: what is on this computer
    for root in find(sys.argv[1:]):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            x = Olex2(root, t).try_out()
        print(x.name, "|", x.root, "|", x.why or f"ready ({x.console.name}{', FLINT' if x.flint else ''})")
