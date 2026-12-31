"""The XCW settings file of -do_XCW: its grammar (options::loadXCWsettings in .nosphera2/Src/core/options_parse.cpp)
and a guided form over it.

Grammar: one stream of whitespace-separated tokens. Keywords are case-insensitive, values keep their case. There are
no comments: any token that is not a keyword stops NoSpherA2 ("Unknown keyword"). The last of repeated keywords counts.
`extinction` and `broken_symmetry` take a variable number of tokens and end at the next keyword; `weight` takes
numbers while the next token starts like one. The values dict holds only what the file says, keyed by lower-case
keyword; the four groups of exclusive keywords are one key each (method, target, convergence, damping), and
nocluster_symmetry is cluster_symmetry = False."""
import functools, math, re
from pathlib import Path
from PySide6 import QtCore, QtWidgets

# shortcut: the orbital sets of .nosphera2/BasisSetGenerator/basis_sets (*-basis.csv); re-read when that list changes
ORBITAL_BASES = ["STO-3G", "3-21G", "6-31G(d,p)", "6-311G(d,p)", "6-311++G(2d,2p)", "def2-SVP", "def2-TZVP", "def2-TZVPD",
                 "def2-TZVPP", "def2-TZVPPD", "cc-pVDZ", "cc-pVTZ", "cc-pVQZ", "jorge-DZP", "jorge-TZP", "jorge-DZP-DKH",
                 "jorge-TZP-DKH", "x2c-SVPall", "x2c-TZVPall", "x2c-TZVPPall"]
FIT_BASES = ["def2-universal-jkfit", "def2-universal-jfit", "def2-sv(p)-jkfit", "cc-pvtz-jkfit", "cc-pvqz-jkfit", "cc-pv5z-jkfit"]

CHOICES = {
    "method": [("rhf", "Restricted (RHF)"), ("uhf", "Unrestricted (UHF)"), ("rohf", "Restricted open-shell (ROHF, experimental)")],
    "target": [("f", "F"), ("f2", "F²")],
    "convergence": [("sloppy", "Sloppy"), ("normal", "Normal"), ("tight", "Tight"), ("very_tight", "Very tight")],
    "damping": [("slow_conv", "Slow and safe (strong damping)"), ("normal_conv", "Normal"), ("fast_conv", "Fast (no damping, no shift)")],
    "weight_rescale": [("on", "On"), ("off", "Off")],
}
CHOICE_OF = {kw: key for key, opts in CHOICES.items() if key != "weight_rescale" for kw, _ in opts}
# convergence preset -> conv, conv_diis, gradient, maxp_diff, rmsp_diff; damping preset -> damp, shift, diis_damping, diis_shift
CONV_PRESETS = {"sloppy": (3e-5, 1e-4, 5e-4, 1e-4, 1e-5), "normal": (1e-6, 1e-5, 7e-5, 1e-5, 1e-6),
                "tight": (5e-7, 5e-6, 3e-5, 1e-6, 1e-7), "very_tight": (1e-7, 1e-6, 1e-5, 1e-7, 1e-8)}
DAMP_PRESETS = {"slow_conv": (0.8, 1.0, 1e-5, 1e-5), "normal_conv": (0.5, 0.5, 1e-3, 1e-2), "fast_conv": (None, None, None, None)}
CONV_KEYS, DAMP_KEYS = ("conv", "conv_diis", "gradient", "maxp_diff", "rmsp_diff"), ("damp", "shift", "diis_damping", "diis_shift")

