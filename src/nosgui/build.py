"""The molecule being built (pure numpy, no Qt): elements, positions, bonds with orders, formal charges, and the little
chemistry a builder needs: usual valences, hydrogens in the free directions of an atom, a few groups, and a guess of the
bond orders of a molecule read from a file. The geometry it makes is a sketch: DUSK cleans it up (builder.py).

Every operation takes a Molecule and gives a new one, so an undo step is the one before. Positions in bohr, atoms from 0;
a bond order of 1.5 is aromatic (or shared, as in a nitro group)."""
import re
from collections import Counter
from dataclasses import dataclass, replace as _with
from functools import lru_cache
from itertools import combinations, product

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


@dataclass(frozen=True)
class Fragment:
    """A piece to build with: a whole molecule whose atom `binds` gives up a hydrogen (or has a place free) for the bond."""
    name: str
    mol: Molecule
    binds: int = 0
    group: str = ""  # its heading in the library
    path: object = None  # the file of one the user made (fragments.py)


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
    linear = o and (o[-1] == 3 or o[-2:] == [2, 2] and mol.z[i] <= 10)  # not a sulfone
    empty = (mol.z[i], mol.charges[i]) in ((5, 0), (6, 1))
    T = CORNERS[2 if linear else 3 if empty or o and o[-1] > 1 and mol.z[i] <= 10 else 4]  # S and P have four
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
@lru_cache(None)
def group(name):
    """One of GROUPS as a Fragment."""
    atoms, links = GROUPS[name]
    a = np.array(atoms.split()).reshape(-1, 4)
    mol = make([ELEMENTS[s][0] for s in a[:, 0]], a[:, 1:].astype(float) * ANGSTROM,
               [(int(i), int(j), {"-": 1, "=": 2, "#": 3, ":": 1.5}[o]) for i, o, j in re.findall(r"(\d)(\D)(\d)", links)])
    return Fragment(name, fill(mol, range(len(mol.z))), 0, "Groups")


def _unit(v):
    return v / (np.linalg.norm(v) or 1.0)


def _axes(u, v):
    """Three unit vectors (rows): along u, in the plane of u and v, upright on both."""
    u = _unit(np.asarray(u, float))
    v = v - (v @ u) * u
    if np.linalg.norm(v) < 1e-6:
        v = np.cross(u, np.eye(3)[np.argmin(abs(u))])
    return np.array([u, _unit(v), np.cross(u, _unit(v))])


def _piece(what, metal=False):
    """(elements, positions in bohr, bonds, charges) of an element or a fragment, its binding atom first, at 0, with the
    free bond towards -x: there the hydrogen was that it gives up, the one farthest out. On a metal a ligand or a solvent
    keeps its hydrogens: it gives a lone pair. Without a hydrogen to give it does so to any atom, for a positive charge."""
    if isinstance(what, str) and what in ELEMENTS:
        return [ELEMENTS[what][0]], np.zeros((1, 3)), [], [0]
    f = group(what) if isinstance(what, str) else what
    m, i, x = f.mol, f.binds, np.array(f.mol.xyz)
    pair = metal and f.group in ("Ligands", "Solvents") and (m.z[i] != 6 or m.charges[i] < 0)
    h = None if pair else max(_own_h(m, i), key=lambda j: np.linalg.norm(x[j] - x.mean(0)), default=None)
    out = x[h] - x[i] if h is not None else -sum((_unit(x[j] - x[i]) for j in m.around(i)), np.zeros(3))
    if np.linalg.norm(out) < 0.3:  # between its neighbours: upright on them
        out = np.linalg.svd(np.array([x[j] - x[i] for j in m.around(i)]).reshape(-1, 3))[2][2]
    left = [i, *(j for j in range(len(m.z)) if j not in (i, h))]
    to, charges = {j: n for n, j in enumerate(left)}, [m.charges[j] for j in left]
    n = sum(m.around(i).values()) + 1 - (usual(m.z[i], m.charges[i]) or 99)
    if h is None and not metal and n > 0 and n % 2 and not _nitro(m, i):
        charges[0] += 1
    return ([m.z[j] for j in left], (x[left] - x[i]) @ _axes(-out, x[left[-1]] - x[i]).T,
            [(*sorted((to[p], to[q])), o) for p, q, o in m.bonds if h not in (p, q)], charges)


