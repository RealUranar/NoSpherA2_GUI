"""Crystal side of a CIF: symmetry, packing, molecules, ADPs. Pure numpy, no Qt."""
import math, re
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np

from nosgui.cube import ANGSTROM
from nosgui.results import read_text
from nosgui.structure import BY_Z, ELEMENTS, UNKNOWN, Structure, bonds, cell_matrix, close_pairs

MERGE_A = 0.05  # atoms closer than this are one site (special positions)
CLASH_A = 1.2  # atoms of two disorder parts closer than this cannot both be there: they share a site
# Bondi 1964 (+ Mantina 2009 for alkali/alkaline earth); others fall back to 2.0
VDW = {"H": 1.20, "He": 1.40, "Li": 1.82, "Be": 1.53, "B": 1.92, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47,
       "Ne": 1.54, "Na": 2.27, "Mg": 1.73, "Al": 1.84, "Si": 2.10, "P": 1.80, "S": 1.80, "Cl": 1.75, "Ar": 1.88,
       "K": 2.75, "Ca": 2.31, "Ni": 1.63, "Cu": 1.40, "Zn": 1.39, "Ga": 1.87, "Ge": 2.11, "As": 1.85, "Se": 1.90,
       "Br": 1.85, "Kr": 2.02, "Pd": 1.63, "Ag": 1.72, "Cd": 1.58, "In": 1.93, "Sn": 2.17, "Sb": 2.06, "Te": 2.06,
       "I": 1.98, "Xe": 2.16, "Pt": 1.75, "Au": 1.66, "Hg": 1.55, "Tl": 1.96, "Pb": 2.02, "Bi": 2.07, "U": 1.86}


# ---------------------------------------------------------------- CIF reading

def cif_blocks(path):
    """[(name, {tag: [values]})] per data block; single items are one-element lists, tags use '_' for '.'. Atoms without
    a position are left out of the atom list; their labels are the item "no position"."""
    tokens, text = [], None
    for l in read_text(path).splitlines():
        if text is not None:
            if l.startswith(";"):
                tokens.append("\n" + "\n".join(text))  # a leading newline marks a value that is never a tag
                text = None
            else:
                text.append(l)
            continue
        if l.startswith(";"):
            text = [l[1:]]
            continue
        tokens += [t for t in re.findall(r"'[^']*'(?=\s|$)|\"[^\"]*\"(?=\s|$)|#.*|\S+", l) if not t.startswith("#")]
    blocks, items, i = [], None, 0
    keyword = lambda t: t.lower() in ("loop_", "global_", "stop_") or t[:5].lower() in ("data_", "save_")
    while i < len(tokens):
        t = tokens[i]
        if items is None and (t.startswith("_") or t.lower() == "loop_"):  # items before any data_: one unnamed block
            items = {}
            blocks.append(("", items))
        if t[:5].lower() == "data_":
            items = {}
            blocks.append((t[5:], items))
            i += 1
        elif items is None or t[:5].lower() == "save_" or t.lower() == "global_":
            i += 1
        elif t.lower() == "loop_":
            i, tags = i + 1, []
            while i < len(tokens) and tokens[i].startswith("_"):
                tags.append(tokens[i].lower().replace(".", "_"))
                i += 1
            vals = []
            while i < len(tokens) and not tokens[i].startswith("_") and not keyword(tokens[i]):
                vals.append(_unquote(tokens[i]))
                i += 1
            if "_atom_site_fract_x" in tags:
                if len(vals) % len(tags):
                    raise ValueError(f"{Path(path).name} is not complete: a line of its atom list is cut short.")
                rows, at = [vals[k:k + len(tags)] for k in range(0, len(vals), len(tags))], [k for k, t in enumerate(tags) if "_fract_" in t]
                there = [any(r[k] not in ("?", ".") for k in at) for r in rows]
                items["no position"] = [r[tags.index("_atom_site_label")] if "_atom_site_label" in tags else "?" for r, ok in zip(rows, there) if not ok]
                vals = [v for r, ok in zip(rows, there) if ok for v in r]
            for k, tag in enumerate(tags):
                items[tag] = vals[k :: len(tags)]
        elif t.startswith("_") and i + 1 < len(tokens):
            items[t.lower().replace(".", "_")] = [_unquote(tokens[i + 1])]
            i += 2
        else:
            i += 1
    return blocks


def _unquote(t):
    if t.startswith("\n"):
        return t[1:]
    return t[1:-1] if len(t) > 1 and t[0] in "'\"" and t[-1] == t[0] else t


