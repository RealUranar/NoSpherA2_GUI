import csv, json, math, os, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import numpy as np
import pytest
from PySide6.QtCore import QBuffer, Qt
from PySide6.QtWidgets import QApplication, QLabel

from nosgui import views
from nosgui.cube import ANGSTROM
from nosgui.results import read_salted_distance, parse_basins, parse_critical_points, read_face_values, read_fingerprint, read_nbo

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
    assert [r["name"] for r in t.visible_rows()] == ["b"] and "Total" not in t.tsv()  # no sum of rows that are not shown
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
    values, title, _ = colours[-1]
    assert len(values) == 7 and values[0] == pytest.approx(-0.560974768) and "charge" in title
    v.colour.setChecked(False)
    assert colours[-1] == (None, "", False)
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
    assert w.table.visible_rows()[7]["atoms_t"] == "H6–C5"  # "H5-C4" counted from 0 in the log
    assert w.table.column("rho") and "ellipticity" not in [c[0] for c in w.table.model.cols]  # only from the JSON
    assert views._one_format([{"x": 1.165e6}, {"x": 0.4624}], "x") == ".3e"  # one format per column
    assert views._one_format([{"x": 12.5}, {"x": 0.4624}, {"x": None}], "x") == ".4g"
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
    cif = views.Path(views.__file__).parent / "examples/tsc_tables/epoxide.cif"
    for f in ("ids.tsc", "ids.tscb"):  # labels as NoSpherA2's -tsc_labels resolves them; the file is not changed
        v = views.view_for({"kind": "tsc", "path": DATA / f, "cif": cif})
        assert column(v.table, "scatterer") == ["O1", "C2", "H2a", "H2b", "C3", "H3a", "H3b"]
    assert column(views.TscView(DATA / "labels.tsc", cif).table, "scatterer")[0] == "O1"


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


def view(name):
    from nosgui.results import classify
    return views.view_for(classify(DATA / name) or {"kind": "log", "path": DATA / name})


def test_plot_ticks_hover_and_image(tmp_path):
    assert views.nice_ticks(-0.165, 0.127, 6) == (pytest.approx([-0.15, -0.1, -0.05, 0, 0.05, 0.1]), 0.05)
    assert views.nice_ticks(0, 3, 6)[1] == 0.5 and views.nice_ticks(-356, 0, 6)[1] == 100  # 59 a step rounds up
    assert [views.tick_text(v, 0.25) for v in (-0.5, 0.0, 0.25)] == ["−0.50", "0", "0.25"]
    p = views.Plot("x / Å", "y / e")
    p.line([0, 1, 2], [0, 1, 4], name="curve", dots=True)
    p.rect(0, -2, 0.5, 1.5, "bar", 1, "bar −2")
    p.rule(y=0)
    p.mark(1, 1, "here")
    p.resize(400, 300)
    r = p.plot_rect()
    x0, x1 = p._range(0)
    y0, y1 = p._range(1)
    px = lambda x: r.left() + (x - x0) / (x1 - x0) * r.width()
    py = lambda y: r.bottom() - (y - y0) / (y1 - y0) * r.height()
    p.mouse = views.QPointF(px(2), py(4) + 5)
    assert p._hover(px, py)[1] == "x / Å: 2\ny / e: 4"
    p.mouse = views.QPointF(px(-1), py(1))
    assert p._hover(px, py) == (None, "bar −2")
    assert p.save_image(tmp_path / "p.png") and (tmp_path / "p.png").stat().st_size > 1000


def test_every_plot_type_saves_as_svg_and_pdf_without_hover_marks(tmp_path, monkeypatch):
    from nosgui import dusk
    rng = np.random.default_rng(1)
    plot = views.Plot("x / Å", "y / e")
    plot.line([0, 1, 2], [0, 1, 4], dots=True)
    fp = views.FingerprintPlot(1 + rng.random(200), 1 + rng.random(200))
    hist = views.HistogramPlot(rng.random(100), "Shape index")
    conv = dusk.ConvergencePlot()
    conv.set_data([(i, -1.0 - i, 10.0 ** -i, 10.0 ** (-i - 1), False) for i in range(1, 8)], True)
    levels = dusk.LevelDiagram()
    levels.set_data({"alpha": [-0.6, -0.4, 0.1, 0.3], "n_alpha": 2, "beta": None, "n_beta": 2, "homo": -0.4,
                     "lumo": 0.1, "gap_ev": 0.5 * 27.211386})
    for w in (plot, fp, hist, conv, levels):
        w.resize(420, 360)
    r, (x0, x1), (y0, y1) = plot.plot_rect(), plot._range(0), plot._range(1)
    on_point = views.QPointF(r.left() + (2 - x0) / (x1 - x0) * r.width(), r.bottom() - (4 - y0) / (y1 - y0) * r.height())

    def svg(w):  # the widget's drawing as it is, hover included: what save_figure must leave out
        gen = views.QSvgGenerator()
        buf = QBuffer()
        gen.setOutputDevice(buf)
        gen.setSize(w.size())
        painter = views.QPainter(gen)
        w.render(painter, views.QPoint())
        painter.end()
        return bytes(buf.data()).decode("utf-8")
    # (widget, its axis label, where the mouse is or None, the text its hover draws there); ConvergencePlot and
    # LevelDiagram show hover only as a tooltip, nothing drawn
    cases = [(plot, "x / Å", on_point, "x / Å: 2"), (fp, "d_i / Å", views.QPointF(200, 150), "faces: "),
             (hist, "Shape index", views.QPointF(200, 150), " to "), (conv, "iteration", None, None), (levels, "HOMO", None, None)]
    for w, label, mouse, hover in cases:
        if mouse is not None:
            w.mouse = mouse
            assert hover in svg(w), type(w).__name__  # the control: hover is drawn there
        for kind, head in (("svg", b"<svg"), ("pdf", b"%PDF")):
            f = tmp_path / f"{type(w).__name__}.{kind}"
            assert views.save_figure(w, f), f
            data = f.read_bytes()
            assert head in data[:400], f
            if kind == "svg":
                text = data.decode("utf-8")
                assert label in text and (hover is None or hover not in text), f
        assert getattr(w, "mouse", None) == mouse
    # the dialog's file type gives the format when the name has none
    monkeypatch.setattr(views.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "chosen"), "PDF document (*.pdf)"))
    assert views.ask_save_figure(plot) and (tmp_path / "chosen.pdf").read_bytes().startswith(b"%PDF")


