"""Help for what the user is doing: Markdown pages under help/ (general pages; tasks/<id>.md adds what a workflow
definition does not say; views/<name>.md says how to read a result view, page "view-<name>"), the page of a task
generated from its definition (with its built-in presets), a glossary shown as a popover on
dotted-underlined terms, failure messages mapped to troubleshooting entries, and the Help pane.

Links inside pages: `help:<page>[#anchor]` opens a page, `task:<workflow id>[?example]` starts a task,
`term:<slug>` shows a glossary entry. Anchors are the slugs of headings (`slug("Grid spacing")` = "grid-spacing")."""
import functools, json, re
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

HELP = Path(__file__).with_name("help")
GUIDE_DIR = Path(__file__).resolve().parent / "help"  # user-guide.md and its screenshots (user-guide/*.png)
CHAPTERS = [  # (heading on the contents page, general pages under it)
    ("Start here", ["overview", "which-task", "user-guide"]),
    ("Working with the program", ["files", "build", "sources", "presets", "queue", "results", "viewer", "looks", "measuring", "crystal", "proteins",
                                  "figures", "dusk", "scan", "potentials", "expert"]),
    ("When something goes wrong", ["problems", "glossary"])]
GENERAL = [p for _, ps in CHAPTERS for p in ps]
VIEWS = {  # result kind (results.classify, views.view_for) -> page on how to read its table or plot (help/views/)
    "charges": "view-charges", "nbo": "view-nbo", "basins": "view-basins", "critical_points": "view-critical-points",
    "fingerprint": "view-fingerprint", "tsc": "view-tsc", "bond_indices": "view-bond-indices", "eqc": "view-eqc",
    "interaction": "view-interaction", "polarizability": "view-polarizability", "bond_profile": "view-bond-profile",
    "fractal": "view-fractal", "salted_distance": "view-salted-distance", "scf": "view-scf", "log": "view-log", "xcw": "view-xcw",
    "frequencies": "view-frequencies", "pda": "view-pda", "pio": "view-pio", "igmh": "view-igmh", "table": "view-table", "reaction": "view-reaction", "scan": "view-scan"}
VIEW_CLASSES = {  # widget class of a result view -> its page, for F1 in the Results tab
    "AtomValuesView": "view-charges", "ChargesView": "view-charges", "NboView": "view-nbo", "BasinsView": "view-basins",
    "CriticalPointsView": "view-critical-points", "FingerprintView": "view-fingerprint", "TscView": "view-tsc",
    "BondIndicesView": "view-bond-indices", "EqcView": "view-eqc", "InteractionView": "view-interaction",
    "PairEnergyView": "view-interaction", "PolarizabilityView": "view-polarizability",
    "BondProfileView": "view-bond-profile", "FractalView": "view-fractal", "XcwMonitor": "view-xcw",
    "FrequenciesView": "view-frequencies", "IboView": "view-ibo", "PdaView": "view-pda", "PioView": "view-pio", "IgmhView": "view-igmh", "NocvView": "view-nocv",
    "RingsView": "view-rings", "FieldsView": "view-fields", "ForceConstantsView": "view-force-constants", "PathView": "view-reaction", "ScanView": "view-scan",
    "FukuiView": "view-table", "PointsView": "view-table",
    "RefinementView": "view-refinement",
    "CompareView": "view-refinement"}