def cif_number(v):
    """(value, su) of '1.234(5)'; '?' and '.' give nan."""
    m = re.fullmatch(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(?:\((\d+)\))?\s*", v)
    if m is None:
        return math.nan, math.nan
    val, su = m[1], m[2]
    if su is None:
        return float(val), 0.0
    mant = val.lower().split("e")
    dec = len(mant[0].split(".")[1]) if "." in mant[0] else 0
    exp = int(mant[1]) if len(mant) > 1 else 0
    return float(val), int(su) * 10.0 ** (exp - dec)


def parse_symop(s):
    """'-x+1/2, y+1/2, -z' -> (3x3 int rotation, translation as fractions)."""
    rot, tr = np.zeros((3, 3), int), np.zeros(3)
    parts = s.replace(" ", "").lower().split(",")
    if len(parts) != 3:
        raise ValueError(f"'{s}' is not a symmetry operation (one with spaces needs quotes in the file: 'x, y, z')")
    for r, p in enumerate(parts):
        for sign, coef, ax in re.findall(r"([+-]?)([\d./]*)\*?([xyz]?)", p):
            if not coef and not ax:
                continue
            f = (-1 if sign == "-" else 1) * (float(eval_fraction(coef)) if coef else 1.0)
            if ax:
                rot[r, "xyz".index(ax)] += round(f)
            else:
                tr[r] += f
    return rot, tr


def eval_fraction(s):
    a, _, b = s.partition("/")
    return float(a) / float(b) if b else float(a)


def _element(symbol, label=False):
    """Atomic number of a type symbol, in capitals too (CL, BR); in a label the case decides: CA1 is a carbon."""
    m = re.match(r"([A-Za-z])([a-z]?)" if label else r"([A-Za-z])([A-Za-z]?)", symbol)
    if m is None:
        return 0
    two, one = m[0].capitalize(), m[1].upper()
    if two in ELEMENTS:
        return ELEMENTS[two][0]
    return 1 if one == "D" else ELEMENTS[one][0] if one in ELEMENTS else 0


@dataclass
class Crystal:
    params: tuple             # a, b, c (Å), alpha, beta, gamma (deg)
    cell: np.ndarray          # (3,3) bohr, rows a b c (structure.cell_matrix)
    rot: np.ndarray           # (m,3,3) int, op 0 is the identity
    trans: np.ndarray         # (m,3) fractions
    labels: list
    z: np.ndarray             # (n,) atomic numbers
    frac: np.ndarray          # (n,3)
    occupancy: np.ndarray
    uiso: np.ndarray          # (n,) Å², nan if not given
    uiso_su: np.ndarray
    adp_type: list            # 'Uani', 'Uiso', ... as in the file ('' if absent)
    u_cif: np.ndarray         # (n,3,3) U_ij in the CIF convention (Å², a*b*c* scaled); nan rows for isotropic atoms
    part: np.ndarray          # (n,) int disorder group, 0 = not disordered
    assembly: list
    symmetry_order: np.ndarray | None  # _atom_site_site_symmetry_order, if given
    multiplicity: np.ndarray | None    # _atom_site_symmetry_multiplicity, if given
    spacegroup: str | None = None
    number: int | None = None
    formula_z: int | None = None
    warnings: list = field(default_factory=list)  # what may make the picture or a result wrong
    notes: list = field(default_factory=list)     # what is only good to know
    source: Path | None = None

    @property
    def A(self):
        """Orthogonalisation matrix in Å: cartesian = A @ fractional."""
        return self.cell.T / ANGSTROM


def read_crystal(path):
    path = Path(path)
    blocks = [(n, b) for n, b in cif_blocks(path) if b.get("_atom_site_fract_x")]
    if not blocks:
        raise ValueError(f"{path.name} has no atom list with fractional coordinates.")
    name, block = blocks[0]
    first = lambda *tags: next((block[t][0] for t in tags if t in block and block[t][0] not in "?."), None)
    num = lambda v: cif_number(v)[0]
    params = tuple(num(first(f"_cell_{k}") or "nan") for k in
                   ("length_a", "length_b", "length_c", "angle_alpha", "angle_beta", "angle_gamma"))
    if any(math.isnan(p) for p in params):
        raise ValueError(f"{path.name} has no complete unit cell.")
    if min(params) <= 0:
        raise ValueError(f"{path.name} has a unit cell with a length or angle of 0.")
    warnings, notes = [], []
    spacegroup = first("_space_group_name_h-m_alt", "_symmetry_space_group_name_h-m")
    nr = first("_space_group_it_number", "_symmetry_int_tables_number")
    if len(blocks) > 1:
        notes.append(f"This is data_{name}, the first of {len(blocks)} structures in the file")
    if lost := block.get("no position"):
        notes.append(f"Not shown, no position in the file: {', '.join(lost)}. NoSpherA2 cannot read these lines: take them out before a calculation")
    ops = block.get("_space_group_symop_operation_xyz") or block.get("_symmetry_equiv_pos_as_xyz")
    if not ops:
        group = spacegroup or (f"number {nr}" if nr else "")
        if re.sub(r"\s", "", group).upper() not in ("", "P1", "NUMBER1"):
            warnings.append(f"The file lists no symmetry operations, although its space group is {group}: it is shown as P1, so the "
                            "cell, packing, contacts and Hirshfeld inputs lack the symmetry copies")
        elif not group:
            notes.append("The file names no space group and lists no symmetry operations: it is shown as P1")
        ops = ["x,y,z"]
    rt = [parse_symop(o) for o in ops]
    rot, trans = np.array([r for r, _ in rt]), np.array([t for _, t in rt])
    ident = next((k for k in range(len(rot)) if (rot[k] == np.eye(3)).all() and np.allclose(trans[k] % 1, 0)), None)
    if ident is None:
        notes.append("The symmetry operations in the file do not include x,y,z: it was added as number 1")
        rot, trans = np.concatenate([np.eye(3, dtype=int)[None], rot]), np.concatenate([np.zeros((1, 3)), trans])
    elif ident:
        order = [ident] + [k for k in range(len(rot)) if k != ident]
        rot, trans = rot[order], trans[order]
        notes.append("x,y,z is not the first symmetry operation in the file: here it is number 1, which shifts the numbers in symmetry codes")

    labels = block["_atom_site_label"] if "_atom_site_label" in block else [f"X{i + 1}" for i in range(len(block["_atom_site_fract_x"]))]
    n = len(labels)
    col = lambda tag, default: block[tag] if tag in block and len(block[tag]) == n else [default] * n
    types = col("_atom_site_type_symbol", None)
    z = np.array([_element(t) if t not in (None, "?", ".") else _element(l, label=True) for t, l in zip(types, labels)])
    frac = np.array([[num(v) for v in block[f"_atom_site_fract_{k}"]] for k in "xyz"]).T
    occ = np.array([num(v) if v not in "?." else 1.0 for v in col("_atom_site_occupancy", "1")])
    adp_tag = "_atom_site_adp_type" if "_atom_site_adp_type" in block else "_atom_site_thermal_displace_type"
    adp_type = [v if v not in "?." else "" for v in col(adp_tag, "")]
    uiso = np.array([cif_number(v) for v in col("_atom_site_u_iso_or_equiv", "?")])
    if "_atom_site_u_iso_or_equiv" not in block and "_atom_site_b_iso_or_equiv" in block:
        uiso = np.array([cif_number(v) for v in col("_atom_site_b_iso_or_equiv", "?")]) / (8 * np.pi ** 2)
    groups = col("_atom_site_disorder_group", ".")
    names = {g: k + 1 for k, g in enumerate(dict.fromkeys(g for g in groups if not re.fullmatch(r"-?\d+|[?.]", g)))}
    part = np.array([int(g) if re.fullmatch(r"-?\d+", g) else names.get(g, 0) for g in groups])
    asm = [v if v not in "?." else "" for v in col("_atom_site_disorder_assembly", ".")]
    ints = lambda tag: np.array([int(num(v)) if v not in "?." else 1 for v in block[tag]]) if tag in block else None

    A = cell_matrix(*params)
    rlen = np.linalg.norm(np.linalg.inv(A.T), axis=1)  # a*, b*, c* in 1/Å
    u = np.full((n, 3, 3), np.nan)
    index = {l: i for i, l in enumerate(labels)}
    ij = [(0, 0), (1, 1), (2, 2), (1, 2), (0, 2), (0, 1)]
    for kind, scale in (("u", lambda i, j: 1.0), ("b", lambda i, j: 1 / (8 * np.pi ** 2)),
                        ("beta", lambda i, j: 1 / (2 * np.pi ** 2 * rlen[i] * rlen[j]))):
        tags = [f"_atom_site_aniso_{kind}_{i + 1}{j + 1}" for i, j in ij]
        if "_atom_site_aniso_label" in block and all(t in block for t in tags):
            for r, lab in enumerate(block["_atom_site_aniso_label"]):
                if lab in index:
                    m = np.zeros((3, 3))
                    for (i, j), t in zip(ij, tags):
                        m[i, j] = m[j, i] = num(block[t][r]) * scale(i, j)
                    u[index[lab]] = m
            break

    zf = first("_cell_formula_units_z")
    return Crystal(params, A * ANGSTROM, rot, trans, labels, z, frac, occ, uiso[:, 0], uiso[:, 1], adp_type, u,
                   part, asm, ints("_atom_site_site_symmetry_order"), ints("_atom_site_symmetry_multiplicity"),
                   spacegroup, int(num(nr)) if nr else None, int(num(zf)) if zf else None, warnings, notes, path)


# ---------------------------------------------------------------- geometry helpers

def fractional(c, xyz):
    return np.asarray(xyz) @ np.linalg.inv(c.cell)


def cartesian(c, frac):
    return np.asarray(frac) @ c.cell


def reciprocal_axes(c):
    """Rows a*, b*, c* in cartesian coordinates (1/bohr)."""
    return np.linalg.inv(c.cell).T


def parts(c):
    return sorted({int(p) for p in c.part if p})


def sites(c):
    """The disordered sites, each {part: its atoms (asymmetric-unit indices)}: parts that stand in for one another.
    The file's disorder assemblies when it names them all; else atoms of two parts belong to one site when they are too
    close to exist together or hang on the same ordered atom, sites with the same parts at the same occupancies move
    together and count as one, and so does a piece found with one part only, with the site that has this part."""
    if "_sites" in c.__dict__:
        return c._sites
    d = [int(i) for i in np.flatnonzero(c.part)]
    root = {i: i for i in d}

    def find(i):
        while root[i] != i:
            i = root[i]
        return i

    named = bool(d) and all(c.assembly[i] for i in d)
    if named:
        first = {}
        for i in d:
            root[i] = first.setdefault(c.assembly[i], i)
    elif d:
        x, r = c.frac @ c.A.T, _rcov(c.z) * 1.2
        dist = np.linalg.norm(x[d][:, None] - x[None], axis=-1)
        bonded = dist < r[d][:, None] + r[None]
        hang = bonded & (c.part == 0)  # on which ordered atoms each hangs
        for m, i in enumerate(d):
            for n, j in enumerate(d[:m]):
                if bonded[m, j] if c.part[i] == c.part[j] else dist[m, j] < CLASH_A or (hang[m] & hang[n]).any():
                    root[find(i)] = find(j)
    found = {}
    for i in d:
        found.setdefault(find(i), {}).setdefault(int(c.part[i]), []).append(i)
    if named:
        c._sites = [dict(sorted(s.items())) for s in found.values()]
        return c._sites
    merged = {}
    for s in found.values():
        key = tuple((p, round(float(np.mean(c.occupancy[a])), 2)) for p, a in sorted(s.items())) if len(s) > 1 else None
        merged.setdefault(key, []).append(s)
    single = merged.pop(None, [])
    out = []
    for group in merged.values():
        out.append({p: sorted(i for s in group for i in s[p]) for p in sorted(group[0])})
    rest = {}
    for s in single:
        (p, atoms), = s.items()
        homes = [o for o in out if p in o]
        home = homes[0] if len(homes) == 1 else rest
        home[p] = sorted(home.get(p, []) + atoms)
    out += [dict(sorted(rest.items()))] if rest else []
    c._sites = sorted(out, key=lambda s: min(min(a) for a in s.values()))
    return c._sites


def part_occupancy(c, atoms):
    return float(np.mean(c.occupancy[atoms]))


def part_choices(c):
    """[(value, name)] of what can be chosen as `part` everywhere here: a part number, or (site, part) where two
    independent sites use the same number. Every other site then shows its most occupied part."""
    ss, out = sites(c), []
    for k, s in enumerate(ss):
        for p, atoms in s.items():
            heavy = [c.labels[i] for i in atoms if c.z[i] != 1] or [c.labels[i] for i in atoms]
            where = f" ({', '.join(heavy[:3])}{' …' * (len(heavy) > 3)})" if len(ss) > 1 else ""
            out.append(((k, p) if sum(p in o for o in ss) > 1 else p, f"PART {p}, {part_occupancy(c, atoms):.0%}{where}"))
    return out


def conformer(c, part):
    """The part every site shows for the choice `part` (part_choices): its own when chosen, else the most occupied."""
    if isinstance(part, list):  # from a saved scene
        part = tuple(part)
    return [part[1] if isinstance(part, tuple) and part[0] == k else part if part in s else
            max(s, key=lambda p: (part_occupancy(c, s[p]), -abs(p))) for k, s in enumerate(sites(c))]


def molecule_part(c, part=None):
    """The choice (part_choices) one molecule is made with: `part`, or while every part is shown the most occupied one, the
    first on a tie; None without disorder."""
    if part is not None or not sites(c):
        return part
    p = conformer(c, None)[0]
    return next(v for v, _ in part_choices(c) if v in (p, (0, p)))


def symmetry_code(op, cell):
    """ORTEP/Mercury code '2_655' for 0-based op and integer cell translation; '2_(10,6,6)' where one digit is not enough."""
    n = [5 + int(t) for t in cell]
    return f"{op + 1}_" + ("".join(map(str, n)) if 0 <= min(n) and max(n) <= 9 else f"({','.join(map(str, n))})")


def parse_symmetry_code(code):
    """'2_655' and '2_(6,5,5)' -> (1, (1, 0, 0)); '.' and '8' (no translation) are allowed."""
    if code in (".", "?", ""):
        return 0, (0, 0, 0)
    op, _, t = code.partition("_")
    return int(op) - 1, tuple(int(d) - 5 for d in (t.strip("()").split(",") if "," in t else t or "555"))


@dataclass
class Origin:
    """Where each generated atom comes from: frac = rot[op] @ frac[atom] + trans[op] + cell."""
    atom: np.ndarray
    op: np.ndarray
    cell: np.ndarray
    mol: np.ndarray

    @property
    def codes(self):
        return [symmetry_code(o, t) for o, t in zip(self.op, self.cell)]


def site_labels(c, origin):
    """Labels of the asymmetric unit, with '_2_655' appended for atoms not at 1_555."""
    return [c.labels[a] + ("" if o == 0 and not t.any() else "_" + symmetry_code(o, t))
            for a, o, t in zip(origin.atom, origin.op, origin.cell)]


def _frac(c, atom, op, cell):
    return np.einsum("nij,nj->ni", c.rot[op], c.frac[atom]) + c.trans[op] + cell


def _structure(c, atom, op, cell):
    part = c.part[atom].astype(int) if len(atom) else None
    if part is not None and (part < 0).any():  # a negative PART does not bond to its own symmetry copies: a number each
        img = np.unique(np.column_stack([op, cell]).astype(int), axis=0, return_inverse=True)[1].ravel()
        part = np.where(part < 0, part - 1000 * img, part)
    return Structure(c.z[atom], _frac(c, atom, op, cell) @ c.cell, c.cell.copy(), c.source, part)


def _components(s):
    root = np.arange(len(s.z))
    find = lambda i: i if root[i] == i else find(root[i])
    for i, j in bonds(s):
        a, b = find(i), find(j)
        root[max(a, b)] = min(a, b)
    lab = np.array([find(i) for i in range(len(root))], int)
    return np.unique(lab, return_inverse=True)[1]


def _build(c, atom, op, cell, mol=None):
    atom, op, cell = np.asarray(atom, int), np.asarray(op, int), np.asarray(cell, int).reshape(-1, 3)
    s = _structure(c, atom, op, cell)
    return s, Origin(atom, op, cell, _components(s) if mol is None else np.asarray(mol, int))


def _keep(c, part):
    if part is None:
        return np.arange(len(c.z))
    keep = c.part == 0
    for s, p in zip(sites(c), conformer(c, part)):
        keep[s[p]] = True
    return np.flatnonzero(keep)


def _rcov(z):
    return np.array([BY_Z.get(int(k), UNKNOWN)[2] for k in z])


def _same_site(c, dfrac):
    """dfrac (..., 3) differences equal to a lattice vector within MERGE_A."""
    d = dfrac - np.round(dfrac)
    return np.linalg.norm(d @ c.A.T, axis=-1) < MERGE_A


# ---------------------------------------------------------------- builders

def asymmetric_unit(c, part=None):
    idx = _keep(c, part)
    return _build(c, idx, np.zeros(len(idx)), np.zeros((len(idx), 3)))


_OFF = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)])


