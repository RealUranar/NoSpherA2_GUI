"""DUSK, NoSpherA2's own SCF and correlation code, run by `-occ <file.toml>` (flag and log name are still those of OCC,
which DUSK replaced): its input, logs and outputs, and a guided panel.

Read from NoSpherA2 dusk-bite (Src/core/wfn/ccsd_density.cpp, wavefunction_from_toml) and checked by runs:
- the TOML reader takes `key = value`, [tables], comments and double-quoted strings, no arrays; a key it does not read
  stops the run. The keys, functionals, basis sets and ECPs are in dusk_data.json (tools/gen_dusk.py).
- HF, DFT and correlated runs write <toml stem>.owf.fchk beside the toml only with output = "fchk" (correlated:
  natural orbitals, occupations in place of orbital energies); CI and TD always write <toml stem>.molden beside the toml.
- without df-basis the SCF uses exact integrals; df-basis fits J and K of the SCF for HF, DFT and TD (what jk makes of
  it: exchange()), and is the auxiliary
  basis of the correlation integrals for ri-mp2 (required), df-ccsd (else DUSK's AutoAux) and double hybrids (then RI-MP2
  part); the SCF of those stays exact. Other correlated methods ignore it.
- the iterations go to NoSpherA2_OCC.log in the working folder (rewritten per run); the correlation energies, CI states
  and excitations go to the -out log."""
import functools, itertools, json, math, os, re, time, tomllib
from pathlib import Path
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import external, reaction, scan, source
from nosgui.cube import ANGSTROM
from nosgui.decimals import DecimalSpinBox
from nosgui.results import start_in
from nosgui.structure import BY_Z, Structure, load_structure
from nosgui.worker import letters_problem

DATA = Path(__file__).with_name("dusk_data.json")
HARTREE_EV, HARTREE_KJ = 27.211386245988, 2625.4996394799
SCF_LOG = "NoSpherA2_OCC.log"
VERDICT = {"fails": "stops with an error", "wrong": "gives a wrong energy"}


@functools.cache
def data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


@functools.cache
def checked() -> dict:
    """basis -> {"verdict": fine | fails | wrong, "reason", ...}: HF runs of every set (tools/check_dusk_basis.py)."""
    return json.loads(DATA.with_name("dusk_basis.json").read_text(encoding="utf-8"))["sets"]


def broken(name, corr=False) -> str | None:
    """Why a basis set is not offered, in plain words; None for one that ran right (or was never checked).
    corr: as the fitting basis of correlation integrals (RI-MP2, DF-CCSD, double hybrids), judged apart from the SCF's."""
    c = checked().get((name or "").lower())
    if c is not None and corr:
        c = c.get("corr")
    return None if c is None or c["verdict"] == "fine" else f"{VERDICT[c['verdict']]} with this NoSpherA2 version"


LIBRARY = None  # the NoSpherA2 library the app runs (main.set_library); None: the development build


@functools.cache  # every answer kept: a bounded cache re-read the 86 MB file on each edit of the panel (4 s)
def _library_has(path, stamp, text):
    try:
        return text in Path(path).read_bytes()
    except OSError:
        return False


def library_reads(key) -> bool:
    """The library in use reads [scf] `key`: its binary holds the key's name or the text of its refusal (the compiler
    keeps short names such as scf.jk only in pieces)."""
    from nosgui.project import find_library
    lib = LIBRARY or find_library()
    if lib is None or key not in toml_keys():
        return False
    stamp = Path(lib).stat().st_mtime_ns
    return any(_library_has(str(lib), stamp, t) for t in (f"scf.{key}".encode(), f"{key} must be".encode()))


def can_opt() -> bool:
    """The library in use reads -occ task (geometry optimisation, frequencies)."""
    return library_reads("task")


# task: (its line in the list, the keys a library that can run it reads)
REACTIONS = {"path": ("Reaction path to a second structure", ("xyz_end",)),
             "ts": ("Transition states out of this minimum", ("ts_max_barrier",)),
             "explore": ("Explore: all around this minimum", ("xyz_end", "ts_max_barrier")),
             "scan": ("Energy scan", ("scan_atoms",))}
# the keys each of them takes besides those of every SCF (NoSpherA2's reaction_path.cpp, which tools/gen_dusk.py does not read);
# another task's key stops the run
_SEARCH = {"freq_temperature", *(f"path_{x}" for x in ("external", "explore", "workers", "max_evaluations", "max_minima", "rough",
                                                        "frequencies"))}
_ENDS = {"xyz_end", *(f"path_{x}" for x in ("images", "error", "optimize_ends", "detour", "seed"))}
_UPHILL = {"saddle_along", *(f"ts_{x}" for x in ("max_barrier", "directions", "trivial"))}
TASK_KEYS = {"path": _SEARCH | _ENDS | {"path_start", "path_relax"}, "ts": _SEARCH | _UPHILL, "explore": _SEARCH | _ENDS | _UPHILL | {"explore_depth"},
             "scan": {"opt_max_steps", *(f"scan_{x}" for x in ("atoms", "from", "to", "points", "back", "relax"))}}
REACTION_KEYS = set().union(*TASK_KEYS.values(), {"saddle_from"}) - {"freq_temperature", "opt_max_steps"}  # saddle_from: of task = saddle


def can_run(task) -> bool:
    """The library in use runs this -occ task."""
    return all(map(library_reads, REACTIONS[task][1])) if task in REACTIONS else task == "energy" or can_opt()


def takes(task, key) -> bool:
    """The reaction `task` uses this key (TASK_KEYS)."""
    return key in TASK_KEYS.get(task, ())


def new_jk() -> bool:
    """The library in use knows jk = ri and exact, and takes COSX for an energy run with a fitting basis (it then reads nosym)."""
    return library_reads("nosym")


def toml_keys() -> set[str]:
    return {k.removeprefix("scf.") for k in data()["keys"]} | REACTION_KEYS | {"bonds"}  # bonds: of the force field (builder.py)


# -- methods and basis sets
RECOMMENDED = {"r2scan": "r²SCAN", "pbe0": "PBE0", "b3lyp": "B3LYP", "wb97x": "ωB97X", "pbe": "PBE"}
CORRELATED = [("mp2", "MP2 (relaxed density)"), ("ri-mp2", "RI-MP2 (relaxed density, fitted integrals)"), ("mp3", "MP3"),
              ("mp4(sdq)", "MP4(SDQ)"), ("mp4", "MP4"), ("ccsd", "CCSD"), ("df-ccsd", "DF-CCSD (fitted integrals)"),
              ("ccsd(t)", "CCSD(T)")]
DFT_NAMES = {"b97mv": "B97M-V", "wb97xv": "ωB97X-V", "wb97mv": "ωB97M-V", "wb97": "ωB97", "lcvv10": "LC-VV10", "camb3lyp": "CAM-B3LYP", "m06l": "M06-L",
             "m062x": "M06-2X", "m06hf": "M06-HF", "m052x": "M05-2X", "m11l": "M11-L", "mn15l": "MN15-L", "r2scanl": "r²SCAN-L", "scanl": "SCAN-L",
             "r2scan0": "r²SCAN0", "r2scanh": "r²SCANh", "r2scan50": "r²SCAN50", "b971": "B97-1", "b972": "B97-2", "b973": "B97-3", "tpssh": "TPSSh",
             "pbesol": "PBEsol", "revpbe": "revPBE", "revtpss": "revTPSS", "bhandhlyp": "BHandHLYP"}
DH_NAMES = {"b2plyp": "B2PLYP", "b2gpplyp": "B2GP-PLYP", "mpw2plyp": "mPW2PLYP", "dsdpbep86": "DSD-PBEP86",
            "revdsdpbep86d4": "revDSD-PBEP86-D4", "pwpb95": "PWPB95", "pbe0dh": "PBE0-DH", "pbeqidh": "PBE-QIDH"}
TASKS = [("energy", "Density at this geometry"), ("opt", "Optimise the geometry first"),
         ("freq", "Frequencies and thermochemistry"), ("opt+freq", "Optimise, then frequencies")]
OPT_FREQ = ("task", "opt_convergence", "opt_max_steps", "freq_method", "freq_temperature")
EXCITED = [("cis", "CIS (excited state)"), ("tda", "TD-DFT, Tamm-Dancoff"), ("tdhf", "TDHF (RPA)"),
           ("tddft", "TD-DFT (RPA)"), ("casci", "CASCI (active space)"), ("fci", "Full CI (tiny molecules only)")]
KINDS = {"hf": "hf", "rhf": "hf", "uhf": "hf", **{k: "correlated" for k, _ in CORRELATED if k[:3] not in ("ri-", "df-")},
         **{k: "ci" for k in ("casci", "fci")}, **{k: "td" for k in ("cis", "tda", "tdhf", "tddft")}}
LIBXC = re.compile(r"(hyb_)?(lda|gga|mgga)_\w+(,(hyb_)?(lda|gga|mgga)_\w+)*")  # DUSK takes any libxc name list


def bare(method) -> str:
    return re.sub(r"^(df|ri)-", "", (method or "").strip().lower())


def method_name(method, functional=None) -> str:
    """functional: a TDA or TD-DFT's (td_functional), without which the name does not say what is computed."""
    m = (method or "").lower()
    return (RECOMMENDED.get(m) or ("HF" if kind(m) == "hf" else m.upper())) + (f"({method_name(functional)})" if functional else "")


def double_hybrid(method) -> bool:
    """One of the double hybrids DUSK has a density for; DUSK ignores '-' and '_' in the name (b2gp-plyp)."""
    return re.sub(r"[-_]", "", bare(method)) in data().get("double_hybrids", [])


def kind(method) -> str:
    """hf | dft | correlated | ci | td; a double hybrid is correlated (frozen core, natural orbitals)."""
    return "correlated" if double_hybrid(method) else KINDS.get(bare(method), "dft")


ENV = ("dispersion", "solvent", "solvent_model", "relativistic", "jk", "cosx_grid")
ENV_DEFAULT = {"dispersion": "none", "solvent_model": "cpcm", "relativistic": "none", "jk": "auto", "nosym": "false"}
DISPERSION = [("none", "None"), ("d3bj", "D3(BJ)"), ("d3zero", "D3 (zero damping)"), ("d4", "D4")]
SOLVENT_MODELS = [("cpcm", "C-PCM"), ("iefpcm", "IEF-PCM"), ("cosmo", "COSMO")]
# common names of DUSK's solvent table (dusk::solvent_names) with their dielectric constants, most polar first
SOLVENTS = [("water", 78.355), ("dimethylsulfoxide", 46.826), ("n,n-dimethylformamide", 37.219), ("acetonitrile", 35.688),
            ("methanol", 32.613), ("ethanol", 24.852), ("acetone", 20.493), ("dichloromethane", 8.93),
            ("tetrahydrofuran", 7.4257), ("chloroform", 4.7113), ("toluene", 2.3741), ("benzene", 2.2706), ("n-hexane", 1.8819)]


# how the SCF makes its exchange; the last two only with new_jk()
EXCHANGE = [("auto", "Automatic"), ("cosx", "COSX"), ("ri", "Fitted (RI)"), ("exact", "Exact")]


def env_options(method) -> set[str]:
    """The [scf] keys of dispersion, solvent, X2C and exchange that `method` takes and the library in use reads."""
    k = kind(method)
    scf = k in ("hf", "dft")
    on = {"dispersion": scf or double_hybrid(method), "solvent": scf or k == "td", "solvent_model": scf or k == "td",
          "relativistic": True, "jk": scf or k == "td" and new_jk(), "cosx_grid": scf}
    return {x for x in ENV if on[x] and library_reads(x)}


def _epsilon(solvent):
    try:
        return float(solvent)
    except (TypeError, ValueError):
        return None


def fit_used(method) -> bool:
    """DUSK reads df-basis for this method: the SCF's RI-J/K, or the integrals of RI-MP2, DF-CCSD or a double hybrid."""
    m = str(method or "").lower()
    return kind(m) in ("hf", "dft", "td") or double_hybrid(m) or (m != bare(m) and bare(m) in ("mp2", "ccsd"))


def exact_exchange(method) -> bool:
    """HF or a hybrid functional: other functionals have no exchange integrals, so COSX changes nothing for them."""
    m = bare(method)
    return kind(m) == "hf" or kind(m) == "dft" and "hybrid" in _family(libxc_ids(m).split(","))


def exchange(settings, new=None) -> str:
    """What jk comes to for this input: cosx, ri (Coulomb and exchange fitted) or exact. new: by the rule of new_jk()
    (None: ask the library in use)."""
    jk, k = str(settings.get("jk", "auto")).lower(), kind(settings.get("method", "hf"))
    fit = "ri" if settings.get("df-basis") and k not in ("correlated", "ci") else "exact"
    if jk == "auto":
        energy = str(settings.get("task", "energy")).lower() == "energy"
        jk = "cosx" if fit == "ri" and k != "td" and energy and (new_jk() if new is None else new) else fit
    return fit if jk == "cosx" and not exact_exchange(settings.get("method", "hf")) else jk


def fitting_text(settings, new=None) -> list[str]:
    """COSX and density fitting as this input uses them, for a sentence; empty with exact integrals."""
    mode, m, df = exchange(settings, new), settings.get("method", "hf"), settings.get("df-basis")
    if mode == "cosx":
        grid = settings.get("cosx_grid") or (1 if str(settings.get("task", "energy")).lower() == "energy" else 2)
        return [f"COSX exchange (grid {grid})"] + [f"density fitting of the Coulomb part ({df})"] * bool(df)
    used = mode == "ri" or kind(m) == "correlated" and (fit_used(m) or settings.get("ccsd_backend") == "df")
    return [f"density fitting ({df})"] if df and used else []


def libxc_ids(m) -> str:
    """The libxc functionals of a DUSK name; '-' and '_' do not matter in it (m06-2x). A libxc list stays as it is."""
    return data()["functionals"].get(re.sub(r"[-_]", "", m), m)


def _family(ids):
    meta = any("mgga" in i for i in ids)
    if any(k in i for i in ids for k in ("cam_", "wb97", "_lc_", "_hse", "hyb_mgga_x_m11")):
        return "range-separated hybrid"
    if any(i.startswith("hyb_") for i in ids):
        return "hybrid meta-GGA" if meta else "hybrid GGA"
    return "meta-GGA" if meta else "LDA" if all(i.startswith("lda_") for i in ids) else "GGA"


def functionals() -> dict:
    """key -> {"family", "aliases"} of DUSK's named functionals; names for the same libxc functionals fold into the first."""
    out, seen = {}, {}
    for key, xc in data()["functionals"].items():
        if xc in seen:
            out[seen[xc]]["aliases"].append(key)
        else:
            seen[xc], out[key] = key, {"family": _family(xc.split(",")), "aliases": []}
    return out


def known_functional(m) -> bool:
    return bool(LIBXC.fullmatch(libxc_ids(m)))


FAMILY_ORDER = ["LDA", "GGA", "meta-GGA", "hybrid GGA", "hybrid meta-GGA", "range-separated hybrid"]


def methods() -> list[tuple[str, list[dict]]]:
    """[(group title, [{"key", "label", "family", "kind"}])]: HF, recommended DFT, DFT by family, correlated, CI/TD."""
    f = functionals()

    def dft(k):
        name = RECOMMENDED.get(k) or DFT_NAMES.get(k, k.upper())
        also = f" (= {', '.join(f[k]['aliases'])})" if f[k]["aliases"] else ""
        return {"key": k, "label": f"{name}{also} · {f[k]['family']}", "family": f[k]["family"], "kind": "dft"}
    groups = [("Hartree-Fock", [{"key": "hf", "label": "Hartree-Fock (HF)", "family": "", "kind": "hf"}]),
              ("Recommended DFT", [dft(k) for k in RECOMMENDED if k in f])]
    for fam in FAMILY_ORDER:
        if items := [dft(k) for k in sorted(f) if f[k]["family"] == fam and k not in RECOMMENDED]:
            groups.append((f"DFT: {fam}", items))
    groups.append(("Correlated", [{"key": k, "label": l, "family": "", "kind": "correlated"} for k, l in CORRELATED]))
    if dh := data().get("double_hybrids"):
        groups.append(("Double hybrids (DFT with an MP2 part)",
                       [{"key": k, "label": DH_NAMES.get(k, k.upper()), "family": "", "kind": "correlated"} for k in dh]))
    groups.append(("Excited states and CI", [{"key": k, "label": l, "family": "", "kind": kind(k)} for k, l in EXCITED]))
    return groups


AUX = "Auxiliary (density fitting)"
X2C = "x2c (Karlsruhe, all-electron, for X2C)"
BASIS_ORDER = ["Minimal", "Pople", "def2 (Karlsruhe)", X2C, "Correlation-consistent (Dunning)", "Other", AUX]


def _basis_group(n):
    if "optri" in n:  # F12 complementary (CABS) sets
        return None
    if any(k in n for k in ("jkfit", "rifit", "jfit", "xfit", "-rij")):
        return AUX
    if n == "sto-3g":
        return "Minimal"
    if n[0].isdigit():
        return "Pople"
    if n.startswith("def2"):
        return "def2 (Karlsruhe)"
    if n.startswith("x2c"):
        return X2C
    if n.startswith("cc-pv"):
        return "Correlation-consistent (Dunning)"
    if n.startswith(("jorge-", "ptb-")):
        return "Other"
    return None  # ADMM, minao, combo and test sets: not basis sets for a calculation


def basis_sets(every=False) -> list[tuple[str, list[str]]]:
    """[(group, names)] the panel offers: those whose check ran right (every: also the others)."""
    groups = {}
    for n in data()["basis"]:
        c = checked().get(n, {})  # a fitting set is offered when it is right for the SCF or for correlation
        if (g := _basis_group(n)) and (every or "fine" in (c.get("verdict"), c.get("corr", {}).get("verdict"))):
            groups.setdefault(g, []).append(n)
    return [(g, groups[g]) for g in BASIS_ORDER if g in groups]


def basis_elements(name) -> set[int] | None:
    """Atomic numbers the basis covers; None when NoSpherA2's library has no such basis."""
    d = data()["basis"].get((name or "").lower())
    return None if d is None else {int(z) for z in d}


def ecp_sets() -> list[str]:
    return [b for b, e in data()["ecp"].items() if e]


# -- the input file
def _value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return f'"{v}"'  # DUSK takes what is between the quotes as it is: no escapes (external.split_command)


