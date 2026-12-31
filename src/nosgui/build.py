"""The molecule being built (pure numpy, no Qt): elements, positions, bonds with orders, formal charges, and the little
chemistry a builder needs: usual valences, hydrogens in the free directions of an atom, a few groups, and a guess of the
bond orders of a molecule read from a file. The geometry it makes is a sketch: DUSK cleans it up (builder.py).

Every operation takes a Molecule and gives a new one, so an undo step is the one before. Positions in bohr, atoms from 0;
a bond order of 1.5 is aromatic (or shared, as in a nitro group)."""
import re
from collections import Counter
from dataclasses import dataclass, replace as _with

import numpy as np

from nosgui.cube import ANGSTROM
from nosgui.structure import BY_Z, ELEMENTS, UNKNOWN, Structure, bonds as near

# bonds of a neutral atom. Elements that are not here (metals, noble gases) get no hydrogens and no guess
VALENCE = {ELEMENTS[s][0]: v for v, s_ in ((1, "H F Cl Br I"), (2, "O S Se Te"), (3, "B N P As"), (4, "C Si Ge")) for s in s_.split()}
MOST = {ELEMENTS[s][0]: v for s, v in (("P", 5), ("As", 5), ("S", 6), ("Se", 6), ("Cl", 7), ("Br", 7), ("I", 7))}  # sulfones, phosphates
ORDERS = (("None", 0), ("Single", 1), ("Double", 2), ("Triple", 3), ("Aromatic", 1.5))
GROUPS = {  # name: (heavy atoms, Å; bonds "0=1" with - = # :). Atom 0 binds, towards -x; the hydrogens are filled in
    "Methyl CH₃": ("C 0 0 0", ""),
    "Ethyl C₂H₅": ("C 0 0 0 C .51 1.44 0", "0-1"),
    "Isopropyl": ("C 0 0 0 C .51 1.44 0 C .51 -.72 1.25", "0-1 0-2"),
    "tert-Butyl": ("C 0 0 0 C .51 1.44 0 C .51 -.72 1.25 C .51 -.72 -1.25", "0-1 0-2 0-3"),
    "Vinyl": ("C 0 0 0 C .665 1.152 0", "0=1"),
    "Ethynyl": ("C 0 0 0 C 1.2 0 0", "0#1"),
    "Phenyl C₆H₅": ("C 0 0 0 C .698 1.208 0 C 2.093 1.208 0 C 2.79 0 0 C 2.093 -1.208 0 C .698 -1.208 0", "0:1 1:2 2:3 3:4 4:5 0:5"),
    "Hydroxy OH": ("O 0 0 0", ""),
    "Methoxy OCH₃": ("O 0 0 0 C .47 1.34 0", "0-1"),
    "Aldehyde CHO": ("C 0 0 0 O .605 1.048 0", "0=1"),
    "Carboxy COOH": ("C 0 0 0 O .605 1.048 0 O .675 -1.169 0", "0=1 0-2"),
    "Amide CONH₂": ("C 0 0 0 O .605 1.048 0 N .68 -1.178 0", "0=1 0-2"),
    "Amino NH₂": ("N 0 0 0", ""),
    "Nitro NO₂": ("N 0 0 0 O .61 1.057 0 O .61 -1.057 0", "0:1 0:2"),
    "Cyano CN": ("C 0 0 0 N 1.16 0 0", "0#1"),
    "Trifluoromethyl CF₃": ("C 0 0 0 F .45 1.273 0 F .45 -.637 1.102 F .45 -.637 -1.102", "0-1 0-2 0-3"),
    "Thiol SH": ("S 0 0 0", "")}
_S3 = 3**0.5
CORNERS = {  # directions around an atom: linear, trigonal, tetrahedral
    2: np.array([[1, 0, 0], [-1, 0, 0]], float),
    3: np.array([[1, 0, 0], [-0.5, _S3 / 2, 0], [-0.5, -_S3 / 2, 0]]),
    4: np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]]) / _S3}


