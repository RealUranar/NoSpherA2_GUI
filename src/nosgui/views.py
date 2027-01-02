"""Result widgets: tables and plots of parsed NoSpherA2 output, linked to the 3D view only through signals.

Common signals: atomsSelected(list) 0-based atoms to highlight, pointSelected(object) xyz in bohr to centre on,
colourAtomsRequested(object, str[, bool]) per-atom values (None restores element colours), their title and whether the scale runs from 0."""
import csv
import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QItemSelectionModel, QMarginsF, QPoint, QPointF, QRectF, QSignalBlocker, QSizeF, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QImage, QKeySequence, QLinearGradient, QPageSize, QPainter, QPalette, QPdfWriter,
                           QPen, QPixmap, QShortcut)
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton, QSplitter, QStyledItemDelegate,
                               QTableView, QTabWidget, QVBoxLayout, QWidget)
from PySide6.QtWidgets import QPlainTextEdit, QSlider

from .crystal import read_crystal, scatterer_ids
from .cube import ANGSTROM
from .decimals import DecimalSpinBox
from .structure import BY_Z, ELEMENTS
from .results import (basins_for, bond_elements, classify, critical_points_for, error_summary, json_labels, parse_dipoles,
                      parse_eqc, parse_fields, parse_force_constants, parse_ibo, parse_igmh, parse_npa, parse_pair_energy, parse_pio, parse_rgbi, parse_rings, read_basins_json, read_bond_profile, read_face_values,
                      read_columns, read_fingerprint, read_fractal, read_fukui, read_interaction_energies, read_log, read_nbo, read_partition_log,
                      read_polarizabilities, read_salted_distance, read_topology_json, read_xyzq, tensor, tsc_summary)
from .results import CP_ENERGY, pair_energies_for, start_in
from .scene_style import THEME

BOHR3 = ANGSTROM ** 3  # bohr³ per Å³
DEBYE = 2.541746473  # D per e bohr
HARTREE = {"kJ/mol": 2625.4996394799, "kcal/mol": 627.5094740631, "Hartree": 1.0, "eV": 27.211386245988}  # per Eh
ENERGY_FMT = {"kJ/mol": ".2f", "kcal/mol": ".3f", "Hartree": ".6f", "eV": ".4f"}
CP_COLOURS = THEME["cp"]  # those of the 3D view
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


def _one_format(rows, key, fmt=".4g"):
    """One number format for a whole column: scientific for all rows when any value would print that way
    (nuclear Laplacians next to bond ones), so the column reads as one."""
    vals = [abs(v) for r in rows if (v := _value(r.get(key))) is not None and v]
    return ".3e" if any("e" in format(v, fmt) for v in vals) else fmt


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
            return row.get("_text", {}).get(key) or _fmt(row.get(key), fmt)  # _text: words in place of a missing number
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
            return not self.text  # the sum of all rows would stand under a few of them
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
        if isinstance(va, str) and isinstance(vb, str):  # H2 before H10
            va, vb = ([int(x) if i % 2 else x for i, x in enumerate(re.split(r"(\d+)", v))] for v in (va, vb))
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
        row = v.fontMetrics().height() + 10  # compact rows (the header style's padding would make them 30 px)
        v.verticalHeader().setMinimumSectionSize(row)
        v.verticalHeader().setDefaultSectionSize(row)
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

    def set_rows(self, rows):
        self.model.beginResetModel()
        self.model.rows = [dict(r) for r in rows]
        self.model.endResetModel()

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

    def select_like(self, old, key):
        """Selects the rows with the same `key` as the ones selected in `old`, the table this one replaces."""
        had = {r[key] for r in old.selected()} if isinstance(old, DataTable) else ()
        for i, r in enumerate(self.visible_rows()):
            if r.get(key) in had and not r.get("_total"):
                self.view.selectionModel().select(self.proxy.index(i, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)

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
        path, _ = QFileDialog.getSaveFileName(self, "Export table", start_in(self, "table.csv"), "CSV (*.csv)")
        if path:
            save_or_say(self, path, self.export_csv)


def save_or_say(parent, path, write):
    """write(path); a file that cannot be written is a plain message, not an error of the program."""
    try:
        return write(path)
    except OSError as e:
        QMessageBox.warning(parent, "Not saved", f"{Path(path).name} could not be written: {e.strerror or e}. Is it open in another "
                            "program, or read-only?")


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


class AtomValuesView(QWidget):
    """One row per atom (rows carry "atom", counted from 1, and "label"). colour: [(key, title)] per-atom values the 3D
    view can colour atoms by (several: a choice next to the tick box); vectors: (xyz in bohr, or None for the atoms of
    the shown structure in file order, (n, 3) vectors, title) behind a "Show dipole arrows" tick box."""
    atomsSelected = Signal(list)
    colourAtomsRequested = Signal(object, str, bool)  # (values, title, sequential: 0 to the largest, not around 0)
    vectorsRequested = Signal(object, object, str)  # (None, None, "") removes the arrows

    def __init__(self, rows, cols, note, colour=(), vectors=None, bars=(), totals=(), parent=None, colour_text="Colour atoms by charge",
                 sequential=False):
        super().__init__(parent)
        self.sequential = sequential
        self.table = DataTable(rows, cols, totals=totals)
        for k in bars:
            self.table.set_bars(k, signed=True)
        self.table.rowsSelected.connect(lambda rs: self.atomsSelected.emit([r["atom"] - 1 for r in rs]))
        ordered = sorted(rows, key=lambda r: r["atom"])
        self.colours = {title: [np.nan if r[key] is None else r[key] for r in ordered] for key, title in colour}
        self.colour = QCheckBox(colour_text, enabled=bool(rows))
        self.scheme = QComboBox()
        self.scheme.addItems(list(self.colours))
        self.colour.toggled.connect(self._colour)
        self.scheme.currentTextChanged.connect(lambda _: self.colour.isChecked() and self._colour(True))
        self.arrows = QCheckBox("Show dipole arrows")
        self.arrows.setToolTip("Draws each atom's dipole moment as an arrow in the 3D view, from its negative to its "
                               "positive end: the electrons are shifted the other way.")
        self.arrows.toggled.connect(lambda on: self.vectorsRequested.emit(*(vectors if on else (None, None, ""))))
        controls = QHBoxLayout()
        for w, shown in ((self.colour, colour), (self.scheme, len(colour) > 1), (self.arrows, vectors)):
            if shown:
                controls.addWidget(w)
        controls.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note(note))
        lay.addLayout(controls)
        lay.addWidget(self.table, 1)

    @property
    def values(self):
        return self.colours.get(self.scheme.currentText())

    def _colour(self, on):
        self.colourAtomsRequested.emit(self.values if on else None, self.scheme.currentText() if on else "", self.sequential)


def _core_note(rows, key):
    """A sentence when the charges add up to the core electrons of these atoms (a wavefunction of valence electrons only)."""
    from .checks import missing_cores
    total = sum(_value(r[key]) or 0 for r in rows)
    kind = missing_cores([r["label"] for r in rows], total)
    return (f" The charges add up to {total:+.0f} e, just the core electrons of these atoms: the wavefunction seems to hold valence "
            "electrons only, so every charge is too positive by its atom's core. In “Atomic charges”, set Core potentials (ECP) to "
            f"“{kind}” and run again.") if kind else ""


def _ecp_note(cores, where):
    """A sentence on the core electrons an ECP took out of the orbitals; cores: atom label -> their number (0: none)."""
    by = {}
    for label, n in cores.items():
        if n > 1:
            by.setdefault((re.match(r"[A-Z][a-z]?", label)[0], n), []).append(label)
    text = " and ".join(f"{n} core electrons of {'each ' * (len(ls) > 1)}{e}" for (e, n), ls in by.items())
    return f" The calculation used core potentials (ECPs): {text} are {where}." if text else ""


class ChargesView(AtomValuesView):
    """Natural population analysis: one row per atom."""
    def __init__(self, npa, parent=None):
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
        cores = {r["label"]: round(ELEMENTS[r["element"]][0] - r["charge"] - r["total"]) for r in rows
                 if r["element"] in ELEMENTS and None not in (_value(r.get("charge")), _value(r.get("total")))}
        super().__init__(rows, cols, "Natural population analysis (NPA): how the electrons are shared out between the "
                         "atoms. Blue bars: positive atoms, red bars: negative atoms." + _core_note(rows, "charge")
                         + _ecp_note(cores, "not counted in the Core and Total columns"),
                         colour=[("charge", "NPA charge / e")], bars=["charge"], totals=[c[0] for c in cols[1:]],
                         parent=parent)


def _charge_cols(schemes, fmt=".4f"):
    return [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            *((s, f"{s} charge", fmt, "e", f"Nuclear charge minus the electrons the {s} partition gives the atom; "
               "negative means the atom gained electrons.") for s in schemes)]


_DIPOLE_SIGN = "It points from the negative to the positive end, away from where the electrons are shifted."


def xyzq_view(d):
    """Charges, dipoles and quadrupoles of one partition (-partition's .xyzq)."""
    s = d["scheme"]
    rows = [{"label": a["label"], "atom": a["atom"], s: a["charge"], "mu": float(np.linalg.norm(a["dipole"])),
             **dict(zip(("mux", "muy", "muz"), a["dipole"])), **dict(zip(("qxx", "qyy", "qzz", "qxy", "qxz", "qyz"),
                                                                       a["quadrupole"]))} for a in d["atoms"]]
    mu = "Atomic dipole: how far the atom's own electrons sit off-centre."
    q = ("Traceless quadrupole {}. The electrons count as negative: a negative xx, yy or zz means they are stretched along that "
         "axis, a positive one that they are squeezed.")
    cols = [*_charge_cols([s]), ("mu", "Dipole |μ|", ".4f", "e bohr", mu),
            *((f"mu{x}", f"μ{x}", ".4f", "e bohr", f"{x} component of the atomic dipole. {_DIPOLE_SIGN}") for x in "xyz"),
            *((f"q{k}", f"Q{k}", ".4f", "e bohr²", q.format(k)) for k in ("xx", "yy", "zz", "xy", "xz", "yz"))]
    from .checks import element
    xyz = np.array([a["xyz"] for a in d["atoms"]]) * ANGSTROM
    # from the centre of nuclear charge: the file's own dipole is from the origin, which an ion's depends on (and a
    # neutral molecule's too, as far as the integrated charges miss zero)
    z, q_at = np.array([ELEMENTS.get(element(a["label"]), (0,))[0] for a in d["atoms"]], float), np.array([a["charge"] for a in d["atoms"]])
    total = ""
    if z.sum():
        dipole = q_at @ (xyz - z @ xyz / z.sum()) + np.sum([a["dipole"] for a in d["atoms"]], 0)
        total = f" The whole molecule's dipole is {np.linalg.norm(dipole) * DEBYE:.3f} D" + (
            ", measured from its centre of nuclear charge (the dipole of an ion depends on that point)." if abs(q_at.sum()) > 0.5 else ".")
    return AtomValuesView(rows, cols, f"{s} partition: the charge, dipole and quadrupole of every atom.{total}{_core_note(rows, s)}",
                          colour=[(s, f"{s} charge / e")], bars=[s], totals=[s],
                          vectors=(xyz, np.array([a["dipole"] for a in d["atoms"]]), f"{s} atomic dipoles / e bohr"))


def partition_view(d):
    """Charges of several partitions side by side (-fba's .partition_log)."""
    s = d["schemes"]
    counted = ", ".join(f"{k} {v:.4f}" for k, v in d["electrons"].items())
    return AtomValuesView(d["atoms"], _charge_cols(s, ".3f"), "The same atoms' charges from different ways of dividing the "
                          "electron density between atoms; they differ, so compare charges of one scheme only."
                          + (f" Electrons counted: {counted}." if counted else "") + _core_note(d["atoms"], s[0]),
                          colour=[(k, f"{k} charge / e") for k in s], bars=s, totals=s)


def salted_distance_view(rows):
    """-SALTED_distance: per atom how far its surroundings lie outside what the model was trained on."""
    cols = [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            ("nov0", "Novelty", ".3f", "", "0: the model has seen surroundings like this atom's; towards 1: it has not, "
             "and its predicted density there is a guess."),
            ("cosine", "Similarity", ".3f", "", "How close the atom's surroundings come to the nearest ones the model was "
             "trained on (1 = the same)."),
            ("status", "Status", "", "", "ok, or why the model cannot describe this atom."),
            ("model", "Model", "", "", "The model file used for this atom.")]
    unknown = [r for r in rows if r["nov0"] is None]  # an element the model does not know: NoSpherA2 writes null
    for r in unknown:
        r["_text"] = {k: "not covered by the model" if k == "nov0" else "" for k in ("nov0", "cosine")}
    known = [r for r in rows if r["nov0"] is not None]
    worst = max(known, key=lambda r: r["nov0"], default=None)
    w = AtomValuesView(rows, cols, "How far each atom lies outside what the SALTED model was trained on. Atoms close to "
                       + (f"0 are safe; the furthest out is {worst['label']} ({worst['nov0']:.3f}). " if worst else "0 are safe. ")
                       + "Atoms well above the rest are where the predicted density is least reliable."
                       + (f" No model covers {', '.join(r['label'] for r in unknown)}: no value, grey in the 3D view." if unknown else ""),
                       colour=[("nov0", "Novelty")], bars=["nov0"], colour_text="Colour atoms by novelty", sequential=True)
    QTimer.singleShot(0, w, lambda: w.colour.setChecked(True))  # the colours are the point; after the host connected
    return w


