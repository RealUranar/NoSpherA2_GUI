"""Machine-learned potentials for DUSK's searches ([scf] path_external): the installations known to the program, the command
line DUSK starts for one, which commands of an input file may run, the test of an installation, and the installer.

DUSK starts the command once, asks it for energies and forces, and runs it with the user's rights: a command that is neither of
an installation set up here nor allowed by the user before is shown to him first (trusted, split_command).
tools/dusk_forces.py is a copy of DUSK's own file; its protocol is described in DUSK's include/dusk/external.hpp."""
import datetime, hashlib, json, os, platform, re, shlex, shutil, signal, ssl, stat, subprocess, sys, tempfile, threading, time, urllib.request
from pathlib import Path

from nosgui.worker import environment

SCRIPT = Path(__file__).parent / "tools" / "dusk_forces.py"
SETTINGS = None  # the window's QSettings (main.Main); None: no installation is known
KEY = "scf.path_external"
BLANK = " \t\n\v\f\r"  # what NoSpherA2's trim takes off; strip() would take others that can name a program
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# -- the installations: {"name", "python", "model": a file or module:function, "device": cpu | cuda, "folder": when made here}
def _list(key):
    try:
        v = json.loads(SETTINGS.value(key, "[]")) if SETTINGS is not None else []
    except (ValueError, TypeError):  # a damaged settings file
        v = []
    return v if isinstance(v, list) else []


def entries() -> list[dict]:
    return [e for e in _list("potentials") if isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("name", "python", "model", "device"))]


def store(es):
    SETTINGS.setValue("potentials", json.dumps(es))


def is_ase(model) -> bool:
    """module:function of an ASE calculator, not a model file."""
    return re.fullmatch(r"[A-Za-z_][\w.]*:[A-Za-z_]\w*", model) is not None


def argv(e) -> list[str]:
    path = lambda p: Path(p).as_posix()  # DUSK's reader has no escapes, and / works everywhere
    # -s: in an environment made here the user's own site-packages would come before its packages
    return [path(e["python"]), *(["-s"] if e.get("folder") else []), path(SCRIPT),
            *(["--ase", e["model"]] if is_ase(e["model"]) else ["--mace", path(e["model"])]), "--device", e["device"]]


def line(args) -> str:
    """The command line of these arguments as DUSK starts it: by CreateProcess on Windows, by /bin/sh elsewhere."""
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def command(e) -> str:
    return line(argv(e))


def problem(e) -> str:
    """Why this installation cannot be used, or ""."""
    if not Path(e["python"]).is_file():
        return f"{e['name']}: there is no Python {e['python'] or 'given'}."
    if not is_ase(e["model"]) and not Path(e["model"]).is_file():
        return f"{e['name']}: there is no model file {e['model'] or 'given'}."
    c = command(e)
    if split_command(f'[scf]\npath_external = "{c}"')[1] != c or not c.isprintable():  # " in a name; # in one that needs quotes
        return f"{e['name']}: DUSK cannot take the characters \" or # in these paths. Rename the folder or the file."
    return ""


def entry_of(command_) -> dict | None:
    """The installation a command stands for, also when dusk_forces.py lay elsewhere (an earlier version of this program)."""
    for e in entries():
        a = argv(e)
        i = a.index(SCRIPT.as_posix())
        before, after = line(a[:i]) + " ", " " + line(a[i + 1:])
        if command_.startswith(before) and command_.endswith(after) and command_[len(before):-len(after)].strip("\"'").endswith("dusk_forces.py"):
            return e


# -- commands of input files
def split_command(text):
    """(the text of a DUSK input without its path_external, that command or None): the last one, as in _commands."""
    keep, found = _commands(text)
    return keep, found[-1] if found else None


def _commands(text):
    """(the text without them, every path_external in it), read as NoSpherA2's own reader does (read_toml in
    ccsd_density.cpp): lines end at \\n only, and what is between the first and the last quote is taken as it is. A command
    with quotes in it is not TOML, so tomllib cannot read it."""
    keep, found, table = [], [], ""
    for raw in text.split("\n"):
        s, quoted = raw, False
        for i, c in enumerate(raw):
            if c == '"':
                quoted = not quoted
            elif c == "#" and not quoted:
                s = raw[:i]
                break
        s = s.strip(BLANK)
        if s.strip().startswith("["):
            table = s.strip()[1:].split("]")[0] + "."
        elif "=" in s and re.sub(r"[^!-~]", "", table + s.split("=")[0]) == KEY:  # which blanks NoSpherA2 drops depends on the system
            v = s.split("=", 1)[1].strip(BLANK)
            for a, b in ("[]", '""'):
                if len(v) > 1 and v[0] == a and v[-1] == b:
                    v = v[1:-1] if a == '"' else v[1:-1].strip(BLANK)
            found.append(v)
            continue
        keep.append(raw)
    return "\n".join(keep), found


