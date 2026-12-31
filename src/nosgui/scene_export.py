"""Pictures and animations of the 3D view: sizes, the off-screen stage every picture is drawn on, the writers (Pillow),
the session kept inside a picture, and the Export image and Animation windows. Loaded when a picture is first made."""
import io
import json
import re
import shutil
import subprocess
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.cube import ANGSTROM
from nosgui.decimals import DecimalSpinBox
from nosgui.results import start_in
from nosgui.structure import bonds

MAX_EDGE = 8192  # pixels drawn along the longer edge (the size times the supersampling): what graphics cards take
PROBE = 1024  # width of the transparent picture that finds the content for "Crop to content"
ROCK = 20.0  # degrees to each side
PRESETS = {  # name: (width, unit, dpi, aspect); None: as it is
    "Screen": (None, "px", 96, "As view"),
    "Slide 16:9": (1920, "px", 96, "16:9"),
    "RSC single column (8.3 cm)": (8.3, "cm", 300, None),
    "RSC double column (17.1 cm)": (17.1, "cm", 300, None),
    "Elsevier single column (9 cm)": (9.0, "cm", 300, None),
    "Elsevier double column (19 cm)": (19.0, "cm", 300, None),
    "ACS single column (3.25 in)": (3.25, "in", 300, None),
    "ACS double column (7 in)": (7.0, "in", 300, None),
    "Custom": None,
}
CROP = "Crop to content"
ASPECTS = {"As view": None, "1:1": 1.0, "4:3": 4 / 3, "3:2": 1.5, "16:9": 16 / 9, CROP: None}
PICTURES = {".png": "PNG image", ".tif": "TIFF image, LZW", ".jpg": "JPEG image", ".webp": "WebP image", ".pdf": "PDF document"}
MOVIES = {".gif": "GIF animation", ".apng": "Animated PNG", ".webp": "Animated WebP", ".mp4": "MP4 video"}


def pixels(width, unit, dpi, aspect="As view", view=(4, 3)):
    """(w, h) in pixels of a picture `width` px, cm or in wide at `dpi`, in the shape `aspect` names (ASPECTS; the
    view's own, `view` = its (w, h), for "As view" and before a crop)."""
    w = max(round(width * {"px": 1, "cm": dpi / 2.54, "in": dpi}[unit]), 16)
    return w, max(round(w / (ASPECTS[aspect] or view[0] / view[1])), 16)


def view_size(view):
    return max(view.width(), 200), max(view.height(), 150)


def _hide(view, bars, scale_bar, labels):
    """Hides what the picture leaves out; returns those actors."""
    out = [] if bars else list(view.bars.values())
    out += [] if scale_bar else list(getattr(view, "_sb", ()))
    out += [] if labels else [a for n, a in view.pl.actors.items() if n.endswith("-labels")]
    out = [a for a in out if a.GetVisibility()]
    for a in out:
        a.SetVisibility(False)
    return out


def too_large(w, h, ss):
    """The message for a picture no graphics card draws, else ""."""
    return "" if max(w, h) * ss <= MAX_EDGE else (
        f"A picture of {w} x {h} px drawn {ss} times larger is over {MAX_EDGE} px on its longer edge, more "
        "than graphics cards take: choose a smaller size, a lower DPI or less supersampling.")


class _Held(list):
    """Stands in for SceneView.notice while stage() blocks the view's signals: keeps what is emitted."""
    def emit(self, *args):
        self.append(args)


