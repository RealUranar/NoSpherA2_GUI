import shutil
import numpy as np
import pytest
from PySide6 import QtWidgets
from nosgui import views as V, workflow as W
from nosgui.crystal import adp_cartesian, cartesian, read_crystal
from nosgui.refcheck import check, compare, text

CIF = W.EXAMPLES / "epoxide_cif/epoxide.cif"  # a spherical-atom refinement with free hydrogen atoms


def rows(path):
    return {r["what"]: r for r in check(path)}


def edited(folder, *pairs):
    """The epoxide's CIF with one line per pair changed: (its start, column counted from 0, new value)."""
    lines = CIF.read_text(encoding="utf-8").splitlines()
    for start, column, value in pairs:
        n = [k for k, l in enumerate(lines) if l.strip().startswith(start)]
        assert len(n) == 1, (start, len(n))
        w = lines[n[0]].split()
        w[column] = value
        lines[n[0]] = " ".join(w)
    p = folder / "edited.cif"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def aniso(label):
    """The start of an atom's line in the ADP loop, and its values."""
    text = CIF.read_text(encoding="utf-8")
    line = next(l for l in text[text.index("_atom_site_aniso_label"):].splitlines() if l.split()[:1] == [label])
    return " ".join(line.split()[:2]), line.split()


def test_a_spherical_refinement_shows_its_short_hydrogen_bonds():
    r = rows(CIF)
    assert r["Reflections / parameter"]["value"] == "47.3" and r["Goodness of fit"]["value"] == "0.93"
    xh = r["X–H against neutron data"]
    assert xh["value"].startswith("-0.116 Å, 4 of 4 off") and "C2–H2a" in xh["atoms"]
    labels = read_crystal(CIF).labels
    assert {labels[i] for i in xh["_atoms"]} == {"C2", "C3", "H2a", "H2b", "H3a", "H3b"}
    assert r["Bonds not rigid"]["value"].startswith("0 of 3") and not r["Bonds not rigid"]["atoms"]


def test_the_rigid_bond_difference_is_that_of_the_formula():
    """Along the bond in the CIF's own frame: h = G d / |d|, delta = sum h_i h_j a*_i a*_j (U1 - U2)_ij."""
    c = read_crystal(CIF)
    G = c.A.T @ c.A
    rec = np.sqrt(np.diag(np.linalg.inv(G)))
    worst = 0
    for a, b in (("O1", "C2"), ("O1", "C3"), ("C2", "C3")):
        i, j = c.labels.index(a), c.labels.index(b)
        d = c.frac[j] - c.frac[i]
        h = G @ d / np.sqrt(d @ G @ d) * rec
        worst = max(worst, abs(h @ (c.u_cif[i] - c.u_cif[j]) @ h))
    assert f"≤ {worst:.4f} Å²" in rows(CIF)["Bonds not rigid"]["value"]


def test_broken_atoms_are_named(tmp_path):
    start, w = aniso("O1")
    r = rows(edited(tmp_path, (start, 1, "-0.0100(3)")))
    assert (r["Impossible ellipsoids"]["value"], r["Impossible ellipsoids"]["atoms"]) == ("1", "O1")
    r = rows(edited(tmp_path, *[(start, k, f"{3 * float(w[k].split('(')[0]):.5f}(3)") for k in (1, )]))
    assert r["Impossible ellipsoids"]["value"] == "0"
    assert "O1–C" in r["Bonds not rigid"]["atoms"]


def test_what_a_cif_lacks_is_left_out(tmp_path):
    p = tmp_path / "bare.cif"
    p.write_text("data_x\n_cell_length_a 5\n_cell_length_b 5\n_cell_length_c 5\n_cell_angle_alpha 90\n_cell_angle_beta 90\n"
                 "_cell_angle_gamma 90\nloop_\n_atom_site_label\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nC1 0 0 0\n")
    assert check(p) == [] and text(compare(p)) == ""


def test_the_view_shows_before_and_now_and_marks_the_atoms(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    shutil.copy(CIF, tmp_path / "source.cif")
    start, _ = aniso("O1")
    edited(tmp_path, (start, 1, "-0.0100(3)")).rename(tmp_path / "x_har.cif")
    (tmp_path / "x_har.log").write_text("Cycle       R1\n    1    3.03 %\n", encoding="utf-8")
    v = V.view_for({"kind": "log", "path": str(tmp_path / "x_har.log")})
    shown = {r["what"]: r for r in v.table.visible_rows()}
    assert (shown["Impossible ellipsoids"]["before"], shown["Impossible ellipsoids"]["value"]) == ("0", "1")
    got = []
    v.atomsSelected.connect(got.append)
    v.table.select_row([r["what"] for r in v.table.visible_rows()].index("Impossible ellipsoids"))
    assert got[-1] == [read_crystal(CIF).labels.index("O1")] and "not positive definite" in v.help.text()
    assert "3.03 %" in v.widget(1).toPlainText()
