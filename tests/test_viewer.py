import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtCore, QtGui, QtWidgets
from test_worker import DLL, REPO, run_worker

from nosgui import looks, viewer
from nosgui.structure import Structure
from nosgui.viewer import CubeViewer, SceneView

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
needs_dll = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")


@pytest.fixture(scope="module")
def ep(tmp_path_factory):
    """rho, ESP and MO 5 cubes plus the ESP-coloured rho .obj of the epoxide, from the library."""
    if not DLL.exists():
        pytest.skip(f"no DLL at {DLL}")
    d = tmp_path_factory.mktemp("ep")
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", d)
    r = run_worker(d, ["-wfn", "epoxide.gbw", "-rho", "-esp", "-MO", "5", "-esp_isosurface", "0.01",
                       "-resolution", "0.5", "-radius", "2.5", "-out", "job.log", "-no_date"])
    assert r.returncode == 0, r.stdout + r.stderr
    return d


@pytest.fixture
def w():
    v = SceneView()
    v.resize(600, 450)
    yield v
    v.close()


def write_cube(path, values, z=(8,), xyz=((0.0, 0.0, 0.0),)):
    n = values.shape
    lines = ["synthetic", "cube", f"{len(z)} -2.0 -2.0 -2.0"]
    lines += [f"{n[i]} " + " ".join("0.5" if j == i else "0.0" for j in range(3)) for i in range(3)]
    lines += [f"{zi} {zi}.0 {x} {y} {zz}" for zi, (x, y, zz) in zip(z, xyz)]
    lines += [" ".join(f"{v:.6e}" for v in values.ravel())]
    path.write_text("\n".join(lines) + "\n")
    return path


def water():
    return Structure(np.array([8, 1, 1]), np.array([[0, 0, 0], [1.43, 1.1, 0], [-1.43, 1.1, 0]], float))


def names(w):
    return set(w.pl.actors)


def ds(w, name):
    """The dataset an actor shows (pyvista's mapper input is a pipeline, current only after an update)."""
    m = w.pl.actors[name].mapper
    m.Update()
    return m.dataset


def test_structure_shown_and_replaced(w):
    w.set_structure(water())
    assert {"atoms", "bonds"} <= names(w)
    w.set_structure(Structure(np.array([6]), np.zeros((1, 3))))
    assert "atoms" in names(w) and "bonds" not in names(w)
    w.set_structure(Structure(np.array([6, 6]), np.array([[0, 0, 0], [2.9, 0, 0]]), cell=np.eye(3) * 8))
    assert "cell" in names(w)
    w.set_structure(None)
    assert not {"atoms", "bonds", "cell"} & names(w)


@needs_dll
def test_two_cubes_toggle_remove_and_load(w, ep):
    w.add_cube("rho", ep / "epoxide_rho.cube")
    w.add_cube("mo", ep / "epoxide_MO_5.cube")
    assert w.keys() == ["rho", "mo"] and w.sel == "mo" and "atoms" in names(w)
    assert {"rho:+", "mo:+", "mo:-"} <= names(w) and "rho:-" not in names(w)
    w.set_visible("mo", False)
    assert not {"mo:+", "mo:-"} & names(w) and "rho:+" in names(w)
    w.set_visible("mo", True)
    assert "mo:+" in names(w)
    w.remove("mo")  # the selected one
    assert w.keys() == ["rho"] and w.sel == "rho" and not any(n.startswith("mo:") for n in names(w))
    v = CubeViewer()
    v.load(ep / "epoxide_MO_5.cube")
    assert v.grid is not None and v.keys() == ["epoxide_MO_5.cube"] and len(v.structure.z) == 3 + 4


@needs_dll
def test_colour_by_second_cube(w, ep):
    from nosgui.cube import read_cube
    esp = read_cube(ep / "epoxide_esp.cube").values
    w.add_cube("rho", ep / "epoxide_rho.cube", colour_by=ep / "epoxide_esp.cube")
    m = ds(w, "rho:+")
    v = m["mapped"]
    assert np.isfinite(v).mean() > 0.95
    slack = 0.1 * np.ptp(esp)  # cubic refinement may pass a sampled extreme a little
    assert esp.min() - slack <= np.nanmin(v) and np.nanmax(v) <= esp.max() + slack
    lo, hi = w.pl.actors["rho:+"].mapper.scalar_range
    assert lo == -hi and hi > 0 and "rho:+" in w.bars and w.bars["rho:+"].GetTitle() == "ESP (Eh/e)"
    w._edit("rho", colour_by=None)
    assert "rho:+" not in w.bars


@needs_dll
def test_obj_surface_values_and_missing_mtl(w, ep, tmp_path):
    w.set_structure(water())
    w.add_surface("esp", ep / "epoxide_rho_esp.obj")
    m = ds(w, "esp:surf")
    assert m.n_cells > 100 and "rgb" in m.point_data and m.point_data["rgb"].std() > 0
    shutil.copy(ep / "epoxide_rho_esp.obj", tmp_path / "bare.obj")  # no .mtl next to it
    w.add_surface("bare", tmp_path / "bare.obj", values=np.linspace(-1, 2, 10000), title="d_norm")
    assert "bare:surf" in w.bars and w.bars["bare:surf"].GetTitle() == "d_norm"
    w.add_surface("bare2", tmp_path / "bare.obj")
    assert ds(w, "bare2:surf").point_data["rgb"].std() > 0  # colours from material names


def test_points_and_legend(w):
    w.add_points("cp", [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], ["nuclear", "bond", "ring", "cage"], labels=list("abcd"))
    assert {"cp:pts", "cp:lab-labels"} <= names(w) and w.pl.legend is not None
    size = lambda: tuple(w.pl.legend.GetPosition2())
    assert np.allclose(size(), (130 / 600, 60 / 450))  # about 130 x 20 px a row of the view, which has no window yet
    w.resize(1200, 900)
    w.resizeEvent(QtGui.QResizeEvent(w.size(), QtCore.QSize(600, 450)))
    assert np.allclose(size(), (130 / 1200, 60 / 900)) and np.isclose(w.pl.legend.GetPosition()[1], 1 - 60 / 900 - 48 / 900)  # under the quick toggles
    w.remove("cp")
    assert not w.keys() and w.pl.legend is None and w.sel == ""


def test_vector_arrows_on_the_shown_atoms_scaled_with_a_legend(w):
    from nosgui.viewer import ARROW
    w.set_structure(water())
    w.add_points("cp", [[0, 0, 0]], ["bond"])
    w.add_vectors("dip", None, [[0.2, 0, 0], [0, 0.1, 0], [0, 0, 0.05]], "MBIS atomic dipoles / e bohr")
    m = ds(w, "dip:arrows")
    o = w.objs["dip"]
    assert m.n_points and np.allclose(o["xyz"], water().xyz) and 0.2 * o["scale"] == pytest.approx(ARROW)
    assert m.bounds[1] == pytest.approx(ARROW, rel=0.02)  # the O arrow (at 0) is the longest: it ends at ARROW bohr
    leg = w.pl.actors["dip:legend"]
    assert "0.2 e bohr" in (leg.GetText(0) if hasattr(leg, "GetText") else leg.GetInput())
    assert "dip" not in w.state()["objects"] and [o["key"] for o in w.state()["objects"]] == ["cp"]
    notes = []
    w.notice.connect(lambda k, t: notes.append(t))
    w.add_vectors("bad", None, np.zeros((5, 3)), "x")  # 5 arrows for 3 atoms: not drawn, said
    assert "bad" not in w.keys() and notes
    w.remove("dip")
    assert not {"dip:arrows", "dip:legend"} & names(w)


def test_hiding_the_selected_object_selects_a_shown_one(w):
    w.add_points("a", [[0, 0, 0]], ["bond"])
    w.add_points("b", [[1, 0, 0]], ["ring"])
    assert w.sel == "b"
    w.set_visible("b", False)
    assert w.sel == "a"
    w.set_visible("a", False)
    assert w.sel == ""
    w.set_visible("b", True)
    assert w.sel == "b"


