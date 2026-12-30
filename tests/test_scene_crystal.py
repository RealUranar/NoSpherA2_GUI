"""Crystal views of the 3D scene: what is shown, picking back to the asymmetric unit, ellipsoids, contacts, parts."""
import json, math, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtWidgets

import nosgui.crystal as X
from nosgui.cube import ANGSTROM
from nosgui.scene_crystal import H_RADIUS, ellipsoid_frames
from nosgui.structure import load_structure, read_structure
from nosgui.viewer import SceneView
from test_worker import REPO

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
T = REPO / "tests"
SUCROSE, EPOXIDE, THPP, UF6 = (T / p for p in ("sucrose_fchk_SF/sucrose.cif", "epoxide_gbw/epoxide.cif", "disorder/thpp.cif",
                                              "UF6_test/UF6.cif"))
pytestmark = pytest.mark.skipif(not T.is_dir(), reason=f"NoSpherA2 repo not found at {REPO}")


@pytest.fixture
def w():
    v = SceneView()
    v.resize(600, 450)
    yield v
    v.close()


def wait(cond, ms=10000):
    t = QtCore.QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 20)
    return cond()


@pytest.mark.parametrize("path,counts", [
    (SUCROSE, {"asu": 45, "molecules": 45, "cell": 90, "packing": 180, "cluster": 765}),
    (EPOXIDE, {"asu": 7, "molecules": 7, "cell": 28, "packing": 56, "cluster": 105}),
    (UF6, {"asu": 15, "molecules": 52, "cell": 104, "packing": 208, "cluster": 783}),  # U and F on special positions
])
def test_atom_counts_per_display_mode(w, path, counts):
    w.set_structure(load_structure(path))
    assert w.crystal is not None and w.show_mode == "molecules" and len(w.structure.z) == counts["molecules"]
    assert w.crystal_box.isVisibleTo(w.mol_controls) and "cell" in w.pl.actors and "cellaxis-a-labels" in w.pl.actors
    for mode, n in counts.items():
        w.set_crystal_view(mode, n=(2, 1, 1))
        assert len(w.structure.z) == n == len(w.origin.atom), mode
        assert w.x_show.currentData() == mode and w.actions()[f"crystal_show_{mode}"].isChecked()
    w.set_crystal_view("cluster", radius=3.0)
    assert len(w.structure.z) < counts["cluster"]
    w.set_structure(read_structure(T / "intermolecular_nci/unit.xyz"))  # a molecule: no crystal, no panel
    assert w.crystal is None and w.origin is None and not w.crystal_box.isVisibleTo(w.mol_controls)
    assert not w.actions()["crystal_show_cell"].isEnabled()


def test_picked_symmetry_copy_names_its_parent(w):
    w.set_structure(load_structure(SUCROSE))
    w.set_crystal_view("cell")
    i = int(np.flatnonzero(w.origin.op == 1)[3])  # an atom made by the 2-fold screw
    parent = int(w.origin.atom[i])
    picked, clicked = [], []
    w.atomPicked.connect(picked.append)
    w.atomClicked.connect(clicked.append)
    w.click_atom(i)
    code = X.symmetry_code(1, w.origin.cell[i])
    assert picked == [i] and w.asu_index(i) == parent and clicked[0]["atom"] == parent and clicked[0]["code"] == code
    assert clicked[0]["parent"] == w.crystal.labels[parent] and clicked[0]["label"] == w.crystal.labels[parent]
    assert sorted(w.displayed([parent])) == sorted([i, int(np.flatnonzero(w.origin.atom == parent)[0])])
    w.set_symmetry_codes(True)
    assert w.atom_labels()[i] == f"{w.crystal.labels[parent]}_{code}"
    w.set_labels(True)
    assert "labels-labels" in w.pl.actors
    w.add_measurement([i, int(w.displayed([parent])[0])])  # labels of a measurement carry the code too
    assert code in w.measurements()[0]["label"]
    w.set_crystal_view("asu")  # x,y,z itself: no code
    assert w.atom_labels()[:2] == ["O1", "O2"]


