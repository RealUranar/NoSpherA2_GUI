import time
from pathlib import Path

import numpy as np
import pytest

import nosgui.structure as S
from nosgui.cube import ANGSTROM
from nosgui.structure import ELEMENTS, Structure, bonds, cell_matrix, load_structure, read_structure
from test_worker import REPO, DLL

T = REPO / "tests"
needs_repo = pytest.mark.skipif(not T.is_dir(), reason=f"NoSpherA2 repo not found at {REPO}")
needs_dll = pytest.mark.skipif(not (T.is_dir() and DLL.exists()), reason=f"no repo or no DLL at {DLL}")
EPOXIDE = ["O", "C", "H", "H", "C", "H", "H"]


def line(path, start):
    return next(l for l in path.read_text().splitlines() if l.startswith(start)).split()


def test_periodic_table():
    assert len(ELEMENTS) == 103 and ELEMENTS["Lr"][0] == 103
    assert ELEMENTS["C"] == (6, "#909090", 0.76) and ELEMENTS["Fe"][0] == 26 and ELEMENTS["U"][0] == 92
    assert sorted(z for z, _, _ in ELEMENTS.values()) == list(range(1, 104))


@needs_repo
def test_xyz():
    p = T / "SALTED/test_cysteine.xyz"
    s = read_structure(p)
    rows = p.read_text().splitlines()
    assert len(s.z) == int(rows[0]) == 14 and s.symbols[:3] == ["S", "O", "O"] and s.cell is None
    assert np.allclose(s.xyz[2], np.array(rows[4].split()[1:4], float) * ANGSTROM)


@needs_repo
def test_molden_au():
    p = T / "molden_file/epoxide.molden"
    s = read_structure(p)
    assert s.symbols == EPOXIDE
    assert np.allclose(s.xyz[4], np.array(line(p, "C      5")[3:6], float))


@needs_repo
def test_fchk():
    p = T / "sucrose_fchk_SF/sucrose.fchk"
    s = read_structure(p)
    assert len(s.z) == 45 and s.symbols[:6] == ["O", "O", "O", "O", "H", "O"]
    first = [float(v) for v in p.read_text().split("Current cartesian coordinates")[1].splitlines()[1].split()[:3]]
    assert np.allclose(s.xyz[0], first)


@needs_repo
def test_wfn_matches_its_cif():
    w = read_structure(T / "cytidine_tonto/cyt.wfn")
    c = read_structure(T / "cytidine_tonto/cyt.cif")
    assert len(w.z) == 30 and w.labels[:5] == ["O1", "O2", "H3", "O4", "N5"]
    assert np.allclose(w.xyz[0], [2.80503294, -12.05929207, -5.85443715])  # CENTRE 1, fields run together in the file
    assert np.array_equal(w.z, c.z) and np.abs(w.xyz - c.xyz).max() < 1e-3


@needs_repo
def test_wfx_and_molden_agree():
    x = read_structure(T / "eqc_ch3f_wfx/parent.wfx")
    m = read_structure(T / "eqc_ch3f_pbe0/parent.molden")
    assert x.symbols == m.symbols == ["C", "F", "H", "H", "H"]
    assert np.allclose(x.xyz[1], [0, 0, 2.61349124321309])
    assert np.abs(x.xyz - m.xyz).max() < 1e-3


@needs_repo
def test_cif_asymmetric_unit():
    p = T / "epoxide_gbw/epoxide.cif"
    s = read_structure(p)
    assert s.symbols == EPOXIDE and s.labels == ["O1", "C2", "H3", "H4", "C5", "H6", "H7"]
    a, b, c, beta = 4.633, 8.400, 6.577, np.radians(100.37)  # monoclinic, by hand
    hand = np.array([[a, 0, 0], [0, b, 0], [c * np.cos(beta), 0, c * np.sin(beta)]]) * ANGSTROM
    assert np.allclose(s.cell, hand, atol=1e-6)
    frac = [0.11697, 0.83091, 0.12413]  # O1 0.11697(8) 0.83091(4) 0.12413(5)
    assert np.allclose(s.xyz[0], np.array(frac) @ hand)