def test_critical_points_stand_out(w):
    from nosgui.viewer import CP_LEGEND, CP_SIZE, CP_THIN
    w.set_structure(water())
    ball = w.atom_r.copy()
    w.add_points("cp", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], ["nuclear", "bond", "ring"])
    pts = ds(w, "cp:pts")  # two spheres: the nuclear point is left out by default
    assert (w.atom_r < ball).all() and w.pl.actors["atoms"].prop.opacity < 0.5  # thin, see-through molecule
    radius = np.ptp(pts.points[:len(pts.points) // 2], axis=0).max() / 2
    assert radius == pytest.approx(CP_SIZE * CP_THIN, rel=0.05) and radius > w.atom_r.max()
    n = ds(w, "cp:pts").n_points
    w.select("cp")
    w.c_nuclear.setChecked(True)  # nuclear points only on request
    assert ds(w, "cp:pts").n_points == n * 3 // 2
    leg = w.pl.legend
    assert leg.GetNumberOfEntries() == 3 and leg.GetEntryString(1).startswith("bond")
    assert leg.GetBackgroundColor() == pv.Color(CP_LEGEND).float_rgb  # one dark chip, readable in both themes
    w.set_visible("cp", False)
    assert np.allclose(w.atom_r, ball) and w.pl.actors["atoms"].prop.opacity == 1  # back to the chosen style


def test_picking_maps_world_point_to_atom(w):
    s = water()
    w.set_structure(s)
    assert w._atom_at(s.xyz[2]) == 2
    assert w._atom_at(s.xyz[1] + [0, 0, 0.5 * w.atom_r[1]]) == 1
    assert w._atom_at([10, 10, 10]) == -1
    w.set_structure(None)
    assert w._atom_at([0, 0, 0]) == -1


def test_atoms_styles_labels_backgrounds_image(w, tmp_path):
    w.set_structure(water())
    w.highlight_atoms([0, 2])
    assert "halo" in names(w)
    w.colour_atoms([-0.8, 0.4, 0.4], "NPA charge")
    assert w.bars["atoms"].GetTitle() == "NPA charge"
    w.colour_atoms(None)
    assert "atoms" not in w.bars
    w.set_labels(True)
    assert "labels-labels" in names(w)
    for st in ("sticks", "spacefill", "ball-stick"):
        w.set_style(st)
        assert "atoms" in names(w) and ("bonds" in names(w)) == (st != "spacefill")
    w.highlight_atoms([])
    assert "halo" not in names(w)
    for bg in ("dark", "light"):
        w.set_background(bg)
    w.save_image(tmp_path / "a.png")
    img = pv.read(tmp_path / "a.png")
    assert img.dimensions[0] == 2 * w.width() and np.asarray(img.active_scalars).std() > 5


@needs_dll
def test_every_control_changes_the_object(w, ep):
    c = w
    assert not c.controls.isEnabled()
    w.add_cube("esp", ep / "epoxide_esp.cube")
    w.add_cube("mo", ep / "epoxide_MO_5.cube")
    o = w.objs["mo"]
    assert c.controls.isEnabled() and c.c_title.text() == "mo"
    c.c_iso.setValue(c.c_iso.value() - 60)
    assert o["iso"] < 0.05
    c.c_iso_box.setText("0.02")
    c.c_iso_box.editingFinished.emit()
    assert o["iso"] == 0.02 and c.c_iso.value() == round((np.log10(0.02) + 5) / 6 * 600)
    c.c_pm.setChecked(False)
    assert not o["pm"] and "mo:-" not in names(w)
    c.c_opacity.setValue(30)
    assert o["opacity"] == 0.3
    c.c_cb.setCurrentIndex(c.c_cb.findText("esp"))
    assert o["colour_by"] == str(ep / "epoxide_esp.cube") and "mapped" in ds(w, "mo:+").array_names
    c.c_cb.setCurrentIndex(0)
    assert o["colour_by"] is None
    c.c_slice.setChecked(True)
    assert o["slice"] and {"mo:slice", "mo:lines"} <= names(w) and "mo:slice" in w.bars
    c.c_axis.setCurrentText("x")
    assert o["normal"] == (1.0, 0.0, 0.0)
    c.c_contours.setChecked(False)
    assert not o["contours"] and "mo:lines" not in names(w) and "mo:slice" in names(w)
    before = ds(w, "mo:slice").bounds
    w._drag("mo", (1, 0, 0), (o["origin"][0] + 1.0, *o["origin"][1:]))  # what the plane widget calls while dragging
    assert ds(w, "mo:slice").bounds[0] > before[0]
    c.c_axis.setCurrentText("free")
    assert o["axis"] == "free" and o["normal"] == (1.0, 0.0, 0.0)
    c.c_slice.setChecked(False)
    assert "mo:slice" not in names(w) and "mo:slice" not in w.bars
    w.select("")
    assert not c.controls.isEnabled() and c.c_title.text() == "Nothing selected"


def test_robustness(w, tmp_path):
    zero = write_cube(tmp_path / "zero.cube", np.zeros((6, 6, 6)))
    w.add_cube("zero", zero)  # empty contours, no slice values to speak of
    w._edit("zero", slice=True)
    nan = np.random.default_rng(0).normal(size=(6, 6, 6))
    nan[2, 2, 2] = np.nan
    w.add_cube("nan", write_cube(tmp_path / "nan.cube", nan), colour_by=zero)
    w._edit("nan", slice=True, iso=1e-5)
    w._edit("nan", iso=100.0)  # nothing above it
    assert w.keys() == ["zero", "nan"]
    w.remove("nan")
    w.remove("nan")
    assert w.sel == "zero"
    w.remove("zero")
    assert not w.keys() and not w.bars
    g = np.arange(18) * 1.5 * 1.8897
    many = np.stack(np.meshgrid(g, g, g), -1).reshape(-1, 3)[:5000]
    w.set_structure(Structure(np.full(5000, 6), many))
    assert ds(w, "atoms").n_points > 5000
    w.set_labels(True)
    w.set_style("sticks")


# ---- defaults, refinement, slice ---------------------------------------------------------------------------------
from nosgui.cube import ANGSTROM
from nosgui.scene_tools import geometry, segments
from nosgui.viewer import MAPPED_ISO, NCI_CUT, NCI_LOW, SURFACE_OPACITY, default_iso, load_grids, preset, refine


@pytest.mark.parametrize("name, kind, iso", [
    ("epoxide_rho.cube", "rho", 0.05), ("w_rdg.cube", "nci", 0.5), ("w_eli.cube", "eli", 1.5),
    ("w_elf.cube", "elf", 0.8), ("epoxide_MO_12.cube", "mo", 0.05), ("w_esp.cube", "esp", 0.05),
    ("w_def.cube", "def", 0.0074), ("w_HDEF.cube", "def", 0.0074), ("w_lap.cube", "lap", 0.1),
    ("w_fukui_plus.cube", "fukui", 0.005), ("w_dual_descriptor.cube", "fukui", 0.005),
    ("w_signed_rho.cube", "signed", 0.02), ("something.cube", "other", 0.05),
    # the molecule's name says nothing: ascORBic, hELIcene, hESPeridin, overLAP, norbornene, def2
    ("ascorbic_acid_rho.cube", "rho", 0.05), ("helicene_rho.cube", "rho", 0.05), ("hesperidin_rho.cube", "rho", 0.05),
    ("overlap_dimer_rho.cube", "rho", 0.05), ("overlap_dimer_esp.cube", "esp", 0.05), ("def2_rho_WFN.cube", "rho", 0.05),
    ("helicene_s_rho.cube", "spin", 0.002), ("norbornene_signed_rho.cube", "signed", 0.02), ("helicene_IBO_3.cube", "other", 0.05),
    ("nci_dimer_IBO_3.cube", "other", 0.05), ("def2_hirsh.cube", "other", 0.05),
    ("w_PIO_1_A.cube", "pio", 0.05), ("w_PIO_2_beta_B.cube", "pio", 0.05), ("w_NOCV_1.cube", "nocv", 0.003), ("w_NOCV_alpha_2.cube", "nocv", 0.003),
    ("w_IGMH_inter.cube", "igmh", 0.005), ("w_IGMH_signed_rho.cube", "signed", 0.02),
    ("orb_rho_diff_RI.cube", "def", 0.0074), ("helicene density.cube", "rho", 0.05), ("my deformation_density.cube", "def", 0.0074)])
def test_presets_from_file_names(name, kind, iso):
    assert preset(name)[:2] == (kind, iso)


def test_refine_is_smooth_exact_at_nodes_and_never_overshoots(tmp_path):
    x = np.linspace(0, 3, 13)
    v = np.sin(x)[:, None, None] * np.cos(x)[None, :, None] * np.ones(4)[None, None, :]
    f = refine(v, 3)
    assert f.shape == (37, 37, 10) and np.allclose(f[::3, ::3, ::3], v)
    xf = np.linspace(0, 3, 37)
    err = np.abs(f[:, :, 0] - np.sin(xf)[:, None] * np.cos(xf)[None, :])[3:-3, 3:-3]  # the edges lack a neighbour
    assert err.max() < 2e-3  # linear interpolation: ~8e-3
    step = np.where(np.arange(10) < 5, 2.0, 101.0)[:, None, None] * np.ones((1, 3, 3))
    assert refine(step, 4).min() >= 2.0  # no ringing below the plateau: no false RDG = 0.5 surface
    peak = np.array([0.4, 0.2, 0.1, 9.0, 0.1, 0.0])[:, None, None] * np.ones((1, 2, 2))  # a nucleus on a coarse grid
    assert refine(peak, 3).min() == 0 and refine(-peak, 3).max() == 0  # a density stays without a negative lobe
    assert refine(np.array([0, 0.5, 0.9, 0.9, 0.5, 0])[:, None, None] * np.ones((1, 2, 2)), 4).max() > 0.93  # a lobe is not flattened
    c, g, fine = load_grids(write_cube(tmp_path / "x_rho.cube", np.random.default_rng(1).random((6, 6, 6))))
    assert fine.field_data["h"][0] <= 0.15 + 1e-9 and fine.n_points > g.n_points and np.allclose(fine.bounds, g.bounds)


def gauss(n=24, h=0.4, sign=1.0, centre=(0, 0, 0), w=1.0):
    ax = (np.arange(n) - (n - 1) / 2) * h
    x, y, z = np.meshgrid(ax, ax, ax, indexing="ij")
    return sign * np.exp(-((x - centre[0]) ** 2 + (y - centre[1]) ** 2 + (z - centre[2]) ** 2) / w)


def write_grid_cube(path, values, h=0.4, z=(8,), xyz=((0.0, 0.0, 0.0),)):
    n = values.shape
    o = -(n[0] - 1) / 2 * h
    lines = ["synthetic", "cube", f"{len(z)} {o} {o} {o}"]
    lines += [f"{n[i]} " + " ".join(f"{h}" if j == i else "0.0" for j in range(3)) for i in range(3)]
    lines += [f"{zi} {zi}.0 {x} {y} {zz}" for zi, (x, y, zz) in zip(z, xyz)]
    lines += [" ".join(f"{v:.6e}" for v in values.ravel())]
    path.write_text("\n".join(lines) + "\n")
    return path


def test_contact_surface_takes_the_colours_of_its_run(w, tmp_path):
    inter = write_grid_cube(tmp_path / "m_IGMH_inter.cube", 0.05 * gauss())
    write_grid_cube(tmp_path / "m_IGMH_signed_rho.cube", np.linspace(-0.04, 0.04, 24)[:, None, None] * np.ones((1, 24, 24)))
    w.add_cube("contact", inter)
    o, m = w.objs["contact"], ds(w, "contact:+")["mapped"]
    assert o["colour_by"].endswith("m_IGMH_signed_rho.cube") and o["iso"] == 0.005 and not o["pm"] and m.min() < 0 < m.max()
    w.add_cube("pair", write_grid_cube(tmp_path / "m_PIO_1_A.cube", gauss(centre=(-1, 0, 0)) - gauss(centre=(1, 0, 0))))
    w.add_cube("flow", write_grid_cube(tmp_path / "m_NOCV_1.cube", 0.01 * (gauss(centre=(-1, 0, 0)) - gauss(centre=(1, 0, 0)))))
    assert {"pair:+", "pair:-", "flow:+", "flow:-"} <= set(names(w))  # both signs, like the orbitals


def test_mapped_density_and_nci_defaults(w, tmp_path):
    rho = write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss())
    esp = write_grid_cube(tmp_path / "m_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02)
    w.add_cube("rho", rho, colour_by=esp)
    o = w.objs["rho"]
    assert o["iso"] == MAPPED_ISO and o["opacity"] == SURFACE_OPACITY and o["cb"] == "same"
    m = ds(w, "rho:+")
    assert m["mapped"].std() > 1e-3  # the ESP varies over the surface: not one colour
    w._edit("rho", colour_by=None)
    assert o["iso"] == 0.05 and "rho:+" not in w.bars
    rdg = write_grid_cube(tmp_path / "m_rdg.cube", 2 - 1.8 * gauss(w=2.0))
    write_grid_cube(tmp_path / "m_signed_rho.cube", np.linspace(-0.1, 0.1, 24)[:, None, None] * np.ones((1, 24, 24)))
    w.add_cube("nci", rdg)
    o = w.objs["nci"]
    assert o["colour_by"].endswith("m_signed_rho.cube") and o["iso"] == 0.5 and not o["pm"]
    mapped = ds(w, "nci:+")["mapped"]
    assert np.abs(mapped).max() <= NCI_CUT + 1e-9 and mapped.min() < 0 < mapped.max()
    assert np.abs(mapped).min() >= NCI_LOW - 1e-9  # nor where there is next to no density: that is noise
    # a speck of RDG < 0.5 beside it (the far tail's noise, a sliver the cuts leave) is no contact: not drawn
    speck = 2 - 1.8 * gauss(w=2.0)
    speck[19, 19, 19] = 0.2
    write_grid_cube(tmp_path / "n_signed_rho.cube", np.full((24, 24, 24), -0.01))
    w.add_cube("nci2", write_grid_cube(tmp_path / "n_rdg.cube", speck))
    raw = load_grids(tmp_path / "n_rdg.cube")[2].contour([0.5], scalars="values").connectivity()
    assert raw["RegionId"].max() == 1 and ds(w, "nci2:+").connectivity()["RegionId"].max() == 0  # two pieces, one drawn
    assert ds(w, "nci2:+").n_cells == np.bincount(raw.cell_data["RegionId"]).max()
    said = []
    w.notice.connect(lambda *a: said.append(a))
    write_grid_cube(tmp_path / "o_signed_rho.cube", np.full((24, 24, 24), -1e-4))
    w.add_cube("nci3", write_grid_cube(tmp_path / "o_rdg.cube", 2 - 1.8 * gauss(w=2.0)))
    assert "nci3:+" not in names(w) and len(said) == 1 and "No non-covalent contact" in said[0][1]


def test_slice_through_the_selected_atoms(w, tmp_path):
    w.set_structure(water())
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", gauss()))
    w.set_active("mo", w.objs["mo"]["layers"][0]["id"])
    said = []
    w.notice.connect(lambda level, text: said.append(text))
    w.select_atoms([0, 1])
    w.slice_through_atoms()
    assert not w.objs["mo"]["slice"] and "three or more" in said[-1]  # two atoms have no plane
    w.select_atoms([0, 1, 2])
    w.slice_through_atoms()
    o, x = w.objs["mo"], np.asarray(w.structure.xyz, float)[[0, 1, 2]]
    assert o["slice"] and o["axis"] == "free" and abs(np.linalg.norm(o["normal"]) - 1) < 1e-9
    assert np.abs((x - np.array(o["origin"])) @ np.array(o["normal"])).max() < 1e-9
    pts = ds(w, "mo:slice").points  # the plane drawn is that one
    assert np.abs((pts - x[0]) @ np.array(o["normal"])).max() < 1e-3
    w.undo.undo()
    assert not w.objs["mo"]["slice"]


def test_the_handle_of_the_slice_can_be_hidden(w, tmp_path, monkeypatch):
    made = []

    class Handle:  # offscreen there is no interactor to give a real one
        def __getattr__(self, name):
            return lambda *a: Handle()

    def plane_widget(*a, **k):
        made.append(k["normal"])
        w.pl.widgets.plane_widgets.append(h := Handle())
        return h
    monkeypatch.setattr(w.pl, "iren", object(), raising=False)
    monkeypatch.setattr(w.pl, "add_plane_widget", plane_widget)
    w.set_structure(water())
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", gauss()))
    w.select_atoms([0, 1, 2])
    w.slice_through_atoms()
    o = w.objs["mo"]
    normal = o["normal"]
    assert w.c_handle.isChecked() and o["widget"] is not None and len(made) == 1
    w.c_handle.setChecked(False)
    assert o["widget"] is None and "mo:slice" in names(w) and o["normal"] == normal  # the plane stays, where it was
    w._edit("mo", interval=0.01)
    w.slice_through_atoms()  # placed again: still hidden
    assert o["widget"] is None and len(made) == 1
    state = w.state()
    assert [l["handle"] for d in state["objects"] for l in d["layers"] if l["type"] == "slice"] == [False]
    w.undo.undo()
    w.c_handle.setChecked(True)
    assert o["widget"] is not None and made[-1] == normal
    monkeypatch.undo()  # the real interactor for closing


def test_slice_contours_dotted_negative_and_interval(w, tmp_path):
    v = gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0))
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * v))
    w._edit("mo", slice=True)
    o = w.objs["mo"]
    s, lines = ds(w, "mo:slice"), ds(w, "mo:lines")
    lut = w.pl.actors["mo:slice"].mapper.lookup_table
    assert lut.GetTableValue(128)[3] < 0.1 < lut.GetTableValue(0)[3]  # translucent where |value| is tiny
    neg, pos = lines.points[:, 0] > 0, lines.points[:, 0] < 0  # the negative lobe sits at +x
    seg_len = lambda m: np.linalg.norm(np.diff(lines.points.reshape(-1, 2, 3), axis=1), axis=-1)[m[::2]]
    assert seg_len(neg).sum() < 0.7 * seg_len(pos).sum()  # same contours, but every other piece left out
    assert seg_len(neg).max() <= 0.03 * 1.8897261246 + 1e-5  # dots: a long piece cuts across a tight curve
    n_auto = lines.n_cells
    w._edit("mo", interval=0.004)
    assert ds(w, "mo:lines").n_cells > n_auto
    assert all(lo >= b - 1e-6 for lo, b in zip(s.bounds[::2], o["box"][::2]))
    w._edit("mo", contours=False)
    assert "mo:lines" not in names(w)


def test_logarithmic_contours(w, tmp_path, monkeypatch):
    drawn, real = [], viewer.level_lines
    monkeypatch.setattr(viewer, "level_lines", lambda m, levels, dash: drawn.append(levels) or real(m, levels, dash))
    v = gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0))
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * v))
    w._edit("mo", slice=True, interval=0.002)
    assert not w.c_log.isChecked() and w.c_every.text() == "every"
    w.c_log.setChecked(True)
    up = [x for x in drawn[-1] if x > 0]
    assert np.allclose(up[:5], [0.002, 0.004, 0.008, 0.02, 0.04]) and np.allclose(drawn[-1], sorted([-x for x in up] + up))
    assert w.c_every.text() == "from" and ds(w, "mo:lines").n_cells
    w._edit("mo", interval=None)  # the lowest line is found from the map's range
    assert len(drawn[-1]) and max(drawn[-1]) <= abs(ds(w, "mo:slice")["values"]).max() * (1 + 1e-6)
    w._edit("mo", interval=5.0)  # above every value: no lines, no error
    assert "mo:lines" not in names(w) and "mo:slice" in names(w)
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", gauss()))  # coloured on a log scale: so are its lines
    w._edit("rho", slice=True)
    assert w.c_log.isChecked() and min(drawn[-1]) > w.objs["rho"]["slim0"][0]
    w.c_log.setChecked(False)
    assert np.allclose(np.diff(drawn[-1]), drawn[-1][0])


@pytest.mark.parametrize("skew", [False, True])
def test_a_dragged_slice_is_a_light_preview_until_it_is_dropped(w, tmp_path, monkeypatch, skew):
    v = gauss(n=40, h=0.25, centre=(-1.5, 0, 0)) - gauss(n=40, h=0.25, centre=(1.5, 0, 0))
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * v, h=0.25))
    o = w.objs["mo"]
    if skew:  # a cube along the axes of a monoclinic cell
        g = o["fine"].cast_to_structured_grid()
        g.points = g.points + 0.2 * g.points[:, [2]] * [1, 0, 0]
        o["fine"] = g
    w.edit("mo", slice=True, axis="free")
    a, bar = w.pl.actors["mo:slice"], w.bars["mo:slice"]
    n = np.array((0.3, 0.2, 1.0)) / np.linalg.norm((0.3, 0.2, 1.0))
    calls, events = count_contours(monkeypatch), {}
    w._light_drag(type("Handle", (), {"AddObserver": lambda _, name, f: events.update({name: f})})(), lambda: w._draw_slice("mo"))
    events["StartInteractionEvent"]()
    w._drag("mo", n, (0, 0, 0.1))
    s = ds(w, "mo:slice")
    assert not calls and o["thin"].n_points < o["fine"].n_points / 4 and not w.pl.renderer.GetUseDepthPeeling()
    assert w.pl.actors["mo:slice"] is a and w.bars["mo:slice"] is bar and not w.pl.actors["mo:lines"].GetVisibility()
    assert s.n_points and np.allclose(s.points @ n, np.dot((0, 0, 0.1), n), atol=1e-5)
    box = np.reshape(o["box"], (3, 2))
    if not skew:
        assert (s.points >= box[:, 0] - 0.3).all() and (s.points <= box[:, 1] + 0.3).all()
    w._drag("mo", n, (0, 0, 99))  # out of the data and back
    assert not a.GetVisibility()
    w._drag("mo", n, (0, 0, 0.1))
    assert a.GetVisibility()
    events["EndInteractionEvent"]()
    assert w.pl.renderer.GetUseDepthPeeling() and w.pl.actors["mo:lines"].GetVisibility() and ds(w, "mo:slice").n_points > s.n_points
    assert np.allclose(ds(w, "mo:slice").points @ n, np.dot((0, 0, 0.1), n), atol=1e-5)
    events["StartInteractionEvent"]()  # and the handle is taken away while it is held
    o["widget"] = type("Handle", (), {"Off": lambda _: None})()
    w.pl.widgets.plane_widgets.append(o["widget"])
    w._clear("mo", o, ["widget"])
    assert w.pl.renderer.GetUseDepthPeeling()