def test_charges_views_from_partitions():
    x = view("epoxide.xyzq")
    atoms, colours, arrows = spy(x.atomsSelected), spy(x.colourAtomsRequested), spy(x.vectorsRequested)
    x.table.sort("MBIS")
    x.table.select_row(0)
    assert atoms[-1] == [0] and x.table.selected()[0]["mu"] == pytest.approx(0.0542, abs=1e-4)  # |μ| of O1, stdout table
    x.colour.setChecked(True)
    assert colours[-1][0][0] == -0.364593 and colours[-1][1] == "MBIS charge / e"
    x.arrows.setChecked(True)
    xyz, vec, title = arrows[-1]
    assert xyz[0] == pytest.approx(np.array([0.394963, 6.979622, 0.803098]) * ANGSTROM) and vec[0].tolist() == [-0.027864, 0.025912, 0.038531]
    x.arrows.setChecked(False)
    assert arrows[-1] == (None, None, "")
    p = view("epoxide.partition_log")
    colours = spy(p.colourAtomsRequested)
    assert p.scheme.count() == 5 and column(p.table, "TFVC")[0] == -1.02
    p.colour.setChecked(True)
    p.scheme.setCurrentText("TFVC charge / e")
    assert colours[-1] == ([-1.02, 0.718, -0.093, -0.099, 0.758, -0.131, -0.13], "TFVC charge / e", False)


def test_npa_and_dipoles_from_logs():
    npa = view("npa_spin.log")
    assert isinstance(npa, views.ResultTabs) and npa.tabText(0) == "Natural charges"
    c = npa.widget(0)
    assert column(c.table, "spin_density") == [-1.08348, 0.02784, 0.02782, 0.02782] and c.values[0] == -0.48709
    d = view("dipoles.log")
    arrows = spy(d.vectorsRequested)
    w = d.widget(0)
    assert d.tabText(0) == "Atomic dipoles" and column(w.table, "mu")[0] == pytest.approx(math.hypot(0.09095873, -0.06979635, -0.1453471))
    w.arrows.setChecked(True)
    xyz, vec, _ = arrows[-1]
    assert xyz is None and vec.shape == (7, 3)  # no positions in the log: the shown structure's atoms
    assert view("npa.log").count() == 1


def test_ibo_view_highlights_atoms_and_shows_the_drawn_cube(tmp_path):
    # the log as the run wrote it, banner first: the cubes lie beside the wavefunction it read, named after it
    (tmp_path / "NoSpherA2_cube.log").write_text('Reading:     "wfn/epoxide.gbw" done!\n' + (DATA / "ibo_cube.log").read_text())
    (tmp_path / "wfn").mkdir()
    (tmp_path / "wfn/epoxide_IBO_10.cube").write_text("")
    (tmp_path / "wfn/other_IBO_10.cube").write_text("")  # newer, but another wavefunction's: not this run's
    w = views.view_for({"kind": "log", "path": tmp_path / "NoSpherA2_cube.log"})
    assert [w.tabText(i) for i in range(w.count())] == ["Intrinsic bond orbitals", "IAO charges"]
    v, atoms, shown = w.widget(0), spy(w.atomsSelected), spy(w.outputRequested)
    rows = v.table.visible_rows()
    assert rows[9]["atoms"] == "C5 0.50, C2 0.50" and rows[9]["cube"] == "yes" and rows[0]["cube"] == ""
    v.table.select_row(0)
    assert atoms[-1] == [0] and not v.show_cube.isEnabled()  # O1's core: no picture drawn
    v.table.select_row(9)
    assert atoms[-1] == [1, 4] and v.show_cube.isEnabled()
    v.show_cube.click()
    assert shown[-1]["kind"] == "cube" and shown[-1]["path"] == tmp_path / "wfn/epoxide_IBO_10.cube"
    assert w.widget(1).values[0] == -0.40698
    assert view("ibo_cube.log").widget(0).show_cube.isHidden()  # the cube is not beside it: nothing to draw