def full(mol, i, h=False):
    """Whether atom i has no place for one more bond (h: nor after its hydrogens went); a metal always has one."""
    z, q = mol.z[i], mol.charges[i]
    if z not in VALENCE:
        return False
    own = _own_h(mol, i) if h else ()
    return sum(o for j, o in mol.around(i).items() if j not in own) + 1 > (usual(z, q) if q else MOST.get(z, VALENCE[z]))


def _nitro(mol, i):
    """An N with shared bonds to two O: with its bond it is neutral, as drawn here."""
    return mol.z[i] == 7 and [o for j, o in mol.around(i).items() if mol.z[j] == 8] == [1.5, 1.5]


def binds(mol):
    """The atoms a fragment can bind through: with a hydrogen to give, a free place or a lone pair."""
    return [i for i, z in enumerate(mol.z) if z != 1 and (_own_h(mol, i) or not full(mol, i) or z in (7, 8, 15, 16, 33, 34) or mol.charges[i] < 0)]


def _join(mol, z, x, links, charges=None):
    n = len(mol.z)
    return make((*mol.z, *z), (*mol.xyz, *x), (*mol.bonds, *((i + n, j + n, o) for i, j, o in links)), (*mol.charges, *(charges or [0] * len(z))))


def place(mol, at, what, hydrogens=True, view=np.eye(3)):
    """An element or a fragment at the point `at` (bohr), bonded to nothing. view: the directions right, up and towards
    the viewer (rows); flat fragments face him, and no hydrogen hides its atom."""
    if isinstance(what, str) and what in ELEMENTS:
        new = make([ELEMENTS[what][0]], [(0, 0, 0)])
        new = fill(new, [0]) if hydrogens else new
    else:
        new = (group(what) if isinstance(what, str) else what).mol
    x = np.array(new.xyz)
    heavy = [i for i, z in enumerate(new.z) if z != 1] or range(len(new.z))
    return _join(mol, new.z, (x - x[heavy].mean(0)) @ view + np.asarray(at, float), new.bonds, new.charges)


def base(mol, i):
    """The atom a stroke that starts or ends on atom i means: a hydrogen stands for the atom it is on."""
    at = list(mol.around(i))
    return at[0] if mol.z[i] == 1 and len(at) == 1 and mol.z[at[0]] != 1 else i


def change(mol, i, what, hydrogens=True):
    """A click on atom i with `what` chosen: a hydrogen gives way to the element or fragment, any other atom becomes that
    element. A fragment on another atom: a ring shares the atom (spiro) where both have two hydrogens, else it
    takes the place of one of its hydrogens; ValueError when there is no room. hydrogens: those of the atoms touched
    are filled in anew."""
    p = base(mol, i)
    if p != i and what != "H":
        return _attach(mol, p, what, np.subtract(mol.xyz[i], mol.xyz[p]), hydrogens, i)
    if not (isinstance(what, str) and what in ELEMENTS):
        what = group(what) if isinstance(what, str) else what
        own = _own_h(mol, i)
        if mol.z[i] == 6 and len(own) == 2 and _shares(what.mol, what.binds):
            return _spiro(mol, i, own, what.mol, what.binds)
        if own:
            return _attach(mol, i, what, np.subtract(mol.xyz[own[0]], mol.xyz[i]), hydrogens, own[0])
        if full(mol, i):
            raise ValueError(FULL)
        return _attach(mol, i, what, _open(mol, i), hydrogens)
    z = ELEMENTS[what][0]
    if z == mol.z[i]:
        return fill(mol, [i]) if hydrogens else mol
    own = _own_h(mol, i)
    mol = _with(mol, z=(*mol.z[:i], z, *mol.z[i + 1:]), charges=(*mol.charges[:i], 0, *mol.charges[i + 1:]))
    if not hydrogens:
        return mol
    return refill(mol, [i]) if z in VALENCE and z != 1 else take(mol, set(own))


