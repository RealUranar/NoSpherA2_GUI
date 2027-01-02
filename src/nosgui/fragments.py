"""The fragment library of the molecule builder: the pieces that come with the program (fragments.json, made by
tools/make_fragments.py, and the small groups of build.py) and the user's own, one file each in the app's data folder, so
an update of the program leaves them alone. No Qt."""
import json, os, re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from nosgui import build as B
from nosgui.cube import ANGSTROM
from nosgui.structure import BY_Z, ELEMENTS

OWN = "My fragments"
GROUPS = ("Rings", "Groups", "Protecting groups", "Ligands", "Amino acids", "Solvents", OWN)  # the order of the list
MAX_BYTES = 1 << 20  # a fragment is a few kilobytes


def to_dict(f):
    m = f.mol
    return {"name": f.name, "group": f.group, "binds": f.binds + 1,
            "atoms": " ".join(f"{BY_Z[z][0]} {' '.join(f'{v / ANGSTROM:.3f}' for v in p)}" for z, p in zip(m.z, m.xyz)),
            "bonds": B.bonds_text(m), "charges": {str(i + 1): q for i, q in enumerate(m.charges) if q}}


def from_dict(d, path=None):
    """The Fragment; ValueError for anything that is none."""
    try:
        a = np.array(d["atoms"].split()).reshape(-1, 4)
        x = a[:, 1:].astype(float) * ANGSTROM
        bonds = [(int(i) - 1, int(j) - 1, float(o)) for i, j, o in re.findall(r"(\d+)-(\d+):([\d.]+)", d["bonds"])]
        q = {int(k) - 1: int(v) for k, v in d.get("charges", {}).items()}
        n, binds, name = len(a), int(d["binds"]) - 1, str(d["name"]).strip()
        pairs = {tuple(sorted(b[:2])) for b in bonds}
        if not (n and name and 0 <= binds < n and np.isfinite(x).all() and len(pairs) == len(bonds)
                and all(0 <= i < j < n for i, j in pairs) and all(o in (1, 1.5, 2, 3) for *_, o in bonds) and all(0 <= k < n for k in q)):
            raise ValueError("numbers out of range")
        mol = B.make([ELEMENTS[s][0] for s in a[:, 0]], x, [(i, j, int(o) if o != 1.5 else o) for i, j, o in bonds], [q.get(i, 0) for i in range(n)])
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as e:
        raise ValueError(f"not a fragment: {e}") from None
    return B.Fragment(name, mol, binds, OWN if path else str(d.get("group", "")), path)


@lru_cache(None)
def built_in():
    made = [from_dict(d) for d in json.loads(Path(__file__).with_name("fragments.json").read_text(encoding="utf-8"))]
    return tuple(sorted([*(B.group(n) for n in B.GROUPS), *made], key=lambda f: GROUPS.index(f.group)))


def flat(mol):
    """The molecule about its centre, its broad side to the viewer and its long side across."""
    x = np.array(mol.xyz)
    x = x - x.mean(0)
    v = np.linalg.svd(x, full_matrices=True)[2] if len(x) else np.eye(3)
    v[2] *= np.sign(np.linalg.det(v))  # turned, never mirrored
    return B.make(mol.z, x @ v.T, mol.bonds, mol.charges)


def own(folder):
    """(the user's fragments by name, the names of files that could not be read)."""
    out, bad = [], []
    for p in sorted(Path(folder).glob("*.json")) if folder else ():
        try:
            if p.stat().st_size > MAX_BYTES:
                raise ValueError("too large")
            out.append(from_dict(json.loads(p.read_text(encoding="utf-8")), p))
        except (OSError, ValueError, RecursionError):
            bad.append(p.name)
    return sorted(out, key=lambda f: f.name.lower()), bad


def save(folder, f):
    """Writes one of the user's fragments, into its file or a new one; gives it back with its path. OSError as it comes."""
    if (path := f.path) is None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9]+", "_", f.name).strip("_")[:40] or "fragment"
        path, n = folder / f"my_{stem}.json", 1
        while path.exists():  # another fragment: never written over
            n += 1
            path = folder / f"my_{stem}_{n}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(to_dict(f), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)  # a full disk leaves the old file whole
    return replace(f, group=OWN, path=path)


def matches(f, text):
    """Whether the search text (every word of it) is in the name, the heading or the formula."""
    hay = f"{f.name} {f.group} {f.mol.formula}".lower().translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789"))
    return all(w in hay for w in text.lower().split())
