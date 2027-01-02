"""The molecule builder: its chemistry (nosgui.build, pure) and the panel with the 3D view's clicks (nosgui.builder)."""
import os
import subprocess
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from PySide6 import QtCore, QtGui, QtWidgets
from test_app import make, needs_dll, wait  # noqa: F401 (make is a fixture)
from test_worker import DLL

from nosgui import build as B, dusk
from nosgui.cube import ANGSTROM
from nosgui.structure import ELEMENTS, Structure, read_structure

EXAMPLES = Path(__file__).parents[1] / "src/nosgui/examples"


def length(m, i, j):
    return float(np.linalg.norm(np.subtract(m.xyz[i], m.xyz[j]))) / ANGSTROM


def angles(m, i):
    d = [np.subtract(m.xyz[j], m.xyz[i]) for j in m.around(i)]
    return [float(np.degrees(np.arccos(np.clip(u @ v / np.linalg.norm(u) / np.linalg.norm(v), -1, 1)))) for u, v in combinations(d, 2)]


def first_h(m, i=0):
    return next(j for j in m.around(i) if m.z[j] == 1)


@pytest.fixture
def methane():
    return B.place(B.Molecule(), (0, 0, 0), "C")


@pytest.fixture
def benzene():
    return B.place(B.Molecule(), (1, 2, 3), "Phenyl C₆H₅")


# ---- the chemistry ---------------------------------------------------------------------------------------------------
def test_an_element_comes_with_its_hydrogens_in_the_free_directions(methane):
    assert methane.formula == "CH4" and angles(methane, 0) == pytest.approx([109.47] * 6, abs=0.1)
    for what, formula in (("N", "H3N"), ("O", "H2O"), ("Cl", "ClH"), ("B", "BH3"), ("Fe", "Fe"), ("Ar", "Ar"), ("H", "H")):
        assert B.place(B.Molecule(), (0, 0, 0), what).formula == formula
    assert B.place(B.Molecule(), (0, 0, 0), "C", hydrogens=False).formula == "C"
    assert angles(B.place(B.Molecule(), (0, 0, 0), "B"), 0) == pytest.approx([120] * 3, abs=0.1)


def test_carbon_on_a_hydrogen_of_methane_is_staggered_ethane(methane):
    e = B.change(methane, first_h(methane), "C")
    a, b = (i for i, z in enumerate(e.z) if z == 6)
    assert e.formula == "C2H6" and e.around(a)[b] == 1 and 1.4 < length(e, a, b) < 1.6
    bonded = {b[:2] for b in e.bonds}
    assert min(length(e, i, j) for i, j in combinations(range(8), 2) if (i, j) not in bonded) > 1.7


def test_benzene_is_the_phenyl_group_and_a_hydrogen(benzene):
    assert benzene.formula == "C6H6" and [o for *_, o in benzene.bonds].count(1.5) == 6
    x = np.array(benzene.xyz)
    assert np.linalg.svd(x - x.mean(0))[1][2] < 1e-3  # flat, hydrogens included


@pytest.mark.parametrize("group", B.GROUPS)
def test_every_group_goes_on_a_hydrogen_and_into_empty_space(methane, group):
    alone, on = B.place(B.Molecule(), (0, 0, 0), group), B.change(methane, 1, group)
    if "Nitro" not in group:  # with its shared bonds the N is full: a nitro group alone is NO2
        assert len(on.z) == len(alone.z) + 3
    assert on.charge == 0 and on.around(0) and all(B.missing(on, i) == 0 for i in range(len(on.z)))
    heavy = next(i for i in on.around(0) if on.z[i] != 1)
    r = sum(ELEMENTS[B._symbol(on.z[i])][2] for i in (0, heavy))
    assert length(on, 0, heavy) == pytest.approx(r)
    bonded = {b[:2] for b in on.bonds}
    assert min(length(on, i, j) for i, j in combinations(range(len(on.z)), 2) if (i, j) not in bonded) > 1.5


