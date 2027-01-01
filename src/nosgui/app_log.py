"""The main window's bottom dock: the log of the running job with its progress, the job list, the Results tab host."""
import html, re, time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import theme
from nosgui.project import STATUS_ICON, duration
from nosgui.runner import stamp


class LogPane:
    """Mixin of main.Main: builds the bottom dock and follows the queue's jobs."""
    log_job = None  # the id of the job the Log tab shows
    TROUBLE = ("no connection", "the cluster does not answer", "not cancelled yet", "the results cannot be copied")  # notes the user must see

    CANCELLING = ("cancelling", "not cancelled yet")

    def _bottom_dock(self):
        log = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(log)
        v.setContentsMargins(6, 6, 6, 6)
        row = QtWidgets.QHBoxLayout()
        self.step = QtWidgets.QLabel("No job running.", minimumWidth=80)
        self.step.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.bar = QtWidgets.QProgressBar(textVisible=False, visible=False, maximumWidth=260)
        self.elapsed = QtWidgets.QLabel(objectName="hintLabel")
        self.cancel_btn = QtWidgets.QPushButton("Cancel", enabled=False, visible=False)  # shown while a job runs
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
        bar, self.log_end = self.log.verticalScrollBar(), True  # at its end the log stays there, in a smaller dock too
        bar.valueChanged.connect(lambda v: setattr(self, "log_end", v >= bar.maximum()))
        bar.rangeChanged.connect(lambda _, top: self.log_end and bar.setValue(top))
        v.addLayout(row)
        v.addWidget(self.last_line)
        v.addWidget(self.log, 1)

        jobs = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(jobs)
        v.setContentsMargins(6, 6, 6, 6)
        self.jobs = QtWidgets.QTreeWidget(rootIsDecorated=False, uniformRowHeights=True)
        self.jobs.setAccessibleName("Jobs")
        self.jobs.setHeaderLabels(["Job", "Status", "Started", "Duration"])
        self.jobs.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.jobs.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        row = QtWidgets.QHBoxLayout()
        self.job_buttons = {}
        for name, fn in (("Cancel", self._job_cancel), ("Remove", self._job_remove), ("Run again…", self._job_rerun),
                         ("Clear finished", self.queue.clear_finished)):
            b = self.job_buttons[name] = QtWidgets.QPushButton(name)
            b.clicked.connect(fn)
            row.addWidget(b)
        self.jobs.currentItemChanged.connect(self._job_buttons)
        row.addStretch()
        v.addWidget(self.jobs, 1)
        v.addLayout(row)

        self.results = ResultList()
        self.results.closed.connect(self._results_empty)
        self.results_stack = QtWidgets.QStackedWidget()
        self.results_stack.addWidget(QtWidgets.QLabel("Tables and plots of a result open here: double-click a charge, "
                                                      "NBO, basin, fingerprint or form-factor result in the Project tree.",
                                                      wordWrap=True, alignment=QtCore.Qt.AlignCenter, objectName="hintLabel"))
        self.results_stack.addWidget(self.results)
        self.bottom = QtWidgets.QTabWidget(documentMode=True)
        self.bottom.addTab(log, "Log")
        self.bottom.addTab(jobs, "Jobs")
        self.bottom.addTab(self.results_stack, "Results")
        self.bottom_dock = self._dock("Log, jobs and results", "bottomDock", self.bottom, QtCore.Qt.BottomDockWidgetArea)
        self.bottom_dock.setTitleBarWidget(QtWidgets.QWidget())
        self.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)
        self.setCorner(QtCore.Qt.BottomLeftCorner, QtCore.Qt.LeftDockWidgetArea)
        self.tick = QtCore.QTimer(self, interval=1000, timeout=self._tick)

    def _job_started(self, j):
        self.tick.start()  # the job list's times, for every running job
        if j.get("where"):
            self.statusBar().showMessage(f"Started on the cluster: {j['title']}", 15000)
            return self.queue.current or self._cluster_log(j)
        if j["argv"][:1] == ["-occ"]:
            self.dusk_timer.start()
        if j.get("beside"):  # the Log tab and the progress bar stay with the queue's job
            return self.statusBar().showMessage(f"Started beside the running job: {j['title']}", 15000)
        self.log.clear()
        self.log_job = j["id"]
        self.started = time.time()
        self.step.setText(f"Running: {j['title']}")
        self.bar.setRange(0, 0)
        self.bar.show()
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.show()
        self.last_line.setText("")
        self._reveal(self.bottom_dock)
        self._reveal(self.project_dock)
        self.show_bottom(0)
        self.banner.clear("job")
        self._tick()

    def _cluster_log(self, j):
        """The end of a cluster job's log in the Log tab, while no job here needs it."""
        self.log_job = j["id"]
        self.step.setText(f"On the cluster: {j['title']}")
        self.log.clear()  # it held another job's
        self.last_line.setText("")
        self._tick()
        self._cluster_news(j)

    def _cluster_news(self, j):
        if j["id"] == self.log_job and j["status"] == "running" and Path(j["log"]).is_file():
            text, was = Path(j["log"]).read_text(encoding="utf-8", errors="replace"), self.log.toPlainText()
            if text != was and not self.log.textCursor().hasSelection():  # lines selected to copy stay until the next look
                bar, at = self.log.verticalScrollBar(), None if self.log_end or not was else self.log.verticalScrollBar().value()
                self.log.setPlainText(text)
                if at is None:
                    self.log_end = True
                    self.log.moveCursor(QtGui.QTextCursor.End)
                bar.setValue(bar.maximum() if at is None else at)
        note, m = j.get("note") or "", self.meta.setdefault(j["id"], {})
        if note.startswith(self.TROUBLE) and m.get("told") != note[:12]:
            m["told"] = note[:12]  # once for each kind: it goes on trying
            self.banner.say(html.escape(f"{j['title']}: {note}"), "warning", tag="connection")
        elif note.startswith(("waiting in the cluster's queue", "job ", "running as", "waits for a running job", "waiting for the results", "checking whether")):  # it has answered
            self._answered(j)
        self._jobs_changed()
        self._sync_panels()

    def _answered(self, j):
        """The banner about the connection goes once no job is in trouble any more."""
        if self.meta.get(j["id"], {}).pop("told", None) and not any(self.meta.get(x["id"], {}).get("told") for x in self.queue.jobs):
            self.banner.clear("connection")

    def _append(self, text):
        bar, end = self.log.verticalScrollBar(), self.log_end  # scrolled up to read, or lines selected to copy: both stay
        c = QtGui.QTextCursor(self.log.document())
        c.movePosition(QtGui.QTextCursor.End)
        c.insertText(text)
        if end:
            bar.setValue(bar.maximum())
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
        elif j := next((j for j in self.queue.jobs if j["id"] == self.log_job and j.get("where") and j["status"] == "running"), None):
            self.elapsed.setText(duration(time.time() - j["started"]))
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
            if j["status"] in ("queued", "running") or self._here(self.meta.get(j["id"], {})):  # not an ended one of another folder
                self.tree.update_job(j)
            started = time.strftime("%H:%M:%S", time.localtime(j["started"])) if j.get("started") else ""
            word = "Stopped early" if j["status"] == "stopped" else j["status"].capitalize()
            it = QtWidgets.QTreeWidgetItem(self.jobs, [j["title"], word, started, ""])
            it.setToolTip(0, "\n".join([*(Path(p).name for p in self.meta.get(j["id"], {}).get("inputs", {}).values() if p), str(j["cwd"])]))
            if j.get("where"):
                note = j.get("note") or ""
                it.setText(1, "Copying results" if note.startswith("copying") else f"{'Cancelling' if note.startswith(self.CANCELLING) else word} (cluster)")
                it.setToolTip(1, j.get("note") or "")
            it.setData(0, QtCore.Qt.UserRole, j)
            it.setIcon(1, theme.icon(STATUS_ICON.get(j["status"], "queue")))
            if sel and j["id"] == sel["id"]:
                self.jobs.setCurrentItem(it)
        self._job_buttons()
        self.tree.drop_unstarted({j["id"] for j in self.queue.jobs})
        self._tick()
        running = sum(j["status"] == "running" for j in self.queue.jobs)
        queued = sum(j["status"] == "queued" for j in self.queue.jobs)
        self.queue_btn.setText(", ".join(f"{n} {word}" for n, word in ((running, "running"), (queued, "queued")) if n) or "No jobs running")

    def _selected_job(self):
        it = self.jobs.currentItem()
        return it.data(0, QtCore.Qt.UserRole) if it else None

    def _job_buttons(self, *_):
        """Each button under the job list only where it does something; else its tooltip says why not."""
        s = (self._selected_job() or {}).get("status")
        for name, on, why in (("Cancel", s in ("queued", "running"), "This job has ended"), ("Remove", s not in (None, "running"), "This job is running: cancel it first"),
                              ("Run again…", s is not None, ""), ("Clear finished", any(j["status"] not in ("queued", "running") for j in self.queue.jobs), "No job has ended")):
            self.job_buttons[name].setEnabled(on)
            self.job_buttons[name].setToolTip("" if on else why if s or name == "Clear finished" else "Select a job first")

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
        """"Run again with these settings": a task's job opens its task with the same files and settings (not run:
        the user looks first); an "All options" or DUSK job, which has no task panel to fill, is queued again."""
        j = j or self._selected_job()
        if not j:
            return None
        meta = self.meta.get(j["id"], {"workflow": None, "inputs": {}})
        if meta.get("workflow") in self.workflows:
            return self.reopen_task(meta["workflow"], meta["inputs"], meta.get("values", {}))
        argv = j["argv"]
        if meta.get("toml"):
            try:
                argv, meta = self._own_input(j, meta)
            except OSError as e:
                return self.banner.say(f"The input of {j['title']} could not be written again: {e.strerror or e}.", "error")
        id = self._queue(j["cwd"], argv, j["title"], where=False if meta.get("disorder") or meta.get("here") else None)
        if id:
            far = next(x for x in self.queue.jobs if x["id"] == id).get("where")
            then = [{**x, "was": stamp(x["needs"])} if x.get("needs") else x for x in meta.get("then_beside") or []]  # on the file as it is now
            self.meta[id] = {**meta, "then_beside": then,
                             # the view may show the profile of the search whose maps these are, not their molecule
                             "structure": meta.get("structure") if (shown := self.meta[id]["structure"]) and shown == meta.get("profile") else shown,
                             "more": False, "told": None, "run": meta.get("run") if far else None}
        return id

    def _own_input(self, j, meta):
        """(argv, meta) to run a DUSK panel job again: every run of the panel writes the same <molecule>.toml, so the
        input this job had goes into a file of its own, and its wavefunction and the jobs on that follow the name."""
        cwd, old = Path(j["cwd"]), Path(j["argv"][1]).stem
        base, taken, n = re.sub(r"_rerun\d+$", "", old), [p.name for p in cwd.iterdir()], 1
        while any(x.startswith(f"{base}_rerun{n}.") for x in taken):
            n += 1
        new = f"{base}_rerun{n}"
        (cwd / f"{new}.toml").write_text(meta["toml"], encoding="utf-8")
        then = []
        for x in meta.get("then", []):
            was = Path(x["needs"]).name
            wfn = new + was[len(old):]
            then.append({**x, "needs": cwd / wfn, "argv": [wfn if a == was else a for a in x["argv"]], "title": x["title"].replace(was, wfn),
                         "part": x.get("part", x["title"])})  # replace_earlier: still the same task as the first run's
        return ["-occ", f"{new}.toml", *j["argv"][2:]], {**meta, "then": then}

    def show_job_log(self, j):
        """The log of job j: the Log tab while it shows that job, else a page of its own in Results."""
        if j is not None and j.get("where") and j["status"] == "running" and not self.queue.current:
            self._cluster_log(j)  # from now on the tab follows it
        if j is None or not j.get("log") or j["id"] == self.log_job:
            return self.show_bottom(0, True)
        if not Path(j["log"]).is_file() and not self.meta.get(j["id"], {}).get("log_text"):
            return self.banner.say(html.escape(f"{j['title']}: {j.get('error') or ''} There is no log of it here."), "error" if j.get("error") else "info", tag="job")
        o = {"kind": "log", "path": j["log"], "label": f"Log of “{j['title']}”", "job": j, "plain": True}
        if kept := self.meta.get(j["id"], {}).get("log_text"):  # the file may be a later run's by now
            o = {**o, "text": kept, "run": time.strftime("%H:%M:%S", time.localtime(j["started"]))}
        self.open_view(o, text=True)

    def show_bottom(self, tab, end=False):
        self.bottom_dock.show()
        self.bottom.setCurrentIndex(tab)
        if end:
            self.log.moveCursor(QtGui.QTextCursor.End)