def _near_cells(c, reach):
    """The cell shifts (of _OFF) that can bring an atom closer than `reach` Å to one it is less than half a cell away
    from along every axis: in a large cell only none."""
    half = 0.5 / np.linalg.norm(np.linalg.inv(c.A), axis=1)
    return _OFF[((_OFF == 0) | (half < reach)).all(1)]


def complete_molecules(c, part=None):
    """Grow the asymmetric unit along bonds through symmetry until every molecule is whole.
    An image that is a lattice translate of an atom already present is never added: a finite molecule
    cannot hold both, so special positions are merged and polymers stop after one repeat."""
    idx = _keep(c, part)
    nop = len(c.rot)
    cand_atom, cand_op = np.tile(idx, nop), np.repeat(np.arange(nop), len(idx))
    cand_f = _frac(c, cand_atom, cand_op, np.zeros((len(cand_atom), 3)))
    cand_r = _rcov(c.z[cand_atom])
    off = _near_cells(c, 2.4 * cand_r.max(initial=0))  # all 27 for every atom took seconds for a protein
    atoms, ops, cells = list(idx), [0] * len(idx), [np.zeros(3, int)] * len(idx)
    pos = {a: [c.frac[a]] for a in idx}  # asu atom -> fractional positions present
    frontier = list(range(len(idx)))
    while frontier:
        new = []
        for k in frontier:
            p = _frac(c, [atoms[k]], [ops[k]], [cells[k]])[0]
            base = -np.round(cand_f - p)
            t = base[:, None] + off[None]  # (m, 1 to 27, 3)
            d = np.linalg.norm((cand_f[:, None] + t - p) @ c.A.T, axis=-1)
            ok = (d < 1.2 * (cand_r[:, None] + _rcov([c.z[atoms[k]]])[0])) & (d > MERGE_A)
            mine, his = c.part[atoms[k]], c.part[cand_atom]
            ok &= ((his == mine) | (his == 0) | (mine == 0))[:, None]
            if mine < 0 or (his < 0).any():  # a negative PART bonds within its own symmetry copy only
                ok &= (((his >= 0) & (mine >= 0)) | (cand_op == ops[k]))[:, None] & (((his >= 0) & (mine >= 0))[:, None] | (t == cells[k]).all(-1))
            for m, o in zip(*np.nonzero(ok)):
                a, q = cand_atom[m], cand_f[m] + t[m, o]
                if _same_site(c, np.array(pos[a]) - q).any():
                    continue
                pos[a].append(q)
                atoms.append(a), ops.append(cand_op[m]), cells.append(t[m, o].astype(int))
                new.append(len(atoms) - 1)
        frontier = new
    return _build(c, atoms, ops, cells)


