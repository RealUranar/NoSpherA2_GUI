"""One look for the whole application: Fusion + a palette + one stylesheet, light and dark, plus line icons.

    theme.apply(app, "auto" | "light" | "dark")   auto follows the OS colour scheme, also live
    theme.tokens() -> dict                        current mode's tokens (3D view and plots use bg/surface/accent/scene)
    theme.icon("run", colour=None, size=24)       colour: None (= text), a token name ("accent") or "#rrggbb"
    theme.set_prop(widget, "state", "done")       set a dynamic property and re-polish so the stylesheet follows
    theme.changed                                 Signal(str mode), emitted after every apply: re-fetch icons then
    python -m nosgui.theme                        gallery of every widget, hook and icon

Tokens (both modes have the same keys)
    bg            window, docks, toolbar          surface      views, inputs, cards, panels on bg
    surface_alt   hover, header, badge            sunken       log, command preview, empty slot
    divider       separators, quiet borders       field_border input/button borders (>= 3:1 on surface)
    text          body text (>= 4.5:1 on all)     text_muted   secondary text, hints (>= 4.5:1)
    text_disabled disabled (>= 3:1)               accent, accent_hover, accent_pressed, accent_soft, on_accent
    focus         keyboard focus ring             success/warning/error (+ _soft backgrounds), info_soft
    scene         3D view background              radius, radius_lg (px), font, font_small, font_title, font_h1 (pt)

Hooks (objectName, [dynamic property]) - after changing a property at runtime call theme.set_prop
    #card            start-page task card; a QPushButton/QToolButton (hover, focus, pressed) or a focusable QFrame
    #cardTitle       QLabel in a card, title size, bold          #cardText     QLabel in a card, muted
    #groupHeading    QLabel, small bold muted section heading
    #stepHeader      QFrame or QLabel, [state] todo | current | done; its QLabels follow the state
    #stepNumber      QLabel "1".."4" inside #stepHeader: round badge (accent when current, green when done)
    #inputSlot       QFrame for one input file, [state] empty (dashed) | ok (green border) | warning | problem (red)
    #problemLabel    QLabel, error colour                        #hintLabel    QLabel, small muted
    #runButton       big primary QPushButton                     #helpButton   small round "?" QToolButton/QPushButton
    #commandPreview  QLabel/QLineEdit/QPlainTextEdit, monospace on sunken
    #resultRow       QFrame/QPushButton row in the results list, hover + focus
    #nextButton      outlined accent QPushButton ("What next?")
    #banner          QLabel or QFrame (its QLabels follow), [kind] info | success | warning | error
    QPushButton [primary="true"] accent fill;   [link="true"] flat accent text
    QProgressBar is a slim bar without text: show the text in a label next to it.
"""
import sys
from pathlib import Path
from string import Template
import tempfile

from PySide6.QtCore import QByteArray, QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QStyleFactory

ICONS = Path(__file__).with_name("icons")
_COMMON = {"radius": 6, "radius_lg": 10, "font": 10, "font_small": 9, "font_title": 12, "font_h1": 16,
           "font_family": '"Segoe UI Variable Text", "Segoe UI", Inter, "Noto Sans", "DejaVu Sans", sans-serif',
           "font_mono": '"Cascadia Mono", Consolas, "JetBrains Mono", "DejaVu Sans Mono", monospace'}