def dipoles_view(rows):
    """Hirshfeld atomic dipoles of -dipole_moments (log only; no positions there, so the arrows go on the shown atoms)."""
    rows = [{"label": f"{r['element']}{r['atom']}", "atom": r["atom"], **dict(zip(("mux", "muy", "muz"), r["dipole"])),
             "mu": float(np.linalg.norm(r["dipole"]))} for r in rows]
    for r in rows:
        r["debye"] = r["mu"] * DEBYE
    cols = [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            ("mu", "Dipole |μ|", ".4f", "e bohr", "Size of the atom's dipole: how far its electrons sit off-centre."),
            ("debye", "|μ|", ".3f", "D", "The same in Debye."),
            *((f"mu{x}", f"μ{x}", ".4f", "e bohr", f"{x} component. {_DIPOLE_SIGN}") for x in "xyz")]
    return AtomValuesView(rows, cols, f"Dipole moment of each Hirshfeld atom. {_DIPOLE_SIGN}",
                          vectors=(None, np.array([[r["mux"], r["muy"], r["muz"]] for r in rows]),
                                   "Hirshfeld atomic dipoles / e bohr"))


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
        self.addTab(self._e2(nbo.get("e2", []), nbo.get("nbos", []), spin if open_shell else [], nbo.get("density_transfer")),
                    "Donor-acceptor")
        self.addTab(self._nrt(nbo.get("nrt", {}), lab), "Resonance")

    def _orbitals(self, nbos, lab, spin):
        if not nbos:
            return _column(_note("This file has no natural bond orbitals."))
        fock = any(n.get("energy") for n in nbos)  # without a Fock matrix NoSpherA2 writes 0 for every energy
        rows = [{**n, "kind": _TYPES.get(n["type"], n["type"]), "atoms": "-".join(lab(a) for a in n.get("centers", [])),
                 "composition": _composition(n), **({} if fock else {"energy": None, "_text": {"energy": "–"}})} for n in nbos]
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
                             "Rydberg orbitals are hidden; they hold almost no electrons."
                             + ("" if fock else " The wavefunction has no Fock matrix, so there are no orbital energies.")), ry, t)

    def _e2(self, e2, nbos, spin, transfer=None):
        if not e2 and (transfer or {}).get("e2_refused"):  # natural orbitals: E(2) refused, the reason given
            return _column(_note("A correlated density (natural orbitals) has no single Fock matrix, so there is no E(2) "
                                 "list. " + ("The donations and their energies from the reference SCF, E2(D), are in the NBO "
                                             "report (<name>.nbo_log)." if transfer.get("fock") else
                                             "The NBO report (<name>.nbo_log) lists how many electrons each donation moves; "
                                             "choose the SCF .gbw of the same calculation as “SCF of the same calculation” "
                                             "to get their energies, E2(D), too.")))
        if not e2 and nbos and not any(n.get("energy") for n in nbos):
            return _column(_note("The wavefunction has no Fock matrix, so there are no donor-acceptor energies E(2). A converted file "
                                 "can lack it: run the analysis on the file of the calculation itself, for example the .gbw."))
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
        weights = sorted(nrt.get("weights", []), key=lambda w: (w.get("spin") or "", -w["weight_percent"]))
        sets = {s: [w for w in weights if (w.get("spin") or "") == s] for s in dict.fromkeys(w.get("spin") or "" for w in weights)}
        rows = [{**w, "rank": i + 1, "changes": _tidy(w["changes"]) or "(reference structure)",
                 "_atoms": _atoms(w["changes"])} for ws in sets.values() for i, w in enumerate(ws)]  # ranked within its spin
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
        if spin:  # each spin has its own bond orders: the bond's is their sum
            sums = {}
            for r in bonds:
                t = sums.setdefault(r["pair"], {**r, "spin": "alpha + beta", "total": 0.0, "covalent": 0.0, "ionic": 0.0})
                t.update({k: t[k] + (r.get(k) or 0.0) for k in ("total", "covalent", "ionic")})
            bonds = [*sums.values(), *bonds]
        b = DataTable(bonds, [("pair", "Bond", "", ""), *spin,
                              ("total", "Bond order", ".3f", "", "Weighted average number of bonds between the two atoms."),
                              ("covalent", "Covalent part", ".3f", ""), ("ionic", "Ionic part", ".3f", "")],
                      filter_box=False)
        b.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({r[k] - 1 for r in rs for k in ("atom1", "atom2")})))
        self.weights, self.bond_orders = w, b
        split = QSplitter(Qt.Vertical)
        split.addWidget(_column(QLabel("Resonance structures, by weight"), w, margins=0))
        split.addWidget(_column(QLabel("Natural bond orders"), b, margins=0))
        lead = lambda ws: f"{len(ws)} resonance structure{'s' * (len(ws) != 1)}; the leading one carries {ws[0]['weight_percent']:.1f} %."
        return _column(_note("No structures." if not weights else lead(weights) if not spin else
                             "The alpha and the beta electrons have their own resonance structures; the weights of each set add up to 100 %. "
                             + " ".join(f"{s.capitalize()}: {lead(ws)}" for s, ws in sets.items())), split)


class IboView(QWidget):
    """The intrinsic bond orbitals of an -ibo run (results.parse_ibo); cubes: {IBO number: cube file} drawn in the run."""
    atomsSelected = Signal(list)
    outputRequested = Signal(object)  # a results.classify entry for the 3D view

    def __init__(self, ibo, cubes=None, parent=None):
        super().__init__(parent)
        self.cubes, self.chosen = cubes or {}, []
        rows = [{**o, "occupation": 2.0, "atoms": ", ".join(f"{a['label']} {a['share']:.2f}" for a in o["atoms"]),
                 "cube": "yes" if o["ibo"] in self.cubes else ""} for o in ibo["orbitals"]]
        self.table = t = DataTable(rows, [
            ("ibo", "IBO", "d", "", "Number of the orbital, as -ibo_cube and the cube files count them."),
            ("kind", "Type", "", "", "Core, lone pair (one atom), bond (two atoms hold at least 0.85 of it) or "
                                     "delocalised (spread over more atoms)."),
            ("occupation", "Occupation", ".0f", "e", "Every IBO holds two electrons: the occupied orbitals of a closed "
                                                     "shell, rotated."),
            ("energy", "Energy", ".5f", "Eh", "Orbital energy (diagonal of the Fock matrix)."),
            ("atoms", "Atoms and their shares", "", "", "Each atom with at least 0.01 of the orbital's charge (IAO "
                                                        "population), largest first; the shares add up to about 1."),
            *([("cube", "Picture", "", "", "A cube file of this orbital was written in this run.")] if self.cubes else [])])
        t.rowsSelected.connect(self._selected)
        self.show_cube = QPushButton("Show orbital in 3D", enabled=False)
        self.show_cube.setToolTip("Draws the selected orbitals' cube files in the 3D view.")
        self.show_cube.clicked.connect(lambda: [self.outputRequested.emit(classify(p)) for p in self.chosen])
        note = _note("Intrinsic bond orbitals: the occupied orbitals localised into cores, lone pairs and bonds. Select "
                     "rows to highlight their atoms." + ("" if self.cubes else " To draw orbitals, run the task again "
                                                         "with “Draw chosen orbitals in 3D”."))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(note)
        if self.cubes:
            lay.addWidget(self.show_cube, 0, Qt.AlignLeft)
        lay.addWidget(t, 1)

    def _selected(self, rows):
        self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]}))
        self.chosen = [self.cubes[r["ibo"]] for r in rows if r["ibo"] in self.cubes]
        self.show_cube.setEnabled(bool(self.chosen))


class _CubeTable(QWidget):
    """A table whose rows can have cube files ("_cubes": paths), drawn in the 3D view by a button; rows also carry "_atoms"."""
    atomsSelected = Signal(list)
    outputRequested = Signal(object)  # a results.classify entry for the 3D view

    def __init__(self, rows, cols, note, button, tip, sort=None, parent=None):
        super().__init__(parent)
        self.chosen, drawn = [], any(r.get("_cubes") for r in rows)
        cols = [*cols, *([("cube", "Picture", "", "", "A cube file of this row was written in this run.")] if drawn else [])]
        self.table = DataTable([{**r, "cube": "yes" if r.get("_cubes") else ""} for r in rows], cols, sort=sort)
        self.table.rowsSelected.connect(self._selected)
        self.show_cube = QPushButton(button, enabled=False, toolTip=tip)
        self.show_cube.clicked.connect(lambda: [self.outputRequested.emit(classify(p)) for p in self.chosen])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note(note))
        if drawn:
            lay.addWidget(self.show_cube, 0, Qt.AlignLeft)
        lay.addWidget(self.table, 1)

    def _selected(self, rows):
        self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]}))
        self.chosen = [p for r in rows for p in r.get("_cubes", ())]
        self.show_cube.setEnabled(bool(self.chosen))


class PioView(_CubeTable):
    """Principal interacting orbitals between two fragments (results.parse_pio); folder: where the run wrote its cubes."""
    def __init__(self, d, folder=None, parent=None):
        def cubes(p):
            end = re.compile(rf"_PIO_{p['nr']}_{p['spin'] and p['spin'] + '_'}[AB]\.cubeb?$")
            return [f for n in d["cubes"] if folder and end.search(n) and (f := Path(folder, n)).is_file()]
        rows = [{**p, "_cubes": cubes(p)} for p in d["pairs"]]
        frag = lambda x: ", ".join(d["fragments"][x]) if len(d["fragments"][x]) < 9 else f"{', '.join(d['fragments'][x][:8])}, … ({len(d['fragments'][x])} atoms)"
        cols = [("nr", "Pair", "d", "", "Number of the pair, strongest first, as the cube files count them."),
                *([("spin", "Spin", "", "", "Each spin has its own pairs; a full bond is 0.5 in both.")] if any(p["spin"] for p in rows) else []),
                ("index", "Bond index", ".4f", "", "What this pair adds to the bond index between the fragments: 1 is a full two-electron bond "
                                                   "(0.5 per spin in an open shell)."),
                ("percent", "Share", ".1f", "%", "Its part of the whole bond index."),
                ("na", "Electrons in A", ".3f", "e", "Electrons in fragment A's orbital of the pair. About as many as in B's: a covalent bond; "
                                                     "nearly all in one: that fragment donates."),
                ("nb", "Electrons in B", ".3f", "e", "Electrons in fragment B's orbital of the pair."),
                ("a", "Orbital of A", "", "", "The atoms and shells it is made of, shares of 5 % and more."),
                ("b", "Orbital of B", "", "", "The atoms and shells it is made of, shares of 5 % and more.")]
        super().__init__(rows, cols, f"Bond index <b>{d['total']:.3f}</b> between A ({frag('A')}; charge {d['charge'].get('A', 0.0):+.2f} e) and B "
                         f"({frag('B')}), split into pairs of one orbital on each side.", "Show pair in 3D",
                         "Draws the cube files of the selected pairs in the 3D view: the orbital of A and the one of B.", parent=parent)
        self.table.set_bars("percent", False)


class IgmhView(QWidget):
    """Contacts between two fragments from their density gradients (results.parse_igmh): pairs of atoms, and the atoms' shares."""
    atomsSelected = Signal(list)
    colourAtomsRequested = Signal(object, str, bool)
    outputRequested = Signal(object)

    def __init__(self, d, folder=None, parent=None):
        super().__init__(parent)
        self.cube = next((p for n in d["cubes"] if folder and n.endswith("_IGMH_inter.cube") and (p := Path(folder, n)).is_file()), None)
        self.show_cube = QPushButton("Show contact surface in 3D", visible=self.cube is not None)
        self.show_cube.setToolTip("δg between the fragments, coloured by the signed density: blue attractive, green weak, red repulsive.")
        self.show_cube.clicked.connect(lambda: self.outputRequested.emit(classify(self.cube)))
        self.pairs = DataTable([{**p, "_atoms": p["atoms"]} for p in d["pairs"]], [
            ("pair", "Pair", "", "", "One atom of each fragment, numbered as in the 3D view."),
            ("d", "Distance", ".3f", "Å"),
            ("dg", "δG", ".4f", "a.u.", "Integral of the pair's δg, how much the gradients of the two atoms' densities cancel: the more, the "
                                        "stronger the two interact."),
            ("percent", "Share", ".1f", "%", "Its part of the sum over all pairs."),
            ("ibsiw", "IBSIW", ".3f", "", "100 δG / d²: short bonds and long contacts on one scale. A hydrogen bond is near 1, a single bond "
                                          "above 10.")])
        self.pairs.set_bars("percent", False)
        self.pairs.rowsSelected.connect(lambda rows: self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]})))
        share = {a["atom"]: a["percent"] for a in d["atoms"]}
        n = max((_atoms(x)[0] + 1 for f in d["fragments"].values() for x in f), default=0)
        self.atoms = DataTable(d["atoms"], [
            ("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            ("dg", "δG", ".4f", "a.u.", "Sum over the atom's pairs with the other fragment."),
            ("percent", "Share", ".1f", "%", "Its part of its own fragment's contact; each fragment adds up to 100 %.")])
        self.atoms.rowsSelected.connect(lambda rows: self.atomsSelected.emit([r["atom"] - 1 for r in rows]))
        self.values = [share.get(i + 1, 0.0) for i in range(n)]
        self.colour = QCheckBox("Colour atoms by their share of the contact")
        self.colour.toggled.connect(lambda on: self.colourAtomsRequested.emit(self.values if on else None, "Share of δG / %" if on else "", True))
        tabs = QTabWidget()
        tabs.addTab(self.pairs, "Pairs of atoms")
        tabs.addTab(_column(self.colour, self.atoms, margins=0), "Atoms")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note(f"Where the two fragments touch: δg integrates to <b>{d['inter']:.4f} a.u.</b> between them. The pairs add up to "
                            f"{d['total']:.4f}, more, because gradients inside a fragment cancel too."))
        lay.addWidget(self.show_cube, 0, Qt.AlignLeft)
        lay.addWidget(tabs, 1)


class RingsView(QWidget):
    """Aromaticity indices of every ring (results.parse_rings)."""
    atomsSelected = Signal(list)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        rows = [{**r, "_atoms": r["atoms"], "hint": "HOMA and PDI disagree" if r["homa"] > 0.8 and r["pdi"] < 0.04 else ""} for r in d["rings"]]
        cols = [("ring", "Ring", "", "", "Its atoms in order, numbered as in the 3D view."),
                ("n", "Size", "d", "", "Number of atoms in the ring."),
                ("pdi", "PDI", ".4f", "", "Para-delocalisation index: electrons shared across a six-membered ring. 0.105 in benzene, 0.010 in "
                                          "cyclohexane. Other sizes have none."),
                ("flu", "FLU", ".4f", "", "Fluctuation of the sharing along the ring: 0 in benzene, the larger the less aromatic (0.10 in "
                                          "cyclobutadiene). C-C, C-N and B-N bonds only; the reference for B-N is borazine itself."),
                ("homa", "HOMA", ".3f", "", "From the bond lengths alone: 1 in benzene, 0 for its Kekulé structure, negative when bonds alternate more."),
                ("icobi", f"ICOBI ({d['basis']})" if d["basis"] else "ICOBI", ".4f", "", "Bond index over all atoms of the ring at once: 0.050 in "
                 "benzene, 0.0002 in cyclohexane. It falls with the size of the ring.")]
        if any(r["hint"] for r in rows):
            cols.append(("hint", "Note", "", "", "Even bond lengths (HOMA) but few electrons shared across the ring (PDI): not aromatic by its "
                                                 "electrons, as borazine."))
        self.table = DataTable(rows, cols)
        self.table.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("How aromatic each ring is, by four indices. Compare rings of the same size, and trust none of them alone: HOMA sees only "
                            "bond lengths. An empty cell: the index does not exist for this ring, or ICOBI lacks the basis set (.wfn, .wfx)."))
        lay.addWidget(self.table, 1)


class FieldsView(QTabWidget):
    """Electrostatic potential, field and field gradient at the nuclei and the bond points (results.parse_fields)."""
    atomsSelected = Signal(list)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        rows = [{**r, "_atoms": r["atoms"]} for r in d["nuclei"]]
        cols = [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
                ("V", "Potential V", ".5f", "Eh/e", "Potential at the nucleus from everything but itself. Between atoms of one element, a less negative "
                                                    "value means fewer electrons around it."),
                ("E", "Field |E|", ".5f", "a.u.", "Field at the nucleus. At an optimised geometry it is near 0; well above 0.1 on a light atom points to "
                                                  "a wrong geometry or a poor basis set.")]
        cols += _present(rows, [
            ("Vzz", "Field gradient Vzz", ".5f", "a.u.", "Largest principal value of the field gradient. Empty for an atom with a core potential (ECP): "
                                                         "its core is missing."),
            ("eta", "Asymmetry η", ".3f", "", "(Vxx − Vyy) / Vzz: 0 when the surroundings are round about the main axis, at most 1."),
            ("cq", "C_Q", ".3f", "MHz", "Quadrupole coupling constant of the isotope named next to it, as NMR and NQR measure it."),
            ("splitting", "Mössbauer splitting", ".3f", "mm/s", "Quadrupole splitting of the 57Fe line."),
            ("isotope", "Isotope", "", "")])
        self.nuclei = DataTable(rows, cols)
        self.bonds = DataTable([{**r, "_atoms": r["atoms"]} for r in d["bonds"]], [
            ("label", "Bond", "", "", "The two atoms of the bond path."),
            ("V", "Potential V", ".5f", "Eh/e", "At the bond critical point, nuclei included."), ("E", "Field |E|", ".5f", "a.u.")])
        for t, title, note in ((self.nuclei, "At the nuclei", "Electrostatics at each nucleus, without its own charge. C_Q is what a quadrupole NMR or "
                                "NQR experiment measures; it depends on the basis set near the nucleus, so compare compounds at one method."),
                               (self.bonds, "At the bond critical points", "Potential and field where the density along each bond is lowest.")):
            t.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
            if t is self.nuclei or d["bonds"]:
                self.addTab(_column(_note(note), t), title)


