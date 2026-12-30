import itertools, math
from pathlib import Path
from collections import Counter

import numpy as np
import pytest

import nosgui.crystal as X
from nosgui.cube import ANGSTROM
from nosgui.structure import read_structure
from test_worker import REPO

T = REPO / "tests"
needs_repo = pytest.mark.skipif(not T.is_dir(), reason=f"NoSpherA2 repo not found at {REPO}")
SUCROSE, CYT, THPP, UF6 = (T / p for p in ("sucrose_fchk_SF/sucrose.cif", "cytidine_tonto/cyt.cif",
                                           "disorder/thpp.cif", "UF6_test/UF6.cif"))


def formula(s, origin=None, mol=None):
    sym = s.symbols if origin is None else [x for x, m in zip(s.symbols, origin.mol) if m == mol]
    return dict(Counter(sym))


def cifs():
    # files with a data_ block (O.cif and Zn.cif have none, and operations with unquoted spaces: refused)
    return [p for p in sorted(T.rglob("*.cif")) if any(n and "_atom_site_fract_x" in b for n, b in X.cif_blocks(p))]


def test_parse_symop():
    r, t = X.parse_symop("-x+1/2, y+1/2, -z")
    assert (r == np.diag([-1, 1, -1])).all() and np.allclose(t, [0.5, 0.5, 0])
    r, t = X.parse_symop("1/2+X,1/2-Y,1/2+Z")
    assert (r == np.diag([1, -1, 1])).all() and np.allclose(t, [0.5, 0.5, 0.5])
    r, t = X.parse_symop("x-y, x, z+0.25")
    assert (r == [[1, -1, 0], [1, 0, 0], [0, 0, 1]]).all() and np.allclose(t, [0, 0, 0.25])
    assert X.cif_number("0.0092(19)") == (0.0092, pytest.approx(0.0019)) and X.cif_number("110.(3)")[1] == 3
    assert math.isnan(X.cif_number("?")[0]) and X.cif_number("12")[1] == 0
    assert X.symmetry_code(1, [1, 0, 0]) == "2_655" and X.parse_symmetry_code("8") == (7, (0, 0, 0))
    assert X.parse_symmetry_code("4_656") == (3, (1, 0, 1))


def test_element_symbols_in_capitals(tmp_path):
    f = tmp_path / "u.cif"
    head = "data_u\n" + "".join(f"_cell_length_{k} 10\n" for k in "abc") + "".join(f"_cell_angle_{k} 90\n" for k in ("alpha", "beta", "gamma"))
    rows = [("CL1", "CL"), ("BR1", "BR"), ("C1", "C"), ("X1", "CU2+"), ("X2", "O1-"), ("X3", "Fe3+"), ("CA1", "?"), ("HO1", "?"), ("Cl2", "?")]
    f.write_text(head + "loop_\n_atom_site_label\n_atom_site_type_symbol\n" + "".join(f"_atom_site_fract_{k}\n" for k in "xyz")
                 + "".join(f"{l} {t} 0.{n + 1} 0.1 0.1\n" for n, (l, t) in enumerate(rows)))
    assert X.read_crystal(f).z.tolist() == [17, 35, 6, 29, 8, 26, 6, 1, 17]  # a bare label CA1 stays a carbon


@needs_repo
def test_read_sucrose():
    c = X.read_crystal(SUCROSE)
    assert c.params == (7.7727, 8.7216, 10.8637, 90.0, 102.983, 90.0)
    assert (c.spacegroup, c.number, c.formula_z, len(c.rot), c.warnings) == ("P 1 21 1", 4, 2, 2, [])
    assert len(c.labels) == 45 and c.labels[0] == "O1" and c.z[0] == 8
    assert np.allclose(c.frac[0], [-0.1315, 0.9351, 0.8770]) and c.uiso[0] == 0.0215 and c.uiso_su[0] == pytest.approx(0.0011)
    assert c.adp_type[0] == "Uani" and (c.part == 0).all() and c.symmetry_order.tolist() == [1] * 45
    assert np.allclose(c.u_cif[0], [[0.026, 0.001, 0.0092], [0.001, 0.020, -0.000], [0.0092, -0.000, 0.021]])
    assert np.allclose(c.cell, X.cell_matrix(*c.params) * ANGSTROM)


