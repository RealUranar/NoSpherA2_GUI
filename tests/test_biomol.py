"""Proteins and nucleic acids: reading, telling them from small-molecule files, the cartoon, and the 3D view with them.
data/bio: entries 2ERL and 1ZFF (heavy atoms) and two chains of 7K00 from the Protein Data Bank (CC0)."""
import gzip
import json
import os
import re
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtWidgets
from test_app import make, wait  # noqa: F401 (make is the fixture)

from nosgui import biomol as B
from nosgui import scene_cartoon, scene_many, scene_tools, viewer
from nosgui.cube import ANGSTROM
from nosgui.scene_style import new_layer, partial
from nosgui.structure import Structure, extension, load_structure
from nosgui.viewer import SceneView, load_grids

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
BIO = Path(__file__).parent / "data/bio"
ERL, ZFF, RIBO = BIO / "2erl.pdb", BIO / "1zff.pdb", BIO / "7k00_part.cif"
EPOXIDE = Path(viewer.__file__).parent / "examples/epoxide/epoxide.cif"


@pytest.fixture
def v():
    w = SceneView()
    w.resize(400, 400)
    w.said = []
    w.notice.connect(lambda kind, text: w.said.append(text))
    yield w
    w.close()


def shown(v, name="cartoon"):
    """The mesh actor `name` draws now."""
    m = v.pl.actors[name].mapper
    m.Update()
    return m.dataset


def cube(path, s, f, h=1.6, pad=5.0):
    """A cube file of f(points in bohr) around structure s, with s's atoms in it."""
    lo = s.xyz.min(0) - pad
    n = np.ceil((s.xyz.max(0) + pad - lo) / h).astype(int) + 1
    p = lo + np.stack(np.meshgrid(*map(np.arange, n), indexing="ij"), -1).reshape(-1, 3) * h
    head = ["test", "made by the tests", f"{len(s.z)} " + " ".join(f"{x:.6f}" for x in lo)]
    head += [f"{n[k]} " + " ".join(f"{h * (k == j):.6f}" for j in range(3)) for k in range(3)]
    head += [f"{z} {z}.0 " + " ".join(f"{x:.6f}" for x in q) for z, q in zip(s.z, s.xyz)]
    Path(path).write_text("\n".join(head) + "\n" + "\n".join(f"{x:.5e}" for x in f(p)) + "\n")
    return path


def density(s):
    return lambda p: 0.1 * np.exp(-((p[:, None] - s.xyz[None, ::4]) ** 2).sum(-1) / 9).sum(1)


@pytest.fixture(scope="module")
def cubes(tmp_path_factory):
    """(density, potential) of 2ERL: made-up numbers of the right shape."""
    d, s = tmp_path_factory.mktemp("bio"), load_structure(ERL)
    mid = s.xyz.mean(0)
    return (cube(d / "erl_rho.cube", s, density(s)),
            cube(d / "erl_esp.cube", s, lambda p: 0.01 * (p[:, 0] - mid[0])))


# ---- reading ---------------------------------------------------------------------------------------------------------
def test_pdb_file_with_its_helices():
    s = load_structure(ERL)
    b = s.bio
    assert (b.kind == "p").sum() == 40 and set(b.chain[b.kind == "p"]) == {b.chain[0]}
    assert "".join(b.ss[:20]) == "H" * 9 + "CC" + "H" * 7 + "CC"  # its HELIX lines: 1-9, 12-18
    assert b.ss_from == "file"
    assert b.resname[0] == "ASP" and "CA" in b.name
    assert np.ptp(s.xyz, 0).max() / ANGSTROM < 40  # bohr inside, ångström in the file
    assert len(s.labels) == len(s.z) == len(set(s.labels))


def test_mmcif_with_a_protein_a_strand_and_rna():
    b = load_structure(RIBO).bio
    assert set(b.kind) == {"p", "n", "w"} and set(b.chain) == {"h", "X"}
    assert set(b.ss[b.kind == "p"]) == {"H", "E", "C"} and set(b.kind[b.chain == "X"]) <= {"n", "w"}


def test_dna():
    b = load_structure(ZFF).bio
    assert (b.kind == "n").sum() == 10


def test_secondary_structure_found_without_records(tmp_path):
    """The method against the depositors' records: they differ at the ends of helices."""
    p = tmp_path / "bare.pdb"
    p.write_text("".join(l for l in ERL.read_text().splitlines(True) if not l.startswith(("HELIX", "SHEET"))))
    a, b = load_structure(p).bio, load_structure(ERL).bio
    assert a.ss_from == "computed" and any("hydrogen bonds" in n for n in a.notes)
    k = b.kind == "p"
    assert (a.ss[k] == b.ss[k]).mean() >= 0.85 and (a.ss[k] == "H").sum() > 20


# the lines of 2ERL's protein, moved to a chain and a place
ATOMS = [l for l in ERL.read_text().splitlines() if l.startswith("ATOM")]


def chain(c, dx=0.0, atoms=ATOMS):
    return [l[:21] + c + l[22:30] + f"{float(l[30:38]) + dx:8.3f}" + l[38:] for l in atoms]


def pdb(lines):
    return B.parse(("\n".join(lines) + "\n").encode(), Path("x.pdb"), cif=False)