FULL = "There is no room at this atom: it has all its bonds and no hydrogen to give."


def _open(mol, i):
    """The direction at atom i farthest from its bonds: on a metal first opposite, then across, as in an octahedron."""
    if mol.z[i] in VALENCE and len(d := free_directions(mol, i)):
        return d[0]
    k = np.arange(400) + 0.5
    t, z = np.pi * (1 + 5**0.5) * k, 1 - k / 200  # even points on a sphere
    d = np.column_stack([np.cos(t) * (1 - z * z)**0.5, np.sin(t) * (1 - z * z)**0.5, z])
    at = [_unit(np.subtract(mol.xyz[j], mol.xyz[i])) for j in mol.around(i)]
    return d[np.argmin(np.max(d @ np.array(at).T, axis=1))] if at else d[200]


def _attach(mol, p, what, u, hydrogens, gone=None):
    """`what` on atom p along u, in place of the hydrogen `gone`, turned to where it is farthest from the rest; a flat piece
    on a flat atom (a ring, a C=O) lies near that atom's plane. Near: exactly in it or upright is a saddle point, and no
    clean-up leaves that."""
    z, x, links, charges = _piece(what, mol.z[p] not in VALENCE)
    P = np.array(mol.xyz)
    u, e, f = _axes(u, np.eye(3)[np.argmin(abs(np.asarray(u)))])
    start = P[p] + u * (_radius(mol.z[p]) + _radius(z[0]))
    rest = np.delete(P, [p] if gone is None else [gone, p], axis=0)

    def turned(t):
        return start + x @ np.array([u, np.cos(t) * e + np.sin(t) * f, np.cos(t) * f - np.sin(t) * e])
    flat = lambda orders: any(1 < o < 3 for o in orders)
    at = np.radians(range(0, 360, 15)) if len(z) > 1 and len(rest) else [0]
    if flat(o for i, _, o in links if i == 0) and flat(mol.around(p).values()):
        side = next(j for i, j, o in links if i == 0 and 1 < o < 3)
        n = np.cross(u, next(P[j] - P[p] for j, o in mol.around(p).items() if 1 < o < 3))
        at = np.arctan2(-n @ e, n @ f) + np.radians([15, 195]) - np.arctan2(x[side][2], x[side][1])
    x = max(map(turned, at),
            key=lambda y: round(np.linalg.norm(y[:, None] - rest[None], axis=-1).min(), 3) if len(rest) else 0)
    n = len(mol.z)
    mol = _join(mol, z, x, [*links, (p - n, 0, 1)], charges)
    if hydrogens and isinstance(what, str) and what in ELEMENTS:  # a fragment has those it should have
        mol = fill(mol, [n])
    return mol if gone is None else take(mol, {gone})


def direction(mol, i, d, view=np.eye(3)):
    """Where a stroke from atom i towards d (in the plane of the screen) puts the new atom: with one neighbour as drawn,
    but 120 degrees from it when that is near (a zigzag, a hexagon); with more at the free corner nearest to d."""
    d, own = _unit(np.asarray(d, float)), _own_h(mol, i)
    if mol.z[i] not in VALENCE or not len(others := [j for j in mol.around(i) if j not in own]):
        return d
    bare = take(mol, own)
    i -= sum(h < i for h in own)
    free = free_directions(bare, i)
    if len(others) > 1 or len(free) == 1:  # one: a triple bond goes straight on
        return free[np.argmax(free @ d)] if len(free) else d
    b = np.subtract(bare.xyz[next(iter(bare.around(i)))], bare.xyz[i]) @ view[:2].T
    if np.linalg.norm(b) > 0.5:
        now, b = np.arctan2(*(d @ view[:2].T)[::-1]), np.arctan2(b[1], b[0])
        for t in (b + 2 * np.pi / 3, b - 2 * np.pi / 3):
            if np.cos(now - t) > np.cos(np.radians(12)):
                return np.cos(t) * view[0] + np.sin(t) * view[1]
    return d


