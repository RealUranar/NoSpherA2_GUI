"""Proteins and nucleic acids: mmCIF and PDB files with their chains, residues, helices and strands, and the triangles of
a cartoon. Pure numpy, no Qt and no VTK; scene_cartoon.py draws it."""
import gzip, re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nosgui.cube import ANGSTROM
from nosgui.structure import ELEMENTS, Structure, close_pairs

WATER = {"HOH", "WAT", "DOD", "H2O", "TIP", "TIP3", "SOL"}
CHAIN_COLOURS = ["#c9a27e", "#7fb2dc", "#8fd0a8", "#b56fd8", "#e59a5c", "#6f86c9", "#d9739b", "#5fbfc0", "#c7c15a", "#9a8fd6",
                 "#d98a7e", "#7ab86a", "#a88bb5", "#58a0a8", "#dcb45f", "#8c9aa8"]  # soft: seen through a coloured surface
SS_COLOURS = {"H": "#d1495b", "E": "#edae49", "C": "#a9b4bf", "N": "#5b8fb9"}  # helix, strand, coil, nucleic acid


@dataclass
class Bio:
    """Whose atom each atom of a Structure is. Arrays over atoms: name, res (its residue); over residues: the others."""
    name: np.ndarray
    res: np.ndarray
    resname: np.ndarray
    chain: np.ndarray
    num: np.ndarray
    kind: np.ndarray  # "p" protein, "n" nucleic acid, "w" water, "l" ligand, ion or anything else
    ss: np.ndarray  # "H" helix, "E" strand, "C" neither, "N" nucleic acid
    ss_from: str = "file"  # or "computed": assign_ss
    notes: list = field(default_factory=list)

    def labels(self):
        r = self.res
        return [f"{c}:{n}{i} {a}" for c, n, i, a in zip(self.chain[r], self.resname[r], self.num[r], self.name)]

    def ligand_atoms(self):
        return self.kind[self.res] == "l"


# ---- reading -----------------------------------------------------------------------------------------------------
def read_text(path):
    path = Path(path)
    try:
        b = gzip.decompress(path.read_bytes()) if path.suffix.lower() == ".gz" else path.read_bytes()
    except (OSError, EOFError) as e:
        if isinstance(e, FileNotFoundError):
            raise
        raise ValueError(f"{path.name} cannot be unpacked: it is not a complete .gz file.") from None
    return b.decode("utf-8", errors="replace")


def is_mmcif(text):
    """A CIF of a macromolecule: Cartesian atoms with residue names and no fractional coordinates. A CIF with those is
    a crystal structure as before, whatever else it holds."""
    has = lambda tag: re.search(rf"^\s*_atom_site[._]{tag}\b", text, re.M | re.I)
    return bool(has("Cartn_x") and has("(?:label|auth)_comp_id") and not has("fract_x"))


_TOKEN = re.compile(r"'(?:[^']|'(?=\S))*'(?=\s|$)|\"(?:[^\"]|\"(?=\S))*\"(?=\s|$)|\S+")


def _category(lines, name):
    """{item: [values]} of one mmCIF category, written as a loop or item by item; {} when the file has none."""
    pre = f"_{name}.".lower()
    at = next((i for i, l in enumerate(lines) if l[:len(pre)].lower() == pre), None)
    if at is None:
        return {}
    unquote = lambda t: t[1:-1] if len(t) > 1 and t[0] in "'\"" and t[-1] == t[0] else t
    loop = next((l for l in reversed(lines[max(at - 5, 0):at]) if l.strip()), "").strip().lower() == "loop_"
    if not loop:
        out = {}
        for l in lines[at:]:
            if l[:len(pre)].lower() != pre:
                break
            t = _TOKEN.findall(l)
            out[t[0][len(pre):].lower()] = [unquote(t[1])] if len(t) > 1 else ["?"]
        return out
    tags = []
    while at < len(lines) and lines[at][:len(pre)].lower() == pre:
        tags.append(lines[at].split()[0][len(pre):].lower())
        at += 1
    vals, n = [], len(tags)
    for l in lines[at:]:
        if l[:1] in "#_" and l or l[:5].lower() in ("loop_", "data_"):
            break
        t = l.split()  # fast: one row per line and no blanks inside quotes is how every program writes atoms
        vals += t if len(t) == n else _TOKEN.findall(l)
    if len(vals) % n:
        raise ValueError(f"its list {name} is cut short")
    return {t: [unquote(v) if v[0] in "'\"" else v for v in vals[k::n]] for k, t in enumerate(tags)}