def test_a_flat_group_lies_near_the_plane_of_a_ring_but_not_in_it(benzene):
    acid = B.change(benzene, first_h(benzene), "Carboxy COOH")
    x = np.array(acid.xyz)
    c = next(i for i in acid.around(0) if acid.z[i] == 6 and acid.around(0)[i] == 1)
    ring = np.linalg.svd(x[:6] - x[:6].mean(0))[2][2]
    group = np.cross(*[x[i] - x[c] for i in acid.around(c) if i != 0])
    assert np.degrees(np.arccos(abs(ring @ group) / np.linalg.norm(group))) == pytest.approx(15, abs=1)


def test_another_element_or_bond_order_brings_other_hydrogens(methane):
    assert [B.change(methane, 0, s).formula for s in ("N", "O", "Cl", "Fe", "Si")] == ["H3N", "H2O", "ClH", "Fe", "H4Si"]
    e = B.change(methane, 1, "C")
    a, b = (i for i, z in enumerate(e.z) if z == 6)
    ethene = B.set_bond(e, a, b, 2)
    assert ethene.formula == "C2H4" and np.linalg.svd(np.array(ethene.xyz) - np.mean(ethene.xyz, 0))[1][2] < 1e-3
    a, b = (i for i, z in enumerate(ethene.z) if z == 6)
    ethyne = B.set_bond(ethene, a, b, 3)
    assert ethyne.formula == "C2H2" and angles(ethyne, 0) == pytest.approx([180], abs=0.1)
    assert B.set_bond(e, 0, e.z.index(6, 1), 0).formula == "C2H8"  # two methanes
    assert B.set_bond(e, 0, e.z.index(6, 1), 2, hydrogens=False).z == e.z
    assert B.change(e, 0, "Methyl CH₃").formula == "C3H8"  # on a carbon: in place of one of its hydrogens
    with pytest.raises(ValueError, match="no room"):
        B.change(B.change(B.place(B.Molecule(), (0, 0, 0), "F"), 1, "F"), 0, "Methyl CH₃")


def test_charges_change_the_hydrogens():
    for what, q, formula in (("N", 1, "H4N"), ("O", -1, "HO"), ("O", 1, "H3O"), ("C", 1, "CH3"), ("C", -1, "CH3"), ("B", -1, "BH4")):
        m = B.set_charge(B.place(B.Molecule(), (0, 0, 0), what), 0, q)
        assert (m.formula, m.charge, m.multiplicity) == (formula, q, 1), what


def test_deleting_fills_the_neighbours_of_a_heavy_atom_only(methane):
    e = B.change(methane, 1, "C")
    assert B.delete(e, [0]).formula == "CH4"
    radical = B.delete(e, [first_h(e)])
    assert radical.formula == "C2H5" and radical.multiplicity == 2
    assert B.delete(e, [0], hydrogens=False).formula == "CH6"
    assert B.delete(e, range(8)) == B.Molecule()


def test_a_metal_keeps_what_it_has_and_is_refused_nothing():
    m = B.place(B.Molecule(), (0, 0, 0), "O")
    m = B.change(m, 1, "Fe")
    assert m.formula == "FeHO"  # hydroxide on iron, no hydrogens on the iron
    fe = m.z.index(26)
    m = B.set_bond(m, fe, first_h(m, m.z.index(8)), 1)
    assert B.change(m, fe, "Fe") == m and B.missing(m, fe) == 0
    five = B.Molecule()
    for k in range(6):
        five = B.place(five, (3 * k, 0, 0), "C", hydrogens=False)
    for k in range(1, 6):
        five = B.set_bond(five, 0, k, 1)  # a carbon with five bonds: drawn as asked for
    assert len(five.around(0)) == 5 and B.missing(five, 0) == 0


@pytest.mark.parametrize("name, formula, charge, orders", [
    ("alanine/alanine.xyz", "C3H7NO2", 0, {1: 11, 2: 1}), ("epoxide_xyz/epoxide.xyz", "C2H4O", 0, {1: 7})])
