"""Export of the 3D view: sizes, file formats, the session inside a picture, batches, animations, the clipboard."""
import json, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PIL import Image
from PySide6 import QtCore, QtWidgets
from test_viewer import water, write_cube

from nosgui import scene_export as X
from nosgui.viewer import SceneView

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def w():
    v = SceneView()
    v.resize(600, 450)
    v.set_structure(water())
    yield v
    v.close()


def same(a, b):  # two camera states, but for rounding
    return all(np.allclose(a[k], b[k]) for k in a)


def arr(im):
    return np.asarray(im).astype(int)


def test_sizes_of_the_presets():
    assert X.pixels(8.3, "cm", 300, "As view", (600, 450)) == (980, 735)  # RSC single column
    assert X.pixels(7.0, "in", 600, "1:1") == (4200, 4200) and X.pixels(1920, "px", 96, "16:9") == (1920, 1080)
    assert X.pixels(17.1, "cm", 300, "3:2")[0] == round(17.1 / 2.54 * 300)


def test_exact_pixel_size_of_a_preset_whatever_the_window(w, tmp_path):
    dlg = w._ask_save_image()
    assert dlg is w._ask_save_image() and not dlg.isModal()  # one window, and the view stays usable
    dlg.preset.setCurrentText("RSC single column (8.3 cm)")
    dlg.dpi.setCurrentText("150")
    assert dlg.preset.currentText() == "Custom"
    dlg.aspect.setCurrentText("4:3")
    o = dlg.options()
    assert o["size"] == (490, 368) and o["dpi"] == 150 and "490 x 368 px" in dlg.size.text()
    out = dlg.save(str(tmp_path / "v.png"))
    with Image.open(out) as im:
        assert im.size == (490, 368) and round(im.info["dpi"][0]) == 150 and im.mode == "RGB"
    assert "v.png" in dlg.note.text() and w._px == 1 and w._frame is None
    dlg.unit.setCurrentText("px")  # the same picture, said in pixels
    assert dlg.width_.value() == 490 and dlg.options()["size"] == (490, 368)
    dlg.ss.setCurrentIndex(1)
    assert np.asarray(X.render(w, **dlg.options())).shape == (368, 490, 3)  # drawn twice as large, scaled down
    dlg._preview()
    assert 0 < dlg.preview.pixmap().width() <= 480
    for c in dlg.findChildren(QtWidgets.QWidget):  # every control has a name for a screen reader
        if isinstance(c, (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox, QtWidgets.QAbstractButton)):
            assert c.accessibleName() or isinstance(c.parent(), (QtWidgets.QComboBox, QtWidgets.QDialogButtonBox)), c
    dlg.close()


def test_fonts_and_lines_grow_with_the_picture_and_the_cap_is_said(w):
    w.set_labels(True)
    with X.stage(w, size=(900, 675)) as shot:
        assert w._px == 1.5 and shot().size == (900, 675)
    assert w._px == 1
    with pytest.raises(ValueError, match="8192"):
        X.render(w, size=(5000, 3000), ss=2)
    assert w._px == 1 and w.bg == "light"


def test_formats_keep_the_dpi(w, tmp_path):
    im = X.render(w, size=(240, 180))
    for ext, kind in ((".png", "PNG"), (".tif", "TIFF"), (".jpg", "JPEG"), (".webp", "WEBP")):
        X.write(im, tmp_path / f"a{ext}", 300)
        with Image.open(tmp_path / f"a{ext}") as r:
            dpi = r.info["dpi"][0] if ext != ".webp" else float(r.getexif()[282])
            assert r.format == kind and r.size == (240, 180) and round(dpi) == 300, ext
            if ext == ".tif":
                assert r.info["compression"] == "tiff_lzw"
    X.write(im, tmp_path / "a.pdf", 300)
    pdf = (tmp_path / "a.pdf").read_bytes()
    assert pdf[:4] == b"%PDF" and b"57.6" in pdf  # 240 px at 300 DPI: 57.6 points wide
    with pytest.raises(ValueError, match="saved as"):
        X.write(im, tmp_path / "a.svg")


