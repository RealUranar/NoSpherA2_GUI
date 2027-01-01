"""The windows of external.py: the machine-learned potentials set up here (Potentials), the installation of one (Install), and the
question before a program named in an input file may run (confirm)."""
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import external, theme
from nosgui.project import Call


def _label(text="", name="hintLabel"):
    return QtWidgets.QLabel(text, objectName=name, wordWrap=True, textFormat=QtCore.Qt.PlainText)


def _say(label, text, state="error"):
    label.setText(text)
    theme.set_prop(label, "state", state)


def confirm(parent, name, command, yes, no):
    """Shows the command an input file wants to start; True when the user allows it."""
    d = QtWidgets.QDialog(parent, windowTitle="A program of the input file")
    lay = QtWidgets.QVBoxLayout(d)
    lay.addWidget(_label(f"The input file {name} names a program for its search. NoSpherA2 would start this command:", ""))
    text = QtWidgets.QPlainTextEdit("".join(c if c.isprintable() else f"\\u{ord(c):04x}" for c in command), readOnly=True, tabChangesFocus=True)
    text.setAccessibleName("The command")
    text.setFixedHeight(110)
    lay.addWidget(text)
    lay.addWidget(_label("It runs with your rights: it can read, change and delete whatever you can. Allow it only if you know where the file comes from "
                         "and what the program does. You are asked once for each command and folder.", ""))
    box = QtWidgets.QDialogButtonBox()
    box.addButton(yes, QtWidgets.QDialogButtonBox.AcceptRole)
    refuse = box.addButton(no, QtWidgets.QDialogButtonBox.RejectRole)
    box.accepted.connect(d.accept)
    box.rejected.connect(d.reject)
    lay.addWidget(box)
    refuse.setDefault(True)
    refuse.setFocus()
    d.resize(620, 260)
    return d.exec() == QtWidgets.QDialog.Accepted