@dataclass(frozen=True)
class Molecule:
    """Plain tuples: two states compare, and what an undo step gives back is exactly what was there."""
    z: tuple = ()
    xyz: tuple = ()  # (x, y, z) of every atom, bohr
    bonds: tuple = ()  # (i, j, order), i < j, sorted
    charges: tuple = ()  # formal charge of every atom

    @property
    def charge(self):
        return sum(self.charges)

    @property
    def formula(self):
        """Hill's order: C, H, then the alphabet; without carbon the alphabet alone."""
        n = Counter(map(_symbol, self.z))
        order = sorted(n, key=lambda s: (("C", "H").index(s) if "C" in n and s in ("C", "H") else 2, s))
        return "".join(s + str(n[s]) * (n[s] > 1) for s in order)

    @property
    def multiplicity(self):
        """The lowest one: 1, or 2 for an odd number of electrons."""
        return 1 + (sum(self.z) - self.charge) % 2

    def around(self, i):
        """{neighbour: order} of atom i."""
        return {b if a == i else a: o for a, b, o in self.bonds if i in (a, b)}


def _symbol(z):
    return BY_Z.get(int(z), UNKNOWN)[0]


def _radius(z):
    return BY_Z.get(int(z), UNKNOWN)[2] * ANGSTROM


def make(z, xyz, bonds=(), charges=None):
    return Molecule(tuple(int(x) for x in z), tuple(tuple(float(v) for v in p) for p in xyz),
                    tuple(sorted((min(i, j), max(i, j), o) for i, j, o in bonds)),
                    tuple(charges) if charges is not None else (0,) * len(z))


def structure(mol, source):
    """What the 3D view draws and the other panels take: with the bonds of the molecule, not those the distances give."""
    return Structure(np.array(mol.z, int), np.array(mol.xyz, float).reshape(-1, 3), None, source, picked=True, links=mol.bonds)


def bonds_text(mol):
    """The bonds as DUSK's force field reads them (key `bonds`): "1-2:1, 2-3:1.5", atoms counted from 1."""
    return ", ".join(f"{i + 1}-{j + 1}:{o:g}" for i, j, o in mol.bonds)


# ---- hydrogens -----------------------------------------------------------------------------------------------------
def usual(z, q):
    """The bonds an atom of charge q usually has: NH4+ 4, O- 1, a carbocation or carbanion 3, BH4- 4. None: a metal."""
    v = VALENCE.get(z)
    if v is None or q == 0:
        return v
    return max(0, v - q if z == 5 else v - abs(q) if v == 4 or z == 1 else v + q)


def missing(mol, i):
    """How many hydrogens atom i lacks; none on hydrogen, a metal or an atom with more bonds than usual."""
    v = usual(mol.z[i], mol.charges[i])
    return 0 if v is None or mol.z[i] == 1 else max(0, int(v - sum(mol.around(i).values())))


def free_directions(mol, i):
    """Unit vectors to the free corners of atom i: linear with a triple or two double bonds, trigonal with a double or
    aromatic one (or for boron and a carbocation, which have no lone pair), else tetrahedral. Beside a single neighbour
    the first one is anti to that atom's own first substituent: staggered, or in the plane of a double bond."""
    x, at = np.array(mol.xyz), mol.around(i)
    o = sorted(at.values())
    linear = o and (o[-1] == 3 or o[-2:] == [2, 2])
    empty = (mol.z[i], mol.charges[i]) in ((5, 0), (6, 1))
    T = CORNERS[2 if linear else 3 if empty or o and o[-1] > 1 else 4]
    if len(at) >= len(T):
        return np.zeros((0, 3))
    d = np.array([x[j] - x[i] for j in at]).reshape(-1, 3)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    a, b = T[:len(d)], d
    if len(d) == 1 and len(T) > 2:
        j = next(iter(at))
        for k in sorted(mol.around(j), key=lambda k: (mol.z[k] == 1, k)):  # a heavy one first
            r = x[k] - x[j]
            r = r - (r @ d[0]) * d[0]
            if k != i and np.linalg.norm(r) > 0.1:
                c = T[0] @ T[1]
                a, b = T[:2], np.array([d[0], c * d[0] - (1 - c * c) ** 0.5 * r / np.linalg.norm(r)])
                break
    u, _, v = np.linalg.svd(a.T @ b)  # the corners turned (or mirrored: they are alike) onto the bonds there are
    return (T @ u @ v)[len(d):]


def fill(mol, atoms):
    """`atoms` with the hydrogens they lack; the new ones come last, so the others keep their numbers."""
    for i in atoms:
        x, r = np.array(mol.xyz[i]), _radius(mol.z[i]) + _radius(1)
        for d in free_directions(mol, i)[:missing(mol, i)]:
            n = len(mol.z)
            mol = make((*mol.z, 1), (*mol.xyz, x + r * d), (*mol.bonds, (i, n, 1)), (*mol.charges, 0))
    return mol


