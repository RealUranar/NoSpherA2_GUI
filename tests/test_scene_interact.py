import json, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtWidgets

from nosgui import looks, scene_interact as SI
from nosgui.cube import ANGSTROM
from nosgui.start import GALLERY, StartPage
from nosgui.structure import Structure
from nosgui.viewer import SceneView

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def w():
    v = SceneView()
    v.resize(600, 450)
    v.pl.render_window.SetSize(600, 450)  # off screen it has no size, and the mouse no place
    yield v
    v.close()


def ethanol():
    """C2 O with six H: two elements to grow through, hydrogens to select."""
    z = np.array([6, 6, 8, 1, 1, 1, 1, 1, 1])
    xyz = np.array([[0, 0, 0], [1.52, 0, 0], [2.0, 1.35, 0], [-0.4, 1.0, 0], [-0.4, -0.5, 0.9], [-0.4, -0.5, -0.9],
                    [1.9, -0.5, 0.9], [1.9, -0.5, -0.9], [2.95, 1.35, 0]]) * ANGSTROM
    return Structure(z, xyz)


def at(w, p):
    """Display point of world point p, as the mouse would be there."""
    w.pl.render()
    ren = w.pl.renderer
    ren.SetWorldPoint(*p, 1.0)
    ren.WorldToDisplay()
    return tuple(map(int, ren.GetDisplayPoint()[:2]))


def front(w, radius):
    """The world point of a sphere about the view centre that faces the camera."""
    c = w.pl.camera
    d = np.subtract(c.position, c.focal_point)
    return np.asarray(c.focal_point) + radius * d / np.linalg.norm(d)


def texts(menu):
    return [a.text() for a in menu.actions() if a.text()]


def ball(w, key="surf", r=6.0):
    """A sphere far bigger than the atom inside, coloured by the height z of each face."""
    m = pv.Sphere(radius=r, theta_resolution=40, phi_resolution=40)
    w.add_surface(key, f"{key}.obj", values=m.cell_centers().points[:, 2], title="height", mesh=m)
    return m


def test_chip_appears_with_the_selection_and_gives_the_atoms_their_own_look(w, monkeypatch):
    w.set_structure(ethanol())
    ia, form = w.interact, w.mol_controls.layout()
    assert form.itemAt(0, QtWidgets.QFormLayout.SpanningRole).widget() is ia.chip and ia.chip.isHidden()
    w.select_atoms([0, 1, 2])
    assert not ia.chip.isHidden() and ia.c_text.text() == "3 atoms selected (C, O)" and not ia.c_look.isHidden()
    assert ia.c_look.text() == "View onto plane" and not ia.c_clear.isEnabled()
    r0, n = w.atom_r.copy(), w.undo.count()
    ia.c_style.setCurrentIndex(3)
    ia.c_style.activated.emit(3)  # Space filling
    assert all(w.atom_over[i] == {"style": "spacefill"} for i in (0, 1, 2)) and (w.atom_r[:3] > r0[:3]).all()
    assert np.allclose(w.atom_r[3:], r0[3:]) and w.undo.count() == n + 1 and ia.c_clear.isEnabled()
    monkeypatch.setattr(SI, "ask_colour", lambda *a: "#00ff00")
    ia.c_colour.click()
    assert tuple(w.atom_rgb()[1]) == (0, 255, 0) and tuple(w.atom_rgb()[3]) != (0, 255, 0)
    ia.c_size.setValue(1.5)
    ia.c_label.click()
    assert w.atom_over[2] == {"style": "spacefill", "colour": "#00ff00", "scale": 1.5, "label": True}
    w.undo.undo()  # the label
    assert "label" not in w.atom_over[2] and not ia.c_label.isChecked() and ia.c_size.value() == 1.5
    w.undo.redo()
    assert ia.c_label.isChecked()
    ia.c_hide.click()
    assert not w.visible_mask()[:3].any() and w.visible_mask()[3:].all()
    assert w.selected == [] and ia.chip.isHidden()  # nothing unseen stays selected
    w.select_atoms([0, 1, 2])
    assert ia.c_clear.text() == "Reset atoms" and ia.c_clear.accessibleName() in ("", "Reset atoms")
    ia.c_clear.click()
    assert not w.atom_over and w.visible_mask().all() and ia.c_style.currentIndex() == 0 and ia.c_size.value() == 1.0
    w.undo.undo()
    assert w.atom_over[0]["hidden"] is True
    w.select_atoms([])
    assert ia.chip.isHidden()
    for b in (ia.c_style, ia.c_size, ia.c_colour, ia.c_label, ia.c_hide, ia.c_clear, ia.c_select, ia.b_elements):
        assert b.accessibleName() or b.text(), b


