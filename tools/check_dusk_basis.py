"""Run Hartree-Fock with every basis set the DUSK panel would offer and write src/nosgui/dusk_basis.json, the verdict per
set that dusk.py reads: "fine", "fails" (the run stops) or "wrong" (it runs, but the energy cannot be right).

Molecules: water and H2S (all-electron), HI for the sets with an ECP. The x2c sets are contracted for the X2C
Hamiltonian: they run with it, on water and H2S (DUSK stops on them beyond Kr), and are judged against the X2C runs of
each other and of X2C_REF only. A set is "wrong" when on some molecule its energy
- is above the STO-3G energy of that molecule, or
- is more than 0.15 Eh above the lowest energy of the sets with at most as many basis functions (a larger set must not be
  much worse than a smaller one; honest small sets such as 3-21G and STO-3G are measured against smaller ones only), or
- is more than 0.02 Eh below the lowest energy of the sets with more basis functions (HF is variational in the basis).
The size is that of the set NoSpherA2 really used ("resolved to ..." in NoSpherA2.log); such a resolved name is no
reference for the others. A run stopped after 300 s fails. Fitting sets run as df-basis of HF/def2-SVP and are
"wrong" when their energy is more than 0.01 Eh from the exact-integral one; each also runs as df-basis of
RI-MP2/def2-SVP ("corr": the verdict for RI-MP2, DF-CCSD and double hybrids) and is "wrong" there when the MP2
correlation energy is more than 0.001 Eh from the exact-integral MP2 one.
Also checked, for the record only (the panel does not offer them): names a user may type that NoSpherA2 resolves
otherwise (DUSK's .gbs files that are not in the library).

usage: uv run python tools/check_dusk_basis.py   (NOS_DLL: the NoSpherA2.dll whose exe beside it is run; NOS_REPO)
"""
import functools, json, os, re, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from nosgui import dusk

EXE = Path(os.environ["NOS_DLL"]).with_name("NoSpherA2.exe")
REPO = Path(os.environ["NOS_REPO"])
OUT = Path(__file__).resolve().parents[1] / "src" / "nosgui" / "dusk_basis.json"
MOLS = {"water": "O 0.000000 0.000000 0.117300\nH 0.000000 0.757200 -0.469200\nH 0.000000 -0.757200 -0.469200",
        "H2S": "S 0.000000 0.000000 0.103500\nH 0.000000 0.966800 -0.828000\nH 0.000000 -0.966800 -0.828000",
        "HI": "I 0.000000 0.000000 0.000000\nH 0.000000 0.000000 1.609000"}
Z = {"water": [8, 1, 1], "H2S": [16, 1, 1], "HI": [53, 1]}
for m in ("water", "H2S"):
    MOLS[m + " X2C"], Z[m + " X2C"] = MOLS[m], Z[m]
X2C_REF = ["sto-3g", "def2-svp", "def2-tzvpp", "cc-pvtz"]
JOBS, THREADS = 4, 4  # runs at once, threads each
TIMEOUT = 300
EXTRA = ["def2-svpd", "def2-qzvppd", "aug-cc-pvtz", "cc-pv6z"]


