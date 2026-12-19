import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
import pyvista as pv
from PySide6 import QtWidgets
from test_worker import DLL, REPO, run_worker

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
    m = w.pl.actors["rho:+"].mapper.dataset
    v = m["mapped"]
    assert np.isfinite(v).mean() > 0.95
    assert esp.min() - 1e-9 <= np.nanmin(v) and np.nanmax(v) <= esp.max() + 1e-9
    lo, hi = w.pl.actors["rho:+"].mapper.scalar_range
    assert lo == -hi and hi > 0 and "rho:+" in w.bars and w.bars["rho:+"].GetTitle() == "esp"
    w._edit("rho", colour_by=None)
    assert "rho:+" not in w.bars


@needs_dll
def test_obj_surface_values_and_missing_mtl(w, ep, tmp_path):
    w.set_structure(water())
    w.add_surface("esp", ep / "epoxide_rho_esp.obj")
    m = w.pl.actors["esp:surf"].mapper.dataset
    assert m.n_cells > 100 and "rgb" in m.point_data and m.point_data["rgb"].std() > 0
    shutil.copy(ep / "epoxide_rho_esp.obj", tmp_path / "bare.obj")  # no .mtl next to it
    w.add_surface("bare", tmp_path / "bare.obj", values=np.linspace(-1, 2, 10000), title="d_norm")
    assert "bare:surf" in w.bars and w.bars["bare:surf"].GetTitle() == "d_norm"
    w.add_surface("bare2", tmp_path / "bare.obj")
    assert w.pl.actors["bare2:surf"].mapper.dataset.point_data["rgb"].std() > 0  # colours from material names


def test_points_and_legend(w):
    w.add_points("cp", [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], ["nuclear", "bond", "ring", "cage"], labels=list("abcd"))
    assert {"cp:pts", "cp:lab-labels"} <= names(w) and w.pl.legend is not None
    w.remove("cp")
    assert not w.keys() and w.pl.legend is None and w.sel == ""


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
    assert o["colour_by"] == str(ep / "epoxide_esp.cube") and "mapped" in w.pl.actors["mo:+"].mapper.dataset.array_names
    c.c_cb.setCurrentIndex(0)
    assert o["colour_by"] is None
    c.c_slice.setChecked(True)
    assert o["slice"] and {"mo:slice", "mo:lines"} <= names(w) and "mo:slice" in w.bars
    c.c_axis.setCurrentText("x")
    assert o["normal"] == (1.0, 0.0, 0.0)
    c.c_contours.setChecked(False)
    assert not o["contours"] and "mo:lines" not in names(w) and "mo:slice" in names(w)
    before = w.pl.actors["mo:slice"].mapper.dataset.bounds
    w._drag("mo", (1, 0, 0), (o["origin"][0] + 1.0, *o["origin"][1:]))  # what the plane widget calls while dragging
    assert w.pl.actors["mo:slice"].mapper.dataset.bounds[0] > before[0]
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
    assert w.pl.actors["atoms"].mapper.dataset.n_points > 5000
    w.set_labels(True)
    w.set_style("sticks")
