import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QElapsedTimer, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from nosgui.start import Card, StartPage, ago

I = lambda label, req=True: {"label": label, "required": req}
WF, CIF, HKL, XYZ = I("wavefunction"), I("CIF"), I("reflections"), I("structure")
SAMPLES = [
    dict(id="hirshfeld_surface", title="Hirshfeld surface", group="Maps and surfaces", order=2, icon="surface",
         summary="Hirshfeld surface with d_norm and a fingerprint plot.", inputs=[CIF, I("wavefunction", False)],
         keywords=["dnorm", "fingerprint"]),
    dict(id="tsc", title="Form factors for refinement", group="Refinement", order=1, icon="refine", example="sucrose",
         summary="Aspherical atomic form factors (.tsc) for Hirshfeld atom refinement.", inputs=[WF, CIF, HKL]),
    dict(id="tsc_nohkl", title="Form factors without reflections", group="Refinement", order=2, icon="refine",
         summary="Form factors on a resolution sphere when no reflection file is at hand.",
         inputs=[WF, CIF, I("resolution (Å)")]),
    dict(id="disorder", title="Disorder and several fragments", group="Refinement", order=3, icon="disorder",
         summary="One form-factor table from several wavefunctions for PARTs or fragments.",
         inputs=[I("wavefunctions"), CIF, HKL]),
    dict(id="salted", title="Density from SALTED / RI fit", group="Refinement", order=4, icon="ml", example="salted",
         summary="Machine-learned or RI-fitted density instead of a full quantum calculation.",
         inputs=[XYZ, I("SALTED model"), CIF]),
    dict(id="maps", title="Density and property maps", group="Maps and surfaces", order=1, icon="cube", example="epox",
         summary="Cubes of electron density, deformation density, ELF, ELI, Laplacian or orbitals.", inputs=[WF]),
    dict(id="esp", title="Electrostatic potential on a surface", group="Maps and surfaces", order=3, icon="esp",
         summary="ESP mapped on an isodensity surface.", inputs=[WF]),
    dict(id="fukui", title="Fukui functions", group="Analysis", order=3, icon="fukui",
         summary="Where a molecule reacts with nucleophiles and electrophiles.",
         inputs=[I("neutral wavefunction"), I("cation and anion wavefunctions")]),
    dict(id="topology", title="Topology and basins", group="Analysis", order=1, icon="topology", example="epox",
         summary="QTAIM critical points, bond paths and basin charges.", inputs=[WF]),
    dict(id="bonding", title="Bonding analysis", group="Analysis", order=2, icon="bond",
         summary="NBO-style charges and orbitals, donor-acceptor energies.", inputs=[WF]),
    dict(id="xcw", title="X-ray constrained wavefunction", group="Analysis", order=4, icon="xcw",
         summary="Fit a wavefunction to measured structure factors.", inputs=[WF, CIF, HKL]),
    dict(id="interaction", title="Interaction energies", group="Analysis", order=5, icon="energy",
         summary="Pairwise energies between a molecule and its neighbours in the crystal.", inputs=[WF, CIF]),
    dict(id="convert", title="Convert files", group="Tools", order=1, icon="convert",
         summary="Wavefunctions and cubes between formats (gbw, wfn, wfx, molden, fchk, cube).", inputs=[I("file")]),
]
RECENT = [dict(title="Form factors for refinement", path="C:/work/sucrose/sucrose.tsc", time=time.time() - 7300),
          dict(title="Density and property maps", path="C:/work/epox/epoxide_rho.cube", time=time.time() - 90000)]


@pytest.fixture
def page():
    app = QApplication.instance() or QApplication([])
    p = StartPage(SAMPLES, RECENT)
    p.resize(1000, 700)
    p.show()
    app.processEvents()
    yield p
    p.close()


def caught(sig):
    got = []
    sig.connect(lambda *a: got.append(a[0] if a else None))
    return got


def card(p, id):
    return next(c for c in p.cards if c.wf["id"] == id)


