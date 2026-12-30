"""Disorder: which atoms belong to one site, which stand in for which, the parts in the 3D view and compared."""
import math, os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest

from nosgui import crystal as X, disorder as D
from nosgui.structure import Structure, bonds, load_structure
from test_app import finished, make, needs_dll, wait  # noqa: F401 (make is a fixture)
from test_worker import REPO

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
THPP, ZP2 = REPO / "tests/disorder/thpp.cif", REPO / "tests/Hybrid/ZP2.cif"
needs_repo = pytest.mark.skipif(not THPP.is_file(), reason="no NoSpherA2 clone")

HEAD = """data_x
_cell_length_a 20
_cell_length_b 20
_cell_length_c 20
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_space_group_symop_operation_xyz
x,y,z
{ops}loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_disorder_assembly
_atom_site_disorder_group
"""


def crystal(tmp_path, atoms, ops=""):
    """atoms: (label, element, x, y, z in Å of a 20 Å cube, occupancy, assembly, part)"""
    p = tmp_path / "x.cif"
    p.write_text(HEAD.format(ops=ops) + "".join(f"{l} {e} {x / 20:.6f} {y / 20:.6f} {z / 20:.6f} {o} {a} {g}\n" for l, e, x, y, z, o, a, g in atoms))
    return X.read_crystal(p)


# two ordered carbons, each with an oxygen on two places: independent sites that use the same PART numbers
TWO = [("C1", "C", 5, 5, 5, 1, ".", "."), ("C2", "C", 6.5, 5, 5, 1, ".", "."),
       ("O1A", "O", 4.4, 6.2, 5, 0.7, ".", 1), ("O1B", "O", 4.4, 3.8, 5, 0.3, ".", 2),
       ("O2A", "O", 7.1, 6.2, 5, 0.4, ".", 1), ("O2B", "O", 7.1, 3.8, 5, 0.6, ".", 2)]


def labels(c, part):
    s, o = X.complete_molecules(c, part)
    return {c.labels[i] for i in o.atom}


def test_independent_sites_with_the_same_part_numbers(tmp_path):
    c = crystal(tmp_path, TWO)
    assert X.sites(c) == [{1: [2], 2: [3]}, {1: [4], 2: [5]}]
    assert [p for p, _ in X.part_choices(c)] == [(0, 1), (0, 2), (1, 1), (1, 2)]
    assert X.part_choices(c)[0][1] == "PART 1, 70% (O1A)"
    assert labels(c, (0, 2)) == {"C1", "C2", "O1B", "O2B"}  # the other site: its most occupied part, never both or none
    assert labels(c, [1, 1]) == {"C1", "C2", "O1A", "O2A"}  # a list, as a saved scene has it
    # the same occupancies: refined together, one site
    c = crystal(tmp_path, [a[:5] + (0.7 if a[7] == 1 else 0.3,) + a[6:] if a[7] != "." else a for a in TWO])
    assert X.sites(c) == [{1: [2, 4], 2: [3, 5]}] and labels(c, 2) == {"C1", "C2", "O1B", "O2B"}


def test_assemblies_of_the_file_decide(tmp_path):
    c = crystal(tmp_path, [a[:6] + ("A" if a[0].startswith("O1") else "B", a[7]) if a[7] != "." else a for a in TWO])
    assert X.sites(c) == [{1: [2], 2: [3]}, {1: [4], 2: [5]}]


def test_parts_do_not_bond_to_each_other(tmp_path):
    c = crystal(tmp_path, [("C1", "C", 5, 5, 5, 1, ".", "."), ("C2A", "C", 6.5, 5, 5, .5, ".", 1), ("C2B", "C", 6.4, 5.6, 5, .5, ".", 2)])
    s, o = X.complete_molecules(c)
    assert bonds(s).tolist() == [[0, 1], [0, 2]] and set(o.mol) == {0}


def test_no_contact_between_two_parts_of_one_place(tmp_path):
    atoms = [("O1", "O", 5, 5, 5, .5, ".", 1), ("O2", "O", 7, 5, 5, .5, ".", 2)]
    for part, n in (((1, 2), 0), ((".", "."), 1)):
        c = crystal(tmp_path, [(*a[:7], q) for a, q in zip(atoms, part)])
        assert len(X.short_contacts(*X.complete_molecules(c))) == n


def test_a_negative_part_does_not_bond_to_its_symmetry_copies(tmp_path):
    near = [("C1", "C", 0.3, 0, 0, .5, ".", -1), ("O1", "O", 1.6, 0, 0, .5, ".", -1)]
    c = crystal(tmp_path, near, "-x,-y,-z\n")
    assert len(X.complete_molecules(c)[0].z) == 2
    s, _ = X.unit_cell(c)
    assert len(s.z) == 4 and len(bonds(s)) == 2
    c = crystal(tmp_path, [(*a[:7], ".") for a in near], "-x,-y,-z\n")  # an ordered molecule still grows over the centre
    assert len(X.complete_molecules(c)[0].z) == 4