def _cif_rows(text):
    lines = text.splitlines()
    a = _category(lines, "atom_site")
    n = len(a["cartn_x"])
    col = lambda *tags: next((a[t] for t in tags if t in a), ["."] * n)
    seq = col("label_seq_id")
    rows = dict(het=[r == "HETATM" for r in col("group_pdb")], name=col("label_atom_id", "auth_atom_id"), alt=col("label_alt_id"),
                resname=col("label_comp_id", "auth_comp_id"), chain=col("auth_asym_id", "label_asym_id"),
                num=col("auth_seq_id", "label_seq_id"), icode=col("pdbx_pdb_ins_code"), xyz=[a["cartn_x"], a["cartn_y"], a["cartn_z"]],
                el=col("type_symbol"), model=col("pdbx_pdb_model_num"), polymer=[s not in ".?" for s in seq] if "label_seq_id" in a else None)
    key = list(zip(col("label_asym_id", "auth_asym_id"), seq))  # what the lists of helices and strands name
    ranges = []
    for cat, code in (("struct_conf", "H"), ("struct_sheet_range", "E")):
        try:
            c = _category(lines, cat)
        except ValueError:  # the atoms are complete: helices and strands are then computed
            c = {}
        need = [c.get(k) for k in ("beg_label_asym_id", "beg_label_seq_id", "end_label_seq_id")]
        if None in need:
            continue
        for ty, ch, b, e in zip(c.get("conf_type_id", ["HELX"] * len(need[0])), *need):
            if (code == "E" or ty.upper().startswith("HELX")) and b.isdigit() and e.isdigit():
                ranges.append((code, ch, int(b), int(e)))
    return rows, key, ranges


def _pdb_element(l):
    e = l[76:78].strip()
    if e.isalpha() and e.capitalize() in ELEMENTS or e in ("D", "d"):
        return e
    a = l[12:14]  # no element column: columns 13-14 of the atom name hold it, right-aligned
    if a[0] == " " or a[0].isdigit() or a[0] == "H" and l[15:16].strip():  # HG11: a hydrogen, not mercury
        return a[0] if a[0] == "H" else a[1]
    return a if a.strip().capitalize() in ELEMENTS else a[0]


def _pdb_rows(text):
    at, model, ranges = [], "1", []
    for l in text.splitlines():
        r = l[:6]
        if r in ("ATOM  ", "HETATM"):
            at.append((r == "HETATM", l[12:16].strip(), l[16:17].strip() or ".", l[17:20].strip(), l[21:22].strip() or "A", l[22:26].strip(),
                       l[26:27].strip(), l[30:38], l[38:46], l[46:54], _pdb_element(l), model))
        elif r == "MODEL ":
            model = l[6:].strip()
        elif r == "HELIX ":
            ranges.append(("H", l[19:20].strip() or "A", l[21:25], l[33:37]))
        elif r == "SHEET ":
            ranges.append(("E", l[21:22].strip() or "A", l[22:26], l[33:37]))
    if not at:
        raise ValueError("it has no ATOM lines")
    h, name, alt, rn, ch, num, ic, x, y, z, el, mo = map(list, zip(*at))
    rows = dict(het=h, name=name, alt=alt, resname=rn, chain=ch, num=num, icode=ic, xyz=[x, y, z], el=el, model=mo, polymer=None)
    return rows, list(zip(ch, num)), [(c, a, int(b), int(e)) for c, a, b, e in ranges if b.strip().lstrip("-").isdigit() and e.strip().lstrip("-").isdigit()]