VIEW_PAGES = list(dict.fromkeys([*VIEWS.values(), *VIEW_CLASSES.values()]))  # a view inside a log's tabs has no kind of its own
ERRORS = [  # (pattern of NoSpherA2's or the window's failure message, anchor in problems.md); first match wins
    (r"being used by another process", "a-file-is-in-use"),
    (r"No wavefunction specified", "options-in-the-wrong-order"),
    (r"SCATTERER_IDS", "a-table-cannot-be-relabelled"),
    (r"external forces: ", "the-machine-learned-potential-does-not-work"),
    (r"did not converge|unable to converge", "the-calculation-did-not-converge"),
    (r"SALTED model does not cover", "the-salted-model-does-not-know-an-element"),
    (r"keeps no reference features", "the-salted-model-cannot-be-checked"),
    (r"is missing _cell|No reflections read|CIF ends inside", "an-input-file-cannot-be-read"),
    (r"has no file for basis|needs? an ECP", "dusk-has-no-ecp-for-a-heavy-atom"),
    (r"Cartesian basis functions|cannot have multiplicity|charge and multiplicity do not fit|needs a closed shell|DUSK does not|not read by the DUSK|"
     r"NoSpherA2 has no (fitting )?basis|has no functions for|in DUSK, not available|fails in this NoSpherA2 build",
     "dusk-refuses-the-input"),
    (r"is not a NoSpherA2 library|could not be loaded: a file it needs|library was not found|Run needs the NoSpherA2 library", "the-library-was-not-found"),
    (r"working folder does not exist|-out needs a file name", "the-working-folder-is-missing"),
    (r"does not exist|Could not open|is not there", "a-file-is-missing"),
    (r"needs more values than were given", "a-setting-has-no-value"),
    (r"Unknown option|did you mean", "the-library-does-not-know-an-option"),
    (r"asym atoms is imposible|More asymmetric unit atoms|but the wavefunction atom at its position",
     "the-cif-does-not-match-the-wavefunction"),
    (r"Did not understand the task", "nothing-was-computed"),
    (r"needs orbitals", "the-density-has-no-orbitals"),
    (r"density matrix over the contracted basis|primitive-only", "this-analysis-needs-the-basis-set"),
    (r"instruction set", "the-processor-is-too-old-for-this-build"),
    (r"ANSI code page", "special-characters-in-a-file-name"),
    (r"unhandled error|malformed", "an-input-file-cannot-be-read"),  # general advice at the end of many messages: after the reasons above
    (r"stopped with code|crash", "the-run-stopped-without-a-message"),
]


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _read(name):
    p = HELP / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def sections(md):
    """{"## heading" text: body} of a Markdown text, in order; text before the first heading is under ""."""
    out, key = {"": []}, ""
    for line in md.splitlines():
        if line.startswith("## "):
            key = line[3:].strip()
            out[key] = []
        else:
            out[key].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def title(md):
    return next((l[2:].strip() for l in md.splitlines() if l.startswith("# ")), "")


@functools.cache
def glossary():
    """{slug: (term, Markdown text)} from glossary.md."""
    return {slug(k): (k, v) for k, v in sections(_read("glossary")).items() if k}


@functools.cache
def files():
    """{".ext": Markdown text} from files.md, whose headings list extensions (`## .fchk .fch`)."""
    return {e: v for k, v in sections(_read("files")).items() for e in k.split() if e.startswith(".")}


@functools.cache
def _term_pattern():
    terms = sorted((t for t, _ in glossary().values()), key=len, reverse=True)
    alt = "|".join(rf"(?i:{re.escape(t)})" if t == t.lower() else re.escape(t) for t in terms)
    return re.compile(rf"(?<![\w-])({alt})(?![\w-])") if alt else None


def link_terms(text, seen):
    """Plain text with the first mention of each glossary term (not yet in `seen`) made a term: link."""
    text = re.sub(r"([*\[\]<>`])", r"\\\1", text)
    pat = _term_pattern()
    if pat is None:
        return text

    def one(m):
        key = slug(next(t for t, _ in glossary().values() if t.lower() == m.group(1).lower()))
        if key in seen:
            return m.group(0)
        seen.add(key)
        return f"[{m.group(1)}](term:{key})"
    return pat.sub(one, text)


def option_anchor(o):
    return slug(o["label"])


