"""Where a task's density comes from when it is not a wavefunction file: calculated now by DUSK (NoSpherA2's own SCF,
`-occ <stem>.toml`, a stage run before the task) or predicted by a SALTED model (`-SALTED <model>` on the task's own
command). Pure, no Qt; workflow.py builds the panel and the command from it."""
import json, os
from pathlib import Path

# (label, value) for the [scf] keys; each value was run on alanine (methods, def2-SVP) or water (bases, PBE0), and
# every basis is one the DUSK panel offers, i.e. checked fine by tools/check_dusk_basis.py (tests/test_source.py).
DUSK_METHODS = [("r2SCAN", "r2scan"), ("PBE0", "pbe0"), ("PBE", "pbe"), ("B3LYP", "b3lyp"), ("ωB97X", "wb97x"),
                ("Hartree-Fock", "hf")]
DUSK_BASES = [("def2-SVP", "def2-svp"), ("def2-TZVP", "def2-tzvp"), ("cc-pVDZ", "cc-pvdz"), ("cc-pVTZ", "cc-pvtz"),
              ("STO-3G (only for a quick test)", "sto-3g")]
MARK = "# Written by the NoSpherA2 GUI"  # a <stem>.toml without it is the user's own and is never overwritten


def dusk_wfn(xyz, cwd=None) -> Path:
    """The wavefunction the stage writes: <working folder>/<xyz stem>.owf.fchk."""
    return Path(cwd or Path(xyz).parent) / f"{Path(xyz).stem}.owf.fchk"


def dusk_stage(xyz, method, basis, charge, mult, cwd) -> dict:
    """{"path": the toml, "toml": its text, "argv", "wfn"} of the SCF that makes the task's wavefunction."""
    xyz, cwd = Path(xyz), Path(cwd)
    where = xyz.name if xyz.parent.resolve() == cwd.resolve() else xyz.resolve().as_posix()
    text = "\n".join([MARK, "[scf]", f"input = {json.dumps(where)}", f'method = "{method}"', f'basis = "{basis}"',
                      f"charge = {int(charge)}", f"multiplicity = {int(mult)}", "spherical = true", 'output = "fchk"',
                      'df-basis = "def2-universal-jkfit"', ""])
    path = cwd / f"{xyz.stem}.toml"
    return {"path": path, "toml": text, "argv": ["-occ", path.name], "wfn": dusk_wfn(xyz, cwd)}


def foreign_toml(stage) -> bool:
    """A <stem>.toml is there that this app did not write: writing ours would destroy it."""
    p = stage["path"]
    return p.is_file() and not p.read_text(encoding="utf-8", errors="replace").startswith(MARK)


def reusable(stage, xyz) -> bool:
    """The wavefunction from the same input is there and newer than the molecule: the SCF need not run again."""
    p, w = stage["path"], stage["wfn"]
    return p.is_file() and w.is_file() and w.stat().st_mtime >= max(Path(xyz).stat().st_mtime, p.stat().st_mtime) \
        and p.read_text(encoding="utf-8", errors="replace") == stage["toml"]


def write_stage(stage):
    stage["path"].write_text(stage["toml"], encoding="utf-8", newline="\n")


def example_model() -> Path | None:
    """The SALTED model of NoSpherA2's tests (28 MB, not bundled), for the examples; None when there is no clone."""
    repo = Path(os.environ.get("NOS_REPO") or Path(__file__).resolve().parents[2] / ".nosphera2")
    p = repo / "tests/SALTED/Model"
    return p if (p / "model.salted").is_file() else None