@needs_repo
def test_every_fixture_reads_with_proper_operations():
    files = cifs()
    assert len(files) > 50
    for p in files:
        c = X.read_crystal(p)
        assert (np.abs(np.round(np.linalg.det(c.rot))) == 1).all(), p
        assert (c.rot[0] == np.eye(3)).all() and not c.trans[0].any(), p
        assert (c.z > 0).all(), p


@needs_repo
def test_symmetry_mate_by_hand_monoclinic():
    """Sucrose, P2_1: op 2 is -x, 1/2+y, -z. Cartesian frame and U_cart written out by hand."""
    c = X.read_crystal(SUCROSE)
    a, b, cc, beta = 7.7727, 8.7216, 10.8637, math.radians(102.983)
    A = np.array([[a, 0, cc * math.cos(beta)], [0, b, 0], [0, 0, cc * math.sin(beta)]])  # columns a, b, c
    N = np.diag([1 / (a * math.sin(beta)), 1 / b, 1 / (cc * math.sin(beta))])        # a*, b*, c* for monoclinic b
    f = np.array([-0.1315, 0.9351, 0.8770])  # O1
    mate = np.array([0.1315, 0.9351 + 0.5 + 1, -0.8770])  # 2_565
    s, o = X._build(c, [0], [1], [[0, 1, 0]])
    assert np.allclose(s.xyz[0] / ANGSTROM, A @ mate, atol=1e-9) and o.codes == ["2_565"]
    assert X.site_labels(c, o) == ["O1_2_565"]
    U11, U22, U33, U23, U13, U12 = 0.026, 0.020, 0.021, -0.000, 0.0092, 0.001
    flipped = np.array([[U11, -U12, U13], [-U12, U22, -U23], [U13, -U23, U33]])  # 2-fold along b flips U12, U23
    expect = A @ N @ flipped @ N @ A.T
    assert np.allclose(X.adp_cartesian(c, o)[0], expect, atol=1e-12)
    direct = A @ N @ np.array([[U11, U12, U13], [U12, U22, U23], [U13, U23, U33]]) @ N @ A.T
    assert np.allclose(X.adp_cartesian(c)[0], direct, atol=1e-12)
    assert X.u_equiv(direct) == pytest.approx(0.0215, abs=2 * 0.0011)


@needs_repo
def test_symmetry_mate_by_hand_orthorhombic():
    """Cytidine, P2_12_12_1: op 2 is 1/2-x, -y, 1/2+z; orthogonal cell so U_cart = U_cif."""
    c = X.read_crystal(CYT)
    assert (c.rot[1] == np.diag([-1, -1, 1])).all() and np.allclose(c.trans[1], [0.5, 0, 0.5])
    abc = np.array(c.params[:3])
    i = 0
    s, o = X._build(c, [i], [1], [[0, 0, 0]])
    f = c.frac[i]
    assert np.allclose(s.xyz[0] / ANGSTROM, abc * [0.5 - f[0], -f[1], 0.5 + f[2]])
    U = c.u_cif[i]
    assert np.allclose(X.adp_cartesian(c)[i], U, atol=1e-12)
    flip = U * np.outer([-1, -1, 1], [-1, -1, 1])
    assert np.allclose(X.adp_cartesian(c, o)[0], flip, atol=1e-12)


def _distance(c, lab1, lab2, code):
    i, j = c.labels.index(lab1), c.labels.index(lab2)
    op, t = X.parse_symmetry_code(code)
    q = c.rot[op] @ c.frac[j] + c.trans[op] + t
    return np.linalg.norm(c.A @ (q - c.frac[i]))


@needs_repo
def test_symmetry_codes_against_cif_bond_table():
    """UF6 (I-4) lists bonds and H-bonds to symmetry mates with ORTEP codes: our op/translation reading must give
    the same distances."""
    c = X.read_crystal(UF6)
    b = X.cif_blocks(UF6)[0][1]
    rows = zip(b["_geom_bond_atom_site_label_1"], b["_geom_bond_atom_site_label_2"], b["_geom_bond_distance"],
               b["_geom_bond_site_symmetry_2"])
    n = 0
    for l1, l2, d, code in rows:
        v, su = X.cif_number(d)
        assert _distance(c, l1, l2, code) == pytest.approx(v, abs=3 * su + 1e-4), (l1, l2, code)
        n += code != "."
    assert n >= 7
    for D, A, d, code in zip(b["_geom_hbond_atom_site_label_d"], b["_geom_hbond_atom_site_label_a"],
                             b["_geom_hbond_distance_da"], b["_geom_hbond_site_symmetry_a"]):
        v, su = X.cif_number(d)
        assert _distance(c, D, A, code) == pytest.approx(v, abs=3 * su + 1e-4)


