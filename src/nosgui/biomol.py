"""Proteins and nucleic acids: mmCIF and PDB files with their chains, residues, helices and strands, and the triangles of
a cartoon. Pure numpy, no Qt and no VTK; scene_cartoon.py draws it."""
import functools, gzip, re, zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nosgui.cube import ANGSTROM, pieces as cut_pieces, threads
from nosgui.structure import ELEMENTS, Structure, close_pairs

WATER = {"HOH", "WAT", "DOD", "H2O", "TIP", "TIP3", "SOL"}
CHAIN_COLOURS = ["#d8bca2", "#a3c8e6", "#aeddc0", "#ca97e3", "#ecb68a", "#97a8d8", "#e49ab7", "#8cd1d2", "#d7d288", "#b6aee1",
                 "#e4aba2", "#9fcc94", "#c0abca", "#87bbc0", "#e6c98c", "#acb6c0"]  # soft: seen through a coloured surface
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
    ribbons: tuple | None = None  # what cartoon() made of it

    def labels(self, atoms=slice(None)):
        r = self.res[atoms]
        return [f"{c}:{n}{i} {a}" for c, n, i, a in zip(*(x.tolist() for x in (self.chain[r], self.resname[r], self.num[r], self.name[atoms])))]

    @functools.cached_property
    def ligand_atoms(self):
        return (self.kind == "l")[self.res]


# ---- reading -----------------------------------------------------------------------------------------------------
# A file may hold millions of atoms: its columns are cut out of the bytes with numpy, a few megabytes at a time on several
# threads (numpy lets go of Python's lock), and stay byte strings until few enough are left to be made text.


def read_bytes(path):
    path = Path(path)
    b = path.read_bytes()
    if path.suffix.lower() != ".gz":
        return b
    try:
        return gzip.decompress(b)
    except (OSError, EOFError, zlib.error):
        raise ValueError(f"{path.name} cannot be unpacked: it is not a complete .gz file.") from None


def is_mmcif(b):
    """A CIF (its bytes) of a macromolecule: Cartesian atoms with residue names and no fractional coordinates. A CIF with
    those is a crystal structure as before, whatever else it holds."""
    has = lambda tag: re.search(rb"^\s*_atom_site[._]" + tag + rb"\b", b, re.M | re.I)
    return bool(has(b"Cartn_x") and has(b"(?:label|auth)_comp_id") and not (b"fract_x" in b.lower() and has(b"fract_x")))


def _in_pieces(f, b, i=0, j=None):
    """[f(part)] for the parts, whole lines each, of bytes i to j of b."""
    parts = cut_pieces(b, i, j)
    if len(parts) < 2:
        return [f(a) for a in parts]
    with threads() as pool:
        return list(pool.map(f, parts))


def _words(a, s, e):
    """The byte strings a[s:e] for arrays of starts and ends."""
    w = max(int((e - s).max(initial=0)), 1)
    at = s[:, None] + np.arange(w)
    m = a[np.minimum(at, len(a) - 1)]
    m[at >= e[:, None]] = 0
    return m.view(f"S{w}")[:, 0]


def _numbers(a, s, e):
    """The same as numbers. Digits with a point are put together here (exactly: up to 15 digits over a power of ten);
    anything else is left to numpy, which raises ValueError for what is no number."""
    w = int((e - s).max(initial=0))
    v, point, places, plain = np.zeros(len(s)), np.zeros(len(s), bool), np.zeros(len(s), np.int8), w <= 16 and bool((e > s).all())
    for k in range(w if plain else 0):
        inside = s + k < e
        c = a[np.minimum(s + k, len(a) - 1)]
        digit, dot = (c >= 48) & (c <= 57) & inside, (c == 46) & inside
        if (inside & ~digit & ~(dot & ~point) & ~((k == 0) & ((c == 45) | (c == 43)))).any():
            plain = False
            break
        v = np.where(digit, v * 10 + (c - 48.0), v)
        places += digit & point
        point |= dot
    if not plain or ((e - s) - point - (a[s] < 48) + (a[s] == 46) < 1).any():  # a sign or point alone
        return _words(a, s, e).astype(float)
    return np.where(a[s] == 45, -v, v) / 10.0**places


