"""Result widgets: tables and plots of parsed NoSpherA2 output, linked to the 3D view only through signals.

Common signals: atomsSelected(list) 0-based atoms to highlight, pointSelected(object) xyz in bohr to centre on,
colourAtomsRequested(object, str) per-atom values (None restores element colours) and their title."""
import csv
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QPointF, QRectF, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPalette, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QPushButton, QSplitter, QStyledItemDelegate,
                               QTableView, QTabWidget, QVBoxLayout, QWidget)

from .cube import ANGSTROM
from .results import (error_summary, parse_basins, parse_critical_points, read_face_values, read_fingerprint, read_log, read_nbo,
                      tsc_summary)

BOHR3 = ANGSTROM ** 3  # bohr³ per Å³
CP_COLOURS = {"nuclear": "#8a8a8a", "bond": "#2ca02c", "ring": "#d62728", "cage": "#1f77b4"}  # as in viewer.py
NEGATIVE, POSITIVE = QColor(214, 39, 40, 90), QColor(31, 119, 180, 90)  # translucent: readable on light and dark


BAR_WIDTH = 56


def _dot(colour, cache={}):
    if colour not in cache:
        pm = QPixmap(12, 12)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(colour))
        p.drawEllipse(1, 1, 10, 10)
        p.end()
        cache[colour] = QIcon(pm)
    return cache[colour]


def _wrap(text, width=16):
    """Long headings on two lines, broken at the space nearest the middle, so columns stay narrow."""
    spaces = [i for i, ch in enumerate(text) if ch == " "]
    if len(text) <= width or not spaces:
        return text
    i = min(spaces, key=lambda i: abs(i - len(text) / 2))
    return text[:i] + "\n" + text[i + 1:]


def _value(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _fmt(v, fmt):
    v = _value(v)
    return "" if v is None else format(v, fmt) if fmt else str(v)


def _raw(v):
    v = _value(v)
    return "" if v is None else str(v)


def _plus_one(text):
    """Atom labels of the ELI/QTAIM logs count from 0 ("C1-H2 bond"); the GUI's from 1 ("C2-H3 bond")."""
    return re.sub(r"\b([A-Z][a-z]?)(\d+)\b", lambda m: m[1] + str(int(m[2]) + 1), text)


def _atoms(text, base=1):
    """0-based atom indices named in a label such as "C2-H3 bond" or "( O 1- O 2)"."""
    return list(dict.fromkeys(int(n) - base for n in re.findall(r"\b[A-Z][a-z]? ?(\d+)\b", text)))


def _nuclear(rows):
    """QTAIM basin rows that belong to an atom; a non-nuclear attractor ("NNA near C3") is no atom."""
    return [r for r in rows if re.fullmatch(r"[A-Z][a-z]?\d+", r["label"])]


def _tidy(nbo_name):  # "BD ( 1) C 2- H 3" -> "BD (1) C2-H3"
    return re.sub(r"\b([A-Z][a-z]?) (\d+)", r"\1\2", re.sub(r"\(\s*(\d+)\)", r"(\1)", nbo_name)).replace("- ", "-").replace("( ", "(")


class _Model(QAbstractTableModel):
    def __init__(self, rows, cols):
        super().__init__()
        self.rows, self.cols = rows, cols

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(self.cols)

    def data(self, index, role=Qt.DisplayRole):
        row, (key, _, fmt, *_rest) = self.rows[index.row()], self.cols[index.column()]
        if role == Qt.DisplayRole:
            return _fmt(row.get(key), fmt)
        if role == Qt.UserRole:
            return _value(row.get(key))
        if role == Qt.TextAlignmentRole:
            return int((Qt.AlignRight if fmt else Qt.AlignLeft) | Qt.AlignVCenter)
        if role == Qt.FontRole and row.get("_total"):
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.DecorationRole and index.column() == 0 and "_dot" in row:
            return _dot(row["_dot"])
        if role == Qt.ToolTipRole and fmt and _value(row.get(key)) is not None:
            return _raw(row.get(key))  # full precision
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        key, heading, fmt, unit, *tip = self.cols[section]
        if role == Qt.DisplayRole:
            return _wrap(f"{heading} / {unit}" if unit else heading)
        if role == Qt.ToolTipRole and tip:
            return tip[0]
        return None


class _Proxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text, self.keep = "", None

    def filterAcceptsRow(self, source_row, parent):
        m = self.sourceModel()
        row = m.rows[source_row]
        if row.get("_total"):
            return True
        if self.keep and not self.keep(row):
            return False
        t = self.text.lower()
        return not t or any(t in _fmt(row.get(c[0]), c[2]).lower() for c in m.cols)

    def lessThan(self, a, b):
        m = self.sourceModel()
        ra, rb = m.rows[a.row()], m.rows[b.row()]
        if ra.get("_total") or rb.get("_total"):  # the totals row stays last in both directions
            return bool(rb.get("_total")) == (self.sortOrder() == Qt.AscendingOrder)
        va, vb = _value(ra.get(m.cols[a.column()][0])), _value(rb.get(m.cols[a.column()][0]))
        if va is None or vb is None:
            return va is None and vb is not None
        return va < vb


class _Bars(QStyledItemDelegate):
    """A bar behind the number: signed values grow left (red) or right (blue) of the middle, others from the left."""
    def __init__(self, parent, scale, signed):
        super().__init__(parent)
        self.scale, self.signed = scale or 1.0, signed

    def paint(self, p, opt, index):
        super().paint(p, opt, index)
        v = index.data(Qt.UserRole)
        if isinstance(v, (int, float)) and not index.data(Qt.FontRole):
            r = QRectF(opt.rect).adjusted(4, 5, -4, -5)
            r.setWidth(BAR_WIDTH)  # the number is right-aligned in the rest of the cell
            p.save()
            if self.signed:
                half = r.width() / 2
                bar = QRectF(r.center().x(), r.top(), max(-1, min(1, v / self.scale)) * half, r.height()).normalized()
                p.fillRect(bar, NEGATIVE if v < 0 else POSITIVE)
                p.setPen(QPen(opt.palette.color(QPalette.Mid), 1))
                p.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))
            else:
                c = QColor(opt.palette.color(QPalette.Accent))
                c.setAlpha(110)
                p.fillRect(QRectF(r.left(), r.top(), r.width() * max(0, min(1, v / self.scale)), r.height()), c)
            p.restore()