@needs_repo
def test_triclinic_cell():
    s = read_structure(T / "P1_test/P1_test.cif")
    a, b, c = np.linalg.norm(s.cell, axis=1) / ANGSTROM
    ang = lambda u, v: np.degrees(np.arccos(u @ v / np.linalg.norm(u) / np.linalg.norm(v)))
    assert np.allclose([a, b, c], [4.8819, 6.4182, 8.9900])
    assert np.allclose([ang(s.cell[1], s.cell[2]), ang(s.cell[0], s.cell[2]), ang(s.cell[0], s.cell[1])],
                       [74.040, 83.655, 80.497])
    assert s.cell[0, 1:] @ [1, 1] == 0 and s.cell[1, 2] == 0
    assert abs(abs(np.linalg.det(s.cell)) / ANGSTROM**3 - 266.48) < 0.03  # _cell_volume 266.48(3)
    assert np.allclose(cell_matrix(1, 1, 1, 90, 90, 90), np.eye(3))


@needs_repo
def test_cube_atoms():
    s = read_structure(T / "sucrose_fchk_SF/sucrose_diff.cube")
    assert len(s.z) == 55 and s.symbols[:5] == ["O", "O", "O", "O", "H"]


@needs_dll
def test_gbw_matches_molden_and_cif():
    S._GBW.clear()
    g = load_structure(T / "epoxide_gbw/epoxide.gbw", DLL)
    m = read_structure(T / "molden_file/epoxide.molden")
    c = read_structure(T / "epoxide_gbw/epoxide.cif")
    assert g.symbols == EPOXIDE and np.abs(g.xyz - m.xyz).max() < 1e-3
    d = np.abs(g.xyz - c.xyz).max(axis=1)
    heavy = g.z > 1
    # the cif gives H to 4 decimals of a fraction (~1.5e-3 bohr); heavy atoms carry 5
    assert d[heavy].max() < 1e-3 and d[~heavy].max() < 2e-3
    t = time.perf_counter()
    assert load_structure(T / "epoxide_gbw/epoxide.gbw", DLL) is g
    assert time.perf_counter() - t < 0.05


@needs_dll
def test_orca_natural_orbitals_show_their_molecule():
    n = load_structure(T / "ccsd_water/water_mp2.mp2nat", DLL)
    x = read_structure(T / "ccsd_water/water.xyz")
    assert n.symbols == x.symbols and np.abs(n.xyz - x.xyz).max() < 1e-3


@needs_dll
def test_gbw_ch3f_matches_wfx():
    g = load_structure(T / "eqc_ch3f_pbe0/parent.gbw", DLL)
    x = read_structure(T / "eqc_ch3f_wfx/parent.wfx")
    assert np.array_equal(g.z, x.z) and np.abs(g.xyz - x.xyz).max() < 1e-3


@needs_repo
def test_epoxide_bonds():
    b = bonds(read_structure(T / "molden_file/epoxide.molden"))
    assert {tuple(p) for p in b} == {(0, 1), (0, 4), (1, 2), (1, 3), (1, 4), (4, 5), (4, 6)}


@needs_repo
def test_bonds_grid_equals_dense(monkeypatch):
    x = read_structure(T / "SALTED/1EJG.xyz")
    big = Structure(np.tile(x.z, 4), np.concatenate([x.xyz + [i * 30, 0, 0] for i in range(4)]))  # overlapping copies
    assert len(big.z) > S._DENSE
    grid = bonds(big)
    monkeypatch.setattr(S, "_DENSE", 10**6)
    assert len(grid) > 4 * 1400 and np.array_equal(grid, bonds(big))


@pytest.mark.parametrize("enc", ["utf-8", "latin-1"])
def test_cif_with_non_ascii_header_loads_like_the_crystal(enc, tmp_path):
    import nosgui.crystal as X
    p = tmp_path / "authors.cif"
    head = "_publ_contact_author_name 'Łukasz Ábel Íñigo Ýr'\n" if enc == "utf-8" else "_publ_contact_author_name 'Ábel Íñigo'\n"
    p.write_text(head + (REPO / "tests/epoxide_gbw/epoxide.cif").read_text(), encoding=enc)
    s = load_structure(p)
    assert len(s.z) == len(X.read_crystal(p).z) == 7


