"""The OCC quantum-chemistry engine inside NoSpherA2 (`-occ <file.toml>`): its input, logs and outputs, and a guided panel.

Read from .nosphera2 (occ/src/io/occ_input.cpp, Src/core/NoSpherA2.cpp, Src/core/wfn/ccsd_density.cpp) and checked by runs:
- `output` must be an array: a plain string is ignored and only the default .owf.json is written.
- HF and DFT write `<xyz stem>.owf.fchk` next to the xyz; CI/TD write `<toml stem>.molden`; MP2..CCSD(T) write no
  wavefunction (their density feeds form factors chained with -cif in the same command only).
- density fitting is always on for the SCF (occ's ri policy is not read from the TOML); `df-basis` only names the aux set.
- `xdm` and `chelpg` are read but never evaluated on this path; `solvent_name` crashes the library (access violation).
- the iterations go to NoSpherA2_OCC.log in the working directory (flushed live, rewritten per run); the correlation and
  excitation energies go to the -out log."""
import functools, json, math, os, re, time, tomllib
from pathlib import Path
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.cube import ANGSTROM
from nosgui.structure import BY_Z, load_structure

DEFAULT_SHARE = Path(__file__).resolve().parents[2] / ".nosphera2" / "occ" / "share"
HARTREE_EV, HARTREE_KJ = 27.211386245988, 2625.4996394799
OCC_LOG = "NoSpherA2_OCC.log"


def share_dir(chosen="") -> Path | None:
    """OCC's data folder for the panel and for the jobs: the one chosen in the window > OCC_DATA_PATH > the bundle's
    (beside NOSGUI_LIB) > the development clone's; the first that holds basis/ and methods/. A stale OCC_DATA_PATH
    left by another install is common: it is passed over, not handed to the jobs. None when none is valid."""
    lib, repo = os.environ.get("NOSGUI_LIB"), os.environ.get("NOS_REPO")
    for p in (chosen, os.environ.get("OCC_DATA_PATH"), lib and Path(lib).parent / "occ",
              repo and Path(repo, "occ", "share"), DEFAULT_SHARE):
        if p and Path(p, "basis").is_dir() and Path(p, "methods").is_dir():
            return Path(p)
    return None


# -- methods and basis sets
RECOMMENDED = {"r2scan": "r²SCAN", "pbe0": "PBE0", "b3lyp": "B3LYP", "wb97x": "ωB97X", "pbe": "PBE"}
CORRELATED = [("mp2", "MP2 (relaxed density)"), ("mp3", "MP3"), ("mp4(sdq)", "MP4(SDQ)"), ("mp4", "MP4"),
              ("ccsd", "CCSD"), ("ccsd(t)", "CCSD(T)")]
EXCITED = [("cis", "CIS (excited state)"), ("tda", "TD-DFT, Tamm-Dancoff"), ("tdhf", "TDHF (RPA)"),
           ("tddft", "TD-DFT (RPA)"), ("casci", "CASCI (active space)"), ("fci", "Full CI (tiny molecules only)")]
KINDS = {"hf": "hf", "rhf": "hf", "uhf": "hf", **{k: "correlated" for k, _ in CORRELATED},
         **{k: "ci" for k in ("casci", "fci")}, **{k: "td" for k in ("cis", "tda", "tdhf", "tddft")}}


def method_name(method) -> str:
    m = (method or "").lower()
    return RECOMMENDED.get(m) or ("HF" if kind(m) == "hf" else m.upper())


def kind(method) -> str:
    """hf | dft | correlated | ci | td"""
    m = re.sub(r"^(df|ri)-", "", (method or "").strip().lower())
    return KINDS.get(m, "dft")


def _family(comps):
    ids = [c["id"] for c in comps]
    hybrid = any(i.startswith("hyb_") for i in ids) or any("hfx" in c for c in comps)
    meta = any("mgga" in i for i in ids)
    if any(k in i for i in ids for k in ("cam_", "wb97", "_lc_")):
        return "range-separated hybrid"
    if hybrid:
        return "hybrid meta-GGA" if meta else "hybrid GGA"
    return "meta-GGA" if meta else "LDA" if all(i.startswith("lda_") for i in ids) else "GGA"


@functools.cache
def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def functionals(share=None) -> dict:
    """key -> {"family", "aliases"} of the usable functionals in dft_methods.json, aliases folded into the first name."""
    out, seen = {}, {}
    for key, d in _json(Path(share or share_dir(), "methods", "dft_methods.json"))["methods"].items():
        ids = [c["id"] for c in d["components"]]
        # r2scan-3c needs def2-mSVP, which occ does not ship; vwn5 is a correlation functional alone
        if "basis_set" in d or not any(re.search(r"_xc?(_|$)", i) for i in ids):
            continue
        sig = json.dumps(d, sort_keys=True)
        if sig in seen:
            out[seen[sig]]["aliases"].append(key)
            continue
        seen[sig] = key
        out[key] = {"family": _family(d["components"]), "aliases": []}
    return out


FAMILY_ORDER = ["LDA", "GGA", "meta-GGA", "hybrid GGA", "hybrid meta-GGA", "range-separated hybrid"]


def methods(share=None) -> list[tuple[str, list[dict]]]:
    """[(group title, [{"key", "label", "family", "kind"}])]: HF, recommended DFT, DFT by family, correlated, CI/TD."""
    f = functionals(share)

    def dft(k):
        name = RECOMMENDED.get(k, k.upper())
        also = f" (= {', '.join(f[k]['aliases'])})" if f[k]["aliases"] else ""
        return {"key": k, "label": f"{name}{also} · {f[k]['family']}", "family": f[k]["family"], "kind": "dft"}
    groups = [("Hartree-Fock", [{"key": "hf", "label": "Hartree-Fock (HF)", "family": "", "kind": "hf"}]),
              ("Recommended DFT", [dft(k) for k in RECOMMENDED if k in f])]
    for fam in FAMILY_ORDER:
        if items := [dft(k) for k in sorted(f) if f[k]["family"] == fam and k not in RECOMMENDED]:
            groups.append((f"DFT: {fam}", items))
    groups.append(("Correlated (closed shell)", [{"key": k, "label": l, "family": "", "kind": "correlated"} for k, l in CORRELATED]))
    groups.append(("Excited states and CI (closed shell)", [{"key": k, "label": l, "family": "", "kind": kind(k)} for k, l in EXCITED]))
    return groups


AUX = "Auxiliary (density fitting)"
BASIS_ORDER = ["Minimal", "Pople", "def2 (Karlsruhe)", "Correlation-consistent (Dunning)", "pcseg (Jensen)", AUX]


def _basis_group(n):
    if any(k in n for k in ("jkfit", "rifit", "jfit", "-rij")):
        return AUX
    if n in ("sto-3g", "mini"):
        return "Minimal"
    if n[0].isdigit():
        return "Pople"
    if n.startswith("def2"):
        return "def2 (Karlsruhe)"
    if "cc-pv" in n:
        return "Correlation-consistent (Dunning)"
    if "pcseg" in n:
        return "pcseg (Jensen)"
    return None  # fitting_defaults, sap_grasp_*, thakkar_original: not basis sets for a calculation


