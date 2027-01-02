"""What to look at in a refined structure before believing it: check(cif) reads any refined CIF (olex2.refine or SHELXL).

Every line is a number beside what it usually is, with the atoms that stand out. There is no overall verdict on purpose: a
wrong structure can pass all of them, and a sound one can miss some with a good reason."""
import math
from collections import defaultdict
import numpy as np
from .crystal import adp_cartesian, cartesian, cif_blocks, cif_number, non_positive_definite, read_crystal, u_equiv

RIGID = 0.001   # Å², Hirshfeld, Acta Cryst. A32 (1976) 239: bonded atoms vibrate alike along their bond
# mean X-H distances from neutron diffraction, Allen & Bruno, Acta Cryst. B66 (2010) 380, as Olex2's etc/neutron.dist has
# them: (element of X, its hydrogen atoms, all its neighbours) -> Å
NEUTRON = {(5, 1, 4): 1.185, (6, 1, 4): 1.098, (6, 2, 4): 1.091, (6, 3, 4): 1.077, (6, 1, 3): 1.083, (6, 2, 3): 1.082,
           (7, 1, 3): 1.027, (7, 2, 3): 1.011, (7, 3, 4): 1.036, (8, 1, 2): 0.983, (8, 2, 2): 0.983}


def check(path) -> list[dict]:
    """[{"what", "value", "usual", "atoms": labels to look at, "_atoms": their 0-based numbers, "help"}]"""
    c = read_crystal(path)
    block = next(b for _, b in cif_blocks(path) if "_atom_site_fract_x" in b)
    num = lambda tag: cif_number(block.get("_refine_" + tag, ["?"])[0])[0]
    rows = []

    def add(what, value, usual, help, stand_out=(), **more):
        labels = list(dict.fromkeys(stand_out))
        rows.append({"what": what, "value": value, "usual": usual, "atoms": ", ".join(labels), "help": help,
                     "_atoms": sorted({index[x] for l in labels for x in l.split("–")}), **more})

    index = {l: i for i, l in enumerate(c.labels)}
    n, p = num("ls_number_reflns"), num("ls_number_parameters")
    if n > 0 and p > 0:
        add("Reflections / parameter", f"{n / p:.1f}", "10 or more", "Few reflections for many parameters: the model can "
            "follow the noise. Hydrogen atoms with six displacement numbers each cost the most.")
    if not math.isnan(s := num("ls_goodness_of_fit_ref")):
        add("Goodness of fit", f"{s:.2f}", "close to 1", "Far above 1: the model misses something, or the data's uncertainties are "
            "too small. A refined weighting scheme pulls it to 1, so 1 alone proves little.")
    if not math.isnan(s := num("ls_shift/su_max")):
        add("Largest shift / s.u.", f"{abs(s):.3f}", "below 0.01", "Of the last least-squares cycle: larger means the "
            "refinement was stopped before it settled.")
    rms = num("diff_density_rms")
    for tag, what in (("diff_density_max", "Residual peak"), ("diff_density_min", "Residual hole")):
        if not math.isnan(s := num(tag)):
            add(what, f"{s:+.2f}" + (f" ({abs(s) / rms:.1f} rms)" if rms > 0 else ""), "up to 5 rms",
                "In e/Å³. Noise alone reaches about four times its rms somewhere in a cell. More, near an atom: a wrong element, disorder, "
                "or absorption; on a bond: the bonding density a spherical model lacks.")

    U, su_u = adp_cartesian(c), np.zeros(len(c.labels))
    aniso = ~np.isnan(c.u_cif).any((1, 2))
    diag = [block.get(f"_atom_site_aniso_u_{k}{k}", []) for k in (1, 2, 3)]
    for l, *u in zip(block.get("_atom_site_aniso_label", []), *diag):
        if l in index:
            su_u[index[l]] = np.mean([cif_number(v)[1] for v in u])
    bad = np.flatnonzero(non_positive_definite(U) & aniso)
    if aniso.any():
        add("Impossible ellipsoids", str(len(bad)), "0", "Their displacement tensor is not positive definite: a negative "
            "vibration in some direction. Refine them isotropically or restrain them (RIGU).", [c.labels[i] for i in bad])

    bonds, near = [], defaultdict(set)
    tags = [f"_geom_bond_{t}" for t in ("atom_site_label_1", "atom_site_label_2", "distance")]
    if all(t in block for t in tags):
        sym = block.get("_geom_bond_site_symmetry_2", ["."] * len(block[tags[0]]))
        for a, b, d, s in zip(*(block[t] for t in tags), sym):
            if a in index and b in index:
                near[a].add((b, s))
                near[b].add((a, s))
                bonds.append((index[a], index[b], *cif_number(d), s in ".?"))
    xyz = cartesian(c, c.frac)
    rigid = []
    for i, j, _, _, here in bonds:
        if here and aniso[i] and aniso[j] and c.z[i] > 1 and c.z[j] > 1 and not c.part[i] and not c.part[j]:
            u = (xyz[j] - xyz[i]) / np.linalg.norm(xyz[j] - xyz[i])
            rigid.append((abs(u @ (U[i] - U[j]) @ u), f"{c.labels[i]}–{c.labels[j]}", 3 * math.hypot(su_u[i], su_u[j])))
    if rigid:
        rigid.sort(reverse=True)
        over = [name for d, name, su3 in rigid if d > max(RIGID, su3)]
        add("Bonds not rigid", f"{len(over)} of {len(rigid)} (≤ {rigid[0][0]:.4f} Å²)", "0",
            f"Hirshfeld's rigid-bond test: two bonded atoms vibrate alike along their bond, to {RIGID} Å². Counted when the "
            "difference is larger than that and than three s.u.: a wrong element, disorder or absorption, or a metal, which "
            "vibrates less than its ligands.", over[:6])

    off, seen = [], []
    for i, j, d, su, _ in bonds:
        h, x = (i, j) if c.z[i] == 1 else (j, i)
        if c.z[h] != 1 or not su > 0 or c.part[h] or c.part[x]:  # a riding atom's distance has no uncertainty: it was not measured
            continue
        around = near[c.labels[x]]
        target = NEUTRON.get((int(c.z[x]), sum(c.z[index[a]] == 1 for a, _ in around), len(around)))
        if target:
            seen.append(d - target)
            if abs(d - target) > max(3 * su, 0.03):
                off.append((-abs(d - target), f"{c.labels[x]}–{c.labels[h]}"))
    if seen:
        add("X–H against neutron data", f"{np.mean(seen):+.3f} Å, {len(off)} of {len(seen)} off",
            "within 0.03 Å", "The average difference from the mean distances of neutron diffraction (Allen & Bruno 2010); off: by more than 0.03 Å and three "
            "s.u. An O–H or N–H in a strong hydrogen bond really is longer.", [name for _, name in sorted(off)[:6]], _xh=seen)

    ue, small, free = u_equiv(U), [], 0
    for i, j, *_ in bonds:
        h, x = (i, j) if c.z[i] == 1 else (j, i)
        if c.z[h] == 1 and c.z[x] > 1 and (aniso[h] or c.uiso_su[h] > 0):  # not 1.2 or 1.5 times its parent's
            free += 1
            if ue[h] < ue[x]:
                small.append(c.labels[h])
    if free:
        add("H vibrating less than parent", f"{len(small)} of {free}", "0", "A hydrogen atom rides on its parent "
            "and vibrates on top of that. One that does less was not seen by the data, or sits on something else.", small[:6])
    return rows