def test_select_by_element_grow_invert_hydrogens_and_within(w):
    w.set_structure(ethanol())
    ia = w.interact
    m = ia.select_menu(w)
    assert texts(m) == ["Element", "Whole molecule", "Grow selection by one bond", "Invert selection", "Hydrogens",
                        "Within 4 Å of the selection"]
    el = m.actions()[0].menu()
    assert texts(el) == ["H", "C", "O"]
    el.actions()[2].trigger()
    assert w.selected == [2]
    w.actions()["select_grow"].trigger()  # Ctrl+G
    assert sorted(w.selected) == [1, 2, 8] and w.actions()["select_grow"].shortcut().toString() == "Ctrl+G"
    ia.grow()
    assert sorted(w.selected) == [0, 1, 2, 6, 7, 8]
    w.invert_selection()
    assert sorted(w.selected) == [3, 4, 5]
    next(a for a in ia.select_menu(w).actions() if a.text() == "Hydrogens").trigger()
    assert sorted(w.selected) == [3, 4, 5, 6, 7, 8]
    w.select_atoms([8])
    ia.select_molecules()
    assert len(w.selected) == 9
    s = ethanol()
    far = Structure(np.r_[s.z, 2], np.r_[s.xyz, [[30.0, 0, 0]]])  # a helium 16 Å away: not within 4 Å, another molecule
    w.set_structure(far)
    w.select_atoms([0])
    ia.select_within()
    assert sorted(w.selected) == list(range(9))
    ia.select_molecules()
    assert 9 not in w.selected
    w.set_hydrogens(False)
    w.select_atoms([0])
    ia.grow()
    assert sorted(w.selected) == [0, 1]  # a hidden atom is not selected


def test_review_fixes_cell_toggle_select_menu_thumbnails_and_texts(w, monkeypatch):
    from nosgui import tour
    from importlib.resources import files
    ia = w.interact
    cell = w.actions()["crystal_cell"]
    assert not cell.isEnabled()  # no structure
    w.set_structure(ethanol())
    assert not cell.isEnabled() and not ia.toggles["crystal_cell"].isEnabled()  # no cell: nothing to toggle
    s = ethanol()
    s.cell = np.eye(3) * 12.0
    w.set_structure(s)
    assert cell.isEnabled() and ia.toggles["crystal_cell"].isEnabled()

    m = ia.select_menu(w)  # opened again and again: one Element submenu, not one more each time
    for _ in range(3):
        m.aboutToShow.emit()
    app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert len(m.findChildren(QtWidgets.QMenu)) == 1 and texts(m)[0] == "Element"
    assert texts(m.findChildren(QtWidgets.QMenu)[0]) == ["H", "C", "O"]

    w.select_atoms([3])
    ia.menu(dict(kind="atom", atom=3)).actions()[1].trigger()  # Hide, from the right-click menu
    assert not w.visible_mask()[3] and w.selected == []

    ia.save_view("here")
    pix = ia.thumbnail("here")
    assert ia.thumbnail("here") is pix
    w.set_atoms([0, 1, 2], colour="#ff00ff", scale=2.0)  # the scene changed, the camera did not
    assert ia.thumbnail("here") is not pix and ia.thumbnail("here").toImage() != pix.toImage()
    monkeypatch.setattr(w, "_offscreen", lambda *a, **k: 1 / 0)
    w.set_atoms([0], colour="#00ffff")
    assert ia.thumbnail("here").isNull() and ia._thumbs["here"][1] is not None and not ia._thumbs["here"][1].isNull()
    monkeypatch.undo()
    assert not ia.thumbnail("here").isNull()  # a failure is not kept

    from nosgui.start import GALLERY
    assert all("at once" in g["summary"] or "calculation" in g["summary"] or "computed" in g["summary"]
               for g in GALLERY if g["id"] in ("packing", "residual", "esp"))