def test_ellipsoids_count_size_orientation_and_npd():
    w = SceneView()
    w.resize(600, 450)
    notes = []
    w.notice.connect(lambda kind, text: notes.append((kind, text)))
    w.set_structure(load_structure(SUCROSE))
    assert notes and notes[0][0] == "info" and "H11" in notes[0][1] and "H12b" in notes[0][1]  # HAR hydrogens
    w.set_structure(load_structure(SUCROSE))  # the same file again: said once per session
    assert len(notes) == 1 and "H11" in w.x_info.text()
    w.set_style("ellipsoids")
    surf = w.pl.actors["atoms"].mapper
    surf.Update()
    m = surf.dataset
    assert len(np.unique(m["atom"])) == len(w.structure.z) == 45 and "rings" in w.pl.actors
    assert w.m_style.currentText() == "Displacement ellipsoids"
    M, kind = ellipsoid_frames(w._U, w.structure.z, 0.5)
    assert (kind == 2).sum() == 2 and (kind[w.structure.z == 1] != 0).all() and (kind[w.structure.z > 1] == 0).all()

    def extent(atom):
        m = w.pl.actors["atoms"].mapper
        m.Update()
        m = m.dataset
        p = m.points[m["atom"] == atom] - w.structure.xyz[atom]
        return p, np.linalg.norm(p, axis=1)

    # the longest axis of O1 against U computed here from the CIF: U_cart = sum_ij U^ij a_i a_j^T with U^ij = U_ij a*_i a*_j
    c = X.read_crystal(SUCROSE)
    a = X.cell_matrix(*c.params)  # rows a, b, c in Å
    rl = np.linalg.norm(np.linalg.inv(a).T, axis=1)
    U = sum(c.u_cif[0][i, j] * rl[i] * rl[j] * np.outer(a[i], a[j]) for i in range(3) for j in range(3))
    vals, vecs = np.linalg.eigh(U)
    o1 = int(np.flatnonzero(w.origin.atom == 0)[0])
    p, r = extent(o1)
    far = p[np.argmax(r)] / r.max()
    assert abs(far @ vecs[:, 2]) > 0.98
    assert r.max() == pytest.approx(math.sqrt(X.chi2_3_quantile(0.5) * vals[2]) * ANGSTROM, rel=0.02)
    h = int(np.flatnonzero((w.structure.z == 1) & (kind == 1))[0])
    assert extent(h)[1].max() == pytest.approx(H_RADIUS, rel=1e-6)  # riding H: small fixed sphere
    r50 = r.max()
    w.set_probability(0.9)
    assert extent(o1)[1].max() / r50 == pytest.approx(math.sqrt(X.chi2_3_quantile(0.9) / X.chi2_3_quantile(0.5)), rel=1e-3)
    assert extent(h)[1].max() == pytest.approx(H_RADIUS, rel=1e-6)
    w.set_h_spheres(False)
    assert ellipsoid_frames(w._U, w.structure.z, 0.9, False)[1][h] == 0 and w.atom_r[h] > H_RADIUS
    w.close()


def test_hydrogen_bonds_and_contacts_in_a_cluster(w):
    w.set_structure(load_structure(SUCROSE))
    w.set_crystal_view("cluster", radius=3.5)
    w.set_hbonds(True)
    hb = X.hbonds(w.structure)
    rows = w.contacts_table()
    assert len(rows) == len(hb) > 7 and "contacts" in w.pl.actors and w.actions()["crystal_hbonds"].isChecked()
    assert all(r["kind"] == "H-bond" and "···" in r["label"] and r["distance"] <= 2.7 and r["angle"] >= 110 for r in rows)
    assert any("_" in r["label"].split("···")[1] for r in rows)  # an acceptor in a neighbour carries its symmetry code
    w.set_contacts(True)
    assert len(w.contacts_table()) > len(hb) and {r["kind"] for r in w.contacts_table()} == {"H-bond", "contact"}
    got = []
    w.contactPicked.connect(got.append)
    w.hover_contact(0)
    assert "contact-hover-labels" in w.pl.actors
    w.pick_contact(1)
    assert got[0]["label"] == rows[1]["label"] and w.selected_atoms() == rows[1]["atoms"]
    w.hide_atoms([rows[0]["ends"][1]])  # a contact to a hidden atom is not drawn
    assert len(np.unique(w._contact_cells)) < len(w.contacts)
    w.set_hbonds(False)
    w.set_contacts(False)
    assert "contacts" not in w.pl.actors and not w.contacts_table()


