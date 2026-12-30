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


def test_a_path_plays_there_and_back_with_the_bonds_of_each_structure(w, monkeypatch):
    xyz, had = w.structure.xyz.copy(), w._bonds.copy()
    far = xyz.copy()
    far[1] += 5  # the first hydrogen leaves
    seen = []
    draw = w._draw_structure
    monkeypatch.setattr(w, "_draw_structure", lambda: (seen.append((w.structure.xyz[1, 0], len(w._bonds))), draw())[1])
    fs = list(X.frames(w, "path", 8, (160, 120), path=[xyz, xyz, far]))
    x = [s[0] - xyz[1, 0] for s in seen[1:9]]  # the off-screen window draws once before
    assert len(fs) == 8 and x == pytest.approx([0, 0, 0, 2.5, 5, 2.5, 0, 0]) and seen[5][1] == len(had) - 1 and seen[8][1] == len(had)
    assert (w.structure.xyz == xyz).all() and (w._bonds == had).all()
    with pytest.raises(ValueError, match="another structure"):
        list(X.frames(w, "path", 4, (160, 120), path=np.zeros((3, 5, 3))))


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
    assert "Opened the session of fig.png" in m.statusBar().currentMessage()
    m.scene.remove("rho")
    (tmp_path / "rho.cube").unlink()  # the picture holds the file's path, not its data
    m.open_session_image(str(tmp_path / "fig.png"))
    assert "rho" not in m.scene.keys() and m.banner.property("kind") == "warning"
    assert "Not found, left out: rho.cube" in m.banner.text.text()
    m.close()


def test_export_with_looks_outlines_cut_outs_bars_and_saved_views(w, tmp_path):
    """The other parts as the export meets them: a look by its name for the picture only, outlines for the camera of
    each frame, cut-out ellipsoids facing it, colour bars wherever they are placed, the views saved in the scene."""
    import pyvista as pv
    from nosgui import looks
    from test_viewer import gauss, write_grid_cube
    w.add_cube("rho", write_grid_cube(tmp_path / "s_rho.cube", 0.3 * gauss()))
    w.add_cube("esp", write_grid_cube(tmp_path / "s_esp.cube", gauss(sign=-0.1, centre=(1, 0, 0)) + 0.02))
    w.edit("rho", colour_by=str(tmp_path / "s_esp.cube"))
    dlg = w._ask_save_image()
    assert [dlg.look.itemText(i) for i in range(dlg.look.count())] == ["As shown", *looks.names()]
    assert dlg.options()["look"] is None
    dlg.look.setCurrentText("Publication")
    assert dlg.options()["look"] == "Publication"
    told = []
    w.themeChanged.connect(lambda: told.append(1))
    dlg._timer.stop()
    dlg._preview()  # the look goes on and off for the preview: no change of the scene, so no preview after the preview
    assert told == [] and not dlg._timer.isActive() and w.theme["look"] == "Default"
    dlg.look.setCurrentIndex(0)
    dlg._timer.stop()
    dlg.close()
    n, before = w.undo.count(), w.theme["look"]
    plain = np.asarray(X.render(w, size=(320, 240)))
    pub = np.asarray(X.render(w, size=(320, 240), look="Publication"))
    assert tuple(pub[-3, 2, :3]) == (255, 255, 255) and tuple(plain[-3, 2, :3]) != (255, 255, 255)  # the look's white; at
    # the bottom, as the default background fades to white at the top
    assert w.theme["look"] == before and w.undo.count() == n and not w._outlines  # for the picture only

    # the outlines are those of each frame's camera: a turntable's silhouettes turn with it
    w.apply_look("Publication")
    assert w._outlines
    seen = []
    with X.stage(w, size=(160, 120)) as shot:
        for az in (0, 90):
            w.pl.camera.Azimuth(az)
            shot()
            s = next(iter(w._outlines.values()))
            seen.append(np.array(pv.wrap(s.GetOutput()).lines))
    assert len(seen[0]) and (seen[0].shape != seen[1].shape or not np.array_equal(seen[0], seen[1]))
    assert all(s.GetCamera() is w.pl.renderer.GetActiveCamera() for s in w._outlines.values())  # the view's again

    # colour bars: left out of the picture wherever the theme places them, and back afterwards
    for place in ("right", "bottom", "left"):
        w.set_theme(bar={"place": place})
        (bar,) = w.bars.values()
        with_bar = np.asarray(X.render(w, size=(320, 240)))
        without = np.asarray(X.render(w, size=(320, 240), bars=False))
        assert not np.array_equal(with_bar, without) and bar.GetVisibility(), place
    w.set_theme(bar={"place": "hidden"})
    assert np.array_equal(np.asarray(X.render(w, size=(320, 240))), np.asarray(X.render(w, size=(320, 240), bars=False)))
    assert not next(iter(w.bars.values())).GetVisibility()

    # the saved views are the scene's (the Views button keeps them there): one picture each
    w.interact.save_view("front")
    w.pl.camera.Azimuth(90)
    w.interact.save_view("side")
    assert list(w.state()["views"]) == ["front", "side"]
    files = X.batch(w, tmp_path / "fig.png", "views", size=(160, 120))
    assert [f.name for f in files] == ["fig_front.png", "fig_side.png"]
    a, b = (np.asarray(Image.open(f)) for f in files)
    assert not np.array_equal(a, b)


