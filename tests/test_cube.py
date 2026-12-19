import os
import struct
from pathlib import Path

import numpy as np
import pytest

from nosgui.cube import ANGSTROM, read_cube, to_grid

REPO = Path(os.environ.get("NOS_REPO", Path(__file__).resolve().parents[1] / ".nosphera2"))
T = REPO / "tests"
RHO = T / "epoxide_gbw/epoxide_rho.cube"
MO = T / "epoxide_gbw/epoxide_MO_5.cube"
SUC = T / "sucrose_fchk_SF/olex2/Wfn_job/sucrose_rho.cube"
NCI = T / "intermolecular_nci/unit_surrounding_rdg.cube"

needs_repo = pytest.mark.skipif(not T.is_dir(), reason=f"NoSpherA2 repo not found at {REPO}")


def independent(path):
    """Shape, atom count and flat values, parsed line by line without cube.py."""
    lines = Path(path).read_text().splitlines()
    na = int(lines[2].split()[0])
    shape = tuple(int(lines[3 + i].split()[0]) for i in range(3))
    return shape, na, np.array([float(x) for l in lines[6 + na :] for x in l.split()])


# these are test outputs NoSpherA2's ctest regenerates, so the expected shape comes from each file's header
@needs_repo
@pytest.mark.parametrize("path, na", [(RHO, 7), (MO, 7), (SUC, 45), (NCI, 165)])
def test_real_cubes(path, na):
    c = read_cube(path)
    shape, na_file, flat = independent(path)
    assert na_file == na and c.values.shape == shape and len(c.atoms_z) == na and c.atoms_xyz.shape == (na, 3)
    nx, ny, nz = shape
    assert flat.size == nx * ny * nz
    assert c.values[0, 0, 0] == flat[0]
    assert c.values[-1, -1, -1] == flat[-1]
    assert c.values[1, 2, 3] == flat[(1 * ny + 2) * nz + 3]


@needs_repo
def test_signed_and_nonorthogonal():
    assert read_cube(MO).values.min() < 0
    a = read_cube(SUC).axes
    assert np.count_nonzero(a - np.diag(np.diag(a))) > 0
    assert np.isclose(a[0, 2], -0.576522)


@needs_repo
@pytest.mark.parametrize("path", [MO, SUC])
def test_grid_ordering(path):
    c = read_cube(path)
    g = to_grid(c)
    nx, ny, nz = c.values.shape
    for i, j, k in [(0, 0, 0), (1, 2, 3), (nx - 1, 0, nz - 1), (nx - 1, ny - 1, nz - 1), (2, ny - 1, 1)]:
        f = i + nx * (j + ny * k)  # VTK: x fastest
        assert g.point_data["values"][f] == c.values[i, j, k]
        np.testing.assert_allclose(g.points[f], c.origin + i * c.axes[0] + j * c.axes[1] + k * c.axes[2])


def write_text(path, na, n, vals, nmo_line=""):
    head = ["c1", "", f"{na} 0.5 1.0 1.5"] + [f"{ni} " + " ".join(str(x) for x in v) for ni, v in zip(n, np.eye(3) * 0.4)]
    atoms = [f"1 1.0 {i} 0.0 0.0" for i in range(abs(na))]
    body = [" ".join(f"{v:13.5E}" for v in vals[i : i + 6]) for i in range(0, len(vals), 6)]
    Path(path).write_text("\n".join(head + atoms + ([nmo_line] if nmo_line else []) + body) + "\n")


def test_negative_na_and_angstrom(tmp_path):
    vals = np.arange(24, dtype=float) - 5
    write_text(tmp_path / "a.cube", -2, [-2, 3, 4], vals, "1 5")
    c = read_cube(tmp_path / "a.cube")
    assert c.values.shape == (2, 3, 4) and len(c.atoms_z) == 2
    np.testing.assert_allclose(c.values.ravel(), vals)
    np.testing.assert_allclose(c.axes[0], [0.4 * ANGSTROM, 0, 0])
    np.testing.assert_allclose(c.axes[1], [0, 0.4, 0])  # positive n stays bohr
    np.testing.assert_allclose(c.origin, [0.5, 1.0, 1.5])


def test_wrong_count_raises(tmp_path):
    write_text(tmp_path / "b.cube", 1, [2, 2, 2], np.zeros(7))
    with pytest.raises(ValueError, match="7 values"):
        read_cube(tmp_path / "b.cube")


def test_cubeb_roundtrip(tmp_path):
    # written by hand following the layout comment in Src/core/cube.cpp, not by NoSpherA2 itself
    n, org = (2, 3, 4), (0.1, 0.2, 0.3)
    vec = np.array([[1.0, 0, 0.5], [0, 2.0, 0], [0, 0, 3.0]])
    vals = np.random.default_rng(0).normal(size=n)
    comments = [b"hello", b""]
    atoms = [(8, (1.0, 2.0, 3.0)), (1, (4.0, 5.0, 6.0))]
    mid = b"".join(struct.pack("<I", len(s)) + s for s in comments)
    mid += b"".join(struct.pack("<i3d", z, *xyz) for z, xyz in atoms)
    hbytes = 8 + 4 + 4 + 4 + 12 + 24 + 72 + len(mid)
    b = b"NSA2CUBE" + struct.pack("<IIi3i3d9d", 1, hbytes, len(atoms), *n, *org, *vec.ravel()) + mid + vals.astype("<f8").tobytes()
    (tmp_path / "t.cubeb").write_bytes(b)
    c = read_cube(tmp_path / "t.cubeb")
    np.testing.assert_array_equal(c.values, vals)
    np.testing.assert_array_equal(c.axes, vec)
    np.testing.assert_array_equal(c.origin, org)
    assert c.comment == "hello" and list(c.atoms_z) == [8, 1]
    np.testing.assert_array_equal(c.atoms_xyz, [[1, 2, 3], [4, 5, 6]])


@needs_repo
def test_viewer_smoke():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import pyvista

    pyvista.OFF_SCREEN = True
    from PySide6 import QtWidgets

    from nosgui.viewer import CubeViewer

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    try:
        v = CubeViewer()
    except Exception as e:  # no GL context for QtInteractor
        pytest.skip(f"QtInteractor cannot run offscreen here: {e!r}")
    v.load(MO)
    assert v.pm.isChecked()  # signed data
    v.pm.setChecked(False)
    v.pm.setChecked(True)
    v.slice.setChecked(True)
    v.axis.setCurrentIndex(2)
    v.iso.setValue(v.iso.maximum())  # iso = 10, outside the range: empty contour
    v.opacity.setValue(30)
    v.slice.setChecked(False)
    v.close()
    del app