def take(mol, gone):
    """The molecule without the atoms `gone`."""
    keep = [i for i in range(len(mol.z)) if i not in gone]
    to = {i: n for n, i in enumerate(keep)}
    return make([mol.z[i] for i in keep], [mol.xyz[i] for i in keep], [(to[i], to[j], o) for i, j, o in mol.bonds if i in to and j in to],
                [mol.charges[i] for i in keep])


def _own_h(mol, i):
    """The hydrogens on atom i alone."""
    return [j for j in mol.around(i) if mol.z[j] == 1 and len(mol.around(j)) == 1]


def refill(mol, atoms, keep=()):
    """The hydrogens on `atoms` (but `keep`) set anew; a metal's, which fill() would not bring back, stay."""
    atoms = [i for i in atoms if mol.z[i] != 1 and mol.z[i] in VALENCE]
    gone = {j for i in atoms for j in _own_h(mol, i)} - set(keep)
    left = [i for i in range(len(mol.z)) if i not in gone]
    return fill(take(mol, gone), [left.index(i) for i in atoms])


# ---- the operations ------------------------------------------------------------------------------------------------
def pieces(what):
    """(elements, positions in bohr, bonds) of an element or a group, its first atom at 0 and its free bond towards -x."""
    if what in ELEMENTS:
        return [ELEMENTS[what][0]], np.zeros((1, 3)), []
    atoms, links = GROUPS[what]
    a = np.array(atoms.split()).reshape(-1, 4)
    return ([ELEMENTS[s][0] for s in a[:, 0]], a[:, 1:].astype(float) * ANGSTROM,
            [(int(i), int(j), {"-": 1, "=": 2, "#": 3, ":": 1.5}[o]) for i, o, j in re.findall(r"(\d)(\D)(\d)", links)])


def _join(mol, z, x, links):
    n = len(mol.z)
    return make((*mol.z, *z), (*mol.xyz, *x), (*mol.bonds, *((i + n, j + n, o) for i, j, o in links)), (*mol.charges, *[0] * len(z)))


def place(mol, at, what, hydrogens=True):
    """An element or a group at the point `at` (bohr), bonded to nothing."""
    z, x, links = pieces(what)
    n = len(mol.z)
    mol = _join(mol, z, x + np.asarray(at, float), links)
    return fill(mol, range(n, n + len(z))) if hydrogens else mol


def change(mol, i, what, hydrogens=True):
    """A click on atom i with `what` chosen: a hydrogen gives way to the element or group, any other atom becomes that
    element (a group has no place there: ValueError). hydrogens: those of the atoms touched are filled in anew."""
    at = list(mol.around(i))
    if mol.z[i] == 1 and len(at) == 1 and what != "H":
        return _attach(mol, i, at[0], what, hydrogens)
    if what in GROUPS:
        raise ValueError("A group takes the place of a hydrogen: click one, or an empty spot of the view.")
    z = ELEMENTS[what][0]
    if z == mol.z[i]:
        return fill(mol, [i]) if hydrogens else mol
    own = _own_h(mol, i)
    mol = _with(mol, z=(*mol.z[:i], z, *mol.z[i + 1:]), charges=(*mol.charges[:i], 0, *mol.charges[i + 1:]))
    if not hydrogens:
        return mol
    return refill(mol, [i]) if z in VALENCE and z != 1 else take(mol, set(own))


def _attach(mol, h, p, what, hydrogens):
    """Hydrogen h of atom p replaced: the free bond along the old one, turned to where the piece is farthest from the rest;
    a flat piece on a flat atom (a ring, a C=O) lies near that atom's plane. Near: exactly in it or upright is a saddle
    point, and no clean-up leaves that."""
    z, x, links = pieces(what)
    P = np.array(mol.xyz)
    u = (P[h] - P[p]) / np.linalg.norm(P[h] - P[p])
    e = np.cross(u, np.eye(3)[np.argmin(abs(u))])
    e /= np.linalg.norm(e)
    f, start = np.cross(u, e), P[p] + u * (_radius(mol.z[p]) + _radius(z[0]))
    rest = np.delete(P, [h, p], axis=0)

    def turned(t):
        return start + x @ np.array([u, np.cos(t) * e + np.sin(t) * f, np.cos(t) * f - np.sin(t) * e])
    flat = lambda orders: any(1 < o < 3 for o in orders)
    at = np.radians(range(0, 360, 15)) if len(z) > 1 and len(rest) else [0]
    if flat(o for i, _, o in links if i == 0) and flat(mol.around(p).values()):
        n = np.cross(u, next(P[j] - P[p] for j, o in mol.around(p).items() if 1 < o < 3))
        at = np.arctan2(-n @ e, n @ f) + np.radians([15, 195])
    x = max(map(turned, at),
            key=lambda y: round(np.linalg.norm(y[:, None] - rest[None], axis=-1).min(), 3) if len(rest) else 0)
    n = len(mol.z)
    mol = _join(mol, z, x, [*links, (p - n, 0, 1)])
    if hydrogens:
        mol = fill(mol, range(n, n + len(z)))
    return take(mol, {h})