def test_transparent_corners_and_jpeg_refuses_them(w, tmp_path):
    im = X.render(w, size=(240, 180), background="transparent")
    a = arr(im)
    assert a.shape == (180, 240, 4) and a[0, 0, 3] == 0 and a[-1, -1, 3] == 0 and a[..., 3].max() == 255
    with pytest.raises(ValueError, match="JPEG"):
        X.write(im, tmp_path / "a.jpg")
    assert not (tmp_path / "a.jpg").exists()
    w.set_background("dark")
    white = arr(X.render(w, size=(240, 180), background="white"))
    assert (white[0, 0] == 255).all() and w.bg == "dark"


def test_session_embedded_and_restored(w, tmp_path):
    w.add_cube("rho", write_cube(tmp_path / "rho.cube", np.linspace(0, 1, 512).reshape(8, 8, 8)))
    w.rotate(25)
    for ext in (".png", ".tif"):
        st = json.loads(json.dumps(w.state()))
        X.save(w, tmp_path / f"s{ext}", size=(200, 150), embed=True)
        assert X.read_session(tmp_path / f"s{ext}") == st, ext
    v = SceneView()
    v.resize(600, 450)
    v.set_structure(water())
    assert v.restore(X.read_session(tmp_path / "s.png")) == []
    st2 = v.state()
    assert st2["objects"] == st["objects"] and np.allclose(st2["camera"]["position"], st["camera"]["position"])
    v.close()
    X.save(w, tmp_path / "plain.png", size=(200, 150))
    with pytest.raises(ValueError, match="no session"):
        X.read_session(tmp_path / "plain.png")


def test_crop_to_content_keeps_the_width_and_the_margin(w):
    im = X.render(w, size=(400, 300), background="transparent", crop=30)
    box = im.getchannel("A").getbbox()
    assert im.width == 400
    assert np.abs(np.subtract(box, (30, 30, 370, im.height - 30))).max() <= 3, box
    assert X.render(w, size=(400, 300), crop=30).size == im.size  # on the background shown: the same frame
    w.pl.camera.zoom(0.2)  # small in the view: the size it would take to fill the width is not asked of the graphics card
    with pytest.raises(ValueError, match="zoom in") as e:
        X.render(w, size=(4000, 3000), crop=0)
    assert "8192" not in str(e.value)
    w.set_structure(None)
    with pytest.raises(ValueError, match="nothing"):
        X.render(w, size=(400, 300), crop=10)


def test_what_is_included(w):
    w.set_labels(True)
    full = arr(X.render(w, size=(300, 225)))
    bare = arr(X.render(w, size=(300, 225), labels=False))
    assert (full != bare).any() and (arr(X.render(w, size=(300, 225))) == full).all()  # and the labels are back


def test_batch_names(w, tmp_path):
    w.save_view("top")
    w.rotate(90)
    w.save_view("side on")
    cam = w.camera_state()
    out = X.batch(w, tmp_path / "fig.png", "views", size=(200, 150))
    assert [p.name for p in out] == ["fig_top.png", "fig_side-on.png"] and all(p.exists() for p in out)
    assert (arr(Image.open(out[0])) != arr(Image.open(out[1]))).any() and same(w.camera_state(), cam)
    for k in ("a", "b"):
        w.add_cube(k, write_cube(tmp_path / f"{k}.cube", np.linspace(0, 1, 512).reshape(8, 8, 8)))
    out = X.batch(w, tmp_path / "fig.tif", "objects", size=(200, 150))
    assert [p.name for p in out] == ["fig_a.tif", "fig_b.tif"] and all(o["visible"] for o in w.objs.values())
    assert not w.undo.count()  # none of it is an undo step