@needs_repo
def test_matching_thpp():
    c = X.read_crystal(THPP)
    k = D.Comparison(c, 1, 2)
    assert {c.labels[i]: c.labels[j] for i, j in k.pairs} == {"C6": "C6A", "C7A": "C7B", "H6A": "H6AA", "H6B": "H6AB", "H7AA": "H7BA", "H7AB": "H7BB"}
    assert not k.only_a and not k.only_b and len(k.partner) == 26
    i, j = c.labels.index("C6"), c.labels.index("C6A")
    assert k.shift[i] == pytest.approx(np.linalg.norm((c.frac[i] - c.frac[j]) @ c.A.T))
    row = next(r for r in k.geometry() if r["a"] == "C6–C7A")
    assert row["b"] == "C6A–C7B" and row["diff"] == pytest.approx(row["vb"] - row["va"]) and 1.4 < row["va"] < 1.6
    assert k.laid_on() is None and k.rms()[1] is None  # two carbons do not fix an orientation
    assert k.free_energy(100) == pytest.approx(8.31446e-3 * 100 * math.log(k.occupancy["a"] / k.occupancy["b"]), rel=1e-4)


def test_substitution_and_missing_atoms(tmp_path):
    c = crystal(tmp_path, [("C1", "C", 5, 5, 5, 1, ".", "."), ("Cl1", "Cl", 6.74, 5, 5, .5, ".", 1), ("Br1", "Br", 6.9, 5, 5, .5, ".", 2),
                           ("O9", "O", 5, 6.3, 5, .5, ".", 2)])
    k = D.Comparison(c, 1, 2)
    assert k.pairs == [(1, 2)] and k.only_a == [] and k.only_b == [3]
    assert any(r["a"] == "" and "O9" in r["b"] for r in k.geometry())


def test_superpose_undoes_a_rotation_without_mirroring():
    x = np.random.default_rng(1).normal(size=(6, 3))
    a = 0.7
    r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    R, t, rms = D.superpose(x @ r.T + [1, 2, 3], x)
    assert rms < 1e-12 and np.allclose(R, r.T)
    assert D.superpose(x * [1, 1, -1], x)[2] > 0.1  # a mirror image is not the same shape


@needs_repo
def test_results_come_back_by_position_in_any_order():
    c = X.read_crystal(THPP)
    m = D.Molecule(c, 2)
    order = np.random.default_rng(0).permutation(len(m.atom))
    v = m.values(len(c.z), (m.structure.xyz / D.ANGSTROM)[order], m.atom[order].astype(float))
    assert np.array_equal(v[m.atom], m.atom) and np.isnan(v[c.labels.index("C6")])
    with pytest.raises(ValueError, match="positions"):
        D.Molecule(c, 1).values(len(c.z), m.structure.xyz / D.ANGSTROM, np.zeros(len(m.atom)))


@needs_repo
def test_the_3d_view_draws_parts_faintly_coloured_and_joined():
    from nosgui.viewer import SceneView
    v = SceneView()
    v.set_structure(load_structure(THPP))
    assert v.x_part.count() == 3 and not v.x_ghosts.isEnabled() and v.x_compare.isEnabled()
    v.set_colouring("part")
    rgb, part = v.atom_rgb(), v.crystal.part[v.origin.atom]
    assert len({tuple(x) for x in rgb}) == 3 and all(len({tuple(x) for x in rgb[part == p]}) == 1 for p in (0, 1, 2))
    v.x_part.setCurrentIndex(1)
    v.x_ghosts.setChecked(True)
    assert v.part == 1 and "ghosts" in v.pl.actors and len(v.structure.z) == 26  # the structure itself stays the part
    state = v.state()
    v.set_ghosts(False)
    assert "ghosts" not in v.pl.actors
    v.restore(state)
    assert v.ghosts and "ghosts" in v.pl.actors and v.colouring == "part"
    v.mark_parts(D.Comparison(v.crystal, 1, 2).pairs)
    assert "part-lines" in v.pl.actors
    v.set_structure(load_structure(ZP2))
    assert "part-lines" not in v.pl.actors
    v.mark_parts(overlay=D.Comparison(v.crystal, 1, 2).laid_on())
    assert "part-overlay" in v.pl.actors
    v.close()


