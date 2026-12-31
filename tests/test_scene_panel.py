import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest
from test_app import make  # noqa: F401 (the fixture)
from test_viewer import ds, gauss, names, water, write_grid_cube

from nosgui import looks, scene_panel
from nosgui.cube import ANGSTROM
from nosgui.scene_panel import Inspector, LayerList, LookButton, Palette
from nosgui.viewer import SceneView

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Qt = QtCore.Qt


@pytest.fixture
def w():
    v = SceneView()
    v.resize(600, 450)
    yield v
    v.close()


@pytest.fixture
def mo(w, tmp_path):
    """A two-lobed orbital "mo" and an ESP cube (not shown) on the same grid; returns the ESP's path."""
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    return write_grid_cube(tmp_path / "s_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02)


def rows(ll):
    return [(ll.id(it), it.text(2), it.checkState(0) == Qt.Checked) for it in ll.items()]


def test_the_list_mirrors_objects_and_layers_and_choosing_a_row_selects(w, mo):
    ll = LayerList(w)
    assert rows(ll) == [(("mol",), "Molecule", True), (("obj", "mo"), "mo", True), (("layer", "mo", 0), "Isosurface 0.05", True)]
    assert ll.id(ll.tree.currentItem()) == ("layer", "mo", 0)
    i = w.add_layer("mo", iso=0.01)
    w.add_layer("mo", "slice")
    assert [r[0] for r in rows(ll)][2:] == [("layer", "mo", 0), ("layer", "mo", i), ("layer", "mo", 2)]
    assert ll.id(ll.tree.currentItem()) == ("layer", "mo", 2)  # the active layer's row
    w.add_cube("esp", mo)
    assert ("obj", "esp") in [r[0] for r in rows(ll)] and ll.id(ll.tree.currentItem()) == ("layer", "esp", 0)
    ll.tree.setCurrentItem(ll.item("layer", "mo", i))  # a row chosen: its object selected, its layer the active one
    assert w.sel == "mo" and w.objs["mo"]["active"] == i and w.c_iso_box.text() == "0.01"
    ll.tree.setCurrentItem(ll.item("mol"))
    assert w.sel == ""
    w.select("esp")  # as a click in the Project tree does
    assert ll.id(ll.tree.currentItem()) == ("layer", "esp", 0)
    w.set_visible("mo", False)
    assert not ll.item("obj", "mo").checkState(0) == Qt.Checked
    w.remove("mo")
    assert [r[0] for r in rows(ll)] == [("mol",), ("obj", "esp"), ("layer", "esp", 0)]
    assert all(ll.tree.itemWidget(it, 3).accessibleName() for it in ll.items())


def test_add_duplicate_rename_and_delete_through_the_list(w, mo):
    ll = LayerList(w)
    w.add_cube("esp", mo)
    w.select("mo")
    ll.fill_add()
    acts = {a.text(): a for a in ll.add.menu().actions()}
    assert list(acts) == ["Isosurface", "Slice", "Surface coloured by"]
    assert [a.text() for a in acts["Surface coloured by"].menu().actions()] == ["esp"]
    acts["Isosurface"].trigger()
    assert [l["type"] for l in w.layers("mo")] == ["iso", "iso"] and "mo:+#1" in names(w)
    acts["Surface coloured by"].menu().actions()[0].trigger()
    assert w.layers("mo")[2]["colour_by"] == str(mo) and "mo:+#2" in w.bars
    w.edit("mo", 1, opacity=0.3, style="mesh")
    ll.duplicate(("layer", "mo", 1))
    copy = w.layers("mo")[3]
    assert (copy["opacity"], copy["style"], copy["name"]) == (0.3, "mesh", "Isosurface") and "mo:+#3" in names(w)
    w.edit("mo", 3, iso=0.03)
    assert ll.item("layer", "mo", 3).text(2) == "Isosurface 0.03"  # the copy's name follows its own isovalue
    ll.item("layer", "mo", 3).setText(2, "Outer")  # what the F2 editor commits
    assert copy["name"] == "Outer" and ll.item("layer", "mo", 3).text(2) == "Outer"
    ll.duplicate(("layer", "mo", 3))
    assert w.layers("mo")[4]["name"] == "Outer copy"  # a name the user gave is kept
    ll.delete(("layer", "mo", 4))
    ll.delete(("layer", "mo", 3))
    assert len(w.layers("mo")) == 3 and "mo:+#3" not in names(w)
    for i in (2, 1, 0):  # the last surface stays
        ll.delete(("layer", "mo", i))
    assert [l["id"] for l in w.layers("mo")] == [0]
    assert not {a.text().split("\t")[0]: a for a in ll.menu(("layer", "mo", 0)).actions()}["Delete"].isEnabled()
    told = []
    ll.visibilityChanged.connect(lambda k, on: told.append((k, on)))
    ll.delete(("obj", "mo"))  # Del on an object's row: out of the view
    assert "mo" not in w.objs and told == [("mo", False)]
    ll.fill_add()
    w.select("")
    ll.tree.setCurrentItem(None)
    ll.fill_add()
    assert not ll.add.menu().actions()[0].isEnabled()


def test_ticks_show_only_show_all_reset_and_apply_to_all_of_this_kind(w, mo, tmp_path):
    ll = LayerList(w)
    w.add_cube("mo2", write_grid_cube(tmp_path / "t_MO_4.cube", 0.2 * (gauss(centre=(0, -1.5, 0)) - gauss(centre=(0, 1.5, 0)))))
    w.add_cube("esp", mo)
    i = w.add_layer("mo", iso=0.01)
    ll.item("layer", "mo", i).setCheckState(0, Qt.Unchecked)
    assert not w.layers("mo")[1]["visible"] and not w.pl.actors["mo:+#1"].GetVisibility()
    ll.item("obj", "esp").setCheckState(0, Qt.Unchecked)
    assert not w.objs["esp"]["visible"]
    w.set_structure(water())
    ll.item("mol").setCheckState(0, Qt.Unchecked)
    assert not w.visible_mask().any()
    ll.show_all()
    assert w.visible_mask().all() and all(o["visible"] for o in w.objs.values()) and w.layers("mo")[1]["visible"]
    ll.show_only(("layer", "mo", i))
    assert [o["visible"] for o in w.objs.values()] == [True, False, False] and [l["visible"] for l in w.layers("mo")] == [False, True]
    ll.show_all()
    w.undo.clear()
    w.edit("mo", 0, opacity=0.4, style="dots", colours={"+": "#00ff00", "-": None}, iso=0.02)
    ll.apply_to_kind(("layer", "mo", 0))
    for key, n in (("mo", 1), ("mo2", 0)):
        l = w.layers(key)[n]
        assert (l["opacity"], l["style"], l["colours"]["+"]) == (0.4, "dots", "#00ff00") and l["iso"] != 0.02
    assert w.layers("esp")[0]["style"] == "solid" and w.undo.count() == 2  # another kind of data; one step for all
    ll.reset(("obj", "mo"))
    assert [(l["opacity"], l["style"], l["iso"]) for l in w.layers("mo")] == [(None, "solid", 0.05)] * 2 and w.undo.count() == 3
    w.undo.undo()
    assert w.layers("mo")[0]["style"] == "dots"


def test_a_swatch_opens_the_palette_and_sets_the_colour(w, mo):
    ll, insp = LayerList(w), Inspector(w)
    assert ll.item("layer", "mo", 0).icon(1).availableSizes()[0].width() == 28  # two swatches: both signs
    p = ll.pick_colour(("layer", "mo", 0), "-")
    assert isinstance(p, Palette) and len(p.findChildren(QtWidgets.QToolButton)) == len(scene_panel.PALETTE)
    p.findChildren(QtWidgets.QToolButton)[2].click()
    c = scene_panel.PALETTE[2]
    assert w.layers("mo")[0]["colours"] == {"+": None, "-": c} and w.pl.actors["mo:-"].prop.color == pv.Color(c)
    insp.pick_colour("+").pick("#123456")
    assert w.pl.actors["mo:+"].prop.color == pv.Color("#123456") and insp._resets[1][0].isVisibleTo(insp)
    insp._resets[1][0].click()  # the reset arrow beside the colour
    assert w.layers("mo")[0]["colours"] == {"+": None, "-": None} and not insp._resets[1][0].isVisibleTo(insp)
    w.edit("mo", 0, colour_by=str(mo))
    assert ll.pick_colour(("layer", "mo", 0)) is None  # in a colour scale: a gradient, no single colour to pick
    w.edit("mo", 0, pm=False, colour_by=None)
    assert ll.item("layer", "mo", 0).icon(1).availableSizes()[0].width() == 14


def test_the_inspector_takes_the_flat_controls_and_shows_the_sections_that_apply(w, mo):
    insp = Inspector(w)
    assert w.controls is insp and insp.isAncestorOf(w.c_iso) and insp.isAncestorOf(w.c_interval)
    shown = lambda: [s.head.text() for s in insp.sections if s.isVisibleTo(insp)]
    assert shown() == ["Surface", "Colour", "Style", "Slice"] and w.c_pm.text() == "Both signs"
    w.add_layer("mo", "slice")
    assert shown() == ["Colour", "Slice"] and not insp.r_one.isVisibleTo(insp)
    w.add_points("cp", [[0, 0, 0]], ["bond"])
    assert shown() == ["Style", "Critical points"] and not insp.r_style.isVisibleTo(insp)
    w.select("")
    assert shown() == [] and not insp.isEnabled()
    w.select("mo")
    w.set_active("mo", 0)
    insp.s_style.head.click()  # folded away
    assert not insp.s_style.body.isVisibleTo(insp)
    insp.style.setCurrentIndex(1)
    insp.material.setCurrentIndex(2)
    insp.outline.setCurrentIndex(1)
    insp.clip.setChecked(False)
    l = w.layers("mo")[0]
    assert (l["style"], l["material"], l["outline"], l["clip"]) == ("mesh", "soft", True, False)
    assert w.pl.actors["mo:+"].prop.style == "Wireframe" and w.state()["objects"][0]["layers"][0]["material"] == "soft"


def test_colour_scale_range_modes_and_the_pin_survive_an_isovalue_change(w, mo):
    insp = Inspector(w)
    scale_rows = lambda: [insp.s_colour.form.isRowVisible(r) for r in (insp.r_cmap, insp.r_mode, insp.r_range)]
    assert scale_rows() == [False] * 3 and insp.s_colour.form.isRowVisible(insp.r_one)  # one colour: no scale to set
    assert insp.one.isChecked() and not insp.by.isEnabled()  # nothing to colour by yet
    w.add_cube("esp", mo)
    w.select("mo")
    insp.by.click()
    l, a = w.layers("mo")[0], lambda: w.pl.actors["mo:+"].mapper
    assert l["colour_by"] == str(mo) and insp.by.isChecked() and scale_rows() == [True] * 3 and insp.mode.currentIndex() == 1
    sym = a().scalar_range
    assert sym[0] == -sym[1] and insp.hi.text() == f"{sym[1]:.4g}" and not insp.hi.isEnabled()
    insp.mode.setCurrentIndex(0)  # Automatic: the ends of the values
    auto = a().scalar_range
    assert (l["clim"], l["symmetric"]) == (None, False) and auto[0] != -auto[1]
    insp.cmap.setCurrentIndex(insp.cmap.findText("viridis"))
    insp.rev.setChecked(True)
    assert (l["cmap"], l["reversed"]) == ("viridis", True) and not insp.cmap.model().item(1).isEnabled()  # a group's heading
    insp.keep.click()  # Keep this range
    assert l["clim"] == pytest.approx(list(auto)) and insp.mode.currentIndex() == 2 and insp.lo.isEnabled()
    w.c_iso_box.setText("0.02")
    w.c_iso_box.editingFinished.emit()
    assert l["iso"] == 0.02 and a().scalar_range == pytest.approx(auto) and insp.mode.currentIndex() == 2
    insp.lo.setText("-0.5")
    insp.hi.setText("0.25")
    insp.hi.editingFinished.emit()
    assert l["clim"] == [-0.5, 0.25] and a().scalar_range == (-0.5, 0.25)
    insp.hi.setText("-3")  # below the low end: not a range
    insp.hi.editingFinished.emit()
    assert l["clim"] == [-0.5, 0.25] and insp.hi.text() == "0.25"
    reset = next(b for b, _ in insp._resets if b.accessibleName() == "Reset range")
    assert reset.isVisibleTo(insp)
    reset.click()
    assert (l["clim"], l["symmetric"]) == (None, True) and insp.mode.currentIndex() == 1 and not reset.isVisibleTo(insp)
    insp.one.click()
    assert l["colour_by"] is None and "mo:+" not in w.bars
    s = w.add_layer("mo", "slice")  # the slice: its own range field
    insp.mode.setCurrentIndex(2)
    assert w.objs["mo"].layer(s)["slim"] == tuple(w.objs["mo"]["slim0"])
    insp.lo.setText("-0.01")
    insp.hi.setText("0.01")
    insp.lo.editingFinished.emit()
    assert w.objs["mo"].layer(s)["slim"] == (-0.01, 0.01) and w.pl.actors["mo:slice"].mapper.scalar_range == (-0.01, 0.01)


def test_a_reset_arrow_shows_beside_what_differs_and_puts_it_back(w, mo):
    insp = Inspector(w)
    arrows = {b.accessibleName(): b for b, _ in insp._resets}
    assert not any(b.isVisibleTo(insp) for b in arrows.values())
    w.c_opacity.setValue(30)
    insp.style.setCurrentIndex(2)
    w.c_iso_box.setText("0.02")
    w.c_iso_box.editingFinished.emit()
    assert sorted(n for n, b in arrows.items() if b.isVisibleTo(insp)) == ["Reset isovalue", "Reset opacity", "Reset style"]
    assert insp.op_box.value() == 30
    n = w.undo.count()
    arrows["Reset opacity"].click()
    arrows["Reset isovalue"].click()
    l = w.layers("mo")[0]
    assert (l["opacity"], l["iso"], l["style"]) == (None, 0.05, "dots") and w.undo.count() == n + 2
    assert w.c_opacity.value() == 75 and not arrows["Reset opacity"].isVisibleTo(insp) and arrows["Reset style"].isVisibleTo(insp)
    insp.op_box.setValue(50)
    assert l["opacity"] == 0.5 and w.pl.actors["mo:+"].prop.opacity == 0.5


def test_a_histogram_marker_moves_the_isovalue_as_one_undo_step(w, mo):
    insp = Inspector(w)
    h = insp.hist
    insp.resize(360, 600)
    insp.show()
    i = w.add_layer("mo", iso=0.2)
    w.set_active("mo", 0)
    w.undo.clear()
    assert h.markers() == [(0, 0.05), (i, 0.2)] and h._counts(w.objs["mo"])[1].sum() > 0  # the negative lobe's counts
    assert h.grab().toImage().pixelColor(int(h.x_of(0.05)), 5) != h.grab().toImage().pixelColor(2, 5)  # a marker is drawn
    y, x0, x1 = h.height() // 2, int(h.x_of(0.05)) + 1, int(h.x_of(0.01))
    QTest.mousePress(h, Qt.LeftButton, pos=QtCore.QPoint(x0, y))
    assert w._coarse
    for x in (x0 - 5, (x0 + x1) // 2, x1):
        QTest.mouseMove(h, QtCore.QPoint(x, y))
        app.sendEvent(h, QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(x, y), h.mapToGlobal(QtCore.QPointF(x, y)),
                                           Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(h, Qt.LeftButton, pos=QtCore.QPoint(x1, y))
    l = w.layers("mo")
    assert l[0]["iso"] == pytest.approx(h.iso_at(x1)) and 0.008 < l[0]["iso"] < 0.013 and l[1]["iso"] == 0.2  # the nearest marker
    assert not w._coarse and w.undo.count() == 1 and w.c_iso_box.text() == f"{l[0]['iso']:.4g}"
    w.undo.undo()
    assert w.layers("mo")[0]["iso"] == 0.05


def test_a_slider_drag_is_one_undo_step_and_the_actions_name_it(w, mo):
    insp = Inspector(w)
    w.undo.clear()
    w.c_iso.sliderPressed.emit()
    for _ in range(3):
        w.c_iso.setValue(w.c_iso.value() - 20)
    w.c_iso.sliderReleased.emit()
    for v in (60, 50, 40):
        w.c_opacity.setValue(v)
    w.c_opacity.sliderReleased.emit()
    assert w.undo.count() == 2 and insp.op_box.value() == 40
    undo = w.undo.createUndoAction(w, "Undo")
    assert undo.text() == "Undo change of mo"
    undo.trigger()
    assert w.layers("mo")[0]["opacity"] is None and insp.op_box.value() == 75
    undo.trigger()
    assert w.layers("mo")[0]["iso"] == 0.05


def test_the_unit_button_shows_a_density_isovalue_in_e_per_cubic_angstrom(w, mo, tmp_path):
    insp = Inspector(w)
    assert not insp.unit.isVisibleTo(insp)  # an orbital is no density
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", 0.3 * gauss()))
    assert insp.unit.isVisibleTo(insp) and w.c_iso_box.text() == "0.05"
    insp.unit.click()
    assert insp.unit.text() == "e/Å³" and w.c_iso_box.text() == f"{0.05 * ANGSTROM**3:.4g}"
    assert w.theme["bar"]["density"] == "A"  # one unit for densities: the colour bars show e/Å³ too
    w.c_iso_box.setText("0.5")
    w.c_iso_box.editingFinished.emit()
    assert w.objs["rho"]["iso"] == pytest.approx(0.5 / ANGSTROM**3) and w.c_iso_box.text() == "0.5"
    w.select("mo")  # back in atomic units for what is no density
    assert w.iso_unit == 1.0 and w.c_iso_box.text() == "0.05"
    w.select("rho")
    assert insp.unit.text() == "e/Å³" and w.c_iso_box.text() == "0.5"
    w.set_theme(bar={"density": "au"})  # the bars' unit set elsewhere: the box follows
    assert insp.unit.text() == "e/bohr³" and w.iso_unit == 1.0 and float(w.c_iso_box.text()) == pytest.approx(0.5 / ANGSTROM**3, rel=1e-3)


def test_a_cube_dropped_on_an_isosurface_row_colours_it(w, mo):
    ll = LayerList(w)
    w.add_cube("esp", mo)
    tree = QtWidgets.QTreeWidget()  # as the Project tree: rows carry ("output", {...})
    for kind, path in (("cube", mo), ("log", "x.log")):
        QtWidgets.QTreeWidgetItem(tree, [kind]).setData(0, Qt.UserRole, ("output", {"kind": kind, "path": path}))
    tree.setCurrentItem(tree.topLevelItem(0))
    assert ll.drop_target(tree, ll.item("layer", "mo", 0)) == (str(mo), "mo", 0)
    assert ll.drop_target(tree, ll.item("obj", "mo")) == (str(mo), "mo", 0)  # the cube's own row: its isosurface
    assert ll.drop_target(tree, ll.item("mol")) is None and ll.drop_target(tree, ll.item("layer", "esp", 0)) is None  # itself
    tree.setCurrentItem(tree.topLevelItem(1))
    assert ll.drop_target(tree, ll.item("layer", "mo", 0)) is None  # a log is no cube
    ll.tree.setCurrentItem(ll.item("obj", "esp"))  # a row of the list itself dragged
    hit = ll.drop_target(ll.tree, ll.item("layer", "mo", 0))
    assert hit == (str(mo), "mo", 0)
    mime = QtCore.QMimeData()
    r = ll.tree.visualItemRect(ll.item("layer", "mo", 0))

    class Drop(QtGui.QDropEvent):  # a drop whose source is the list's own tree
        def source(self):
            return ll.tree
    ll.tree.dropEvent(Drop(QtCore.QPointF(r.center()), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert w.layers("mo")[0]["colour_by"] == str(mo) and "mapped" in ds(w, "mo:+").array_names
    told = []
    w.notice.connect(lambda kind, text: told.append(kind))
    ll.colour_by("no such file.cube", "mo", 0)
    assert told == ["error"] and w.layers("mo")[0]["colour_by"] == str(mo)


def test_the_look_button_shows_the_scene_in_every_look_and_the_saved_ones(w, mo, tmp_path, monkeypatch):
    insp = Inspector(w)  # its colour scales are those of looks.py, under their headings
    assert [c for c in insp._cmaps if c not in (None, ...)] == [c for group in looks.CMAPS.values() for c in group]
    assert [insp.material.itemData(i) for i in range(1, insp.material.count())] == list(looks.MATERIALS)
    b = LookButton(w, tmp_path)
    w.set_theme(lobe_pos="#00aa00")
    w.edit("mo", opacity=0.4)
    assert b.save("Mine").name == "Mine.json" and b.save("a/b") is None
    w.set_theme(lobe_pos="#2f6fe0")
    w.edit("mo", opacity=0.9)
    made = []
    thumb = looks.thumbnail
    monkeypatch.setattr(looks, "thumbnail", lambda *a: made.append(a[1]) or thumb(*a))
    b.fill()
    assert not made and len(b._todo) == len(looks.names())  # the pop-up opens without waiting for a picture
    while b._todo:
        b._next()  # one per turn of the event loop
    assert made == looks.names()
    b.fill()
    assert made == looks.names() and not b._todo  # the same scene: the pictures made for it
    w.rotate(30)
    b.fill()
    assert len(b._todo) == len(looks.names())  # seen from elsewhere: made anew
    while b._todo:
        b._next()
    grid = b.menu().actions()[0].defaultWidget()
    bs = grid.findChildren(QtWidgets.QToolButton)
    assert [x.text() for x in bs] == looks.names() and all(x.accessibleName() for x in bs)
    assert all(x.icon().pixmap(96, 96).size() == QtCore.QSize(96, 96) for x in bs)  # looks.thumbnail took the (w, h)
    assert bs[1].icon().pixmap(96, 96).toImage() != bs[looks.names().index("Dark presentation")].icon().pixmap(96, 96).toImage()
    bs[looks.names().index("Publication")].click()
    assert w.theme["look"] == "Publication" and w.theme["render"]["outline"] and "mo:outline:+" in names(w)
    assert [a.text() for a in b.menu().actions()[2:]] == ["Mine", "Save current look…", "Delete a saved look"]
    b.menu().actions()[2].trigger()  # the saved look put on again: a whole look, the outlines of Publication go
    assert w.theme["lobe_pos"] == "#00aa00" and w.layers("mo")[0]["opacity"] == 0.4
    assert w.theme["look"] == "Mine" and not w.theme["render"]["outline"] and "mo:outline:+" not in names(w)
    w.undo.undo()
    assert w.theme["look"] == "Publication"
    # the saved look wherever a look is chosen: by its name, and in the export window (also one saved while it is open)
    assert w.looks_folder == tmp_path and w.look_names() == [*looks.names(), "Mine"]
    assert w.apply_look("Mine") == "Mine" and w.theme["lobe_pos"] == "#00aa00"
    dlg = w._ask_save_image()
    items = lambda: [dlg.look.itemText(i) for i in range(dlg.look.count())]
    assert items() == ["As shown", *looks.names(), "Mine"]
    dlg.look.setCurrentText("Mine")
    dlg.hide()
    b.save("Other")
    dlg.show()
    assert items()[-2:] == ["Mine", "Other"] and dlg.look.currentText() == "Mine"
    dlg.close()
    # a look that cannot be previewed is offered by name, and the view says so once
    said = []
    w.notice.connect(lambda *a: said.append(a))
    monkeypatch.setattr(looks, "thumbnail", lambda *a: 1 / 0)
    w.rotate(30)
    b.fill()
    while b._todo:
        b._next()
    assert len(said) == 1 and said[0][0] == "warning" and "Default" in said[0][1]
    assert len(b.menu().actions()[0].defaultWidget().findChildren(QtWidgets.QToolButton)) == len(looks.names())


def test_outline_is_as_the_look_has_it_until_chosen_and_reset_returns_to_that(w, mo):
    ll, insp = LayerList(w), Inspector(w)
    arrow = {b.accessibleName(): b for b, _ in insp._resets}["Reset outline"]
    insp.set(outline=None)  # as a layer starts
    assert insp.outline.currentText() == "As the look has it" and not arrow.isVisibleTo(insp)
    insp.outline.setCurrentIndex(2)
    assert w.layers("mo")[0]["outline"] is False and insp.outline.currentText() == "No outline" and arrow.isVisibleTo(insp)
    ll.reset(("layer", "mo", 0))
    assert w.layers("mo")[0]["outline"] is None and insp.outline.currentIndex() == 0 and not arrow.isVisibleTo(insp)
    insp.outline.setCurrentIndex(1)
    assert w.layers("mo")[0]["outline"] is True and insp.outline.currentText() == "Dark outline"


def test_reset_gives_a_surface_the_colour_scale_it_came_with_and_add_offers_a_surface(w):
    ll = LayerList(w)
    m = pv.Sphere().triangulate()
    w.add_surface("hs", "hs.obj", values=np.linspace(-1, 2, m.n_cells), mesh=m, cmap="viridis", clim=(-1, 2))
    w.edit("hs", 0, cmap="magma", clim=[0, 1])  # before any reset was asked for
    ll.reset(("layer", "hs", 0))
    l = w.layers("hs")[0]
    assert (l["cmap"], list(l["clim"])) == ("viridis", [-1, 2])
    ll.fill_add()
    assert [a.text() for a in ll.add.menu().actions()] == ["Surface"]
    ll.add.menu().actions()[0].trigger()
    assert [x["type"] for x in w.layers("hs")] == ["surf", "surf"]


def test_ticks_show_only_and_show_all_are_one_undo_step_each(w, mo):
    ll = LayerList(w)
    w.add_cube("esp", mo)
    w.set_structure(water())
    i = w.add_layer("mo", iso=0.01)
    seen = []
    ll.visibilityChanged.connect(lambda k, on: seen.append((k, on)))
    w.undo.clear()
    ll.show_only(("layer", "mo", i))
    assert w.undo.count() == 1 and w.undo.undoText().startswith("show only Isosurface")
    w.undo.undo()
    assert w.objs["esp"]["visible"] and all(l["visible"] for l in w.layers("mo")) and seen[-1] == ("esp", True)
    ll.item("obj", "esp").setCheckState(0, Qt.Unchecked)
    assert not w.objs["esp"]["visible"] and w.undo.undoText() == "hiding esp"
    w.undo.undo()
    assert w.objs["esp"]["visible"] and ll.item("obj", "esp").checkState(0) == Qt.Checked
    ll.item("mol").setCheckState(0, Qt.Unchecked)
    assert not w.visible_mask().any() and w.undo.undoText() == "hiding the molecule"
    w.undo.undo()
    assert w.visible_mask().all() and ll.item("mol").checkState(0) == Qt.Checked
    w.undo.redo()
    assert not w.visible_mask().any() and ll.item("mol").checkState(0) == Qt.Unchecked
    n = w.undo.index()
    ll.show_all()
    assert w.visible_mask().all() and w.undo.index() == n + 1
    w.undo.undo()
    assert not w.visible_mask().any()


def test_a_click_on_the_right_half_of_a_swatch_sets_the_negative_lobe(w, mo):
    ll = LayerList(w)
    ll.show()
    r = ll.tree.visualRect(ll.tree.indexFromItem(ll.item("layer", "mo", 0), 1))
    QTest.mouseClick(ll.tree.viewport(), Qt.LeftButton, pos=r.center() + QtCore.QPoint(3, 0))
    (p,) = ll.findChildren(Palette)
    p.findChildren(QtWidgets.QToolButton)[0].click()
    assert w.layers("mo")[0]["colours"] == {"+": None, "-": scene_panel.PALETTE[0]}


CONTROLS = (QtWidgets.QAbstractButton, QtWidgets.QComboBox, QtWidgets.QLineEdit, QtWidgets.QAbstractSlider,
            QtWidgets.QAbstractSpinBox, QtWidgets.QAbstractItemView)


def test_the_display_tab_has_the_list_and_inspector_and_every_control_a_name(make, tmp_path):
    cube = write_grid_cube(tmp_path / "v_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w = make()
    w.show()
    body = w.display_scroll.widget()
    assert body.isAncestorOf(w.layer_list) and w.scene.controls is w.inspector and w.tree.dragEnabled()
    o = {"kind": "cube", "path": cube, "label": "Density"}
    w.tree.add_opened(o, True)
    key = w.display(o)
    item = w.tree.items_for(cube)[0]
    assert ("obj", key) in [w.layer_list.id(it) for it in w.layer_list.items()] and item.checkState(0) == Qt.Checked
    w.layer_list.fill_add()
    w.scene.add_layer(key, "slice")
    unnamed = []
    for c in body.findChildren(QtWidgets.QWidget):  # every control of the tab, the inner parts of Qt's own widgets aside
        inner = isinstance(c, (QtWidgets.QScrollBar, QtWidgets.QHeaderView)) or c.objectName().startswith("qt_") \
            or isinstance(c.parent(), (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox)) or isinstance(c.parent().parent(), QtWidgets.QComboBox)
        if isinstance(c, CONTROLS) and not inner:
            name = QtGui.QAccessible.queryAccessibleInterface(c).text(QtGui.QAccessible.Name)  # what a screen reader says
            if not name.strip("…↺ "):
                unnamed.append((type(c).__name__, c.toolTip(), type(c.parent()).__name__))
    assert not unnamed
    w.layer_list.item("obj", key).setCheckState(0, Qt.Unchecked)  # hidden in the list: the Project tree's tick follows
    assert not w.scene.objs[key]["visible"] and item.checkState(0) == Qt.Unchecked
    w.layer_list.item("obj", key).setCheckState(0, Qt.Checked)
    assert item.checkState(0) == Qt.Checked
    w.scene.undo.clear()
    w.scene.edit(key, 0, opacity=0.3)
    assert w.a_undo.isEnabled() and w.a_undo.shortcut().toString() == "Ctrl+Z" and w.a_redo.shortcut().toString() == "Ctrl+Y"
    assert w.a_undo in w.edit_menu.actions() and w.a_undo in w.toolbar.actions() and isinstance(w.look_btn, LookButton)
    view3d = next(a.menu() for a in w.menuBar().actions() if a.text() == "&3D view")
    subs = [a.text() for a in view3d.actions() if a.menu()]
    assert "Scene extras" in subs and "Look" not in subs  # Look is the toolbar's whole-scene look alone
    assert w.scene.looks_folder == w.look_btn.folder
    w.a_undo.trigger()
    assert w.scene.layers(key)[0]["opacity"] is None and w.a_redo.isEnabled()
    w.layer_list.remove(("obj", key))
    assert key not in w.scene.keys() and item.checkState(0) == Qt.Unchecked


def test_an_energy_framework_has_a_row_with_its_colour_and_only_opacity_to_set(w, mo, tmp_path):
    from nosgui import scene_export as X
    from nosgui.scene_framework import COMPONENTS
    ll, insp = LayerList(w), Inspector(w)
    pairs = [{"a": [0, 0, 0], "b": [3, 0, 0], "E_total": -20.0, "E_elst": -12.0, "E_disp": -9.0},
             {"a": [0, 0, 0], "b": [0, 3, 0], "E_total": 5.0, "E_elst": 6.0, "E_disp": -2.0}]
    w.add_framework("Energy framework", pairs)
    it = ll.item("obj", "Energy framework")
    assert it is not None and it.checkState(0) == Qt.Checked and it.childCount() == 0
    px = it.icon(1).pixmap(14, 14).toImage().pixelColor(7, 7).name()
    assert px == COMPONENTS["E_total"][1] and ll.item("obj", "mo").icon(1).isNull()
    w.add_framework("Energy framework", pairs, component="E_disp")
    assert ll.item("obj", "Energy framework").icon(1).pixmap(14, 14).toImage().pixelColor(7, 7).name() == COMPONENTS["E_disp"][1]
    w.select("Energy framework")
    insp.show()
    assert [s.isVisibleTo(insp) for s in insp.sections] == [False, False, True, False, False]  # the look section alone
    assert not any(insp.s_style.form.isRowVisible(r) for r in (insp.r_style, insp.r_material, insp.r_outline, insp.r_clip))
    insp.op_box.setValue(40)
    assert w.objs["Energy framework"]["opacity"] == 0.4
    assert w.pl.actors["Energy framework:tubes"].prop.opacity == pytest.approx(0.4)
    it = ll.item("obj", "Energy framework")
    it.setCheckState(0, Qt.Unchecked)
    assert not w.objs["Energy framework"]["visible"]
    it.setCheckState(0, Qt.Checked)
    m = ll.menu(("obj", "Energy framework"))
    on = {a.text().split("\t")[0]: a.isEnabled() for a in m.actions() if a.text()}
    assert not on["Reset to default"] and not on["Duplicate"] and on["Remove from view"] and on["Show only this"]
    st = w.state()
    (saved,) = [o for o in st["objects"] if o["kind"] == "framework"]
    assert saved["component"] == "E_disp" and saved["opacity"] == 0.4 and len(saved["pairs"]) == 2
    im = np.asarray(X.render(w, size=(200, 150), look="Publication"))  # drawn off screen, outlined like the rest
    assert im.shape[:2] == (150, 200) and "Energy framework:tubes" in names(w)
    w.remove("Energy framework")
    w.restore(st)
    o = w.objs["Energy framework"]
    assert (o["component"], o["opacity"], len(o["pairs"])) == ("E_disp", 0.4, 2) and ll.item("obj", "Energy framework") is not None


def test_the_range_boxes_and_the_contour_interval_are_in_the_unit_of_the_bar(w, mo, tmp_path):
    insp = Inspector(w)
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", 0.3 * gauss()), colour_by=write_grid_cube(tmp_path / "s_def.cube", 0.1 * gauss()))
    insp.set_unit(True)
    f, l = looks.BOHR**-3, w.layers("rho")[0]
    lo, hi = w.bars["rho:+"].GetLookupTable().GetRange()
    assert insp.hi.text() == f"{hi:.4g}" and hi == pytest.approx(f * w.pl.actors["rho:+"].mapper.scalar_range[1])
    insp.keep.click()
    insp.lo.setText("-0.5")
    insp.hi.setText("0.5")
    insp.hi.editingFinished.emit()
    assert l["clim"] == pytest.approx([-0.5 / f, 0.5 / f]) and w.bars["rho:+"].GetLookupTable().GetRange() == pytest.approx((-0.5, 0.5))
    s = w.add_layer("rho", "slice")
    w.c_interval.setText("0.05")
    w.c_interval.editingFinished.emit()
    assert w.objs["rho"].layer(s)["interval"] == pytest.approx(0.05 / f) and w.c_interval.text() == "0.05"
    insp.set_unit(False)
    assert w.objs["rho"].layer(s)["interval"] == pytest.approx(0.05 / f) and w.c_interval.text() == f"{0.05 / f:g}"


def test_an_olex2_map_shows_its_unit_and_has_nothing_to_switch(w):
    from nosgui.workflow import EXAMPLES
    insp = Inspector(w)
    w.add_cube("suc", EXAMPLES / "sucrose_residual/sucrose_diff.cube")
    assert insp.unit.isVisibleTo(insp) and insp.unit.text() == "e/Å³" and not insp.unit.isEnabled() and w.iso_unit == 1.0


def test_the_molecule_row_follows_the_picture(w):
    ll = LayerList(w)
    assert rows(ll) == [(("mol",), "Molecule", False)]
    w.set_structure(water())
    assert rows(ll) == [(("mol",), "Molecule", True)]
    w.hide_atoms([0, 1, 2])
    assert rows(ll) == [(("mol",), "Molecule", False)]
    ll.item("mol").setCheckState(0, Qt.Checked)
    assert w.visible_mask().all()
    w.undo.undo()
    assert not w.visible_mask().any() and rows(ll) == [(("mol",), "Molecule", False)]


def test_every_number_of_a_density_is_in_the_unit_chosen(w, tmp_path):
    ll, insp = LayerList(w), Inspector(w)
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", 0.3 * gauss()))
    text = lambda: ll.item("layer", "rho", 0).text(2)
    assert text() == "Isosurface 0.05"
    insp.unit.click()
    assert text() == "Isosurface 0.337 e/Å³" and w.iso_text(w.objs["rho"], 0.05, 4) == "0.3374 e/Å³"
    w.add_layer("rho", "slice")
    assert insp.unit_slice.isVisibleTo(insp) and insp.unit_slice.text() == "e/Å³"
    low = float(insp.lo.text())
    insp.unit_slice.click()  # a slice alone: the unit is switched here
    assert w.theme["bar"]["density"] == "au" and insp.unit_slice.text() == "e/bohr³" and text() == "Isosurface 0.05"
    assert low == pytest.approx(float(insp.lo.text()) * ANGSTROM**3, rel=1e-3)
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * gauss()))
    w.add_layer("mo", "slice")
    assert not insp.unit_slice.isVisibleTo(insp)  # no density: nothing to switch


def test_an_isovalue_that_cannot_be_used_goes_and_an_empty_surface_is_explained(w, tmp_path):
    insp, said = Inspector(w), []
    w.notice.connect(lambda kind, text: said.append(text))
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", 0.3 * gauss()))
    insp.show()
    w.edit("rho", iso=0.123456)
    for typed in ("0", "20", ""):
        w.c_iso_box.setText(typed)
        QTest.keyClick(w.c_iso_box, Qt.Key_Return)
        assert w.c_iso_box.text() == "0.1235" and w.objs["rho"]["iso"] == 0.123456  # the value in use, not its rounding
    w.c_iso_box.setText("0.2")
    QTest.keyClick(w.c_iso_box, Qt.Key_Return)
    assert w.objs["rho"]["iso"] == 0.2 and not said
    w.edit("rho", slice=True, interval=0.5)
    for typed, kept in (("0", 0.5), ("", None)):  # empty: automatic again
        w.c_interval.setText(typed)
        QTest.keyClick(w.c_interval, Qt.Key_Return)
        assert w.c_interval.text() == ("0.5" if kept else "") and w.objs["rho"]["interval"] == kept
    w.edit("rho", iso=5.0)
    assert "rho:+" not in names(w) and len(said) == 1 and "isovalue 5" in said[0] and "0.2" in said[0]
    insp.close()


def test_a_saved_look_leaves_what_belongs_to_the_data_and_is_replaced_or_deleted_after_a_question(w, mo, tmp_path, monkeypatch):
    b, said, asked = LookButton(w, tmp_path), [], []
    w.notice.connect(lambda kind, text: said.append((kind, text)))
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answer)
    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", lambda *a, **k: (name, True))
    w.set_structure(water())
    w.set_labels(True)
    w.edit("mo", colour_by=str(mo), cmap="PuOr", reversed=True, opacity=0.4)
    w.set_theme(bar={"density": "A", "potential": "kJ", "place": "left"})
    name = "paper"
    b.ask_save()
    assert said[-1][0] == "info" and "paper" in said[-1][1] and not asked
    w.edit("mo", cmap=None, reversed=False, opacity=None)
    w.set_theme(bar={"density": "au", "potential": "au", "place": "right"})
    w.set_labels(False)
    w.apply_look("paper")
    l = w.layers("mo")[0]
    assert (l["cmap"], l["reversed"], l["opacity"], w.labels_on) == (None, False, 0.4, False)
    assert (w.theme["bar"]["density"], w.theme["bar"]["potential"], w.theme["bar"]["place"]) == ("au", "au", "left")
    f, answer = tmp_path / "paper.json", QtWidgets.QMessageBox.No
    old = f.read_text(encoding="utf-8")
    w.edit("mo", opacity=0.9)
    b.ask_save()
    assert len(asked) == 1 and f.read_text(encoding="utf-8") == old
    answer = QtWidgets.QMessageBox.Yes
    b.ask_save()
    assert f.read_text(encoding="utf-8") != old
    name = "soft"  # a built-in look's name
    b.ask_save()
    assert said[-1][0] == "error" and not (tmp_path / "soft.json").exists()
    b.fill()
    assert [a.text() for a in b.remove_menu.actions()] == ["paper"]
    b.remove_menu.actions()[0].trigger()
    assert not f.exists() and "paper" not in w.look_names()
    b.fill()
    assert not b.remove_menu.menuAction().isVisible()
    b.menu().close()