def format_input(settings: dict) -> str:
    lines = [f"threads = {_value(settings['threads'])}", ""] if settings.get("threads") is not None else []
    lines += ["[scf]"] + [f"{k} = {_value(v)}" for k, v in settings.items() if k != "threads" and v is not None]
    return "\n".join(lines) + "\n"


def write_input(path, settings: dict):
    Path(path).write_text(format_input(settings), encoding="utf-8")


def read_input(path) -> dict:
    """Top-level keys and the [scf] table as one flat dict. ValueError for another table, which DUSK does not read."""
    text, search = external.split_command(Path(path).read_text(encoding="utf-8"))
    d = tomllib.loads(text)
    tables = [k for k, v in d.items() if isinstance(v, dict) and k != "scf"]
    if tables:
        raise ValueError(f"DUSK reads only the [scf] table, not [{tables[0]}].")
    return {**{k: v for k, v in d.items() if k != "scf"}, **d.get("scf", {}), **({} if search is None else {"path_external": search})}


# -- checks and estimates
def electrons(structure, charge=0, basis=None) -> int:
    """Electrons in the calculation: nuclear charges minus `charge`, minus the core electrons the ECP of `basis`
    replaces (DUSK's def2 files: 28 to 60 for the elements after Kr)."""
    ecp = data()["ecp"].get((basis or "").lower(), {})
    return int(np.sum(structure.z)) - int(charge) - sum(ecp.get(str(int(z)), 0) for z in structure.z)


def spin_problem(structure, charge, mult, basis=None) -> str:
    """The sentence when the molecule's electrons cannot have this charge and multiplicity (DUSK refuses it), else ""."""
    n = electrons(structure, charge, basis)
    if n <= 0:
        return f"A charge of {charge} leaves {n} electrons."
    if mult < 1 or (n + mult - 1) % 2 or mult - 1 > n:
        return (f"{n} electrons cannot have multiplicity {mult}: an {'even' if n % 2 == 0 else 'odd'} count needs an "
                f"{'odd' if n % 2 == 0 else 'even'} multiplicity ({'1, 3, 5' if n % 2 == 0 else '2, 4, 6'} …).")
    return ""


def spin_text(n, mult) -> str:
    names = {1: "closed shell", 2: "one unpaired electron (doublet)", 3: "two unpaired electrons (triplet)"}
    return f"{n} electrons, {names.get(mult, f'{mult - 1} unpaired electrons')}"


def _symbols(zs):
    return ", ".join(BY_Z[z][0] for z in zs)


def validate(settings: dict, structure) -> list[str]:
    """Problems in plain sentences; empty means DUSK should accept the input."""
    out = []
    method, basis = str(settings.get("method", "hf")).lower(), str(settings.get("basis", "")).lower()
    m, k = bare(method), kind(method)
    if structure is None:
        out.append("Choose a molecule: an .xyz file or the structure shown in the 3D view.")
    task = str(settings.get("task", "energy")).lower()
    if task in REACTIONS and not can_run(task):
        out.append(f"This NoSpherA2 library does not know task = {task}: it needs a newer build.")
    elif any(x in settings for x in OPT_FREQ) and not can_opt():
        out.append("This NoSpherA2 library cannot optimise geometries or compute frequencies: it needs a build with "
                   "-occ task = opt / freq.")
    elif task != "energy" and k not in ("hf", "dft"):
        out.append("Geometry optimisation, frequencies and reactions need HF or DFT: DUSK has energy gradients for those only.")
    if task == "path" and not settings.get("xyz_end"):
        out.append("A reaction path needs a second structure (.xyz): the same atoms in the same order.")
    if task == "scan":
        out += _validate_scan(settings, structure)
    if unread := sorted(set(settings) - toml_keys() - set(OPT_FREQ)):
        out.append(f"DUSK does not read {', '.join(unread)}: it would stop.")
    if not settings.get("spherical", True):
        out.append("DUSK refuses Cartesian basis functions: 'spherical' must be true.")
    if k == "dft" and not known_functional(m):
        out.append(f"DUSK does not know the method '{method}': choose one from the list, or give libxc names such as "
                   "gga_x_pbe,gga_c_pbe.")
    fitted, backend, aux = m != method, str(settings.get("ccsd_backend", "exact")).lower(), settings.get("df-basis")
    dh, ri_mp2, df_cc = double_hybrid(m), fitted and m == "mp2", m == "ccsd" and (fitted or backend == "df")
    if fitted and k in ("correlated", "ci") and not (ri_mp2 or df_cc or dh):
        out.append(f"{method}: DUSK has density-fitted correlation only for MP2, CCSD and double hybrids; use {m}.")
    if (ri_mp2 or dh and fitted) and not aux:
        out.append(f"{method} needs a fitting basis for its MP2 integrals (an RI set such as def2-svp-rifit): choose one "
                   "under Advanced.")
    if backend not in ("exact", "df"):
        out.append(f"DUSK knows ccsd_backend = exact or df, not '{backend}'.")
    elif backend == "df" and not df_cc:
        out.append("ccsd_backend = df is density-fitted CCSD: only with the method CCSD.")
    if df_cc and (settings.get("ccsd_local") or str(settings.get("ccsd_density", "")).lower() == "relaxed"):
        out.append("DF-CCSD gives the unrelaxed canonical density only: not with local CCSD or a relaxed density.")
    mult, charge = int(settings.get("multiplicity", 1)), int(settings.get("charge", 0))
    if structure is not None and (msg := spin_problem(structure, charge, mult, basis)):
        out.append(msg)
    if k == "ci" and mult != 1:
        out.append(f"{m.upper()} here needs a closed shell: multiplicity 1.")
    if k == "td" and mult != 1 and settings.get("td_triplet"):
        out.append("Triplet excitations need a closed shell: multiplicity 1.")
    if settings.get("ccsd_local") and (m != "ccsd" or mult != 1):
        out.append("Local CCSD is for CCSD of a closed shell only.")
    if m == "casci" and not (settings.get("ci_active_orbitals") and "ci_active_electrons" in settings):
        out.append("CASCI needs the number of active orbitals and active electrons.")
    elif m == "casci" and str(settings.get("ci_virtuals", "canonical")).lower() == "valence" and structure is not None and (
            lacks := sorted({int(z) for z in structure.z} - {int(z) for z in data()["basis"]["minao"]})):
        out.append(f"Valence orbitals need the minimal basis MINAO, which has no {', '.join(BY_Z[z][0] for z in lacks)}: untick them.")
    elif k == "ci" and (cm := int(settings.get("ci_multiplicity", 1))):
        orb, el = int(settings.get("ci_active_orbitals", 0)), int(settings.get("ci_active_electrons", 0))
        if cm < 0 or cm % 2 == 0:
            out.append("The CI states of a closed-shell molecule have an odd multiplicity: 1, 3, 5 …")
        elif m == "casci" and cm - 1 > min(el, 2 * orb - el):
            out.append(f"{el} electrons in {orb} active orbitals have no states of multiplicity {cm}: make the active "
                       "space larger.")
        elif m == "fci" and structure is not None and cm - 1 > (n := electrons(structure, charge, basis)):
            out.append(f"{n} electrons have no states of multiplicity {cm}.")
    if str(settings.get("td_solver", "auto")).lower() not in ("auto", "dense", "davidson"):
        out.append("DUSK knows td_solver = auto, dense or davidson.")
    if str(settings.get("guess", "auto")).lower() not in ("auto", "sad"):
        out.append("DUSK knows guess = auto or sad.")
    for roots, root in (("ci_roots", "ci_root"), ("td_roots", "td_root")):
        if root in settings and int(settings[root]) >= int(settings.get(roots, 1 if roots == "ci_roots" else 5)):
            out.append("The state whose density is written must be one of the states computed.")
    zs = sorted(set(int(z) for z in structure.z)) if structure is not None else []
    have = basis_elements(basis)
    if why := broken(basis):
        out.append(f"{basis} {why}; choose another basis set.")
    elif have is None:
        out.append(f"NoSpherA2 has no basis set '{basis}'.")
    elif miss := [z for z in zs if z not in have]:
        out.append(f"{basis} has no functions for {_symbols(miss)}; choose another basis set.")
    elif structure is not None and (up := (electrons(structure, charge, basis) + mult - 1) // 2) > (n := basis_functions(structure, basis)):
        out.append(f"{up} alpha electrons do not fit into {n} basis functions: choose a lower multiplicity or a larger basis set.")
    x2c = str(settings.get("relativistic", "none")).lower() == "x2c"  # _validate_env's sentence then
    if (heavy := [z for z in zs if z > 36]) and basis not in data()["ecp"] and not x2c:
        out.append(f"{_symbols(heavy)} need{'s' * (len(heavy) == 1)} an ECP, which DUSK has only for "
                   f"{', '.join(ecp_sets())}; choose one of these.")
    if aux and (fit_used(method) or df_cc):
        if (got := basis_elements(aux)) is None:
            out.append(f"NoSpherA2 has no fitting basis '{aux}'.")
        elif why := broken(aux, corr=k == "correlated"):
            out.append(f"The fitting basis {aux} {why}; choose another under Advanced.")
        elif miss := [z for z in zs if z not in got]:
            out.append(f"The fitting basis {aux} has no functions for {_symbols(miss)}; choose another under Advanced.")
    return out + _validate_env(settings, m, k, task, basis, zs)


NO_ATOMS = "A scan needs the atoms of a distance (2), an angle (3) or a dihedral (4)."
NOT_RIGID = ("Unrelaxed cannot do this motion: no part of the molecule moves as a whole, so other atoms would stay behind and the energies would mean "
             "nothing. Choose Relaxed.")
NO_RIGID = "This NoSpherA2 library cannot do an unrelaxed scan: it needs a newer build."


def _validate_scan(settings, structure) -> list[str]:
    if "scan_relax" in settings and not library_reads("scan_relax"):
        return [NO_RIGID]
    at = [int(x) for x in re.findall(r"\d+", str(settings.get("scan_atoms", "")))]
    if not 2 <= len(at) <= 4 or len(set(at)) < len(at):
        return [NO_ATOMS]
    if structure is not None and (gone := [x for x in at if not 1 <= x <= len(structure.z)]):
        return [f"There is no atom {gone[0]} to scan: the structure has {len(structure.z)}."]
    a, b = float(settings.get("scan_from", 0)), float(settings.get("scan_to", 0))
    if a == b:
        return ["The scan ends where it starts: give two different values."]
    if len(at) == 2 and min(a, b) <= 0 or len(at) == 3 and not 5 <= min(a, b) <= max(a, b) < 175:
        return ["A distance is larger than 0." if len(at) == 2 else "An angle can be scanned from 5° to just below 175°; four atoms make a dihedral."]
    if structure is not None:
        from nosgui.scene_tools import geometry
        for three in zip(at, at[1:], at[2:]):  # DUSK's limits (opt/internals.cpp)
            if not 5 <= geometry(structure.xyz[[x - 1 for x in three]]) <= 175:
                return [f"{', '.join(structure.labels[x - 1] for x in three)} lie in a line: DUSK cannot scan an angle or dihedral over them."]
    return []


def _validate_env(settings, m, k, task, basis, zs) -> list[str]:
    """The refusals of dispersion, solvent, relativistic and jk/cosx_grid (NoSpherA2's ccsd_density.cpp)."""
    out, name = [], method_name(m)
    if lacking := [x for x in (*ENV, "nosym") if x in settings and not library_reads(x)]:
        return [f"This NoSpherA2 library does not read {', '.join(lacking)}: it needs a newer build."]
    disp, flat = str(settings.get("dispersion", "none")).lower(), re.sub(r"[-_]", "", m)
    freq_analytic = "freq" in task and str(settings.get("freq_method", "auto")).lower() == "analytic"
    if disp not in dict(DISPERSION):
        out.append("DUSK knows dispersion = none, d3bj, d3zero or d4.")
    elif disp != "none":
        if k in ("ci", "td") or k == "correlated" and not double_hybrid(m):
            out.append(f"A dispersion correction is for HF, DFT and double hybrids; {name} takes none.")
        elif flat == "revdsdpbep86d4":
            out.append("revDSD-PBEP86-D4 includes its D4 dispersion already: set the dispersion to none.")
        elif disp == "d4" and flat == "dsdpbep86":
            out.append("DUSK's D4 parameters for DSD-PBEP86 may belong to another parametrisation: use revDSD-PBEP86-D4, "
                       "or D3(BJ).")
    solvent, model = settings.get("solvent"), settings.get("solvent_model")
    if model is not None and not solvent:
        out.append("A solvent model needs a solvent: a name or a dielectric constant.")
    elif model is not None and str(model).lower() not in dict(SOLVENT_MODELS):
        out.append("DUSK knows solvent_model = cpcm, iefpcm or cosmo.")
    if solvent:
        if k in ("correlated", "ci"):
            out.append(f"An implicit solvent is for HF, DFT and excited states: the {name} density does not carry the "
                       "reaction field.")
        if (eps := _epsilon(solvent)) is not None and not eps > 1:
            out.append("The dielectric constant of the solvent must be larger than 1.")
        if freq_analytic:
            out.append("Frequencies with a solvent go by finite differences: freq_method must be fd or auto, not analytic.")
    rel = str(settings.get("relativistic", "none")).lower()
    if rel not in ("none", "x2c"):
        out.append("DUSK knows relativistic = none or x2c.")
    elif rel == "none" and basis.startswith("x2c-"):
        out.append(f"{basis} is made for X2C and gives a wrong energy without it: tick “Scalar-relativistic X2C”, or choose another "
                   "basis set.")
    elif rel == "x2c":
        if freq_analytic:
            out.append("Frequencies with X2C go by finite differences: freq_method must be fd or auto, not analytic.")
        ecp = data()["ecp"].get(basis, {})
        if heavy := [z for z in zs if ecp.get(str(z)) or z > 36 and basis not in data()["ecp"]]:
            out.append(f"This version has no X2C basis set for elements beyond Kr (here {_symbols(heavy)}): switch X2C off and use "
                       f"{' or '.join(ecp_sets())}, whose ECPs include the relativistic effects of the core.")
    jk, grid = str(settings.get("jk", "auto")).lower(), settings.get("cosx_grid")
    if jk not in dict(EXCHANGE if new_jk() else EXCHANGE[:2]):
        out.append(f"This NoSpherA2 library knows jk = {'auto, cosx, ri or exact' if new_jk() else 'auto or cosx'}.")
    elif jk == "ri" and k in ("correlated", "ci"):
        out.append(f"Fitted exchange is for the SCF of HF, DFT and excited states; {name} needs exact exchange.")
    elif jk == "ri" and not settings.get("df-basis"):
        out.append("Fitted exchange needs a fitting basis: choose one under Advanced, e.g. def2-universal-jkfit.")
    elif jk == "cosx":
        if k not in ("hf", "dft"):
            out.append(f"COSX is semi-numerical exchange for the SCF of HF and DFT; {name} needs "
                       f"{'exact or fitted' if k == 'td' and new_jk() else 'exact'} exchange.")
        if freq_analytic:
            out.append("COSX has no analytic Hessian: freq_method must be fd or auto, not analytic.")
    if grid is not None:
        if jk != "cosx" and exchange(settings) != "cosx":
            out.append("A COSX grid needs COSX exchange (jk = cosx).")
        elif not 1 <= int(grid) <= 5:
            out.append("The COSX grid level is 1 to 5.")
        elif task != "energy" and int(grid) < 2:
            out.append("An optimisation or frequencies with COSX need a COSX grid of 2 or more.")
    return out


def basis_functions(structure, basis) -> int:
    """Spherical basis functions of the molecule in this basis."""
    per = data()["basis"][basis.lower()]
    return sum(per[str(int(z))] for z in structure.z)


def estimate(structure, basis, method="hf") -> dict:
    """{"functions", "seconds", "cost", "text"}. Rough: n³ for SCF, n⁵ for MPn, n⁶ (n⁷ with triples) for coupled
    cluster, scaled from runs on one PC (sucrose r2SCAN/def2-SVP, 432 functions, 16 s; water MP2/cc-pVDZ 0.1 s)."""
    n = basis_functions(structure, basis)
    m, k = bare(method), kind(method)
    if k == "correlated" or k == "ci":
        power = 7 if "(t)" in m or m == "mp4" else 6 if "cc" in m or k == "ci" else 5
        s = 0.1 * (n / 24) ** power
    else:
        s = 16 * (n / 432) ** 3 * (2 if k == "td" else 1)
    return {"functions": n, "seconds": s, "cost": cost(s), "text": f"{n} basis functions · expect {cost(s)} (rough guess)"}


def cost(s) -> str:
    return "seconds" if s < 20 else "about a minute" if s < 120 else "minutes" if s < 1800 else "a long time (hours)"


# -- logs and outputs
_HEAD = re.compile(r"^DUSK SCF of .+?: (.+?), (.+?)(?:, RI with (.+?))?, grid level (\d+)$")
_ITER = re.compile(r"^\s*(\d+)\s+(-?\d+\.\d+)\s+(\S+)\s+(\S+)( TRAH)?\s*$")
_END = re.compile(r"^(NOT )?converged in (\d+) iterations, E = (-?\d+\.\d+)")
_OPT = re.compile(r"^opt step\s+(\d+): E = (-?\d+\.\d+)\s+dE = (\S+)\s+grms = (\S+)\s+gmax = (\S+).*?(rejected)?$")
_MODE = re.compile(r"^mode\s+(\d+)\s+(-?\d+\.\d+)\s+(\d+\.\d+)")
_THERMO = re.compile(r"^(zero-point energy|E0 \+ ZPE|U|H|T\*S|G) (-?\d+\.\d+)$")
_TD = re.compile(r"^root (\d+): ([\d.]+) Eh = ([\d.]+) eV, f = ([\d.]+)(\s+\(density\))?")
_CI = re.compile(r"^root (\d+): E = (-?[\d.]+) Eh, <S\^2> = (-?[\d.]+)(\s+\(density\))?")


def parse_scf_log(text: str) -> dict:
    """NoSpherA2_OCC.log (optionally with the -out log appended): the last SCF's iterations [(n, E, |ΔE|, error, TRAH)],
    converged, total (Eh), method, basis, aux, grid, the E(...) lines (correlation; solvation, part of the SCF energy;
    dispersion (name, Eh), not part of it), the "DUSK options" line, the use of symmetry, CI states, TD excitations, the natural
    occupations line and the error text. Fine on a log still being written."""
    from nosgui.results import error_summary
    r = {"iterations": [], "converged": False, "total": None, "method": None, "basis": None, "aux": None, "grid": None,
         "correlation": {}, "states": [], "excitations": [], "occupations": None, "error": None,
         "opt": [], "opt_message": None, "frequencies": [], "thermo": {}, "temperature": None,
         "options": None, "symmetry": None, "solvation": None, "dispersion": None, "search": None}
    thermo = False
    for line in text.splitlines():
        s = line.strip()
        if m := _OPT.match(s):
            r["opt"].append({"step": int(m[1]), "energy": float(m[2]), "grms": float(m[4]), "gmax": float(m[5]),
                             "rejected": bool(m[6])})
            continue
        if m := re.match(r"Geometry optimisation \((.*?)\): (.+?) after (\d+) energy and gradient evaluations", s):
            n = int(m[3]) - 1  # the evaluations count the start
            r["opt_message"] = (f"optimised in {n} step{'s' * (n != 1)}" if m[2].endswith("converged") else m[2]) + \
                (" (partly in Cartesian coordinates)" if "Cartesian" in m[1] else "")
        elif m := _MODE.match(s):
            r["frequencies"].append((int(m[1]), float(m[2]), float(m[3])))
        elif m := re.match(r"Thermochemistry \(RRHO, ideal gas, ([\d.]+) K", s):
            thermo, r["temperature"] = True, float(m[1])
        elif thermo and (m := _THERMO.match(s)):
            r["thermo"][m[1]] = float(m[2])
            continue
        else:
            thermo = False
        if m := _HEAD.match(s):
            r.update(iterations=[], converged=False, total=None, method=m[1], basis=m[2], aux=m[3], grid=int(m[4]), options=None,
                     symmetry=None)
        elif (m := _ITER.match(line)) and r["total"] is None:
            if r["iterations"] and int(m[1]) <= r["iterations"][-1][0]:  # started again (second-order steps, or without symmetry)
                r["iterations"] = []
            try:
                r["iterations"].append((int(m[1]), float(m[2]), abs(float(m[3])), float(m[4]), bool(m[5])))
            except ValueError:  # a line cut short while written
                pass
        elif m := _END.match(s):
            r["converged"], r["total"] = not m[1], float(m[3])
        elif m := _TD.match(s):
            r["excitations"].append({"root": int(m[1]), "hartree": float(m[2]), "ev": float(m[3]), "f": float(m[4]),
                                     "density": bool(m[5])})
        elif m := _CI.match(s):
            r["states"].append({"root": int(m[1]), "hartree": float(m[2]), "s2": float(m[3]), "density": bool(m[4])})
        if m := re.match(r"(?:path|scan): ([^;]+)", s):
            r["search"] = m[1]
        if m := re.match(r"DUSK options: (.+)$", s):
            r["options"] = m[1]
        elif m := re.match(r"symmetry: (\d+) operations", s):
            r["symmetry"] = f"{m[1]} operations used"
        elif s.startswith("the symmetric solution is a saddle point"):
            r["symmetry"] = "the symmetric solution was a saddle point, so the SCF was repeated without symmetry"
        elif m := re.search(r"E\(([^)]*(?:\([^)]*\))?[^)]*)\) = (-?\d+\.\d+)", s):
            if m[1] == "solvation":  # the reaction field: part of the SCF energy
                r["solvation"] = float(m[2])
            elif m[1].startswith("dispersion "):  # not in the SCF energy
                r["dispersion"] = (m[1].split()[1], float(m[2]))
            else:
                r["correlation"][m[1]] = float(m[2])
        if m := re.search(r"((?:active )?natural occupations.*)$", s):
            r["occupations"] = m[1][0].upper() + m[1][1:]
        if m := re.search(r"(?:^|\s)-occ: (.+)$", s):
            r["error"] = m[1].strip()
    r["error"] = r["error"] or error_summary(text)
    return r


def _fchk_blocks(text):
    out, lines, i = {}, text.splitlines(), 0
    while i < len(lines):
        m = re.match(r"^(\S.{0,40}?)\s+([IR])\s+(N=\s*(\d+)|(\S+))\s*$", lines[i])
        i += 1
        if not m:
            continue
        if m[4] is None:
            out[m[1].strip()] = float(m[5]) if m[2] == "R" else int(m[5])
            continue
        vals, n = [], int(m[4])
        while len(vals) < n and i < len(lines):
            vals += lines[i].split()
            i += 1
        out[m[1].strip()] = np.array(vals, dtype=float if m[2] == "R" else int)
    return out


def orbital_energies(path) -> dict:
    """From an .fchk: alpha, beta (None when restricted) energies in Hartree, n_alpha, n_beta, occupations (alpha, beta),
    homo, lumo (Hartree, None without virtuals) and gap_ev."""
    b = _fchk_blocks(Path(path).read_text(errors="replace"))
    alpha, beta = b["Alpha Orbital Energies"], b.get("Beta Orbital Energies")
    na, nb = int(b["Number of alpha electrons"]), int(b["Number of beta electrons"])
    spins = [(alpha, na)] + ([(beta, nb)] if beta is not None else [])
    occ = [e[:n] for e, n in spins]
    vir = [e[n:] for e, n in spins]
    homo = max(float(o.max()) for o in occ if len(o))
    lumo = min((float(v.min()) for v in vir if len(v)), default=None)
    return {"alpha": alpha, "beta": beta, "n_alpha": na, "n_beta": nb,
            "occupations": [np.arange(len(e)) < n for e, n in spins], "homo": homo, "lumo": lumo,
            "gap_ev": None if lumo is None else (lumo - homo) * HARTREE_EV}


def xyz_text(s):
    """A Structure (bohr) as the text of an .xyz file in Å, its source named in the comment line."""
    lines = [str(len(s.z)), f"from {Path(s.source).name}"] + [
        f"{BY_Z[int(z)][0]:<3}{x / ANGSTROM:14.8f}{y / ANGSTROM:14.8f}{w / ANGSTROM:14.8f}" for z, (x, y, w) in zip(s.z, s.xyz)]
    return "\n".join(lines) + "\n"


def free_xyz(path, text):
    """`path`, or with _2, _3, … the first one that is not there yet or has this very text."""
    return next(q for n in itertools.count(1) if not (q := path.with_name(f"{path.stem}_{n}{path.suffix}") if n > 1 else path).is_file()
                or q.read_text(encoding="utf-8", errors="replace") == text)


def write_xyz(s, path):
    Path(path).write_text(xyz_text(s), encoding="utf-8")


def wavefunction_path(settings, toml_path) -> Path | None:
    """What the run writes for maps and analyses (run in the toml's folder): <stem>.molden (CI, TD), else
    <stem>.owf.<output> when `output` is set, else nothing."""
    toml = Path(toml_path)
    if kind(settings.get("method")) in ("ci", "td"):
        return toml.with_suffix(".molden")
    return toml.with_name(f"{toml.stem}.owf.{settings['output']}") if settings.get("output") else None


# -- the guided panel
PRESETS = [("Quick look", "hf", "def2-svp", "HF / def2-SVP. Seconds for a small molecule; good for checking the setup."),
           ("Standard DFT for HAR", "r2scan", "def2-tzvp", "r²SCAN / def2-TZVP. The usual choice for Hirshfeld atom refinement."),
           ("Hybrid DFT", "pbe0", "def2-tzvp", "PBE0 / def2-TZVP. Somewhat slower; often a little better for polar bonds."),
           ("Correlated", "ccsd", "cc-pvtz", "CCSD / cc-pVTZ. Small molecules only (about ten atoms); writes its "
                                             "natural orbitals for form factors, maps and bonding analysis.")]
PER_POINT = 5, 3  # steps an optimised point of a scan takes (ammonia, biphenyl), and a step's time in that of one energy (its gradient)
GRIDS = [("Coarse (fast)", {"dft_grid_max_angular": 110}), ("Normal", {}), ("Fine", {"dft_grid_max_angular": 590})]
GRID_KEYS = ("dft_grid_max_angular",)
MANAGED = {"threads", "input", "method", "basis", "charge", "multiplicity", "spherical", "output", "df-basis",
           "task", "opt_convergence", "freq_temperature",
           "ccsd_frozen_core", "ccsd_local", "ci_active_orbitals", "ci_active_electrons", "ci_virtuals", "ci_roots", "ci_root",
           "td_roots", "td_root", "td_triplet", "td_relaxed", "td_functional", "ci_multiplicity", "td_solver", "guess", "nosym", *ENV,
           "xyz_end", "path_explore", "ts_max_barrier", "ts_trivial", "scan_atoms", "scan_from", "scan_to", "scan_points", "scan_relax", "path_external"}
UNITS = [("Hartree", 1.0, "{:.8f}"), ("kJ/mol", HARTREE_KJ, "{:.2f}"), ("eV", HARTREE_EV, "{:.4f}")]


def _tok():
    from nosgui import theme
    return {k: QtGui.QColor(v) for k, v in theme.tokens().items() if isinstance(v, str) and v.startswith("#")}


def _label(text="", name="hintLabel", wrap=True):
    l = QtWidgets.QLabel(text, objectName=name, wordWrap=wrap)
    l.setTextFormat(QtCore.Qt.PlainText)
    return l


def _set_prop(w, name, value):
    from nosgui import theme
    theme.set_prop(w, name, value)


def _disclosure(text, name):
    b = QtWidgets.QToolButton(text=text, objectName=name, checkable=True, autoRaise=True)
    b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
    b.setArrowType(QtCore.Qt.RightArrow)
    b.toggled.connect(lambda on: b.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow))
    return b