def test_element_colours_list_the_elements_present_and_are_undone(w, monkeypatch):
    w.set_structure(ethanol())
    d = w.interact.element_colours()
    assert list(d.rows) == ["H", "C", "O"] and not d.rows["O"][1].isEnabled()
    assert d.rows["O"][0].accessibleName() == "Colour of O" and d.rows["O"][1].accessibleName() == "Reset the colour of O"
    monkeypatch.setattr(SI, "ask_colour", lambda *a: "#123456")
    n = w.undo.count()
    d.rows["O"][0].click()
    assert w.elem_colours == {"O": "#123456"} and tuple(w.atom_rgb()[2]) == (0x12, 0x34, 0x56) and d.rows["O"][1].isEnabled()
    assert w.undo.count() == n + 1
    d.rows["O"][1].click()
    assert w.elem_colours == {} and not d.rows["O"][1].isEnabled()
    w.undo.undo()
    assert w.elem_colours == {"O": "#123456"} and d.rows["O"][1].isEnabled()  # the open window follows
    d.close()


def test_context_menu_has_the_actions_of_its_target(w, tmp_path, monkeypatch):
    w.set_structure(ethanol())
    ia = w.interact
    m = ia.menu(dict(kind="empty"))
    assert texts(m) == ["Look", "Select", "Reset view", "Export image…"]
    assert texts(m.actions()[0].menu()) == looks.names()
    from nosgui.scene_style import save_preset  # a saved look is offered here too, and its name puts it on
    save_preset(tmp_path, "Mine", {"theme": {"lobe_pos": "#00aa00"}})
    save_preset(tmp_path, "Glossy", {"theme": {}})  # named like a built-in look: that one is meant
    w.looks_folder = tmp_path
    sub = ia.menu(dict(kind="empty")).actions()[0].menu()
    assert texts(sub) == [*looks.names(), "Mine"]
    sub.actions()[-1].trigger()
    assert w.theme["look"] == "Mine" and w.theme["lobe_pos"] == "#00aa00"
    w.undo.undo()
    said = []
    w.notice.connect(lambda *a: said.append(a))
    (tmp_path / "Mine.json").unlink()
    sub.actions()[-1].trigger()  # its file went meanwhile: said, not raised
    assert said and said[0][0] == "error" and "Mine" in said[0][1] and w.theme["look"] == "Default"
    next(a for a in m.actions()[0].menu().actions() if a.text() == "Publication").trigger()
    assert w.theme["look"] == "Publication" and w.undo.undoText() == "look"
    w.undo.undo()
    m = ia.menu(dict(kind="atom", atom=2))
    assert texts(m) == ["Select molecule", "Hide", "Style", "Colour…", "Label", "Measure from here", "Centre here"]
    act = lambda m, text: next(a for a in m.actions() if a.text() == text)
    assert texts(act(m, "Style").menu()) == ["As the molecule", "Ball and stick", "Sticks", "Space filling", "Wireframe"]
    act(m, "Style").menu().actions()[2].trigger()
    act(m, "Label").trigger()
    assert w.atom_over == {2: {"style": "sticks", "label": True}}
    assert act(ia.menu(dict(kind="atom", atom=2)), "Label").isChecked()
    act(m, "Select molecule").trigger()
    assert len(w.selected) == 9
    w.select_atoms([0, 1])
    monkeypatch.setattr(SI, "ask_colour", lambda *a: "red")
    act(ia.menu(dict(kind="atom", atom=1)), "Colour…").trigger()  # a selected atom: the whole selection
    assert w.atom_over[0]["colour"] == w.atom_over[1]["colour"] == "#ff0000" and "colour" not in w.atom_over[2]
    act(ia.menu(dict(kind="atom", atom=5)), "Hide").trigger()  # another one: that atom alone
    assert not w.visible_mask()[5] and w.visible_mask()[[0, 1]].all()
    act(m, "Measure from here").trigger()
    assert w.mode == "distance" and w.pending == [2]
    w.click_atom(8)
    assert w.meas[0]["atoms"] == [2, 8]
    w.set_mode("select")
    act(m, "Centre here").trigger()
    assert np.allclose(w.pl.camera.focal_point, w.structure.xyz[2])

    x = np.linspace(-2, 3, 11)
    g = np.exp(-((x[:, None, None]) ** 2 + x[None, :, None] ** 2 + x[None, None, :] ** 2))
    from test_viewer import write_cube
    w.add_cube("rho", write_cube(tmp_path / "x_rho.cube", g), iso=0.2)
    w.add_cube("mo", write_cube(tmp_path / "x_mo.cube", g - 0.3), iso=0.1)
    t = dict(kind="surface", key="rho", layer=0, part="+", at=(0, 0, 0), actor="rho:+", point=0, cell=0)
    m = ia.menu(t)
    assert texts(m) == ["Hide", "Show only", "Colour…", "Opacity", "Select in list"]
    assert texts(act(m, "Opacity").menu()) == ["25 %", "50 %", "75 %", "100 %"]
    actor, n = w.pl.actors["rho:+"], w.undo.count()
    act(m, "Opacity").menu().actions()[0].trigger()
    act(m, "Colour…").trigger()
    assert w.layers("rho")[0]["opacity"] == 0.25 and w.layers("rho")[0]["colours"] == {"+": "#ff0000", "-": None}
    assert w.pl.actors["rho:+"] is actor and actor.prop.opacity == 0.25 and w.undo.count() == n + 2
    act(m, "Show only").trigger()
    assert w.layers("rho")[0]["visible"] and not any(l["visible"] for l in w.layers("mo")) and w.undo.count() == n + 3
    w.undo.undo()
    assert all(l["visible"] for l in w.layers("mo"))
    act(m, "Hide").trigger()
    assert not w.layers("rho")[0]["visible"] and not w.pl.actors["rho:+"].GetVisibility()
    w.undo.undo()
    act(m, "Select in list").trigger()
    assert w.sel == "rho" and w.objs["rho"]["active"] == 0