def _unique(c):
    """np.unique(c, return_inverse=True) of byte strings: short ones are sorted as numbers."""
    if c.itemsize > 8:
        return np.unique(c, return_inverse=True)
    v = c.astype("S8").view(np.int64)
    u = np.unique(v)
    return u.view("S8"), np.searchsorted(u, v)


def _each(c, f=lambda x: x.decode("utf-8", "replace")):
    """np.array([f(x) for x in c]), f called once for each different byte string."""
    u, at = _unique(c)
    return np.array([f(x) for x in u.tolist()])[at]


_TOKEN = re.compile(r"'(?:[^']|'(?=\S))*'(?=\s|$)|\"(?:[^\"]|\"(?=\S))*\"(?=\s|$)|\S+")


def _category(lines, name):
    """{item: [values]} of one mmCIF category, written as a loop or item by item; {} when the file has none."""
    pre = f"_{name}.".lower()
    at = next((i for i, l in enumerate(lines) if l[:len(pre)].lower() == pre), None)
    if at is None:
        return {}
    unquote = lambda t: t[1:-1] if len(t) > 1 and t[0] in "'\"" and t[-1] == t[0] else t
    loop = next((l for l in reversed(lines[max(at - 5, 0):at]) if l.strip() and l[0] != "#"), "").strip().lower() == "loop_"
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


def _loop(b, tags, i, j, want, numbers):
    """{item: column} of the rows in bytes i to j of a CIF, one row per line. None when that is not how they are written:
    blanks inside quotes, a row over several lines."""
    n = len(tags)

    def part(a):
        blank = np.ones(len(a) + 2, bool)
        np.less_equal(a, 32, out=blank[1:-1])
        d = np.flatnonzero(blank[1:] != blank[:-1])
        s, e = d[::2], d[1::2]
        per_line = np.diff(np.r_[0, np.searchsorted(s, np.flatnonzero(a == 10)), len(s)])
        if not ((per_line == n) | (per_line == 0)).all():
            return None
        q = a[s]
        quoted = ((q == 39) | (q == 34)) & (a[e - 1] == q) & (e - s > 1)
        s, e = (s + quoted).reshape(-1, n), (e - quoted).reshape(-1, n)
        return {t: (_numbers if t in numbers else _words)(a, s[:, k], e[:, k]) for k, t in enumerate(tags) if t in want or t in numbers}
    parts = _in_pieces(part, b, i, j)
    if not parts or None in parts:
        return None
    return {t: np.concatenate([p[t] for p in parts]) for t in parts[0]}


_XYZ = ("cartn_x", "cartn_y", "cartn_z")
_ITEMS = {"group_pdb", "label_atom_id", "auth_atom_id", "label_alt_id", "label_comp_id", "auth_comp_id", "auth_asym_id", "label_asym_id",
          "auth_seq_id", "label_seq_id", "pdbx_pdb_ins_code", "type_symbol", "pdbx_pdb_model_num"}


def _atom_site(b):
    pre = b"_atom_site."
    i = at = b.find(b"\n" + pre) + 1
    if at and b[max(at - 200, 0):at].split()[-1:] == [b"loop_"]:
        tags = []
        while b.startswith(pre, i) and (k := b.find(b"\n", i)) > 0:
            tags.append(b[i:k].split()[0][len(pre):].decode("utf-8", "replace").lower())
            i = k + 1
        j = len(b)
        for end in (b"\nloop_", b"\n_", b"\ndata_"):
            k = b.find(end, i - 1, j)
            j = k + 1 if k >= 0 else j
        rows = b
        if (k := b.find(b"\n#", i - 1, j) + 1) and (rest := re.sub(rb"(?m)^#.*\n?", b"", b[k:j])).strip():  # comments among the rows
            rows, i, j = b[i:k] + rest, 0, k - i + len(rest)
        else:
            j = k or j
        if (c := _loop(rows, tags, i, j, _ITEMS, _XYZ)) is not None:
            return c
    c = _category(b.decode("utf-8", "replace").splitlines(), "atom_site")
    return {t: np.array(v, float) if t in _XYZ else np.array([x.encode() for x in v]) for t, v in c.items() if t in _ITEMS or t in _XYZ}