def grow(mol, i, what, d, hydrogens=True, view=np.eye(3)):
    """A stroke from atom i towards d: `what` bonded to it there, where it is full in place of the hydrogen nearest to d.
    ValueError when there is no room."""
    d, own, n = direction(mol, i, d, view), _own_h(mol, i), len(mol.z)
    if what == "H" and full(mol, i):  # one of those it has
        return mol
    if full(mol, i, h=True):
        raise ValueError(FULL)
    gone = None
    if own and (full(mol, i) or hydrogens and not missing(mol, i) and mol.z[i] in VALENCE):
        gone = max(own, key=lambda h: _unit(np.subtract(mol.xyz[h], mol.xyz[i])) @ d)
    new = _attach(mol, i, what, d, hydrogens, gone)
    if not hydrogens or mol.z[i] not in VALENCE:
        return new
    return refill(new, [i - (gone is not None and gone < i)], keep=[n - (gone is not None)])


def join(mol, i, j, hydrogens=True):
    """A stroke from atom i to atom j: a single bond. Both must have room, or a hydrogen to give."""
    if full(mol, i, h=hydrogens) or full(mol, j, h=hydrogens):
        raise ValueError("One of the two atoms has all its bonds. To join them all the same, select both and press Single.")
    return set_bond(mol, i, j, 1, hydrogens)


def _fits(mol, i, j, order):
    """Whether atom i can have a bond of this order to j; its hydrogens make way. S, P and the halogens have more bonds than
    usual in steps of two, and the halogens and S only with N, O and their kind."""
    z, q = mol.z[i], mol.charges[i]
    if z not in VALENCE:
        return True
    own = _own_h(mol, i)
    n, v = order + sum(o for k, o in mol.around(i).items() if k != j and k not in own), usual(z, q)
    return n <= v or not q and n <= MOST.get(z, 0) and (n - v) % 2 == 0 and (z in (15, 33) or mol.z[j] in (7, 8, 16, 34))


def cycle(mol, i, j, hydrogens=True):
    """A click on a bond: single, double, triple, single, as far as both atoms have room."""
    now = mol.around(i)[j]
    if now == 1.5:
        raise ValueError("This bond is aromatic. To change it, select its two atoms and choose the order in the panel.")
    new = next((o for o in range(now + 1, 4) if _fits(mol, i, j, o) and _fits(mol, j, i, o)), 1)
    if new == now:
        raise ValueError("This bond stays single: one of its atoms has no room for more.")
    return set_bond(mol, i, j, new, hydrogens)


def cut(mol, i, j, hydrogens=True):
    """Without the bond of i and j; a hydrogen goes with its bond."""
    h = [k for k in (i, j) if base(mol, k) != k]
    return delete(mol, h, hydrogens) if h else set_bond(mol, i, j, 0, hydrogens)


# ---- by hand -------------------------------------------------------------------------------------------------------
def at(mol, xyz):
    return make(mol.z, xyz, mol.bonds, mol.charges)


def with_hydrogens(mol, atoms):
    """`atoms` and the hydrogens on them."""
    return sorted({j for i in atoms for j in (i, *_own_h(mol, i))})


def turn(mol, atoms, axis, angle, about=None):
    """`atoms` turned by `angle` (radians) round `axis` through the point `about`, None: their middle."""
    x, k = np.array(mol.xyz), _unit(np.asarray(axis, float))
    c = x[atoms].mean(0) if about is None else about
    v = x[atoms] - c
    x[atoms] = c + v * np.cos(angle) + np.cross(k, v) * np.sin(angle) + np.outer(v @ k, k) * (1 - np.cos(angle))
    return at(mol, x)


