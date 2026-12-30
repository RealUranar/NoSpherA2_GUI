"""The "Compare parts" table: two parts of a disordered site side by side (disorder.py does the work). It asks the window
to run what is missing and reads the files the runs leave beside each part's wavefunction."""
import numpy as np
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from nosgui import crystal as X, disorder as D, source
from nosgui.results import read_xyzq
from nosgui.views import DataTable, _note

NONE = "Colours as they are"
WAVEFUNCTIONS = "Wavefunctions (*.gbw *.fchk *.fch *.wfx *.wfn *.molden)"


class DisorderView(QWidget):
    atomsSelected = Signal(list)
    colourAtomsRequested = Signal(object, str, bool)
    partsMarked = Signal(object, object)  # (pairs of atoms to join by lines, a molecule to lay over) or (None, None)
    disorderRunRequested = Signal(object)  # chains of jobs (disorder.jobs)
    outputRequested = Signal(dict)  # the density difference, for the 3D view
    taskRequested = Signal(str, dict)  # (task, what to carry into it)

    def __init__(self, cif, dll=None, parent=None):
        super().__init__(parent)
        self.c, self.dll = X.read_crystal(cif), dll
        self.choices = [(p, n) for p, n in X.part_choices(self.c) if len(X.sites(self.c)[D.locate(self.c, p)[0]]) > 1]
        if len(self.choices) < 2:
            raise ValueError("it has no site with two disorder parts to compare")
        self.own, self.cmp, self.colours, self.wfns = {}, None, {}, ("", "")
        self.kelvin = D.temperature(self.c)
        self.a, self.b = QComboBox(accessibleName="First part"), QComboBox(accessibleName="Second part")
        self.a.addItems([n for _, n in self.choices])
        self.colour = QComboBox(accessibleName="Colour the atoms by")
        self.colour.setToolTip("Colours the atoms in the 3D view by a value of this comparison; show “all parts” to see both.")
        self.lines = QCheckBox("Join matching atoms")
        self.lines.setToolTip("A dashed line in the 3D view from each atom to the one that stands in for it")
        self.over = QCheckBox("Lay second over first")
        top = QHBoxLayout()
        for w in (QLabel("Compare"), self.a, QLabel("with"), self.b, QLabel("Colour by"), self.colour):
            top.addWidget(w, isinstance(w, QComboBox))

        self.method, self.basis = QComboBox(accessibleName="Method"), QComboBox(accessibleName="Basis set")
        for box, items in ((self.method, source.DUSK_METHODS), (self.basis, source.DUSK_BASES)):
            for label, value in items:
                box.addItem(label, value)
        self.charge = QSpinBox(minimum=-20, maximum=20, prefix="charge ", accessibleName="Charge")
        self.mult = QSpinBox(minimum=1, maximum=20, prefix="multiplicity ", accessibleName="Spin multiplicity")
        self.points = QCheckBox("bond critical points")
        self.points.setToolTip("Also the density at the bond critical points of both parts, in the table of bonds")
        self.run = QPushButton("Calculate both parts")
        self.run.setToolTip("DUSK calculates each part as a whole molecule at its place in the crystal; then its MBIS charges and\n"
                            "the difference of the two densities. A wavefunction that is already there is used again.")
        self.files = QPushButton("Use my own wavefunctions…")
        self.files.setToolTip("One wavefunction file per part, calculated at the crystal's coordinates (for example with ORCA)")
        self.dusk = QPushButton("Use DUSK instead", visible=False)
        self.dusk.setToolTip("Puts your own wavefunctions aside: DUSK calculates both parts with the method and basis set chosen here")
        self.diff = QPushButton("Show density difference")
        self.diff.setToolTip("Second part minus first, on one grid. Most of it is the atoms' movement, not a change of their bonding.")
        self.tsc = QPushButton("Form factors…")
        self.tsc.setToolTip("Opens the form-factor task with one wavefunction per part filled in, for a refinement (HAR) with disorder")
        calc, act, draw = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()  # short rows: the Results pane is about 550 pixels wide
        for row, ws in ((calc, (self.dusk, self.method, self.basis, self.charge, self.mult, self.points)),
                        (act, (self.run, self.diff, self.tsc, self.files)), (draw, (self.lines, self.over))):
            for w in ws:
                row.addWidget(w, isinstance(w, QComboBox))
        for box in (self.a, self.b, self.colour, self.method, self.basis):  # as wide as there is room, not as their longest entry
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(6)
        act.addStretch(1)
        self.state = _note("")
        self.tabs = QTabWidget()
        corner = QWidget()  # beside the tabs: takes no height from the tables
        draw.setContentsMargins(0, 0, 0, 0)
        corner.setLayout(draw)
        self.tabs.setCornerWidget(corner)
        self.overview = QWidget()
        self.grid = QGridLayout(self.overview)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addLayout(calc)
        lay.addLayout(act)
        lay.addWidget(self.state)
        lay.addWidget(self.tabs, 1)

        self.a.currentIndexChanged.connect(self._fill_second)
        self.b.currentIndexChanged.connect(lambda _: self.refresh())
        for box in (self.method, self.basis):
            box.currentIndexChanged.connect(lambda _: self.refresh())
        for box in (self.charge, self.mult):
            box.valueChanged.connect(lambda _: self.refresh())
        self.colour.currentIndexChanged.connect(lambda _: self._colour())
        self.lines.toggled.connect(lambda on: (on and self.over.setChecked(False), self._mark()))
        self.over.toggled.connect(lambda on: (on and self.lines.setChecked(False), self._mark()))
        self.run.clicked.connect(self._run)
        self.files.clicked.connect(self._files)
        self.dusk.clicked.connect(lambda: self.use_files({}))
        self.diff.clicked.connect(self._show_difference)
        self.tsc.clicked.connect(self._form_factors)
        # the most occupied part first
        best = max(range(len(self.choices)), key=lambda k: self._occupancy(self.choices[k][0]))
        with QSignalBlocker(self.a):
            self.a.setCurrentIndex(best)
        self._fill_second()

    # ---- what is compared --------------------------------------------------------------------------------------
    def _occupancy(self, part):
        site, p = D.locate(self.c, part)
        return X.part_occupancy(self.c, X.sites(self.c)[site][p])

    def _fill_second(self, *_):
        a = self.choices[self.a.currentIndex()][0]
        site, pa = D.locate(self.c, a)
        with QSignalBlocker(self.b):
            self.b.clear()
            for p, n in self.choices:
                if D.locate(self.c, p)[0] == site and D.locate(self.c, p)[1] != pa:
                    self.b.addItem(n, p)
        self.refresh()

    def parts(self):
        return self.choices[self.a.currentIndex()][0], self.b.currentData() if not isinstance(self.b.currentData(), list) else tuple(self.b.currentData())

    def stage(self, part):
        """DUSK's run for a part (source.dusk_stage); nothing is written."""
        return source.dusk_stage(D.folder(self.c) / D.xyz_name(self.c, part), self.method.currentData(), self.basis.currentData(),
                                 self.charge.value(), self.mult.value(), D.folder(self.c))

    def wavefunction(self, part):
        return Path(self.own.get(part) or self.stage(part)["wfn"])

    def _half_own(self):
        """The part without a wavefunction of the user's while the other has one: two methods do not compare. Else None."""
        left = [p for p in self.parts() if p not in self.own]
        return left[0] if len(left) == 1 else None

    def refresh(self):
        """Read again whatever is there for the two parts and fill the tables."""
        a, b = self.parts()
        new = self.cmp is None or (self.cmp.a, self.cmp.b) != (a, b)
        if new:
            self.cmp = D.Comparison(self.c, a, b)
        k, c, problems = self.cmp, self.c, []
        self.wfns = tuple(self.wavefunction(p) for p in (a, b))
        got = {}
        for side, part, wfn in zip("ab", (a, b), self.wfns):
            g = got[side] = {"energy": None, "gap": None, "debye": None, "q": None, "mu": None, "bcp": {}}
            if not wfn.is_file() or part == self._half_own():
                continue
            files = D.files(wfn)
            fresh = lambda p: p.is_file() and p.stat().st_mtime >= wfn.stat().st_mtime - 1  # 1 s: coarse clocks
            try:
                g.update(D.read_energy(wfn))
                if fresh(files["charges"]):
                    q = read_xyzq(files["charges"])
                    at = [x["xyz"] for x in q["atoms"]]
                    g["scheme"], g["debye"] = q["scheme"], q["debye"]
                    g["q"] = k.mol[side].values(len(c.z), at, [x["charge"] for x in q["atoms"]])
                    g["mu"] = k.mol[side].values(len(c.z), at, [float(np.linalg.norm(x["dipole"])) for x in q["atoms"]])
                if fresh(files["topology"]):
                    g["bcp"] = D.bond_points(c, k.mol[side], files["topology"])
            except (OSError, ValueError, KeyError, IndexError) as e:
                problems.append(f"PART {D.locate(c, part)[1]}: {e}.")
        self.got = got
        self._fill(got)
        self.problem = " ".join(problems)
        self.set_busy(0)
        cube = D.difference_cube(self.wfns[0])
        there = self._half_own() is None and all(w.is_file() for w in self.wfns)
        self.diff.setEnabled(there and self._difference_fits(cube))
        self.tsc.setEnabled(there)
        self.over.setEnabled(k.laid_on() is not None)
        self.over.setToolTip("Draws the second part's molecule moved onto the first by their matching atoms: what is left is the\n"
                             "difference in shape, not in place" if self.over.isEnabled() else
                             f"Needs {D.FIT_ATOMS} matching non-hydrogen atoms: fewer do not fix how the molecule is turned")
        if not self.over.isEnabled():
            self.over.setChecked(False)
        if new:
            self._mark()

    def _difference_fits(self, cube):
        """The cube is newer than both wavefunctions and was made on the second part's atoms (its name says only the first)."""
        from nosgui.structure import read_structure
        try:
            if not cube.is_file() or cube.stat().st_mtime < max(w.stat().st_mtime for w in self.wfns) - 1:
                return False
            self.cmp.mol["b"].values(len(self.c.z), read_structure(cube).xyz / D.ANGSTROM, np.zeros(len(self.cmp.mol["b"].atom)))
            return True
        except (OSError, ValueError, StopIteration, IndexError):
            return False

    def set_busy(self, waiting, failed=""):
        """waiting: runs of a comparison still to come; the buttons rest meanwhile."""
        for w in (self.run, self.files, self.dusk, self.method, self.basis, self.charge, self.mult, self.points):
            w.setEnabled(not waiting)
        own = any(p in self.own for p in self.parts())
        for w in (self.method, self.basis):  # charge and multiplicity: the form factors need them for the user's files too
            w.setEnabled(not waiting and not own)
            w.setVisible(not self.own)
        self.dusk.setVisible(bool(self.own))
        half = self._half_own()
        if half is not None:
            self.run.setEnabled(False)
        self.run.setText("Calculate charges" if own else "Calculate both parts")
        have = self.got["a"]["q"] is not None and self.got["b"]["q"] is not None
        if waiting:
            text = f"Calculating: {waiting} run{'s' * (waiting != 1)} to go. The tables fill in by themselves."
        elif self.problem or failed:
            text = f"{failed} {self.problem}".strip()
        elif half is not None:
            text = (f"PART {D.locate(self.c, half)[1]} has no wavefunction of yours, and yours cannot be compared with one of DUSK's: "
                    "press “Use my own wavefunctions…” and choose one for each part.")
        elif have:
            text = f"Results of {self.wfns[0].name} and {self.wfns[1].name}."
        else:
            text = (f"Places and shapes come from the CIF. “{self.run.text()}” adds {'' if own else 'energies, '}charges and the density "
                    "difference.")
        self.state.setText(text)

    # ---- tables ------------------------------------------------------------------------------------------------
    def _fill(self, got):
        k, c, lab = self.cmp, self.c, self.c.labels
        ga, gb = got["a"], got["b"]
        names = [f"PART {D.locate(c, p)[1]}" for p in (k.a, k.b)]
        rms, rest = k.rms()
        dg = k.free_energy(self.kelvin)
        fa, fb = (D.formula(k.mol[s].structure.z) for s in "ab")
        text = lambda v, fmt, unit: "–" if v is None else f"{v:{fmt}} {unit}"
        delta = lambda key, fmt, unit, f=1: text(None if ga[key] is None or gb[key] is None else (gb[key] - ga[key]) * f, fmt, unit)
        same = fa == fb
        rows = [("Occupancy", f"{k.occupancy['a']:.3f}", f"{k.occupancy['b']:.3f}", ""),
                ("Molecule calculated", fa, fb, "the same atoms" if same else "different atoms"),
                ("Energy", text(ga["energy"], ".6f", "Eh"), text(gb["energy"], ".6f", "Eh"),
                 delta("energy", "+.1f", "kJ/mol", D.KJ) if same else "not comparable"),
                ("HOMO–LUMO gap", text(ga["gap"], ".2f", "eV"), text(gb["gap"], ".2f", "eV"), delta("gap", "+.2f", "eV")),
                ("Dipole moment", text(ga["debye"], ".2f", "D"), text(gb["debye"], ".2f", "D"), delta("debye", "+.2f", "D"))]
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        for r, row in enumerate([("", *names, "Second minus first")] + rows):
            for col, t in enumerate(row):
                w = QLabel(f"<b>{t}</b>" if not r or not col else t, textInteractionFlags=Qt.TextSelectableByMouse)
                self.grid.addWidget(w, r, col, Qt.AlignLeft)
        notes = []
        if dg is not None:
            notes.append(f"Were the occupancies a thermal equilibrium at {self.kelvin:g} K, {names[1]} would lie {dg:+.1f} kJ/mol against "
                         f"{names[0]}.")
        notes.append("The energies are of single molecules at the coordinates as refined: small errors in bond lengths, above all of "
                     "hydrogen, change them by many kJ/mol, and the neighbours in the crystal are left out. Do not read an occupancy from them.")
        self.grid.addWidget(_note(" ".join(notes)), len(rows) + 2, 0, 1, 4)
        self.grid.setRowStretch(len(rows) + 3, 1)
        self.grid.setColumnStretch(3, 1)
        move = [] if rms is None else [f"{len(k.pairs)} atoms of {names[0]} have a counterpart in {names[1]}; the non-hydrogen ones lie "
                                       f"{rms:.2f} Å apart (rms)" + (f", {rest:.2f} Å once laid over each other" if rest is not None else "") + "."]
        for atoms, name in ((k.only_a, names[0]), (k.only_b, names[1])):
            if atoms:
                move.append(f"Only in {name}: {', '.join(lab[i] for i in atoms)}.")
        self.grid.addWidget(QLabel(" ".join(move), wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse), len(rows) + 1, 0, 1, 4)

        val = lambda v, i: None if v is None or np.isnan(v[i]) else float(v[i])
        minus = lambda x, y: None if x is None or y is None else y - x
        atoms = []
        for i, j in k.partner.items():
            r = {"i": i, "j": j, "a": lab[i], "b": lab[j] if i != j else "", "shift": k.shift[i] if i != j else None,
                 "ua": val(k.u, i), "ub": val(k.u, j), "qa": val(ga["q"], i), "qb": val(gb["q"], j), "ma": val(ga["mu"], i), "mb": val(gb["mu"], j)}
            atoms.append(r | {"dq": minus(r["qa"], r["qb"]), "dm": minus(r["ma"], r["mb"])})
        atoms += [{"i": i, "j": i, "a": lab[i], "b": "–", "ua": val(k.u, i), "qa": val(ga["q"], i), "ma": val(ga["mu"], i)} for i in k.only_a]
        atoms += [{"i": j, "j": j, "a": "–", "b": lab[j], "ub": val(k.u, j), "qb": val(gb["q"], j), "mb": val(gb["mu"], j)} for j in k.only_b]
        atoms.sort(key=lambda r: r["b"] == "")  # the part's own atoms first, then the ordered ones
        cols = [("a", names[0], "", "", "Atom of the first part, or an ordered atom"),
                ("b", names[1], "", "", "The atom that stands in for it; empty: the same, ordered atom"),
                ("shift", "Distance", ".3f", "Å", "How far apart the two positions are"),
                ("ua", f"Ueq {names[0]}", ".4f", "Å²"), ("ub", f"Ueq {names[1]}", ".4f", "Å²")]
        charges = ga["q"] is not None or gb["q"] is not None
        if charges:
            scheme = ga.get("scheme") or gb.get("scheme")
            cols += [("qa", f"{scheme} charge {names[0]}", ".3f", "e"), ("qb", f"{scheme} charge {names[1]}", ".3f", "e"),
                     ("dq", "Δ charge", "+.3f", "e", "Second minus first: positive means the atom has fewer electrons in the second part"),
                     ("ma", f"|μ| {names[0]}", ".3f", "e bohr", "Size of the atom's own dipole"), ("mb", f"|μ| {names[1]}", ".3f", "e bohr"),
                     ("dm", "Δ|μ|", "+.3f", "e bohr")]
        self.atoms = DataTable(atoms, cols)
        if charges:
            self.atoms.set_bars("dq", signed=True)

        geo = k.geometry()
        bond, angle = [r for r in geo if len(r["atoms"]) == 2], [r for r in geo if len(r["atoms"]) == 3]
        rho = bool(ga["bcp"] or gb["bcp"])
        for r in bond:
            pa = ga["bcp"].get(tuple(sorted(r["atoms"]))) if r["a"] else None
            pb = gb["bcp"].get(tuple(sorted(k.partner.get(i, i) for i in r["atoms"]) if r["a"] else r["atoms"])) if r["b"] else None
            r |= {f"{n}{s}": p[n] if p else None for s, p in (("a", pa), ("b", pb)) for n in ("rho", "laplacian")}
            r["drho"] = minus(r["rhoa"], r["rhob"])
        def geometry(rows, unit, fmt, extra=()):
            return DataTable(rows, [("a", names[0], "", ""), ("b", names[1], "", ""), ("va", f"In {names[0]}", fmt, unit),
                                    ("vb", f"In {names[1]}", fmt, unit), ("diff", "Difference", "+" + fmt, unit, "Second minus first"), *extra])
        self.bonds = geometry(bond, "Å", ".3f", [
            ("rhoa", f"ρ {names[0]}", ".3f", "e/bohr³", "Electron density at the bond critical point"), ("rhob", f"ρ {names[1]}", ".3f", "e/bohr³"),
            ("drho", "Δρ", "+.3f", "e/bohr³"), ("laplaciana", f"∇²ρ {names[0]}", ".3f", "e/bohr⁵"), ("laplacianb", f"∇²ρ {names[1]}", ".3f", "e/bohr⁵")] if rho else ())
        self.angles = geometry(angle, "°", ".1f")
        pick = lambda rs: self.atomsSelected.emit(sorted({x for r in rs for x in ((r["i"], r["j"]) if "i" in r else
                                                          (*r["atoms"], *(k.partner.get(i, i) for i in r["atoms"] if r["a"])))}))
        for t in (self.atoms, self.bonds, self.angles):
            t.rowsSelected.connect(pick)
        at = max(self.tabs.currentIndex(), 0)
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if w is not self.overview:
                w.deleteLater()
        for w, title in ((self.overview, "Overview"), (self.atoms, "Atoms"), (self.bonds, "Bonds"), (self.angles, "Angles")):
            self.tabs.addTab(w, title)
        self.tabs.setCurrentIndex(at)

        self.colours = {"Distance between the parts / Å": (k.shifts(), True), "Occupancy": (np.where(c.part != 0, c.occupancy, np.nan), True),
                        "Ueq / Å²": (k.u, True)}
        if ga["q"] is not None and gb["q"] is not None:
            both = np.where(np.isnan(ga["q"]) | (np.isin(np.arange(len(c.z)), list(k.partner.values())) & (c.part != 0)), gb["q"], ga["q"])
            self.colours |= {"Charge difference / e": (k.difference(ga["q"], gb["q"]), False), f"{ga['scheme']} charge / e": (both, False)}
        was = self.colour.currentText()
        with QSignalBlocker(self.colour):
            self.colour.clear()
            self.colour.addItems([NONE, *self.colours])
            self.colour.setCurrentIndex(max(self.colour.findText(was), 0))
        if was in self.colours:
            self._colour()

    # ---- the 3D view ---------------------------------------------------------------------------------------------
    def _colour(self):
        t = self.colour.currentText()
        v, sequential = self.colours.get(t, (None, False))
        self.colourAtomsRequested.emit(v, t if v is not None else "", sequential)

    def _mark(self):
        over = self.cmp.laid_on() if self.over.isChecked() else None
        self.partsMarked.emit(self.cmp.pairs if self.lines.isChecked() else None, over)

    def _show_difference(self):
        names = [D.locate(self.c, p)[1] for p in (self.cmp.b, self.cmp.a)]
        self.outputRequested.emit({"kind": "cube", "path": D.difference_cube(self.wfns[0]), "structure": str(Path(self.c.source).resolve()),
                                   "label": f"Density of PART {names[0]} minus PART {names[1]}", "look": {"both_signs": True, "iso": 0.02}})

    # ---- running ---------------------------------------------------------------------------------------------------
    def _run(self):
        a, b = self.parts()
        try:
            stages = []
            for part in (a, b):
                if part in self.own:
                    stages.append(None)
                    continue
                xyz, st = D.write_molecule(self.c, part), self.stage(part)
                if source.foreign_toml(st):
                    raise ValueError(f"{st['path'].name} is there already and was not written by this program: rename it first.")
                if source.reusable(st, xyz):
                    stages.append(None)
                else:
                    source.write_stage(st)
                    stages.append(st)
        except (OSError, ValueError) as e:
            return self.state.setText(f"Could not prepare the calculation: {e}")
        self.disorderRunRequested.emit(D.jobs(self.c, a, b, self.wfns, stages, self.points.isChecked()))

    def _files(self):
        a, b = self.parts()
        chosen = {}
        for part in (a, b):
            path, _ = QFileDialog.getOpenFileName(self, f"Wavefunction of PART {D.locate(self.c, part)[1]}", str(Path(self.c.source).parent), WAVEFUNCTIONS)
            if not path:
                return
            chosen[part] = path
        self.use_files(chosen)

    def use_files(self, chosen):
        """{part: wavefunction file}, each checked to be that part at the crystal's coordinates; {}: back to DUSK's."""
        from nosgui.structure import load_structure
        for part, path in chosen.items():
            try:
                s = load_structure(path, self.dll)
                D.Molecule(self.c, part).values(len(self.c.z), s.xyz / D.ANGSTROM, np.zeros(len(s.z)))
            except Exception as e:  # a file no reader knows, or another molecule: said, nothing changed
                return self.state.setText(f"{Path(path).name} cannot be used for PART {D.locate(self.c, part)[1]}: {e}.")
        self.own = dict(chosen)
        self.refresh()

    def _form_factors(self):
        """The multi-wavefunction form-factor task, one row per part: the ordered atoms and every site's part as calculated.
        "note": the atoms of the CIF that neither wavefunction holds."""
        rows = [{"wfn": str(w), "parts": ",".join(map(str, sorted({0, *X.conformer(self.c, p)}))), "mult": str(self.mult.value()),
                 "charge": str(self.charge.value()), "ecp": "0"} for p, w in zip(self.parts(), self.wfns)]
        left = {}
        for i in np.setdiff1d(np.arange(len(self.c.z)), np.concatenate([m.atom for m in self.cmp.mol.values()])):
            left.setdefault(int(self.c.part[i]), []).append(self.c.labels[i])
        names = "; ".join(f"{', '.join(ls[:8])}{', …' * (len(ls) > 8)} ({f'PART {p}' if p else 'in no PART'})" for p, ls in sorted(left.items()))
        note = f"Not covered by the two wavefunctions: {names}. Add a row with a wavefunction of its own for them, or the table lacks these atoms."
        self.taskRequested.emit("tsc_disorder", {"inputs": {"cif": str(self.c.source)}, "options": {"mode": "one_cif", "frag": rows},
                                                 "note": note if left else ""})
