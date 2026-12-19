"""Regenerates the user guide's screenshots by driving the real application, fills the guide's shortcut table from the
3D view, and copies the guide into the package (Help › User guide reads it from there).

    uv run python tools/make_guide.py            # all screenshots, on the real desktop (Qt's offscreen platform has no OpenGL)
    uv run python tools/make_guide.py --text     # only the shortcut table and the packaged copy

The window runs at 1400 x 900 with a throw-away settings file (NOSGUI_SETTINGS), so the owner's settings and recent
files are untouched; it is shown only while the script runs, every job it starts has ended when it quits. The 3D view
is composited from SceneView.image(): a plain grab of a window leaves an OpenGL view blank."""
import os, re, shutil, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "user-guide.md"
IMAGES = ROOT / "docs" / "user-guide"
PACKAGED = ROOT / "src" / "nosgui" / "help" / "user-guide.md"
SIZE = (1400, 900)


def write_text(shortcuts):
    from nosgui.help import glossary, shortcut_table
    terms = "".join(f"**{t}**: {' '.join(text.split())}\n\n" for t, text in glossary().values())
    md = GUIDE.read_text(encoding="utf-8")
    for marker, text in (("shortcuts", shortcut_table(shortcuts).lstrip()), ("glossary", terms)):
        md = re.sub(rf"(<!-- {marker} -->\n).*?(<!-- /{marker} -->)", lambda m: m.group(1) + text + m.group(2), md, flags=re.S)
    GUIDE.write_text(md, encoding="utf-8", newline="\n")
    PACKAGED.write_text(md, encoding="utf-8", newline="\n")


def main():
    scratch = Path(tempfile.mkdtemp(prefix="nosgui-guide-"))
    os.environ["NOSGUI_SETTINGS"] = str(scratch / "settings.ini")
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # screenshots at exactly SIZE pixels
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication(sys.argv[:1])
    from nosgui import theme
    from nosgui.main import Main
    from nosgui.project import example_root, settings_for
    theme.apply(app, "light")
    settings, data = settings_for()
    m = Main(settings, data)
    text_only = "--text" in sys.argv
    write_text(m.scene.shortcuts())
    if text_only:
        return 0
    IMAGES.mkdir(parents=True, exist_ok=True)
    m.resize(*SIZE)
    m.show()

    def shot(name, tour=None, marks=()):
        app.processEvents()
        img = m.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)
        p = QtGui.QPainter(img)
        if m.centre.currentWidget() is m.scene and m.scene.isVisible():
            a = m.scene.image(scale=1)
            h, w, c = a.shape
            q = QtGui.QImage(a.tobytes(), w, h, c * w, QtGui.QImage.Format_RGB888 if c == 3 else QtGui.QImage.Format_RGBA8888)
            p.drawImage(QtCore.QRect(m.scene.mapTo(m, QtCore.QPoint()), m.scene.size()), q)
        if tour is not None:
            g = m.geometry()
            p.drawPixmap(0, 0, tour.dim.grab())
            p.drawPixmap(tour.bubble.pos() - g.topLeft(), tour.bubble.grab())
        accent = QtGui.QColor(theme.tokens()["accent"])
        f = p.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.3)
        p.setFont(f)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        for n, widget in enumerate(marks, 1):  # numbered circles for the annotated window
            r = QtCore.QRect(widget.mapTo(m, QtCore.QPoint()), widget.size())
            c = QtCore.QRect(r.center().x() - 15, r.top() + 6, 30, 30)  # top middle: clear of titles and tabs
            p.setPen(QtGui.QPen(QtGui.QColor("white"), 2))
            p.setBrush(accent)
            p.drawEllipse(c)
            p.drawText(c, QtCore.Qt.AlignCenter, str(n))
        p.end()
        img.save(str(IMAGES / f"{name}.png"), "PNG", 0)
        print("wrote", name, flush=True)

    def wait_for(cond, secs=240):
        end = time.time() + secs
        while not cond():
            if time.time() > end:
                raise TimeoutError(cond.__doc__ or "waiting")
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)

    def settle(secs=0.8):
        end = time.time() + secs
        while time.time() < end:
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)

    def hide_results():
        for j in m.queue.jobs:
            for o in j["outputs"]:
                if m.key(o) in m.scene.keys():
                    m.display(o, False)

    def run_example(wid):
        hide_results()
        n = len(m.queue.jobs)
        p = m.show_workflow(wid, example=True)
        settle()
        p.run_btn.click()
        wait_for(lambda: len(m.queue.jobs) > n and all(j.get("ended") for j in m.queue.jobs))
        settle(2)
        return p

    def steps():
        settle(1.5)
        shot("start")
        t = m.tours.start("first")
        settle()
        shot("tour", tour=t)
        t.close()
        p = m.show_workflow("maps", example=True)
        wait_for(lambda: m.scene.structure is not None)
        settle(1.5)
        shot("maps-inputs")
        p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(p.run_btn, 0, 200)
        shot("maps-settings")
        run_example("maps")
        shot("maps-result")
        m.side.setCurrentIndex(1)
        settle()
        shot("display")
        m.side.setCurrentIndex(0)
        settle()
        shot("window", marks=[m.toolbar, m.project_dock, m.centre, m.task_dock, m.bottom_dock])
        m.show_help("maps", "grid-spacing")
        settle()
        shot("help")
        m.help_dock.hide()
        run_example("tsc_hkl")
        shot("tsc-result")
        m.scene.set_style("wireframe")  # the critical points sit inside the balls and sticks otherwise
        run_example("basins")
        shot("basins-result")
        m.scene.set_style("ball-stick")
        m.go_home()
        hide_results()
        m.open_path(example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.cif", remember=False)
        wait_for(lambda: getattr(m.scene, "crystal", None) is not None)
        m.scene.set_crystal_view("packing", wait=True)
        m.scene.set_hbonds(True)
        m.scene.reset_view()
        m.side.setCurrentIndex(1)
        settle(3)
        shot("crystal")
        m.side.setCurrentIndex(0)
        m.show_workflow("occ")
        settle()
        shot("occ")
        m.show_expert()
        settle()
        shot("expert")

    code = 0
    try:
        steps()
    except Exception as e:  # report it, close the window and its jobs anyway
        print("failed:", e, file=sys.stderr)
        code = 1
    finally:
        for j in m.queue.jobs:
            if j["status"] in ("queued", "running"):
                m.queue.cancel(j["id"])
        m.close()
        app.processEvents()
        shutil.rmtree(scratch, ignore_errors=True)
    total = sum(f.stat().st_size for f in IMAGES.glob("*.png"))
    print(f"{len(list(IMAGES.glob('*.png')))} images, {total / 1e6:.1f} MB")
    return code


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    sys.exit(main())