def page_for(wf):
    """The help page of a task: its definition's texts, with where-from, how-to-use and problems from tasks/<id>.md."""
    from nosgui.workflow import default, source_slot  # late: workflow pulls in Qt widgets and the schema
    extra, seen, origins = sections(_read(f"tasks/{wf['id']}")), set(), files()
    L = link_terms
    md = [f"# {wf['title']}", "", L(wf["when"], seen), "",
          f"[Start this task](task:{wf['id']})" + (f" · [Try it with the example data](task:{wf['id']}?example)" if wf.get("example") else "")]
    if extra.get("In short"):
        md += ["", extra["In short"]]
    if slot := source_slot(wf):
        how = " or predicted by a SALTED model" if "salted" in slot["sources"] else ""
        md += ["", f"**Density from** in step 1: give a wavefunction file, or let the density be calculated now (DUSK){how} "
                   "from the molecule alone; [where the density comes from](help:sources) says which to choose."]
    if wf["inputs"]:
        md += ["", "## What you need"]
        for i in wf["inputs"]:
            md += ["", f"### {i['label']}", ""]
            md += [L(" ".join(x for x in (i.get("help", ""), i.get("needs", "")) if x), seen)]
            if not i.get("required"):
                md[-1] += " *Optional.*"
            where = [origins[e] for e in dict.fromkeys(i.get("ext", [])) if e in origins]
            if where:
                md += ["", "Where it comes from:", ""] + [f"- {w}" for w in dict.fromkeys(where)]
        if extra.get("Where the files come from"):
            md += ["", extra["Where the files come from"]]
    opts = wf.get("options", [])
    if opts:
        md += ["", "## Settings", "", "The defaults are sensible; change a setting when the text below says why."]
        built = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((HELP.parent / "presets" / wf["id"]).glob("*.json"))]
        if built:
            md += ["", "Ready-made settings under **Settings:** at the top of step 2 ([presets](help:presets)):", ""]
            md += [f"- **{p['name']}**: {p.get('note', '').split(' Wiki:')[0]}" for p in built]
        for o in opts:
            md += ["", f"### {o['label']}", ""]
            text = L(o.get("help", ""), seen)
            d = default(o)
            if o["type"] in ("int", "float") and d not in (None, ""):
                shown = o["min_text"] if o.get("min_text") and d == o.get("min") else f"{d:g} {o.get('unit', '')}".strip()
                text += f" Default: {shown.rstrip('.')}."
            if o.get("advanced"):
                text += " *Under Advanced settings.*"
            md.append(text)
            for c in o.get("choices", []) + o.get("items", []) + o.get("columns", []):
                md.append(f"- **{c['label']}**" + (f": {L(c['help'], seen)}" if c.get("help") else ""))
    if wf.get("outputs"):
        md += ["", "## What you get", ""]
        md += [f"- **{o['label']}**: `{o['pattern']}`" for o in wf["outputs"]]
        md += ["", "`{wfn.stem}` stands for the name of the wavefunction file without its extension (`{xyz.stem}`: of the "
                   "molecule's), `*` for a number. "
                   "The files are written in the working folder (the folder of the first input) and listed in the "
                   "Project tree when the job ends."]
    if extra.get("Using the results"):
        md += ["", "## Using the results", "", extra["Using the results"]]
    md += ["", "## Common problems", ""]
    if extra.get("Common problems"):
        md += [extra["Common problems"], ""]
    md += ["If the job failed, the red message above the 3D view says why, and its *What does this mean?* opens the "
           "matching entry of [When something goes wrong](help:problems)."]
    if wf.get("next"):
        md += ["", "## What next", ""] + [f"- [{n['text']}](task:{n['workflow']})" for n in wf["next"]]
    return "\n".join(md) + "\n"


def _view_md(page):
    return _read(f"views/{page.removeprefix('view-')}")


def contents(workflows):
    from nosgui.start import GROUPS
    md = ["# Help", "", "Press **F1** anywhere for help on what you are doing. Underlined terms "
          "explain themselves when you point at them."]
    link = lambda p, md_: f"- [{title(md_) or p}](help:{p})"
    for head, ps in CHAPTERS[:2]:
        md += ["", f"## {head}", ""] + [link(p, _read(p)) for p in ps]
    md += ["", "## Reading the results", ""] + [link(p, _view_md(p)) for p in VIEW_PAGES]
    for g in GROUPS:
        wfs = sorted((w for w in workflows if w["group"] == g), key=lambda w: w["order"])
        if wfs:
            md += ["", f"## Tasks: {g}", ""] + [f"- [{w['title']}](help:{w['id']})" for w in wfs]
    for head, ps in CHAPTERS[2:]:
        md += ["", f"## {head}", ""] + [link(p, _read(p)) for p in ps]
    return "\n".join(md) + "\n"