def cif(f):
    """What is read from 7k00_part.cif after f(its text)."""
    return B.parse(f(RIBO.read_text()).encode(), Path("x.cif"), cif=True)


def same(a, b):
    return np.array_equal(a.xyz, b.xyz) and np.array_equal(a.z, b.z) and np.array_equal(a.bio.kind, b.bio.kind) and np.array_equal(a.bio.ss, b.bio.ss)


def test_mmcif_as_other_programs_write_it():
    a = load_structure(RIBO)
    indented = re.sub(r"(?m)^(?=_)", "  ", RIBO.read_text())  # cctbx, Phenix
    assert same(a, cif(lambda t: indented))
    rows = [l for l in RIBO.read_text().splitlines(True) if l.startswith(("ATOM", "HETATM"))]
    b = cif(lambda t: t.replace(rows[50], "# " + rows[50]))  # one atom commented out: the others stay
    assert len(b.z) == len(a.z) - 1 and len(set(b.bio.chain)) == 2


def atom_columns(t):
    return [l.strip()[len("_atom_site."):] for l in t.splitlines() if l.startswith("_atom_site.")]


def test_mmcif_without_sequence_numbers_has_its_ribbons():
    k = atom_columns(RIBO.read_text()).index("label_seq_id")  # gemmi, for a file without the chain's sequence

    def dots(t):
        out = []
        for l in t.splitlines():
            w = l.split()
            if l.startswith(("ATOM", "HETATM")):
                w[k] = "."
            out.append(" ".join(w) if l.startswith(("ATOM", "HETATM")) else l)
        return "\n".join(out) + "\n"
    a, b = load_structure(RIBO).bio, cif(dots).bio
    assert np.array_equal(a.kind, b.kind)


def test_helices_named_by_the_authors_numbers():
    """Phenix writes those as label_seq_id, which elsewhere counts from 1: the residues' names tell."""
    head = "data_x\nloop_\n" + "".join(f"  _atom_site.{c}\n" for c in (
        "group_PDB", "label_atom_id", "label_alt_id", "label_comp_id", "auth_asym_id", "auth_seq_id", "pdbx_PDB_ins_code", "Cartn_x", "Cartn_y",
        "Cartn_z", "type_symbol", "label_asym_id", "label_seq_id", "pdbx_PDB_model_num"))
    num = lambda l: int(l[22:26]) - 5  # the first residue is -4
    rows = "".join(f"  ATOM {l[12:16].strip()} . {l[17:20]} A {num(l)} ? {l[30:38]} {l[38:46]} {l[46:54]} {l[76:78]} A {int(l[22:26])} 1\n" for l in ATOMS)
    name = {int(l[22:26]): l[17:20] for l in ATOMS}
    conf = lambda lo, hi, off: ("loop_\n" + "".join(f"  _struct_conf.{c}\n" for c in (
        "conf_type_id", "id", "beg_label_comp_id", "beg_label_asym_id", "beg_label_seq_id", "end_label_seq_id")) +
        f"  HELX_P 1 {name[lo]} A {lo + off} {hi + off}\n")
    for off in (0, -5):  # the file's own count, the authors' numbers
        b = B.parse((head + rows + conf(1, 9, off) + conf(1, 9, off).split("loop_")[0]).encode(), Path("x.cif"), cif=True).bio
        assert np.flatnonzero(b.ss == "H").tolist() == list(range(9)), off


def test_pdb_files_with_odd_lines():
    a = pdb(ATOMS)
    left = [l[:12] + l[12:16].strip().ljust(4) + l[16:66] for l in ATOMS]  # names from column 13 on, no element column
    assert np.array_equal(pdb(left).z, a.z)
    ions = ["ATOM    900 CA    CA B   1      50.000  50.000  50.000", "ATOM    901  P   POP B   2      50.000  55.000  50.000",
            "ATOM    902  C1  POP B   2      51.500  55.000  50.000", "ATOM    903  P   POP B   3      50.000  61.000  50.000",
            "ATOM    904  C1  POP B   3      51.500  61.000  50.000"]  # an MD program's: everything is ATOM
    b = pdb(ATOMS + ions)
    assert b.bio.kind[-3:].tolist() == ["l"] * 3 and b.z[len(a.z)] == 20
    keep = [l for l in ZFF.read_text().splitlines() if l.startswith("ATOM") and l[12:16].strip() in ("P", "C4'")]
    assert set(pdb(keep).bio.kind) == {"n"}  # a coarse model keeps its ribbon
    models = pdb(["MODEL        1", *ATOMS, "ENDMDL", "MODEL        2", *chain(" ", 5), "ENDMDL"])
    assert np.array_equal(models.xyz, a.xyz)
    changed = [("HETATM" + l[6:17] + "MSE" + l[20:]) if int(l[22:26]) == 15 else l for l in ATOMS]  # a modified residue in the chain
    b = pdb(changed)
    assert len(B.pieces(b.bio, B.Atoms(b.bio, b.xyz / ANGSTROM))[0]) == 1