def _form():
    f = QtWidgets.QFormLayout()
    f.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
    f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
    return f


def _table(name, columns):
    t = QtWidgets.QTableWidget(0, columns, objectName=name)
    t.verticalHeader().hide()
    t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
    for c in range(1, columns):
        t.horizontalHeader().setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
    t.setTabKeyNavigation(False)
    return t


def _fill(table, header, rows, bold=()):
    """rows: [(label, (text, tooltip), ...)]; the table as high as its rows, hidden when empty."""
    table.setRowCount(len(rows))
    table.setHorizontalHeaderLabels(header)
    for i, (label, *cells) in enumerate(rows):
        items = [QtWidgets.QTableWidgetItem(label)]
        for text, tip in cells:
            items.append(QtWidgets.QTableWidgetItem(text))
            items[-1].setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            items[-1].setToolTip(tip)
        for c, x in enumerate(items):
            if label in bold:
                ft = x.font()
                ft.setBold(True)
                x.setFont(ft)
            table.setItem(i, c, x)
    h = table.horizontalHeader().height() + sum(table.rowHeight(i) for i in range(len(rows))) + 4
    table.setFixedHeight(max(h, table.horizontalHeader().height() + 30))
    table.setVisible(bool(rows))


class Picker(QtWidgets.QComboBox):
    """Grouped choices with type-to-search (matches anywhere in the label); a typed name that is no item counts as is."""
    def __init__(self, groups, name):
        super().__init__(editable=True, objectName=name)
        self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.setMaxVisibleItems(20)
        for title, items in groups:
            if title is None:  # items without a heading, e.g. "none"
                for key, label in items:
                    self.addItem(label, key)
                continue
            self.addItem(title)
            it = self.model().item(self.count() - 1)
            it.setFlags(QtCore.Qt.NoItemFlags)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            for key, label in items:
                self.addItem(label, key)
        c = self.completer()
        c.setFilterMode(QtCore.Qt.MatchContains)
        c.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)

    def key(self):
        i = self.findText(self.currentText())
        d = self.itemData(i) if i >= 0 else None
        return d if d is not None else self.currentText().strip().lower()

    def set_key(self, key):
        i = self.findData(key)
        if i >= 0:
            self.setCurrentIndex(i)
        else:
            self.setEditText(key)


class ConvergencePlot(QtWidgets.QWidget):
    """|ΔE| and the DIIS error ‖FDS−SDF‖ per SCF iteration on a log axis."""
    SERIES = (("|ΔE|", 2, "accent"), ("‖FDS−SDF‖", 3, "warning"))

    def __init__(self):
        super().__init__(objectName="plot")
        self.setMinimumHeight(170)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.TabFocus)
        self.setAccessibleName("SCF convergence plot")
        self.its, self.converged = [], False

    def set_data(self, its, converged):
        self.its, self.converged = list(its), converged
        last = self.its[-1] if self.its else None
        self.setAccessibleDescription(f"{len(self.its)} iterations" + (f", last energy {last[1]:.8f} Eh" if last else "")
                                      + (", converged" if converged else ""))
        self.update()

    def _frame(self):
        fm = self.fontMetrics()
        return QtCore.QRectF(fm.horizontalAdvance("1e-10") + 10, fm.height() + 10, 0, 0).adjusted(
            0, 0, self.width() - fm.horizontalAdvance("1e-10") - 22, self.height() - 3 * fm.height() - 20)

    def _range(self):
        vals = [it[k] for it in self.its for _, k, _ in self.SERIES if it[k] > 0]
        lo, hi = (math.floor(math.log10(min(vals))), math.ceil(math.log10(max(vals)))) if vals else (-8, 0)
        return lo, max(hi, lo + 1), max(len(self.its), 2)

    def _xy(self, r, i, v, lo, hi, n):
        return QtCore.QPointF(r.left() + (i - 1) / (n - 1) * r.width(),
                              r.bottom() - (math.log10(v) - lo) / (hi - lo) * r.height())

    def paintEvent(self, e):
        t, p = _tok(), QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), t["surface"])
        r, fm = self._frame(), self.fontMetrics()
        lo, hi, n = self._range()
        p.setPen(QtGui.QPen(t["divider"], 1))
        p.setFont(self.font())
        step = max(1, (hi - lo + 3) // 4)
        for k in range(lo, hi + 1):
            y = r.bottom() - (k - lo) / (hi - lo) * r.height()
            p.setPen(QtGui.QPen(t["divider"], 1))
            p.drawLine(QtCore.QPointF(r.left(), y), QtCore.QPointF(r.right(), y))
            if (k - lo) % step == 0:
                p.setPen(t["text_muted"])
                p.drawText(QtCore.QRectF(0, y - fm.height() / 2, r.left() - 6, fm.height()), QtCore.Qt.AlignRight, f"1e{k}")
        p.setPen(t["text_muted"])
        for i in sorted({1, n, *range(5, n, 5)}):
            x = r.left() + (i - 1) / (n - 1) * r.width()
            p.drawText(QtCore.QRectF(x - 20, r.bottom() + 4, 40, fm.height()), QtCore.Qt.AlignHCenter, str(i))
        p.drawText(QtCore.QRectF(r.left(), r.bottom() + 4 + fm.height(), r.width(), fm.height()), QtCore.Qt.AlignHCenter, "iteration")
        x = r.left()
        for label, k, colour in self.SERIES:
            c = t[colour]
            p.setPen(QtGui.QPen(c, 2, QtCore.Qt.SolidLine if k == 2 else QtCore.Qt.DashLine))
            p.drawLine(QtCore.QPointF(x, fm.height() / 2 + 4), QtCore.QPointF(x + 18, fm.height() / 2 + 4))
            p.setPen(t["text"])
            p.drawText(QtCore.QPointF(x + 22, fm.ascent() + 4 - 1), label)
            x += 22 + fm.horizontalAdvance(label) + 16
            pts = [self._xy(r, it[0], it[k], lo, hi, n) for it in self.its if it[k] > 0]
            p.setPen(QtGui.QPen(c, 2, QtCore.Qt.SolidLine if k == 2 else QtCore.Qt.DashLine))
            p.drawPolyline(pts)
            p.setBrush(c)
            p.setPen(QtCore.Qt.NoPen)
            for q in pts:
                p.drawEllipse(q, 2.5, 2.5)
        if not self.its:
            p.setPen(t["text_muted"])
            p.drawText(r, QtCore.Qt.AlignCenter, "The SCF iterations appear here while DUSK runs.")
        elif self.converged:
            q = self._xy(r, self.its[-1][0], max(self.its[-1][3], 10.0 ** lo), lo, hi, n)
            p.setPen(QtGui.QPen(t["success"], 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawEllipse(q, 6, 6)
            text = "converged"
            p.drawText(QtCore.QPointF(q.x() - fm.horizontalAdvance(text) - 10, q.y() + fm.ascent() + 6), text)
        if self.hasFocus():
            p.setPen(QtGui.QPen(t["focus"], 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))

    def mouseMoveEvent(self, e):
        if not self.its:
            return
        r, (lo, hi, n) = self._frame(), self._range()
        i = min(max(round((e.position().x() - r.left()) / r.width() * (n - 1)) + 1, 1), len(self.its))
        it = self.its[i - 1]
        QtWidgets.QToolTip.showText(e.globalPosition().toPoint(), f"Iteration {it[0]}\nE = {it[1]:.10f} Eh\n"
                                    f"|ΔE| = {it[2]:.2e} Eh\n‖FDS−SDF‖ = {it[3]:.2e}" + ("\nsecond-order step (TRAH)" if it[4] else ""), self)

    def contextMenuEvent(self, e):
        from nosgui.views import figure_menu
        figure_menu(self, e, "dusk_scf")


class LevelDiagram(QtWidgets.QWidget):
    """Orbital energy levels around the gap; occupied filled in the accent colour, degenerate levels side by side."""
    def __init__(self):
        super().__init__(objectName="plot")
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.TabFocus)
        self.setAccessibleName("Orbital energy diagram")
        self.d, self.hits = None, []

    def set_data(self, d):
        self.d = d
        if d:
            self.setAccessibleDescription(f"HOMO {d['homo'] * HARTREE_EV:.2f} eV" + (
                f", LUMO {d['lumo'] * HARTREE_EV:.2f} eV, gap {d['gap_ev']:.2f} eV" if d["lumo"] is not None else ""))
        self.update()

    def _columns(self):
        d = self.d
        cols = [("α" if d["beta"] is not None else "", d["alpha"], d["n_alpha"])]
        if d["beta"] is not None:
            cols.append(("β", d["beta"], d["n_beta"]))
        return cols

    def paintEvent(self, e):
        t, p = _tok(), QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), t["surface"])
        fm, self.hits = self.fontMetrics(), []
        if not self.d:
            p.setPen(t["text_muted"])
            p.drawText(self.rect(), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, "Orbital energies appear here after the run.")
            return
        cols = self._columns()
        shown, core = [], 0  # per column: up to 6 levels below the gap, none deeper than 2 Eh under the HOMO; 5 above it
        for _, e_, n in cols:
            idx = [i for i in range(max(0, n - 6), n) if e_[i] >= self.d["homo"] - 2.0] + list(range(n, min(len(e_), n + 5)))
            core = max(core, min(idx) if idx else 0)
            shown.append(idx)
        ev = [c[1][i] * HARTREE_EV for c, idx in zip(cols, shown) for i in idx]
        lo, hi = min(ev), max(ev)
        pad = (hi - lo) * 0.06 + 0.5
        lo, hi = lo - pad, hi + pad
        left, right = fm.horizontalAdvance("−00.0") + 12, self.width() - fm.horizontalAdvance("LUMO −00.00 eV") - 22
        top, bottom = fm.height() + 8, self.height() - fm.height() - 12
        y = lambda v: bottom - (v - lo) / (hi - lo) * (bottom - top)
        p.setPen(t["text_muted"])
        p.drawText(QtCore.QPointF(2, fm.ascent()), "eV")
        step = max(1, round((hi - lo) / 6))
        for k in range(math.ceil(lo), math.floor(hi) + 1):
            if k % step == 0:
                p.setPen(QtGui.QPen(t["divider"], 1))
                p.drawLine(QtCore.QPointF(left, y(k)), QtCore.QPointF(right, y(k)))
                p.setPen(t["text_muted"])
                p.drawText(QtCore.QRectF(0, y(k) - fm.height() / 2, left - 6, fm.height()), QtCore.Qt.AlignRight, f"{k:g}".replace("-", "−"))
        width = (right - left) / len(cols)
        for c, ((name, e_, n), idx) in enumerate(zip(cols, shown)):
            x0 = left + c * width + 10
            w = width - 20
            if name:
                p.setPen(t["text"])
                p.drawText(QtCore.QRectF(x0, 0, w, fm.height()), QtCore.Qt.AlignHCenter, name)
            groups = []
            for i in idx:
                if groups and abs(e_[i] - e_[groups[-1][-1]]) < 1e-4:
                    groups[-1].append(i)
                else:
                    groups.append([i])
            for g in groups:
                seg, gap = w / len(g), 6
                for j, i in enumerate(g):
                    occ = i < n
                    yy = y(e_[i] * HARTREE_EV)
                    a, b = x0 + j * seg + (gap / 2 if len(g) > 1 else 0), x0 + (j + 1) * seg - (gap / 2 if len(g) > 1 else 0)
                    p.setPen(QtGui.QPen(t["accent"] if occ else t["text_muted"], 3 if occ else 1.5))
                    p.drawLine(QtCore.QPointF(a, yy), QtCore.QPointF(b, yy))
                    tag = "HOMO" if i == n - 1 else "LUMO" if i == n else ""
                    self.hits.append((QtCore.QRectF(a, yy - 5, b - a, 10), i, e_[i], occ, tag, name))
        d, h = self.d, fm.height()
        ya = y(d["homo"] * HARTREE_EV)
        labels = [("HOMO", d["homo"], ya)]
        if d["lumo"] is not None:
            yb = y(d["lumo"] * HARTREE_EV)
            mid = (ya + yb) / 2
            labels = [("HOMO", d["homo"], max(ya, mid + h)), ("LUMO", d["lumo"], min(yb, mid - h))]
            p.setPen(QtGui.QPen(t["success"], 1.5))
            p.drawLine(QtCore.QPointF(right + 2, ya - 2), QtCore.QPointF(right + 2, yb + 2))
            p.drawText(QtCore.QPointF(right + 8, mid + fm.ascent() / 2 - 1), f"gap {d['gap_ev']:.2f} eV")
        p.setPen(t["text"])
        for tag, v, yy in labels:
            p.drawText(QtCore.QPointF(right + 8, yy + fm.ascent() / 2 - 1), f"{tag} {v * HARTREE_EV:.2f} eV".replace("-", "−"))
        if core:
            p.setPen(t["text_muted"])
            p.drawText(QtCore.QRectF(left, bottom + 4, right - left, h), QtCore.Qt.AlignHCenter,
                       f"{core} deeper (core) level{'s' * (core > 1)} not shown")
        if self.hasFocus():
            p.setPen(QtGui.QPen(t["focus"], 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))

    def mouseMoveEvent(self, e):
        pos = e.position()
        for rect, i, v, occ, tag, spin in self.hits:
            if rect.contains(pos):
                QtWidgets.QToolTip.showText(e.globalPosition().toPoint(),
                                            f"{spin + ' ' if spin else ''}MO {i + 1}{' (' + tag + ')' if tag else ''}: "
                                            f"{v:.5f} Eh = {v * HARTREE_EV:.3f} eV, {'occupied' if occ else 'virtual'}", self)
                return
        QtWidgets.QToolTip.hideText()

    def contextMenuEvent(self, e):
        from nosgui.views import figure_menu
        figure_menu(self, e, "dusk_orbitals")