TOKENS = {
    "light": _COMMON | {
        "bg": "#f3f4f6", "surface": "#ffffff", "surface_alt": "#e9ecf0", "sunken": "#f7f8fa", "divider": "#dcdfe5",
        "field_border": "#838b98", "text": "#1b212a", "text_muted": "#555e6c", "text_disabled": "#7c8490",
        "accent": "#1d5abb", "accent_hover": "#1a52ab", "accent_pressed": "#164793", "accent_soft": "#e1eafa",
        "on_accent": "#ffffff", "focus": "#1d5abb", "success": "#1b7043", "success_soft": "#e0f1e6",
        "warning": "#8a5200", "warning_soft": "#fcf0d9", "error": "#b3241a", "error_soft": "#fbe7e5",
        "info_soft": "#e1eafa", "scene": "#fafbfc"},
    "dark": _COMMON | {
        "bg": "#17191e", "surface": "#1f2329", "surface_alt": "#2a2f37", "sunken": "#1a1d22", "divider": "#343a44",
        "field_border": "#6e7786", "text": "#e4e7ec", "text_muted": "#a1a9b6", "text_disabled": "#78808d",
        "accent": "#5e9cf0", "accent_hover": "#79aef4", "accent_pressed": "#4b88dc", "accent_soft": "#1f2f46",
        "on_accent": "#0c1422", "focus": "#6aa6f5", "success": "#5cc28a", "success_soft": "#1b3327",
        "warning": "#e5ae4a", "warning_soft": "#382c16", "error": "#f07b6f", "error_soft": "#3b2224",
        "info_soft": "#1f2f46", "scene": "#15171b"},
}

