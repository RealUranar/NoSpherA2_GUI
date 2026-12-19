"""Molecular geometry for the 3D view. Contract in docs/design.md; readers are added below."""
from dataclasses import dataclass
from pathlib import Path
import numpy as np

from nosgui.cube import ANGSTROM

# symbol: (Z, colour, covalent radius in Angstrom)
ELEMENTS = {
    "H": (1, "white", 0.31), "Li": (3, "violet", 1.28), "B": (5, "salmon", 0.84), "C": (6, "dimgray", 0.76),
    "N": (7, "royalblue", 0.71), "O": (8, "red", 0.66), "F": (9, "limegreen", 0.57), "Na": (11, "blue", 1.66),
    "Si": (14, "goldenrod", 1.11), "P": (15, "orange", 1.07), "S": (16, "yellow", 1.05), "Cl": (17, "green", 1.02),
    "Fe": (26, "darkorange", 1.32), "Cu": (29, "peru", 1.32), "Zn": (30, "slategray", 1.22),
    "Br": (35, "brown", 1.20), "I": (53, "purple", 1.39),
}
BY_Z = {z: (sym, col, r) for sym, (z, col, r) in ELEMENTS.items()}
UNKNOWN = ("X", "gray", 1.5)


@dataclass
class Structure:
    z: np.ndarray
    xyz: np.ndarray
    cell: np.ndarray | None = None
    source: Path | None = None

    @property
    def symbols(self):
        return [BY_Z.get(int(z), UNKNOWN)[0] for z in self.z]

    @property
    def labels(self):
        return [f"{s}{i + 1}" for i, s in enumerate(self.symbols)]


def bonds(s):
    r = np.array([BY_Z.get(int(z), UNKNOWN)[2] for z in s.z]) * ANGSTROM
    d = np.linalg.norm(s.xyz[:, None] - s.xyz[None], axis=-1)
    return np.argwhere(np.triu(d < 1.2 * (r[:, None] + r[None]), 1))