def test_segments_dash_and_geometry():
    full = segments([[0, 0, 0], [4, 0, 0]])
    dash = segments([[0, 0, 0], [4, 0, 0]], 0.5)
    assert len(full) == 1 and np.isclose(np.linalg.norm(dash[:, 1] - dash[:, 0], axis=1).sum(), 2.0)
    a = ANGSTROM
    assert np.isclose(geometry([[0, 0, 0], [3 * a, 4 * a, 0]]), 5.0)
    assert np.isclose(geometry([[1, 0, 0], [0, 0, 0], [0, 2, 0]]), 90.0)
    for t in (60.0, -120.0, 180.0):
        r = np.radians(t)
        assert np.isclose(abs(geometry([[1, 0, 0], [0, 0, 0], [0, 0, 1], [np.cos(r), np.sin(r), 1]])), abs(t))
    assert geometry([[1, 0, 0], [0, 0, 0], [0, 0, 1], [0, 1, 1]]) > 0  # IUPAC sign: clockwise is positive
    with pytest.raises(ValueError):
        geometry([[0, 0, 0]])


# ---- selection, hiding, measurements ---------------------------------------------------------------------------
def two_waters():
    s = water()
    return Structure(np.r_[s.z, s.z], np.r_[s.xyz, s.xyz + [0, 0, 6.0]])


def test_click_selection_model_and_signals(w):
    w.set_structure(two_waters())
    got, picked = [], []
    w.atomSelectionChanged.connect(got.append)
    w.atomPicked.connect(picked.append)
    w.click_atom(0)
    assert w.selected_atoms() == [0] and got[-1] == [0] and picked == [0] and "selection" in names(w)
    w.click_atom(1, ctrl=True)
    assert w.selected_atoms() == [0, 1]
    w.click_atom(0, ctrl=True)
    assert w.selected_atoms() == [1]
    w.click_atom(4, shift=True)
    assert w.selected_atoms() == [3, 4, 5]
    w.click_atom(0, ctrl=True, shift=True)
    assert sorted(w.selected_atoms()) == [0, 1, 2, 3, 4, 5]
    w.select_element("H")
    assert w.selected_atoms() == [1, 2, 4, 5]
    w.invert_selection()
    assert w.selected_atoms() == [0, 3]
    w.select_all()
    assert len(w.selected_atoms()) == 6
    w.select_none()
    assert w.selected_atoms() == [] and "selection" not in names(w) and got[-1] == []
    assert list(w.fragments()) == [0, 0, 0, 1, 1, 1]


def test_hide_show_hydrogens(w):
    w.set_structure(two_waters())
    n = lambda: ds(w, "atoms").n_points
    full = n()
    w.select_atoms([3, 4, 5])
    w.hide_atoms()
    assert n() == full // 2 and w._atom_at(w.structure.xyz[3]) == -1
    w.show_atoms()
    assert n() == full
    w.set_hydrogens(False)
    assert n() == full // 3 and w._atom_at(w.structure.xyz[1]) == -1 and w._atom_at(w.structure.xyz[0]) == 0
    w.set_hydrogens(True)
    w.show_only([0])
    assert n() == full // 6 and "bonds" not in names(w)
    w.show_atoms()
    w.set_labels(True)
    count = lambda: w.pl.actors["labels-labels"].GetMapper().GetInputAlgorithm().GetInput().GetNumberOfPoints()
    assert count() == 6
    w.set_label_mode("heavy")
    assert count() == 2
    w.select_atoms([1])
    w.set_label_mode("selected")
    assert count() == 1


def test_measure_mode_values_and_annotations(w):
    s = water()
    w.set_structure(s)
    oh = np.hypot(1.43, 1.1) / ANGSTROM
    assert np.isclose(w.measure([0, 1]), oh)
    assert np.isclose(w.measure([1, 0, 2]), 2 * np.degrees(np.arctan2(1.43, 1.1)))
    changed = []
    w.measurementsChanged.connect(lambda: changed.append(1))
    w.set_mode("angle")
    for i in (1, 0):
        w.click_atom(i)
    assert w.pending == [1, 0] and not w.measurements()
    w.click_atom(2)
    m = w.measurements()
    assert len(m) == 1 and m[0]["kind"] == "angle" and m[0]["label"] == "H2–O1–H3" and changed and not w.pending
    assert m[0]["text"].endswith("°") and {"meas", "meas-labels"} <= names(w) and w.m_meas.count() == 1
    assert w.selected_atoms() == []  # clicks in a measure mode do not select
    w.set_mode("distance")
    w.click_atom(0)
    w.click_atom(1)
    assert w.measurements()[1]["text"] == f"{oh:.3f} Å"
    w.actions()["escape"].trigger()
    assert w.mode == "select" and not w.actions()["distance"].isChecked()
    w.remove_measurement(0)
    assert len(w.measurements()) == 1
    w.clear_measurements()
    assert not w.measurements() and "meas" not in names(w)


def test_cell_axis_labels_and_atom_labels_beside_the_atoms(w):
    cell = np.diag([8.0, 9.0, 10.0])
    w.set_structure(Structure(np.array([6, 8]), np.array([[1.0, 1, 1], [3.0, 1, 1]]), cell=cell))
    def text(a):
        alg = w.pl.actors[f"cellaxis-{a}-labels"].GetMapper().GetInputAlgorithm()
        while not hasattr(alg, "GetTextProperty"):
            alg = alg.GetInputAlgorithm()
        return alg.GetTextProperty()
    assert [pv.Color(text(a).GetColor()).hex_rgb for a in "abc"] == ["#d62728", "#2ca02c", "#1f77b4"]
    small = text("a").GetFontSize()
    w.resize(1000, 900)
    w._draw_structure()
    assert text("a").GetFontSize() > small >= 16  # follows the view's height
    w.set_style("spacefill")
    w.set_labels(True)
    pts, idx = w._labels

    def outside():
        cam = w.pl.camera
        right = np.cross(np.subtract(cam.focal_point, cam.position), cam.up)
        d = pts.points - w.structure.xyz[idx]
        return all(np.linalg.norm(d, axis=1) > w.atom_r[idx]) and (d @ right > 0).all()
    assert outside()
    w.rotate(azimuth=90)
    w._place_labels()  # what every render does first (offscreen Qt renders nothing, so no render event here)
    assert outside()  # moved with the camera


# ---- camera ----------------------------------------------------------------------------------------------------
def test_camera_views_projection_named_views_and_fly(w):
    cell = np.array([[8.0, 0, 0], [0, 9.0, 0], [-3.0, 0, 10.0]])  # monoclinic: c* is not along c
    w.set_structure(Structure(np.array([6, 8]), np.array([[1.0, 1, 1], [3.0, 1, 1]]), cell=cell))
    assert {"cell", "cellaxes", "cellaxis-a-labels"} <= names(w)
    dop = lambda: np.asarray(w.pl.camera.GetDirectionOfProjection())
    w.view_along("z")
    assert np.allclose(dop(), [0, 0, -1])
    w.view_along("c")
    assert np.allclose(dop(), -cell[2] / np.linalg.norm(cell[2]))
    w.view_along("a*")
    astar = np.cross(cell[1], cell[2])
    assert np.allclose(dop(), -astar / np.linalg.norm(astar))
    w.set_structure(water())
    with pytest.raises(ValueError):
        w.view_along("b")
    w.set_parallel(True)
    assert w.pl.camera.GetParallelProjection() and w.state()["camera"]["parallel"]
    w.save_view("top")
    w.rotate(30, 10)
    w.zoom(2.0)
    w.restore_view("top")
    assert np.allclose(w.camera_state()["position"], w.views["top"]["position"])
    w.set_parallel(False)
    w.centre_on([5.0, 0, 0])  # off screen: one step; on screen the timer flies 12 steps
    while w._fly:
        w._fly_step()
    assert np.allclose(w.pl.camera.GetFocalPoint(), [5, 0, 0])
    w.select_atoms([1])
    w.fit_selection()
    assert np.allclose(w.pl.camera.GetFocalPoint(), w.structure.xyz[1], atol=1e-6)
    w.set_spin("rock")
    assert w._timer.isActive() and w.actions()["rock"].isChecked()
    w._tick()
    w.set_spin(None)
    assert not w._timer.isActive()


# ---- display, clip, probe ----------------------------------------------------------------------------------------
def test_display_options(w):
    w.set_structure(two_waters())
    rgb = lambda: ds(w, "atoms")["rgb"]
    w.set_element_colour("O", "#00ff00")
    assert (rgb() == [0, 255, 0]).all(axis=1).any()
    w.set_element_colour("O")
    w.set_colouring("fragment")
    a = w.atom_rgb()
    assert (a[0] == a[2]).all() and not (a[0] == a[3]).all()
    w.set_colouring("element")
    r0 = w.atom_r.copy()
    w.set_atom_scale(1.5)
    assert np.allclose(w.atom_r, 1.5 * r0)
    w.set_style("wireframe")
    assert ds(w, "bonds").n_cells == 8 and w.actions()["style_wireframe"].isChecked()
    w.set_style("licorice")
    assert w.style == "sticks" and w.m_style.currentIndex() == 1
    w.set_scale_bar(True)
    length, frac = w.scale_bar_length()
    assert length in (0.5, 1, 2, 5, 10, 20) and 0.05 < frac <= 0.2 + 1e-9
    w.set_ssao(True)
    w.set_axes(True)
    assert w.ssao and w.axes_on and w.actions()["scale_bar"].isChecked() and w.actions()["ssao"].isChecked()
    w.set_ssao(False)
    assert not w.actions()["ssao"].isChecked() and "depth_cue" not in w.actions()  # the eye-dome depth cue is gone


def test_clip_plane_only_cuts_surfaces_and_probe(w, tmp_path):
    w.add_cube("rho", write_grid_cube(tmp_path / "p_rho.cube", 0.3 * gauss()))
    planes = lambda n: w.pl.actors[n].mapper.GetNumberOfClippingPlanes()
    w.set_clip(True, normal=(1, 0, 0), origin=(0, 0, 0))
    assert planes("rho:+") == 1 and planes("atoms") == 0 and w.actions()["clip"].isChecked()
    w._edit("rho", iso=0.1)  # redrawn surfaces stay clipped
    assert planes("rho:+") == 1
    w.set_clip(False)
    assert planes("rho:+") == 0
    got = []
    w.probed.connect(got.append)
    d = w.probe([0.0, 0.0, 0.0])
    assert np.isclose(d["values"]["rho"], 0.3, rtol=0.05) and got and got[0]["xyz"] == [0, 0, 0]
    w.set_theme(bar={"density": "A"})  # the text in the unit of the bar, the data in atomic units
    assert w.probe([0.0, 0.0, 0.0])["values"] == d["values"]
    assert f"rho: {d['values']['rho'] * ANGSTROM**3:.4g}\n" in w.pl.actors["probe"].GetText(0)
    assert w.probe([50.0, 0, 0])["values"] == {}  # outside every cube
    w.set_mode("probe")
    assert w.actions()["probe"].isChecked() and w.mode == "probe"


def test_actions_and_shortcuts(w):
    w.set_structure(water())
    a = w.actions()
    for k in ("reset_view", "labels", "hydrogens", "distance", "angle", "dihedral", "probe", "parallel", "spin",
              "style_ball-stick", "style_spacefill", "view_x", "view_a*", "zoom_in", "rotate_left", "select_all",
              "hide_selection", "clip", "save_image", "copy_image", "export_scene"):
        assert k in a, k
    assert a["labels"].isCheckable() and not a["reset_view"].isCheckable() and not a["labels"].icon().isNull()
    a["labels"].trigger()
    assert w.labels_on and "labels-labels" in names(w)
    a["style_spacefill"].trigger()
    assert w.style == "spacefill" and not a["style_ball-stick"].isChecked()
    a["hydrogens"].trigger()
    assert not w.hydrogens
    a["distance"].trigger()
    a["probe"].trigger()  # modes exclude each other
    assert w.mode == "probe" and not a["distance"].isChecked()
    keys = dict(w.shortcuts())
    assert keys["R"] == "Reset view" and keys["M"] == "Measure distance" and keys["1"] == "Ball and stick"
    assert "Ctrl+Click" in keys and a["reset_view"].toolTip() == "Reset view (R)"


# ---- export and state ------------------------------------------------------------------------------------------
def test_image_options_clipboard_and_scene_export(w, tmp_path):
    w.set_structure(water())
    w.set_labels(True)
    w.save_image(tmp_path / "x1.png", scale=1, transparent=True)
    img = pv.read(tmp_path / "x1.png")
    assert img.dimensions[0] == w.width() and np.asarray(img.active_scalars).shape[1] == 4
    pub = w.image(scale=3, publication=True)
    assert pub.shape[:2] == (3 * w.height(), 3 * w.width()) and (pub[0, 0] == 255).all()  # white, no gradient
    assert w._px == 1 and w.bg == "light"
    w.set_background("dark")
    w.image(scale=1, publication=True)
    assert w.bg == "dark"
    q = w.copy_image(scale=1)
    assert not q.isNull() and not QtWidgets.QApplication.clipboard().image().isNull()
    for ext in (".gltf", ".obj", ".wrl", ".pov"):
        p = tmp_path / f"scene{ext}"
        w.export_scene(p)
        assert p.stat().st_size > 2000, ext
    with pytest.raises(ValueError):
        w.export_scene(tmp_path / "scene.xyz")


def test_state_round_trip(w, tmp_path):
    import json
    s = tmp_path / "w.xyz"
    s.write_text("3\n\nO 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n")
    from nosgui.structure import load_structure
    w.set_structure(load_structure(s))
    w.add_cube("mo", write_grid_cube(tmp_path / "r_MO_2.cube", 0.2 * (gauss(centre=(-1, 0, 0)) - gauss(centre=(1, 0, 0)))))
    w._edit("mo", slice=True, axis="x", iso=0.03, interval=0.02)
    w.add_points("cp", [[0, 0, 0]], ["bond"], labels=["b1"])
    w.set_visible("cp", False)
    w.select_atoms([1])
    w.add_measurement([1, 0, 2])
    w.set_hydrogens(False)
    w.set_style("sticks")
    w.set_element_colour("O", "#112233")
    w.set_clip(True, normal=(0, 0, 1), origin=(0, 0, 0))
    w.save_view("v1")
    st = json.loads(json.dumps(w.state()))
    v = SceneView()
    v.resize(600, 450)
    assert v.restore(st) == []
    st2 = v.state()
    assert st2["objects"] == st["objects"] and st2["display"] == st["display"] and st2["views"] == st["views"]
    assert np.allclose(st2["camera"]["position"], st["camera"]["position"]) and v.sel == st["selected"]
    assert "mo:slice" in v.pl.actors and "cp:pts" not in v.pl.actors and v.measurements()[0]["kind"] == "angle"
    (tmp_path / "r_MO_2.cube").unlink()
    v2 = SceneView()
    assert v2.restore(st) == [str(tmp_path / "r_MO_2.cube")] and v2.keys() == ["cp"]
    v.close()
    v2.close()


def test_coarse_preview_while_dragging_then_refined(w, tmp_path):
    w.add_cube("rho", write_grid_cube(tmp_path / "d_rho.cube", 0.3 * gauss(n=16, h=0.6)))
    fine = ds(w, "rho:+").n_points
    w.c_iso.sliderPressed.emit()
    w.c_iso.setValue(w.c_iso.value() - 3)
    coarse = ds(w, "rho:+").n_points
    w.c_iso.sliderReleased.emit()
    assert coarse < fine / 3 and ds(w, "rho:+").n_points > 3 * coarse