def measure(mol, atoms):
    """Distance (Å), angle or dihedral (degrees) of 2, 3 or 4 atoms."""
    x = np.array([mol.xyz[i] for i in atoms])
    if len(x) == 2:
        return float(np.linalg.norm(x[1] - x[0])) / ANGSTROM
    if len(x) == 3:
        return float(np.degrees(np.arccos(np.clip(_unit(x[0] - x[1]) @ _unit(x[2] - x[1]), -1, 1))))
    k = _unit(x[2] - x[1])
    v, w = (u - (u @ k) * k for u in (x[0] - x[1], x[3] - x[2]))
    return float(np.degrees(np.arctan2(np.cross(k, v) @ w, v @ w)))


def beyond(mol, a, b):
    """Atom b and all that hangs on it without going through a."""
    side, todo = {b}, [b]
    while todo:
        new = [k for k in mol.around(todo.pop()) if k not in side and k != a]
        side.update(new)
        todo += new
    return sorted(side)


def set_measure(mol, atoms, value):
    """That distance, angle or dihedral made `value`: the last atom moves, with all that hangs on it. ValueError in a ring,
    where nothing can move alone."""
    a, b = (atoms[1], atoms[2]) if len(atoms) == 4 else atoms[-2:]  # the bond whose far side moves
    if any(j not in mol.around(i) for i, j in zip(atoms, atoms[1:])):
        raise ValueError("Select atoms along bonds, one after the other.")
    side = beyond(mol, a, b)
    if set(side) & (set(mol.around(a)) - {b}):
        raise ValueError("This bond is part of a ring, so nothing can move alone. Move an atom by hand and clean up.")
    x = np.array(mol.xyz)
    if len(atoms) == 2:
        x[side] += _unit(x[b] - x[a]) * (value * ANGSTROM - np.linalg.norm(x[b] - x[a]))
        return at(mol, x)
    by = np.radians(value - measure(mol, atoms))
    if len(atoms) == 4:
        return turn(mol, side, x[b] - x[a], by, x[a])
    return turn(mol, side, _axes(x[atoms[0]] - x[a], x[b] - x[a])[2], by, x[a])


def mirrored(mol):
    """The mirror image: every centre gets the other hand."""
    x = np.array(mol.xyz)
    c = x.mean(0)
    n = np.linalg.svd(x - c)[2][2]  # across its flattest direction: little moves on the screen
    return at(mol, x - 2 * np.outer((x - c) @ n, n))


# ---- rings ---------------------------------------------------------------------------------------------------------
def ring(mol, i, j):
    """The atoms of the smallest ring with the bond i-j, from i round to j; [] when it is in none."""
    paths, seen = [[i]], {i}
    at = {}
    for a, b, _ in mol.bonds:
        at.setdefault(a, []).append(b)
        at.setdefault(b, []).append(a)
    while paths:
        new = []
        for p in paths:
            for k in at.get(p[-1], ()):
                if k == j and len(p) > 1:
                    return [*p, j]
                if k not in seen and k != j:
                    seen.add(k)
                    new.append([*p, k])
        paths = new
    return []


def _shares(m, i):
    """Whether atom i of a fragment can be the shared one of two rings: a ring carbon with two hydrogens."""
    return m.z[i] == 6 and len(_own_h(m, i)) == 2 and all(o == 1 for o in m.around(i).values()) and any(ring(m, i, j) for j in m.around(i))


def _near(x, mol, but=()):
    """The distance of the points x to the nearest atom of `mol` that is not in `but`."""
    P = np.array([p for i, p in enumerate(mol.xyz) if i not in but]).reshape(-1, 3)
    return np.linalg.norm(x[:, None] - P[None], axis=-1).min() if len(P) and len(x) else np.inf