def _compose(c, k, op, cell):
    """Apply op k to atoms given as (op, cell): returns (op', cell') with the same meaning."""
    R = np.einsum("ij,njk->nik", c.rot[k], c.rot[op])
    t = np.einsum("ij,nj->ni", c.rot[k], c.trans[op] + cell) + c.trans[k]
    match = (c.rot[None] == R[:, None]).all((2, 3)) & np.isclose(((t[:, None] - c.trans[None]) + 0.5) % 1, 0.5, atol=1e-4).all(2)
    if not match.any(1).all():
        raise ValueError("the symmetry operations in the file do not form a group")
    m = match.argmax(1)
    return m, np.round(t - c.trans[m]).astype(int)


def _cell_molecules(c, part):
    """Whole molecules of one unit cell (centroid in [0,1)), as a list of (atom, op, cell) arrays."""
    s, o = complete_molecules(c, part)
    units = []
    for k in range(len(c.rot)):
        op, cell = _compose(c, k, o.op, o.cell)
        f = _frac(c, o.atom, op, cell)
        for m in range(o.mol.max() + 1):
            sel = o.mol == m
            shift = -np.floor(f[sel].mean(0) + 1e-6).astype(int)
            units.append((o.atom[sel], op[sel], cell[sel] + shift))
    # per site, not per molecule: a molecule on a special position maps onto itself, and the piece of a polymer
    # that complete_molecules stops after overlaps its own images in part
    return _distinct(c, units, lattice=True)


