import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication
from nosgui import theme

MODES = ("light", "dark")
TEXT = [("text", b) for b in ("bg", "surface", "surface_alt", "sunken", "accent_soft", "info_soft", "success_soft",
                              "warning_soft", "error_soft")]
TEXT += [("text_muted", b) for b in ("bg", "surface", "surface_alt", "sunken", "divider")]
TEXT += [("accent", "surface"), ("accent", "bg"), ("accent", "accent_soft"), ("on_accent", "accent"),
         ("on_accent", "accent_hover"), ("on_accent", "accent_pressed"), ("success", "success_soft"),
         ("success", "surface"), ("warning", "surface"), ("error", "surface"), ("error", "bg"), ("error", "error_soft")]
UI = [(a, b) for a in ("field_border", "focus", "text_disabled") for b in ("bg", "surface")]
UI += [("text_disabled", "surface_alt"), ("success", "surface"), ("error", "error_soft")]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("mode", MODES)
def test_contrast(mode):
    t = theme.TOKENS[mode]
    low = [(a, b, round(contrast(t[a], t[b]), 2)) for a, b in TEXT if contrast(t[a], t[b]) < 4.5]
    low += [(a, b, round(contrast(t[a], t[b]), 2)) for a, b in UI if contrast(t[a], t[b]) < 3]
    assert not low


def test_apply_parses(app):
    msgs = []
    qInstallMessageHandler(lambda kind, ctx, m: msgs.append(m))
    try:
        for mode in (*MODES, "auto"):
            theme.apply(app, mode)
            w = theme.gallery()  # stylesheet rules are parsed when widgets get polished
            w.show()
            app.processEvents()
            w.close()
    finally:
        qInstallMessageHandler(None)
    assert not [m for m in msgs if "parse" in m.lower() or "stylesheet" in m.lower()]
    assert theme.tokens()["bg"] in (theme.TOKENS["light"]["bg"], theme.TOKENS["dark"]["bg"])


@pytest.mark.parametrize("mode", MODES)
def test_icons_render(app, mode):
    theme.apply(app, mode)
    names = [p.stem for p in theme.ICONS.glob("*.svg")]
    assert len(names) >= 32
    for n in names + ["no-such-icon"]:
        img = theme.icon(n, size=24).pixmap(24, 24).toImage()
        assert any(img.pixelColor(x, y).alpha() for x in range(24) for y in range(24)), n
    assert theme.icon("run", "accent") is theme.icon("run", "accent")


def test_live_switch(app):
    hints = QGuiApplication.styleHints()
    theme.apply(app, "auto")
    seen = []
    theme.changed.connect(seen.append)
    try:
        # the offscreen platform has no OS scheme: emit the change the OS would send
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
        assert app.palette().color(QPalette.Window).name() == theme.TOKENS["dark"]["bg"]
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert app.palette().color(QPalette.Window).name() == theme.TOKENS["light"]["bg"]
        assert seen[-2:] == ["dark", "light"]
        theme.apply(app, "dark")  # an explicit mode stops following
        hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert theme.tokens()["bg"] == theme.TOKENS["dark"]["bg"]
    finally:
        theme.changed.disconnect(seen.append)
        hints.unsetColorScheme()


def test_the_font_of_the_3d_view_has_every_sign_its_titles_use():
    ft = pytest.importorskip("fontTools.ttLib")
    from nosgui.scene_style import FONT
    from nosgui.viewer import CP_CARD_NAMES, CP_NAMES, PRESETS
    if FONT is None:
        pytest.skip("no font found on this computer")
    have = ft.TTFont(FONT).getBestCmap()
    text = "".join([*(t for _, _, t in PRESETS.values()), *CP_CARD_NAMES.values(), *CP_NAMES.values(), "Åρ∇²⁵³−"])
    assert not sorted({c for c in text if ord(c) not in have and not c.isspace()})  # Segoe UI has no nabla: no "∇²ρ"


@pytest.mark.parametrize("mode", MODES)
def test_the_box_of_a_tree_row_is_seen(app, mode):
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
    theme.apply(app, mode)
    t = QTreeWidget()
    t.setHeaderHidden(True)
    t.setRootIsDecorated(False)
    QTreeWidgetItem(t).setCheckState(0, Qt.Unchecked)
    t.show()
    app.processEvents()
    img, r = t.viewport().grab().toImage(), t.visualItemRect(t.topLevelItem(0))
    colours = {img.pixelColor(x, y).name() for x in range(r.left(), r.left() + 24) for y in range(r.top(), r.bottom())}
    assert max(contrast(c, theme.TOKENS[mode]["surface"]) for c in colours) >= 3
    t.close()
    theme.apply(app, "light")