def test_helices_and_strands_go_to_their_chain():
    h = ["HELIX    1  H1 ASP A   1  GLN A   9  1                                   9",
         "SHEET    1   A 1 THR B  20  GLU B  23  0                                        "]
    b = pdb(h + chain("A") + chain("B", 60)).bio
    got = {(c, k): [int(n) for n in b.num[(b.chain == c) & (b.ss == k)]] for c in "AB" for k in "HE"}
    assert got == {("A", "H"): list(range(1, 10)), ("A", "E"): [], ("B", "H"): [], ("B", "E"): [20, 21, 22, 23]}


def test_gzip_and_endings(tmp_path):
    for f in (ERL, RIBO):
        g = tmp_path / (f.name + ".gz")
        g.write_bytes(gzip.compress(f.read_bytes()))
        assert extension(g) == f.suffix
        assert np.array_equal(load_structure(g).xyz, load_structure(f).xyz)


def test_packed_files_it_cannot_read_say_what_to_do(tmp_path):
    for name, data in (("sf.cif.gz", b"data_x\nloop_\n_refln.index_h\n1\n"), ("water.xyz.gz", b"1\n\nO 0 0 0\n")):
        (tmp_path / name).write_bytes(gzip.compress(data))
        with pytest.raises(ValueError, match="unpack it first"):
            load_structure(tmp_path / name)


def test_a_crystal_cif_stays_a_crystal(v, tmp_path):
    """Told apart by what the atom sites have: fractional coordinates are a crystal, whatever else is in the file."""
    s = load_structure(EPOXIDE)
    assert s.bio is None and s.cell is not None
    v.set_structure(s)
    assert v.crystal is not None and v.bio is None and "cartoon" not in v.pl.actors
    assert not v.m_cartoon_row.isVisibleTo(v.mol_controls) and not v.m_atoms.isVisibleTo(v.mol_controls)
    v.set_structure(load_structure(RIBO))
    assert v.crystal is None and v.bio is not None and v.m_cartoon_row.isVisibleTo(v.mol_controls)
    g = tmp_path / "epoxide.cif.gz"
    g.write_bytes(gzip.compress(EPOXIDE.read_bytes()))
    with pytest.raises(ValueError, match="unpack"):
        load_structure(g)


@pytest.mark.parametrize("text, name", [("", "empty.pdb"), ("not a structure\n", "words.pdb"), ("ATOM      1  N   ASP A   1      xx\n", "cut.pdb"),
                                        ("data_x\nloop_\n_atom_site.label_comp_id\n_atom_site.Cartn_x\nGLY\n", "cut.cif")])
def test_a_broken_file_says_so(tmp_path, text, name):
    p = tmp_path / name
    p.write_text(text)
    with pytest.raises(ValueError, match=name):
        load_structure(p)


# ---- the cartoon -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", [ERL, ZFF, RIBO])
def test_cartoon_geometry(path):
    s = load_structure(path)
    pts, nor, tri, res = B.cartoon(s)
    assert np.isfinite(pts).all() and np.allclose(np.linalg.norm(nor, axis=1), 1, atol=1e-4)
    assert tri.min() == 0 and tri.max() == len(pts) - 1 == len(res) - 1
    n = np.cross(pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]])
    big = np.linalg.norm(n, axis=1) > 1e-9
    assert ((n * nor[tri[:, 0]]).sum(1)[big] > 0).mean() > 0.98  # wound to look outwards, as its normals do
    assert max(np.linalg.norm(s.xyz - p, axis=1).min() for p in pts[::25]) < 4.0 * ANGSTROM  # the ribbon keeps to its atoms
    assert set(res) == set(np.flatnonzero(np.isin(s.bio.kind, ("p", "n"))))  # every residue has its piece


def test_a_helix_is_round_and_a_strand_ends_in_an_arrow():
    t = np.radians(100) * np.arange(12)
    P = np.column_stack([2.3 * np.cos(t), 2.3 * np.sin(t), 1.5 * np.arange(12)])
    X = B._ribbon(P, np.tile([0.0, 0, 1], (12, 1)), np.full(12, "H"), True, 8, B._profile(4))[0][:16 * (11 * 8 + 1)].reshape(-1, 16, 3).mean(1)
    r = np.linalg.norm(X[3 * 8:-3 * 8, :2], axis=1)
    assert abs(r - 2.3).max() < 0.05
    line = np.column_stack([3.4 * np.arange(8), np.zeros(8), np.zeros(8)])
    pts, _, _, _ = B._ribbon(line, np.tile([0.0, 1, 0], (8, 1)), np.array(list("CEEEEEEC")), True, 8, B._profile(4))
    half = lambda x: np.abs(pts[np.abs(pts[:, 0] - 3.4 * x) < 0.05][:, 1]).max()
    assert half(4) == pytest.approx(B.WIDTH["E"], abs=0.02) and half(5) == pytest.approx(B.ARROW, abs=0.05) and half(6) < 0.4


def test_a_gap_in_the_chain_is_not_bridged():
    s = load_structure(ERL)
    keep = ~np.isin(s.bio.res, (19, 20, 21, 22))
    text = ERL.read_text().splitlines(True)
    atoms = [l for l in text if l.startswith("ATOM")]
    gone = {atoms[i] for i in np.flatnonzero(~keep[:len(atoms)])}
    b = B.parse("".join(l for l in text if l not in gone).encode(), Path("x.pdb"), cif=False)
    segs, _ = B.pieces(b.bio, B.Atoms(b.bio, b.xyz / ANGSTROM))
    assert len(segs) == 2