def parse(text, path, cif):
    """The Structure (its field bio: a Bio) of a macromolecule's file: its first model, one position per atom."""
    from nosgui.crystal import _element  # late: crystal builds on structure, which loads this module
    path = Path(path)
    try:
        r, key, ranges = (_cif_rows if cif else _pdb_rows)(text)
        xyz = np.array(r["xyz"], float).T
    except (ValueError, KeyError, IndexError) as e:
        why = f": {e}" if isinstance(e, ValueError) and "could not convert" not in str(e) else ""
        raise ValueError(f"{path.name} is not a complete {'mmCIF' if cif else 'PDB'} file{why}.") from None
    if not np.isfinite(xyz).all():
        raise ValueError(f"{path.name} has a coordinate that is not a number.")
    model, notes = np.array(r["model"]), []
    keep = model == model[0]
    if not keep.all():
        notes.append(f"This is the first of {len(set(r['model']))} models in the file")
    ids = np.array(["\t".join(t) for t in zip(r["chain"], r["num"], r["icode"], *zip(*key))])  # not the name: alternates may differ in it
    first, alt = {}, r["alt"]
    for i in np.flatnonzero(keep):  # one position each: a residue's first alternate, beside its atoms without one
        if alt[i] not in ".?" and first.setdefault(ids[i], alt[i]) != alt[i]:
            keep[i] = False
    if first:
        notes.append("Of atoms with several positions the first is shown")
    k = np.flatnonzero(keep)
    pick = lambda v: np.array([v[i] for i in k])
    ids, xyz = ids[k], xyz[k]
    new = np.r_[True, ids[1:] != ids[:-1]]
    res, head = np.cumsum(new) - 1, np.flatnonzero(new)
    el = {e: _element(e) for e in set(r["el"])}
    names = np.char.replace(pick(r["name"]), "*", "'")  # C1* is C1' in files from before 2007
    b = Bio(names, res, pick(r["resname"])[head], pick(r["chain"])[head], pick(r["num"])[head], None, None, notes=notes)
    at = Atoms(b, xyz)
    b.kind = _kinds(b, at, pick(r["het"])[head], None if r["polymer"] is None else pick(r["polymer"])[head])
    b.ss = np.where(b.kind == "n", "N", "C")
    where = {}
    for i, j in enumerate(k[head]):
        ch, n = key[j]
        if n.lstrip("-").isdigit() and b.kind[i] == "p":
            where.setdefault((ch, int(n)), []).append(i)
    for code, ch, lo, hi in ranges:
        for n in range(lo, min(hi, lo + 10_000) + 1):
            b.ss[where.get((ch, n), [])] = code
    if (b.kind == "p").any() and not np.isin(b.ss, ("H", "E")).any():
        b.ss_from = "computed"
        b.ss[:] = np.where(b.kind == "p", assign_ss(b, at), b.ss)
        notes.append("The file names no helices or strands: they were found from the hydrogen bonds")
    return Structure(np.array([el[r["el"][i]] for i in k], int), xyz * ANGSTROM, None, path, bio=b)


class Atoms:
    """Named atoms of the residues: at("CA") -> (n residues, 3) positions in Å, nan where a residue lacks it."""
    def __init__(self, bio, xyz):
        self.bio, self.xyz, self.n = bio, xyz, len(bio.resname)

    def __call__(self, *names):
        out = np.full((self.n, 3), np.nan)
        for name in reversed(names):  # the first name counts
            i = np.flatnonzero(self.bio.name == name)
            out[self.bio.res[i]] = self.xyz[i]
        return out


def _dist(a, b):
    return np.linalg.norm(a - b, axis=1)