@contextmanager
def stage(view, size=None, background="shown", ss=1, look=None, bars=True, scale_bar=True, labels=True, publication=None, **_):
    """Gives shot(): the scene as it is at that moment as a PIL picture of exactly `size` = (w, h) pixels (None: the
    view's), all from one off-screen window. Fonts and line widths grow with the picture's height; ss (1-3) draws it
    that many times larger and scales it down. background: "shown", "white" (with dark text; `publication` says so on
    its own) or "transparent". look: a look's name (view.look_names()), put on for the pictures only. The live view is not drawn meanwhile, and is as it
    was afterwards, its camera too: between shots, move the live camera (outlines are computed for it)."""
    (vw, vh), (w, h) = view_size(view), size or view_size(view)
    if big := too_large(w, h, ss):
        raise ValueError(big)
    white, clear = background == "white" if publication is None else publication, background == "transparent"
    dark, cam, hidden, p = white and view.bg != "light", view.camera_state(), [], None
    before = deepcopy(view._look_state()) if look else None
    muted, view._muted = view._muted, True  # nothing here is an undo step
    silent = view.blockSignals(True)  # nor a change of the scene: a look put on and taken off again tells nobody (the
    # export window draws its preview anew on themeChanged, and would do so for ever)
    said, held = view.notice, _Held()  # over the signal: what the view has to say meanwhile is said afterwards
    if not isinstance(said, _Held):  # (else a stage inside another one, which keeps them)
        view.notice = held
    quiet, view.pl.suppress_rendering = view.pl.suppress_rendering, True
    px = ss * h / vh
    try:
        view._px, view._frame = px, (w, h)  # first: a look is then drawn once, at the picture's size
        if look:
            view.apply_look(look)
        if dark:
            view.set_background("light")
        if not look and px != 1:  # nothing is drawn again for a picture as large as the view
            view._redraw_all()
        p, shown = view._offscreen(white or clear, size=(w * ss, h * ss)), []  # a plain background: a gradient is opaque

        def shot():
            if view._cut_stale():  # ellipsoids with a cut-out octant: it faces this frame's camera
                view._draw_structure()
            props = view.pl.renderer.GetViewProps()
            now = [props.GetItemAsObject(i) for i in range(props.GetNumberOfItems())]
            if now != shown:  # the scene was drawn again (a moved atom): the window shows today's actors
                p.renderer.RemoveAllViewProps()
                for a in now:
                    p.renderer.AddViewProp(a)
                shown[:] = now
            view.pl.renderer.ResetCameraClippingRange()
            p.camera = view.pl.camera.copy()
            view._place_labels()  # what the live view does before each of its own frames
            view._update_scale_bar()
            hidden.extend(_hide(view, bars, scale_bar, labels))
            p.render()  # screenshot() draws only the first time
            im = Image.fromarray(p.screenshot(transparent_background=clear, return_img=True))
            return im.resize((w, h), Image.LANCZOS) if ss > 1 else im
        yield shot
    finally:
        if p is not None:
            p.close()
        view._px, view._frame = 1, None
        for a in hidden:
            a.SetVisibility(True)
        same = not before or before["theme"] == view.theme
        if before:
            view._put_look(before)  # a theme that differs is drawn again by this
        if dark:
            view.set_background("dark")
        if same:
            view._redraw_all() if px != 1 else view._update_scale_bar()
        view.set_camera_state(cam)
        if view._cut_stale():  # cut-out ellipsoids: drawn for the last picture's camera, now for the view's own
            view._draw_structure()
        view.pl.suppress_rendering = quiet
        view.pl.render()
        view.blockSignals(silent)
        view._muted = muted
        view.notice = said
        for n in dict.fromkeys(held):
            said.emit(*n)


def render(view, crop=None, **o):
    """The view as a PIL picture (RGBA for a transparent background); o: what stage() takes. crop: a margin in
    pixels; the picture then keeps its width, shows only what is drawn (found in a transparent picture) with that
    margin around it, and is as high as that needs."""
    if crop is None:
        with stage(view, **o) as shot:
            return shot()
    (vw, vh), W = view_size(view), (o.get("size") or view_size(view))[0]
    probe = (PROBE, round(PROBE * vh / vw))
    with stage(view, **o | dict(size=probe, background="transparent", ss=1)) as shot:
        box = shot().getchannel("A").getbbox()
    if box is None or W <= 2 * crop:
        raise ValueError("There is nothing in the view to crop to." if box is None else
                         f"A margin of {crop} px leaves nothing of a picture {W} px wide.")
    x0, y0, x1, y1 = (v / s for v, s in zip(box, probe * 2))  # as fractions of the view
    ww = max(round((W - 2 * crop) / (x1 - x0)), 16)  # the view's width in the final scale
    wh = max(round(ww * vh / vw), 16)
    if max(ww, wh) * o.get("ss", 1) > MAX_EDGE:  # else stage() refuses a size nobody chose
        raise ValueError(f"What is drawn fills too little of the view to crop to it at {W} px wide: zoom in first, or "
                         "choose a smaller width or less supersampling.")
    with stage(view, **o | dict(size=(ww, wh))) as shot:
        im = shot()
    out = Image.new(im.mode, (W, round((y1 - y0) * wh) + 2 * crop), im.getpixel((0, 0)))  # the corner's colour beyond the view
    out.paste(im, (crop - round(x0 * ww), crop - round(y0 * wh)))
    return out


def flat(im):
    """im without transparency: on white."""
    if im.mode != "RGBA":
        return im.convert("RGB")
    out = Image.new("RGB", im.size, "white")
    out.paste(im, mask=im.getchannel("A"))
    return out


