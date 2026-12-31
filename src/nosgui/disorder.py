"""Two parts of a disordered structure compared: which atom stands in for which, how far it moved, what changed in
bonds and angles, and the properties calculated for each part (energy, charges, bond critical points). Pure, no Qt.

A part is calculated as a whole molecule: the ordered atoms, the part, and the most occupied part of every other site
(crystal.conformer). Results are brought back to the crystal's atoms by position, so any program's wavefunction in the
crystal's axes will do."""
import itertools
import math
import re
from pathlib import Path

import numpy as np

from nosgui import crystal as X
from nosgui.cube import ANGSTROM
from nosgui.structure import Structure, bonds

KJ = 2625.4996394799  # kJ/mol per Eh
EV = 27.211386245988
R_KJ = 0.00831446261815324  # kJ/(mol K)
SAME_A = 0.05  # a calculation's atom this close to a crystal atom is that atom
FIT_ATOMS = 4  # fewer matching heavy atoms do not fix an orientation: the rest of the molecule would swing around
SUBSTITUTE_A = 0.7  # atoms of different elements this close share one place (Cl/Br)


def _cart(c, atoms):
    return c.frac[atoms] @ c.A.T


def _by_label(c, a, b):
    key = lambda i: (int(c.z[i]), re.sub(r"[A-Za-z'\"*]+$", "", c.labels[i]))
    ka, kb = [key(i) for i in a], [key(j) for j in b]
    if len(set(ka)) < len(ka) or len(set(kb)) < len(kb):
        return []
    return [(i, b[kb.index(k)]) for i, k in zip(a, ka) if k in kb]


def _by_order(c, a, b):
    return list(zip(a, b)) if [int(c.z[i]) for i in a] == [int(c.z[j]) for j in b] else []


def _nearest(c, a, b, same=lambda c, i, j: c.z[i] == c.z[j], limit=np.inf):
    # shortcut: closest pair first, not the best sum; the labels or the file's order win where they fit better
    d = np.linalg.norm(_cart(c, a)[:, None] - _cart(c, b)[None], axis=-1)
    out, left, right = [], set(range(len(a))), set(range(len(b)))
    for m, n in np.argwhere(d < limit)[np.argsort(d[d < limit], kind="stable")]:
        if m in left and n in right and same(c, a[m], b[n]):
            out.append((a[m], b[n]))
            left.discard(m), right.discard(n)
    return out


def _by_place(c, a, b):
    """The nearest heavy atoms, then the hydrogens of each matched pair (or of one ordered atom) among themselves."""
    heavy = lambda atoms: [i for i in atoms if c.z[i] != 1]
    if not heavy(a) and not heavy(b) and not (c.part == 0).any():
        return _nearest(c, a, b)
    pairs = _nearest(c, heavy(a), heavy(b))
    out = list(pairs)

    def on(atoms):
        base = np.array([i for i in range(len(c.z)) if c.z[i] != 1 and (c.part[i] == 0 or i in set(heavy(atoms)))], int)
        h = {}
        for i in atoms:
            if c.z[i] == 1 and len(base):
                h.setdefault(int(base[np.linalg.norm(_cart(c, base) - _cart(c, [i]), axis=1).argmin()]), []).append(i)
        return h
    ha, hb, to = on(a), on(b), dict(pairs)
    for parent, hs in ha.items():
        if others := hb.get(to.get(parent, parent)):
            few, many = sorted((hs, others), key=len)
            if len(many) > 4:
                out += _nearest(c, hs, others)
                continue
            d = np.linalg.norm(_cart(c, few)[:, None] - _cart(c, many)[None], axis=-1) ** 2
            best = min(itertools.permutations(range(len(many)), len(few)), key=lambda p: sum(d[k, n] for k, n in enumerate(p)))
            out += [(few[k], many[n]) if few is hs else (many[n], few[k]) for k, n in enumerate(best)]
    return out


def _misfit(c, pairs):
    """How differently the two parts sit among each other and the ordered atoms once paired so (Å, rms)."""
    i, j = np.array(pairs).T
    o = np.flatnonzero(c.part == 0)
    xi, xj, xo = _cart(c, i), _cart(c, j), _cart(c, o)
    dist = lambda p, q: np.linalg.norm(p[:, None] - q[None], axis=-1)
    return float(np.sqrt(np.mean(np.concatenate([(dist(xi, xi) - dist(xj, xj)).ravel(), (dist(xi, xo) - dist(xj, xo)).ravel()]) ** 2)))