def test_add_cube_takes_a_read_cube_and_surfaces_a_read_mesh(w, tmp_path):
    from nosgui.cube import read_cube
    path = write_grid_cube(tmp_path / "x_rho.cube", 0.3 * gauss(n=16, h=0.6))
    c = read_cube(path)  # what a worker thread hands over
    w.add_cube("x_rho.cube", c)
    assert w.objs["x_rho.cube"]["preset"] == "rho" and "x_rho.cube:+" in names(w) and w.structure is not None
    g = w.preload(path)  # also from a thread: add_cube then only draws
    w.add_cube("by path", path)
    assert w.cached(path) and ds(w, "by path:+").n_points == ds(w, "x_rho.cube:+").n_points
    obj = tmp_path / "t.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    from nosgui.scene_io import read_obj
    w.add_surface("t", obj, mesh=read_obj(obj))
    assert "t:surf" in names(w) and w.state()["objects"][-1]["path"] == str(obj)


def test_structure_is_framed_with_room_around_it(w):
    w.set_structure(water())
    c = w.pl.camera
    h = 2 * c.GetDistance() * np.tan(np.radians(c.GetViewAngle() / 2))  # view height at the focal plane
    span = np.ptp(w.structure.xyz[:, 1]) + 2 * w.atom_r.max()
    assert span / h < 0.8  # the molecule does not fill the view


# ---- review 2: C1 (cube cache), M5 (per-atom values) ------------------------------------------------------------
def test_a_cube_rewritten_under_the_same_name_is_drawn_from_the_new_file(w, tmp_path):
    p = write_grid_cube(tmp_path / "a_rho.cube", 0.3 * gauss(n=16, h=0.6))
    w.add_cube("a", p)
    assert w.objs["a"]["grid"].dimensions == (16, 16, 16)
    write_grid_cube(p, 3.0 * gauss(n=20, h=0.5))  # cube B at the same path
    w.add_cube("a", p)
    assert w.objs["a"]["grid"].dimensions == (20, 20, 20) and w.objs["a"]["grid"]["values"].max() > 2.0
    write_grid_cube(p, 0.03 * gauss(n=20, h=0.5))  # same size, other values
    w.remove("a")
    w.add_cube("a", p)
    assert w.objs["a"]["grid"]["values"].max() < 0.031
    assert w.stale("a") is False
    write_grid_cube(p, 0.3 * gauss(n=12, h=0.6))
    assert w.stale("a") is True  # the window re-adds it instead of only ticking it visible


def test_removed_cubes_free_their_grids(w, tmp_path):
    import gc, tracemalloc
    paths = [write_grid_cube(tmp_path / f"c{i}_rho.cube", 0.3 * gauss(n=14, h=0.6)) for i in range(31)]
    w.add_cube("k0", paths[0])
    w.remove("k0")
    gc.collect()
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    one = 0
    for i, p in enumerate(paths[1:]):
        w.add_cube(f"k{i}", p)
        one = max(one, tracemalloc.get_traced_memory()[0] - base)
        w.remove(f"k{i}")
    gc.collect()
    held = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    assert not w._grids and one > 300_000  # a refined cube is ~0.7 MB while shown ...
    assert held < one / 4  # ... and not kept once removed (30 kept would be 30x one)


CENTRO = REPO / "tests/xcw_chemspace/cases/031_centro_00/model.cif"


@pytest.mark.skipif(not CENTRO.is_file(), reason="NoSpherA2 repo not found")
def test_per_atom_values_of_the_file_colour_every_symmetry_copy(w):
    from nosgui.structure import load_structure
    w.set_structure(load_structure(CENTRO))
    assert len(w.crystal.labels) == 3 and len(w.structure.z) == 6
    w.colour_atoms(np.arange(3.0), "q")
    assert "atoms" in w.bars and list(w.atom_values[np.argsort(w.origin.atom, kind="stable")]) == [0, 0, 1, 1, 2, 2]
    w.highlight_atoms(w.displayed([2]))
    assert len(w.halo) == 2


def test_sequential_atom_colours_run_from_zero_to_the_largest_and_leave_missing_values_grey(w):
    w.set_structure(water())
    w.colour_atoms([0.02, np.nan, 0.077], "Novelty", True)
    lut = w.bars["atoms"].GetLookupTable()
    assert lut.GetRange() == (0.0, 0.077) and w.bars["atoms"].GetTitle() == "Novelty"
    assert w.bars["atoms"].GetVerticalTitleSeparation() == 10  # room between the title and the top tick label


def test_values_or_highlights_of_another_structure_leave_the_view_working(w):
    told = []
    w.notice.connect(lambda kind, text: told.append(text))
    w.set_structure(water())
    w.colour_atoms(np.arange(7.0))
    assert w.atom_values is None and "another structure" in told[-1]
    w.highlight_atoms([5])
    assert w.halo == []
    w.set_style("sticks")  # later redraws work
    assert "atoms" in names(w)


def test_a_failing_atom_colouring_leaves_element_colours_not_half_an_atom_set(w, monkeypatch):
    told = []
    w.notice.connect(lambda kind, text: told.append(kind))
    w.set_structure(water())
    monkeypatch.setitem(w.theme, "cmap_diverging", "no such colour map")
    w.colour_atoms(np.array([0.1, -0.2, 0.1]), "q")
    assert {"atoms", "bonds"} <= names(w) and w.atom_values is None and "atoms" not in w.bars and told == ["error"]
    monkeypatch.undo()
    w.colour_atoms(np.array([0.1, -0.2, 0.1]), "q")
    assert "atoms" in w.bars


def test_display_controls_have_accessible_names(w):
    for c in (w.c_iso, w.c_iso_box, w.c_axis, w.c_interval, w.c_opacity, w.m_meas):
        assert c.accessibleName(), c



def test_removing_one_set_of_critical_points_keeps_the_legend_of_another(w):
    w.set_structure(water())
    w.add_points("a", [[0, 0, 1.0]], ["bond"])
    w.add_points("b", [[0, 1.0, 0]], ["ring"])
    w.remove("a")
    assert w.pl.legend is not None and "b:pts" in names(w)
    w.remove("b")
    assert w.pl.legend is None



def test_surfaces_turn_see_through_while_critical_points_are_shown(w, tmp_path):
    w.add_cube("rho", write_grid_cube(tmp_path / "p_rho.cube", 0.3 * gauss(n=16, h=0.6)))
    before = w.pl.actors["rho:+"].prop.opacity
    w.add_points("cp", [[0, 0, 0.5]], ["bond"])
    assert w.pl.actors["rho:+"].prop.opacity < 0.4 < before  # the points inside stay visible
    w.set_visible("cp", False)
    assert w.pl.actors["rho:+"].prop.opacity == before
    w.set_visible("cp", True)
    w.remove("cp")
    assert w.pl.actors["rho:+"].prop.opacity == before and w.objs["rho"]["opacity"] == before




def outside_view(w, pts):
    """Points outside the camera's view at the widget's own aspect (the offscreen render window has no size)."""
    c = w.pl.camera
    m = np.array([[c.GetCompositeProjectionTransformMatrix(w.width() / w.height(), -1, 1).GetElement(i, j)
                   for j in range(4)] for i in range(4)])
    v = np.c_[pts, np.ones(len(pts))] @ m.T
    ndc = v[:, :2] / v[:, 3:]
    return pts[(np.abs(ndc) > 1).any(1)]