def _spiro(mol, i, own, m, p):
    """The ring m on atom i, which takes the place of its atom p."""
    x, P = np.array(m.xyz), np.array(mol.xyz)
    gone, (a, b) = {p, *_own_h(m, p)}, [j for j in m.around(p) if m.z[j] != 1]
    left = [j for j in range(len(m.z)) if j not in gone]
    out = _unit(x[a] - x[p]), _unit(x[b] - x[p])
    best = None
    for h, k in ((g, l) for pair in combinations(own, 2) for g, l in (pair, pair[::-1])):
        to = _unit(P[h] - P[i]), _unit(P[k] - P[i])
        y = (x[left] - x[p]) @ _axes(out[0] + out[1], out[0] - out[1]).T @ _axes(to[0] + to[1], to[0] - to[1]) + P[i]
        far = round(_near(y, mol, {h, k, i}), 3)
        if best is None or far > best[0]:
            best = far, y, {h, k}
    n, to = len(mol.z), {j: k for k, j in enumerate(left)}
    new = _join(mol, [m.z[j] for j in left], best[1], [(to[s], to[t], o) for s, t, o in m.bonds if s in to and t in to],
                [m.charges[j] for j in left])
    return take(make(new.z, new.xyz, [*new.bonds, *((i, n + to[j], 1) for j in (a, b))], new.charges), best[2])


def sides(m):
    """The bonds (i, j, order) of a fragment another ring can share."""
    return [(p, q, o) for p, q, o in m.bonds if m.z[p] == m.z[q] == 6 and _own_h(m, p) and _own_h(m, q) and ring(m, p, q)]


def fuse(mol, i, j, what):
    """The ring `what` on the bond i-j, which both then share, where hydrogens of its atoms were; a new atom that falls on
    one there is (the bay of phenanthrene) is that one. ValueError when it cannot be."""
    m = (group(what) if isinstance(what, str) else what).mol
    x, P = np.array(m.xyz), np.array(mol.xyz)
    now = mol.around(i)[j]
    edges = sides(m)
    if not edges:
        raise ValueError(f"{getattr(what, 'name', what)} has no ring side to share: click an atom or an empty spot.")
    edges = [e for e in edges if not m.charges[e[0]] and not m.charges[e[1]]] or edges
    fit = min(abs(o - now) for *_, o in edges)
    best = None
    own = [_own_h(mol, k) for k in (i, j)]
    if mol.z[i] in VALENCE and mol.z[j] in VALENCE and all(own):
        for p, q, o in ((*e, o) for a, b, o in edges if abs(o - now) == fit for e in ((a, b), (b, a))):
            order = max(o, now)
            if any(sum(v for k, v in mol.around(a).items() if k != b and k not in _own_h(mol, a)) + order
                   + sum(v for k, v in m.around(c).items() if k != d and m.z[k] != 1) > VALENCE[mol.z[a]] + 0.5
                   for a, b, c, d in ((i, j, p, q), (j, i, q, p))):
                continue
            gone = {p, q, *_own_h(m, p), *_own_h(m, q)}
            left, r = [k for k in range(len(m.z)) if k not in gone], ring(m, p, q)
            turn = _axes(x[q] - x[p], x[r].mean(0) - x[p])
            for h, k in product(*own):
                want = P[h] - P[i], P[k] - P[j]
                y = (x - (x[p] + x[q]) / 2) @ turn.T @ _axes(P[j] - P[i], want[0] + want[1]) + (P[i] + P[j]) / 2
                off = sum(np.linalg.norm(_unit(y[a] - y[b]) - _unit(w)) for a, b, w in ((r[1], p, want[0]), (r[-2], q, want[1])))
                rank = (_near(y[left], mol, {i, j, *own[0], *own[1]}) > 1.2 * ANGSTROM, -round(off, 3))
                if best is None or rank > best[0]:
                    best = rank, y, left, (p, q), order
    if best is None:
        raise ValueError("There is no room for a ring at this bond: each of its two atoms must have a hydrogen to give.")
    _, y, left, (p, q), order = best
    to, n, same = {p: i, q: j}, len(mol.z), []
    for k in [k for k in left if m.z[k] != 1]:
        d = np.linalg.norm(P - y[k], axis=1)
        t = int(np.argmin(d))
        if mol.z[t] == m.z[k] and mol.z[t] != 1 and d[t] < 0.7 * ANGSTROM and t not in to.values():
            to[k] = t
            same.append(t)
    lost = {h for k in to for h in _own_h(m, k)}
    left = [k for k in left if k not in to and k not in lost]
    to.update({k: n + c for c, k in enumerate(left)})
    bonds = {b[:2]: b[2] for b in mol.bonds}
    bonds[min(i, j), max(i, j)] = order
    for a, b, o in m.bonds:
        if a in to and b in to:
            bonds.setdefault((min(to[a], to[b]), max(to[a], to[b])), o)
    charges = [*mol.charges, *[0] * len(left)]
    for k, t in to.items():
        charges[t] += m.charges[k]
    new = make((*mol.z, *(m.z[k] for k in left)), (*mol.xyz, *y[left]), [(*b, o) for b, o in bonds.items()], charges)
    return refill(new, [i, j, *same])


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
    new = _with(mol, bonds=tuple(sorted([*rest, (i, j, order)] if order else rest)))
    if not hydrogens or order and not {mol.z[i], mol.z[j]} <= set(VALENCE):  # a metal takes a lone pair, no hydrogen's place
        return new
    if not order and len(mol.z) < len(refill(new, [i, j], keep=(i, j)).z) and i not in (part := beyond(new, i, j)):  # room for the new hydrogens
        x = np.array(new.xyz)
        x[part] += _unit(x[j] - x[i]) * 2.5 * ANGSTROM
        new = at(new, x)
    return refill(new, [i, j], keep=(i, j))


