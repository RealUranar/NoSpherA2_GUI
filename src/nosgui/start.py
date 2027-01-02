"""Start page: what can I do here and what do I need for it, one click into a workflow."""
import re, time
from pathlib import Path
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)
from nosgui.workflow import source_slot

GROUPS = ["Refinement", "Maps and surfaces", "Analysis", "Tools"]
CARD_MIN = 300   # px per card column
NARROW_RECENT = 3  # recent entries shown when that column sits above them
SIDE = 280       # px of the drop/recent column when it sits beside the cards
# The examples gallery: one picture per kind of data. "task": that task's bundled example is run here and its
# display plan draws the result; "folder" + "file": a bundled file opened as it is ("show": the crystal view).
GALLERY = [
    {"id": "density", "title": "Electron density", "task": "maps", "icon": "isosurface",
     "summary": "The density of an epoxide as an isosurface, computed here in seconds."},
    {"id": "esp", "title": "ESP on the density", "task": "esp_surface", "icon": "surface",
     "summary": "The electrostatic potential painted on the molecular surface. Runs a short calculation."},
    {"id": "nci", "title": "Non-covalent interactions", "task": "nci", "icon": "isosurface",
     "summary": "The NCI surfaces between a molecule and its neighbours."},
    {"id": "hirshfeld", "title": "Hirshfeld surface", "task": "hirshfeld_surface", "icon": "surface",
     "summary": "The surface of a molecule in its crystal, with the fingerprint plot."},
    {"id": "critical", "title": "Critical points", "task": "basins", "icon": "analysis",
     "summary": "Bond, ring and cage critical points of the density (QTAIM)."},
    {"id": "packing", "title": "Crystal packing", "folder": "epoxide", "file": "epoxide.cif", "show": "packing",
     "icon": "molecule",
     "summary": "A CIF as packed unit cells. Opens at once: nothing is computed."},
    {"id": "residual", "title": "Residual density map", "folder": "sucrose_residual", "file": "sucrose_diff.cube",
     "icon": "maps",
     "summary": "A difference map of sucrose from its cube file. Opens at once."},
    {"id": "reaction", "title": "Reaction path", "folder": "reaction_path", "file": "vinylalcohol.path.json", "icon": "chart",
     "summary": "Vinyl alcohol to acetaldehyde: energy profile, transition states and the path as an animation. Opens at once."},
]


def _icon(name):
    try:
        from nosgui.theme import icon
        return icon(name)
    except Exception:  # theme module not there yet, or no such icon: page works without icons
        return None


def needs(wf):
    """What a task always needs (not inputs needed only under a show_if); a density slot with "sources" says it can be
    made here. The definition's own "needs" goes first."""
    if wf.get("needs"):
        return wf["needs"]
    slot = source_slot(wf)
    text = ", ".join(i["label"] for i in wf.get("inputs", []) if i.get("required") is True and i is not slot
                     and not i.get("show_if"))
    if slot:
        how = "calculated here (DUSK)" + (" or predicted (SALTED)" if "salted" in slot["sources"] else "")
        note = f"{slot['label'].lower()} from a file, or {how} from the molecule (.xyz)"
        text = f"{text}; the {note}" if text else f"a {note}"
    return text


def ago(t, now=None):
    s = max(0, int((now or time.time()) - t))
    for unit, n in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= n:
            k = s // n
            return f"{k} {unit}{'s' if k > 1 else ''} ago"
    return "just now"


def heading(text, scale=1.2, name="groupHeading"):
    h = QLabel(text, objectName=name)
    f = h.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() * scale)
    h.setFont(f)
    return h


def link(text):
    b = QPushButton(text)
    b.setProperty("link", True)
    b.setFlat(True)
    b.setCursor(Qt.PointingHandCursor)
    pal = b.palette()
    pal.setColor(QPalette.ButtonText, pal.color(QPalette.Link))
    b.setPalette(pal)
    return b