QSS = Template("""
QMainWindow, QDialog { background: $bg; }
QMainWindow::separator { background: $divider; width: 1px; height: 1px; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: $accent_soft; }
QSplitter::handle:horizontal { width: 6px; }
QSplitter::handle:vertical { height: 6px; }
QDockWidget { color: $text_muted; }
QDockWidget::title { background: $bg; padding: 8px 10px 6px 10px; text-align: left; }

QToolBar { background: $bg; border: none; border-bottom: 1px solid $divider; padding: 4px 8px; spacing: 2px; }
QToolBar::separator { background: $divider; width: 1px; margin: 6px 6px; }
QToolButton { background: transparent; color: $text; border: 1px solid transparent; border-radius: ${radius}px; padding: 5px; }
QToolButton:hover { background: $surface_alt; }
QToolButton:pressed, QToolButton:checked { background: $accent_soft; }
QToolButton:focus { border-color: $focus; }
QToolButton:disabled { color: $text_disabled; }

QTabWidget::pane { border: none; border-top: 1px solid $divider; background: $surface; top: -1px; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: $text_muted; padding: 7px 14px; border: none;
    border-bottom: 2px solid transparent; margin-right: 2px; }
QTabBar::tab:hover { color: $text; background: $surface_alt; }
QTabBar::tab:selected { color: $text; border-bottom-color: $accent; }
QTabBar::tab:focus { background: $accent_soft; }
QTabBar::tab:disabled { color: $text_disabled; }

QTreeView, QListView, QTableView { background: $surface; alternate-background-color: $sunken; color: $text;
    border: 1px solid $divider; border-radius: ${radius}px; selection-background-color: $accent_soft;
    selection-color: $text; outline: 0; }
QTreeView:focus, QListView:focus, QTableView:focus { border-color: $focus; }
QTreeView::item, QListView::item { padding: 4px 4px; }
QTreeView::item:hover, QListView::item:hover, QTableView::item:hover { background: $surface_alt; }
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected { background: $accent_soft; color: $text; }
QTableView { gridline-color: $divider; }
QHeaderView { background: $surface; border: none; }
QHeaderView::section { background: $surface; color: $text_muted; padding: 6px 8px; border: none;
    border-bottom: 1px solid $divider; font-weight: 600; }
QHeaderView::section:horizontal { border-right: 1px solid $divider; }
QTableCornerButton::section { background: $surface; border: none; border-bottom: 1px solid $divider; }

QPushButton { background: $surface; color: $text; border: 1px solid $field_border; border-radius: ${radius}px;
    padding: 5px 14px; }
QPushButton:hover { background: $surface_alt; }
QPushButton:pressed, QPushButton:checked { background: $accent_soft; }
QPushButton:focus { border: 2px solid $focus; padding: 4px 13px; }
QPushButton:disabled { color: $text_disabled; background: $bg; border-color: $divider; }
QPushButton[primary="true"], #runButton { background: $accent; color: $on_accent; border-color: $accent; font-weight: 600; }
QPushButton[primary="true"]:hover, #runButton:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[primary="true"]:pressed, #runButton:pressed { background: $accent_pressed; }
QPushButton[primary="true"]:focus, #runButton:focus { border-color: $text; }
QPushButton[primary="true"]:disabled, #runButton:disabled { background: $surface_alt; color: $text_disabled; border-color: $surface_alt; }
QPushButton[link="true"] { background: transparent; color: $accent; border: 1px solid transparent; padding: 5px 4px; }
QPushButton[link="true"]:hover { text-decoration: underline; background: transparent; }
QPushButton[link="true"]:focus { border: 2px solid $focus; padding: 4px 3px; }
QPushButton[link="true"]:disabled { color: $text_disabled; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: $surface; color: $text; border: 1px solid $field_border;
    border-radius: ${radius}px; padding: 4px 8px; min-height: 18px;
    selection-background-color: $accent; selection-color: $on_accent; }
QSpinBox, QDoubleSpinBox, QComboBox { padding-right: 24px; }
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: $text_muted; }
QLineEdit:focus { border: 2px solid $focus; padding: 3px 7px; }
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 2px solid $focus; padding: 3px 23px 3px 7px; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { background: $bg;
    color: $text_disabled; border-color: $divider; }
QLineEdit[readOnly="true"] { background: $sunken; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 24px; border: none; }
QComboBox::down-arrow { image: url($chevron_down); width: 12px; height: 12px; }
QComboBox::down-arrow:disabled { image: url($chevron_down_disabled); }
QComboBox QAbstractItemView { background: $surface; color: $text; border: 1px solid $divider; padding: 4px;
    outline: 0; selection-background-color: $accent_soft; selection-color: $text; }
QComboBox QAbstractItemView::item { padding: 5px 8px; min-height: 20px; border-radius: 4px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; width: 22px; border: none; background: transparent; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; margin: 2px 2px 0 0; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; margin: 0 2px 2px 0; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::down-button:hover { background: $surface_alt; border-radius: 3px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url($chevron_up); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url($chevron_down); width: 10px; height: 10px; }
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled { image: url($chevron_up_disabled); }
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled { image: url($chevron_down_disabled); }

QCheckBox, QRadioButton { color: $text; spacing: 8px; background: transparent; }
QCheckBox:disabled, QRadioButton:disabled { color: $text_disabled; }
QCheckBox::indicator, QRadioButton::indicator, QAbstractItemView::indicator { width: 16px; height: 16px; border: 1px solid $field_border; background: $surface; }
QCheckBox::indicator, QAbstractItemView::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QAbstractItemView::indicator:hover { border-color: $accent; }
QCheckBox::indicator:focus, QRadioButton::indicator:focus { border: 2px solid $focus; width: 14px; height: 14px; }
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked { background: $accent; border-color: $accent; image: url($tick); }
QRadioButton::indicator:checked { background: $accent; border-color: $accent; image: url($dot); }
QCheckBox::indicator:checked:focus, QRadioButton::indicator:checked:focus { border-color: $text; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled, QAbstractItemView::indicator:disabled { background: $bg; border-color: $text_disabled; }
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled, QAbstractItemView::indicator:checked:disabled { background: $text_disabled; border-color: $text_disabled; }

QSlider { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: $divider; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::handle:horizontal { background: $surface; border: 2px solid $accent; width: 12px; height: 12px; margin: -6px 0; border-radius: 8px; }
QSlider::groove:vertical { width: 4px; background: $divider; border-radius: 2px; }
QSlider::add-page:vertical { background: $accent; border-radius: 2px; }
QSlider::handle:vertical { background: $surface; border: 2px solid $accent; width: 12px; height: 12px; margin: 0 -6px; border-radius: 8px; }
QSlider::handle:hover { background: $accent_soft; }
QSlider::handle:focus { background: $accent; border-color: $text; }
QSlider::sub-page:horizontal:disabled, QSlider::add-page:vertical:disabled { background: $text_disabled; }
QSlider::handle:disabled { border-color: $text_disabled; }

QProgressBar { background: $surface_alt; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; color: transparent; }
QProgressBar::chunk { background: $accent; border-radius: 3px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle { background: $field_border; border-radius: 3px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::handle:hover { background: $text_muted; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QGroupBox { background: $surface; border: 1px solid $divider; border-radius: ${radius_lg}px; margin-top: 24px;
    padding: 10px 10px 10px 10px; font-weight: 600; color: $text_muted; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 2px; top: 2px; padding: 0; }
QGroupBox > QWidget { font-weight: 400; }

QToolTip { background: $surface; color: $text; border: 1px solid $field_border; padding: 5px 8px; }
QMenuBar { background: $bg; color: $text; border-bottom: 1px solid $divider; padding: 2px 4px; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 4px; }
QMenuBar::item:selected { background: $surface_alt; }
QMenu { background: $surface; color: $text; border: 1px solid $divider; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: $accent_soft; color: $text; }
QMenu::item:disabled { color: $text_disabled; }
QMenu::separator { height: 1px; background: $divider; margin: 4px 8px; }
QStatusBar { background: $bg; color: $text_muted; border-top: 1px solid $divider; }
QStatusBar::item { border: none; }

QPlainTextEdit, QTextEdit { background: $surface; color: $text; border: 1px solid $divider; border-radius: ${radius}px;
    padding: 4px; selection-background-color: $accent; selection-color: $on_accent; }
QPlainTextEdit { font-family: $font_mono; font-size: ${font_small}pt; background: $sunken; }
QPlainTextEdit:focus, QTextEdit:focus { border-color: $focus; }

#card { background: $surface; border: 1px solid $divider; border-radius: ${radius_lg}px; padding: 14px; text-align: left; }
#card:hover { border-color: $accent; background: $surface; }
#card:focus { border: 2px solid $focus; padding: 13px; }
#card:pressed { background: $accent_soft; }
#cardTitle { color: $text; font-size: ${font_title}pt; font-weight: 600; background: transparent; }
#cardText { color: $text_muted; background: transparent; }
#groupHeading { color: $text_muted; font-size: ${font_small}pt; font-weight: 700; padding: 10px 0 2px 0; background: transparent; }

#stepHeader { background: transparent; border: none; border-radius: ${radius}px; padding: 6px 8px; font-weight: 600; }
#stepHeader QLabel { background: transparent; font-weight: 600; }
#stepHeader[state="todo"], #stepHeader[state="todo"] QLabel { color: $text_muted; }
#stepHeader[state="current"] { background: $accent_soft; }
#stepHeader[state="current"], #stepHeader[state="current"] QLabel { color: $text; }
#stepHeader[state="done"], #stepHeader[state="done"] QLabel { color: $text_muted; }
#stepNumber { min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; border-radius: 11px; padding: 0;
    background: $surface_alt; color: $text_muted; font-size: ${font_small}pt; font-weight: 700; qproperty-alignment: AlignCenter; }
#stepHeader[state="current"] #stepNumber { background: $accent; color: $on_accent; }
#stepHeader[state="done"] #stepNumber { background: $success_soft; color: $success; }
#stepHeader[state="todo"] #stepNumber { background: $divider; }
#stepHeader #stepBadge { border: 1px solid $text_muted; border-radius: 13px; }
#stepHeader[state="done"] #stepBadge { background: $accent; color: $on_accent; border: none; }
#stepHeader[state="current"] #stepBadge { border: 2px solid $accent; font-weight: bold; }
#stepHeader[state="problem"] #stepBadge { border: 2px solid $error; color: $error; font-weight: bold; }

#inputSlot { background: $surface; border: 1px solid $field_border; border-radius: ${radius}px; padding: 8px 10px; }
#inputSlot[state="empty"] { background: $sunken; border-style: dashed; }
#inputSlot[state="ok"] { border-color: $success; }
#inputSlot[state="warning"] { border-color: $warning; }
#inputSlot[state="problem"] { background: $error_soft; border-color: $error; }
#inputSlot QLabel { background: transparent; }
#problemLabel { color: $error; background: transparent; }
#problemLabel[state="ok"] { color: $success; }
#problemLabel[state="warning"], #tableCheck[state="warning"] { color: $warning; }
#hintLabel { color: $text_muted; font-size: ${font_small}pt; background: transparent; }
#slotNeeds, #inputSlot[state="empty"] #slotState, #presetNote, #resultsPlaceholder, #previousNote { color: $text_muted; }

#runButton { padding: 8px 22px; font-size: ${font_title}pt; border-radius: ${radius}px; }
#runButton:focus { padding: 7px 21px; }
#helpButton { background: transparent; color: $text_muted; border: 1px solid $field_border; border-radius: 10px;
    min-width: 18px; max-width: 18px; min-height: 18px; max-height: 18px; padding: 0; font-size: ${font_small}pt; font-weight: 700; }
#helpButton:hover { color: $accent; border-color: $accent; background: $accent_soft; }
#helpButton:focus { border: 2px solid $focus; min-width: 16px; max-width: 16px; min-height: 16px; max-height: 16px; }
#commandPreview { font-family: $font_mono; font-size: ${font_small}pt; background: $sunken; color: $text_muted;
    border: 1px solid $divider; border-radius: ${radius}px; padding: 6px 8px; }
#resultRow { background: transparent; color: $text; border: 1px solid transparent; border-radius: ${radius}px; padding: 6px 8px; text-align: left; }
#resultRow:hover { background: $surface_alt; }
#resultRow:focus { border: 2px solid $focus; padding: 5px 7px; }
#resultRow QLabel { background: transparent; }
#nextButton { background: $surface; color: $accent; border: 1px solid $accent; font-weight: 600; text-align: left; padding: 7px 12px; }
#nextButton:hover { background: $accent_soft; }
#nextButton:focus { border: 2px solid $focus; padding: 6px 11px; }

#banner { border: 1px solid $divider; border-radius: ${radius}px; padding: 8px 12px; color: $text; }
#banner QLabel { background: transparent; color: $text; }
#banner[kind="info"] { background: $info_soft; border-color: $accent; }
#banner[kind="success"] { background: $success_soft; border-color: $success; }
#banner[kind="warning"] { background: $warning_soft; border-color: $warning; }
#banner[kind="error"] { background: $error_soft; border-color: $error; }
""")