def pages(workflows):
    """{page name: Markdown} for every page."""
    out = {"index": contents(workflows)}
    out.update({p: _read(p) for p in GENERAL})
    out.update({p: _view_md(p) for p in VIEW_PAGES})
    out.update({w["id"]: page_for(w) for w in workflows})
    return out


def shortcut_table(pairs):
    """Markdown table of (key, what it does) pairs, e.g. SceneView.shortcuts()."""
    return "\n| Key or mouse | Does |\n| --- | --- |\n" + "".join(f"| {k} | {t} |\n" for k, t in pairs)


def for_error(message):
    """The troubleshooting entry for a failure message: "problems#<anchor>", or None."""
    for pat, anchor in ERRORS:
        if message and re.search(pat, message, re.I):
            return f"problems#{anchor}"
    return None


def search(all_pages, query):
    """[(page, anchor, label, snippet)] of the sections that contain every word of the query."""
    words = query.lower().split()
    out = []
    for name, md in all_pages.items():
        page = title(md) or name
        for head, body in sections(md).items():
            text = f"{head}\n{body}".lower()
            if words and all(w in text for w in words):
                plain = re.sub(r"\]\([^)]*\)|[\[\]*`#]", "", body)
                at = plain.lower().find(words[0])
                snippet = plain[max(0, at - 40):at + 80].replace("\n", " ").strip()
                out.append((name, slug(head), f"{page} › {head}" if head else page, snippet))
    return out


def context(w):
    """(page, anchor) for a focused widget: its task and setting, the 3D view, the results, the start page."""
    from nosgui.workflow import WorkflowPanel
    key = anchor = None
    while w is not None:
        name = w.objectName()
        if key is None and name.startswith("option_"):
            key = name[7:]
        if key is None and hasattr(w, "spec") and name == "inputSlot":
            anchor = slug(w.spec["label"])
        if isinstance(w, WorkflowPanel):
            o = w.opts.get(key)
            return w.wf["id"], option_anchor(o) if o else anchor
        cls = type(w).__name__
        if cls in VIEW_CLASSES:
            return VIEW_CLASSES[cls], None
        if cls == "DuskPanel":
            return ("scan" if w.guided else "dusk"), None
        if cls == "Builder":
            return "build", None
        if cls in ("SceneView", "CubeViewer") or name == "emptyScene":
            return "viewer", None
        if cls == "ProjectTree" or name in ("bottomDock", "projectDock"):
            return "results", None
        if cls == "FlagForm":
            return "expert", None
        if cls == "StartPage":
            return "overview", None
        w = w.parentWidget()
    return "overview", None


class PageText(QtWidgets.QTextBrowser):
    """The text of a page; the line at the top stays there when another width breaks the lines anew."""
    place = None  # (position in the text, its y) at the top, until the text is laid out anew; show_page drops it

    def resizeEvent(self, e):
        if self.place is None and self.verticalScrollBar().value():
            c = self.cursorForPosition(QtCore.QPoint(0, 0))
            self.place = c.position(), self.cursorRect(c).top()
            QtCore.QTimer.singleShot(0, self, self._back)  # after HelpPane.resizeEvent, which sets the text again
        super().resizeEvent(e)

    def _back(self):
        if self.place is not None:
            (at, y), self.place = self.place, None
            c, bar = QtGui.QTextCursor(self.document()), self.verticalScrollBar()
            c.setPosition(min(at, self.document().characterCount() - 1))
            bar.setValue(bar.value() + self.cursorRect(c).top() - y)