class Potentials(QtWidgets.QDialog):
    """The list of installations; every change is stored at once. folder: where Install… proposes to put new ones."""
    def __init__(self, parent, folder):
        super().__init__(parent, windowTitle="Machine-learned potentials")
        self.folder, self.task, self.call = folder, None, None
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_label("A machine-learned potential gives the energy and forces of a molecule in a fraction of a second. DUSK can search reaction paths and "
                             "transition states with one, and then computes what was found with the method you chose. Install one here, or enter one that "
                             "you have.", ""))
        body = QtWidgets.QHBoxLayout()
        lay.addLayout(body, 1)
        left = QtWidgets.QVBoxLayout()
        self.list = QtWidgets.QListWidget(accessibleName="Installations", currentRowChanged=self._shown)
        self.list.setMaximumWidth(220)
        left.addWidget(self.list, 1)
        self.b_install = QtWidgets.QPushButton("&Install one…", clicked=self.install)
        self.b_add = QtWidgets.QPushButton("&Add one I have", clicked=self.add)
        self.b_remove = QtWidgets.QPushButton("&Remove…", clicked=self.remove)
        for b in (self.b_install, self.b_add, self.b_remove):
            b.setAutoDefault(False)
            left.addWidget(b)
        body.addLayout(left)
        self.form = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(self.form)
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.name = QtWidgets.QLineEdit(placeholderText="as it stands in the list of the DUSK page")
        self.python = QtWidgets.QLineEdit(placeholderText="python.exe of the environment with mace-torch")
        self.model = QtWidgets.QLineEdit(placeholderText="a .model file of MACE, or package.module:function")
        self.device = QtWidgets.QComboBox()
        self.device.addItem("Processor (CPU)", "cpu")
        self.device.addItem("NVIDIA GPU (CUDA)", "cuda")
        for text, w, pick, tip in (("&Name", self.name, None, ""),
                                   ("&Python", self.python, "Python interpreter", "The Python that has the package of the model, for MACE mace-torch."),
                                   ("&Model", self.model, "Model file", "A MACE model file, or for any other package a function of a module of that Python that "
                                    "takes no arguments and returns an ASE calculator, written package.module:function."),
                                   ("&Runs on", self.device, None, "The GPU needs a PyTorch with CUDA in that Python.")):
            w.setToolTip(tip)
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            f.addRow(l, self._browse(w, pick) if pick else w)
            getattr(w, "textEdited", getattr(w, "activated", None)).connect(self._edited)
        self.b_test = QtWidgets.QPushButton("&Test with water", clicked=self.test)
        self.b_test.setAutoDefault(False)
        f.addRow(self.b_test)
        self.about, self.result = _label(), _label("", "problemLabel")
        self.about.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        f.addRow(self.about)
        body.addWidget(self.form, 1)
        lay.addWidget(self.result)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close | QtWidgets.QDialogButtonBox.Help, rejected=self.reject)
        box.button(QtWidgets.QDialogButtonBox.Help).setVisible(hasattr(parent, "show_help"))
        box.helpRequested.connect(lambda: (self.reject(), parent.show_help("potentials")))
        lay.addWidget(box)
        self.resize(760, 400)
        self.refresh()

    def _browse(self, edit, what):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        b = QtWidgets.QPushButton("…", accessibleName=f"Choose the {what}")
        b.setFixedWidth(44)
        b.setAutoDefault(False)

        def pick():
            if p := QtWidgets.QFileDialog.getOpenFileName(self, what, edit.text())[0]:
                edit.setText(p)
                self._edited()
        b.clicked.connect(pick)
        h.addWidget(edit, 1)
        h.addWidget(b)
        return w

    def refresh(self, row=0):
        self.es = external.entries()
        with QtCore.QSignalBlocker(self.list):
            self.list.clear()
            self.list.addItems([e["name"] for e in self.es])
            self.list.setCurrentRow(min(row, len(self.es) - 1))
        self._shown()

    def _shown(self, *_):
        i = self.list.currentRow()
        self.form.setVisible(i >= 0)
        self.b_remove.setEnabled(i >= 0)
        _say(self.result, "" if i >= 0 else "None yet.", "warning")
        if i < 0:
            return
        e = self.es[i]
        for w, k in ((self.name, "name"), (self.python, "python"), (self.model, "model")):
            w.setText(e[k])
        self.device.setCurrentIndex(max(self.device.findData(e["device"]), 0))
        d = external.record(e.get("folder", "")) if e.get("folder") else None
        self.about.setText("" if d is None else f"Installed by this program in {e['folder']}. Accepted on {d['accepted on'][:10]}: "
                           + "; ".join(f"{x['what']}, {x['licence']}" for x in d["accepted"]) + ".")
        _say(self.result, external.problem(e))

    def _edited(self, *_):
        i = self.list.currentRow()
        self.es[i].update(name=self.name.text().strip() or "Unnamed", python=self.python.text().strip(), model=self.model.text().strip(),
                          device=self.device.currentData())
        self.list.item(i).setText(self.es[i]["name"])
        external.store(self.es)
        _say(self.result, external.problem(self.es[i]))

    def add(self):
        external.store([*self.es, {"name": "New potential", "python": "", "model": "", "device": "cpu"}])
        self.refresh(len(self.es))
        self.name.setFocus()
        self.name.selectAll()

    def _busy(self, on):
        for w in (self.list, self.b_install, self.b_add, self.b_remove, self.form):
            w.setEnabled(not on)

    def test(self):
        e = dict(self.es[self.list.currentRow()])
        self.task = external.Task()
        self._busy(True)
        _say(self.result, "Testing: the model is loaded and computes a water molecule. This takes up to a minute…", "warning")

        def done(text, error):
            self._busy(False)
            _say(self.result, str(error) if error else text, "error" if error else "ok")
        self.call = Call(lambda: external.try_out(e, self.task), done, self)

    def remove(self):
        i = self.list.currentRow()
        e = self.es[i]
        rest = [x for x in self.es if x is not e]
        if external.record(e.get("folder", "")) is None:  # the user's own: only the line in the list
            external.store(rest)
            return self.refresh(i)
        q = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "Remove a potential", f"Delete {e['name']} from this computer?", parent=self)
        q.setInformativeText(f"This folder with its Python environment and the model is deleted for good, and nothing else:\n{e['folder']}")
        delete = q.addButton("Delete the folder", QtWidgets.QMessageBox.DestructiveRole)
        keep = q.addButton("Only take it out of the list", QtWidgets.QMessageBox.ActionRole)
        q.setDefaultButton(q.addButton(QtWidgets.QMessageBox.Cancel))
        q.exec()
        if q.clickedButton() not in (delete, keep):
            return
        if q.clickedButton() is keep:
            external.store(rest)
            return self.refresh(i)
        self._busy(True)
        _say(self.result, "Deleting…", "warning")

        def done(_, error):
            self._busy(False)
            if error is None:
                external.store(rest)
            self.refresh(i)
            _say(self.result, f"Not deleted completely: {error}" if error else "Deleted.", "error" if error else "ok")
        self.call = Call(lambda: external.remove(e["folder"]), done, self)

    def install(self):
        d = Install(self, self.folder)
        d.exec()
        if d.made:
            self.refresh(len(external.entries()) - 1)
            _say(self.result, d.said.text(), d.said.property("state"))

    def reject(self):
        if self.task is not None:
            self.task.cancel()  # a test that still runs
        super().reject()


