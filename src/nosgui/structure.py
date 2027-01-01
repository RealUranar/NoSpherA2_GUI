"""Molecular geometry for the 3D view. Contract in docs/design.md."""
import json, os, re, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import numpy as np

from nosgui.cube import ANGSTROM, read_cube
from nosgui.results import read_text

# Jmol colours, Cordero 2008 covalent radii (sp3 C, low-spin Mn/Fe/Co); Cordero ends at Cm, Bk-Lr reuse 1.69
_TABLE = """
H FFFFFF .31 He D9FFFF .28 Li CC80FF 1.28 Be C2FF00 .96 B FFB5B5 .84 C 909090 .76 N 3050F8 .71 O FF0D0D .66
F 90E050 .57 Ne B3E3F5 .58 Na AB5CF2 1.66 Mg 8AFF00 1.41 Al BFA6A6 1.21 Si F0C8A0 1.11 P FF8000 1.07 S FFFF30 1.05
Cl 1FF01F 1.02 Ar 80D1E3 1.06 K 8F40D4 2.03 Ca 3DFF00 1.76 Sc E6E6E6 1.70 Ti BFC2C7 1.60 V A6A6AB 1.53 Cr 8A99C7 1.39
Mn 9C7AC7 1.39 Fe E06633 1.32 Co F090A0 1.26 Ni 50D050 1.24 Cu C88033 1.32 Zn 7D80B0 1.22 Ga C28F8F 1.22 Ge 668F8F 1.20
As BD80E3 1.19 Se FFA100 1.20 Br A62929 1.20 Kr 5CB8D1 1.16 Rb 702EB0 2.20 Sr 00FF00 1.95 Y 94FFFF 1.90 Zr 94E0E0 1.75
Nb 73C2C9 1.64 Mo 54B5B5 1.54 Tc 3B9E9E 1.47 Ru 248F8F 1.46 Rh 0A7D8C 1.42 Pd 006985 1.39 Ag C0C0C0 1.45 Cd FFD98F 1.44
In A67573 1.42 Sn 668080 1.39 Sb 9E63B5 1.39 Te D47A00 1.38 I 940094 1.39 Xe 429EB0 1.40 Cs 57178F 2.44 Ba 00C900 2.15
La 70D4FF 2.07 Ce FFFFC7 2.04 Pr D9FFC7 2.03 Nd C7FFC7 2.01 Pm A3FFC7 1.99 Sm 8FFFC7 1.98 Eu 61FFC7 1.98 Gd 45FFC7 1.96
Tb 30FFC7 1.94 Dy 1FFFC7 1.92 Ho 00FF9C 1.92 Er 00E675 1.89 Tm 00D452 1.90 Yb 00BF38 1.87 Lu 00AB24 1.87 Hf 4DC2FF 1.75
Ta 4DA6FF 1.70 W 2194D6 1.62 Re 267DAB 1.51 Os 266696 1.44 Ir 175487 1.41 Pt D0D0E0 1.36 Au FFD123 1.36 Hg B8B8D0 1.32
Tl A6544D 1.45 Pb 575961 1.46 Bi 9E4FB5 1.48 Po AB5C00 1.40 At 754F45 1.50 Rn 428296 1.50 Fr 420066 2.60 Ra 007D00 2.21
Ac 70ABFA 2.15 Th 00BAFF 2.06 Pa 00A1FF 2.00 U 008FFF 1.96 Np 0080FF 1.90 Pu 006BFF 1.87 Am 545CF2 1.80 Cm 785CE3 1.69
Bk 8A4FE3 1.69 Cf A136D4 1.69 Es B31FD4 1.69 Fm B31FBA 1.69 Md B30DA6 1.69 No BD0D87 1.69 Lr C70066 1.69
""".split()
# symbol: (Z, colour, covalent radius in Angstrom)
ELEMENTS = {s: (i + 1, "#" + c, float(r)) for i, (s, c, r) in enumerate(zip(_TABLE[::3], _TABLE[1::3], _TABLE[2::3]))}
BY_Z = {z: (sym, col, r) for sym, (z, col, r) in ELEMENTS.items()}
UNKNOWN = ("X", "gray", 1.5)


def by_element(z, f):
    """f((symbol, colour, covalent radius in Å)) for every atom of the elements z, as an array."""
    z = np.asarray(z, int)
    table = np.array([f(BY_Z.get(n, UNKNOWN)) for n in range(120)])
    return table[np.where((z < 0) | (z > 118), 119, z)]