class DataTable(QWidget):
    """Sortable, filterable table of dicts. columns: (key, heading, format spec or "" for text, unit[, tooltip])."""
    rowsSelected = Signal(list)

    def __init__(self, rows, columns, totals=(), sort=None, filter_box=True, parent=None):
        super().__init__(parent)
        rows = [dict(r) for r in rows]
        if totals and rows:
            rows.append({"_total": True, columns[0][0]: "Total",
                         **{k: sum(_value(r.get(k)) or 0 for r in rows) for k in totals}})
        self.model, self.proxy = _Model(rows, list(columns)), _Proxy()
        self.proxy.setSourceModel(self.model)
        self.view = v = QTableView(objectName="dataTable")
        v.setModel(self.proxy)
        v.setSortingEnabled(True)
        v.setAlternatingRowColors(True)
        v.setSelectionBehavior(QAbstractItemView.SelectRows)
        v.setSelectionMode(QAbstractItemView.ExtendedSelection)
        v.setEditTriggers(QAbstractItemView.NoEditTriggers)
        v.verticalHeader().hide()
        v.setWordWrap(False)
        v.horizontalHeader().setHighlightSections(False)
        v.sortByColumn(*(sort or (-1, Qt.AscendingOrder)))
        v.resizeColumnsToContents()
        for c in range(len(columns)):
            v.setColumnWidth(c, min(max(v.columnWidth(c), 56), 420))
        v.horizontalHeader().setStretchLastSection(not columns[-1][2])  # stretch text, not a lone number far right
        v.selectionModel().selectionChanged.connect(lambda *_: self.rowsSelected.emit(self.selected()))
        v.setContextMenuPolicy(Qt.CustomContextMenu)
        v.customContextMenuRequested.connect(self._menu)
        QShortcut(QKeySequence.Copy, v, self.copy, context=Qt.WidgetWithChildrenShortcut)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.filter = QLineEdit(placeholderText="Filter rows…", clearButtonEnabled=True)
        self.filter.textChanged.connect(self.set_filter)
        if filter_box:
            lay.addWidget(self.filter)
        lay.addWidget(v)

    def column(self, key):
        return [c[0] for c in self.model.cols].index(key)

    def sort(self, key, descending=False):
        self.view.sortByColumn(self.column(key), Qt.DescendingOrder if descending else Qt.AscendingOrder)

    def set_bars(self, key, signed):
        values = [abs(r[key]) for r in self.model.rows if not r.get("_total") and _value(r.get(key)) is not None]
        c = self.column(key)
        self.view.setItemDelegateForColumn(c, _Bars(self.view, max(values, default=1.0), signed))
        self.view.setColumnWidth(c, self.view.columnWidth(c) + BAR_WIDTH)

    def set_filter(self, text):
        self.proxy.text = text
        self.proxy.invalidateFilter()

    def set_keep(self, keep):
        """keep(row) -> bool hides the rows it rejects (None shows all)."""
        self.proxy.keep = keep
        self.proxy.invalidateFilter()

    def visible_rows(self):
        return [self.model.rows[self.proxy.mapToSource(self.proxy.index(i, 0)).row()] for i in range(self.proxy.rowCount())]

    def selected(self):
        rows = sorted(self.view.selectionModel().selectedRows(), key=lambda i: i.row())
        return [r for r in (self.model.rows[self.proxy.mapToSource(i).row()] for i in rows) if not r.get("_total")]

    def select_row(self, i):
        self.view.selectRow(i)

    def headings(self):
        return [self.model.headerData(c, Qt.Horizontal).replace("\n", " ") for c in range(len(self.model.cols))]

    def tsv(self, selected=False):
        """Tab-separated header and rows in the shown order, numbers at full precision."""
        rows = self.selected() if selected else self.visible_rows()
        lines = ["\t".join(self.headings())]
        lines += ["\t".join(_raw(r.get(c[0])) for c in self.model.cols) for r in rows]
        return "\n".join(lines) + "\n"

    def copy(self, whole=False):
        QApplication.clipboard().setText(self.tsv(selected=not whole and bool(self.selected())))

    def export_csv(self, path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(self.headings())
            w.writerows([_raw(r.get(c[0])) for c in self.model.cols] for r in self.visible_rows())

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Copy selection", self.copy).setEnabled(bool(self.selected()))
        m.addAction("Copy whole table", lambda: self.copy(whole=True))
        m.addAction("Export CSV…", self._export)
        m.exec(self.view.viewport().mapToGlobal(pos))

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export table", "table.csv", "CSV (*.csv)")
        if path:
            self.export_csv(path)


def _note(text, wrap=True):
    label = QLabel(text, wordWrap=wrap, objectName="hintLabel")
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def _column(*widgets, margins=6):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(margins, margins, margins, margins)
    for x in widgets:
        lay.addWidget(x, 0 if isinstance(x, (QLabel, QCheckBox)) else 1)
    return w


class ChargesView(QWidget):
    """Natural population analysis: one row per atom."""
    atomsSelected = Signal(list)
    colourAtomsRequested = Signal(object, str)

    def __init__(self, npa, parent=None):
        super().__init__(parent)
        rows = [{**r, "label": f"{r['element']}{r['atom']}"} for r in npa]
        cols = [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
                ("charge", "Natural charge", ".4f", "e",
                 "Nuclear charge minus the electrons assigned to the atom; negative means the atom gained electrons."),
                ("core", "Core", ".4f", "e", "Electrons in the inner shells, close to 2 for C, N, O."),
                ("valence", "Valence", ".4f", "e", "Electrons in the valence shell, the ones that take part in bonding."),
                ("rydberg", "Rydberg", ".4f", "e",
                 "Electrons in the higher, normally empty shells; small values are normal."),
                ("total", "Total", ".4f", "e", "All electrons assigned to the atom (core + valence + Rydberg).")]
        if any("spin_density" in r for r in npa):
            cols.append(("spin_density", "Spin density", ".4f", "e",
                         "Excess of alpha over beta electrons on the atom; where the unpaired electron sits."))
        self.table = DataTable(rows, cols, totals=[c[0] for c in cols[1:]])
        self.table.set_bars("charge", signed=True)
        self.table.rowsSelected.connect(lambda rs: self.atomsSelected.emit([r["atom"] - 1 for r in rs]))
        self.colour = QCheckBox("Colour atoms by charge")
        self.values = [r["charge"] for r in sorted(npa, key=lambda r: r["atom"])]
        self.colour.toggled.connect(lambda on: self.colourAtomsRequested.emit(
            self.values if on else None, "NPA charge / e" if on else ""))
        self.colour.setEnabled(bool(npa))
        top = QHBoxLayout()
        top.addWidget(_note("Natural population analysis (NPA): how the electrons are shared out between the atoms. "
                            "Blue bars: positive atoms, red bars: negative atoms."), 1)
        top.addWidget(self.colour)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)