def test_the_3d_view_and_the_crystal_read_every_cif_alike():
    import nosgui.crystal as X
    for p in sorted((REPO / "tests").rglob("*.cif")):
        try:
            c = X.read_crystal(p)
        except ValueError as e:
            with pytest.raises(ValueError):
                load_structure(p)
            continue
        s = load_structure(p)
        assert s.z.tolist() == c.z.tolist() and np.allclose(s.xyz, X.asymmetric_unit(c)[0].xyz), p
    with pytest.raises(ValueError, match="'z,' is not a symmetry operation"):  # no data_ line, unquoted operations
        load_structure(REPO / "tests/alanine_occ/O.cif")


def test_same_atoms_pairs_by_element_and_place():
    x = np.random.default_rng(0).uniform(0, 60, (3000, 3))
    z = np.arange(3000) % 3 + 6
    order = np.random.default_rng(1).permutation(3000)
    moved = Structure(z[order], x[order] + 0.02)
    assert (order[S.same_atoms(Structure(z, x), moved)] == np.arange(3000)).all()
    a = Structure(np.array([8, 8, 6]), np.array([[0, 0, 0], [5, 0, 0], [9, 0, 0.0]]))
    b = Structure(np.array([7, 8, 8, 6]), np.array([[0, 0, 0], [0, 0.15, 0], [0, 0.1, 0], [9, 0.3, 0]]))
    assert S.same_atoms(a, b).tolist() == [2, -1, -1]


def test_unknown_extension(tmp_path):
    with pytest.raises(ValueError, match="no atoms the viewer can read"):
        load_structure(tmp_path / "notes.txt")
    with pytest.raises(ValueError, match="library"):
        load_structure(tmp_path / "x.gbw")


@pytest.mark.parametrize("name, text", [("a.fchk", "junk\n"), ("a.molden", "[Molden Format]\n[Atoms] AU\nC 1\n"),
                                        ("a.wfx", "<Number of Nuclei>\n3\n"), ("a.xyz", "2\n\nO 0 0\n"),
                                        ("a.xyz", "5\n\nO 0 0 0\nH 0 0 1\n"),  # cut short: not shown with 2 atoms
                                        ("a.xyz", "-1\n\nO 0 0 0\n"), ("a.xyz", "2\n\nO 0 0 0\nH 0 0 nan\n")])
def test_a_garbled_structure_file_is_one_plain_sentence(tmp_path, name, text):
    (tmp_path / name).write_text(text)
    with pytest.raises(ValueError, match=f"^{name} is not a complete {name[2:]} file.$"):
        load_structure(tmp_path / name)


@pytest.mark.parametrize("text, why", [("v 0 0 0\nf 1 2 3\n", "a face names vertex 3 of 1"), ("garbage\n", "it has no vertices")])
def test_a_garbled_obj_is_refused_before_vtk_reads_it(tmp_path, text, why):
    from nosgui.scene_io import read_obj
    (tmp_path / "s.obj").write_text(text)  # VTK's reader crashes the process on the first one
    with pytest.raises(ValueError, match=why):
        read_obj(tmp_path / "s.obj")


def test_an_xyz_with_a_byte_order_mark_or_lines_after_its_atoms_is_read(tmp_path):
    (tmp_path / "w.xyz").write_bytes(b"\xef\xbb\xbf2\ncomment\nO 0 0 0\nH 0 0 0.96\n\nmore\n")  # as PowerShell 5 writes UTF-8
    s = load_structure(tmp_path / "w.xyz")
    assert s.z.tolist() == [8, 1] and np.allclose(s.xyz[1], [0, 0, 0.96 * ANGSTROM])


def test_a_wfn_cut_short_is_refused(tmp_path):
    text = (Path(__file__).parents[1] / "src/nosgui/examples/copper_complex/test.wfn").read_text()
    p = tmp_path / "x.wfn"
    p.write_text(text)
    assert len(read_structure(p).z) == 18
    for n in (300, len(text) // 2):  # after three atoms, and after the last atom
        p.write_text(text[:n])
        with pytest.raises(ValueError, match="x.wfn is not a complete wfn file"):
            read_structure(p)


def test_two_atoms_of_one_place_have_no_bond_of_their_own():
    assert bonds(Structure(np.array([26, 27, 6]), np.array([[0, 0, 0], [0, 0, 0], [3.6, 0, 0]], float))).tolist() == [[0, 2], [1, 2]]