@dataclass
class Structure:
    z: np.ndarray
    xyz: np.ndarray
    cell: np.ndarray | None = None
    source: Path | None = None
    part: np.ndarray | None = None  # disorder part per atom (0: ordered): atoms of two different parts never bond
    bio: object = None  # biomol.Bio: the residues and chains of a protein or nucleic acid
    picked: bool = False  # one of several structures in `source`, which load_structure cannot read back
    links: tuple | None = None  # (i, j, order) of the molecule builder; None: the distances say what is bonded

    @property
    def symbols(self):
        return by_element(self.z, lambda e: e[0]).tolist()

    @property
    def labels(self):
        if self.bio is not None:
            return self.bio.labels()
        return [f"{s}{i + 1}" for i, s in enumerate(self.symbols)]


_DENSE = 2000  # above this many atoms bonds() bins atoms into cells instead of an n x n matrix


def bonds(s):
    if s.links is not None:
        return np.array([b[:2] for b in s.links], int).reshape(-1, 2)
    p = close_pairs(s.xyz, by_element(s.z, lambda e: e[2]) * ANGSTROM * 1.2)
    p = p[np.linalg.norm(s.xyz[p[:, 0]] - s.xyz[p[:, 1]], axis=1) > 0.1]  # two atoms on one site: a bond without length
    if s.part is not None and len(p):
        a, b = s.part[p[:, 0]], s.part[p[:, 1]]
        p = p[(a == b) | (a == 0) | (b == 0)]
    return p


def close_pairs(xyz, r):
    """Pairs (i < j), sorted, of points closer than r[i] + r[j]."""
    xyz, r = np.asarray(xyz, float), np.asarray(r, float)
    n = len(r)
    if n <= _DENSE:
        d = np.linalg.norm(xyz[:, None] - xyz[None], axis=-1)
        return np.argwhere(np.triu(d < r[:, None] + r[None], 1))
    cut = min(1.05 * np.quantile(r, 0.98), r.max())  # a few large radii (metals) must not make the cells large for all
    a, wide = np.flatnonzero(r <= cut), np.flatnonzero(r > cut)
    out = [_cell_pairs(xyz, r, a, None, 2 * cut)]
    if len(wide):
        out += [_cell_pairs(xyz, r, a, wide, cut + r.max()), _cell_pairs(xyz, r, wide, None, 2 * r.max())]
    i, j = (np.concatenate(x) for x in zip(*out))
    return np.column_stack(np.divmod(np.sort(np.minimum(i, j) * n + np.maximum(i, j)), n))


def _cell_pairs(xyz, r, a, b, size):
    """Pairs closer than r[i] + r[j] (at most `size`) of points a with points b, or among a (None: each pair once), found
    through cells of that size."""
    if not len(a):
        return np.zeros((2, 0), int)
    lo = xyz.min(0)
    cell = np.floor((xyz - lo) / size).astype(np.int64) + 1
    dim = cell.max(0) + 2
    key = (cell[:, 0] * dim[1] + cell[:, 1]) * dim[2] + cell[:, 2]
    a = a[np.argsort(key[a], kind="stable")]
    cells = key[a]
    start = np.flatnonzero(np.r_[True, cells[1:] != cells[:-1]])
    cells, count = cells[start], np.diff(np.r_[start, len(a)])
    off = [(i * dim[1] + j) * dim[2] + k for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]
    q, among = a if b is None else b, b is None
    x, qk = xyz[a], key[q]

    def one(o):  # the points of the cell o further on
        at = np.minimum(np.searchsorted(cells, qk + o), len(cells) - 1)
        c = np.where(cells[at] == qk + o, count[at], 0)
        out, total = [], np.cumsum(c)
        cuts = np.searchsorted(total, np.arange(0, total[-1] if len(c) else 0, 1 << 22), "right").tolist() + [len(c)]
        for s, e in zip([0] + cuts[1:-1], cuts[1:]):  # some 4 million candidates at a time
            i = np.repeat(np.arange(s, e), c[s:e])
            j = np.arange(len(i)) - np.repeat(np.cumsum(c[s:e]) - c[s:e], c[s:e]) + np.repeat(start[at[s:e]], c[s:e])
            if among and o == 0:
                i, j = i[i < j], j[i < j]
            d = xyz[q[i]] - x[j]
            m = np.sqrt((d * d).sum(1)) < r[q[i]] + r[a[j]]
            out.append((q[i[m]], a[j[m]]))
        return out
    off = [o for o in off if o >= 0] if among else off
    if len(q) < 50_000:
        found = [p for o in off for p in one(o)]
    else:
        with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
            found = [p for f in pool.map(one, off) for p in f]
    return tuple(np.concatenate(v) for v in zip(*found)) if found else (np.zeros(0, int),) * 2