def small_ring(bond, bonds, longest=4):
    """Size of the smallest ring (at most `longest` atoms) the bond is part of, from the list of bonds; 0 without one."""
    a, b = bond
    near, seen = {a}, {a}
    for n in range(2, longest + 1):
        near = {y for x in near for p in bonds if x in p and set(p) != {a, b} for y in p} - seen
        if b in near:
            return n
        seen |= near
    return 0


class ForceConstantsView(QWidget):
    """Relaxed force constants of the bonds of a frequency run (results.parse_force_constants)."""
    atomsSelected = Signal(list)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        bonds = [b["atoms"] for b in d["bonds"] if not b["contact"]]
        size = [0 if b["contact"] else small_ring(b["atoms"], bonds) for b in d["bonds"]]
        rows = [{**b, "_atoms": b["atoms"], "hint": "hydrogen bond" if b["contact"] else f"in a ring of {n}: too large for the bond alone" if n else ""}
                for b, n in zip(d["bonds"], size)]
        self.table = DataTable(rows, [
            ("bond", "Bond", "", "", "The two atoms, numbered as in the 3D view; ··· is a hydrogen bond."),
            ("d", "Distance", ".4f", "Å"),
            ("k", "Force constant", ".3f", "mdyn/Å", "How stiff the bond is with everything else free to follow: C-C about 4.5, C=C about 10, C≡C about 18, "
                                                     "a hydrogen bond about 0.2. 1 mdyn/Å = 100 N/m."),
            *([("hint", "Note", "", "", "In a ring of three or four atoms the other bonds hold the two atoms as well.")] if any(r["hint"] for r in rows) else [])])
        self.table.set_bars("k", False)
        self.table.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("Relaxed force constants: the stiffness of each bond while all other coordinates adapt."
                            + (f" <b>Warning:</b> {d['warning']}" if d["warning"] else "")))
        lay.addWidget(self.table, 1)


class PdaView(QWidget):
    """The electron arrangements of a -pda run (results.read_pda). The selected one is drawn in the 3D view."""
    atomsSelected = Signal(list)
    electronsRequested = Signal(object)  # an arrangement with "spot" (bohr); None removes the electrons

    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        arr = [{**a, "nr": k + 1, "percent": 100 * a["weight"], "pm": 100 * a["error"]} for k, a in enumerate(d["arrangements"])]
        self.table = DataTable(arr, [
            ("nr", "No.", "d", "", "Number of the arrangement, most frequent first."),
            ("percent", "Weight", ".1f", "%", "Share of the snapshots of all electrons that belong to this arrangement."),
            ("text", "Electrons", "", "", "A-B n:m has n electrons between the atoms nearer to A and m nearer to B; an atom alone, its electrons that are not "
                                          "between two atoms (lone pairs). Core electrons are left out."),
            ("pm", "±", ".1f", "%", "Statistical uncertainty of the weight (one standard deviation): more snapshots make it smaller."),
            ("height", "Below the highest", ".2f", "", "ln|Ψ|² of the highest maximum minus this one's: 0 is the single most likely arrangement, "
                                                       "2.3 is ten times less likely at its peak. A lower but wider maximum can still hold more snapshots.")])
        self.bonds = DataTable([{**b, "split": f"{b['first']} : {b['second']}", "percent": 100 * b["weight"],
                                 "kind": "even" if b["first"] == b["second"] else "none" if not b["first"] + b["second"] else "shifted"} for b in d["bonds"]], [
            ("bond", "Bond", "", "", "The two atoms."),
            ("split", "Electrons at each", "", "", "Electrons between the two atoms, nearer to the first : nearer to the second."),
            ("percent", "Weight", ".1f", "%", "How often the electrons of this bond are found like that, over all arrangements."),
            ("kind", "", "", "", "even: as many electrons at either atom (covalent); shifted: more at one of them (ionic).")])
        self.bonds.set_bars("percent", False)
        self.plot = p = Plot("Weight / %", "ln|Ψ|² below the highest maximum")
        p.line([a["percent"] for a in arr], [a["height"] for a in arr], join=False, tips=[f"{a['nr']}: {a['percent']:.1f} %, {a['text']}" for a in arr])
        p.clicked.connect(lambda _, i: self._show_nr(i + 1))
        self.show3d = QCheckBox("Show the electrons in 3D", checked=True)
        self.show3d.setToolTip("Red: a spin-up (α) electron, blue: spin-down (β), violet: one of each on the same spot. A line joins two electrons on "
                               "different spots whose spins are always opposite: a shared, covalent pair. Core electrons are not drawn.")
        self.show3d.toggled.connect(lambda *_: self._draw())
        self.table.rowsSelected.connect(lambda *_: self._draw())
        self.bonds.rowsSelected.connect(lambda rows: self.atomsSelected.emit(sorted({i for r in rows for i in r["atoms"]})))
        n = f"The {len(arr)} most frequent of {d['found']:,}" if d["found"] > len(arr) else f"{len(arr)}"
        text = f"{n} arrangements ({d['samples']:,} snapshots)."
        if arr and arr[0]["weight"] < 0.05:
            text += " <b>None stands out</b>, as usual for this many bonds: see the Bonds tab."
        if d["determinants"] == 1:
            text += " <b>One determinant</b> (HF or DFT): ionic arrangements weigh too much."
        if d["lost"] > 0.05 * max(d["samples"], 1):
            text += f" <b>{d['lost']:,} snapshots reached no maximum</b> and are not counted."
        self.tabs = QTabWidget()
        self.tabs.addTab(_column(self.table, margins=0), "Arrangements")
        self.tabs.addTab(_column(self.bonds, margins=0), "Bonds")
        self.tabs.addTab(_plot_panel(p, "Each dot is an arrangement: far right means frequent, low means high probability at its peak. Click one to see it in 3D.",
                                     "arrangements"), "Plot")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        note = _note(text)
        note.setToolTip("Select an arrangement to see it in 3D. With one determinant the places of the electrons are meaningful but not the ionic "
                        "weights: a CASCI or CASSCF of the bonding orbitals corrects them.")
        lay.addWidget(note)
        lay.addWidget(self.show3d, 0, Qt.AlignLeft)
        lay.addWidget(self.tabs, 1)

    def start(self):
        """The most frequent arrangement chosen, once the host listens."""
        if self.d["arrangements"]:
            self.table.select_row(0)

    def _show_nr(self, nr):
        self.table.set_filter("")
        self.table.filter.clear()
        self.table.select_row(next(i for i, r in enumerate(self.table.visible_rows()) if r["nr"] == nr))

    def _draw(self):
        rows = self.table.selected() if self.show3d.isChecked() else []
        self.electronsRequested.emit({**rows[0], "spot": self.d["d_sim"]} if rows else None)


def _present(rows, cols):
    """The columns at least one row has a value for: a table from the log has fewer than one from the JSON."""
    return [c for c in cols if any(_value(r.get(c[0])) is not None for r in rows)]


class _PairMatrix(QWidget):
    """Symmetric heat map of pair values (delocalisation indices) between named items; a click emits the pair's
    indices."""
    pairClicked = Signal(int, int)

    def __init__(self, names, pairs):
        super().__init__()
        self.names, self.m = names, np.full((len(names), len(names)), np.nan)
        for i, j, v in pairs:
            self.m[i, j] = self.m[j, i] = v
        self.setMinimumSize(220, 220)
        self.setToolTip("Electron pairs shared between two atoms: darker is more. Click a cell to show both atoms.")

    def _geometry(self):
        fm, n = self.fontMetrics(), max(len(self.names), 1)
        left = max((fm.horizontalAdvance(s) for s in self.names), default=0) + 8
        top = fm.height() + 6
        return left, top, max(4.0, min((self.width() - left - 4) / n, (self.height() - top - 4) / n))

    def mousePressEvent(self, e):
        left, top, s = self._geometry()
        i, j = int((e.position().y() - top) // s), int((e.position().x() - left) // s)
        if 0 <= i < len(self.names) and 0 <= j < len(self.names) and not np.isnan(self.m[i, j]):
            self.pairClicked.emit(i, j)

    def paintEvent(self, e):
        p = QPainter(self)
        c, fm = plot_colours(self), self.fontMetrics()
        left, top, s = self._geometry()
        top_max = np.nanmax(self.m) if np.isfinite(self.m).any() else 1.0
        for k, name in enumerate(self.names):
            p.setPen(c["text"])
            p.drawText(QRectF(0, top + k * s, left - 6, s), Qt.AlignRight | Qt.AlignVCenter, name)
            p.drawText(QRectF(left + k * s - 20, 0, s + 40, top), Qt.AlignCenter, name)
        for i in range(len(self.names)):
            for j in range(len(self.names)):
                r, v = QRectF(left + j * s, top + i * s, s, s), self.m[i, j]
                p.fillRect(r, c["surface"])
                if not np.isnan(v):
                    col = QColor(c["accent"])
                    col.setAlpha(int(30 + 225 * v / top_max))
                    p.fillRect(r, col)
                    if s >= fm.horizontalAdvance("0.00") + 6:
                        p.setPen(c["surface"] if v > 0.5 * top_max else c["text"])
                        p.drawText(r, Qt.AlignCenter, f"{v:.2f}")
                p.setPen(QPen(c["divider"], 1))
                p.drawRect(r)
        p.end()


_ELI_TYPES = {"lone_pair": "lone pair"}


class BasinsView(QTabWidget):
    """QTAIM atomic basins and ELI-D basins from an -eli_analysis / -qtaim log or <stem>.basins.json; from the JSON also
    the delocalisation pairs, each ELI-D basin's type, atoms and contributions, and the spin-resolved ELI-D basins.
    labels: 0-based atom -> label (from the QTAIM basins when not given)."""
    atomsSelected = Signal(list)
    pointSelected = Signal(object)
    colourAtomsRequested = Signal(object, str)

    def __init__(self, basins, labels=None, parent=None):
        super().__init__(parent)
        q = [{**r, "label1": _plus_one(r["label"]), "volume_a": r.get("volume", math.nan) / BOHR3} for r in
             basins.get("qtaim", [])]
        labels = labels or {_atoms(r["label"], 0)[0]: r["label1"] for r in _nuclear(q)}
        lab = lambda i: labels.get(i, f"#{i + 1}")
        eli_rows = lambda rows: [{**r, "label1": _plus_one(r["label"]), "volume_a": r.get("volume", math.nan) / BOHR3,
                                  "type_t": _ELI_TYPES.get(r.get("type"), r.get("type")),
                                  "atoms_t": ", ".join(lab(a) for a in r["atoms"]) if "atoms" in r else None} for r in rows]
        e = eli_rows(basins.get("eli", []))
        vol = ("volume_a", "Volume", ".3f", "Å³", "Space the basin fills (out to the density cut-off), converted from bohr³.")
        eli_cols = [("label1", "Basin", "", "", "ELI-D basin: a core shell, a bond or a lone pair."),
                    ("type_t", "Type", "", "", "Core shell, bond (between the atoms listed) or lone pair."),
                    ("atoms_t", "Atoms", "", "", "The atoms the basin belongs to."),
                    ("electrons", "Electrons", ".4f", "e", "Electrons in the basin; about 2 for a bond or a lone pair."),
                    vol, ("maximum", "ELI-D at attractor", ".3f", "", "Electron localisability at the basin's maximum.")]
        self.qtaim = self.eli = self.pairs = self.contributions = self.spin = None
        cores = {r["label1"]: round(r["electrons"] - r["li"] - r["di"]) for r in _nuclear(q)  # LI + DI: the electrons of the orbitals
                 if None not in (_value(r.get("li")), _value(r.get("di")))}
        if q:
            self.qtaim = DataTable(q, _present(q, [
                # short DI / LI headings and this order: all six columns fit the 670 px Results area at 1400 x 900
                ("label1", "Atom", "", "", "QTAIM atom: the region whose density flows to this nucleus."),
                ("charge", "Charge", ".4f", "e", "Nuclear charge minus the electrons in the basin."),
                ("di", "DI", ".4f", "e",
                 "Delocalisation index: half the electrons this atom shares with all others; about 1 per single bond."),
                ("electrons", "Electrons", ".4f", "e", "Electrons inside the atom's basin."),
                ("li", "LI", ".4f", "e", "Localisation index: electrons that stay within this atom (not shared)."),
                vol]),
                totals=["electrons", "charge"])
            self.qtaim.set_bars("charge", signed=True)
            self.qtaim.rowsSelected.connect(self._picked)
            self.colour = QCheckBox("Colour atoms by QTAIM charge")
            self.values = [r["charge"] for r in sorted(_nuclear(q), key=lambda r: _atoms(r["label"], 0)[0])]
            self.colour.toggled.connect(lambda on: self.colourAtomsRequested.emit(
                self.values if on else None, "QTAIM charge / e" if on else ""))
            row = QHBoxLayout()
            row.addWidget(_note("Bader's atoms in molecules: space split at the zero-flux surfaces of the density."
                                + _ecp_note(cores, "counted in Electrons, but not in DI and LI")), 1)
            row.addWidget(self.colour)
            w = _column(self.qtaim)
            w.layout().insertLayout(0, row)
            self.addTab(w, "QTAIM atoms")
        d = basins.get("delocalisation")
        if d and d["pairs"]:
            rows = [{**p, "a1": _plus_one(p["a"]), "b1": _plus_one(p["b"])} for p in d["pairs"]]
            self.pairs = DataTable(rows, [("a1", "Atom A", "", ""), ("b1", "Atom B", "", ""),
                                          ("di", "δ(A,B)", ".4f", "e", "Electron pairs atoms A and B share: about 1 for a "
                                           "single bond, less for a polar one; small but not zero between atoms further apart.")],
                                   sort=(2, Qt.DescendingOrder), filter_box=False)
            self.pairs.set_bars("di", signed=False)
            self.pairs.rowsSelected.connect(lambda rows: rows and self.atomsSelected.emit(
                sorted({a for r in rows for a in r["atoms"] if a is not None})))
            index = {r["label"]: k for k, r in enumerate(q)}
            self.matrix = _PairMatrix([r["label1"] for r in q], [(index[p["a"]], index[p["b"]], p["di"]) for p in d["pairs"]])
            self.matrix.pairClicked.connect(lambda i, j: self.pairs.select_row(next(
                k for k, r in enumerate(self.pairs.visible_rows()) if {r["a"], r["b"]} == {q[i]["label"], q[j]["label"]})))
            split = QSplitter(Qt.Horizontal)
            split.addWidget(self.pairs)
            split.addWidget(self.matrix)
            split.setSizes([300, 300])
            self.addTab(_column(_note(f"Delocalisation index δ(A,B): electron pairs two QTAIM atoms share (pairs of at least "
                                      f"{d['threshold']:g} e). Selecting a pair shows both atoms."), split), "Delocalisation")
        if e:
            self.eli = DataTable(e, _present(e, eli_cols), totals=["electrons"])
            self.eli.rowsSelected.connect(self._picked)
            left_out = sum(r["electrons"] for r in q) - sum(r["electrons"] for r in e) > sum(cores.values()) / 2
            w = _column(_note("Electron localisability (ELI-D) basins: where electron pairs sit. "
                              "Selecting a row centres the view on its attractor."
                              + (_ecp_note(cores, "not counted here") if left_out else "")), self.eli)
            if any("contributions" in r for r in e):
                titles = list(dict.fromkeys(k for r in e for c in r.get("contributions", []) for k in c if k != "from"))
                self.contribution_cols = [("from_t", "From", "", "", "An atom (QTAIM) or a localised orbital (IBO, NLMO).")] + [
                    (t, t, ".3f", "e", f"Electrons of the basin that belong to it in the {t} split.") for t in titles]
                self.contribution_least = basins.get("contribution_threshold", 0.0001)
                self.contributions = DataTable([], self.contribution_cols, filter_box=False)
                self.contributions_note = _note("Select a basin to see which atoms and orbitals its electrons come from.")
                self.eli.rowsSelected.connect(self._contributions)
                split = QSplitter(Qt.Vertical)
                split.addWidget(w)
                split.addWidget(_column(self.contributions_note, self.contributions, margins=0))
                split.setSizes([300, 150])
                w = _column(split)
            self.addTab(w, "ELI-D basins")
        spin = basins.get("eli_spin")
        if spin:
            self.spin_rows = {k: eli_rows(v) for k, v in spin.items()}
            cols = [eli_cols[0], eli_cols[3], ("n_alpha", "α electrons", ".4f", "e"), ("n_beta", "β electrons", ".4f", "e"),
                    ("spin", "Spin α − β", ".4f", "e", "Unpaired electrons in the basin."), *eli_cols[4:]]
            self.spin_pick = QComboBox()
            self.spin_pick.addItems(list(spin))
            self.spin_pick.setToolTip("alpha-alpha and beta-beta: where same-spin electron pairs sit; triplet: both together.")
            self.spin = DataTable(self.spin_rows[self.spin_pick.currentText()], cols)
            self.spin.rowsSelected.connect(self._picked)
            self.spin_pick.currentTextChanged.connect(lambda k: self.spin.set_rows(self.spin_rows[k]))
            w = _column(_note("ELI-D of each spin on its own, for an open-shell wavefunction."), self.spin)
            w.layout().insertLayout(1, _row("Spin", self.spin_pick))
            self.addTab(w, "ELI-D by spin")
        if not q and not e:
            self.addTab(_column(_note("No basin tables in this log.")), "Basins")

    def _contributions(self, rows):
        self.contributions.set_rows([{**x, "from_t": _plus_one(x["from"])} for x in rows[-1].get("contributions", [])]
                                    if rows else [])
        self.contributions_note.setText(f"Where the electrons of {rows[-1]['label1']} come from, per split (contributors of "
                                        f"at least {self.contribution_least:g} e)." if rows else "Select a basin to see where its electrons come from.")

    def _picked(self, rows):
        if not rows:
            return self.atomsSelected.emit([])  # the marks go
        self.atomsSelected.emit(sorted({a for r in rows for a in (r["atoms"] if "atoms" in r else _atoms(r["label"], 0))}))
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
            text = "–".join(lab(a) for a in c.get("atoms") or []) or (f"near {lab(c['near'])}" if atoms else "")
            path = c.get("bond_path")
            more = c.get("more") or {}
            energy = {k: more[k] for k in CP_ENERGY if isinstance(more.get(k), float)}
            if "H" not in energy and "G" in energy and "V" in energy:  # a file with G and V only
                energy["H"] = energy["G"] + energy["V"]
            rows.append({**c, **energy, "_dot": CP_COLOURS.get(c["kind"], "#888888"), "atoms_t": text, "_atoms": atoms,
                         "kind_t": "non-nuclear (3,-3)" if c.get("non_nuclear") else _CP_NAMES.get(c["kind"], c["kind"]),
                         "d_a": c["d_near"] / ANGSTROM if c.get("d_near") is not None else None,
                         "path_a": path["length"] / ANGSTROM if path else None,
                         **({"_text": {"path_a": f"{path['length'] / ANGSTROM:.3f}, not to the nucleus"}} if path and path.get("gaps") else {})})
        cols = [("kind_t", "Kind", "", "", "Nuclear: on an atom. Bond: on the path between two bonded atoms. "
                                           "Ring: inside a ring. Cage: inside a cage of rings."),
                ("atoms_t", "Atoms", "", "", "The two atoms a traced bond path links (C2–O1), the atom a nuclear point "
                                             "sits on, or else the nearest atom."),
                ("rho", "Density ρ", _one_format(rows, "rho"), "e/bohr³",
                 "Electron density at the point; larger at stronger bonds."),
                ("laplacian", "Laplacian ∇²ρ", _one_format(rows, "laplacian"), "e/bohr⁵",
                 "Negative: density concentrated (shared, covalent); positive: depleted (closed-shell, ionic).")]
        cols += _present(rows, [
            ("ellipticity", "Ellipticity", ".3f", "", "How far the density across the bond is from round: near 0 for a "
             "single or triple bond, larger for a double bond or a strained ring."),
            ("path_a", "Bond path", ".3f", "Å", "Length of the ridge of density from atom to atom; longer than the distance "
             "when the bond is bent. “not to the nucleus”: an atom at its end lacks its core electrons (a core potential, ECP), so "
             "the ridge stops beside the nucleus and the length is too short to compare."),
            ("d_a", "Distance to nearest atom", ".3f", "Å"),
            ("G", "Kinetic G", ".4f", "Eh/bohr³", "Kinetic energy density at the point: positive everywhere; larger "
             "where the electron density changes quickly."),
            ("V", "Potential V", ".4f", "Eh/bohr³", "Potential energy density: always negative; the more negative, the more "
             "the electrons are held at this point."),
            ("H", "Total H", ".4f", "Eh/bohr³", "H = G + V. Negative at a bond point: the potential energy wins, the bond has "
             "covalent character. Positive: a closed-shell contact (ionic, hydrogen bond, van der Waals)."),
            ("V_over_G", "|V|/G", ".3f", "", "Above 2: covalent (shared) bond. Between 1 and 2: in between, partly covalent. "
             "Below 1: closed-shell contact."),
            ("H_over_rho", "H/ρ", ".3f", "Eh/e", "Total energy density per electron (the bond degree): the more negative, the "
             "more covalent the bond."),
            ("E_espinosa_kJ_mol", "Bond energy estimate", ".1f", "kJ/mol", "Espinosa's estimate E = V/2 at a bond point. Meant "
             "for hydrogen bonds and other weak contacts, where it is about the energy of the contact; for covalent "
             "bonds it is far too large and only good for comparing like with like.")])
        self.table = DataTable(rows, cols)
        self.table.rowsSelected.connect(self._picked)
        n, b, r, c, s = poincare_hopf(cps)
        bare = sorted({a for x in cps if x["kind"] == "bond" and x.get("bond_path") for a in x["atoms"]}
                      - {a for x in cps if x["kind"] == "nuclear" for a in x["atoms"]})  # bonded, but without a nuclear point
        ok = ("satisfied: the set looks complete" if s == 1 else
              f"not 1. {', '.join(map(lab, bare))} {'has' if len(bare) == 1 else 'have'} no density maximum at the nucleus, as happens when a core "
              f"potential (ECP) replaces the core electrons; with {'it' if len(bare) == 1 else 'them'} counted the sum is 1 and the set looks complete"
              if bare and s + len(bare) == 1 else "not 1, so points are missing (or this is a crystal)")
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
        self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]}))
        if rows and rows[-1].get("xyz"):
            self.pointSelected.emit(list(rows[-1]["xyz"]))

    def select_point(self, xyz):
        """The row of the point at xyz (bohr) selected and scrolled to, quietly (a click in 3D chose it); False if no
        row is there."""
        rows = self.table.visible_rows()
        i = next((i for i, r in enumerate(rows) if r.get("xyz") and np.allclose(r["xyz"], xyz, atol=1e-6)), -1)
        self.blockSignals(True)  # the 3D view picked it already: no flight to it, no atom halo
        try:
            if i >= 0:
                self.table.select_row(i)
                self.table.view.scrollTo(self.table.proxy.index(i, 0))
            else:  # filtered out of the table (Show: bond, a ring point picked): no other row may claim the card
                self.table.view.clearSelection()
        finally:
            self.blockSignals(False)
        return i >= 0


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
        return save_figure(self, path)

    def contextMenuEvent(self, e):
        figure_menu(self, e)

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