@needs_dll
@needs_repo
def test_compare_parts_from_cif_to_table_and_map(make, tmp_path):
    shutil.copy(THPP, tmp_path)
    w = make()
    w.load_structure(tmp_path / "thpp.cif")
    assert wait(lambda: w.scene.crystal is not None)
    w.scene.x_part.setCurrentIndex(1)
    w.scene.x_compare.click()
    v = w._disorder_views()[0]
    assert w.scene.part is None and v.parts() == (1, 2) and v.atoms.model.rows[0]["b"] and not v.diff.isEnabled()
    v.colour.setCurrentText("Distance between the parts / Å")
    assert np.nanmax(w.scene.atom_values) == pytest.approx(max(v.cmp.shift.values()))
    v.lines.setChecked(True)
    assert "part-lines" in w.scene.pl.actors
    assert w.scene.atom_title == "Distance / Å"  # fits the narrow colour bar
    w.scene.set_crystal_view("cell")  # the lines join the atoms the file lists: not in the whole cell
    assert wait(lambda: "building" not in w.scene.pl.actors) and "part-lines" not in w.scene.pl.actors
    w.scene.set_crystal_view("molecules")
    assert "part-lines" in w.scene.pl.actors
    v.method.setCurrentIndex(v.method.findData("hf"))
    v.basis.setCurrentIndex(v.basis.findData("sto-3g"))
    v.points.setChecked(True)
    v.run.click()
    assert not v.run.isEnabled() and "7 runs" in v.state.text()
    assert finished(w, 7), [(j["title"], j["status"]) for j in w.queue.jobs]
    assert [j["status"] for j in w.queue.jobs] == ["done"] * 7, [(j["title"], j["status"], j.get("error")) for j in w.queue.jobs]
    assert v.run.isEnabled() and v.diff.isEnabled() and not v.over.isEnabled()
    ga, gb = v.got["a"], v.got["b"]
    assert ga["energy"] < -780 and abs(ga["energy"] - gb["energy"]) < 0.2 and ga["gap"] > 1
    rows = v.atoms.model.rows
    assert abs(sum(r["qa"] for r in rows)) < 0.02 and abs(sum(r["qb"] for r in rows)) < 0.02  # both molecules are neutral
    r = next(r for r in rows if r["a"] == "C6")
    assert r["dq"] == pytest.approx(r["qb"] - r["qa"]) and r["dq"] != 0
    cc = next(r for r in v.bonds.model.rows if r["a"] == "C6–C7A")
    assert 0.15 < cc["rhoa"] < 0.35 and 0.15 < cc["rhob"] < 0.35
    v.colour.setCurrentText("Charge difference / e")
    assert np.isfinite(w.scene.atom_values).all()
    v.diff.click()
    assert wait(lambda: any(o["kind"] == "cube" for o in w.scene.objs.values()))
    # again: the wavefunctions are used as they are
    v.run.click()
    assert finished(w, 12) and len(w.queue.jobs) == 12
    # and on to the refinement
    v.tsc.click()
    p = w.current_panel()
    assert p.wf["id"] == "tsc_disorder" and p.files["cif"].endswith("thpp.cif")
    assert [x["parts"] for x in p.values()["frag"]] == ["0,1", "0,2"]


@needs_dll
@needs_repo
def test_own_wavefunctions_are_checked_and_read(make, tmp_path):
    from nosgui.workflow import EXAMPLES
    for f in (EXAMPLES / "disorder_zp2").iterdir():
        shutil.copy(f, tmp_path)
    w = make()
    w.load_structure(tmp_path / "ZP2.cif")
    assert wait(lambda: w.scene.crystal is not None)
    w.compare_parts()
    v = w._disorder_views()[0]
    a, b = tmp_path / "ZP2_part1.gbw", tmp_path / "ZP2_part2.gbw"
    v.use_files({1: str(b), 2: str(a)})
    assert "cannot be used for PART 1" in v.state.text() and not v.own
    v.use_files({1: str(a), 2: str(b)})
    assert v.own and not v.method.isEnabled() and v.over.isEnabled()
    v.run.click()
    assert finished(w, 3) and [j["status"] for j in w.queue.jobs] == ["done"] * 3
    assert np.nansum(v.got["a"]["q"]) == pytest.approx(np.nansum(v.got["b"]["q"]), abs=0.05) and v.diff.isEnabled()


# CF3 on three places, the second the most occupied
CF3 = [("C1", "C", 5, 5, 5, 1, ".", "."), ("C2", "C", 6.5, 5, 5, 1, ".", "."),
       *((f"F{n + 1}{'ABC'[p]}", "F", 7, 5 + 1.25 * math.cos(a), 5 + 1.25 * math.sin(a), (0.3, 0.5, 0.2)[p], ".", p + 1)
         for p in range(3) for n in range(3) for a in [2 * math.pi * n / 3 + 0.7 * p]),
       ("H1", "H", 4.6, 6, 5, 1, ".", "."), ("H2", "H", 4.6, 4.5, 5.9, 1, ".", "."), ("H3", "H", 4.6, 4.5, 4.1, 1, ".", ".")]


