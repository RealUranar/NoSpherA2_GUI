"""The main window's bottom dock: the log of the running job with its progress, the job list, the Results tab host."""
import re, time
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import theme
from nosgui.project import STATUS_ICON, duration


class LogPane:
    """Mixin of main.Main: builds the bottom dock and follows the queue's jobs."""

    def _bottom_dock(self):
        log = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(log)
        v.setContentsMargins(6, 6, 6, 6)
        row = QtWidgets.QHBoxLayout()
        self.step = QtWidgets.QLabel("No job running.", minimumWidth=80)
        self.step.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.bar = QtWidgets.QProgressBar(textVisible=False, visible=False, maximumWidth=260)
        self.elapsed = QtWidgets.QLabel(objectName="hintLabel")
        self.cancel_btn = QtWidgets.QPushButton("Cancel", enabled=False)
        row.addWidget(self.step, 2)
        row.addWidget(self.bar, 1)
        row.addWidget(self.elapsed)
        row.addWidget(self.cancel_btn)
        self.last_line = QtWidgets.QLabel(objectName="hintLabel")
        self.last_line.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.log = QtWidgets.QPlainTextEdit(readOnly=True, objectName="commandPreview")
        self.log.setMaximumBlockCount(50000)
        self.log.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.log.setPlaceholderText("The output of the running job appears here.")
        v.addLayout(row)
        v.addWidget(self.last_line)
        v.addWidget(self.log, 1)

        jobs = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(jobs)
        v.setContentsMargins(6, 6, 6, 6)
        self.jobs = QtWidgets.QTreeWidget(rootIsDecorated=False, uniformRowHeights=True)
        self.jobs.setHeaderLabels(["Job", "Status", "Started", "Duration"])
        self.jobs.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        row = QtWidgets.QHBoxLayout()
        self.job_buttons = {}
        for name, fn in (("Cancel", self._job_cancel), ("Remove", self._job_remove), ("Rerun", self._job_rerun),
                         ("Clear finished", self.queue.clear_finished)):
            b = self.job_buttons[name] = QtWidgets.QPushButton(name)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        v.addWidget(self.jobs, 1)
        v.addLayout(row)

        self.results = QtWidgets.QTabWidget(tabsClosable=True, documentMode=True)
        self.results.tabCloseRequested.connect(lambda i: self.results.widget(i).deleteLater() or self.results.removeTab(i)
                                               or self._results_empty())
        self.results_stack = QtWidgets.QStackedWidget()
        self.results_stack.addWidget(QtWidgets.QLabel("Tables and plots of a result open here: double-click a charge, "
                                                      "NBO, basin, fingerprint or form-factor result in the Project tree.",
                                                      wordWrap=True, alignment=QtCore.Qt.AlignCenter, objectName="hintLabel"))
        self.results_stack.addWidget(self.results)
        self.bottom = QtWidgets.QTabWidget(documentMode=True)
        self.bottom.addTab(log, "Log")
        self.bottom.addTab(jobs, "Jobs")
        self.bottom.addTab(self.results_stack, "Results")
        self.bottom_dock = self._dock("Output", "bottomDock", self.bottom, QtCore.Qt.BottomDockWidgetArea)
        self.bottom_dock.setTitleBarWidget(QtWidgets.QWidget())
        self.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)
        self.setCorner(QtCore.Qt.BottomLeftCorner, QtCore.Qt.LeftDockWidgetArea)
        self.tick = QtCore.QTimer(self, interval=1000, timeout=self._tick)

    def _job_started(self, j):
        self.log.clear()
        self.started = time.time()
        self.step.setText(f"Running: {j['title']}")
        self.bar.setRange(0, 0)
        self.bar.show()
        self.cancel_btn.setEnabled(True)
        self.last_line.setText("")
        self._reveal(self.bottom_dock)
        self._reveal(self.project_dock)
        self.show_bottom(0)
        self.banner.clear("job")
        self.tick.start()
        self._tick()
        if self.meta.get(j["id"], {}).get("occ"):
            self.occ_timer.start()

    def _append(self, text):
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.ensureCursorVisible()
        if m := re.search(r"This Executable was built on: (.*)", text):
            self.build_line = m.group(0).strip()
        if lines := [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("[#", "[=", "[-"))]:
            self.last_line.setText(lines[-1][:200])

    def _progress(self, title, frac):
        self.step.setText(title or self.step.text())
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(frac * 1000))

    def _tick(self):
        if self.queue.current:
            self.elapsed.setText(duration(time.time() - self.started))
        for i in range(self.jobs.topLevelItemCount()):
            it = self.jobs.topLevelItem(i)
            j = it.data(0, QtCore.Qt.UserRole)
            if j.get("started"):
                it.setText(3, duration((j.get("ended") or time.time()) - j["started"]))

    def _cancel_current(self):
        if self.queue.current:
            self.queue.cancel(self.queue.current["id"])

    def _jobs_changed(self):
        sel = self._selected_job()
        self.jobs.clear()
        for j in self.queue.jobs:
            self.tree.update_job(j)
            started = time.strftime("%H:%M:%S", time.localtime(j["started"])) if j.get("started") else ""
            it = QtWidgets.QTreeWidgetItem(self.jobs, [j["title"], j["status"], started, ""])
            it.setData(0, QtCore.Qt.UserRole, j)
            it.setIcon(1, theme.icon(STATUS_ICON.get(j["status"], "queue")))
            if sel and j["id"] == sel["id"]:
                self.jobs.setCurrentItem(it)
        self._tick()
        running = sum(j["status"] == "running" for j in self.queue.jobs)
        queued = sum(j["status"] == "queued" for j in self.queue.jobs)
        self.queue_btn.setText("No jobs running" if not running else f"1 running" + (f", {queued} queued" if queued else ""))

    def _selected_job(self):
        it = self.jobs.currentItem()
        return it.data(0, QtCore.Qt.UserRole) if it else None

    def _job_cancel(self):
        if j := self._selected_job():
            self.queue.cancel(j["id"])

    def _job_remove(self):
        j = self._selected_job()
        if j and j["status"] == "queued":
            self.queue.cancel(j["id"])
        elif j and j["status"] != "running":
            self.queue.jobs.remove(next(x for x in self.queue.jobs if x["id"] == j["id"]))
            self.queue.changed.emit()

    def _job_rerun(self, j=None):
        j = j or self._selected_job()
        id = j and self._queue(j["cwd"], j["argv"], j["title"])
        if id:
            self.meta[id] = dict(self.meta.get(j["id"], {"workflow": None, "inputs": {}}))
        return id

    def show_bottom(self, tab, end=False):
        self.bottom_dock.show()
        self.bottom.setCurrentIndex(tab)
        if end:
            self.log.moveCursor(QtGui.QTextCursor.End)