def nice_ticks(lo, hi, n=6):
    """Round tick values (1, 2, 2.5 or 5 times a power of ten) inside lo..hi, and their step."""
    raw = (hi - lo) / n if hi > lo else 1.0
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw * (1 - 1e-9))
    return [k * step for k in range(math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9) + 1)], step


def tick_text(v, step):
    if step >= 1e5 or step < 1e-4:
        return f"{v:.3g}".replace("-", "−")
    d = max(0, -math.floor(math.log10(step)))
    d += abs(step * 10 ** d - round(step * 10 ** d)) > 1e-6  # 0.25 needs one more digit than 0.2
    s = f"{v:.{d}f}"
    return "0" if float(s) == 0 else s.replace("-", "−")


def plot_colours(widget):
    """Theme tokens while the theme is applied (its palette is the app's), else the widget's palette."""
    from . import theme
    t, pal = theme.tokens(), widget.palette()
    if QColor(t["bg"]) == pal.color(QPalette.Window):
        c = {k: QColor(t[k]) for k in ("text", "text_muted", "divider", "surface", "accent", "error", "success", "warning")}
    else:
        c = {"text": pal.color(QPalette.Text), "text_muted": pal.color(QPalette.PlaceholderText),
             "divider": pal.color(QPalette.Mid), "surface": pal.color(QPalette.Base), "accent": pal.color(QPalette.Highlight),
             "error": QColor(214, 39, 40), "success": QColor(44, 160, 44), "warning": QColor(214, 140, 0)}
    c["series"] = [c["accent"], c["warning"], c["success"], c["error"], QColor(142, 91, 208)]
    return c


SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