class _Notifier(QObject):
    changed = Signal(str)


_notifier = None
_state = {"mode": "light", "follow": False, "hooked": False}
_cache: dict = {}


def __getattr__(name):  # theme.changed needs a QObject, which needs the application first
    global _notifier
    if name == "changed":
        _notifier = _notifier or _Notifier()
        return _notifier.changed
    raise AttributeError(name)


def tokens(mode=None) -> dict:
    return dict(TOKENS[mode or _state["mode"]])


def _svg(name, colour) -> bytes:
    p = ICONS / f"{name}.svg"
    svg = p.read_text(encoding="utf-8") if p.is_file() else (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75"'
        ' stroke-dasharray="3 2.5"><rect x="4" y="4" width="16" height="16" rx="3"/></svg>')
    return svg.replace("currentColor", colour).encode()


def icon(name, colour=None, size=24) -> QIcon:
    colour = TOKENS[_state["mode"]].get(colour or "text", colour)
    key = (name, colour, size)
    if key not in _cache:
        r = QSvgRenderer(QByteArray(_svg(name, colour)))
        ic = QIcon()
        for scale in (1, 2):
            pm = QPixmap(size * scale, size * scale)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            r.render(p)
            p.end()
            pm.setDevicePixelRatio(scale)
            ic.addPixmap(pm)
        _cache[key] = ic
    return _cache[key]