def _kinds(b, at, het, polymer):
    has = lambda *n: np.isfinite(at(*n)).all(1)
    p, n = has("CA") & has("C") & has("N"), has("C4'") & has("C1'")
    if polymer is None:  # a PDB file: its ATOM lines, and modified residues (HETATM) bonded into the chain
        near = lambda x, y, d: _dist(at(x)[:-1], at(y)[1:]) < d  # nan: False
        link = near("C", "N", 2.0) | near("O3'", "P", 2.2) if at.n > 1 else np.zeros(0, bool)
        polymer = ~het | np.r_[link, False] | np.r_[False, link]
    water = np.isin(b.resname, list(WATER))
    alone = (has("CA") | has("P")) & polymer & ~p & ~n  # a trace of single atoms per residue: drawn as a coil
    return np.where(water, "w", np.where(polymer & (p | alone & has("CA")), "p", np.where(polymer & (n | alone), "n", "l")))


# ---- helices and strands -------------------------------------------------------------------------------------------
def assign_ss(b, at):
    """"H", "E" or "C" per residue from the backbone's hydrogen bonds, after Kabsch and Sander (DSSP, Biopolymers 22 (1983)
    2577), simplified: a hydrogen bond is an electrostatic energy below -0.5 kcal/mol; two turns of 3, 4 or 5 residues in
    a row make a helix (all three kinds "H"); two neighbouring residues that both bridge to another strand make a strand."""
    n, out = at.n, np.full(at.n, "C")
    N, CA, C, O = at("N"), at("CA"), at("C"), at("O", "OXT")
    ok = np.isfinite(np.hstack([N, CA, C, O])).all(1) & (b.kind == "p")
    if ok.sum() < 5:
        return out
    link = np.r_[False, ok[1:] & ok[:-1] & (_dist(C[:-1], N[1:]) < 2.5)]  # bonded to the residue before
    H = np.full((n, 3), np.nan)
    i = np.flatnonzero(link & (b.resname != "PRO"))
    co = C[i - 1] - O[i - 1]
    H[i] = N[i] + co / np.linalg.norm(co, axis=1)[:, None]
    idx = np.flatnonzero(ok)
    pr = idx[close_pairs(CA[idx], np.full(len(idx), 4.6))]
    a, d = np.r_[pr[:, 0], pr[:, 1]], np.r_[pr[:, 1], pr[:, 0]]  # a: the residue whose C=O accepts, d: whose N-H gives
    with np.errstate(invalid="ignore"):
        e = 27.9 * (1 / _dist(O[a], N[d]) + 1 / _dist(C[a], H[d]) - 1 / _dist(O[a], H[d]) - 1 / _dist(C[a], N[d]))
        m = (e < -0.5) & (np.abs(a - d) > 1)
    w = n + 4  # a bond as one number, with room for the neighbours looked up below
    bonds = np.unique((a[m] + 2) * w + d[m] + 2)
    hb = lambda i, j: np.isin((i + 2) * w + j + 2, bonds)
    seg = np.cumsum(~link)  # residues of one unbroken piece of chain
    for k in (3, 4, 5):
        i = np.arange(n - k)
        turn = hb(i, i + k) & (seg[i] == seg[i + k])
        for s in np.flatnonzero(turn[1:] & turn[:-1]) + 1:
            out[s:s + k] = "H"
    i, j = pr[np.abs(pr[:, 0] - pr[:, 1]) > 2].T if len(pr) else np.zeros((2, 0), int)
    bridge = (hb(i - 1, j) & hb(j, i + 1) | hb(j - 1, i) & hb(i, j + 1) | hb(i, j) & hb(j, i) | hb(i - 1, j + 1) & hb(j - 1, i + 1))
    e = np.zeros(n + 2, bool)
    e[np.r_[i[bridge], j[bridge]] + 1] = True
    e[1:-1] |= e[:-2] & e[2:]  # one residue between two that bridge
    e = e[1:-1] & (e[:-2] | e[2:])
    out[e & (out == "C")] = "E"
    return out