def test_whole_residues_missing_leave_a_gap():
    b = pdb([l for l in ATOMS if int(l[22:26]) not in (20, 21, 22)])
    assert len(B.pieces(b.bio, B.Atoms(b.bio, b.xyz / ANGSTROM))[0]) == 2


def test_the_quick_reader_and_the_patient_one_agree(tmp_path):
    lines = RIBO.read_text().splitlines()
    rows = [i for i, l in enumerate(lines) if l.startswith(("ATOM", "HETATM"))]
    a = load_structure(RIBO)
    lines[rows[5]] = lines[rows[5]].replace(" ", "\n", 1)  # a row over two lines: valid, but nobody writes it
    (tmp_path / "odd.cif").write_text("\n".join(lines) + "\n")
    b = load_structure(tmp_path / "odd.cif")
    assert np.array_equal(a.z, b.z) and np.array_equal(a.xyz, b.xyz) and a.labels == b.labels and np.array_equal(a.bio.ss, b.bio.ss)


def test_neighbours_through_cells_are_those_of_all_pairs(monkeypatch):
    from nosgui import structure
    rng = np.random.default_rng(1)
    x, r = rng.random((1500, 3)) * 25, rng.choice([0.4, 0.8, 1.1, 2.5], 1500, p=[0.4, 0.5, 0.09, 0.01])
    dense = structure.close_pairs(x, r)
    monkeypatch.setattr(structure, "_DENSE", 0)
    assert len(dense) > 500 and np.array_equal(structure.close_pairs(x, r), dense)


# ---- in the 3D view --------------------------------------------------------------------------------------------------
def test_ribbons_and_ligands_by_default(v):
    v.set_structure(load_structure(ERL))
    assert "cartoon" in v.pl.actors and v.atoms_shown == "ligands"
    lig = v.bio.ligand_atoms
    assert 0 < lig.sum() < 20 and np.array_equal(v.visible_mask(), lig)
    a = v.pl.actors["cartoon"]
    v.set_labels(True)
    v.highlight_atoms([])
    assert v.pl.actors["cartoon"] is a  # not built anew for something else
    v.set_cartoon("ss")
    colours = {tuple(c) for c in np.asarray(shown(v)["rgb"])}
    assert len(colours) == 2  # helix and coil
    v.set_cartoon("off")
    assert "cartoon" not in v.pl.actors
    v.undo.undo()
    assert v.cartoon == "ss" and "cartoon" in v.pl.actors
    v.set_atoms_shown("all")
    assert v.visible_mask().all() and len(v._bonds) > len(v.structure.z) * 0.8
    v.set_atoms_shown("none")
    assert not v.visible_mask().any() and v.molecule_shown()
    with pytest.raises(ValueError):
        v.set_cartoon("tubes")


def test_hiding_the_molecule_hides_its_ribbons(v):
    v.set_structure(load_structure(ERL))
    n = shown(v).n_cells
    v.hide_atoms(np.flatnonzero(v.bio.res < 10))
    assert shown(v).n_cells < n
    v.hide_atoms(range(len(v.structure.z)))
    assert not v.molecule_shown()
    v.show_atoms()
    assert shown(v).n_cells == n


def test_the_view_fits_what_is_shown_of_the_ribbons(v):
    s = pdb(chain("A") + chain("B", 60))
    v.set_structure(s)
    v.hide_atoms(np.flatnonzero((s.bio.chain == "B")[s.bio.res]).tolist())
    x = np.asarray(v._scene_points())
    assert x[:, 0].max() < s.xyz[s.bio.chain[s.bio.res] == "A", 0].max() + 10


def test_only_the_ligands_atoms_are_bonded(v):
    v.set_structure(load_structure(ERL))
    n = v.bio.name
    assert {frozenset((n[i], n[j])) for i, j in v._bonds} == {frozenset(("C1", "C2")), frozenset(("C1", "O"))} and v.bio.ligand_atoms[v._bonds].all()


def test_a_potential_on_another_grid(v, tmp_path):
    """Sampled where the surface is; no colour outside its box."""
    s = load_structure(ERL)
    f = lambda p: 0.01 * (p[:, 0] + 0.5 * p[:, 1])
    rho = cube(tmp_path / "q_rho.cube", s, density(s))
    esp = cube(tmp_path / "q_esp.cube", s, lambda p: f(p + 2))
    t = esp.read_text().splitlines()
    lo = np.array(t[2].split()[1:], float) + 2
    t[2] = f"{len(s.z)} " + " ".join(f"{x:.6f}" for x in lo)
    esp.write_text("\n".join(t) + "\n")
    v.set_structure(s)
    v.add_cube("rho", rho)
    v.add_cube("esp", esp)
    v.potential_surface("rho", "esp")
    m = shown(v, "rho:+")
    q, x = np.asarray(m["mapped"]), np.asarray(m.points)
    ok, out = np.isfinite(q), (x < lo - 1e-3).any(1)
    assert np.abs(q - f(x))[ok].max() < 3e-3 and out.any() and not ok[out].any()