@pytest.mark.parametrize("size", [(800, 600), (420, 900)])
def test_the_crystal_frame_holds_the_cell_and_its_axis_labels_after_a_resize(w, size):
    from nosgui.structure import load_structure
    w.resize(1200, 600)
    w.show()  # resize events reach a shown widget only
    w.set_structure(load_structure(REPO / "tests/sucrose_fchk_SF/sucrose.cif"))
    w.resize(*size)  # the window's docks appear after the structure: the view gets narrower
    cell = np.asarray(w.structure.cell, float)
    pts = np.array([i * cell[0] + j * cell[1] + k * cell[2] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    assert not len(outside_view(w, np.vstack([pts, cell * 1.06])))  # the a, b, c labels sit 6 % beyond the axes
    w.rotate(30)  # the user's own camera is left alone
    cam = w.camera_state()
    w.resize(size[0] + 50, size[1])
    assert w.camera_state() == cam


def test_a_surface_with_colours_can_be_shown_bare(w, tmp_path):
    obj = tmp_path / "t.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    w.add_surface("t", obj, values=[0.5], title="ESP")
    assert w.c_cb.isEnabled() and [w.c_cb.itemText(i) for i in range(w.c_cb.count())] == ["None", "ESP"]
    assert w.c_cb.currentIndex() == 1 and "t:surf" in w.bars
    w.c_cb.setCurrentIndex(0)  # Colour by: None
    assert w.objs["t"]["plain"] and "t:surf" not in w.bars and "t:surf" in names(w) and w.c_cb.currentIndex() == 0
    w.c_cb.setCurrentIndex(1)
    assert not w.objs["t"]["plain"] and "t:surf" in w.bars


def test_a_click_on_a_critical_point_shows_its_values(w):
    from pathlib import Path
    from nosgui.results import read_topology_json
    cps = read_topology_json(Path(__file__).parent / "data/json/epoxide.basins.json")
    w.add_points("cp", [c["xyz"] for c in cps], [c["kind"] for c in cps], cps=cps)
    got = []
    w.pointPicked.connect(got.append)
    b = cps[7]  # a traced bond point (atoms 4 and 5)
    assert w.click_point(np.add(b["xyz"], [0.05, 0, 0]))  # on its sphere, off its centre
    assert {"cp:pick", "cp:card"} <= names(w) and got[-1]["rho"] == b["rho"]
    text = w.pl.actors["cp:card"].GetText(3)
    assert text.startswith("Bond critical point (3,−1)") and f"ρ {b['rho']:.5g}" in text and "Bonded atoms #5–#6" in text
    for part in ("∇²ρ", "Hessian eigenvalues", "Ellipticity", "G kinetic", "V potential", "H = G + V", "converged True"):
        assert part in text
    assert "Gradient norm" not in text  # how the search ended, not a property of the point
    assert "K energy" not in text  # K = −H, shown as H
    from nosgui.cube import ANGSTROM
    assert f"bond path {1.8077550713935067 / ANGSTROM:.3f} Å, straight {1.8038131000765838 / ANGSTROM:.3f} Å" in text
    assert not w.click_point(cps[0]["xyz"])  # nuclear points are hidden by default: nothing there to click
    w.pick_point()
    assert not {"cp:pick", "cp:card"} & names(w)
    w.mark_point(cps[14]["xyz"])  # a table chose the ring point
    assert w._cp_pick == ("cp", 14) and "Ring critical point (3,+1)" in w.pl.actors["cp:card"].GetText(3)
    w.select("cp")
    w.c_nuclear.setChecked(True)  # a redraw keeps the card
    assert "cp:card" in names(w)
    w.set_visible("cp", False)  # hidden: the pick goes with it, and does not come back when shown again
    assert w._cp_pick is None and "cp:card" not in names(w)
    w.set_visible("cp", True)
    assert w._cp_pick is None and "cp:card" not in names(w)
    w.mark_point(cps[14]["xyz"])
    w.remove("cp")
    assert w._cp_pick is None and not {"cp:pick", "cp:card"} & names(w)


def test_critical_point_card_from_a_log_row():
    from nosgui.viewer import cp_card
    t = cp_card({"kind": "nuclear", "xyz": [0, 0, 0], "rho": 1.5, "laplacian": None, "atoms": [0]}, lambda i: "O1")
    assert t.splitlines() == ["Nuclear critical point (3,−3)", "On atom O1", "Position (0.0000, 0.0000, 0.0000) Å",
                              "ρ 1.5 e/bohr³"]


def v1_files(d):
    """The files tests/data/scene_v1.json (a version-1 state(), written before scenes had layers) names."""
    (d / "w.xyz").write_text("3\n\nO 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n")
    write_grid_cube(d / "r_MO_2.cube", 0.2 * (gauss(centre=(-1, 0, 0)) - gauss(centre=(1, 0, 0))))
    write_grid_cube(d / "m_rho.cube", 0.3 * gauss())
    write_grid_cube(d / "m_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02)
    (d / "t.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")


def v1_scene(d):
    """tests/data/scene_v1.json as a dict, its files written to `d`."""
    import json
    from pathlib import Path
    v1_files(d)
    return json.loads((Path(__file__).parent / "data/scene_v1.json").read_text().replace("@DIR@", json.dumps(str(d))[1:-1]))


def test_the_theme_colours_what_is_drawn_and_one_view_only(w, tmp_path):
    from nosgui.scene_style import THEME
    w.set_structure(water())
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    w.add_points("cp", [[0, 0, 1.0]], ["bond"])
    told = []
    w.themeChanged.connect(lambda: told.append(1))
    w.set_theme(lobe_pos="#00ff00", cp={"bond": "#ff00ff"}, bar={"place": "left"}, font_scale=2.0)
    assert w.pl.actors["mo:+"].prop.color == pv.Color("#00ff00") and w.pl.actors["mo:-"].prop.color == pv.Color(THEME["lobe_neg"])
    assert tuple(ds(w, "cp:pts")["rgb"][0]) == (255, 0, 255) and w.theme["cp"]["ring"] == THEME["cp"]["ring"] and told == [1]
    assert THEME["lobe_pos"] == "#2f6fe0" and THEME["cp"]["bond"] != "#ff00ff"  # the defaults are not this view's to change
    w.colour_atoms(np.array([0.1, -0.2, 0.1]), "q")
    bar = w.bars["atoms"]
    assert bar.GetPosition()[0] < 0.1 and bar.GetLabelTextProperty().GetFontSize() == 26
    w.set_theme(bar={"place": "hidden"})
    assert not w.bars["atoms"].GetVisibility()
    with pytest.raises(KeyError):
        w.set_theme(no_such_entry=1)


def test_a_cube_draws_every_layer_and_old_reads_reach_the_active_one(w, tmp_path):
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    esp = write_grid_cube(tmp_path / "s_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02)
    o, told = w.objs["mo"], []
    w.layersChanged.connect(told.append)
    assert [l["type"] for l in w.layers("mo")] == ["iso"] and o["slice"] is False and o["axis"] == "z"  # no slice layer yet
    i = w.add_layer("mo", iso=0.01, pm=False, opacity=0.2, style="mesh", colours={"+": "#00ff00", "-": None})
    assert i == 1 and {"mo:+", "mo:-", "mo:+#1"} <= names(w) and "mo:-#1" not in names(w) and told == ["mo"]
    a = w.pl.actors["mo:+#1"]
    assert a.prop.color == pv.Color("#00ff00") and a.prop.opacity == 0.2 and a.prop.style == "Wireframe"
    assert ds(w, "mo:+#1").n_points > ds(w, "mo:+").n_points  # the lower isovalue lies further out
    assert o["iso"] == 0.01 and w.c_iso_box.text() == "0.01"  # the new layer is the active one
    w.set_active("mo", 0)
    assert o["iso"] == 0.05 and o["opacity"] == w.theme["opacity"] and w.c_iso_box.text() == "0.05"
    w.c_opacity.setValue(40)  # the controls edit the active layer only
    assert w.pl.actors["mo:+"].prop.opacity == 0.4 and w.pl.actors["mo:+#1"].prop.opacity == 0.2
    w.edit("mo", 1, colour_by=str(esp), cmap="viridis", reversed=True, symmetric=False)
    assert "mo:+#1" in w.bars and "mo:+" not in w.bars and o["colour_by"] is None and list(o["maps"]) == [str(esp)]
    m = ds(w, "mo:+#1")
    assert w.pl.actors["mo:+#1"].mapper.scalar_range == pytest.approx((m["mapped"].min(), m["mapped"].max()))
    s = w.add_layer("mo", "slice")
    assert s == 2 and w.add_layer("mo", "slice") == 2 and o["slice"] and "mo:slice" in names(w)  # one slice at most
    assert o["iso"] == 0.05  # the slice has no isovalue: the first layer that has one answers
    w.set_clip(True, normal=(0, 0, 1), origin=(0, 0, 0))
    w.edit("mo", 1, clip=False)  # this layer stays whole
    planes = lambda n: w.pl.actors[n].mapper.GetClippingPlanes()
    assert planes("mo:+").GetNumberOfItems() == 1 and not (planes("mo:+#1") and planes("mo:+#1").GetNumberOfItems())
    w.remove_layer("mo", 1)
    assert "mo:+#1" not in names(w) and "mo:+#1" not in w.bars and o["maps"] == {} and "mo:+" in names(w)
    w.remove_layer("mo", 0)  # the last surface stays
    assert [l["id"] for l in w.layers("mo")] == [0, 2]
    w.edit("mo", slice=False)
    assert not o["slice"] and "mo:slice" not in names(w) and w.layers("mo")[1]["visible"] is False


def test_a_version_1_scene_restores_unchanged(w, tmp_path):
    import json
    from pathlib import Path
    from nosgui.scene_style import THEME
    v1_files(tmp_path)
    text = (Path(__file__).parent / "data/scene_v1.json").read_text()
    old = json.loads(text.replace("@DIR@", json.dumps(str(tmp_path))[1:-1]))
    w.set_theme(lobe_pos="#00ff00")  # a version-1 scene had the default look: it comes back
    assert old["version"] == 1 and w.restore(old) == [] and w.keys() == ["mo", "rho", "t", "cp"] and w.theme == THEME
    for d in old["objects"]:  # every field the old scene kept, read as before
        o = w.objs[d["key"]]
        for k in set(d) - {"key", "values", "xyz"}:
            assert d[k] == (list(o[k]) if isinstance(o[k], tuple) else o[k]), (d["key"], k)
    assert [l["type"] for l in w.layers("mo")] == ["iso", "slice"] and [l["type"] for l in w.layers("rho")] == ["iso", "slice"]
    assert {"mo:+", "mo:-", "mo:slice", "rho:+", "t:surf"} <= names(w) and "cp:pts" not in names(w)
    assert w.objs["rho"]["cb"] == "same" and {"rho:+", "t:surf", "mo:slice"} <= set(w.bars)
    assert w.pl.actors["rho:+"].prop.opacity == 0.5 and w.pl.actors["t:surf"].mapper.scalar_range == (0.0, 1.0)
    new = w.state()
    gone = {"depth_cue": False, "ssao": False}  # the eye-dome cue is no more; ambient occlusion is the look's (theme)
    assert new["version"] == 2 and new["display"] | gone == old["display"] and new["selected"] == old["selected"] and new["theme"] == {}
    assert np.allclose(new["camera"]["position"], old["camera"]["position"])
    (tmp_path / "m_esp.cube").unlink()  # a colouring cube that is gone: the surface comes back in its own colour
    assert w.restore(old) == [] and w.objs["rho"]["colour_by"] is None and "rho:+" in names(w)


def test_layers_and_theme_are_kept_with_the_scene(w, tmp_path):
    import json
    v1_files(tmp_path)
    from nosgui.structure import load_structure
    w.set_structure(load_structure(tmp_path / "w.xyz"))
    w.add_cube("mo", tmp_path / "r_MO_2.cube")
    w.add_layer("mo", iso=0.01, opacity=0.3, style="mesh", colour_by=str(tmp_path / "m_esp.cube"), clim=[-0.05, 0.05])
    w.edit("mo", 0, colours={"+": "#00ff00", "-": None}, clip=False)
    w.add_layer("mo", "slice", axis="y", interval=0.02)
    w.set_active("mo", 1)
    w.add_surface("t", tmp_path / "t.obj", values=[0.5], title="ESP")
    w.edit("t", plain=True)
    w.set_theme(lobe_neg="#ff00ff", bar={"place": "left"})
    st = json.loads(json.dumps(w.state()))
    assert st["theme"] == {"lobe_neg": "#ff00ff", "bar": {**w.theme["bar"]}} and st["objects"][0]["active"] == 1
    v = SceneView()
    v.resize(600, 450)
    assert v.restore(st) == [] and v.state()["objects"] == st["objects"] and v.state()["theme"] == st["theme"]
    assert {"mo:+", "mo:-", "mo:+#1", "mo:slice", "t:surf"} <= set(v.pl.actors) and "mo:+#1" in v.bars and "t:surf" not in v.bars
    assert v.pl.actors["mo:+"].prop.color == pv.Color("#00ff00") and v.pl.actors["mo:-"].prop.color == pv.Color("#ff00ff")
    assert v.pl.actors["mo:+#1"].prop.opacity == 0.3 and v.pl.actors["mo:+#1"].mapper.scalar_range == (-0.05, 0.05)
    assert v.objs["mo"]["iso"] == 0.01 and v.objs["mo"]["axis"] == "y" and v.objs["t"]["plain"] and v.c_iso_box.text() == "0.01"
    v.close()


def test_a_version_1_scene_keeps_a_hidden_plane_and_follows_the_theme(w, tmp_path):
    old = v1_scene(tmp_path)
    old["objects"][1]["origin"] = [0.4, 0.0, 0.0]  # rho: the plane dragged, then hidden
    assert w.restore(old) == []
    o = w.objs["rho"]
    assert not o["slice"] and o["origin"] == (0.4, 0.0, 0.0) and "rho:slice" not in names(w)
    assert w.layers("mo")[0]["opacity"] is None and w.layers("t")[0]["opacity"] is None  # 0.75 was the default, not a choice
    assert w.layers("rho")[0]["opacity"] == 0.5
    w.set_theme(opacity=0.4)
    assert [w.pl.actors[n].prop.opacity for n in ("mo:+", "t:surf", "rho:+")] == [0.4, 0.4, 0.5]


def test_a_colouring_cube_that_cannot_be_read_is_left_out(w, tmp_path):
    old = v1_scene(tmp_path)
    (tmp_path / "m_esp.cube").write_text("not a cube\n")
    assert w.restore(old) == [] and w.objs["rho"]["colour_by"] is None and "rho:+" in names(w) and "rho:+" not in w.bars
    w.edit("rho", opacity=0.3)  # and it can still be edited
    assert w.pl.actors["rho:+"].prop.opacity == 0.3 and w.state()["objects"][1]["layers"][0]["colour_by"] is None


def test_a_layer_that_does_not_fit_or_does_not_exist_is_refused(w, tmp_path):
    v1_files(tmp_path)
    w.add_cube("mo", tmp_path / "r_MO_2.cube")
    w.add_surface("t", tmp_path / "t.obj", values=[0.5], title="ESP")
    w.add_points("cp", [[0, 0, 1.0]], ["bond"])
    iso = w.objs["mo"]["iso"]
    for key, type in (("mo", "surf"), ("t", "iso"), ("t", "slice"), ("cp", "iso")):
        with pytest.raises(ValueError):
            w.add_layer(key, type)
    with pytest.raises(KeyError):
        w.edit("mo", 99, iso=iso * 2)  # not layer 0 in its place
    assert len(w.layers("mo")) == 1 and len(w.layers("t")) == 1 and w.objs["mo"]["iso"] == iso
    w.set_theme(opacity=0.5)  # everything can still be drawn
    assert w.add_layer("t", "surf") == 1 and {"t:surf", "t:surf#1"} <= names(w)


def two_layers(w, tmp_path):
    """An orbital with a second, ESP-coloured isosurface (layer 1); returns its object and the ESP cube's path."""
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    esp = write_grid_cube(tmp_path / "s_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02)
    w.add_layer("mo", iso=0.01, pm=False, colour_by=str(esp))
    return w.objs["mo"], str(esp)


def count_contours(monkeypatch):
    calls, real = [], viewer.contoured
    monkeypatch.setattr(viewer, "contoured", lambda g, iso: calls.append(1) or real(g, iso))
    return calls


def test_cheap_layer_edits_keep_the_actors_and_contour_nothing(w, tmp_path, monkeypatch):
    o, esp = two_layers(w, tmp_path)
    had = {n: w.pl.actors[n] for n in ("mo:+", "mo:-", "mo:+#1")}
    calls = count_contours(monkeypatch)
    w.edit("mo", 0, opacity=0.3, style="mesh", colours={"+": "#00ff00", "-": "#ff00ff"})
    w.edit("mo", 1, clim=[-0.02, 0.04], opacity=0.5, name="ESP on the tail")
    w.edit("mo", 1, visible=False)
    assert not had["mo:+#1"].GetVisibility() and "mo:+#1" not in w.bars and had["mo:+"].GetVisibility()
    n = len(w._scene_points())
    w.edit("mo", 1, visible=True)
    assert len(w._scene_points()) > n  # the camera does not frame a hidden layer
    assert not calls and all(w.pl.actors[k] is a for k, a in had.items())
    p, q = had["mo:+"].prop, had["mo:+#1"]
    assert (p.opacity, p.style, p.color) == (0.3, "Wireframe", pv.Color("#00ff00")) and had["mo:-"].prop.color == pv.Color("#ff00ff")
    assert q.GetVisibility() and q.prop.opacity == 0.5 and q.prop.style == "Surface" and q.mapper.scalar_range == (-0.02, 0.04)
    assert w.bars["mo:+#1"].GetLookupTable().GetRange() == (-0.02, 0.04) and w.layers("mo")[1]["name"] == "ESP on the tail"
    w.edit("mo", 1, clim=None, symmetric=False)  # automatic again: the values' own ends
    m = ds(w, "mo:+#1")["mapped"]
    assert q.mapper.scalar_range == pytest.approx((m.min(), m.max())) and not calls
    w.set_visible("mo", False)  # nothing to restyle: the edit is kept and drawn when the object is shown
    w.edit("mo", 0, opacity=0.9)
    assert not calls and "mo:+" not in names(w)
    w.set_visible("mo", True)
    assert w.pl.actors["mo:+"].prop.opacity == 0.9


def test_contours_and_cuts_are_vtks_own_on_a_skewed_grid_too():
    x = np.stack(np.meshgrid(*[np.linspace(-2, 2, n) for n in (20, 24, 28)], indexing="ij"), -1)
    v = np.exp(-((x - 0.3) ** 2).sum(-1)) - 0.7 * np.exp(-2 * ((x + 0.8) ** 2).sum(-1))
    for axes in (np.diag([0.3, 0.28, 0.33]), np.array([[0.3, 0.02, 0], [-0.05, 0.28, 0.03], [0.1, 0.04, -0.33]])):
        g = viewer.make_grid(v, np.array([1.0, 2, 3]), axes)
        g.point_data["x"] = np.asarray(g.points, float)[:, 0]  # any other array comes along
        for iso in (0.2, -0.2):
            a, b = g.contour([iso], scalars="values", compute_normals=True), viewer.contoured(g, iso)
            i = [a.find_closest_point(p) for p in b.points]
            assert (a.n_points, a.n_cells) == (b.n_points, b.n_cells) and np.allclose(a.points[i], b.points, atol=1e-5)
            assert np.allclose(a["Normals"][i], b["Normals"], atol=1e-3) and np.allclose(b["x"], b.points[:, 0], atol=1e-5)
        n, box = (1, 0.4, 0.3), (2.5, 5.0, 3.5, 7.0, *sorted((g.center[2] - 2, g.center[2] + 2)))
        a, b = g.slice(normal=n, origin=g.center), viewer.cut(g, n, g.center)
        assert a.area == pytest.approx(b.area, rel=1e-5) and np.allclose((b.points - g.center) @ n, 0, atol=1e-5)
        c, d = a.clip_box(box, invert=False), viewer.trimmed(b, box)
        assert 0 < d.area < b.area and d.area == pytest.approx(c.area, rel=1e-5) and np.allclose(c.bounds, d.bounds, atol=1e-5)


def test_level_lines_run_where_the_map_has_the_level_and_negative_ones_are_dotted():
    m = pv.Plane(i_size=2, j_size=2, i_resolution=9, j_resolution=9).triangulate()
    m["values"] = np.asarray(m.points[:, 0], float)
    seg = viewer.level_lines(m, [-0.5, 0.25, 7.0], 0.1)
    length = lambda s: np.linalg.norm(s[:, 1] - s[:, 0], axis=1).sum()
    solid = np.isclose(seg[..., 0], 0.25).all(1)
    assert np.isclose(seg[~solid][..., 0], -0.5).all() and length(seg[solid]) == pytest.approx(2) and length(seg[~solid]) == pytest.approx(1)
    assert len(viewer.level_lines(m, [7.0], 0.1)) == 0


def test_a_change_asks_for_one_frame_and_an_idle_view_for_none(monkeypatch):
    monkeypatch.setattr(pv, "OFF_SCREEN", False)  # as in the program: with an interactor
    w, asked, drawn = SceneView(), [], []
    w.pl.render_window.AddObserver("StartEvent", lambda *_: drawn.append(1))
    monkeypatch.setattr(w.pl, "update", lambda: asked.append(1))
    monkeypatch.setattr(w.pl, "isVisible", lambda: True)
    w.pl._begin()  # as once Qt has given the widget something to draw on
    w.pl.render()
    assert len(asked) == 1 and not drawn  # Qt's repaint draws it, once
    w.pl.iren.interactor.Render()  # the mouse and the handles
    assert len(asked) == 2 and not drawn
    w.pl._drawn = w.pl._changed()
    w.pl._auto_render()
    assert len(asked) == 2
    w.set_structure(Structure(np.array([8]), np.zeros((1, 3))))
    asked.clear()
    w.pl._auto_render()  # changed without a render(): the timer sees it
    assert asked == [1]
    w.close()


def test_an_isovalue_recontours_its_own_layer_only(w, tmp_path, monkeypatch):
    o, esp = two_layers(w, tmp_path)
    other, first = w.pl.actors["mo:+#1"], w.pl.actors["mo:+"]
    calls = count_contours(monkeypatch)
    w.edit("mo", 0, iso=0.08)
    assert len(calls) == 2 and w.pl.actors["mo:+#1"] is other and w.pl.actors["mo:+"] is not first  # both lobes of layer 0
    assert ds(w, "mo:+").n_points < ds(w, "mo:+#1").n_points and "mo:+#1" in w.bars
    w.select("mo")
    w.set_active("mo", 0)
    w.c_iso.sliderPressed.emit()  # a drag: coarse previews, then the refined surface on release
    w.c_iso.setValue(w.c_iso.value() - 40)
    w.c_iso.setValue(w.c_iso.value() - 40)
    w.c_iso.sliderReleased.emit()
    assert len(calls) == 8 and w.pl.actors["mo:+#1"] is other and o["iso"] < 0.08
    w.edit("mo", slice=True)  # the plane comes and goes without touching the surfaces
    w.edit("mo", axis="x")
    w.edit("mo", slice=False)
    assert len(calls) == 8 and w.pl.actors["mo:+#1"] is other and "mo:slice" not in names(w) and o["widget"] is None
    w.edit("mo", 1, iso=0.02)  # the mapped layer: its bar follows the new actor
    assert w.pl.actors["mo:+#1"] is not other and w.bars["mo:+#1"].GetLookupTable() is w.pl.actors["mo:+#1"].mapper.lookup_table


def test_two_isosurfaces_of_one_cube_are_independent(w, tmp_path):
    import os
    o, esp = two_layers(w, tmp_path)  # layer 0 plain with both lobes, layer 1 coloured by the ESP
    w.edit("mo", 0, colours={"+": "#00ff00", "-": None}, opacity=0.9)
    w.edit("mo", 1, opacity=0.2, cmap="viridis", reversed=True, smooth=True, name="Outer")
    plain, mapped = w.pl.actors["mo:+"], w.pl.actors["mo:+#1"]
    assert (plain.prop.color, plain.prop.opacity, mapped.prop.opacity) == (pv.Color("#00ff00"), 0.9, 0.2)
    assert not plain.mapper.scalar_visibility and mapped.mapper.scalar_visibility and list(w.bars) == ["mo:+#1"]
    assert [l["name"] for l in w.layers("mo")] == ["Isosurface", "Outer"] and o["iso"] == 0.01  # the new layer is the active one
    w.edit("mo", 0, visible=False)  # one hidden, the other stays; and the other way round
    assert not plain.GetVisibility() and not w.pl.actors["mo:-"].GetVisibility() and mapped.GetVisibility()
    w.edit("mo", 0, visible=True)
    w.edit("mo", 1, visible=False)
    assert plain.GetVisibility() and not mapped.GetVisibility() and not w.bars
    st = w.state()["objects"][0]["layers"]
    assert [l["visible"] for l in st] == [True, False] and st[1]["colour_by"] == esp and st[1]["cmap"] == "viridis"
    w.set_layers("mo", st, 1)  # drawn afresh, the hidden layer has no actor until it is shown
    assert "mo:+#1" not in names(w) and "mo:+" in names(w)
    w.edit("mo", 1, visible=True)
    assert "mo:+#1" in names(w) and "mo:+#1" in w.bars
    with pytest.raises(KeyError):
        w.set_active("mo", 7)
    # the cube a layer is coloured by is that layer's: kept while it is used, watched for changes, let go with the layer
    assert w.cached(esp) and not w.stale("mo")
    os.utime(esp, ns=(1, 1))
    assert w.stale("mo")
    w.remove_layer("mo", 1)
    assert not w.stale("mo") and esp not in [k[0] for k in w._grids] and o["maps"] == {} and o["active"] == 0


def test_layer_edits_are_undone_and_redone(w, tmp_path):
    from copy import deepcopy
    w.set_structure(water())
    o, esp = two_layers(w, tmp_path)
    u = w.undo
    assert u.count() == 1 and u.undoText() == "new layer"  # adding the cube itself is not a step
    start = deepcopy(w.layers("mo"))
    w.edit("mo", 0, iso=0.08, opacity=0.3, colours={"+": "#00ff00", "-": None})
    w.edit("mo", 0, pm=False)
    w.edit("mo", 0, pm=False)  # nothing changed: no step
    w.edit("mo", slice=True, axis="x")
    edited = deepcopy(w.layers("mo"))
    assert u.count() == 4 and "mo:-" not in names(w) and "mo:slice" in names(w)
    for _ in range(3):
        u.undo()
    assert w.layers("mo") == start and {"mo:+", "mo:-", "mo:+#1"} <= names(w) and "mo:slice" not in names(w)
    assert w.pl.actors["mo:+"].prop.opacity == w.theme["opacity"] and w.c_iso_box.text() == "0.01" and u.count() == 4
    u.undo()  # the second isosurface goes, with its bar and the cube it was coloured by
    assert len(w.layers("mo")) == 1 and "mo:+#1" not in names(w) and not w.bars and o["maps"] == {} and not u.canUndo()
    for _ in range(4):
        u.redo()
    assert w.layers("mo") == edited and not u.canRedo() and "mo:+#1" in w.bars and "mo:slice" in names(w)
    assert w.pl.actors["mo:+"].prop.color == pv.Color("#00ff00") and w.pl.actors["mo:+"].prop.opacity == 0.3
    w.remove_layer("mo", 1)
    assert u.undoText() == "removed layer" and "mo:+#1" not in names(w)
    u.undo()
    assert w.layers("mo") == edited and "mo:+#1" in w.bars and o["active"] == 1
    w.add_points("cp", [[0, 0, 1.0]], ["nuclear"])  # a field of the object itself
    w.edit("cp", nuclear=True)
    assert "cp:pts" in names(w)
    u.undo()
    assert not w.objs["cp"]["nuclear"] and "cp:pts" not in names(w)


def test_a_drag_is_one_undo_step(w, tmp_path):
    w.set_structure(water())
    o, esp = two_layers(w, tmp_path)
    w.select("mo")
    w.set_active("mo", 0)
    u, iso = w.undo, o["iso"]
    n = u.count()
    w.c_iso.sliderPressed.emit()
    for _ in range(3):
        w.c_iso.setValue(w.c_iso.value() - 30)
    w.c_iso.sliderReleased.emit()
    for v in (60, 50, 40):
        w.c_opacity.setValue(v)
    assert u.count() == n + 2 and o["iso"] < iso and o["opacity"] == 0.4  # one step for each slider
    w.set_active("mo", 1)
    w.c_opacity.setValue(20)  # the same slider on another layer: its own step
    w.edit("mo", 1, visible=False)
    w.edit("mo", 1, visible=True)  # a tick box set twice is two steps
    assert u.count() == n + 5
    for _ in range(3):
        u.undo()
    assert w.layers("mo")[1]["opacity"] is None and o.layer(0)["opacity"] == 0.4
    u.undo()
    assert o.layer(0)["opacity"] is None and o.layer(0)["iso"] < iso
    u.undo()
    assert o.layer(0)["iso"] == iso and u.count() == n + 5 and u.index() == n


def test_two_drags_are_two_undo_steps_and_a_typed_value_is_its_own(w, tmp_path):
    w.set_structure(water())
    o, esp = two_layers(w, tmp_path)
    w.select("mo")
    w.set_active("mo", 0)
    u, isos = w.undo, [o["iso"]]
    n = u.count()
    for _ in range(2):  # the same slider dragged twice
        w.c_iso.sliderPressed.emit()
        for _ in range(2):
            w.c_iso.setValue(w.c_iso.value() - 20)
        w.c_iso.sliderReleased.emit()
        isos.append(o["iso"])
    assert u.count() == n + 2
    u.undo()
    assert o["iso"] == isos[1]  # the value between the drags, not the one before both
    u.redo()
    for v in (60, 50):
        w.c_opacity.setValue(v)
    w.c_opacity.sliderReleased.emit()
    w.c_opacity.setValue(40)
    for text in ("0.05", "0.06"):  # typed one after the other
        w.c_iso_box.setText(text)
        w.c_iso_box.editingFinished.emit()
    assert u.count() == n + 6
    u.undo()
    assert o["iso"] == 0.05 and o["opacity"] == 0.4
    u.undo()
    u.undo()
    assert o["iso"] == isos[2] and o["opacity"] == 0.5
    for f in (1.2, 1.4):  # the molecule's sliders set on release
        w.m_atom.setSliderDown(True)
        w.m_atom.setValue(round(f * 100))
        w.m_atom.setSliderDown(False)
    assert u.count() == n + 3 + 2  # three steps were undone
    u.undo()
    assert w.atom_scale == 1.2


def test_label_choice_from_the_list_is_one_undo_step(w):
    w.set_structure(water())
    u = w.undo
    w.m_labels.setCurrentIndex(1)  # all atoms
    w.m_labels.setCurrentIndex(2)  # all -> heavy: labels stay on, the choice alone changes
    assert u.count() == 2 and (w.labels_on, w.label_mode) == (True, "heavy")
    u.undo()
    assert (w.labels_on, w.label_mode) == (True, "all") and w.m_labels.currentIndex() == 1
    u.undo()
    w.m_labels.setCurrentIndex(3)  # off -> selected: one step for both
    assert u.count() == 1 and (w.labels_on, w.label_mode) == (True, "selected")
    u.undo()
    assert (w.labels_on, w.label_mode) == (False, "all")


def test_undo_keeps_the_chosen_layer_a_new_field_and_a_lost_colouring_cube(w, tmp_path):
    w.set_structure(water())
    o, esp = two_layers(w, tmp_path)
    u, told = w.undo, []
    w.notice.connect(lambda kind, text: told.append(kind))
    w.edit("mo", 1, opacity=0.3)
    w.set_active("mo", 0)
    u.undo()  # an edit of layer 1 undone while layer 0 is chosen
    assert o["active"] == 0 and w.layers("mo")[1]["opacity"] is None
    w.edit("mo", foo=1)  # a field the object had not
    u.undo()
    assert "foo" not in o
    u.redo()
    assert dict.get(o, "foo") == 1
    w.remove_layer("mo", 1)
    os.remove(esp)
    u.undo()  # the layer comes back without the cube it was coloured by: drawn plain, and still to be edited
    assert told == ["error"] and len(w.layers("mo")) == 2 and "mo:+#1" in names(w) and "mo:+#1" not in w.bars
    assert w.layers("mo")[1]["colour_by"] is None and o["maps"] == {}
    w.edit("mo", 1, opacity=0.5)
    assert w.pl.actors["mo:+#1"].prop.opacity == 0.5


def test_molecule_settings_and_the_theme_are_undone_and_the_history_ends_with_its_objects(w, tmp_path):
    from nosgui.scene_style import THEME
    w.set_structure(water())
    u, told = w.undo, []
    w.themeChanged.connect(lambda: told.append(1))
    w.set_style("sticks")
    w.set_labels(True)
    w.set_hydrogens(False)
    w.set_colouring("fragment")
    w.set_label_mode("heavy")
    w.set_element_colour("O", "#00ff00")
    for f in (1.2, 1.4):
        w.set_atom_scale(f)  # a slider: one step
    for f in (1.2, 1.6):
        w.set_bond_scale(f)
    assert u.count() == 8 and u.undoText() == "bond width"
    while u.canUndo():
        u.undo()
    assert (w.style, w.labels_on, w.hydrogens, w.colouring, w.label_mode, w.elem_colours) == ("ball-stick", False, True, "element", "all", {})
    assert (w.atom_scale, w.bond_scale) == (1.0, 1.0) and w.actions()["labels"].isChecked() is False
    while u.canRedo():
        u.redo()
    assert (w.style, w.labels_on, w.hydrogens, w.colouring, w.label_mode) == ("sticks", True, False, "fragment", "heavy")
    assert (w.atom_scale, w.bond_scale) == (1.4, 1.6) and w.elem_colours == {"O": "#00ff00"}
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    n = u.count()
    w.set_theme(lobe_pos="#00ff00", bar={"place": "left"})
    for v in (0.5, 0.4):
        w.set_theme(opacity=v)
    assert u.count() == n + 2 and w.pl.actors["mo:+"].prop.opacity == 0.4
    u.undo()
    u.undo()
    assert w.theme == THEME and w.pl.actors["mo:+"].prop.color == pv.Color(THEME["lobe_pos"]) and len(told) == 5
    u.redo()
    assert w.theme["lobe_pos"] == "#00ff00" and w.theme["bar"]["place"] == "left" and w.theme["opacity"] == THEME["opacity"]
    st = w.state()
    w.edit("mo", iso=0.1)
    w.remove("mo")  # its steps have nothing left to act on
    assert u.count() == 0
    w.set_style("spacefill")
    assert u.count() == 1 and w.restore(st) == [] and u.count() == 0 and w.style == "sticks"
    w.set_style("spacefill")
    w.set_structure(water())
    assert u.count() == 0


def test_single_atoms_take_their_own_look_and_a_click_still_picks_them(w):
    import json
    s = water()
    w.set_structure(s)
    w.pl.render_window.SetSize(600, 450)  # off screen it has no size, and a click no place
    u, r0 = w.undo, w.atom_r.copy()
    for f in (2.0, 3.0):
        w.set_atoms([1], scale=f)  # a slider: one step
    w.set_atoms([1], colour="lime", style="sticks")
    assert np.isclose(w.atom_r[1], 3 * 0.2 * ANGSTROM) and np.allclose(w.atom_r[[0, 2]], r0[[0, 2]]) and u.count() == 2
    assert tuple(w.atom_rgb()[1]) == (0, 255, 0) and tuple(ds(w, "bonds")["rgb"][0]) != (0, 255, 0)
    assert len(set(np.round(ds(w, "bonds")["r"], 6))) == 2  # the stick's half of its bond is wider than the ball's

    def click(p):  # the atom a click on world point p reaches, through the picker as the mouse does
        w.pl.render()
        ren = w.pl.renderer
        ren.SetWorldPoint(*p, 1.0)
        ren.WorldToDisplay()
        hit = w._pick(*map(int, ren.GetDisplayPoint()[:2]), atoms=True)
        return -1 if hit is None else w._atom_at(hit)
    cam = w.pl.camera
    right = np.cross(np.subtract(cam.focal_point, cam.position), cam.up)
    edge = s.xyz[1] + 0.9 * w.atom_r[1] * right / np.linalg.norm(right)
    assert 0.9 * w.atom_r[1] > 1.2 * r0[1] + 0.1  # outside the sphere it had
    assert click(s.xyz[1]) == 1 and click(edge) == 1 and click(s.xyz[2]) == 2
    w.set_atoms([2], style="wireframe")
    assert ds(w, "bondlines").n_cells == 1 and not w.pl.actors["bondlines"].GetPickable() and "bonds" in names(w)
    w.set_atoms([2], hidden=True)
    w.set_atoms([0], label="O1w")
    assert not w.visible_mask()[2] and click(s.xyz[2]) == -1 and "bondlines" not in names(w)
    assert not w.labels_on and "labels-labels" in names(w)  # its label is shown though labels are off
    with pytest.raises(ValueError, match="an atom has no size"):
        w.set_atoms([0], size=2)
    with pytest.raises(ValueError, match="style is one of"):
        w.set_atoms([0], style="ellipsoids")
    over = {1: {"scale": 3.0, "colour": "#00ff00", "style": "sticks"}, 2: {"style": "wireframe", "hidden": True}, 0: {"label": "O1w"}}
    assert w.atom_over == over and u.count() == 5
    st = json.loads(json.dumps(w.state()))
    w.clear_atoms()
    assert w.atom_over == {} and np.allclose(w.atom_r, r0) and "labels-labels" not in names(w)
    u.undo()
    assert w.atom_over == over
    while u.canUndo():
        u.undo()
    assert w.atom_over == {} and w.visible_mask().all()
    assert w.restore(st) == [] and w.atom_over == over and np.isclose(w.atom_r[1], 3 * 0.2 * ANGSTROM)
    w.set_style("ellipsoids")  # no ADPs: balls; the atoms keep their colour, hiding and label, not their style or size
    assert np.isclose(w.atom_r[1], r0[1]) and tuple(w.atom_rgb()[1]) == (0, 255, 0) and not w.visible_mask()[2]
    w.set_style("ball-stick")
    w.set_atoms([1], scale=None, colour=None, style=None)
    w.show_atoms()  # "show all" reaches an atom hidden this way too
    assert w.atom_over == {2: {"style": "wireframe"}, 0: {"label": "O1w"}} and w.visible_mask().all()
    w.set_structure(water())
    assert w.atom_over == {}


def test_a_cube_and_a_surface_are_added_with_the_layers_asked_for(w, tmp_path):
    c = write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0))))
    w.add_cube("mo", c, layers=[{"iso": 0.05}, {"iso": 0.02, "style": "mesh", "opacity": 0.3}], opacity=0.5, pm=False,
               colours={"+": "#00ff00", "-": None})
    assert {"mo:+", "mo:+#1", "mo:-#1"} <= names(w) and "mo:-" not in names(w) and w.undo.count() == 0
    assert [(l["id"], l["iso"], l["opacity"], l["style"], l["pm"]) for l in w.layers("mo")] == [
        (0, 0.05, 0.5, "solid", False), (1, 0.02, 0.3, "mesh", True)]  # what stands on its own is the first layer's
    assert w.pl.actors["mo:+"].prop.color == pv.Color("#00ff00") and w.pl.actors["mo:+#1"].prop.style == "Wireframe"
    w.add_cube("by", c, layers=[{}, {"colour_by": str(c)}])  # a later layer coloured by a cube
    assert w.layers("by")[1]["colour_by"] == str(c) and w.layers("by")[0]["colour_by"] is None and "by:+#1" in w.bars
    w.add_surface("s", tmp_path / "s.obj", mesh=pv.Sphere(), layers=[{}, {"style": "dots"}], opacity=0.4)
    assert {"s:surf", "s:surf#1"} <= names(w) and w.pl.actors["s:surf"].prop.opacity == 0.4
    for bad, said in (({"isovalue": 1}, "a layer has no isovalue"), ({"id": 3}, "a layer has no id"), ({"style": "wire"}, "solid, mesh or dots"),
                      ({"opacity": 2}, "from 0 to 1"), ({"colours": {"x": "red"}}, "a layer's colours are")):
        with pytest.raises(ValueError, match=said):
            w.add_cube("x", c, layers=[bad])
    assert "x" not in w.keys()


def test_a_look_is_saved_read_and_put_on_as_one_undo_step(w, tmp_path):
    from nosgui.scene_style import THEME, load_presets, save_preset
    w.set_structure(water())
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    w.edit("mo", slice=True)
    d = {"theme": {"lobe_pos": "#00ff00", "bar": {"place": "left"}, "of_a_later_version": 1},
         "mol": {"style": "sticks", "labels": True, "atom_scale": 1.3}, "layer": {"opacity": 0.4, "style": "mesh", "iso": 9}, "more": 1}
    looks = tmp_path / "looks"
    assert save_preset(looks, "Green mesh", d) == looks / "Green mesh.json"
    (looks / "broken.json").write_text("{not json")
    (looks / "odd.json").write_text('{"layer": {"style": "wire"}}')
    (looks / "list.json").write_text("[1]")
    known = {"theme": {"lobe_pos": "#00ff00", "bar": {"place": "left"}}, "mol": d["mol"], "layer": {"opacity": 0.4, "style": "mesh"}}
    assert load_presets(looks) == {"Green mesh": known} and load_presets(tmp_path / "none") == {}
    for name, bad in (("a/b", d), ("", d), ("x", {"layer": {"opacity": 7}}), ("x", {"mol": 1})):
        with pytest.raises(ValueError):
            save_preset(looks, name, bad)
    assert sorted(p.name for p in looks.iterdir()) == ["Green mesh.json", "broken.json", "list.json", "odd.json"]
    u, told = w.undo, []
    n = u.count()
    w.themeChanged.connect(lambda: told.append(1))

    def now():
        l = w.layers("mo")[0]
        return (w.theme["lobe_pos"], w.theme["bar"]["place"], w.style, w.labels_on, w.atom_scale, l["opacity"], l["style"],
                w.pl.actors["mo:+"].prop.opacity, w.pl.actors["mo:+"].prop.style)
    before = now()
    w.apply_preset(load_presets(looks)["Green mesh"])
    on = ("#00ff00", "left", "sticks", True, 1.3, 0.4, "mesh", 0.4, "Wireframe")
    assert now() == on and u.count() == n + 1 and w.theme["bar"]["max"] == THEME["bar"]["max"] and told
    assert w.layers("mo")[0]["iso"] != 9 and "mo:slice" in names(w)  # a look sets no isovalue and leaves the slice alone
    u.undo()
    assert now() == before == (THEME["lobe_pos"], "right", "ball-stick", False, 1.0, None, "solid", THEME["opacity"], "Surface")
    u.redo()
    assert now() == on
    w.apply_preset({})  # nothing in it: no step
    assert u.count() == n + 1


def test_a_look_that_cannot_be_put_on_leaves_the_view_as_it_was(w, tmp_path):
    from copy import deepcopy
    w.set_structure(water())
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0)))))
    was, n = deepcopy(w._look_state()), w.undo.count()
    for bad in ({"theme": {"lobe_pos": "notacolour"}}, {"mol": {"style": "blob"}}, {"theme": {"bar": {"place": "nowhere"}}},
                {"theme": {"lobe_pos": "#00ff00"}, "layer": {"opacity": 0.4}, "mol": {"atom_scale": "big"}}):  # fails at the last part
        with pytest.raises((ValueError, TypeError)):
            w.apply_preset(bad)
        assert w._look_state() == was and w.undo.count() == n
    with pytest.raises(ValueError):
        w.set_theme(contour="notacolour")
    w.set_theme()  # the view still draws
    assert w.theme == was["theme"] and w.pl.actors["mo:+"].prop.color == pv.Color("#2f6fe0")