@needs_repo
def test_hbonds_reproduce_cif_table():
    c = X.read_crystal(UF6)
    s, o = X.cluster(c, 3.5)
    lab = X.site_labels(c, o)
    base = [l.split("_")[0] for l in lab]
    found = {(base[d], base[a], round(dha, 2)) for d, h, a, dha, ang in X.hbonds(s, donors=("C", "F"))}
    b = X.cif_blocks(UF6)[0][1]
    for D, A, dha, ang in zip(b["_geom_hbond_atom_site_label_d"], b["_geom_hbond_atom_site_label_a"],
                              b["_geom_hbond_distance_ha"], b["_geom_hbond_angle_dha"]):
        if A.startswith("F") and X.cif_number(ang)[0] > 112:
            assert (D, A, round(X.cif_number(dha)[0], 2)) in found


@needs_repo
@pytest.mark.parametrize("path,part", [(SUCROSE, None), (CYT, None), (T / "epoxide_gbw/epoxide.cif", None),
                                       (T / "alanine_occ/alanine.cif", None), (THPP, 1), (THPP, 2),
                                       (T / "ECP_SF/malbac.cif", None), (T / "wfn_reading/test.cif", None)])
def test_molecules_per_cell_equal_Z(path, part):
    c = X.read_crystal(path)
    s, o = X.unit_cell(c, part=part)
    n = len(X.complete_molecules(c, part)[0].z)  # the copper dimer (wfn_reading) lies on an inversion centre: Z/2 molecules
    assert len(s.z) == c.formula_z * len(X.asymmetric_unit(c, part)[0].z) and (o.mol.max() + 1) * n == len(s.z)
    f = X.fractional(c, [s.xyz[o.mol == m].mean(0) for m in range(o.mol.max() + 1)])
    assert ((f > -1e-6) & (f < 1)).all()


@needs_repo
def test_sucrose_cell_and_formula():
    c = X.read_crystal(SUCROSE)
    s, o = X.complete_molecules(c)
    assert formula(s) == {"C": 12, "H": 22, "O": 11}
    u, uo = X.unit_cell(c)
    assert len(u.z) == 90 and Counter(uo.mol.tolist()) == {0: 45, 1: 45}
    assert formula(u, uo, 1) == {"C": 12, "H": 22, "O": 11}
    assert np.allclose(u.xyz, X.cartesian(c, X._frac(c, uo.atom, uo.op, uo.cell)))


@needs_repo
def test_disorder_parts():
    c = X.read_crystal(THPP)
    assert X.parts(c) == [1, 2]
    s, o = X.asymmetric_unit(c, part=1)
    assert not (c.part[o.atom] == 2).any() and len(s.z) == (c.part != 2).sum()
    for p in (1, 2):
        s, o = X.complete_molecules(c, part=p)
        assert formula(s) == {"C": 10, "H": 10, "F": 2, "N": 4} and o.mol.max() == 0
    assert len(X.asymmetric_unit(c)[0].z) == 32


@needs_repo
@pytest.mark.parametrize("name", ["UF6_test/UF6.cif", "mohr_salt/mohrs_salt.cif", "grown/water.cif", "ECP_SF/Au2Br2.cif",
                                  "disorder/thpp.cif", "sucrose_fchk_SF/sucrose.cif"])
def test_site_multiplicity_matches_symmetry_order(name):
    c = X.read_crystal(T / name)
    m = X.site_multiplicity(c)
    assert (c.symmetry_order * m == len(c.rot)).all()
    if name.startswith(("UF6", "mohr", "grown", "ECP")):
        assert (c.symmetry_order > 1).any()
    s, o = X.unit_cell(c, whole_molecules=False)
    assert len(s.z) == m.sum()


@needs_repo
@pytest.mark.parametrize("name", ["P1_test/P1_test.cif", "disorder/thpp.cif", "sucrose_fchk_SF/sucrose.cif",
                                  "UF6_test/UF6.cif", "cytidine_tonto/cyt.cif", "SALTED/Co110.cif"])