def trusted(command_, folder) -> bool:
    """DUSK may start this in `folder` without asking: an installation set up here, or a command the user allowed there
    before. In another folder the same words can mean another program (python forces.py)."""
    return command_ in [command(e) for e in entries()] or [str(Path(folder).resolve()), command_] in _list("potentials_allowed")


def trust(command_, folder):
    if SETTINGS is not None and not trusted(command_, folder):
        SETTINGS.setValue("potentials_allowed", json.dumps([*_list("potentials_allowed"), [str(Path(folder).resolve()), command_]]))


def foreign(cwd, argv_) -> list[tuple[str, str]]:
    """(input file, command) of the programs that DUSK would start for these arguments of NoSpherA2 without the user's word:
    every command in the file, also one that a later line replaces. So no trick in the file can hide the one that counts."""
    out = []
    for a in argv_:
        if a.lower().endswith(".toml"):
            try:
                found = _commands(Path(cwd, a).read_bytes().decode("utf-8", "replace"))[1]  # read_text would end lines at \r, too
            except OSError:  # NoSpherA2 says so itself
                continue
            out += [(Path(a).name, c) for c in dict.fromkeys(found) if c and not trusted(c, cwd)]
    return out


# -- running programs
class Cancelled(Exception):
    pass


class Task:
    """What a thread runs one after another, and the way to stop it from outside."""
    def __init__(self):
        self.proc, self.cancelled, self.lock = None, False, threading.Lock()

    def start(self, args, **kw):
        with self.lock:
            self.check()
            self.proc = subprocess.Popen(args, creationflags=NO_WINDOW, start_new_session=os.name != "nt", **kw)
        return self.proc

    def check(self):
        if self.cancelled:
            raise Cancelled("Cancelled.")

    def cancel(self):
        with self.lock:
            self.cancelled = True
        self.kill()

    def kill(self):
        """The program with everything it started: a venv's python.exe is only the parent of the real one."""
        p = self.proc
        if p is None or p.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        else:
            os.killpg(p.pid, signal.SIGKILL)

    def run(self, args, say, env=None):
        """Runs a program to its end, each line it prints given to say; RuntimeError when it fails."""
        p = self.start(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                       errors="replace", env=env)
        last = ""
        with p.stdout:
            for l in p.stdout:
                if l.strip():
                    last = l.strip() if not l.startswith("Progress ") else last
                    say(l.rstrip())
        code = p.wait()
        self.check()
        if code:
            raise RuntimeError(f"{Path(args[0]).name} stopped with code {code}: {last}")


# -- the test
BOHR = 0.529177210903
WATER = [[8, 0, 0, 0.1173 / BOHR], [1, 0, 0.7572 / BOHR, -0.4692 / BOHR], [1, 0, -0.7572 / BOHR, -0.4692 / BOHR]]