def delete(mol, atoms, hydrogens=True):
    """Without `atoms`. hydrogens: those of a deleted atom go too, and its neighbours get theirs; a hydrogen deleted on
    purpose does not come back by itself."""
    gone = set(atoms)
    heavy = {i for i in gone if mol.z[i] != 1}
    if hydrogens:
        gone |= {j for i in heavy for j in _own_h(mol, i)}
    open_ = {j for i in heavy for j in mol.around(i)} - gone
    left = [i for i in range(len(mol.z)) if i not in gone]
    mol = take(mol, gone)
    return fill(mol, [left.index(i) for i in sorted(open_)]) if hydrogens else mol


def set_bond(mol, i, j, order, hydrogens=True):
    """The bond of atoms i and j with this order, 0: none."""
    i, j = sorted((i, j))
    rest = [b for b in mol.bonds if b[:2] != (i, j)]
    mol = _with(mol, bonds=tuple(sorted([*rest, (i, j, order)] if order else rest)))
    return refill(mol, [i, j], keep=(i, j)) if hydrogens else mol


def set_charge(mol, i, q, hydrogens=True):
    """The formal charge of atom i."""
    mol = _with(mol, charges=(*mol.charges[:i], int(q), *mol.charges[i + 1:]))
    return refill(mol, [i]) if hydrogens else mol


def moved(mol, xyz):
    """The same atoms at `xyz` (bohr), laid over where they were: a clean-up neither turns nor shifts the molecule."""
    x, y = np.array(mol.xyz), np.asarray(xyz, float)
    u, _, v = np.linalg.svd((y - y.mean(0)).T @ (x - x.mean(0)))
    u[:, -1] *= np.sign(np.linalg.det(u @ v))  # a rotation, never a mirror image
    return make(mol.z, (y - y.mean(0)) @ u @ v + x.mean(0), mol.bonds, mol.charges)


# ---- a molecule from a file ----------------------------------------------------------------------------------------
def from_structure(s):
    """The atoms of a Structure with its bonds (by distance) and a guess of their orders and the charges. The guess:
    six-membered rings of C and N whose atoms all have a bond to spare and whose lengths lie between single and double
    are aromatic; an N with two bare O is a nitro group; then the shortest bonds first, each as long as both atoms
    have a bond to spare and its length says more than a single one. A bare O or S left with one bond counts -1, an N
    or O with one bond too many +1, a B with four -1. Wrong for odd cases (azides, long conjugated chains): the bond
    buttons correct it. Bonds to elements without a usual valence stay single and leave their atoms uncharged."""
    z, x = [int(v) for v in s.z], np.asarray(s.xyz, float)
    order = {(int(i), int(j)): 1 for i, j in near(s)}
    at = [set() for _ in z]
    for i, j in order:
        at[i].add(j)
        at[j].add(i)
    metal = [any(z[j] not in VALENCE for j in at[i]) or z[i] not in VALENCE for i in range(len(z))]
    used = lambda i: sum(order[min(i, j), max(i, j)] for j in at[i])
    spare = lambda i, most=MOST: -1 if z[i] not in VALENCE else most.get(z[i], VALENCE[z[i]]) - used(i)
    # Pauling's relation of length and order, the width taken from C-C, C=C and C≡C
    like = {(i, j): np.exp((_radius(z[i]) + _radius(z[j]) - np.linalg.norm(x[i] - x[j])) / (0.26 * ANGSTROM)) for i, j in order}
    ring = lambda i, j: z[i] in (6, 7) and z[j] in (6, 7) and spare(i, {}) >= 1 and spare(j, {}) >= 1 and 1.3 < like[min(i, j), max(i, j)] < 1.95
    paths, rings = [[i] for i in range(len(z))], set()
    for _ in range(5):  # open paths of up to six ring atoms, from the smallest number on
        paths = [[*p, k] for p in paths for k in at[p[-1]] if k > p[0] and k not in p and ring(p[-1], k)]
    rings = [p for p in paths if p[0] in at[p[-1]] and ring(p[0], p[-1])]
    for p in rings:
        for i, j in zip(p, p[1:] + p[:1]):
            order[min(i, j), max(i, j)] = 1.5
    bare, nitro = lambda i: z[i] in (8, 16) and len(at[i]) == 1, set()
    for i in range(len(z)):
        o = [j for j in at[i] if z[j] == 8 and bare(j)]
        if z[i] == 7 and len(at[i]) == 3 and len(o) == 2:
            nitro.add(i)
            for j in o:
                order[min(i, j), max(i, j)] = 1.5
    for limit, now in ((1.3, 1), (2.6, 2)):  # double, then triple
        for b in sorted((b for b in order if like[b] > limit), key=lambda b: -like[b]):
            if order[b] == now and spare(b[0]) >= 1 and spare(b[1]) >= 1:
                order[b] += 1
    q = [0 if metal[i] else -1 if bare(i) and used(i) == 1 or z[i] == 5 and used(i) == 4 else
         1 if z[i] in (7, 8) and used(i) == VALENCE[z[i]] + 1 and i not in nitro else 0 for i in range(len(z))]
    return make(z, x, [(i, j, o) for (i, j), o in order.items()], q)