def test_a_file_gives_bonds_and_guessed_orders(name, formula, charge, orders):
    m = B.from_structure(read_structure(EXAMPLES / name))
    assert (m.formula, m.charge) == (formula, charge)
    assert {o: [x for *_, x in m.bonds].count(o) for o in {x for *_, x in m.bonds}} == orders


def test_what_was_built_is_read_back_from_its_places_alone(benzene, methane):
    acid = B.change(methane, 1, "Carboxy COOH")
    ion = B.set_charge(acid, next(i for i in range(len(acid.z)) if acid.z[i] == 8 and len(acid.around(i)) == 2), -1)
    nitro, cyano = B.change(methane, 1, "Nitro NO₂"), B.change(methane, 1, "Cyano CN")
    ammonium = B.set_charge(B.place(B.Molecule(), (0, 0, 0), "N"), 0, 1)
    for m in (benzene, acid, ion, nitro, cyano, ammonium):
        assert B.from_structure(Structure(np.array(m.z), np.array(m.xyz))) == m


def test_a_clean_geometry_is_laid_over_the_old_one(benzene):
    t = 0.7
    turn = np.array([[np.cos(t), -np.sin(t), 0], [np.sin(t), np.cos(t), 0], [0, 0, 1]])
    assert np.allclose(B.moved(benzene, np.array(benzene.xyz) @ turn + 5).xyz, benzene.xyz)


def test_bonds_as_the_force_field_reads_them(benzene):
    text = B.bonds_text(benzene)
    assert text.startswith("1-2:1.5, 1-6:1.5, 1-7:1, 2-3:1.5") and len(text.split(", ")) == 12


# ---- Z-matrices ------------------------------------------------------------------------------------------------------
HOOH = "O\nO 1 1.45\nH 1 0.97 2 100\nH 2 0.97 1 100 3 {}\n"


def seen(m, *atoms):
    from nosgui.scene_tools import geometry
    return geometry([m.xyz[i] for i in atoms])


def test_zmatrix_of_water_and_of_peroxide_with_the_dihedral_of_the_right_sign():
    w = B.from_zmatrix("O\nH 1 0.96\nH 1 0.96 2 104.5")
    assert w.formula == "H2O" and seen(w, 0, 1) == pytest.approx(0.96) and seen(w, 1, 0, 2) == pytest.approx(104.5)
    for t in (115, -115, 30, 180):
        m = B.from_zmatrix(HOOH.format(t))
        assert m.z == (8, 8, 1, 1) and len(m.bonds) == 3 and abs(seen(m, 3, 1, 0, 2)) == pytest.approx(abs(t))
        assert np.cos(np.radians(seen(m, 3, 1, 0, 2) - t)) == pytest.approx(1)
        assert (seen(m, 1, 0), seen(m, 3, 1, 0)) == pytest.approx((1.45, 100))


def test_zmatrix_with_variables_labels_commas_and_a_dummy():
    text = """
0 1
N1
X2, N1, 1.0
H3 N1 r X2 a
H4 N1 r X2 a H3 d
H5 N1 r X2 a H3 -d

r = 1.01
a  112.0
d=120
"""
    m = B.from_zmatrix(text)
    assert m.z == (7, 1, 1, 1) and m.charge == 0 and B.missing(m, 0) == 0
    assert [seen(m, 0, i) for i in (1, 2, 3)] == pytest.approx([1.01] * 3)
    assert seen(m, 1, 0, 2) == pytest.approx(seen(m, 2, 0, 3)) == pytest.approx(seen(m, 1, 0, 3))
    ion = B.from_zmatrix("1 1\nN\nH 1 1.02\nH 1 1.02 2 109.47\nH 1 1.02 2 109.47 3 120\nH 1 1.02 2 109.47 3 -120")
    assert (ion.formula, ion.charge, ion.charges[0]) == ("H4N", 1, 1)
    assert B.from_zmatrix("2 1\nZn").charges == (2,)