def test_bond_indices_view():
    v = view("nh3bh3.rgbi_log")
    atoms = spy(v.atomsSelected)
    rows = v.pairs.visible_rows()
    assert rows[0]["bond"] == "N1-B2" and rows[0]["total"] == 1.186  # strongest first
    v.pairs.select_row(0)
    assert atoms[-1] == [0, 1]
    assert v.groups.visible_rows()[0]["bond"] == "G1 (NH3) – G2 (BH3)"  # counted from 1, like the atoms
    v.groups.select_row(0)
    assert atoms[-1] == [0, 1, 2, 3, 4, 5, 6, 7]


def test_eqc_view_units():
    v = view("ethane.eqc_log")
    kj = {r["term"]: r["value"] for r in v.terms.visible_rows()}
    assert kj["ΔE, the bond energy"] == pytest.approx(-3.694453 * 96.4853, abs=0.01)  # eV -> kJ/mol
    assert kj["Covalency"] == 59.479403  # percentages are not converted
    bars = [r["r"] for r in v.plot.rects]
    assert bars[1][:2] == pytest.approx((-2.197439 * 96.4853, 0), abs=0.01)  # covalent part from 0
    assert bars[2][0] == pytest.approx(-3.694453 * 96.4853, abs=0.01)  # ionic part stacked after it, ending at ΔE
    v.unit.setCurrentText("Hartree")
    assert {r["term"]: r["value"] for r in v.terms.visible_rows()}["ΔE, the bond energy"] == pytest.approx(-0.135769, abs=1e-6)
    assert column(v.fragments, "E")[0] == pytest.approx(-79.174969626, abs=1e-5)  # the log's E(occ) of the parent
    assert v.plot.xlabel == "Energy / Hartree"


def test_interaction_views():
    v = view("interaction_energies.txt")
    points = spy(v.pointSelected)
    assert column(v.table, "E_total")[0] == -17.313 and "Lattice energy −43.56".replace("−", "-") in v.lattice.text()
    v.table.select_row(0)
    assert points[-1] == pytest.approx([0, 8.4 * ANGSTROM, 0])  # midway between the centroids, in bohr
    v.unit.setCurrentText("kcal/mol")
    assert column(v.table, "E_total")[0] == pytest.approx(-17.313 / 4.184, abs=1e-3)
    p = view("pair_energy.log").widget(0)
    assert isinstance(p, views.PairEnergyView)
    total = [r for r in p.terms.visible_rows() if r["log"] == "total"][0]
    assert total["_total"] and total["value"] == pytest.approx(-4.708, abs=2e-3)
    assert column(p.atoms, "b0")[0] == pytest.approx(54.082 * 4.184, abs=1e-3)


def test_polarizability_view():
    v = view("polarizabilities.dat")
    atoms = spy(v.atomsSelected)
    assert v.scheme.count() == 10 and v.molecule["iso"] == pytest.approx(20.9119, abs=1e-3)  # log: Becke frozen "sum"
    assert "20.912" in v.card.text() and "31.177" in v.card.text()  # α_zz along the molecular axis
    v.table.select_row(0)
    assert atoms[-1] == [0] and "<b>C1</b>" in v.card.text() and "8.615" in v.card.text()
    v.unit.setCurrentText("Å³")
    assert v.molecule["iso"] == pytest.approx(20.9119 / views.BOHR3, abs=1e-3)
    v.part.setCurrentIndex(2)
    assert v.molecule["iso"] == pytest.approx(8.0524 / views.BOHR3, abs=1e-3)  # log: iso_c of the sum