# ---- a Z-matrix ----------------------------------------------------------------------------------------------------
def _internal(rows):
    """ORCA's `* int` rows (El i j k r angle dihedral, zeros where there is none) as El i r j angle k dihedral. They are
    told apart by the first atom: it has zeros there, and nothing but its name in the other form."""
    if len(rows[0][1]) != 7 or rows[0][1][1:4] != ["0", "0", "0"]:
        return rows
    out = []
    for m, (n, t) in enumerate(rows):
        if len(t) != 7:
            raise ValueError(f"Line {n}: a line of this form (* int) has seven entries: element, three atoms, distance, angle, dihedral.")
        out.append((n, [t[0], *(x for pair in zip(t[1:4], t[4:7]) for x in pair)][:1 + 2 * min(m, 3)]))
    return out


def from_zmatrix(text):
    """The molecule of a Z-matrix (Å, degrees), as written: `El`, `El i r`, `El i r j angle`, `El i r j angle k dihedral`,
    atoms by number from 1 or by label (C1), separated by blanks or commas; also ORCA's `* gzmt` and `* int` blocks. A
    first line "charge multiplicity" gives the charge. After a blank line: variables, `r1 1.09` or `r1 = 1.09`; the matrix may
    say -r1. Atoms X place others and are left out. ValueError names the line. Bonds, orders and charges are found as for
    a file; no hydrogens are added."""
    lines = [(n, [t for t in re.split(r"[\s,]+", l.strip()) if t]) for n, l in enumerate(text.splitlines(), 1)]
    while lines and not lines[0][1]:
        lines.pop(0)
    if lines and lines[0][1][0].startswith("*"):  # "* gzmt 0 1", "*int 0 1"
        lines[0] = lines[0][0], re.sub(r"^\*\s*(gzmt|int)\b", "", " ".join(lines[0][1]), flags=re.I).split()
    whole = lambda t: re.fullmatch(r"[+-]?\d+", t) is not None
    total = int(lines.pop(0)[1][0]) if lines and len(lines[0][1]) == 2 and all(map(whole, lines[0][1])) else None
    end = next((k for k, (_, t) in enumerate(lines) if not t or t[0] == "*" or t[0].lower().startswith("variables")), len(lines))
    rows, names = lines[:end], {}
    if not rows:
        raise ValueError("There is no atom in this Z-matrix.")
    for n, t in lines[end:]:
        if not t or t[0] == "*" or t[0].lower().rstrip(":") in ("variables", "constants"):
            continue
        t = " ".join(t).replace("=", " ").split()
        try:
            names[t[0].lower()] = float(t[1])
        except (IndexError, ValueError):
            raise ValueError(f"Line {n}: a variable is a name and a number, such as r1 = 1.09.") from None
    rows, labels, z, x = _internal(rows), {}, [], []
    for m, (n, t) in enumerate(rows):
        def number(s):
            sign, name = (-1 if s[0] == "-" else 1), s.lstrip("+-").lower()
            try:
                v = sign * (names[name] if name in names else float(name))
            except ValueError:
                v = np.nan
            if not np.isfinite(v):
                raise ValueError(f"Line {n}: {s} is neither a number nor a variable given below the matrix.")
            return v

        def atom(s):
            k = int(s) - 1 if s.isdigit() else labels.get(s.lower())
            if k is None:
                raise ValueError(f"Line {n}: there is no atom {s} above this line.")
            if k == "twice":
                raise ValueError(f"Line {n}: {s} stands for more than one atom above; give its number.")
            if not 0 <= k < m:
                raise ValueError(f"Line {n}: atom {s} does not come before this one.")
            return k
        el = re.fullmatch(r"([A-Za-z]{1,2})\d*", t[0])
        el = el and el[1].capitalize()
        if el not in ELEMENTS and el not in ("X", "Xx"):
            raise ValueError(f"Line {n}: {t[0]} is not an element (X: a dummy atom).")
        if len(t) == 8 and t[7] == "0":  # Gaussian's mark for a dihedral
            t = t[:7]
        need = 1 + 2 * min(m, 3)
        if len(t) != need:
            say = ("the first atom is its element alone", "the second atom is: element, atom, distance",
                   "the third atom is: element, atom, distance, atom, angle",
                   "from the fourth on an atom is: element, atom, distance, atom, angle, atom, dihedral")[min(m, 3)]
            raise ValueError(f"Line {n}: {say} ({need} entries, not {len(t)}).")
        at, (r, a, d) = [atom(s) for s in t[1::2]], ([number(s) for s in t[2::2]] + [0.0] * 3)[:3]
        if len(set(at)) < len(at):
            raise ValueError(f"Line {n}: the atoms it refers to must be different ones.")
        if m and r <= 0:
            raise ValueError(f"Line {n}: a distance is larger than 0.")
        if not 0 <= a <= 180:
            raise ValueError(f"Line {n}: an angle lies between 0 and 180 degrees.")
        p = np.zeros(3)
        if m == 1:
            p = np.array([0, 0, r])
        elif m:
            u = x[at[1]] - x[at[0]]
            if np.linalg.norm(u) < 1e-6:
                raise ValueError(f"Line {n}: atoms {at[0] + 1} and {at[1] + 1} are at the same place, so there is no angle.")
            u /= np.linalg.norm(u)
            a, d = np.radians([a, d])
            v = x[at[2]] - x[at[1]] if m > 2 else np.array([1.0, 0, 0])
            v = v - (v @ u) * u
            if np.linalg.norm(v) < 1e-4 and abs(np.sin(a)) > 1e-6:  # at 180 degrees the dihedral says nothing anyway
                raise ValueError(f"Line {n}: atoms {', '.join(str(k + 1) for k in at)} lie on one line, so a dihedral about them has no "
                                 "meaning. Put a dummy atom X beside the line and refer to that.")
            v /= np.linalg.norm(v) or 1.0
            p = x[at[0]] + r * (np.cos(a) * u + np.sin(a) * (np.cos(d) * v + np.sin(d) * np.cross(v, u)))
        z.append(0 if el in ("X", "Xx") else ELEMENTS[el][0])
        x.append(p)
        labels[t[0].lower()] = "twice" if t[0].lower() in labels else m
    keep = [i for i in range(len(z)) if z[i]]
    if not keep:
        raise ValueError("There are only dummy atoms in this Z-matrix.")
    for i in keep:
        for j in keep:
            if j < i and np.linalg.norm(x[i] - x[j]) < 0.1:
                raise ValueError(f"Line {rows[i][0]}: this atom is at the place of the one in line {rows[j][0]}.")
    mol = from_structure(Structure(np.array([z[i] for i in keep]), np.array([x[i] for i in keep]) * ANGSTROM))
    if total is not None and total != mol.charge:  # what the guess leaves goes to the metal, else to the heaviest atom
        i = max(range(len(keep)), key=lambda i: (mol.z[i] not in VALENCE, mol.z[i]))
        mol = _with(mol, charges=(*mol.charges[:i], mol.charges[i] + total - mol.charge, *mol.charges[i + 1:]))
    return mol