# ---- cartoon -------------------------------------------------------------------------------------------------------
STEPS = 8  # rings of points per residue
WIDTH = {"C": 0.25, "H": 1.25, "E": 1.05, "N": 1.05}  # half the ribbon's width, Å
THICK = {"C": 0.25, "H": 0.2, "E": 0.2, "N": 0.2}
ROUND = 1.89  # an alpha helix's slope around its axis over Catmull-Rom's: halfway between two residues it is as wide as at them
ARROW = 1.75  # half the width of an arrow's base, Å


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _profile():
    """The cross-section's 16 points, four per side so that the edges stay sharp: on the unit square, on the unit circle."""
    s = np.linspace(-1, 1, 4)
    sq, nq = [], []
    for k in range(4):
        c, d = np.array([(1, 0), (0, 1), (-1, 0), (0, -1)][k], float), np.array([(0, 1), (-1, 0), (0, -1), (1, 0)][k], float)
        sq.append(c + s[:, None] * d)
        nq.append(np.tile(c, (4, 1)))
    ang = np.concatenate([np.pi / 2 * k + np.pi / 4 * s for k in range(4)])
    return np.concatenate(sq), np.concatenate(nq), np.column_stack([np.cos(ang), np.sin(ang)])


_SQUARE, _SQUARE_N, _CIRCLE = _profile()


def _ribbon(P, W, ss, across):
    """(points, normals, triangles, residue of each point) of the ribbon through P with the width along W, for residues
    whose shape ss says. across: W may point either way and is turned to follow its neighbour (a protein's C=O)."""
    n, strand = len(P), ss == "E"
    if across:
        flip = np.r_[1.0, np.cumprod(np.where((W[1:] * W[:-1]).sum(1) < 0, -1.0, 1.0))]
        W = W * flip[:, None]
    mid = np.flatnonzero(strand[1:-1] & strand[:-2] & strand[2:]) + 1  # a strand's zigzag flattened
    P, W = P.copy(), W.copy()
    P[mid], W[mid] = (P[mid - 1] + 2 * P[mid] + P[mid + 1]) / 4, (W[mid - 1] + 2 * W[mid] + W[mid + 1]) / 4
    ext = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])  # a cubic through the residues, Catmull-Rom's slopes
    slope = (ext[2:] - ext[:-2]) / 2
    helix = np.flatnonzero((ss[1:-1] == "H") & (ss[:-2] == "H") & (ss[2:] == "H")) + 1
    if len(helix):  # those cut the corners of a turn of 3.6 residues: around the axis they must be steeper to stay round
        c = np.zeros((n + 1, 3))
        d2 = ext[:-2] - 2 * P + ext[2:]  # points at the axis
        c[2:-2] = np.cross(d2[1:-2], d2[2:-1])
        ax = _unit(c[helix] + c[helix + 1])
        along = (slope[helix] * ax).sum(1)[:, None] * ax
        slope[helix] = along + ROUND * (slope[helix] - along)
        W[helix] = ax * np.where((ax * W[helix]).sum(1) < 0, -1.0, 1.0)[:, None]  # the ribbon stands parallel to the axis
    tip = strand & ~np.r_[strand[1:], False]
    tip[0] = False
    u = np.linspace(0, n - 1, (n - 1) * STEPS + 1)
    base = np.maximum(np.flatnonzero(tip) - 1.0, 0)  # the arrow starts a residue before the strand's end: two rings there
    u = np.sort(np.r_[u, base + 1e-6])
    i = np.minimum(u.astype(int), n - 2)
    t = (u - i)[:, None]
    a, b, c, d = P[i], P[i + 1], slope[i], slope[i + 1]
    X = a + c * t + (3 * (b - a) - 2 * c - d) * t**2 + (2 * (a - b) + c + d) * t**3
    T = _unit(c + 2 * (3 * (b - a) - 2 * c - d) * t + 3 * (2 * (a - b) + c + d) * t**2)
    w = W[i] * (1 - t) + W[i + 1] * t
    w = _unit(w - (w * T).sum(1)[:, None] * T)
    nrm = np.cross(T, w)
    r = np.minimum((u + 0.5).astype(int), n - 1)
    # the shape changes over half a residue around the border of two
    wide, thick, flat = (np.array([m[s] for s in ss]) for m in (WIDTH, THICK, dict(C=0.0, H=1.0, E=1.0, N=1.0)))
    wide[tip], thick[tip], flat[tip] = WIDTH["C"], THICK["C"], 0.0  # after its arrow a strand goes on as a coil
    f = np.clip(2 * t[:, 0] - 0.5, 0, 1)
    f = f * f * (3 - 2 * f)
    A, B, Q = (v[i] * (1 - f) + v[i + 1] * f for v in (wide, thick, flat))
    for e in np.flatnonzero(tip):
        m = (u > e - 1 + 5e-7) & (u <= e)
        A[m] = ARROW + (WIDTH["C"] - ARROW) * (u[m] - (e - 1))
        B[m], Q[m] = THICK["E"], 1.0
    q = Q[:, None, None]
    form = (_SQUARE * q + _CIRCLE * (1 - q)) * np.stack([A, B], -1)[:, None]
    fn = _unit((_SQUARE_N * q + _CIRCLE * (1 - q)) / np.stack([A, B], -1)[:, None])
    frame = np.stack([w, nrm], 1)
    pts, nor = X[:, None] + form @ frame, fn @ frame
    m = len(u)
    k = np.concatenate([np.arange(3) + 4 * s for s in range(4)])
    q0 = (np.arange(m - 1)[:, None] * 16 + k).ravel()
    tri = np.concatenate([np.column_stack([q0, q0 + 1, q0 + 17]), np.column_stack([q0, q0 + 17, q0 + 16])])
    caps, cn, ct = [], [], []
    for e, s in ((0, -1), (m - 1, 1)):  # the two ends closed
        o = 16 * m + len(caps) * 16
        caps.append(pts[e])
        cn.append(np.tile(s * T[e], (16, 1)))
        fan = np.column_stack([np.full(14, o), o + np.arange(1, 15), o + np.arange(2, 16)])
        ct.append(fan if s > 0 else fan[:, ::-1])
    return (np.concatenate([pts.reshape(-1, 3), *caps]), np.concatenate([nor.reshape(-1, 3), *cn]), np.concatenate([tri, *ct]),
            np.concatenate([np.repeat(r, 16), np.full(16, r[0]), np.full(16, r[-1])]))