def write(im, path, dpi=96, session=None):
    """PIL picture `im` as PNG, TIFF (LZW), JPEG (quality 95), WebP or PDF, by the suffix, with its DPI (a PDF page has
    the picture's physical size). session (a scene's state()) is kept as text inside a PNG or TIFF: read_session()."""
    path, d = Path(path), (float(dpi), float(dpi))
    ext, text = path.suffix.lower(), None if session is None else json.dumps(session)
    if ext == ".png":
        info = PngImagePlugin.PngInfo()
        if text:
            info.add_text("nosgui", text, zip=True)
        im.save(path, dpi=d, pnginfo=info)
    elif ext in (".tif", ".tiff"):
        im.save(path, compression="tiff_lzw", dpi=d, **({"description": text} if text else {}))  # tag 270
    elif ext in (".jpg", ".jpeg"):
        if im.mode == "RGBA":
            raise ValueError("A JPEG file cannot be transparent: choose PNG, TIFF or WebP, or another background.")
        im.save(path, quality=95, dpi=d)
    elif ext == ".webp":
        exif = Image.Exif()  # WebP has no DPI field of its own
        exif[282], exif[283], exif[296] = float(dpi), float(dpi), 2
        im.save(path, lossless=True, exif=exif)
    elif ext == ".pdf":
        flat(im).save(path, resolution=float(dpi))
    else:
        raise ValueError(f"{path.name}: pictures are saved as {', '.join(PICTURES)}")


def read_session(path):
    """The scene (state()) inside a picture written with a session; ValueError when it holds none."""
    with Image.open(path) as im:
        text = getattr(im, "text", {}).get("nosgui") or (im.tag_v2.get(270) if hasattr(im, "tag_v2") else None)
    try:
        d = json.loads(text)
        if not isinstance(d, dict) or "objects" not in d:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{Path(path).name} holds no session of this program: only PNG and TIFF pictures exported "
                         "with \"Embed session\" do.") from None
    return d


def save(view, path, dpi=96, embed=False, **o):
    """One picture of the view as a file: o is what render() takes; embed keeps the session inside (PNG and TIFF)."""
    session = view.state() if embed else None  # before the picture: drawing it puts the camera back to within rounding
    write(render(view, **o), path, dpi, session)


def next_name(path):
    """view.png -> view-2.png, view-3.png ...: the first that is not there yet. The whole stem is the name (a number
    at its end, run-2024, is not a counter), so always ask with the first file."""
    path, n = Path(path), 2
    while (p := path.with_name(f"{path.stem}-{n}{path.suffix}")).exists():
        n += 1
    return p


def batch_files(view, path, what):
    """{saved view or shown object: its file} of batch(); names that would share a file are numbered."""
    path, out, used = Path(path), {}, set()
    for name in view.views if what == "views" else [k for k, x in view.objs.items() if x["visible"]]:
        safe, n = re.sub(r"[^\w.+-]+", "-", name).strip("-") or "view", 1  # what a file name takes
        f = path.with_name(f"{path.stem}_{safe}{path.suffix}")
        while f.name.lower() in used:
            n += 1
            f = path.with_name(f"{path.stem}_{safe}-{n}{path.suffix}")
        used.add(f.name.lower())
        out[name] = f
    return out


def batch(view, path, what, **o):
    """One picture per saved view (what = "views") or per shown object on its own ("objects"), as <stem>_<name><suffix>
    beside `path`; o as for save(). Returns the files. The camera and what is shown are as before afterwards."""
    names, cam = batch_files(view, path, what), view.camera_state()
    muted, view._muted = view._muted, True
    try:
        for name, file in names.items():
            if what == "views":
                view.restore_view(name)
            else:
                for k in names:
                    view.set_visible(k, k == name)
            save(view, file, **o)
    finally:
        for k in names if what == "objects" else ():
            view.set_visible(k, True)
        view.set_camera_state(cam)
        view._muted = muted
    return list(names.values())