@functools.cache
def run(mol, basis, df=None, method="hf"):
    """{"code", "energy", "corr", "message", "used", "seconds"} of `method` on `mol` in `basis` (corr: E(MP2 correlation))."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "mol.xyz").write_text(f"{len(Z[mol])}\n{mol}\n{MOLS[mol]}\n")
        (d / "job.toml").write_text(dusk.format_input({"input": "mol.xyz", "method": method, "basis": basis, "spherical": True,
                                                       "df-basis": df, "threads": THREADS,
                                                       "relativistic": "x2c" if mol.endswith("X2C") else None}))
        t = time.time()
        try:
            p = subprocess.run([str(EXE), "-occ", "job.toml"], cwd=d, capture_output=True, text=True, errors="replace",
                               timeout=TIMEOUT)
            code, out = p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired as e:
            part = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else e.stdout or ""
            code, out = None, part
        scf = (d / dusk.SCF_LOG).read_text(errors="replace") if (d / dusk.SCF_LOG).is_file() else ""
        out += (d / "NoSpherA2.log").read_text(errors="replace") if (d / "NoSpherA2.log").is_file() else ""  # "resolved to" is there
    r = dusk.parse_scf_log(scf + "\n" + out)
    ok = code == 0 and r["total"] is not None and r["converged"]
    used = re.findall(r"Basis set \S+ resolved to (\S+)", out)
    msg = None if ok else f"still running after {TIMEOUT} s, stopped" if code is None else \
        r["error"] or (out.strip().splitlines() or [f"exit code {code}"])[-1]
    mp2 = re.search(r"E\(MP2 correlation\) = (-?\d+\.\d+)", out)
    return {"code": code, "energy": r["total"] if ok else None, "corr": float(mp2[1]) if ok and mp2 else None, "message": msg,
            "used": used[0].removesuffix("-basis") if used else None, "seconds": round(time.time() - t, 1)}


def nbf(name, mol):
    per = dusk.data()["basis"].get(name)
    return None if per is None or any(str(z) not in per for z in Z[mol]) else sum(per[str(z)] for z in Z[mol])


def judged(b, mol):
    """X2C runs count for the x2c sets; X2C_REF ran there only to compare them with."""
    return b.startswith("x2c") or not mol.endswith("X2C")


def judge(runs):
    """runs: {basis: {mol: run}} -> {basis: (verdict, reason)}."""
    out = {b: ("fine", "") for b in runs}
    for b, rs in runs.items():
        if bad := [f"{m}: {r['message']}" for m, r in rs.items() if r["energy"] is None and judged(b, m)]:
            out[b] = ("fails", "; ".join(bad))
    for mol in MOLS:
        e = {b: (rs[mol]["energy"], rs[mol]["n"]) for b, rs in runs.items() if mol in rs and rs[mol]["energy"] is not None}
        sto = e.get("sto-3g", (None,))[0]
        for b, (eb, n) in e.items():
            if out[b][0] != "fine" or not judged(b, mol):
                continue
            ref = [(x, k) for c, (x, k) in e.items() if c != b and not runs[c][mol]["used"]]  # a name resolved to another set is no reference
            small = [x for x, k in ref if None not in (k, n) and k <= n]
            large = [x for x, k in ref if None not in (k, n) and k > n]
            why = (f"{mol}: E = {eb:.6f}, above STO-3G ({sto:.6f})" if sto is not None and b != "sto-3g" and eb > sto else
                   f"{mol}: E = {eb:.6f}, {eb - min(small):.3f} Eh above a set with at most as many functions" if small and eb > min(small) + 0.15 else
                   f"{mol}: E = {eb:.6f}, {min(large) - eb:.3f} Eh below every larger set" if large and eb < min(large) - 0.02 else None)
            if why:
                out[b] = ("wrong", why)
    return out


def wants(b, mol, ecp):
    """The orbital set b is run on mol."""
    if mol.endswith("X2C") != b.startswith("x2c") and not (mol.endswith("X2C") and b in X2C_REF):
        return False
    if mol == "HI" and b not in ecp:  # beyond Kr only the sets with DUSK's ECP file run
        return False
    return b not in dusk.data()["basis"] or nbf(b, mol) is not None  # else no functions for an element of this molecule


def main():
    groups = dict(dusk.basis_sets(every=True))
    orbital = [n for g, names in groups.items() if g != dusk.AUX for n in names]
    ecp = dusk.ecp_sets()
    light = ("water", "H2S")
    todo = [(m, b) for b in orbital + EXTRA for m in MOLS if wants(b, m, ecp)] + [(m, "def2-svp", None, "mp2") for m in light]
    todo += [(m, "def2-svp", b, *x) for b in groups[dusk.AUX] for m in light if nbf(b, m) is not None for x in ((), ("ri-mp2",))]
    with ThreadPoolExecutor(JOBS) as ex:  # run() keeps every answer: the loops below only read them
        list(ex.map(lambda a: run(*a), todo))
    runs = {}
    for b in orbital + EXTRA:
        runs[b] = {}
        for mol in MOLS:
            if not wants(b, mol, ecp):
                continue
            r = {**run(mol, b), "n": None}
            r["n"] = nbf(r["used"] or b, mol)
            runs[b][mol] = r
            print(f"{b:24s} {mol:6s} {r['energy']} {r['message'] or ''} ({r['seconds']} s)", flush=True)
    verdict = judge(runs)
    fit = {}
    ref = {m: runs["def2-svp"][m]["energy"] for m in ("water", "H2S")}
    for b in groups[dusk.AUX]:
        fit[b] = {m: run(m, "def2-svp", b) for m in ref if nbf(b, m) is not None}
        bad = [f"{m}: {r['message']}" for m, r in fit[b].items() if r["energy"] is None]
        off = [f"{m}: {r['energy'] - ref[m]:+.4f} Eh from exact integrals" for m, r in fit[b].items()
               if r["energy"] is not None and abs(r["energy"] - ref[m]) > 0.01]
        verdict[b] = ("fails", "; ".join(bad)) if bad else ("wrong", "; ".join(off)) if off else ("fine", "")
        print(f"{b:24s} {verdict[b]}", flush=True)
    mp2 = {m: run(m, "def2-svp", method="mp2")["corr"] for m in ref}
    corr = {}
    for b in groups[dusk.AUX]:
        rs = {m: run(m, "def2-svp", b, "ri-mp2") for m in ref if nbf(b, m) is not None}
        bad = [f"{m}: {r['message'] or 'no MP2 energy'}" for m, r in rs.items() if r["corr"] is None]
        off = [f"{m}: {r['corr'] - mp2[m]:+.5f} Eh in the MP2 correlation energy" for m, r in rs.items()
               if r["corr"] is not None and abs(r["corr"] - mp2[m]) > 0.001]
        corr[b] = {"verdict": "fails" if bad else "wrong" if off else "fine", "reason": "; ".join(bad or off), "runs": rs}
        print(f"{b:24s} RI-MP2 {corr[b]['verdict']} {corr[b]['reason']}", flush=True)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    data = {"nosphera2": commit[:8], "rule": __doc__.split("\n\n")[1].strip(),
            "sets": {b: {"verdict": verdict[b][0], "reason": verdict[b][1], "offered": b not in EXTRA,
                         "runs": runs.get(b) or fit.get(b), **({"corr": corr[b]} if b in corr else {})}
                     for b in orbital + EXTRA + groups[dusk.AUX]}}
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