def _distinct(c, units, lattice):
    """units without the atoms whose site an earlier atom holds already (with lattice: or a lattice translate of
    it); units left empty are dropped."""
    seen, out = {}, []
    for a, op, t in units:
        keep = np.ones(len(a), bool)
        for i, (k, x) in enumerate(zip(a, _frac(c, a, op, t))):
            prev = seen.setdefault(int(k), [])
            d = np.array(prev) - x if prev else np.zeros((0, 3))
            if (_same_site(c, d) if lattice else np.linalg.norm(d @ c.A.T, axis=-1) < MERGE_A).any():
                keep[i] = False
            else:
                prev.append(x)
        if keep.any():
            out.append((a[keep], op[keep], t[keep]))
    return out


def _cell_atoms(c, part):
    idx = _keep(c, part)
    out = []
    for a in idx:
        op = np.arange(len(c.rot))
        f = _frac(c, np.full(len(op), a), op, np.zeros((len(op), 3)))
        cell = -np.floor(f + 1e-6).astype(int)
        f = f + cell
        seen = []
        for i in range(len(op)):
            if not any(_same_site(c, f[i] - f[j]) for j in seen):
                seen.append(i)
        out += [(a, op[i], cell[i]) for i in seen]
    return out


def site_multiplicity(c):
    """Number of distinct images of each asymmetric-unit atom in one unit cell."""
    n = np.zeros(len(c.z), int)
    for a, _, _ in _cell_atoms(c, None):
        n[a] += 1
    return n