def basis_sets(share=None) -> list[tuple[str, list[str]]]:
    groups = {}
    for p in sorted(Path(share or share_dir(), "basis").glob("*.json")):
        if g := _basis_group(p.stem):
            groups.setdefault(g, []).append(p.stem)
    return [(g, groups[g]) for g in BASIS_ORDER if g in groups]


def basis_elements(name, share=None) -> set[int] | None:
    """Atomic numbers the basis covers; None when occ has no such basis."""
    p = Path(share or share_dir(), "basis", f"{name.lower()}.json")
    return {int(z) for z in _json(p)["elements"]} if p.is_file() else None


def aux_default(basis, method, share=None, elements=None) -> str:
    """The fitting basis occ takes for this basis (jk for SCF, corr for correlated), from fitting_defaults.json;
    when that one lacks an element of `elements` (cc-pvdz-rifit has no O), the general default instead."""
    d = _json(Path(share or share_dir(), "basis", "fitting_defaults.json"))
    corr = kind(method) == "correlated"
    default = d["corr_default"] if corr else d["scf_jk_default"]
    aux = d["map"].get((basis or "").lower(), {}).get("corr" if corr else "jk", default)
    if elements and not set(elements) <= (basis_elements(aux, share) or set()):
        return default
    return aux


def solvents(share=None) -> list[str]:
    return sorted(_json(Path(share or share_dir(), "solvent", "smd.json")))


# -- the input file
TOP = ("threads", "verbosity")


def _value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    return json.dumps(str(v))  # a JSON string is a TOML basic string


def _key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k)


def format_input(settings: dict) -> str:
    top = settings.get("_top", TOP)
    lines = [f"{_key(k)} = {_value(v)}" for k, v in settings.items() if k in top and v is not None]
    lines += ["", "[scf]"] + [f"{_key(k)} = {_value(v)}" for k, v in settings.items()
                              if k not in top and k != "_top" and v is not None]
    return "\n".join(lines).lstrip("\n") + "\n"


def write_input(path, settings: dict):
    Path(path).write_text(format_input(settings), encoding="utf-8")


def read_input(path) -> dict:
    """Top-level keys and the [scf] table as one flat dict; `_top` names the top-level ones. ValueError for a table occ
    refuses."""
    d = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    tables = [k for k, v in d.items() if isinstance(v, dict) and k != "scf"]
    if tables:
        raise ValueError(f"OCC reads only the [scf] table here, not [{tables[0]}].")
    top = {k: v for k, v in d.items() if k != "scf"}
    return {**top, **d.get("scf", {}), "_top": tuple(dict.fromkeys([*TOP, *top]))}


# -- checks and estimates
def electrons(structure, charge=0, basis=None, share=None) -> int:
    """Electrons in the calculation: nuclear charges minus `charge`, minus the core electrons an ECP of `basis`
    replaces (def2 sets carry 28 to 60 for the elements after Kr)."""
    n = int(np.sum(structure.z)) - int(charge)
    root = share or share_dir()
    if basis and root and (p := Path(root, "basis", f"{basis.lower()}.json")).is_file():
        els = _json(p)["elements"]
        n -= sum(int(els.get(str(int(z)), {}).get("ecp_electrons", 0)) for z in structure.z)
    return n


def spin_text(n, mult) -> str:
    names = {1: "closed shell", 2: "one unpaired electron (doublet)", 3: "two unpaired electrons (triplet)"}
    return f"{n} electrons, {names.get(mult, f'{mult - 1} unpaired electrons')}"


def validate(settings: dict, structure) -> list[str]:
    """Problems in plain sentences; empty means OCC should accept the input."""
    out, share = [], settings.get("_share")
    method, basis = str(settings.get("method", "")).lower(), str(settings.get("basis", "")).lower()
    k = kind(method)
    if structure is None:
        out.append("Choose a molecule: an .xyz file or the structure shown in the 3D view.")
    if not settings.get("spherical", False):
        out.append("OCC refuses Cartesian basis functions: 'spherical' must be true.")
    if k == "dft" and method not in functionals(share) and not any(method in f["aliases"] for f in functionals(share).values()):
        out.append(f"OCC does not know the method '{method}'.")
    mult, charge = int(settings.get("multiplicity", 1)), int(settings.get("charge", 0))
    unres = bool(settings.get("unrestricted", False)) or method == "uhf"
    if structure is not None:
        n = electrons(structure, charge, basis, share)
        if n <= 0:
            out.append(f"A charge of {charge} leaves {n} electrons.")
        elif mult < 1 or (n + mult - 1) % 2 or mult - 1 > n:
            out.append(f"{n} electrons cannot have multiplicity {mult}: an {'even' if n % 2 == 0 else 'odd'} count needs an "
                       f"{'odd' if n % 2 == 0 else 'even'} multiplicity ({'1, 3, 5' if n % 2 == 0 else '2, 4, 6'} …).")
    if mult > 1 and not unres and k in ("hf", "dft"):
        out.append(f"Multiplicity {mult} needs an unrestricted calculation.")
    if k in ("correlated", "ci", "td") and (mult != 1 or unres):
        out.append(f"{method.upper()} here needs a closed shell: multiplicity 1, restricted.")
    if method == "casci" and not (settings.get("ci_active_orbitals") and "ci_active_electrons" in settings):
        out.append("CASCI needs the number of active orbitals and active electrons.")
    if settings.get("solvent_name"):
        out.append("Solvent models crash this NoSpherA2 build; remove 'solvent_name' and run in the gas phase.")
    have = basis_elements(basis, share)
    if have is None:
        out.append(f"OCC has no basis set '{basis}'.")
    zs = sorted(set(int(z) for z in structure.z)) if structure is not None else []
    if have is not None and (miss := [z for z in zs if z not in have]):
        out.append(f"{basis} has no functions for {', '.join(BY_Z[z][0] for z in miss)}; choose another basis set.")
    fits = [("fitting basis", settings.get("df-basis") or aux_default(basis, "hf", share))]
    if k == "correlated" and (settings.get("ccsd_backend") == "df" or method.startswith(("df-", "ri-"))):
        fits.append(("RI basis", settings.get("ri-basis") or aux_default(basis, method, share)))
    for what, aux in fits:
        if (got := basis_elements(aux, share)) is None:
            out.append(f"OCC has no {what} '{aux}'.")
        elif miss := [z for z in zs if z not in got]:
            out.append(f"The {what} {aux} has no functions for {', '.join(BY_Z[z][0] for z in miss)}; choose another under Advanced.")
    return out


def basis_functions(structure, basis, share=None) -> int:
    """Spherical basis functions of the molecule in this basis (an sp shell counts s + p)."""
    els = _json(Path(share or share_dir(), "basis", f"{basis.lower()}.json"))["elements"]
    per = {}
    for z in set(int(z) for z in structure.z):
        n = 0
        for sh in els.get(str(z), {}).get("electron_shells", []):
            am = sh["angular_momentum"]
            n += len(sh["coefficients"]) * (2 * am[0] + 1) if len(am) == 1 else sum(2 * l + 1 for l in am)
        per[z] = n
    return sum(per[int(z)] for z in structure.z)