_TYPES = {"BD": "bond", "BD*": "antibond", "LP": "lone pair", "CR": "core", "RY": "Rydberg", "RY*": "Rydberg",
          "LV": "empty valence", "3C": "three-centre bond", "3C*": "three-centre antibond"}


def _hybrid(h):
    s, p, d = h.get("s", 0), h.get("p", 0), h.get("d", 0)
    if s >= 99.5:
        return "s"
    if s < 0.5:
        return "d" if d > p else "p"
    return f"sp{p / s:.2f}" + (f"d{d / s:.2f}" if d / s >= 0.01 else "")


def _composition(nbo):
    hs = nbo.get("hybrids", [])
    if len(hs) == 1:
        h = hs[0]
        return f"{h['element']}{h['atom']} {_hybrid(h)} ({h.get('s', 0):.0f}% s, {h.get('p', 0):.0f}% p)"
    return " · ".join(f"{h['element']}{h['atom']} {h['weight_percent']:.0f}% {_hybrid(h)}" for h in hs)


class NboView(QTabWidget):
    """Natural bond orbitals, donor-acceptor energies and resonance structures of a *.nbo.json."""
    atomsSelected = Signal(list)

    def __init__(self, nbo, parent=None):
        super().__init__(parent)
        open_shell = any(n.get("spin") for n in nbo.get("nbos", []) + nbo.get("e2", []))
        spin = [("spin", "Spin", "", "", "Alpha or beta electrons (open-shell molecules are analysed per spin).")]
        elements = {r["atom"]: r["element"] for r in nbo.get("npa", [])}
        for n in nbo.get("nbos", []):
            elements.update((h["atom"], h["element"]) for h in n.get("hybrids", []))
        lab = lambda a: f"{elements.get(a, '')}{a}"
        self.addTab(self._orbitals(nbo.get("nbos", []), lab, spin if open_shell else []), "Orbitals")
        self.addTab(self._e2(nbo.get("e2", []), nbo.get("nbos", []), spin if open_shell else []), "Donor-acceptor")
        self.addTab(self._nrt(nbo.get("nrt", {}), lab), "Resonance")

    def _orbitals(self, nbos, lab, spin):
        if not nbos:
            return _column(_note("This file has no natural bond orbitals."))
        rows = [{**n, "kind": _TYPES.get(n["type"], n["type"]), "atoms": "-".join(lab(a) for a in n.get("centers", [])),
                 "composition": _composition(n)} for n in nbos]
        t = DataTable(rows, [
            ("index", "#", "d", "", "Number of the orbital in NoSpherA2's list."),
            ("type", "Type", "", "", "BD bond, BD* antibond, LP lone pair, CR core, RY Rydberg, LV empty valence."),
            ("kind", "Meaning", "", ""),
            ("atoms", "Atoms", "", "", "The atoms the orbital sits on."),
            *spin,
            ("occupancy", "Occupancy", ".4f", "e",
             "Electrons in the orbital: near 2 (1 per spin) for a filled bond or lone pair, near 0 for an empty one."),
            ("energy", "Energy", ".4f", "Eh", "Orbital energy in Hartree."),
            ("composition", "Hybrid composition", "", "",
             "Share of each atom and its hybrid: sp2.00 means twice as much p as s character.")])
        t.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a - 1 for r in rs for a in r.get("centers", [])})))
        ry = QCheckBox("Show Rydberg orbitals")
        ry.toggled.connect(lambda on: t.set_keep(None if on else lambda r: not r["type"].startswith("RY")))
        t.set_keep(lambda r: not r["type"].startswith("RY"))
        self.orbitals = t
        return _column(_note("Natural bond orbitals: the molecule's electrons as bonds, lone pairs and cores. "
                             "Rydberg orbitals are hidden; they hold almost no electrons."), ry, t)

    def _e2(self, e2, nbos, spin):
        if not e2:
            return _column(_note("No donor-acceptor interactions above the threshold in this file."))
        centers = {n["index"]: n.get("centers", []) for n in nbos}
        rows = [{**r, "donor_t": _tidy(r["donor"]), "acceptor_t": _tidy(r["acceptor"]),
                 "_atoms": sorted({a - 1 for k in ("donor_index", "acceptor_index") for a in centers.get(r[k], [])})}
                for r in e2]
        t = DataTable(rows, [
            ("donor_t", "Donor (filled)", "", "", "The filled orbital that gives electrons away."),
            ("acceptor_t", "Acceptor (empty)", "", "", "The empty orbital that takes them up."),
            *spin,
            ("energy_kcal", "E(2)", ".2f", "kcal/mol",
             "Second-order stabilisation energy of the donation: the larger, the stronger the delocalisation."),
            ("e_diff", "E(j) - E(i)", ".3f", "Eh", "Energy gap between acceptor and donor orbital."),
            ("fij", "F(i,j)", ".3f", "Eh", "Coupling (Fock matrix element) between the two orbitals.")],
            sort=(2 + len(spin), Qt.DescendingOrder))
        t.set_bars("energy_kcal", signed=False)
        t.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
        self.e2 = t
        return _column(_note("Second-order perturbation analysis: electrons that leak from a filled orbital into "
                             "an empty one. Selecting a row highlights the atoms of both orbitals."), t)

    def _nrt(self, nrt, lab):
        if not nrt.get("present"):
            return _column(_note("No resonance (NRT) analysis in this file. Ask for NRT in the NBO settings to get "
                                 "resonance structures and bond orders."))
        weights = sorted(nrt.get("weights", []), key=lambda w: -w["weight_percent"])
        rows = [{**w, "rank": i + 1, "changes": _tidy(w["changes"]) or "(reference structure)",
                 "_atoms": _atoms(w["changes"])} for i, w in enumerate(weights)]
        spin = [("spin", "Spin", "", "")] if any(w.get("spin") for w in weights) else []
        w = DataTable(rows, [("rank", "Rank", "d", ""), ("structure", "Structure", "d", ""), *spin,
                             ("weight_percent", "Weight", ".2f", "%", "How much this Lewis structure contributes."),
                             ("changes", "Differs from structure 1 by", "", "",
                              "Bonds and lone pairs added or (in brackets) removed relative to the leading structure.")],
                      filter_box=False)
        w.set_bars("weight_percent", signed=False)
        w.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
        bonds = [{**b, "pair": f"{lab(b['atom1'])}-{lab(b['atom2'])}"} for b in nrt.get("bond_orders", [])
                 if not b.get("diagonal")]
        b = DataTable(bonds, [("pair", "Bond", "", ""), *spin,
                              ("total", "Bond order", ".3f", "", "Weighted average number of bonds between the two atoms."),
                              ("covalent", "Covalent part", ".3f", ""), ("ionic", "Ionic part", ".3f", "")],
                      filter_box=False)
        b.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({r[k] - 1 for r in rs for k in ("atom1", "atom2")})))
        self.weights, self.bond_orders = w, b
        split = QSplitter(Qt.Vertical)
        split.addWidget(_column(QLabel("Resonance structures, by weight"), w, margins=0))
        split.addWidget(_column(QLabel("Natural bond orders"), b, margins=0))
        return _column(_note(f"{len(weights)} resonance structures; the leading one carries "
                             f"{weights[0]['weight_percent']:.1f} %." if weights else "No structures."), split)