def test_hover_names_an_atom_a_mapped_value_and_an_isovalue(w, tmp_path):
    s = Structure(np.array([8]), np.zeros((1, 3)))
    w.set_structure(s)
    ia = w.interact
    assert ia.hover_text(*at(w, (0, 0, 0))) == "O1 (O)" and ia.hover_text(3, 3) == ""
    ball(w)
    w.reset_view()
    p = front(w, 6.0)
    x, y = at(w, p)
    t = ia.target(x, y)
    assert t["kind"] == "surface" and (t["key"], t["layer"], t["part"]) == ("surf", 0, "surf") and np.allclose(t["at"], p, atol=0.2)
    title, value, key = ia.hover_text(x, y).replace("\n", ": ").split(": ")
    assert (title, key) == ("height", "surf") and abs(float(value) - p[2]) < 0.4  # the face under the mouse
    w.remove("surf")
    g = np.linspace(-2, 3, 11)
    v = np.exp(-(g[:, None, None] ** 2 + g[None, :, None] ** 2 + g[None, None, :] ** 2) / 4)
    from test_viewer import write_cube
    w.add_cube("rho", write_cube(tmp_path / "x_rho.cube", v, z=(1,)), iso=0.3)  # a sphere of radius 2.2 around the atom
    w.reset_view()
    assert ia.hover_text(*at(w, front(w, 2.19))) == "rho: isovalue 0.3"
    w.set_theme(bar={"density": "A"})
    assert ia.hover_text(*at(w, front(w, 2.19))) == "rho: isovalue 2.025 e/Å³"
    assert ia.eventFilter(w.pl, QtCore.QEvent(QtCore.QEvent.Leave)) is False and not ia._timer.isActive()