def test_disorder_parts(w):
    w.set_structure(load_structure(THPP))
    assert w.x_part.count() == 3 and w.x_part.isVisibleTo(w.mol_controls)  # all parts, PART 1, PART 2
    assert len(w.structure.z) == 32
    for part in (1, 2):
        w.x_part.setCurrentIndex(w.x_part.findData(part))
        assert w.part == part and len(w.structure.z) == 26
        assert set(w.crystal.part[w.origin.atom]) <= {0, part}
    xyz1 = X.complete_molecules(w.crystal, 1)[0].xyz
    assert not np.allclose(np.sort(w.structure.xyz, 0), np.sort(xyz1, 0))
    w.set_crystal_view(part=None)
    assert len(w.structure.z) == 32
    w.set_structure(load_structure(SUCROSE))  # no parts: no selector
    assert not w.x_part.isVisibleTo(w.mol_controls)


def test_big_builds_run_in_a_thread(w):
    w.set_structure(load_structure(SUCROSE))
    w.threaded_builds = True
    done = []
    w.crystalChanged.connect(lambda: done.append(len(w.structure.z)))
    w.set_crystal_view("packing", n=(1, 1, 1))
    w.set_crystal_view("packing", n=(2, 2, 1))  # the later request wins
    assert "building" in w.pl.actors and len(w.structure.z) == 45
    assert wait(lambda: done)
    app.processEvents()
    assert done == [360] and "building" not in w.pl.actors


def test_crystal_view_in_state_round_trip(w, tmp_path):
    w.set_structure(load_structure(THPP))
    w.set_crystal_view("packing", part=2, n=(1, 2, 1), whole=False)
    w.set_style("ellipsoids")
    w.set_probability(0.3)
    w.set_hbonds(True)
    w.set_symmetry_codes(True)
    w.select_atoms([3, 4])
    w.view_along("c*")
    st = json.loads(json.dumps(w.state()))
    v = SceneView()
    v.resize(600, 450)
    assert v.restore(st) == []
    assert (v.show_mode, v.part, v.pack_n, v.whole, v.style, v.probability) == ("packing", 2, [1, 2, 1], False, "ellipsoids", 0.3)
    assert len(v.structure.z) == len(w.structure.z) and v.selected_atoms() == [3, 4] and v.hbonds_on and v.sym_codes
    assert np.allclose(v.camera_state()["position"], w.camera_state()["position"])
    assert v.state()["crystal"] == st["crystal"] and v.state()["display"] == st["display"]
    v.close()


def test_view_along_cell_and_reciprocal_axes(w):
    w.set_structure(load_structure(SUCROSE))
    c = w.crystal
    for axis, vec in (("b", c.cell[1]), ("c*", X.reciprocal_axes(c)[2])):
        w.view_along(axis)
        d = -np.asarray(w.pl.camera.GetDirectionOfProjection())
        assert d @ vec / np.linalg.norm(vec) == pytest.approx(1, abs=1e-6)


def test_hirshfeld_inputs_from_the_crystal(w, tmp_path):
    w.set_structure(load_structure(SUCROSE))
    asu, pack = w.hirshfeld_inputs(tmp_path / "hs")
    a, p = read_structure(asu), read_structure(pack)
    assert len(a.z) == 45 and len(p.z) == 16 * 45  # as Olex2's export: 16 neighbours within 4 Å
    assert np.linalg.norm(a.xyz[:, None] - p.xyz[None], axis=-1).min() > 1.0  # the molecule is not in its surroundings
    w.set_structure(load_structure(THPP))  # disorder: one part only
    asu, _ = w.hirshfeld_inputs(tmp_path / "thpp")
    assert len(read_structure(asu).z) == 26


