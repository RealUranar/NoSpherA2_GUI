import csv, json, math, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from nosgui import views
from nosgui.cube import ANGSTROM
from nosgui.results import parse_basins, parse_critical_points, read_face_values, read_fingerprint, read_nbo

app = QApplication.instance() or QApplication([])
DATA = Path(__file__).parent / "data"
EPOXIDE = DATA / "epoxide.native.nbo.json"


def text(name):
    return (DATA / name).read_text(errors="replace")


def spy(signal):
    got = []
    signal.connect(lambda *a: got.append(a[0] if len(a) == 1 else a))
    return got


def column(table, key):
    return [r[key] for r in table.visible_rows() if not r.get("_total")]


def test_data_table_sorts_numbers_filters_and_copies(tmp_path):
    rows = [{"name": "a", "x": 10.0}, {"name": "b", "x": 9.0}, {"name": "c", "x": -100.0}, {"name": "d", "x": math.nan}]
    t = views.DataTable(rows, [("name", "Name", "", ""), ("x", "Charge", ".3f", "e", "tip")], totals=["x"])
    t.sort("x")
    assert column(t, "name") == ["d", "c", "b", "a"]  # numeric, not "10" < "9"; nan first
    assert t.visible_rows()[-1]["_total"]  # totals stay last in both directions
    t.sort("x", descending=True)
    assert column(t, "name") == ["a", "b", "c", "d"] and t.visible_rows()[-1]["_total"]
    assert t.visible_rows()[-1]["x"] == pytest.approx(-81.0)
    assert t.model.headerData(1, Qt.Horizontal, Qt.ToolTipRole) == "tip"
    t.set_filter("b")
    assert column(t, "name") == ["b"]
    t.set_filter("")
    t.select_row(1)
    assert t.tsv(selected=True) == "Name\tCharge / e\nb\t9.0\n"
    assert t.tsv().splitlines()[-1] == "Total\t-81.0"
    t.copy()
    assert QApplication.clipboard().text() == "Name\tCharge / e\nb\t9.0\n"
    t.export_csv(tmp_path / "t.csv")
    got = list(csv.reader(open(tmp_path / "t.csv", encoding="utf-8")))
    assert got[0] == ["Name", "Charge / e"] and got[4] == ["d", ""] and len(got) == 6


def test_charges_view():
    npa = read_nbo(EPOXIDE)["npa"]
    v = views.ChargesView(npa)
    atoms, colours = spy(v.atomsSelected), spy(v.colourAtomsRequested)
    v.table.sort("charge")
    v.table.select_row(0)
    assert atoms[-1] == [0]  # O1, the most negative
    v.colour.setChecked(True)
    values, title = colours[-1]
    assert len(values) == 7 and values[0] == pytest.approx(-0.560974768) and "charge" in title
    v.colour.setChecked(False)
    assert colours[-1] == (None, "")
    assert v.table.visible_rows()[-1]["charge"] == pytest.approx(0, abs=1e-6)
    assert "spin_density" not in [c[0] for c in v.table.model.cols]
    ozone = views.ChargesView(read_nbo(DATA / "ozone.nbo.json")["npa"])
    assert ozone.table.model.rowCount() == 4  # three atoms and the totals row


def test_nbo_view():
    d = read_nbo(EPOXIDE)
    v = views.NboView(d)
    atoms = spy(v.atomsSelected)
    assert len(v.orbitals.visible_rows()) == sum(not n["type"].startswith("RY") for n in d["nbos"])
    v.orbitals.set_keep(None)
    assert len(v.orbitals.visible_rows()) == 62
    v.orbitals.sort("index")
    v.orbitals.select_row(5)  # BD C2-C5
    assert atoms[-1] == [1, 4] and v.orbitals.selected()[0]["atoms"] == "C2-C5"
    assert v.e2.visible_rows()[0]["energy_kcal"] == max(r["energy_kcal"] for r in d["e2"])  # strongest first
    v.e2.select_row(0)
    top = max(d["e2"], key=lambda r: r["energy_kcal"])
    centres = {n["index"]: n["centers"] for n in d["nbos"]}
    assert atoms[-1] == sorted({a - 1 for k in ("donor_index", "acceptor_index") for a in centres[top[k]]})
    assert v.tabText(2) == "Resonance" and not hasattr(v, "weights")  # epoxide has no NRT