def try_out(e, task=None, limit=300) -> str:
    """Runs the installation on water as DUSK would and says in words what came out; RuntimeError when it is of no use."""
    if why := problem(e):
        raise RuntimeError(why)
    task = task or Task()
    with tempfile.TemporaryFile() as err:
        t0 = time.time()
        p = task.start(argv(e), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8", errors="replace", env=environment(),
                       cwd=str(Path(e["python"]).parent))
        late = threading.Timer(limit, task.kill)
        late.start()

        def answer(word):
            for l in iter(p.stdout.readline, ""):
                if l.startswith("error "):
                    raise RuntimeError(f"{e['name']}: {l[6:].strip()}")
                if l.startswith(word + " "):
                    return l[len(word) + 1:]
            task.check()
            if time.time() - t0 >= limit:
                raise RuntimeError(f"{e['name']} gave no answer within {limit} s.")
            err.seek(0)
            said = err.read().decode(errors="replace").strip().splitlines() or ["it said nothing"]
            raise RuntimeError(f"{e['name']}: the program has ended: {said[-1]}")

        def ask(atoms):
            p.stdin.write(f"structure {len(atoms)} 0 1\n" + "".join("{} {!r} {!r} {!r}\n".format(*a) for a in atoms))
            p.stdin.flush()
            return float(answer("energy")), [[float(x) for x in p.stdout.readline().split()] for _ in atoms]
        try:
            answer("dusk-forces")
            load = time.time() - t0
            energy, slope = ask(WATER)
            h, ends = 0.01, []
            for d in (h, -h):
                t = time.time()
                ends.append(ask([WATER[0], [1, 0, WATER[1][2] + d, WATER[1][3]], WATER[2]])[0])
            each = time.time() - t  # the last one: the first ones compile the model
            is_, should = slope[1][1], (ends[0] - ends[1]) / (2 * h)
        except (OSError, ValueError, IndexError) as x:
            task.check()
            raise RuntimeError(f"{e['name']}: an answer that DUSK could not use: {x}") from x
        finally:
            late.cancel()
            try:
                p.stdin.close()
                p.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                task.kill()
            p.stdout.close()
    if not abs(is_ - should) < 1e-3:  # also nan
        raise RuntimeError(f"{e['name']} answers, but its forces do not belong to its energies ({is_:.5f} against {should:.5f} hartree/bohr on a hydrogen "
                           "of water): do not use it.")
    return (f"Works. Loaded in {load:.0f} s. Water: energy {energy:.6f} hartree; the force on a hydrogen ({is_:.5f} hartree/bohr) agrees with the "
            f"change of the energy ({should:.5f}). {each:.2g} s for each structure of three atoms.")


# -- the installer: sources, sizes and checksums read on 31 Dec 2026
ASL, MIT = "Academic Software Licence (ASL)", "MIT licence"
MODELS = [
    {"id": "mace-omol-0", "name": "MACE-OMOL-0", "elements": "H to Bi (83)", "licence": ASL,
     "for": "Molecules, also with charge and spin: the one for reactions. Trained on ωB97M-V/def2-TZVPD energies (OMol25). Check ions and radicals.",
     "url": "https://github.com/ACEsuit/mace-foundations/releases/download/mace_omol_0/MACE-omol-0-extra-large-1024.model",
     "size": 422242640, "sha256": "9b64b4fd5153ca578c694abc57806d8111050de6ff652e695c9b525bc4d36469",
     "terms": "https://github.com/gabor1/ASL/blob/main/ASL.md", "source": "https://github.com/ACEsuit/mace-foundations/releases/tag/mace_omol_0"},
    {"id": "mace-mpa-0", "name": "MACE-MPA-0 (medium)", "elements": "89 elements", "licence": MIT,
     "for": "Crystals and other inorganic materials (PBE). Not made for reactions of molecules: it knows neither charge nor spin, and its barriers "
            "can be far off.",
     "url": "https://github.com/ACEsuit/mace-foundations/releases/download/mace_mpa_0/mace-mpa-0-medium.model",
     "size": 79462305, "sha256": "75428afe3a1d7d8062e19bcaabd5c433623cabf308242ec9fb493e38604fb638",  # of the same file on Hugging Face
     "terms": "https://github.com/ACEsuit/mace-foundations/blob/main/LICENSE", "source": "https://github.com/ACEsuit/mace-foundations"}]
TORCH, MACE = "torch<2.13", "mace-torch==0.3.17"  # torch 2.16 has no torch.jit.script any more, which this mace-torch needs
MAMBA = "https://github.com/mamba-org/micromamba-releases/releases/download/2.10.0-1/micromamba-"
MICROMAMBA = {  # (sys.platform, platform.machine().lower()): (file, size, sha256); PyTorch 2.12 has no packages for other computers
    ("win32", "amd64"): ("win-64.exe", 11867136, "6435d25936a58e4c23c83429f5e9d925405929725a10107aa2c6b38527eadb79"),
    ("linux", "x86_64"): ("linux-64", 19122904, "73ffc9f5294c552c6abf3c647a014e3076a19e6dccd01286302e923a1cba9d1d"),
    ("linux", "aarch64"): ("linux-aarch64", 23199128, "5f052d6b83c48b49cadd4a1819600835e8d9d33052879a9b68c9880de90e4b07"),
    ("darwin", "arm64"): ("osx-arm64", 15654896, "488515013ecdeb3756bb81439a58d612866abecd0b3f3bbbc69de5e31a04efff")}