def test_another_disorder_part_keeps_the_camera_and_what_the_atoms_still_shown_have(w):
    said, lists = [], []
    w.notice.connect(lambda kind, text: said.append(text))
    w.measurementsChanged.connect(lambda: lists.append(len(w.meas)))
    w.set_structure(load_structure(THPP))
    label = lambda i: w.atom_labels()[i]
    part = w.crystal.part[w.origin.atom]
    a, b, c = np.flatnonzero(part == 0)[-3:]
    d = int(np.flatnonzero(part == 1)[0])
    lab = [label(i) for i in (a, b, c, d)]
    w.add_measurement([a, b])
    w.add_measurement([a, d])
    w.select_atoms([a, d])
    w.set_atoms([b], colour="#00ff00")
    w.hide_atoms([c])
    value = w.meas[0]["value"]
    w.zoom(3.0)
    cam, n = w.camera_state(), len(w.structure.z)
    w.set_crystal_view(part=2)
    assert len(w.structure.z) < n and w.camera_state() == cam
    assert [m["label"] for m in w.meas] == [f"{lab[0]}–{lab[1]}"] and lists[-1] == 1  # the panel's list follows
    assert np.isclose(w.measure(w.meas[0]["atoms"]), value) and [label(i) for i in w.selected] == [lab[0]]
    assert {label(i) for i in w.atom_over} == {lab[1]} and {label(i) for i in w.hidden} == {lab[2]}
    assert len(said) == 1 and "1 measurement" in said[0]
    w.undo.undo()  # the hidden atom, by its new number
    assert not w.hidden and {label(i) for i in w.atom_over} == {lab[1]}
    w.set_structure(load_structure(THPP))  # opened again: nothing is carried over, and the view is framed
    assert not (w.meas or w.atom_over or w.selected) and w.camera_state() != cam


def test_a_molecule_hidden_as_a_whole_comes_back_with_another_part(w):
    w.set_structure(load_structure(THPP))
    for hide in (w.hide_atoms, w.interact.hide_atoms):  # Ctrl+H, and the button of the selection box
        w.set_crystal_view(part=1)
        w.set_atoms([0], colour="#00ff00")
        hide(range(len(w.structure.z)))
        assert not w.visible_mask().any()
        w.set_crystal_view(part=2)
        assert w.visible_mask().all() and list(w.atom_over.values()) == [{"colour": "#00ff00"}]
        w.clear_atoms()


def test_a_scene_without_measurements_empties_their_list(w):
    w.set_structure(load_structure(EPOXIDE))
    scene = w.state()
    w.add_measurement([0, 1])
    assert w.m_meas.count() == 1
    w.restore(scene)
    assert not w.meas and w.m_meas.count() == 0


def test_undo_never_acts_on_another_symmetry_copy(w):
    w.set_symmetry_codes(True)
    w.set_structure(load_structure(EPOXIDE))
    w.set_crystal_view("cell")
    i = next(i for i, k in enumerate(w.atom_labels()) if "_" in k)
    name = w.atom_labels()[i]
    w.set_atoms([i], colour="#ff00ff")
    w.set_crystal_view("cluster")
    painted = lambda: {w.atom_labels()[i] for i in w.atom_over}
    kept = painted()
    assert kept <= {name}
    w.undo.undo()
    assert painted() == set()
    w.undo.redo()
    assert painted() == kept
    w.set_crystal_view("cell")
    w.undo.undo()
    w.undo.redo()
    assert painted() == {name}


def test_ellipsoid_choices_show_ellipsoids(w):
    w.set_structure(load_structure(SUCROSE))
    for box in (w.x_prob, w.x_ell):
        w.set_style("ball-stick")
        box.activated.emit(1)
        assert w.style == "ellipsoids"
    w.set_style("ball-stick")
    w.x_pc.stepUp()
    assert w.style == "ellipsoids"


def test_radius_arrows_act_and_contacts_are_undone(w):
    w.set_structure(load_structure(EPOXIDE))
    w.set_crystal_view("cluster")
    r = w.cluster_radius
    w.x_radius.stepUp()  # an arrow click: no Enter needed
    assert w.cluster_radius == r + 0.5
    for box, name in ((w.x_hb, "hbonds_on"), (w.x_sc, "contacts_on"), (w.x_codes, "sym_codes"), (w.x_h, "h_spheres")):
        old = getattr(w, name)
        box.click()
        assert getattr(w, name) != old
        w.undo.undo()
        assert getattr(w, name) == old and box.isChecked() == old