class BasinsView(QTabWidget):
    """QTAIM atomic basins and ELI-D basins from an -eli_analysis / -qtaim log."""
    atomsSelected = Signal(list)
    pointSelected = Signal(object)
    colourAtomsRequested = Signal(object, str)

    def __init__(self, basins, parent=None):
        super().__init__(parent)
        q = [{**r, "label1": _plus_one(r["label"]), "volume_a": r.get("volume", math.nan) / BOHR3} for r in
             basins.get("qtaim", [])]
        e = [{**r, "label1": _plus_one(r["label"]), "volume_a": r.get("volume", math.nan) / BOHR3} for r in
             basins.get("eli", [])]
        vol = ("volume_a", "Volume", ".3f", "Å³", "Space the basin fills (out to the density cut-off), converted from bohr³.")
        self.qtaim = self.eli = None
        if q:
            self.qtaim = DataTable(q, [
                ("label1", "Atom", "", "", "QTAIM atom: the region whose density flows to this nucleus."),
                ("electrons", "Electrons", ".4f", "e", "Electrons inside the atom's basin."),
                ("charge", "Charge", ".4f", "e", "Nuclear charge minus the electrons in the basin."),
                vol,
                ("li", "Localisation index", ".4f", "e", "Electrons that stay within this atom (not shared)."),
                ("di", "Delocalisation index", ".4f", "e",
                 "Half the electrons this atom shares with all others; about 1 per single bond.")],
                totals=["electrons", "charge"])
            self.qtaim.set_bars("charge", signed=True)
            self.qtaim.rowsSelected.connect(self._picked)
            self.colour = QCheckBox("Colour atoms by QTAIM charge")
            self.values = [r["charge"] for r in sorted(_nuclear(q), key=lambda r: _atoms(r["label"], 0)[0])]
            self.colour.toggled.connect(lambda on: self.colourAtomsRequested.emit(
                self.values if on else None, "QTAIM charge / e" if on else ""))
            row = QHBoxLayout()
            row.addWidget(_note("Bader's atoms in molecules: space split at the zero-flux surfaces of the density."), 1)
            row.addWidget(self.colour)
            w = _column(self.qtaim)
            w.layout().insertLayout(0, row)
            self.addTab(w, "QTAIM atoms")
        if e:
            self.eli = DataTable(e, [
                ("label1", "Basin", "", "", "ELI-D basin: a core shell, a bond or a lone pair."),
                ("electrons", "Electrons", ".4f", "e", "Electrons in the basin; about 2 for a bond or a lone pair."),
                vol,
                ("maximum", "ELI-D at attractor", ".3f", "", "Electron localisability at the basin's maximum.")],
                totals=["electrons"])
            self.eli.rowsSelected.connect(self._picked)
            self.addTab(_column(_note("Electron localisability (ELI-D) basins: where electron pairs sit. "
                                      "Selecting a row centres the view on its attractor."), self.eli), "ELI-D basins")
        if not q and not e:
            self.addTab(_column(_note("No basin tables in this log.")), "Basins")

    def _picked(self, rows):
        if not rows:
            return
        self.atomsSelected.emit(sorted({a for r in rows for a in _atoms(r["label"], 0)}))
        r = rows[-1]
        if _value(r.get("x")) is not None:
            self.pointSelected.emit([r["x"], r["y"], r["z"]])


