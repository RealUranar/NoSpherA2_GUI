import io, os, struct, warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ANGSTROM = 1.8897261246  # bohr per Angstrom
PIECE = 1 << 21  # bytes of a text file parsed at a time, on as many threads as there are (numpy lets them run at once)
SPACE = np.zeros(256, bool)
SPACE[[9, 10, 11, 12, 13, 32]] = True
TENS = 10.0 ** np.arange(23)  # exact as doubles, so that a number of up to 15 digits times or over one is rounded once


class Bad(ValueError):
    """What is wrong with a cube, in words of ours."""


@dataclass
class Cube:
    comment: str
    origin: np.ndarray  # (3,) bohr
    axes: np.ndarray  # (3,3) rows = step vectors, bohr
    values: np.ndarray  # (nx,ny,nz), z fastest in the file
    atoms_z: np.ndarray  # (na,)
    atoms_xyz: np.ndarray  # (na,3) bohr


def pieces(b, i=0, j=None, end=b"\n"):
    """Bytes i to j of b as arrays of about PIECE bytes, each up to and with an `end`."""
    j, cuts = len(b) if j is None else j, [i]
    while cuts[-1] < j:
        k = b.find(end, min(cuts[-1] + PIECE, j), j)
        cuts.append(k + 1 if k >= 0 else j)
    return [np.frombuffer(b, np.uint8, e - s, s) for s, e in zip(cuts, cuts[1:])]


def threads():
    return ThreadPoolExecutor(min(8, os.cpu_count() or 1))


def _values(a):
    """The numbers in the text a (uint8). All alike as in 1.23456E-05, as programs write cubes, they are put together here,
    to the same bit as numpy's parser does, which takes whatever else there is."""
    e = np.flatnonzero((a | 32) == 101)  # E, e
    if len(e) and e[0] > 2 and e[-1] < len(a) - 3 and SPACE[a[-1]]:
        start = bytes(a[max(e[0] - 17, 0) : e[0]])
        dot = len(start) - start.rfind(b".")  # how far before the E the point is, in all of them
        first = e - dot - 1  # the digit before the point
        plain = 2 <= dot <= 14 and first[0] >= 0 and (a[e - dot] == 46).all()
        if plain:
            text = ~SPACE[a]
            sign = first - 1
            signed = (sign >= 0) & text[sign]
            begins = np.flatnonzero(text & np.r_[True, ~text[:-1]])
            minus, down = signed & (a[sign] == 45), a[e + 1] == 45
            plain = (len(begins) == len(e) and np.array_equal(begins, first - signed) and (minus | ~signed).all() and
                     (down | (a[e + 1] == 43)).all() and (e[-1] + 4 == len(a) or SPACE[a[np.minimum(e + 4, len(a) - 1)]].all()))
        if plain:
            v, worst = np.zeros(len(e), np.int64), 0
            for at in (first, *(e - k for k in range(dot - 1, 0, -1))):
                d = a[at] - np.uint8(48)  # below "0": wraps to a large one
                worst = max(worst, d.max())
                v = v * 10 + d
            x, y = a[e + 2] - np.uint8(48), a[e + 3] - np.uint8(48)
            if max(worst, x.max(), y.max()) <= 9:
                p = 10 * x.astype(np.int64) + y
                p = np.where(down, -p, p) - (dot - 1)
                t, odd = TENS[np.minimum(np.abs(p), 22)], (np.abs(p) > 22) & (v != 0)
                out = np.where(p < 0, v / t, v * t)
                if odd.any():
                    w = dot + 5
                    out[odd] = a[first[odd][:, None] + np.arange(w)].view(f"S{w}")[:, 0].astype(float)
                return np.where(minus, -out, out)
    with warnings.catch_warnings():  # a non-number ends the parse; the count of values then says so
        warnings.simplefilter("ignore", DeprecationWarning)
        text = a.tobytes()
        return np.fromstring(text, sep=" ") if text.strip() else np.zeros(0)