def test_nbo_view_resonance():
    d = read_nbo(DATA / "ozone.nbo.json")
    v = views.NboView(d)
    atoms = spy(v.atomsSelected)
    w = column(v.weights, "weight_percent")
    assert len(w) == 11 and w == sorted(w, reverse=True)
    assert [r["pair"] for r in v.bond_orders.visible_rows()] == ["O1-O2", "O1-O3", "O2-O3"]
    v.bond_orders.select_row(1)
    assert atoms[-1] == [0, 2]


def test_nbo_view_with_missing_sections():
    v = views.NboView({"npa": [], "nbos": [], "e2": [], "nrt": {}})
    assert v.count() == 3
    assert views.ChargesView([]).table.model.rowCount() == 0


def test_basins_view():
    b = parse_basins(text("eli_analysis.log"))
    v = views.BasinsView(b)
    atoms, points, colours = spy(v.atomsSelected), spy(v.pointSelected), spy(v.colourAtomsRequested)
    assert [r["label1"] for r in v.qtaim.visible_rows()][:7] == ["O1", "C2", "H3", "H4", "C5", "H6", "H7"]
    assert v.qtaim.visible_rows()[0]["volume_a"] == pytest.approx(175.6639 / ANGSTROM ** 3)
    v.qtaim.select_row(1)
    assert atoms[-1] == [1] and points[-1] == [0.636, 14.9, 3.619]
    v.eli.select_row(3)  # "C1-H2 bond" in the log
    assert v.eli.selected()[0]["label1"] == "C2-H3 bond" and atoms[-1] == [1, 2]
    assert points[-1] == [1.394, 14.184, 5.287]
    v.colour.setChecked(True)
    assert len(colours[-1][0]) == 7 and colours[-1][0][0] == pytest.approx(-0.882)
    assert views.BasinsView({"qtaim": [], "eli": []}).count() == 1


def test_non_nuclear_attractors_stay_out_of_atom_colours_and_labels():
    b = {"qtaim": [{"label": "C0", "charge": .1}, {"label": "NNA near C0", "charge": -.5}, {"label": "H1", "charge": .2}]}
    v = views.BasinsView(b)
    assert v.values == [0.1, 0.2] and v.qtaim.visible_rows()[1]["label1"] == "NNA near C1"  # still in the table
    assert views.log_labels("", b) == {0: "C1", 1: "H2"}


def test_fingerprint_drops_pairs_that_are_not_numbers():
    v = views.FingerprintView(np.array([1.0, np.nan, 1.1]), np.array([1.0, 1.2, np.inf]))
    assert v.plot.image.width() > 0


def test_critical_points_view():
    log = text("topology.log")
    cps = parse_critical_points(log)
    v = views.CriticalPointsView(cps, views.log_labels(log))
    atoms, points = spy(v.atomsSelected), spy(v.pointSelected)
    assert "n - b + r - c = 7 - 7 + 1 - 0 = 1, satisfied" in v.summary.text()
    v.table.select_row(2)
    assert atoms[-1] == [2] and points[-1] == cps[2]["xyz"] and v.table.selected()[0]["atoms_t"] == "H3"
    v.kind.setCurrentText("bond")
    assert len(v.table.visible_rows()) == 7
    v.table.select_row(0)
    assert v.table.selected()[0]["atoms_t"] == "near C2" and atoms[-1] == [1]
    eli = text("eli_analysis.log")
    w = views.CriticalPointsView(parse_critical_points(eli), views.log_labels(eli, parse_basins(eli)))
    assert w.table.visible_rows()[7]["atoms_t"] == "H6-C5"  # "H5-C4" counted from 0 in the log
    assert views.poincare_hopf([{"kind": "nuclear"}] * 2) == (2, 0, 0, 0, 2)
    assert "= 0, not 1" in views.CriticalPointsView([]).summary.text()