def test_dusk_and_hirshfeld_get_one_part_and_dusk_follows_the_choice(make, tmp_path):
    c = crystal(tmp_path, CF3)
    fluorines = lambda s: s.xyz[s.z == 9]
    want = {p: fluorines(X.complete_molecules(c, p)[0]) for p in (1, 2, 3)}
    w = make()
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None) and w.scene.part is None
    o = w.show_workflow("dusk")
    assert np.allclose(fluorines(o.structure()), want[2]) and "8 atoms from x.cif, one molecule, PART 2, 50%" in o.slot_label.text()
    asu = load_structure(w.scene.hirshfeld_inputs(tmp_path / "hs")[0])
    assert np.allclose(fluorines(asu), want[2], atol=1e-3)  # the same one
    assert not w.dusk_use.isVisibleTo(o)
    w.scene.x_part.setCurrentIndex(2)  # PART 2 by name: what DUSK has
    assert w.scene.part == 2 and not w.dusk_use.isVisibleTo(o)
    w.scene.x_part.setCurrentIndex(1)
    assert w.dusk_use.isVisibleTo(o)
    w.dusk_use.click()
    assert np.allclose(fluorines(o.structure()), want[1]) and "PART 1, 30%" in o.slot_label.text() and not w.dusk_use.isVisibleTo(o)


def test_a_wavefunction_of_the_user_is_not_compared_with_one_of_dusk(tmp_path, monkeypatch):
    from nosgui.disorder_view import DisorderView
    c = crystal(tmp_path, CF3)
    v = DisorderView(tmp_path / "x.cif")
    assert v.parts() == (2, 1)
    dusk3 = v.wavefunction(3)
    dusk3.parent.mkdir(exist_ok=True)
    for f in (tmp_path / "a.gbw", tmp_path / "b.gbw", dusk3):
        f.write_text("")
    monkeypatch.setattr(D, "read_energy", lambda f: {"energy": -377.1 if f == dusk3 else -370.7, "gap": 1.0})
    v.own = {2: str(tmp_path / "a.gbw"), 1: str(tmp_path / "b.gbw")}
    v.refresh()
    assert v.run.isEnabled() and v.got["a"]["energy"] == v.got["b"]["energy"] == -370.7
    v.b.setCurrentIndex(v.b.findData(3))
    assert v.parts() == (2, 3) and v.got["b"]["energy"] is None and v.got["b"]["gap"] is None
    assert not v.run.isEnabled() and not v.diff.isEnabled() and not v.tsc.isEnabled() and v.files.isEnabled()
    assert "PART 3 has no wavefunction of yours" in v.state.text()
    v.own = {}
    v.refresh()
    assert v.run.isEnabled() and v.method.isEnabled() and "“Calculate both parts”" in v.state.text()


def pick_task(w, xyz):
    """A task with an atom field whose own structure is an .xyz (no library needed)."""
    w.workflows["pick"] = {"id": "pick", "title": "Pick", "summary": "s", "when": "w", "group": "Tools", "order": 1,
                           "inputs": [{"key": "mol", "label": "Molecule", "ext": [".xyz"], "structure": True, "flag": "-m"}],
                           "options": [{"key": "atoms", "label": "Atoms", "type": "atoms", "flag": "-atoms"}], "outputs": []}
    p = w.show_workflow("pick")
    p.set_input("mol", str(xyz))
    assert wait(lambda: w.shown_structure() == str(xyz.resolve()) and p.labels)
    return p, p.findChild(QtWidgets.QLineEdit, "option_atoms")


def test_an_atom_clicked_in_a_disordered_crystal_is_that_atom_of_the_tasks_molecule(make, tmp_path):
    s, o = X.complete_molecules(c := crystal(tmp_path, CF3), 2)
    order = [7, 0, 3, 1, 4, 2, 6, 5]  # as another program may write it
    X.write_xyz(Structure(s.z[order], s.xyz[order]), tmp_path / "wfn.xyz")
    own = [c.labels[a] for a in o.atom[order]]
    w = make()
    p, edit = pick_task(w, tmp_path / "wfn.xyz")
    edit.setText("F1B")  # not known yet
    assert "F1B is not an atom" in p.problems()[0]
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None and p.labels == own)
    assert edit.text() == "F1B" and p.values["atoms"] == [own.index("F1B")] and not p.problems()
    edit.setText("")
    for part in (None, 2):  # every part drawn, or the molecule's alone
        w.scene.set_crystal_view(part=part)
        w.start_pick(p)
        for name in ("C2", "F2B", "H1"):
            w.scene.click_atom(w.scene.atom_labels().index(name))
        assert p.values["atoms"] == [own.index(n) for n in ("C2", "F2B", "H1")] and edit.text() == "C2, F2B, H1"
        assert len(w.scene.halo) == 3
        w.stop_pick()
        edit.setText("")
    w.scene.set_crystal_view(part=1)  # its fluorines are not in the molecule
    w.start_pick(p)
    w.scene.select_atoms([w.scene.atom_labels().index(n) for n in ("C1", "F1A")])
    w.banner.extra.click()
    assert p.values["atoms"] == [own.index("C1")] and "F1A was not taken: wfn.xyz" in w.banner.text.text()