def match(c, a, b):
    """[(atom of a, atom of b)] for two parts' atom lists: by label without its last letters, by their order in the file
    or by the nearest atom of the same element (a hydrogen with its own carbon), whichever pairs most atoms and changes the shape least; then different
    elements at one place."""
    a, b = [int(i) for i in a], [int(j) for j in b]
    tries = [t for t in (_by_label(c, a, b), _by_order(c, a, b), _by_place(c, a, b)) if t]
    pairs = min(tries, key=lambda t: (-len(t), round(_misfit(c, t), 3))) if tries else []
    ra = [i for i in a if i not in {p for p, _ in pairs}]
    rb = [j for j in b if j not in {q for _, q in pairs}]
    if ra and rb:
        pairs = pairs + _nearest(c, ra, rb, lambda c, i, j: 1 not in (c.z[i], c.z[j]), SUBSTITUTE_A)
    return sorted(pairs)


def superpose(moving, fixed):
    """(R, t, rms): R @ x + t lays the points `moving` on `fixed` (Kabsch, a proper rotation)."""
    p, q = np.asarray(moving, float), np.asarray(fixed, float)
    pc, qc = p.mean(0), q.mean(0)
    u, _, vt = np.linalg.svd((p - pc).T @ (q - qc))
    d = np.diag([1, 1, np.sign(np.linalg.det(vt.T @ u.T)) or 1])
    r = vt.T @ d @ u.T
    t = qc - r @ pc
    return r, t, float(np.sqrt(np.mean(np.sum((p @ r.T + t - q) ** 2, axis=1))))


def formula(z):
    from collections import Counter
    n = Counter(Structure(np.asarray(z), np.zeros((len(z), 3))).symbols)
    order = [e for e in ("C", "H") if e in n and "C" in n] + sorted(e for e in n if "C" not in n or e not in ("C", "H"))
    return " ".join(f"{e}{n[e] if n[e] > 1 else ''}" for e in order)


def temperature(c):
    """The measurement temperature of the CIF (K), or None."""
    for _, block in X.cif_blocks(c.source) if c.source else ():
        for tag in ("_diffrn_ambient_temperature", "_cell_measurement_temperature"):
            v = block.get(tag, ["?"])[0]
            if v not in "?.":
                t = X.cif_number(v)[0]
                return float(t) if t and t > 0 and not math.isnan(t) else None
    return None


class Molecule:
    """The whole molecule a part is calculated as: structure (bohr, no cell) and each atom's crystal atom."""
    def __init__(self, c, part):
        s, o = X.complete_molecules(c, part)
        site, p = locate(c, part)
        mine = np.isin(o.atom, X.sites(c)[site][p])
        keep = np.isin(o.mol, np.unique(o.mol[mine]))  # not the solvent beside it
        self.atom = o.atom[keep]
        self.structure = Structure(s.z[keep], s.xyz[keep], None, c.source, s.part[keep] if s.part is not None else None)

    def values(self, n, xyz, v):
        """Values of a calculation's atoms at xyz (Å) as one value per crystal atom (n of them; NaN: none). ValueError
        when it is not a calculation of this molecule."""
        d = np.linalg.norm(np.asarray(xyz, float)[:, None] - self.structure.xyz[None] / ANGSTROM, axis=-1)
        if d.shape[0] != d.shape[1] or (d.min(1) > SAME_A).any() or len(set(d.argmin(1))) < len(d):
            raise ValueError("its atoms are not at this part's positions in the crystal")
        out = np.full(n, np.nan)
        for k, m in enumerate(d.argmin(1)):
            if np.isnan(out[self.atom[m]]):  # a symmetry copy has the same value
                out[self.atom[m]] = v[k]
        return out


def locate(c, part):
    """(site, part number) of a choice of crystal.part_choices."""
    if isinstance(part, (tuple, list)):
        return int(part[0]), int(part[1])
    return next(k for k, s in enumerate(X.sites(c)) if part in s), int(part)


