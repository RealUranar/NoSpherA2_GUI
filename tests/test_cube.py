import struct
from pathlib import Path

import numpy as np
import pytest

from nosgui.cube import ANGSTROM, read_cube
from nosgui.viewer import make_grid


def independent(path):
    """Shape, atom count and flat values, parsed line by line without cube.py."""
    lines = Path(path).read_text().splitlines()
    na = int(lines[2].split()[0])
    shape = tuple(int(lines[3 + i].split()[0]) for i in range(3))
    return shape, na, np.array([float(x) for l in lines[6 + na :] for x in l.split()])


# made by conftest.cubes (sucrose_diff is tracked), so the expected shape comes from each file's header
@pytest.mark.parametrize("key, na", [("rho", 7), ("mo", 7), ("suc", 55), ("nci", 165)])
def test_real_cubes(cubes, key, na):
    path = cubes[key]
    c = read_cube(path)
    shape, na_file, flat = independent(path)
    assert na_file == na and c.values.shape == shape and len(c.atoms_z) == na and c.atoms_xyz.shape == (na, 3)
    nx, ny, nz = shape
    assert flat.size == nx * ny * nz
    assert c.values[0, 0, 0] == flat[0]
    assert c.values[-1, -1, -1] == flat[-1]
    assert c.values[1, 2, 3] == flat[(1 * ny + 2) * nz + 3]


def test_signed_and_nonorthogonal(cubes):
    assert read_cube(cubes["mo"]).values.min() < 0
    a = read_cube(cubes["suc"]).axes
    assert np.count_nonzero(a - np.diag(np.diag(a))) > 0
    assert np.isclose(a[0, 2], -0.0598984)


@pytest.mark.parametrize("key", ["mo", "suc"])
def test_grid_ordering(cubes, key):
    c = read_cube(cubes[key])
    g = make_grid(c.values, c.origin, c.axes)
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



def test_text_cube_is_read_in_bounded_memory(tmp_path, monkeypatch):
    import tracemalloc
    import nosgui.cube
    monkeypatch.setattr(nosgui.cube, "PIECE", 1 << 14)  # many pieces: numbers cut at a boundary would show
    n = (50, 60, 70)
    vals = np.random.default_rng(2).normal(size=np.prod(n)) * 1e-3
    write_text(tmp_path / "big.cube", 1, n, vals)
    tracemalloc.start()
    c = read_cube(tmp_path / "big.cube")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    np.testing.assert_allclose(c.values.ravel(), vals, rtol=1e-5)
    # the file's bytes (read at once: a rerun must be able to replace it, Windows refuses while it is open), the array
    # and the pieces at work on the threads; an earlier reader held ~100 bytes per value
    assert peak < (tmp_path / "big.cube").stat().st_size + 2.5 * c.values.nbytes


def test_values_are_those_of_numpys_parser_to_the_last_bit():
    from nosgui.cube import _values
    rng = np.random.default_rng(0)
    x = rng.normal(size=3000) * 10.0 ** rng.integers(-60, 40, 3000)
    x[::7] = 0
    texts = [sep.join(f % v for v in x) + "\n" for f, sep in (("%.5E", " "), ("% .5e", "\r\n"), ("  %.12E", "\n"), ("%g", " "), ("%.3f", " "))]
    texts += ["1.0E+01 12.0E+01\n", "1.0E+01 +2.0E+01\n", "1.0E+01 2.0E+01", "1.0E+100 1.0E+01\n", "-1.0E-05 .5E+01\n", "1.0E+01 2.0\n", "3 4\n", "\n", ""]
    for t in texts:
        want = np.array(t.split(), float)
        assert _values(np.frombuffer(t.encode(), np.uint8)).tobytes() == want.tobytes(), t[:40]
    for t in ("1.0E+01 x\n", "1.0E+0: 1.0E+01\n", "1.0E+01-2.0E+01\n"):  # no numbers: numpy says so
        with pytest.raises(ValueError):
            _values(np.frombuffer(t.encode(), np.uint8))


def test_text_cube_file_is_closed_while_its_values_are_parsed(tmp_path, monkeypatch):
    import nosgui.cube
    write_text(tmp_path / "a.cube", 1, (4, 4, 4), np.arange(64.0))
    parse, moved = nosgui.cube._values, []

    def values(a):  # a rerun replacing the file mid-parse
        if not moved:
            (tmp_path / "a.cube").replace(tmp_path / "b.cube")
            moved.append(1)
        return parse(a)
    monkeypatch.setattr(nosgui.cube, "_values", values)
    np.testing.assert_allclose(read_cube(tmp_path / "a.cube").values.ravel(), np.arange(64.0))
    assert moved


def test_cube_without_atoms_and_malformed_cubes_say_what_is_wrong(tmp_path):
    write_text(tmp_path / "z.cube", 0, [2, 2, 2], np.arange(8.0))
    c = read_cube(tmp_path / "z.cube")
    assert c.atoms_z.shape == (0,) and c.atoms_xyz.shape == (0, 3) and c.values.shape == (2, 2, 2)
    for text in ("", "only\ntwo lines\n", "a\nb\n1 0 0 0\n2 0.4 0 0\n2 0 x 0\n"):
        (tmp_path / "bad.cube").write_text(text)
        with pytest.raises(ValueError, match="bad.cube is not a complete cube file"):
            read_cube(tmp_path / "bad.cube")
    (tmp_path / "bad.cubeb").write_bytes(b"NSA2CUBE\x01\x00")
    with pytest.raises(ValueError, match="bad.cubeb is not a complete cube file"):
        read_cube(tmp_path / "bad.cubeb")