def test_a_symmetry_copy_is_its_own_atom_of_the_tasks_molecule(make, tmp_path):
    c = crystal(tmp_path, [("C1", "C", 0.6, 0.4, 0, 1, ".", "."), ("O1", "O", 1.4, 1.3, 0.3, 1, ".", ".")], "-x,-y,-z\n")
    s, o = X.complete_molecules(c)
    assert len(s.z) == 4
    X.write_xyz(Structure(s.z, s.xyz), tmp_path / "wfn.xyz")
    w = make()
    p, edit = pick_task(w, tmp_path / "wfn.xyz")
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    w.start_pick(p)
    copy = int(np.flatnonzero((o.op == 1) & (o.atom == 1))[0])
    w.scene.click_atom(copy)
    assert p.values["atoms"] == [copy] and w.scene.halo == [copy] and edit.text() == "O1_2_555"
    edit.setText("O1, o1_2_555")
    assert p.values["atoms"] == [1, copy] and not p.problems()


def test_no_atom_is_picked_before_the_task_has_a_molecule(make, tmp_path):
    s, _ = X.complete_molecules(c := crystal(tmp_path, CF3), 1)
    X.write_xyz(s, tmp_path / "wfn.xyz")
    w = make()
    p, edit = pick_task(w, tmp_path / "wfn.xyz")
    p.set_input("mol", "")
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    w.start_pick(p)
    w.scene.click_atom(w.scene.atom_labels().index("H1"))  # atom 12 of the CIF, 6 of the molecule
    assert p.values["atoms"] == [] and "has no molecule yet" in w.banner.text.text() and w.scene.halo == []
    w.stop_pick()
    QTest.keyClicks(edit, "H1")  # typed instead: read again by its name once the molecule is known
    p.set_input("mol", str(tmp_path / "wfn.xyz"))
    assert wait(lambda: p.labels_of) and edit.text() == "H1" and p.values["atoms"] == [] and "H1 is not an atom" in p.problems()[0]
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: p.values["atoms"] == [5]) and edit.text() == "H1" and not p.problems()


def test_an_atom_of_an_unrelated_structure_is_refused(make, tmp_path):
    (tmp_path / "own.xyz").write_text("3\n\nO 0 0 0\nH 0.76 0.59 0\nH -0.76 0.59 0\n")
    (tmp_path / "turned.xyz").write_text("3\n\nH 0.76 0.59 0\nH -0.76 0.59 0\nO 0 0 0\n")
    (tmp_path / "other.xyz").write_text("5\n\n" + "".join(f"C {3 + 1.4 * n} 9 0\n" for n in range(5)))
    w = make()
    p, edit = pick_task(w, tmp_path / "own.xyz")
    edit.setText("O1")
    w.load_structure(tmp_path / "other.xyz")
    assert wait(lambda: len(w.scene.structure.z) == 5)
    assert edit.text() == "O1" and p.values["atoms"] == [0]  # the field still speaks of its own molecule
    w.start_pick(p)
    w.scene.click_atom(4)
    assert p.values["atoms"] == [0] and "C5 was not taken: own.xyz" in w.banner.text.text() and w.scene.halo == []
    w.banner.extra.click()
    assert w.banner.extra.text() == "Show own.xyz" and wait(lambda: len(w.scene.structure.z) == 3)
    assert w.picking is p and w.banner.extra.text() == "Use selection"  # picking goes on
    w.load_structure(tmp_path / "turned.xyz")
    assert wait(lambda: w.scene.structure.z[0] == 1)
    edit.setText("")
    w.scene.click_atom(2)
    assert p.values["atoms"] == [0] and edit.text() == "O3"  # the oxygen, by the label seen
    (tmp_path / "bad.xyz").write_text("5\n\nC 0 0 0\n")
    p.set_input("mol", str(tmp_path / "bad.xyz"))  # nothing to compare with: the number in the file shown, with a warning
    assert wait(lambda: p.labels_of is None)
    assert w.picking is None and "bad.xyz" in w.banner.text.text()  # its message took the place of the picking one
    w.start_pick(p)
    w.scene.click_atom(1)
    assert p.values["atoms"] == [0, 1] and "bad.xyz cannot be read here" in w.banner.text.text()
    p.set_input("mol", str(tmp_path / "own.xyz"))
    assert wait(lambda: p.labels_of)
    w.stop_pick()
    p.set_option("atoms", [42])
    assert "Atom 43 does not exist: own.xyz has 3 atoms." in p.problems() and not p.run_btn.isEnabled()


def test_nothing_to_compare_says_so(make, tmp_path):
    w = make()
    assert not w.compare_parts()
    assert not w._disorder_views()


def charges(path, s, q):
    """A table of charges (-partition's .xyzq) of the atoms of s."""
    path.write_text(f"{len(q)}\nMBIS\n" + "".join(f"{l} {x} {y} {z} {v}" + " 0" * 9 + "\n" for l, (x, y, z), v in
                                                zip(s.labels, s.xyz / D.ANGSTROM, q)))
    return path


def closed(w, v):
    w.results.removeTab(w.results.indexOf(v), delete=True)
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)