class Plot(_Plot):
    """Lines (optionally with dots), rectangles (bars), marked points and reference lines on axes with round ticks.
    Hovering shows the nearest point's values, clicking one sends clicked(line, index). Colours: an index into the
    series colours or a plot_colours key. logy: a logarithmic y axis. zoomable: the wheel zooms, dragging pans,
    a double-click shows everything again."""
    clicked = Signal(int, int)

    def __init__(self, xlabel="", ylabel="", parent=None, logy=False, zoomable=False):
        super().__init__()
        self.setParent(parent)
        self.xlabel, self.ylabel, self.logy, self.zoomable = xlabel, ylabel, logy, zoomable
        self.xlim = self.ylim = self.yticks = None  # yticks: [(value, text)] instead of numbers
        self.view, self.press = None, None  # view: zoomed (xlo, xhi, ylo, yhi), y on the axis' own scale
        self.clear()
        self.setMinimumSize(320, 220)

    def _ty(self, y):
        """y on the axis' scale: log10 on a log axis (nan for y <= 0)."""
        if not self.logy:
            return np.asarray(y, float)
        y = np.asarray(y, float)
        with np.errstate(all="ignore"):
            return np.where(y > 0, np.log10(np.where(y > 0, y, 1.0)), np.nan)

    def _yticks(self, ylo, yhi, n=6):
        if self.yticks:
            return self.yticks
        if self.logy and yhi - ylo >= 1:
            step = max(1, math.ceil((yhi - ylo) / n))
            return [(float(v), "10" + str(v).translate(SUPERSCRIPT)) for v in range(math.ceil(ylo), math.floor(yhi) + 1, step)]
        t, s = nice_ticks(ylo, yhi, n)
        return [(v, f"{10 ** v:.2g}") for v in t] if self.logy else [(v, tick_text(v, s)) for v in t]

    def _frame(self):
        """(axes rect, x -> px, y -> py) as drawn now."""
        r, (xlo, xhi), (ylo, yhi) = self.plot_rect(), self._range(0), self._range(1)
        return r, (lambda x: r.left() + (x - xlo) / (xhi - xlo) * r.width()), \
            (lambda y: r.bottom() - (float(self._ty(y)) - ylo) / (yhi - ylo) * r.height())

    def mousePressEvent(self, e):
        self.press = (e.position(), (*self._range(0), *self._range(1))) if e.button() == Qt.LeftButton else None

    def mouseMoveEvent(self, e):
        if self.zoomable and self.press and e.buttons() & Qt.LeftButton:
            (p0, (xlo, xhi, ylo, yhi)), r = self.press, self.plot_rect()
            dx = (e.position().x() - p0.x()) / r.width() * (xhi - xlo)
            dy = (e.position().y() - p0.y()) / r.height() * (yhi - ylo)
            if self.view or abs(e.position().x() - p0.x()) + abs(e.position().y() - p0.y()) > 4:
                self.view = (xlo - dx, xhi - dx, ylo + dy, yhi + dy)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.press and (e.position() - self.press[0]).manhattanLength() <= 4:
            r, px, py = self._frame()
            if (hit := self._nearest(px, py, e.position())) is not None:
                self.clicked.emit(hit[1], hit[2])
        self.press = None

    def mouseDoubleClickEvent(self, e):
        if self.zoomable:
            self.view = None
            self.update()

    def wheelEvent(self, e):
        if not self.zoomable:
            return super().wheelEvent(e)
        r, (xlo, xhi), (ylo, yhi) = self.plot_rect(), self._range(0), self._range(1)
        f = 0.8 ** (e.angleDelta().y() / 120)
        fx = (e.position().x() - r.left()) / r.width()
        fy = (r.bottom() - e.position().y()) / r.height()
        x, y = xlo + fx * (xhi - xlo), ylo + fy * (yhi - ylo)
        self.view = (x - fx * (xhi - xlo) * f, x + (1 - fx) * (xhi - xlo) * f, y - fy * (yhi - ylo) * f, y + (1 - fy) * (yhi - ylo) * f)
        self.update()

    def clear(self):
        self.lines, self.rects, self.marks, self.rules = [], [], [], []
        self.update()

    def line(self, x, y, name="", colour=0, dots=False, tips=None, join=True):
        """join=False: the points only (a scatter plot)."""
        self.lines.append({"x": np.asarray(x, float), "y": np.asarray(y, float), "name": name, "colour": colour,
                           "dots": dots or not join, "tips": tips, "join": join})
        self.update()

    def rect(self, x0, x1, y0, y1, name="", colour=0, tip=""):
        self.rects.append({"r": (min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)), "name": name, "colour": colour,
                           "tip": tip})
        self.update()

    def mark(self, x, y, text):
        if np.isfinite(x) and np.isfinite(y):
            self.marks.append((x, y, text))
        self.update()

    def rule(self, x=None, y=None, text=""):
        """A reference line at x (vertical) or y (horizontal), labelled at its top or right end."""
        self.rules.append((x, y, text))
        self.update()

    def _range(self, axis):
        if self.view:
            return self.view[2 * axis:2 * axis + 2]
        lim = self.xlim if axis == 0 else self.ylim
        if lim and lim[0] < lim[1] and np.all(np.isfinite(lim)):
            return lim if axis == 0 or not self.logy else tuple(self._ty(lim))
        v = [l["x" if axis == 0 else "y"] for l in self.lines]
        v += [np.array(r["r"][2 * axis:2 * axis + 2]) for r in self.rects]
        v += [np.array([m[axis]]) for m in self.marks]
        v = np.concatenate(v) if v else np.zeros(0)
        v = self._ty(v) if axis else v
        v = v[np.isfinite(v)]
        lo, hi = (float(v.min()), float(v.max())) if v.size else (0.0, 1.0)
        pad = (hi - lo) * 0.05 or abs(hi) * 0.1 or 1.0
        return lo - pad, hi + pad

    def _colour(self, c, colours):
        return colours["series"][c % len(colours["series"])] if isinstance(c, int) else colours[c]

    def plot_rect(self):
        fm = self.fontMetrics()
        (ylo, yhi), legend = self._range(1), any(s["name"] for s in self.lines + self.rects)
        top = 10 + (fm.height() + 8 if legend or any(x is not None and t for x, _, t in self.rules) else 0)
        high = max(self.height() - top - 2 * fm.height() - 16, 40)
        texts = [t for _, t in self._yticks(ylo, yhi, max(3, int(high / 50)))]  # the ticks drawn
        left = 14 + fm.height() + max((fm.horizontalAdvance(t) for t in texts), default=20)
        return QRectF(left, top, max(self.width() - left - 18, 40), high)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, fm = plot_colours(self), self.fontMetrics()
        (xlo, xhi), (ylo, yhi) = self._range(0), self._range(1)
        r, px, py = self._frame()
        pys = lambda y: r.bottom() - (y - ylo) / (yhi - ylo) * r.height()  # y already on the axis' scale
        p.fillRect(r, c["surface"])
        # grid and ticks
        xt, xs = nice_ticks(xlo, xhi, max(2, int(r.width() / 90)))
        yt = self._yticks(ylo, yhi, max(3, int(r.height() / 50)))
        for v in xt:
            x = px(v)
            p.setPen(QPen(c["divider"], 1, Qt.DotLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(c["text_muted"])
            s = tick_text(v, xs)
            p.drawText(QPointF(x - fm.horizontalAdvance(s) / 2, r.bottom() + 4 + fm.ascent()), s)
        for v, s in yt:
            y = pys(v)
            p.setPen(QPen(c["divider"], 1, Qt.DotLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(c["text_muted"])
            p.drawText(QPointF(r.left() - 6 - fm.horizontalAdvance(s), y + fm.ascent() / 2 - 1), s)
        p.setPen(c["text"])
        p.drawText(QRectF(r.left(), r.bottom() + 6 + fm.height(), r.width(), fm.height() + 4), Qt.AlignCenter, self.xlabel)
        p.save()
        p.translate(4, r.center().y())
        p.rotate(-90)
        p.drawText(QRectF(-r.height() / 2, 0, r.height(), fm.height() + 2), Qt.AlignCenter, self.ylabel)
        p.restore()
        # data, clipped to the axes
        p.save()
        p.setClipRect(r)
        for x, y, text in self.rules:
            p.setPen(QPen(c["text_muted"], 1, Qt.DashLine))
            if x is not None:
                p.drawLine(QPointF(px(x), r.top()), QPointF(px(x), r.bottom()))
            else:
                p.drawLine(QPointF(r.left(), py(y)), QPointF(r.right(), py(y)))
        for s in self.rects:
            x0, x1, y0, y1 = s["r"]
            col = QColor(self._colour(s["colour"], c))
            box = QRectF(QPointF(px(x0), py(y1)), QPointF(px(x1), py(y0)))
            col.setAlpha(200)
            p.fillRect(box, col)
            p.setPen(QPen(self._colour(s["colour"], c), 1))
            p.drawRect(box)
        for s in self.lines:
            col = self._colour(s["colour"], c)
            ok = np.isfinite(s["x"]) & np.isfinite(self._ty(s["y"]))
            pts = [QPointF(px(x), py(y)) for x, y in zip(s["x"][ok], s["y"][ok])]
            p.setPen(QPen(col, 2))
            if s["join"]:
                p.drawPolyline(pts)
            if s["dots"]:
                p.setBrush(col)
                for q in pts:
                    p.drawEllipse(q, 3, 3)
                p.setBrush(Qt.NoBrush)
        p.restore()
        for x, y, text in self.rules:  # labels outside the clip
            if text:
                p.setPen(c["text"])
                if x is not None:
                    p.drawText(QPointF(min(max(px(x) - fm.horizontalAdvance(text) / 2, r.left()),
                                           r.right() - fm.horizontalAdvance(text)), r.top() - 3), text)
                else:
                    p.drawText(QPointF(r.right() - fm.horizontalAdvance(text) - 4, py(y) - 4), text)
        data = self._pixels(px, py)
        for x, y, text in self.marks:
            q = QPointF(px(x), py(y))
            if not r.contains(q):
                continue
            p.setPen(QPen(c["text"], 2))
            p.setBrush(c["surface"])
            p.drawEllipse(q, 5, 5)
            box = self._place(q, text, fm, r, data)
            near = QPointF(min(max(q.x(), box.left()), box.right()), min(max(q.y(), box.top()), box.bottom()))
            if math.hypot(near.x() - q.x(), near.y() - q.y()) > 16:  # set off from its point: a leader line to it
                p.setPen(QPen(c["text_muted"], 1))
                p.drawLine(q, near)
            self._label(p, box.topLeft(), text, c, r)
        p.setPen(c["text"])
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        # legend above the axes
        x = r.left()
        for name, col in dict((s["name"], s["colour"]) for s in self.lines + self.rects if s["name"]).items():
            p.fillRect(QRectF(x, 10 + fm.height() / 2 - 5, 14, 10), self._colour(col, c))
            p.setPen(c["text"])
            p.drawText(QPointF(x + 18, 10 + fm.ascent()), name)
            x += 18 + fm.horizontalAdvance(name) + 16
        if self.mouse is not None and r.contains(self.mouse):
            tip = self._hover(px, py)
            if tip:
                q, text = tip
                if q is not None:
                    p.setPen(QPen(c["text"], 2))
                    p.drawEllipse(q, 6, 6)
                self._label(p, self.mouse + QPointF(14, 14), text, c, r)
        p.end()

    def _pixels(self, px, py):
        """Every drawn point of the lines in pixels, joined lines also along their segments (what a label must not hide)."""
        out = []
        for s in self.lines:
            ok = np.isfinite(s["x"]) & np.isfinite(self._ty(s["y"]))
            xy = np.array([(px(x), py(y)) for x, y in zip(s["x"][ok], s["y"][ok])]).reshape(-1, 2)
            if s["join"] and len(xy) > 1:
                t = np.linspace(0, 1, 8)[:, None, None]
                xy = np.concatenate([xy, (xy[:-1] + t * (xy[1:] - xy[:-1])).reshape(-1, 2)])
            out.append(xy)
        return np.concatenate(out) if out else np.zeros((0, 2))

    def _place(self, q, text, fm, r, data):
        """The box of a marked point's label: beside the point, further off, or in a corner of the axes, the first place
        that covers no data point or line."""
        lines = text.split("\n")
        w, h = max(fm.horizontalAdvance(l) for l in lines) + 10, len(lines) * fm.height() + 6
        spots = [QPointF(q.x() + dx, q.y() + dy) for d in (10, 34, 64)
                 for dx, dy in ((d, -d - h), (-d - w, -d - h), (d, d), (-d - w, d))]
        spots += [QPointF(r.left() + 4, r.top() + 4), QPointF(r.right() - w - 4, r.top() + 4),
                  QPointF(r.left() + 4, r.bottom() - h - 4), QPointF(r.right() - w - 4, r.bottom() - h - 4)]
        inner = r.adjusted(2, 2, -2, -2)
        for at in spots:
            box = QRectF(at.x(), at.y(), w, h)
            pad = box.adjusted(-4, -4, 4, 4)
            if inner.contains(box) and not np.any((data[:, 0] >= pad.left()) & (data[:, 0] <= pad.right())
                                                  & (data[:, 1] >= pad.top()) & (data[:, 1] <= pad.bottom())):
                return box
        return QRectF(spots[0].x(), spots[0].y(), w, h)

    def _label(self, p, at, text, c, r):
        """Text in a box at `at`, moved inside the axes."""
        fm = p.fontMetrics()
        lines = text.split("\n")
        box = QRectF(0, 0, max(fm.horizontalAdvance(l) for l in lines) + 10, len(lines) * fm.height() + 6)
        box.moveTopLeft(QPointF(min(at.x(), r.right() - box.width() - 2), min(at.y(), r.bottom() - box.height() - 2)))
        box.moveTopLeft(QPointF(max(box.left(), r.left() + 2), max(box.top(), r.top() + 2)))
        p.setPen(QPen(c["divider"], 1))
        p.setBrush(c["surface"])
        p.drawRect(box)
        p.setPen(c["text"])
        p.drawText(box.adjusted(5, 3, -5, -3), Qt.AlignLeft | Qt.AlignTop, text)

    def _nearest(self, px, py, m):
        """(distance, line, index) of the point nearest to m within 24 px, or None."""
        best = None
        for n, s in enumerate(self.lines):
            ok = np.flatnonzero(np.isfinite(s["x"]) & np.isfinite(self._ty(s["y"])))
            if not ok.size:
                continue
            d = np.hypot(np.array([px(x) for x in s["x"][ok]]) - m.x(), np.array([py(y) for y in s["y"][ok]]) - m.y())
            k = int(d.argmin())
            if d[k] < (best[0] if best else 24.0):
                best = (d[k], n, int(ok[k]))
        return best

    def _hover(self, px, py):
        """(point to ring or None, text) of what the mouse is over: the nearest point within 24 px, else a rectangle."""
        m = self.mouse
        if hit := self._nearest(px, py, m):
            s, i = self.lines[hit[1]], hit[2]
            text = s["tips"][i] if s["tips"] else (f"{self.xlabel}: {s['x'][i]:.4g}\n{self.ylabel}: {s['y'][i]:.4g}")
            return QPointF(px(s["x"][i]), py(s["y"][i])), text
        for s in self.rects:
            x0, x1, y0, y1 = s["r"]
            if QRectF(QPointF(px(x0), py(y1)), QPointF(px(x1), py(y0))).contains(m) and s["tip"]:
                return None, s["tip"]
        return None


IMAGE_FILES = "PNG image (*.png);;SVG drawing (*.svg);;PDF document (*.pdf)"


def save_figure(w, path):
    """Widget `w` as PNG, or as SVG / PDF (lines and text stay sharp at any size) by the file's suffix; without the
    hover marks or the keyboard-focus frame."""
    path, kind = str(path), Path(path).suffix.lower()
    held = [(c, c.mouse) for c in (w, *w.findChildren(QWidget)) if hasattr(c, "mouse")]
    focus = QApplication.focusWidget()
    focus = focus if focus is not None and (focus is w or w.isAncestorOf(focus)) else None
    for c, _ in held:
        c.mouse = None
    if focus:
        focus.clearFocus()
    try:
        if kind not in (".svg", ".pdf"):
            return w.grab().save(path)
        dpi = w.logicalDpiX()  # one pixel of the widget is one unit of the drawing: fonts keep their size
        if kind == ".svg":
            dev = QSvgGenerator()
            dev.setFileName(path)
            dev.setSize(w.size())
            dev.setViewBox(QWidget.rect(w))  # Plot.rect() draws a rectangle
            dev.setTitle(w.accessibleName() or Path(path).stem)
        else:
            dev = QPdfWriter(path)
            dev.setPageMargins(QMarginsF(0, 0, 0, 0))
            dev.setPageSize(QPageSize(QSizeF(w.size()) * 72 / dpi, QPageSize.Point))
        dev.setResolution(dpi)
        p = QPainter(dev)
        w.render(p, QPoint())
        return p.end()
    finally:
        for c, m in held:
            c.mouse = m
        if focus:
            focus.setFocus()


def ask_save_figure(w, name="plot", folder=None):
    """Save dialog for `w`; the chosen file type gives the format when the name has no suffix."""
    start = str(Path(folder) / name) if folder else start_in(w, name)
    path, kind = QFileDialog.getSaveFileName(w, "Save image", start, IMAGE_FILES)
    if path and not Path(path).suffix:
        m = re.search(r"\*(\.\w+)", kind)
        path += m[1] if m else ".png"
    if path and not save_figure(w, path):
        QMessageBox.warning(w, "Not saved", f"{Path(path).name} could not be written. Is it open in another program, or read-only?")
        return False
    return path


def figure_menu(w, e, name="plot"):
    """Right-click menu of a plot: "Save image…"."""
    m = QMenu(w)
    m.addAction("Save image…", lambda: ask_save_figure(w, name))
    m.exec(e.globalPos())


def _plot_panel(plot, note, name="plot", *extra):
    """The plot under a row of its explanation, extra controls and "Save image…"."""
    save = QPushButton("Save image…")
    save.setToolTip("Saves the plot as a PNG picture, or as an SVG or PDF drawing that stays sharp at any size.")
    save.clicked.connect(lambda: ask_save_figure(plot, name))
    row = QHBoxLayout()
    row.addWidget(note if isinstance(note, QWidget) else _note(note), 1)
    for w in (*extra, save):
        row.addWidget(w, 0, Qt.AlignTop)
    w = _column(plot)
    w.layout().insertLayout(0, row)
    return w


class FingerprintView(QTabWidget):
    """Hirshfeld-surface fingerprint plot, plus distributions of the other per-face columns."""
    def __init__(self, di, de, values=None, parent=None):
        super().__init__(parent)
        self.plot = FingerprintPlot(di, de)
        self.addTab(_plot_panel(self.plot, "Each point of the Hirshfeld surface plotted by its distance to the nearest "
                                "nucleus inside (d_i) and outside (d_e). Spikes at short distances are hydrogen bonds.",
                                "fingerprint"), "Fingerprint")
        if values:
            self.histograms = HistogramView(values)
            self.addTab(self.histograms, "Distributions")


def _size(n):
    return next(f"{n / f:.1f} {u}" for f, u in ((2 ** 30, "GB"), (2 ** 20, "MB"), (2 ** 10, "kB"), (1, "bytes"))
                if n >= f or f == 1)


class TscView(QWidget):
    """What a .tsc / .tscb form-factor table holds; with the CIF it was made from, hashed scatterer ids show as the
    CIF's atom labels (the file is not changed)."""
    def __init__(self, path, cif=None, parent=None):
        super().__init__(parent)
        path = Path(path)
        s = tsc_summary(path)
        from .checks import element
        ids, z = {}, {}
        if cif:
            try:
                c = read_crystal(cif)
                ids, z = scatterer_ids(c) if sc_hashed(s["scatterers"]) else {}, dict(zip(c.labels, c.z))
            except (OSError, ValueError):
                pass
        sc = [ids.get(x, x) for x in s["scatterers"]]
        named = [BY_Z[int(z[x])][0] if z.get(x) in BY_Z else element(x) for x in sc]  # the CIF knows; a label is a guess
        rows = [{"n": i + 1, "scatterer": x, "element": e or ""} for i, (x, e) in enumerate(zip(sc, named))]
        counts = Counter(r["element"] for r in rows if r["element"])
        refl = "an unknown number of" if s["reflections"] is None else f"{s['reflections']:,}"
        head = QLabel(f"<b>{path.name}</b>" + (f" ({s['title']})" if s["title"] else "") + f", {_size(path.stat().st_size)}")
        sentence = QLabel(f"Form factors for {len(sc)} atoms and {refl} reflections. "
                          "Use this file in olex2.refine / as .tsc input.", wordWrap=True)
        what = ("No scatterers listed." if not sc else
                "Scatterers are stored as hashed ids, not names; open the table from its task to see the CIF's labels."
                if sc_hashed(sc) else "Elements: " + ", ".join([f"{k} {v}" for k, v in sorted(counts.items())]
                                                               + [f"not known {named.count(None)}"] * (None in named)))
        if ids and all(named):
            what += f". The file stores ids; the labels are from {Path(cif).name}."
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


def _unit_box(units, default, changed, tip="Unit of the energies shown."):
    box = QComboBox()
    box.addItems(units)
    box.setCurrentText(default)
    box.setToolTip(tip)
    box.currentTextChanged.connect(changed)
    return box


def _swap(old, new):
    """new in old's place in its layout."""
    old.parentWidget().layout().replaceWidget(old, new)
    old.deleteLater()
    return new


def _row(*items):
    """A horizontal layout of labels (str) and widgets, left-aligned."""
    lay = QHBoxLayout()
    for x in items:
        lay.addWidget(QLabel(x) if isinstance(x, str) else x)
    lay.addStretch(1)
    return lay


_RGBI_COLS = [
    ("covalent", "Covalent index", ".3f", "", "Electron pairs the two atoms share: about 1 for a single covalent bond."),
    ("ionic", "Ionic index", ".3f", "",
     "Charge passed from one atom to the other inside the bond; near 0 for a bond between like atoms."),
    ("total", "Total index", ".3f", "", "Bond index from both parts, √(covalent² + ionic²): about 1 for a single bond, "
     "2 for a double bond."),
    ("pyth", "Covalency", ".1f", "%", "Covalent share of the bond, covalent² / total²: 100 % purely covalent, 0 % ionic."),
    ("arak", "Covalency (angle)", ".1f", "%", "The covalent share measured as the angle between the two parts; "
     "a second scale for the same thing."),
    ("s_ab", "Shared electrons", ".3f", "e", "Electrons the two hold in common: n(A) + n(B) − n(A and B together).")]


class BondIndicesView(QWidget):
    """Roby-Gould bond indices of atom pairs and, when groups were given, of group pairs; strongest first."""
    atomsSelected = Signal(list)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        pairs = [{**r, "bond": "-".join(f"{e}{i + 1}" for i, e in zip((r["a"], r["b"]), r["elements"].split("-"))),
                  "_atoms": [r["a"], r["b"]]} for r in d["pairs"]]
        g = d["groups"]
        one = lambda k: re.sub(r"\d+", lambda m: str(int(m[0]) + 1), k)  # the log counts groups from 0, as it does atoms
        name = lambda k: f"{one(k)} ({g[k]['formula']})" if g.get(k, {}).get("formula") else one(k)
        groups = [{**r, "bond": f"{name(r['a'])} – {name(r['b'])}",
                   "_atoms": sorted(g.get(r["a"], {}).get("atoms", []) + g.get(r["b"], {}).get("atoms", []))}
                  for r in d["group_pairs"]]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        share = (f" The atomic orbitals used describe {d['accounted']:.2f} % of the {d['electrons']:g} electrons."
                 if d["accounted"] is not None and d["electrons"] is not None else "")
        lay.addWidget(_note("Roby-Gould bond indices: how many electron pairs two atoms share (covalent) and how much "
                            "charge one passes to the other (ionic). Strongest bonds first; selecting a row highlights "
                            "the atoms." + share))
        self.pairs = self.groups = None
        for rows, what, tip in ((pairs, "Bond", "The two atoms, numbered as in the 3D view."),
                                (groups, "Groups", "The two groups of atoms, with their formulas.")):
            if not rows:
                continue
            t = DataTable(rows, [("bond", what, "", "", tip), *_RGBI_COLS], sort=(3, Qt.DescendingOrder),
                          filter_box=what == "Bond")
            t.set_bars("total", signed=False)
            t.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({a for r in rs for a in r["_atoms"]})))
            if pairs and groups:
                lay.addWidget(QLabel("Between atoms" if what == "Bond" else "Between groups"))
            lay.addWidget(t, 3 if what == "Bond" else 1)
            setattr(self, "pairs" if what == "Bond" else "groups", t)


_EQC_ENERGIES = [
    ("dE", "ΔE, the bond energy", "Energy of the molecule minus that of the fragments; negative: the bond holds."),
    ("dnX", "Δ(nX̄), covalent part", "Change in the electrons' binding energy (electronegativity × number)."),
    ("dV", "Δ(Vnn − Eee), ionic part", "Change in nuclear repulsion minus electron repulsion: the electrostatic part."),
    ("dE_n", "Δ(E/n)", "The bond energy per electron."),
    ("dX", "Δ(X̄)", "Change in the electrons' average binding energy."),
    ("dVnn_n", "Δ(Vnn/n)", "Change in nuclear repulsion per electron."),
    ("dEee_n", "Δ(Eee/n)", "Change in electron repulsion per electron."),
    ("dV_n", "Δ(Vnn − Eee)/n", "The ionic part per electron.")]
_EQC_RATIOS = [
    ("covalency", "Covalency", "%", "Share of the bond energy that comes from the covalent part."),
    ("ionicity", "Ionicity", "%", "Share from the ionic part; covalency + ionicity = 100 %."),
    ("Q", "Q", "", "2 Δ(nX̄) / ΔE − 1: +1 when the bond energy is all covalent, −1 when it is all ionic."),
    ("dEeeE", "Δ|Eee/E|", "%", "Change in the share of electron repulsion in the total energy.")]


class NocvView(_CubeTable):
    """The pairs of natural orbitals for chemical valence (results.parse_nocv), energies times `factor` in `unit`; names: of the fragments."""
    def __init__(self, d, factor, unit, names=(), folder=None, parent=None):
        def cubes(p):
            end = f"_NOCV_{p['spin'] and p['spin'] + '_'}{p['nr']}.cube"
            return [f for n in d["cubes"] if folder and n.endswith(end) and (f := Path(folder, n)).is_file()]
        most = max((len(p["flow"]) for p in d["pairs"]), default=0)
        rows = [{**p, "E": p["E"] * factor, "_atoms": [], "_cubes": cubes(p), **{f"flow{i}": q for i, q in enumerate(p["flow"])}} for p in d["pairs"]]
        fmt, t = ENERGY_FMT[unit], {k: v * factor for k, v in d["terms"].items()}
        super().__init__(rows, [
            ("nr", "Pair", "d", "", "Number of the pair, as the cube files count them."),
            *([("spin", "Spin", "", "", "The two spins have their own pairs, as the fragments are radicals.")] if any(p["spin"] for p in rows) else []),
            ("E", "Energy", fmt, unit, "How much this flow of electrons lowers the energy."),
            ("v", "Electrons moved", ".4f", "e", "Electrons this pair moves from the separate fragments into the bond."),
            *((f"flow{i}", f"Gained by {names[i] if i < len(names) else f'fragment {i + 1}'}", ".4f", "e",
               "Electrons the fragment gains by this pair; the sign tells donation from back-donation. With two spins, add the "
               "pair of each: opposite signs are sharing, not charge transfer.") for i in range(most))],
            f"ETS-NOCV, a second split of the same bond energy: electrostatic {t.get('elstat', math.nan):{fmt}}, Pauli repulsion "
            f"{t.get('pauli', math.nan):{fmt}}, orbital interaction <b>{t.get('orbital', math.nan):{fmt}} {unit}</b>. The table splits the last one into "
            "pairs of orbitals: σ, π, donation, back-donation.", "Show flow in 3D",
            "Draws how the density changes by the selected pairs: blue where electrons arrive, red where they leave.", parent=parent)


class EqcView(QWidget):
    """EQC split of a bond energy (Rahm & Hoffmann): stacked bar of the two parts, the terms, and the energies of
    molecule and fragments; the log's eV switchable. fragments: their atoms (0-based), from the job (the log has none);
    labels: the atoms' names; folder: where the run wrote its cubes."""
    atomsSelected = Signal(list)
    outputRequested = Signal(object)

    def __init__(self, d, fragments=(), labels=(), folder=None, parent=None):
        super().__init__(parent)
        self.folder, self.nocv = folder, QWidget()
        name = lambda i: labels[i] if i < len(labels) else str(i + 1)
        self.d = {**d, "wavefunctions": [{**w, "_atoms": f, "atoms": ", ".join(map(name, f))} for w, f in
                                         zip(d["wavefunctions"], [[], *fragments, *[[]] * len(d["wavefunctions"])])]}
        self.unit = _unit_box(list(HARTREE), "kJ/mol", self._fill)
        self.plot = Plot()
        self.plot.setMinimumHeight(170)
        self.plot.yticks, self.plot.ylim = [(1, "Bond energy"), (0, "Its two parts")], (-0.6, 1.6)
        t = d["terms"]
        self.summary = QLabel(f"<b>Covalency {t.get('covalency', math.nan):.1f} %</b>, ionicity "
                              f"{t.get('ionicity', math.nan):.1f} %: how much of the bond energy comes from sharing "
                              "electrons and how much from electrostatics.", wordWrap=True)
        self.summary.setToolTip("Rahm & Hoffmann's energy decomposition: E = nX̄ + (Vnn − Eee) for the molecule and "
                                "for its fragments; the bond energy splits the same way.")
        self.terms = QWidget()
        self.fragments = QWidget()
        split = QTabWidget()
        split.addTab(_column(self.terms, margins=0), "Energy terms")
        split.addTab(_column(self.fragments, margins=0), "Molecule and fragments")
        if d["nocv"]["pairs"]:
            split.addTab(_column(self.nocv, margins=0), "Orbital pairs (ETS-NOCV)")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note(d["title"]))
        lay.addLayout(_row("Unit", self.unit))
        lay.addWidget(_plot_panel(self.plot, self.summary, "eqc"), 0)
        lay.addWidget(split, 1)
        self._fill(self.unit.currentText())

    def _fill(self, unit):
        f, fmt, t = HARTREE[unit] / HARTREE["eV"], ENERGY_FMT[unit], self.d["terms"]
        p = self.plot
        p.clear()
        p.xlabel = f"Energy / {unit}"
        de, parts = t["dE"] * f, [(t["dnX"] * f, "Covalent part Δ(nX̄)", 0), (t["dV"] * f, "Ionic part Δ(Vnn − Eee)", 1)]
        p.rect(0, de, 0.7, 1.3, "", "text_muted", f"ΔE = {de:{fmt}} {unit}")
        ends = {True: 0.0, False: 0.0}  # positive parts stack to the right of 0, negative ones to the left
        for v, name, colour in parts:
            start = ends[v >= 0]
            ends[v >= 0] = start + v
            p.rect(start, start + v, -0.3, 0.3, name, colour, f"{name} = {v:{fmt}} {unit}")
        p.rule(x=0)
        rows = [{"term": n, "value": t[k] * f, "unit": unit, "meaning": m} for k, n, m in _EQC_ENERGIES if k in t]
        rows += [{"term": n, "value": t[k], "unit": u, "meaning": m} for k, n, u, m in _EQC_RATIOS if k in t]
        self.terms = _swap(self.terms, DataTable(rows, [
            ("term", "Term", "", ""), ("value", "Value", fmt, ""), ("unit", "Unit", "", ""),
            ("meaning", "Meaning", "", "")], filter_box=False))
        e = ("E", "Energy", "Total energy."), ("nX", "nX̄", "Number of electrons times their average binding energy."), \
            ("Vnn", "Vnn", "Repulsion between the nuclei."), ("Eee", "Eee", "Vnn − (E − nX̄), the electron repulsion term.")
        rows = [{**w, **{k: w[k] * f for k, *_ in e}} for w in self.d["wavefunctions"]]
        self.fragments = _swap(self.fragments, DataTable(rows, [
            ("name", "Wavefunction", "", "", "The whole molecule (parent) and the fragments it was cut into."),
            *([("atoms", "Atoms", "", "", "The fragment's atoms, numbered as in the 3D view.")] if any(r["atoms"] for r in rows) else []),
            ("n", "Electrons", "d", ""), *((k, h, fmt, unit, tip) for k, h, tip in e),
            ("iter", "SCF steps", "d", "", "Iterations to converge this wavefunction."),
            ("source", "Computed by", "", "")], filter_box=False))
        self.fragments.rowsSelected.connect(lambda rs: self.atomsSelected.emit(sorted({i for r in rs for i in r["_atoms"]})))
        if self.d["nocv"]["pairs"]:
            self.nocv = _swap(self.nocv, NocvView(self.d["nocv"], f, unit, [w["name"] for w in self.d["wavefunctions"][1:]], self.folder))
            self.nocv.outputRequested.connect(self.outputRequested)


_PAIR_TERMS = {"nucleus-nucleus": "Nuclei of A with nuclei of B", "nuclei A - rho B": "Nuclei of A with electrons of B",
               "nuclei B - rho A": "Nuclei of B with electrons of A", "rho A - rho B": "Electrons of A with electrons of B",
               "electrostatic": "Electrostatic (sum of the four above)", "pol. A in field B": "Polarisation of A by B",
               "pol. B in field A": "Polarisation of B by A", "dispersion D4": "Dispersion (D4)",
               "rep. kin. TF": "Repulsion, kinetic part", "rep. exch. Dirac": "Exchange, attractive part",
               "repulsion GK": "Repulsion (kinetic + exchange)", "total": "Total interaction energy",
               "vW/9 not in total": "von Weizsäcker term (not in the total)"}
_CRYSTAL_TERMS = [("E_elst", "Electrostatic", "Attraction and repulsion of the two molecules' charges."),
                  ("E_pol", "Polarisation", "Each molecule's electrons shifting in the other's field."),
                  ("E_disp", "Dispersion", "The weak attraction between all atoms (D4)."),
                  ("E_rep", "Repulsion", "Kinetic repulsion of the overlapping densities."),
                  ("E_xc", "Exchange", "Exchange of the overlapping densities; attractive."),
                  ("E_total", "Total", "Sum of the terms: negative means the pair holds together.")]


class InteractionView(QWidget):
    """Pair energies of a crystal (interaction_energies.txt or its JSON), strongest first, and the lattice energy;
    selecting a pair centres the view between the two molecules. "Show energy framework" asks for the pairs as
    cylinders in 3D (frameworkRequested), the selected pair's one marked."""
    pointSelected = Signal(object)
    # {"pairs", "component", "scale", "cutoff" (kJ/mol), "pick" (index into pairs or None)}; None takes it away
    frameworkRequested = Signal(object)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d, self._pick = d, None
        self.framework = QCheckBox("Show energy framework")
        self.framework.setToolTip("Draws a cylinder from the reference molecule's centre to each neighbour's, as thick as "
                                  "the pair's energy is large: the strong contacts stand out at a glance.")
        self.component = QComboBox()
        for key, word in (("E_total", "Total (blue; repulsive pairs yellow)"), ("E_elst", "Electrostatic (red)"),
                          ("E_disp", "Dispersion (green)")):
            if key in d["energies"]:
                self.component.addItem(word, key)
        self.component.setToolTip("Which part of the energy the cylinders show.")
        self.scale = QSlider(Qt.Horizontal, minimum=1, maximum=50, value=10)
        self.scale.setFixedWidth(120)
        self.scale.setToolTip("Thickness of the cylinders; the line at the bottom of the 3D view gives the radius per 10 kJ/mol.")
        self.cutoff = DecimalSpinBox(minimum=0.0, maximum=1000.0, singleStep=1.0, decimals=1, suffix=" kJ/mol")
        self.cutoff.setToolTip("Pairs whose energy is smaller than this (either sign) get no cylinder.")
        for w, name in ((self.framework, "Show energy framework"), (self.component, "Energy shown by the framework"),
                        (self.scale, "Thickness of the framework cylinders"), (self.cutoff, "Leave out pairs weaker than")):
            w.setAccessibleName(name)
        self.framework.toggled.connect(self._framework)
        self.component.currentIndexChanged.connect(self._framework)
        self.scale.valueChanged.connect(self._framework)
        self.cutoff.valueChanged.connect(self._framework)
        self._framework()
        self.unit = _unit_box(["kJ/mol", "kcal/mol", "Hartree", "eV"], "kJ/mol", self._fill)
        self.lattice = QLabel(wordWrap=True)
        self.lattice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lattice.setToolTip("Sum of all pair energies around one molecule, halved because each pair is shared by two "
                                "molecules; the energy to take the crystal apart into molecules, per molecule.")
        self.table = QWidget()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("Interaction energy of the reference molecule with each neighbour that touches it, strongest "
                            "first. Selecting a pair centres the 3D view between the two molecules."))
        lay.addLayout(_row("Unit", self.unit))
        lay.addLayout(_row(self.framework, "Energy", self.component))  # two rows: one is wider than the panel
        lay.addLayout(_row("Thickness", self.scale, "Leave out pairs weaker than", self.cutoff))
        lay.addWidget(self.lattice)
        lay.addWidget(self.table, 1)
        self._fill("kJ/mol")

    def _framework(self, *_):
        on = self.framework.isChecked()
        for w in (self.component, self.scale, self.cutoff):
            w.setEnabled(on)
        self.frameworkRequested.emit(dict(pairs=self.d["pairs"], component=self.component.currentData(), pick=self._pick,
                                          scale=self.scale.value() / 10, cutoff=self.cutoff.value()) if on else None)

    def _picked(self, rows):
        if rows:
            self._pick = rows[-1]["rank"] - 1
            self.pointSelected.emit(rows[-1]["_mid"])
            if self.framework.isChecked():
                self._framework()

    def _fill(self, unit):
        f, fmt = HARTREE[unit] / HARTREE["kJ/mol"], ENERGY_FMT[unit]
        names = [c for c in _CRYSTAL_TERMS if c[0] in self.d["energies"]]
        rows = [{**r, "rank": i + 1, "shift": " ".join(map(str, r["n"])), **{k: r[k] * f for k, *_ in names},
                 "_mid": [(a + b) / 2 * ANGSTROM for a, b in zip(r["a"], r["b"])]} for i, r in enumerate(self.d["pairs"])]
        t = DataTable(rows, [
            ("rank", "#", "d", "", "Order in the file (by distance)."),
            ("symop", "Partner", "", "", "Symmetry operation that makes the neighbour from the reference molecule."),
            ("shift", "Cell shift", "", "", "Whole cells the neighbour is moved by along a, b and c."),
            ("R", "Distance", ".3f", "Å", "Distance between the centres of the two molecules."),
            *((k, h, fmt, unit, tip) for k, h, tip in names[-1:] + names[:-1]),  # the total first: the panel may be too narrow for all
            *_present(rows, [("weight", "Neighbours", "g", "", "How many neighbours of the reference molecule have this "
                             "energy by symmetry; one of them is listed.")])], sort=(4, Qt.AscendingOrder))
        t.set_bars("E_total", signed=True)
        t.select_like(self.table, "rank")  # before connecting: the view stays where it is
        t.rowsSelected.connect(self._picked)
        self.table = _swap(self.table, t)
        lat = self.d["lattice"]
        if lat:
            parts = ", ".join(f"{h.lower()} {lat[k] * f:{fmt}}" for k, h, _ in names[:-1] if k in lat)
            self.lattice.setText(f"<b>Lattice energy {lat['E_total'] * f:{fmt}} {unit}</b> per molecule, from "
                                 f"{lat['pairs']} pairs within {lat['R']:g} Å ({parts}).")
        else:
            self.lattice.setText("No lattice energy: add a “lattice” line with a radius to the job file to get one.")