def t95(f):
    """Student's t for a 95 % interval with f degrees of freedom."""
    return (12.71, 4.30, 3.18, 2.78, 2.57, 2.45, 2.36, 2.31, 2.26, 2.23)[f - 1] if f <= 10 else 1.96 + 2.5 / f


def figures(cif) -> dict:
    """The numbers two refinements of the same data are compared by: R1 and wR2 (as fractions), the residual peak and hole,
    and xh, the mean of the refined X-H distances minus their neutron values, half its 95 % interval and the number of bonds."""
    block = next(b for _, b in cif_blocks(cif) if "_atom_site_fract_x" in b)
    num = lambda tag: cif_number(block.get("_refine_" + tag, ["?"])[0])[0]
    d = {"r1": num("ls_r_factor_gt"), "wr2": num("ls_wr_factor_ref"), "peak": num("diff_density_max"), "hole": num("diff_density_min")}
    if xh := next((r["_xh"] for r in check(cif) if "_xh" in r), None):
        d |= {"xh": float(np.mean(xh)), "xh_n": len(xh),
              "xh_ci": float(t95(len(xh) - 1) * np.std(xh, ddof=1) / math.sqrt(len(xh))) if len(xh) > 1 else math.nan}
    return {k: v for k, v in d.items() if not math.isnan(v)}


def compare(cif, before=None) -> list[dict]:
    """check(cif), each row with "before": the same line of the model the refinement started from ("" when it had none)."""
    old = {r["what"]: r["value"] for r in check(before)} if before else {}
    return [{**r, "before": old.get(r["what"], "")} for r in check(cif)]


def text(rows) -> str:
    """compare's rows as lines of a log."""
    return "\n".join(f"{r['what']}: " + f"{r['before']} → " * bool(r["before"]) + f"{r['value']} (usual: {r['usual']})" +
                     f"; look at {r['atoms']}" * bool(r["atoms"]) for r in rows)