class Card(QFrame):
    activated = Signal()
    nav = Signal(int)   # Qt key of an arrow; the scroll area would eat it otherwise

    def __init__(self, wf):
        super().__init__()
        self.wf = wf
        self.shown = True   # search match; isHidden() is also true before the card has a parent
        self.setObjectName("card")
        self.setFrameShape(QFrame.StyledPanel)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)  # grows with its wrapped text, never clips
        title = heading(wf["title"], 1.1, "cardTitle")
        title.setWordWrap(True)
        text = QLabel(wf["summary"], objectName="cardText", wordWrap=True)
        head = QHBoxLayout()
        ic = _icon(wf.get("icon")) if wf.get("icon") else None
        if ic is not None:
            pic = QLabel()
            pic.setPixmap(ic.pixmap(24, 24))
            head.addWidget(pic)
        head.addWidget(title, 1)
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(text)
        n = needs(wf)
        foot = QHBoxLayout()
        if n:
            hint = QLabel(f"Needs: {n}", objectName="hintLabel", wordWrap=True)
            foot.addWidget(hint, 1)
        else:
            foot.addStretch(1)
        self.example = None
        if wf.get("example"):
            self.example = link("Try example")
            self.example.setFocusPolicy(Qt.TabFocus)
            self.example.setAccessibleName(f"Try example: {wf['title']}")
            foot.addWidget(self.example, 0, Qt.AlignBottom)
        lay.addLayout(foot)
        for label in (l for l in self.findChildren(QLabel) if l.wordWrap()):
            label.setMinimumWidth(60)  # QLabel's own minimum for wrapped text (~160 px) would widen a narrow panel
        self.setAccessibleName(wf["title"])
        self.setAccessibleDescription(f"{wf['summary']}" + (f" Needs {n}." if n else ""))
        self.setToolTip(self.accessibleDescription())

    def matches(self, q):
        """Every word typed starts a word of the title, the summary, the keywords or the file types the task reads."""
        hay = " ".join([self.wf["title"], self.wf["summary"], *self.wf.get("keywords", []),
                        *(e for i in self.wf["inputs"] for e in i.get("ext", []))]).lower()
        return all(re.search(r"(?<![^\W_])" + re.escape(w), hay) for w in q.lower().split())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.activated.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.activated.emit()
        elif e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.nav.emit(e.key())
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.hasFocus():  # visible focus ring whatever the style sheet does
            p = QPainter(self)
            p.setPen(QPen(self.palette().highlight().color(), 2))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 4, 4)


class DropZone(QLabel):
    dropped = Signal(str)

    def __init__(self):
        super().__init__("Drop a wavefunction, structure, cube or result file here to look at it",
                         objectName="dropZone", wordWrap=True, alignment=Qt.AlignCenter)
        self.setFrameShape(QFrame.StyledPanel)
        self.setFrameShadow(QFrame.Sunken)
        self.setMinimumHeight(90)
        self.setAcceptDrops(True)
        self.setAccessibleName("Open a file by dropping it here")

    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.dropped.emit(u.toLocalFile())
        e.acceptProposedAction()


class Recent(QListWidget):
    def viewportSizeHint(self):  # Qt leaves the spacing between the rows out: the last ones would be cut
        return super().viewportSizeHint() + QSize(0, 2 * self.spacing() * self.count())