def set_prop(w, name, value):
    w.setProperty(name, value)
    for x in [w, *w.findChildren(QObject)]:
        if hasattr(x, "style"):
            x.style().unpolish(x)
            x.style().polish(x)
    w.update()


def _palette(t) -> QPalette:
    p = QPalette()
    c = lambda k: QColor(t[k])
    for role, key in [(QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "surface"),
                      (QPalette.AlternateBase, "sunken"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "on_accent"),
                      (QPalette.ToolTipBase, "surface"), (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "text_muted"),
                      (QPalette.Link, "accent"), (QPalette.LinkVisited, "accent"), (QPalette.BrightText, "error"),
                      (QPalette.Light, "surface"), (QPalette.Midlight, "surface_alt"), (QPalette.Mid, "divider"),
                      (QPalette.Dark, "field_border"), (QPalette.Shadow, "field_border"), (QPalette.Accent, "accent")]:
        p.setColor(role, c(key))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, c("text_disabled"))
    p.setColor(QPalette.Disabled, QPalette.Base, c("bg"))
    p.setColor(QPalette.Disabled, QPalette.Highlight, c("text_disabled"))
    return p


def _indicators(mode, t) -> dict:
    # QSS images must be files: tinted copies of the indicator icons in the temp dir
    d = Path(tempfile.gettempdir()) / "nosgui-theme"
    d.mkdir(exist_ok=True)
    out = {}
    for key, name, colour in [("chevron_down", "chevron-down", "text_muted"), ("chevron_up", "chevron-up", "text_muted"),
                              ("chevron_down_disabled", "chevron-down", "text_disabled"),
                              ("chevron_up_disabled", "chevron-up", "text_disabled"),
                              ("tick", "tick", "on_accent"), ("dot", "dot", "on_accent")]:
        f = d / f"{mode}-{key}.svg"
        f.write_bytes(_svg(name, t[colour]))
        out[key] = f.as_posix()
    return out