class ScanPick:
    """The scan's atoms field as the 3D view's picking sees a task (SceneGlue.start_pick)."""
    wf = {"title": "Energy scan", "inputs": [{"structure": True}]}

    def __init__(self, panel):
        self.panel = panel

    @property
    def guide(self):
        """The guided page while it chooses the scan's atoms out of those clicked."""
        return self.panel.guide if self.panel.guided and self.panel.guide.kind != "other" else None

    @property
    def prompt(self):
        """What to click, for the window's message; None: its own words."""
        return self.panel.guide.prompt() if self.panel.guided else None

    def structure(self):
        return str(self.panel.xyz) if self.panel.mol is not None else None

    def picked_atoms(self):
        return self.panel.scan_atoms()[0] or (list(g.clicked) if (g := self.guide) else [])

    def add_picked_atom(self, i, toggle=False):
        if g := self.guide:
            return g.click(i, toggle)
        at = self.picked_atoms()
        self.panel.set_scan_atoms([a for a in at if a != i] if i in at and toggle else [*at, i][-4:] if i not in at else at)

    def show_picking(self, on):
        self.panel.pick_btn.setChecked(on)


class DuskPanel(QtWidgets.QWidget):
    """Guided DUSK calculation: 1 Molecule, 2 Method, 3 Run, 4 Results. jobs() feeds the app's JobQueue."""
    runRequested = QtCore.Signal(list)
    cancelRequested = QtCore.Signal()  # Run pressed while the page's job waits or runs (set_busy)
    busy = False
    waiting = False  # its job has not started yet
    exampleRequested = QtCore.Signal(str)  # the file of the example, "": the page's own
    showRequested = QtCore.Signal(dict)
    nextRequested = QtCore.Signal(str, dict)
    structureChanged = QtCore.Signal(object)  # the molecule (Structure or None) after an .xyz was picked or set
    pickRequested = QtCore.Signal(bool)  # "Pick in 3D" for the atoms of a scan pressed, or let go
    pickedChanged = QtCore.Signal()  # those atoms changed
    potentialsRequested = QtCore.Signal()  # "Set up…" beside the choice of what the search runs on
    previewRequested = QtCore.Signal(object)  # structures (bohr) of the molecule to play one after another
    guided, guide = False, None  # the page is the task "Energy scan" (set_guided)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mol, self.xyz, self.toml, self.extra, self.unsaved = None, None, None, {}, None
        self.started, self.outlog, self.files, self.ran = None, "", [], False
        self.auto_cif = ""  # the CIF of the form factors as set_structure filled it in
        self.cwd = None  # the folder of the run started last: the form may show another molecule by now
        self.scf_text, self.scf_read = "", 0  # NoSpherA2_OCC.log as far as read
        self.loaded = {}  # key -> (its value in the file loaded, what its box made of it)
        self.end_mol, self.end_msg, self.picker = None, "", ScanPick(self)  # the other end of a path, or why it cannot be read
        self.own_search = None  # (its name in the list, the command) of a loaded input file that the user allowed
        scroll = self.scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.body = QtWidgets.QWidget(objectName="duskPanel")
        scroll.setWidget(self.body)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.lay = QtWidgets.QVBoxLayout(self.body)
        self.lay.setSpacing(8)
        self.title = title = QtWidgets.QLabel("Run a quantum-chemical calculation (DUSK)", objectName="workflowTitle", wordWrap=True)
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.4)
        f.setBold(True)
        title.setFont(f)
        self.lay.addWidget(title)
        self.when = _label("Compute a wavefunction for one molecule (Hartree-Fock, DFT, correlated or excited "
                           "states), then use it for maps, form factors or bonding analysis.", "workflowWhen")
        self.lay.addWidget(self.when)
        ex = QtWidgets.QPushButton("Try with example data", objectName="exampleButton")
        ex.setToolTip("Fills in a small bundled molecule (a working copy in your user folder).")
        ex.clicked.connect(lambda: self.exampleRequested.emit(""))
        self.lay.addWidget(ex, 0, QtCore.Qt.AlignLeft)
        self.steps = []
        self._molecule(self._step(1, "Molecule"))
        self._method(self._step(2, "Method"))
        self._run(self._step(3, "Run"))
        self._results(self._step(4, "Results"))
        self.lay.addStretch()
        self._preset(1)
        self._changed()

    # -- layout
    def _step(self, n, title, at=-1):
        """The body of a new step at the end of the page, or at a place in it."""
        head = QtWidgets.QFrame(objectName="stepHeader")
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(0, 0, 0, 0)
        num = QtWidgets.QLabel(str(n), objectName="stepNumber", alignment=QtCore.Qt.AlignCenter)
        h.addWidget(num)
        h.addWidget(QtWidgets.QLabel(title), 1)
        status = QtWidgets.QLabel(objectName="stepStatus")
        h.addWidget(status)
        box = QtWidgets.QWidget(objectName="stepBody")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(30, 0, 0, 6)
        self.lay.insertWidget(at, head)
        self.lay.insertWidget(at + 1 if at >= 0 else -1, box)
        self.steps.append((head, status))
        return v

    def _molecule(self, v):
        self.slot = QtWidgets.QFrame(objectName="inputSlot")
        h = QtWidgets.QHBoxLayout(self.slot)
        h.setContentsMargins(0, 0, 0, 0)
        self.slot_label = _label("No molecule yet: choose an .xyz file, or open any structure in the 3D view.", "slotLabel")
        browse = QtWidgets.QPushButton("Choose .&xyz…", objectName="browseButton")
        browse.clicked.connect(self._browse_xyz)
        h.addWidget(self.slot_label, 1)
        h.addWidget(browse, 0, QtCore.Qt.AlignTop)
        v.addWidget(self.slot)
        row = QtWidgets.QHBoxLayout()
        self.charge = QtWidgets.QSpinBox(minimum=-20, maximum=20, objectName="duskCharge")
        self.mult = QtWidgets.QSpinBox(minimum=1, maximum=11, objectName="duskMultiplicity")
        for text, w, tip in (("C&harge", self.charge, "Total charge of the molecule."),
                             ("&Multiplicity", self.mult, "2S + 1: 1 for a closed shell, 2 for one unpaired electron, 3 for two.")):
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            w.setToolTip(tip)
            w.valueChanged.connect(self._changed)
            row.addWidget(l)
            row.addWidget(w)
            row.addSpacing(12)
        row.addStretch()
        v.addLayout(row)
        self.electrons = _label("", "hintLabel")
        v.addWidget(self.electrons)

    def _method(self, v):
        self.preset_group = QtWidgets.QButtonGroup(self)
        for i, (title, m, b, text) in enumerate(PRESETS):
            card = QtWidgets.QFrame(objectName="card")
            c = QtWidgets.QVBoxLayout(card)
            c.setContentsMargins(0, 0, 0, 0)
            c.setSpacing(2)
            rb = QtWidgets.QRadioButton(title, objectName="presetButton")
            f = rb.font()
            f.setBold(True)
            rb.setFont(f)
            rb.setAccessibleDescription(text)
            self.preset_group.addButton(rb, i)
            c.addWidget(rb)
            note = _label(text, "cardText")
            note.setContentsMargins(22, 0, 0, 0)
            c.addWidget(note)
            v.addWidget(card)
        self.preset_group.idClicked.connect(self._preset)
        own = QtWidgets.QRadioButton("Choose method and basis set yourself", objectName="presetButton")
        self.preset_group.addButton(own, len(PRESETS))
        v.addWidget(own)
        form = _form()
        self.method = Picker([(g, [(m["key"], m["label"]) for m in items]) for g, items in methods()], "duskMethod")
        self.method.setToolTip("Type to search, e.g. 'b3lyp' or 'hybrid'; libxc names such as gga_x_pbe,gga_c_pbe also work.")
        self.basis = Picker([(g, [(n, n) for n in names]) for g, names in basis_sets() if g != AUX], "duskBasis")
        left = [n for g, names in basis_sets(every=True) if g != AUX for n in names if broken(n)]
        self.basis.setToolTip("Type to search, e.g. 'tzvp'. Larger sets are more accurate and slower." + (
            f"\nNot offered, because they stop or give a wrong energy with this NoSpherA2 version: {', '.join(left)}." if left else ""))
        for text, w in (("Me&thod", self.method), ("&Basis set", self.basis)):
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            form.addRow(l, w)
            w.currentTextChanged.connect(self._picked)
        v.addLayout(form)
        self.estimate = _label("", "hintLabel")
        self.spin_note = _label("", "hintLabel")
        v.addWidget(self.estimate)
        v.addWidget(self.spin_note)
        self.sections = {}
        self._task_box(v)
        self._correlated_box(v)
        self._ci_box(v)
        self._td_box(v)
        self._env_box(v)
        adv = _disclosure("&Advanced", "advancedToggle")
        v.addWidget(adv, 0, QtCore.Qt.AlignLeft)
        self.advanced = QtWidgets.QWidget(objectName="advancedBox", visible=False)
        adv.toggled.connect(self.advanced.setVisible)
        a = _form()
        a.setContentsMargins(0, 0, 0, 0)
        self.advanced.setLayout(a)
        fit = [(g, [(n, n) for n in names]) for g, names in basis_sets() if g == AUX]
        self.df = Picker([(None, [("", "none: exact integrals")])] + fit, "duskFitBasis")
        self.df.setToolTip("Auxiliary basis for density fitting (RI): faster for larger molecules, a small fitting error. "
                           "HF, DFT, excited states: the Coulomb part of the SCF, and its exchange unless that goes by COSX (see "
                           "Exchange; def2-universal-jkfit suits the def2 sets). RI-MP2, DF-CCSD, double hybrids: the correlation integrals (a -rifit set); RI-MP2 "
                           "needs one, DF-CCSD makes its own without.")
        self.grid = QtWidgets.QComboBox(objectName="duskGrid")
        self.grid.addItems([g for g, _ in GRIDS])
        self.grid.setCurrentIndex(1)
        self.grid.setToolTip("DFT integration grid. Coarse is fine for a first look; Fine for final numbers of meta-GGAs.")
        self.threads = QtWidgets.QSpinBox(minimum=1, maximum=256, value=max(1, (os.cpu_count() or 2) // 2), objectName="duskThreads")
        for text, w in (("&Fitting basis", self.df), ("DFT &grid", self.grid), ("Thr&eads", self.threads)):
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            a.addRow(l, w)
        self.df_label = a.labelForField(self.df)
        self.grid_label = a.labelForField(self.grid)
        self.df.currentTextChanged.connect(self._changed)
        self.grid.currentIndexChanged.connect(self._changed)
        self.threads.valueChanged.connect(self._changed)
        self.fresh = QtWidgets.QCheckBox("Start from scratch, not from the orbitals of the last run", objectName="duskFreshGuess")
        self.fresh.setToolTip("Hartree-Fock and DFT: a rerun in the same folder starts from the orbitals it wrote last time "
                              "(<name>.owf.fchk), which saves iterations. Tick this if the SCF should start afresh, e.g. "
                              "when it keeps ending in the same wrong state.")
        self.fresh.toggled.connect(self._changed)
        a.addRow(self.fresh)
        self.nosym = QtWidgets.QCheckBox("Do not use the molecule's symmetry", objectName="duskNosym")
        self.nosym.setToolTip("The density of a closed-shell molecule with at least 4 symmetry operations and no transition metal is "
                              "computed with its symmetry, which is faster. That moves atoms by at most 1e-4 bohr and changes "
                              "the energy by about 1e-5 Eh (DFT) to 1e-4 Eh (HF with COSX). Tick this for a run without it.")
        self.nosym.toggled.connect(self._changed)
        a.addRow(self.nosym)
        v.addWidget(self.advanced)
        self.method_problem = _label("", "problemLabel")
        v.addWidget(self.method_problem)

    def _section(self, v, key, title, rows, note=""):
        box = QtWidgets.QGroupBox(title, objectName="methodSection", visible=False)
        f = _form()
        box.setLayout(f)
        if note:
            f.addRow(_label(note))
        for text, w, tip in rows:
            w.setToolTip(tip)
            if isinstance(w, QtWidgets.QCheckBox):
                f.addRow(w)
                w.toggled.connect(self._changed)
            else:
                l = QtWidgets.QLabel(text)
                l.setBuddy(w)
                f.addRow(l, w)
                getattr(w, "currentIndexChanged", getattr(w, "valueChanged", None)).connect(self._changed)
        self.sections[key] = box
        v.addWidget(box)

    def _task_box(self, v):
        self.task = QtWidgets.QComboBox(objectName="duskTask")
        for key, text in TASKS:
            self.task.addItem(text, key)
        self.opt_conv = QtWidgets.QComboBox(objectName="duskOptConvergence")
        for key, text in (("normal", "Normal"), ("tight", "Tight (for frequencies of floppy molecules)"), ("loose", "Loose (a quick pre-optimisation)")):
            self.opt_conv.addItem(text, key)
        self.temp = DecimalSpinBox(decimals=2, minimum=1.0, maximum=5000.0, value=298.15, suffix=" K", objectName="duskFreqTemperature")
        self._section(v, "task", "Geometry and frequencies", [
            ("Calculation", self.task, "Optimise: DUSK moves the atoms to the nearest energy minimum first; the density "
             "and every file are then for that geometry (<name>.opt.xyz). Frequencies: harmonic vibrations at the "
             "geometry, with zero-point energy, enthalpy and free energy; imaginary ones mean it is no minimum."),
            ("Convergence", self.opt_conv, "How close to the minimum the optimisation goes (geomeTRIC's criteria)."),
            ("Temperature", self.temp, "Temperature of the thermochemistry (ideal gas at 1 atm).")],
            "HF and DFT only. Frequencies of a structure that is not optimised with the same method and basis are "
            "not meaningful.")
        self.end = QtWidgets.QLineEdit(objectName="duskEnd", placeholderText="same atoms, same order, .xyz")
        self.starts = QtWidgets.QSpinBox(minimum=1, maximum=20, objectName="duskPathStarts")
        self.barrier = DecimalSpinBox(decimals=1, minimum=1, maximum=1000, value=60, suffix=" kcal/mol", objectName="duskMaxBarrier")
        self.trivial = QtWidgets.QCheckBox("Show trivial ones too", objectName="duskTrivial")
        self.atoms = QtWidgets.QLineEdit(objectName="duskScanAtoms", placeholderText="2, 3 or 4 atoms")
        self.pick_btn = QtWidgets.QPushButton("Pick in 3D", objectName="pickButton", checkable=True)
        self.pick_btn.setAccessibleName("Pick the atoms of the scan in the 3D view")
        self.pick_btn.clicked.connect(self.pickRequested)
        self.scan_from, self.scan_to = (DecimalSpinBox(decimals=3, minimum=-720, maximum=720, objectName=n) for n in ("duskScanFrom", "duskScanTo"))
        self.points = QtWidgets.QSpinBox(minimum=2, maximum=1000, value=11, objectName="duskScanPoints")
        self.relax_row = QtWidgets.QWidget(objectName="duskScanRelax")
        self.relaxed, self.rigid = QtWidgets.QRadioButton("Relaxed (recommended)", checked=True), QtWidgets.QRadioButton("Unrelaxed")
        self.no_rigid = _label(NO_RIGID)
        r = QtWidgets.QVBoxLayout(self.relax_row)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(2)
        for b, text in ((self.relaxed, "At every point all other atoms move to their best places. This is the real barrier."),
                        (self.rigid, "Nothing else moves. Many times faster, but every energy but the start is too high, and so usually the barrier.")):
            b.setAccessibleDescription(text)
            note = _label(text)
            note.setContentsMargins(22, 0, 0, 0)
            r.addWidget(b)
            r.addWidget(note)
        self.no_rigid.setContentsMargins(22, 0, 0, 0)
        r.addWidget(self.no_rigid)
        self.rigid.toggled.connect(self._changed)
        self.end_row, self.atoms_row = self._with_browse(self.end, "XYZ geometry (*.xyz)"), QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(self.atoms_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.atoms, 1)
        h.addWidget(self.pick_btn)
        self.atoms_row.setFocusProxy(self.atoms)
        self.end.textChanged.connect(self._end_changed)
        self.atoms.textChanged.connect(self._atoms_changed)
        self.search_row, self.search, self.search_note = QtWidgets.QWidget(), QtWidgets.QComboBox(objectName="duskSearch"), _label()
        self.search.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.search.currentIndexChanged.connect(self._changed)
        setup = QtWidgets.QPushButton("Set up…", objectName="searchSetup", toolTip="Install a machine-learned potential, or enter one you have")
        setup.clicked.connect(self.potentialsRequested)
        g = QtWidgets.QGridLayout(self.search_row)
        g.setContentsMargins(0, 0, 0, 0)
        g.setColumnStretch(0, 1)
        g.addWidget(self.search, 0, 0)
        g.addWidget(setup, 0, 1)
        g.addWidget(self.search_note, 1, 0, 1, 2)
        self.reaction_rows = {"path": (self.end_row, self.starts, self.search_row), "ts": (self.barrier, self.trivial, self.search_row),
                              "explore": (self.end_row, self.barrier, self.trivial, self.search_row),
                              "scan": (self.atoms_row, self.scan_from, self.scan_to, self.points, self.relax_row)}
        f = self.sections["task"].layout()
        for n, (text, w, on, tip) in enumerate((
                ("Second structure", self.end_row, self.end, "The other end of the path. Which atom goes where is told by their order in the two files. "
                 "Exploring goes without one, too."),
                ("Starting paths", self.starts, self.starts, "More starting paths look for other ways to the same structure; each costs more calculations."),
                ("Highest barrier", self.barrier, self.barrier, "Transition states higher than this above the start are not looked for."),
                (None, self.trivial, self.trivial, "Also rotations of CH3 and the like, and other low exchanges of equivalent atoms."),
                ("Search with", self.search_row, self.search, "What gives the energies and forces while DUSK looks for the path and its transition states. The "
                 "structures found, their energies and frequencies are always computed by DUSK with the method above."),
                ("Atoms", self.atoms_row, self.atoms, "Two atoms: their distance; three: the angle at the middle one; four: the dihedral. Click them in the "
                 "3D view in this order, or type them (C1, N2)."),
                ("From", self.scan_from, self.scan_from, "The first value; the present one is filled in when the atoms are chosen."),
                ("To", self.scan_to, self.scan_to, "The last value."),
                ("Points", self.points, self.points, "How many geometries, with both ends."),
                ("Other atoms", self.relax_row, self.relax_row, "What the rest of the molecule does at each point."))):
            on.setToolTip(tip)
            if text:
                l = QtWidgets.QLabel(text)
                l.setBuddy(on)
                f.insertRow(2 + n, l, w)  # under the note and the choice of the calculation
            else:
                f.insertRow(2 + n, w)
            if w is on and w is not self.relax_row:  # the others are connected above
                getattr(w, "valueChanged", getattr(w, "toggled", None)).connect(self._changed)

    def _correlated_box(self, v):
        self.frozen = QtWidgets.QComboBox(objectName="duskFrozenCore")
        self.frozen.addItem("Chemical core (default)", -1)
        self.frozen.addItem("None: correlate all electrons", 0)
        self.local = QtWidgets.QCheckBox("Local CCSD (larger molecules)", objectName="duskLocal")
        self.lno = QtWidgets.QSpinBox(prefix="1e-", minimum=4, maximum=9, value=6, objectName="duskLnoThreshold")
        self.lno.valueChanged.connect(lambda *_: self.extra.pop("lno_threshold", None))  # the box now decides
        self._section(v, "correlated", "Correlated method", [
            ("Frozen core", self.frozen, "Core orbitals left out of the correlation treatment; NoSpherA2's default is the chemical core."),
            (None, self.local, "CCSD of a closed shell only: pair natural orbitals per localised orbital."),
            ("LNO threshold", self.lno, "Local CCSD: natural orbitals with a smaller occupation are left out. Smaller is "
             "closer to canonical CCSD and slower; 1e-6 is DUSK's default.")],
            "Writes the natural orbitals of the correlated density (<name>.owf.fchk).")

    def _ci_box(self, v):
        self.ci_orb = QtWidgets.QSpinBox(maximum=64, objectName="duskCiOrbitals", specialValueText="not set")
        self.ci_el = QtWidgets.QSpinBox(maximum=128, objectName="duskCiElectrons")
        self.ci_valence = QtWidgets.QCheckBox("Valence orbitals (antibonding partners of the bonds)", checked=True, objectName="duskCiValence")
        self.ci_roots = QtWidgets.QSpinBox(minimum=1, maximum=50, objectName="duskCiRoots")
        self.ci_root = QtWidgets.QSpinBox(maximum=49, objectName="duskCiRoot")
        self.ci_mult = QtWidgets.QComboBox(objectName="duskCiMultiplicity")
        for text, n in (("Singlet", 1), ("Triplet", 3), ("Quintet", 5), ("Lowest states of any spin", 0)):
            self.ci_mult.addItem(text, n)
        self._section(v, "ci", "Configuration interaction", [
            ("Active orbitals", self.ci_orb, "CASCI: orbitals in the active space (around the HOMO-LUMO gap)."),
            ("Active electrons", self.ci_el, "CASCI: electrons in the active space."),
            (None, self.ci_valence, "CASCI: the empty orbitals of the active space are the antibonding ones of the molecule. Without it they are "
             "the lowest Hartree-Fock ones, which are diffuse and describe bonds poorly."),
            ("Spin of the states", self.ci_mult, "The multiplicity of the states solved for; the reference stays the "
             "closed-shell Hartree-Fock. Any spin: the lowest states whatever their spin."),
            ("States", self.ci_roots, "How many states to solve for."),
            ("Density of state", self.ci_root, "0 is the ground state.")],
            "Writes natural orbitals (<name>.molden) and the 2-RDM for bonding analysis.")

    def _td_box(self, v):
        self.td_roots = QtWidgets.QSpinBox(minimum=1, maximum=50, value=3, objectName="duskTdRoots")
        self.td_root = QtWidgets.QSpinBox(maximum=49, objectName="duskTdRoot")
        self.td_triplet = QtWidgets.QCheckBox("Triplet excitations", objectName="duskTdTriplet")
        self.td_relaxed = QtWidgets.QCheckBox("Relaxed density (Z-vector)", objectName="duskTdRelaxed")
        self.td_func = QtWidgets.QComboBox(objectName="duskTdFunctional")
        self.td_func.addItem("Hartree-Fock", "hf")
        for k in functionals():
            self.td_func.addItem(RECOMMENDED.get(k, k.upper()), k)
        self.td_func.setCurrentIndex(self.td_func.findData("pbe0"))  # with Hartree-Fock a TD-DFT is a TDHF or CIS
        self.td_solver = QtWidgets.QComboBox(objectName="duskTdSolver")
        for text, key in (("Automatic", "auto"), ("Dense (small molecules)", "dense"), ("Davidson (larger molecules)", "davidson")):
            self.td_solver.addItem(text, key)
        self._section(v, "td", "Excited states", [
            ("Excited states", self.td_roots, "How many excitations to compute."),
            ("Density of state", self.td_root, "The excitation whose density is written (0 = lowest)."),
            ("Functional", self.td_func, "TDA and TD-DFT only: the functional of the ground state and the kernel. With Hartree-Fock they are "
             "TDHF and CIS."),
            ("Solver", self.td_solver, "Both give the same states. Dense builds the whole response matrix (fast for "
             "small molecules); Davidson finds the lowest states one by one. Automatic: dense up to 200 "
             "occupied-virtual pairs."),
            (None, self.td_triplet, "Triplet instead of singlet excitations."),
            (None, self.td_relaxed, "Orbital-relaxed density; singlets only.")],
            "Writes the excited state's natural orbitals (<name>.molden).")

    def _env_box(self, v):
        self.disp = QtWidgets.QComboBox(objectName="duskDispersion")
        for key, text in DISPERSION:
            self.disp.addItem(text, key)
        self.solvent = QtWidgets.QComboBox(objectName="duskSolvent")
        self.solvent.addItem("None (gas phase)", "")
        for name, eps in SOLVENTS:
            self.solvent.addItem(f"{name} (ε {eps:g})", name)
        self.solvent.addItem("Other: give the dielectric constant", "custom")
        self.eps = DecimalSpinBox(decimals=3, minimum=1.001, maximum=1000.0, value=78.355, objectName="duskEpsilon")
        self.solv_model = QtWidgets.QComboBox(objectName="duskSolventModel")
        for key, text in SOLVENT_MODELS:
            self.solv_model.addItem(text, key)
        self.x2c = QtWidgets.QCheckBox("Scalar-relativistic X2C (all-electron basis sets only)", objectName="duskX2c")
        self.jk = QtWidgets.QComboBox(objectName="duskExchange")
        for key, text in EXCHANGE[:2]:  # _changed adds the others when the library knows them
            self.jk.addItem(text, key)
        self.cosx_grid = QtWidgets.QSpinBox(minimum=0, maximum=5, objectName="duskCosxGrid",
                                            specialValueText="Automatic (1; 2 for optimisation and frequencies)")
        self._section(v, "env", "Environment and corrections", [
            ("Dispersion", self.disp, "Grimme's dispersion correction with the published parameters of the method: for "
             "geometry optimisations and weak interactions (stacking, packing contacts). Reported as its own energy; it "
             "does not change the density."),
            ("Solvent", self.solvent, "Implicit solvent (polarisable continuum): for a molecule or ion that is in solution, "
             "or to mimic a polar surrounding. Changes the density; its reaction-field energy is part of the SCF energy."),
            ("Dielectric constant", self.eps, "ε of the solvent: 1 is vacuum, 78.4 water."),
            ("Solvent model", self.solv_model, "How the continuum is treated; C-PCM is the usual choice, the others differ "
             "little for polar solvents."),
            (None, self.x2c, "Spin-free X2C: relativistic core contraction of heavy atoms with an all-electron basis (no "
             "ECP). Up to Kr in this version; for heavier elements use def2-svp or def2-tzvp without X2C. Frequencies go by finite "
             "differences, which takes longer."),
            ("Exchange", self.jk, "How the SCF makes the exchange of HF and hybrid functionals. Automatic: exact without a "
             "fitting basis (Advanced); with one what NoSpherA2 picks, named in the box: COSX for a density at this geometry "
             "(older versions: fitted), fitted for optimisation, frequencies and TD-DFT.\nCOSX: semi-numerical, the fastest for "
             "large molecules. Fitted (RI): Coulomb and exchange in the fitting basis, faster than COSX below about 100 "
             "atoms. Exact: nothing is fitted, a fitting basis is not used. Total energies of COSX and RI lie 0.1 to 3 mEh apart."),
            ("COSX grid", self.cosx_grid, "Grid of the COSX exchange, 1 (coarse) to 5; an optimisation or frequencies "
             "need 2 or more.")],
            "HF and DFT; solvent and exchange also for excited states, dispersion also for double hybrids, X2C for every method.")

    def _run(self, v):
        self.produce = _label("", "produceLabel")
        v.addWidget(self.produce)
        self.after = QtWidgets.QLabel("<b>Afterwards</b>", objectName="groupHeading")
        v.addWidget(self.after)
        self.do_maps = QtWidgets.QCheckBox("Then compute &density and ESP maps", objectName="followMaps")
        self.res = DecimalSpinBox(decimals=2, minimum=0.02, maximum=1.0, value=0.1, singleStep=0.05, suffix=" Å", objectName="mapsResolution")
        self.res.setToolTip("Grid spacing of the cubes; 0.1 Å is fine for pictures, 0.05 Å for numbers.")
        self.radius = DecimalSpinBox(decimals=1, minimum=1.0, maximum=20.0, value=3.0, singleStep=0.5, suffix=" Å", objectName="mapsRadius")
        self.radius.setToolTip("How far the grid reaches beyond the atoms.")
        self.maps_box = self._follow_box([("Grid spacing", self.res), ("Margin around the molecule", self.radius)])
        self.do_ff = QtWidgets.QCheckBox("Then compute &form factors for refinement", objectName="followFormFactors")
        self.cif = QtWidgets.QLineEdit(objectName="ffCif", placeholderText="crystal structure .cif")
        self.hkl = QtWidgets.QLineEdit(objectName="ffHkl", placeholderText="reflections .hkl, or use d_min")
        self.dmin = DecimalSpinBox(decimals=2, minimum=0.3, maximum=5.0, value=0.8, suffix=" Å", objectName="ffDmin")
        self.dmin.setToolTip("Without an .hkl file: all reflections down to this resolution.")
        self.ff_box = self._follow_box([("CIF", self._with_browse(self.cif, "CIF (*.cif)")),
                                        ("HKL", self._with_browse(self.hkl, "Reflections (*.hkl)")), ("Resolution limit (d_min)", self.dmin)])
        self.do_basins = QtWidgets.QCheckBox("Then run &bonding analysis (QTAIM, ELI-D)", objectName="followBasins")
        for cb, box, tip in ((self.do_maps, self.maps_box, "A second command on the written wavefunction: electron density and electrostatic potential cubes."),
                             (self.do_ff, self.ff_box, "Chained in the same command: a .tscb table for Olex2 from this wavefunction."),
                             (self.do_basins, None, "A further command on the written wavefunction: charges, volumes and bond populations.")):
            cb.setToolTip(tip)
            v.addWidget(cb)
            cb.toggled.connect(self._changed)
            if box:
                v.addWidget(box)
                cb.toggled.connect(box.setVisible)
        for w in (self.res, self.radius, self.dmin):
            w.valueChanged.connect(self._changed)
        for w in (self.cif, self.hkl):
            w.textChanged.connect(self._changed)
        row = QtWidgets.QHBoxLayout()
        self.run_btn = QtWidgets.QPushButton("&Run", objectName="runButton", default=True)
        self.run_btn.setMinimumSize(110, 34)
        self.run_btn.clicked.connect(self._emit_run)
        self.problem = _label("", "problemLabel")
        row.addWidget(self.run_btn, 0, QtCore.Qt.AlignTop)
        row.addWidget(self.problem, 1)
        v.addLayout(row)
        self.now = QtWidgets.QCheckBox("Start &now, beside the running job", objectName="startNow", visible=False)
        self.now.setToolTip("Another job is running. Ticked, this one starts now in its own worker instead of waiting in the queue: fine for small jobs; two large ones at once share the processor and memory.")
        v.addWidget(self.now)
        tools = QtWidgets.QHBoxLayout()
        show = _disclosure("Show &input file", "inputToggle")
        save = QtWidgets.QPushButton("&Save input…", objectName="saveInput")
        load = QtWidgets.QPushButton("&Load input…", objectName="loadInput")
        save.clicked.connect(self._save_dialog)
        load.clicked.connect(self._load_dialog)
        tools.addWidget(show)
        tools.addStretch()
        tools.addWidget(save)
        tools.addWidget(load)
        v.addLayout(tools)
        self.input_text = QtWidgets.QPlainTextEdit(objectName="commandPreview", readOnly=True, visible=False)
        self.input_text.setAccessibleName("Input file and command lines")
        self.input_text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.input_text.setFixedHeight(self.input_text.fontMetrics().lineSpacing() * 14 + 12)
        self.input_text.setTabChangesFocus(True)
        self.input_text.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        show.toggled.connect(self.input_text.setVisible)
        v.addWidget(self.input_text)

    def _follow_box(self, rows):
        box = QtWidgets.QWidget(objectName="followBox", visible=False)
        f = _form()
        f.setContentsMargins(24, 0, 0, 0)
        box.setLayout(f)
        for text, w in rows:
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            f.addRow(l, w)
        return box

    def _with_browse(self, edit, filt):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        b = QtWidgets.QPushButton("…", objectName="browseButton")
        b.setAccessibleName(f"Choose {filt.split(' ')[0]} file")
        b.setFixedWidth(44)
        b.clicked.connect(lambda: (p := QtWidgets.QFileDialog.getOpenFileName(self, "Choose file", start_in(self), filt)[0]) and edit.setText(p))
        h.addWidget(edit, 1)
        h.addWidget(b)
        w.setFocusProxy(edit)
        return w

    def _results(self, v):
        from nosgui.views import Plot
        self.banner = _label("After the run, its energies, convergence and orbitals appear here.", "banner")
        self.banner.setProperty("kind", "info")
        v.addWidget(self.banner)
        self.details, page = QtWidgets.QWidget(), v
        page.addWidget(self.details)
        v = QtWidgets.QVBoxLayout(self.details)
        v.setContentsMargins(0, 0, 0, 0)
        self.plot = ConvergencePlot()
        self.plot.hide()
        v.addWidget(self.plot)
        units = QtWidgets.QHBoxLayout()
        units.addWidget(QtWidgets.QLabel("<b>Energies</b>", objectName="groupHeading"))
        units.addStretch()
        self.unit = QtWidgets.QComboBox(objectName="energyUnit")
        self.unit.addItems([u for u, _, _ in UNITS])
        self.unit.setAccessibleName("Energy unit")
        self.unit.currentIndexChanged.connect(self._fill_tables)
        units.addWidget(self.unit)
        v.addLayout(units)
        self.run_options = _label("", "runOptions")
        v.addWidget(self.run_options)
        self.table = _table("energyTable", 2)
        v.addWidget(self.table)
        self.occupations = _label("")
        v.addWidget(self.occupations)
        self.states = _table("statesTable", 3)
        v.addWidget(self.states)
        self.opt_plot = Plot("Optimisation step", "Energy / Eh")
        self.opt_plot.setMinimumHeight(150)
        self.opt_plot.setAccessibleName("Energy at each step of the geometry optimisation")
        self.opt_plot.hide()
        v.addWidget(self.opt_plot)
        self.freqs = _table("frequencyTable", 3)
        v.addWidget(self.freqs)
        self.spectrum = Plot("Excitation energy / eV", "Oscillator strength f")
        self.spectrum.setMinimumHeight(170)
        self.spectrum.setAccessibleName("Stick spectrum of the excitations")
        v.addWidget(self.spectrum)
        self.levels_title = QtWidgets.QLabel("<b>Orbital energies</b>", objectName="groupHeading", visible=False)
        v.addWidget(self.levels_title)
        self.levels = LevelDiagram()
        self.levels.hide()
        v.addWidget(self.levels)
        self.gap = _label("")
        v.addWidget(self.gap)
        self.files_box = QtWidgets.QVBoxLayout()
        page.addLayout(self.files_box)
        self.parsed = parse_scf_log("")
        self._fill_tables()

    # -- reactions: paths, transition states, scans
    def set_guided(self, on):
        """The page as the task "Energy scan" (scan_panel.py), or as itself."""
        if on == self.guided:
            return
        if self.guide is None:
            from nosgui.scan_panel import ScanGuide
            self.guide = ScanGuide(self)
        self.guided = on
        self.guide.turn(on)

    def _offer_tasks(self):
        """They stand in the list only while the library in use knows them."""
        with QtCore.QSignalBlocker(self.task):
            for key, (text, _) in REACTIONS.items():
                i = self.task.findData(key)
                if can_run(key) and i < 0:
                    self.task.addItem(text, key)
                elif not can_run(key) and i >= 0:
                    if i == self.task.currentIndex():
                        self.task.setCurrentIndex(0)
                    self.task.removeItem(i)

    def _offer_search(self):
        """DUSK itself, the installations known, and the program of a loaded file; why there is no choice."""
        s, now = self.settings(), self.search.currentData()
        reads = library_reads("path_external")
        more = [(e["name"], external.command(e)) for e in external.entries()] + ([self.own_search] if self.own_search else []) if reads else []
        items = [("DUSK", ""), *more]
        with QtCore.QSignalBlocker(self.search):
            if items != [(self.search.itemText(i), self.search.itemData(i)) for i in range(self.search.count())]:
                self.search.clear()
                for text, c in items:
                    self.search.addItem(text, c)
                self.search.setCurrentIndex(max(self.search.findData(now), 0))
        self.search.setEnabled(len(items) > 1)
        self.search_note.setText(
            "This NoSpherA2 library can search only with DUSK itself: a machine-learned potential needs a newer build." if not reads else
            "No machine-learned potential is set up yet: Set up… installs one or takes one you have." if len(items) == 1 else
            f"Every structure of the search is computed with {method_name(s['method'])}." if not self.search.currentData() else
            f"{self.search.currentText()} gives the energies and forces of the search; DUSK computes the result with {method_name(s['method'])}."
            + (" Check it with a search by DUSK: such models can be far off for ions and radicals." if s["charge"] or s["multiplicity"] != 1 else ""))

    def end_path(self):
        """The file of the second structure; a bare name is one beside the molecule."""
        name = self.end.text().strip()
        return (self.xyz.parent if self.xyz else Path()) / name if name else None

    def _end_changed(self, *_):
        path, self.end_mol, self.end_msg = self.end_path(), None, ""
        if path:
            try:
                self.end_mol = load_structure(path)
            except FileNotFoundError:
                self.end_msg = f"The second structure {path.name} is not there."
            except (OSError, ValueError) as e:
                self.end_msg = f"The second structure cannot be read: {e}"
        self._changed()

    def scan_atoms(self):
        """(0-based atoms of the scan, the words in its field that are no atom)."""
        from nosgui.workflow import parse_atoms
        return parse_atoms(self.atoms.text(), self.mol.labels if self.mol is not None else ())

    def set_scan_atoms(self, atoms):
        from nosgui.workflow import atoms_text
        self.atoms.setText(atoms_text(atoms, self.mol.labels if self.mol is not None else ()))

    def _atoms_changed(self, *_):
        """The scan starts at the present value of what the atoms make."""
        at, _ = self.scan_atoms()
        for w in (self.scan_from, self.scan_to):
            w.setSuffix(" Å" if len(at) < 3 else "°")
            w.setDecimals(3 if len(at) < 3 else 2)
        if self.mol is not None and 2 <= len(at) <= 4 and max(at) < len(self.mol.z):
            from nosgui.scene_tools import geometry
            now = round(geometry(self.mol.xyz[at]), 3 if len(at) == 2 else 1)
            self.scan_from.setValue(now)
            self.scan_to.setValue(now + {2: 1.0, 3: 30.0 if now < 140 else -30.0, 4: 180.0}[len(at)])
        self.pickedChanged.emit()
        self._changed()

    def _kept(self, key, box):
        """The number in a box, or the loaded file's while the box shows it untouched: a box rounds."""
        file, shown = self.loaded.get(key, (None, None))
        return box.value() if file is None or box.value() != shown else file

    def _reaction_settings(self, task):
        s = {}
        if (end := self.end_path()) and takes(task, "xyz_end"):
            s["xyz_end"] = self._ref(end)
        if task == "path":
            s["path_explore"] = self._kept("path_explore", self.starts)
        if takes(task, "ts_max_barrier"):
            s["ts_max_barrier"] = self._kept("ts_max_barrier", self.barrier)
            if self.trivial.isChecked() or "ts_trivial" in self.extra:
                s["ts_trivial"] = self.trivial.isChecked()
        if task == "scan":  # DUSK counts atoms from 1
            at = self.scan_atoms()[0]
            if self.rigid.isChecked() and self.mol is not None and len(at) > 1:
                at = scan.rigid_order(self.mol, at) or at
            s.update(scan_atoms=",".join(str(i + 1) for i in at), scan_from=self._kept("scan_from", self.scan_from),
                     scan_to=self._kept("scan_to", self.scan_to), scan_points=self._kept("scan_points", self.points))
            if self.rigid.isChecked():
                s["scan_relax"] = False
        if takes(task, "path_start") and self.extra.get("path_start"):
            s["path_start"] = self._ref(Path(self.extra["path_start"]))
        if takes(task, "path_external") and (c := self.search.currentData()) and library_reads("path_external"):
            s["path_external"] = c
        # path_explore has a box for a path only; searches uphill keep the file's
        return {**{x: v for x, v in self.extra.items() if takes(task, x) and (x not in MANAGED or x == "path_explore")}, **s}

    def _reaction_problems(self, task):
        out = [self.end_msg] if self.end_msg and takes(task, "xyz_end") else []
        if self.mol is not None and self.end_mol is not None and takes(task, "xyz_end") and (msg := reaction.end_problem(self.mol, self.end_mol)):
            out.append(msg)
        if task == "scan" and (bad := self.scan_atoms()[1]):
            out.append(f"“{bad[0]}” is not an atom of this structure.")
        elif task == "scan" and self.rigid.isChecked() and self.mol is not None and len(at := self.scan_atoms()[0]) > 1 and not scan.rigid_order(self.mol, at):
            out.append(NOT_RIGID)
        if takes(task, "path_external"):
            out += [x for e in external.entries() if external.command(e) == self.search.currentData() and (x := external.problem(e))]
        return out

    def _reaction_text(self, s, name):
        """What the run will do, for step 3."""
        task, stem, start = s["task"], self.toml_path().stem, self.xyz.name
        if task == "scan":
            how = ("computes one energy of {} with {} at each of {} values of the scanned coordinate, nothing else changed"
                   if s.get("scan_relax") is False else "optimises {} with {} at {} values of the scanned coordinate, everything else free to follow")
            return (f"DUSK {how.format(start, name, s['scan_points'])}: energies and "
                    f"structures in {stem}.scan.json. {stem}.owf.fchk is the wavefunction of the last point.")
        end = Path(s["xyz_end"]).name if s.get("xyz_end") else None
        if task == "path":
            what = f"the way from {start} to {end or 'a second structure'}: the minima and transition states between them, the barrier, and the path"
        else:
            what = f"transition states up to {s['ts_max_barrier']:g} kcal/mol above {start}, each with its barrier and product" + (
                f", and the ways to {end}" if end else "")
        if "path_external" in s:
            look = (f"DUSK looks for {what} ({stem}.path.json). The search runs on {self.search.currentText()}; the minima, transition states, barriers and "
                    f"frequencies of the result are computed with {name}. ")
        else:
            look = f"DUSK looks with {name} for {what} ({stem}.path.json). "
        return (look + "Not everything there is, only what the search meets. "
                + (f"Frequencies give the free energies at {s.get('freq_temperature', 298.15):g} K. " if s.get("path_frequencies", True) else "")
                + f"{stem}.owf.fchk is the wavefunction of " + (f"the highest transition state on the best route, or of {start} optimised when there is no barrier."
                                                                if task == "path" or end else "the lowest transition state found."))

    # -- state
    def settings(self) -> dict:
        """The TOML values the form gives, other keys DUSK reads from a loaded file kept."""
        m, b = self.method.key(), self.basis.key()
        k = kind(m)
        s = {"threads": self.threads.value(), **{x: y for x, y in self.extra.items() if x not in MANAGED and x not in OPT_FREQ and x not in REACTION_KEYS}}
        s.update({"input": self._xyz_ref(), "method": m, "basis": b, "charge": self.charge.value(),
                  "multiplicity": self.mult.value(), "spherical": True})
        if k not in ("ci", "td"):  # CI and TD write their .molden anyway
            s["output"] = "fchk"
        task = self.task.currentData()
        if k in ("hf", "dft") and task != "energy" and can_run(task):
            s["task"] = task
            if task in REACTIONS:
                s.update(self._reaction_settings(task))
            if ("opt" in task or task in REACTIONS) and s.get("scan_relax", True) and self.opt_conv.currentData() != "normal":
                s["opt_convergence"] = self.opt_conv.currentData()
            if ("freq" in task or takes(task, "freq_temperature")) and (t := self._kept("freq_temperature", self.temp)) != 298.15:
                s["freq_temperature"] = t
            s.update({x: self.extra[x] for x, used in (("opt_max_steps", "opt"), ("freq_method", "freq")) if x in self.extra and used in task})
        if self.df.key() and fit_used(m):
            s["df-basis"] = self.df.key()
        if k in ("dft", "td"):
            s.update(GRIDS[self.grid.currentIndex()][1])
        if k in ("hf", "dft") and self.fresh.isChecked() and s.get("task", "freq") == "freq":  # an optimisation starts fresh anyway
            s["guess"] = "sad"
        if k == "correlated":
            s["ccsd_frozen_core"] = self.frozen.currentData()
            if self.local.isChecked() and m == "ccsd":  # not df-ccsd: canonical only
                s["ccsd_local"] = True
                s.setdefault("lno_threshold", 10.0 ** -self.lno.value())  # a loaded value the box cannot show stays
        if k == "ci":
            if m == "casci" and self.ci_orb.value():
                s.update(ci_active_orbitals=self.ci_orb.value(), ci_active_electrons=self.ci_el.value())
                if self.ci_valence.isChecked() and library_reads("ci_virtuals"):
                    s["ci_virtuals"] = "valence"
            s.update(ci_roots=self.ci_roots.value(), ci_root=self.ci_root.value(), ci_multiplicity=self.ci_mult.currentData())
        if k == "td":
            s.update(td_roots=self.td_roots.value(), td_root=self.td_root.value())
            if self.td_solver.currentData() != "auto":
                s["td_solver"] = self.td_solver.currentData()
            if bare(m) in ("tda", "tddft"):
                s["td_functional"] = self.td_func.currentData()
            if self.td_triplet.isChecked():
                s["td_triplet"] = True
            if self.td_relaxed.isChecked():
                s["td_relaxed"] = True
        env = env_options(m)
        if "dispersion" in env and self.disp.currentData() != "none":
            s["dispersion"] = self.disp.currentData()
        if "solvent" in env and (sv := self.solvent.currentData()):
            s["solvent"] = f"{self.eps.value():g}" if sv == "custom" else sv
            if self.solv_model.currentData() != "cpcm":
                s["solvent_model"] = self.solv_model.currentData()
        if "relativistic" in env and self.x2c.isChecked():
            s["relativistic"] = "x2c"
        if "jk" in env and self.jk.currentData() != "auto":
            s["jk"] = self.jk.currentData()
        if self.cosx_grid.value() and "cosx_grid" in env and exchange(s) == "cosx":
            s["cosx_grid"] = self.cosx_grid.value()
        if self.nosym.isChecked() and library_reads("nosym"):
            s["nosym"] = True
        return s

    def _xyz_ref(self):
        return "" if self.xyz is None else self._ref(self.xyz)

    def _ref(self, path):
        """A file as the input names it: by its name alone when it lies beside the input."""
        home = self.toml or self.xyz
        return path.name if home is None or path.parent == home.parent else path.as_posix()

    def toml_path(self):
        if self.toml is not None:
            return self.toml
        return self.xyz.with_suffix(".toml") if self.xyz else None

    def wavefunction(self):
        if self.xyz is None:
            return None
        return wavefunction_path(self.settings(), self.toml_path())

    def problems(self) -> list[str]:
        out = validate(s := self.settings(), self.mol) + self._reaction_problems(s.get("task"))
        if self.guided:
            out = self.guide.problems(out)
        if self.do_ff.isChecked() and "opt" in self.settings().get("task", ""):
            out.append("Form factors need the crystal's geometry, and the optimisation moves the atoms away from the CIF's "
                       "positions: untick one of the two.")
        if self.do_ff.isChecked():
            if not self.cif.text().strip():
                out.append("Form factors need the crystal structure (.cif).")
            elif not Path(self.cif.text().strip()).is_file():
                out.append(f"The CIF {self.cif.text().strip()} does not exist.")
            if self.hkl.text().strip() and not Path(self.hkl.text().strip()).is_file():
                out.append(f"The reflection file {self.hkl.text().strip()} does not exist.")
        if not out and (msg := letters_problem([a for j in self.jobs(write=False) for a in j["argv"]])):  # not the folder: the names are relative to it
            out.append(msg)
        return out

    def jobs(self, write=True) -> list[dict]:
        """[{"title", "argv", "cwd"}] in order, the follow-ups with "needs": the wavefunction the first one writes;
        writes the input file the first one reads (unless write is False). The first one's "toml" is that file's text,
        "method" its method, "kept" the copy of a file of the user's own that it replaced."""
        s, toml = self.settings(), self.toml_path()
        cwd, stem = toml.parent, self.xyz.stem
        text, kept = f"{source.MARK}\n{format_input(s)}", None
        if write:
            if self.unsaved is not None:
                self._write_xyz()
            if not (toml.is_file() and toml.read_text(encoding="utf-8", errors="replace") == format_input(s)):
                kept = source.keep_own(toml)  # else one kept with Save input…: it stays unmarked, so a later run copies it
                toml.write_text(text, encoding="utf-8")
        tag = f"{method_name(s['method'], s.get('td_functional'))}/{s['basis']}"
        rel = lambda p: Path(p).name if Path(p).parent.resolve() == cwd.resolve() else str(p)
        argv = ["-occ", toml.name]
        if self.do_ff.isChecked():
            argv += ["-cif", rel(self.cif.text().strip())]
            argv += ["-hkl", rel(self.hkl.text().strip())] if self.hkl.text().strip() else ["-dmin", f"{self.dmin.value():g}"]
            if s["charge"] or s["multiplicity"] != 1:
                argv += ["-charge", str(s["charge"]), "-mult", str(s["multiplicity"])]
        out = [{"title": f"DUSK {tag}: {self.xyz.name}", "argv": argv + ["-out", f"{stem}_dusk.log"], "cwd": cwd,
                "toml": text, "method": s["method"], "kept": kept}]
        wfn = self.wavefunction()
        if wfn is not None and self.do_maps.isChecked():
            out.append({"title": f"Density and ESP maps: {wfn.name}", "cwd": cwd, "needs": wfn,
                        "argv": ["-wfn", rel(wfn), "-rho", "-esp", "-resolution", f"{self.res.value():g}",
                                 "-radius", f"{self.radius.value():g}", "-out", f"{stem}_maps.log"]})
        if wfn is not None and self.do_basins.isChecked():
            out.append({"title": f"Bonding analysis: {wfn.name}", "cwd": cwd, "needs": wfn,
                        "argv": ["-eli_analysis", rel(wfn), "-acc", "2", "-out", f"{stem}_basins.log"]})
        return out

    def set_structure(self, s, note="", whole=True, folder=None, fresh=False):
        """Use a structure the app shows (`note`: what it is, for the panel): a whole .xyz is taken as it is; anything
        else (part of it, a crystal's molecule) becomes <stem>_dusk.xyz next to its source (or in `folder`), written
        when the jobs are. fresh: another molecule's file of that name, and so its results, stay (free_xyz)."""
        src = Path(s.source)
        if src.suffix.lower() == ".xyz" and folder is None and whole:
            return self.set_xyz(src, s, note)
        path = Path(folder or src.parent) / f"{src.stem}_dusk.xyz"
        self.set_xyz(free_xyz(path, xyz_text(s)) if fresh else path, s, note)
        self.unsaved = s
        from nosgui.checks import file_doubt
        if src.suffix.lower() == ".cif" and not self.cif.text().strip() and not file_doubt(src):
            self.auto_cif = str(src)
            self.cif.setText(self.auto_cif)

    def _write_xyz(self):
        s, self.unsaved = self.unsaved, None
        write_xyz(s, self.xyz)

    def set_xyz(self, path, structure=None, note=""):
        """path None: a loaded input file that names no molecule."""
        old, was = self.xyz, self.mol
        self.xyz, self.toml, self.unsaved = path and Path(path), None, None
        try:
            self.mol = structure or (load_structure(path) if path else None)
            msg = None if path else "The input file names no molecule: choose one."
        except FileNotFoundError:
            self.mol, msg = None, f"{self.xyz.name} is not there: choose the molecule."
        except OSError as e:
            self.mol, msg = None, f"{self.xyz.name} cannot be read: {e.strerror or e}."
        except ValueError as e:
            self.mol, msg = None, str(e)
        if old is not None and self.xyz != old:
            if self.cif.text() == self.auto_cif:  # it was the CIF of the molecule before
                self.cif.clear()
        # not the same molecule moved (<name>.opt.xyz); the ions of one crystal share a path; without a molecule before, the
        # charge is the one set by hand or by the loaded input whose molecule was not there
        if was is not None and (self.mol is None or sorted(was.z) != sorted(self.mol.z)):
            self.charge.setValue(0)
            self.mult.setValue(1)
        n = len(self.mol.z) if self.mol is not None else 0
        crystal = self.mol is not None and self.mol.cell is not None
        self.slot_label.setText(msg or (f"{self.xyz.name} · {note}" if note else f"{self.xyz.name} · {n} atoms") + (" (atoms as in the crystal file: complete the molecule first)" if crystal else ""))
        self.slot_label.setToolTip(str(self.xyz or ""))
        self._end_changed()  # a bare name is now another file
        self.structureChanged.emit(self.mol)

    def structure(self):
        """The molecule the calculation is for, or None."""
        return self.mol

    def load_input(self, path):
        """Fills the panel from a TOML file; keys DUSK does not read are left out, and the banner names them."""
        s = read_input(path)
        path = Path(path)
        dropped = sorted(set(s) - toml_keys())
        self.extra = {k: v for k, v in s.items() if k not in dropped}
        if s.get("path_start"):
            self.extra["path_start"] = str((path.parent / s["path_start"]).absolute())
        self.set_xyz(path.parent / s["input"] if s.get("input") else None)  # an absolute one stays as it is
        self.toml = path
        w = [self.charge, self.mult, self.method, self.basis, self.df, self.grid, self.threads]
        for x in w:
            x.blockSignals(True)
        self.charge.setValue(int(s.get("charge", 0)))
        self.mult.setValue(int(s.get("multiplicity", 1)))
        self.method.set_key(str(s.get("method", "hf")).lower())
        self.basis.set_key(str(s.get("basis", "def2-svp")).lower())
        self.df.set_key(s.get("df-basis", ""))
        self.threads.setValue(int(s.get("threads", self.threads.value())))
        grid = {k: s[k] for k in GRID_KEYS if k in s}
        level = next((i for i, (_, g) in enumerate(GRIDS) if g == grid), None)
        if level is not None:
            self.grid.setCurrentIndex(level)
            for k in grid:
                self.extra.pop(k)
        for x in w:
            x.blockSignals(False)
        if self.frozen.findData(n := int(s.get("ccsd_frozen_core", -1))) < 0:
            self.frozen.addItem(f"{n} orbital{'s' * (n != 1)}", n)
        self.frozen.setCurrentIndex(self.frozen.findData(n))
        self.local.setChecked(bool(s.get("ccsd_local")))
        self.ci_valence.setChecked(str(s.get("ci_virtuals", "" if s.get("ci_active_orbitals") else "valence")).lower() == "valence")
        for key, wd, default in (("ci_active_orbitals", self.ci_orb, 0), ("ci_active_electrons", self.ci_el, 0), ("ci_roots", self.ci_roots, 1),
                                 ("ci_root", self.ci_root, 0), ("td_roots", self.td_roots, 5), ("td_root", self.td_root, 0)):
            wd.setValue(int(s.get(key, default)))  # what DUSK takes for a key the file lacks
        self.task.setCurrentIndex(max(self.task.findData(str(s.get("task", "energy")).lower()), 0))
        self.end.setText(str((path.parent / s["xyz_end"]).absolute()) if s.get("xyz_end") else "")
        self.trivial.setChecked(bool(s.get("ts_trivial")))
        self.atoms.setText(str(s.get("scan_atoms", "")))
        (self.rigid if s.get("scan_relax") is False else self.relaxed).setChecked(True)
        self.opt_conv.setCurrentIndex(max(self.opt_conv.findData(str(s.get("opt_convergence", "normal")).lower()), 0))
        self.loaded = {}
        for k, w, default in (("path_explore", self.starts, 1), ("ts_max_barrier", self.barrier, 60), ("scan_from", self.scan_from, 0), ("scan_to", self.scan_to, 0),
                              ("scan_points", self.points, 11), ("freq_temperature", self.temp, 298.15)):  # after the atoms, which fill in the present value
            v = type(w.value())(s.get(k, default))
            w.setRange(min(w.minimum(), v), max(w.maximum(), v))  # the box shows what will run
            w.setValue(v)
            if k in s:
                self.loaded[k] = s[k], w.value()
        self.td_triplet.setChecked(bool(s.get("td_triplet")))
        self.td_relaxed.setChecked(bool(s.get("td_relaxed")))
        sv = s.get("solvent") or ""
        if (eps := _epsilon(sv)) is not None:
            self.eps.setValue(eps)
            sv = "custom"
        for combo, value in ((self.ci_mult, int(s.get("ci_multiplicity", 1))), (self.td_solver, str(s.get("td_solver", "auto")).lower()),
                             (self.td_func, str(s.get("td_functional", "hf")).lower()),
                             (self.disp, str(s.get("dispersion", "none")).lower()), (self.solvent, str(sv)),
                             (self.solv_model, str(s.get("solvent_model", "cpcm")).lower()), (self.jk, str(s.get("jk", "auto")).lower())):
            if combo.findData(value) < 0:  # shown as it is; validate names what DUSK would refuse
                combo.addItem(dict(EXCHANGE).get(value, str(value)), value)
            combo.setCurrentIndex(combo.findData(value))
        self.fresh.setChecked(str(s.get("guess", "auto")).lower() == "sad")
        self.x2c.setChecked(str(s.get("relativistic", "none")).lower() == "x2c")
        self.nosym.setChecked(str(s.get("nosym", False)).lower() == "true")
        self.cosx_grid.setValue(int(s.get("cosx_grid", 0)))
        lno = s.get("lno_threshold")
        e = round(-math.log10(lno)) if isinstance(lno, (int, float)) and lno > 0 else None
        self.lno.blockSignals(True)
        self.lno.setValue(e if e is not None and 4 <= e <= 9 and 10.0 ** -e == lno else 6)
        self.lno.blockSignals(False)
        if 10.0 ** -self.lno.value() == lno:  # else the file's value stays and goes out as it was
            self.extra.pop("lno_threshold", None)
        self.preset_group.button(len(PRESETS)).setChecked(True)
        self._changed()
        task = str(s.get("task", "energy")).lower()
        search, no_search = str(s.get("path_external") or ""), []
        self.own_search = None
        if search and takes(task, "path_external") and can_run(task) and kind(s.get("method", "hf")) in ("hf", "dft"):
            from nosgui import external_view
            if not library_reads("path_external"):
                no_search = ["path_external, because this NoSpherA2 library does not read it: DUSK searches by itself"]
            elif e := external.entry_of(search):
                search = external.command(e)
            elif external.trusted(search, path.parent) or external_view.confirm(self, path.name, search, "Keep it", "Leave it out"):
                external.trust(search, path.parent)
                self.own_search = f"The program of {path.name}", search
            else:
                no_search = ["the program it names for the search (path_external): DUSK searches by itself"]
        self._offer_search()
        self.search.setCurrentIndex(max(self.search.findData(search), 0))
        lost = [] if task == "energy" else \
            [f"task = {task}, because this NoSpherA2 library cannot " + ("run it" if task in REACTIONS else "optimise geometries or compute frequencies")] \
            if not can_run(task) else [f"task = {task} (HF and DFT only)"] if kind(s.get("method", "hf")) not in ("hf", "dft") else \
            [f"task = {task}, for which this panel has no settings"] if self.task.findData(task) < 0 else []
        lost += no_search
        now = self.settings()
        runs = now.get("task", "energy")
        if idle := sorted(x for x in s if not takes(runs, x) and (x in REACTION_KEYS or runs in REACTIONS and x in OPT_FREQ[2:])
                          and str(s[x]).lower() != "auto"):
            lost.append(f"{', '.join(idle)}, because task = {runs} does not use {'it' if len(idle) == 1 else 'them'}")
        lost += [f"{x} = {s[x]}, because " + (f"{method_name(s.get('method', 'hf'))} does not take it" if library_reads(x)
                                              else "this NoSpherA2 library does not read it")
                 for x in (*ENV, "nosym") if x in s and x not in now and str(s[x]).lower() != ENV_DEFAULT.get(x)
                 and not (x == "jk" and str(s[x]).lower() == "exact" == exchange(now))]  # the run is exact without the key too
        if dropped or lost:
            self._banner("warning", f"Left out of {path.name}: " + "; ".join(
                ([f"{', '.join(dropped)}, because DUSK does not read {'it' if len(dropped) == 1 else 'them'}"] if dropped else []) +
                lost) + ".")

    def save_input(self, path):
        s = self.settings()
        if self.xyz is not None and self.unsaved is not None:
            self._write_xyz()
        for key, p in (("input", self.xyz), ("xyz_end", self.end_path()), ("path_start", self.extra.get("path_start"))):
            if p and s.get(key):  # the file must find its structures from where it is saved
                here = Path(path).resolve().parent == Path(p).resolve().parent
                s[key] = Path(p).name if here else Path(p).resolve().as_posix()
        write_input(path, s)

    # -- results
    def update_from_log(self, text=""):
        """While a run goes: `text` is new -out log output; the iterations come from NoSpherA2_OCC.log beside the job."""
        self.outlog += text
        if self.started and (f := self.cwd / SCF_LOG).is_file() and f.stat().st_mtime >= self.started - 1:
            with open(f, "rb") as h:
                if h.seek(0, 2) < self.scf_read:  # rewritten by a new run
                    self.scf_text, self.scf_read = "", 0
                h.seek(self.scf_read)
                data = h.read()
            self.scf_read += len(data)
            self.scf_text += data.decode(errors="replace").replace("\r\n", "\n")
        r = self.parsed = parse_scf_log(self.scf_text + "\n" + self.outlog)
        self.plot.set_data(r["iterations"], r["converged"])
        self.plot.show()
        if r["iterations"] and not r["error"]:  # those of a search follow it: the SCF of its wavefunction
            n, e = r["iterations"][-1][:2]
            self._banner("info", f"Iteration {n}: E = {e:.8f} Eh" + (" · converged" if r["converged"] else ""))
        elif r["search"] and not r["error"]:
            self._banner("info", f"Running… {reaction.renumbered(r['search'])}")
        self._fill_tables()

    def show_results(self, job: dict):
        """A finished job record of the Runner/JobQueue: the DUSK job fills energies, plot and orbitals; every job adds its files.
        All of it comes from the job ("method": the one it ran), never from the form, which may have moved on."""
        argv, failed = job.get("argv", []), bool(job.get("code") or job.get("crashed"))
        if argv[:1] == ["-occ"]:
            self.waiting = False  # it ran, maybe while another folder was shown: set_busy must not call it cancelled
            cwd, self.files = Path(job["cwd"]), []  # "What next?" offers this job's wavefunction, not an earlier one's
            try:
                out = Path(job["log"]).read_text(errors="replace") if job.get("log") else self.outlog
            except OSError:
                out = self.outlog
            scf = (cwd / SCF_LOG).read_text(errors="replace") if (cwd / SCF_LOG).is_file() else ""
            now = scf if scf and (cwd / SCF_LOG).stat().st_mtime >= (job.get("started") or 0) - 1 else ""  # not an earlier run's
            found, doubt = self._found(job)
            r = self.parsed = parse_scf_log(scf + "\n" + out)
            self.plot.set_data(r["iterations"], r["converged"])
            self._fill_tables()
            if job.get("status") == "cancelled":
                self._banner("info", "Cancelled.")
            elif found:
                if failed and not found.startswith("Not connected"):  # that one says why itself
                    found = f"The calculation failed: {(r['error'] or job.get('error') or 'see the log').rstrip('.')}. {found}"
                self._banner("warning" if failed or doubt else "success", (f"{job['title']} · " if job.get("title") else "") + found
                             + (f" · {job['ended'] - job['started']:.1f} s" if job.get("ended") and job.get("started") else ""))
            elif failed:
                self._banner("error", "The calculation failed: " + (r["error"] or job.get("error") or "see the log."))
            else:
                tot = f"E = {r['total']:.8f} Eh" if r["total"] is not None else "no SCF energy in the log"
                for x, e in [*r["correlation"].items()][:1]:  # a correlated method's own total: DUSK writes it before the parts
                    tot = f"E({x}) = {e:.8f} Eh"
                imag = sum(f < 0 for _, f, _ in r["frequencies"])
                self._banner("warning" if imag else "success", (f"{job['title']} · " if job.get("title") else "") + (f"Geometry {r['opt_message']}. " if r["opt_message"] else "")
                             + f"SCF converged in {len(r['iterations'])} iterations, {tot}"
                             + (f" · {imag} imaginary frequenc{'y' if imag == 1 else 'ies'}: not a minimum" if imag else "")
                             + (f" · {job['ended'] - job['started']:.1f} s" if job.get("ended") and job.get("started") else ""))
            if job.get("status") != "cancelled" and (m := re.search(r"external forces: (.+)", now + "\n" + out)):  # DUSK goes on as after an SCF without solution
                self._banner("error" if failed and not found else "warning", f"{self.banner.text()}\nThe program that gives the forces of the search failed "
                             f"(“{m[1].strip()}”), so the search may have missed something. Repeat it, or search with DUSK.")
            wfn = next((o["path"] for o in job.get("outputs", []) if Path(o["path"]).name == f"{Path(argv[1]).stem}.owf.fchk"), None)
            d = None
            if job.get("method") and kind(job["method"]) in ("hf", "dft") and wfn is not None and not failed:
                try:
                    d = orbital_energies(wfn)
                except (OSError, KeyError, ValueError):
                    d = None
            self.levels.set_data(d)
            self.gap.setText("" if d is None else f"HOMO {d['homo']:.5f} Eh ({d['homo'] * HARTREE_EV:.2f} eV)" + (
                f", LUMO {d['lumo']:.5f} Eh, gap {d['gap_ev']:.2f} eV" if d["lumo"] is not None else ", no virtual orbitals"))
            self.plot.setVisible(bool(r["iterations"]))
            self.levels.setVisible(d is not None)
            self.levels_title.setVisible(d is not None)
        elif job.get("status") == "cancelled":
            self._banner("info", f"Cancelled: {job.get('title') or argv[0]}")
        elif failed:
            self._banner("warning", f"{job.get('title') or argv[0]} failed: {job.get('error') or 'see the log.'}")
        for o in job.get("outputs", []):
            if Path(o["path"]).suffix.lower() in (".log", ".toml", ".xyz") and o["kind"] != "structure":  # logs are in the app's Log tab
                continue
            if all(str(o["path"]) != str(f["path"]) for f in self.files):
                self.files.append(o)
        self.ran = True
        self._fill_files()
        self._changed()
        if argv[:1] == ["-occ"] and job.get("status") != "cancelled":  # its follow-ups end while the user reads
            QtCore.QTimer.singleShot(0, self._reveal_results)

    @staticmethod
    def _found(job):
        """What a path, a search or a scan found, in a line, and whether to warn of it; None for another job or a file that cannot be read."""
        outs = job.get("outputs", [])
        wfn = lambda of: f". The wavefunction is that of {of}" if any(o["kind"] == "wavefunction" for o in outs) else ""
        for o in outs:
            try:
                if o["kind"] == "reaction":
                    d = reaction.read_path(o["path"])
                    return reaction.summary(d) + wfn(reaction.wavefunction_of(d)), reaction.incomplete(d)
                if o["kind"] == "scan":
                    d = reaction.read_scan(o["path"])
                    return reaction.scan_summary(d).rstrip(".") + wfn("the last point"), bool(reaction.scan_doubts(d))
            except (OSError, ValueError, KeyError):  # its view says what is wrong with it
                pass
        return None, False

    def _reveal_results(self):
        """Step 4's header at the top of the page, as in the task panels."""
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.LayoutRequest)
        self.scroll.verticalScrollBar().setValue(self.steps[3][0].mapTo(self.body, QtCore.QPoint(0, 0)).y() - 6)

    def _banner(self, kind_, text):
        self.banner.setText(text)
        _set_prop(self.banner, "kind", kind_)

    def _fill_tables(self, *_):
        r, (unit, f, fmt) = self.parsed, UNITS[self.unit.currentIndex()]
        rows = [("Total SCF energy", r["total"])] if r["total"] is not None else []
        if r["solvation"] is not None:
            rows.append(("Solvation (included in the SCF energy)", r["solvation"]))
        if r["dispersion"] is not None:
            name, e = r["dispersion"]
            rows.append((f"Dispersion {name} (not in the SCF energy)", e))
            if r["total"] is not None:
                rows.append(("SCF + dispersion", r["total"] + e))
        rows += [(f"E({k})", v) for k, v in r["correlation"].items()]
        notes = [f"DUSK options: {r['options']}"] * bool(r["options"]) + [f"Symmetry: {r['symmetry']}."] * bool(r["symmetry"])
        self.run_options.setText("\n".join(notes))
        self.run_options.setVisible(bool(notes))
        t, T = r["thermo"], r["temperature"]
        rows += [(label, t[key]) for key, label in (("zero-point energy", "Zero-point energy"), ("E0 + ZPE", "E + zero-point energy"),
                                                     ("H", f"Enthalpy H ({T:g} K)" if T else "H"), ("G", f"Free energy G ({T:g} K)" if T else "G"))
                 if key in t]
        _fill(self.table, ["Component", f"Energy ({unit})"], [(label, (fmt.format(v * f), f"{v:.10f} Eh")) for label, v in rows],
              bold=("Total SCF energy",))
        self.occupations.setText(r["occupations"] or "")
        self.occupations.setVisible(bool(r["occupations"]))
        mark = lambda x: f"{x['root']}" + (" · density" if x["density"] else "")
        if r["excitations"]:
            _fill(self.states, ["Excitation (root)", f"Energy ({unit})", "Oscillator strength f"],
                  [(mark(x), (fmt.format(x["hartree"] * f), f"{x['ev']:.4f} eV"), (f"{x['f']:.6f}", "")) for x in r["excitations"]])
        else:
            _fill(self.states, ["State (root)", f"Energy ({unit})", "⟨S²⟩"],
                  [(mark(x), (fmt.format(x["hartree"] * f), f"{x['hartree']:.10f} Eh"), (f"{x['s2']:.4f}", "")) for x in r["states"]])
        _fill(self.freqs, ["Vibration", "Frequency (cm⁻¹)", "Reduced mass (amu)"],
              [(f"{n}" + (" · imaginary" if f < 0 else ""), (f"{f:.1f}", "negative: imaginary, not a minimum along this mode" if f < 0 else ""),
                (f"{mu:.4f}", "")) for n, f, mu in r["frequencies"]])
        self.opt_plot.clear()
        if r["opt"]:
            self.opt_plot.line([x["step"] for x in r["opt"]], [x["energy"] for x in r["opt"]],
                               tips=[f"step {x['step']}: E = {x['energy']:.8f} Eh, largest gradient {x['gmax']:.2e}"
                                     + (" (rejected)" if x["rejected"] else "") for x in r["opt"]])
        self.opt_plot.setVisible(bool(r["opt"]))
        self.spectrum.clear()
        for x in r["excitations"]:
            self.spectrum.line([x["ev"], x["ev"]], [0, x["f"]], tips=[f"root {x['root']}: {x['ev']:.4f} eV, f = {x['f']:.4f}"] * 2)
        self.spectrum.setVisible(bool(r["excitations"]))

    def _fill_files(self):
        while self.files_box.count():
            item = self.files_box.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        if not self.files:
            return
        self.files_box.addWidget(QtWidgets.QLabel("<b>Files</b>", objectName="groupHeading"))
        view = any(o["kind"] == "reaction" for o in self.files)  # it opens the vibrations of its structures itself
        for o in self.files:
            if view and reaction.STATIONARY.search(Path(o["path"]).name):
                continue
            row = QtWidgets.QFrame(objectName="resultRow")
            h = QtWidgets.QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            name = Path(o["path"]).name
            lab = _label(f"{o.get('label') or o['kind']}: {name}", "outputLabel")
            lab.setToolTip(str(o["path"]))
            h.addWidget(lab, 1)
            if o["kind"] in ("cube", "wavefunction", "surface", "structure", "frequencies", "reaction", "scan"):
                b = QtWidgets.QPushButton("Show", objectName="showButton")
                b.setAccessibleName(f"Show {name}")
                b.clicked.connect(lambda _=False, o=o: self.showRequested.emit(o))
                h.addWidget(b, 0, QtCore.Qt.AlignTop)
            self.files_box.addWidget(row)
        wfn = next((Path(o["path"]) for o in self.files if o["kind"] == "wavefunction"
                    and Path(o["path"]).suffix.lower() in (".fchk", ".molden")), None)
        if wfn is None:
            return
        self.files_box.addWidget(QtWidgets.QLabel("<b>What next?</b>", objectName="nextTitle"))
        from nosgui.workflow import NextButton
        offers = [("Draw maps of this wavefunction", "maps"), ("Bonding analysis of this wavefunction", "basins")]
        if wfn.with_suffix(".ci_dets").is_file():  # a CASCI or full CI: its determinants give meaningful weights
            offers.append(("Where the electrons sit (probability density analysis)", "pda"))
        if not self.parsed["opt"] and not any(o["kind"] in ("reaction", "scan") for o in self.files):  # moved atoms no longer have the crystal's geometry
            offers.insert(0, ("Use this wavefunction for form factors", "tsc_hkl"))
        offers = [(text, lambda _=False, wf=wf: self.nextRequested.emit(wf, {"wfn": str(wfn)})) for text, wf in offers]
        if (scan := next((o["path"] for o in self.files if o["kind"] == "scan"), None)) and library_reads("saddle_from") and self._tops(scan):
            offers.insert(0, ("Find the transition state from the highest point, with its frequencies", lambda _=False: self.run_saddle(scan)))
        for text, slot in offers:
            b = NextButton(text, objectName="nextButton", toolTip=text)
            b.setStyleSheet("text-align: left; padding: 4px 8px;")
            b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            b.clicked.connect(slot)
            self.files_box.addWidget(b)

    @staticmethod
    def _tops(path):
        try:
            return reaction.turning_points(reaction.read_scan(path))[0]
        except (OSError, ValueError, KeyError):  # its view says what is wrong with it
            return []

    def run_saddle(self, path):
        """The transition state that the highest top of a scan leads to, computed as the scan was."""
        if self.busy:
            return self._banner("info", "Wait until the running job has ended.")
        path = Path(path)
        d, stem = reaction.read_scan(path), path.name.removesuffix(".scan.json")
        top = max(self._tops(path), key=lambda i: d["energies"][i])
        try:
            ran = read_input(path.with_name(f"{stem}.toml"))
        except (OSError, ValueError) as e:
            return self._banner("error", f"The input of the scan, {stem}.toml, cannot be read any more: {e}")
        s = {k: v for k, v in ran.items() if not k.startswith("scan_") and k not in ("opt_max_steps", "path_external")}
        xyz, toml = path.with_name(f"{stem}_top.xyz"), path.with_name(f"{stem}_ts.toml")
        write_xyz(Structure(d["z"], d["xyz"][top], None, path), xyz)
        s.update(input=xyz.name, task="saddle", saddle_along=",".join(str(i + 1) for i in d["scan_atoms"]))
        kept, text = source.keep_own(toml), f"{source.MARK}\n{format_input(s)}"
        toml.write_text(text, encoding="utf-8")
        self._start([{"title": f"Transition state from the top of {path.name}", "argv": ["-occ", toml.name, "-out", f"{toml.stem}_dusk.log"], "cwd": path.parent,
                      "toml": text, "method": s["method"], "kept": kept}])

    # -- reactions
    def set_queue_busy(self, busy):
        """Another job runs: offer to start this one beside it."""
        self.now.setHidden(not busy)

    def set_busy(self, busy, waiting=""):
        """The page's job waits (`waiting`: how that reads) or runs: Run is Cancel until it has ended, as in the task panels."""
        if waiting or self.waiting:  # it waits, starts or left the queue before it ran
            self._banner("info", waiting or ("Running…" if busy else "Cancelled."))
        self.busy, self.waiting = busy, bool(waiting)
        self.run_btn.setText("&Cancel" if busy else "&Run")
        self.run_btn.setToolTip("Stop this run" if busy else "")
        self.run_btn.setEnabled(busy or not self.problems())

    def _browse_xyz(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose a molecule", start_in(self), "XYZ geometry (*.xyz)")
        if p:
            self.set_xyz(p)

    def _load_dialog(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load DUSK input", start_in(self), "DUSK input (*.toml)")
        if p:
            try:
                self.load_input(p)
            except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
                self.problem.setText(f"Could not read {Path(p).name}: {e}")

    def _save_dialog(self):
        start = str(self.toml_path() or start_in(self, "dusk.toml"))
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save DUSK input", start, "DUSK input (*.toml)")
        if p:
            self.save_input(p)

    def _preset(self, i):
        if i < len(PRESETS):
            _, m, b, _ = PRESETS[i]
            self.preset_group.button(i).setChecked(True)
            for w, k in ((self.method, m), (self.basis, b)):
                w.blockSignals(True)
                w.set_key(k)
                w.blockSignals(False)
        self._changed()

    def _picked(self, *_):
        match = next((i for i, (_, m, b, _) in enumerate(PRESETS) if m == self.method.key() and b == self.basis.key()), len(PRESETS))
        self.preset_group.button(match).setChecked(True)
        self._changed()

    def _emit_run(self):
        if self.busy:
            return self.cancelRequested.emit()
        if self.problems():
            return
        self._start(self.jobs())

    def _start(self, jobs):
        if self.busy:
            return
        if self.pick_btn.isChecked():
            self.pickRequested.emit(False)
        jobs[0].update(now=not self.now.isHidden() and self.now.isChecked(), workflow="scan" if self.guided else "dusk")
        self.now.setChecked(False)  # once: a later run waits in the queue unless ticked again
        self.started, self.cwd, self.outlog, self.files = time.time(), jobs[0]["cwd"], "", []
        self.scf_text, self.scf_read = "", 0
        self.parsed = parse_scf_log("")
        self.plot.set_data([], False)
        self.levels.set_data(None)
        self._fill_tables()
        self._fill_files()
        self._banner("info", "Running…")
        self.runRequested.emit(jobs)

    @staticmethod
    def _env_text(s):
        parts = []
        if (d := s.get("dispersion")) in dict(DISPERSION):
            parts.append(f"{dict(DISPERSION)[d].split(' (')[0]} dispersion (an energy beside the SCF's)")
        if sv := s.get("solvent"):
            model = dict(SOLVENT_MODELS).get(str(s.get("solvent_model", "cpcm")), s.get("solvent_model"))
            parts.append(f"{model} solvent " + (f"of dielectric constant {sv}" if _epsilon(sv) is not None else sv))
        if s.get("relativistic") == "x2c":
            parts.append("scalar-relativistic X2C")
        parts += fitting_text(s)
        return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)

    def _offer_exchange(self):
        """The choices the library in use knows (a loaded one stays), Automatic with what it comes to here."""
        self.jk.blockSignals(True)
        for key, text in EXCHANGE[2:]:
            i = self.jk.findData(key)
            if new_jk() and i < 0:
                self.jk.addItem(text, key)
            elif not new_jk() and i >= 0 and i != self.jk.currentIndex():
                self.jk.removeItem(i)
        self.jk.setItemText(0, f"Automatic: {dict(EXCHANGE)[exchange({**self.settings(), 'jk': 'auto'})]}")
        self.jk.blockSignals(False)

    def _changed(self, *_):
        m, b = self.method.key(), self.basis.key()
        k = kind(m)
        env = env_options(m)
        self._offer_tasks()
        for key, box in self.sections.items():
            box.setVisible(not self.guided and (key == k or key == "task" and k in ("hf", "dft") and can_opt() or key == "env" and bool(env)))
        self._offer_exchange()
        cosx = "cosx_grid" in env and exchange(self.settings()) == "cosx"
        task = self.task.currentData()
        solvent = "solvent" in env and bool(self.solvent.currentData())
        self._offer_search()
        rows = self.reaction_rows.get(task, ())
        reacts = bool(rows) and k in ("hf", "dft")
        self.do_ff.setEnabled(not reacts)  # the wavefunction is not one of the crystal's geometry
        if reacts and self.do_ff.isChecked():
            self.do_ff.setChecked(False)
        rigid = library_reads("scan_relax")
        self.rigid.setEnabled(rigid)
        self.no_rigid.setVisible(not rigid)
        for w, on, box in ((self.opt_conv, "opt" in task or task in REACTIONS and not (task == "scan" and self.rigid.isChecked()), "task"), (self.temp, "freq" in task or takes(task, "freq_temperature"), "task"),
                           *((w, w in rows, "task") for w in dict.fromkeys(w for ws in self.reaction_rows.values() for w in ws)),
                           (self.disp, "dispersion" in env, "env"), (self.solvent, "solvent" in env, "env"),
                           (self.eps, solvent and self.solvent.currentData() == "custom", "env"),
                           (self.solv_model, solvent, "env"), (self.x2c, "relativistic" in env, "env"),
                           (self.ci_orb, m == "casci", "ci"), (self.ci_el, m == "casci", "ci"), (self.ci_valence, m == "casci", "ci"),
                           (self.jk, "jk" in env, "env"), (self.cosx_grid, cosx, "env")):
            w.setVisible(on)
            if label := self.sections[box].layout().labelForField(w):
                label.setVisible(on)
        for w, on in ((self.df, fit_used(m)), (self.df_label, fit_used(m)),
                      (self.grid, k in ("dft", "td")), (self.grid_label, k in ("dft", "td"))):
            w.setVisible(on)
        self.local.setEnabled(m == "ccsd")
        self.lno.setEnabled(m == "ccsd" and self.local.isChecked())
        self.fresh.setVisible(k in ("hf", "dft") and task in ("energy", "freq"))
        self.nosym.setVisible(k in ("hf", "dft") and task == "energy" and library_reads("nosym"))
        if self.mol is not None:
            self.electrons.setText(spin_problem(self.mol, self.charge.value(), self.mult.value(), b)
                                   or spin_text(electrons(self.mol, self.charge.value(), b), self.mult.value()))
        else:
            self.electrons.setText("")
        mult = self.mult.value()
        self.spin_note.setText({"hf": "Unrestricted (UHF/UKS): set from the multiplicity." if mult > 1 else
                                      "Unrestricted Hartree-Fock (UHF)." if bare(m) == "uhf" else "Restricted: closed shell.",
                                "correlated": "Unrestricted (UHF) reference: set from the multiplicity." if mult > 1 else
                                              "Restricted (RHF) reference.",
                                "td": "Unrestricted (UHF/UKS) reference: set from the multiplicity." if mult > 1 else
                                      "Closed-shell reference (restricted)."}.get(k if k != "dft" else "hf", "Closed-shell reference (restricted)."))
        try:
            self.estimate.setText(estimate(self.mol, b, m)["text"] if self.mol is not None and basis_elements(b) is not None else "")
            if reacts and task == "scan" and self.estimate.text():
                n, one = self.points.value(), estimate(self.mol, b, m)
                steps, each = (1, 1) if self.rigid.isChecked() else PER_POINT
                self.estimate.setText(f"{one['functions']} basis functions · {n} points" + (f" of about {steps} steps each" if steps > 1 else "")
                                      + f" · expect {cost(n * steps * each * one['seconds'])} (rough guess)")
            elif reacts and self.estimate.text() and "path_external" in self.settings():
                self.estimate.setText(f"{self.estimate.text()} for one energy; the search itself runs on {self.search.currentText()} and costs none of them, DUSK then "
                                      "optimises what it found and computes its frequencies.")
            elif reacts and self.estimate.text():
                self.estimate.setText(f"{self.estimate.text()} for one energy; " + {
                    "path": "a path takes about a hundred of them with their gradients.",
                }.get(task, "a search takes a thousand of them with their gradients, or more."))
        except KeyError:  # an element the basis lacks: validate says so
            self.estimate.setText("")
        problems = self.problems()
        mol = [p for p in problems if "molecule" in p or "electron" in p or "multiplicity" in p.lower()]
        self.method_problem.setText("\n".join(p for p in problems if p not in mol and "Form factors" not in p and "CIF" not in p
                                              and "reflection file" not in p))
        self.problem.setText("\n".join(problems))
        self.run_btn.setEnabled(self.busy or not problems)
        _set_prop(self.slot, "state", "empty" if self.xyz is None else "problem" if self.mol is None or mol else "ok")
        wfn = self.wavefunction()
        if self.xyz is not None:
            what = {"hf": "Hartree-Fock", "dft": "DFT", "correlated": "correlated", "ci": "CI", "td": "excited-state"}[k]
            name = method_name(m, self.settings().get("td_functional"))
            text = f"DUSK computes the {what} wavefunction of {self.xyz.name} with {name}/{b}"
            task = self.settings().get("task", "energy")
            if "opt" in task:
                text += f" at its optimised geometry ({(self.toml_path() or self.xyz).stem}.opt.xyz)"
            text += f" and writes {wfn.name}." if wfn else "."
            if reacts:
                text = self._reaction_text(self.settings(), f"{name}/{b}")
            if wfn and wfn.is_file():
                text += " The files of an earlier run there are replaced." if self.guided else (
                         " It replaces the file of that name there now: to keep both, save this input under another name and load it; the results "
                         "are named after the input file.")
            if env_text := self._env_text(self.settings()):
                text += f" With {env_text}."
            if "freq" in task:
                text += " Then the vibrational frequencies and thermochemistry (normal modes in " + (
                    self.toml_path().stem if self.toml_path() else self.xyz.stem) + ".freq.molden)."
            if self.do_ff.isChecked():
                text += " NoSpherA2 then computes the form factors (experimental.tscb) in the same run."
            steps = [x for x, cb in (("density and ESP maps", self.do_maps), ("the bonding analysis", self.do_basins)) if cb.isChecked()]
            if steps:
                text += " Afterwards: " + " and ".join(steps) + ", each as its own job."
            self.produce.setText(text)
            try:
                s = self.settings()
                lines = [format_input(s), f"# {self.toml_path().name} in {self.toml_path().parent}"]
                lines += ["NoSpherA2 " + " ".join(f'"{a}"' if " " in a else a for a in j["argv"]) for j in self.jobs(write=False)]
                self.input_text.setPlainText("\n".join(lines))
            except (OSError, ValueError):
                pass
        else:
            self.produce.setText("Choose a molecule first.")
        states = ["done" if self.mol is not None and not mol else "current"]
        states.append("todo" if states[0] != "done" else "done" if not problems else "current")
        states.append("current" if states[1] == "done" and not self.ran else "done" if self.ran else "todo")
        states.append("current" if self.ran else "todo")
        for (head, status), st in zip(self.steps, states):
            if head.property("state") != st:
                _set_prop(head, "state", st)
        self.steps[1][1].setText(f"{method_name(m, self.settings().get('td_functional'))}/{b}")
        if self.guided:
            self.guide.refresh()