def test_double_click_on_a_colour_bar_edits_the_range_of_its_layer(w):
    w.set_structure(Structure(np.array([8]), np.zeros((1, 3))))
    ball(w)
    ia, l = w.interact, w.layers("surf")[0]
    w.pl.render()
    x, y = int(0.94 * 600), int(0.3 * 450)  # on the bar at the right edge
    assert ia.bar_at(x, y) == "surf:surf" and ia.bar_at(300, 200) is None and ia.target(x, y) == dict(kind="bar", bar="surf:surf")
    assert ia.bar_layer("surf:surf") == ("surf", l) and ia.bar_layer("atoms") is None
    e = ia.double_click(x, y)
    assert isinstance(e, SI.RangeEditor) and e.sym.isChecked() and l["clim"] is None
    assert e.sym.text() == "Symmetric about zero" and e.lo.accessibleName() == "Lowest value of the colour range"  # the Inspector's words
    assert e.findChild(QtWidgets.QLabel, "groupHeading").text() == "Colour range of surf"
    lo, hi = e.shown()
    assert np.isclose(lo, -hi) and e.lo.text() == f"{lo:.6g}"
    n = w.undo.count()
    e.auto.click()
    assert l["clim"] is None and l["symmetric"] is False and w.undo.count() == n + 1
    assert np.allclose(e.shown(), (-6, 6), atol=0.2) and e.lo.text() == f"{e.shown()[0]:.6g}"
    e.keep.click()  # Keep this range
    assert e.fixed.isChecked() and np.allclose(l["clim"], e.shown()) and l["clim"] == [float(e.lo.text()), float(e.hi.text())]
    e.lo.setText("-1")
    e.hi.setText("2.5")
    e.hi.editingFinished.emit()
    assert l["clim"] == [-1.0, 2.5] and tuple(w.pl.actors["surf:surf"].mapper.scalar_range) == (-1.0, 2.5)
    e.lo.setText("3")
    e.lo.editingFinished.emit()
    assert l["clim"] == [-1.0, 2.5] and not e.note.isHidden()  # 3 to 2.5 is no range: said, not set
    w.undo.undo()
    l = w.layers("surf")[0]  # undo puts the layers back as they were: new dicts
    assert np.allclose(l["clim"], (-6, 6), atol=0.2)
    assert json.loads(json.dumps(w.state()))["objects"][0]["layers"][0]["clim"] == l["clim"]
    e.close()
    for b in (e.auto, e.sym, e.fixed, e.lo, e.hi, e.keep):
        assert b.accessibleName() or b.text()
    assert ia.double_click(*at(w, (0, 0, 0))) is None  # elsewhere: centres


def test_views_are_saved_with_the_scene_and_listed_with_thumbnails(w):
    w.set_structure(ethanol())
    ia = w.interact
    a = w.actions()["view_save"]
    assert a.shortcut().toString() == "Ctrl+B" and a.text() == "Save this view"
    a.trigger()
    w.rotate(azimuth=70, elevation=20)
    assert ia.save_view() == "View 2" and list(w.views) == ["View 1", "View 2"]
    st = json.loads(json.dumps(w.state()))
    assert st["views"] == w.views
    pix = ia.thumbnail("View 1")
    assert not pix.isNull() and pix.width() <= 96 and pix.height() <= 72 and ia.thumbnail("View 1") is pix  # made once
    assert pix.toImage() != ia.thumbnail("View 2").toImage()  # each from its own direction
    p = ia.views_popup(QtCore.QPoint(0, 0))
    assert [p.list.item(i).text() for i in range(2)] == ["View 1", "View 2"] and not p.list.item(0).icon().isNull()
    assert p.hint.isHidden() and p.list.accessibleName() == "Saved views"
    p.list.itemClicked.emit(p.list.item(0))
    assert np.allclose(w.camera_state()["position"], w.views["View 1"]["position"])
    p.list.setCurrentRow(1)
    p.delete.click()
    assert list(w.views) == ["View 1"] and p.list.count() == 1
    p.save.click()
    assert list(w.views) == ["View 1", "View 2"] and p.list.count() == 2
    p.close()

    v2 = SceneView()
    try:
        v2.restore({**st, "structure": None})
        assert v2.views == st["views"]
        v2.restore_view("View 2")
        assert np.allclose(v2.camera_state()["up"], st["views"]["View 2"]["up"])
    finally:
        v2.close()


