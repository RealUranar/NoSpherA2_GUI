"""The task "Energy scan": the DUSK page (dusk.DuskPanel) with a step "What moves" of its own in place of the choice of a
calculation, and without what a scan does not need. Input, checks, run and results stay the page's."""
import numpy as np
from PySide6 import QtCore, QtWidgets

from nosgui import scan
from nosgui.dusk import NO_ATOMS, PRESETS, _form, _label, _set_prop, can_run, kind as method_kind

EXAMPLES = {"ammonia.xyz": ("invert", [0]), "biphenyl.xyz": ("turn", [0, 6])}  # what the scan of each is about
FIT = "def2-universal-jkfit"  # as in the tasks that calculate their density: many energies, so they have to be fast
CARDS = ["Quick look", "Standard DFT", "Hybrid DFT"]
NOTES = ["HF / def2-SVP. Seconds for a small molecule; good for checking the setup.",
         "r²SCAN / def2-TZVP. A good first choice for a barrier to quote.",
         "PBE0 / def2-TZVP. Slower; often better for barriers, which plain functionals tend to make too low."]
HEADS = ("Molecule", "How", "Run", "Result")  # of the page's four steps; the third goes on under the second's


class ScanGuide(QtCore.QObject):
    def __init__(self, page):
        super().__init__(page)
        self.p, self.kind, self.clicked, self.msg, self.words = page, None, [], "", ""  # msg: why the atoms clicked cannot move
        self.made = []  # the scan's atoms as this step chose them
        self.own = [page.title.text(), page.when.text(), [h.layout().itemAt(1).widget().text() for h, _ in page.steps]]
        v = page._step(2, "What moves", page.lay.indexOf(page.steps[1][0]))
        (self.head, self.status), self.body = page.steps.pop(), v.parentWidget()
        self.group = QtWidgets.QButtonGroup(self)
        for kind, (title, text, _, _) in scan.KINDS.items():
            b = QtWidgets.QRadioButton(title, objectName="presetButton", accessibleDescription=text)
            b.clicked.connect(lambda _=False, kind=kind: self.choose(kind, pick=True))
            self.group.addButton(b)
            note = _label(text)
            note.setContentsMargins(22, 0, 0, 0)
            v.addWidget(b)
            v.addWidget(note)
        self.form = _form()
        v.addLayout(self.form)
        self.text, self.wrong = _label(), _label("", "problemLabel")
        v.addWidget(self.text)
        v.addWidget(self.wrong)
        self.preview = QtWidgets.QPushButton("Show the motion", objectName="scanPreview")
        self.preview.setToolTip("Plays the motion in a window, nothing calculated: all else keeps its shape.")
        self.preview.clicked.connect(self._preview)
        v.addWidget(self.preview, 0, QtCore.Qt.AlignLeft)
        self.second = QtWidgets.QPushButton("Second example: biphenyl", objectName="exampleButton")
        self.second.setToolTip("The turn about the bond between the two rings. It takes minutes.")
        self.second.clicked.connect(lambda: page.exampleRequested.emit("biphenyl.xyz"))
        page.lay.insertWidget(page.lay.indexOf(page.when) + 2, self.second, 0, QtCore.Qt.AlignLeft)
        self.more = QtWidgets.QPushButton("All settings of DUSK for this scan", objectName="scanAllSettings")
        self.more.setToolTip("Opens the same scan on the page “Run a quantum-chemical calculation (DUSK)”, with solvent, dispersion and more.")
        page.advanced.parentWidget().layout().addWidget(self.more, 0, QtCore.Qt.AlignLeft)
        self.more.clicked.connect(lambda: self.leave(keep=True))
        page.structureChanged.connect(lambda _: self.choose(self.kind))
        self.hidden = [page.after, page.do_maps, page.do_ff, page.do_basins, page.spin_note, page.details, page.steps[2][0],
                       page.findChild(QtWidgets.QPushButton, "loadInput"), *(page.preset_group.button(i).parentWidget() for i in range(len(CARDS), len(PRESETS)))]

    def turn(self, on):
        """Puts the page into this form, or back."""
        p, f = self.p, self.p.sections["task"].layout()
        if on:
            self.was = p.task.currentData(), p.df.key()
            if (at := p.scan_atoms()[0]) and at != self.made:  # a scan set up on the page itself
                self.kind, self.clicked, self.msg = "other", [], ""
                self.group.buttons()[-1].setChecked(True)
        rows = [w for w in p.reaction_rows["scan"] if w is not p.relax_row]
        for w in rows:
            row = (f if on else self.form).takeRow(w)
            at = self.form.rowCount() if on else f.getWidgetPosition(p.opt_conv)[0]
            (self.form if on else f).insertRow(at, row.labelItem.widget(), row.fieldItem.widget())
        how = p.preset_group.button(0).parentWidget().parentWidget().layout()
        if on:
            row = f.takeRow(p.relax_row)
            self.relax_label = row.labelItem.widget()
            self.relax_label.setParent(None)
            how.insertWidget(0, p.relax_row)
        else:
            how.removeWidget(p.relax_row)
            f.insertRow(f.getWidgetPosition(p.opt_conv)[0], self.relax_label, p.relax_row)
            p.atoms.show()
        for i, (head, _) in enumerate(p.steps):
            number, name = (head.layout().itemAt(k).widget() for k in (0, 1))
            number.setText(str((1, 3, 3, 4)[i] if on else i + 1))
            name.setText(HEADS[i] if on else self.own[2][i])
        p.title.setText("Energy scan" if on else self.own[0])
        p.when.setText("How the energy of a molecule changes when a bond turns or stretches, an angle bends or an atom turns inside out, and how high "
                       "the barrier on the way is." if on else self.own[1])
        for i, (name, note) in enumerate(zip(CARDS, NOTES)):
            b = p.preset_group.button(i)
            b.setText(name if on else PRESETS[i][0])
            b.parentWidget().findChild(QtWidgets.QLabel, "cardText").setText(note if on else PRESETS[i][3])
        for w in (self.head, self.body, self.second, self.more):
            w.setVisible(on)
        for w in self.hidden:
            w.setVisible(not on)
        if on:
            for box in (p.do_ff, p.do_maps, p.do_basins):
                box.setChecked(False)
            if not p.df.key():
                p.df.set_key(FIT)
        p._changed()

    def leave(self, keep=False):
        """Back to the DUSK page; keep: with this scan, else with the calculation chosen there before."""
        p = self.p
        p.set_guided(False)
        if not keep:
            p.task.setCurrentIndex(max(p.task.findData(self.was[0]), 0))
            p.df.set_key(self.was[1])

    # -- the motion
    def choose(self, kind, clicked=(), pick=False):
        """A kind of motion and the atoms clicked for it; pick: the 3D view waits for the clicks."""
        self.kind, self.clicked = kind, list(clicked)
        if kind:
            self.group.buttons()[list(scan.KINDS).index(kind)].setChecked(True)
        self._apply()
        if pick and self.p.mol is not None:
            self.p.pickRequested.emit(True)

    def example(self, name):
        self.choose(*EXAMPLES[name])

    def prompt(self):
        return self.kind and f"Click {scan.KINDS[self.kind][3]}. Press Esc when done."

    def click(self, i, toggle=False):
        if self.kind is None:
            return
        if len(self.clicked) >= scan.KINDS[self.kind][2]:  # the motion is chosen: another one begins
            self.clicked = [] if self.clicked != [i] else self.clicked
        if i in self.clicked:
            self.clicked = [a for a in self.clicked if a != i or not toggle]
        else:
            self.clicked.append(i)
        self._apply()

    def _apply(self):
        """The scan of the atoms clicked goes into the page's fields."""
        p, plan, self.msg, self.words = self.p, None, "", ""
        if self.kind != "other" and self.kind and p.mol is not None and len(self.clicked) == scan.KINDS[self.kind][2]:
            try:
                plan = scan.plan(p.mol, self.kind, self.clicked)
                self.words = plan["text"]
            except ValueError as e:
                self.msg = str(e)
        self.made = plan["atoms"] if plan else []  # for "other" the user fills them in
        p.set_scan_atoms(self.made)
        if plan:
            p.scan_from.setValue(plan["from"])
            p.scan_to.setValue(plan["to"])
            p.points.setValue(plan["points"])
        p.pickedChanged.emit()
        p._changed()

    def problem(self):
        """What is missing or impossible in this step, in one sentence, "" when nothing."""
        if self.kind is None:
            return "Choose in step 2 what moves."
        if self.kind == "other":
            return "" if self.p.scan_atoms()[0] else "Choose the atoms of the scan: click them in the 3D view or type them."
        n = scan.KINDS[self.kind][2]
        return self.msg or (f"Click {scan.KINDS[self.kind][3]} in the 3D view" + (f" ({len(self.clicked)} of {n} chosen)." if self.clicked else ".")
                            if len(self.clicked) < n else "")

    def problems(self, found):
        """Those of the page with this step's own in front."""
        p = self.p
        own = [] if p.mol is None else [self.problem()]
        if not can_run("scan"):
            own.insert(0, "This NoSpherA2 library cannot scan: it needs a newer build.")
        elif method_kind(p.method.key()) not in ("hf", "dft"):
            own.append("An energy scan needs Hartree-Fock or DFT: choose one of them in step 3.")
        return [x for x in own if x] + [x for x in found if x != NO_ATOMS]

    def refresh(self):
        """This step as the page now stands (at the end of DuskPanel._changed)."""
        if self.p.task.currentData() != "scan" and (i := self.p.task.findData("scan")) >= 0:  # offered once the library knows it
            return self.p.task.setCurrentIndex(i)
        p, wrong = self.p, self.p.mol is not None and self.problem()
        ready = p.mol is not None and not wrong
        rows = p.reaction_rows["scan"]
        for w in (*rows[:4], *(self.form.labelForField(w) for w in rows[:4])):
            w.setVisible(bool(self.kind) and p.mol is not None if w in (rows[0], self.form.labelForField(rows[0])) else ready)
        p.atoms.setVisible(self.kind == "other")
        self.wrong.setText(self.msg)
        self.text.setText(self.words if ready else "" if self.msg else wrong or "")
        for w in (self.text, self.wrong):
            w.setVisible(bool(w.text()))
        self.preview.setVisible(ready and not p.scan_atoms()[1])
        p.method_problem.setText("\n".join(x for x in p.method_problem.text().split("\n") if x != wrong))
        _set_prop(self.head, "state", "done" if ready else "current" if p.mol is not None else "todo")
        if wrong:
            _set_prop(p.steps[1][0], "state", "todo")

    def _preview(self):
        p = self.p
        values = np.linspace(p.scan_from.value(), p.scan_to.value(), 13)
        try:
            at = p.scan_atoms()[0]
            xyz = scan.frames(p.mol, scan.rigid_order(p.mol, at) or at, values)
        except (ValueError, IndexError):  # atoms that make no angle: the page says so
            xyz = []
        if xyz:
            return p.previewRequested.emit(xyz)
        self.text.setText(f"{self.words} There is no preview of a motion inside a ring: the rest of the molecule has to follow it.".strip())
        self.text.show()