_CP_NAMES = {"nuclear": "nuclear (3,-3)", "bond": "bond (3,-1)", "ring": "ring (3,+1)", "cage": "cage (3,+3)"}


def poincare_hopf(cps):
    """(n, b, r, c, n - b + r - c) of a list of critical points."""
    k = Counter(c["kind"] for c in cps)
    n, b, r, c = (k[x] for x in ("nuclear", "bond", "ring", "cage"))
    return n, b, r, c, n - b + r - c


class CriticalPointsView(QWidget):
    """Critical points of the electron density; labels: 0-based atom -> label (missing ones show as "#n")."""
    atomsSelected = Signal(list)
    pointSelected = Signal(object)

    def __init__(self, cps, labels=None, parent=None):
        super().__init__(parent)
        lab = lambda i: (labels or {}).get(i, f"#{i + 1}")
        rows = []
        for c in cps:
            atoms = c.get("atoms") or ([c["near"]] if c.get("near") is not None else [])
            text = "-".join(lab(a) for a in c.get("atoms") or []) or (f"near {lab(c['near'])}" if atoms else "")
            rows.append({**c, "_dot": CP_COLOURS.get(c["kind"], "#888888"), "kind_t": _CP_NAMES.get(c["kind"], c["kind"]),
                         "atoms_t": text, "_atoms": atoms,
                         "d_a": c["d_near"] / ANGSTROM if c.get("d_near") is not None else None})
        cols = [("kind_t", "Kind", "", "", "Nuclear: on an atom. Bond: on the path between two bonded atoms. "
                                           "Ring: inside a ring. Cage: inside a cage of rings."),
                ("atoms_t", "Atoms", "", "", "The atoms the point belongs to, or the nearest one."),
                ("rho", "Density ρ", ".4g", "e/bohr³", "Electron density at the point; larger at stronger bonds."),
                ("laplacian", "Laplacian ∇²ρ", ".4g", "e/bohr⁵",
                 "Negative: density concentrated (shared, covalent); positive: depleted (closed-shell, ionic).")]
        if any(r["d_a"] is not None for r in rows):
            cols.append(("d_a", "Distance to nearest atom", ".3f", "Å"))
        self.table = DataTable(rows, cols)
        self.table.rowsSelected.connect(self._picked)
        n, b, r, c, s = poincare_hopf(cps)
        ok = "satisfied: the set looks complete" if s == 1 else "not 1, so points are missing (or this is a crystal)"
        self.summary = QLabel(f"{n} nuclear, {b} bond, {r} ring, {c} cage. Poincaré-Hopf for a molecule: "
                              f"n - b + r - c = {n} - {b} + {r} - {c} = {s}, {ok}.", wordWrap=True)
        self.kind = QComboBox()
        self.kind.addItems(["All kinds", "nuclear", "bond", "ring", "cage"])
        self.kind.currentTextChanged.connect(
            lambda k: self.table.set_keep(None if k == "All kinds" else lambda row: row["kind"] == k))
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(QLabel("Show"))
        top.addWidget(self.kind)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)

    def _picked(self, rows):
        if rows:
            self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]}))
            if rows[-1].get("xyz"):
                self.pointSelected.emit(list(rows[-1]["xyz"]))


_STOPS = np.array([[0.0, 30, 60, 200], [0.2, 0, 140, 255], [0.45, 0, 200, 110], [0.7, 240, 220, 0], [1.0, 220, 20, 20]])