def set_charge(mol, i, q, hydrogens=True):
    """The formal charge of atom i."""
    mol = _with(mol, charges=(*mol.charges[:i], int(q), *mol.charges[i + 1:]))
    return refill(mol, [i]) if hydrogens else mol


# ---- a first geometry ----------------------------------------------------------------------------------------------
LENGTHS = {1: 1.0, 1.5: 0.92, 2: 0.88, 3: 0.79}  # of a bond, as a share of the sum of the radii


def typical(mol, i, j, order):
    return LENGTHS.get(order, 1.0) * (_radius(mol.z[i]) + _radius(mol.z[j]))


def strained(mol):
    """Whether a bond is far from its usual length or two atoms sit on each other: a quantum-chemical optimisation, which
    does not know the bonds, would not find the molecule meant."""
    x = np.array(mol.xyz)
    d = np.linalg.norm(x[:, None] - x[None], axis=-1) + 1e3 * np.eye(len(x))
    return any(not 0.75 < d[i, j] / typical(mol, i, j, o) < 1.3 for i, j, o in mol.bonds) or bool((d < 0.6 * ANGSTROM).any())


def relax(mol, steps=1500, start=None):
    """The molecule in the shape its bonds ask for: usual lengths and angles, flat double bonds and rings, room between
    the rest. Springs, no energies; enough to close a ring or to start an optimisation from. start: other positions."""
    n = len(mol.z)
    x = np.array(mol.xyz if start is None else start, float).reshape(-1, 3) / ANGSTROM
    x = x + np.random.default_rng(1).normal(0, 0.03, x.shape)  # off the saddle points a drawing in a plane lies on
    at = [mol.around(i) for i in range(n)]
    want, flat = {}, []
    for i, j, o in mol.bonds:
        want[i, j] = typical(mol, i, j, o) / ANGSTROM, 1.0
    size = {(i, j): len(ring(mol, i, j)) for i, j, _ in mol.bonds}
    size.update({(j, i): k for (i, j), k in size.items()})
    for j in range(n):
        o = sorted(at[j].values())
        if mol.z[j] not in VALENCE:  # a metal keeps the angles it was given
            for a, b in combinations(sorted(at[j]), 2):
                r, s = (typical(mol, j, k, at[j][k]) / ANGSTROM for k in (a, b))
                c = _unit(x[a] - x[j]) @ _unit(x[b] - x[j])
                want.setdefault((a, b), (max(r * r + s * s - 2 * r * s * c, 0)**0.5, 0.4))
            continue
        if not 1 < len(o) < 5:
            continue
        planar = o[-1] in (1.5, 2) and len(o) < 4 and mol.z[j] <= 10 or (mol.z[j], mol.charges[j]) in ((5, 0), (6, 1))
        linear = o[-1] == 3 or o == [2, 2] and mol.z[j] <= 10
        ideal = 180 if linear else 120 if planar else 109.5
        pairs = list(combinations(sorted(at[j]), 2))
        inside = {(a, b): k for a, b in pairs if (k := size[j, a]) and k == size[j, b] and k < 6 and _in_ring(mol, j, a, b)}
        for a, b in pairs:
            t = {3: 60, 4: 90, 5: 108}[inside[a, b]] if (a, b) in inside else ideal
            if planar and len(inside) == 1 and (a, b) not in inside and len(o) == 3:
                t = (360 - {3: 60, 4: 90, 5: 108}[next(iter(inside.values()))]) / 2
            r, s = (typical(mol, j, k, at[j][k]) / ANGSTROM for k in (a, b))
            want.setdefault((a, b), ((r * r + s * s - 2 * r * s * np.cos(np.radians(t)))**0.5, 0.4))
        if planar and len(o) == 3:
            flat.append((j, *at[j]))
    for i, j, o in mol.bonds:
        if 1 < o < 3 and max(mol.z[i], mol.z[j]) <= 10 or o == 1.5:
            flat += [(a, i, j, b) for a in at[i] if a != j for b in at[j] if b not in (i, a)]
    I, J = np.array(list(want), int).reshape(-1, 2).T
    L, K = np.array(list(want.values())).reshape(-1, 2).T
    A, C = np.triu_indices(n, 1)
    free = np.array([(a, b) not in want for a, b in zip(A.tolist(), C.tolist())], bool)
    A, C = A[free], C[free]
    h = np.array(mol.z) == 1
    far = np.where(h[A] & h[C], 2.4, np.where(h[A] | h[C], 2.7, 3.1))
    F = np.array(flat, int).reshape(-1, 4).T

    def force(x):
        g = np.zeros_like(x)
        for i, j, f in ((I, J, lambda d: 2 * K * (d - L)), (A, C, lambda d: -0.2 * np.maximum(far - d, 0))):
            v = x[i] - x[j]
            d = np.maximum(np.linalg.norm(v, axis=1), 1e-3)
            v *= (f(d) / d)[:, None]
            np.add.at(g, i, v)
            np.add.at(g, j, -v)
        if len(flat):  # the volume the four atoms span
            a, b, c = (x[F[k]] - x[F[0]] for k in (1, 2, 3))
            bc, ca, ab = np.cross(b, c), np.cross(c, a), np.cross(a, b)
            w = 0.2 * (a * bc).sum(1)[:, None]
            for k, v in zip(F, (-(bc + ca + ab), bc, ca, ab)):
                np.add.at(g, k, w * v)
        return -g
    v, dt, mix, good = np.zeros_like(x), 0.1, 0.1, 0  # FIRE
    for _ in range(steps):
        f = force(x)
        size_f = np.linalg.norm(f)
        if size_f < 1e-4 * n:
            break
        if (v * f).sum() > 0:
            v = (1 - mix) * v + mix * np.linalg.norm(v) * f / size_f
            good += 1
            if good > 5:
                dt, mix = min(dt * 1.1, 0.5), mix * 0.99
        else:
            v, dt, mix, good = np.zeros_like(x), dt * 0.5, 0.1, 0
        v += dt * f
        step = dt * v
        x = x + step * min(1, 0.3 / max(np.abs(step).max(), 1e-9))
    return make(mol.z, x * ANGSTROM, mol.bonds, mol.charges)


def _in_ring(mol, j, a, b):
    """Whether a-j-b is a corner of the smallest ring of j-a."""
    return b in ring(mol, j, a)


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