def test_potential_on_the_surface_in_one_step_and_back(v, cubes, tmp_path):
    rho, esp = cubes
    v.set_structure(load_structure(ERL))
    v.add_cube("rho", rho)
    assert "cartoon" in v.pl.actors and v.potential_pair() is None  # a cube does not replace the ribbons
    v.add_cube("esp", esp)
    assert v.fits("rho") and v.potential_pair() == ("rho", "esp")
    v.potential_surface("rho", "esp")
    o = v.objs["rho"]
    assert o["iso"] == 0.002 and o["opacity"] == 0.2 and o["clim"][0] == -o["clim"][1] and not v.objs["esp"]["visible"]
    c = np.asarray(v.pl.actors["rho:+"].mapper.lookup_table.values)
    assert c[0][0] > 200 > c[0][2] and c[-1][2] > 200 > c[-1][0]  # red below zero, blue above
    assert v._fronts["rho:+"] == 0.2
    assert v.pl.actors["rho:+"].prop.opacity == 1.0  # thinned out by pixels, not blended layer on layer
    st = json.loads(json.dumps(v.state()))
    im = v.image(1, transparent=True)
    assert im.shape[2] == 4 and im[0, 0, 3] == 0 and im[..., 3].max() > 0
    v.export_scene(tmp_path / "x.gltf")
    text = (tmp_path / "x.gltf").read_text()
    assert "0.2" in text and v.pl.actors["rho:+"].prop.opacity == 1.0  # a 3D file gets the opacity itself
    v.undo.undo()
    assert v.objs["esp"]["visible"] and v.objs["rho"]["colour_by"] is None
    v.undo.redo()
    w = SceneView()
    w.resize(400, 400)
    try:
        assert w.restore(st) == []
        assert w.bio is not None and w.cartoon == "chain" and w.objs["rho"]["colour_by"] == str(esp) and w._fronts["rho:+"] == 0.2
        assert np.array_equal(w.visible_mask(), v.visible_mask())
        assert np.abs(w.image(1).astype(int) - v.image(1).astype(int)).mean() < 1.0
    finally:
        w.close()


def test_front_only_can_be_chosen_per_layer(v, cubes):
    v.set_structure(load_structure(ERL))
    v.add_cube("rho", cubes[0])
    assert "rho:+" in v._fronts  # over a cartoon: by itself
    v.edit("rho", front=False)
    assert "rho:+" not in v._fronts and v.pl.actors["rho:+"].prop.opacity < 1
    v.set_structure(Structure(v.structure.z, v.structure.xyz))
    v.edit("rho", front=None)
    assert "rho:+" not in v._fronts  # no cartoon
    v.edit("rho", front=True)
    assert "rho:+" in v._fronts
    assert partial({"front": True}) and new_layer()["front"] is None
    with pytest.raises(ValueError):
        partial({"front": "yes"})


def test_a_see_through_front_shows_what_lies_behind_once(v):
    """Two spheres one inside the other in one see-through surface: only the outer one's front may add its colour."""
    from nosgui.scene_cartoon import front_only
    two = pv.Sphere(radius=5, theta_resolution=40, phi_resolution=40) + pv.Sphere(radius=3, theta_resolution=40, phi_resolution=40)
    p = pv.Plotter(off_screen=True, window_size=(200, 200))
    p.set_background("white")
    p.enable_anti_aliasing("ssaa")
    a = p.add_mesh(two, color="black", lighting=False)
    front_only(a, 0.4)
    im = np.asarray(p.screenshot(None, return_img=True))[80:120, 80:120, 0]
    p.close()
    assert im.mean() == pytest.approx(255 * 0.6, abs=12)  # 40 % black over white; four blended layers would give 13 %


def test_the_skin_is_clear_straight_on_and_dense_at_its_rim(v):
    from nosgui.scene_cartoon import front_only
    for parallel in (True, False):
        p = pv.Plotter(off_screen=True, window_size=(300, 300))
        p.set_background("white")
        p.enable_anti_aliasing("ssaa")
        a = p.add_mesh(pv.Sphere(radius=5, theta_resolution=90, phi_resolution=90), color="black", smooth_shading=True)
        p.camera.parallel_projection = parallel
        front_only(a, 0.2)
        im = 1 - np.asarray(p.screenshot(None, return_img=True))[..., 0] / 255.0  # 1: black
        p.close()
        row = im[140:160].mean(0)
        inside = np.flatnonzero(row > 0.1)
        assert im[140:160, 140:160].mean() == pytest.approx(0.2, abs=0.04)
        assert row[inside[0] + 1 : inside[0] + 4].mean() > 0.45 and row[inside[-1] - 3 : inside[-1]].mean() > 0.45


@pytest.mark.parametrize("look", ["Illustrative", "Glossy", "Soft"])
def test_the_skin_draws_in_every_material(v, cubes, look):
    """The unlit one has no normals for the rim: a shader that does not compile would leave the surface out."""
    v.set_structure(load_structure(ERL))
    v.set_atoms_shown("none")
    v.set_cartoon("off")
    v.add_cube("rho", cubes[0])
    v.apply_look(look)
    v.set_theme(render={"outline": False})
    v.edit("rho", iso=0.02, pm=False, opacity=0.3, front=True, outline=False)
    with_it = v.image(1).astype(int)
    v.set_visible("rho", False)
    assert (np.abs(with_it - v.image(1).astype(int)).max(-1) > 8).mean() > 0.03


