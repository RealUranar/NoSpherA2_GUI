"""Results of a reaction path, a search for transition states or an energy scan (reaction.read_path, read_scan): energy
profile, routes, table of transition states. What is chosen appears in the 3D view, through the signals only."""
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSplitter, QToolTip, QVBoxLayout, QWidget

from nosgui import reaction as R
from nosgui.views import HARTREE, DataTable, Plot, _note, _Plot, _plot_panel, _row, _unit_box, nice_ticks, plot_colours, tick_text

UNITS = ["kcal/mol", "kJ/mol"]
NAMES = {"min": ("M", "Minimum"), "ts": ("TS", "Transition state")}
SLOT = 58  # px a level needs, so that the words of two neighbours do not touch


def number(v):
    return "0.0" if (s := f"{v:.1f}") == "-0.0" else s.replace("-", "−")


class EnergyProfile(_Plot):
    """The energies along a route as levels, dashed lines between them. A click, or the arrow keys, chooses one."""
    chosen = Signal(str, int)  # "min" or "ts", its number in the file

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Energy profile")
        self.levels, self.ylabel, self.at, self.hits = [], "", None, []
        self.setMinimumHeight(190)

    def set_data(self, levels, ylabel):
        """levels: [(kind, index, energy in the unit of ylabel or None)]; the level chosen stays so while it is on the route."""
        was = self.levels[self.at][:2] if self.at is not None else None
        self.levels, self.ylabel = levels, ylabel
        self.at = next((i for i, x in enumerate(levels) if x[:2] == was), None)
        self.setMinimumWidth(max(320, 80 + SLOT * len(levels)))
        self.setAccessibleDescription(", ".join(f"{self.name(x)} {'not computed' if x[2] is None else number(x[2])}" for x in levels) + f" ({ylabel})")
        self.update()

    @staticmethod
    def name(level):
        return f"{NAMES[level[0]][0]}{level[1] + 1}"

    def mark(self, kind, k):
        """The level of a structure chosen elsewhere (none when it is not on this route)."""
        self.at = next((i for i, x in enumerate(self.levels) if x[:2] == (kind, k)), None)
        self.update()

    def _choose(self, i):
        self.at = i
        self.update()
        self.chosen.emit(*self.levels[i][:2])

    def _frame(self):
        """(axes rect, energy -> y, x of the middle of level i, half a level's width, ticks and their step)."""
        fm, e = self.fontMetrics(), [x[2] for x in self.levels if x[2] is not None] or [0.0]
        lo, hi = min(*e, 0.0), max(*e, 0.0)
        h, words = max(self.height() - fm.height() - 16, 40), 2 * fm.height() + 14
        pad = (hi - lo or 1.0) * words / max(h - 2 * words, 20)  # room for two lines of words above and below the outermost levels
        lo, hi = lo - pad, hi + pad
        ticks, step = nice_ticks(lo, hi, max(2, h // 50))
        left = 14 + fm.height() + max(fm.horizontalAdvance(tick_text(v, step)) for v in ticks or [0])
        r = QRectF(left, 8, max(self.width() - left - 12, 40), h)
        slot = r.width() / max(len(self.levels), 1)
        return r, (lambda v: r.bottom() - (v - lo) / (hi - lo) * r.height()), (lambda i: r.left() + (i + 0.5) * slot), \
            min(0.36 * slot, 60), ticks, step

    def paintEvent(self, e):
        p, c, fm = QPainter(self), plot_colours(self), self.fontMetrics()
        p.setRenderHint(QPainter.Antialiasing)
        r, y, x, w, ticks, step = self._frame()
        p.fillRect(r, c["surface"])
        for v in ticks:
            p.setPen(QPen(c["divider"], 1, Qt.DotLine))
            p.drawLine(QPointF(r.left(), y(v)), QPointF(r.right(), y(v)))
            p.setPen(c["text_muted"])
            s = tick_text(v, step)
            p.drawText(QPointF(r.left() - 6 - fm.horizontalAdvance(s), y(v) + fm.ascent() / 2 - 1), s)
        p.setPen(c["text"])
        p.save()
        p.translate(4, r.center().y())
        p.rotate(-90)
        p.drawText(QRectF(-r.height() / 2, 0, r.height(), fm.height() + 2), Qt.AlignCenter, self.ylabel)
        p.restore()
        p.drawRect(r)
        known = [i for i, l in enumerate(self.levels) if l[2] is not None]
        p.setPen(QPen(c["text_muted"], 1.5, Qt.DashLine))
        for i, j in zip(known, known[1:]):
            p.drawLine(QPointF(x(i) + w, y(self.levels[i][2])), QPointF(x(j) - w, y(self.levels[j][2])))
        self.hits = []
        for i in known:
            kind, _, v = level = self.levels[i]
            above, at = kind == "ts", y(v)
            words = QRectF(x(i) - SLOT, at - 2 * fm.height() - 6 if above else at + 5, 2 * SLOT, 2 * fm.height())
            if i == self.at:
                box = QRectF(x(i) - w - 5, words.top() - 1 if above else at - 6, 2 * w + 10, 2 * fm.height() + 12)
                p.setPen(Qt.NoPen)
                p.setBrush(c["divider"])
                p.drawRoundedRect(box, 5, 5)
                p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c["warning" if above else "accent"], 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x(i) - w, at), QPointF(x(i) + w, at))
            p.setPen(c["text"])
            p.drawText(words, Qt.AlignHCenter | Qt.AlignTop, f"{self.name(level)}\n{number(v)}")
            self.hits.append((i, QRectF(x(i) - w - 5, min(words.top(), at - 6), 2 * w + 10, 2 * fm.height() + 12)))
        p.setPen(c["text_muted"])
        p.drawText(QRectF(r.left(), r.bottom() + 4, r.width(), fm.height() + 4), Qt.AlignCenter, "along the reaction")
        if self.hasFocus():
            p.setPen(QPen(c["accent"], 1))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def _hit(self, pos):
        return next((i for i, box in self.hits if box.contains(pos)), None)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if e.button() == Qt.LeftButton and (i := self._hit(e.position())) is not None:
            self._choose(i)

    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        self.setCursor(Qt.ArrowCursor if i is None else Qt.PointingHandCursor)
        if i is None:
            return QToolTip.hideText()
        kind, k, v = self.levels[i]
        QToolTip.showText(e.globalPosition().toPoint(), f"{NAMES[kind][1]} {self.name(self.levels[i])}: {number(v)} {self.ylabel.split(' / ')[-1]} above "
                                                        "M1\nClick to see it in the 3D view", self)

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if step is None or not self.levels:
            return super().keyPressEvent(e)
        self._choose(min(max((-1 if self.at is None else self.at) + step, 0), len(self.levels) - 1))


