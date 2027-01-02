"""The molecule builder by mouse and keyboard: real events through the 3D view, and the fragment library."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from itertools import combinations

import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest
from test_app import make, needs_dll, wait  # noqa: F401 (make is a fixture)

from nosgui import build as B, dusk, fragments as F
from nosgui.cube import ANGSTROM

L, R, P = QtCore.Qt.LeftButton, QtCore.Qt.RightButton, QtCore.QPoint
NONE, ALT, CTRL, SHIFT = (getattr(QtCore.Qt, k + "Modifier") for k in ("No", "Alt", "Control", "Shift"))


class Desk:
    """The window with the mouse in hand."""
    def __init__(self, w):
        self.w, self.b, self.sc = w, w.show_workflow("build"), w.scene
        self.pl = self.sc.pl
        w.show()
        QtWidgets.QApplication.processEvents()
        if not self.pl._live:  # offscreen there is no OpenGL, which tells VTK the size
            for x in (self.pl.render_window, self.pl.iren.interactor):
                x.SetSize(self.pl.width(), self.pl.height())
        self.middle = P(self.pl.width() // 2, self.pl.height() // 2)

    def at(self, *atoms):
        """Where an atom is in the view, or the middle of two."""
        x, y = self.b.hand.pixels([self.b.mol.xyz[i] for i in atoms])[:, :2].mean(0)
        return P(round(x), round(y))

    def spot(self, i):
        """A point where atom i itself is seen, whatever lies in front of its middle."""
        return next(p for p in (self.at(i) + P(x, y) for x in range(-16, 17, 2) for y in range(-16, 17, 2)) if self.b.hand.hit(p) == (i,))

    def click(self, p, button=L, keys=NONE):
        QTest.mouseMove(self.pl, p)
        QTest.mouseClick(self.pl, button, keys, p)
        QtWidgets.QApplication.processEvents()  # a right-click is taken after VTK has seen it

    def drag(self, p, q, button=L, keys=NONE, release=True):
        QTest.mousePress(self.pl, button, keys, p)
        for k in (1, 2, 3):
            QTest.mouseMove(self.pl, p + (q - p) * k / 3)
        if release:
            QTest.mouseRelease(self.pl, button, keys, q)

    def heavy(self):
        return [i for i, z in enumerate(self.b.mol.z) if z != 1]

    def bond(self, order=None):
        return next((i, j) for i, j, o in self.b.mol.bonds if self.b.mol.z[i] != 1 != self.b.mol.z[j] and order in (None, o))

    def steps(self):
        return self.sc.undo.count()

    def hexagon(self):
        """Six carbons, each pulled out of the one before, as one draws a ring."""
        self.click(self.middle - P(100, 0))
        size = np.linalg.norm(self.b.hand.pixels([(0, 0, 0), self.b.hand.axes()[0] * 1.5 * ANGSTROM])[:, :2] @ [1, 0] @ [-1, 1])
        for t in np.radians([30, -30, -90, -150, 150]):
            p = self.at(self.heavy()[-1])
            self.drag(p, p + P(round(size * np.cos(t)), round(-size * np.sin(t))))


@pytest.fixture(autouse=True)
def real_mouse(monkeypatch):
    monkeypatch.setattr(pv, "OFF_SCREEN", False)  # other test files turn VTK's own mouse handling off


@pytest.fixture
def desk(make):
    return Desk(make())


def length(m, i, j):
    return B.measure(m, (i, j))


def clear(m, far=1.5):
    """No two atoms without a bond closer than `far` Å."""
    bonded = {b[:2] for b in m.bonds}
    return min((length(m, i, j) for i, j in combinations(range(len(m.z)), 2) if (i, j) not in bonded), default=9) > far


# ---- drawing ---------------------------------------------------------------------------------------------------------
def test_a_click_places_methane_with_its_carbon_in_sight(desk):
    desk.click(desk.middle)
    b = desk.b
    assert b.mol.formula == "CH4" and desk.steps() == 1
    assert (desk.at(0) - desk.middle).manhattanLength() < 5 and b.hand.hit(desk.at(0)) == (0,)
    assert all(b.hand.hit(desk.at(h)) == (h,) for h in range(1, 5))  # and every hydrogen can be clicked


def test_a_stroke_from_an_atom_pulls_out_a_bonded_one_with_a_preview(desk):
    desk.click(desk.middle)
    before, cam = desk.b.mol, desk.sc.camera_state()
    p = desk.at(0)
    q = p + P(90, -50)
    desk.drag(p, q, release=False)
    assert desk.b.mol is before and "ghost" in desk.pl.actors and "1.52 Å" in desk.b.chip.text()
    QTest.mouseRelease(desk.pl, L, NONE, q)
    m = desk.b.mol
    assert m.formula == "C2H6" and desk.steps() == 2 and "ghost" not in desk.pl.actors and clear(m)
    a, c = desk.heavy()
    way = desk.at(c) - desk.at(a)
    assert np.degrees(np.arctan2(-way.y(), way.x())) == pytest.approx(np.degrees(np.arctan2(50, 90)), abs=3)
    assert desk.sc.camera_state() == cam  # it drew, it did not turn
    desk.w.a_undo.trigger()
    assert desk.b.mol == before
    desk.w.a_redo.trigger()
    assert desk.b.mol == m


def test_a_stroke_from_a_hydrogen_starts_at_its_atom_and_one_taken_back_does_nothing(desk):
    desk.click(desk.middle)
    p = desk.at(1)
    desk.drag(p, p + (p - desk.at(0)) * 2)
    assert desk.b.mol.formula == "C2H6"
    n, q = desk.steps(), desk.at(0)
    desk.drag(q, q + P(80, 0), release=False)
    QTest.mouseMove(desk.pl, q + P(2, 1))
    QTest.mouseRelease(desk.pl, L, NONE, q + P(2, 1))
    assert desk.b.mol.formula == "C2H6" and desk.steps() == n


def test_esc_and_undo_end_a_stroke_without_a_change(desk):
    desk.click(desk.middle)
    p, one = desk.at(0), desk.b.mol
    desk.drag(p, p + P(80, 0), release=False)
    desk.sc.actions()["escape"].trigger()
    QTest.mouseRelease(desk.pl, L, NONE, p + P(80, 0))
    assert desk.b.mol is one and "ghost" not in desk.pl.actors and desk.sc.mode == "select"
    desk.b.tools["build"].click()
    desk.drag(p, p + P(80, 0), release=False)
    desk.w.a_undo.trigger()  # the molecule the stroke began on is gone
    QTest.mouseRelease(desk.pl, L, NONE, p + P(80, 0))
    assert not desk.b.mol.z and "ghost" not in desk.pl.actors


def test_a_drag_beside_the_molecule_or_with_alt_turns_the_view(desk):
    desk.click(desk.middle)
    one = desk.b.mol
    for p, keys in ((P(60, 300), NONE), (desk.at(0), ALT)):
        cam = desk.sc.camera_state()
        desk.drag(p, p + P(70, 40), keys=keys)
        now = desk.sc.camera_state()
        assert now != cam and np.isfinite(now["position"]).all() and desk.b.mol is one


def test_a_hexagon_is_drawn_and_closed_into_a_ring(desk):
    desk.hexagon()
    b, n = desk.b, desk.steps()
    c = desk.heavy()
    assert b.mol.formula == "C6H14" and length(b.mol, c[0], c[-1]) == pytest.approx(1.52, abs=0.2)  # 120 degrees each
    desk.drag(desk.at(c[-1]), desk.at(c[0]))
    assert b.mol.formula == "C6H12" and desk.steps() == n + 1 and len(B.ring(b.mol, *desk.bond())) == 6
    b.b_tidy.click()
    m = b.mol
    assert m.formula == "C6H12" and not B.strained(m) and clear(m)
    c = B.ring(m, *desk.bond())
    turns = [abs(B.measure(m, [c[(k + i) % 6] for i in range(4)])) for k in range(6)]
    assert min(turns) > 30  # not flat any more


def test_a_far_atom_is_joined_and_tidied_into_a_ring(desk):
    b = desk.b
    b.choose("n-Butyl")
    desk.click(desk.middle)
    c = [i for i in desk.heavy() if sum(b.mol.z[j] == 1 for j in b.mol.around(i)) == 3]
    desk.drag(desk.at(c[0]), desk.at(c[1]))
    assert b.mol.formula == "C4H8" and "3." in b.note.text() and "Tidy up" in b.note.text() and B.strained(b.mol)
    b.b_tidy.click()
    assert not B.strained(b.mol) and all(1.4 < length(b.mol, i, j) < 1.65 for i, j, _ in b.mol.bonds if b.mol.z[i] == b.mol.z[j] == 6)


def test_clicks_on_a_bond_go_round_its_orders_as_far_as_there_is_room(desk):
    desk.click(desk.middle)
    p = desk.at(0)
    desk.drag(p, p + P(110, 0))
    seen = []
    for _ in range(3):
        desk.click(desk.at(*desk.bond()))
        seen.append((desk.b.mol.formula, desk.b.mol.bonds[0][2]))
    assert seen == [("C2H4", 2), ("C2H2", 3), ("C2H6", 1)]
    n = desk.steps()
    desk.b.choose("F")
    c = desk.heavy()[1]
    desk.click(desk.at(max(B._own_h(desk.b.mol, c), key=lambda h: (desk.at(h) - desk.at(c)).manhattanLength())))  # in plain sight
    i, j = next((i, j) for i, j, _ in desk.b.mol.bonds if 9 in (desk.b.mol.z[i], desk.b.mol.z[j]))
    desk.click(desk.at(i, j))
    assert desk.steps() == n + 1 and "no room" in desk.w.statusBar().currentMessage()


def test_a_right_click_deletes_an_atom_or_a_bond_and_opens_no_menu(desk):
    desk.click(desk.middle)
    p = desk.at(0)
    desk.drag(p, p + P(110, 0))
    desk.click(desk.at(*desk.bond()), R)
    assert desk.b.mol.formula == "C2H8"
    desk.click(desk.spot(desk.heavy()[1]), R)
    assert desk.b.mol.formula == "CH4" and QtWidgets.QApplication.activePopupWidget() is None
    desk.click(P(40, 300), R)
    menu = QtWidgets.QApplication.activePopupWidget()
    assert menu is not None and desk.b.mol.formula == "CH4"  # beside it: the view's menu as ever
    menu.close()


def test_outside_the_builder_the_mouse_does_what_it_did(desk):
    desk.click(desk.middle)
    one = desk.b.mol
    desk.w.go_home()
    p, cam = desk.at(0), desk.sc.camera_state()
    desk.drag(p, p + P(80, 0))
    assert desk.sc.camera_state() != cam and desk.b.mol is one and desk.b.chip.isHidden()
    assert desk.pl.cursor().shape() == QtCore.Qt.ArrowCursor
    desk.click(desk.at(0))
    assert desk.sc.selected_atoms() == [0]
    desk.click(desk.at(0), R)
    menu = QtWidgets.QApplication.activePopupWidget()
    assert menu is not None and desk.b.mol is one
    menu.close()


# ---- moving ----------------------------------------------------------------------------------------------------------
def test_the_move_tool_shifts_and_turns_atoms_as_one_step(desk):
    desk.click(desk.middle)
    p = desk.at(0)
    desk.drag(p, p + P(110, 0))
    b, m = desk.b, desk.b.mol
    b.tools["move"].click()
    assert desk.sc.mode == "move" and b.chip.text() == "Move"
    a, c = desk.heavy()
    n, p = desk.steps(), desk.at(c)
    desk.drag(p, p + P(40, 30))
    assert (desk.at(c) - p - P(40, 30)).manhattanLength() < 4 and desk.steps() == n + 1
    assert b.mol.xyz[a] == m.xyz[a] and b.mol.bonds == m.bonds
    h = B._own_h(m, c)[0]
    assert np.allclose(np.subtract(b.mol.xyz[h], b.mol.xyz[c]), np.subtract(m.xyz[h], m.xyz[c]))  # its hydrogens come along
    was = b.mol
    desk.drag(desk.at(c), desk.at(c) + P(0, 50), R)  # the whole molecule turns about its middle
    assert np.allclose(np.mean(b.mol.xyz, 0), np.mean(was.xyz, 0)) and length(b.mol, a, c) == pytest.approx(length(was, a, c))
    assert b.mol != was and desk.sc.undo.undoText() == "turn atoms"
    was, p = b.mol, desk.at(a)
    desk.drag(p, p + P(50, 0), keys=SHIFT)
    assert np.ptp(np.subtract(b.mol.xyz, was.xyz), axis=0) == pytest.approx([0, 0, 0], abs=1e-9) and b.mol != was
    desk.click(desk.at(a))
    assert desk.sc.selected_atoms() == [a]
    desk.click(desk.at(c), keys=CTRL)
    assert desk.sc.selected_atoms() == [a, c]
    desk.click(P(40, 300))
    assert not desk.sc.selected_atoms()


def test_a_distance_an_angle_and_a_dihedral_are_set_exactly(desk):
    b = desk.b
    b.choose("n-Butyl")
    desk.click(desk.middle)
    chain = desk.heavy()
    for k, value in ((2, 1.6), (3, 100), (4, 60)):
        desk.sc.select_atoms(chain[:k])
        assert b.measure.isEnabled()
        b.measure.setValue(value)
        assert B.measure(b.mol, chain[:k]) == pytest.approx(value, abs=0.01)
    assert length(b.mol, *chain[:2]) == pytest.approx(1.6, abs=0.01)
    b.choose("Cyclohexane")
    b.click(-1, (30, 0, 0))
    ring = B.ring(b.mol, *[t[:2] for t in b.mol.bonds if b.mol.z[t[0]] == b.mol.z[t[1]] == 6][-1])
    desk.sc.select_atoms(ring[:2])
    n = desk.steps()
    b.measure.setValue(2)
    assert desk.steps() == n and "ring" in desk.w.statusBar().currentMessage() and b.measure.value() == pytest.approx(1.53, abs=0.05)


def test_the_mirror_image_is_the_other_hand(desk):
    b = desk.b
    b.choose("Alanine Ala")
    desk.click(desk.middle)
    a, n = b.mol, next(i for i in desk.heavy() if B._own_h(b.mol, i) and len(b.mol.around(i)) == 4 and len(B._own_h(b.mol, i)) == 1)
    hand = lambda m: np.sign(np.linalg.det([np.subtract(m.xyz[j], m.xyz[n]) for j in list(m.around(n))[:3]]))
    b.b_mirror.click()
    assert hand(b.mol) == -hand(a)
    b.b_mirror.click()
    assert np.allclose(b.mol.xyz, a.xyz)


# ---- rings -----------------------------------------------------------------------------------------------------------
def test_naphthalene_and_tetralin_from_a_click_on_a_bond(desk):
    b = desk.b
    b.choose("Benzene")
    desk.click(desk.middle)
    assert b.mol.formula == "C6H6" and np.ptp(b.hand.pixels(b.mol.xyz)[:, 2]) < 1e-3  # it faces the viewer
    desk.click(desk.at(*desk.bond()))
    assert b.mol.formula == "C10H8" and desk.steps() == 2 and clear(b.mol) and not B.strained(b.mol)
    assert [o for *_, o in b.mol.bonds].count(1.5) == 11
    x = np.array(b.mol.xyz)
    assert np.linalg.svd(x - x.mean(0))[1][2] < 0.1
    desk.w.a_undo.trigger()
    b.choose("Cyclohexane")
    desk.click(desk.at(*desk.bond()))
    assert b.mol.formula == "C10H12" and clear(b.mol) and all(B.missing(b.mol, i) == 0 for i in range(len(b.mol.z)))


def test_rings_on_a_hydrogen_and_spiro_at_a_carbon(desk):
    b = desk.b
    b.choose("Cyclopentane")
    desk.click(desk.middle)
    i = next(i for i in desk.heavy() if b.hand.hit(desk.at(i)) == (i,))
    desk.click(desk.at(i))
    assert b.mol.formula == "C9H16" and clear(b.mol) and [sum(b.mol.z[j] == 6 for j in b.mol.around(k)) for k in desk.heavy()].count(4) == 1
    b.choose("Benzene")
    h = next(i for i, z in enumerate(b.mol.z) if z == 1 and b.hand.hit(desk.at(i)) == (i,))
    desk.click(desk.at(h))
    assert b.mol.formula == "C15H20" and clear(b.mol)


def test_fusing_again_and_again_closes_a_bay():
    ring = next(f for f in F.built_in() if f.name == "Benzene")
    m = B.place(B.Molecule(), (0, 0, 0), ring)
    for _ in range(6):  # round the first ring: coronene, the last ones sharing atoms with their neighbours
        free = [(i, j) for i, j, o in m.bonds if i < 6 and j < 6 and B._own_h(m, i) and B._own_h(m, j)]
        if free:
            m = B.fuse(m, *free[0], ring)
    assert m.formula in ("C18H12", "C22H12", "C24H12") and clear(m, 1.4) and all(B.missing(m, i) == 0 for i in range(len(m.z)))
    assert all(len([j for j in m.around(i) if m.z[j] != 1]) <= 3 for i in range(len(m.z)))


def test_there_is_no_ring_where_there_is_no_room():
    ring = {f.name: f for f in F.built_in()}
    m = B.place(B.Molecule(), (0, 0, 0), ring["Acetylacetonate acac⁻"])
    with pytest.raises(ValueError, match="no room"):
        i, j = next((i, j) for i, j, _ in m.bonds if 8 in (m.z[i], m.z[j]))
        B.fuse(m, i, j, ring["Benzene"])
    with pytest.raises(ValueError, match="no ring side"):
        B.fuse(m, 0, 1, ring["Methanol"])


@needs_dll
@pytest.mark.parametrize("how", ["UFF", "HF/STO-3G"])
def test_clean_up_closes_a_drawn_ring(desk, monkeypatch, how):
    if how != "UFF":
        monkeypatch.setattr(dusk, "library_reads", lambda key: key != "bonds")
    elif not dusk.library_reads("bonds"):
        pytest.skip("a library without the force field")
    b = desk.b
    b.choose("n-Butyl")
    desk.click(desk.middle)
    c = [i for i in desk.heavy() if sum(b.mol.z[j] == 1 for j in b.mol.around(i)) == 3]
    desk.drag(desk.at(c[0]), desk.at(c[1]))
    assert B.strained(b.mol)  # HF alone, which knows no bonds, would leave a chain
    b.clean_up()
    assert wait(lambda: b.run is None), b.note.text()
    assert b.note.text().startswith(f"{how}: optimised"), b.note.text()
    assert all(1.5 < length(b.mol, i, j) < 1.6 for i, j, _ in b.mol.bonds if b.mol.z[i] == b.mol.z[j] == 6)


# ---- what a click must not do ----------------------------------------------------------------------------------------
LIB = {f.name: f for f in F.built_in()}


def alone(what):
    return B.place(B.Molecule(), (0, 0, 0), LIB.get(what, what))


def sound(m):
    """No radical: the charges and the hydrogens fit."""
    return m.multiplicity == 1


def bond_of(m, *z):
    return next((i, j) for i, j, _ in m.bonds if sorted((m.z[i], m.z[j])) == sorted(z))


def test_an_aromatic_bond_does_not_change_by_a_click():
    for what in ("Benzene", "Pyrrole"):
        with pytest.raises(ValueError, match="aromatic"):
            B.cycle(alone(what), 0, 1)


def test_no_bond_gets_an_order_its_atoms_cannot_have():
    chloride, thiol = B.change(alone("C"), 1, "Cl"), B.change(alone("C"), 1, "S")
    with pytest.raises(ValueError, match="stays single"):
        B.cycle(chloride, *bond_of(chloride, 6, 17))
    double = B.cycle(thiol, *bond_of(thiol, 6, 16))
    assert double.formula == "CH2S" and B.cycle(double, *bond_of(double, 6, 16)).formula == "CH4S"
    oxide = B.grow(alone("Trimethylphosphine PMe₃"), 0, "O", (0, 0, 1))
    oxide = B.cycle(oxide, *bond_of(oxide, 8, 15))
    assert oxide.formula == "C3H9OP" and sound(oxide)
    sulfoxide = B.grow(B.change(thiol, next(h for h in B._own_h(thiol, thiol.z.index(16))), "C"), 0, "H", (0, 0, 1))
    s = sulfoxide.z.index(16)
    sulfoxide = B.grow(sulfoxide, s, "O", (0, 0, 1))
    assert B.cycle(sulfoxide, *bond_of(sulfoxide, 8, 16)).formula == "C2H6OS"


@pytest.mark.parametrize("name, formula, charge", [("Aqua H₂O", "FeH2O", 0), ("Ammine NH₃", "FeH3N", 0), ("Pyridine py", "C5H5FeN", 0), ("Cyanide CN⁻", "CFeN", -1),
                                                   ("Methanol", "CH4FeO", 0), ("Hydroxy OH", "FeHO", 0), ("Phenyl C₆H₅", "C6H5Fe", 0), ("Cyclopentadienide Cp⁻", "C5H5Fe", -1)])
def test_a_ligand_keeps_its_hydrogens_on_a_metal_and_a_group_gives_one(name, formula, charge):
    for m in (B.change(alone("Fe"), 0, LIB[name]), B.grow(alone("Fe"), 0, LIB[name], (1, 0, 0))):
        assert (m.formula, m.charge) == (formula, charge) and clear(m)


def test_a_bond_drawn_to_a_metal_leaves_the_hydrogens():
    m = B.place(alone("Fe"), (6, 0, 0), "N")
    m = B.join(m, 0, 1)
    assert m.formula == "FeH3N" and m.around(0) == {1: 1}


@pytest.mark.parametrize("name, charge", [("Pyridine py", 1), ("Triphenylphosphine PPh₃", 1), ("Cyanide CN⁻", 0), ("Acetate OAc⁻", 0), ("Nitro NO₂", 0), ("Carbonyl CO", 1)])
def test_a_lone_pair_given_to_carbon_costs_a_charge(name, charge):
    m = B.change(alone("C"), 1, LIB[name])
    assert m.charge == charge and sound(m)


def test_a_full_atom_takes_no_more_bonds(desk):
    m = alone("C")
    for _ in range(4):
        m = B.change(m, next(i for i, z in enumerate(m.z) if z == 1), "F")
    for op in (lambda: B.grow(m, 0, "C", (1, 0, 0)), lambda: B.join(B.place(m, (9, 0, 0), "C"), 0, 5)):
        with pytest.raises(ValueError, match="all its bonds"):
            op()
    assert B.binds(m) == [] and 0 not in B.binds(alone("Acetone"))[1:]
    b = desk.b
    desk.click(desk.middle)
    b.fill.setChecked(False)
    p = desk.at(0)
    desk.drag(p, p + P(90, -50))  # hydrogens not filled in: the new atom still takes the place of one
    assert b.mol.formula == "C2H3" and len(b.mol.around(desk.heavy()[0])) == 4


def test_a_second_mouse_button_leaves_nothing_held_down(desk):
    desk.click(desk.middle)
    one, style, far = desk.b.mol, desk.pl.iren.interactor.GetInteractorStyle(), P(60, 300)
    for mode, first, second in (("build", R, L), ("build", QtCore.Qt.MiddleButton, L), ("move", R, L)):
        desk.b.tools[mode].click()
        QTest.mousePress(desk.pl, first, NONE, far)
        QTest.mousePress(desk.pl, second, NONE, desk.at(0))
        QTest.mouseRelease(desk.pl, second, NONE, desk.at(0) + P(20, 0))  # no click: that would open the menu
        QTest.mouseRelease(desk.pl, first, NONE, far)
        QtWidgets.QApplication.processEvents()
        if (menu := QtWidgets.QApplication.activePopupWidget()) is not None:
            menu.close()
        assert desk.b.hand.drag is None and style.GetState() == 0 and desk.b.mol.z[0] == one.z[0], mode


def test_keys_in_the_list_of_fragments_stay_there(desk):
    desk.click(desk.middle)
    desk.w.activateWindow()
    lib = desk.b.library.list
    lib.setFocus()
    assert wait(lib.hasFocus, 5000)
    lib.setCurrentRow(0)
    QTest.keyClick(lib, QtCore.Qt.Key_PageDown)
    assert lib.currentRow() > 0 and not desk.sc.selected_atoms()
    desk.sc.select_atoms([0])
    QTest.keyClick(lib, QtCore.Qt.Key_Delete)
    assert desk.b.mol.formula == "CH4"


def test_tidy_up_keeps_a_square_plane_and_bends_so2():
    m = alone("Ni")
    for d in ((1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)):
        m = B.grow(m, 0, LIB["Cyanide CN⁻"], d)
    m = B.relax(m)
    c = list(m.around(0))
    assert sorted(round(B.measure(m, (a, 0, b)) / 90) for a, b in combinations(c, 2)) == [1, 1, 1, 1, 2, 2]
    assert all(min(abs(B.measure(m, (a, 0, b)) - t) for t in (90, 180)) < 6 for a, b in combinations(c, 2))
    so2 = B.make((16, 8, 8), ((0, 0, 0), (2.7, 0.2, 0), (-2.7, 0.2, 0)), ((0, 1, 2), (0, 2, 2)))
    assert 100 < B.measure(B.relax(so2), (1, 0, 2)) < 130


def test_nothing_is_placed_in_what_is_there(desk):
    b = desk.b
    b.choose("Benzene")
    desk.click(desk.middle)
    desk.click(desk.middle)
    assert b.mol.formula == "C6H6" and desk.steps() == 1 and "no room" in desk.w.statusBar().currentMessage()
    desk.w.a_undo.trigger()
    b.choose("C")
    QTest.mouseClick(desk.pl, L, NONE, P(200, 300))
    QTest.mouseDClick(desk.pl, L, NONE, P(200, 300))
    assert b.mol.formula == "CH4"


def test_a_charged_ring_keeps_its_charge_when_fused():
    for host in ("Cyclohexane", "Benzene"):
        m = alone(host)
        i, j = next((i, j) for i, j, _ in m.bonds if m.z[i] == m.z[j] == 6)
        new = B.fuse(m, i, j, LIB["Cyclopentadienide Cp⁻"])
        assert new.charge == -1 and clear(new, 1.4)


def test_atoms_behind_the_camera_are_not_hit(desk):
    desk.b.choose("Anthracene")
    desk.click(desk.middle)
    c, x = desk.pl.camera, np.array(desk.b.mol.xyz)
    c.SetPosition(*x.mean(0))
    c.SetFocalPoint(*x[0])
    behind = np.flatnonzero((x - x.mean(0)) @ (x[0] - x.mean(0)) < 0)
    hits = {h for a in range(0, desk.pl.width(), 40) for y in range(0, desk.pl.height(), 40) for h in desk.b.hand.hit(P(a, y))}
    assert hits and not hits & set(behind.tolist())


def test_alt_and_a_click_change_nothing(desk):
    desk.click(desk.middle)
    desk.b.choose("N")
    desk.click(desk.at(0), keys=ALT)
    assert desk.b.mol.formula == "CH4"


def test_a_cut_bond_leaves_room_for_the_new_hydrogens():
    e = alone("n-Hexane")
    i, j = next((i, j) for i, j, _ in e.bonds if e.z[i] == e.z[j] == 6 and not any(len(B._own_h(e, k)) == 3 for k in (i, j)))
    two = B.cut(e, i, j)
    assert two.formula == "C6H16" and clear(two)
    ring = alone("Cyclohexane")
    assert B.cut(ring, *ring.bonds[0][:2]).formula == "C6H14"  # opened, in one piece


# ---- the keyboard ----------------------------------------------------------------------------------------------------
def test_an_element_is_chosen_by_typing_it_in_the_view(desk):
    b, sc = desk.b, desk.sc
    for keys, what in (("n", "N"), ("cl", "Cl"), ("o", "O"), ("br", "Br"), ("h", "H")):
        b.typed = ("", 0.0)
        for k in keys:
            QTest.keyClick(sc, k)
        assert b.what == what and b.elements[what].isChecked()
    assert sc.hydrogens and not sc.labels_on  # H and L are not the view's shortcuts here
    b.tools["select"].click()
    QTest.keyClick(sc, "n")
    assert b.what == "H"


def test_building_without_the_mouse(desk):
    b, sc = desk.b, desk.sc
    b.b_add.click()
    assert b.mol.formula == "CH4" and sc.selected_atoms() == [0] and "selected atom" in b.b_add.text()
    b.b_add.click()
    assert b.mol.formula == "C2H6"
    desk.w.activateWindow()
    sc.setFocus()
    assert wait(sc.hasFocus, 5000)
    QTest.keyClick(sc, QtCore.Qt.Key_PageDown)
    first = sc.selected_atoms()
    QTest.keyClick(sc, QtCore.Qt.Key_PageUp, SHIFT)
    assert len(sc.selected_atoms()) == 2 and sc.selected_atoms()[0] == first[0]
    sc.select_atoms([])
    b.choose("Benzene")
    b.b_add.click()
    assert b.mol.formula == "C8H12" and len({*sc.fragments()}) == 2
    x = np.array(b.mol.xyz)
    assert B._near(x[sc.fragments() == 0], b.mol, np.flatnonzero(sc.fragments() == 0)) > 2.5 * ANGSTROM
    sc.select_atoms(desk.bond(1.5))
    b.b_add.click()
    assert b.mol.formula == "C12H14"
    it = b.library.list.item(0)
    b.library.list.setCurrentItem(it)
    sc.select_atoms([])
    b.library.list.setFocus()
    QTest.keyClick(b.library.list, QtCore.Qt.Key_Return)
    assert b.mol.formula == "C18H20"
    for k in b.findChildren(QtWidgets.QWidget):
        if isinstance(k, (QtWidgets.QComboBox, QtWidgets.QLineEdit, QtWidgets.QListWidget)) and not isinstance(k.parent(), QtWidgets.QAbstractSpinBox):
            assert k.accessibleName(), k


# ---- the library -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("f", F.built_in(), ids=lambda f: f.name.encode("ascii", "replace").decode())
def test_every_fragment_is_sound_and_goes_on_a_hydrogen(f):
    m = f.mol
    assert f.group in F.GROUPS and not B.strained(m) and clear(m, 1.45)
    assert all(B.missing(m, i) == 0 for i in range(len(m.z)))
    assert sum(m.z) % 2 == m.charge % 2 or f.name.startswith("Nitro")  # no radical; NO2 alone is one
    on = B.change(B.place(B.Molecule(), (0, 0, 0), "C"), 1, f)
    assert len(on.around(0)) == 4 and len(on.z) == len(m.z) + 4 - bool(B._own_h(m, f.binds)) and clear(on, 1.45)
    again = F.from_dict(json.loads(json.dumps(F.to_dict(f))))
    assert again.mol.bonds == m.bonds and again.mol.charges == m.charges and np.allclose(again.mol.xyz, m.xyz, atol=2e-3)


def test_the_library_is_a_selection_with_one_name_each():
    names = [f.name for f in F.built_in()]
    assert 80 < len(names) < 150 and len(set(names)) == len(names) and {f.group for f in F.built_in()} == set(F.GROUPS) - {F.OWN}


def test_the_amino_acids_are_left_handed():
    for f in F.built_in():
        if f.group != "Amino acids" or f.name.startswith("Glycine"):
            continue
        m = f.mol
        acid = lambda j: m.z[j] == 6 and sum(m.z[k] == 8 for k in m.around(j)) == 2
        c = next(i for i in range(len(m.z)) if m.z[i] == 6 and any(m.z[j] == 7 for j in m.around(i)) and any(map(acid, m.around(i))))
        n, co, h = (next(j for j in m.around(c) if t(j)) for t in (lambda j: m.z[j] == 7, acid, lambda j: m.z[j] == 1))
        r = next(j for j in m.around(c) if j not in (n, co, h))
        x = np.array(m.xyz) - m.xyz[c]
        assert np.linalg.det(x[[co, r, n]]) > 0, f.name  # seen from the hydrogen CO, R, N go round clockwise


def test_search_and_kinds(desk):
    lib = desk.b.library
    shown = lambda: [lib.list.item(k).text() for k in range(lib.list.count())]
    assert "Benzene" in shown() and "Water" not in shown()
    lib.group.setCurrentText("Solvents")
    assert "Water" in shown() and "Benzene" not in shown()
    lib.search.setText("boc")
    assert shown() == ["Boc"]
    lib.search.setText("c10h8n2")
    assert shown() == ["2,2'-Bipyridine bpy"]
    lib.search.setText("nothing like it")
    assert not shown() and not lib.empty.isHidden()
    lib.search.setText("toluene")
    r = lib.list.visualItemRect(lib.list.item(0))
    QTest.mouseClick(lib.list.viewport(), L, pos=r.center())
    assert desk.b.what.name == "Toluene" and "Toluene" in desk.b.chip.text() and not any(k.isChecked() for k in desk.b.elements.values())


def test_own_fragments_are_kept_renamed_and_deleted(make, tmp_path):
    d = Desk(make())
    b, lib = d.b, d.b.library
    b.choose("Toluene")
    d.click(d.middle)
    carbon = next(i for i in d.heavy() if len(B._own_h(b.mol, i)) == 3)
    d.sc.select_atoms([i for i in d.heavy() if i != carbon])  # the ring, cut off at the methyl group
    lib.add_built()
    w = lib.window
    assert w.f.mol.formula == "C6H6" and w.atom.currentData() == w.f.binds and b.mol.formula == "C7H8"
    w.name.setText("benzene")
    w.box.accepted.emit()
    assert "already" in w.error.text() and w.isVisible()
    w.name.setText("My ring: a/b")
    w.box.accepted.emit()
    assert lib.group.currentText() == F.OWN and lib.now().name == "My ring: a/b" and b.what.name == "My ring: a/b"
    files = list((tmp_path / "data/fragments").glob("*.json"))
    assert len(files) == 1
    d2 = Desk(make(ini="other.ini"))  # the next start
    lib = d2.b.library
    lib.group.setCurrentText(F.OWN)
    lib.list.setCurrentRow(0)
    lib.edit()
    lib.window.name.setText("Ring")
    at = lib.window.atom
    at.setCurrentIndex((at.currentIndex() + 1) % at.count())
    binds = at.currentData()
    lib.window.box.accepted.emit()
    assert F.own(files[0].parent)[0][0].name == "Ring" and F.own(files[0].parent)[0][0].binds == binds and len(list(files[0].parent.iterdir())) == 1
    d2.click(d2.middle)
    assert d2.b.mol.formula == "C6H6"
    lib.sure = lambda f: False
    lib.delete()
    assert files[0].exists()
    lib.sure = lambda f: True
    lib.delete()
    assert not files[0].exists() and not lib.list.count() and not lib.empty.isHidden() and d2.b.what == "C"


def test_a_fragment_from_a_file_and_an_atom_chosen_in_the_picture(desk, tmp_path):
    from nosgui.fragment_list import spots
    lib, path = desk.b.library, tmp_path / "ethanol.xyz"
    path.write_text("3\n\nC 0 0 0\nC 1.5 0 0\nO 2 1.3 0\n")
    lib.add_file(path)
    w = lib.window
    assert w.name.text() == "ethanol"
    x, y = spots(F.flat(w.f.mol), 400, 260, 18)[2] + [(w.pic.width() - 400) / 2, (w.pic.height() - 260) / 2]
    QTest.mouseClick(w.pic, L, pos=P(round(x), round(y)))
    assert w.atom.currentData() == 2
    w.reject()
    said = []
    lib.said.connect(lambda *a: said.append(a))
    path.write_text("no molecule")
    lib.add_file(path)
    assert said and said[0][0] == "error"


@pytest.mark.parametrize("text", ["", "[]", "{", '{"name": "x"}', '{"name": "x", "binds": 9, "atoms": "C 0 0 0", "bonds": ""}',
                                  '{"name": "x", "binds": 1, "atoms": "C 0 0 nan", "bonds": ""}', '{"name": "x", "binds": 1, "atoms": "Qq 0 0 0", "bonds": ""}',
                                  '{"name": "x", "binds": 1, "atoms": "C 0 0 0", "bonds": "1-2:1"}'])
def test_a_damaged_file_is_skipped_named_and_left_alone(tmp_path, text):
    good = F.save(tmp_path, F.built_in()[20])
    (tmp_path / "bad.json").write_text(text)
    mine, bad = F.own(tmp_path)
    assert [f.name for f in mine] == [good.name] and bad == ["bad.json"] and (tmp_path / "bad.json").read_text() == text
    assert F.save(tmp_path, F.built_in()[20]).path != good.path  # never written over another