def test_bond_profile_view():
    v = view("bonds/epoxide.gbw_bondwise_laplacian_1_2.dat")
    assert v.list.count() == 2 and v.list.currentRow() == 1 and v.list.item(0).text().startswith("O1–C2")
    p = v.plot
    assert p.xlabel == "Distance from C2 / Å" and [t for *_, t in p.rules] == ["", "C2", "H3"]
    s, lap = p.lines[0]["x"], p.lines[0]["y"]
    assert s[-1] == pytest.approx(1.88464 / ANGSTROM) and p.ylim[0] < lap[len(lap) // 2] < 0
    v.list.setCurrentRow(0)
    assert p.marks[0][2] == "lowest -1.26 at 0.38 Å"  # interior minimum of the O1-C2 profile
    path = view("epoxide.gbw_bond_path_0_1.dat")
    assert path.list.item(0).text().startswith("#1–#2") and path.plot.marks[1][2].startswith("bond critical point")


def test_fractal_view():
    v = view("sucrose_diff.cube_fractal_plot")
    x, y = v.plot.lines[0]["x"], v.plot.lines[0]["y"]
    assert len(x) == 29 and y.min() > 0 and v.plot.marks[0][2] == "top 2.66"  # the 6 uncrossed levels are left out
    assert "e_gross 9.81 e, e_net -0.111 e" in v.summary.text()


def test_new_views_render_in_both_themes(tmp_path):
    from nosgui import theme
    for mode in ("light", "dark"):
        theme.apply(app, mode)
        for name in ("ethane.eqc_log", "sucrose_diff.cube_fractal_plot", "bonds/epoxide.gbw_bondwise_laplacian_0_1.dat"):
            w = view(name)
            w.resize(800, 500)
            assert not w.grab().toImage().isNull()
        assert views.plot_colours(views.Plot())["surface"] == views.QColor(theme.TOKENS[mode]["surface"])
    theme.apply(app, "light")


SAMPLES = Path(__file__).parents[1] / "docs/nosphera2-patches/samples"


def headings(table):
    return [c[0] for c in table.model.cols]


def test_critical_points_view_from_json():
    from nosgui.results import json_labels, read_topology_json
    topo = views.view_for({"kind": "critical_points", "path": SAMPLES / "epoxide.topology.json"})
    assert isinstance(topo, views.CriticalPointsView) and "ellipticity" in headings(topo.table)
    assert "path_a" not in headings(topo.table)  # -topology traces no paths
    atoms = spy(topo.atomsSelected)
    topo.table.select_row(7)
    assert topo.table.selected()[0]["atoms_t"] == "near C2" and atoms[-1] == [1]  # the nearest atom, honestly
    w = views.view_for({"kind": "basins", "path": SAMPLES / "epoxide.basins.json"})
    assert [w.tabText(i) for i in range(w.count())] == ["Critical points", "Basins"]
    v = w.widget(0)
    atoms, points = spy(w.atomsSelected), spy(w.pointSelected)
    assert {"ellipticity", "path_a", "d_a"} <= set(headings(v.table))
    v.table.select_row(7)
    r = v.table.selected()[0]
    assert r["atoms_t"] == "C5–H6" and atoms[-1] == [4, 5] and points[-1] == pytest.approx([-2.3874, 14.2986, 2.0034], abs=1e-4)
    assert r["path_a"] == pytest.approx(1.80775507 / ANGSTROM) and r["ellipticity"] == pytest.approx(0.04533866)
    v.table.select_row(0)
    assert v.table.selected()[0]["atoms_t"] == "O1" and atoms[-1] == [0]
    assert v.select_point(r["xyz"]) and v.table.selected()[0]["atoms_t"] == "C5–H6"  # picked in 3D, quietly
    assert len(points) == 2 and not v.select_point([99.0, 99.0, 99.0])  # a point with no row: no row stays selected
    assert v.table.selected() == [] and len(points) == 2
    cps = read_topology_json(SAMPLES / "epoxide.topology.json")
    cps[0] = {**cps[0], "atoms": [], "non_nuclear": True}
    nna = views.CriticalPointsView(cps, json_labels(SAMPLES / "epoxide.topology.json"))
    assert nna.table.visible_rows()[0]["kind_t"] == "non-nuclear (3,-3)" and nna.table.visible_rows()[0]["atoms_t"] == "near O1"


def test_basins_view_from_json():
    w = views.view_for({"kind": "basins", "path": SAMPLES / "epoxide.basins.json"})
    v = w.widget(1)
    atoms, points = spy(w.atomsSelected), spy(w.pointSelected)
    assert [v.tabText(i) for i in range(v.count())] == ["QTAIM atoms", "Delocalisation", "ELI-D basins"]
    assert "di" not in headings(v.qtaim) and "li" in headings(v.qtaim)  # di is not in the file; the column is left out
    assert headings(v.eli)[:3] == ["label1", "type_t", "atoms_t"]
    assert v.eli.visible_rows()[8]["type_t"] == "lone pair" and v.eli.visible_rows()[7]["atoms_t"] == "C5, C2"
    v.eli.select_row(7)  # the C4-C1 bond basin of the file
    assert atoms[-1] == [1, 4] and points[-1] == [v.eli.selected()[0][k] for k in "xyz"]
    c = {r["from_t"]: r for r in v.contributions.visible_rows()}
    assert c["C2"]["QTAIM (Raub-Jansen)"] == pytest.approx(0.85075644) and c["BD C2-C5"]["NLMO"] == pytest.approx(1.2183638)
    assert len(headings(v.contributions)) == 5 and "C5-C2 bond" in v.contributions_note.text()
    assert v.pairs.visible_rows()[0]["di"] == max(p["di"] for p in v.pairs.visible_rows())  # strongest pair first
    v.pairs.select_row(0)
    assert atoms[-1] == sorted(v.pairs.selected()[0]["atoms"]) and len(atoms[-1]) == 2
    i, j = (k for k, r in enumerate(v.qtaim.model.rows) if r.get("label") in ("O0", "C4"))
    v.matrix.pairClicked.emit(i, j)
    assert {v.pairs.selected()[0]["a1"], v.pairs.selected()[0]["b1"]} == {"O1", "C5"} and atoms[-1] == [0, 4]
    tabs = views.view_for({"kind": "basins", "path": DATA / "json/nh3li.basins.json"})
    spin = tabs.widget(1)
    assert spin.tabText(spin.count() - 1) == "ELI-D by spin" and len(spin.spin.visible_rows()) == 11
    spin.spin_pick.setCurrentText("beta-beta")
    assert len(spin.spin.visible_rows()) == 10 and {"n_alpha", "n_beta", "spin"} <= set(headings(spin.spin))
    got = spy(spin.atomsSelected)
    spin.spin.select_row(0)
    assert got[-1] == [4]  # Li4 core: the fifth atom


def test_log_view_prefers_the_json(tmp_path):
    import shutil
    for n in ("eli.log", "epoxide.basins.json"):
        shutil.copy(DATA / "json" / n, tmp_path)
    w = views.view_for({"kind": "log", "path": tmp_path / "eli.log"})
    cp, b = w.widget(0), w.widget(1)
    assert "path_a" in headings(cp.table) and b.pairs is not None
    assert "di" in headings(b.qtaim) and b.qtaim.visible_rows()[0]["di"] == 1.0858  # from the log
    (tmp_path / "epoxide.basins.json").unlink()
    w = views.view_for({"kind": "log", "path": tmp_path / "eli.log"})
    assert "path_a" not in headings(w.widget(0).table) and w.widget(1).count() == 3  # the pairs are in the log too


def test_json_views_render(tmp_path):
    """Pictures to look at: tmp_path/<name>.png at a typical dock size."""
    for name, path, tab in (("cps", SAMPLES / "epoxide.basins.json", 0), ("deloc", SAMPLES / "epoxide.basins.json", 1),
                            ("eli", SAMPLES / "epoxide.basins.json", 2), ("spin", DATA / "json/nh3li.basins.json", 3)):
        w = views.view_for({"kind": "basins", "path": path})
        if name != "cps":
            w.setCurrentIndex(1)
            w.widget(1).setCurrentIndex(tab)
            if name == "eli":
                w.widget(1).eli.select_row(7)
        w.resize(900, 420)
        w.show()
        app.processEvents()
        img = w.grab().toImage()
        w.hide()
        assert not img.isNull()
        img.save(str(tmp_path / f"{name}.png"))
    print(tmp_path)


def test_salted_distance_with_an_element_the_model_does_not_know():
    rows = read_salted_distance(DATA / "chloromethane_salted_distance.json")  # real library output: Cl has "nov0": null
    v = views.salted_distance_view(rows)
    shown = {r["label"]: v.table.model.index(i, 1).data() for i, r in enumerate(v.table.model.rows)}
    assert shown["Cl2"] == "not covered by the model" and shown["C1"] == "0.229"
    colours = spy(v.colourAtomsRequested)
    v.colour.setChecked(True)
    values, title, sequential = colours[-1]
    assert title == "Novelty" and sequential and math.isnan(values[1]) and values[0] == pytest.approx(0.2289, abs=1e-4)


def test_pda_view_sends_the_chosen_arrangement():
    from nosgui.results import read_pda
    d = read_pda(DATA / "json/water.pda.json")  # Hartree-Fock water
    v, sent, atoms = views.PdaView(d), [], []
    v.electronsRequested.connect(sent.append)
    v.atomsSelected.connect(atoms.append)
    v.start()
    assert sent[-1]["nr"] == 1 and sent[-1]["text"] == "O1-H2 2:0, O1-H3 2:0, O1 4" and sent[-1]["spot"] == 0.2
    v.table.set_filter("no such row")
    v.plot.clicked.emit(0, 2)  # a dot of the plot: its row, whatever the filter hid
    assert sent[-1]["nr"] == 3
    v.show3d.setChecked(False)
    assert sent[-1] is None
    v.show3d.setChecked(True)
    assert sent[-1]["nr"] == 3
    v.bonds.select_row(0)
    assert atoms[-1] == [0, 1]
    text = " ".join(x.text() for x in v.findChildren(QLabel))
    assert "One determinant" in text and "None stands out" not in text and "reached no maximum" not in text
    v = views.PdaView({**d, "determinants": 9, "lost": 900, "found": 1240, "arrangements": [{**d["arrangements"][0], "weight": 0.01}]})
    text = " ".join(x.text() for x in v.findChildren(QLabel))
    assert "One determinant" not in text and "None stands out" in text and "900 snapshots reached no maximum" in text and "The 1 most frequent of 1,240" in text
    views.PdaView({**d, "arrangements": [], "bonds": []}).start()  # an atom, or nothing found: no row to choose


def notes(w):
    return " ".join(l.text() for l in w.findChildren(QLabel))


def test_basin_reports_open_on_their_basins_with_every_part():
    w = view("epoxide.eli_log")
    b = w.widget(0)
    assert isinstance(b, views.BasinsView)
    b.eli.select_row(3)
    rows = b.contributions.visible_rows()
    assert rows[0]["from_t"] == "C2" and "BD C2-H3" in [r["from_t"] for r in rows] and "at least 0.05 e" in b.contributions_note.text()
    v = views.BasinsView(parse_basins(text("eli_spin.log")))
    assert [v.tabText(i) for i in range(v.count())] == ["QTAIM atoms", "Delocalisation", "ELI-D basins", "ELI-D by spin"]
    assert v.pairs.visible_rows()[3]["b1"] == "Li5" and v.spin.model.rowCount() == 11


def test_a_basin_report_shows_its_basins_before_the_critical_points(tmp_path):
    for name, first in (("x.qtaim_log", views.BasinsView), ("x.eli_log", views.BasinsView), ("NoSpherA2.log", views.CriticalPointsView)):
        shutil.copy(DATA / "eli_analysis.log", tmp_path / name)
        w = views.view_for({"kind": "log", "path": tmp_path / name})
        assert isinstance(w.widget(0), first) and w.count() == 2, name


def test_labels_sort_by_their_numbers():
    t = views.DataTable([{"a": x} for x in ("H10", "C1", "H2", "C2-H11", "C2-H3", "")], [("a", "Atom", "", "")])
    t.sort("a")
    assert column(t, "a") == ["", "C1", "C2-H3", "C2-H11", "H2", "H10"]


def test_ibo_cubes_are_found_through_the_jobs_wavefunction(tmp_path):
    shutil.copy(DATA / "ibo_cube.log", tmp_path / "NoSpherA2_cube.log")  # names no wavefunction
    (tmp_path / "epoxide_IBO_10.cube").write_text("")
    (tmp_path / "other_IBO_10.cube").write_text("")
    v = views.view_for({"kind": "log", "path": tmp_path / "NoSpherA2_cube.log", "wfn": tmp_path / "epoxide.gbw"}).widget(0)
    assert v.cubes == {10: tmp_path / "epoxide_IBO_10.cube"}


def test_fukui_table_and_the_plain_plots(tmp_path):
    w = views.view_for({"kind": "table", "path": DATA / "epoxide_fukui.dat"})
    assert [w.tabText(i) for i in range(w.count())] == ["Hirshfeld", "Becke", "TFVC", "MBIS", "EMBIS"]
    t, atoms = w.widget(0).table, spy(w.atomsSelected)
    assert column(t, "label") == ["O1", "C2", "H3", "H4", "C5", "H6", "H7"] and t.visible_rows()[1]["f_plus"] == 0.284173
    t.select_row(4)
    assert atoms[-1] == [4] and "HOMO: orbital 12, LUMO: orbital 13" in notes(w)
    (tmp_path / "a_b_values.dat").write_text("# signed_rho rdg\n# rcut1 0.95 rcut2 0.75\n-1e-2 0.5\n2e-3 0.9\n")
    p = views.view_for({"kind": "table", "path": tmp_path / "a_b_values.dat"}).plot
    assert list(p.lines[0]["x"]) == [-0.01, 0.002] and not p.lines[0]["join"]
    (tmp_path / "Density_C1.dat").write_text("# X\tY\tZ\thirsh\tbecke\t\n0\t0\t0\t1.0\t2.0\t\n0\t3\t4\t0.5\t0.1\t\n")
    p = views.view_for({"kind": "table", "path": tmp_path / "Density_C1.dat"}).plot
    assert p.lines[1]["x"][1] == pytest.approx(5 / ANGSTROM) and [l["name"] for l in p.lines] == ["hirsh", "becke"]
    for name in ("my_values.dat", "Density_x.dat", "fukui.dat"):  # somebody else's: no view, so it opens as text
        (tmp_path / name).write_text("1 2 3\nfour\n")
        assert views.view_for({"kind": "table", "path": tmp_path / name}) is None


def test_elements_of_a_form_factor_table_come_from_the_cif(tmp_path):
    cif = (views.Path(views.__file__).parent / "examples/tsc_tables/epoxide.cif").read_text()
    (tmp_path / "l.cif").write_text(cif.replace("H2a", "Ha ").replace("C3 ", "Ca "))
    for f in ("ids.tsc", "ids.tscb"):
        v = views.TscView(DATA / f, tmp_path / "l.cif")
        assert column(v.table, "scatterer")[2] == "Ha" and column(v.table, "element") == ["O", "C", "H", "H", "C", "H", "H"]


def test_dipole_from_the_centre_of_nuclear_charge():
    atom = lambda n, l, x, q: {"atom": n, "label": l, "xyz": [x, 6.0, 6.0], "charge": q, "dipole": [0.0, 0.0, 0.0], "quadrupole": [0.0] * 6}
    d = {"scheme": "MBIS", "debye": 0.256, "atoms": [atom(1, "Hg1", 6.0, 0.27), atom(2, "I2", 8.553, -0.14), atom(3, "I3", 3.447, -0.14)]}
    assert "dipole is 0.000 D." in notes(views.xyzq_view(d))
    d["atoms"][0]["charge"] = 1.28
    assert "dipole is 0.000 D, measured from its centre of nuclear charge" in notes(views.xyzq_view(d))
    for a, core in zip(d["atoms"], (60, 28, 28)):
        a["charge"] = core
    assert "valence electrons only" in notes(views.xyzq_view(d))


def test_nbo_without_a_fock_matrix_says_so():
    d = read_nbo(EPOXIDE)
    v = views.NboView({**d, "e2": [], "nbos": [{**n, "energy": 0} for n in d["nbos"]]})
    assert v.orbitals.proxy.index(0, v.orbitals.column("energy")).data() == "–" and v.orbitals.visible_rows()[0]["energy"] is None
    assert notes(v).count("has no Fock matrix") == 2 and "above the threshold" not in notes(v)
    assert "above the threshold" in notes(views.NboView({**d, "e2": []}))


def test_resonance_of_an_open_shell_is_ranked_per_spin():
    w = lambda s, k, p: {"structure": k, "spin": s, "weight_percent": p, "changes": "parent"}
    o = lambda s, t: {"atom1": 1, "atom2": 2, "spin": s, "total": t, "covalent": t, "ionic": 0.0}
    v = views.NboView({"npa": [{"atom": 1, "element": "N"}, {"atom": 2, "element": "H"}], "nrt": {
        "present": True, "weights": [w("alpha", 1, 60.0), w("beta", 1, 70.0), w("alpha", 2, 40.0), w("beta", 2, 30.0)],
        "bond_orders": [o("alpha", 0.5), o("beta", 0.45)]}})
    assert [(r["rank"], r["spin"]) for r in v.weights.visible_rows()] == [(1, "alpha"), (2, "alpha"), (1, "beta"), (2, "beta")]
    assert "Alpha: 2 resonance structures; the leading one carries 60.0 %. Beta: 2" in notes(v)
    top = v.bond_orders.visible_rows()[0]
    assert (top["pair"], top["spin"], top["total"]) == ("N1-H2", "alpha + beta", 0.95)


def test_critical_points_name_the_atom_without_its_core():
    path = lambda a: {"atoms": a, "length": 3.48, "gaps": [0.77, 0.57]}
    p = lambda kind, atoms, **k: {"kind": kind, "atoms": atoms, "rho": 0.1, "laplacian": 0.1, "near": atoms[0], **k}
    cps = [p("nuclear", [1]), p("nuclear", [2]), p("bond", [0, 1], bond_path=path([0, 1])), p("bond", [0, 2], bond_path=path([0, 2]))]
    v = views.CriticalPointsView(cps, {0: "Hg1", 1: "I2", 2: "I3"})
    assert "Hg1 has no density maximum" in v.summary.text() and "points are missing" not in v.summary.text()
    assert v.table.proxy.index(2, v.table.column("path_a")).data() == "1.842, not to the nucleus"
    assert "points are missing" in views.CriticalPointsView(cps[1:3]).summary.text()  # not explained by the bare atom alone


def test_a_change_of_unit_or_part_keeps_the_selection():
    v = view("interaction_energies.txt")
    points = spy(v.pointSelected)
    v.table.select_row(1)
    rank, n = v.table.selected()[0]["rank"], len(points)
    v.unit.setCurrentText("kcal/mol")
    assert [r["rank"] for r in v.table.selected()] == [rank] and len(points) == n  # and the camera stays
    p = view("polarizabilities.dat")
    p.table.select_row(1)
    label = p.table.selected()[0]["label"]
    p.part.setCurrentIndex(1)
    assert [r["label"] for r in p.table.selected()] == [label] and f"<b>{label}</b>, Own dipole" in p.card.text()


def test_the_interaction_view_fits_the_results_panel():
    v = view("interaction_energies.txt")
    v.resize(700, 500)
    v.grab()  # lays it out
    assert v.cutoff.y() > v.framework.geometry().bottom()  # one row of all controls was wider than the panel
    heads = v.table.headings()
    assert heads[4].startswith("Total") and v.table.proxy.sortColumn() == 4


def test_the_eqc_table_names_the_atoms_of_the_fragments():
    from nosgui.app_results import eqc_fragments
    f = eqc_fragments({"argv": ["-eqc", "ethane.gbw", "-eqc_frag", "0,2-4", "-1", "2", "1,5-7", "0", "2", "-eqc_method", "hf"]})
    assert f == [[0, 2, 3, 4], [1, 5, 6, 7]]
    v = views.view_for({"kind": "eqc", "path": DATA / "ethane.eqc_log", "fragments": f, "atoms": ["C1", "C2", *(f"H{i}" for i in range(3, 9))]})
    assert column(v.fragments, "atoms") == ["", "C1, H3, H4, H5", "C2, H6, H7, H8"]
    atoms = spy(v.atomsSelected)
    v.fragments.select_row(2)
    assert atoms == [[1, 5, 6, 7]]
    assert "Atoms" not in view("ethane.eqc_log").fragments.headings()  # opened on its own: the log has none


def test_tables_of_an_ecp_molecule_say_which_electrons_they_leave_out():
    said = lambda w: " ".join(l.text() for l in w.findChildren(QLabel))
    npa = [{"atom": i + 1, "element": e, "charge": q, "core": c, "valence": v, "rydberg": 0.0, "total": t} for i, (e, q, c, v, t) in
           enumerate([("Hg", 0.84022, 8.0, 11.16, 19.15978), ("I", -0.42011, 18.0, 7.42, 25.42011), ("I", -0.42011, 18.0, 7.42, 25.42011)])]
    assert "60 core electrons of Hg and 28 core electrons of each I are not counted in the Core" in said(views.ChargesView(npa))
    row = lambda l, n, **k: {"label": l, "electrons": n, "volume": 1.0, "maximum": 1.0, "x": 0.0, "y": 0.0, "z": 0.0, **k}
    q = [row("Hg0", 79.5896, charge=0.4104, li=18.4141, di=1.1755), row("I1", 53.19, charge=-0.19, li=24.4795, di=0.7104)]
    v = views.BasinsView({"qtaim": q, "eli": [row("Hg0 core", 18.9), row("I1 core", 25.2)]})
    assert "60 core electrons of Hg and 28 core electrons of I are counted in Electrons, but not in DI and LI" in said(v)
    assert "28 core electrons of I are not counted here" in said(v)
    assert "ECP" not in said(view("npa.log").widget(0)) + said(view("epoxide.eli_log"))


def test_labels_without_an_element_are_not_called_hashed(tmp_path):
    (tmp_path / "x.tsc").write_text((DATA / "labels.tsc").read_text().replace("O1", "o1"))
    v = views.TscView(tmp_path / "x.tsc")
    said = " ".join(l.text() for l in v.findChildren(QLabel))
    assert "Elements: C 2, H 4, not known 1" in said and "hashed" not in said


# ---- the descriptors ---------------------------------------------------------------------------------------------

def test_rings_and_fields_open_with_the_qtaim_report():
    w = view("descriptors/borazine.qtaim_log")
    tabs = {w.tabText(i): w.widget(i) for i in range(w.count())}
    assert list(tabs)[-2:] == ["Rings", "Potential and field"]
    (r,) = tabs["Rings"].table.visible_rows()
    assert r["hint"] == "HOMA and PDI disagree"  # equal bonds, but the electrons stay on nitrogen
    atoms = spy(w.atomsSelected)
    tabs["Rings"].table.select_row(0)
    assert atoms[-1] == [0, 1, 2, 3, 4, 5]
    assert "Mössbauer" not in " ".join(headings(tabs["Potential and field"].nuclei))  # no iron, no such column
    f = view("descriptors/ferrocene.qtaim_log")
    rings, fields = (f.widget(i) for i in range(f.count()) if f.tabText(i) in ("Rings", "Potential and field"))
    assert "hint" not in headings(rings.table)
    atoms = spy(f.atomsSelected)
    fields.nuclei.select_row(0)
    fields.bonds.select_row(0)
    assert atoms[0] == [0] and len(atoms[1]) == 2


def test_force_constants_mark_small_rings_and_hydrogen_bonds():
    v = view("descriptors/methylenecyclopropane_freq.log").widget(0)
    note = {r["bond"]: r["hint"] for r in v.table.visible_rows()}
    assert {b for b, n in note.items() if "ring of 3" in n} == {"C1-C2", "C1-C3", "C2-C3"} and note["C1-C4"] == ""
    w = view("descriptors/water_dimer_freq.log").widget(0)
    assert [r["bond"] for r in w.table.visible_rows() if r["hint"] == "hydrogen bond"] == ["H3···O4"]
    square = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 4)]
    assert [views.small_ring(b, square) for b in square] == [4, 4, 4, 4, 0] and views.small_ring((0, 1), square, 3) == 0