def _lines_of(b, name):
    """The lines that hold one category other than the atoms."""
    at = b.find(b"\n_" + name + b".") + 1
    end = b.find(b"\n#", at)
    return b[max(at - 200, 0):end if end > 0 else len(b)].decode("utf-8", "replace").splitlines() if at else []


def _cif_rows(b):
    if any(c + t in b for c in (b" _", b"\t_") for t in (b"atom_site.", b"struct_conf.", b"struct_sheet_range.")):  # cctbx, Phenix: indented
        b = re.sub(rb"(?m)^[ \t]+(?=_)", b"", b)
    a = _atom_site(b)
    n = len(a["cartn_x"])
    col = lambda *tags: next((a[t] for t in tags if t in a), np.full(n, b"."))
    seq = col("label_seq_id")
    polymer = ~np.isin(seq, [b".", b"?", b""])
    rows = dict(het=col("group_pdb") == b"HETATM", name=col("label_atom_id", "auth_atom_id"), alt=col("label_alt_id"),
                resname=col("label_comp_id", "auth_comp_id"), chain=col("auth_asym_id", "label_asym_id"),
                num=col("auth_seq_id", "label_seq_id"), icode=col("pdbx_pdb_ins_code"), xyz=np.column_stack([a[t] for t in _XYZ]),
                el=_unique(col("type_symbol")), model=col("pdbx_pdb_model_num"),
                polymer=polymer if polymer.any() else None)  # gemmi writes "." for all when it has no sequence
    key = col("label_asym_id", "auth_asym_id"), seq  # what the lists of helices and strands name
    ranges, named = [], []
    for cat, code in (("struct_conf", "H"), ("struct_sheet_range", "E")):
        try:
            c = _category(_lines_of(b, cat.encode()), cat)
        except ValueError:  # the atoms are complete: helices and strands are then computed
            c = {}
        need = [c.get(k) for k in ("beg_label_asym_id", "beg_label_seq_id", "end_label_seq_id")]
        if None in need:
            continue
        for ty, ch, s, e in zip(c.get("conf_type_id", ["HELX"] * len(need[0])), *need):
            if (code == "E" or ty.upper().startswith("HELX")) and s.lstrip("-").isdigit() and e.lstrip("-").isdigit():
                ranges.append((code, ch.encode(), int(s), int(e)))
        if "beg_auth_seq_id" not in c:
            named += [*zip(need[0], need[1], c.get("beg_label_comp_id", [])), *zip(need[0], need[2], c.get("end_label_comp_id", []))]
    if named:  # cctbx and Phenix write the authors' numbers as label_seq_id: the residues' names tell which they are
        named = [[x.encode() for x in r] for r in named[::max(1, len(named) // 20)]]
        fits = lambda k: sum(bool((rows["resname"][(k[0] == ch) & (k[1] == s)] == r).any()) for ch, s, r in named)
        key = max([key, (key[0], rows["num"]), (rows["chain"], rows["num"])], key=fits)  # the first of equals
    return rows, key, ranges


def _pdb_element(l):
    e = l[76:78].strip()
    if e.isalpha() and e.capitalize() in ELEMENTS or e in ("D", "d"):
        return e
    if l[:4] == "ATOM" and l[12:14] in ("CA", "CD", "CE", "NE", "ND", "HE", "HG") and l[12:16].split() != l[17:20].split():
        return l[12]  # a name from column 13 on: CA of a residue, not calcium
    a = l[12:14]  # no element column: columns 13-14 of the atom name hold it, right-aligned
    if a[0] == " " or a[0].isdigit() or a[0] == "H" and l[15:16].strip():  # HG11: a hydrogen, not mercury
        return a[0] if a[0] == "H" else a[1]
    return a if a.strip().capitalize() in ELEMENTS else a[0]


def _pdb_rows(b):
    if b"\r" in b:
        b = b.replace(b"\r\n", b"\n").replace(b"\r", b"\n")

    def part(a):
        nl = np.flatnonzero(a == 10)
        s, e = np.r_[0, nl + 1], np.r_[nl, len(a)]
        kind = _words(a, s, np.minimum(s + 6, e))
        atom, other = np.isin(kind, [b"ATOM  ", b"HETATM"]), np.isin(kind, [b"MODEL", b"MODEL ", b"HELIX ", b"SHEET "])
        before = np.cumsum(atom)
        lines = [(int(before[i]), a[s[i]:e[i]].tobytes().decode("utf-8", "replace")) for i in np.flatnonzero(other)]
        s, e = s[atom], e[atom]

        def field(lo, hi, f=_words):
            x, y = np.minimum(s + lo, e), np.minimum(s + hi, e)
            for _ in range(hi - lo):  # blanks before and after
                x = x + ((x < y) & (a[np.minimum(x, len(a) - 1)] == 32))
                y = y - ((x < y) & (a[y - 1] == 32))
            return f(a, x, y)
        raw = np.full((len(s), 13), 32, np.uint8)  # the atom's name as it stands and its element: _pdb_element
        for k, c in enumerate((0, 1, 2, 3, 12, 13, 14, 15, 17, 18, 19, 76, 77)):
            m = s + c < e
            raw[m, k] = a[s[m] + c]
        return lines, len(s), dict(
            het=kind[atom] == b"HETATM", name=field(12, 16), alt=field(16, 17), resname=field(17, 20), chain=field(21, 22), num=field(22, 26),
            icode=field(26, 27), x=field(30, 38, _numbers), y=field(38, 46, _numbers), z=field(46, 54, _numbers), raw=raw.view("S13")[:, 0])
    parts = _in_pieces(part, b)
    if not sum(p[1] for p in parts):
        raise ValueError("it has no ATOM lines")
    c = {k: np.concatenate([p[2][k] for p in parts]) for k in parts[0][2]}
    models, ranges, done = [(0, "1")], [], 0
    for lines, n, _ in parts:
        for before, l in lines:
            if l[:5] == "MODEL":
                models.append((done + before, l[6:].strip()))
            else:
                code, ch, s, e = ("H", l[19:20], l[21:25], l[33:37]) if l[:5] == "HELIX" else ("E", l[21:22], l[22:26], l[33:37])
                if s.strip().lstrip("-").isdigit() and e.strip().lstrip("-").isdigit():
                    ranges.append((code, ch.strip().encode() or b"A", int(s), int(e)))
        done += n
    c["chain"], c["alt"] = np.where(c["chain"] == b"", b"A", c["chain"]), np.where(c["alt"] == b"", b".", c["alt"])
    u, at = _unique(c.pop("raw"))
    raw = [x.decode("latin-1").ljust(13) for x in u.tolist()]
    c["el"] = [_pdb_element(x[:4].ljust(12) + x[4:8] + " " + x[8:11] + " " * 56 + x[11:]).encode() for x in raw], at
    model = np.searchsorted([m[0] for m in models], np.arange(done), "right") - 1
    c |= dict(xyz=np.column_stack([c.pop(k) for k in "xyz"]), model=np.array([m[1].encode() for m in models])[model], polymer=None)
    return c, (c["chain"], c["num"]), ranges


def _mark_ranges(b, chain, num, ranges):
    """The file's helices and strands put on b.ss: (code, chain, first, last) by the residues' `chain` and `num`."""
    whole = lambda x: int(x) if x.lstrip(b"-").isdigit() and len(x) < 10 else 1 << 31
    n = _each(num, whole)
    names, at = _unique(chain)
    code = {c: k for k, c in enumerate(names.tolist())}
    place = np.where((n < 1 << 31) & (b.kind == "p"), at * (1 << 33) + n, -1 << 62)
    order = np.argsort(place, kind="stable")
    place = place[order]
    for ss, ch, lo, hi in ranges:
        if ch in code:
            k = code[ch] * (1 << 33)
            b.ss[order[np.searchsorted(place, k + lo):np.searchsorted(place, k + min(hi, lo + 10_000), "right")]] = ss


def parse(data, path, cif):
    """The Structure (its field bio: a Bio) of a macromolecule's file, given its bytes: its first model, one position per
    atom."""
    from nosgui.crystal import _element  # late: crystal builds on structure, which loads this module
    path = Path(path)
    try:
        r, key, ranges = (_cif_rows if cif else _pdb_rows)(data)
    except (ValueError, KeyError, IndexError) as e:
        why = f": {e}" if isinstance(e, ValueError) and "could not convert" not in str(e) else ""
        raise ValueError(f"{path.name} is not a complete {'mmCIF' if cif else 'PDB'} file{why}.") from None
    if not np.isfinite(r["xyz"]).all():
        raise ValueError(f"{path.name} has a coordinate that is not a number.")
    notes = []
    keep = r["model"] == r["model"][0]
    if not keep.all():
        notes.append(f"This is the first of {len(_unique(r['model'])[0])} models in the file")
    place = [r["chain"], r["num"], r["icode"], *key]  # whose residue an atom is; not the name: alternates may differ in it
    several = np.flatnonzero(keep & ~np.isin(r["alt"], [b".", b"?", b""]))
    first = {}  # one position each: a residue's first alternate, beside its atoms without one
    for i, at, alt in zip(several.tolist(), zip(*(c[several].tolist() for c in place)), r["alt"][several].tolist()):
        if first.setdefault(at, alt) != alt:
            keep[i] = False
    if first:
        notes.append("Where a residue has several positions only its first is shown")
    k = slice(None) if keep.all() else np.flatnonzero(keep)
    new = np.zeros(int(keep.sum()), bool)
    new[0] = True
    for c in place:
        c = c[k]
        new[1:] |= c[1:] != c[:-1]
    res, head = np.cumsum(new) - 1, np.flatnonzero(new)
    of = head if isinstance(k, slice) else k[head]  # the first row of each residue
    names = _each(r["name"][k], lambda x: x.decode("utf-8", "replace").replace("*", "'"))  # C1* is C1' in files from before 2007
    b = Bio(names, res, *(_each(r[c][of]) for c in ("resname", "chain", "num")), None, None, notes=notes)
    xyz = r["xyz"][k]
    at = Atoms(b, xyz)
    b.kind = _kinds(b, at, r["het"][of], None if r["polymer"] is None else r["polymer"][of])
    b.ss = np.where(b.kind == "n", "N", "C")
    _mark_ranges(b, *(c[of] for c in key), ranges)
    if (b.kind == "p").any() and not np.isin(b.ss, ("H", "E")).any():
        b.ss_from = "computed"
        b.ss[:] = np.where(b.kind == "p", assign_ss(b, at), b.ss)
        notes.append("The file names no helices or strands: they were found from the hydrogen bonds")
    names, at = r["el"]
    z = np.array([_element(x.decode("utf-8", "replace")) for x in list(names)], int)[at[k]]
    return Structure(z, xyz * ANGSTROM, None, path, bio=b)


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
    P = has("P")
    if polymer is None:  # a PDB file: its ATOM lines, and modified residues (HETATM) bonded into the chain
        near = lambda x, y, d: _dist(at(x)[:-1], at(y)[1:]) < d  # nan: False
        link = near("C", "N", 2.0) | near("O3'", "P", 2.2) if at.n > 1 else np.zeros(0, bool)
        polymer = ~het | np.r_[link, False] | np.r_[False, link]
        P &= has("C4'") | (np.bincount(b.res) == 1)  # not a lipid, which an MD program writes as ATOM too
    water = np.isin(b.resname, list(WATER))
    alone = (has("CA") & (b.resname != "CA") | P) & polymer & ~p & ~n  # a trace of few atoms per residue: drawn as a coil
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
        s = np.flatnonzero(turn[1:] & turn[:-1]) + 1
        for j in range(k):
            out[s + j] = "H"
    i, j = pr[np.abs(pr[:, 0] - pr[:, 1]) > 2].T if len(pr) else np.zeros((2, 0), int)
    bridge = (hb(i - 1, j) & hb(j, i + 1) | hb(j - 1, i) & hb(i, j + 1) | hb(i, j) & hb(j, i) | hb(i - 1, j + 1) & hb(j - 1, i + 1))
    e = np.zeros(n + 2, bool)
    e[np.r_[i[bridge], j[bridge]] + 1] = True
    e[1:-1] |= e[:-2] & e[2:]  # one residue between two that bridge
    e = e[1:-1] & (e[:-2] | e[2:])
    out[e & (out == "C")] = "E"
    return out


# ---- cartoon -------------------------------------------------------------------------------------------------------
DETAIL = ((40_000, 8, 4), (400_000, 4, 2), (np.inf, 2, 2))  # up to so many residues: rings of points per residue, points per side
WIDTH = {"C": 0.25, "H": 1.25, "E": 1.05, "N": 1.05}  # half the ribbon's width, Å
THICK = {"C": 0.25, "H": 0.2, "E": 0.2, "N": 0.2}
ROUND = 1.89  # an alpha helix's slope around its axis over Catmull-Rom's: halfway between two residues it is as wide as at them
ARROW = 1.75  # half the width of an arrow's base, Å


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _profile(side):
    """The cross-section's points, `side` per side so that the edges stay sharp: on the unit square, its normals, on the
    unit circle."""
    s = np.linspace(-1, 1, side)
    sq, nq = [], []
    for k in range(4):
        c, d = np.array([(1, 0), (0, 1), (-1, 0), (0, -1)][k], float), np.array([(0, 1), (-1, 0), (0, -1), (1, 0)][k], float)
        sq.append(c + s[:, None] * d)
        nq.append(np.tile(c, (side, 1)))
    ang = np.concatenate([np.pi / 2 * k + np.pi / 4 * s for k in range(4)])
    return np.concatenate(sq), np.concatenate(nq), np.column_stack([np.cos(ang), np.sin(ang)])


def _ribbon(P, W, ss, across, steps, profile):
    """(points, normals, triangles, residue of each point) of the ribbon through P with the width along W, for residues
    whose shape ss says; steps, profile: DETAIL. across: W may point either way and is turned to follow its neighbour (a protein's C=O)."""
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
    u = np.linspace(0, n - 1, (n - 1) * steps + 1)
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
    wide, thick, flat = (np.select([ss == c for c in "HEN"], [m[c] for c in "HEN"], m["C"])
                         for m in (WIDTH, THICK, dict(C=0.0, H=1.0, E=1.0, N=1.0)))
    wide[tip], thick[tip], flat[tip] = WIDTH["C"], THICK["C"], 0.0  # after its arrow a strand goes on as a coil
    f = np.clip(2 * t[:, 0] - 0.5, 0, 1)
    f = f * f * (3 - 2 * f)
    A, B, Q = (v[i] * (1 - f) + v[i + 1] * f for v in (wide, thick, flat))
    for e in np.flatnonzero(tip):
        m = (u > e - 1 + 5e-7) & (u <= e)
        A[m] = ARROW + (WIDTH["C"] - ARROW) * (u[m] - (e - 1))
        B[m], Q[m] = THICK["E"], 1.0
    q = Q[:, None, None]
    square, square_n, circle = profile
    form = (square * q + circle * (1 - q)) * np.stack([A, B], -1)[:, None]
    fn = _unit((square_n * q + circle * (1 - q)) / np.stack([A, B], -1)[:, None])
    frame = np.stack([w, nrm], 1)
    pts, nor = X[:, None] + form @ frame, fn @ frame
    m, c = len(u), len(square)
    side = c // 4
    k = np.concatenate([np.arange(side - 1) + side * s for s in range(4)])
    q0 = (np.arange(m - 1)[:, None] * c + k).ravel()
    tri = np.concatenate([np.column_stack([q0, q0 + 1, q0 + c + 1]), np.column_stack([q0, q0 + c + 1, q0 + c])])
    caps, cn, ct = [], [], []
    for e, s in ((0, -1), (m - 1, 1)):  # the two ends closed
        o = c * m + len(caps) * c
        caps.append(pts[e])
        cn.append(np.tile(s * T[e], (c, 1)))
        fan = np.column_stack([np.full(c - 2, o), o + np.arange(1, c - 1), o + np.arange(2, c)])
        ct.append(fan if s > 0 else fan[:, ::-1])
    return (np.concatenate([pts.reshape(-1, 3), *caps]), np.concatenate([nor.reshape(-1, 3), *cn]), np.concatenate([tri, *ct]),
            np.concatenate([np.repeat(r, c), np.full(c, r[0]), np.full(c, r[-1])]))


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
    for strands, tubes for the rest; a ribbon along a nucleic acid with a plate per base. None without a chain. Made once:
    a structure's reader calls this on its thread, so that the window need not wait for it."""
    if s.bio.ribbons is None:
        s.bio.ribbons = _cartoon(s) or ()
    return s.bio.ribbons or None


def _cartoon(s):
    b, at = s.bio, Atoms(s.bio, np.asarray(s.xyz, float) / ANGSTROM)
    segs, trace = pieces(b, at)
    side = at("O", "OXT") - at("C")
    c1 = at("C1'")
    out = []
    steps, points = next(d[1:] for d in DETAIL if sum(len(i) for _, i in segs) <= d[0])
    profile = _profile(points)
    for kind, i in segs:
        P = trace[i]
        T = np.gradient(P, axis=0)
        W = side[i] if kind == "p" else np.cross(c1[i] - P, T)
        bad = ~np.isfinite(W).all(1)
        W = np.where(bad[:, None], np.cross(T, [0.3, 0.5, 0.8]), W)  # an atom is missing: any direction across
        *mesh, r = _ribbon(P, _unit(W), b.ss[i] if not bad.all() else np.full(len(i), "C"), kind == "p", steps, profile)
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
    return (np.concatenate([(o[0] * ANGSTROM).astype(np.float32) for o in out]), np.concatenate([o[1].astype(np.float32) for o in out]),
            np.concatenate([(o[2] + k).astype(np.int32) for o, k in zip(out, off)]), np.concatenate([o[3].astype(np.int32) for o in out]))


def chain_colours(b):
    """{chain: "#rrggbb"}, the longest chain first (chains of one length as in the file); past the list the same colours
    again, each time darker."""
    out = {}
    names, first, size = np.unique(b.chain[np.isin(b.kind, ("p", "n"))], return_index=True, return_counts=True)
    for c in names[np.lexsort((first, -size))].tolist():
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
        names, at, col = *np.unique(b.ss, return_inverse=True), SS_COLOURS
    else:
        names, at, col = *np.unique(b.chain, return_inverse=True), chain_colours(b)
    return np.array([rgb(col.get(c, "#a9b4bf")) for c in names.tolist()], np.uint8)[at]