def test_look_along_a_bond_and_at_a_plane(w):
    s = ethanol()
    w.set_structure(s)
    ia = w.interact
    w.select_atoms([0, 1])
    assert ia.c_look.text() == "View along bond" and not ia.c_look.isHidden()
    ia.c_look.click()
    c = w.pl.camera
    d = np.subtract(c.position, c.focal_point)
    assert np.allclose(d / np.linalg.norm(d), [1, 0, 0], atol=1e-6)  # the bond C1-C2 points at the viewer
    w.select_atoms([0, 1, 2])
    ia.look_along()
    d = np.subtract(c.position, c.focal_point)
    assert np.allclose(np.abs(d / np.linalg.norm(d)), [0, 0, 1], atol=1e-6)  # C, C, O lie in the xy plane
    w.select_atoms([0])
    assert ia.c_look.isHidden()
    ia.look_along()  # nothing to look along: nothing happens
    assert np.allclose(w.axis_vector("x"), [1, 0, 0]) and np.allclose(w.axis_vector((0, 3, 0)), [0, 1, 0])


def test_quick_toggles_follow_the_actions_and_the_cell_is_kept_with_the_scene(w):
    s = ethanol()
    s.cell = np.eye(3) * 12.0
    w.set_structure(s)
    ia = w.interact
    assert list(ia.toggles) == ["hydrogens", "labels", "crystal_cell", "axes", "parallel"]
    assert [b.text() for b in ia.toggles.values()] == ["H", "Labels", "Cell", "Axes", "Ortho"] and ia.b_views.text() == "Views"
    assert ia.toggles["crystal_cell"].accessibleName() == "Unit cell" and ia.strip.parent() is w
    assert "cell" in w.pl.actors and ia.toggles["crystal_cell"].isChecked()
    n = w.undo.count()
    ia.toggles["crystal_cell"].click()
    assert not w.cell_on and not {"cell", "cellaxes"} & set(w.pl.actors) and ia.toggles["crystal_cell"].text() == "Cell"
    assert w.state()["display"]["cell"] is False and w.undo.count() == n + 1
    w.set_labels(True)  # from anywhere: the button follows
    assert ia.toggles["labels"].isChecked() and ia.toggles["labels"].text() == "Labels"
    ia.toggles["hydrogens"].click()
    assert not w.hydrogens
    st = w.state()
    w.undo.undo()
    w.undo.undo()
    w.undo.undo()
    assert w.cell_on and "cell" in w.pl.actors and ia.toggles["crystal_cell"].isChecked()
    w.restore({**st, "structure": None})
    assert not w.cell_on and "cell" not in w.pl.actors and not ia.toggles["crystal_cell"].isChecked()
    w.set_axes(True)  # off screen there is no interactor: no gizmo, no error
    assert w.axes_on and ia.gizmo(False) is True