class Comparison:
    """Two parts of one site side by side. Atoms are asymmetric-unit indices throughout."""
    def __init__(self, c, a, b):
        self.c, self.a, self.b = c, a, b
        (site, pa), (other, pb) = locate(c, a), locate(c, b)
        if site != other or pa == pb:
            raise ValueError("Choose two different parts of the same disordered site.")
        s = X.sites(c)[site]
        self.pairs = match(c, s[pa], s[pb])
        to = dict(self.pairs)
        self.only_a = [i for i in s[pa] if i not in to]
        self.only_b = [j for j in s[pb] if j not in set(to.values())]
        self.mol = {"a": Molecule(c, a), "b": Molecule(c, b)}
        ordered = [int(i) for i in dict.fromkeys(self.mol["a"].atom) if i not in set(s[pa])]
        self.partner = {**{i: i for i in ordered}, **to}  # every atom of a's molecule that has one in b's
        self.occupancy = {"a": X.part_occupancy(c, s[pa]), "b": X.part_occupancy(c, s[pb])}
        self.shift = {i: float(np.linalg.norm(_cart(c, [j])[0] - _cart(c, [i])[0])) for i, j in self.partner.items()}
        self.u = X.u_equiv(X.adp_cartesian(c))

    def rms(self):
        """(rms distance between matching non-hydrogen atoms, the rest after laying b on a), Å."""
        p = [(i, j) for i, j in self.pairs if self.c.z[i] != 1] or self.pairs
        if not p:
            return None, None
        i, j = np.array(p).T
        x, y = _cart(self.c, i), _cart(self.c, j)
        return float(np.sqrt(np.mean(np.sum((x - y) ** 2, axis=1)))), superpose(y, x)[2] if len(p) >= FIT_ATOMS else None

    def laid_on(self):
        """b's molecule moved onto a's by the part's matching heavy atoms; None when these are too few to say how."""
        p = [(i, j) for i, j in self.pairs if self.c.z[i] != 1]
        m = self.mol["b"]
        if len(p) < FIT_ATOMS:
            return None
        i, j = np.array(p).T
        r, t, _ = superpose(_cart(self.c, j) * ANGSTROM, _cart(self.c, i) * ANGSTROM)
        return Structure(m.structure.z, m.structure.xyz @ r.T + t, None, None, m.structure.part)

    def free_energy(self, kelvin):
        """How much higher b lies than a (kJ/mol) for the two occupancies to be a thermal equilibrium at `kelvin`."""
        a, b = self.occupancy["a"], self.occupancy["b"]
        return R_KJ * kelvin * math.log(a / b) if kelvin and a > 0 and b > 0 else None

    def _geometry(self, side):
        """{atoms: value} of the bonds (Å) and angles (degrees, centre in the middle) of one molecule."""
        m = self.mol[side]
        x, near = m.structure.xyz / ANGSTROM, {}
        out = {}
        for i, j in bonds(m.structure).tolist():
            near.setdefault(i, []).append(j), near.setdefault(j, []).append(i)
            out.setdefault(tuple(sorted((int(m.atom[i]), int(m.atom[j])))), float(np.linalg.norm(x[i] - x[j])))
        for k, js in near.items():
            for n, i in enumerate(js):
                for j in js[:n]:
                    u, v = x[i] - x[k], x[j] - x[k]
                    ends = sorted((int(m.atom[i]), int(m.atom[j])))
                    ang = math.degrees(math.acos(np.clip(u @ v / np.linalg.norm(u) / np.linalg.norm(v), -1, 1)))
                    out.setdefault((ends[0], int(m.atom[k]), ends[1]), ang)
        return out

    def geometry(self):
        """Bonds and angles with an atom of the part: [{"atoms", "a", "b" (labels), "va", "vb", "diff"}]; one that only
        one part has shows it alone."""
        ga, gb = self._geometry("a"), self._geometry("b")
        name = lambda k: "–".join(self.c.labels[i] for i in k)
        turn = lambda k: tuple(sorted(k)) if len(k) == 2 else (min(k[0], k[2]), k[1], max(k[0], k[2]))
        mine = {i for i, _ in self.pairs} | set(self.only_a)
        theirs = {j for _, j in self.pairs} | set(self.only_b)
        rows, seen = [], set()
        for k, v in ga.items():
            if not mine & set(k):
                continue
            other = turn(tuple(self.partner[i] for i in k)) if all(i in self.partner for i in k) else None
            w = gb.get(other)
            seen.add(other)
            rows.append({"atoms": k, "a": name(k), "b": name(other) if w is not None else "", "va": v, "vb": w,
                         "diff": None if w is None else w - v})
        rows += [{"atoms": k, "a": "", "b": name(k), "va": None, "vb": v, "diff": None}
                 for k, v in gb.items() if theirs & set(k) and k not in seen]
        return rows

    def difference(self, va, vb):
        """b minus a of per-atom values, on the atoms of both parts alike (for colouring them)."""
        out = np.full(len(self.c.z), np.nan)
        for i, j in self.partner.items():
            out[i] = out[j] = vb[j] - va[i]
        return out

    def shifts(self):
        out = np.full(len(self.c.z), np.nan)
        for i, j in self.partner.items():
            out[i] = out[j] = self.shift[i]
        return out