def test_a_look_and_its_undo_draw_again_only_what_they_change(w, tmp_path, monkeypatch):
    w.set_structure(water())
    c = write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * (gauss(centre=(-1.5, 0, 0)) - gauss(centre=(1.5, 0, 0))))
    w.add_cube("mo", c)
    w.add_cube("mo2", c)
    w.add_surface("s", tmp_path / "s.obj", mesh=pv.Sphere())
    calls = []
    for name in ("_draw_structure", "_draw"):
        monkeypatch.setattr(w, name, lambda *a, f=getattr(w, name), name=name: (calls.append(name), f(*a))[1])
    w.apply_preset({"layer": {"opacity": 0.4}})
    assert w.pl.actors["s:surf"].prop.opacity == w.pl.actors["mo:+"].prop.opacity == 0.4  # a surface mesh takes the look too
    calls.clear()
    w.undo.undo()
    assert calls.count("_draw_structure") == 0 and calls.count("_draw") <= 3 and w.pl.actors["s:surf"].prop.opacity == 0.75
    w.apply_preset({"mol": {"style": "sticks", "atom_scale": 1.3, "labels": True}})
    w.undo.undo()
    assert calls.count("_draw_structure") == 2 and calls.count("_draw") <= 3  # the molecule once each way, no cube
    assert (w.style, w.atom_scale, w.labels_on) == ("ball-stick", 1.0, False)
    w.undo.redo()
    assert (w.style, w.atom_scale, w.labels_on) == ("sticks", 1.3, True)