# key, kind, section, label, default (None: none / from a preset), help
KEYWORDS = [
    ("basis_set", "basis", "Model", "Basis set", None, "Orbital basis from NoSpherA2's built-in library. Required. XCW applies no ECP: def2 sets beyond Kr are refused unless per-element bases are given."),
    ("charge", "int", "Model", "Total charge", 0, "Total charge of the model."),
    ("mult", "int", "Model", "Spin multiplicity", 1, "2S + 1: 1 for a closed shell, 2 for one unpaired electron."),
    ("method", "choice", "Model", "Hartree-Fock type", "rhf", "Restricted, unrestricted or restricted open-shell Hartree-Fock. ROHF is highly experimental."),
    ("params", "int", "Model", "Refined parameters", 1, "Number of refined parameters, subtracted from the reflection count in the goodness of fit. Without it NoSpherA2 warns and uses 1."),
    ("target", "choice", "Model", "Fit against", "f", "Fit against the structure factors F or the intensities F²."),
    ("grown", "flag", "Model", "Grown molecule", False, "The model is a grown molecule (given with -xyz) rather than the asymmetric unit."),
    ("cluster_symmetry", "flag", "Model", "Keep the crystal symmetry of the grown molecule", True, "Only with a grown molecule that whole space-group operations map onto itself: density, criterion, orbitals and form factors keep these operations. Without it equivalent atoms can drift apart, which lowers the criterion wrongly. Older NoSpherA2 versions fit without it and refuse the keyword nocluster_symmetry, which is written when this is unticked."),
    ("start", "float", "Lambda scan", "First lambda", 0.0, "Lambda of the first step; 0 is the plain Hartree-Fock wavefunction."),
    ("end", "float", "Lambda scan", "Last lambda", 1.0, "Lambda of the last step, inclusive."),
    ("step_size", "float", "Lambda scan", "Step", 0.01, "Lambda increment between steps."),
    ("convergence", "choice", "Convergence", "SCF convergence", "normal", "How tightly each SCF step is converged; the individual thresholds are under Advanced."),
    ("damping", "choice", "Convergence", "Damping", "normal_conv", "Damping and level shift for difficult SCF cases; the individual values are under Advanced."),
    ("max_iter", "int", "Convergence", "Iterations per step", 100, "Maximum SCF iterations per lambda step."),
    ("save_eri", "path", "Performance and restart", "Save integrals to", None, "Write the stored two-electron integrals to this file, for later scans of the same structure and basis."),
    ("read_eri", "path", "Performance and restart", "Read integrals from", None, "Reuse saved two-electron integrals; a file of another basis or geometry is ignored and they are built anew."),
    ("load_wfn", "flag", "Performance and restart", "Restart from a wavefunction", False, "Start the first lambda from a wavefunction you choose in the task (“Start wavefunction”), e.g. NA2_0940000.fchk of an earlier scan; set “First lambda” to where the scan should go on."),
    ("guess_basis", "basis", "Performance and restart", "Guess basis", None, "Start the first lambda from a Hartree-Fock converged in this smaller basis."),
    ("df_basis", "fitbasis", "Performance and restart", "Density fitting basis", None, "Density-fit the Fock build with this auxiliary basis, e.g. def2-universal-jkfit."),
    ("hessian_df_basis", "fitbasis", "Performance and restart", "Hessian fitting basis", None, "Density-fit only the second-order (SOSCF/TRAH) Hessian products; the result stays exact. Empty is automatic: exact while the integrals fit in memory, else def2-universal-jkfit. 'none' keeps them exact."),
    ("i_double", "flag", "Performance and restart", "Double-precision I-tensor", False, "The I-tensor arithmetic (the grid's AO values and block products) in double precision, always on the processor. Unticked it runs in single precision: on the graphics card when one is used, otherwise on the processor."),
    ("conv", "float", "SCF thresholds", "Target change", None, "Change of energy + lambda x criterion that counts as converged."),
    ("conv_diis", "float", "SCF thresholds", "DIIS error", None, "DIIS error that counts as converged."),
    ("gradient", "float", "SCF thresholds", "Orbital gradient", None, "Orbital gradient that counts as converged."),
    ("maxp_diff", "float", "SCF thresholds", "Largest density change", None, "Largest change of the density matrix that counts as converged."),
    ("rmsp_diff", "float", "SCF thresholds", "RMS density change", None, "RMS change of the density matrix that counts as converged."),
    ("damp", "float", "SCF thresholds", "Damping factor", None, "Density damping factor."),
    ("shift", "float", "SCF thresholds", "Level shift", None, "Level shift in Hartree."),
    ("diis_damping", "float", "SCF thresholds", "Damping off below", None, "DIIS error below which damping is switched off."),
    ("diis_shift", "float", "SCF thresholds", "Shift off below", None, "DIIS error below which the level shift is switched off."),
    ("diis_size", "int", "SCF method", "DIIS history", 8, "Fock matrices DIIS extrapolates over."),
    ("nodiis", "flag", "SCF method", "No DIIS", False, "Roothaan steps where DIIS would extrapolate."),
    ("nososcf", "flag", "SCF method", "No SOSCF", False, "Go from DIIS straight to TRAH."),
    ("notrah", "flag", "SCF method", "No TRAH", False, "Use SOSCF where TRAH would take over."),
    ("soscf", "flag", "SCF method", "SOSCF (ignored)", False, "Accepted and ignored: SOSCF is on unless 'No SOSCF' is ticked."),
    ("stability_check", "flag", "SCF method", "Stability check", False, "At every converged step look for a lower solution along the lowest orbital Hessian eigenvector and follow it."),
    ("broken_symmetry", "float", "SCF method", "Broken-symmetry angle", None, "Closed-shell UHF only: mix the alpha HOMO and LUMO of the guess by this angle in degrees (0 to 90), so that the fit can reach a solution with different alpha and beta orbitals. Empty: 5 for UHF with multiplicity 1, otherwise off. 0 switches it off. Older NoSpherA2 versions: off when empty, and 0 is refused."),
    ("check_hessian", "flag", "SCF method", "Check Hessian", False, "Finite-difference check of the Hessian product on the first second-order step, written to SCF.log."),
    ("weighted", "flag", "Fit details", "Weighted criterion", False, "Fit the 1/|H|²-weighted residual self-energy criterion instead of the classical goodness of fit."),
    ("i_sigma", "float", "Fit details", "I/σ cutoff", 2.0, "Only reflections with I/σ(I) at or above this enter the fit and the scale."),
    ("weight", "tokens", "Fit details", "Weighting scheme", "sigma", "[robust] sigma | unit | stl a | shelx a b | shelx_opt a0 b0 | chebyshev A0 [A1 ..] | chebyshev_opt n; robust takes Tukey's c last (default 6)."),
    ("weight_rescale", "choice", "Fit details", "Rescale weights", "on", "Multiply the weights once so the scan's criterion starts at 1."),
    ("extinction", "tokens", "Fit details", "Extinction", None, "<model> [iso|aniso] [fixed] [start]: model shelx, bc_gaussian or bc_lorentzian; refined from 1e-4 unless told otherwise; aniso may start from six tensor values."),
    ("wavelength", "float", "Fit details", "Wavelength (Å)", None, "Overrides the wavelength from the CIF."),
    ("mask", "flag", "Fit details", "Solvent mask", False, "Add the solvent-mask contribution from the -mask .fab file."),
    ("basis_overrides", "path", "Fit details", "Per-element bases", None, "BSE JSON file of replacement bases per element, relative to the settings file."),
    ("gaussian_halt", "flag", "Output", "Suggest where to stop", False, "Test the residuals of the strong reflections for normality at each lambda and recommend a halting lambda."),
    ("strong_cutoff", "float", "Output", "Strong reflection cutoff", 3.0, "|F|/σ above which a reflection counts as strong for the halting test."),
    ("nbo", "flag", "Output", "Write NBO input", False, "Also write NA2_<lambda>.47 for every lambda."),
]
KIND = {k[0]: k[1] for k in KEYWORDS}
DEFAULT = {k[0]: k[4] for k in KEYWORDS}
ADVANCED = ("SCF thresholds", "SCF method", "Fit details", "Output")
EXT_MODELS = {"shelx": "shelx", "zachariasen": "shelx", "bc_gaussian": "bc_gaussian", "becker_coppens_gaussian": "bc_gaussian",
              "gaussian": "bc_gaussian", "bc_lorentzian": "bc_lorentzian", "becker_coppens_lorentzian": "bc_lorentzian",
              "lorentzian": "bc_lorentzian"}