def test_another_molecules_cube_does_not_fit(v, cubes):
    v.set_structure(load_structure(ZFF))
    v.add_cube("rho", cubes[0])
    assert not v.fits("rho")


def test_a_moved_copys_cube_does_not_fit(v, cubes):
    """As many atoms, elsewhere: another pose of the same protein."""
    s = load_structure(ERL)
    s.xyz = s.xyz + 3.0
    v.set_structure(s)
    v.add_cube("rho", cubes[0])
    assert not v.fits("rho") and not v.same_place("rho")


def test_many_atoms_are_not_drawn_unasked(v, monkeypatch):
    monkeypatch.setattr("nosgui.scene_cartoon.MANY", 100)
    s = load_structure(ERL)
    v.set_structure(Structure(s.z, s.xyz))
    assert not v.visible_mask().any() and any("are not drawn" in t for t in v.said)
    v.set_atoms_shown("all")
    assert v.visible_mask().all()


def test_many_atoms_are_drawn_by_the_graphics_card_and_can_be_worked_with(v, monkeypatch, tmp_path):
    for m in (scene_many, viewer, scene_cartoon, scene_tools):
        monkeypatch.setattr(m, "MANY", 100)
    s = load_structure(ERL)
    v.set_structure(s)
    v.set_atoms_shown("all")
    a, b = v.pl.actors["atoms"], v.pl.actors["bonds"]
    assert scene_many.drawn(a) and scene_many.drawn(b) and shown(v, "atoms").n_points == len(s.z) and shown(v, "bonds").n_points == 2 * len(v._bonds)
    # a click: the nearest atom on the line of sight
    v.pl.render_window.SetSize(400, 400)
    v.pl.reset_camera()
    r = v.pl.renderer
    start, d = scene_many.ray(r, 200, 200)
    i, t = scene_many.hit(np.asarray(s.xyz, float), v.atom_r, start, d)
    if i < 0:  # nothing in the very middle: at an atom then
        r.SetWorldPoint(*s.xyz[7], 1)
        r.WorldToDisplay()
        start, d = scene_many.ray(r, *(p := r.GetDisplayPoint()[:2]))
        i, t = scene_many.hit(np.asarray(s.xyz, float), v.atom_r, start, d)
    else:
        p = 200, 200
    assert v._many_at(*p)[0] == i == v.interact.target(*p)["atom"] and v.interact.hover_text(*p).startswith(s.labels[i])
    v.select_all()
    assert len(v.selected) == len(s.z)
    v.select_none()
    # colours, hidden atoms, other styles
    v.set_colouring("chain")
    assert len({tuple(c) for c in v.atom_rgb()}) == len(set(s.bio.chain.tolist()))
    v.set_colouring("fragment")
    assert len(np.unique(v.fragments())) > 1
    v.hide_atoms(range(50))
    assert shown(v, "atoms").n_points == len(s.z) - 50
    v.set_style("spacefill")
    assert "bonds" not in v.pl.actors or not shown(v, "bonds").n_points
    v.set_style("sticks")
    # 3D files hold triangles, and the view has its own drawing back afterwards
    v.export_scene(tmp_path / "s.gltf")
    assert (tmp_path / "s.gltf").stat().st_size > 10_000 and scene_many.drawn(v.pl.actors["bonds"])
    monkeypatch.setattr(scene_many, "MANY", 1)
    with pytest.raises(ValueError, match="too many for a 3D file"):
        v.export_scene(tmp_path / "t.gltf")
    assert not (tmp_path / "t.gltf").exists()


@pytest.fixture
def few(monkeypatch):
    """100 atoms are many."""
    for m in (scene_many, viewer, scene_cartoon, scene_tools):
        monkeypatch.setattr(m, "MANY", 100)


def test_many_atoms_coloured_by_values(v, few):
    s = load_structure(ERL)
    v.set_structure(s)
    v.set_atoms_shown("all")
    plain = v.image(1)
    v.colour_atoms(np.linspace(-1, 1, len(s.z)), "q")  # ended the program once
    assert scene_many.drawn(v.pl.actors["atoms"]) and (v.image(1) != plain).any()


def test_a_click_finds_the_atom_when_others_are_hidden(v, few):
    s = load_structure(ERL)
    v.set_structure(s)
    v.set_atoms_shown("all")
    v.set_style("spacefill")
    v.hide_atoms(range(50))
    v.pl.render_window.SetSize(400, 400)
    v.pl.reset_camera()
    r = v.pl.renderer
    k = 50 + int(np.argmin(s.xyz[50:] @ np.asarray(v.pl.camera.direction)))  # the atom in front of all others
    r.SetWorldPoint(*s.xyz[k], 1)
    r.WorldToDisplay()
    x, y = r.GetDisplayPoint()[:2]
    assert v._many_at(x, y)[0] == k
    assert v._mesh_at(x, y) is None  # the probe asks for surfaces: an atom's centre is none
    v.set_structure(None)  # nothing is left to point at
    assert v.interact.target(x, y)["kind"] == "empty" and not v.interact.hover_text(x, y)