_BOX = np.array([[a, b, c] for a in (0, 1) for b in (-1, 1) for c in (-1, 1)], float)
_SIDES = [((0, 1, 3, 2), (-1, 0, 0)), ((4, 6, 7, 5), (1, 0, 0)), ((0, 4, 5, 1), (0, -1, 0)), ((2, 3, 7, 6), (0, 1, 0)),
          ((0, 2, 6, 4), (0, 0, -1)), ((1, 5, 7, 3), (0, 0, 1))]


def _boxes(start, end, normal, width, thick, res):
    """Flat boxes from start to end, `width` and `thick` half across, facing `normal`."""
    x = end - start
    e = _unit(x)
    nz = _unit(normal - (normal * e).sum(1)[:, None] * e)
    y = np.cross(nz, e)
    corner = start[:, None] + _BOX[:, :1] * x[:, None] + _BOX[:, 1:2] * width * y[:, None] + _BOX[:, 2:] * thick * nz[:, None]
    n, axes = len(start), np.stack([e, y, nz], 1)
    pts = np.concatenate([corner[:, list(c)] for c, _ in _SIDES], 1)  # (n, 24, 3)
    nor = np.concatenate([np.repeat((np.array(d, float) @ axes)[:, None], 4, 1) for _, d in _SIDES], 1)
    q = np.arange(6)[:, None] * 4 + np.array([[0, 1, 2], [0, 2, 3]]).reshape(1, -1)
    tri = (np.arange(n)[:, None, None] * 24 + q[None]).reshape(-1, 3)
    return pts.reshape(-1, 3), nor.reshape(-1, 3), tri, np.repeat(res, 24)


