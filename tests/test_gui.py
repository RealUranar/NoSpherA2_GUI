import os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from test_worker import DLL, REPO

pv.OFF_SCREEN = True
pytestmark = pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")


@pytest.fixture
def win(tmp_path):
    from nosgui.main import Main
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    w = Main()
    w.dll.setText(str(DLL))
    box, edit = w.form.rows["-wfn"]
    edit.setText(str(tmp_path / "epoxide.gbw"))
    box.setChecked(True)
    yield w
    w.close()


def wait_done(w, ms):
    loop = QtCore.QEventLoop()
    codes = []
    w.runner.done.connect(lambda c, crashed: (codes.append((c, crashed)), loop.quit()))
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()
    return codes


def test_run_mo_cube_and_view(win, tmp_path):
    box, edit = win.form.rows["-MO"]
    edit.setText("5")
    box.setChecked(True)
    assert "-MO 5" in win.preview.toPlainText()
    win._run()
    assert wait_done(win, 120000) == [(0, False)], win.log.toPlainText()
    assert "Properties calculation done" in win.log.toPlainText()
    assert any(win.cubes.item(i).text() == "epoxide_MO_5.cube" for i in range(win.cubes.count()))
    assert win.viewer.grid is not None and win.right.currentIndex() == 1


def test_cancel_kills_only_the_worker(win):
    win.extra.setText("-rho -resolution 0.01 -radius 8")
    win._run()
    QtCore.QTimer.singleShot(1500, win.runner.cancel)
    assert wait_done(win, 60000)[0][1] is True
    assert win.run_btn.isEnabled() and "cancelled" in win.log.toPlainText()