# ---- animations --------------------------------------------------------------------------------------------------
def frames(view, kind, n, size=None, mode=None, amplitude=0.3, path=None, **o):
    """n pictures (PIL) of one loop, from one off-screen window: kind "turntable" (once around the vertical of the
    view), "rock" (ROCK degrees to each side and back), "vibration" (the atoms along `mode`, one displacement
    vector per atom of the file, as xyz + a sin(phase) mode; the largest step is `amplitude` Å) or "path" (through the
    structures `path`, bohr, and back). The view is as it was afterwards. size and o: what stage() takes."""
    s, moves = view.structure, kind in ("vibration", "path")
    if kind == "vibration":
        v = np.asarray(mode, float).reshape(-1, 3)
        if s is not None and view.origin is not None and len(view.crystal.labels) == len(v):
            v = v[view.origin.atom]  # every copy of a crystal's atom moves as its atom
        elif s is None or len(s.z) != len(v):
            raise ValueError(f"This vibration is one of {len(v)} atoms: it belongs to another structure than the one shown.")
        v = v * amplitude * ANGSTROM / (np.linalg.norm(v, axis=1).max() or 1.0)
    elif kind == "path":
        path = np.asarray(path, float)
        if s is None or len(s.z) != path.shape[1]:
            raise ValueError(f"This path is one of {path.shape[1]} atoms: it belongs to another structure than the one shown.")
    xyz, bonded = (np.array(s.xyz, float), view._bonds) if moves else (None, None)
    # the mode's arrows would stay where the atoms were, and the atoms are see-through beside them
    arrows = [k for k, x in view.objs.items() if moves and x["kind"] == "vectors" and x["visible"]]
    with stage(view, size=size, **o) as shot:
        c, pose = view.pl.camera, view.camera_state()
        try:
            for k in arrows:
                view.objs[k]["visible"] = False
                view._draw(k)
            for i in range(n):
                t = 2 * np.pi * i / n
                if kind == "vibration":
                    s.xyz = xyz + np.sin(t) * v
                    view._draw_structure()
                elif kind == "path":  # there and back, so that the loop closes; bonds form and break on the way
                    u = (1 - abs(1 - 2 * i / n)) * (len(path) - 1)
                    k = min(int(u), len(path) - 2)
                    s.xyz = path[k] + (u - k) * (path[k + 1] - path[k])
                    view._bonds = bonds(s)
                    view._draw_structure()
                else:
                    c.SetPosition(pose["position"])
                    c.SetFocalPoint(pose["focal_point"])
                    c.SetViewUp(pose["up"])
                    c.Azimuth(360 * i / n if kind == "turntable" else ROCK * np.sin(t))
                yield shot()
        finally:
            if moves:
                s.xyz, view._bonds = xyz, bonded
                view._draw_structure()
            for k in arrows:
                view.objs[k]["visible"] = True
                view._draw(k)


def write_animation(pictures, path, ms=50):
    """PIL pictures as a looping GIF (one palette for all frames), animated PNG (.apng), WebP or, through ffmpeg, MP4,
    by the suffix; each frame is shown for ms milliseconds. GIF and MP4 have no transparency: those are on white."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".mp4":
        return _mp4(pictures, path, ms)
    if ext not in MOVIES:
        raise ValueError(f"{path.name}: animations are saved as {', '.join(MOVIES)}")
    fs = list(pictures)
    kw = dict(save_all=True, duration=ms, loop=0)
    if ext == ".gif":
        fs = [flat(f) for f in fs]
        some = fs[::max(len(fs) // 8, 1)][:8]  # the palette: the colours of frames from all over the loop
        strip = Image.new("RGB", (fs[0].width * len(some), fs[0].height))
        for i, f in enumerate(some):
            strip.paste(f, (i * f.width, 0))
        pal = strip.quantize(256)
        fs = [f.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG) for f in fs]
        kw |= dict(optimize=False, palette=pal.getpalette())  # said here too, or Pillow gives every frame its own table
    elif ext == ".apng":
        kw["format"] = "PNG"
    fs[0].save(path, append_images=fs[1:], **kw)


def _mp4(pictures, path, ms):
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError("MP4 needs the program ffmpeg, which was not found on this computer: save a GIF, an animated "
                         "PNG or a WebP instead.")
    proc = None
    for f in pictures:
        w, h = f.width // 2 * 2, f.height // 2 * 2  # the usual video coding takes even sizes only
        if proc is None:
            proc = subprocess.Popen(
                [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{1000 / ms:g}",
                 "-i", "-", "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            proc.stdin.write(flat(f).crop((0, 0, w, h)).tobytes())
        except OSError:  # ffmpeg gave up: its message says why
            break
    if proc is None:
        raise ValueError("An animation needs at least one frame.")
    err = proc.communicate()[1]
    if proc.returncode:
        raise ValueError(f"ffmpeg could not write {path.name}: {err.decode(errors='replace').strip()[-300:]}")


def copy(view, **o):
    """The picture on the clipboard, as an image with its transparency and as PNG data (what PowerPoint and Word take
    with the transparency kept); returns the QImage. o: what render() takes."""
    im = render(view, **o).convert("RGBA")
    q = QtGui.QImage(im.tobytes(), im.width, im.height, 4 * im.width, QtGui.QImage.Format_RGBA8888).copy()
    png = io.BytesIO()
    im.save(png, "PNG")
    m = QtCore.QMimeData()
    m.setImageData(q)
    m.setData("image/png", png.getvalue())
    QtWidgets.QApplication.clipboard().setMimeData(m)
    return q


# ---- windows -----------------------------------------------------------------------------------------------------
def _ask_file(parent, title, start, kinds):
    """A save dialog over {suffix: description}; the chosen type's suffix is added to a name without one."""
    path, kind = QtWidgets.QFileDialog.getSaveFileName(parent, title, start_in(parent, start), ";;".join(f"{n} (*{e})" for e, n in kinds.items()))
    if path and Path(path).suffix.lower() not in (*kinds, ".tiff", ".jpeg"):
        path += m[1] if (m := re.search(r"\*(\.\w+)", kind)) else next(iter(kinds))
    return path