WEIGHT_COUNTS = {"sigma": 0, "unit": 0, "stl": 1, "shelx": 2, "shelx_opt": 2, "chebyshev": -1, "chebyshev_opt": 1}
KEYWORD_SET = set(KIND) - {"method", "target", "convergence", "damping"} | set(CHOICE_OF) | {"nocluster_symmetry"}  # what NoSpherA2 knows


class _Stream:
    def __init__(self, text):
        self.text, self.pos, self.back = text, 0, []

    def skip(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def word(self):
        if self.back:
            return self.back.pop()
        self.skip()
        start = self.pos
        while self.pos < len(self.text) and not self.text[self.pos].isspace():
            self.pos += 1
        return self.text[start:self.pos] or None

    def quoted(self):  # std::quoted(path, '"', '\0')
        if self.skip() != '"':
            return self.word()
        end = self.text.find('"', self.pos + 1)
        if end < 0:
            end = len(self.text)
        word, self.pos = self.text[self.pos + 1:end], end + 1
        return word


def _number(kind, text, key):
    try:
        return int(text) if kind == "int" else float(text)
    except (TypeError, ValueError):
        raise ValueError(f"Expected {'a whole number' if kind == 'int' else 'a number'} after '{key}'") from None


def _extinction(s):
    model, aniso, fixed, starts = None, False, False, []
    while (t := s.word()) is not None:
        low = t.lower()
        if low in ("aniso", "anisotropic", "iso", "isotropic"):
            aniso = low.startswith("aniso")
        elif low in ("fixed", "fix"):
            fixed = True
        elif low in EXT_MODELS:
            model = EXT_MODELS[low]
        elif low in KEYWORD_SET:
            s.back.append(t)
            break
        else:
            _number("float", t, "extinction")
            starts.append(t)
    if model is None:
        raise ValueError("Expected a model (shelx, bc_gaussian or bc_lorentzian) after 'extinction'")
    if len(starts) == 6 and not aniso:
        raise ValueError("Six extinction start values are the anisotropic tensor and need 'aniso'")
    if len(starts) not in (0, 1, 6):
        raise ValueError(f"Expected 1 or 6 extinction start values, got {len(starts)}")
    return " ".join([model] + ["aniso"] * aniso + ["fixed"] * fixed + starts)


def _weight(s):
    words = [(s.word() or "").lower()]
    if words[0] == "robust":
        words.append((s.word() or "").lower())
    robust, scheme = words[0] == "robust", words[-1]
    n = WEIGHT_COUNTS.get(scheme)
    if n is None:
        raise ValueError(f"Unknown weight '{scheme}', expected [robust] sigma, unit, stl, shelx, shelx_opt, chebyshev or chebyshev_opt")
    p = []
    while s.skip()[:1] in tuple("0123456789-+."):
        words.append(s.word())
        p.append(_number("float", words[-1], "weight"))
    c = 6.0
    if robust and ((n < 0 and len(p) > 1) or (n >= 0 and len(p) == n + 1)):
        c = p.pop()
    elif robust and n < 0:
        p = []
    if (n >= 0 and len(p) != n) or (n < 0 and not p):
        raise ValueError(f"Wrong number of values after 'weight {' '.join(words[:1 + robust])}'")
    if (scheme in ("shelx", "shelx_opt") and min(p) < 0) or (scheme == "chebyshev_opt" and (p[0] < 1 or p[0] != int(p[0]))) or not c > 0:
        raise ValueError(f"Out-of-range value after 'weight {scheme}'")
    return " ".join(words)


def parse_settings(text) -> dict:
    """The keywords a settings text gives, as NoSpherA2 reads them; ValueError with its message otherwise."""
    s, values = _Stream(text), {}
    while (t := s.word()) is not None:
        kw = t.lower()
        if kw in CHOICE_OF:
            values[CHOICE_OF[kw]] = kw
        elif kw == "nocluster_symmetry":
            values["cluster_symmetry"] = False
        elif kw not in KIND:
            raise ValueError(f"Unknown keyword '{kw}'")
        elif KIND[kw] == "flag":
            values[kw] = True
        elif kw == "extinction":
            values[kw] = _extinction(s)
        elif kw == "weight":
            values[kw] = _weight(s)
        elif kw == "weight_rescale":
            v = (s.word() or "").lower()
            if v not in ("on", "off", "0", "1"):
                raise ValueError("Expected on or off after 'weight_rescale'")
            values[kw] = "on" if v in ("on", "1") else "off"
        elif kw == "broken_symmetry":
            values[kw] = 45.0
            t = s.word()
            if t is not None and t.lower() in KEYWORD_SET:
                s.back.append(t)
            elif t is not None:
                values[kw] = _number("float", t, kw)
                if not 0 <= values[kw] <= 90:
                    raise ValueError("Expected an angle of 0 (off) to 90 degrees after 'broken_symmetry'")
        elif kw == "basis_overrides":
            v = s.quoted()
            if not v:
                raise ValueError("Expected a JSON file after 'basis_overrides'")
            values[kw] = v
        elif KIND[kw] in ("int", "float"):
            values[kw] = _number(KIND[kw], s.word(), kw)
            if kw == "diis_size" and values[kw] < 1:
                raise ValueError("Expected a positive integer after 'DIIS_size'")
        else:
            v = s.word()
            if v is None:
                raise ValueError(f"Expected a value after '{kw}'")
            values[kw] = v
    if "basis_set" not in values:
        raise ValueError("Basis set name not specified in settings file! Aborting run!")
    return values


def read_settings(path) -> dict:
    return parse_settings(Path(path).read_text(encoding="utf-8", errors="replace"))


def format_settings(values: dict) -> str:
    lines = []
    for key, *_ in KEYWORDS:
        v = values.get(key)
        if key == "cluster_symmetry" and v is False:
            lines.append("nocluster_symmetry")
        if v is None or v is False:
            continue
        if key in CHOICE_OF.values() or v is True:
            lines.append(v if key in CHOICE_OF.values() else key)
        elif key == "basis_overrides" and any(c.isspace() for c in v):
            lines.append(f'{key} "{v}"')
        else:
            lines.append(f"{key} {v!r}" if isinstance(v, float) else f"{key} {v}")
    return "\n".join(lines) + "\n"


def write_settings(path, values: dict):
    Path(path).write_text(format_settings(values), encoding="utf-8")


def lambda_tag(lam) -> str:
    """NoSpherA2's file tag of a lambda (XCW_wrapper's lambda_tag): std::to_string without the point, padded to 7
    characters: 0 -> 0000000, 0.01 -> 0010000, 10 -> 10000000."""
    return f"{lam:f}".replace(".", "").ljust(7, "0")


def start_target(settings, cwd) -> Path:
    """The file the run reads its start orbitals from (load_wfn): NA2_<tag of the first lambda>.fchk in its folder."""
    return Path(cwd) / f"NA2_{lambda_tag(read_settings(settings).get('start', 0.0))}.fchk"


@functools.lru_cache(maxsize=16)
def _fchk_head(path, stamp):
    """{"z": [atomic numbers], "nbf", "shells": [shell types], "mo": bool} of an fchk, from its header blocks."""
    with open(path, "r", errors="replace") as f:
        text = f.read(4_000_000)  # every block the check needs comes before the orbitals
    def ints(name):
        m = re.search(rf"^{name}\s+I\s+N=\s*(\d+)\n", text, re.M)
        if not m:
            return None
        vals, pos = [], m.end()
        for line in text[pos:].splitlines():
            if len(vals) >= int(m[1]) or not re.fullmatch(r"[\s\d-]+", line):
                break
            vals += [int(v) for v in line.split()]
        return vals[:int(m[1])]
    nbf = re.search(r"^Number of basis functions\s+I\s+(\d+)", text, re.M)
    return {"z": ints("Atomic numbers"), "nbf": int(nbf[1]) if nbf else None, "shells": ints("Shell types"),
            "mo": re.search(r"^Alpha MO coefficients\s+R\s+N=", text, re.M) is not None}


def start_problem(fchk, settings, model) -> str | None:
    """Why `fchk` cannot start a run with these settings (load_wfn), or None. model: the Structure the fit runs on (the
    CIF's asymmetric unit, or the grown molecule), or None when it cannot be read: then only the file itself is checked.
    NoSpherA2 itself compares only the number of basis functions and the shells, and takes the orbitals of another
    molecule in the same basis silently."""
    name = Path(fchk).name
    try:
        values = read_settings(settings)
    except (OSError, ValueError):
        return None  # the settings slot reports its own problem
    if values.get("start", 0.0) < 0:
        return "A restart needs a first lambda of 0 or more."
    if Path(fchk).suffix.lower() != ".fchk":
        return f"{name} is not an .fchk file: the start wavefunction must be one (e.g. NA2_0940000.fchk of an earlier scan)."
    try:
        h = _fchk_head(str(fchk), Path(fchk).stat().st_mtime_ns)
    except OSError as e:
        return f"{name} cannot be read: {e.strerror or e}."
    if not h["z"] or not h["mo"] or h["nbf"] is None:
        return f"{name} holds no orbitals in the form NoSpherA2 reads (atomic numbers, basis functions, alpha orbitals)."
    if h["shells"] and any(t >= 2 for t in h["shells"]):
        return f"{name} has Cartesian d or f functions; XCW needs spherical ones."
    if model is not None:
        from collections import Counter
        from nosgui.structure import BY_Z
        z = [int(v) for v in model.z]
        if Counter(z) != Counter(h["z"]):
            formula = lambda zs: "".join(f"{BY_Z.get(k, (k,))[0]}{n if n > 1 else ''}" for k, n in sorted(Counter(zs).items()))
            return f"{name} is a wavefunction of {formula(h['z'])}, but the fit runs on {formula(z)}: not this molecule."
        if z != h["z"]:
            return f"{name} has the atoms of this molecule in another order than the fit: its orbitals would land on the wrong atoms."
    try:
        import numpy as np
        from nosgui.dusk import basis_functions
        from nosgui.structure import Structure
        want = basis_functions(Structure(np.array(h["z"]), np.zeros((len(h["z"]), 3)), None, Path(fchk)), values["basis_set"].lower())
    except (KeyError, ValueError, TypeError, AttributeError):
        want = None  # a basis the GUI has no counts for: NoSpherA2 checks it
    if want is not None and want != h["nbf"]:
        return (f"{name} has {h['nbf']} basis functions, but {values['basis_set']} gives {want} for its atoms: "
                "it was computed in another basis.")
    return None


def _cround(x):  # std::round: halves away from zero
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def lambdas(values: dict) -> list[float]:
    start, step = values.get("start", 0.0), values.get("step_size", 0.01)
    n = _cround((values.get("end", 1.0) - start) / step) + 1 if step else 0
    return [start + i * step for i in range(max(n, 0))]


def resolve(values: dict) -> dict:
    """Every setting as the run uses it: defaults filled in, presets applied, individual values over them."""
    r = {k: d for k, d in DEFAULT.items()} | values
    r |= {k: values.get(k, p) for k, p in zip(CONV_KEYS, CONV_PRESETS[r["convergence"]])}
    r |= {k: values.get(k, p) for k, p in zip(DAMP_KEYS, DAMP_PRESETS[r["damping"]])}
    r["lambdas"] = lambdas(values)
    return r


def steps_text(values: dict) -> str:
    ls = lambdas(values)
    if not ls:
        return "This runs no steps: the last lambda lies before the first."
    step = abs(values.get("step_size", 0.01))
    digits = max(2, -math.floor(math.log10(step)) if step else 2)
    shown = [f"{x:.{digits}f}" for x in (ls if len(ls) <= 4 else ls[:3])]
    if len(ls) > 4:
        shown += ["…", f"{ls[-1]:.{digits}f}"]
    return f"This runs {len(ls)} step{'s' * (len(ls) != 1)}: {', '.join(shown)}"


class XcwEditor(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("xcwEditor")
        self.fields, self.labels, self._loaded = {}, {}, set()
        page = QtWidgets.QWidget(objectName="xcwPage")
        column = QtWidgets.QVBoxLayout(page)
        boxes, row_labels = {}, []
        self.advanced = QtWidgets.QWidget(objectName="xcwAdvanced")
        adv = QtWidgets.QVBoxLayout(self.advanced)
        adv.setContentsMargins(0, 0, 0, 0)
        for key, kind, section, label, default, help_ in KEYWORDS:
            if section not in boxes:
                box = QtWidgets.QGroupBox(section, objectName="xcwSection")
                boxes[section] = QtWidgets.QFormLayout(box)
                boxes[section].setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
                if section == ADVANCED[0]:
                    self.toggle = QtWidgets.QToolButton(text="Advanced settings", checkable=True, objectName="xcwAdvancedToggle")
                    self.toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
                    self.toggle.setArrowType(QtCore.Qt.RightArrow)
                    self.toggle.toggled.connect(self._show_advanced)
                    column.addWidget(self.toggle)
                    column.addWidget(self.advanced)
                (adv if section in ADVANCED else column).addWidget(box)
            w = self._widget(key, kind, default)
            w.setObjectName(f"xcw_{key}")
            tip = f"{help_}\nKeyword: {key}" + ("    Default: on" if default is True else
                                               f"    Default: {self._text(default)}" if default not in (None, False) else "")
            w.setToolTip(tip)
            self.fields[key] = w
            self.labels[key] = label
            if section in ADVANCED:
                cell = QtWidgets.QWidget()
                v = QtWidgets.QVBoxLayout(cell)
                v.setContentsMargins(0, 0, 0, 0)
                v.setSpacing(1)
                v.addWidget(w)
                note = QtWidgets.QLabel(help_, wordWrap=True, objectName="xcwHelp")
                note.setStyleSheet("color: palette(placeholder-text); font-size: 9pt")
                v.addWidget(note)
                w = cell
            if kind == "flag":
                w.setToolTip(tip)
                boxes[section].addRow(w)
            else:
                row_labels.append(QtWidgets.QLabel(label, toolTip=tip, objectName="xcwLabel"))
                boxes[section].addRow(row_labels[-1], w)
            if key == "step_size":
                self.steps = QtWidgets.QLabel(wordWrap=True, objectName="xcwSteps")
                boxes[section].addRow(self.steps)
            if key == "max_iter":
                boxes[section].addRow(QtWidgets.QLabel("Individual thresholds are under Advanced settings.", wordWrap=True,
                                                       objectName="xcwHelp"))
        column.addStretch(1)
        width = max(l.sizeHint().width() for l in row_labels)  # one label column across the sections
        for l in row_labels:
            l.setMinimumWidth(width)
        self.advanced.hide()
        scroll = QtWidgets.QScrollArea(widgetResizable=True, objectName="xcwScroll")
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        self.write_all = QtWidgets.QCheckBox("Write all values, defaults included", objectName="xcwWriteAll")
        self.write_all.toggled.connect(self._edited)
        self.problem_label = QtWidgets.QLabel(wordWrap=True, objectName="problemLabel")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll, 1)
        lay.addWidget(self.write_all)
        lay.addWidget(self.problem_label)
        self._edited()

    def _widget(self, key, kind, default):
        if kind == "flag":
            w = QtWidgets.QCheckBox(self._label_of(key), checked=default)
            w.toggled.connect(self._edited)
        elif kind == "choice":
            w = QtWidgets.QComboBox()
            for kw, text in CHOICES[key]:
                w.addItem(text, kw)
            w.setCurrentIndex(w.findData(default))
            w.currentIndexChanged.connect(self._edited)
        elif kind in ("basis", "fitbasis"):
            w = QtWidgets.QComboBox(editable=True)
            w.addItems(ORBITAL_BASES if kind == "basis" else FIT_BASES + ["none"] * (key == "hessian_df_basis"))
            w.setCurrentIndex(-1)
            w.lineEdit().setPlaceholderText("required, e.g. def2-SVP" if key == "basis_set" else
                                           "automatic" if key == "hessian_df_basis" else "not used")
            w.editTextChanged.connect(self._edited)
        else:
            w = QtWidgets.QLineEdit(placeholderText="automatic" if key == "broken_symmetry" else "not set" if default is None else self._text(default))
            w.textChanged.connect(self._edited)
        return w

    def _label_of(self, key):
        return next(k[3] for k in KEYWORDS if k[0] == key)

    @staticmethod
    def _text(v):
        return "" if v is None else repr(v) if isinstance(v, float) else str(v)

    def _show_advanced(self, on):
        self.toggle.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)
        self.advanced.setVisible(on)

    def _raw(self, key):
        """(value or None, problem or None) of one field."""
        w, kind = self.fields[key], KIND[key]
        if kind == "flag":
            return w.isChecked(), None
        if kind == "choice":
            return w.currentData(), None
        text = (w.currentText() if isinstance(w, QtWidgets.QComboBox) else w.text()).strip()
        if not text:
            return None, None
        label = self.labels[key]
        try:
            if kind in ("int", "float"):
                v = _number(kind, text, key)
                if key == "broken_symmetry" and not 0 <= v <= 90:
                    return None, f"{label}: give an angle of 0 (off) to 90 degrees."
                if key in ("diis_size", "max_iter", "mult") and v < 1:
                    return None, f"{label} must be at least 1."
                return v, None
            if kind == "tokens":
                s = _Stream(text)
                v = (_extinction if key == "extinction" else _weight)(s)
                if s.word() is not None:
                    return None, f"{label}: '{text}' has more than NoSpherA2 reads here."
                return v, None
        except ValueError as e:
            if kind == "tokens":
                return None, f"{label}: {e}."
            return None, f"{label}: '{text}' is not {'a whole number' if kind == 'int' else 'a number'}."
        if any(c.isspace() for c in text) and key != "basis_overrides":
            return None, f"{label}: NoSpherA2 reads one word here, so the name cannot contain spaces."
        return text, None

    def _all(self, write_all):
        values = {}
        for key in self.fields:
            v, _ = self._raw(key)
            if v is None and write_all and KIND[key] != "flag":
                v = DEFAULT[key]
            if v is None or v is False and not DEFAULT[key]:
                continue
            # no flag at its default, also with write_all: an older NoSpherA2 stops at cluster_symmetry
            if v == DEFAULT[key] and key not in self._loaded and (not write_all or KIND[key] == "flag"):
                continue
            values[key] = v
        return values

    def values(self) -> dict:
        return self._all(self.write_all.isChecked())

    def problems(self) -> list[str]:
        out = [p for key in self.fields if (p := self._raw(key)[1])]
        if self._raw("basis_set")[0] is None:
            out.insert(0, "Choose a basis set: NoSpherA2 refuses a settings file without one.")
        r = resolve(self._all(False))
        if r["step_size"] <= 0:
            out.append("The lambda step must be above 0.")
        elif r["end"] < r["start"]:
            out.append("The last lambda lies before the first.")
        return out

    def load(self, path):
        values = read_settings(path)
        self._loaded = set(values)
        for key, w in self.fields.items():
            w.blockSignals(True)
            v = values.get(key, DEFAULT[key])
            if KIND[key] == "flag":
                w.setChecked(bool(v))
            elif KIND[key] == "choice":
                w.setCurrentIndex(w.findData(v))
            elif isinstance(w, QtWidgets.QComboBox):
                w.setEditText(values.get(key, ""))
            else:
                w.setText(self._text(values.get(key)))
            w.blockSignals(False)
        self._edited()

    def save(self, path):
        write_settings(path, self.values())

    def _edited(self, *_):
        values = self._all(False)
        r = resolve(values)
        for k in CONV_KEYS + DAMP_KEYS:
            self.fields[k].setPlaceholderText("off with this damping" if r[k] is None else f"preset: {self._text(r[k])}")
        self.fields["cluster_symmetry"].setEnabled(bool(r["grown"]))
        self.steps.setText(steps_text(values) if r["step_size"] > 0 else "The step must be above 0.")
        self.problem_label.setText("\n".join(self.problems()))
        self.changed.emit()
