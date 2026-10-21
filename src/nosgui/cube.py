import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyvista as pv

ANGSTROM = 1.8897261246  # bohr per Angstrom


@dataclass
class Cube:
    comment: str
    origin: np.ndarray  # (3,) bohr
    axes: np.ndarray  # (3,3) rows = step vectors, bohr
    values: np.ndarray  # (nx,ny,nz), z fastest in the file
    atoms_z: np.ndarray  # (na,)
    atoms_xyz: np.ndarray  # (na,3) bohr


def _read_text(path: Path) -> Cube:
    lines = path.read_text().split("\n")
    na, *org = lines[2].split()[:4]
    na = int(na)
    n, axes = [], []
    for line in lines[3:6]:
        t = line.split()
        n.append(int(t[0]))
        axes.append([float(x) for x in t[1:4]])
    axes = np.array(axes)
    for i, ni in enumerate(n):  # negative n: that axis is given in Angstrom
        if ni < 0:
            axes[i] *= ANGSTROM
    n = [abs(i) for i in n]
    nat = abs(na)
    atoms = np.array([l.split()[:5] for l in lines[6 : 6 + nat]], dtype=float)
    pos = 6 + nat
    nmo = 1
    if na < 0:  # "nMO idx..." line; interleaved MOs: keep only the first
        nmo = int(lines[pos].split()[0])
        pos += 1
    vals = np.array(" ".join(lines[pos:]).split(), dtype=float)
    if vals.size != n[0] * n[1] * n[2] * nmo:
        raise ValueError(f"{path}: {vals.size} values, expected {n[0]}*{n[1]}*{n[2]}*{nmo}")
    vals = vals.reshape(*n, nmo)[..., 0]
    return Cube(lines[0].strip(), np.array(org, dtype=float), axes, vals, atoms[:, 0].astype(int), atoms[:, 2:5])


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
    path = Path(path)
    return _read_binary(path) if path.suffix == ".cubeb" else _read_text(path)


def to_grid(c: Cube) -> pv.StructuredGrid:
    nx, ny, nz = c.values.shape
    idx = np.stack(np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij"), -1)
    p = c.origin + idx @ c.axes
    g = pv.StructuredGrid(p[..., 0], p[..., 1], p[..., 2])
    g.point_data["values"] = c.values.ravel(order="F")  # VTK is x-fastest
    return g