def test_adp_invariants(name):
    c = X.read_crystal(T / name)
    U = X.adp_cartesian(c)
    assert np.allclose(U, U.transpose(0, 2, 1))
    ani = np.array([t == "Uani" for t in c.adp_type])
    assert ani.sum() > 5
    # Ueq written by the refinement program (independent): trace/3 within 2 su (+ rounding of the last digit)
    assert (np.abs(X.u_equiv(U[ani]) - c.uiso[ani]) <= 2 * c.uiso_su[ani] + 1e-5).all()
    heavy = ani & (c.z > 1)
    r, R = X.ellipsoid_axes(U[heavy])
    assert not np.isnan(r).any() and (r > 0).all()
    assert np.allclose(np.einsum("nji,njk->nik", R, R), np.eye(3), atol=1e-10)
    s, o = X.unit_cell(c)
    Ug = X.adp_cartesian(c, o)
    assert np.allclose(X.u_equiv(Ug), X.u_equiv(U[o.atom]))  # a rotation keeps the trace
    assert np.allclose(np.linalg.eigvalsh(Ug), np.linalg.eigvalsh(U[o.atom]), atol=1e-12)


def test_ellipsoid_scale_and_npd():
    assert math.sqrt(X.chi2_3_quantile(0.5)) == pytest.approx(1.5382, abs=1e-4)
    assert X.chi2_3_quantile(0.99) == pytest.approx(11.345, abs=1e-3)
    U = np.array([np.eye(3) * 0.01, np.diag([0.01, 0.02, -0.001]), np.full((3, 3), np.nan)])
    r, R = X.ellipsoid_axes(U)
    assert np.allclose(r[0], 1.5382 * 0.1 * ANGSTROM, rtol=1e-4)
    assert np.isnan(r[1]).all() and np.isnan(r[2]).all()
    assert X.non_positive_definite(U).tolist() == [False, True, False]


@needs_repo
def test_packing_boxes():
    c = X.read_crystal(SUCROSE)
    assert len(X.packing(c, 2, 1, 1)[1].mol) == 2 * 90
    s, o = X.packing(c, (-0.5, 0.5), (0.25, 1.25), 1)  # any unit-volume box holds Z molecules
    assert o.mol.max() + 1 == 2 and len(s.z) == 90
    f = X.fractional(c, [s.xyz[o.mol == m].mean(0) for m in range(2)])
    assert (f[:, 0] >= -0.5).all() and (f[:, 0] < 0.5).all() and (f[:, 1] >= 0.25).all()
    p1 = X.read_crystal(T / "P1_test/P1_test.cif")
    a, b = X.unit_cell(p1), X.packing(p1, 1, 1, 1)
    assert np.allclose(a[0].xyz, b[0].xyz) and (a[1].atom == b[1].atom).all()
    assert len(X.packing(c, 1, 1, 1, whole_molecules=False)[0].z) == 90


NACL = """data_empty
_journal_name 'nothing here'
data_NaCl
_space_group_name_H-M_alt 'F m -3 m'
_space_group_IT_number 225
_publ_section_comment
;
A text field with things that look like CIF: _cell_length_a 99
loop_ _x
;
_cell_length_a 5.6402(1)
_cell_length_b 5.6402(1)
_cell_length_c 5.6402(1)
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_cell_formula_units_Z 4
loop_
_space_group_symop_operation_xyz
{ops}
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_B_iso_or_equiv
_atom_site_adp_type
Na1 Na+ 0 0 0 1.2(1) Bani
Cl1 Cl- 0.5 0.5 0.5 1.0 Biso
loop_
_atom_site_aniso_label
_atom_site_aniso_B_11
_atom_site_aniso_B_22
_atom_site_aniso_B_33
_atom_site_aniso_B_23
_atom_site_aniso_B_13
_atom_site_aniso_B_12
Na1 1.2 1.2 1.2 0 0 0
"""


def _fm3m():
    ops = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            for cen in ("", "", ""), ("", "+1/2", "+1/2"), ("+1/2", "", "+1/2"), ("+1/2", "+1/2", ""):
                ops.append("'" + ", ".join(("-" if s < 0 else "") + "xyz"[p] + t for p, s, t in zip(perm, signs, cen)) + "'")
    return "\n".join(ops)