def test_animation_frames(w, tmp_path, monkeypatch):
    diff = lambda a, b: np.abs(arr(a) - arr(b)).mean()
    cam = w.camera_state()
    fs = list(X.frames(w, "turntable", 8, (160, 120)))
    assert len(fs) == 8 and fs[0].size == (160, 120)
    assert diff(fs[0], fs[4]) > diff(fs[0], fs[7]) > 0  # half a turn away; the last is one step before the first
    assert same(w.camera_state(), cam)
    rock = list(X.frames(w, "rock", 8, (160, 120)))
    assert diff(rock[0], rock[2]) > 0 and diff(rock[0], rock[4]) < 1e-9  # back through the middle
    xyz = w.structure.xyz.copy()
    mode = [[0, 0, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]]
    vib = list(X.frames(w, "vibration", 8, (160, 120), mode=mode))
    assert len(vib) == 8 and diff(vib[0], vib[2]) > 0 and diff(vib[2], vib[6]) > 0
    assert (w.structure.xyz == xyz).all() and same(w.camera_state(), cam)
    with pytest.raises(ValueError, match="another structure"):
        list(X.frames(w, "vibration", 4, (160, 120), mode=np.zeros((5, 3))))
    for name in ("a.gif", "a.apng", "a.webp"):
        X.write_animation(fs, tmp_path / name, 40)
        with Image.open(tmp_path / name) as im:
            assert im.n_frames == 8 and im.size == (160, 120), name
    from PIL import GifImagePlugin as G  # one palette for the whole loop: no frame brings its own
    monkeypatch.setattr(G, "LOADING_STRATEGY", G.LoadingStrategy.RGB_AFTER_DIFFERENT_PALETTE_ONLY)
    with Image.open(tmp_path / "a.gif") as im:
        for i in range(im.n_frames):
            im.seek(i)
            assert im.mode == "P", i


def test_mp4_only_with_ffmpeg(w, tmp_path, monkeypatch):
    monkeypatch.setattr(X.shutil, "which", lambda name: None)
    dlg = w._ask_animation()
    assert ".mp4" not in dlg.kinds() and ".gif" in dlg.kinds() and "ffmpeg" in dlg.save_btn.toolTip()
    with pytest.raises(ValueError, match="ffmpeg"):
        X.write_animation([], tmp_path / "a.mp4")
    dlg.n.setValue(4)
    dlg.width_.setValue(160)
    assert dlg.save(str(tmp_path / "t.gif")) and Image.open(tmp_path / "t.gif").n_frames == 4
    dlg.play()
    assert len(dlg._frames) == 4
    dlg.close()
    monkeypatch.setattr(X.shutil, "which", lambda name: "ffmpeg")
    assert ".mp4" in X.AnimationDialog(w).kinds()


def test_frequency_table_asks_for_the_animation(w):
    from nosgui.views import FrequenciesView
    d = dict(freq=[1600.0], symbols=["O", "H", "H"], xyz=w.structure.xyz, modes=[[[0, 0, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]]])
    f, got = FrequenciesView(d), []
    f.animateRequested.connect(lambda v, t: got.append(w._ask_animation(v, t)))
    assert not f.animate.isEnabled()
    f.table.select_row(0)
    f.animate.click()
    assert got and got[0].kind.currentData() == "vibration" and "Mode 1" in got[0].kind.currentText()
    assert len(got[0].make()) == got[0].n.value()
    got[0].close()


def test_clipboard_keeps_transparency(w):
    dlg = w._ask_save_image()
    dlg.background.setCurrentText("Transparent")
    q = dlg.copy()
    m = QtWidgets.QApplication.clipboard().mimeData()
    assert "image/png" in m.formats() and m.hasImage() and bytes(m.data("image/png"))[:4] == b"\x89PNG"
    assert q.hasAlphaChannel() and q.pixelColor(0, 0).alpha() == 0 and "Copied" in dlg.note.text()
    assert not w.copy_image(scale=1).isNull()
    dlg.close()