def test_right_drag_opens_no_menu_and_a_right_click_does(w, monkeypatch):
    from PySide6.QtGui import QMouseEvent
    w.set_structure(ethanol())
    ia, opened = w.interact, []
    monkeypatch.setattr(ia, "_popup", lambda q, at: opened.append(q))

    def mouse(kind, x, y, button=QtCore.Qt.RightButton):
        e = QMouseEvent(kind, QtCore.QPointF(x, y), QtCore.QPointF(x, y), button, button, QtCore.Qt.NoModifier)
        assert ia.eventFilter(w.pl, e) is False  # VTK gets every event: right-drag still zooms
    mouse(QtCore.QEvent.MouseButtonPress, 100, 100)
    mouse(QtCore.QEvent.MouseButtonRelease, 100, 140)
    app.processEvents()
    assert not opened
    mouse(QtCore.QEvent.MouseButtonPress, 100, 100)
    mouse(QtCore.QEvent.MouseButtonRelease, 101, 101)
    app.processEvents()
    assert opened == [QtCore.QPoint(101, 101)]
    e = QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(50, 50), QtCore.QPointF(50, 50), QtCore.Qt.NoButton,
                    QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    ia.eventFilter(w.pl, e)
    assert not ia._timer.isActive()  # a drag: no tooltip
    e = QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(50, 50), QtCore.QPointF(50, 50), QtCore.Qt.NoButton,
                    QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
    ia.eventFilter(w.pl, e)
    assert ia._timer.isActive() and ia._timer.interval() == 300
    ia._timer.stop()


# ---- the gallery ---------------------------------------------------------------------------------------------------
def wait(cond, ms=20000):
    t = QtCore.QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 50)
    return cond()


@pytest.fixture
def make(tmp_path):
    from nosgui.main import Main
    made = []

    def make(library=None):
        m = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", library)
        m.resize(1500, 950)
        made.append(m)
        return m
    yield make
    for m in made:
        m.close()


def test_gallery_has_a_card_per_kind_of_data_whose_files_are_bundled():
    from nosgui.project import EXAMPLES
    from nosgui.workflow import load_workflows
    wfs = {d["id"]: d for d in load_workflows()}
    assert [g["id"] for g in GALLERY] == ["density", "esp", "nci", "hirshfeld", "critical", "packing", "residual", "reaction"]
    for g in GALLERY:
        assert "example" in wfs[g["task"]] if "task" in g else (EXAMPLES / g["folder"] / g["file"]).is_file(), g["id"]
    p = StartPage(list(wfs.values()))
    got = []
    p.galleryChosen.connect(got.append)
    assert [c.accessibleName() for c in p.gallery][:2] == ["Example: Electron density", "Example: ESP on the density"]
    assert not set(p.gallery) & set(p.cards)
    p.gallery[5].activated.emit()
    assert got == ["packing"]
    p.search.setText("packing")  # a search is for a task: the examples step aside
    assert not any(c.shown for c in p.gallery) and p.gallery_heading.isHidden()
    p.search.setText("")
    assert all(c.shown for c in p.gallery) and not p.gallery_heading.isHidden()


def test_gallery_cards_load_a_scene(make):
    m = make()  # no library: nothing is run
    assert [b.text() for b in m.empty_examples] == ["Crystal packing", "Residual density map", "ESP on the density"]
    m.empty_examples[0].click()
    assert wait(lambda: m.scene.structure is not None and m.scene.show_mode == "packing")
    assert m.scene.crystal is not None and m.centre.currentWidget() is m.scene and len(m.scene.structure.z) > 20
    m.scene.set_crystal_view("asu")
    m.start.gallery[5].activated.emit()  # shown already: only the view asked for
    assert m.scene.show_mode == "packing"
    m.open_gallery("residual")
    assert wait(lambda: "sucrose_diff.cube" in m.scene.keys())
    assert "sucrose_diff.cube:+" in m.scene.pl.actors
    m.open_gallery("critical")  # a task's example: filled in (and run where there is a library)
    p = m.current_panel()
    assert p is not None and p.wf["id"] == "basins" and p.files["wfn"].endswith("epoxide.gbw")