def test_a_tables_values_and_rows_find_its_own_atoms_in_a_disordered_crystal(make, tmp_path):
    s, o = X.complete_molecules(c := crystal(tmp_path, CF3), 2)
    order = [7, 0, 3, 1, 4, 2, 6, 5]
    own = Structure(s.z[order], s.xyz[order])
    X.write_xyz(own, tmp_path / "wfn.xyz")
    names, q = [c.labels[a] for a in o.atom[order]], np.arange(8) / 10 - 0.3
    w = make()
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    v = w.open_view({"kind": "charges", "path": charges(tmp_path / "a.xyzq", own, q), "structure": str(tmp_path / "wfn.xyz")})
    v.colour.setChecked(True)
    for part, n in ((None, 8), (2, 8), (1, 5)):  # every part drawn, its own part alone, another part: the ordered atoms
        w.scene.set_crystal_view(part=part)  # the colours follow
        assert wait(lambda: w.scene.atom_values is not None) and v.colour.isChecked()
        got = {l: x for l, x in zip(w.scene.atom_labels(), w.scene.atom_values) if not np.isnan(x)}
        assert got == pytest.approx({l: x for l, x in zip(names, q) if l in w.scene.atom_labels()}) and len(got) == n
    w.scene.set_crystal_view(part=None)
    v.atomsSelected.emit([names.index("F2B")])
    assert [w.scene.atom_labels()[i] for i in w.scene.halo] == ["F2B"]


def test_a_table_does_not_act_on_another_molecule(make, tmp_path):
    (tmp_path / "own.xyz").write_text("3\n\nO 0 0 0\nH 0.76 0.59 0\nH -0.76 0.59 0\n")
    (tmp_path / "turned.xyz").write_text("3\n\nH 0.76 0.59 0\nH -0.76 0.59 0\nO 0 0 0\n")
    (tmp_path / "other.xyz").write_text("3\n\nN 3 9 0\nC 4.2 9 0\nH 5.3 9 0\n")
    w = make()

    def show(name):
        w.load_structure(tmp_path / name)
        assert wait(lambda: w.shown_structure() == str((tmp_path / name).resolve()))
    show("own.xyz")
    v = w.open_view({"kind": "charges", "path": charges(tmp_path / "a.xyzq", load_structure(tmp_path / "own.xyz"), [-0.8, 0.5, 0.3])})
    v.colour.setChecked(True)
    assert list(w.scene.atom_values) == [-0.8, 0.5, 0.3]
    show("turned.xyz")  # the same molecule in another order
    assert list(w.scene.atom_values) == [0.5, 0.3, -0.8] and v.colour.isChecked()
    v.atomsSelected.emit([0])
    assert w.scene.halo == [2]
    show("other.xyz")  # as many atoms
    assert w.scene.atom_values is None and not v.colour.isChecked()
    v.atomsSelected.emit([0])
    assert w.scene.halo == [] and "This table was made for own.xyz. other.xyz, shown now" in w.banner.text.text()
    w.banner.hide()
    v.colour.setChecked(True)
    assert w.scene.atom_values is None and not v.colour.isChecked() and w.banner.button.text() == "Show own.xyz"
    w.banner.button.click()
    assert wait(lambda: w.shown_structure() == str((tmp_path / "own.xyz").resolve()))
    v.colour.setChecked(True)
    assert w.scene.atom_values is not None


def test_colours_and_marks_go_with_their_table(make, tmp_path):
    (tmp_path / "own.xyz").write_text("3\n\nO 0 0 0\nH 0.76 0.59 0\nH -0.76 0.59 0\n")
    w = make()
    w.load_structure(tmp_path / "own.xyz")
    assert wait(lambda: w.scene.structure is not None)
    s = w.scene.structure
    a, b = (w.open_view({"kind": "charges", "path": charges(tmp_path / f"{n}.xyzq", s, q)}) for n, q in (("a", [-0.8, 0.4, 0.4]), ("b", [-0.6, 0.3, 0.3])))
    a.colour.setChecked(True)
    b.colour.setChecked(True)  # one table at a time
    assert not a.colour.isChecked() and w.scene.atom_values[0] == -0.6
    a.atomsSelected.emit([1])
    closed(w, a)
    assert w.scene.atom_values is not None and w.scene.halo == []  # b's colours stay, a's mark goes
    b.atomsSelected.emit([0])
    again = w.open_view({"kind": "charges", "path": tmp_path / "b.xyzq"})  # a rerun: the table is replaced
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert w.scene.atom_values is None and w.scene.halo == [] and not again.colour.isChecked()
    again.colour.setChecked(True)
    w.scene.m_colour.setCurrentIndex(0)  # Display > Colour: Element
    assert w.scene.atom_values is None and not again.colour.isChecked() and w._coloured is None