def test_many_atoms_come_back_with_the_scene(v, few):
    s = load_structure(ERL)
    v.set_structure(Structure(s.z, s.xyz, source=ERL))
    v.set_atoms_shown("all")
    at = np.asarray(v.pl.camera.focal_point)
    assert np.linalg.norm(at - s.xyz.mean(0)) < 15  # the view was framed on nothing until now
    st = v.state()
    v.set_atoms_shown("none")
    v.restore(st)
    assert v.visible_mask().all()


def test_a_clip_set_while_the_surface_is_coarse_stays(v, cubes, monkeypatch):
    monkeypatch.setattr(viewer, "BIG", 5000)
    monkeypatch.setattr(viewer, "MAX_FINE", 4000)
    monkeypatch.setattr(SceneView, "HEAVY", 10)
    v.set_structure(load_structure(ERL))
    v.add_cube("rho", cubes[0])
    v._turning(True)
    assert v._held
    v.set_clip(True)
    v._turning(False)
    assert v.pl.actors["rho:+"].mapper.GetClippingPlanes() is not None


def test_bonds_are_looked_for_when_needed(v, monkeypatch):
    asked, real = [], scene_cartoon.bonds
    monkeypatch.setattr(scene_cartoon, "bonds", lambda s: asked.append(1) or real(s))
    v.style = "spacefill"
    v.set_structure(load_structure(ERL))
    v.set_atoms_shown("all")
    assert not asked
    v.set_style("sticks")
    assert asked == [1] and len(v._bonds) > 300


def test_picking_on_a_heavy_surface(v, cubes, tmp_path):
    """Its own search instead of VTK's picker, which tries every triangle: the same point, value and clip plane."""
    v.set_structure(load_structure(ERL))
    v.set_atoms_shown("none")
    v.add_cube("rho", cubes[0])
    v.edit("rho", iso=0.02, pm=False, colour_by=str(cubes[1]))
    v.pl.render_window.SetSize(400, 400)
    v.pl.reset_camera()
    n = 0
    for clip in (None, (v.pl.camera.direction, v.pl.camera.focal_point)):
        if clip:
            v.set_clip_plane(*clip)
        for x, y in ((200, 200), (170, 230), (230, 190), (5, 5)):
            m = v.pl.actors["rho:+"].GetMapper().GetInput()
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(scene_tools, "HEAVY_PICK", 10**9)
                t = v.interact.target(x, y)
                mp.setattr(scene_tools, "HEAVY_PICK", 10)
                a = v.interact.target(x, y)
                lobes = v.objs["rho"].pop("lobes")  # as an .obj surface: by its triangles
                b = v.interact.target(x, y)
                v.objs["rho"]["lobes"] = lobes
            assert t["kind"] == a["kind"] == b["kind"] and v._trees["rho:+"][0] is m
            if t["kind"] == "surface":
                n += 1
                assert np.allclose(b["at"], t["at"], atol=1e-3) and np.allclose(a["at"], t["at"], atol=0.3) and a["point"] == -1
                assert v.interact.value(a) == pytest.approx(v.interact.value(t), abs=0.01) and abs(v.interact.value(b) - v.interact.value(t)) < 1e-9
    assert n > 3


def test_big_cubes_keep_a_thinned_out_grid(v, cubes, monkeypatch):
    rho, esp = cubes
    small = load_grids(rho)[2]
    monkeypatch.setattr(viewer, "BIG", 5000)
    monkeypatch.setattr(viewer, "MAX_FINE", 4000)
    c, g, fine = load_grids(rho)
    assert fine.point_data["values"].dtype == np.float32 and g.n_points < fine.n_points / 5
    assert np.allclose(g.bounds[::2], fine.bounds[::2]) and np.allclose(g["values"][:5], fine.sample_over_line(*g.points[[0, 4]], resolution=4)["values"], atol=1e-6)
    v.set_structure(load_structure(ERL))
    v.HEAVY = 100
    v.add_cube("rho", rho)
    v.add_cube("esp", esp)
    v.potential_surface("rho", "esp")
    full, m = shown(v, "rho:+").n_cells, v.pl.actors["rho:+"].mapper
    clim = m.scalar_range
    v._turning(True)
    assert 0 < shown(v, "rho:+").n_cells < full / 2 and v.pl.actors["rho:+"].mapper.scalar_range == clim  # coarser while the camera moves
    v._turning(False)
    assert v.pl.actors["rho:+"].mapper is m  # and nothing is sent to the graphics card again
    assert shown(v, "rho:+").n_cells == full and small.n_points >= fine.n_points


def test_not_enough_memory_is_said_plainly(cubes, monkeypatch):
    from nosgui import cube as C

    def no(*a, **k):
        raise MemoryError
    monkeypatch.setattr(C, "_read_text", no)
    with pytest.raises(ValueError, match="memory.*coarser"):
        C.read_cube(cubes[0])