def _flatten(mols):
    atom = np.concatenate([m[0] for m in mols])
    op = np.concatenate([m[1] for m in mols])
    cell = np.concatenate([m[2] for m in mols])
    mol = np.concatenate([np.full(len(m[0]), i) for i, m in enumerate(mols)])
    return atom, op, cell, mol


def unit_cell(c, whole_molecules=True, part=None):
    return packing(c, 1, 1, 1, whole_molecules, part)


def _range(r):
    return (0.0, float(r)) if np.isscalar(r) else (float(r[0]), float(r[1]))


def packing(c, na=1, nb=1, nc=1, whole_molecules=True, part=None):
    """Contents of a box in fractional coordinates. Each range is n (meaning 0..n) or (lo, hi), may be
    fractional or negative. Whole molecules are kept when their centroid is in the box, else atoms."""
    box = np.array([_range(r) for r in (na, nb, nc)])
    if whole_molecules:
        units = _cell_molecules(c, part)
    else:
        units = [(np.array([a]), np.array([o]), np.array([t])) for a, o, t in _cell_atoms(c, part)]
    lo, hi = np.floor(box[:, 0]).astype(int), np.ceil(box[:, 1]).astype(int)
    eps = 1e-6
    out = []
    for T in np.array(np.meshgrid(*[np.arange(l, h) for l, h in zip(lo, hi)], indexing="ij")).reshape(3, -1).T:
        for a, o, t in units:
            cen = _frac(c, a, o, t + T).mean(0)
            if ((cen >= box[:, 0] - eps) & (cen < box[:, 1] - eps)).all():
                out.append((a, o, t + T))
    if not out:
        return _build(c, [], [], np.zeros((0, 3)), [])
    atom, op, cell, mol = _flatten(out)
    return _build(c, atom, op, cell, mol if whole_molecules else None)