def test_dipole_arrows_start_at_the_tables_own_atoms(make, tmp_path):
    from nosgui.views import dipoles_view
    (tmp_path / "own.xyz").write_text("2\n\nO 0 0 0\nH 0.97 0 0\n")
    (tmp_path / "turned.xyz").write_text("2\n\nH 0.97 0 0\nO 0 0 0\n")
    (tmp_path / "other.xyz").write_text("2\n\nN 3 9 0\nC 4.2 9 0\n")
    w = make()
    v = dipoles_view([{"element": "O", "atom": 1, "dipole": [0, 0, 1]}, {"element": "H", "atom": 2, "dipole": [0, 0.1, 0]}])
    w.view_for = lambda o: v
    w.load_structure(tmp_path / "turned.xyz")
    assert wait(lambda: w.scene.structure is not None)
    w.open_view({"kind": "log", "path": tmp_path / "x.log", "structure": str(tmp_path / "own.xyz")})
    v.arrows.setChecked(True)
    assert wait(lambda: "Atomic dipole arrows" in w.scene.keys(), 20000) and v.arrows.isChecked()  # once own.xyz has been read
    assert not w.banner.isVisibleTo(w) and np.allclose(w.scene.objs["Atomic dipole arrows"]["xyz"][0], 0)
    v.arrows.setChecked(False)
    w.load_structure(tmp_path / "other.xyz")
    assert wait(lambda: w.scene.structure.z[0] == 7)
    v.arrows.setChecked(True)
    assert "Atomic dipole arrows" not in w.scene.keys() and not v.arrows.isChecked() and "made for own.xyz" in w.banner.text.text()


def test_a_comparison_paints_only_its_own_crystal(make, tmp_path):
    crystal(tmp_path, TWO)
    other = tmp_path / "other.cif"
    other.write_text(HEAD.format(ops="") + "".join(f"C{n} C {0.1 * n + .05} 0.8 0.8 1 . .\n" for n in range(6)))
    w = make()
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    v = w.compare_parts()
    v.colour.setCurrentText("Occupancy")
    assert np.nanmax(w.scene.atom_values) == 0.7
    w.load_structure(other)
    assert wait(lambda: w.shown_structure() == str(other.resolve()))
    assert w.scene.atom_values is None and v.colour.currentIndex() == 0
    v.colour.setCurrentText("Occupancy")
    assert w.scene.atom_values is None and v.colour.currentIndex() == 0 and "made for x.cif" in w.banner.text.text()
    v.atomsSelected.emit([0, 2])
    assert w.scene.halo == []
    again = tmp_path / "again.cif"  # another refinement of the same crystal: its occupancies are its own
    again.write_text((tmp_path / "x.cif").read_text())
    w.load_structure(again)
    assert wait(lambda: w.shown_structure() == str(again.resolve())) and not w.banner.isVisibleTo(w)  # the message on other.cif is out of date
    v.colour.setCurrentText("Occupancy")
    v.atomsSelected.emit([0, 2])
    assert w.scene.atom_values is None and w.scene.halo == [] and "not for again.cif" in w.banner.text.text()


def test_a_row_chosen_while_the_tables_file_is_read_is_marked_afterwards(make, tmp_path):
    for n in ("own", "wfn"):
        (tmp_path / f"{n}.xyz").write_text("2\n\nO 0 0 0\nH 0.97 0 0\n")
    w = make()
    w.load_structure(tmp_path / "own.xyz")
    assert wait(lambda: w.scene.structure is not None)
    v = w.open_view({"kind": "charges", "path": charges(tmp_path / "a.xyzq", w.scene.structure, [-0.4, 0.4]), "structure": str(tmp_path / "wfn.xyz")})
    v.atomsSelected.emit([0])
    v.atomsSelected.emit([1])  # the last one counts
    assert wait(lambda: w.scene.halo != [], 20000) and w.scene.halo == [1]


def test_marks_are_the_atoms_in_the_field_and_a_second_click_takes_one_out(make, tmp_path):
    (tmp_path / "own.xyz").write_text("4\n\nO 0 0 0\nH 0.76 0.59 0\nH -0.76 0.59 0\nC 0 -1.4 0\n")
    w = make()
    p, edit = pick_task(w, tmp_path / "own.xyz")
    edit.setText("C4")
    b = p.findChild(QtWidgets.QPushButton, "pickButton")
    b.click()
    assert w.picking is p and b.isChecked() and w.scene.halo == [3]  # what is there already
    for i in (0, 1, 3):
        w.scene.click_atom(i)
    assert edit.text() == "O1, H2" and w.scene.halo == [0, 1]
    w.scene.select_atoms([1, 2])
    w.banner.extra.click()  # "Use selection" only adds
    assert edit.text() == "O1, H2, H3" and w.scene.halo == [0, 1, 2]
    edit.setText("H3")
    assert w.scene.halo == [2]
    edit.setText("")
    assert w.scene.halo == []
    b.click()
    assert w.picking is None and not b.isChecked() and not w.banner.isVisibleTo(w)