def _apply(app, mode):
    t = TOKENS[mode]
    _state["mode"] = mode
    app.setStyle(QStyleFactory.create("Fusion"))
    f = QFont()
    f.setFamilies([s.strip(' "') for s in t["font_family"].split(",")])
    f.setPointSize(t["font"])
    app.setFont(f)
    app.setPalette(_palette(t))
    app.setStyleSheet(QSS.substitute(t | _indicators(mode, t)))
    if _notifier:
        _notifier.changed.emit(mode)


def _scheme_mode(scheme):
    return "dark" if scheme == Qt.ColorScheme.Dark else "light"


def _follow(scheme):
    if _state["follow"]:
        _apply(QApplication.instance(), _scheme_mode(scheme))


def apply(app=None, mode="auto"):
    app = app or QApplication.instance()
    hints = QGuiApplication.styleHints()
    if not _state["hooked"]:
        hints.colorSchemeChanged.connect(_follow)
        _state["hooked"] = True
    _state["follow"] = False  # our own setColorScheme below must not re-enter
    if mode == "auto":
        hints.unsetColorScheme()
    else:
        hints.setColorScheme(Qt.ColorScheme.Dark if mode == "dark" else Qt.ColorScheme.Light)  # native title bar too
    _state["follow"] = mode == "auto"
    _apply(app, _scheme_mode(hints.colorScheme()) if mode == "auto" else mode)