def cluster(c, radius_A, around=None, part=None):
    """The reference molecules (complete_molecules, or those numbered in `around`) followed by every other
    molecule with an atom within radius_A of a reference atom."""
    s, o = complete_molecules(c, part)
    pick = np.isin(o.mol, np.atleast_1d(around)) if around is not None else np.ones(len(o.atom), bool)
    ref_f = _frac(c, o.atom[pick], o.op[pick], o.cell[pick])
    ref_x = ref_f @ c.A.T
    ref_mols = [(o.atom[pick & (o.mol == m)], o.op[pick & (o.mol == m)], o.cell[pick & (o.mol == m)])
                for m in np.unique(o.mol[pick])]
    ref_cen = [_frac(c, *m).mean(0) for m in ref_mols]
    units = _cell_molecules(c, part)
    ext = max(np.ptp(_frac(c, *u) @ c.A.T, axis=0).max() for u in units)
    rlen = np.linalg.norm(np.linalg.inv(c.A), axis=1)
    pad = (radius_A + ext) * rlen + 1
    lo, hi = np.floor(ref_f.min(0) - pad).astype(int), np.ceil(ref_f.max(0) + pad).astype(int)
    out = list(ref_mols)
    for T in np.array(np.meshgrid(*[np.arange(l, h + 1) for l, h in zip(lo, hi)], indexing="ij")).reshape(3, -1).T:
        for a, op, t in units:
            f = _frac(c, a, op, t + T)
            x = f @ c.A.T
            if (x.min(0) > ref_x.max(0) + radius_A).any() or (x.max(0) < ref_x.min(0) - radius_A).any():
                continue
            if any(len(m[0]) == len(a) and np.linalg.norm((f.mean(0) - rc) @ c.A.T) < MERGE_A
                   for m, rc in zip(ref_mols, ref_cen)):
                continue
            d = np.linalg.norm(x[:, None] - ref_x[None], axis=-1)
            if d.min() < radius_A:
                out.append((a, op, t + T))
    return _build(c, *_flatten(_distinct(c, out, lattice=False)))  # a polymer's reference piece overlaps cell units


def write_xyz(structure, path, comment=None):
    xyz = structure.xyz / ANGSTROM
    lines = [str(len(xyz)), comment if comment is not None else (structure.source.name if structure.source else "")]
    lines += [f"{s:<3} {x:12.6f} {y:12.6f} {z:12.6f}" for s, (x, y, z) in zip(structure.symbols, xyz)]
    Path(path).write_text("\n".join(lines) + "\n")


# ---------------------------------------------------------------- ADPs

def adp_cartesian(c, origin=None):
    """(n,3,3) U in Å² in the cartesian frame of cell_matrix; isotropic atoms U_iso * I; nan if neither.
    With origin, U of each generated atom rotated by its symmetry operation."""
    A = c.A
    N = np.diag(np.linalg.norm(np.linalg.inv(A), axis=1))
    AN = A @ N
    U = np.einsum("ij,njk,lk->nil", AN, c.u_cif, AN)
    iso = np.isnan(U).any((1, 2))
    U[iso] = c.uiso[iso, None, None] * np.eye(3)
    if origin is None:
        return U
    Rc = np.einsum("ij,njk,kl->nil", A, c.rot[origin.op], np.linalg.inv(A))
    return np.einsum("nij,njk,nlk->nil", Rc, U[origin.atom], Rc)


def u_equiv(U):
    return np.trace(U, axis1=-2, axis2=-1) / 3