class _ReactionView(QWidget):
    """What path and scan share: the structure chosen goes to the 3D view, with a transition state's mode as arrows."""
    geometryRequested = Signal(object, object, str)  # atomic numbers, xyz (bohr), what it is
    vectorsRequested = Signal(object, object, str)   # (None, None, "") removes the arrows
    animateRequested = Signal(object, str)           # the displacement vectors of a mode and its title
    pathRequested = Signal(object, str)              # structures (bohr) to play one after another, and their title

    def _button(self, text, tip, slot):
        b = QPushButton(text, toolTip=tip)
        b.clicked.connect(slot)
        return b

    def _unit(self, box):
        """HARTREE[unit], and the unit."""
        return HARTREE[box.currentText()], box.currentText()


class PathView(_ReactionView):
    """<stem>.path.json: the profile of a route, the routes to choose from, a table of all transition states."""
    outputRequested = Signal(object)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path, self.d = Path(path), R.read_path(path)
        self.now, self.routes, d = None, R.routes(self.d), self.d
        self.route = QComboBox(accessibleName="Route", toolTip="The routes found, the one with the lowest barrier first." if d["routes"] else
                               "Every transition state with the minima on its two sides.")
        self.route.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # a long route is cut, not the view widened
        self.kind = QComboBox(accessibleName="Kind of energy", toolTip="ΔE: electronic energies. ΔG: free energies, with the vibrations, from the "
                                                                       f"frequency runs (harmonic, ideal gas at 1 atm, {d['temperature']:g} K).")
        self.kind.addItem("ΔE", False)
        if R.energy(d, d["minima"][0], True) is not None:
            self.kind.addItem("ΔG", True)
        self.unit = _unit_box(UNITS, UNITS[0], self._fill)
        self.profile = EnergyProfile()
        self.profile.chosen.connect(self.show_structure)
        self.table = QWidget()
        first = R.shown(d)
        self.every = QPushButton(f"Show all {len(d['transition_states'])}", checkable=True, visible=len(first) < len(d["transition_states"]),
                                 toolTip="Also the transition states the search leaves out: mirror images, equivalent atoms, and those not on the way.")
        self.every.toggled.connect(self._keep)
        images = [m["xyz"] for m in d["images"]]
        self.play = self._button("Animate path…", "The atoms of the 3D view moving along the best route, there and back, to watch and to save as an animation",
                                 lambda: self._play(images))
        self.play.setVisible(len(images) > 1)
        self.mode = self._button("Animate mode…", "The selected transition state moving along its imaginary vibration: the reaction itself", self._mode)
        self.vibrations = self._button("Vibrations", "The table of all vibrations of the selected structure", self._vibrations)
        self.route.currentIndexChanged.connect(self._route)
        self.route.activated.connect(lambda i: d["routes"] or self.show_structure("ts", self.routes[i][0]["saddle"]))
        self.kind.currentIndexChanged.connect(self._fill)
        self.split = QSplitter(Qt.Vertical, childrenCollapsible=False)
        self.split.addWidget(_plot_panel(self.profile, f"{d['method'].upper()}/{d['basis']}. {R.summary(d)}.", "energy_profile"))
        low = QWidget()
        self.low = QVBoxLayout(low)
        self.low.setContentsMargins(6, 0, 6, 6)
        self.low.addWidget(self.table)
        self.low.addLayout(_row(self.every, self.play, self.mode, self.vibrations))
        self.split.addWidget(low)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(6, 0, 6, 0)
        row.addWidget(QLabel("Route" if d["routes"] else "Step"))
        row.addWidget(self.route, 1)
        row.addWidget(self.kind)
        row.addWidget(self.unit)
        lay.addLayout(row)
        lay.addWidget(self.split, 1)
        self._fill()
        self._buttons()

    def _fill(self, *_):
        d, free, (f, unit) = self.d, self.kind.currentData(), self._unit(self.unit)
        rows = [{**r, **{k: None if r[k] is None else r[k] * f for k in ("barrier", "reaction")}} for r in R.transitions(d, free)]
        old, sym = self.table, "G" if free else "E"
        self.table = DataTable(rows, [
            ("name", "TS", "", "", "The transition state, and the minima on its two sides."),
            ("barrier", f"Barrier Δ{sym}‡", ".1f", unit, "The transition state above the minimum it leads from."),
            ("reaction", f"Reaction Δ{sym}", ".1f", unit, "The minimum behind it less the minimum before it."),
            ("change", "What happens", "", "", "Bonds formed and broken on the way. Without any: a rotation or another change of shape."),
            ("imag", "Imaginary mode", ".0f", "cm⁻¹", "Frequency of the motion over the barrier. Empty: no frequencies were computed, so nothing "
                                                 "proves that this is a transition state.")], filter_box=False)
        self.table.setMinimumHeight(110)
        self.table.view.setSelectionMode(self.table.view.SelectionMode.SingleSelection)
        for r in rows:
            r["_text"] = {k: number(r[k]) for k in ("barrier", "reaction") if r[k] is not None}
            if r["count"] is not None and r["count"] != 1:  # a proven transition state has exactly one
                r["_text"]["imag"] = f"{r['count']} imaginary"
        self.table.set_rows(rows)
        for c, w in enumerate((104, 94, 94, 190, 100)):
            self.table.view.setColumnWidth(c, w)
        self.low.replaceWidget(old, self.table)
        old.hide()
        old.deleteLater()
        self._keep()
        if self.now and self.now[0] == "ts":
            self._row_of(self.now[1])
        self.table.rowsSelected.connect(lambda rows: rows and self.show_structure("ts", rows[0]["ts"]))
        with QSignalBlocker(self.route):
            i = max(self.route.currentIndex(), 0)
            self.route.clear()
            for n, steps in enumerate(self.routes):
                t = R.top(lv := R.levels(d, steps, free))
                unknown = any(x[0] == "ts" and x[2] is None for x in lv)  # the barrier may be this one's
                over = " → ".join(EnergyProfile.name(x) for x in (lv if len(lv) < 6 else [lv[0], *(x for x in lv if x[0] == "ts"), lv[-1]]))
                self.route.addItem((f"{n + 1}: " if d["routes"] else "") + over + (f", Δ{sym} not computed" if unknown else f", {number(t[2] * f)}" if t else ", no barrier"))
            self.route.setCurrentIndex(i)
        self.route.view().setMinimumWidth(self.route.view().sizeHintForColumn(0) + 24)  # the list wider than the box: whole routes
        self.route.setEnabled(len(self.routes) > 1)
        self._route()

    def _keep(self, *_):
        self.table.set_keep(None if self.every.isChecked() else lambda r: r["first"])

    def _route(self, *_):
        i, free, (f, unit) = self.route.currentIndex(), self.kind.currentData(), self._unit(self.unit)
        lv = R.levels(self.d, self.routes[i] if self.routes else [], free)
        self.profile.set_data([(a, k, None if e is None else e * f) for a, k, e in lv], (f"ΔG({self.d['temperature']:.0f} K)" if free else "ΔE") + f" / {unit}")
        if self.now:
            self.profile.mark(*self.now)

    def _row_of(self, k):
        """Selects a transition state's row (all rows shown when it is one of those left out)."""
        if k not in R.shown(self.d):
            self.every.setChecked(True)
        i = next(i for i, r in enumerate(self.table.visible_rows()) if r["ts"] == k)
        with QSignalBlocker(self.table):
            self.table.select_row(i)

    def start(self):
        """The start structure in the 3D view, once the host listens."""
        self.show_structure("min", 0)

    def _item(self):
        kind, k = self.now
        return self.d["minima" if kind == "min" else "transition_states"][k]

    def show_structure(self, kind, k):
        """A minimum or transition state in the 3D view, marked in the profile and the table."""
        if self.now == (kind, k) and kind == "min":
            return
        self.now, name = (kind, k), f"{NAMES[kind][1]} {EnergyProfile.name((kind, k))}"
        t = self._item()
        self.geometryRequested.emit(self.d["z"], t["xyz"], name)
        v = R.imaginary_mode(self.path, t) if kind == "ts" else None
        self.vectorsRequested.emit(*((t["xyz"], v, f"{name}: imaginary mode") if v is not None else (None, None, "")))
        self.profile.mark(kind, k)
        if kind == "ts":
            self._row_of(k)
            if self.profile.at is None and (i := next((i for i, r in enumerate(self.routes) if any(s["saddle"] == k for s in r)), None)) is not None:
                self.route.setCurrentIndex(i)  # a route that goes over it
        else:
            with QSignalBlocker(self.table):
                self.table.view.clearSelection()
        self._buttons()

    def _buttons(self):
        t = self._item() if self.now else {}
        self.mode.setEnabled(bool(self.now) and self.now[0] == "ts" and R.imaginary_mode(self.path, t) is not None)
        self.vibrations.setEnabled(bool(t.get("freq")) and self._freq_file(t).is_file())

    def _freq_file(self, t):
        return self.path.with_name(Path(t["freq"]).name)

    def _mode(self):
        t = self._item()
        f = t.get("imaginary_frequency")
        self.geometryRequested.emit(self.d["z"], t["xyz"], "")  # another structure may be shown by now
        self.animateRequested.emit(R.imaginary_mode(self.path, t), f"TS{self.now[1] + 1}" + (f", {f:.0f} cm⁻¹" if f is not None else ""))

    def _vibrations(self):
        t = self._item()
        self.geometryRequested.emit(self.d["z"], t["xyz"], "")
        self.outputRequested.emit({"kind": "frequencies", "path": self._freq_file(t),
                                   "label": f"Vibrations of {NAMES[self.now[0]][1].lower()} {EnergyProfile.name(self.now)}"})

    def _play(self, images):
        self.vectorsRequested.emit(None, None, "")
        self.geometryRequested.emit(self.d["z"], images[0], "Start of the path")
        self.pathRequested.emit(images, "Reaction path")

    def sizeHint(self):
        return QSize(640, 460)