def test_special_positions_nacl(tmp_path):
    p = tmp_path / "nacl.cif"
    p.write_text(NACL.format(ops=_fm3m()))
    c = X.read_crystal(p)
    assert len(c.rot) == 192 and c.number == 225 and c.params[0] == 5.6402 and c.labels == ["Na1", "Cl1"]
    assert c.z.tolist() == [11, 17] and c.warnings == []
    assert X.site_multiplicity(c).tolist() == [4, 4]
    s, o = X.unit_cell(c, whole_molecules=False)
    assert Counter(s.symbols) == {"Na": 4, "Cl": 4}
    U = X.adp_cartesian(c)
    assert np.allclose(U[0], np.eye(3) * 1.2 / (8 * np.pi ** 2)) and np.allclose(U[1], np.eye(3) * 1.0 / (8 * np.pi ** 2))
    assert c.uiso[0] == pytest.approx(1.2 / (8 * np.pi ** 2)) and c.uiso_su[0] == pytest.approx(0.1 / (8 * np.pi ** 2))
    s, o = X.complete_molecules(c)  # an ionic network: growth must stop, every site once per lattice class
    assert len(s.z) <= 8


def _closest(s):
    x, best = s.xyz / ANGSTROM, np.inf
    for i in range(0, len(x), 256):
        d = np.linalg.norm(x[i:i + 256, None] - x[None], axis=-1)
        d[np.arange(len(d)), np.arange(i, i + len(d))] = np.inf
        best = min(best, d.min()) if d.size else best
    return best


EXAMPLES = sorted((Path(X.__file__).parent / "examples").rglob("*.cif"))


@pytest.mark.parametrize("path", [*EXAMPLES, *(cifs() if T.is_dir() else [])], ids=lambda p: f"{p.parent.name}/{p.name}")
def test_no_builder_puts_two_atoms_on_one_site(path):
    try:
        c = X.read_crystal(path)
    except ValueError:
        pytest.skip("not a crystal")
    builders = {"asu": lambda p: X.asymmetric_unit(c, p), "molecules": lambda p: X.complete_molecules(c, p),
                "cell": lambda p: X.unit_cell(c, part=p), "cell atoms": lambda p: X.unit_cell(c, False, p),
                "packing": lambda p: X.packing(c, (-0.5, 1.5), 1, 1, part=p), "cluster": lambda p: X.cluster(c, 4.0, part=p)}
    for part in X.parts(c) or [None]:  # disorder parts overlap each other by design
        for name, build in builders.items():
            if len(c.z) > 300 and name in ("cluster", "packing"):
                continue  # proteins: seconds each; the cell covers the same code
            s, o = build(part)
            assert _closest(s) > 0.3, f"{name}, part {part}: two atoms closer than 0.3 Å"


def test_special_positions_nacl_cell_and_cluster_have_each_site_once(tmp_path):
    p = tmp_path / "nacl.cif"
    p.write_text(NACL.format(ops=_fm3m()))
    c = X.read_crystal(p)
    s, o = X.unit_cell(c)
    assert Counter(s.symbols) == {"Na": 4, "Cl": 4} and _closest(s) > 2.5
    assert _closest(X.cluster(c, 5.0)[0]) > 2.5


def test_p1_fallback_and_beta(tmp_path):
    p = tmp_path / "beta.cif"
    p.write_text("""data_x
_cell_length_a 5
_cell_length_b 6
_cell_length_c 8
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_disorder_group
C1 0.1 0.2 0.3 ? A
O2 0.3 0.2 0.3 0.5 .
loop_
_atom_site_aniso_label
_atom_site_aniso_beta_11
_atom_site_aniso_beta_22
_atom_site_aniso_beta_33
_atom_site_aniso_beta_23
_atom_site_aniso_beta_13
_atom_site_aniso_beta_12
C1 0.004 0.003 0.002 0.0001 0 0
""")
    c = X.read_crystal(p)
    assert len(c.rot) == 1 and "shown as P1" in c.notes[0] and c.spacegroup is None
    assert c.z.tolist() == [6, 8] and c.occupancy.tolist() == [1.0, 0.5] and c.part.tolist() == [1, 0]
    U = X.adp_cartesian(c)
    assert U[0, 0, 0] == pytest.approx(0.004 / (2 * np.pi ** 2 / 25))
    assert U[0, 1, 2] == pytest.approx(0.0001 / (2 * np.pi ** 2 / 48))
    assert np.isnan(U[1]).all()  # neither Uiso nor Uij