def chi2_3_quantile(p):
    """x with P(chi2(3) <= x) = p, by bisection on the closed-form CDF."""
    cdf = lambda x: math.erf(math.sqrt(x / 2)) - math.sqrt(2 * x / math.pi) * math.exp(-x / 2)
    lo, hi = 0.0, 100.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) < p else (lo, mid)
    return (lo + hi) / 2


def ellipsoid_axes(U, probability=0.5):
    """Radii (n,3) in bohr and rotation (n,3,3), columns = principal axes. Non-positive-definite or
    missing ADPs get nan radii: that is the flag."""
    U = np.asarray(U, float)
    bad = np.isnan(U).any((1, 2))
    w, v = np.linalg.eigh(np.where(bad[:, None, None], np.eye(3), U))
    bad |= (w <= 0).any(1)
    radii = math.sqrt(chi2_3_quantile(probability)) * np.sqrt(np.clip(w, 0, None)) * ANGSTROM
    radii[bad] = np.nan
    return radii, v


def non_positive_definite(U):
    return np.isnan(ellipsoid_axes(U)[0]).any(1) & ~np.isnan(np.asarray(U)).any((1, 2))


# ---------------------------------------------------------------- contacts

def _exclusive(structure, origin, p):
    """Which of the pairs p are atoms of two disorder parts of one place: those are never there together."""
    i, j = p.T
    part, op, cell = np.asarray(structure.part), np.asarray(origin.op), np.asarray(origin.cell)
    same = (op[i] == op[j]) & (cell[i] == cell[j]).reshape(len(p), -1).all(1)
    return same & (part[i] != 0) & (part[j] != 0) & (part[i] != part[j])


def hbonds(structure, donors=("N", "O", "F"), max_HA_A=2.7, min_angle=110, origin=None):
    """(D, H, A, d_HA Å, angle D-H...A deg) for H covalently bound to a donor element; the acceptors are the same
    elements. origin: of a crystal's atoms, to leave out bonds between disorder parts that exclude each other."""
    sym = structure.symbols
    x = structure.xyz / ANGSTROM
    b = bonds(structure)
    bonded = {tuple(sorted(p)) for p in b.tolist()}
    out = []
    acc = np.array([i for i, s in enumerate(sym) if s in donors], int)
    xa = x[acc]
    for i, j in b:
        for d, h in ((i, j), (j, i)):
            if sym[h] != "H" or sym[d] not in donors:
                continue
            w = xa - x[h]  # to every acceptor at once: a loop over them took seconds for a packing
            dist, u = np.linalg.norm(w, axis=1), x[d] - x[h]
            for k in np.nonzero(dist <= max_HA_A)[0]:
                a, dha = acc[k], dist[k]
                if a == d or tuple(sorted((h, a))) in bonded:
                    continue
                ang = math.degrees(math.acos(np.clip(u @ w[k] / np.linalg.norm(u) / dha, -1, 1)))
                if ang >= min_angle:
                    out.append((int(d), int(h), int(a), float(dha), ang))
    if out and origin is not None and structure.part is not None:
        out = [r for r, x in zip(out, _exclusive(structure, origin, np.array([r[1:3] for r in out]))) if not x]
    return out


def short_contacts(structure, origin, tolerance_A=0.0):
    """(i, j, d Å) between atoms of different molecules closer than the sum of van der Waals radii + tolerance."""
    r = np.array([VDW.get(s, 2.0) for s in structure.symbols])
    x = structure.xyz / ANGSTROM
    mol = np.asarray(origin.mol)
    p = close_pairs(x, r + tolerance_A / 2)  # binned: an n x n table of a large packing does not fit in memory
    p = p[mol[p[:, 0]] != mol[p[:, 1]]]
    if structure.part is not None and len(p):
        p = p[~_exclusive(structure, origin, p)]
    return [(int(i), int(j), float(d)) for (i, j), d in zip(p, np.linalg.norm(x[p[:, 0]] - x[p[:, 1]], axis=1))]


def scatterer_ids(c: Crystal) -> dict[str, str]:
    """SCATTERER_IDS entry -> CIF label, resolved as NoSpherA2's -tsc_labels does (tsc_label_converter.cpp): the id is
    atoms.h's atomID of the atom's fractions as written (int32 steps of 16 / INT32_MAX), its disorder part and Z."""
    def q(f):  # std::llround: halves away from zero
        return int(math.copysign(math.floor(abs(f) * (2147483647 / 16.0) + 0.5), f)) & 0xFFFFFFFF
    return {"%016x%016x" % (q(f[0]) | q(f[1]) << 32, q(f[2]) | (int(p) & 0xFFFF) << 32 | int(z) << 48): label
            for label, f, p, z in zip(c.labels, c.frac, c.part, c.z)}
