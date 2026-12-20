import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
import pyvista as pv
from PySide6 import QtCore, QtGui, QtTest, QtWidgets
from test_worker import DLL

from nosgui import tour as T
from nosgui.structure import read_structure

pv.OFF_SCREEN = True


@pytest.fixture
def make(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    made = []

    def make(library=None, ini="s.ini"):
        w = Main(QtCore.QSettings(str(tmp_path / ini), QtCore.QSettings.IniFormat), tmp_path / "data", library)
        w.resize(1400, 900)
        w.show()
        made.append(w)
        return w
    yield make
    for w in made:
        if w.tours.tour:
            w.tours.tour.close()
        w.close()


def wait(cond, ms=30000):
    t = QtCore.QElapsedTimer()
    t.start()
    while not cond() and t.elapsed() < ms:
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
    return cond()


DATA = Path(__file__).parent / "data"
EPOXIDE = Path(T.__file__).parent / "examples" / "epoxide_pairs" / "epoxide_b.xyz"


def show_basins(w):
    """A basins result on the epoxide, as the results tour's job leaves it (without running the job)."""
    assert wait(lambda: not w.reading)  # the example's .gbw (with a library) is read in a thread
    if w.scene.structure is None:
        w.scene.set_structure(read_structure(EPOXIDE))
    w.open_path(DATA / "json" / "epoxide.basins.json")


@pytest.mark.parametrize("tid", list(T.TOURS))
def test_every_anchor_resolves(make, tid):
    w = make()
    if tid == "first":
        w.show_workflow("maps", example=True).show_results([], True, "Took 1 s.")  # the result box exists
    if tid == "results":
        show_basins(w)
    tr = w.tours.start(tid)
    if tid in ("crystal", "viewer"):
        assert wait(lambda: w.scene.crystal is not None)  # read in a thread
    for i, s in enumerate(T.TOURS[tid]["steps"]):
        assert tr.i == i
        QtWidgets.QApplication.processEvents()
        assert w.tour_anchor(s["anchor"]) is not None, (tid, i, s["anchor"])
        assert tr.bubble.isVisible() and f"{i + 1} of {len(T.TOURS[tid]['steps'])}" in tr.bubble.count.text()
        assert tr.bubble.skip_step.isVisibleTo(tr.bubble) == (bool(s.get("wait")) and i < len(T.TOURS[tid]["steps"]) - 1)
        tr.next()  # what Next does, also where it is disabled: the step's "do" makes its event happen


def test_tours_are_in_the_help_menu(make):
    w = make()
    titles = [a.text() for m in w.help_menu.findChildren(QtWidgets.QMenu) if m.title() == "&Tours" for a in m.actions()]
    assert titles == [t["title"] for t in T.TOURS.values()] and len(titles) == 5


def test_crystal_tour_end_to_end(make):
    w = make()
    tr = w.tours.start("crystal")
    assert wait(lambda: w.scene.crystal is not None)
    assert w.scene.show_mode == "molecules"  # what a CIF opens with, the first step's claim
    tr.bubble.next.click()
    tr.bubble.next.click()
    assert tr.i == 2 and w.side.currentIndex() == 1
    w.scene.x_show.setCurrentIndex(list(w.scene.x_show.itemData(i) for i in range(w.scene.x_show.count())).index("packing"))
    assert wait(lambda: tr.i == 3)  # polled: the user chose Packing
    w.scene.m_style.setCurrentIndex(4)  # Displacement ellipsoids
    assert wait(lambda: tr.i == 4)
    w.scene.x_hb.setChecked(True)
    assert wait(lambda: tr.i == 5)
    w.scene.add_measurement([0, 1])
    assert wait(lambda: tr.i == 6) and not tr.bubble.skip_step.isVisibleTo(tr.bubble)
    tr.bubble.next.click()
    assert not tr.active and w.tours.tour is None


def test_results_tour_end_to_end(make):
    w = make(DLL if DLL.exists() else None)
    tr = w.tours.start("results")
    w.start.workflowChosen.emit("basins")
    assert tr.i == 1
    w.current_panel().findChild(QtWidgets.QPushButton, "exampleButton").click()
    assert tr.i == 2
    tr.fire("job_started")  # the job itself is checked in the first tour; here its result is loaded directly
    tr.fire("job_done")
    assert tr.i == 4
    show_basins(w)
    tr.bubble.next.click()
    assert tr.i == 5 and w.bottom.currentIndex() == 2 and w.tour_anchor("results") is w.results.list
    tr.bubble.next.click()
    assert tr.i == 6 and w.tour_anchor("results:colour") is not None  # the QTAIM atoms part is shown
    table = next(t for t in w.tour_anchor("results:view").findChildren(QtWidgets.QTableView) if t.isVisibleTo(w))
    table.selectRow(1)  # the user clicks a row: the atom lights up
    assert wait(lambda: tr.i == 7) and w.scene.halo
    w.tour_anchor("results:colour").click()
    assert wait(lambda: tr.i == 8) and w.scene.atom_values is not None
    tr.bubble.next.click()
    assert not tr.active


def test_results_tour_survives_a_failed_job(make):
    w = make()
    tr = w.tours.start("results")
    tr.go(3)
    tr.fire("job_started")
    assert not tr.bubble.next.isEnabled() and tr.bubble.skip_step.isVisibleTo(tr.bubble)
    tr.fire("job_failed")
    assert tr.state == "failed" and tr.bubble.next.isEnabled() and "failed" in tr.bubble.text.text()
    while tr.active:  # no result: every later step still goes on, centred where its anchor is missing
        tr.bubble.next.click()


def test_a_waiting_step_can_always_be_skipped(make, monkeypatch):
    monkeypatch.setattr(T, "WAIT_HINT", 0.2)
    w = make()
    tr = w.tours.start("first")
    tr.go(7)  # waits for the job, Next disabled
    tr.fire("job_started")
    assert not tr.bubble.next.isEnabled()
    assert wait(lambda: tr.bubble.waiting.isVisibleTo(tr.bubble), 3000) and "Skip this step" in tr.bubble.waiting.text()
    tr.bubble.skip_step.click()
    assert tr.i == 8 and not tr.bubble.waiting.isVisibleTo(tr.bubble)
    tr.go(1)  # waits for the example; skipping does not fill it in
    tr.bubble.skip_step.click()
    assert tr.i == 2 and w.current_panel() is None


def test_first_tour_end_to_end(make):
    w = make(DLL if DLL.exists() else None)
    tr = w.tours.start("first")
    assert tr.i == 0 and tr.dim.hole is not None  # the card is spotlit
    w.start.workflowChosen.emit("maps")  # the user clicks the card
    assert tr.i == 1 and w.current_panel().wf["id"] == "maps"
    w.current_panel().findChild(QtWidgets.QPushButton, "exampleButton").click()
    assert tr.i == 2 and w.current_panel().files["wfn"]
    while T.TOURS["first"]["steps"][tr.i].get("wait") != "job_started":
        tr.bubble.next.click()
    p = w.current_panel()
    if DLL.exists():
        assert not tr.bubble.next.isEnabled()  # the user presses Run, not Next
        p.run_btn.click()
        assert tr.i == 7 and not tr.bubble.next.isEnabled()  # waits for the job
        assert wait(lambda: tr.i == 8, 60000), w.log.toPlainText()[-1500:]
        assert wait(lambda: any(k.endswith("_rho.cube") for k in w.scene.keys()))  # big cubes: read in a thread
    else:
        tr.fire("job_started")
        tr.fire("job_done")
        p.show_results([], True, "Took 1 s.")
    assert tr.i == 8
    tr.bubble.next.click()
    assert w.side.currentIndex() == 1  # the Display tab, for the isovalue
    tr.fire("iso")
    while tr.active:
        tr.bubble.next.click()
    assert w.help_dock.isVisible() and w.tours.tour is None


def test_back_skip_and_escape(make):
    w = make()
    tr = w.tours.start("viewer")
    assert not tr.bubble.back.isEnabled()
    tr.bubble.next.click()
    assert tr.i == 1 and tr.bubble.back.isEnabled()
    tr.bubble.back.click()
    assert tr.i == 0
    QtTest.QTest.keyClick(tr.bubble, QtCore.Qt.Key_Escape)
    assert not tr.active and w.tours.tour is None
    tr = w.tours.start("dusk")
    tr.bubble.skip.click()
    assert not tr.active


def test_failed_job_lets_the_tour_go_on(make):
    w = make()
    tr = w.tours.start("first")
    tr.go(7)
    tr.fire("job_started")
    assert tr.state == "running" and not tr.bubble.next.isEnabled()
    tr.fire("job_failed")
    assert tr.state == "failed" and tr.bubble.next.isEnabled() and "failed" in tr.bubble.text.text()


def test_first_start_offer_is_remembered(make):
    w = make(ini="a.ini")
    assert w.task_banner.isVisibleTo(w) and w.task_banner.button.text() == "Take the tour"
    w.show_workflow("maps")
    assert not w.task_banner.isVisibleTo(w)  # only on the start page
    w.go_home()
    assert w.task_banner.isVisibleTo(w)
    w.task_banner.extra.click()  # Not now
    assert not w.task_banner.isVisibleTo(w)
    w.settings.sync()
    assert not make(ini="a.ini").task_banner.isVisibleTo(w)
    w2 = make(ini="b.ini")
    w2.task_banner.button.click()  # Take the tour
    assert w2.tours.tour is not None and w2.settings.value("tour/seen", False, bool)


def test_bubble_stays_in_the_window():
    area = QtCore.QRect(100, 100, 1400, 900)
    size = QtCore.QSize(360, 180)
    for target in (QtCore.QRect(110, 110, 40, 30), QtCore.QRect(1450, 950, 40, 40), QtCore.QRect(700, 500, 60, 20),
                   QtCore.QRect(120, 150, 1300, 800), None):
        r = QtCore.QRect(T.bubble_pos(area, target, size), size)
        assert area.contains(r), (target, r)
        if target is not None and target.width() < 200:
            assert not r.intersects(target)