@needs_repo
def test_write_xyz_round_trip(tmp_path):
    c = X.read_crystal(SUCROSE)
    s, _ = X.cluster(c, 3.0)
    X.write_xyz(s, tmp_path / "pack.xyz")
    r = read_structure(tmp_path / "pack.xyz")
    assert (r.z == s.z).all() and np.allclose(r.xyz, s.xyz, atol=1e-6 * ANGSTROM)


@needs_repo
def test_cluster_matches_nosphera2_pack():
    """isosurface/asu.xyz + pack.xyz: an Olex2 export of sucrose (another refinement and origin, no CIF beside
    them) where pack holds the 16 molecules around asu. Same neighbours: same centroid distances to the reference."""
    asu, pack = read_structure(T / "isosurface/asu.xyz"), read_structure(T / "isosurface/pack.xyz")
    c = X.read_crystal(SUCROSE)
    s, o = X.cluster(c, 4.0)
    assert formula(asu) == formula(s, o, 0) and len(pack.z) == 16 * 45 and o.mol.max() == 16

    def spectrum(xyz, z, mol, ref):
        heavy = z > 1
        cen = np.array([xyz[(mol == m) & heavy].mean(0) for m in np.unique(mol)])
        return np.sort(np.linalg.norm(cen - ref, axis=1)) / ANGSTROM

    ours = spectrum(s.xyz, s.z, o.mol, s.xyz[(o.mol == 0) & (s.z > 1)].mean(0))[1:]
    theirs = spectrum(pack.xyz, pack.z, np.arange(len(pack.z)) // 45, asu.xyz[asu.z > 1].mean(0))
    assert np.allclose(ours, theirs, atol=0.01)
    assert o.mol.max() > X.cluster(c, 3.0)[1].mol.max()  # the ~3.8 Å pair drops out


@needs_repo
def test_cluster_origin_and_contacts():
    c = X.read_crystal(SUCROSE)
    s, o = X.cluster(c, 3.5)
    assert np.allclose(s.xyz, X.cartesian(c, X._frac(c, o.atom, o.op, o.cell)))
    assert o.codes[0] == "1_555" and all(len(k.split("_")[1]) == 3 for k in o.codes)
    for m in np.unique(o.mol):
        assert formula(s, o, m) == {"C": 12, "H": 22, "O": 11}
    sc = X.short_contacts(s, o)
    assert sc and all(o.mol[i] != o.mol[j] for i, j, _ in sc)
    hb = X.hbonds(s)
    assert hb and all(s.symbols[d] == "O" and s.symbols[h] == "H" and dha <= 2.7 and ang >= 110 for d, h, a, dha, ang in hb)
    assert any(o.mol[h] != o.mol[a] for d, h, a, _, _ in hb)
    rec = X.reciprocal_axes(c)
    assert np.allclose(c.cell @ rec.T, np.eye(3))
    assert np.allclose(X.fractional(c, X.cartesian(c, c.frac)), c.frac)


@needs_repo
def test_contacts_of_a_packing_are_found_without_a_table_of_all_pairs(monkeypatch):
    from nosgui import structure as S
    s, o = X.cluster(X.read_crystal(SUCROSE), 3.5)
    x, r = s.xyz / ANGSTROM, np.array([X.VDW.get(e, 2.0) for e in s.symbols])
    d = np.linalg.norm(x[:, None] - x[None], axis=-1)
    hit = np.triu((d < r[:, None] + r[None] + 0.1) & (o.mol[:, None] != o.mol[None]), 1)
    monkeypatch.setattr(S, "_DENSE", 50)  # binned, as a packing of thousands of atoms is
    sc = X.short_contacts(s, o, 0.1)
    assert [(i, j) for i, j, _ in sc] == [tuple(p) for p in np.argwhere(hit).tolist()]
    assert np.allclose([dd for _, _, dd in sc], d[hit])
    calls, norm = [], np.linalg.norm
    monkeypatch.setattr(np.linalg, "norm", lambda *a, **k: calls.append(1) or norm(*a, **k))
    hb = X.hbonds(s)
    monkeypatch.undo()
    dh = sum(1 for i, j in S.bonds(s) for a, b in ((i, j), (j, i)) if s.symbols[b] == "H" and s.symbols[a] == "O")
    assert dh > 50 and len(calls) < 12 * dh  # a few per O-H bond, not one for each of its hundred acceptors
    sym, bonded = s.symbols, {tuple(p) for p in S.bonds(s).tolist()}
    want = set()
    for dn, h in [(a, b) for i, j in S.bonds(s) for a, b in ((i, j), (j, i)) if sym[b] == "H" and sym[a] == "O"]:
        for a in [k for k, e in enumerate(sym) if e in ("N", "O", "F") and k != dn and tuple(sorted((h, k))) not in bonded]:
            u, w = x[dn] - x[h], x[a] - x[h]
            if np.linalg.norm(w) <= 2.7 and np.degrees(np.arccos(u @ w / np.linalg.norm(u) / np.linalg.norm(w))) >= 110:
                want.add((int(dn), int(h), a))
    assert {(dn, h, a) for dn, h, a, _, _ in hb} == want and len(hb) == len(want)


SITES = """data_{name}
_cell_length_a 5
_cell_length_b 6
_cell_length_c 7
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_symmetry_space_group_name_H-M '{group}'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
C1 C 0.1 0.1 0.1 1
H1 H ? ? ? 0.7
O1 O 0.3 0.1 0.1 0.5
"""


def test_atoms_without_a_position_are_left_out_and_named(tmp_path):
    p = tmp_path / "x.cif"
    for mark in ("?", "."):
        p.write_text(SITES.format(name="a", group="P 1").replace("? ? ?", " ".join([mark] * 3)))
        c = X.read_crystal(p)
        assert c.labels == ["C1", "O1"] and c.z.tolist() == [6, 8] and c.occupancy.tolist() == [1, 0.5]
        assert "no position in the file: H1." in c.notes[0] and c.warnings == [] and len(read_structure(p).z) == 2
    from nosgui.checks import cif_atoms
    assert cif_atoms(p) == 2
    p.write_text(SITES.format(name="a", group="P 1").replace("? ? ?", "0.2 ? 0.1"))
    with pytest.raises(ValueError, match="not a number"):  # half a position is a damaged file
        read_structure(p)


def test_missing_operations_and_more_structures_are_said(tmp_path):
    p = tmp_path / "x.cif"
    p.write_text(SITES.format(name="one", group="P 21/c") + SITES.format(name="two", group="P 1"))
    c = X.read_crystal(p)
    assert "no symmetry operations, although its space group is P 21/c" in c.warnings[0]
    assert "data_one, the first of 2 structures" in c.notes[0]


def test_a_cif_cut_off_inside_its_atom_list_is_refused(tmp_path):
    p, text = tmp_path / "x.cif", SITES.format(name="a", group="P 1").replace("? ? ?", "0.2 0.2 0.2").rstrip()
    for n in range(1, 6):
        p.write_text(" ".join(text.split(" ")[:-n]))
        for read in (X.read_crystal, read_structure):
            with pytest.raises(ValueError, match="x.cif is not complete"):
                read(p)


def test_translations_of_more_than_one_digit_and_unquoted_operations():
    for op, cell in ((1, (5, 1, 1)), (0, (-6, 0, 4)), (1, (1, 0, 0))):
        assert X.parse_symmetry_code(X.symmetry_code(op, cell)) == (op, cell)
    assert X.symmetry_code(1, (5, 1, 1)) == "2_(10,6,6)" and X.symmetry_code(1, (4, -5, 0)) == "2_905"
    with pytest.raises(ValueError, match="needs quotes"):
        X.parse_symop("x,")


def test_only_the_neighbour_cells_that_matter_are_searched(tmp_path):
    cube = lambda a: type("C", (), {"A": np.eye(3) * a})
    assert len(X._near_cells(cube(40.0), 5.0)) == 1 and len(X._near_cells(cube(5.0), 5.0)) == 27
    assert len(X._near_cells(type("C", (), {"A": np.diag([5.0, 40.0, 40.0])}), 5.0)) == 3


def test_hydrogen_bonds_leave_out_parts_that_exclude_each_other():
    from types import SimpleNamespace
    from nosgui.structure import Structure
    s = Structure(np.array([8, 1, 8]), np.array([[0, 0, 0], [0.97, 0, 0], [2.8, 0, 0]]) * ANGSTROM)
    at = lambda *part: (setattr(s, "part", np.array(part)), SimpleNamespace(op=np.zeros(3, int), cell=np.zeros((3, 3), int)))[1]
    assert len(X.hbonds(s, origin=at(1, 1, 1))) == len(X.hbonds(s, origin=at(1, 1, 0))) == len(X.hbonds(s)) == 1
    assert X.hbonds(s, origin=at(1, 1, 2)) == []