class ScanView(_ReactionView):
    """<stem>.scan.json: the energy against the scanned distance, angle or dihedral; a click shows that point's structure."""
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.d = d = R.read_scan(path)
        self.at, self.turns = None, sum(R.turning_points(d), [])  # the tops of the barriers and the minima are always marked
        self.unit = _unit_box(UNITS, UNITS[0], self._fill)
        what = {2: "Distance", 3: "Angle", 4: "Dihedral"}[len(d["scan_atoms"])]
        self.plot = Plot(f"{what} {R.names(d, d['scan_atoms'])} / {'Å' if d['unit'] == 'angstrom' else '°'}")
        self.plot.setAccessibleName("Energy along the scan")
        self.plot.clicked.connect(lambda _, i: self.show_point(i))
        play = self._button("Animate scan…", "The atoms of the 3D view moving along the scan, there and back, to watch and to save as an animation", self._play)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        row = _row("Unit", self.unit, play)
        row.setContentsMargins(6, 0, 6, 0)
        lay.addLayout(row)
        lay.addWidget(_plot_panel(self.plot, _note(f"{R.scan_summary(d)} Click a point to see its structure."), "scan"), 1)
        self._fill()

    def _fill(self, *_):
        d, p, (f, unit) = self.d, self.plot, self._unit(self.unit)
        low = min(d["energies"])
        y = [(e - low) * f for e in d["energies"]]
        p.clear()
        p.ylabel, p.ylim = f"ΔE / {unit}", (-0.5 * max(y), 1.5 * max(y))  # room for the numbers at the tops and the minima
        p.line(d["values"], y, dots=True, tips=[f"{p.xlabel.split(' / ')[0]} {v:.4g}\n{number(e)} {unit}" + ("" if ok else "\nnot converged")
                                                for v, e, ok in zip(d["values"], y, d["converged"])])
        if self.at is not None:
            p.mark(d["values"][self.at], y[self.at], number(y[self.at]))
        for i in self.turns:
            if i != self.at:
                p.mark(d["values"][i], y[i], number(y[i]))

    def start(self):
        self.show_point(0)

    def show_point(self, i):
        self.at = i
        self._fill()
        self.geometryRequested.emit(self.d["z"], self.d["xyz"][i], f"Point {i + 1} of the scan")

    def _play(self):
        self.geometryRequested.emit(self.d["z"], self.d["xyz"][0], "Start of the scan")
        self.pathRequested.emit(self.d["xyz"], "Energy scan")