def _read_text(path: Path) -> Cube:
    """The header line by line, the values straight into their array: no Python object per value, memory is the file's
    bytes plus the array."""
    data = Path(path).read_bytes()  # at once: Windows refuses a rerun to replace a file open here
    with io.BytesIO(data) as f:
        head = [f.readline().decode(errors="replace") for _ in range(6)]
        na, *org = head[2].split()[:4]
        na, org = int(na), np.array(org, dtype=float)
        n, axes = [], []
        for line in head[3:6]:
            t = line.split()
            n.append(int(t[0]))
            axes.append([float(x) for x in t[1:4]])
        axes = np.array(axes).reshape(3, 3)
        for i, ni in enumerate(n):  # negative n: that axis is given in Angstrom
            if ni < 0:
                axes[i] *= ANGSTROM
        n = [abs(i) for i in n]
        atoms = np.array([f.readline().split()[:5] for _ in range(abs(na))], dtype=float).reshape(-1, 5)
        nmo = int(f.readline().split()[0]) if na < 0 else 1  # "nMO idx..." line; interleaved MOs: keep the first
        count = n[0] * n[1] * n[2] * nmo
        at = f.tell()
        if count > len(data):  # a garbled header: not a question of memory
            raise Bad(f"it is too short for {n[0]}*{n[1]}*{n[2]}*{nmo} values")
        vals, got = np.empty(count), 0
        end = b" " if b" " in data[at:at + 1000].strip() else b"\n"  # several values on a line, or one
        with threads() as pool:
            for v in pool.map(_values, pieces(data, at, end=end)):
                vals[got:got + len(v)] = v[:max(count - got, 0)]
                got += len(v)
    if got != count:
        raise Bad(f"{got} values, expected {n[0]}*{n[1]}*{n[2]}*{nmo}")
    vals = vals.reshape(*n, nmo)[..., 0]
    return Cube(head[0].strip(), org, axes, vals, atoms[:, 0].astype(int), atoms[:, 2:5])


def _read_binary(path: Path) -> Cube:  # layout: Src/core/cube.cpp write_binary
    b = path.read_bytes()
    if b[:8] != b"NSA2CUBE":
        raise Bad("not a .cubeb file")
    version, hbytes, na, *n = struct.unpack_from("<IIiiii", b, 8)
    if version != 1:
        raise Bad(f".cubeb version {version}, only 1 is supported")
    f = np.frombuffer(b, "<f8", 12, 32)
    pos = 32 + 96
    comments = []
    for _ in range(2):
        (ln,) = struct.unpack_from("<I", b, pos)
        comments.append(b[pos + 4 : pos + 4 + ln].decode())
        pos += 4 + ln
    rec = np.dtype([("z", "<i4"), ("xyz", "<f8", 3)])  # packed, 28 bytes
    at = np.frombuffer(b, rec, na, pos)
    vals = np.frombuffer(b, "<f8", offset=hbytes)
    if vals.size != n[0] * n[1] * n[2]:
        raise Bad(f"{vals.size} values, expected {n[0]}*{n[1]}*{n[2]}")
    return Cube(comments[0], f[:3].copy(), f[3:].reshape(3, 3).copy(), vals.reshape(n).copy(), at["z"].copy(), at["xyz"].copy())


def read_cube(path) -> Cube:
    """ValueError with a plain message for a file that is not a complete cube."""
    path = Path(path)
    try:
        return _read_binary(path) if path.suffix == ".cubeb" else _read_text(path)
    except MemoryError:  # the file's bytes and a double per value (about 13 bytes of text each) at the same time
        need = path.stat().st_size * (2 if path.suffix == ".cubeb" else 1.7) / 2**30
        raise ValueError(f"{path.name} needs about {need:.0f} GB of free memory to be read, more than this computer has left. Close other "
                         "programs, or calculate the cube on a coarser grid.") from None
    except Bad as e:
        raise ValueError(f"{path.name} is not a complete cube file: {e}") from None
    except (ValueError, IndexError, struct.error, TypeError):
        raise ValueError(f"{path.name} is not a complete cube file: its header is empty, cut short or garbled") from None