def same_atoms(a, b, tol=0.1 * ANGSTROM):
    """For every atom of structure a: the nearest atom of b of the same element within tol (bohr), or -1."""
    ax, bx = np.asarray(a.xyz, float), np.asarray(b.xyz, float)
    order = np.argsort(bx[:, 0])
    bx, bz, out = bx[order], np.asarray(b.z)[order], np.full(len(ax), -1)
    lo, hi = np.searchsorted(bx[:, 0], ax[:, 0] - tol), np.searchsorted(bx[:, 0], ax[:, 0] + tol, "right")
    for n in np.flatnonzero(hi > lo):  # few candidates each: sorted along x
        k = slice(lo[n], hi[n])
        d = np.where(bz[k] == a.z[n], np.linalg.norm(bx[k] - ax[n], axis=1), np.inf)
        if d.min() <= tol:
            out[n] = order[lo[n] + d.argmin()]
    return out


def _z(symbol):
    """Element of a label or type symbol such as 'C12', 'H3a', 'Fe3+', 'CL'."""
    m = re.match(r"([A-Za-z])([a-z]?)", symbol)
    if m is None:
        raise ValueError(f"'{symbol}' is not an element")
    two, one = m[1].upper() + m[2], m[1].upper()
    return ELEMENTS[two][0] if two in ELEMENTS else ELEMENTS[one][0] if one in ELEMENTS else 0


def _xyz(path):
    lines = read_text(path).splitlines()
    rows = [l.split()[:4] for l in lines[2 : 2 + int(lines[0])]]
    if len(rows) != int(lines[0]):  # cut short (a half-synced copy): never shown with fewer atoms than it declares
        raise ValueError("fewer atoms than declared")
    z = [int(r[0]) if r[0].isdigit() else _z(r[0]) for r in rows]
    return z, np.array([r[1:] for r in rows], float) * ANGSTROM, None


def _molden(path):
    lines = read_text(path).splitlines()
    i = next(i for i, l in enumerate(lines) if l.strip().lower().startswith("[atoms]"))
    unit = 1.0 if "au" in lines[i].lower().split() else ANGSTROM
    rows = []
    for l in lines[i + 1 :]:
        if l.strip().startswith("["):
            break
        if l.strip():
            rows.append(l.split())
    return [int(r[2]) for r in rows], np.array([r[3:6] for r in rows], float) * unit, None


def _fchk(path):
    lines = read_text(path).splitlines()

    def block(name, dtype):
        i = next(i for i, l in enumerate(lines) if l.startswith(name))
        n = int(lines[i].split()[-1])
        vals = []
        while len(vals) < n:
            i += 1
            vals += lines[i].split()
        return np.array(vals, dtype)

    return block("Atomic numbers", int), block("Current cartesian coordinates", float).reshape(-1, 3), None


def _wfn(path):
    z, xyz, text = [], [], read_text(path)
    for l in text.splitlines():
        if "(CENTRE" in l:
            head, rest = l.split(")", 1)
            xyz.append(re.findall(r"-?\d+\.\d+", rest.split("CHARGE")[0]))
            # the label names the element; the charge is reduced by an ECP
            z.append(_z(head.split()[0]) or round(float(rest.split("=")[1])))
    n = re.search(r"(\d+)\s+NUCLEI", text)
    if n and int(n[1]) != len(z) or "END DATA" not in text:  # cut short: the line after the last orbital is missing
        raise ValueError("fewer atoms than declared, or no end")
    return z, np.array(xyz, float), None


def _wfx(path):
    t = read_text(path)

    def block(tag):
        return re.search(rf"<{tag}>(.*?)</{tag}>", t, re.S)[1].split()

    return np.array(block("Atomic Numbers"), int), np.array(block("Nuclear Cartesian Coordinates"), float).reshape(-1, 3), None