class PairEnergyView(QWidget):
    """-interaction_energy A B: the energy terms (log only) and their split by atom pair."""
    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.unit = _unit_box(["kJ/mol", "kcal/mol", "Hartree", "eV"], "kJ/mol", self._fill)
        self.terms, self.atoms = QWidget(), QWidget()
        tabs = QTabWidget()
        tabs.addTab(_column(self.terms, margins=0), "Energy terms")
        tabs.addTab(_column(self.atoms, margins=0), "By atom pair")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("Interaction energy of molecule A with molecule B, from their fitted densities. Negative: "
                            "they attract. The atom-pair table splits the electrostatic energy between A's atoms (rows) "
                            "and B's atoms (columns)."))
        lay.addLayout(_row("Unit", self.unit))
        lay.addWidget(tabs, 1)
        self._fill("kJ/mol")

    def _fill(self, unit):
        f, fmt = HARTREE[unit], ENERGY_FMT[unit]
        rows = [{"term": _PAIR_TERMS.get(n, n), "log": n, "value": v * f, "_total": n == "total"}
                for n, v in self.d["terms"]]
        self.terms = _swap(self.terms, DataTable(rows, [("term", "Term", "", ""), ("value", "Energy", fmt, unit),
                                                       ("log", "As in the log", "", "")], filter_box=False))
        m = self.d["atom_pairs"]
        if not m:
            self.atoms = _swap(self.atoms, _note("The log has no split by atom pair."))
            return
        f /= HARTREE["kcal/mol"]
        b = [f"{e}{j + 1}" for j, e in enumerate(m["b"])]
        rows = [{"atom": f"{e}{i + 1}", **{f"b{j}": v * f for j, v in enumerate(vals)}, "sum": sum(vals) * f}
                for i, (e, vals) in enumerate(zip(m["a"], m["values"]))]
        self.atoms = _swap(self.atoms, DataTable(rows, [("atom", "Atom of A", "", ""),
                                                        *((f"b{j}", f"B {x}", fmt, "") for j, x in enumerate(b)),
                                                        ("sum", "Sum", fmt, unit)], filter_box=False))