def test_single_atoms_and_layers_refuse_what_cannot_be_drawn(w, tmp_path):
    w.set_structure(water())
    for kw, said in (({"scale": "big"}, "a number above 0"), ({"scale": -1}, "a number above 0"), ({"scale": True}, "a number above 0")):
        with pytest.raises(ValueError, match=said):
            w.set_atoms([1], **kw)
    with pytest.raises(ValueError, match="no atom -1"):
        w.set_atoms([0, -1], colour="red")
    assert w.atom_over == {} and w.undo.count() == 0
    w._draw_structure()
    w.set_atoms([2], hidden=True)
    w.show_atoms([2])
    assert w.atom_over == {}  # no empty entry stays (and is saved)
    st = w.state()
    st["atoms"] = {"-1": {"colour": "#ff0000"}, "1": {"colour": "#ff0000"}}
    assert w.restore(st) == [] and w.atom_over == {1: {"colour": "#ff0000"}}
    c = write_grid_cube(tmp_path / "s_rho.cube", gauss())
    w.add_cube("r", c, layers=[{}, {"iso": 0.05, "colour_by": str(c)}, {"colour_by": str(c)}])
    assert [l["iso"] for l in w.layers("r")] == [0.05, 0.05, MAPPED_ISO]  # an isovalue asked for stays; the customary one otherwise
    w.add_cube("r2", c, colour_by=str(c), iso=0.05)
    assert w.layers("r2")[0]["iso"] == 0.05
    for bad, said in (({"iso": "x"}, "iso is a number"), ({"pm": "yes"}, "pm is true or false"), ({"clim": 3}, r"clim is \[low, high\]")):
        with pytest.raises(ValueError, match=said):
            w.add_cube("x", c, layers=[bad])
    with pytest.raises(ValueError, match="coloured by its own values"):
        w.add_surface("x", tmp_path / "s.obj", mesh=pv.Sphere(), layers=[{}, {"colour_by": str(c)}])
    assert "x" not in w.keys()


def test_a_redraw_of_many_objects_lists_the_actors_once_each_and_contours_nothing(w, tmp_path, monkeypatch):
    from pyvista.plotting.prop_collection import _PropCollection
    f = write_grid_cube(tmp_path / "a_mo_1.cube", gauss() - gauss(centre=(2, 0, 0)))
    for i in range(6):
        w.add_cube(f"c{i}", f)
    w.set_theme(render={"outline": True})
    before = {n: a.mapper.dataset.n_points for n, a in w.pl.actors.items() if n.startswith("c")}
    assert len(before) == 24  # two lobes and their outlines each
    listed, contoured, keys, contour = [], [], _PropCollection.keys, viewer.contoured
    monkeypatch.setattr(_PropCollection, "keys", lambda self: listed.append(1) or keys(self))
    monkeypatch.setattr(viewer, "contoured", lambda *a: contoured.append(1) or contour(*a))
    w._redraw_all()
    w.set_theme(lobe_pos="#00aa00")
    monkeypatch.undo()
    assert not contoured  # the surfaces are those of before: a new colour, look or picture size contours nothing
    assert len(listed) <= 2 * (6 + 25)  # per redraw once per object and some for the molecule: not three times per actor
    assert {n: a.mapper.dataset.n_points for n, a in w.pl.actors.items() if n.startswith("c")} == before
    w.edit("c0", iso=0.2)
    assert ds(w, "c0:+").n_points != before["c0:+"] and ds(w, "c1:+").n_points == before["c1:+"]  # a new isovalue is contoured


def test_undo_of_a_colour_or_opacity_keeps_the_actors_and_of_an_isovalue_redraws_that_layer(w, tmp_path, monkeypatch):
    w.add_cube("mo", write_grid_cube(tmp_path / "u_mo_1.cube", gauss() - gauss(centre=(2, 0, 0))))
    second = w.add_layer("mo", "iso", iso=0.3)
    w.undo.clear()
    a, b = w.pl.actors["mo:+"], w.pl.actors[f"mo:+#{second}"]
    w.edit("mo", 0, colours={"+": "#ff0000", "-": None})
    w.settle()
    w.edit("mo", 0, opacity=0.4)
    drawn, draw = [], w._draw
    monkeypatch.setattr(w, "_draw", lambda k: drawn.append(k) or draw(k))
    w.undo.undo()
    w.undo.undo()
    assert w.pl.actors["mo:+"] is a and not drawn  # set on the actors, as the edits were: the object is not drawn again
    assert a.prop.color == pv.Color(w.theme["lobe_pos"]) and a.prop.opacity == w.theme["opacity"]
    w.undo.redo()
    assert w.pl.actors["mo:+"] is a and a.prop.color == pv.Color("#ff0000")
    w.edit("mo", 0, iso=0.1)
    n = ds(w, "mo:+").n_points
    w.undo.undo()
    assert not drawn and w.pl.actors[f"mo:+#{second}"] is b and ds(w, "mo:+").n_points != n  # that layer alone
    w.remove_layer("mo", second)
    del drawn[:]
    w.undo.undo()  # a layer back: the object as a whole
    assert drawn == ["mo"] and f"mo:+#{second}" in names(w)


def test_face_values_are_drawn_from_the_corners_and_kept_per_face(w, tmp_path):
    m = pv.Plane(i_resolution=6, j_resolution=6).triangulate()
    m.save(tmp_path / "p.obj")
    v = np.where(np.arange(m.n_cells) % 2, 0.01, -0.01)  # the sign changes from each triangle to the next
    w.set_structure(water())
    w.add_surface("p", tmp_path / "p.obj", values=v, title="sign(λ₂)ρ (e/bohr³)")
    d = ds(w, "p:surf")
    assert d.active_scalars_info.association == pv.FieldAssociation.POINT and d.active_scalars_name == "values"
    assert np.median(np.abs(d.point_data["values"])) < 0.005  # blended at the corners: no checkerboard of flat triangles
    assert w.state()["objects"][0]["values"] == v.tolist()  # a saved scene keeps what the file gave


def test_electrons_of_an_arrangement(w):
    w.set_structure(water())
    el = [{"spin": s, "xyz": p} for s, p in ((1, [0, 0, 0]), (1, [2, 0, 0]), (-1, [0.05, 0, 0]), (-1, [0, 2, 0]), (-1, [0.1, 0, 0]))]
    w.add_electrons("e", el, [(0, 2), (1, 3), (0, 3)], "Arrangement 1: 60 %", spot=0.2)
    o = w.objs["e"]
    # the alpha electron takes the nearer of two beta ones; a pair on one spot needs no line
    assert o["kinds"] == ["both", "alpha", "beta", "beta"] and o["pairs"].tolist() == [[0, 2], [1, 2]]
    assert np.allclose(o["xyz"][0], [0.025, 0, 0]) and {"e:electrons", "e:pairs", "e:legend"} <= names(w)
    thin = w.atom_r.max()
    assert not w.state()["objects"]  # they belong to the table that drew them
    w.set_visible("e", False)
    assert "e:electrons" not in names(w) and w.atom_r.max() > thin  # the molecule is back in its own style
    w.set_visible("e", True)
    w.remove("e")
    assert not {"e:electrons", "e:pairs", "e:legend"} & names(w) and w.atom_r.max() > thin
    w.add_electrons("e", el[:2], [], "", spot=0.2)
    assert w.objs["e"]["kinds"] == ["alpha", "alpha"] and "e:pairs" not in names(w)


