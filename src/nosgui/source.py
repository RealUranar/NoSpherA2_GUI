"""Where a task's density comes from when it is not a wavefunction file: calculated now by DUSK (NoSpherA2's own SCF,
`-occ <stem>_<method>_<basis>.toml`, a stage run before the task) or predicted by a SALTED model (`-SALTED <model>` on the task's own
command). Pure, no Qt; workflow.py builds the panel and the command from it."""
import dataclasses, hashlib, json, os, re, shutil
from pathlib import Path

# (label, value) for the [scf] keys; each value was run on alanine (methods, def2-SVP) or water (bases, PBE0), and
# every basis is one the DUSK panel offers, i.e. checked fine by tools/check_dusk_basis.py (tests/test_source.py).
DUSK_METHODS = [("r2SCAN", "r2scan"), ("PBE0", "pbe0"), ("PBE", "pbe"), ("B3LYP", "b3lyp"), ("ωB97X", "wb97x"),
                ("Hartree-Fock", "hf")]
DUSK_BASES = [("def2-SVP", "def2-svp"), ("def2-TZVP", "def2-tzvp"), ("cc-pVDZ", "cc-pvdz"), ("cc-pVTZ", "cc-pvtz"),
              ("STO-3G (only for a quick test)", "sto-3g")]
# (label, DUSK's name of the solvent), from polar to hardly polar; dusk.SOLVENTS has more of them
DUSK_SOLVENTS = [("Vacuum (none)", "none"), ("Water", "water"), ("Acetonitrile", "acetonitrile"), ("Methanol", "methanol"),
                 ("Acetone", "acetone"), ("Dichloromethane", "dichloromethane"), ("Tetrahydrofuran", "tetrahydrofuran"),
                 ("Toluene", "toluene")]
MARK = "# Written by the NoSpherA2 GUI"  # a toml without it is the user's own: a stage never overwrites it, the DUSK panel keeps a copy


def dusk_name(xyz, method, basis, charge, mult, solvent="none") -> str:
    """<xyz stem>_<method>_<basis>[_q<charge>][_m<multiplicity>][_<solvent>]: runs with other settings never share a file."""
    parts = [Path(xyz).stem, method, basis] + [f"q{int(charge)}"] * (int(charge) != 0) + [f"m{int(mult)}"] * (int(mult) != 1) \
        + [solvent] * (solvent != "none")
    return re.sub(r"[^\w.+-]", "_", "_".join(parts))


def dusk_wfn(xyz, method, basis, charge, mult, cwd=None, solvent="none") -> Path:
    """The wavefunction the stage writes: <working folder>/<dusk_name>.owf.fchk (DUSK names it after the toml)."""
    return Path(cwd or Path(xyz).parent) / f"{dusk_name(xyz, method, basis, charge, mult, solvent)}.owf.fchk"


def dusk_stage(xyz, method, basis, charge, mult, cwd, solvent="none") -> dict:
    """{"path": the toml, "toml": its text, "argv", "wfn"} of the SCF that makes the task's wavefunction."""
    xyz, cwd = Path(xyz), Path(cwd)
    where = xyz.name if xyz.parent.resolve() == cwd.resolve() else xyz.resolve().as_posix()
    # the molecule's hash: another molecule under the same name (and an older time, as a copy keeps) is a new input
    mol = hashlib.sha256(xyz.read_bytes()).hexdigest()[:16] if xyz.is_file() else "none"
    from nosgui.dusk import exact_exchange, exchange
    # named where NoSpherA2 picks COSX: a wavefunction an older library made with fitted exchange is then not taken for this one
    cosx = exact_exchange(method) and exchange({"method": method, "df-basis": "def2-universal-jkfit"}) == "cosx"
    text = "\n".join([f"{MARK} (molecule {mol})", "[scf]", f"input = {json.dumps(where)}", f'method = "{method}"', f'basis = "{basis}"',
                      f"charge = {int(charge)}", f"multiplicity = {int(mult)}", "spherical = true", 'output = "fchk"',
                      'df-basis = "def2-universal-jkfit"', *['jk = "cosx"'] * cosx,
                      *[f'solvent = "{solvent}"', 'solvent_model = "cpcm"'] * (solvent != "none"), ""])
    path = cwd / f"{dusk_name(xyz, method, basis, charge, mult, solvent)}.toml"
    return {"path": path, "toml": text, "argv": ["-occ", path.name], "wfn": dusk_wfn(xyz, method, basis, charge, mult, cwd, solvent)}


def foreign_toml(stage) -> bool:
    """The stage's toml is there and this app did not write it:writing ours would destroy it."""
    p = stage["path"]
    return p.is_file() and not p.read_text(encoding="utf-8", errors="replace").startswith(MARK)


def keep_own(path) -> Path | None:
    """Before the user's own toml is replaced, that file is copied to earlier_<name>_<n>.toml; returns the copy."""
    if not foreign_toml({"path": path}):
        return None
    n = 1
    while (kept := path.with_name(f"earlier_{path.stem}_{n}.toml")).exists():
        n += 1
    return Path(shutil.copy2(path, kept))


def reusable(stage, xyz) -> bool:
    """The wavefunction from the same input is there and newer than the molecule: the SCF need not run again."""
    p, w = stage["path"], stage["wfn"]
    return p.is_file() and w.is_file() and w.stat().st_mtime >= max(Path(xyz).stat().st_mtime, p.stat().st_mtime) \
        and p.read_text(encoding="utf-8", errors="replace") == stage["toml"]


def write_stage(stage):
    stage["path"].write_text(stage["toml"], encoding="utf-8", newline="\n")


def cif_molecule(cif):
    """(xyz text, what it holds, a warning or "") of the complete molecule(s) of a CIF's asymmetric unit, built as
    "From 3D view" builds a crystal's (crystal.complete_molecules: every molecule of the asymmetric unit made whole,
    atoms on special positions once). ValueError with a plain sentence when the CIF cannot give one."""
    from nosgui import crystal as X
    from nosgui.dusk import xyz_text
    name = Path(cif).name
    try:
        c = X.read_crystal(cif)
        if X.parts(c):
            raise ValueError(f"{name} has disorder parts: one molecule cannot hold them all. The task for those is "
                             "“Form factors for disorder and several molecules”.")
        s, o = X.complete_molecules(c)
    except OSError as e:
        raise ValueError(f"{name} cannot be read: {e.strerror or e}.") from e
    if not len(s.z):
        raise ValueError(f"{name} holds no atoms.")
    k, sym = len(set(o.mol.tolist())), int(((o.op != 0) | o.cell.any(1)).sum())
    note = f"{len(s.z)} atoms" + f", {k} molecules" * (k > 1) + f", {sym} of them placed by symmetry" * (sym > 0)
    warn = f"{name} has no hydrogen atoms: add them before a HAR, or the density is not your molecule's." \
        if 6 in s.z and 1 not in s.z else ""
    return xyz_text(dataclasses.replace(s, source=Path(cif))), note, warn


def example_model() -> Path | None:
    """The SALTED model of NoSpherA2's tests (28 MB, not bundled), for the examples; None when there is no clone."""
    repo = Path(os.environ.get("NOS_REPO") or Path(__file__).resolve().parents[2] / ".nosphera2")
    p = repo / "tests/SALTED/Model"
    return p if (p / "model.salted").is_file() else None