class HelpPane(QtWidgets.QWidget):
    """Back, Contents, a search box over every page, and the page itself."""
    taskRequested = QtCore.Signal(str, bool)  # workflow id, with the example

    def __init__(self, workflows, parent=None):
        super().__init__(parent)
        self.pages, self.history, self.current = pages(workflows), [], ("", None)
        self.back = QtWidgets.QToolButton(text="‹", autoRaise=True, toolTip="Back")
        self.back.setAccessibleName("Back to the previous help page")
        self.home = QtWidgets.QToolButton(text="Contents", autoRaise=True)
        self.find = QtWidgets.QLineEdit(placeholderText="Search help, e.g. Hirshfeld", clearButtonEnabled=True)
        self.find.setAccessibleName("Search help")
        self.hits = QtWidgets.QListWidget(visible=False, objectName="helpHits")
        self.hits.setAccessibleName("Search results")
        self.text = PageText(openLinks=False, objectName="helpText")
        self.text.setAccessibleName("Help page")
        self.text.setSearchPaths([str(GUIDE_DIR)])
        top = QtWidgets.QHBoxLayout()
        for w in (self.back, self.home):
            top.addWidget(w)
        top.addWidget(self.find, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addWidget(self.hits, 1)
        lay.addWidget(self.text, 3)
        self.back.clicked.connect(self.go_back)
        self.home.clicked.connect(lambda: self.show_page("index"))
        self.find.textChanged.connect(self._search)
        self.find.returnPressed.connect(lambda: self.hits.count() and self._hit(self.hits.item(0)))
        self.hits.itemActivated.connect(self._hit)
        self.hits.itemClicked.connect(self._hit)
        self.text.anchorClicked.connect(self.open_link)
        self.text.highlighted.connect(lambda url: self._term(url, QtGui.QCursor.pos()))
        from nosgui import theme
        theme.changed.connect(lambda *_: self.show_page(*self.current, remember=False))  # code background follows
        self.show_page("overview")

    def add_text(self, page, md):
        """Appends generated text (e.g. the 3D view's shortcut table) to a page."""
        self.pages[page] = self.pages.get(page, "") + "\n" + md
        if self.current[0] == page:
            self.show_page(*self.current, remember=False)

    def show_page(self, page, anchor=None, remember=True):
        if page not in self.pages:
            return False
        if remember and self.current[0] and self.current != (page, anchor):
            self.history.append((*self.current, self.text.verticalScrollBar().value()))
        self.current, self.text.place = (page, anchor), None
        self._set(self.pages[page])
        self.back.setEnabled(bool(self.history))
        if anchor:
            self.scroll_to(anchor)
            QtCore.QTimer.singleShot(0, lambda: self.current == (page, anchor) and self.scroll_to(anchor))  # after a dock opened and reflowed the text
        else:
            self.text.verticalScrollBar().setValue(0)
        return True

    def go_back(self):
        if self.history:
            page, _, at = self.history.pop()
            self.show_page(page, remember=False)  # where it was read, not the page's or the heading's start
            self.text.verticalScrollBar().setValue(at)
        self.back.setEnabled(bool(self.history))

    def scroll_to(self, anchor):
        doc = self.text.document()
        b = doc.begin()
        while b.isValid():
            if b.blockFormat().headingLevel() and slug(b.text()) == anchor:
                c = QtGui.QTextCursor(b)
                self.text.setTextCursor(c)
                y = int(doc.documentLayout().blockBoundingRect(b).top())
                self.text.verticalScrollBar().setValue(y)
                return True
            b = b.next()
        return False

    def links(self):
        """Every link target of the page shown."""
        out, b = [], self.text.document().begin()
        while b.isValid():
            it = b.begin()
            while not it.atEnd():
                if href := it.fragment().charFormat().anchorHref():
                    out.append(href)
                it += 1
            b = b.next()
        return out

    def _decorate(self):
        """Headings sized for a side pane, code in the theme's monospace at body size, terms dotted-underlined in the
        text colour."""
        from nosgui.theme import tokens
        doc = self.text.document()
        mono = QtGui.QTextCharFormat()
        mono.setFontFamilies([f.strip(' "') for f in tokens()["font_mono"].split(",")])
        mono.setFontPointSize(self.text.font().pointSizeF() * 0.95)
        mono.setBackground(QtGui.QColor(tokens()["surface_alt"]))
        b = doc.begin()
        while b.isValid():
            if level := b.blockFormat().headingLevel():
                c, h = QtGui.QTextCursor(b), QtGui.QTextCharFormat()
                c.select(QtGui.QTextCursor.BlockUnderCursor)
                h.setProperty(QtGui.QTextFormat.FontSizeAdjustment, {1: 2, 2: 1}.get(level, 0))  # Qt's: 3, 2, 1
                c.mergeCharFormat(h)
            it = b.begin()
            while not it.atEnd():
                f = it.fragment()
                fmt = f.charFormat()
                c = QtGui.QTextCursor(doc)
                c.setPosition(f.position())
                c.setPosition(f.position() + f.length(), QtGui.QTextCursor.KeepAnchor)
                if fmt.fontFixedPitch():
                    c.mergeCharFormat(mono)
                elif fmt.anchorHref().startswith("term:"):
                    t = QtGui.QTextCharFormat()
                    t.setUnderlineStyle(QtGui.QTextCharFormat.DotLine)
                    t.setForeground(self.palette().text())
                    c.mergeCharFormat(t)
                it += 1
            b = b.next()

    def _image_path(self, name):
        return next((str(Path(p) / name) for p in self.text.searchPaths() if (Path(p) / name).is_file()), name)

    def _set(self, md):
        """Markdown into the browser; pictures no wider than the pane (set on the document: an HTML round trip loses
        the code font)."""
        # pictures that are not there (an installed copy, or not made yet by tools/make_guide.py) are left out
        md = re.sub(r"!\[[^\]]*\]\(([^)]*)\)", lambda m: m.group(0) if Path(self._image_path(m.group(1))).is_file() else "", md)
        self.text.setMarkdown(md)
        if "![" in md:
            width = max(160, self.text.viewport().width() - 90)  # room for a list's indent
            doc, b = self.text.document(), self.text.document().begin()
            while b.isValid():
                it = b.begin()
                while not it.atEnd():
                    f = it.fragment()
                    if f.charFormat().isImageFormat():
                        im = f.charFormat().toImageFormat()
                        w = QtGui.QImageReader(self._image_path(im.name())).size().width()
                        im.setWidth(min(width, w) if w > 0 else width)
                        im.clearProperty(QtGui.QTextFormat.ImageHeight)  # keeps the aspect
                        c = QtGui.QTextCursor(doc)
                        c.setPosition(f.position())
                        c.setPosition(f.position() + f.length(), QtGui.QTextCursor.KeepAnchor)
                        c.setCharFormat(im)
                    it += 1
                b = b.next()
        self._decorate()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if "![" in self.pages.get(self.current[0], "") and self.text.searchPaths():
            self._set(self.pages[self.current[0]])  # pictures as wide as the page; PageText finds the place again

    def open_link(self, url):
        s = url.toString()
        if s.startswith("help:"):
            page, _, anchor = s[5:].partition("#")
            self.show_page(page or self.current[0], anchor or None)
        elif s.startswith("task:"):
            wid, _, q = s[5:].partition("?")
            self.taskRequested.emit(wid, q == "example")
        elif s.startswith("term:"):
            r = self.text.cursorRect()
            self._term(url, self.text.viewport().mapToGlobal(r.bottomLeft()))
        elif s.startswith("#"):
            self.scroll_to(s[1:])
        elif url.scheme() in ("http", "https", "file"):
            QtGui.QDesktopServices.openUrl(url)

    def _term(self, url, pos):
        s = url.toString()
        if not s.startswith("term:"):
            return QtWidgets.QToolTip.hideText()
        term, md = glossary().get(s[5:], (s[5:], "Not in the glossary."))
        doc = QtGui.QTextDocument()
        doc.setMarkdown(f"**{term}**\n\n{md}")
        QtWidgets.QToolTip.showText(pos, doc.toHtml(), self.text)

    def _search(self, q):
        self.hits.clear()
        for page, anchor, label, snippet in search(self.pages, q)[:40] if len(q.strip()) > 1 else []:
            it = QtWidgets.QListWidgetItem(label)
            it.setToolTip(snippet)
            it.setData(QtCore.Qt.UserRole, (page, anchor))
            self.hits.addItem(it)
        self.hits.setVisible(bool(q.strip()))
        if q.strip() and not self.hits.count():
            self.hits.addItem("Nothing found. Try one word, e.g. “charge”.")

    def _hit(self, it):
        if target := it.data(QtCore.Qt.UserRole):
            self.show_page(*target)