def test_cards_grouped_in_order(page):
    assert len(page.cards) == len(SAMPLES)
    heads = [h.text() for h, _, _ in page.sections]
    assert heads == ["Refinement", "Maps and surfaces", "Analysis", "Tools"]
    for h, _, cards in page.sections:
        wfs = [c.wf for c in cards]
        assert {w["group"] for w in wfs} == {h.text()}
        assert [w["order"] for w in wfs] == sorted(w["order"] for w in wfs)
        assert all(c.y() > h.y() for c in cards)
    c = card(page, "tsc")
    assert c.findChild(QLabel, "hintLabel").text() == "Needs: wavefunction, CIF, reflections"
    assert c.accessibleDescription().endswith("Needs wavefunction, CIF, reflections.")
    assert "fragments" not in card(page, "hirshfeld_surface").findChild(QLabel, "hintLabel").text()


def test_click_and_keys(page):
    got = caught(page.workflowChosen)
    QTest.mouseClick(card(page, "maps"), Qt.LeftButton)
    c = card(page, "tsc")
    c.setFocus()
    QTest.keyClick(c, Qt.Key_Return)
    QTest.keyClick(c, Qt.Key_Space)
    assert got == ["maps", "tsc", "tsc"]
    QTest.keyClick(c, Qt.Key_Right)
    assert QApplication.focusWidget() is card(page, "tsc_nohkl")


def test_example_links(page):
    got = caught(page.exampleChosen)
    for c in page.cards:
        assert (c.example is not None) == bool(c.wf.get("example"))
    card(page, "topology").example.click()
    assert got == ["topology"]


def test_search(page):
    page.search.setText("fingerprint")
    assert [c.wf["id"] for c in page.cards if c.shown] == ["hirshfeld_surface"]
    assert [h.text() for h, _, _ in page.sections if not h.isHidden()] == ["Maps and surfaces"]
    assert page.nomatch.isHidden()
    page.search.setText("zzz")
    assert all(c.isHidden() for c in page.cards) and not page.nomatch.isHidden()
    page.search.clear()
    assert not any(c.isHidden() for c in page.cards)


def test_drop(page, tmp_path):
    f = tmp_path / "x.wfx"
    f.write_text("")
    got = caught(page.fileOpened)
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(f))])
    e = QDropEvent(QPointF(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier)
    page.drop.dropEvent(e)
    assert [os.path.normcase(p) for p in got] == [os.path.normcase(str(f))]


def test_recent(page):
    assert page.recent.count() == 2
    assert "2 hours ago" in page.recent.item(0).text() and "sucrose.tsc" in page.recent.item(0).text()
    got = caught(page.recentChosen)
    page.recent.itemClicked.emit(page.recent.item(1))
    assert got[0]["path"].endswith("epoxide_rho.cube")
    page.set_recent([])
    assert page.recent.count() == 0 and page.recent_heading.isHidden()
    assert ago(0, 59) == "just now" and ago(0, 86400 * 3) == "3 days ago"


def test_recent_double_click_and_enter_choose_once(page):
    got = caught(page.recentChosen)
    vp, pos = page.recent.viewport(), page.recent.visualItemRect(page.recent.item(1)).center()
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, pos)
    QTest.mouseDClick(vp, Qt.LeftButton, Qt.NoModifier, pos)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, pos)
    assert len(got) == 1
    page.recent.setCurrentRow(1)
    QTest.keyClick(page.recent, Qt.Key_Return)
    assert len(got) == 2


def test_needs_lists_only_what_is_always_needed():
    from nosgui.start import needs
    wf = {"inputs": [{"label": "Wavefunction", "required": True}, {"label": "Model", "required": {"source": "model"}},
                     {"label": "CIF"}]}
    assert needs(wf) == "Wavefunction"