def cell_matrix(a, b, c, alpha, beta, gamma):
    """Rows a, b, c in the units of a b c; a along x, b in the xy plane."""
    ca, cb, cg = np.cos(np.radians([alpha, beta, gamma]))
    sg = np.sin(np.radians(gamma))
    cy = c * (ca - cb * cg) / sg
    return np.array([[a, 0, 0], [b * cg, b * sg, 0], [c * cb, cy, np.sqrt(c * c - (c * cb) ** 2 - cy * cy)]])


def _bio(path):
    from nosgui import biomol  # late: it builds on this module
    return biomol.parse(biomol.read_bytes(path), path, cif=False)


def _cif(path):
    from nosgui import biomol
    data = biomol.read_bytes(path)
    if biomol.is_mmcif(data):
        return biomol.parse(data, path, cif=True)
    if path.suffix.lower() == ".gz":
        raise ValueError(f"{path.name} has no list of a macromolecule's atoms. If it is the CIF of a crystal structure, "
                         "unpack it first, then open the .cif file.")
    from nosgui.crystal import read_crystal  # late: crystal builds on this module; one CIF reader for both
    c = read_crystal(path)
    return c.z, c.frac @ c.cell, c.cell


def _cube(path):
    c = read_cube(path)
    return c.atoms_z, c.atoms_xyz, None


_READERS = {".xyz": _xyz, ".molden": _molden, ".input": _molden, ".fchk": _fchk, ".fch": _fchk, ".wfn": _wfn,
            ".wfx": _wfx, ".cif": _cif, ".mmcif": _cif, ".pdb": _bio, ".ent": _bio, ".cube": _cube, ".cubeb": _cube}


def extension(path):
    """The ending that says what a file is, in small letters: of x.cif.gz the .cif."""
    p = Path(path)
    return Path(p.stem if p.suffix.lower() == ".gz" else p.name).suffix.lower()


def read_structure(path):
    """ValueError with a plain message for a file cut short or garbled (CIF: the CIF reader's own messages)."""
    path = Path(path)
    ext = extension(path)
    try:
        r = _READERS[ext](path)
        if isinstance(r, Structure):  # a macromolecule: read whole
            return r
        z, xyz, cell = r
        if not np.isfinite(np.asarray(xyz, float).reshape(-1, 3)).all():
            raise ValueError(f"{path.name} has a coordinate that is not a number.")
    except (IndexError, KeyError, TypeError, AttributeError, StopIteration, ValueError) as e:
        if isinstance(e, ValueError) and ext in (".cif", ".mmcif", ".pdb", ".ent"):
            raise
        raise ValueError(f"{path.name} is not a complete {path.suffix.lstrip('.')} file.") from None
    return Structure(np.asarray(z, int), np.asarray(xyz, float).reshape(-1, 3), cell, path)


_GBW = {}  # (path, mtime) -> Structure


def gbw_structure(path, dll):
    path = Path(path).resolve()
    key = (path, path.stat().st_mtime)
    if key not in _GBW:
        from nosgui.worker import START_DIR, command, environment
        with tempfile.TemporaryDirectory() as d:
            job = json.dumps({"dll": str(Path(dll).resolve()), "cwd": d, "argv": ["-wfn", str(path), "-gbw2wfn"]})
            r = subprocess.run(command(), input=job, encoding="utf-8", errors="replace", capture_output=True, cwd=START_DIR, env=environment(),
                               timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out = Path(d) / "converted.wfx"
            if r.returncode != 0 or not out.exists():
                from nosgui.results import error_summary
                why = r.stderr.strip() or f"it is incomplete or not an ORCA file ({error_summary(r.stdout) or f'code {r.returncode}'})"
                raise ValueError(f"NoSpherA2 could not read the geometry from {path.name}: {why}")
            s = read_structure(out)
        _GBW[key] = Structure(s.z, s.xyz, None, path)
    return _GBW[key]


def load_structure(path, dll=None):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".gz" and extension(path) in (".cif", ".mmcif", ".pdb", ".ent"):
        return read_structure(path)
    if ext == ".gz":
        raise ValueError(f"{path.name} is packed: unpack it first, then open it.")
    if ext in (".gbw", ".mp2nat", ".nat"):  # ORCA's natural orbitals are .gbw files under another name
        if dll is None or not Path(dll).exists():
            raise ValueError(f"An ORCA {path.suffix} file can only be shown once the NoSpherA2 library is found.")
        return gbw_structure(path, dll)
    if ext not in _READERS or (ext == ".input" and not path.name.lower().endswith(".molden.input")):
        raise ValueError(f"{path.name}: this kind of file has no atoms the viewer can read.")
    return read_structure(path)