PYPI, WHEELS = "https://pypi.org/simple", "https://download.pytorch.org/whl/"
CHANNEL = "https://conda.anaconda.org/conda-forge"
MARK = "installed.json"  # in every folder made here: what is in it and which licences were accepted when
LONGEST = 142  # the longest file name under the folder (PyTorch's headers); Windows stops at 259


def here():
    return sys.platform, platform.machine().lower()


def licences(model, how, cuda) -> list[tuple[str, str, str]]:
    """(what, its licence, where that stands) of everything the installation takes from the Internet by name."""
    return [(model["name"], model["licence"], model["terms"]),
            ("mace-torch", MIT, "https://github.com/ACEsuit/mace/blob/main/LICENSE.md"),
            ("PyTorch", "BSD 3-clause licence", "https://github.com/pytorch/pytorch/blob/main/LICENSE"),
            *([("NVIDIA CUDA libraries", "NVIDIA's licence agreement (EULA)", "https://docs.nvidia.com/cuda/eula/index.html")] if cuda else []),
            *([("micromamba", "BSD 3-clause licence", "https://github.com/mamba-org/mamba/blob/main/LICENSE")] if how[0] == "download" else [])]


def ways() -> list[tuple[str, str, str]]:
    """(kind, program, how it reads) of the ways to a Python environment on this computer: conda | venv | download."""
    out, exe = [], ".exe" if os.name == "nt" else ""
    places = [os.environ.get("MAMBA_EXE"), os.environ.get("CONDA_EXE"), *(shutil.which(x + exe) for x in ("micromamba", "mamba", "conda"))]
    for d in ("miniforge3", "mambaforge", "miniconda3", "anaconda3"):
        places.append(Path.home() / d / (f"Scripts/conda{exe}" if exe else "bin/conda"))
    for p in dict.fromkeys(Path(p).resolve() for p in places if p):
        if p.is_file() and p.suffix.lower() == exe:  # no .bat: what cmd.exe makes of an argument is not safe
            out.append(("conda", str(p), f"{p.stem} found at {p}"))
    out.append(("download", "", "micromamba, downloaded for this and removed afterwards (12 to 23 MB)"))
    asks = [["py", f"-3.{v}"] for v in (12, 11)] if exe else []
    for a in [*asks, *([p] for v in ("3.12", "3.11") if (p := shutil.which(f"python{v}")))]:
        try:
            said = subprocess.run([*a, "-c", "import sys, venv, ensurepip; print(*sys.version_info[:2], sys.executable)"], capture_output=True, text=True,
                                  timeout=20, creationflags=NO_WINDOW, env=environment(), cwd=tempfile.gettempdir()).stdout.split(None, 2)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if len(said) == 3 and said[0] == "3" and said[1] in ("11", "12") and said[2].strip() not in [x[1] for x in out]:
            out.append(("venv", said[2].strip(), f"Python 3.{said[1]} found at {said[2].strip()}"))
    return out


