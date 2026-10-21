import sys

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6 import QtCore, QtWidgets

from nosgui.cube import ANGSTROM, read_cube, to_grid

# symbol: (Z, CPK colour, covalent radius in Angstrom)
ELEMENTS = {
    "H": (1, "white", 0.31), "Li": (3, "violet", 1.28), "B": (5, "salmon", 0.84), "C": (6, "dimgray", 0.76),
    "N": (7, "royalblue", 0.71), "O": (8, "red", 0.66), "F": (9, "limegreen", 0.57), "Na": (11, "blue", 1.66),
    "Si": (14, "goldenrod", 1.11), "P": (15, "orange", 1.07), "S": (16, "yellow", 1.05), "Cl": (17, "green", 1.02),
    "Fe": (26, "darkorange", 1.32), "Cu": (29, "peru", 1.32), "Zn": (30, "slategray", 1.22),
    "Br": (35, "brown", 1.20), "I": (53, "purple", 1.39),
}
BY_Z = {z: (col, r * ANGSTROM) for z, col, r in ELEMENTS.values()}
DEFAULT = ("gray", 1.5 * ANGSTROM)
LO, HI, STEPS = -5, 1, 600  # iso slider spans 1e-5..1e1


class CubeViewer(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = None
        self.pl = QtInteractor(self)
        self.iso = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=0, maximum=STEPS)
        self.iso_label = QtWidgets.QLabel()
        self.pm = QtWidgets.QCheckBox("±")
        self.slice = QtWidgets.QCheckBox("slice")
        self.axis = QtWidgets.QComboBox()
        self.axis.addItems(["x", "y", "z"])
        self.opacity = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=5, maximum=100, value=70)
        row = QtWidgets.QHBoxLayout()
        for w in (QtWidgets.QLabel("iso"), self.iso, self.iso_label, self.pm, self.slice, self.axis,
                  QtWidgets.QLabel("opacity"), self.opacity):
            row.addWidget(w)
        row.setStretch(1, 3)
        row.setStretch(7, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(self.pl)
        for s in (self.iso, self.opacity):
            s.valueChanged.connect(self.redraw)
        for w in (self.pm, self.slice):
            w.toggled.connect(self.redraw)
        self.axis.currentIndexChanged.connect(self.redraw)

    def isovalue(self):
        return 10 ** (LO + (HI - LO) * self.iso.value() / STEPS)

    def load(self, path):
        c = read_cube(path)
        self.grid = to_grid(c)
        v = c.values
        iso = min(0.05, 0.5 * np.abs(v).max())
        widgets = (self.iso, self.pm)
        for w in widgets:
            w.blockSignals(True)
        self.iso.setValue(round((np.log10(max(iso, 10.0**LO)) - LO) / (HI - LO) * STEPS))
        self.pm.setChecked(bool(v.min() < 0))
        for w in widgets:
            w.blockSignals(False)
        self.pl.clear()
        self._atoms(c)
        self.redraw()
        self.pl.reset_camera()

    def _atoms(self, c):
        col, rad = zip(*(BY_Z.get(int(z), DEFAULT) for z in c.atoms_z))
        pts = pv.PolyData(c.atoms_xyz)
        pts["r"] = 0.3 * np.array(rad)
        pts["rgb"] = np.array([pv.Color(x).int_rgb for x in col], dtype=np.uint8)
        spheres = pts.glyph(scale="r", factor=1.0, orient=False, geom=pv.Sphere(radius=1))
        self.pl.add_mesh(spheres, scalars="rgb", rgb=True, name="atoms")
        d = np.linalg.norm(c.atoms_xyz[:, None] - c.atoms_xyz[None], axis=-1)
        r = np.array(rad)
        i, j = np.nonzero(np.triu(d < 1.2 * (r[:, None] + r[None]), 1))
        if len(i):
            bonds = pv.PolyData(c.atoms_xyz, lines=np.column_stack([np.full(len(i), 2), i, j]).ravel())
            self.pl.add_mesh(bonds.tube(radius=0.1), color="lightgray", name="bonds")

    def _surface(self, name, level, color):
        m = self.grid.contour([level], scalars="values")
        if m.n_points:
            self.pl.add_mesh(m, color=color, opacity=self.opacity.value() / 100, name=name)
        else:
            self.pl.remove_actor(name)

    def redraw(self, *_):
        if self.grid is None:
            return
        iso = self.isovalue()
        self.iso_label.setText(f"{iso:.2g}")
        self._surface("iso+", iso, "royalblue")
        if self.pm.isChecked():
            self._surface("iso-", -iso, "tomato")
        else:
            self.pl.remove_actor("iso-")
        self.pl.remove_actor("slice")
        if "value" in self.pl.scalar_bars:
            self.pl.remove_scalar_bar("value")
        if self.slice.isChecked():
            s = self.grid.slice(normal=self.axis.currentText(), origin=self.grid.center)
            if s.n_points:
                self.pl.add_mesh(s, scalars="values", cmap="coolwarm", name="slice",
                                 scalar_bar_args={"title": "value"})
        self.pl.render()


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    w = CubeViewer()
    w.load(sys.argv[1])
    w.resize(900, 700)
    w.show()
    sys.exit(app.exec())