def test_picking_ends_with_its_message_and_with_its_task(make, tmp_path):
    (tmp_path / "own.xyz").write_text("2\n\nO 0 0 0\nH 0.97 0 0\n")
    w = make()
    p, edit = pick_task(w, tmp_path / "own.xyz")
    b = p.findChild(QtWidgets.QPushButton, "pickButton")
    closing = next(x for x in w.banner.findChildren(QtWidgets.QToolButton) if x.accessibleName() == "Close the message")
    for end in (closing.click, w.contacts_table, lambda: w.show_workflow("maps"), lambda: w.show_workflow("dusk"), w.show_expert):
        w.show_workflow("pick")
        b.click()
        assert w.picking is p and b.isChecked() and w.banner.isVisibleTo(w)
        end()
        if w.scene.structure is not None:
            w.scene.click_atom(1)
        assert w.picking is None and not b.isChecked() and edit.text() == "" and w.scene.halo == []


def test_atoms_no_wavefunction_covers_are_named_with_the_form_factors(make, tmp_path):
    crystal(tmp_path, [*CF3, ("O9", "O", 15, 15, 15, 1, ".", ".")])
    w = make()
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    v = w.compare_parts()
    v._form_factors()
    assert w.current_panel().wf["id"] == "tsc_disorder" and w.task_banner.isVisibleTo(w)
    assert "O9 (in no PART); F1C, F2C, F3C (PART 3). Add a row" in w.task_banner.text.text()
    crystal(tmp_path, [a for a in CF3 if a[7] != 3])
    v = w.compare_parts()
    v._form_factors()
    assert not w.task_banner.isVisibleTo(w)


def test_own_wavefunctions_keep_charge_and_multiplicity_and_lead_back_to_dusk(tmp_path):
    from nosgui.disorder_view import DisorderView
    crystal(tmp_path, CF3)
    v = DisorderView(tmp_path / "x.cif")
    v.own = {2: str(tmp_path / "a.gbw"), 1: str(tmp_path / "b.gbw")}
    v.refresh()
    assert v.charge.isEnabled() and v.mult.isEnabled() and not v.method.isEnabled() and v.dusk.isVisibleTo(v)
    v.dusk.click()
    assert not v.own and v.method.isEnabled() and v.method.isVisibleTo(v) and not v.dusk.isVisibleTo(v)


@pytest.mark.skipif("Segoe UI" not in QtGui.QFontDatabase.families(), reason="the widths are those of the Windows font")
@pytest.mark.parametrize("dark", [False, True])  # its buttons are wider
def test_the_comparison_fits_the_results_pane(make, tmp_path, request, dark):
    crystal(tmp_path, TWO)
    request.addfinalizer(lambda font=app.font(): app.setFont(font))
    app.setFont(QtGui.QFont("Segoe UI", 9))
    w = make()
    if dark:
        request.addfinalizer(lambda: w._set_dark(False))
        w._set_dark(True)
    w.resize(1600, 1000)
    w.show()
    w.load_structure(tmp_path / "x.cif")
    assert wait(lambda: w.scene.crystal is not None)
    v = w.compare_parts()
    assert wait(lambda: w.bottom_dock.height() >= 0.4 * w.height(), 5000)
    page = w.results.stack.currentWidget()
    for b in (v.run, v.files, v.diff, v.tsc, v.over, v.points, v.colour, v.mult):
        assert b.mapTo(page, b.rect().bottomRight()).x() <= page.viewport().width(), b.text()


def test_named_assemblies_stay_apart_at_the_same_occupancies(tmp_path):
    half = [a[:5] + (0.5, "A" if a[0].startswith("O1") else "B", a[7]) if a[7] != "." else a for a in TWO]
    c = crystal(tmp_path, half)
    assert X.sites(c) == [{1: [2], 2: [3]}, {1: [4], 2: [5]}]
    from nosgui.viewer import SceneView
    v = SceneView()
    v.set_structure(load_structure(c.source))
    d = v.state()
    d["crystal"]["part"] = 2  # an older scene, where both sites were one choice: it shows what it did and the box says so
    v.restore(d)
    assert [c.labels[i] for i in v.origin.atom] == ["C1", "C2", "O1B", "O2B"] and v.x_part.currentText() == "PART 2"
    v.x_part.setCurrentIndex(0)
    assert v.part is None and v.x_part.findText("PART 2") < 0
    v.close()


def test_a_window_deleted_with_arrows_shown_ends_quietly(make, tmp_path, monkeypatch):
    import shiboken6, sys
    (tmp_path / "own.xyz").write_text("2\n\nO 0 0 0\nH 0.97 0 0\n")
    w, said = make(), []
    w.load_structure(tmp_path / "own.xyz")
    assert wait(lambda: w.scene.structure is not None)
    w.show_vectors(None, [[0, 0, 1], [0, 0, 0.5]], "Dipoles", own := QtWidgets.QWidget(w))
    for hook in ("excepthook", "unraisablehook"):
        monkeypatch.setattr(sys, hook, lambda *a: said.append(a))
    shiboken6.delete(w.scene.undo)
    shiboken6.delete(own)
    assert said == []