def test_zmatrix_of_a_linear_molecule_goes_through_a_dummy():
    hcch = "C\nC 1 1.2\nX 1 1.0 2 90\nH 1 1.06 3 90 2 180\nX 2 1.0 1 90 3 0\nH 2 1.06 5 90 1 180"
    m = B.from_zmatrix(hcch)
    assert m.formula == "C2H2" and dict.fromkeys(o for *_, o in m.bonds).keys() == {1, 3}
    assert seen(m, 2, 0, 1) == pytest.approx(180, abs=1e-3) and seen(m, 0, 1, 3) == pytest.approx(180, abs=1e-3)
    with pytest.raises(ValueError, match="Line 4: atoms 2, 1, 3 lie on one line.*dummy"):
        B.from_zmatrix("C\nC 1 1.2\nH 1 1.06 2 180\nH 2 1.06 1 170 3 0")


def test_orcas_two_forms_give_the_same_molecule():
    same = B.from_zmatrix(HOOH.format(115))
    assert B.from_zmatrix("* gzmt 0 1\n" + HOOH.format(115) + "*\n") == same
    assert B.from_zmatrix("* int 0 1\nO 0 0 0 0.0 0.0 0.0\nO 1 0 0 1.45 0 0\nH 1 2 0 0.97 100 0\nH 2 1 3 0.97 100 115\n*") == same


@pytest.mark.parametrize("text, says", [
    ("", "no atom"), ("X", "dummy atoms"), ("Q", "Line 1: Q is not an element"), ("O\nH 1", "Line 2: the second atom is"),
    ("O\nH 1 0.96\nH 1 0.96", "Line 3: the third atom is"), ("O\nH 2 0.96", "Line 2: atom 2 does not come before"),
    ("O\nH O7 0.96", "Line 2: there is no atom O7"), ("O\nH 1 0.96\nH 1 0.96 1 100", "Line 3: .*different"),
    ("O\nH 1 r1", "Line 2: r1 is neither"), ("O\nH 1 0", "Line 2: a distance"), ("O\nH 1 0.9\nH 1 0.9 2 200", "Line 3: an angle"),
    ("O\nH 1 0.9\nH 1 0.9 2 0", "Line 3: .*place of the one in line 2"), ("O\nH 1 r\n\nr = long", "Line 4: a variable"),
    ("H\nH 1 0.9\nH H 0.9 2 90", "Line 3: H stands for more than one")])
def test_zmatrix_errors_name_the_line(text, says):
    with pytest.raises(ValueError, match=says):
        B.from_zmatrix(text)


# ---- the window ------------------------------------------------------------------------------------------------------
@pytest.fixture
def built(make):
    w = make()
    return w, w.show_workflow("build")