def pieces(b, at):
    """[(kind, residues)] of the unbroken pieces of chain a ribbon runs through, two residues at least."""
    trace = np.where((b.kind == "n")[:, None], at("C4'", "P"), at("CA"))
    ok = np.isfinite(trace).all(1) & np.isin(b.kind, ("p", "n"))
    far = np.r_[np.inf, _dist(trace[1:], trace[:-1])]
    with np.errstate(invalid="ignore"):
        cut = ~ok | ~np.r_[False, ok[:-1]] | ~(far < np.where(b.kind == "n", 8.5, 4.5))
    cut[1:] |= (b.chain[1:] != b.chain[:-1]) | (b.kind[1:] != b.kind[:-1])
    starts = np.flatnonzero(cut)
    out = [np.arange(s, e) for s, e in zip(starts, np.r_[starts[1:], len(cut)]) if e - s > 1]
    return [(b.kind[i[0]], i) for i in out], trace


def cartoon(s):
    """(points in bohr, normals, triangles, residue of each point) of Structure s's cartoon: ribbons for helices, arrows
    for strands, tubes for the rest; a ribbon along a nucleic acid with a plate per base. None without a chain."""
    b, at = s.bio, Atoms(s.bio, np.asarray(s.xyz, float) / ANGSTROM)
    segs, trace = pieces(b, at)
    side = at("O", "OXT") - at("C")
    c1 = at("C1'")
    out = []
    for kind, i in segs:
        P = trace[i]
        T = np.gradient(P, axis=0)
        W = side[i] if kind == "p" else np.cross(c1[i] - P, T)
        bad = ~np.isfinite(W).all(1)
        W = np.where(bad[:, None], np.cross(T, [0.3, 0.5, 0.8]), W)  # an atom is missing: any direction across
        *mesh, r = _ribbon(P, _unit(W), b.ss[i] if not bad.all() else np.full(len(i), "C"), kind == "p")
        out.append((*mesh, i[r]))
    ring = {n: at(n) for n in ("N1", "C2", "N3", "C4", "C5", "C6")}
    centre = sum(ring.values()) / 6
    k = np.flatnonzero((b.kind == "n") & np.isfinite(np.hstack([centre, c1, trace])).all(1))
    if len(k):
        normal = np.cross(ring["N3"][k] - ring["N1"][k], ring["C5"][k] - ring["N1"][k])
        x = _unit(centre[k] - c1[k])
        tip = np.max([((v[k] - c1[k]) * x).sum(1) for v in ring.values()], 0) + 0.7
        out.append(_boxes(c1[k], c1[k] + tip[:, None] * x, normal, 1.0, 0.2, k))
        out.append(_boxes(trace[k], c1[k] + 0.2 * x, normal, 0.25, 0.2, k))
    if not out:
        return None
    off = np.cumsum([0] + [len(o[0]) for o in out[:-1]])
    return (np.concatenate([o[0] for o in out]) * ANGSTROM, np.concatenate([o[1] for o in out]),
            np.concatenate([o[2] + k for o, k in zip(out, off)]), np.concatenate([o[3] for o in out]))


def chain_colours(b):
    """{chain: "#rrggbb"}, the longest chain first (chains of one length as in the file); past the list the same colours
    again, each time darker."""
    out, at = {}, b.chain[np.isin(b.kind, ("p", "n"))].tolist()
    for c, _ in Counter(at).most_common():
        n = len(out)
        f = (1.0, 0.75, 0.55)[n // len(CHAIN_COLOURS) % 3]
        h = CHAIN_COLOURS[n % len(CHAIN_COLOURS)]
        out[c] = "#" + "".join(f"{round(int(h[k:k + 2], 16) * f):02x}" for k in (1, 3, 5))
    return out


def residue_rgb(b, by, one="#7fb2dc"):
    """(residues, 3) uint8 colours: by "chain", "ss" (helix, strand, coil) or "one"."""
    rgb = lambda c: [int(c[k:k + 2], 16) for k in (1, 3, 5)]
    if by == "one":
        return np.tile(np.array(rgb(one), np.uint8), (len(b.chain), 1))
    if by == "ss":
        return np.array([rgb(SS_COLOURS[x]) for x in b.ss], np.uint8)
    col = chain_colours(b)
    return np.array([rgb(col.get(c, "#a9b4bf")) for c in b.chain], np.uint8)