def _combo(name, items, tip=""):
    c = QtWidgets.QComboBox(accessibleName=name, toolTip=tip)
    c.addItems(list(items))
    return c


class ExportDialog(QtWidgets.QDialog):
    """Export image: a preview on the left; on the right the size (a preset, or a width in pixels, cm or inches at a
    DPI), the shape, background, look and what to include; Save, Copy, Export 3D scene and Animation. Not modal: the
    view can be turned while it is open (Refresh preview)."""
    def __init__(self, view):
        super().__init__(view, windowTitle="Export image")
        self.view, self.saved, self._big, self._shaped = view, None, "", False
        self.preview = QtWidgets.QLabel(alignment=QtCore.Qt.AlignCenter, accessibleName="Preview", minimumSize=QtCore.QSize(480, 360))
        self.preview.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.preset = _combo("Preset", PRESETS, "Sizes of journal columns, a slide, or the 3D view as it is on screen")
        self.width_ = DecimalSpinBox(accessibleName="Width", decimals=2, minimum=0.5, maximum=MAX_EDGE)
        self.unit = _combo("Unit of the width", ("px", "cm", "in"))
        self.dpi = _combo("Resolution in DPI", ("96", "150", "300", "600"),
                          "Dots per inch, stored in the file: 300 for pictures, 600 for line drawings; type any other value")
        self.dpi.setEditable(True)
        self.dpi.setValidator(QtGui.QIntValidator(20, 2400, self))
        self.aspect = _combo("Shape", ASPECTS, f"{CROP}: only what is drawn, with a margin; the width is kept")
        self.margin = QtWidgets.QSpinBox(accessibleName="Margin", minimum=0, maximum=1000, value=20, suffix=" px",
                                         toolTip="Empty space around the content of a cropped picture")
        self.size = QtWidgets.QLabel(objectName="hintLabel", accessibleName="Picture size")
        self.background = _combo("Background", ("As shown", "White", "Transparent"),
                                 "White: plain white with dark text. Transparent: nothing behind the scene (not for JPEG)")
        self.look = _combo("Look", ("As shown", *view.look_names()), "A look put on for the picture only")
        self.ss = _combo("Supersampling", ("1x (off)", "2x", "3x"), "Drawn 2 or 3 times larger and scaled down: smoother edges, slower")
        self.bars = QtWidgets.QCheckBox("Colour bars", checked=True)
        self.scale_bar = QtWidgets.QCheckBox("Scale bar", checked=True, toolTip="When the view shows one (3D view › Scene extras)")
        self.labels = QtWidgets.QCheckBox("Labels", checked=True)
        self.embed = QtWidgets.QCheckBox("Embed session (contains file paths)", toolTip=(
            "Keeps the scene inside a PNG or TIFF file: File › Open session from image brings it back. The paths of "
            "your files become part of the picture."))
        self.what = _combo("Pictures to save", ("This view", "Each saved view", "Each object alone"),
                           "Several files at once, named <name>_<view or object>")
        for b in (self.bars, self.scale_bar, self.labels, self.embed):
            b.setAccessibleName(b.text())
        form = QtWidgets.QFormLayout()
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.width_, 1)
        row.addWidget(self.unit)
        inc = QtWidgets.QHBoxLayout()
        for b in (self.bars, self.scale_bar, self.labels):
            inc.addWidget(b)
        for text, w in (("Preset", self.preset), ("Width", row), ("DPI", self.dpi), ("Shape", self.aspect), ("Margin", self.margin),
                        ("", self.size), ("Background", self.background), ("Look", self.look), ("Supersampling", self.ss),
                        ("Include", inc), ("", self.embed), ("Save", self.what)):
            form.addRow(text, w)
        self.buttons = {}
        row = QtWidgets.QHBoxLayout()
        for text, fn in (("Save…", self.save), ("Copy", self.copy), ("Export 3D scene…", lambda: self.note.setText(view._ask_export() or "")),
                         ("Animation…", lambda: view._ask_animation()), ("Refresh preview", self._preview)):
            b = self.buttons[text] = QtWidgets.QPushButton(text, accessibleName=text.rstrip("…"), autoDefault=False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        self.buttons["Export 3D scene…"].setToolTip("glTF, OBJ, VRML, X3D or POV-Ray, in ångström, for Blender and other programs")
        self.note = QtWidgets.QLabel(objectName="hintLabel", wordWrap=True, accessibleName="Message")
        lost = QtWidgets.QLabel("A 3D scene file holds the atoms, bonds and surfaces. Labels, colour bars, legends and the "
                                "scale bar are not part of it.", objectName="hintLabel", wordWrap=True)
        right = QtWidgets.QVBoxLayout()
        right.addLayout(form)
        right.addLayout(row)
        right.addWidget(lost)
        right.addWidget(self.note)
        right.addStretch(1)
        right.addWidget(QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, rejected=self.reject))
        lay = QtWidgets.QHBoxLayout(self)
        lay.addWidget(self.preview, 1)
        lay.addLayout(right)
        self._timer = QtCore.QTimer(self, singleShot=True, interval=200, timeout=self._preview)  # one preview per burst of changes
        self.preset.currentTextChanged.connect(self._preset)
        self.unit.currentTextChanged.connect(self._unit)
        self.aspect.currentTextChanged.connect(lambda _: setattr(self, "_shaped", False))  # the user's own from here on
        for sig in (self.width_.valueChanged, self.dpi.currentTextChanged, self.aspect.currentTextChanged):
            sig.connect(self._custom)
        for sig in (self.margin.valueChanged, self.background.currentTextChanged, self.look.currentTextChanged,
                    self.ss.currentTextChanged, self.bars.toggled, self.scale_bar.toggled, self.labels.toggled):
            sig.connect(self._changed)
        view.themeChanged.connect(self._timer.start)
        view.layersChanged.connect(self._timer.start)
        self._preset("Screen")

    # ---- size --------------------------------------------------------------------------------------------------
    def _preset(self, name):
        if PRESETS[name]:
            width, unit, dpi, aspect = PRESETS[name]
            if aspect is None and self._shaped:  # the shape of the preset before is not the user's choice
                aspect = "As view"
            self._shaped = aspect is not None
            for w in (self.width_, self.unit, self.dpi, self.aspect):
                w.blockSignals(True)
            self.unit.setCurrentText(unit)
            self._u = unit
            self.width_.setDecimals(0 if unit == "px" else 2)
            self.width_.setValue(width or view_size(self.view)[0])
            self.dpi.setCurrentText(str(dpi))
            if aspect:
                self.aspect.setCurrentText(aspect)
            for w in (self.width_, self.unit, self.dpi, self.aspect):
                w.blockSignals(False)
        self._changed()

    def _unit(self, unit):
        """Another unit: the same picture, its width said in that unit."""
        f = {"px": 1, "cm": self._dpi() / 2.54, "in": self._dpi()}
        px, self._u = self.width_.value() * f[self._u], unit
        self.width_.blockSignals(True)
        self.width_.setDecimals(0 if unit == "px" else 2)
        self.width_.setValue(px / f[unit])
        self.width_.blockSignals(False)
        self._custom()

    def _custom(self, *_):
        self.preset.blockSignals(True)
        self.preset.setCurrentText("Custom")
        self.preset.blockSignals(False)
        self._changed()

    def _dpi(self):
        t = self.dpi.currentText()  # while it is being typed: maybe empty, maybe below the least
        return min(max(int(t), 20), 2400) if t.isdigit() else 96

    def options(self):
        """The settings as save() and render() take them."""
        crop = self.aspect.currentText() == CROP
        return dict(size=pixels(self.width_.value(), self.unit.currentText(), self._dpi(), self.aspect.currentText(),
                                view_size(self.view)),
                    dpi=self._dpi(), background=self.background.currentText().split()[-1].lower(), ss=self.ss.currentIndex() + 1,
                    look=self.look.currentText() if self.look.currentIndex() else None, bars=self.bars.isChecked(), scale_bar=self.scale_bar.isChecked(),
                    labels=self.labels.isChecked(), crop=self.margin.value() if crop else None, embed=self.embed.isChecked())

    def _changed(self, *_):
        o = self.options()
        (w, h), dpi = o["size"], o["dpi"]
        self.margin.setEnabled(o["crop"] is not None)
        cm = f"{w / dpi * 2.54:.2f}" + ("" if o["crop"] is not None else f" x {h / dpi * 2.54:.2f}") + f" cm at {dpi} DPI"
        self.size.setText(f"{w} px wide, as high as the content needs; {cm}" if o["crop"] is not None else f"{w} x {h} px; {cm}")
        was, self._big = self._big, too_large(w, h, o["ss"]) if o["crop"] is None or w * o["ss"] > MAX_EDGE else ""
        if self._big or was and self.note.text().endswith(was):  # said while it is so, also after a refused Save
            self.note.setText(self._big)
        self._timer.start()

    # ---- preview -----------------------------------------------------------------------------------------------
    def _preview(self):
        o = self.options()
        w, h = o["size"]
        f = min(480 / w, 480 / h, 1.0)  # the same picture, smaller: fonts and lines scale with it
        o |= dict(size=(max(round(w * f), 16), max(round(h * f), 16)), ss=1, crop=o["crop"] and round(o["crop"] * f))
        try:
            im = render(self.view, **o).convert("RGBA")
        except (ValueError, OSError) as e:
            return self.note.setText(str(e))
        im.thumbnail((480, 480))
        q = QtGui.QImage(im.tobytes(), im.width, im.height, 4 * im.width, QtGui.QImage.Format_RGBA8888).copy()
        self.preview.setPixmap(QtGui.QPixmap.fromImage(q))

    def showEvent(self, e):
        super().showEvent(e)
        names = ["As shown", *self.view.look_names()]
        if names != [self.look.itemText(i) for i in range(self.look.count())]:  # a look was saved or removed meanwhile
            block, now = QtCore.QSignalBlocker(self.look), self.look.currentText()
            self.look.clear()
            self.look.addItems(names)
            self.look.setCurrentIndex(max(self.look.findText(now), 0))
            del block
        # the view may have another size and scene by now; shortcut: not followed while the window stays open
        self._preset("Screen") if self.preset.currentText() == "Screen" else self._changed()

    # ---- actions -----------------------------------------------------------------------------------------------
    def save(self, path=None):
        """Saves the picture (or, for "Each ...", the pictures); returns the file(s) written, None when there are none."""
        path = path or _ask_file(self, "Save image", str(self.saved or "view"), PICTURES)
        if not path:
            return None
        o, what = self.options(), ("", "views", "objects")[self.what.currentIndex()]
        old = [f.name for f in batch_files(self.view, path, what).values() if f.exists()] if what else []  # the dialog asked about `path` only
        B = QtWidgets.QMessageBox
        if old and B.question(self, "Replace pictures", f"Already in this folder: {', '.join(old)}. Replace?", B.Yes | B.No, B.No) != B.Yes:
            return None
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if what:
                out = batch(self.view, path, what, **o)
            else:
                save(self.view, path, **o)
                out = Path(path)
        except (ValueError, OSError) as e:
            return self.note.setText(f"Not saved: {e}")
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not out:
            return self.note.setText("There is no saved view to make a picture of." if what == "views" else
                                     "There is no object shown to make a picture of.")
        self.saved = Path(path)
        if not what:
            self.view._last_export = (out, o)  # Ctrl+Shift+S saves the next one like it
        ext = Path(path).suffix.lower()
        self.note.setText((f"Saved {len(out)} pictures: {', '.join(p.name for p in out)}." if what else f"Saved {out.name}.") + (
            " The session is kept in PNG and TIFF files only: this one has none." if o["embed"] and ext not in (".png", ".tif", ".tiff")
            else "") + ("" if what else " Ctrl+Shift+S saves the next one with these settings."))
        return out

    def copy(self):
        o = self.options()
        try:
            q = copy(self.view, **{k: v for k, v in o.items() if k not in ("dpi", "embed")})
        except (ValueError, OSError) as e:
            return self.note.setText(f"Not copied: {e}")
        self.note.setText(f"Copied a {q.width()} x {q.height()} px picture.")
        return q