def test_pio_view_draws_both_orbitals_of_a_pair(tmp_path):
    for n in ("m.pio_log", "m_PIO_1_A.cube", "m_PIO_1_B.cube", "m_PIO_3_A.cube"):  # 3: an earlier run's, this log does not name it
        (tmp_path / n).write_text((DATA / "descriptors/zeise.pio_log").read_text() if n.endswith("log") else "")
    v = views.view_for({"kind": "pio", "path": tmp_path / "m.pio_log"})
    atoms, shown = spy(v.atomsSelected), spy(v.outputRequested)
    assert column(v.table, "cube") == ["yes"] + 8 * [""]
    v.table.select_row(2)
    assert not v.show_cube.isEnabled()
    v.table.select_row(0)
    v.show_cube.click()
    assert atoms[-1] == [0, 1, 2, 9] and [o["path"].name for o in shown] == ["m_PIO_1_A.cube", "m_PIO_1_B.cube"] and shown[0]["kind"] == "cube"
    assert "cube" not in headings(view("descriptors/zeise.pio_log").table) and "spin" in headings(view("descriptors/ethoxy.pio_log").table)


def test_igmh_view_colours_atoms_and_shows_the_surface(tmp_path):
    for n in ("m.igmh_log", "m_IGMH_inter.cube"):
        (tmp_path / n).write_text((DATA / "descriptors/water_dimer.igmh_log").read_text() if n.endswith("log") else "")
    v = views.view_for({"kind": "igmh", "path": tmp_path / "m.igmh_log"})
    atoms, shown, colours = spy(v.atomsSelected), spy(v.outputRequested), spy(v.colourAtomsRequested)
    v.pairs.select_row(0)
    v.atoms.select_row(3)
    v.show_cube.click()
    v.colour.setChecked(True)
    assert atoms == [[2, 3], [3]] and shown[0]["path"].name == "m_IGMH_inter.cube"
    assert colours[0][0] == [23.76, 5.92, 70.33, 66.80, 16.60, 16.60] and colours[0][2] is True
    assert view("descriptors/water_dimer.igmh_log").show_cube.isHidden()


def test_eqc_view_lists_the_nocv_in_the_chosen_unit(tmp_path):
    for n in ("m.eqc_log", "m_NOCV_beta_1.cube"):
        (tmp_path / n).write_text((DATA / "descriptors/ethane_nocv.eqc_log").read_text() if n.endswith("log") else "")
    v = views.view_for({"kind": "eqc", "path": tmp_path / "m.eqc_log"})
    shown = spy(v.outputRequested)
    assert column(v.nocv.table, "E")[0] == pytest.approx(-3.0870 * 96.4853, abs=0.01) and column(v.nocv.table, "flow1")[0] == 0.3087
    v.unit.setCurrentText("eV")
    assert column(v.nocv.table, "E")[0] == -3.0870
    v.nocv.table.select_row(0)
    assert not v.nocv.show_cube.isEnabled()  # the alpha picture is gone
    v.nocv.table.select_row(6)
    v.nocv.show_cube.click()
    assert shown[0]["path"].name == "m_NOCV_beta_1.cube"