def gallery():
    from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                                   QLabel, QLineEdit, QListWidget, QMainWindow, QPlainTextEdit, QProgressBar,
                                   QPushButton, QRadioButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                                   QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

    def label(text, name=None):
        w = QLabel(text)
        if name:
            w.setObjectName(name)
        return w

    def box(title, *widgets, row=False):
        g = QGroupBox(title)
        lay = QHBoxLayout(g) if row else QVBoxLayout(g)
        lay.setSpacing(8)
        for w in widgets:
            lay.addWidget(w) if isinstance(w, QWidget) else lay.addLayout(w)
        if not row:
            lay.addStretch(1)
        return g

    def hrow(*widgets):
        lay = QHBoxLayout()
        lay.setSpacing(8)
        for w in widgets:
            lay.addWidget(w)
        lay.addStretch(1)
        return lay

    def button(text, disabled=False, **props):
        b = QPushButton(text)
        for k, v in props.items():
            b.setProperty(k, v) if k != "name" else b.setObjectName(v)
        b.setEnabled(not disabled)
        return b

    win = QMainWindow()
    win.setWindowTitle("nosgui theme gallery")
    m = win.menuBar()
    for t in ("File", "View", "Help"):
        m.addMenu(t).addAction("Item")
    tb = win.addToolBar("Main")
    for n in ("home", "open", "style", "labels", "background", "save-image"):
        tb.addAction(icon(n), n)
    tb.addSeparator()
    toggle = tb.addAction(icon("background"), "Light / dark")

    def flip():  # rebuilt so the icons pick up the new colour
        apply(None, "dark" if _state["mode"] == "light" else "light")
        _state["gallery"] = gallery()
        _state["gallery"].show()
        win.close()
    toggle.triggered.connect(flip)
    win.statusBar().showMessage("Ready")

    buttons = box("Buttons", hrow(button("Default"), button("Primary", primary=True), button("Link", link=True)),
                  hrow(button("Disabled", True), button("Primary", True, primary=True), button("Link", True, link=True)),
                  hrow(button("Run", name="runButton"), button("Run", True, name="runButton"), button("?", name="helpButton")),
                  hrow(button("Next: show the deformation density  →", name="nextButton")))
    le = QLineEdit("sucrose.fchk")
    ph = QLineEdit()
    ph.setPlaceholderText("Placeholder text")
    dis = QLineEdit("disabled")
    dis.setEnabled(False)
    combo = QComboBox()
    combo.addItems(["def2-TZVP", "cc-pVTZ", "x2c-TZVP"])
    dcombo = QComboBox()
    dcombo.addItem("disabled")
    dcombo.setEnabled(False)
    sp = QSpinBox()
    sp.setValue(4)
    dsp = QDoubleSpinBox()
    dsp.setValue(0.1)
    dsp2 = QDoubleSpinBox()
    dsp2.setEnabled(False)
    inputs = box("Inputs", hrow(le, ph), hrow(dis, combo, dcombo), hrow(sp, dsp, dsp2))
    cbs = [QCheckBox("Checked"), QCheckBox("Unchecked"), QCheckBox("Disabled"), QCheckBox("Disabled on")]
    cbs[0].setChecked(True)
    cbs[3].setChecked(True)
    cbs[2].setEnabled(False)
    cbs[3].setEnabled(False)
    rbs = [QRadioButton("Radio on"), QRadioButton("Radio off"), QRadioButton("Disabled")]
    rbs[0].setChecked(True)
    rbs[2].setEnabled(False)
    sl = QSlider(Qt.Horizontal)
    sl.setValue(40)
    sl2 = QSlider(Qt.Horizontal)
    sl2.setValue(60)
    sl2.setEnabled(False)
    pb = QProgressBar()
    pb.setValue(62)
    choices = box("Choices", hrow(*cbs), hrow(*rbs), hrow(sl, sl2), pb)

    tree = QTreeWidget()
    tree.setHeaderLabels(["Project", "Kind"])
    top = QTreeWidgetItem(["sucrose.fchk", "input"])
    tree.addTopLevelItem(top)
    for n, k in [("sucrose_rho.cube", "cube"), ("sucrose.tsc", "tsc"), ("hirshfeld.obj", "surface")]:
        QTreeWidgetItem(top, [n, k])
    tree.expandAll()
    tree.setCurrentItem(top.child(1))
    tree.setColumnWidth(0, 160)
    lst = QListWidget()
    lst.addItems(["Job 1  done", "Job 2  running", "Job 3  queued"])
    lst.setCurrentRow(1)
    tab = QTableWidget(4, 3)
    tab.setHorizontalHeaderLabels(["Atom", "NPA", "Core"])
    tab.setAlternatingRowColors(True)
    for i, r in enumerate([("C1", "-0.21", "1.99"), ("O2", "-0.68", "2.00"), ("H3", "0.24", "0.00"), ("H4", "0.25", "0.00")]):
        for j, v in enumerate(r):
            tab.setItem(i, j, QTableWidgetItem(v))
    views = box("Views", tree, lst, tab, row=True)

    tabs = QTabWidget()
    log = QPlainTextEdit("NoSpherA2 1.0\nReading sucrose.fchk ... done\nCalculating densities  [=========>     ] 62 %\n")
    tabs.addTab(log, "Log")
    tabs.addTab(QWidget(), "Jobs")
    tabs.addTab(QWidget(), "Results")
    tabs.setTabEnabled(2, False)
    tabs.setMinimumHeight(140)

    cards = QHBoxLayout()
    for n, title, text in [("refinement", "Refinement", "Make a .tsc table for HAR in Olex2."),
                           ("maps", "Maps", "Densities, ESP, deformation and NCI cubes.")]:
        c = QPushButton()
        c.setObjectName("card")
        c.setMinimumSize(240, 104)
        lay = QVBoxLayout(c)
        ic = QLabel()
        ic.setPixmap(icon(n, "accent", 28).pixmap(28, 28))
        lay.addWidget(ic)
        lay.addWidget(label(title, "cardTitle"))
        t = label(text, "cardText")
        t.setWordWrap(True)
        lay.addWidget(t)
        for w in (ic, t):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        cards.addWidget(c)
    cards.addStretch(1)

    steps = QVBoxLayout()
    steps.setSpacing(4)
    for i, (title, state) in enumerate([("Inputs", "done"), ("Settings", "current"), ("Run", "todo")], 1):
        h = QFrame()
        h.setObjectName("stepHeader")
        h.setProperty("state", state)
        lay = QHBoxLayout(h)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(label(str(i), "stepNumber"))
        lay.addWidget(QLabel(title), 1)
        steps.addWidget(h)

    slots = QVBoxLayout()
    for state, text in [("empty", "Drop a wavefunction here or click Browse"), ("ok", "sucrose.fchk  (45 atoms)"),
                        ("problem", "sucrose.hkl  not found")]:
        s = QFrame()
        s.setObjectName("inputSlot")
        s.setProperty("state", state)
        lay = QHBoxLayout(s)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(text), 1)
        lay.addWidget(button("Browse…"))
        slots.addWidget(s)
    slots.addWidget(label("The .hkl file is missing.", "problemLabel"))
    slots.addWidget(label("Reflections in SHELX HKLF 4 format.", "hintLabel"))
    cmd = label("NoSpherA2 -wfn sucrose.fchk -cif sucrose.cif -hkl sucrose.hkl -acc 2", "commandPreview")
    slots.addWidget(cmd)
    for kind in ("info", "success", "warning", "error"):
        b = label(f"{kind.title()}: this is a {kind} banner with a sentence of text.", "banner")
        b.setProperty("kind", kind)
        slots.addWidget(b)
    rows = QVBoxLayout()
    rows.setSpacing(2)
    for n, text in [("isosurface", "sucrose_rho.cube"), ("tsc", "sucrose.tsc  (45 scatterers)")]:
        r = QPushButton(text)
        r.setObjectName("resultRow")
        r.setIcon(icon(n))
        rows.addWidget(r)

    hooks = QWidget()
    hl = QGridLayout(hooks)
    hl.setContentsMargins(0, 0, 0, 0)
    hl.addWidget(label("START PAGE", "groupHeading"), 0, 0)
    hl.addLayout(cards, 1, 0)
    hl.addWidget(label("WORKFLOW", "groupHeading"), 2, 0)
    hl.addLayout(steps, 3, 0)
    hl.addLayout(rows, 4, 0)
    hl.addLayout(slots, 0, 1, 5, 1)
    hl.setColumnStretch(1, 1)

    names = sorted(p.stem for p in ICONS.glob("*.svg")) + ["no-such-icon"]
    grid = QGridLayout()
    grid.setSpacing(6)
    for i, n in enumerate(names):
        cell = QVBoxLayout()
        row = QHBoxLayout()
        for colour in (None, "accent"):
            b = QToolButton()
            b.setIcon(icon(n, colour))
            b.setIconSize(icon(n).availableSizes()[0])
            b.setToolTip(n)
            row.addWidget(b)
        cell.addLayout(row)
        t = label(n, "hintLabel")
        t.setAlignment(Qt.AlignCenter)
        cell.addWidget(t)
        grid.addLayout(cell, i // 10, i % 10)
    icons = QGroupBox("Icons")
    icons.setLayout(grid)

    central = QWidget()
    g = QGridLayout(central)
    g.setContentsMargins(16, 12, 16, 16)
    g.setSpacing(12)
    g.addWidget(buttons, 0, 0)
    g.addWidget(inputs, 0, 1)
    g.addWidget(choices, 0, 2)
    g.addWidget(views, 1, 0, 1, 2)
    g.addWidget(tabs, 1, 2)
    g.addWidget(hooks, 2, 0, 1, 3)
    g.addWidget(icons, 3, 0, 1, 3)
    win.setCentralWidget(central)
    return win


if __name__ == "__main__":
    app = QApplication(sys.argv)
    apply(app, "auto")
    w = gallery()
    w.show()
    app.exec()
