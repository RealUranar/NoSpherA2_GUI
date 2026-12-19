"""The "All options" expert page: every flag, a command preview, runs through the same queue as the guided tasks."""
import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from test_app import finished, wait
from test_worker import DLL, REPO

pv.OFF_SCREEN = True


@pytest.fixture
def win(tmp_path):
    from nosgui.main import Main
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w = Main(QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat), tmp_path / "data", DLL)
    w.show_expert()
    box, edit = w.form.rows["-wfn"]
    edit.setText(str(tmp_path / "epoxide.gbw"))
    box.setChecked(True)
    yield w
    w.close()


def test_search_filters_the_flags(win):
    n = win.form.filter("")
    assert 0 < win.form.filter("resolution") < n
    assert win.form.filter("no such flag at all") == 1  # the ticked -wfn stays
    assert win.form.filter("") == n


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_run_mo_cube_and_view(win):
    box, edit = win.form.rows["-MO"]
    edit.setText("5")
    box.setChecked(True)
    assert "-MO 5" in win.preview.toPlainText()
    win.run_expert()
    assert finished(win) and win.queue.jobs[0]["status"] == "done", win.log.toPlainText()[-2000:]
    assert "Properties calculation done" in win.log.toPlainText()
    assert wait(lambda: any(k.endswith("epoxide_MO_5.cube") for k in win.scene.keys()), 30000)  # a big cube: read in a thread
    assert win.scene.grid is not None


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_cancel_kills_only_the_worker(win):
    win.extra.setText("-rho -resolution 0.01 -radius 8")
    win.run_expert()
    QtCore.QTimer.singleShot(1500, win.cancel_btn.click)
    assert finished(win) and win.queue.jobs[0]["status"] == "cancelled"
    assert win.expert_run.isEnabled() and "Cancelled" in win.step.text()