class Install(QtWidgets.QDialog):
    """Choose a model, accept the licences, choose the folder; then the installation with its log. made: its entry."""
    # ponytail: modal, so the window waits for it (some minutes); a job of the queue when that bothers anybody
    line, part = QtCore.Signal(str), QtCore.Signal(object, object)  # from the thread; object: more bytes than an int of Qt holds

    def __init__(self, parent, folder):
        super().__init__(parent, windowTitle="Install a machine-learned potential")
        self.made, self.task, self.ways, self.gpu, self.accepted, self.ticks = None, None, [], None, set(), {}
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_label("Others trained these models and wrote the programs that run them. Nothing is downloaded before you accept their licences "
                             "and press Install.", ""))
        t = self.table = QtWidgets.QTableWidget(len(external.MODELS), 6, accessibleName="Models")
        t.setHorizontalHeaderLabels(["Model", "What it is for", "Elements", "Size", "Licence", "Source"])
        t.verticalHeader().hide()
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        t.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        t.setTabKeyNavigation(False)
        for i, m in enumerate(external.MODELS):
            for c, text in enumerate((m["name"], m["for"], m["elements"], f"{m['size'] / 1e6:.0f} MB")):
                t.setItem(i, c, QtWidgets.QTableWidgetItem(text))
            for c, text, url in ((4, m["licence"], m["terms"]), (5, "Web page", m["source"])):
                l = QtWidgets.QLabel(f'<a href="{url}">{text}</a>', openExternalLinks=True, wordWrap=True, toolTip=url, margin=4)
                l.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)
                t.setCellWidget(i, c, l)
        for c, w in enumerate((130, 0, 90, 70, 150, 80)):
            t.horizontalHeader().setSectionResizeMode(c, QtWidgets.QHeaderView.Fixed if w else QtWidgets.QHeaderView.Stretch)
            if w:
                t.setColumnWidth(c, w)
        t.selectRow(0)
        lay.addWidget(t)
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.folder = QtWidgets.QLineEdit(str(folder))
        b = QtWidgets.QPushButton("…", accessibleName="Choose the folder")
        b.setFixedWidth(44)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: (p := QtWidgets.QFileDialog.getExistingDirectory(self, "Folder for the potential", self.folder.text())) and self.folder.setText(p))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(b)
        self.space, self.way, self.device = _label(), QtWidgets.QComboBox(), QtWidgets.QComboBox()
        self.way.addItem("Looking for conda, mamba and Python on this computer…")
        self.device.addItem("Processor (CPU)")
        for text, w, field in (("&Folder", self.folder, row), ("", self.space, self.space), ("&Environment by", self.way, self.way), ("&Runs on", self.device, self.device)):
            l = QtWidgets.QLabel(text)
            l.setBuddy(w)
            form.addRow(l, field)
        self.device_label = form.labelForField(self.device)
        self.way.setToolTip("What makes the separate Python environment with mace-torch and PyTorch. Your other environments are left alone.")
        self.setup = QtWidgets.QWidget()
        s = QtWidgets.QVBoxLayout(self.setup)
        s.setContentsMargins(0, 0, 0, 0)
        s.addLayout(form)
        self.terms = QtWidgets.QGridLayout()
        self.terms.setColumnStretch(0, 1)
        s.addLayout(self.terms)
        s.addWidget(_label("The packages these need in turn (NumPy, ASE, e3nn and others) come from PyPI with licences of their own."))
        lay.addWidget(self.setup)
        self.bar = QtWidgets.QProgressBar(visible=False, accessibleName="Progress")
        self.log = QtWidgets.QPlainTextEdit(readOnly=True, visible=False, accessibleName="Log of the installation", maximumBlockCount=5000)
        self.log.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.log.setMinimumHeight(180)
        lay.addWidget(self.bar)
        lay.addWidget(self.log, 1)
        self.said = _label("", "problemLabel")
        lay.addWidget(self.said)
        box = QtWidgets.QDialogButtonBox(rejected=self.reject)
        self.b_go = box.addButton("&Install", QtWidgets.QDialogButtonBox.ActionRole)
        self.b_go.clicked.connect(self.go)
        self.b_close = box.addButton(QtWidgets.QDialogButtonBox.Close)
        lay.addWidget(box)
        self.line.connect(self.log.appendPlainText)
        self.part.connect(self._part)
        t.itemSelectionChanged.connect(self._changed)
        self.folder.textChanged.connect(self._changed)
        for w in (self.way, self.device):
            w.currentIndexChanged.connect(self._changed)
        self.resize(860, 620)
        self._changed()
        self.call = Call(lambda: (external.ways(), external.gpu()), self._found, self)

    def showEvent(self, e):
        super().showEvent(e)
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(self.table.rowCount())) + 4)

    def _found(self, r, error):
        if error:
            return _say(self.said, f"This computer could not be looked at: {error}")
        self.ways, self.gpu = r
        with QtCore.QSignalBlocker(self.way):
            self.way.clear()
            self.way.addItems([text for _, _, text in self.ways])
        if self.gpu:
            self.device.addItem(self.gpu[0])
        self._changed()

    def model(self):
        return external.MODELS[max(self.table.currentRow(), 0)]

    def how(self):
        return self.ways[self.way.currentIndex()] if self.ways else ("", "", "")

    def index(self):
        """PyTorch's wheel index for the GPU, "" for the processor."""
        return self.gpu[1] if self.device.currentIndex() > 0 else ""

    def _changed(self, *_):
        m, cuda = self.model(), bool(self.index())
        want = external.licences(m, self.how(), cuda)
        if want != list(self.ticks):
            self._terms(want)
        for w in (self.device, self.device_label):
            w.setVisible(self.gpu is not None)
        where = Path(self.folder.text().strip() or ".")
        try:
            self.space.setText(f"It gets a folder of its own there, {m['id']}. Needs about {external.needed(m, cuda) / 1e9:.1f} GB while it is installed; "
                               f"{external.free(where) / 1e9:.0f} GB are free.")
        except OSError:
            self.space.setText("")
        why = external.folder_problem(self.folder.text().strip(), m, cuda) or ("" if self.ways else "Looking at this computer…") or (
            "" if set(want) <= self.accepted else "Read the licences and tick each one you accept: before that nothing can be installed.")
        _say(self.said, why, "warning")
        self.b_go.setEnabled(not why)

    def _terms(self, want):
        """One line for each licence: what, the button that opens its text, the tick (never made by the program)."""
        while self.terms.count():
            self.terms.takeAt(0).widget().deleteLater()
        self.ticks = {}
        for x in want:
            what, licence, url = x
            row = self.terms.rowCount()
            self.terms.addWidget(_label(f"{what}: {licence}", ""), row, 0)
            b = QtWidgets.QPushButton("Read the licence", toolTip=url, accessibleName=f"Read the licence of {what}")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, url=url: QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)))
            self.terms.addWidget(b, row, 1)
            c = self.ticks[x] = QtWidgets.QCheckBox("I have read and accept the licence", checked=x in self.accepted, accessibleName=f"I have read and accept the licence of {what}")
            c.toggled.connect(lambda on, x=x: (self.accepted.add if on else self.accepted.discard)(x) or self._changed())
            self.terms.addWidget(c, row, 2)
            if licence == external.ASL:
                self.terms.addWidget(no := _label("For academic, non-commercial use only: commercial use is not allowed.", "problemLabel"), row + 1, 0, 1, 3)
                theme.set_prop(no, "state", "warning")

    def _part(self, done, of):
        self.bar.setRange(0, 1000 if of else 0)  # 0, 0: busy, nobody knows how long
        self.bar.setValue(int(1000 * done / of) if of else 0)
        self.bar.setFormat(f"{done / 1e6:.0f} of {of / 1e6:.0f} MB" if of else "")

    def go(self):
        m, how, index, folder, accepted = self.model(), self.how(), self.index(), self.folder.text().strip(), [x for x in self.ticks if x in self.accepted]
        task = self.task = external.Task()

        def work():
            e = external.install(m, folder, how, index, accepted, task, self.line.emit, self.part.emit)
            self.line.emit("Testing it with water")
            try:
                return e, external.try_out(e, task), "ok"
            except (RuntimeError, external.Cancelled) as x:
                return e, f"Installed, but the test did not work: {x}", "error"
        for w in (self.table, self.setup, self.b_go):
            w.setEnabled(False)
        self.setup.hide()
        self.log.clear()
        for w in (self.bar, self.log):
            w.show()
        self._part(0, 0)
        self.b_close.setText("Cancel")
        _say(self.said, "Installing. This takes some minutes, most of it downloads…", "warning")
        self.call = Call(work, self._done, self)

    def _done(self, r, error):
        self.task = None
        self.bar.hide()
        self.b_close.setText("Close")
        if error is None:
            self.made, text, state = r
            external.store([*external.entries(), self.made])
            return _say(self.said, text, state)
        for w in (self.table, self.setup, self.b_go):
            w.setEnabled(True)
        self.setup.show()
        self._changed()
        _say(self.said, "Cancelled. What had been installed so far was deleted." if isinstance(error, external.Cancelled) else f"Not installed: {error}")

    def reject(self):
        if self.task is None:
            return super().reject()
        if QtWidgets.QMessageBox.question(self, "Cancel the installation", "Stop the installation? What was installed so far is deleted.") == \
                QtWidgets.QMessageBox.Yes and self.task is not None:
            _say(self.said, "Stopping and deleting what was installed so far…", "warning")
            self.task.cancel()
