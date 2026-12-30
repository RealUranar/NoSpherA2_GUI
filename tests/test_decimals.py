import os, re
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import pytest
import pyvista as pv
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest
from test_viewer import gauss, write_grid_cube

import nosgui
from nosgui.scene_interact import RangeEditor
from nosgui.scene_panel import Inspector
from nosgui.viewer import SceneView
from nosgui.workflow import WorkflowPanel, load_workflows

pv.OFF_SCREEN = True
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
Return = QtCore.Qt.Key_Return


def typed(w, text, enter=True):
    """`text` typed over what the box holds, as the user does it."""
    w.selectAll()
    QTest.keyClicks(w, text)
    if enter:
        QTest.keyClick(w, Return)


def test_a_decimal_comma_typed_in_the_3d_view_is_a_decimal_point(tmp_path):
    w = SceneView()
    insp = Inspector(w)
    w.add_cube("rho", write_grid_cube(tmp_path / "m_rho.cube", 0.3 * gauss()), colour_by=write_grid_cube(tmp_path / "m_def.cube", 0.1 * gauss()))
    typed(w.c_iso_box, "0,02")
    assert w.objs["rho"]["iso"] == 0.02
    insp.mode.setCurrentIndex(2)
    typed(insp.lo, "-0,5", enter=False)
    typed(insp.hi, "0,5")
    assert w.layers("rho")[0]["clim"] == [-0.5, 0.5]
    e = RangeEditor(w.interact, "rho:+")
    typed(e.lo, "-0,25", enter=False)
    typed(e.hi, "0,125")
    assert w.layers("rho")[0]["clim"] == [-0.25, 0.125]
    e.close()
    w.edit("rho", slice=True)
    typed(w.c_interval, "0,05")
    assert w.objs["rho"]["interval"] == 0.05
    w.close()


@pytest.mark.parametrize("text", ["0,25", "0.25"])
def test_a_decimal_comma_in_a_tasks_number_box(text):
    p = WorkflowPanel({d["id"]: d for d in load_workflows()}["maps"])
    box = p.findChild(QtWidgets.QDoubleSpinBox, "option_res")
    typed(box, text)
    assert box.value() == p.values["res"] == 0.25
    app.clipboard().setText("0,35")
    box.selectAll()
    box.lineEdit().paste()
    QTest.keyClick(box, Return)
    assert box.value() == 0.35


def test_every_box_for_a_decimal_number_reads_a_comma():
    src = Path(nosgui.__file__).parent
    plain = [f.name for f in src.glob("*.py") if f.name not in ("decimals.py", "theme.py")  # theme.py: its demo window
             and re.search(r"QDouble(?:SpinBox|Validator)\(", f.read_text(encoding="utf-8"))]
    assert not plain  # nosgui.decimals has the boxes to use