def bond_points(c, mol, path):
    """{(crystal atom, crystal atom): critical point} of a part's bond points (<stem>.topology.json)."""
    import json
    from nosgui.results import _plain_topology, read_topology_json, read_text
    xyz = [a["xyz"] for a in _plain_topology(json.loads(read_text(path)))["atoms"]]
    index = mol.values(len(c.z), np.array(xyz) / ANGSTROM, np.arange(len(xyz)))  # crystal atom -> number in the file
    back = {int(k): i for i, k in enumerate(index) if not np.isnan(k)}
    out = {}
    for p in read_topology_json(path):
        ends = p["atoms"] or p.get("nearest_atoms") or []
        if p["kind"] == "bond" and len(ends) == 2 and all(e in back for e in ends):
            out.setdefault(tuple(sorted(back[e] for e in ends)), p)
    return out


def read_energy(path):
    """{"energy" (Eh), "gap" (HOMO-LUMO, eV)} of an .fchk; None for what it does not say."""
    from nosgui.results import read_text
    if Path(path).suffix.lower() not in (".fchk", ".fch"):
        return {"energy": None, "gap": None}
    lines = read_text(path).splitlines()

    def scalar(name):
        l = next((l for l in lines if l.startswith(name)), None)
        return float(l.split()[-1]) if l else None

    def block(name):
        k = next((k for k, l in enumerate(lines) if l.startswith(name)), None)
        if k is None:
            return []
        n, v = int(lines[k].split()[-1]), []
        while len(v) < n:
            k += 1
            v += [float(x) for x in lines[k].split()]
        return v

    gaps = []
    for spin in ("Alpha", "Beta"):
        n, e = scalar(f"Number of {spin.lower()} electrons"), block(f"{spin} Orbital Energies")
        if n and len(e) > n:
            gaps.append((e[int(n) - 1], e[int(n)]))
    gap = (min(l for _, l in gaps) - max(h for h, _ in gaps)) * EV if gaps else None
    return {"energy": scalar("Total Energy"), "gap": gap}


def files(wfn):
    """What NoSpherA2 writes beside a part's wavefunction: charges and critical points."""
    wfn = Path(wfn)
    return {"charges": wfn.with_name(f"{wfn.stem}.xyzq"), "topology": wfn.with_name(f"{wfn.stem}.topology.json")}


def difference_cube(wfn_a):
    """The density of b minus that of a: NoSpherA2 names it after the wavefunction it subtracts."""
    wfn_a = Path(wfn_a)
    return wfn_a.with_name(f"{wfn_a.stem}_diff.cube")


def folder(c):
    return Path(c.source).parent / f"{Path(c.source).stem}_parts"


def xyz_name(c, part):
    site, p = locate(c, part)
    return f"{Path(c.source).stem}_part{p}{f'_site{site + 1}' if isinstance(part, (tuple, list)) else ''}.xyz"


def write_molecule(c, part):
    """The part's whole molecule as <cif folder>/<cif stem>_parts/<stem>_part1.xyz (left alone when it says the same)."""
    from nosgui.dusk import xyz_text
    path, text = folder(c) / xyz_name(c, part), xyz_text(Molecule(c, part).structure)
    path.parent.mkdir(exist_ok=True)
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8", newline="\n")
    return path


def jobs(c, a, b, wfns, stages=(None, None), topology=False):
    """The runs that make both parts' properties: [[job, ...], [job, ...]], one chain per part, each job {"cwd", "argv",
    "title", "needs"}. stages: source.dusk_stage of a part whose wavefunction has still to be calculated."""
    chains = []
    for part, wfn, stage in zip((a, b), map(Path, wfns), stages):
        name = f"PART {locate(c, part)[1]}"
        chain = [{"cwd": wfn.parent, "argv": stage["argv"], "title": f"{name}: wavefunction"}] if stage else []
        needs = {"needs": wfn} if stage else {}
        chain.append({"cwd": wfn.parent, "argv": ["-wfn", wfn.name, "-partition", "-mbis"], "title": f"{name}: charges", **needs})
        if topology:
            chain.append({"cwd": wfn.parent, "argv": ["-wfn", wfn.name, "-topology"], "title": f"{name}: bond critical points", **needs})
        chains.append(chain)
    wa, wb = map(Path, wfns)
    minus = wa.name if wa.parent == wb.parent else str(wa)
    chains[1].append({"cwd": wb.parent, "argv": ["-resolution", "0.15", "-radius", "3", "-wfn", wb.name, "-density_difference", minus],
                      "title": "Density difference of the parts", **({"needs": wb} if stages[1] else {})})
    return chains