def estimate(structure, basis, method="hf", share=None) -> dict:
    """{"functions", "seconds", "cost", "text"}. Rough: scaled from measured runs on one PC (sucrose r2SCAN/def2-SVP,
    432 functions, 16 s; water MP2/cc-pVDZ 0.1 s) by n³ for SCF, n⁵ for MPn, n⁶ (n⁷ with triples) for coupled cluster."""
    n = basis_functions(structure, basis, share)
    m, k = method.lower(), kind(method)
    if k == "correlated" or m in ("fci", "casci"):
        power = 7 if "(t)" in m or m == "mp4" else 6 if "cc" in m or m in ("fci", "casci") else 5
        s = 0.1 * (n / 24) ** power
    else:
        s = 16 * (n / 432) ** 3 * (2 if k == "td" else 1)
    cost = "seconds" if s < 20 else "about a minute" if s < 120 else "minutes" if s < 1800 else "a long time (hours)"
    return {"functions": n, "seconds": s, "cost": cost, "text": f"{n} basis functions · expect {cost} (rough guess)"}


# -- logs and outputs
_ITER = re.compile(r"^\s*(\d+)\s+(-?\d+\.\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
_COMP = re.compile(r"^([a-z][\w.]*)\s+(-?\d+\.\d+)\s*$")
_FIELDS = {"method": r"^Method string\s+(.+)$", "basis": r"^Basis name\s+(.+)$", "guess": r"^Initial guess:\s*(.+)$",
           "spin": r"^Spinorbital kind:\s*(.+)$", "functions": r"^Number of\s+basis functions:\s*(\d+)$",
           "scf_seconds": r"converged after ([\d.]+) seconds"}


def parse_occ_log(text: str) -> dict:
    """NoSpherA2_OCC.log (optionally with the -out log appended): the last SCF's iterations [(n, E, |dE|/E,
    max|FDS-SDF|, s)], converged, energy components (Hartree), total, method/basis/guess/spin/functions, scf_seconds,
    fitting lines, stored files, correlation energies, excitations and the error text. Fine on a log still being written."""
    from nosgui.results import error_summary
    r = {"iterations": [], "converged": False, "components": {}, "total": None, "fitting": [], "stored": [],
         "correlation": {}, "excitations": [], "error": None, **{k: None for k in _FIELDS}}
    in_table = False
    for line in text.splitlines():
        s = line.strip()
        if "E (Hartrees)" in line:
            r["iterations"], r["converged"], in_table = [], False, False
            continue
        if (m := _ITER.match(line)) and not r["converged"]:
            try:
                r["iterations"].append((int(m[1]), *map(float, m.group(2, 3, 4, 5))))
            except ValueError:
                pass
            continue
        if "SCF energy converged" in line:
            r["converged"] = True
        if s.startswith("Component") and "Energy (Hartree)" in s:
            r["components"], in_table = {}, True
            continue
        if in_table and (m := _COMP.match(s)):
            if m[1] == "total":
                r["total"], in_table = float(m[2]), False
            else:
                r["components"][m[1]] = float(m[2])
        for key, pat in _FIELDS.items():
            if m := re.search(pat, s):
                r[key] = int(m[1]) if key == "functions" else float(m[1]) if key == "scf_seconds" else m[1].strip()
        if s.startswith(("Coulomb  (J):", "Exchange (K):")):
            r["fitting"].append(s)
        if s.startswith("wavefunction stored in "):
            r["stored"].append(s[23:].strip())
        if m := re.search(r"E\(([^)]*(?:\([^)]*\))?[^)]*)\) = (-?\d+\.\d+)", s):
            r["correlation"][m[1]] = float(m[2])
        if m := re.match(r"root (\d+): ([\d.]+) Eh = ([\d.]+) eV, f = ([\d.]+)", s):
            r["excitations"].append({"root": int(m[1]), "hartree": float(m[2]), "ev": float(m[3]), "f": float(m[4])})
        if m := re.search(r"stopped with an unhandled error: (.+)$", s):
            r["error"] = m[1].strip()
        elif s.startswith("ERROR: ") and not r["error"]:
            r["error"] = s[7:]
    r["error"] = error_summary(text) or r["error"]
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
    """From an .fchk or occ .json: alpha, beta (None when restricted) energies in Hartree, n_alpha, n_beta,
    occupations (alpha, beta), homo, lumo (Hartree, None without virtuals) and gap_ev."""
    p = Path(path)
    if p.suffix.lower() == ".json":
        d = json.loads(p.read_text(encoding="utf-8"))["molecular orbitals"]
        e = np.ravel(np.array(d["orbital energies"], dtype=float))
        na, nb = int(d["alpha electrons"]), int(d["beta electrons"])
        alpha, beta = (e, None) if d["spinorbital kind"] == "restricted" else (e[:len(e) // 2], e[len(e) // 2:])
    else:
        b = _fchk_blocks(p.read_text(errors="replace"))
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


def wavefunction_path(settings, toml_path, xyz_path) -> Path | None:
    """What the run writes for maps and analyses: .owf.fchk (HF, DFT), .molden (CI, TD), None (correlated)."""
    k = kind(settings.get("method"))
    if k == "correlated":
        return None
    if k in ("ci", "td"):
        return Path(toml_path).with_suffix(".molden")
    return Path(xyz_path).with_suffix(".solvated.owf.fchk" if settings.get("solvent_name") else ".owf.fchk")


# -- the guided panel
PRESETS = [("Quick look", "hf", "def2-svp", "HF / def2-SVP. Seconds for a small molecule; good for checking the setup."),
           ("Standard DFT for HAR", "r2scan", "def2-tzvp", "r²SCAN / def2-TZVP. The usual choice for Hirshfeld atom refinement."),
           ("Hybrid DFT", "pbe0", "def2-tzvp", "PBE0 / def2-TZVP. Somewhat slower; often a little better for polar bonds."),
           ("Correlated", "ccsd", "cc-pvtz", "CCSD / cc-pVTZ. Small closed-shell molecules only (about ten atoms); "
                                             "the density is used for form factors.")]
GRIDS = [("Coarse (fast)", {"dft_grid_min_angular": 86, "dft_grid_max_angular": 110, "dft_grid_radial_precision": 1e-4}),
         ("Normal", {}),
         ("Fine", {"dft_grid_min_angular": 194, "dft_grid_max_angular": 590, "dft_grid_radial_precision": 1e-12})]
GRID_KEYS = ("dft_grid_min_angular", "dft_grid_max_angular", "dft_grid_radial_precision")
MANAGED = {"threads", "input", "method", "basis", "charge", "multiplicity", "unrestricted", "spherical", "output",
           "df-basis", "ri-basis", "soscf", "orbital_smearing_sigma", "df_store_memory_mb", "ccsd_frozen_core",
           "ccsd_backend", "ccsd_max_memory_gb", "ccsd_local", "ci_active_orbitals", "ci_active_electrons", "ci_roots",
           "ci_root", "td_roots", "td_root", "td_triplet", "td_relaxed", "td_functional"}
COMPONENTS = [("nuclear.repulsion", "Nuclear repulsion"), ("electronic.kinetic", "Kinetic energy"),
              ("electronic.nuclear", "Electron–nucleus attraction"), ("electronic.2e", "Electron–electron repulsion"),
              ("electronic.dft_xc", "  of which exchange–correlation (DFT)")]  # inside the 2e term: rows add up without it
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


class Picker(QtWidgets.QComboBox):
    """Grouped choices with type-to-search (matches anywhere in the label); a typed name that is no item counts as is."""
    def __init__(self, groups, name):
        super().__init__(editable=True, objectName=name)
        self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.setMaxVisibleItems(20)
        for title, items in groups:
            if title is None:  # items without a heading, e.g. "automatic"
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

    def rename(self, i, text):
        """Relabel item i, and the shown text with it when it is the chosen one."""
        current = self.currentText() == self.itemText(i)
        self.setItemText(i, text)
        if current:
            self.blockSignals(True)
            self.setEditText(text)
            self.blockSignals(False)

    def set_key(self, key):
        i = self.findData(key)
        if i >= 0:
            self.setCurrentIndex(i)
        else:
            self.setEditText(key)


class ConvergencePlot(QtWidgets.QWidget):
    """|dE|/E and max|FDS-SDF| per SCF iteration on a log axis."""
    SERIES = (("|ΔE|/E", 2, "accent"), ("max|FDS−SDF|", 3, "warning"))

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
            p.drawText(r, QtCore.Qt.AlignCenter, "The SCF iterations appear here while OCC runs.")
        elif self.converged:
            q = self._xy(r, self.its[-1][0], max(self.its[-1][2], 10.0 ** lo), lo, hi, n)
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
                                    f"|ΔE|/E = {it[2]:.2e}\nmax|FDS−SDF| = {it[3]:.2e}\n{it[4]:.3g} s", self)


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


class OccPanel(QtWidgets.QWidget):
    """Guided OCC calculation: 1 Molecule, 2 Method, 3 Run, 4 Results. jobs() feeds the app's JobQueue."""
    runRequested = QtCore.Signal(list)
    showRequested = QtCore.Signal(dict)
    nextRequested = QtCore.Signal(str, dict)
    structureChanged = QtCore.Signal(object)  # the molecule (Structure or None) after an .xyz was picked or set

    def __init__(self, share=None, parent=None):
        super().__init__(parent)
        self.share = Path(share or share_dir())
        self.mol, self.xyz, self.toml, self.extra, self.unsaved = None, None, None, {}, None
        self.started, self.outlog, self.files, self.ran = None, "", [], False
        self.occ_text, self.occ_read = "", 0  # NoSpherA2_OCC.log as far as read
        scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.body = QtWidgets.QWidget(objectName="occPanel")
        scroll.setWidget(self.body)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.lay = QtWidgets.QVBoxLayout(self.body)
        self.lay.setSpacing(8)
        title = QtWidgets.QLabel("Quantum chemistry with OCC", objectName="workflowTitle", wordWrap=True)
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.4)
        f.setBold(True)
        title.setFont(f)
        self.lay.addWidget(title)
        self.lay.addWidget(_label("Compute a wavefunction for one molecule (Hartree-Fock, DFT, correlated or excited "
                                  "states), then use it for maps, form factors or bonding analysis.", "workflowWhen"))
        self.steps = []
        self._molecule(self._step(1, "Molecule"))
        self._method(self._step(2, "Method"))
        self._run(self._step(3, "Run"))
        self._results(self._step(4, "Results"))
        self.lay.addStretch()
        self._preset(1)
        self._changed()

    # -- layout
    def _step(self, n, title):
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
        self.lay.addWidget(head)
        self.lay.addWidget(box)
        self.steps.append((head, status))
        return v

    def _molecule(self, v):
        self.slot = QtWidgets.QFrame(objectName="inputSlot")
        h = QtWidgets.QHBoxLayout(self.slot)
        h.setContentsMargins(0, 0, 0, 0)
        self.slot_label = _label("No molecule yet: choose an .xyz file, or open any structure in the 3D view.", "slotLabel")
        browse = QtWidgets.QPushButton("&Choose .xyz…", objectName="browseButton")
        browse.clicked.connect(self._browse_xyz)
        h.addWidget(self.slot_label, 1)
        h.addWidget(browse, 0, QtCore.Qt.AlignTop)
        v.addWidget(self.slot)
        row = QtWidgets.QHBoxLayout()
        self.charge = QtWidgets.QSpinBox(minimum=-20, maximum=20, objectName="occCharge")
        self.mult = QtWidgets.QSpinBox(minimum=1, maximum=11, objectName="occMultiplicity")
        for text, w, tip in (("C&harge", self.charge, "Total charge of the molecule."),
                             ("&Multiplicity", self.mult, "2S + 1: 1 for a closed shell, 2 for one unpaired electron, 3 for two.")):
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            w.setToolTip(tip)
            w.valueChanged.connect(self._spin_changed)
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
        self.method = Picker([(g, [(m["key"], m["label"]) for m in items]) for g, items in methods(self.share)], "occMethod")
        self.method.setToolTip("Type to search, e.g. 'b3lyp' or 'hybrid'.")
        orbital = [(g, [(n, n) for n in names]) for g, names in basis_sets(self.share) if g != AUX]
        self.basis = Picker(orbital, "occBasis")
        self.basis.setToolTip("Type to search, e.g. 'tzvp'. Larger sets are more accurate and slower.")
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
        self._correlated_box(v)
        self._ci_box(v)
        self._td_box(v)
        adv = _disclosure("&Advanced", "advancedToggle")
        v.addWidget(adv, 0, QtCore.Qt.AlignLeft)
        self.advanced = QtWidgets.QWidget(objectName="advancedBox", visible=False)
        adv.toggled.connect(self.advanced.setVisible)
        a = _form()
        a.setContentsMargins(0, 0, 0, 0)
        self.advanced.setLayout(a)
        fit = [(g, [(n, n) for n in names]) for g, names in basis_sets(self.share) if g == AUX]
        self.df = Picker([(None, [("", "automatic")])] + fit, "occFitBasis")
        self.df.setToolTip("Auxiliary basis for the density-fitted Coulomb and exchange. OCC always fits the SCF; "
                           "'automatic' takes its default for the basis set.")
        self.ri = Picker([(None, [("", "automatic")])] + fit, "occRiBasis")
        self.ri.setToolTip("Auxiliary basis for density-fitted MP2/CCSD (backend 'density fitted').")
        self.grid = QtWidgets.QComboBox(objectName="occGrid")
        self.grid.addItems([g for g, _ in GRIDS])
        self.grid.setCurrentIndex(1)
        self.grid.setToolTip("DFT integration grid. Coarse is fine for a first look; Fine for final numbers of meta-GGAs.")
        self.unrestricted = QtWidgets.QCheckBox("Unrestricted even for a singlet", objectName="occUnrestricted")
        self.unrestricted.setToolTip("Multiplicity above 1 is always unrestricted; tick this for a broken-symmetry singlet.")
        self.soscf = QtWidgets.QCheckBox("Second-order SCF (SOSCF) as soon as DIIS slows", objectName="occSoscf")
        self.soscf.setToolTip("Helps difficult cases (metals, radicals). OCC already falls back to it when DIIS stalls.")
        self.smear = QtWidgets.QDoubleSpinBox(decimals=4, maximum=0.1, singleStep=0.001, objectName="occSmearing",
                                              specialValueText="off", suffix=" Eh")
        self.smear.setToolTip("Fermi smearing of the orbital occupations; for systems with a tiny gap. Off by default.")
        self.threads = QtWidgets.QSpinBox(minimum=1, maximum=256, value=max(1, (os.cpu_count() or 2) // 2), objectName="occThreads")
        self.memory = QtWidgets.QDoubleSpinBox(decimals=1, maximum=1024, singleStep=1, objectName="occMemory",
                                               specialValueText="automatic (half the free memory)", suffix=" GB")
        self.memory.setToolTip("Memory for the stored density-fitting integrals; what does not fit is recomputed.")
        for text, w in (("&Fitting basis", self.df), ("&RI basis", self.ri), ("DFT &grid", self.grid), (None, self.unrestricted),
                        (None, self.soscf), ("Smea&ring", self.smear), ("Thr&eads", self.threads), ("Mem&ory", self.memory)):
            if text:
                l = QtWidgets.QLabel(text)
                l.setBuddy(w)
                a.addRow(l, w)
            else:
                a.addRow(w)
        self.ri_label = a.labelForField(self.ri)
        self.grid_label = a.labelForField(self.grid)
        for w in (self.df, self.ri):
            w.currentTextChanged.connect(self._changed)
        for w in (self.grid, self.unrestricted, self.soscf, self.smear, self.threads, self.memory):
            getattr(w, "currentIndexChanged", getattr(w, "toggled", getattr(w, "valueChanged", None))).connect(self._changed)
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

    def _correlated_box(self, v):
        self.frozen = QtWidgets.QComboBox(objectName="occFrozenCore")
        self.frozen.addItem("Chemical core (default)", -1)
        self.frozen.addItem("None: correlate all electrons", 0)
        self.backend = QtWidgets.QComboBox(objectName="occBackend")
        self.backend.addItem("Exact integrals (default)", "exact")
        self.backend.addItem("Density fitted (faster, larger molecules)", "df")
        self.cc_mem = QtWidgets.QDoubleSpinBox(decimals=1, minimum=0.5, maximum=1024, value=1.0, suffix=" GB", objectName="occCcMemory")
        self.local = QtWidgets.QCheckBox("Local CCSD (cluster-in-molecule, larger molecules)", objectName="occLocal")
        self._section(v, "correlated", "Correlated method", [
            ("Frozen core", self.frozen, "Core orbitals left out of the correlation treatment; NoSpherA2's default is the chemical core."),
            ("Integrals", self.backend, "Exact four-centre integrals or density fitting with the RI basis under Advanced."),
            ("Memory", self.cc_mem, "Integral and (T) buffer budget (ccsd_max_memory_gb)."),
            (None, self.local, "CCSD and CCSD(T) only: one cluster per localised orbital.")],
            "No wavefunction file is written: the correlated density is used for form factors in the same run.")

    def _ci_box(self, v):
        self.ci_orb = QtWidgets.QSpinBox(maximum=64, objectName="occCiOrbitals", specialValueText="not set")
        self.ci_el = QtWidgets.QSpinBox(maximum=128, objectName="occCiElectrons")
        self.ci_roots = QtWidgets.QSpinBox(minimum=1, maximum=50, objectName="occCiRoots")
        self.ci_root = QtWidgets.QSpinBox(maximum=49, objectName="occCiRoot")
        self._section(v, "ci", "Configuration interaction", [
            ("Active orbitals", self.ci_orb, "CASCI: orbitals in the active space (around the HOMO-LUMO gap)."),
            ("Active electrons", self.ci_el, "CASCI: electrons in the active space."),
            ("States", self.ci_roots, "How many states to solve for."),
            ("Density of state", self.ci_root, "0 is the ground state.")],
            "Writes natural orbitals (<name>.molden) and the 2-RDM for bonding analysis.")

    def _td_box(self, v):
        self.td_roots = QtWidgets.QSpinBox(minimum=1, maximum=50, value=3, objectName="occTdRoots")
        self.td_root = QtWidgets.QSpinBox(maximum=49, objectName="occTdRoot")
        self.td_triplet = QtWidgets.QCheckBox("Triplet excitations", objectName="occTdTriplet")
        self.td_relaxed = QtWidgets.QCheckBox("Relaxed density (Z-vector)", objectName="occTdRelaxed")
        self.td_func = QtWidgets.QComboBox(objectName="occTdFunctional")
        self.td_func.addItem("Hartree-Fock", "hf")
        for k in functionals(self.share):
            self.td_func.addItem(RECOMMENDED.get(k, k.upper()), k)
        self._section(v, "td", "Excited states", [
            ("Excited states", self.td_roots, "How many excitations to compute."),
            ("Density of state", self.td_root, "The excitation whose density is written (0 = lowest)."),
            ("Functional", self.td_func, "TDA and TD-DFT only: the functional of the ground state and the kernel."),
            (None, self.td_triplet, "Triplet instead of singlet excitations."),
            (None, self.td_relaxed, "Orbital-relaxed density; singlets only.")],
            "Writes the excited state's natural orbitals (<name>.molden).")

    def _run(self, v):
        self.produce = _label("", "produceLabel")
        v.addWidget(self.produce)
        v.addWidget(QtWidgets.QLabel("<b>Afterwards</b>", objectName="groupHeading"))
        self.do_maps = QtWidgets.QCheckBox("Then compute &density and ESP maps", objectName="followMaps")
        self.res = QtWidgets.QDoubleSpinBox(decimals=2, minimum=0.02, maximum=1.0, value=0.1, singleStep=0.05, suffix=" Å", objectName="mapsResolution")
        self.res.setToolTip("Grid spacing of the cubes; 0.1 Å is fine for pictures, 0.05 Å for numbers.")
        self.radius = QtWidgets.QDoubleSpinBox(decimals=1, minimum=1.0, maximum=20.0, value=3.0, singleStep=0.5, suffix=" Å", objectName="mapsRadius")
        self.radius.setToolTip("How far the grid reaches beyond the atoms.")
        self.maps_box = self._follow_box([("Spacing", self.res), ("Margin", self.radius)])
        self.do_ff = QtWidgets.QCheckBox("Then compute &form factors for refinement", objectName="followFormFactors")
        self.cif = QtWidgets.QLineEdit(objectName="ffCif", placeholderText="crystal structure .cif")
        self.hkl = QtWidgets.QLineEdit(objectName="ffHkl", placeholderText="reflections .hkl, or use d_min")
        self.dmin = QtWidgets.QDoubleSpinBox(decimals=2, minimum=0.3, maximum=5.0, value=0.8, suffix=" Å", objectName="ffDmin")
        self.dmin.setToolTip("Without an .hkl file: all reflections down to this resolution.")
        self.ff_box = self._follow_box([("CIF", self._with_browse(self.cif, "CIF (*.cif)")),
                                        ("HKL", self._with_browse(self.hkl, "Reflections (*.hkl)")), ("d_min", self.dmin)])
        self.do_basins = QtWidgets.QCheckBox("Then run &bonding analysis (QTAIM and ELI-D basins)", objectName="followBasins")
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
        self.follow_note = _label("")
        v.addWidget(self.follow_note)
        row = QtWidgets.QHBoxLayout()
        self.run_btn = QtWidgets.QPushButton("&Run", objectName="runButton", default=True)
        self.run_btn.setMinimumSize(110, 34)
        self.run_btn.clicked.connect(self._emit_run)
        self.problem = _label("", "problemLabel")
        row.addWidget(self.run_btn, 0, QtCore.Qt.AlignTop)
        row.addWidget(self.problem, 1)
        v.addLayout(row)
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
        b.setFixedWidth(32)
        b.clicked.connect(lambda: (p := QtWidgets.QFileDialog.getOpenFileName(self, "Choose file", "", filt)[0]) and edit.setText(p))
        h.addWidget(edit, 1)
        h.addWidget(b)
        w.setFocusProxy(edit)
        return w

    def _results(self, v):
        self.banner = _label("After the run, its energies, convergence and orbitals appear here.", "banner")
        self.banner.setProperty("kind", "info")
        v.addWidget(self.banner)
        self.plot = ConvergencePlot()
        self.plot.hide()
        v.addWidget(self.plot)
        units = QtWidgets.QHBoxLayout()
        units.addWidget(QtWidgets.QLabel("<b>Energies</b>", objectName="groupHeading"))
        units.addStretch()
        self.unit = QtWidgets.QComboBox(objectName="energyUnit")
        self.unit.addItems([u for u, _, _ in UNITS])
        self.unit.setAccessibleName("Energy unit")
        self.unit.currentIndexChanged.connect(self._fill_table)
        units.addWidget(self.unit)
        v.addLayout(units)
        self.table = QtWidgets.QTableWidget(0, 2, objectName="energyTable")
        self.table.setHorizontalHeaderLabels(["Component", "Energy"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.table.setTabKeyNavigation(False)
        v.addWidget(self.table)
        self.levels_title = QtWidgets.QLabel("<b>Orbital energies</b>", objectName="groupHeading", visible=False)
        v.addWidget(self.levels_title)
        self.levels = LevelDiagram()
        self.levels.hide()
        v.addWidget(self.levels)
        self.gap = _label("")
        v.addWidget(self.gap)
        self.files_box = QtWidgets.QVBoxLayout()
        v.addLayout(self.files_box)
        self.parsed = parse_occ_log("")
        self._fill_table()

    # -- state
    def settings(self) -> dict:
        """The TOML values the form gives, unknown keys of a loaded file kept."""
        m, b = self.method.key(), self.basis.key()
        k = kind(m)
        s = {"threads": self.threads.value(), **{x: y for x, y in self.extra.items() if x not in MANAGED}}
        s.update({"input": self._xyz_ref(), "method": m, "basis": b, "charge": self.charge.value(),
                  "multiplicity": self.mult.value(), "spherical": True, "output": ["fchk"]})
        if self.mult.value() > 1 or self.unrestricted.isChecked():
            s["unrestricted"] = True
        if self.df.key():
            s["df-basis"] = self.df.key()
        if k == "dft":
            s.update(GRIDS[self.grid.currentIndex()][1])
        if self.soscf.isChecked():
            s["soscf"] = True
        if self.smear.value() > 0:
            s["orbital_smearing_sigma"] = self.smear.value()
        if self.memory.value() > 0:
            s["df_store_memory_mb"] = self.memory.value() * 1024
        if k == "correlated":
            s["ccsd_frozen_core"] = self.frozen.currentData()
            if self.backend.currentData() == "df":
                s["ccsd_backend"] = "df"
                s["ri-basis"] = self.ri.key() or aux_default(b, m, self.share, self._zs())
            if self.cc_mem.value() != 1.0:
                s["ccsd_max_memory_gb"] = self.cc_mem.value()
            if self.local.isChecked() and m in ("ccsd", "ccsd(t)"):
                s["ccsd_local"] = True
        if k == "ci":
            if self.ci_orb.value():
                s.update(ci_active_orbitals=self.ci_orb.value(), ci_active_electrons=self.ci_el.value())
            s.update(ci_roots=self.ci_roots.value(), ci_root=self.ci_root.value())
        if k == "td":
            s.update(td_roots=self.td_roots.value(), td_root=self.td_root.value())
            if m in ("tda", "tddft"):
                s["td_functional"] = self.td_func.currentData()
            if self.td_triplet.isChecked():
                s["td_triplet"] = True
            if self.td_relaxed.isChecked():
                s["td_relaxed"] = True
        if "_top" in self.extra:
            s["_top"] = self.extra["_top"]
        return s

    def _zs(self):
        return sorted(set(int(z) for z in self.mol.z)) if self.mol is not None else None

    def _xyz_ref(self):
        if self.xyz is None:
            return ""
        return self.xyz.name if self.toml is None or self.xyz.parent == self.toml.parent else str(self.xyz)

    def toml_path(self):
        if self.toml is not None:
            return self.toml
        return self.xyz.with_suffix(".toml") if self.xyz else None

    def wavefunction(self):
        if self.xyz is None:
            return None
        return wavefunction_path(self.settings(), self.toml_path(), self.xyz)

    def problems(self) -> list[str]:
        s = self.settings()
        out = validate({**s, "_share": self.share}, self.mol)
        if self.do_ff.isChecked():
            if not self.cif.text().strip():
                out.append("Form factors need the crystal structure (.cif).")
            elif not Path(self.cif.text().strip()).is_file():
                out.append(f"The CIF {self.cif.text().strip()} does not exist.")
            if self.hkl.text().strip() and not Path(self.hkl.text().strip()).is_file():
                out.append(f"The reflection file {self.hkl.text().strip()} does not exist.")
        return out

    def jobs(self, write=True) -> list[dict]:
        """[{"title", "argv", "cwd"}] in order, the follow-ups with "needs": the wavefunction the first one writes;
        writes the input file the first one reads (unless write is False)."""
        s, toml = self.settings(), self.toml_path()
        cwd, stem = toml.parent, self.xyz.stem
        if write:
            if self.unsaved is not None:
                self._write_xyz()
            write_input(toml, s)
        tag = f"{method_name(s['method'])}/{s['basis']}"
        rel = lambda p: Path(p).name if Path(p).parent.resolve() == cwd.resolve() else str(p)
        argv = ["-occ", toml.name]
        if self.do_ff.isChecked():
            argv += ["-cif", rel(self.cif.text().strip())]
            argv += ["-hkl", rel(self.hkl.text().strip())] if self.hkl.text().strip() else ["-dmin", f"{self.dmin.value():g}"]
            if s["charge"] or s["multiplicity"] != 1:
                argv += ["-charge", str(s["charge"]), "-mult", str(s["multiplicity"])]
        out = [{"title": f"OCC {tag}: {self.xyz.name}", "argv": argv + ["-out", f"{stem}_occ.log"], "cwd": cwd}]
        wfn = self.wavefunction()
        if wfn is not None and self.do_maps.isChecked():
            out.append({"title": f"Density and ESP maps: {wfn.name}", "cwd": cwd, "needs": wfn,
                        "argv": ["-wfn", rel(wfn), "-rho", "-esp", "-resolution", f"{self.res.value():g}",
                                 "-radius", f"{self.radius.value():g}", "-out", f"{stem}_maps.log"]})
        if wfn is not None and self.do_basins.isChecked():
            out.append({"title": f"Bonding analysis: {wfn.name}", "cwd": cwd, "needs": wfn,
                        "argv": ["-eli_analysis", rel(wfn), "-acc", "2", "-out", f"{stem}_basins.log"]})
        return out

    def set_structure(self, s, note="", whole=True, folder=None):
        """Use a structure the app shows (`note`: what it is, for the panel): a whole .xyz is taken as it is; anything
        else (part of it, a crystal's molecule) becomes <stem>_occ.xyz next to its source (or in `folder`), written
        when the jobs are."""
        src = Path(s.source)
        if src.suffix.lower() == ".xyz" and folder is None and whole:
            return self.set_xyz(src, s, note)
        self.set_xyz(Path(folder or src.parent) / f"{src.stem}_occ.xyz", s, note)
        self.unsaved = s

    def _write_xyz(self):
        s, self.unsaved = self.unsaved, None
        lines = [str(len(s.z)), f"from {Path(s.source).name}"] + [
            f"{BY_Z[int(z)][0]:<3}{x / ANGSTROM:14.8f}{y / ANGSTROM:14.8f}{w / ANGSTROM:14.8f}" for z, (x, y, w) in zip(s.z, s.xyz)]
        self.xyz.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def set_xyz(self, path, structure=None, note=""):
        self.xyz, self.toml, self.unsaved = Path(path), None, None
        try:
            self.mol = structure or load_structure(path)
            msg = None
        except (OSError, ValueError) as e:
            self.mol, msg = None, str(e)
        n = len(self.mol.z) if self.mol is not None else 0
        crystal = self.mol is not None and self.mol.cell is not None
        self.slot_label.setText(msg or (f"{self.xyz.name} · {note}" if note else f"{self.xyz.name} · {n} atoms") + (" (atoms as in the crystal file: complete the molecule first)" if crystal else ""))
        self.slot_label.setToolTip(str(self.xyz))
        self._changed()
        self.structureChanged.emit(self.mol)

    def structure(self):
        """The molecule the calculation is for, or None."""
        return self.mol

    def load_input(self, path):
        s = read_input(path)
        path = Path(path)
        self.extra = dict(s)
        xyz = Path(s.get("input", ""))
        self.set_xyz(xyz if xyz.is_absolute() else path.parent / xyz)
        self.toml = path
        w = [self.charge, self.mult, self.method, self.basis, self.df, self.ri, self.grid, self.threads]
        for x in w:
            x.blockSignals(True)
        self.charge.setValue(int(s.get("charge", 0)))
        self.mult.setValue(int(s.get("multiplicity", 1)))
        self.method.set_key(str(s.get("method", "hf")).lower())
        self.basis.set_key(str(s.get("basis", "def2-svp")).lower())
        self.df.set_key(s.get("df-basis", ""))
        self.ri.set_key(s.get("ri-basis", ""))
        self.threads.setValue(int(s.get("threads", self.threads.value())))
        grid = {k: s[k] for k in GRID_KEYS if k in s}
        level = next((i for i, (_, g) in enumerate(GRIDS) if g == grid), None)
        if level is not None:
            self.grid.setCurrentIndex(level)
            for k in grid:
                self.extra.pop(k)
        for x in w:
            x.blockSignals(False)
        self.unrestricted.setChecked(bool(s.get("unrestricted")) and int(s.get("multiplicity", 1)) == 1)
        self.soscf.setChecked(bool(s.get("soscf")))
        self.smear.setValue(float(s.get("orbital_smearing_sigma", 0)))
        self.memory.setValue(float(s.get("df_store_memory_mb", 0)) / 1024)
        self.frozen.setCurrentIndex(max(self.frozen.findData(int(s.get("ccsd_frozen_core", -1))), 0))
        self.backend.setCurrentIndex(max(self.backend.findData(s.get("ccsd_backend", "exact")), 0))
        self.cc_mem.setValue(float(s.get("ccsd_max_memory_gb", 1.0)))
        self.local.setChecked(bool(s.get("ccsd_local")))
        for key, wd in (("ci_active_orbitals", self.ci_orb), ("ci_active_electrons", self.ci_el), ("ci_roots", self.ci_roots),
                        ("ci_root", self.ci_root), ("td_roots", self.td_roots), ("td_root", self.td_root)):
            if key in s:
                wd.setValue(int(s[key]))
        self.td_triplet.setChecked(bool(s.get("td_triplet")))
        self.td_relaxed.setChecked(bool(s.get("td_relaxed")))
        if "td_functional" in s:
            self.td_func.setCurrentIndex(max(self.td_func.findData(s["td_functional"]), 0))
        self.preset_group.button(len(PRESETS)).setChecked(True)
        self._changed()

    def save_input(self, path):
        write_input(path, self.settings())

    # -- results
    def update_from_log(self, text=""):
        """While a run goes: `text` is new -out log output; the iterations come from NoSpherA2_OCC.log beside the job."""
        self.outlog += text
        if self.started and (p := self.toml_path()) and (f := p.parent / OCC_LOG).is_file() and f.stat().st_mtime >= self.started - 1:
            with open(f, "rb") as h:
                if h.seek(0, 2) < self.occ_read:  # rewritten by a new run
                    self.occ_text, self.occ_read = "", 0
                h.seek(self.occ_read)
                data = h.read()
            self.occ_read += len(data)
            self.occ_text += data.decode(errors="replace").replace("\r\n", "\n")
        r = self.parsed = parse_occ_log(self.occ_text + "\n" + self.outlog)
        self.plot.set_data(r["iterations"], r["converged"])
        self.plot.show()
        if r["iterations"] and not r["error"]:
            n, e = r["iterations"][-1][:2]
            self._banner("info", f"Iteration {n}: E = {e:.8f} Eh" + (" · converged" if r["converged"] else ""))
        self._fill_table()

    def show_results(self, job: dict):
        """A finished job record of the Runner/JobQueue: the OCC job fills energies, plot and orbitals; every job adds its files."""
        argv, failed = job.get("argv", []), bool(job.get("code") or job.get("crashed"))
        if argv[:1] == ["-occ"]:
            cwd = Path(job["cwd"])
            try:
                out = Path(job["log"]).read_text(errors="replace") if job.get("log") else self.outlog
            except OSError:
                out = self.outlog
            occ = (cwd / OCC_LOG).read_text(errors="replace") if (cwd / OCC_LOG).is_file() else ""
            r = self.parsed = parse_occ_log(occ + "\n" + out)
            self.plot.set_data(r["iterations"], r["converged"])
            self._fill_table()
            if failed:
                self._banner("error", "The calculation failed: " + (job.get("error") or r["error"] or "see the log."))
            else:
                its = len(r["iterations"])
                tot = f"E = {r['total']:.8f} Eh" if r["total"] is not None else "no SCF energy in the log"
                self._banner("success", f"Converged in {its} iterations, {tot}"
                             + (f" · {r['functions']} basis functions" if r["functions"] else "")
                             + (f" · {job['ended'] - job['started']:.1f} s" if job.get("ended") and job.get("started") else ""))
            wfn = self.wavefunction() if self.xyz else None
            d = None
            if wfn is not None and wfn.suffix == ".fchk" and wfn.is_file() and not failed:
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
        elif failed:
            self._banner("warning", f"{job.get('title') or argv[0]} failed: {job.get('error') or 'see the log.'}")
        for o in job.get("outputs", []):
            if Path(o["path"]).suffix.lower() in (".log", ".toml", ".xyz"):  # logs are in the app's Log tab
                continue
            if all(str(o["path"]) != str(f["path"]) for f in self.files):
                self.files.append(o)
        self.ran = True
        self._fill_files()
        self._changed()

    def _banner(self, kind_, text):
        self.banner.setText(text)
        _set_prop(self.banner, "kind", kind_)

    def _fill_table(self, *_):
        r, (unit, f, fmt) = self.parsed, UNITS[self.unit.currentIndex()]
        rows = [(label, r["components"][k]) for k, label in COMPONENTS if k in r["components"]]
        if r["total"] is not None:
            rows.append(("Total SCF energy", r["total"]))
        rows += [(f"E({k})", v) for k, v in r["correlation"].items()]
        rows += [(f"Excitation {x['root']} (f = {x['f']:.4f})", x["hartree"]) for x in r["excitations"]]
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels(["Component", f"Energy ({unit})"])
        for i, (label, v) in enumerate(rows):
            a, b = QtWidgets.QTableWidgetItem(label), QtWidgets.QTableWidgetItem(fmt.format(v * f))
            b.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            b.setToolTip(f"{v:.10f} Eh")
            if label.startswith("Total"):
                for x in (a, b):
                    ft = x.font()
                    ft.setBold(True)
                    x.setFont(ft)
            self.table.setItem(i, 0, a)
            self.table.setItem(i, 1, b)
        h = self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(len(rows))) + 4
        self.table.setFixedHeight(max(h, self.table.horizontalHeader().height() + 30))
        self.table.setVisible(bool(rows))

    def _fill_files(self):
        while self.files_box.count():
            item = self.files_box.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        if not self.files:
            return
        self.files_box.addWidget(QtWidgets.QLabel("<b>Files</b>", objectName="groupHeading"))
        for o in self.files:
            row = QtWidgets.QFrame(objectName="resultRow")
            h = QtWidgets.QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            name = Path(o["path"]).name
            lab = _label(f"{o.get('label') or o['kind']}: {name}", "outputLabel")
            lab.setToolTip(str(o["path"]))
            h.addWidget(lab, 1)
            if o["kind"] in ("cube", "wavefunction", "surface"):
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
        for text, wf in (("Use this wavefunction for form factors", "tsc_hkl"), ("Draw maps of this wavefunction", "maps"),
                         ("Bonding analysis of this wavefunction", "basins")):
            b = QtWidgets.QPushButton(text, objectName="nextButton")
            b.setStyleSheet("text-align: left; padding: 4px 8px;")
            b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, wf=wf: self.nextRequested.emit(wf, {"wfn": str(wfn)}))
            self.files_box.addWidget(b)

    # -- reactions
    def _browse_xyz(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose a molecule", "", "XYZ geometry (*.xyz)")
        if p:
            self.set_xyz(p)

    def _load_dialog(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load OCC input", "", "OCC input (*.toml)")
        if p:
            try:
                self.load_input(p)
            except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
                self.problem.setText(f"Could not read {Path(p).name}: {e}")

    def _save_dialog(self):
        start = str(self.toml_path() or "occ.toml")
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save OCC input", start, "OCC input (*.toml)")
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

    def _spin_changed(self, *_):
        self._changed()

    def _emit_run(self):
        if self.problems():
            return
        jobs = self.jobs()
        self.started, self.outlog, self.files = time.time(), "", []
        self.occ_text, self.occ_read = "", 0
        self.parsed = parse_occ_log("")
        self.plot.set_data([], False)
        self.levels.set_data(None)
        self._fill_files()
        self._banner("info", "Running…")
        self.runRequested.emit(jobs)

    def _changed(self, *_):
        m, b = self.method.key(), self.basis.key()
        k = kind(m)
        for key, box in self.sections.items():
            box.setVisible(key == k)
        for w, on in ((self.ri, k == "correlated"), (self.ri_label, k == "correlated"), (self.grid, k == "dft"), (self.grid_label, k == "dft")):
            w.setVisible(on)
        zs = self._zs()
        self.df.rename(0, f"automatic ({aux_default(b, 'hf', self.share)})")
        self.ri.rename(0, f"automatic ({aux_default(b, m, self.share, zs)})")
        if self.mol is not None:
            n = electrons(self.mol, self.charge.value(), b, self.share)
            self.electrons.setText(spin_text(n, self.mult.value()))
        else:
            self.electrons.setText("")
        unres = self.mult.value() > 1 or self.unrestricted.isChecked()
        self.spin_note.setText(("Unrestricted (UHF/UKS): set from the multiplicity." if self.mult.value() > 1 else
                                "Unrestricted, as ticked under Advanced." if unres else "Restricted: closed shell.")
                               if k in ("hf", "dft") else "Closed-shell reference (restricted).")
        try:
            self.estimate.setText(estimate(self.mol, b, m, self.share)["text"] if self.mol is not None
                                  and basis_elements(b, self.share) is not None else "")
        except (KeyError, ValueError):
            self.estimate.setText("")
        problems = self.problems()
        mol = [p for p in problems if "molecule" in p or "electron" in p or "multiplicity" in p.lower()]
        self.method_problem.setText("\n".join(p for p in problems if p not in mol and "Form factors" not in p and "CIF" not in p
                                              and "reflection file" not in p))
        self.problem.setText("\n".join(problems))
        self.run_btn.setEnabled(not problems)
        _set_prop(self.slot, "state", "empty" if self.xyz is None else "problem" if self.mol is None or mol else "ok")
        wfn = self.wavefunction()
        for cb in (self.do_maps, self.do_basins):
            cb.setEnabled(k != "correlated")
        self.follow_note.setText("A correlated density is used for form factors only: maps and bonding analysis need an "
                                 "HF, DFT, CI or excited-state wavefunction." if k == "correlated" else "")
        self.follow_note.setVisible(k == "correlated")
        if self.xyz is not None:
            what = {"hf": "Hartree-Fock", "dft": "DFT", "correlated": "correlated", "ci": "CI", "td": "excited-state"}[k]
            text = f"OCC computes the {what} wavefunction of {self.xyz.name} with {method_name(m)}/{b}"
            text += f" and writes {wfn.name}." if wfn else "; the density stays in memory."
            if self.do_ff.isChecked():
                text += " NoSpherA2 then computes the form factors (experimental.tscb) in the same run."
            steps = [x for x, cb in (("density and ESP maps", self.do_maps), ("the bonding analysis", self.do_basins))
                     if cb.isChecked() and cb.isEnabled()]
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
        self.steps[1][1].setText(f"{method_name(m)}/{b}")