def leaves(w, path=()):
    """(titles, [(tab widget, index), ...]) of every innermost page of a view's nested tab widgets."""
    if not isinstance(w, QtWidgets.QTabWidget):
        return [(path, [])]
    return [(p, [(w, i)] + sel) for i in range(w.count()) for p, sel in leaves(w.widget(i), path + (w.tabText(i),))]


def _show(sel):
    for tw, i in sel:
        tw.setCurrentIndex(i)


class Title(QtWidgets.QLabel):
    """A line that is cut when there is no room (its tooltip has it whole): a long name neither wraps, which would take
    the height from the table, nor widens the dock and squeezes the Project tree beside it."""
    def __init__(self, text, **k):
        super().__init__(text, **k)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(60)


class ResultList(QtWidgets.QSplitter):
    """The Results tab: one list of results on the left, the chosen one filling the rest under its title, its
    sub-views (a view's own nested tabs, whose bars are hidden) as one row of segments. Keeps QTabWidget's calls."""
    closed = QtCore.Signal()

    def __init__(self):
        super().__init__(QtCore.Qt.Horizontal, childrenCollapsible=False)
        self.list = QtWidgets.QListWidget(objectName="resultList")
        self.list.setAccessibleName("Results")
        self.list.setWordWrap(True)  # long result names wrap: no sideways scrolling in a narrow list
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.list.setResizeMode(QtWidgets.QListView.Adjust)
        self.stack = QtWidgets.QStackedWidget()
        self.addWidget(self.list)
        self.addWidget(self.stack)
        self.setStretchFactor(1, 1)
        self.setSizes([150, 800])
        self.views = []
        self.list.currentRowChanged.connect(self.stack.setCurrentIndex)

    def addTab(self, view, title):
        page = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(page)
        v.setContentsMargins(6, 4, 4, 0)
        head = QtWidgets.QHBoxLayout()
        page.title = Title(f"<b>{title}</b>", objectName="resultTitle")  # one line: the room is the table's
        page.title.setToolTip(title)
        page.file = QtWidgets.QLabel(objectName="hintLabel")
        page.file.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        head.addWidget(page.title, 3)  # the name gets the room; the file name shortens first
        head.addWidget(page.file, 1)
        found = leaves(view)
        for tw in [view, *view.findChildren(QtWidgets.QTabWidget)] if found[0][0] else []:
            tw.tabBar().hide()
        row = QtWidgets.QHBoxLayout()  # their own: beside the title they would squeeze it away
        if len(found) > 1:
            group = QtWidgets.QButtonGroup(page)
            names = [p[-1] for p, _ in found]
            for n, (p, sel) in enumerate(found):
                b = QtWidgets.QToolButton(text=" › ".join(p) if names.count(p[-1]) > 1 else p[-1], checkable=True,
                                          objectName="segment", checked=n == 0)
                b.clicked.connect(lambda _=False, sel=sel: _show(sel))
                group.addButton(b)
                row.addWidget(b)
            row.addStretch()
            _show(found[0][1])
        close = QtWidgets.QToolButton(autoRaise=True, icon=self.style().standardIcon(QtWidgets.QStyle.SP_TitleBarCloseButton))
        close.setAccessibleName(f"Close {title}")
        close.setToolTip("Close this result")
        close.clicked.connect(lambda: self.removeTab(self.indexOf(view), delete=not getattr(view, "follows", False)))
        head.addWidget(close)
        v.addLayout(head)
        v.addLayout(row)
        v.addWidget(view, 1)
        self.views.append(view)
        # in a scroll area: a tall plot scrolls in its page instead of making the dock (and the 3D view) give way for good
        box = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        box.setWidget(page)
        box.title, box.file = page.title, page.file
        self.stack.addWidget(box)
        it = QtWidgets.QListWidgetItem(title)
        it.setToolTip(title)
        self.list.addItem(it)
        return self.count() - 1

    def count(self):
        return len(self.views)

    def widget(self, i):
        return self.views[i]

    def indexOf(self, view):
        return self.views.index(view) if view in self.views else -1

    def currentIndex(self):
        return self.list.currentRow()

    def setCurrentIndex(self, i):
        self.list.setCurrentRow(i)

    def tabText(self, i):
        return self.list.item(i).text()

    def setTabToolTip(self, i, tip):
        self.list.item(i).setToolTip(tip)
        self.stack.widget(i).file.setText(Path(tip).name)
        self.stack.widget(i).file.setToolTip(tip)

    def removeTab(self, i, delete=False):
        """delete=False: the view itself lives on, hidden (the monitor of a running fit still reads its log)."""
        if i < 0:
            return
        page = self.stack.widget(i)
        view = self.views.pop(i)
        self.list.takeItem(i)
        self.stack.removeWidget(page)
        if not delete:
            view.setParent(None)
        page.deleteLater()
        self.closed.emit()