def test_cut_out_ellipsoids_face_the_camera_of_every_frame(w):
    from test_looks import CIF
    from nosgui.structure import load_structure
    w.set_structure(load_structure(CIF))
    w.set_style("ellipsoids")
    w.set_theme(ellipsoids="cut")
    assert w._cut_dir is not None
    dirs = [np.array(w._cut_dir) for _ in X.frames(w, "turntable", 4, size=(120, 90))]
    assert not np.allclose(dirs[0], dirs[1]) and not np.allclose(dirs[1], dirs[2])  # redrawn for each frame's camera
    assert not w._cut_stale()  # and for the view's own afterwards


def test_what_the_view_says_during_an_export_is_said_afterwards(w):
    said = []
    w.notice.connect(lambda *a: said.append(a))
    with X.stage(w, size=(80, 60)) as shot:
        w.notice.emit("info", "told meanwhile")
        w.notice.emit("info", "told meanwhile")  # once is enough
        with X.stage(w, size=(80, 60)):  # a stage inside this one leaves the keeping to it
            w.notice.emit("warning", "inside")
        shot()
        assert said == [] and w.signalsBlocked()
    assert said == [("info", "told meanwhile"), ("warning", "inside")] and not w.signalsBlocked()
    w.notice.emit("info", "live again")
    assert said[-1] == ("info", "live again")


def test_a_picture_draws_the_scene_again_only_when_its_size_or_look_asks_for_it(w, tmp_path, monkeypatch):
    from test_viewer import gauss, write_grid_cube
    w.add_cube("rho", write_grid_cube(tmp_path / "d_rho.cube", 0.3 * gauss()))
    n, redraw = [], w._redraw_all
    monkeypatch.setattr(w, "_redraw_all", lambda: n.append(1) or redraw())
    a = X.render(w, size=(600, 450))
    assert not n  # as large as the view: its actors as they are
    X.render(w, size=(300, 225))
    assert len(n) == 2  # smaller text and lines, and back
    del n[:]
    b = X.render(w, size=(600, 450), look="Publication")
    assert len(n) == 2 and w.theme["look"] == "Default" and w._px == 1  # the look on, and off again: once each
    assert arr(a).std() > 5 and np.abs(arr(a) - arr(b)).max() > 50 and np.abs(arr(a) - arr(X.render(w, size=(600, 450)))).max() < 3


def test_names_of_a_batch_do_not_meet_and_old_files_are_asked_about(w, tmp_path, monkeypatch):
    w.set_structure(water())
    for n in ("a/b", "a b", "A-b"):
        w.interact.save_view(n)
    files = X.batch(w, tmp_path / "fig.png", "views", size=(80, 60))
    assert len({f.name.lower() for f in files}) == 3 and all(f.exists() for f in files)
    was, asked = [f.read_bytes() for f in files], []
    monkeypatch.setattr(X, "_ask_file", lambda *a, **k: str(tmp_path / "fig.png"))
    B = QtWidgets.QMessageBox
    monkeypatch.setattr(B, "question", lambda *a, **k: (asked.append(a[2]), B.No)[1])
    d = X.ExportDialog(w)
    d.what.setCurrentIndex(1)
    assert d.save() is None and len(asked) == 1 and files[0].name in asked[0] and [f.read_bytes() for f in files] == was


def test_a_presets_shape_ends_with_it_and_the_users_stays(w):
    w.set_structure(water())
    d = X.ExportDialog(w)
    d.preset.setCurrentText("Slide 16:9")
    d.preset.setCurrentText("ACS double column (7 in)")
    assert d.aspect.currentText() == "As view"
    d.aspect.setCurrentText("4:3")
    d.preset.setCurrentText("RSC double column (17.1 cm)")
    assert d.aspect.currentText() == "4:3"


def test_a_size_no_card_draws_is_said_before_saving(w):
    w.set_structure(water())
    d = X.ExportDialog(w)
    d.preset.setCurrentText("Elsevier double column (19 cm)")
    d.width_.setValue(200)
    assert "more than graphics cards take" in d.note.text()
    d.width_.setValue(5)
    assert "graphics cards" not in d.note.text()


def test_an_empty_view_asks_for_no_file_and_a_copy_says_so(w, monkeypatch):
    told = []
    w.set_structure(None)
    w.notice.connect(lambda kind, text: told.append(text))
    monkeypatch.setattr(X, "_ask_file", lambda *a, **k: pytest.fail("asked for a file"))
    assert w._ask_export() == told[-1] == "There is nothing in the 3D view to export."
    w.set_structure(water())
    w.actions()["copy_image"].trigger()
    assert told[-1].startswith("Copied a ")


def test_the_modes_arrows_are_back_after_the_animation(w):
    w.set_structure(water())
    mode = np.array([[0, 0, 0.1], [0, 0, 1], [0, 0, -1]])
    w.add_vectors("mode", None, mode, "Mode 1")
    look = lambda: (w.pl.actors["atoms"].prop.opacity, np.round(w.pl.actors["atoms"].bounds, 4).tolist())
    xyz, was, seen = w.structure.xyz.copy(), look(), []
    for _ in X.frames(w, "vibration", 3, X.view_size(w), mode=mode):  # as large as the view: nothing else draws it again
        seen.append(look()[0])
    assert min(seen) > was[0]  # no arrows, so the atoms are solid
    assert w.objs["mode"]["visible"] and np.array_equal(w.structure.xyz, xyz) and look() == was