def test_scene_files_in_angstrom_and_x3d_parses(w, tmp_path):
    import xml.etree.ElementTree as ET
    import pyvista as pv
    from nosgui.cube import ANGSTROM
    w.export_scene(tmp_path / "s.x3d")
    root = ET.parse(tmp_path / "s.x3d").getroot()
    assert root.tag == "X3D" and root.find(".//Shape") is not None
    scales = {round(float(t.get("scale").split()[0]), 4) for t in root.iter("Transform") if t.get("scale")}
    assert scales == {round(1 / ANGSTROM, 4)}
    w.export_scene(tmp_path / "s.obj")
    b = pv.read(tmp_path / "s.obj").bounds
    assert 1.5 < b[1] - b[0] < 2.6  # water is 1.51 Å from H to H, plus the atoms' radii
    assert all(a.GetScale() == (1.0, 1.0, 1.0) for a in w.pl.actors.values() if hasattr(a, "GetScale"))


def test_export_again_with_the_last_settings(w, tmp_path, monkeypatch):
    a = w.actions()
    assert a["export_again"].shortcut().toString() == "Ctrl+Shift+S" and a["save_image"].shortcut().toString() == "Ctrl+Alt+S"
    assert w.export_again() is w._export_dlg  # nothing saved yet: the window
    dlg = w._export_dlg
    dlg.width_.setValue(200)
    dlg.save(str(tmp_path / "fig.png"))
    said = []
    w.notice.connect(lambda kind, text: said.append(text))
    assert w.export_again() == tmp_path / "fig-2.png" and w.export_again() == tmp_path / "fig-3.png"
    assert Image.open(tmp_path / "fig-3.png").size == dlg.options()["size"] and "fig-3.png" in said[-1]
    assert X.next_name(tmp_path / "fig.png") == tmp_path / "fig-4.png"
    assert X.next_name(tmp_path / "run-2024.png") == tmp_path / "run-2024-2.png"  # a year is not a counter
    dlg.save(str(tmp_path / "run-2024.png"))
    assert w.export_again() == tmp_path / "run-2024-2.png" and w.export_again() == tmp_path / "run-2024-3.png"
    dlg.hide()
    w.resize(700, 450)  # "Screen" follows the view when the window is shown again; a width typed in stays
    dlg.preset.setCurrentText("Screen")
    dlg.show()
    assert dlg.width_.value() == X.view_size(w)[0] == dlg.options()["size"][0]
    dlg.width_.setValue(200)
    dlg.hide(), dlg.show()
    assert dlg.width_.value() == 200 and dlg.preset.currentText() == "Custom"
    dlg.close()


def test_open_session_from_image_in_the_window(tmp_path):
    from nosgui.main import Main
    from test_app import wait
    m = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", None)
    m.resize(1500, 950)
    for name, atoms in (("water", "O 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n"), ("co", "C 0 0 0\nO 1.13 0 0\n")):
        (tmp_path / f"{name}.xyz").write_text(f"{len(atoms.splitlines())}\n\n{atoms}")
    shown = lambda name: m.reading is None and m.shown_structure() == str((tmp_path / f"{name}.xyz").resolve())
    m.load_structure(tmp_path / "water.xyz")
    assert wait(lambda: shown("water"))
    m.scene.add_cube("rho", write_cube(tmp_path / "rho.cube", np.linspace(0, 1, 512).reshape(8, 8, 8)))
    m.scene.rotate(40)
    cam = m.scene.camera_state()
    X.save(m.scene, tmp_path / "fig.png", size=(200, 150), embed=True)
    X.save(m.scene, tmp_path / "plain.png", size=(200, 150))
    m.load_structure(tmp_path / "co.xyz")
    assert wait(lambda: shown("co"))
    assert m.a_session in m.file_menu.actions()
    m.open_session_image(str(tmp_path / "plain.png"))
    assert m.banner.property("kind") == "error" and "no session" in m.banner.text.text() and shown("co")
    m.open_session_image(str(tmp_path / "fig.png"))
    assert wait(lambda: shown("water") and "rho" in m.scene.keys())
    assert same(m.scene.camera_state(), cam) and len(m.scene.structure.z) == 3
    m.close()