class AnimationDialog(QtWidgets.QDialog):
    """Animation: the scene turning once around (turntable), rocking, or, when a table asks, its atoms moving along a
    vibration or a reaction path; played in the window and saved as GIF, animated PNG, WebP or (with ffmpeg) MP4."""
    KINDS = {"Turntable (once around)": "turntable", f"Rock ({ROCK:g}° to each side)": "rock"}

    def __init__(self, view, mode=None, title="", path=None):
        super().__init__(view, windowTitle="Animation")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.view, self.mode, self.path, self._frames = view, mode, path, []
        kinds = ({f"Vibration: {title}" if title else "Vibration": "vibration"} if mode is not None else
                 {f"{title}, there and back": "path"} if path is not None else {}) | self.KINDS
        self.kind = _combo("Motion", kinds)
        for i, k in enumerate(kinds.values()):
            self.kind.setItemData(i, k)
        self.n = QtWidgets.QSpinBox(accessibleName="Frames", minimum=2, maximum=360, value=24 if mode is not None else 48 if path is not None else 36)
        self.seconds = DecimalSpinBox(accessibleName="Seconds per loop", minimum=0.2, maximum=60, decimals=1, suffix=" s",
                                                value=1.0 if mode is not None else 4.0)
        self.width_ = QtWidgets.QSpinBox(accessibleName="Width", minimum=64, maximum=4096, suffix=" px", value=min(view_size(view)[0], 800),
                                         toolTip="The height follows the shape of the 3D view")
        self.movie = QtWidgets.QLabel(alignment=QtCore.Qt.AlignCenter, accessibleName="Preview", minimumSize=QtCore.QSize(360, 270))
        self.note = QtWidgets.QLabel(objectName="hintLabel", wordWrap=True, accessibleName="Message")
        form = QtWidgets.QFormLayout(self)
        form.addRow(self.movie)
        for text, w in (("Motion", self.kind), ("Frames", self.n), ("One loop takes", self.seconds), ("Width", self.width_)):
            form.addRow(text, w)
        row = QtWidgets.QHBoxLayout()
        self.play_btn = QtWidgets.QPushButton("Play", accessibleName="Play", autoDefault=False, clicked=lambda: self.play())
        self.save_btn = QtWidgets.QPushButton("Save…", accessibleName="Save animation", autoDefault=False, clicked=lambda: self.save())
        self.save_btn.setToolTip("GIF, animated PNG or WebP" + (", or MP4 video" if shutil.which("ffmpeg") else
                                 ". MP4 video is offered once the program ffmpeg is installed"))
        row.addWidget(self.play_btn)
        row.addWidget(self.save_btn)
        form.addRow(row)
        form.addRow(self.note)
        form.addRow(QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close, rejected=self.reject))
        self._timer, self._i = QtCore.QTimer(self, timeout=self._tick), 0

    def kinds(self):
        """The file types on offer: MP4 only where ffmpeg is found."""
        return {e: n for e, n in MOVIES.items() if e != ".mp4" or shutil.which("ffmpeg")}

    def _size(self):
        vw, vh = view_size(self.view)
        return self.width_.value(), max(round(self.width_.value() * vh / vw), 16)

    def make(self):
        """The frames (PIL) of the loop as set."""
        o = getattr(self.view, "_export_dlg", None)
        o = {k: v for k, v in o.options().items() if k in ("background", "look", "bars", "scale_bar", "labels")} if o else {}
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            return list(frames(self.view, self.kind.currentData(), self.n.value(), self._size(), mode=self.mode, path=self.path, **o))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _ms(self):
        return max(round(1000 * self.seconds.value() / self.n.value()), 10)

    def play(self):
        """Draws the loop and plays it in the window."""
        try:
            fs = self.make()
        except (ValueError, OSError) as e:
            return self.note.setText(str(e))
        self._frames = []
        for f in fs:
            f = f.convert("RGBA")
            f.thumbnail((480, 480))
            self._frames.append(QtGui.QPixmap.fromImage(
                QtGui.QImage(f.tobytes(), f.width, f.height, 4 * f.width, QtGui.QImage.Format_RGBA8888).copy()))
        self._i = 0
        self._timer.start(self._ms())

    def _tick(self):
        self.movie.setPixmap(self._frames[self._i % len(self._frames)])
        self._i += 1

    def save(self, path=None):
        path = path or _ask_file(self, "Save animation", "animation", self.kinds())
        if not path:
            return None
        try:
            write_animation(self.make(), path, self._ms())
        except (ValueError, OSError) as e:
            return self.note.setText(f"Not saved: {e}")
        self.note.setText(f"Saved {Path(path).name}: {self.n.value()} frames of {' x '.join(map(str, self._size()))} px.")
        return Path(path)
