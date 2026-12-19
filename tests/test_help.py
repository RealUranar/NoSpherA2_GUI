import os, time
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
            bad += [] if target.split("?")[0] in workflows | {"occ"} else [link]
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
        assert pane.show_page(page) and pane.text.toPlainText().strip(), page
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