def colour_map(t):
    """CrystalExplorer-like blue-green-red for t in 0..1, as (..., 3) uint8."""
    t = np.asarray(t, float)
    return np.stack([np.interp(t, _STOPS[:, 0], _STOPS[:, i]) for i in (1, 2, 3)], -1).astype(np.uint8)


def fingerprint_histogram(di, de, lo=0.4, hi=3.0, step=0.01):
    """Counts on a square d_i x d_e grid of step Å; the window grows (in 0.2 Å steps) to hold every point.
    Pairs that are not finite numbers are left out."""
    ok = np.isfinite(di) & np.isfinite(de)
    di, de = di[ok], de[ok]
    if len(di):
        lo = min(lo, math.floor(min(di.min(), de.min()) / 0.2) * 0.2)
        hi = max(hi, math.ceil(max(di.max(), de.max()) / 0.2) * 0.2)
    n = round((hi - lo) / step)
    h, _, _ = np.histogram2d(di, de, bins=n, range=[[lo, hi], [lo, hi]])
    return h, lo, hi


class _Plot(QWidget):
    """Shared axis painting for the two plots."""
    def __init__(self):
        super().__init__(objectName="plot")
        self.setMouseTracking(True)
        self.mouse = None

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        self.update()

    def leaveEvent(self, e):
        self.mouse = None
        self.update()

    def save_image(self, path):
        return self.grab().save(str(path))

    def _axis(self, p, rect, lo, hi, step, horizontal, title):
        fm = p.fontMetrics()
        pal = self.palette()
        v = math.ceil(lo / step - 1e-9) * step
        while v <= hi + 1e-9:
            f = (v - lo) / (hi - lo)
            p.setPen(QPen(pal.color(QPalette.Mid), 1, Qt.DotLine))
            if horizontal:
                x = rect.left() + f * rect.width()
                p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                p.setPen(pal.color(QPalette.Text))
                p.drawLine(QPointF(x, rect.bottom()), QPointF(x, rect.bottom() + 4))
                s = f"{v:.1f}"
                p.drawText(QPointF(x - fm.horizontalAdvance(s) / 2, rect.bottom() + 6 + fm.ascent()), s)
            else:
                y = rect.bottom() - f * rect.height()
                p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
                p.setPen(pal.color(QPalette.Text))
                p.drawLine(QPointF(rect.left() - 4, y), QPointF(rect.left(), y))
                s = f"{v:.1f}"
                p.drawText(QPointF(rect.left() - 7 - fm.horizontalAdvance(s), y + fm.ascent() / 2 - 1), s)
            v += step
        p.setPen(pal.color(QPalette.Text))
        if horizontal:
            p.drawText(QRectF(rect.left(), rect.bottom() + 8 + fm.height(), rect.width(), fm.height() + 4),
                       Qt.AlignCenter, title)
        else:
            p.save()
            p.translate(rect.left() - 14 - fm.horizontalAdvance("0.0") - fm.height(), rect.center().y())
            p.rotate(-90)
            p.drawText(QRectF(-rect.height() / 2, 0, rect.height(), fm.height() + 2), Qt.AlignCenter, title)
            p.restore()


