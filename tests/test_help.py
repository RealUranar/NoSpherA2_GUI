import os, re, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
import pyvista as pv
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
from test_worker import DLL

from nosgui import help as H
from nosgui.results import error_summary
from nosgui.workflow import load_workflows

pv.OFF_SCREEN = True
DATA = Path(__file__).parent / "data"


@pytest.fixture
def main(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", None)
    yield w
    w.close()


def broken_links(pane, page, workflows):
    pane.show_page(page)
    bad = []
    for link in pane.links():
        kind, _, rest = link.partition(":")
        target, _, anchor = rest.partition("#")
        if kind == "help":
            if (target or page) not in pane.pages:
                bad.append(link)
            elif anchor and not (pane.show_page(target or page) and pane.scroll_to(anchor)):
                bad.append(link)
            pane.show_page(page)
        elif kind == "task":
            bad += [] if target.split("?")[0] in workflows | {"dusk", "scan"} else [link]
        elif kind == "term":
            bad += [] if target in H.glossary() else [link]
        else:
            bad.append(link)
    return bad


def test_every_page_renders_without_unresolved_links():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    wfs = load_workflows()
    pane = H.HelpPane(wfs)
    ids = {w["id"] for w in wfs}
    assert ids <= set(pane.pages) and set(H.GENERAL) <= set(pane.pages)
    for page in pane.pages:
        assert pane.show_page(page) and (shown := pane.text.toPlainText()).strip(), page
        if heads := re.findall(r"(?m)^## ([\w ,]+)$", pane.pages[page] if isinstance(pane.pages[page], str) else ""):
            assert heads[-1] in shown, (page, heads[-1])  # an unescaped <tag> in the text swallows all after it
        assert not broken_links(pane, page, ids), (page, broken_links(pane, page, ids))


def test_task_page_is_made_from_the_definition():
    wf = next(w for w in load_workflows() if w["id"] == "maps")
    md = H.page_for(wf)
    assert wf["title"] in md and "### Grid spacing" in md and "Default: 0.1 Å" in md
    assert "olex2/Wfn_job" in md  # where a .gbw comes from, from files.md
    assert "## Using the results" in md and "(task:basins)" in md  # tasks/maps.md and the definition's "next"


def test_terms_are_dotted_and_explain_themselves():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    pane = H.HelpPane(load_workflows())
    pane.show_page("overview")
    it, styles = pane.text.document().begin(), set()
    while it.isValid():
        frag = it.begin()
        while not frag.atEnd():
            f = frag.fragment().charFormat()
            if f.anchorHref().startswith("term:"):
                styles.add(f.underlineStyle())
            frag += 1
        it = it.next()
    assert styles == {QtGui.QTextCharFormat.DotLine}
    assert "Hirshfeld" in H.glossary()["har"][1]


@pytest.mark.parametrize("log, entry", [("error_cif.log", "the-cif-does-not-match-the-wavefunction"),
                                        ("error_missing_wfn.log", "a-file-is-missing"),
                                        ("error_needs_values.log", "a-setting-has-no-value"),
                                        ("error_unknown_option.log", "the-library-does-not-know-an-option")])
def test_failure_messages_map_to_entries(log, entry):
    msg = error_summary((DATA / log).read_text(errors="replace"))
    assert H.for_error(msg) == f"problems#{entry}"
    assert any(H.slug(h) == entry for h in H.sections(H._read("problems")))


def test_every_sample_error_log_is_explained():
    for log in DATA.glob("error_*.log"):
        assert H.for_error(error_summary(log.read_text(errors="replace"))), log.name


@pytest.mark.parametrize("message, entry", [  # wiki Troubleshooting, DUSK and the window's own messages
    ("Did not understand the task to perform!", "nothing-was-computed"),
    ("The CIF notcif.cif is missing _cell_length_a, _cell_length_b!", "an-input-file-cannot-be-read"),
    ("No reflections read from empty.hkl", "an-input-file-cannot-be-read"),
    ("ELF needs orbitals", "the-density-has-no-orbitals"),
    ("Can only write a .47 file when a contracted basis set is present. A primitive-only source", "this-analysis-needs-the-basis-set"),
    ("No wavefunction specified", "options-in-the-wrong-order"),
    ("Could not convert SCATTERER_IDS to labels: x", "a-table-cannot-be-relabelled"),
    ("CIF ends inside an atom loop row, last line: H10", "an-input-file-cannot-be-read"),
    ("***SCF did not converge***", "the-calculation-did-not-converge"),
    ("NoSpherA2 stopped with an unhandled error: JsonBasisReader file stream: bad", "an-input-file-cannot-be-read"),
    ("remove: The process cannot access the file because it is being used by another process", "a-file-is-in-use"),
    ("-occ: DUSK has no file for basis def2-svp, so the ECP of its atoms beyond Kr is not known", "dusk-has-no-ecp-for-a-heavy-atom"),
    ("18 electrons cannot have multiplicity 2: an even count needs an odd multiplicity", "dusk-refuses-the-input"),
    ("-occ: charge and multiplicity do not fit the number of electrons", "dusk-refuses-the-input"),
    ("-occ: key 'scf.xdm' of w.toml is not read by the DUSK driver", "dusk-refuses-the-input"),
    ('-occ: method = "df-ccsd" needs density-fitted correlation in DUSK, not available yet', "dusk-refuses-the-input"),
    ("-occ: the DUSK SCF of w.toml did not converge in 100 iterations", "the-calculation-did-not-converge"),
    ("The SALTED model does not cover every atom of mecl.xyz", "the-salted-model-does-not-know-an-element"),
    ("The NoSpherA2 library was not found, so tasks cannot run yet.", "the-library-was-not-found"),
    ("-occ: external forces: the program has ended", "the-machine-learned-potential-does-not-work"),
    ("The working folder does not exist: D:/x", "the-working-folder-is-missing"),
    ("NoSpherA2 stopped with code 3; the last lines of the log may say why.", "the-run-stopped-without-a-message"),
    ("NoSpherA2 cannot take this argument (characters outside the ANSI code page)", "special-characters-in-a-file-name")])
def test_common_messages_map_to_entries(message, entry):
    assert H.for_error(message) == f"problems#{entry}"


def test_every_result_view_has_a_page():
    import inspect, re
    from nosgui import reaction_view, views, xcw_monitor
    kinds = set(re.findall(r'kind == "(\w+)"', inspect.getsource(views.view_for)))
    assert kinds == set(H.VIEWS), kinds ^ set(H.VIEWS)
    assert set(H.VIEW_CLASSES) <= {n for m in (views, xcw_monitor, reaction_view) for n, c in vars(m).items() if isinstance(c, type)}
    all_pages = H.pages(load_workflows())
    for page in set(H.VIEWS.values()) | set(H.VIEW_CLASSES.values()):
        assert H.title(all_pages[page]), page


def test_every_task_page_answers_a_new_users_questions():
    """When to use it, what you get and what to do with it, and its common problems, for every task."""
    for wf in load_workflows():
        md = H.page_for(wf)
        heads = set(H.sections(md))
        assert {"Using the results", "Common problems"} <= heads, wf["id"]
        assert H.sections(H._read(f"tasks/{wf['id']}")).get("Common problems", "").count("\n- ") >= 1, wf["id"]


def test_the_decision_page_reaches_every_task():
    md = H._read("which-task")
    linked = set(re.findall(r"\(task:([\w]+)", md))
    assert {w["id"] for w in load_workflows()} | {"dusk", "scan"} == linked
    assert "## I have no wavefunction yet" in md and "I have disorder" in md


@pytest.mark.parametrize("words, page", [("ellipsoid", "crystal"), ("preset", "presets"),
                                         ("lattice energy", "view-interaction"), ("delocalisation index", "view-basins")])
def test_search_finds_new_topics(words, page):
    assert page in {h[0] for h in H.search(H.pages(load_workflows()), words)}


def test_contents_lists_every_page():
    all_pages = H.pages(load_workflows())
    linked = set(re.findall(r"\(help:([\w-]+)\)", all_pages["index"]))
    assert set(all_pages) - {"index"} == linked


def test_f1_on_a_result_table_opens_how_to_read_it(main):
    main.show()
    main.open_path(DATA / "json" / "epoxide.basins.json")
    page = main.results.stack.currentWidget()
    table = next(t for t in page.findChildren(QtWidgets.QTableView) if t.isVisibleTo(page))
    assert H.context(table)[0] in ("view-basins", "view-critical-points")


def test_missing_screenshots_are_left_out():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    pane = H.HelpPane([])
    pane.add_text("overview", "![not made yet](user-guide/no-such-shot.png)")
    pane.show_page("overview")
    assert "no-such-shot" not in pane.text.toHtml()


# ---- tools/make_guide.py: what can be checked without a desktop
def _make_guide():
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_guide", Path(__file__).parents[1] / "tools" / "make_guide.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_make_guide_arguments(tmp_path):
    G = _make_guide()
    a = G.parse_args([])
    assert a.only == [n for n, _ in G.SHOTS] and a.out == G.IMAGES and not a.text
    a = G.parse_args(["--only", "dusk, open", "--out", str(tmp_path)])
    assert a.only == ["dusk", "open"] and a.out == tmp_path
    with pytest.raises(SystemExit):
        G.parse_args(["--only", "nope"])
    import subprocess, sys
    r = subprocess.run([sys.executable, "tools/make_guide.py", "--help"], cwd=Path(__file__).parents[1],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "--only" in r.stdout


def test_make_guide_lists_exactly_the_guides_pictures():
    G = _make_guide()
    names = [n for n, _ in G.SHOTS]
    used = re.findall(r"!\[[^\]]*\]\(user-guide/([\w-]+)\.png\)", G.GUIDE.read_text(encoding="utf-8"))
    assert len(names) == len(set(names)) and sorted(used) == sorted(names)
    assert set(G.PREPARE) == set(names)
    assert G.GUIDE.read_bytes() == G.PACKAGED.read_bytes()  # line ends too: --text copies it byte for byte
    assert sorted(p.stem for p in (G.PACKAGED.parent / "user-guide").glob("*.png")) == sorted(names)  # in the package


def test_make_guide_state_machine_offscreen(tmp_path, monkeypatch):
    """Every screenshot's preparation runs on a constructed window, with the 3D picture and the examples' jobs
    mocked (offscreen has no OpenGL; the real jobs need the desktop run). Checks order, files and the tasks run."""
    import numpy as np
    from nosgui.main import Main
    monkeypatch.setenv("NOSGUI_SETTINGS", str(tmp_path / "s.ini"))  # Run remembers settings (a DUSK or SALTED source): not for later tests
    G = _make_guide()
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    if not DLL.exists():
        pytest.skip("the 3D view reads the example .gbw through the library")
    m = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", DLL)

    def refuse(*a):
        raise ValueError("no jobs in this test")
    m.queue.add = refuse  # the queue and DUSK screenshots press Run: nothing may start here
    m.resize(*G.SIZE)
    m.show()
    g = G.Guide(app, m, tmp_path / "shots")
    g.settle = lambda secs=0: app.processEvents()
    g.scene_image = lambda: np.zeros((m.scene.height(), m.scene.width(), 3), np.uint8)
    g.thumbnails = g.preview = lambda widget: None  # the Look pop-up's and the export window's 3D pictures
    ran = []
    g.run_example = lambda wid, options=None: ran.append(wid) or m.show_workflow(wid, example=True)
    names = [n for n, _ in G.SHOTS]
    try:
        g.capture(names)
    finally:
        if m.tours.tour:
            m.tours.tour.close()
        m.close()
    assert g.taken == names and all((tmp_path / "shots" / f"{n}.png").stat().st_size > 1000 for n in names)
    assert {"tsc_hkl", "charges", "basins", "maps", "pda", "xcw"} == set(ran)
    assert not m.queue.jobs  # nothing was queued, nothing left running


def test_every_error_entry_exists():
    heads = {H.slug(h) for h in H.sections(H._read("problems"))}
    assert {a for _, a in H.ERRORS} <= heads
    assert H.for_error("everything went fine") is None


def test_search_finds_hirshfeld():
    hits = H.search(H.pages(load_workflows()), "Hirshfeld")
    pages = {h[0] for h in hits}
    assert {"glossary", "hirshfeld_surface", "tsc_hkl"} <= pages


def test_f1_opens_the_focused_setting(main):
    main.show()
    p = main.show_workflow("maps")
    field = p.findChild(QtWidgets.QWidget, "option_res")
    target = field if field.focusPolicy() != QtCore.Qt.NoFocus else field.findChild(QtWidgets.QAbstractSpinBox)
    target.setFocus()
    QtWidgets.QApplication.processEvents()
    main.context_help()
    assert main.help_dock.isVisible() and main.help.current == ("maps", "grid-spacing")
    assert main.help.text.textCursor().block().text() == "Grid spacing"  # scrolled to it
    main.go_home()
    assert main.help.current == ("overview", None)  # the pane follows the page


def test_help_link_starts_a_task(main):
    main.show_help("which-task")
    main.help.open_link(QtCore.QUrl("task:basins?example"))
    p = main.current_panel()
    assert p.wf["id"] == "basins" and p.files["wfn"]
    assert main.help.current[0] == "basins"


def test_failure_banner_explains_itself(main, tmp_path):
    msg = "-wfn: wavefunction does not exist: missing.gbw"
    j = {"id": 7, "title": "Maps", "status": "failed", "started": time.time(), "ended": time.time(), "outputs": [],
         "error": msg, "code": 1, "cwd": tmp_path, "argv": []}
    main._job_finished(j)
    assert main.banner.extra.text() == "What does this mean?" and main.banner.extra.isVisibleTo(main)
    main.banner.extra.click()
    assert main.help.current == ("problems", "a-file-is-missing")


def test_code_stays_monospace_in_the_guide_with_pictures():
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    pane = H.HelpPane([])
    pane.resize(400, 700)
    pane.show_page("user-guide")
    doc, b, code = pane.text.document(), pane.text.document().begin(), []
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            f = it.fragment().charFormat()
            if f.fontFixedPitch():
                code.append(f)
            it += 1
        b = b.next()
    assert code and all(f.background().style() != QtCore.Qt.NoBrush for f in code)
    assert "Consolas" in code[0].fontFamilies() or "monospace" in code[0].fontFamilies()


def test_a_task_after_dusk_counts_its_time_from_the_dusk_job(main, tmp_path):
    now = time.time()
    main.meta[8] = {"since": now - 100}
    j = {"id": 8, "title": "Maps", "status": "done", "started": now - 1, "ended": now, "outputs": [], "code": 0, "cwd": tmp_path,
         "argv": []}
    main._job_finished(j)
    assert main.elapsed.text() == "1 min 40 s"


def test_the_help_uses_the_words_of_the_window():
    """Look is the whole-scene look alone: the menu of axes, scale bar and clipping is Scene extras, a camera
    direction is View along, a layer has a style; and the pages name controls that exist."""
    import nosgui.tour
    folder = Path(H.__file__).parent / "help"
    text = {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*.md")}
    text["tour.py"] = Path(nosgui.tour.__file__).read_text(encoding="utf-8")
    for gone in ("3D view › Look", "Clear look", "Apply this look", "Look along", "Look at plane", "Selected result",
                 "selected result"):
        assert [n for n, t in text.items() if gone in t] == [], gone
    assert "| **Look** |" in text["figures.md"] and "3D view › Scene extras" in text["figures.md"]
    assert "put on a **Look**" in text["viewer.md"] and "**Look** in the toolbar" in text["user-guide.md"]
    assert "Embed session" in text["views/interaction.md"] and "not kept with the scene" not in text["views/interaction.md"]
    assert "**Look** in the toolbar" in text["tour.py"]


def test_the_help_names_menu_entries_and_buttons_as_they_are(main):
    """A "Help › X" path is an entry of the Help menu (the other pages are in the Help panel's Contents); the DUSK
    panel takes the molecule shown by itself, its button is not a step; one spelling of localisation."""
    folder = Path(H.__file__).parent / "help"
    text = {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*.md")}
    menu = {a.text().replace("&", "") for a in main.help_menu.actions()}
    for n, t in text.items():
        assert set(re.findall(r"\*\*Help › ([^›*]+?) ?[›*]", t)) <= menu, n
        assert "click **Use the molecule shown" not in t and "localiz" not in t, n
    assert "User guide" in menu and "Help › User guide" in text["user-guide.md"]