def test_a_gallery_card_of_a_task_runs_its_example_and_shows_the_result(make):
    from test_worker import DLL
    if not DLL.exists():
        pytest.skip(f"no DLL at {DLL}")
    m = make(DLL)
    m.start.gallery[0].activated.emit()  # Electron density
    assert m.current_panel().wf["id"] == "maps" and wait(lambda: m.queue.jobs and m.queue.jobs[0]["status"] != "running" and
                                                         any(k.endswith("epoxide_rho.cube") for k in m.scene.keys()), 120000)
    assert m.queue.jobs[0]["status"] == "done" and m.centre.currentWidget() is m.scene


def test_tab_goes_from_colour_to_element_colours_and_on(w):
    assert w.m_colour.nextInFocusChain() is w.interact.b_elements
    assert w.interact.b_elements.nextInFocusChain() is w.m_bond_one


@pytest.mark.parametrize("by, bar, unit, f", [("m_def.cube", {"density": "A"}, "Δρ (e/Å³)", 6.748334),
                                              ("m_esp.cube", {"potential": "kJ"}, "ESP (kJ/mol e⁻¹)", 2625.4996)])
def test_range_editor_and_hover_speak_the_unit_of_the_bar(w, tmp_path, by, bar, unit, f):
    from test_viewer import gauss, write_grid_cube
    w.set_structure(Structure(np.array([1]), np.zeros((1, 3))))
    w.add_cube("rho", write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss(w=4.0)), iso=0.05,
               colour_by=write_grid_cube(tmp_path / by, 0.1 * gauss(centre=(1, 0, 0), w=4.0)))
    w.set_theme(bar=bar)
    w.reset_view()
    ia, before = w.interact, w.pl.actors["rho:+"].mapper.scalar_range
    x, y = at(w, front(w, 2.6))
    raw = ia.value(ia.target(x, y))
    assert raw and ia.hover_text(x, y) == f"{unit}: {f * raw:.4g}\nrho"
    e = SI.RangeEditor(ia, "rho:+")
    assert e.shown() == pytest.approx([f * v for v in before], rel=1e-5)
    e.keep.click()
    e.keep.click()
    assert w.pl.actors["rho:+"].mapper.scalar_range == pytest.approx(before, rel=1e-5)  # the picture stays
    e.lo.setText("-0.5")
    e.hi.setText("0.25")
    e.hi.editingFinished.emit()
    assert w.layers("rho")[0]["clim"] == pytest.approx([-0.5 / f, 0.25 / f]) and e.shown() == pytest.approx((-0.5, 0.25))
    e.close()
    w.edit("rho", slice=True, axis="z")
    e = SI.RangeEditor(ia, "rho:slice")
    slim = w.objs["rho"]["slim0"]
    e.keep.click()
    assert w.objs["rho"]["slim"] == pytest.approx(slim, rel=1e-5)
    e.close()


def test_hover_on_a_slice_gives_the_maps_own_value(w, tmp_path):
    from test_viewer import ds, gauss, write_grid_cube
    w.add_cube("rho", write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss()))
    w.edit("rho", slice=True)
    d, ia = ds(w, "rho:slice"), w.interact
    low = w.objs["rho"]["slim0"][0]
    i = int(np.argmin(np.linalg.norm(d.points - [4.0, 4.0, 0], axis=1)))  # far out: far below the colours' lower end
    v = ia.value(dict(key="rho", layer=w.objs["rho"].layer(field="axis")["id"], part="slice", actor="rho:slice", point=i, cell=0))
    assert v == pytest.approx(0.3 * np.exp(-(d.points[i] ** 2).sum()), abs=1e-6) and 0 <= v < low / 10


def test_selecting_an_element_leaves_out_hidden_atoms(w):
    w.set_structure(ethanol())
    w.select_element("H")
    n = len(w.selected)
    w.set_hydrogens(False)  # the selection stays whole and the chip says so
    assert len(w.selected) == n and f"{n} of them hidden" in w.interact.c_text.text()
    w.select_element("H")
    assert not w.selected
