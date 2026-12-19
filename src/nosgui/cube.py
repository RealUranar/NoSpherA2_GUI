import struct, warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyvista as pv

ANGSTROM = 1.8897261246  # bohr per Angstrom
CHUNK = 1 << 23  # bytes of a text cube's values parsed at a time


@dataclass
class Cube:
    comment: str
    origin: np.ndarray  # (3,) bohr
    axes: np.ndarray  # (3,3) rows = step vectors, bohr
    values: np.ndarray  # (nx,ny,nz), z fastest in the file
    atoms_z: np.ndarray  # (na,)
    atoms_xyz: np.ndarray  # (na,3) bohr


def _read_text(path: Path) -> Cube:
    """The header line by line, the values straight into their array (numpy's own text parser: no Python object per
    value, so memory stays near the array's own size)."""
    with open(path, "rb") as f:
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
        vals, got, rest = np.empty(count), 0, b""
        while True:  # chunks cut after whitespace, so no number is split
            chunk = f.read(CHUNK)
            text = rest + chunk
            cut = max(text.rfind(b" "), text.rfind(b"\n")) + 1 if chunk else len(text)
            text, rest = text[:cut], text[cut:]
            with warnings.catch_warnings():  # a non-number ends the parse; the count below says so
                warnings.simplefilter("ignore", DeprecationWarning)
                v = np.fromstring(text, sep=" ") if text.strip() else np.zeros(0)
            vals[got:got + len(v)] = v[:max(count - got, 0)]
            got += len(v)
            if not chunk:
                break
    if got != count:
        raise ValueError(f"{path}: {got} values, expected {n[0]}*{n[1]}*{n[2]}*{nmo}")
    vals = vals.reshape(*n, nmo)[..., 0]
    return Cube(head[0].strip(), org, axes, vals, atoms[:, 0].astype(int), atoms[:, 2:5])


def _read_binary(path: Path) -> Cube:  # layout: Src/core/cube.cpp write_binary
    b = path.read_bytes()
    if b[:8] != b"NSA2CUBE":
        raise ValueError(f"{path}: not a .cubeb file")
    version, hbytes, na, *n = struct.unpack_from("<IIiiii", b, 8)
    if version != 1:
        raise ValueError(f"{path}: .cubeb version {version}, only 1 is supported")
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
        raise ValueError(f"{path}: {vals.size} values, expected {n[0]}*{n[1]}*{n[2]}")
    return Cube(comments[0], f[:3].copy(), f[3:].reshape(3, 3).copy(), vals.reshape(n).copy(), at["z"].copy(), at["xyz"].copy())


def read_cube(path) -> Cube:
    """ValueError with a plain message for a file that is not a complete cube."""
    path = Path(path)
    try:
        return _read_binary(path) if path.suffix == ".cubeb" else _read_text(path)
    except (IndexError, struct.error, TypeError) as e:  # a header cut short or garbled
        raise ValueError(f"{path.name} is not a complete cube file ({e})") from None
    except ValueError as e:
        raise ValueError(f"{path.name} is not a complete cube file: {e}") from None


def to_grid(c: Cube) -> pv.StructuredGrid:
    nx, ny, nz = c.values.shape
    idx = np.stack(np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij"), -1)
    p = c.origin + idx @ c.axes
    g = pv.StructuredGrid(p[..., 0], p[..., 1], p[..., 2])
    g.point_data["values"] = c.values.ravel(order="F")  # VTK is x-fastest
    return g