def principal(t):
    """Eigenvalues (largest first), unit axes as columns, isotropic mean and anisotropy of a symmetric 3x3 tensor."""
    w, v = np.linalg.eigh(t)
    w, v = w[::-1], v[:, ::-1]
    return w, v, float(w.mean()), float(np.sqrt(((w[0] - w[1]) ** 2 + (w[1] - w[2]) ** 2 + (w[2] - w[0]) ** 2) / 2))


_PARTS = {"a": "Total α", "p": "Own dipole α_p", "c": "Charge flow α_c"}


class PolarizabilityView(QWidget):
    """Atomic polarisability tensors per partition: a table of atoms (molecule last) and a card of the chosen one."""
    atomsSelected = Signal(list)

    def __init__(self, rows, parent=None):
        super().__init__(parent)
        self.rows = rows
        self.scheme = QComboBox()
        for key in dict.fromkeys((r["scheme"], r["boundary"]) for r in rows):
            self.scheme.addItem(f"{key[0]}, {key[1]} boundary", key)
        self.scheme.setToolTip("How the molecule is split into atoms. Frozen: the atoms' borders of the field-free "
                               "molecule; moving: redrawn in every field. The molecule's total is the same for all.")
        self.part = QComboBox()
        for k, v in _PARTS.items():
            self.part.addItem(v, k)
        self.part.setToolTip("α = α_p + α_c. α_p: the atom's own electrons shifting in the field; α_c: charge flowing "
                             "through the bonds to the neighbours.")
        self.unit = _unit_box(["a.u. (bohr³)", "Å³"], "a.u. (bohr³)", lambda _: self._fill(),
                              "Polarisability is a volume: 1 a.u. = 1 bohr³ = 0.148 Å³.")
        for box in (self.scheme, self.part):
            box.currentIndexChanged.connect(lambda _: self._fill())
        self.table, self.card = QWidget(), QLabel(wordWrap=True, objectName="card")
        self.card.setTextFormat(Qt.RichText)
        self.card.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.card.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.card.setMinimumWidth(260)
        split = QSplitter()
        split.addWidget(_column(self.table, margins=0))
        split.addWidget(self.card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("How easily each atom's electrons are pushed by an electric field (a volume: bigger means "
                            "softer). Select an atom for its tensor; with nothing selected the card shows the molecule."))
        lay.addLayout(_row("Atoms by", self.scheme, "Part", self.part, "Unit", self.unit))
        lay.addWidget(split, 1)
        self._fill()

    def _fill(self):
        key, part, unit = self.scheme.currentData(), self.part.currentData(), self.unit.currentText()
        f = 1 / BOHR3 if unit == "Å³" else 1.0
        atoms = [r for r in self.rows if (r["scheme"], r["boundary"]) == key]
        rows = []
        for r in atoms + [{"label": "Molecule (sum)", "atom": None, "Q": sum(r["Q"] for r in atoms), "_total": True,
                           part: list(np.sum([r[part] for r in atoms], axis=0))}]:
            t = tensor(r[part]) * f
            w, v, iso, aniso = principal(t)
            rows.append({**r, "iso": iso, "aniso": aniso, "_t": t})
        u = "bohr³" if unit != "Å³" else unit
        t = DataTable(rows, [
            ("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            ("Q", "Charge", ".4f", "e", "The atom's charge in this partition."),
            ("iso", "Isotropic", ".3f", u, "Average over all field directions: (αxx + αyy + αzz) / 3."),
            ("aniso", "Anisotropy", ".3f", u, "How much the response depends on the direction; 0 for a sphere.")],
            filter_box=False)
        t.set_bars("iso", signed=False)
        t.select_like(self.table, "atom")
        t.rowsSelected.connect(self._show)
        t.rowsSelected.connect(lambda rs: rs and self.atomsSelected.emit([r["atom"] - 1 for r in rs]))
        self.table, self.molecule = _swap(self.table, t), rows[-1]
        self._show(t.selected())

    def _show(self, rows):
        r = rows[-1] if rows else self.molecule
        w, v, iso, aniso = principal(r["_t"])
        u = "Å³" if self.unit.currentText() == "Å³" else "bohr³"
        n = lambda x, d=3, sign="": f"{round(x, d) + 0:{sign}.{d}f}".replace("-", "−")  # + 0: no "-0.000"
        cell = lambda x: f"<td align=right>&nbsp;&nbsp;{n(x)}</td>"
        grid = "".join(f"<tr><th align=left>{a}</th>{''.join(cell(x) for x in row)}</tr>" for a, row in zip("xyz", r["_t"]))
        axes = "".join(f"<tr><td align=right>{n(x)}</td><td>&nbsp;along ({', '.join(n(c, 2, '+') for c in a)})</td></tr>"
                       for x, a in zip(w, v.T))
        self.card.setText(
            f"<b>{r['label']}</b>, {self.part.currentText()} / {u}"
            f"<table cellspacing=0><tr><th></th>{''.join(f'<th align=right>{a}</th>' for a in 'xyz')}</tr>{grid}</table>"
            f"<p>Isotropic <b>{iso:.3f}</b> {u}, anisotropy {aniso:.3f} {u}</p>"
            f"<p>Principal values and axes:</p><table cellspacing=0>{axes}</table>")


class BondProfileView(QWidget):
    """Laplacian of the density along each bond (or bond path): a list of bonds and the profile of the chosen one."""
    def __init__(self, profiles, labels=None, current=0, parent=None):
        super().__init__(parent)
        self.profiles, lab = profiles, lambda i: (labels or {}).get(i, f"#{i + 1}")
        self.list = QListWidget()
        for d in profiles:
            i, j = d["atoms"]
            self.list.addItem(f"{lab(i)}–{lab(j)}   {d['s'][-1] / ANGSTROM:.3f} Å")
        self.list.setMaximumWidth(180)
        self.list.setToolTip("Bonds; the length is along the line (or path) between the two nuclei.")
        self.plot = Plot(ylabel="Laplacian ∇²ρ / e bohr⁻⁵")
        self.lab = lab
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(self.list)
        lay.addWidget(_plot_panel(self.plot, "Negative: electrons are concentrated there (shared, covalent); "
                                  "positive: depleted (ionic or closed-shell contacts). Near the nuclei the curve "
                                  "runs off the plot.", "laplacian"), 1)
        self.list.currentRowChanged.connect(self.select)
        self.list.setCurrentRow(current)

    def select(self, k):
        d, p = self.profiles[k], self.plot
        i, j = map(self.lab, d["atoms"])
        s, lap = d["s"] / ANGSTROM, d["laplacian"]
        n = len(s)
        inner = slice(n // 5, n - n // 5)  # the valence region: the nuclear cusps would squash the rest to a line
        seen = np.where(np.isfinite(lap), lap, np.nan)
        lo, hi = min(np.nanmin([0, *seen[inner]]), 0), max(np.nanmax([0, *seen[inner]]), 0)
        p.clear()
        p.ylim = (lo - 0.1 * (hi - lo), hi + 0.1 * (hi - lo))
        p.xlabel = f"Distance from {i} {'along the bond path ' if d['rho'] is not None else ''}/ Å"
        p.line(s, lap, tips=[f"{x:.3f} Å from {i}\n∇²ρ {y:.4g} e bohr⁻⁵" for x, y in zip(s, lap)])
        p.rule(y=0)
        p.rule(x=s[0], text=i)
        p.rule(x=s[-1], text=j)
        m = n // 10 + int(np.argmin(np.nan_to_num(seen[n // 10:n - n // 10], nan=np.inf)))  # lowest point between the atoms, away from the cusps
        p.mark(s[m], lap[m], f"lowest {lap[m]:.3g} at {s[m]:.2f} Å")
        if d["bcp"] is not None and d["bcp"] < n:
            p.mark(s[d["bcp"]], lap[d["bcp"]], f"bond critical point {lap[d['bcp']]:.3g}")


class FractalView(QWidget):
    """Fractal dimension of a residual density map against the residual value (Meindl & Henn's plot)."""
    def __init__(self, d, parent=None):
        super().__init__(parent)
        ok = d["df"] > 0  # levels the map never crosses have no dimension (written as 0)
        x, y = d["rho"][ok], d["df"][ok]
        self.plot = p = Plot("Residual density ρ0 / e Å⁻³", "Fractal dimension df")
        p.ylim = (0, 3.0)
        p.line(x, y, dots=True, tips=[f"ρ0 {a:.3f} e Å⁻³\ndf {b:.3f}" for a, b in zip(x, y)])
        p.rule(x=0)
        top = int(np.argmax(y)) if len(y) else None
        if top is not None:
            p.mark(x[top], y[top], f"top {y[top]:.2f}")
        self.summary = QLabel(
            f"Map from {d['rho_min']:.3f} to {d['rho_max']:.3f} e Å⁻³; e_gross {d['e_gross']:.2f} e, "
            f"e_net {d['e_net']:.3f} e." + (f" Highest df {y[top]:.2f} at {x[top]:.2f} e Å⁻³." if top is not None else ""),
            wordWrap=True)
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.summary.setToolTip("e_gross: half the sum of |ρ0| over the map, the residual electrons in all; e_net: the "
                                "plain sum, near 0 when positive and negative residuals balance. Units assume a "
                                "residual map in e Å⁻³.")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note("How rugged the residual map is at each level. Pure noise gives one symmetric parabola "
                            "with its top close to 3 at zero; shoulders, a tilt or a low top point to errors in the "
                            "model or the data."))
        lay.addWidget(_plot_panel(p, self.summary, "fractal"), 1)


def fukui_view(d):
    """Fukui values per atom (results.read_fukui), one part per way of dividing the molecule into atoms."""
    w = FukuiView()
    names = {"hirshfeld": "Hirshfeld", "becke": "Becke", "tfvc": "TFVC", "mbis": "MBIS", "embis": "EMBIS"}
    orbitals = f" HOMO: orbital {d['HOMO']}, LUMO: orbital {d['LUMO']}, counted from 1." if "HOMO" in d and "LUMO" in d else ""
    cols = [("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
            ("f_plus", "f+", ".4f", "", "Share of the LUMO on the atom: large where electrons are taken up (attack by a nucleophile)."),
            ("f_minus", "f−", ".4f", "", "Share of the HOMO on the atom: large where electrons are given away (attack by an electrophile)."),
            ("dual", "Dual descriptor", ".4f", "", "f+ minus f−: positive atoms rather take electrons up, negative ones rather give them away.")]
    for k, rows in d["partitions"].items():
        if rows:
            name = names.get(k, k)
            w.add(AtomValuesView(rows, cols, f"Fukui values summed over each atom ({name} partition).{orbitals} Compare atoms within one partition.",
                                 colour=[("dual", "Dual descriptor"), ("f_plus", "Fukui f+"), ("f_minus", "Fukui f−")], bars=["dual"],
                                 totals=["f_plus", "f_minus"], colour_text="Colour atoms by"), name)
    return w


MAX_DOTS = 20000


def table_view(path):
    """The plain .dat files with a table or plot of their own: Fukui values, NCI scatter points, densities along a line."""
    if re.fullmatch(r".*fukui.*", path.stem):
        return fukui_view(read_fukui(path))
    if path.stem.endswith("_values"):
        (kx, ky), d = read_columns(path)
        d = d[:: len(d) // MAX_DOTS + 1]  # shortcut: at most this many dots, evenly picked: each one is painted singly
        p = Plot("sign(λ2)ρ / e bohr⁻³", "Reduced density gradient", zoomable=True)
        p.line(*d.T, join=False)
        p.rule(x=0)
        return PointsView(p, "Each dot is a grid point. Spikes that reach down to a small gradient are contacts: left (negative) attractive, "
                             "near zero weak, right (positive) repulsive. The wheel zooms, dragging moves, a double-click shows everything.", "nci")
    if re.match(r"(WFN_density|Density)_", path.stem):
        names, d = read_columns(path)
        if [n.upper() for n in names[:3]] != ["X", "Y", "Z"]:
            return None
        x = np.linalg.norm(d[:, :3] - d[0, :3], axis=1) / ANGSTROM
        ends = [f"{e}{int(n) + 1}" for e, n in re.findall(r"_([A-Z][a-z]?)(\d+)", path.stem)]  # the file counts atoms from 0
        whole = path.stem.startswith("WFN")
        p = Plot("Distance along the line / Å", "Density / e bohr⁻³", zoomable=True)
        for k, name in enumerate(names[3:]):
            y = d[:, 3 + k]
            p.line(x, y, "" if whole else name, k, tips=[f"{a:.3f} Å\n{'' if whole else name + ' '}{b:.4g} e bohr⁻³" for a, b in zip(x, y)])
        return PointsView(p, f"The density along the line between {' and '.join(ends)}." if whole else
                          f"The density of {' '.join(ends)} along the line, in each way of dividing the molecule into atoms.", "line")
    return None


def bond_profiles(path):
    """The view of one bond profile file with its siblings of the same run, atoms labelled from the run's log."""
    path = Path(path)
    stem = re.sub(r"_(bondwise_laplacian|bond_path)_\d+_\d+$", r"_\1_", path.stem)
    files = sorted(path.parent.glob(stem + "*_*.dat"), key=lambda p: [int(n) for n in re.findall(r"\d+", p.stem[len(stem):])])
    files = [f for f in files if re.fullmatch(re.escape(stem) + r"\d+_\d+", f.stem)] or [path]
    log = path.parent / "NoSpherA2.log"
    z = bond_elements(read_log(log)) if log.is_file() else {}
    symbols = {v[0]: k for k, v in ELEMENTS.items()}
    labels = {i: f"{symbols.get(n, '')}{i + 1}" for i, n in z.items()}
    return BondProfileView([read_bond_profile(f) for f in files], labels, files.index(path) if path in files else 0)


class ResultTabs(QTabWidget):
    """Tabs of views that passes their selection signals on."""
    atomsSelected = Signal(list)
    pointSelected = Signal(object)
    colourAtomsRequested = Signal(object, str)
    vectorsRequested = Signal(object, object, str)
    outputRequested = Signal(object)

    def add(self, view, title):
        if hasattr(view, "colourAtomsRequested"):
            view.colourAtomsRequested.connect(lambda v, *_: v is not None and self._one_colouring(view))
        for name in ("atomsSelected", "pointSelected", "colourAtomsRequested", "vectorsRequested", "outputRequested"):
            if hasattr(view, name):
                getattr(view, name).connect(getattr(self, name))
        self.addTab(view, title)
        return view

    def _one_colouring(self, view):
        """The atoms have one colour each: the tick box of another part goes off, without asking for anything."""
        for i in range(self.count()):
            box = getattr(self.widget(i), "colour", None)
            if box is not None and self.widget(i) is not view:
                with QSignalBlocker(box):
                    box.setChecked(False)


class FukuiView(ResultTabs):
    """One part per partition; a class of its own for F1."""


class PointsView(QWidget):
    """A plot of the plain columns of a .dat file, under its explanation."""
    def __init__(self, plot, note, name):
        super().__init__()
        self.plot = plot
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_plot_panel(plot, note, name))


class RefinementView(ResultTabs):
    """What to look at in the model a HAR ended with, beside the one it started from, and the log of its rounds."""
    def __init__(self, log, cif, before, parent=None):
        super().__init__(parent)
        from .refcheck import compare
        self.table = DataTable(compare(cif, before if before.is_file() else None), [
            ("what", "What", "", "", "Read from the CIF. Select a line for what it means."),
            ("before", "Before", "", "", "In the CIF the refinement started from."), ("value", "Now", "", "", "In the refined CIF."),
            ("usual", "Usually", "", "", "What a good refinement of good data gives."),
            ("atoms", "Look at", "", "", "The atoms or bonds that stand out, the worst first; select the line to mark them in the 3D view.")],
            filter_box=False)
        self.help = _note(self.NOTE)
        self.table.rowsSelected.connect(self._picked)
        self.add(_column(self.table, self.help), "What to look at")
        rounds = QPlainTextEdit(read_log(log), readOnly=True, objectName="commandPreview")
        rounds.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.add(rounds, "Rounds")

    NOTE = "No line decides alone: a wrong structure can pass all of them. Select a line for what it means."

    def _picked(self, rows):
        self.help.setText(rows[0]["help"] if rows else self.NOTE)
        self.atomsSelected.emit(sorted({a for r in rows for a in r["_atoms"]}))


class CompareView(QWidget):
    """HAR of one structure with one setting changed at a time (olex2.compare): a line for each."""
    def __init__(self, rows, parent=None):
        super().__init__(parent)
        for r in rows:
            r |= {k: 100 * r[k] for k in ("r1", "wr2") if k in r}
        self.table = DataTable(rows, [
            ("setting", "Setting", "", "", "The first line is the refinement of step 1; each other line changes this one setting."),
            ("r1", "R1", ".2f", "%", "Of the reflections above 2σ."), ("wr2", "wR2", ".2f", "%", "Of all reflections, with the same weights in every line."),
            ("peak", "Peak", ".2f", "e/Å³", "Highest residual density."), ("hole", "Hole", ".2f", "e/Å³", "Lowest residual density."),
            ("xh", "X–H off", ".3f", "Å", "Mean of the refined X–H distances minus those of neutron diffraction: 0 is best. Empty when hydrogen atoms ride."),
            ("xh_ci", "±", ".3f", "Å", "95 % interval of that mean, from the spread of the distances."), ("xh_n", "X–H", "d", "", "How many distances were refined."),
            ("rounds", "Rounds", "d", "", "Until the atoms stayed."), ("note", "", "", "", "")], filter_box=False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(self.table, 1)
        lay.addWidget(_note("A lower wR2 means a better fit to these data, not a better density in general: look for settings that agree. "
                            "The files of every setting are in the Project list."))


def log_labels(log, basins=None):
    """0-based atom -> "C2" from the QTAIM basin labels (counted from 0) or the -topology table (counted from 1)."""
    if basins and basins.get("qtaim"):
        return {_atoms(r["label"], 0)[0]: _plus_one(r["label"]) for r in _nuclear(basins["qtaim"])}
    return {int(n) - 1: e + n for e, n in re.findall(r"attractor .*\s([A-Z][a-z]?)(\d+)\s+[\d.]+\s*$", log, re.M)}


class FrequenciesView(QWidget):
    """Harmonic modes of a <stem>.freq.molden: a table; the selected mode's displacements as arrows in the 3D view."""
    vectorsRequested = Signal(object, object, str)  # (None, None, "") removes the arrows
    animateRequested = Signal(object, str)  # the selected mode's displacement vectors and its title: the 3D view moves the atoms

    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.animate = QPushButton("Animate…", accessibleName="Animate the selected mode", enabled=False, toolTip=(
            "The atoms of the 3D view moving along the selected mode, to watch and to save as an animation"))
        self.animate.clicked.connect(self._animate)
        rows = [{"mode": k + 1, "freq": f, "kind": "imaginary" if f < 0 else ""} for k, f in enumerate(d["freq"])]
        self.table = DataTable(rows, [("mode", "Mode", "d", "", "Numbered from the lowest frequency."),
                                      ("freq", "Frequency", ".1f", "cm⁻¹", "Harmonic wavenumber. A negative number is an "
                                       "imaginary frequency: along that mode the structure is not a minimum."),
                                      ("kind", "", "", "", "")], filter_box=False)
        self.table.rowsSelected.connect(self._mode)
        n = sum(f < 0 for f in d["freq"])
        note = "A single atom has no vibrations." if not rows else \
            (f"{len(rows)} vibrations of {len(d['symbols'])} atoms. Select a mode: arrows in the 3D view show how "
             "each atom moves. " + (f"{n} imaginary frequenc{'y' if n == 1 else 'ies'}: not a minimum."
                                    if n else "All frequencies are real: a minimum."))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(_note(note))
        lay.addWidget(self.table, 1)
        lay.addWidget(self.animate, 0, Qt.AlignLeft)

    def _animate(self):
        if rows := self.table.selected():
            k = rows[0]["mode"] - 1
            self.animateRequested.emit(self.d["modes"][k], f"Mode {k + 1}: {self.d['freq'][k]:.1f} cm⁻¹")

    def _mode(self, rows):
        self.animate.setEnabled(bool(rows))
        if not rows:
            return self.vectorsRequested.emit(None, None, "")
        k = rows[0]["mode"] - 1
        self.vectorsRequested.emit(self.d["xyz"], self.d["modes"][k], f"Mode {k + 1}: {self.d['freq'][k]:.1f} cm⁻¹")


def view_for(output: dict) -> QWidget | None:
    """The view for one classify_outputs entry, or None when there is nothing to show as a table or plot."""
    kind, path = output["kind"], Path(output["path"])
    from .xcw_monitor import XcwMonitor, is_xcw_log
    if output.get("view") == "xcw_lambda" or kind == "log" and is_xcw_log(path):
        kind = "xcw"
    if kind == "xcw":  # an XCW fit's SCF.log or run log: the lambda scan (xcw.json's view "xcw_lambda")
        return XcwMonitor(path.parent, None if path.name == "SCF.log" else path, output.get("settings"), output.get("cif"),
                          output.get("since"), excited=bool(output.get("excited")))
    if kind == "nbo":
        d = read_nbo(path)
        w = ResultTabs()
        if d["npa"]:
            w.add(ChargesView(d["npa"]), "Charges")
        w.add(NboView(d), "Orbitals")
        return w
    if kind == "salted_distance":
        return salted_distance_view(read_salted_distance(path))
    if kind == "fingerprint":
        return FingerprintView(*read_fingerprint(path), read_face_values(path))
    if kind == "frequencies":
        from .results import read_freq_molden
        return FrequenciesView(read_freq_molden(path))
    if kind == "reaction":
        from .reaction_view import PathView
        return PathView(path)
    if kind == "scan":
        from .reaction_view import ScanView
        return ScanView(path)
    if kind == "table":
        try:
            return table_view(path)
        except (OSError, ValueError):  # another program's file under such a name: it opens as its text
            return None
    if kind == "tsc":
        return TscView(path, output.get("cif"))
    if kind == "charges":
        return xyzq_view(read_xyzq(path)) if path.suffix.lower() == ".xyzq" else partition_view(read_partition_log(read_log(path)))
    if kind == "bond_indices":
        return BondIndicesView(parse_rgbi(read_log(path)))
    if kind == "eqc":
        return EqcView(parse_eqc(read_log(path)), output.get("fragments", ()), output.get("atoms", ()), path.parent)
    if kind == "pio":
        return PioView(parse_pio(read_log(path)), path.parent)
    if kind == "igmh":
        return IgmhView(parse_igmh(read_log(path)), path.parent)
    if kind == "pda":
        from .results import read_pda
        return PdaView(read_pda(path))
    if kind == "scf":  # NoSpherA2_OCC.log: the iterations of a DUSK SCF
        from nosgui.dusk import ConvergencePlot, parse_scf_log
        r, w = parse_scf_log(read_log(path)), ConvergencePlot()
        w.set_data(r["iterations"], r["converged"])
        return w
    if kind == "interaction":
        return InteractionView(pair_energies_for(path))  # the JSON beside the table when there is one
    if kind == "polarizability":
        return PolarizabilityView(read_polarizabilities(path))
    if kind == "bond_profile":
        return bond_profiles(path)
    if kind == "fractal":
        return FractalView(read_fractal(path))
    if kind == "critical_points":
        return CriticalPointsView(read_topology_json(path), json_labels(path))
    if kind == "basins":
        w, labels, cps = ResultTabs(), json_labels(path), read_topology_json(path)
        if cps:
            w.add(CriticalPointsView(cps, labels), "Critical points")
        w.add(BasinsView(read_basins_json(path), labels), "Basins")
        return w
    if kind == "log" and path.name.endswith("_compare.log") and (data := path.with_suffix(".json")).is_file():
        return CompareView(json.loads(data.read_text(encoding="utf-8")))
    if kind == "log" and path.name.endswith("_har.log") and (cif := path.with_suffix(".cif")).is_file():
        return RefinementView(path, cif, path.with_name("source.cif"))
    if kind == "log":
        log = read_log(path)
        (cps, cps_src), (basins, basins_src) = critical_points_for([output]), basins_for([output])  # the JSON when written
        npa, dipoles, pair, ibo = parse_npa(log), parse_dipoles(log), parse_pair_energy(log), parse_ibo(log)
        rings, fields, forces = parse_rings(log), parse_fields(log), parse_force_constants(log)
        if not (cps or basins["qtaim"] or basins["eli"] or npa or dipoles or pair or ibo["orbitals"] or rings["rings"] or fields["nuclei"] or forces["bonds"]):
            return None
        json_src = next((p for p in (cps_src, basins_src) if p and p.suffix == ".json"), None)
        w, labels = ResultTabs(), json_labels(json_src) if json_src else log_labels(log, basins)
        if npa:
            w.add(ChargesView(npa), "Natural charges")
        if dipoles:
            w.add(dipoles_view(dipoles), "Atomic dipoles")
        if pair:
            w.add(PairEnergyView(pair), "Interaction energy")
        if ibo["orbitals"]:  # NoSpherA2 writes <wavefunction stem>_IBO_<n>.cube beside the wavefunction the log read
            wfn = output.get("wfn") or (m := re.search(r'^Reading:\s+"(.+)" done', log, re.M)) and path.parent / m[1]  # a job knows it
            cubes = {n: max(hits, key=lambda p: p.stat().st_mtime) for n in ibo["drawn"]
                     if wfn and (hits := [p for p in wfn.parent.glob(f"*_IBO_{n}.cube*") if p.name.startswith(f"{wfn.stem}_IBO_")])}
            w.add(IboView(ibo, cubes), "Intrinsic bond orbitals")
            w.add(AtomValuesView(ibo["charges"], [
                ("label", "Atom", "", "", "Element and number, as labelled in the 3D view."),
                ("charge", "IAO charge", ".4f", "e", "Nuclear charge minus the electrons in the atom's intrinsic atomic "
                                                     "orbitals; negative means the atom gained electrons.")],
                "Intrinsic atomic charges: the electrons shared out over the atoms' intrinsic atomic orbitals.",
                colour=[("charge", "IAO charge / e")], bars=["charge"], totals=["charge"]), "IAO charges")
        parts = [(CriticalPointsView(cps, labels), "Critical points")] if cps else []
        if basins["qtaim"] or basins["eli"]:  # a QTAIM or ELI-D report is about its basins: they come first
            parts.insert(0 if path.suffix in (".qtaim_log", ".eli_log") else 1, (BasinsView(basins, labels), "Basins"))
        parts += [(RingsView(rings), "Rings")] if rings["rings"] else []
        parts += [(FieldsView(fields), "Potential and field")] if fields["nuclei"] else []
        parts += [(ForceConstantsView(forces), "Force constants")] if forces["bonds"] else []
        for part in parts:
            w.add(*part)
        return w
    return None


def sc_hashed(scatterers):
    """True for SCATTERER_IDS entries (32 hex digits) rather than labels."""
    return bool(scatterers) and all(re.fullmatch(r"[0-9a-f]{32}", x) for x in scatterers)
