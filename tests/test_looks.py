"""Looks, materials, colour scales, colour bars, ellipsoid styles (nosgui.looks, scene_looks.Looks)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtWidgets

from nosgui import looks
from nosgui.scene_crystal import _facing, cut_sphere
from nosgui.scene_style import THEME, partial
from nosgui.structure import Structure, load_structure
from nosgui.viewer import SceneView, preset
from test_viewer import ds, gauss, names, water, write_grid_cube

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
CIF = Path(looks.__file__).parent / "examples/epoxide/epoxide.cif"


@pytest.fixture
def w():
    v = SceneView()
    v.resize(400, 300)
    yield v
    v.close()


def dark(img):
    return int((img[..., :3].astype(int).sum(-1) < 384).sum())


def colour(lut, v):
    rgb = [0.0, 0.0, 0.0]
    lut.GetColor(v, rgb)
    return np.array(rgb)


def strip_obj(path, n=8):
    """A strip of n triangles."""
    pts = [f"v {i // 2} {i % 2} 0" for i in range(n + 2)]
    path.write_text("\n".join(pts + [f"f {i + 1} {i + 2} {i + 3}" for i in range(n)]) + "\n")
    return path


def test_each_look_applies_and_undoes_in_one_step_and_is_saved(w, tmp_path):
    w.set_structure(water())
    w.add_cube("rho", write_grid_cube(tmp_path / "p_rho.cube", 0.3 * gauss()))
    assert looks.names()[0] == "Default" and set(looks.names()) == set(looks.LOOK_NOTES) and w.theme == THEME
    u = w.undo
    for name in looks.names()[1:]:
        n = u.index()
        assert w.apply_look(name) == name and w.theme["look"] == name and u.index() == n + 1 and u.undoText() == "look"
        assert w.state()["theme"]["look"] == name
        u.undo()
        assert w.theme == THEME, name
        u.redo()
        assert w.theme["look"] == name
        u.undo()
    w.apply_look("Publication")
    w.apply_look("Glossy")  # a look is complete: nothing of the one before shows through
    assert w.theme["render"] == THEME["render"] and w.theme["material"] == looks.MATERIALS["glossy"] and w.theme["lights"] == "three"
    st = w.state()
    w.apply_look("Default")
    assert w.theme == THEME and w.state()["theme"] == {}
    v = SceneView()
    assert v.restore(st) == [] and v.theme["look"] == "Glossy" and v.theme == {**THEME, **st["theme"]}
    v.close()
    assert w.apply_look({"theme": {"render": {"outline": True}}}) == "Custom"  # a look from a file: its part over the default
    assert w.theme["render"] == THEME["render"] | {"outline": True} and w.theme["look"] == "Custom"
    before = deepcopy(w.theme)
    for bad in ("No such look", 5, {"theme": 1}):
        with pytest.raises(ValueError):
            w.apply_look(bad)
    assert w.theme == before


def test_look_pixels_background_outline_and_flat_shading(w):
    w.set_structure(Structure(np.array([1, 1]), np.array([[0, 0, 0], [1.4, 0, 0.0]])))  # white atoms on white
    w.apply_look("Illustrative")
    img = w.image(scale=1)
    assert img.shape[:2] == (300, 400) and (img[0, 0, :3] == 255).all() and (img[-1, -1, :3] == 255).all()
    assert {"atoms-outline", "bonds-outline"} <= names(w)
    lines = dark(img)
    w.set_theme(render={"outline": False})
    assert not {"atoms-outline", "bonds-outline"} & names(w)
    assert dark(w.image(scale=1)) == 0 and lines > 100  # the outline is all there is to see of white on white
    w.apply_look("Dark presentation")
    img = w.image(scale=1)
    assert (img[-1, 0, :3] == 0).all() and tuple(img[0, 0, :3]) != (0, 0, 0)  # black at the bottom, lighter at the top
    assert w._fg() == "#f2f2f2"
    w.set_structure(Structure(np.array([8]), np.zeros((1, 3))))
    patch = lambda: w.image(scale=1)[110:190, 160:240, :3].astype(float)  # the middle of the one atom
    w.apply_look("Illustrative")
    flat = patch()
    w.apply_look("Default")
    shaded = patch()
    assert flat.std(axis=(0, 1)).max() < 1.0 < shaded.std(axis=(0, 1)).max()


def test_outline_in_an_export_follows_the_exports_camera(w):
    w.set_structure(Structure(np.array([1]), np.zeros((1, 3))))
    w.apply_look("Illustrative")
    p = w._offscreen()
    p.camera.azimuth = 90  # another view than the live one: the outline is still a closed ring around the atom
    img = p.screenshot(None, return_img=True)
    p.close()
    ys, xs = np.nonzero(img[..., :3].astype(int).sum(-1) < 384)
    assert len(xs) > 100 and abs(np.ptp(xs) - np.ptp(ys)) <= 3 and np.ptp(xs) > 100
    # and it is the live camera's again
    assert all(s.GetCamera() is w.pl.renderer.GetActiveCamera() for s in w._outlines.values())


def test_every_colour_scale_resolves(w, tmp_path):
    assert set(looks.CMAPS) == {"Two-sided", "One-sided", "Customary"}
    for group, cmaps in looks.CMAPS.items():
        for name in cmaps:
            c = looks.cmap(name)
            assert len(c(0.5)) == 4 and looks.strip(name, 8).shape == (8, 3), name
            assert np.allclose(looks.cmap(name, reverse=True)(0.0), c(1.0), atol=0.02), name
    told = []
    w.notice.connect(lambda kind, text: told.append(text))
    w.add_surface("s", strip_obj(tmp_path / "s.obj"), values=np.linspace(-1, 1, 8), title="value")
    for name in ("NCI (colour-blind safe)", "vik", "cividis"):
        w.edit("s", cmap=name)
        lut = w.pl.actors["s:surf"].mapper.lookup_table
        assert np.allclose(colour(lut, 1.0), looks.cmap(name)(1.0)[:3], atol=0.02), name
    assert told == []


def test_d_norm_is_white_at_zero_whatever_its_range(w, tmp_path):
    w.add_surface("d", strip_obj(tmp_path / "Hirshfeld_surface_norm.obj"), values=np.linspace(-0.3, 1.4, 8), title="d norm")
    l = w.layers("d")[0]
    assert l["centre"] == 0.0 and l["symmetric"] is False and l["cmap"] == "RdBu"
    a = w.pl.actors["d:surf"]
    assert np.allclose(a.mapper.scalar_range, (-0.3, 1.4))
    lut = a.mapper.lookup_table
    assert colour(lut, 0.0).min() > 0.93  # white
    lo, hi = colour(lut, -0.3), colour(lut, 1.4)
    assert lo[0] > 0.3 > lo[2] and hi[2] > 0.3 > hi[0]  # red where atoms are close, blue far out
    assert colour(lut, -0.15)[0] > colour(lut, -0.15)[2] and colour(lut, 0.7)[2] > colour(lut, 0.7)[0]
    w.edit("d", clim=[-1.0, 0.5])  # another range: pinned again
    lut = w.pl.actors["d:surf"].mapper.lookup_table
    assert colour(lut, 0.0).min() > 0.93 and np.allclose(w.pl.actors["d:surf"].mapper.scalar_range, (-1.0, 0.5))
    w.add_surface("own", tmp_path / "Hirshfeld_surface_norm.obj", values=np.linspace(-0.3, 1.4, 8), title="d norm", clim=(-2, 2))
    assert w.layers("own")[0]["centre"] is None  # the caller's range is kept as it is
    w.add_surface("si", tmp_path / "Hirshfeld_surface_norm.obj", values=np.linspace(-0.5, 0.5, 8), title="shape_index")
    assert w.layers("si")[0]["clim"] == [-1.0, 1.0] and w.pl.actors["si:surf"].mapper.scalar_range == (-1.0, 1.0)
    c = looks.pinned("RdBu", -0.3, 1.4)
    assert min(c(0.3 / 1.7)[:3]) > 0.93 and looks.surface_preset("curvedness")["clim"] == [-4.0, 0.4]
    with pytest.raises(ValueError):
        partial({"centre": "middle"})


def test_bar_units_number_format_and_the_legend_as_a_drawing(w, tmp_path):
    assert looks.bar_format(-0.05, 0.05) == "%.3f" and "%.3f" % -0.05 == "-0.050"  # the ends as they are
    assert looks.bar_format(0, 1.5) == "%.2f" and looks.bar_format(-130, 130) == "%.0f"
    assert looks.bar_format(0, 2e-5) == "%.2e" and looks.bar_format(0, 0) == "%g"
    assert looks.bar_unit("ESP (Eh/e)", {"potential": "V"}) == (27.211386, "ESP (V)")
    assert looks.bar_unit("ELF", {"density": "A", "potential": "kJ"}) == (1.0, "ELF")
    w.add_cube("rho", write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss()),
               colour_by=write_grid_cube(tmp_path / "m_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02))
    w.edit("rho", clim=[-0.05, 0.05])
    b, lut = w.bars["rho:+"], w.pl.actors["rho:+"].mapper.lookup_table
    assert b.GetTitle() == "ESP (Eh/e)" and b.GetLookupTable() is lut and b.GetLabelFormat() == "%.3f"
    w.set_theme(bar={"potential": "kJ"})
    b, lut = w.bars["rho:+"], w.pl.actors["rho:+"].mapper.lookup_table
    assert b.GetTitle() == "ESP (kJ/mol e⁻¹)" and np.allclose(b.GetLookupTable().GetRange(), (-131.27498, 131.27498))
    assert lut.GetRange() == (-0.05, 0.05) and b.GetLabelFormat() == "%.0f"  # the surface's own table is not touched
    assert np.allclose(colour(b.GetLookupTable(), 131.0), colour(lut, 0.0499), atol=0.02)
    w.edit("rho", clim=[-0.02, 0.02])  # changed in place: the bar follows
    assert np.allclose(w.bars["rho:+"].GetLookupTable().GetRange(), (-52.509992, 52.509992))
    w.set_theme(bar={"potential": "V", "density": "A"})
    assert w.bars["rho:+"].GetTitle() == "ESP (V)" and np.allclose(w.bars["rho:+"].GetLookupTable().GetRange()[1], 0.02 * 27.211386)
    w.edit("rho", slice=True)
    s = w.bars["rho:slice"]
    assert s.GetTitle() == "ρ (e/Å³)" and np.isclose(s.GetLookupTable().GetRange()[1],
                                                      6.748334 * w.pl.actors["rho:slice"].mapper.lookup_table.GetRange()[1], rtol=1e-5)
    w.set_theme(bar={"format": "%.1f"})  # a format of one's own wins
    assert w.bars["rho:+"].GetLabelFormat() == "%.1f"
    w.undo.undo()
    svg = w.save_legend(tmp_path / "bar.svg", "rho:+")
    text = svg.read_text(encoding="utf-8")
    assert "ESP (V)" in text and "<image" not in text and text.count("<path") > 50  # text as text, colours as shapes
    assert w.legend("rho:+")["clim"] == pytest.approx((-0.54422772, 0.54422772)) and w.legend()["title"] == "ρ (e/Å³)"
    assert w.save_legend(tmp_path / "bar.pdf").read_bytes().startswith(b"%PDF")
    w.remove("rho")
    with pytest.raises(ValueError, match="No colour bar"):
        w.save_legend(tmp_path / "none.svg")
    assert "save_legend" in w.actions()


def test_layer_material_outline_and_faces(w, tmp_path):
    w.add_cube("mo", write_grid_cube(tmp_path / "r_MO_2.cube", 0.2 * (gauss(centre=(-1, 0, 0)) - gauss(centre=(1, 0, 0)))))
    pos, neg = w.pl.actors["mo:+"], w.pl.actors["mo:-"]
    # see-through closed lobes show their front only; the negative lobe's faces look inwards
    assert pos.prop.opacity == 0.75 and pos.prop.culling == "back" and neg.prop.culling == "front"
    w.edit("mo", opacity=1.0)
    assert pos.prop.culling == "none" and w.pl.actors["mo:+"] is pos
    w.edit("mo", opacity=0.5)
    assert pos.prop.culling == "back" and pos.GetBackfaceProperty() is None
    w.set_clip(True, normal=(0, 0, 1), origin=(0, 0, 0))  # cut open: the inside shows, lighter
    assert pos.prop.culling == "none" and pos.GetBackfaceProperty().GetAmbient() > pos.prop.ambient
    w.set_clip(False)
    assert pos.prop.culling == "back" and pos.GetBackfaceProperty() is None
    w.edit("mo", material="glossy")
    assert w.pl.actors["mo:+"].prop.specular == 0.9 and w.theme["material"]["specular"] == 0.25
    w.edit("mo", material=None, outline=True)
    assert w.pl.actors["mo:+"].prop.specular == 0.25 and {"mo:outline:+", "mo:outline:-"} <= names(w)
    w.edit("mo", visible=False)
    assert not w.pl.actors["mo:outline:+"].GetVisibility()
    w.edit("mo", visible=True, outline=None)  # as the look has it: none
    assert "mo:outline:+" not in names(w)
    w.apply_look("Publication")
    assert "mo:outline:+" in names(w) and w.pl.actors["mo:+"].prop.specular == 0.0
    w.edit("mo", outline=False)
    assert "mo:outline:+" not in names(w) and "atoms-outline" in names(w)
    w.edit("mo", outline=True)
    w.remove("mo")
    w._aim(w.pl.camera)  # what every frame starts with
    assert not [n for n in names(w) if "mo:" in n] and not [n for n in w._outlines if "mo:" in n]
    open_lobe = pv.Sphere().clip("x")
    from nosgui.scene_looks import closed_side
    assert closed_side(pv.Sphere()) == 1 and closed_side(open_lobe) == 0
    for bad in ({"material": "chrome"}, {"outline": "yes"}):
        with pytest.raises(ValueError):
            partial(bad)
    assert list(looks.MATERIALS) == ["matt", "soft", "glossy", "metallic", "flat"]
    assert all(set(m) == set(THEME["material"]) for m in looks.MATERIALS.values()) and looks.MATERIALS["soft"] == THEME["material"]


def test_software_opengl_gets_no_ambient_occlusion_no_pbr_fewer_peels_and_one_note(w, monkeypatch):
    assert looks.is_software("OpenGL renderer string:  llvmpipe (LLVM 15.0.7, 256 bits)") is True
    assert looks.is_software("OpenGL renderer string:  NVIDIA GeForce RTX 3050") is False
    assert looks.is_software("no device context") is None
    theme = deepcopy(THEME) | {"render": THEME["render"] | {"ao": True}}
    peels = {}
    for soft, export in ((False, False), (False, True), (True, True)):
        p = pv.Plotter(off_screen=True, window_size=(50, 50))
        p.add_mesh(pv.Sphere(radius=20.0))
        looks.apply_render(p, theme, export=export, software=soft)
        peels[soft, export] = p.renderer.GetMaximumNumberOfPeels()
        assert (p.renderer._render_passes._ssao_pass is None) == soft
        p.close()
    assert peels == {(False, False): 8, (False, True): 16, (True, True): 4}
    assert looks.ao_radius((0, 4, 0, 4, 0, 4)) == 0.95 and looks.ao_radius((0, 30, 0, 30, 0, 30)) == pytest.approx(3.118, abs=1e-3)
    assert looks.ao_radius((1, -1, 1, -1, 1, -1)) == 0.95  # nothing shown yet
    metal = deepcopy(THEME) | {"material": looks.MATERIALS["metallic"]}
    assert looks.material(metal, software=True) == looks.MATERIALS["glossy"] and looks.material(metal)["pbr"]
    assert looks.material(THEME, "flat")["lighting"] is False and looks.material(THEME, "of a newer program") == THEME["material"]
    monkeypatch.setattr(looks, "_software", True)
    told = []
    w.notice.connect(lambda kind, text: told.append((kind, text)))
    w.set_structure(water())
    w.apply_look("Soft")
    w.apply_look("Dark presentation")
    assert len(told) == 1 and told[0][0] == "info" and "software" in told[0][1]
    assert w.ssao and w.pl.renderer._render_passes._ssao_pass is None and w.pl.renderer.GetMaximumNumberOfPeels() == 4


def test_data_presets_for_the_kinds_named_in_looks(w, tmp_path):
    kinds = {"e_ked.cube": "ked", "e_ped.cube": "ped", "e_ted.cube": "ted", "e_lol.cube": "lol", "e_s_rho.cube": "spin",
             "e_rho.cube": "rho", "e_signed_rho.cube": "signed", "e_esp.cube": "esp", "e_rdg.cube": "nci"}
    assert {f: preset(f)[0] for f in kinds} == kinds
    assert preset("e_lol.cube")[1:] == (0.55, "LOL") and preset("e_ked.cube")[2] == "G (Eh/bohr³)"
    w.add_cube("lol", write_grid_cube(tmp_path / "e_lol.cube", 0.83 * gauss()))
    assert w.objs["lol"]["iso"] == 0.55 and w.objs["lol"]["preset"] == "lol"  # not halved to fit: LOL ends at 1
    w.add_cube("spin", write_grid_cube(tmp_path / "e_s_rho.cube", 0.01 * gauss()))
    assert w.objs["spin"]["iso"] == 0.002 and w.objs["spin"]["pm"] is True  # both signs, though this one has one
    w.add_cube("v", write_grid_cube(tmp_path / "e_ped.cube", -3.0 * gauss()))
    assert "v:-" in names(w) and "v:+" not in names(w)  # the potential energy density is negative
    assert looks.data_preset("nci") == {"cmap": "NCI", "clim": [-0.05, 0.05]} and looks.data_preset("no such kind") == {}


def test_thumbnail_leaves_the_view_as_it_is(w, tmp_path):
    w.set_structure(water())
    w.add_cube("rho", write_grid_cube(tmp_path / "p_rho.cube", 0.3 * gauss()))
    w.apply_look("Glossy")
    before, n = deepcopy(w.theme), w.undo.count()
    img = looks.thumbnail(w, "Publication", (160, 120))
    assert img.shape == (120, 160, 3) and img.dtype == np.uint8 and (img[0, 0] == 255).all() and img.std() > 5
    assert w.theme == before and w.undo.count() == n and w._px == 1 and not w.pl.suppress_rendering and not w._muted
    assert not {"atoms-outline"} & names(w)


def test_cut_out_ellipsoids_styles_and_any_probability(w):
    full, cut = pv.Sphere(radius=1, theta_resolution=24, phi_resolution=25), cut_sphere(24)
    assert cut.n_cells < full.n_cells and cut.is_all_triangles
    f = cut.faces.reshape(-1, 4)[:, 1:]
    assert not (cut.points[f].mean(1) > 1e-6).all(1).any()  # nothing left in the octant
    assert cut["light"].sum() == 3 * 8 and np.allclose(np.abs(cut.points[cut["light"] > 0]).min(1), 0)  # three quarter discs
    assert cut_sphere(12).n_cells < pv.Sphere(theta_resolution=12, phi_resolution=13).n_cells
    M = np.array([np.eye(3), np.diag([1.0, -2.0, 3.0])[:, [2, 0, 1]]])
    F = _facing(M, (1.0, 1.0, 1.0))
    assert (np.linalg.det(F) > 0).all() and (np.einsum("nij,i->nj", F, np.ones(3)) >= 0).all()
    w.set_structure(load_structure(CIF))
    w.set_style("ellipsoids")
    assert w.theme["ellipsoids"] == "rings" and "rings" in names(w) and "light" not in ds(w, "atoms").point_data
    n_rings = ds(w, "atoms").n_cells
    w.x_ell.setCurrentIndex(w.x_ell.findData("cut"))
    m = ds(w, "atoms")
    assert w.theme["ellipsoids"] == "cut" and "rings" in names(w) and m.n_cells < n_rings
    lit, own = m["rgb"][m["light"] > 0].astype(int), m["rgb"][m["light"] == 0].astype(int)
    assert len(lit) and lit.sum(1).min() > own.sum(1).min()  # the faces of the cut are lighter
    w.set_theme(ellipsoids="plain")
    assert "rings" not in names(w) and w.x_ell.currentData() == "plain"
    w.undo.undo()
    assert w.theme["ellipsoids"] == "cut" and w.x_ell.currentData() == "cut"
    assert w.x_prob.currentData() == 0.5 and w.x_pc.value() == 50
    r50 = w.atom_r.copy()
    w.x_pc.setValue(35)
    assert w.probability == 0.35 and w.x_prob.currentText() == "Other" and (w.atom_r <= r50).all() and (w.atom_r < r50).any()
    w.set_probability(0.999)
    assert w.probability == 0.99 and w.x_pc.value() == 99
    w.undo.undo()
    w.undo.undo()
    assert w.probability == 0.5 and w.x_prob.currentData() == 0.5
    w.x_prob.setCurrentIndex(3)
    assert w.probability == 0.9 and w.x_pc.value() == 90


def test_bonds_in_one_colour_and_label_style(w):
    w.set_structure(water())
    w.set_labels(True)
    bond_colours = lambda: {tuple(c) for c in ds(w, "bonds")["rgb"]}
    assert len(bond_colours()) == 2
    w.m_bond_one.setChecked(True)
    assert w.theme["bond_one"] and bond_colours() == {pv.Color(w.theme["bond"]).int_rgb}
    w.undo.undo()
    assert len(bond_colours()) == 2 and not w.m_bond_one.isChecked()
    mapper = lambda: w.pl.actors["labels-labels"].GetMapper()

    def text():
        alg = mapper().GetInputAlgorithm()
        while not hasattr(alg, "GetTextProperty"):  # through the always-visible filter to the label hierarchy
            alg = alg.GetInputAlgorithm()
        return alg.GetTextProperty()
    size, t = text().GetFontSize(), text()
    assert t.GetBold() and t.GetBackgroundOpacity() == 0 and t.GetColor() == pv.Color(w._fg()).float_rgb
    w.m_label_size.setValue(200)
    w.m_label_plate.setChecked(True)
    w.m_label_bold.setChecked(False)
    w.m_label_colour.setCurrentIndex(1)
    w.m_label_colour.activated.emit(1)
    t = text()
    assert w.theme["label"] == dict(size=2.0, colour="#000000", bold=False, plate=True)
    assert t.GetFontSize() == 2 * size and not t.GetBold() and t.GetBackgroundOpacity() > 0.5 and t.GetColor() == (0.0, 0.0, 0.0)
    assert w._labels is not None  # the labels still follow their atoms
    w.set_theme(label={"colour": "#12ab34"})
    assert w.m_label_colour.currentIndex() == 3
    w.apply_look("Default")  # a look leaves the labels' style alone
    assert w.theme["label"]["plate"] and w.m_label_plate.isChecked()
    for c in (w.m_label_size, w.m_label_colour, w.x_pc, w.x_ell, w.x_prob):
        assert c.accessibleName(), c
    assert all(c.text() for c in (w.m_bond_one, w.m_label_bold, w.m_label_plate))


def test_an_old_scene_with_the_depth_cue_restores(w):
    w.set_structure(water())
    st = w.state()
    assert "depth_cue" not in st["display"] and "ssao" not in st["display"] and not hasattr(w, "set_depth_cue")
    st["display"] |= {"depth_cue": True, "ssao": True}  # as written before looks
    st["theme"] = {"material": dict(smooth_shading=True, ambient=0.1, diffuse=0.75, specular=0.25, specular_power=30),
                   "bar": dict(place="left", max=8, labels=5, format="%-#6.2g")}
    v = SceneView()
    assert v.restore(st) == [] and v.ssao and v.theme["render"]["ao"] and v.undo.count() == 0
    assert v.theme["material"] == THEME["material"] | {"ambient": 0.1} and v.theme["bar"]["potential"] == "au"
    assert "depth_cue" not in v.state()["display"] and v.state()["theme"]["render"]["ao"] is True
    v.close()


def test_cut_octants_turn_to_the_viewer_when_the_camera_rests(w):
    w.set_structure(load_structure(CIF))
    w.set_style("ellipsoids")
    w.set_theme(ellipsoids="rings")
    assert w._cut_dir is None and not w._cut_stale()
    w.set_theme(ellipsoids="cut")
    first = ds(w, "atoms").points.copy()
    w._recut()  # the camera has not moved: nothing is drawn again
    assert np.array_equal(ds(w, "atoms").points, first) and not w._cut_stale()
    w.pl.camera.azimuth = 180
    assert w._cut_stale()
    w._recut()
    m = ds(w, "atoms")
    assert not w._cut_stale() and not np.array_equal(m.points, first) and np.allclose(w._cut_dir, w._to_viewer())
    # the cut faces look towards the camera: their middle lies on the viewer's side of the atoms
    lit = m.points[m["light"] > 0] - np.asarray(w.structure.xyz, float)[m["atom"][m["light"] > 0]]
    assert (lit @ w._cut_dir).mean() > 0
    w.pl.camera.azimuth = 90
    w.image(1)  # a picture is drawn for the camera it is taken with
    assert not w._cut_stale()
    w.set_theme(ellipsoids="plain")
    w.pl.camera.azimuth = 45
    assert not w._cut_stale()


def test_spin_pattern_needs_more_than_the_letters_spin():
    assert preset("spinach_rho.cube")[0] == "rho" and preset("e_s_rho.cube")[0] == "spin"
    assert preset("e_spin_density.cube")[0] == preset("e_spindens.cube")[0] == "spin"


def test_a_theme_edited_by_hand_no_longer_carries_the_looks_name(w):
    w.set_structure(water())
    w.apply_look("Glossy")
    w.set_theme(font_scale=1.5)
    assert w.theme["look"] == "Custom" and w.state()["theme"]["look"] == "Custom"
    w.undo.undo()
    assert w.theme["look"] == "Glossy"
    w.apply_look("Default")
    w.set_ssao(True)
    assert w.theme["look"] == "Custom"
    w.set_ssao(False)  # as the look has it again
    assert w.theme["look"] == "Default" and w.theme == THEME
    w.set_theme(ellipsoids="cut")  # not something a look says
    assert w.theme["look"] == "Default"


def test_other_probability_leads_to_the_box_beside_it(w, monkeypatch):
    w.set_structure(load_structure(CIF))
    told = []
    monkeypatch.setattr(w.x_pc, "setFocus", lambda *a: told.append("focus"), raising=False)
    w.x_prob.setCurrentIndex(w.x_prob.count() - 1)
    assert told == ["focus"] and w.probability == 0.5


def test_the_isovalue_tooltip_and_the_help_name_the_value_the_map_really_starts_with(w, tmp_path):
    w.add_cube("elf", write_grid_cube(tmp_path / "e_elf.cube", 0.98 * gauss()))
    iso = w.objs["elf"]["iso"]
    assert w.objs["elf"]["preset"] == "elf" and 0.3 < iso < 0.5  # half the largest value, not 0.8
    w.select("elf")
    assert f"default {iso:.4g} " in w.c_iso.toolTip() and "0.8" not in w.c_iso.toolTip()
    page = (Path(looks.__file__).parent / "help" / "looks.md").read_text(encoding="utf-8")
    assert "at most half the largest value" in page and "Save current look…" in page and "“Custom”" not in page