def test_needs_says_the_density_can_be_made_here():
    from nosgui.start import needs
    from nosgui.workflow import load_workflows
    wfs = {w["id"]: w for w in load_workflows()}
    assert needs(wfs["tsc_hkl"]) == ("Structure (CIF), Reflections; the wavefunction from a file, or calculated here "
                                     "(DUSK) or predicted (SALTED) from the molecule (.xyz)")
    assert needs(wfs["charges"]) == "a wavefunction from a file, or calculated here (DUSK) from the molecule (.xyz)"
    assert needs(wfs["tsc_disorder"]) == "Structure (CIF), one wavefunction for each part or molecule"
    assert needs(wfs["ibo"]) == "Wavefunction"  # no sources: plain list
    assert needs(wfs["tsc_iam"]) == "Structure (CIF), Reflections, Molecule"  # its own xyz, not a source's
    # inputs needed only under a show_if are no "Needs": NCI's molecules are for the promolecule method only,
    # convert_wfn's second fragment only for "combine"
    assert needs(wfs["nci"]) == "a wavefunction from a file, or calculated here (DUSK) or predicted (SALTED) from the molecule (.xyz)"
    assert needs(wfs["convert_wfn"]) == "a wavefunction from a file, or calculated here (DUSK) from the molecule (.xyz)"


def test_columns(page):
    xs = lambda: {c.x() for c in page.cards}
    assert len(xs()) >= 2
    page.resize(400, 800)
    QApplication.processEvents()
    assert len(xs()) == 1


def test_links(page):
    exp, guide = caught(page.expertRequested), caught(page.guideRequested)
    from PySide6.QtWidgets import QPushButton
    for b in page.findChildren(QPushButton):
        if b.text() == "Getting started guide":
            b.click()
        if b.text() == "All options (expert)" and b.isVisible():
            b.click()
    assert len(exp) == 1 and len(guide) == 1


if __name__ == "__main__":  # grab PNGs: python tests/test_start.py OUTDIR
    app = QApplication([])
    for w, h in ((1000, 700), (400, 800)):
        p = StartPage(SAMPLES, RECENT)
        p.resize(w, h)
        p.show()
        app.processEvents()
        p.grab().save(os.path.join(sys.argv[1], f"start_{w}x{h}.png"))


@pytest.mark.parametrize("width", [360, 420, 520, 760])
def test_cards_wrap_and_grow_when_narrow(width):
    from nosgui.workflow import load_workflows
    app = QApplication.instance() or QApplication([])
    p = StartPage(load_workflows(), RECENT)
    p.resize(width, 900)
    p.show()
    for _ in range(5):
        app.processEvents()
    for c in p.cards:
        assert c.width() <= p.scroll.viewport().width()
        for lab in c.findChildren(QLabel):
            if lab.wordWrap() and lab.isVisible():
                assert lab.height() >= lab.heightForWidth(lab.width()), (c.wf["id"], lab.text())
    p.close()


def test_in_a_narrow_window_the_files_come_first_and_stay_short(page):
    page.set_recent([{"title": "Opened file", "path": f"D:/x/{i}.xyz", "time": 1.0} for i in range(8)])
    y = lambda w: w.mapTo(page, w.rect().topLeft()).y()
    page.resize(560, 800)
    QApplication.processEvents()
    assert y(page.drop) < y(page.recent) < min(y(c) for c in page.cards) and page.recent.count() == 3
    for size in (12, 18):  # also after the text grew: a new theme, the style sheet that comes after the page
        page.recent.setStyleSheet(f"font-size: {size}pt")
        row = lambda: page.recent.visualItemRect(page.recent.item(2))
        fits = lambda: row().bottom() <= page.recent.viewport().height() < row().bottom() + row().height()
        t = QElapsedTimer()
        t.start()
        while not fits() and t.elapsed() < 10000:
            QApplication.processEvents()
        assert fits()
    page.resize(1100, 800)
    QApplication.processEvents()
    assert page.drop.x() + page.drop.mapTo(page, page.drop.rect().topLeft()).x() > max(c.x() for c in page.cards)
    assert page.recent.count() == 8