def test_ethane_from_clicks_undo_and_redo_give_the_exact_molecule(built):
    w, b = built
    sc = w.scene
    assert w.centre.currentWidget() is sc and sc.mode == "build" and b.active() and not b.mol.z
    assert w.start.isHidden() and w.pages.currentWidget() is b
    x, y = sc.pl.renderer.GetSize()
    at = sc.at_depth(x // 2, y // 2)
    assert np.allclose(at, sc.pl.camera.GetFocalPoint(), atol=0.1)
    assert sc._pick(x // 2, y // 2, atoms=True) is None  # a click before there is any atom
    cam = sc.camera_state()
    sc.buildClicked.emit(-1, at)
    ch4 = b.mol
    sc.click_atom(1)
    assert b.mol.formula == "C2H6" and len(sc.structure.z) == 8 and "C2H6, 8 atoms, charge 0" in b.info.text()
    assert sc.camera_state() == cam  # nothing jumps under the mouse
    ethane = b.mol
    w.a_undo.trigger()
    assert b.mol == ch4 and tuple(map(tuple, sc.structure.xyz)) == ch4.xyz
    w.a_redo.trigger()
    assert b.mol == ethane
    w.a_undo.trigger()
    w.a_undo.trigger()
    assert b.mol == B.Molecule() and not sc.undo.canUndo()


def test_selection_bond_order_charge_and_delete(built):
    w, b = built
    sc = w.scene
    b.click(-1, (0, 0, 0))
    b.click(1)
    carbons = [i for i, z in enumerate(b.mol.z) if z == 6]
    for i in carbons:
        sc.click_atom(i, ctrl=True)
    assert sc.selected_atoms() == carbons and b.mol.formula == "C2H6" and b.orders[1].isChecked()
    b.orders[2].click()
    assert b.mol.formula == "C2H4" and [b.mol.z[i] for i in sc.selected_atoms()] == [6, 6]  # still the two carbons
    assert b.orders[2].isChecked() and not b.charge.isEnabled()
    one = B.structure(b.mol, None)
    from nosgui.viewer import strands
    pairs, shift, width = strands(one.xyz, sc._bonds, [o for *_, o in one.links])
    assert len(pairs) == len(b.mol.bonds) + 1 and width.min() < 1  # the double bond is two sticks
    sc.select_atoms([0])
    b.charge.setValue(-1)
    assert b.mol.charge == -1 and "charge -1" in b.info.text()
    b.a_delete.trigger()
    assert b.mol.formula == "CH4" and not sc.selected_atoms() and not b.b_delete.isEnabled()
    n = sc.undo.count()
    b.choose("Methyl CH₃")
    b.fill.setChecked(False)
    b.choose("F")
    b.click(1)
    b.choose("Methyl CH₃")
    b.click(next(i for i, z in enumerate(b.mol.z) if z == 9))  # no room on a fluorine: said, no step
    assert sc.undo.count() == n + 1 and "no room" in w.statusBar().currentMessage()


def test_del_deletes_the_selected_atoms_while_the_view_has_the_focus(built):
    from PySide6.QtTest import QTest
    w, b = built
    w.show()
    w.activateWindow()
    b.click(-1, (0, 0, 0))
    b.click(1)
    w.scene.select_atoms([0])
    w.scene.setFocus()
    assert wait(lambda: w.scene.hasFocus(), 5000)
    QTest.keyClick(w.scene, QtCore.Qt.Key_Delete)
    assert b.mol.formula == "CH4"


def test_clicks_build_only_on_the_builders_page(built):
    w, b = built
    b.click(-1, (0, 0, 0))
    w.go_home()
    assert w.scene.mode == "select" and w.scene.structure is b.drawn
    w.scene.click_atom(0)
    assert b.mol.formula == "CH4" and w.scene.selected_atoms() == [0]
    w.show_workflow("build")
    assert w.scene.mode == "build"
    w.scene.actions()["escape"].trigger()
    assert b.tools["select"].isChecked()
    b.tools["build"].click()
    assert w.scene.mode == "build"
    w.a_undo.trigger()
    w.go_home()  # nothing built: no molecule without atoms is left to other tasks
    assert w.scene.structure is None and w.centre.currentIndex() == 0


def test_a_file_shown_is_edited_as_a_copy_without_its_maps(make, tmp_path, cubes):
    w = make()
    src = EXAMPLES / "epoxide_xyz/epoxide.xyz"
    path = tmp_path / "epoxide.xyz"
    path.write_bytes(src.read_bytes())
    w.open_path(path)
    assert wait(lambda: w.scene.structure is not None, 30000)
    b = w.show_workflow("build")
    assert not b.active() and not b.body.isEnabled() and w.scene.mode == "select"  # looking at it changes nothing
    w.open_path(cubes["rho"])
    assert wait(lambda: w.scene.keys(), 30000)
    b.b_edit.click()
    assert b.active() and not w.scene.keys() and b.mol.formula == "C2H4O"
    w.open_path(cubes["rho"])
    assert wait(lambda: w.scene.keys(), 30000)
    b.click(next(i for i, z in enumerate(b.mol.z) if z == 1))
    assert b.mol.formula == "C3H6O" and not any(w.scene.objs[k]["visible"] for k in w.scene.keys())
    b.view.undo.undo()
    assert path.read_bytes() == src.read_bytes()
    w.open_path(path)  # something else shown: what was built is kept
    assert wait(lambda: not b.active(), 30000)
    assert not b.b_resume.isHidden() and "C2H4O" in b.b_resume.text()
    b.b_resume.click()
    assert b.active() and b.mol.formula == "C2H4O"


def test_a_crystal_gives_its_molecule_and_leaves_the_view(make):
    w = make()
    w.open_path(EXAMPLES / "epoxide/epoxide.cif")
    assert wait(lambda: w.scene.crystal is not None and not w.reading, 30000)
    b = w.show_workflow("build")
    b.b_edit.click()
    assert b.active() and w.scene.crystal is None and w.scene.structure.cell is None and b.mol.formula == "C2H4O"
    assert b.source == EXAMPLES / "epoxide/epoxide_edited"


def test_closing_with_an_unsaved_molecule_asks_first(built, tmp_path):
    w, b = built
    asked = []
    w.confirm_unsaved = lambda: asked.append(1) or False
    assert not b.unsaved()  # nothing built yet
    b.click(-1, (0, 0, 0))
    e = QtGui.QCloseEvent()
    w.closeEvent(e)
    assert asked and not e.isAccepted()
    b.use(tmp_path / "methane.xyz")
    assert not b.unsaved()
    w.start_building("before")
    b.click(1)
    assert b.unsaved()
    w.confirm_unsaved = lambda: True


def test_use_writes_an_xyz_and_asks_before_replacing_one(built, tmp_path):
    w, b = built
    b.click(-1, (0, 0, 0))
    b.click(1)
    path = tmp_path / "ethane.xyz"
    path.write_text("mine")
    asked = []
    b.overwrite = lambda p: asked.append(p)
    b.use(path)
    assert asked == [path] and path.read_text() == "mine"
    b.overwrite = lambda p: True
    b.use(tmp_path / "ethane")  # the ending is added, and asked about
    s = read_structure(path)
    assert tuple(s.z) == b.mol.z and np.allclose(s.xyz, b.mol.xyz, atol=1e-5)
    assert wait(lambda: w.shown_structure() == str(path.resolve()), 30000)
    assert "ethane.xyz is saved" in w.banner.text.text() and not b.active() and w.scene.mode == "select"
    d = w.show_workflow("dusk")
    assert d.xyz == path and len(d.structure().z) == 8


def test_a_zmatrix_replaces_the_molecule_as_one_step(built):
    w, b = built
    b.click(-1, (0, 0, 0))
    before = b.mol
    b.b_z.click()
    d = b.zmatrix
    d.text.setPlainText("O\nH 1 0.9 2 100")
    d.box.accepted.emit()
    assert d.isVisible() and "Line 2" in d.error.text() and b.mol is before
    from nosgui.builder import ZMATRIX
    d.text.setPlainText(ZMATRIX)
    d.box.accepted.emit()
    assert not d.isVisible() and b.mol.formula == "H2O2" and "H2O2" in b.note.text() and w.scene.mode == "build"
    w.a_undo.trigger()
    assert b.mol == before
    w._clear_view()  # nothing of the builder is shown: it starts anew
    b.from_zmatrix(ZMATRIX)
    assert b.active() and b.mol.formula == "H2O2"


def test_dusk_takes_a_molecule_that_has_no_file_yet_with_its_charge(built):
    w, b = built
    b.choose("N")
    b.click(-1, (0, 0, 0))
    w.scene.select_atoms([0])
    b.charge.setValue(1)
    w.scene.select_none()
    d = w.show_workflow("dusk")
    assert len(d.structure().z) == 5 and d.charge.value() == 1 and d.mult.value() == 1 and d.xyz.name == "molecule_dusk.xyz"
    w.show_workflow("build")
    b.choose("C")
    b.click(1)
    w.show_workflow("dusk")
    assert not d.use_view.isHidden()  # changed since: offered again


def test_a_second_molecule_keeps_the_files_of_the_first(built):
    w, b = built
    b.click(-1, (0, 0, 0))
    d = w.show_workflow("dusk")
    d.jobs()
    first, text = d.xyz, d.xyz.read_text()
    w.dusk_use.click()
    assert d.xyz == first  # the same molecule: the same files
    w.start_building()
    b.choose("O")
    b.click(-1, (0, 0, 0))
    d = w.show_workflow("dusk")
    w.dusk_use.click()
    d.jobs()
    second = d.xyz
    assert second.name == "molecule_2_dusk.xyz" and d.toml_path().name == "molecule_2_dusk.toml" and len(d.structure().z) == 3
    assert first.name == "molecule_dusk.xyz" and first.read_text() == text
    was = w.shown_structure()
    w.show_workflow("build")
    b.choose("C")
    b.click(1)  # another molecule out of it: its maps are not those of water, and the other way round
    assert w.shown_structure() != was and b.source.name == "molecule_3"
    b.click(3)
    assert b.source.name == "molecule_3"  # nothing computed for the one before
    w.show_workflow("dusk")
    w.dusk_use.click()
    d.jobs()
    assert d.xyz.name == "molecule_3_dusk.xyz" and len(read_structure(second).z) == 3


def test_no_source_comes_back_for_another_molecule(tmp_path):
    from nosgui.builder import free_source
    (tmp_path / "a_dusk.xyz").touch()
    a = free_source(tmp_path / "a")
    b = free_source(tmp_path / "a", {a})
    assert (a.name, b.name, free_source(tmp_path / "a", {a, b}).name) == ("a_2", "a_3", "a_4")
    assert free_source(tmp_path / "gone" / "a").name == "a"  # no such folder


def test_results_belong_to_the_molecule_handed_over(built, monkeypatch):
    w, b = built
    b.click(-1, (0, 0, 0))
    w.show_workflow("dusk")
    names = [b.source]
    for _ in range(2):  # nothing is written, and still no name comes twice
        b.click(1)
        names.append(b.source)
        w._hand_built()
    assert len(set(names)) == 3
    monkeypatch.setattr(w, "_queue", lambda *a, **k: w.meta.setdefault(7, {"structure": w.shown_structure()}) and 7)
    monkeypatch.setattr(w, "_sync_panels", lambda: None)
    w._run_dusk([{"cwd": names[0].parent, "argv": ["-occ", "x.toml"]}])
    assert w.meta.pop(7)["structure"] == str(names[0].resolve()) != w.shown_structure()
    w.start_building()
    assert b.source not in names
    empty = b.source
    w.start_building()
    assert b.source == empty  # nothing was built under it


def test_the_window_follows_every_edit(built, monkeypatch):
    w, b = built
    seen = []
    monkeypatch.setattr(w, "_view_changed", lambda: seen.append(len(w.file_labels)))
    b.click(-1, (0, 0, 0))
    b.click(1)
    assert seen == [5, 8]  # methane, ethane; an error in the slot would only be printed


def test_an_unsaved_molecule_is_not_replaced_without_a_question(built):
    from nosgui.builder import ZMATRIX
    w, b = built
    asked, answer = [], [False]
    w.confirm_discard = lambda: asked.append(1) or answer[0]
    b.click(-1, (0, 0, 0))
    b.b_new.click()
    assert len(asked) == 1 and b.active() and b.mol.formula == "CH4"
    w._clear_view()
    assert b.from_zmatrix(ZMATRIX) is False and len(asked) == 2 and b.mol.formula == "CH4"
    w.start_building("before")
    assert len(asked) == 2 and b.active() and b.unsaved()
    answer[0] = True
    b.b_new.click()
    assert len(asked) == 3 and not b.mol.z
    b.b_new.click()
    assert len(asked) == 3  # nothing to lose


def test_the_builder_needs_no_other_library():
    code = "import sys, nosgui.build; print(sorted({m.split('.')[0] for m in sys.modules} & {'PySide6', 'rdkit', 'openbabel', 'pyvista'}))"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == "[]", r.stderr


# ---- the clean-up ----------------------------------------------------------------------------------------------------
class Stub(QtCore.QObject):
    """A Runner that answers with the geometry asked for, once told to."""
    finished = QtCore.Signal(dict)
    made = []

    def __init__(self, parent=None, env=None):
        super().__init__(parent)
        self.proc, self.cancelled = QtCore.QProcess(self), False
        Stub.made.append(self)

    def start(self, dll, cwd, argv, title=""):
        self.job = {"cwd": Path(cwd), "log": Path(cwd, "build.log"), "argv": argv, "error": None}
        self.toml = dusk.read_input(Path(cwd, argv[1]))

    def cancel(self):
        self.cancelled = True

    def answer(self, stretch=1.1, error=None):
        s = read_structure(self.job["cwd"] / self.toml["input"])
        s.xyz = s.xyz * stretch
        from nosgui.crystal import write_xyz
        write_xyz(s, self.job["cwd"] / "build.opt.xyz", "NoSpherA2 -occ task=opt, uff, E = 0.01")
        self.job["error"] = error
        self.finished.emit(self.job)


@pytest.fixture
def stub(monkeypatch, built):
    monkeypatch.setattr("nosgui.runner.Runner", Stub)
    monkeypatch.setattr(dusk, "LIBRARY", DLL)
    monkeypatch.setattr(dusk, "library_reads", lambda key: True)
    Stub.made = []
    w, b = built
    b.click(-1, (0, 0, 0))
    return w, b


def test_the_force_field_gets_atoms_and_bonds_and_its_answer_is_one_step(stub):
    w, b = stub
    before, n, jobs = b.mol, w.scene.undo.count(), len(w.queue.jobs)
    assert b.b_clean.text() == "Clean up (force field)"
    b.b_clean.click()
    r = Stub.made[0]
    assert r.toml == {"input": "build.xyz", "task": "opt", "method": "uff", "bonds": "1-2:1, 1-3:1, 1-4:1, 1-5:1"}
    assert b.b_clean.text() == "Cancel" and b.mol is before
    folder = r.job["cwd"]
    r.answer()
    assert length(b.mol, 0, 1) == pytest.approx(1.1 * length(before, 0, 1), abs=1e-4) and b.note.text().startswith("UFF")
    assert w.scene.undo.count() == n + 1 and len(w.queue.jobs) == jobs and b.active() and not folder.exists()
    w.a_undo.trigger()
    assert b.mol == before


def test_a_clean_up_is_dropped_when_cancelled_or_the_molecule_changes(stub):
    w, b = stub
    b.clean_up()
    before = b.mol
    b.b_clean.click()
    assert Stub.made[0].cancelled and "cancelled" in b.note.text()
    Stub.made[0].answer()  # too late
    assert b.mol is before
    b.clean_up()
    b.click(1)
    assert Stub.made[1].cancelled and b.run is None
    Stub.made[1].answer()
    assert b.mol.formula == "C2H6"
    b.clean_up()
    Stub.made[2].answer(error="no parameters for Xx")
    assert b.mol.formula == "C2H6" and "no parameters for Xx" in b.note.text() and "as before" in b.note.text()


@needs_dll
def test_without_a_force_field_the_library_optimises_ethane_itself(built, monkeypatch):
    w, b = built
    monkeypatch.setattr(dusk, "library_reads", lambda key: key != "bonds")
    b.click(-1, (0, 0, 0))
    b.click(1)
    assert "HF" in b.b_clean.text()
    b.clean_up()
    b.stop()  # a real worker, ended
    assert b.run is None and b.mol.formula == "C2H6"
    b.clean_up()
    assert wait(lambda: b.run is None), b.note.text()
    a, c = (i for i, z in enumerate(b.mol.z) if z == 6)
    assert 1.50 < length(b.mol, a, c) < 1.58, b.note.text()  # HF/STO-3G: 1.54
    assert b.note.text().startswith("HF/STO-3G: optimised in") and not w.queue.jobs