class StartPage(QWidget):
    workflowChosen = Signal(str)
    exampleChosen = Signal(str)
    galleryChosen = Signal(str)  # id of a GALLERY entry
    fileOpened = Signal(str)
    recentChosen = Signal(dict)
    expertRequested = Signal()
    guideRequested = Signal()
    whichTaskRequested = Signal()

    def __init__(self, workflows, recent=()):
        super().__init__()
        self.cols, self.beside, self.entries = 0, None, ()  # beside: the files stand beside the cards, not above them
        head = heading("Welcome to NoSpherA2", 1.6, "")
        head.setWordWrap(True)
        intro = QLabel("Pick what you want to do. Each task walks you through the files and settings it needs.",
                       wordWrap=True)
        self.search = QLineEdit(placeholderText="Search tasks, e.g. Hirshfeld, ESP, topology", clearButtonEnabled=True)
        self.search.setAccessibleName("Search tasks")
        self.search.textChanged.connect(self._filter)

        self.nomatch = QWidget()
        nm = QHBoxLayout(self.nomatch)
        nm.setContentsMargins(0, 0, 0, 0)
        nm.addWidget(QLabel("No task matches. Look it up under", objectName="hintLabel"))
        for text, sig in (("Which task do I need?", self.whichTaskRequested), ("All options (expert)", self.expertRequested)):
            b = link(text)
            b.clicked.connect(sig)
            nm.addWidget(b)
        nm.addStretch(1)
        self.nomatch.hide()

        cards_col = QVBoxLayout()
        cards_col.setSpacing(8)
        self.cards, self.sections = [], []
        for g in GROUPS + sorted({w["group"] for w in workflows} - set(GROUPS)):
            wfs = sorted((w for w in workflows if w["group"] == g), key=lambda w: w["order"])
            if not wfs:
                continue
            h = heading(g)
            grid = QGridLayout()
            grid.setSpacing(10)
            cards = []
            for w in wfs:
                c = Card(w)
                c.activated.connect(lambda i=w["id"]: self.workflowChosen.emit(i))
                c.nav.connect(lambda key, c=c: self._nav(c, key))
                if c.example:
                    c.example.clicked.connect(lambda _=False, i=w["id"]: self.exampleChosen.emit(i))
                cards.append(c)
            cards_col.addSpacing(6)
            cards_col.addWidget(h)
            cards_col.addLayout(grid)
            self.sections.append((h, grid, cards))
            self.cards += cards
        self.gallery = [Card({**g, "inputs": []}) for g in GALLERY]  # not tasks: not among self.cards
        for c, g in zip(self.gallery, GALLERY):
            c.setAccessibleName(f"Example: {g['title']}")
            c.activated.connect(lambda i=g["id"]: self.galleryChosen.emit(i))
        self.gallery_heading, grid = heading("Examples to look at"), QGridLayout()
        grid.setSpacing(10)
        cards_col.addSpacing(6)
        cards_col.addWidget(self.gallery_heading)
        cards_col.addLayout(grid)
        self.gallery_section = (self.gallery_heading, grid, self.gallery)  # placed like a group; not searched
        cards_col.addStretch(1)

        side = QVBoxLayout()
        side.addWidget(heading("Open a file"))
        self.drop = DropZone()
        self.drop.dropped.connect(self.fileOpened)
        side.addWidget(self.drop)
        side.addSpacing(8)
        self.recent_heading = heading("Recent")
        side.addWidget(self.recent_heading)
        self.recent = Recent()
        self.recent.setAccessibleName("Recent jobs and files")
        self.recent.setFrameShape(QFrame.NoFrame)
        self.recent.setSpacing(3)
        self.recent.setSizeAdjustPolicy(QListWidget.AdjustToContents)
        self.recent.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent.itemClicked.connect(lambda it: self.recentChosen.emit(it.data(Qt.UserRole)))
        # Enter; a double-click's activation would choose the item a second time after its click
        self.recent.itemActivated.connect(lambda it: QApplication.mouseButtons() == Qt.NoButton
                                          and self.recentChosen.emit(it.data(Qt.UserRole)))
        side.addWidget(self.recent)
        side.addSpacing(8)
        for text, sig in (("All options (expert)", self.expertRequested), ("Getting started guide", self.guideRequested)):
            b = link(text)
            b.clicked.connect(sig)
            side.addWidget(b, 0, Qt.AlignLeft)
        side.addStretch(1)
        self.side = QWidget()
        self.side.setLayout(side)
        self.side.layout().setContentsMargins(0, 0, 0, 0)

        self.body = QBoxLayout(QBoxLayout.LeftToRight)
        self.body.setSpacing(24)
        self.body.addLayout(cards_col, 1)
        self.body.addWidget(self.side)

        inner = QWidget()
        top = QVBoxLayout(inner)
        top.setContentsMargins(20, 16, 20, 16)
        top.addWidget(head)
        top.addWidget(intro)
        top.addSpacing(4)
        top.addWidget(self.search)
        top.addWidget(self.nomatch)
        top.addLayout(self.body, 1)
        self.scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(inner)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.scroll)
        self.set_recent(recent)
        self._reflow(self.width())

    def set_recent(self, recent):
        self.entries = recent
        self.recent.clear()
        for r in recent if self.beside else recent[:NARROW_RECENT]:
            it = QListWidgetItem(f"{r['title']}\n{Path(r['path']).name} · {ago(r['time'])}")
            it.setToolTip(str(r["path"]))
            it.setData(Qt.UserRole, dict(r))
            self.recent.addItem(it)
        self.recent.setVisible(bool(recent))
        self.recent_heading.setVisible(bool(recent))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow(e.size().width())

    def _reflow(self, width):
        beside = width >= 2 * CARD_MIN + SIDE + 80
        self.body.setDirection(QBoxLayout.LeftToRight if beside else QBoxLayout.BottomToTop)  # narrow: files above the cards, and short
        self.drop.setMinimumHeight(90 if beside else 44)
        if beside != self.beside:
            self.beside = beside
            self.set_recent(self.entries)
        self.side.setFixedWidth(SIDE) if beside else self.side.setMaximumWidth(16777215)
        self.side.setMinimumWidth(SIDE if beside else 0)
        avail = width - 60 - (SIDE + 24 if beside else 0)
        cols = max(1, min(3, avail // CARD_MIN))
        if cols == self.cols:
            return
        self.cols = cols
        self._place()

    def _place(self):
        for _, grid, cards in (*self.sections, self.gallery_section):
            for c in cards:
                grid.removeWidget(c)
            shown = [c for c in cards if c.shown]
            for k, c in enumerate(shown):
                grid.addWidget(c, k // self.cols, k % self.cols)
            for c in cards:  # last: shown before it is in the page, a card is a window of its own
                c.setVisible(c.shown)
            for k in range(3):
                grid.setColumnStretch(k, 1 if k < self.cols else 0)

    def _filter(self, q):
        for c in self.cards:
            c.shown = c.matches(q)
        for c in self.gallery:  # a search is for a task: the examples step aside
            c.shown = not q.strip()
        self.gallery_heading.setHidden(bool(q.strip()))
        for h, _, cards in self.sections:
            h.setHidden(not any(c.shown for c in cards))
        self.nomatch.setVisible(not any(c.shown for c in self.cards))
        self._place()

    def _nav(self, card, key):
        # shortcut: Up/Down step by the column count through all groups, not by geometry; fine for 1-3 columns
        shown = [c for c in self.cards if c.shown]
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.cols, Qt.Key_Down: self.cols}[key]
        nxt = shown[max(0, min(len(shown) - 1, shown.index(card) + step))]
        nxt.setFocus(Qt.TabFocusReason)
        self.scroll.ensureWidgetVisible(nxt)