def gpu() -> tuple[str, str] | None:
    """(name of the NVIDIA GPU, the wheel index of PyTorch for it), or None without one."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,compute_cap", "--format=csv,noheader"], capture_output=True, text=True, timeout=20,
                           creationflags=NO_WINDOW)
        name, driver, cap = (x.strip() for x in r.stdout.splitlines()[0].split(","))
        # CUDA 13 needs a driver from 580 and a GPU from Turing on; both indexes have torch 2.12 for Python 3.12
        return name, WHEELS + ("cu130" if int(driver.split(".")[0]) >= 580 and float(cap) >= 7.5 else "cu126")
    except (OSError, subprocess.TimeoutExpired, IndexError, ValueError):
        return None


def needed(model, cuda) -> int:
    """Bytes the installation takes at its largest, packages being unpacked included (measured: 1.1 GB of packages without a GPU; with one estimated)."""
    return model["size"] + (9 if cuda else 2) * 10 ** 9


def free(folder) -> int:
    p = Path(folder).absolute()
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def folder_problem(folder, model, cuda) -> str:
    """Why nothing can be installed into <folder>/<model id>, or ""."""
    home = Path(folder) / model["id"]
    if not str(folder).strip() or not Path(folder).is_absolute():
        return "Choose a folder."
    if here() not in MICROMAMBA:
        return f"PyTorch 2.12 has no packages for this kind of computer ({' '.join(here())})."
    if home.exists() and (record(home) or {"done": True})["done"]:
        return f"{home} is there already: remove it first, or choose another folder."
    if set(str(home)) & set('"#') or not str(home).isprintable():
        return "DUSK cannot take the characters \" or # in the name of the folder."
    if os.name == "nt" and len(str(home)) + LONGEST > 259:
        return f"The name of this folder is too long: PyTorch's files would pass Windows' limit. Choose one of at most {258 - LONGEST - len(model['id'])} letters."
    try:
        if (left := free(folder)) < needed(model, cuda):
            return f"Not enough space: {left / 1e9:.1f} GB free, {needed(model, cuda) / 1e9:.1f} GB needed."
    except OSError as e:
        return f"This folder cannot be used: {e.strerror or e}."
    return ""


def record(home) -> dict | None:
    """What an installation made here says about itself; None for any other folder."""
    try:
        d = json.loads((Path(home) / MARK).read_text(encoding="utf-8"))
        return d if d.get("made by") == "NoSpherA2 GUI" and isinstance(d.get("done"), bool) else None
    except (OSError, ValueError, AttributeError):
        return None


def remove(home):
    """Deletes a folder made here, and nothing else."""
    home = Path(home)
    if record(home) is None or home.is_symlink() or home.is_junction():
        raise ValueError(f"{home} was not made by this program, so it is not deleted.")

    def writable(fn, path, _):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        fn(path)
    for left in (4, 3, 2, 1, 0):  # a program just stopped lets go of its files a moment later
        try:
            for p in home.iterdir():  # the mark last: what an interruption leaves can still be removed
                if p.name != MARK:
                    shutil.rmtree(p, onexc=writable) if p.is_dir() and not p.is_symlink() and not p.is_junction() else p.unlink()
            (home / MARK).unlink()
            return home.rmdir()
        except OSError:
            if not left:
                raise
            time.sleep(1)


def _tls():
    """Certificates are checked in full. Windows keeps expired copies of authorities in its stores (ISRG Root X2, which GitHub's certificate
    ends at), and OpenSSL may take one of those instead of the valid one: they are left out."""
    if os.name != "nt":
        tls = ssl.create_default_context()
        if not tls.cert_store_stats()["x509_ca"] and Path(ca := "/etc/pki/tls/certs/ca-bundle.crt").is_file():  # a bundled Python on Red Hat
            tls.load_verify_locations(ca)
        return tls
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for der, kind, trust in ssl.enum_certificates("ROOT") + ssl.enum_certificates("CA"):
        if kind != "x509_asn" or trust is not True and ssl.Purpose.SERVER_AUTH.oid not in trust:  # as load_default_certs
            continue
        one = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        try:
            one.load_verify_locations(cadata=der)
        except ssl.SSLError:  # damaged
            continue
        if all(ssl.cert_time_to_seconds(c["notAfter"]) > time.time() for c in one.get_ca_certs()):
            tls.load_verify_locations(cadata=der)
    return tls


def _open(url):
    """An answer over https; a redirection that leaves it is refused."""
    class Https(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not newurl.startswith("https://"):
                raise ValueError(f"{newurl} is not https.")
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    if not url.startswith("https://"):
        raise ValueError(f"{url} is not https.")
    return urllib.request.build_opener(Https, urllib.request.HTTPSHandler(context=_tls())).open(
        urllib.request.Request(url, headers={"User-Agent": "nosgui"}), timeout=60)


def download(url, path, size, sha256, task, progress):
    """A file of known size and checksum; anything else is deleted and an error."""
    path, h, n = Path(path), hashlib.sha256(), 0
    part = path.with_name(path.name + ".part")
    try:
        with _open(url) as r, open(part, "wb") as f:
            while b := r.read(1 << 18):
                task.check()
                n += len(b)
                if n > size:
                    break
                h.update(b)
                f.write(b)
                progress(n, size)
        if n != size or h.hexdigest() != sha256:
            raise RuntimeError(f"{path.name} is not the file it should be ({f'{n} bytes instead of {size}' if n != size else 'its checksum is another'}), so it "
                               "was deleted.")
        part.rename(path)
    finally:
        part.unlink(missing_ok=True)


def install(model, folder, how, index, accepted, task, say, progress) -> dict:
    """An environment with mace-torch and the model in <folder>/<model id>; its entry for the list. how: one of ways(); index: PyTorch's
    wheel index for a GPU or "" (gpu()); accepted: the licences(...) the user accepted. say(text) is the log, progress(done, all) the bar,
    all = 0 while nobody knows. Ends with an exception, the folder deleted, when a step fails or the task is cancelled."""
    home, cuda = (Path(folder) / model["id"]).absolute(), bool(index)
    if accepted != licences(model, how, cuda):  # whatever the caller shows, nothing is loaded without them
        raise ValueError("The licences have not been accepted.")
    if why := folder_problem(folder, model, cuda):
        raise ValueError(why)
    if home.exists():
        say(f"Removing what an interrupted installation left in {home}")
        remove(home)
    home.mkdir(parents=True)
    about = {"made by": "NoSpherA2 GUI", "done": False, "model": model["name"], "source": model["url"], "sha256": model["sha256"],
             "accepted": [{"what": a, "licence": b, "text": c} for a, b, c in accepted],
             "accepted on": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    mark = lambda: (home / MARK).write_text(json.dumps(about, indent=1, ensure_ascii=False), encoding="utf-8")
    mark()
    scratch, envdir = home / "tmp", home / "env"

    def shown(text):
        if m := re.fullmatch(r"Progress (\d+) of (\d+)", text):  # pip's own words for its downloads
            return progress(int(m[1]), int(m[2]))
        progress(0, 0)
        say(text)

    def run(*args):
        shown("> " + line([str(a) for a in args]))
        task.run([str(a) for a in args], shown, env)
    try:
        scratch.mkdir()
        # everything a step keeps for itself lies in the folder too, and goes with it
        env = {**environment(), **dict.fromkeys(("TMP", "TEMP", "TMPDIR"), str(scratch)), "CONDA_PKGS_DIRS": str(scratch / "pkgs"),
               "CONDA_REGISTER_ENVS": "false", "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1"}
        kind, tool, _ = how
        if kind == "venv":
            run(tool, "-m", "venv", envdir)
        else:
            if kind == "download":
                name, size, sha = MICROMAMBA[here()]
                tool = scratch / ("micromamba" + ".exe" * (os.name == "nt"))
                say(f"> {MAMBA}{name}")
                download(MAMBA + name, tool, size, sha, task, progress)
                tool.chmod(0o755)
            root = ["--root-prefix", scratch / "mamba"] if "micromamba" in Path(tool).stem.lower() else []
            run(tool, "create", "--yes", *root, "--prefix", envdir, "--override-channels", "--channel", CHANNEL, "python=3.12", "pip")
        python = envdir / ("bin/python" if os.name != "nt" else "Scripts/python.exe" if kind == "venv" else "python.exe")
        said = []
        task.run([str(python), "-m", "pip", "--version"], said.append, env)
        new = tuple(int(x) for x in re.search(r"pip (\d+)\.(\d+)", " ".join(said)).groups()) >= (24, 1)  # it can tell how far a download is
        pip = [python, "-m", "pip", "--isolated", "install", "--no-input", "--no-cache-dir", "--disable-pip-version-check", "--progress-bar", "raw" if new else "off"]
        # PyPI's Linux packages of PyTorch bring CUDA along
        run(*pip, "--index-url", index or (WHEELS + "cpu" if sys.platform == "linux" else PYPI), TORCH)
        run(*pip, "--index-url", PYPI, TORCH, MACE)
        file = home / model["url"].rsplit("/", 1)[1]
        say(f"> {model['url']}")
        download(model["url"], file, model["size"], model["sha256"], task, progress)
        progress(0, 0)
        say("Removing what only the installation needed")
        shutil.rmtree(scratch, ignore_errors=True)
        about["done"] = True
        mark()
    except BaseException:
        say("Removing what was installed so far")
        try:
            remove(home)
        except OSError as x:  # the next installation there removes the rest
            say(f"Something is left in {home}: {x}")
        raise
    return {"name": model["name"], "python": str(python), "model": str(file), "device": "cuda" if cuda else "cpu", "folder": str(home)}