def test_bond_paths_are_drawn_from_atom_to_atom(w, tmp_path):
    """data/json/epoxide_paths.topology.json: -topology epoxide.gbw of the NoSpherA2 that writes the traced curves."""
    import json
    from pathlib import Path
    from nosgui.results import read_topology_json
    from nosgui.viewer import cp_card
    from nosgui.views import CriticalPointsView
    f = Path(__file__).parent / "data/json/epoxide_paths.topology.json"
    cps, atoms = read_topology_json(f), json.loads(f.read_text())["atoms"]
    xyz = np.array([a["position"] for a in atoms])
    bonds = [c for c in cps if c["kind"] == "bond"]
    assert len(bonds) == 7
    for c in bonds:
        p = np.array(c["bond_path"]["points"])
        assert np.allclose(p[[0, -1]], xyz[c["atoms"]]) and np.linalg.norm(p - c["xyz"], axis=1).min() < 1e-9
        assert np.linalg.norm(np.diff(p, axis=0), axis=1).sum() == pytest.approx(c["bond_path"]["length"], abs=1e-2)
    w.set_structure(Structure(np.array([a["Z"] for a in atoms]), xyz))
    solid = w.pl.actors["bonds"].prop.opacity
    add = lambda cps: w.add_points("cp", [c["xyz"] for c in cps], [c["kind"] for c in cps], cps=cps)
    add(cps)
    seen = lambda: w.pl.actors["bonds"].prop.opacity < solid
    assert "cp:paths" in names(w) and seen() and w.c_paths.isEnabled() and w.c_paths.isChecked()
    assert w.pl.actors["cp:paths"].prop.color == pv.Color("black")
    ends = ds(w, "cp:paths").points
    assert all(np.linalg.norm(ends - x, axis=1).min() < 0.1 for x in xyz)
    w.pick_point("cp", cps.index(bonds[0]))
    text = w.pl.actors["cp:card"].GetText(3)
    assert "|" not in text and "∣V∣/G 2.3691" in text  # a plain | would split the card into columns
    w.pick_point()
    w.set_background("dark")
    assert sum(w.pl.actors["cp:paths"].prop.color.int_rgb) > 384
    w.set_background("light")
    w.c_paths.setChecked(False)
    assert "cp:paths" not in names(w) and not seen() and "cp:pts" in names(w)
    state = json.loads(json.dumps(w.state()))
    w.c_paths.setChecked(True)
    assert "cp:paths" in names(w) and seen()
    w.restore(state)
    assert not w.objs["cp"]["paths"] and "cp:paths" not in names(w)
    w.remove("cp")
    assert not seen()
    old = [{**c, "bond_path": {k: v for k, v in c["bond_path"].items() if k != "points"}} if "bond_path" in c else c for c in cps]
    add(old)  # a file of an earlier NoSpherA2: the points alone, solid sticks
    assert "cp:paths" not in names(w) and not seen() and not w.c_paths.isEnabled() and not w.c_paths.isChecked()
    # an atom with a core potential keeps its name, a non-nuclear attractor has none
    raw = json.loads(f.read_text())
    a, b = [c for c in raw["critical_points"] if "path" in c][:2]
    a["path"]["gaps"], b["path"]["atoms"] = [0.7716, 0.0], [None, "C5"]
    b["path"]["gaps"] = [1.2, 0.0]
    (tmp_path / "x.topology.json").write_text(json.dumps(raw))
    x = [c for c in read_topology_json(tmp_path / "x.topology.json") if c["kind"] == "bond"]
    assert "The path ends 0.408 Å from #1: no density maximum" in cp_card(x[0]) and "Bonded atoms #1–#2" in cp_card(x[0])
    assert x[1]["atoms"] == [4] and "ends at a non-nuclear attractor" in cp_card(x[1]) and "The path ends" not in cp_card(x[1])
    assert "The path ends" not in cp_card(bonds[0])
    add(x)
    assert "cp:paths" in names(w) and "C5" in [r["atoms_t"] for r in CriticalPointsView(x, {4: "C5"}).table.visible_rows()]


# ---- fix-view: Olex2 maps, rewritten surfaces --------------------------------------------------------------------
def test_an_olex2_map_is_in_its_own_unit_and_starts_at_three_sigma(w, tmp_path):
    from nosgui.workflow import EXAMPLES
    w.add_cube("suc", EXAMPLES / "sucrose_residual/sucrose_diff.cube")
    o, sigma = w.objs["suc"], 3 * w.objs["suc"]["grid"]["values"].std()
    assert (o["preset"], o["title"]) == ("fourier", "Δρ (e/Å³)") and o["iso"] == pytest.approx(sigma) and 0.09 < sigma < 0.11
    assert {"suc:+", "suc:-"} <= names(w) and default_iso(o, w.layers("suc")[0]) == o["iso"]
    w.set_theme(bar={"density": "A"})
    w.edit("suc", slice=True)
    lo, hi = w.bars["suc:slice"].GetLookupTable().GetRange()
    assert w.bars["suc:slice"].GetTitle() == "Δρ (e/Å³)" and hi == pytest.approx(o["slim0"][1])  # nothing to convert
    p = write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss())
    w.add_cube("rho", p, colour_by=EXAMPLES / "sucrose_residual/sucrose_diff.cube")
    assert w.bars["rho:+"].GetTitle() == "Δρ (e/Å³)"
    w.add_cube("nos", write_grid_cube(tmp_path / "m_diff.cube", 0.3 * gauss()))  # NoSpherA2's own: atomic units
    assert (w.objs["nos"]["preset"], w.objs["nos"]["iso"], w.objs["nos"]["title"]) == ("def", 0.0074, "Δρ (e/bohr³)")


def test_a_rewritten_surface_or_its_values_are_stale(w, tmp_path):
    obj, dat = tmp_path / "t.obj", tmp_path / "t.dat"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    dat.write_text("1")
    w.add_surface("t", obj, values=[0.5], title="ESP")
    assert not w.stale("t")
    dat.write_text("1 2")
    assert w.stale("t")
    w.add_surface("t", obj, values=[0.5], title="ESP")
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 2 0\nv 1 1 1\nf 1 2 3\nf 1 2 4\n")
    assert w.stale("t")
    w.add_surface("t", obj)
    (tmp_path / "Hirshfeld_surface.dat").write_text("1")  # another surface's values
    assert not w.stale("t")
    obj.unlink()  # gone meanwhile: what is drawn stays
    assert not w.stale("t")


def test_hiding_and_showing_atoms_is_one_undo_step_each_and_leaves_nothing_unseen_selected(w):
    said = []
    w.notice.connect(lambda kind, text: said.append(text))
    w.set_structure(two_waters())
    w.show_only()  # nothing selected
    assert w.visible_mask().all() and len(said) == 1 and "Select" in said[0] and not w.undo.count()
    w.select_atoms([0, 1])
    w.set_atoms([0, 1], scale=1.5)
    w.hide_atoms()
    assert w.selected_atoms() == [] and w.undo.count() == 2
    w.undo.undo()
    assert w.visible_mask().all() and w.atom_over[0] == {"scale": 1.5}
    w.undo.redo()
    w.interact.hide_atoms([2])  # the other way of hiding
    w.show_atoms()
    assert w.visible_mask().all()
    w.undo.undo()
    assert list(np.flatnonzero(~w.visible_mask())) == [0, 1, 2]
    w.undo.redo()
    assert w.visible_mask().all()
    w.select_atoms([3, 4])
    w.show_only()
    assert list(np.flatnonzero(w.visible_mask())) == [3, 4] == w.selected_atoms()
    w.undo.undo()
    assert w.visible_mask().all()


def test_fit_to_selection_leaves_room_and_zoom_keeps_the_lens(w):
    w.set_structure(water())
    w.set_style("spacefill")
    w.select_atoms([0])
    w.fit_selection()
    c = w.pl.camera
    assert c.GetDistance() > 2 * w.atom_r[0]
    d, angle = c.GetDistance(), c.GetViewAngle()
    for f in [1 / 1.15] * 22 + [1.15] * 22:
        w.zoom(f)
    assert c.GetViewAngle() == angle and np.isclose(c.GetDistance(), d)
    w.zoom(2.0)
    assert np.isclose(c.GetDistance(), d / 2)
    w.set_parallel(True)
    s = c.GetParallelScale()
    w.zoom(2.0)
    assert np.isclose(c.GetParallelScale(), s / 2) and np.isclose(c.GetDistance(), d / 2)


def test_atom_size_works_or_is_greyed_out(w):
    w.set_structure(water())
    w.select_atoms([0])
    for style, on in (("ball-stick", True), ("sticks", False), ("spacefill", True), ("wireframe", False)):
        w.set_style(style)
        r = w.atom_r.copy()
        w.set_atom_scale(2.0)
        assert w.m_atom.isEnabled() is on and np.allclose(w.atom_r, 2 * r if on else r), style
        assert bool(w.m_atom.toolTip()) is not on and w.interact.c_size.isEnabled()
        w.set_atom_scale(1.0)
    w.set_atoms([1], style="ball-stick")  # one ball among the lines
    assert w.m_atom.isEnabled()
    w.set_style("ellipsoids")  # no ADPs: balls, but no look of a single atom
    assert w.m_atom.isEnabled() and not w.interact.c_size.isEnabled() and not w.interact.c_style.isEnabled()
    w.set_style("ball-stick")
    w.add_points("cp", np.zeros((1, 3)), ["bond"])
    assert not w.m_atom.isEnabled() and not w.interact.c_size.isEnabled()
    w.remove("cp")
    assert w.m_atom.isEnabled() and w.interact.c_size.isEnabled()


def test_a_drag_of_the_slice_plane_is_one_undo_step(w, tmp_path, monkeypatch):
    w.add_cube("mo", write_grid_cube(tmp_path / "s_MO_3.cube", 0.2 * gauss()))
    w.edit("mo", slice=True, axis="free")
    held = {}
    monkeypatch.setattr(w, "_light_drag", lambda widget, dropped=None: held.update(drop=dropped))
    monkeypatch.setattr(w.pl, "iren", object(), raising=False)
    plane = type("Plane", (), {"Off": lambda _: None, "GetPlaneProperty": lambda _: pv.Property(), "GetSelectedPlaneProperty": lambda _: pv.Property()})

    def widget(*a, **k):
        w.pl.widgets.plane_widgets.append(p := plane())
        return p
    monkeypatch.setattr(w.pl, "add_plane_widget", widget)
    w.edit("mo", axis="z", slice=True)
    n, at, count = w.objs["mo"]["normal"], w.objs["mo"]["origin"], w.undo.count()
    w.edit("mo", contours=False)
    for z in (0.4, 0.8, 1.2):
        w._drag("mo", (0, 0, 1), (0, 0, z))
    held["drop"]()
    assert w.undo.count() == count + 2 and w.objs["mo"]["origin"] == (0, 0, 1.2)
    w.undo.undo()
    assert (w.objs["mo"]["normal"], w.objs["mo"]["origin"], w.objs["mo"]["contours"]) == (n, at, False)
    w.undo.redo()
    assert w.objs["mo"]["origin"] == (0, 0, 1.2) and np.allclose(ds(w, "mo:slice").points[:, 2], 1.2)
    held["drop"]()  # a click on the handle: nothing moved
    assert w.undo.count() == count + 2


def test_the_menus_dark_background_takes_the_place_of_the_looks(w):
    w.apply_look("Publication")
    w.dark_background(True)
    assert w._bg() == w.theme["background"]["dark"] and w.theme["render"]["outline"]  # the rest of the look stays
    w.undo.undo()
    assert w.theme["look"] == "Publication" and w._bg() == looks.LOOKS["Publication"]["theme"]["render"]["background"]


def test_export_3d_scene_says_what_became_of_it(w, tmp_path, monkeypatch):
    said, path = [], None
    w.notice.connect(lambda *a: said.append(a))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a: (str(path or ""), "glTF (*.gltf)"))
    w.set_structure(water())
    assert w._ask_export() is None and not said
    path = tmp_path / "scene"  # no suffix: the chosen type's
    assert w._ask_export() == "Saved scene.gltf." and said == [("info", "Saved scene.gltf.")]
    assert (tmp_path / "scene.gltf").stat().st_size > 2000
    for path in (tmp_path / "none/s.obj", tmp_path / "none/s.gltf"):
        assert "not saved" in w._ask_export() and said[-1][0] == "error"
    with pytest.raises(ValueError):  # it was glTF text under another name
        w.export_scene(tmp_path / "s.glb")


def test_atoms_are_see_through_under_arrows(w):
    w.set_structure(water())
    solid = lambda: w.pl.actors["atoms"].prop.opacity
    was = solid()
    w.add_vectors("dip", None, np.eye(3), "Dipoles")
    assert solid() < was  # an arrow starts inside its atom
    w.set_visible("dip", False)
    assert solid() == was
    w.set_visible("dip", True)
    w.remove("dip")
    assert solid() == was


def test_the_largest_atom_value_is_on_the_scale(w):
    w.set_structure(water())
    w.colour_atoms(np.array([-0.8, 0.1, 0.1]), "q")
    lo, hi = w.pl.actors["atoms"].mapper.scalar_range
    assert lo <= -0.8 and hi == -lo


def test_the_panel_names_a_colouring_by_value_and_can_end_it(w):
    w.set_structure(water())
    dropped = []
    w.valuesDropped.connect(lambda: dropped.append(1))
    w.colour_atoms(np.array([-0.8, 0.4, 0.4]), "q")
    assert w.m_colour.currentText() == "By value"
    w.m_colour.setCurrentIndex(0)
    assert w.atom_values is None and dropped == [1] and w.colouring == "element" and w.m_colour.count() == 4
    w.m_colour.setCurrentIndex(1)
    assert dropped == [1] and w.colouring == "fragment"


def test_plane_controls_need_the_plane(w, tmp_path):
    w.add_cube("rho", write_cube(tmp_path / "r.cube", np.ones((4, 4, 4)) * 0.01))
    w.select("rho")
    ws = (w.c_axis, w.c_handle, w.c_contours, w.c_interval, w.c_log)
    assert not any(x.isEnabled() for x in ws)
    w.c_slice.setChecked(True)
    assert all(x.isEnabled() for x in ws)


def test_axes_measurements_clip_and_background_are_undone(w):
    w.set_structure(water())
    bg = w.bg
    for do, get in ((lambda: w.set_axes(not w.axes_on), lambda: w.axes_on), (lambda: w.set_scale_bar(not w.scale_bar_on), lambda: w.scale_bar_on),
                    (lambda: w.add_measurement([0, 1]), lambda: [m["atoms"] for m in w.meas]), (lambda: w.set_clip(True), lambda: bool(w.clip)),
                    (lambda: w.dark_background(bg != "dark"), lambda: w.bg)):
        old, n = get(), w.undo.count()
        do()
        new = get()
        assert new != old and w.undo.count() == n + 1
        w.undo.undo()
        assert get() == old
        w.undo.redo()
        assert get() == new
    w.remove_measurement(0)
    w.undo.undo()
    assert [m["atoms"] for m in w.meas] == [[0, 1]] and "clip" not in w.undo.undoText()


def test_two_atoms_on_one_site_alone_are_drawn(w):
    w.set_structure(Structure(np.array([26, 27]), np.full((2, 3), 3.0)))  # a CIF with Fe1 and Co1 on one site
    assert "atoms" in names(w) and "bonds" not in names(w)


def test_the_probe_text_goes_with_its_tool(w):
    w.set_structure(water())
    w.set_mode("probe")
    w.pl.add_text("rho 0.1", name="probe")
    w.set_mode("select")
    assert "probe" not in names(w)


def test_actions_that_have_nothing_to_act_on_are_grey(w):
    a = w.actions()
    assert not any(a[k].isEnabled() for k in ("view_a", "view_c*", "select_all", "crystal_hbonds"))
    w.set_structure(water())
    assert a["select_all"].isEnabled() and not a["view_a"].isEnabled()


def test_an_old_opengl_gives_a_message_and_no_vtk(w, monkeypatch):
    """VTK ends the process on OpenGL below 3.2 (Qt's software driver on a Windows without graphics)."""
    import types
    from nosgui import viewer
    monkeypatch.setattr(looks, "_software", None)
    monkeypatch.setattr(w.pl, "context", lambda: types.SimpleNamespace(format=lambda: types.SimpleNamespace(version=lambda: (3, 0))))
    monkeypatch.setattr(viewer.QtInteractor, "initializeGL", lambda self: pytest.fail("VTK was started"))
    w.pl.initializeGL()
    QtWidgets.QApplication.processEvents()
    text = w.findChild(QtWidgets.QLabel, "noOpenGL")
    assert "only OpenGL 3.0" in text.text() and w.pl.isHidden() and looks.software_gl(w.pl.ren_win)
    w.reset_view()
    w.pl.render()  # nothing to draw on: no crash