class FingerprintPlot(_Plot):
    """d_e against d_i, coloured by how many surface faces fall in each 0.01 Å bin, equal aspect."""
    def __init__(self, di, de):
        super().__init__()
        self.di, self.de = np.asarray(di, float), np.asarray(de, float)
        self.hist, self.lo, self.hi = fingerprint_histogram(self.di, self.de)
        self.image = self._image()
        self.setMinimumSize(420, 360)

    def _image(self):
        h = self.hist.T[::-1]  # rows: d_e from the top, columns: d_i
        rgba = np.zeros(h.shape + (4,), np.uint8)
        filled = h > 0
        rgba[filled, :3] = colour_map((h[filled] - 1) / max(h.max() - 1, 1))  # one face is the bottom of the scale
        rgba[filled, 3] = 255
        img = QImage(rgba.data, h.shape[1], h.shape[0], 4 * h.shape[1], QImage.Format_RGBA8888)
        return img.copy()

    def plot_rect(self):
        fm = self.fontMetrics()
        left, bottom, right = 20 + 2 * fm.height() + fm.horizontalAdvance("0.0"), 16 + 2 * fm.height(), 90
        side = max(50, min(self.width() - left - right, self.height() - bottom - 10))
        return QRectF(left, 10, side, side)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        r = self.plot_rect()
        p.fillRect(r, pal.color(QPalette.Base))
        step = 0.2 if r.width() >= 360 else 0.4
        self._axis(p, r, self.lo, self.hi, step, True, "d_i / Å")
        self._axis(p, r, self.lo, self.hi, step, False, "d_e / Å")
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawImage(r, self.image)
        p.setPen(pal.color(QPalette.Text))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        # colour legend
        fm = p.fontMetrics()
        bar = QRectF(r.right() + 24, r.top() + fm.height() + 6, 14, r.height() * 0.6)
        g = QLinearGradient(bar.bottomLeft(), bar.topLeft())
        for t in np.linspace(0, 1, 9):
            g.setColorAt(t, QColor(*colour_map(t).tolist()))
        p.fillRect(bar, g)
        p.drawRect(bar)
        top = int(self.hist.max()) if self.hist.size else 0
        p.drawText(QPointF(bar.right() + 4, bar.top() + fm.ascent() / 2), str(top))
        p.drawText(QPointF(bar.right() + 4, bar.bottom() + fm.ascent() / 2), "1")
        p.drawText(QPointF(bar.left(), r.top() + fm.ascent()), "faces")
        p.drawText(QPointF(bar.left(), bar.bottom() + fm.height() + 6), f"{len(self.di)} in all")
        if self.mouse is not None and r.contains(self.mouse):
            x, y = self.mouse.x(), self.mouse.y()
            p.setPen(QPen(pal.color(QPalette.Text), 1, Qt.DashLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            di = self.lo + (x - r.left()) / r.width() * (self.hi - self.lo)
            de = self.lo + (r.bottom() - y) / r.height() * (self.hi - self.lo)
            i = min(int((di - self.lo) / 0.01), self.hist.shape[0] - 1)
            j = min(int((de - self.lo) / 0.01), self.hist.shape[1] - 1)
            s = f" d_i {di:.2f} Å   d_e {de:.2f} Å   faces: {int(self.hist[i, j])} "
            box = QRectF(r.left() + 4, r.top() + 4, fm.horizontalAdvance(s) + 4, fm.height() + 4)
            p.fillRect(box, pal.color(QPalette.ToolTipBase))
            p.setPen(pal.color(QPalette.ToolTipText))
            p.drawText(box, Qt.AlignCenter, s)
        p.end()


_COLUMN_NAMES = {"d_i": "d_i / Å", "d_e": "d_e / Å", "d_norm": "d_norm (normalised contact distance)",
                 "shape_index": "Shape index", "curvedness": "Curvedness", "esp": "ESP / Eh e⁻¹",
                 "signed_rho": "sign(λ2)ρ / e bohr⁻³"}


class HistogramPlot(_Plot):
    def __init__(self, values=(), title=""):
        super().__init__()
        self.set_values(values, title)
        self.setMinimumSize(360, 220)

    def set_values(self, values, title, bins=40):
        values = np.asarray(values, float)
        self.title, (self.counts, self.edges) = title, np.histogram(values[np.isfinite(values)], bins=bins)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        pal = self.palette()
        fm = p.fontMetrics()
        r = QRectF(20 + fm.height() + fm.horizontalAdvance("00000"), 10, 0, 0)
        r.setRight(self.width() - 16)
        r.setBottom(self.height() - 16 - 2 * fm.height())
        p.fillRect(r, pal.color(QPalette.Base))
        lo, hi = float(self.edges[0]), float(self.edges[-1])
        top = max(int(self.counts.max()), 1) if self.counts.size else 1
        c = QColor(pal.color(QPalette.Highlight))
        w = r.width() / max(len(self.counts), 1)
        for k, n in enumerate(self.counts):
            h = n / top * r.height()
            p.fillRect(QRectF(r.left() + k * w + 0.5, r.bottom() - h, max(w - 1, 1), h), c)
        p.setPen(pal.color(QPalette.Text))
        p.drawRect(r)
        digits = max(0, 2 - math.floor(math.log10(hi - lo))) if hi > lo else 2
        for v, x in ((lo, r.left()), ((lo + hi) / 2, r.center().x()), (hi, r.right())):
            s = f"{v:.{digits}f}"
            p.drawText(QPointF(min(max(x - fm.horizontalAdvance(s) / 2, 0), self.width() - fm.horizontalAdvance(s)),
                               r.bottom() + 4 + fm.ascent()), s)
        for v in (0, top):
            s = str(v)
            p.drawText(QPointF(r.left() - 6 - fm.horizontalAdvance(s), r.bottom() - v / top * r.height() + fm.ascent() / 2), s)
        p.drawText(QRectF(r.left(), r.bottom() + 4 + fm.height(), r.width(), fm.height() + 4), Qt.AlignCenter, self.title)
        p.save()
        p.translate(6, r.center().y())
        p.rotate(-90)
        p.drawText(QRectF(-r.height() / 2, 0, r.height(), fm.height() + 2), Qt.AlignCenter, "faces")
        p.restore()
        if self.mouse is not None and r.contains(self.mouse) and len(self.counts):
            k = min(int((self.mouse.x() - r.left()) / w), len(self.counts) - 1)
            s = f" {self.edges[k]:.3g} to {self.edges[k + 1]:.3g}: {self.counts[k]} faces "
            box = QRectF(r.left() + 4, r.top() + 4, fm.horizontalAdvance(s) + 4, fm.height() + 4)
            p.fillRect(box, pal.color(QPalette.ToolTipBase))
            p.setPen(pal.color(QPalette.ToolTipText))
            p.drawText(box, Qt.AlignCenter, s)
        p.end()


class HistogramView(QWidget):
    """Distribution of one per-face column at a time, chosen from a list."""
    def __init__(self, values: dict, parent=None):
        super().__init__(parent)
        self.values = values
        self.pick = QComboBox()
        for k in values:
            self.pick.addItem(_COLUMN_NAMES.get(k, k), k)
        self.plot = HistogramPlot()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        row = QHBoxLayout()
        row.addWidget(QLabel("Column"))
        row.addWidget(self.pick, 1)
        lay.addLayout(row)
        lay.addWidget(self.plot, 1)
        self.pick.currentIndexChanged.connect(self._show)
        self._show()

    def _show(self):
        k = self.pick.currentData()
        self.plot.set_values(self.values[k] if k else [], self.pick.currentText())


class FingerprintView(QTabWidget):
    """Hirshfeld-surface fingerprint plot, plus distributions of the other per-face columns."""
    def __init__(self, di, de, values=None, parent=None):
        super().__init__(parent)
        self.plot = FingerprintPlot(di, de)
        save = QPushButton("Save image…")
        save.clicked.connect(self._save)
        row = QHBoxLayout()
        row.addWidget(_note("Each point of the Hirshfeld surface plotted by its distance to the nearest nucleus "
                            "inside (d_i) and outside (d_e). Spikes at short distances are hydrogen bonds."), 1)
        row.addWidget(save, 0, Qt.AlignTop)
        w = _column(self.plot)
        w.layout().insertLayout(0, row)
        self.addTab(w, "Fingerprint")
        if values:
            self.histograms = HistogramView(values)
            self.addTab(self.histograms, "Distributions")

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save fingerprint plot", "fingerprint.png", "PNG (*.png)")
        if path:
            self.plot.save_image(path)


def _size(n):
    return next(f"{n / f:.1f} {u}" for f, u in ((2 ** 30, "GB"), (2 ** 20, "MB"), (2 ** 10, "kB"), (1, "bytes"))
                if n >= f or f == 1)


class TscView(QWidget):
    """What a .tsc / .tscb form-factor table holds."""
    def __init__(self, path, parent=None):
        super().__init__(parent)
        path = Path(path)
        s = tsc_summary(path)
        sc = s["scatterers"]
        named = [re.match(r"[A-Z][a-z]?", x) for x in sc]
        rows = [{"n": i + 1, "scatterer": x, "element": m[0] if m else ""} for i, (x, m) in enumerate(zip(sc, named))]
        counts = Counter(r["element"] for r in rows if r["element"])
        refl = "an unknown number of" if s["reflections"] is None else f"{s['reflections']:,}"
        head = QLabel(f"<b>{path.name}</b>" + (f" ({s['title']})" if s["title"] else "") + f", {_size(path.stat().st_size)}")
        sentence = QLabel(f"Form factors for {len(sc)} atoms and {refl} reflections. "
                          "Use this file in olex2.refine / as .tsc input.", wordWrap=True)
        what = ("Elements: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) if counts and all(named) else
                "Scatterers are stored as hashed ids, not names." if sc else "No scatterers listed.")
        self.table = DataTable(rows, [("n", "#", "d", ""), ("scatterer", "Scatterer", "", "", "Atom label or id as in the file."),
                                      ("element", "Element", "", "")])
        self.sentence = sentence
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        for x in (head, sentence, _note(what)):
            lay.addWidget(x)
        lay.addWidget(self.table, 1)


def _duration(seconds):
    m, s = divmod(round(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if h else f"{m} min {s} s" if m else f"{s} s"


class LogSummary(QFrame):
    """One-line banner over a finished run: why it failed, or how long it took and what it made."""
    showLogRequested = Signal()

    def __init__(self, log, ok, seconds=None, outputs=(), parent=None):
        super().__init__(parent, objectName="banner")
        self.setProperty("kind", "success" if ok else "error")
        if ok:
            made = [o["label"] for o in outputs if o.get("kind") != "log"]
            text = ("Finished" + (f" in {_duration(seconds)}" if seconds is not None else "") + ". " +
                    (f"Produced: {', '.join(dict.fromkeys(made))}." if made else "No new result files."))
        else:
            text = "The run failed: " + (error_summary(log) or "the log does not say why; its last lines may help.")
        self.text = QLabel(text, wordWrap=True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        link = QPushButton("Show full log", flat=True)
        link.setProperty("link", True)
        link.setCursor(Qt.PointingHandCursor)
        link.clicked.connect(self.showLogRequested)
        lay = QHBoxLayout(self)
        lay.addWidget(self.text, 1)
        lay.addWidget(link, 0, Qt.AlignTop)


class ResultTabs(QTabWidget):
    """Tabs of views that passes their selection signals on."""
    atomsSelected = Signal(list)
    pointSelected = Signal(object)
    colourAtomsRequested = Signal(object, str)

    def add(self, view, title):
        for name in ("atomsSelected", "pointSelected", "colourAtomsRequested"):
            if hasattr(view, name):
                getattr(view, name).connect(getattr(self, name))
        self.addTab(view, title)
        return view


def log_labels(log, basins=None):
    """0-based atom -> "C2" from the QTAIM basin labels (counted from 0) or the -topology table (counted from 1)."""
    if basins and basins.get("qtaim"):
        return {_atoms(r["label"], 0)[0]: _plus_one(r["label"]) for r in _nuclear(basins["qtaim"])}
    return {int(n) - 1: e + n for e, n in re.findall(r"attractor .*\s([A-Z][a-z]?)(\d+)\s+[\d.]+\s*$", log, re.M)}


def view_for(output: dict) -> QWidget | None:
    """The view for one classify_outputs entry, or None when there is nothing to show as a table or plot."""
    kind, path = output["kind"], Path(output["path"])
    if kind == "nbo":
        d = read_nbo(path)
        w = ResultTabs()
        if d["npa"]:
            w.add(ChargesView(d["npa"]), "Charges")
        w.add(NboView(d), "Orbitals")
        return w
    if kind == "fingerprint":
        return FingerprintView(*read_fingerprint(path), read_face_values(path))
    if kind == "tsc":
        return TscView(path)
    if kind == "log":
        log = read_log(path)
        cps, basins = parse_critical_points(log), parse_basins(log)
        if not cps and not basins["qtaim"] and not basins["eli"]:
            return None
        w, labels = ResultTabs(), log_labels(log, basins)
        if cps:
            w.add(CriticalPointsView(cps, labels), "Critical points")
        if basins["qtaim"] or basins["eli"]:
            w.add(BasinsView(basins), "Basins")
        return w
    return None