# ---- in the window ---------------------------------------------------------------------------------------------------
def test_open_a_protein_and_its_two_cubes(make, cubes, tmp_path):  # noqa: F811
    for f in (ERL, *cubes):
        shutil.copy(f, tmp_path)
    w = make()
    w.open_path(tmp_path / cubes[0].name)  # in the "wrong" order: the density first
    assert wait(lambda: w.scene is not None and len(w.scene.objs) == 1)
    w.open_path(tmp_path / ERL.name)
    assert wait(lambda: w.scene.bio is not None)
    assert len(w.scene.objs) == 1 and w.scene.molecule_shown()  # it stays: made for the same atoms
    w.open_path(tmp_path / cubes[1].name)
    assert wait(lambda: len(w.scene.objs) == 2)
    assert w.banner.tag == "potential" and not w.banner.isHidden()
    w.banner.button.click()
    rho = next(o for k, o in w.scene.objs.items() if "rho" in o["path"])
    assert rho["colour_by"] and w.banner.isHidden()
    esp = next(iter(w.tree.items_for(tmp_path / cubes[1].name)))
    assert esp.checkState(0).value == 0
    assert w.scene.structure.source == tmp_path / ERL.name


def open_all(w, *paths):
    for p in paths:
        w.open_path(p)
        assert wait(lambda: w.scene is not None and not w.reading and (p.suffix != ".cube" or any(Path(o["path"]) == p for o in w.scene.objs.values())))


def test_another_pose_hides_the_surface_and_says_so(make, cubes, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("nosgui.app_scene.ASYNC_BYTES", 0)  # every cube is read in a thread, as large ones are
    pose = tmp_path / "pose.pdb"
    pose.write_text("\n".join(chain(" ", 3.0, [l for l in ERL.read_text().splitlines() if l.startswith(("ATOM", "HETATM"))])) + "\n")
    for f in (ERL, *cubes):
        shutil.copy(f, tmp_path)
    w = make()
    open_all(w, tmp_path / ERL.name, *(tmp_path / c.name for c in cubes))
    assert wait(lambda: w.banner.tag == "potential")
    w.banner.button.click()
    w.scene.undo.undo()  # the potential is shown again: so is its tick
    assert all(next(iter(w.tree.items_for(tmp_path / c.name))).checkState(0).value == 2 for c in cubes)
    open_all(w, pose)
    assert not w.scene.objs and "were hidden" in w.statusBar().currentMessage()
    w.open_path(tmp_path / cubes[0].name)
    assert wait(lambda: w.banner.tag == "foreign") and "other places" in w.banner.text.text()


def test_opened_together_they_belong_together(make, cubes, tmp_path, monkeypatch):  # noqa: F811
    """While another structure is shown, the cubes named first; and beside a structure that cannot be read."""
    monkeypatch.setattr("nosgui.app_scene.ASYNC_BYTES", 0)
    for f in (ERL, ZFF, *cubes):
        shutil.copy(f, tmp_path)
    w = make()
    open_all(w, tmp_path / ZFF.name)
    files = [tmp_path / c.name for c in cubes]
    w.open_together([*files, tmp_path / ERL.name])
    assert wait(lambda: len(w.scene.objs) == 2 and w.banner.tag == "potential")
    assert set(w.owner.values()) == {str((tmp_path / ERL.name).resolve())}
    w.tree.set_checked(files[1], False)
    w.display({"kind": "cube", "path": files[1], "label": "", "structure": w.shown_structure()}, on=False)
    assert w.banner.isHidden()  # one of the two is gone: so is the offer
    w._clear_view()
    (tmp_path / "bad.pdb").write_text("words\n")
    open_all(w, tmp_path / ERL.name)
    w.open_together([files[0], tmp_path / "bad.pdb"])
    assert wait(lambda: len(w.scene.objs) == 1)
    assert "Could not read bad.pdb" in w.banner.text.text() and set(w.owner[k] for k in w.scene.objs) == {str((tmp_path / ERL.name).resolve())}


def test_leaving_one_proteins_cubes_keeps_the_others(v, cubes):
    """Both were read ahead; the view is still empty."""
    for c in cubes:
        v.preload(c)
    v.unread([cubes[0]])
    assert not v.cached(cubes[0]) and v.cached(cubes[1])


def test_calculating_from_a_protein(make, tmp_path):  # noqa: F811
    from nosgui.checks import file_doubt
    shutil.copy(ERL, tmp_path)
    w = make()
    open_all(w, tmp_path / ERL.name)
    assert "no hydrogen atoms" in w._view_molecule()[1]
    p = tmp_path / "p.cif"
    p.write_text(RIBO.read_text() + "_cell.length_a 90.0\n")  # the Protein Data Bank's files have a cell too
    assert "not the CIF of a crystal structure" in file_doubt(p) and not file_doubt(EPOXIDE)


def test_a_crystals_task_is_not_offered_the_protein(make, tmp_path):  # noqa: F811
    shutil.copy(RIBO, tmp_path)
    w = make()
    w.open_path(tmp_path / RIBO.name)
    assert wait(lambda: w.scene is not None and w.scene.bio is not None)
    w.show_workflow("tsc_hkl")
    assert RIBO.name not in w.task_banner.text.text()


def test_a_cube_read_ahead_is_not_read_twice(v, cubes, monkeypatch):
    """The window reads both cubes in threads; drawing the first one must not throw the second away."""
    rho, esp = cubes
    v.set_structure(load_structure(ERL))
    v.preload(rho)
    v.preload(esp)
    v.add_cube("rho", rho)
    assert v.cached(esp)
    monkeypatch.setattr(viewer, "load_grids", None)  # reading again would fail
    v.add_cube("esp", esp)
    v.remove("esp")
    v.remove("rho")
    assert not v._grids  # and nothing is kept for good