def test_fingerprint():
    di, de = read_fingerprint(DATA / "Hirshfeld_surface.dat")
    h, lo, hi = views.fingerprint_histogram(di, de)
    assert (lo, hi) == (0.4, 3.0) and h.shape == (260, 260) and h.sum() == 40
    h2, lo2, hi2 = views.fingerprint_histogram(np.array([0.3, 3.3]), np.array([1.0, 1.0]))
    assert lo2 == pytest.approx(0.2) and hi2 == pytest.approx(3.4)  # the window grows to hold every point
    v = views.FingerprintView(di, de, read_face_values(DATA / "Hirshfeld_surface.dat"))
    img = v.plot.image
    assert (img.width(), img.height()) == (260, 260)
    px = {img.pixel(x, y) for x in range(0, 260, 2) for y in range(0, 260, 2)}
    assert len(px) > 1
    assert v.count() == 2 and v.histograms.pick.count() == 5
    v.histograms.pick.setCurrentIndex(2)
    assert v.histograms.plot.counts.sum() == 40
    assert views.colour_map([0, 1]).tolist() == [[30, 60, 200], [220, 20, 20]]


def test_tsc_view():
    v = views.TscView(DATA / "labels.tsc")
    assert "Form factors for 7 atoms and 56 reflections." in v.sentence.text()
    assert column(v.table, "element") == ["O", "C", "H", "H", "C", "H", "H"]
    assert "7 atoms and 33 reflections" in views.TscView(DATA / "ids.tscb").sentence.text()


def test_log_summary():
    bad = views.LogSummary(text("error_missing_wfn.log"), False)
    assert bad.property("kind") == "error" and "missing.gbw" in bad.text.text()
    got = spy(bad.showLogRequested)
    bad.findChild(views.QPushButton).click()
    assert len(got) == 1
    ok = views.LogSummary("", True, 83, [{"kind": "cube", "label": "Electron density"}, {"kind": "log", "label": "Log"}])
    assert ok.property("kind") == "success" and ok.text.text() == "Finished in 1 min 23 s. Produced: Electron density."


def test_view_for(tmp_path):
    nbo = views.view_for({"kind": "nbo", "path": EPOXIDE})
    assert isinstance(nbo, views.ResultTabs) and isinstance(nbo.widget(0), views.ChargesView)
    assert isinstance(nbo.widget(1), views.NboView)
    atoms = spy(nbo.atomsSelected)
    nbo.widget(0).table.select_row(0)
    assert atoms == [[0]]  # passed on by the tabs
    assert isinstance(views.view_for({"kind": "fingerprint", "path": DATA / "Hirshfeld_surface.dat"}), views.FingerprintView)
    assert isinstance(views.view_for({"kind": "tsc", "path": DATA / "ids.tsc"}), views.TscView)
    topo = views.view_for({"kind": "log", "path": DATA / "topology.log"})
    assert [topo.tabText(i) for i in range(topo.count())] == ["Critical points"]
    eli = views.view_for({"kind": "log", "path": DATA / "eli_analysis.log"})
    assert [type(eli.widget(i)) for i in range(eli.count())] == [views.CriticalPointsView, views.BasinsView]
    assert views.view_for({"kind": "log", "path": DATA / "error_cif.log"}) is None
    assert views.view_for({"kind": "cube", "path": tmp_path / "x.cube"}) is None
    empty = tmp_path / "empty.nbo.json"
    empty.write_text(json.dumps({"name": "x"}))
    assert views.view_for({"kind": "nbo", "path": empty}).count() == 1  # no charges tab, the NBO view says what is missing
