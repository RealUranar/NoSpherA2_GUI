"""End-to-end check of every task on the start page, driven through the real window on the real desktop (the 3D view
needs OpenGL; Qt's offscreen platform has none).

    uv run python tools/e2e_drive.py [--only id,...] [--out docs/e2e]

For each task: click its card, "Try with example data", read the step states, press Run, wait for the job, record what
the Results step, the Project tree, the 3D view, the Results dock and the Log show, cross-check a few numbers against
the files with an independent parse, follow the first "What next?" and check the carried inputs, and save a 1400 x 900
screenshot with the 3D view composited. A task whose density can come from DUSK or SALTED also runs as
<task>@<source> (maps@dusk, maps@salted, esp_surface@salted: "Density from" clicked, then that source's example; the
DUSK one is run a second time to see the wavefunction reused). Extra scenarios (ids usable with --only): mistakes, dusk
(the DUSK panel), tours, xcw_monitor (the XCW monitor: live rows, a clicked step drawn, gaussian_halt, CASCI).
Writes <out>/<nn>-<id>.png and <out>/results.json. Runs under a throw-away settings scope (NOSGUI_SETTINGS); every job
it starts has ended when it quits. One failing task is recorded and the rest go on."""
import argparse, glob, json, os, re, shutil, sys, tempfile, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1400, 900)
JOB_TIMEOUT = 150


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=str(ROOT / "docs" / "e2e"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="nosgui-e2e-"))
    os.environ["NOSGUI_SETTINGS"] = str(scratch / "settings.ini")
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    sys.path.insert(0, str(ROOT / "src"))
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtTest import QTest
    app = QtWidgets.QApplication(sys.argv[:1])
    from nosgui import theme
    from nosgui.main import Main
    from nosgui.project import settings_for
    from nosgui.workflow import expected_outputs, output_name
    from nosgui.views import view_for
    checks = sys.modules[__name__]

    def has_view(o):
        try:
            return view_for(o) is not None
        except Exception:
            return False
    theme.apply(app, "light")
    settings, data = settings_for()
    m = Main(settings, data)
    m.resize(*SIZE)
    m.show()
    L = QtCore.Qt.LeftButton

    def settle(secs=0.8):
        end = time.time() + secs
        while time.time() < end:
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)

    def wait_for(cond, secs=JOB_TIMEOUT):
        end = time.time() + secs
        while not cond():
            if time.time() > end:
                return False
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            time.sleep(0.02)
        return True

    def shot(name, tour=None):
        app.processEvents()
        img = m.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)
        p = QtGui.QPainter(img)
        if m.centre.currentWidget() is m.scene and m.scene.isVisible():
            a = m.scene.image(scale=1)
            h, w, c = a.shape
            q = QtGui.QImage(a.tobytes(), w, h, c * w, QtGui.QImage.Format_RGB888 if c == 3 else QtGui.QImage.Format_RGBA8888)
            p.drawImage(QtCore.QRect(m.scene.mapTo(m, QtCore.QPoint()), m.scene.size()), q)
        if tour is not None and tour.active:
            g = m.geometry()
            p.drawPixmap(0, 0, tour.dim.grab())
            p.drawPixmap(tour.bubble.pos() - g.topLeft(), tour.bubble.grab())
        p.end()
        img.save(str(out / f"{name}.png"), "PNG")
        return f"{name}.png"

    def idle():
        return all(j.get("ended") for j in m.queue.jobs)

    def clean():
        """Between tasks: nothing running, results hidden in 3D, the Results list empty, the start page."""
        for j in m.queue.jobs:
            if j["status"] in ("queued", "running"):
                m.queue.cancel(j["id"])
        wait_for(idle, 30)
        for j in m.queue.jobs:
            for o in j["outputs"]:
                if m.key(o) in m.scene.keys():
                    m.display(o, False)
        while m.results.count():
            m.results.removeTab(0, True)
        m._results_empty()
        m.banner.hide()
        m.go_home()
        settle(0.3)

    def steps_of(p):
        return [f"{num} {title}: {status.text() or 'todo'}" for head, badge, label, status, num, title, *_ in p.steps]

    def tables(w):
        """Headings and first rows of every table in a results view (DataTable, QTableWidget, text)."""
        got = []
        for t in w.findChildren(QtWidgets.QWidget):
            if hasattr(t, "tsv") and hasattr(t, "headings"):
                rows = t.tsv().splitlines()
                got.append({"rows": len(rows) - 1, "head": rows[:4]})
            elif isinstance(t, QtWidgets.QTableWidget) and t.rowCount():
                hd = [t.horizontalHeaderItem(c).text() if t.horizontalHeaderItem(c) else "" for c in range(t.columnCount())]
                rows = [[(t.item(r, c).text() if t.item(r, c) else "") for c in range(t.columnCount())] for r in range(min(3, t.rowCount()))]
                got.append({"rows": t.rowCount(), "head": ["\t".join(hd)] + ["\t".join(r) for r in rows]})
            elif isinstance(t, QtWidgets.QPlainTextEdit):
                got.append({"text": t.toPlainText()[:300]})
        labels = [l.text() for l in w.findChildren(QtWidgets.QLabel) if l.text().strip()][:12]
        return {"tables": got, "labels": labels}

    def results_dock():
        res = []
        for i in range(m.results.count()):
            res.append({"title": m.results.tabText(i), "type": type(m.results.widget(i)).__name__, **tables(m.results.widget(i))})
        return res

    def result_box(p):
        b = p.result_box
        if b is None:
            return {}
        return {"status": (b.findChild(QtWidgets.QLabel, "resultStatus") or QtWidgets.QLabel()).text(),
                "outputs": [l.text() for l in b.findChildren(QtWidgets.QLabel, "outputLabel")],
                "next": [x.text() for x in b.findChildren(QtWidgets.QPushButton, "nextButton")],
                "texts": [l.text() for l in b.findChildren(QtWidgets.QLabel) if l.objectName() not in ("resultStatus", "outputLabel")]}

    def tree_job(j):
        node = m.tree.jobs.get(j["id"])
        if node is None:
            return None
        return {"text": node.text(0), "children": [(node.child(i).text(0), node.child(i).text(1),
                                                    node.child(i).checkState(0) == QtCore.Qt.Checked) for i in range(node.childCount())]}

    def click_card(wid):
        card = next(c for c in m.start.cards if c.wf["id"] == wid)
        m.start.findChild(QtWidgets.QScrollArea) and m.start.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(card)
        settle(0.2)
        QTest.mouseClick(card, L)
        settle(0.3)

    def drawn():
        """Share of the 3D view's pixels that differ from its corner (background): 0 means an empty view."""
        a = m.scene.image(scale=1)[..., :3].astype(int)
        return round(float((abs(a - a[0, 0]).sum(axis=2) > 30).mean()), 4)

    def wait_panel(nj, secs=JOB_TIMEOUT):
        """Until every job since nj ended and none follows (a DUSK stage queues the task when it ends)."""
        ok = True
        for _ in range(3):
            ok = wait_for(lambda: len(m.queue.jobs) > nj and idle(), secs)
            settle(1.5)
            if idle():
                break
        return ok

    def run_task(n, wid, source=None):
        wf = m.workflows[wid]
        r = {"id": wid, "title": wf["title"], "group": wf["group"], "source": source}
        t0 = time.time()
        clean()
        click_card(wid)
        p = m.current_panel()
        r["opened"] = p is not None and p.wf["id"] == wid
        if source:  # "Density from": the radio button, as a user clicks it
            rb = p.findChild(QtWidgets.QRadioButton, f"source_{source}")
            r["source_button"] = rb is not None and rb.isVisible()
            QTest.mouseClick(rb, L)
            settle(0.3)
            r["source_chosen"] = p.source()
        ex = p.findChild(QtWidgets.QPushButton, "exampleButton")
        r["example_button"] = bool(ex and ex.isVisible())
        p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(ex)
        QTest.mouseClick(ex, L)
        struct_in = [i for i in wf["inputs"] if i.get("structure") and p.files.get(i["key"])]
        if struct_in:
            src = Path(p.files[struct_in[0]["key"]]).resolve()
            r["structure_loaded"] = wait_for(lambda: m.scene.structure is not None and Path(m.scene.structure.source).resolve() == src, 40)
        settle(1.0)
        st = p.state()
        r["inputs"] = {i["key"]: (Path(p.files[i["key"]]).name if p.files[i["key"]] else "") for i in wf["inputs"]}
        r["missing_required"] = [i["key"] for i in wf["inputs"] if i.get("required") is True and not p.files[i["key"]]]
        r["atoms"] = len(m.scene.structure.z) if m.scene.structure is not None else None
        r["structure_file"] = Path(m.scene.structure.source).name if m.scene.structure is not None else None
        r["task_structure"] = p.structure() and Path(p.structure()).name
        r["tree_structure"] = m.tree.structure.child(0).text(0) + " " + m.tree.structure.child(0).text(1) if m.tree.structure.childCount() else ""
        r["steps_before"] = steps_of(p)
        r["run_enabled"] = p.run_btn.isEnabled()
        r["problem_text"] = p.problem.text()
        r["command"] = p.command.toPlainText()
        r["produce"] = p.produce.text()
        shot(f"{n}-ready")
        nj = len(m.queue.jobs)
        p.findChild(QtWidgets.QScrollArea).ensureWidgetVisible(p.run_btn)
        QTest.mouseClick(p.run_btn, L)
        t1 = time.time()
        started = wait_for(lambda: len(m.queue.jobs) > nj, 5)
        r["queued"] = started
        if not started:
            r["verdict_hint"] = "Run did not queue a job"
            r["seconds"] = round(time.time() - t0, 1)
            shot(f"{n}")
            return r
        if not wait_panel(nj):
            for x in m.queue.jobs[nj:]:
                m.queue.cancel(x["id"])
            wait_for(idle, 20)
        j = m.queue.jobs[-1]
        r["jobs"] = [(x["title"], x["status"], x["argv"][:1], round((x.get("ended") or 0) - (x.get("started") or 0), 1)) for x in m.queue.jobs[nj:]]
        r["job_seconds"] = round(time.time() - t1, 1)
        settle(2.0)
        r["status"], r["error"], r["code"] = j["status"], j.get("error"), j.get("code")
        cwd = Path(j["cwd"])
        r["cwd"] = str(cwd)
        r["outputs"] = [{"kind": o["kind"], "label": o.get("label"), "file": Path(o["path"]).name, "exists": Path(o["path"]).exists()} for o in j["outputs"]]
        exp = []
        for o in expected_outputs(wf, st):
            pat = output_name(o, wf, st)
            hits = [Path(x) for x in glob.glob(str(cwd / pat))]
            fresh = [x for x in hits if x.stat().st_mtime >= j["started"] - 1]
            listed = any(Path(x["path"]).resolve() in [h.resolve() for h in hits] for x in j["outputs"])
            exp.append({"pattern": pat, "kind": o["kind"], "label": o["label"], "found": len(fresh), "listed": listed})
        r["expected"] = exp
        r["result_box"] = result_box(p)
        r["steps_after"] = steps_of(p)
        r["scene_shown"] = [m.key(o) for o in j["outputs"] if m.key(o) in m.scene.keys() and m.tree.items_for(o["path"])
                            and m.tree.items_for(o["path"])[0].checkState(0) == QtCore.Qt.Checked]
        r["centre_is_scene"] = m.centre.currentWidget() is m.scene
        r["results_dock"] = results_dock()
        plan = p.display_plan(j["outputs"]) if j["status"] == "done" else []
        prim = next((e for e in plan if e["primary"]), None)
        r["primary"] = m.key(prim["output"]) if prim else None
        r["selected"] = m.scene.sel
        r["plan_tables"] = sorted({Path(e["path"]).name for e in plan if e["as"] == "table" and has_view(e["output"])})
        r["dock_files"] = [Path(m.results.list.item(i).toolTip()).name for i in range(m.results.count())]
        nb = p.result_box.findChildren(QtWidgets.QPushButton, "nextButton") if p.result_box else []
        vp = p.scroll.viewport()
        r["next_visible"] = bool(nb) and vp.rect().contains(nb[0].mapTo(vp, QtCore.QPoint(0, nb[0].height() - 1)))
        r["problem_after"] = p.problem.text()
        r["tree"] = tree_job(j)
        r["banner"] = m.banner.text.text() if m.banner.isVisibleTo(m) else ""
        r["log_tail"] = m.log.toPlainText().splitlines()[-8:]
        try:
            r["checks"] = checks.check(wid, j, cwd, r)
        except Exception as e:
            r["checks"] = [f"check crashed: {e!r}"]
        r["drawn"] = drawn() if r["centre_is_scene"] else None
        r["atoms_coloured"] = getattr(m.scene, "atom_values", None) is not None
        r["screenshot"] = shot(f"{n}")
        if source == "dusk" and j["status"] == "done":  # Run again, nothing changed: the wavefunction is reused
            nj2 = len(m.queue.jobs)
            QTest.mouseClick(p.run_btn, L)
            wait_for(lambda: len(m.queue.jobs) > nj2, 5) and wait_panel(nj2)
            r["rerun"] = {"jobs": [(x["title"], x["status"], x["argv"][:1]) for x in m.queue.jobs[nj2:]],
                          "outputs": result_box(p).get("outputs", [])[:3]}
        # a user who sees no table clicks "Show" on the first non-log output of step 4
        if p.result_box and not r["results_dock"]:
            for lab, b in zip(p.result_box.findChildren(QtWidgets.QLabel, "outputLabel"), p.result_box.findChildren(QtWidgets.QPushButton, "showButton")):
                if not lab.text().startswith("Log:"):
                    n0 = m.results.count()
                    b.click()
                    settle(0.8)
                    r["show_clicked"] = {"output": lab.text(), "opened": [m.results.tabText(i) for i in range(n0, m.results.count())],
                                         "view": [type(m.results.widget(i)).__name__ for i in range(n0, m.results.count())],
                                         "banner": m.banner.text.text() if m.banner.isVisibleTo(m) else ""}
                    if m.results.count() > n0:
                        r["show_clicked"]["screenshot"] = shot(f"{n}-show")
                    break
        # What next? the first suggestion, and what it carries
        nb = p.result_box.findChildren(QtWidgets.QPushButton, "nextButton") if p.result_box else []
        if nb:
            x, carry = p.offered[0]  # only the suggestions this run can feed are shown
            want = carry["inputs"]
            r["next_text"] = nb[0].text()
            QTest.mouseClick(nb[0], L)
            settle(1.0)
            q = m.current_panel()
            r["next"] = {"to": x["workflow"], "opened": (q.wf["id"] if q is not None else (m.pages.currentWidget().objectName() or type(m.pages.currentWidget()).__name__)),
                         "declared_carry": x.get("carry", {}), "carried": {k: Path(v).name for k, v in want.items()},
                         "arrived": {k: Path(q.files.get(k, "")).name for k in want} if q is not None else {},
                         "problems": q.problems() if q is not None else None,
                         "run_enabled": q.run_btn.isEnabled() if q is not None else None}
            dropped = [k for k in x.get("carry", {}) if k not in want]
            r["next"]["not_carried"] = dropped
        r["seconds"] = round(time.time() - t0, 1)
        return r

    # ---------------------------------------------------------------------------------------------------------
    def mistakes():
        from nosgui.project import example_root
        res = {}
        # Refinement: Run with a missing required file
        clean()
        click_card("tsc_hkl")
        p = m.current_panel()
        QTest.mouseClick(p.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(0.5)
        p.set_input("hkl", "")
        settle(0.3)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p.run_btn, L)
        settle(0.5)
        res["missing_file"] = {"task": "tsc_hkl", "run_enabled": p.run_btn.isEnabled(), "problem": p.problem.text(),
                               "slot_state": p.slots["hkl"].state.text(), "queued": len(m.queue.jobs) > nj, "steps": steps_of(p),
                               "screenshot": shot("m1-missing-file")}
        # Maps: a file of the wrong type dropped on the wavefunction slot
        clean()
        click_card("maps")
        p = m.current_panel()
        QTest.mouseClick(p.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(1.0)
        wrong = example_root("tsc_tables", m.data_dir) / "tsc_tables" / "fixture.tscb"
        slot = p.slots["wfn"]
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(wrong))])
        ev = QtGui.QDropEvent(QtCore.QPointF(10, 10), QtCore.Qt.CopyAction, mime, L, QtCore.Qt.NoModifier)
        slot.dropEvent(ev)
        settle(0.5)
        res["wrong_drop_on_slot"] = {"task": "maps", "file": wrong.name, "slot_file": slot.name.toolTip() or slot.name.text(),
                                     "slot_state": slot.state.text(), "run_enabled": p.run_btn.isEnabled(), "problem": p.problem.text(),
                                     "screenshot": shot("m2-wrong-drop-slot")}
        got = p.drop_files([str(wrong)])  # the same file dropped on the panel
        settle(0.3)
        res["wrong_drop_on_panel"] = {"got": got, "note": p.drop_note.text(), "note_visible": p.drop_note.isVisible()}
        # Analysis: NBO with a wavefunction without contracted basis (.wfn)
        clean()
        click_card("nbo")
        p = m.current_panel()
        QTest.mouseClick(p.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(0.5)
        wfn = example_root("copper_complex", m.data_dir) / "copper_complex" / "test.wfn"
        p.set_input("wfn", str(wfn))
        settle(0.8)
        d = {"task": "nbo", "file": wfn.name, "slot_state": p.slots["wfn"].state.text(), "run_enabled": p.run_btn.isEnabled(),
             "problem": p.problem.text()}
        if p.run_btn.isEnabled():
            nj = len(m.queue.jobs)
            QTest.mouseClick(p.run_btn, L)
            if wait_for(lambda: len(m.queue.jobs) > nj, 5):
                j = m.queue.jobs[-1]
                wait_for(lambda: j.get("ended"), 60)
                settle(1)
                d.update(status=j["status"], error=j.get("error"), banner=m.banner.text.text() if m.banner.isVisibleTo(m) else "",
                         result=result_box(p))
        d["screenshot"] = shot("m3-nbo-wfn")
        res["nbo_wfn"] = d
        # Maps: cancel a running job
        clean()
        click_card("maps")
        p = m.current_panel()
        QTest.mouseClick(p.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(0.5)
        p.set_option("res", 0.02)
        p.set_option("radius", 8.0)
        settle(0.2)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj and m.queue.jobs[-1]["status"] == "running", 10)
        j = m.queue.jobs[-1]
        settle(2.0)
        d = {"task": "maps", "cancel_enabled": m.cancel_btn.isEnabled(), "steps_running": steps_of(p), "run_enabled_while_running": p.run_btn.isEnabled(),
             "run_text_while_running": p.run_btn.text(), "problem_while_running": p.problem.text()}
        d["running_screenshot"] = shot("m4-running")
        QTest.mouseClick(m.cancel_btn, L)
        wait_for(lambda: j.get("ended"), 30)
        settle(1.5)
        d.update(status=j["status"], result=result_box(p), steps=steps_of(p), banner=m.banner.text.text() if m.banner.isVisibleTo(m) else "",
                 log_tail=m.log.toPlainText().splitlines()[-4:], leftover=[x.name for x in Path(j["cwd"]).glob("*_rho.cube")],
                 screenshot=shot("m4-cancelled"))
        res["cancel"] = d
        # Analysis: the same example twice in a row
        clean()
        runs = []
        for k in range(2):
            click_card("basins") if k == 0 else None
            p = m.current_panel()
            if k == 0:
                QTest.mouseClick(p.findChild(QtWidgets.QPushButton, "exampleButton"), L)
                settle(1)
            nj = len(m.queue.jobs)
            QTest.mouseClick(p.run_btn, L)
            wait_for(lambda: len(m.queue.jobs) > nj, 5)
            j = m.queue.jobs[-1]
            wait_for(lambda: j.get("ended"), JOB_TIMEOUT)
            settle(1.5)
            runs.append({"run_text_before": "", "status": j["status"], "outputs": [Path(o["path"]).name for o in j["outputs"]],
                         "result": result_box(p), "scene_keys": list(m.scene.keys()), "results_dock": [m.results.tabText(i) for i in range(m.results.count())],
                         "tree": tree_job(j), "run_text_after": p.run_btn.text(), "problem": p.problem.text()})
        res["twice"] = {"task": "basins", "runs": runs, "screenshot": shot("m5-twice")}
        # Maps then a second task while it runs
        clean()
        click_card("maps")
        p1 = m.current_panel()
        QTest.mouseClick(p1.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(0.5)
        p1.set_option("res", 0.02)
        p1.set_option("radius", 8.0)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p1.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj, 5)
        j1 = m.queue.jobs[-1]
        m.home_link.click()
        settle(0.3)
        click_card("charges")
        p2 = m.current_panel()
        QTest.mouseClick(p2.findChild(QtWidgets.QPushButton, "exampleButton"), L)
        settle(0.8)
        d = {"first": "maps", "second": "charges", "first_status_when_second_opened": j1["status"],
             "second_run_enabled": p2.run_btn.isEnabled(), "second_problem": p2.problem.text()}
        nj = len(m.queue.jobs)
        QTest.mouseClick(p2.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj, 5)
        j2 = m.queue.jobs[-1]
        settle(0.5)
        d["second_status_after_run"] = j2["status"]
        d["queue_button"] = m.queue_btn.text()
        d["problem_after_run"] = p2.problem.text()
        d["steps_second_queued"] = steps_of(p2)
        d["queued_screenshot"] = shot("m6-queued")
        wait_for(lambda: j1.get("ended") and j2.get("ended"), JOB_TIMEOUT)
        settle(2)
        d.update(first_status=j1["status"], second_status=j2["status"], current_panel=m.current_panel().wf["id"] if m.current_panel() else None,
                 first_result=result_box(p1), second_result=result_box(p2), scene_keys=list(m.scene.keys()),
                 banner=m.banner.text.text() if m.banner.isVisibleTo(m) else "", screenshot=shot("m6-both-done"))
        res["second_task"] = d
        return res

    # ---------------------------------------------------------------------------------------------------------
    def dusk():
        from nosgui.project import example_root
        from nosgui.dusk import orbital_energies, parse_scf_log, HARTREE_EV
        res = {}
        clean()
        if not m.DuskPanel:
            return {"error": "no DUSK panel"}
        # 1 quick look on the epoxide: open it in the 3D view, then the card
        ep = example_root("epoxide", m.data_dir) / "epoxide" / "epoxide.gbw"
        m.open_path(ep, remember=False)
        wait_for(lambda: m.scene.structure is not None and Path(m.scene.structure.source).name == "epoxide.gbw", 40)
        settle(0.5)
        click_card("dusk")
        o = m.dusk
        d = {"opened": m.pages.currentWidget() is o, "atoms": len(o.structure().z) if o.structure() is not None else None,
             "slot": o.slot_label.text(), "electrons": o.electrons.text(), "problem": o.problem.text(), "run_enabled": o.run_btn.isEnabled()}
        o.preset_group.button(0).click()
        settle(0.3)
        d["estimate"] = o.estimate.text()
        d["ready_screenshot"] = shot("dusk-1-ready")
        nj = len(m.queue.jobs)
        QTest.mouseClick(o.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj, 5)
        jobs = m.queue.jobs[nj:]
        wait_for(lambda: all(x.get("ended") for x in m.queue.jobs[nj:]), JOB_TIMEOUT)
        settle(2)
        jobs = m.queue.jobs[nj:]
        d["jobs"] = [(x["title"], x["status"], x.get("error")) for x in jobs]
        d.update(_dusk_state(o, jobs, parse_scf_log, orbital_energies, HARTREE_EV))
        d["screenshot"] = shot("dusk-1-quick")
        res["quick_epoxide"] = d
        # 2 Standard DFT on water with the maps afterwards
        water = scratch / "water" / "water.xyz"
        water.parent.mkdir(exist_ok=True)
        water.write_text("3\nwater\nO 0.000000 0.000000 0.117300\nH 0.000000 0.757200 -0.469200\nH 0.000000 -0.757200 -0.469200\n")
        o.set_xyz(water)
        settle(0.5)
        o.preset_group.button(1).click()
        o.do_maps.setChecked(True)
        o.res.setValue(0.2)
        settle(0.3)
        d = {"atoms": len(o.structure().z), "view_atoms": len(m.scene.structure.z) if m.scene.structure is not None else None,
             "estimate": o.estimate.text(), "problem": o.problem.text(), "run_enabled": o.run_btn.isEnabled()}
        nj = len(m.queue.jobs)
        QTest.mouseClick(o.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj, 5)
        wait_for(lambda: len(o.plot.its) >= 3 or all(x.get("ended") for x in m.queue.jobs[nj:]), 60)
        d["running_screenshot"] = shot("dusk-2-running")
        d["running_plot_points"] = len(o.plot.its) if hasattr(o.plot, "its") else None
        wait_for(lambda: all(x.get("ended") for x in m.queue.jobs[nj:]) and len(m.queue.jobs) > nj, 240)
        settle(3)
        jobs = m.queue.jobs[nj:]
        d["jobs"] = [(x["title"], x["status"], x.get("error"), [Path(y["path"]).name for y in x["outputs"]]) for x in jobs]
        d.update(_dusk_state(o, jobs, parse_scf_log, orbital_energies, HARTREE_EV))
        d["scene_keys"] = list(m.scene.keys())
        d["centre_is_scene"] = m.centre.currentWidget() is m.scene
        d["drawn"] = drawn() if d["centre_is_scene"] else None
        d["screenshot"] = shot("dusk-2-dft-maps")
        res["dft_water_maps"] = d
        return res

    def _dusk_state(o, jobs, parse_scf_log, orbital_energies, HARTREE_EV):
        d = {"banner": o.banner.text(), "gap": o.gap.text(), "plot_visible": o.plot.isVisible(), "levels_visible": o.levels.isVisible()}
        d["plot_points"] = len(getattr(o.plot, "its", []) or [])
        d["table"] = [(o.table.item(i, 0).text(), o.table.item(i, 1).text()) for i in range(o.table.rowCount())]
        d["files"] = [Path(f["path"]).name for f in o.files]
        job = next((x for x in jobs if x["argv"][:1] == ["-occ"]), None)
        if job:  # independent: total energy from the DUSK log, HOMO/LUMO from the fchk
            cwd = Path(job["cwd"])
            txt = "\n".join(Path(f).read_text(errors="replace") for f in [cwd / "NoSpherA2_OCC.log", job.get("log") or ""] if f and Path(f).is_file())
            tot = re.findall(r"E = (-?\d+\.\d+)", txt)
            d["scf_log_energy_lines"] = tot[-3:]
            fchk = list(cwd.glob("*.owf.fchk"))
            d["fchk"] = [x.name for x in fchk]
            if fchk:
                d["fchk_homo_lumo"] = checks.fchk_homo_lumo(fchk[-1])
        return d

    # ---------------------------------------------------------------------------------------------------------
    def tours():
        from nosgui.tour import anchor, global_rect, TOURS
        res = {}
        for tid in TOURS:
            clean()
            m.scene.set_structure(None) if tid == "first" and False else None
            t = m.tours.start(tid)
            settle(0.8)
            log = []
            guard = 0
            while t.active and guard < 30:
                guard += 1
                s, i = t.step(), t.i
                settle(0.5)
                a = anchor(m, s["anchor"]) if s.get("anchor") else None
                gr = global_rect(m, a) if s.get("anchor") else None
                e = {"i": i + 1, "title": s["title"], "anchor": s.get("anchor"), "found": a is not None, "on_screen": gr is not None,
                     "bubble_text": t.bubble.text.text()[:160], "next_enabled": t.bubble.next.isEnabled(),
                     "bubble_overlaps_target": bool(gr and QtCore.QRect(t.bubble.pos(), t.bubble.size()).intersects(gr))}
                if gr is not None:
                    e["target_px"] = [gr.width(), gr.height()]
                e["screenshot"] = shot(f"tour-{tid}-{i + 1:02d}", tour=t)
                w = s.get("wait")
                # act as a user would
                if w and w.startswith("task:"):
                    click_card(w[5:])
                elif w == "input:wfn":
                    QTest.mouseClick(m.current_panel().findChild(QtWidgets.QPushButton, "exampleButton"), L)
                elif w == "job_started":
                    QTest.mouseClick(m.current_panel().run_btn, L)
                elif w == "job_done":
                    ok = wait_for(lambda: idle() and m.queue.jobs, JOB_TIMEOUT)
                    settle(1.5)
                    e["job_done_wait"] = ok
                    e["text_after_job"] = t.bubble.text.text()[:120]
                    e["next_enabled_after"] = t.bubble.next.isEnabled()
                elif w == "iso":
                    m.scene.c_iso_box.setText("0.1")
                    m.scene.c_iso_box.editingFinished.emit()
                elif w == "selected":
                    m.scene.click_atom(0)
                elif w == "mode:distance":
                    m.scene.actions()["distance"].trigger()
                elif w == "style":
                    m.scene.actions()["style_sticks"].trigger() if "style_sticks" in m.scene.actions() else next(
                        a for k, a in m.scene.actions().items() if k.startswith("style_")).trigger()
                settle(0.8)
                e["advanced_by_event"] = t.i != i or not t.active
                if t.active and t.i == i:
                    if t.bubble.next.isEnabled():
                        t.bubble.next.click()
                    else:
                        e["stuck"] = True
                        t.close(False)
                settle(0.4)
                log.append(e)
            if w == "mode:distance" or tid == "viewer":
                m.scene.set_mode("select") if hasattr(m.scene, "set_mode") else None
            res[tid] = {"steps": log, "completed": not t.active and guard < 30}
        return res

    # ---------------------------------------------------------------------------------------------------------
    def xcw_monitor():
        """The XCW example: the monitor shows rows while it runs, a clicked step's change against lambda 0 is drawn, then
        a gaussian_halt scan, and an earlier CASCI fit reopened from its SCF.log."""
        from nosgui.xcw_monitor import XcwMonitor
        res = {}

        def tabs_in_view(mon):  # the Results page scrolls: bring the monitor's tabs into view
            a = mon.parentWidget()
            while a is not None and not isinstance(a, QtWidgets.QScrollArea):
                a = a.parentWidget()
            if a is not None:
                a.ensureWidgetVisible(mon.tabs, 0, 0)
        clean()
        p = m.show_workflow("xcw", example=True)
        settle(1)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p.run_btn, L)
        wait_for(lambda: len(m.queue.jobs) > nj, 5)
        wait_for(lambda: isinstance(getattr(m, "_xcw_live", None), XcwMonitor) and len(m._xcw_live.model.rows) >= 3 or idle(), 60)
        live = m._xcw_live
        m.resizeDocks([m.bottom_dock], [600], QtCore.Qt.Vertical)  # room for the monitor
        settle(0.3)
        res["live"] = {"rows": len(live.model.rows), "running": not idle(), "status": live.status.text(),
                       "panel": p.status_text() if hasattr(p, "status_text") else m.step.text(), "screenshot": shot("xcw-live")}
        wait_panel(nj)
        mon = next(m.results.widget(i) for i in range(m.results.count()) if isinstance(m.results.widget(i), XcwMonitor))
        mon.select(len(mon.model.rows) - 1)
        m.task_dock.hide()  # the monitor gets the window's width for the pictures
        m.resizeDocks([m.bottom_dock], [600], QtCore.Qt.Vertical)
        settle(0.5)
        res["done"] = {"rows": len(mon.model.rows), "status": mon.status.text(), "details": mon.details.text(),
                       "tabs": [mon.tabs.tabText(i) for i in range(mon.tabs.count())], "screenshot": shot("xcw-done")}
        nj = len(m.queue.jobs)
        QTest.mouseClick(mon.buttons["difference"], L)
        wait_panel(nj)
        m.resizeDocks([m.bottom_dock], [330], QtCore.Qt.Vertical)  # room for the 3D view
        settle(2)
        res["difference"] = {"jobs": [(x["title"], x["status"]) for x in m.queue.jobs[nj:]], "keys": list(m.scene.keys()),
                             "drawn": drawn() if m.centre.currentWidget() is m.scene else None, "screenshot": shot("xcw-step-difference")}
        mon.tabs.setCurrentIndex(mon.tabs.count() - 1)
        m.resizeDocks([m.bottom_dock], [600], QtCore.Qt.Vertical)
        settle(0.5)
        tabs_in_view(mon)
        settle(0.3)
        res["reflections"] = {"points": len(mon.fofc.lines[1]["x"]) if len(mon.fofc.lines) > 1 else 0, "screenshot": shot("xcw-reflections")}
        # gaussian_halt: the same example with the keyword, run again
        halt = Path(p.files["settings"]).with_name("test_settings_halt.txt")
        halt.write_text(Path(p.files["settings"]).read_text().strip() + " gaussian_halt\n")
        p.set_input("settings", halt)
        settle(0.5)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p.run_btn, L)
        wait_panel(nj)
        mon = next(m.results.widget(i) for i in range(m.results.count()) if isinstance(m.results.widget(i), XcwMonitor))
        tabs = [mon.tabs.tabText(i) for i in range(mon.tabs.count())]
        if "A² (gaussian_halt)" in tabs:
            mon.tabs.setCurrentIndex(tabs.index("A² (gaussian_halt)"))
        settle(0.5)
        tabs_in_view(mon)
        settle(0.3)
        res["halt"] = {"rows": len(mon.model.rows), "lam_star": mon.model.lam_star, "extra": mon.model.extra, "tabs": tabs,
                       "status": [(x["title"], x["status"]) for x in m.queue.jobs[nj:]], "screenshot": shot("xcw-halt")}
        # an earlier CASCI fit, reopened from its SCF.log
        w = m.open_view({"kind": "log", "path": ROOT / "tests/data/xcw/casci/SCF.log", "label": "SCF.log"})
        if isinstance(w, XcwMonitor):
            w.tabs.setCurrentIndex([w.tabs.tabText(i) for i in range(w.tabs.count())].index("CASCI"))
            settle(0.5)
            tabs_in_view(w)
        settle(0.5)
        res["casci"] = {"monitor": isinstance(w, XcwMonitor), "rows": len(w.model.rows) if isinstance(w, XcwMonitor) else 0,
                        "screenshot": shot("xcw-casci")}
        # stopped at a target the third step reaches (GooF 5.60, 4.53, 4.11, … in the example)
        m.task_dock.show()
        m.settings.setValue("xcw/target_goof", 4.2)
        m.settings.setValue("xcw/stop_at_target", True)
        p.set_input("settings", Path(p.files["settings"]).with_name("test_settings.txt"))
        settle(0.5)
        nj = len(m.queue.jobs)
        QTest.mouseClick(p.run_btn, L)
        wait_panel(nj)
        j = m.queue.jobs[nj] if len(m.queue.jobs) > nj else {}
        node = m.tree.jobs.get(j.get("id"))
        steps = [node.child(i) for i in range(node.childCount()) if node.child(i).text(0).startswith("λ")] if node else []
        if steps:
            steps[-1].setExpanded(True)  # the last completed step's files
            m.tree.scrollToItem(node, QtWidgets.QAbstractItemView.PositionAtTop)
        mon = m._xcw_live
        mon.select(len(mon.model.rows) - 1)
        settle(0.8)
        res["stopped"] = {"status": j.get("status"), "note": j.get("stopped"), "rows": len(mon.model.rows),
                          "files": sorted(Path(o["path"]).name for o in j.get("outputs", []) if "NA2_" in str(o["path"])),
                          "screenshot": shot("xcw-stopped-at-target")}
        m.settings.setValue("xcw/stop_at_target", False)
        res["ok"] = bool(res["live"]["rows"] and res["live"]["running"] and res["done"]["rows"] == 6
                         and res["difference"]["drawn"] and any(k.startswith("NA2_0000000_diff") for k in res["difference"]["keys"])
                         and res["reflections"]["points"] == 402 and res["halt"]["lam_star"] and res["casci"]["rows"] == 4
                         and res["stopped"]["status"] == "stopped" and res["stopped"]["rows"] == 3)
        return res

    # ---------------------------------------------------------------------------------------------------------
    order = sorted(m.workflows.values(), key=lambda w: (["Refinement", "Maps and surfaces", "Analysis", "Tools"].index(w["group"]), w["order"]))
    ids = [w["id"] for w in order]
    sourced = ["maps@dusk", "maps@salted", "esp_surface@salted"]  # task@density source: the source's example
    only = [x for x in args.only.split(",") if x]
    todo = [x for x in ids + sourced + ["mistakes", "dusk", "tours", "xcw_monitor"] if not only or x in only]
    rj = out / "results.json"
    allres = json.loads(rj.read_text()) if rj.is_file() and only else {}
    settle(1.5)
    shot("00-start")
    code = 0
    for wid in todo:
        print("==", wid, flush=True)
        t0 = time.time()
        try:
            if wid in m.workflows:
                allres[wid] = run_task(f"{ids.index(wid) + 1:02d}-{wid}", wid)
            elif wid in sourced:
                task, src = wid.split("@")
                allres[wid] = run_task(f"s{sourced.index(wid) + 1}-{task}-{src}", task, src)
            else:
                allres[wid] = {"mistakes": mistakes, "dusk": dusk, "tours": tours, "xcw_monitor": xcw_monitor}[wid]()
        except Exception as e:
            code = 1
            allres[wid] = {"id": wid, "crash": traceback.format_exc()[-1500:]}
            try:
                shot(f"crash-{wid}")
            except Exception:
                pass
        allres[wid]["wall"] = round(time.time() - t0, 1)
        print("   ", allres[wid].get("status", ""), allres[wid]["wall"], "s", flush=True)
        rj.write_text(json.dumps(allres, indent=1, default=str), encoding="utf-8")
    for wid in ids + sourced:
        if wid in allres and "crash" not in allres[wid]:
            allres[wid]["verdict"], allres[wid]["fails"] = verdict(allres[wid])
    rj.write_text(json.dumps(allres, indent=1, default=str), encoding="utf-8")
    for wid in ids + sourced:
        if wid in allres:
            print(f"{wid:20s} {allres[wid].get('verdict', 'crash'):8s} {'; '.join(allres[wid].get('fails', []))}")
    for j in m.queue.jobs:
        if j["status"] in ("queued", "running"):
            m.queue.cancel(j["id"])
    wait_for(idle, 30)
    m.confirm_quit = lambda: True  # its jobs were just cancelled: no question on the real desktop
    m.close()
    app.processEvents()
    if not os.environ.get("E2E_KEEP"):  # E2E_KEEP=1 keeps the example folders with the results
        shutil.rmtree(scratch, ignore_errors=True)
    print("scratch:", scratch)
    return code


def verdict(r):
    """(pass | partial | fail, what is not right) of one task from what run_task recorded. Fail: it does not load,
    run or make its files; partial: it runs but shows the wrong or no result, a check disagrees, or the next step is
    not usable."""
    hard, soft = [], []
    if not (r.get("run_enabled") and r.get("problem_text") == "Ready to run."):
        hard.append(f"not ready: {r.get('problem_text')}")
    if r.get("task_structure") and r.get("structure_file") != r["task_structure"]:
        hard.append(f"3D shows {r.get('structure_file')}, task's is {r['task_structure']}")
    if r.get("status") != "done":
        hard.append(f"job {r.get('status')}: {r.get('error')}")
    if missing := [e["pattern"] for e in r.get("expected", []) if e["kind"] != "log" and not (e["found"] and e["listed"])]:
        hard.append(f"outputs missing or unlisted: {missing}")
    if r.get("primary") and (r["primary"] not in r.get("scene_shown", []) or r.get("selected") != r["primary"]):
        soft.append(f"primary {r['primary']} not drawn+selected (shown {r.get('scene_shown')}, selected {r.get('selected')!r})")
    if missing := [t for t in r.get("plan_tables", []) if t not in r.get("dock_files", [])]:
        soft.append(f"tables not opened: {missing}")
    if bad := [c for c in r.get("checks", []) if not c.startswith("ok")]:
        soft.append(f"checks: {bad}")
    if r.get("banner"):
        soft.append(f"banner: {r['banner'][:120]}")
    if r.get("source") and r.get("source_chosen") != r["source"]:
        hard.append(f"source {r['source']} not chosen ({r.get('source_chosen')})")
    occ = [x for x in r.get("jobs", []) if x[2] == ["-occ"]]
    if r.get("source") == "dusk" and not (occ and occ[0][1] == "done"):
        hard.append(f"no DUSK stage before the task: {r.get('jobs')}")
    if r.get("source") == "salted" and occ:
        hard.append("a SALTED run started DUSK")
    if (rr := r.get("rerun")) and any(x[2] == ["-occ"] for x in rr["jobs"]):
        soft.append("Run again with nothing changed recalculated the wavefunction")
    if r.get("centre_is_scene") and not r.get("drawn"):
        soft.append("the 3D view is empty")
    if r.get("id") == "salted_check" and not r.get("atoms_coloured"):
        soft.append("atoms not coloured by novelty")
    if nx := r.get("next"):
        if nx.get("opened") != nx.get("to"):
            soft.append(f"next opened {nx.get('opened')} not {nx.get('to')}")
        elif nx.get("problems") and "then add" not in r.get("next_text", ""):
            soft.append(f"next step cannot run: {nx['problems'][:2]}")
        if not r.get("next_visible"):
            soft.append("What next? below the fold")
    return ("fail" if hard else "partial" if soft else "pass"), hard + soft


# ---- independent cross-checks: parse the files ourselves and compare with what the window shows ----------------
def fchk_homo_lumo(path):
    """(HOMO, LUMO) in Eh from the alpha orbital energies and the electron count of a .fchk."""
    t = Path(path).read_text(errors="replace")
    na = int(re.search(r"Number of alpha electrons\s+I\s+(\d+)", t).group(1))
    m = re.search(r"Alpha Orbital Energies\s+R\s+N=\s*(\d+)\n(.*?)(?=\n[A-Z])", t, re.S)
    e = [float(x) for x in m.group(2).split()][:int(m.group(1))]
    return e[na - 1], (e[na] if na < len(e) else None)


BOHR3 = 0.529177210903 ** 3


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _table_rows(r):
    """Rows (lists of cells) of every table the Results dock showed, after the header line."""
    return [line.split("\t") for res in r.get("results_dock", []) for t in res["tables"] for line in t.get("head", [])[1:]]


def _cif_atoms(path):
    """Number of rows in the _atom_site loop (labels) of a CIF."""
    lines = Path(path).read_text(errors="replace").splitlines()
    for i, l in enumerate(lines):
        if l.strip() == "loop_" and i + 1 < len(lines) and lines[i + 1].strip().startswith("_atom_site_label"):
            k = i + 1
            while k < len(lines) and lines[k].strip().startswith("_"):
                k += 1
            n = 0
            while k < len(lines) and lines[k].strip() and not lines[k].strip().startswith(("loop_", "_", "#")):
                n, k = n + 1, k + 1
            return n
    return None


def check(wid, j, cwd, r):
    """Independent parses of the result files against what the window showed; each line says ok or MISMATCH."""
    out = []

    def say(ok, text):
        out.append(("ok: " if ok else "MISMATCH: ") + text)

    rows = _table_rows(r)
    if wid in ("basins", "fba"):
        t = next(cwd.glob("*.eli_log")).read_text(errors="replace")
        m = re.search(r"^\s+1\s+([A-Z][a-z]?)(\d+) core\s+([\d.]+)\s+([\d.]+)", t, re.M)
        lab = f"{m[1]}{int(m[2]) + 1} core"
        shown = next((x for x in rows if x and x[0] == lab), None)
        say(shown is not None and abs(_num(shown[1]) - float(m[3])) < 1e-3 and abs(_num(shown[2]) - float(m[4]) * BOHR3) < 1e-3,
            f"ELI-D {lab}: file {m[3]} e, {float(m[4]) * BOHR3:.4f} A^3 (from {m[4]} bohr^3); table {shown[1:3] if shown else None}")
        q = next(cwd.glob("*.qtaim_log")).read_text(errors="replace").split("QTAIM basins: populations")[-1].split("total in basins")[0]
        ch = [float(x) for x in re.findall(r"^\s+\d+\s+[A-Z][a-z]?\d+\s+[\d.]+\s+(-?[\d.]+)\s+[\d.]+", q, re.M)]
        say(abs(sum(ch)) < 0.05, f"QTAIM charges of {len(ch)} atoms sum to {sum(ch):+.4f} e (neutral molecule)")
        cp = re.search(r"NCP (\d+), BCP (\d+), RCP (\d+), CCP (\d+)", (cwd / "NoSpherA2.log").read_text(errors="replace"))
        if cp:
            n, b, rr, c = map(int, cp.groups())
            say(n - b + rr - c == 1 and n == r.get("atoms"), f"critical points {n} nuclear, {b} bond, {rr} ring, {c} cage: n-b+r-c = {n - b + rr - c}")
    if wid in ("nbo", "fba"):
        d = json.loads(next(cwd.glob("*.native.nbo.json")).read_text())
        npa = {f"{a['element']}{a['atom']}": a["charge"] for a in d["npa"]}
        rep = next(cwd.glob("*.nbo_log")).read_text(errors="replace")
        got = {}
        for k, v in re.findall(r"^\s+([A-Z][a-z]?\d+)\s+(-?\d+\.\d+)\s+\d", rep.split("Natural population analysis")[1].split("total")[0], re.M):
            got.setdefault(k, v)
        bad = [k for k, v in npa.items() if k in got and abs(float(got[k]) - v) > 1e-4]
        say(bool(npa) and not bad and abs(sum(npa.values())) < 1e-3, f"NPA charges json vs report for {len(npa)} atoms, sum {sum(npa.values()):+.5f}; O1 {npa.get('O1')}")
        nbo_rows = _table_rows({"results_dock": [x for x in r.get("results_dock", []) if "NBO" in x["title"]]}) or rows
        shown = next((x for x in nbo_rows if x and x[0] == "O1" and len(x) > 1 and _num(x[1]) is not None), None)
        say(shown is not None and abs(_num(shown[1]) - npa["O1"]) < 1e-3, f"Charges tab O1: {shown[:3] if shown else 'not in the first rows of any table'}")
    if wid == "charges":
        lines = (cwd / "epoxide.xyzq").read_text().splitlines()[2:]
        q = [float(l.split()[4]) for l in lines if l.strip()]
        say(len(q) == r.get("atoms") and abs(sum(q)) < 0.01, f"MBIS charges in .xyzq: {len(q)} atoms, sum {sum(q):+.4f}, O1 {q[0]:+.3f}")
    if wid == "rgbi":
        t = next(cwd.glob("*.rgbi_log")).read_text(errors="replace")
        m = re.search(r"^\s+0 -\s+1\s+N -\s+B(?:\s+-?[\d.]+){4}\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", t, re.M)
        say(bool(m) and 0.5 < float(m[1]) < 1.5, f"N-B covalent {m[1]}, ionic {m[2]}, total {m[3]} (dative bond)" if m else "no N-B row")
    if wid == "eqc":
        m = re.search(r"Covalency \(%\)\s+([\d.]+)", next(cwd.glob("*.eqc_log")).read_text(errors="replace"))
        say(bool(m) and 30 < float(m[1]) < 90, f"C-C covalency {m[1] if m else None} %")
    if wid == "interaction_energy":
        t = (cwd / "interaction_energies.txt").read_text()
        pairs = [l.split() for l in t.splitlines() if l and not l.startswith("#")]
        tot = [float(p[-1]) for p in pairs]
        lat = re.search(r"# lattice [\d.]+ \d+(?: -?[\d.]+){5} (-?[\d.]+)", t)
        terms = [float(x) for x in pairs[0][-6:-1]]
        say(abs(sum(terms) - tot[0]) < 0.01 and bool(lat) and -200 < float(lat[1]) < 0,
            f"{len(pairs)} pairs, strongest {min(tot)} kJ/mol, first pair terms sum {sum(terms):.3f} = {tot[0]}; lattice {lat[1] if lat else None} kJ/mol")
    if wid == "polarizability":
        rows_ = [l.split() for l in (cwd / "polarizabilities.dat").read_text().splitlines() if l and not l.startswith("#")]
        q = [float(x[4]) for x in rows_ if x[1] == rows_[0][1]]
        say(abs(sum(q)) < 0.01 and all(float(x[5]) > 0 for x in rows_), f"{len(rows_)} rows, {rows_[0][1]} charges sum {sum(q):+.4f}, C1 a_zz {rows_[0][7]} a.u.")
    if wid.startswith("tsc_") or wid == "xcw":
        from nosgui.results import tsc_summary
        tables = [Path(x) for x in glob.glob(str(cwd / ("NA2_*.tscb" if wid == "xcw" else "*.tsc*"))) if Path(x).stat().st_mtime >= j["started"] - 1]
        for tb in sorted(tables)[-1:]:
            s = tsc_summary(tb)
            shown = next((t for res in r["results_dock"] for t in res["tables"] if "rows" in t), {})
            cif = next(iter(cwd.glob("*.cif")), None)
            n = _cif_atoms(cif) if cif else None
            say(shown.get("rows") == len(s["scatterers"]), f"{tb.name}: {len(s['scatterers'])} scatterers, {s['reflections']} reflections; "
                f"table shows {shown.get('rows')} rows; CIF {cif.name if cif else '-'} has {n} atom rows")
    if wid == "salted_check":
        a = json.loads(next(cwd.glob("*_salted_distance.json")).read_text())["atoms"]
        worst = max((x for x in a if x["nov0"] is not None), key=lambda x: x["nov0"])
        shown = next((t for res in r["results_dock"] for t in res["tables"] if "rows" in t), {})
        say(shown.get("rows") == len(a) == r.get("atoms"), f"{len(a)} atoms in the json, {shown.get('rows')} table rows, "
            f"{r.get('atoms')} in 3D; most novel {worst['element']}{worst['atom']} {worst['nov0']:.3f}")
    if wid == "hirshfeld_surface":
        from nosgui.results import read_face_values
        cols = read_face_values(cwd / "Hirshfeld_surface.dat")
        dn = cols.get("d_norm")
        say(dn is not None and dn.min() < 0 < dn.max(), f"{len(dn) if dn is not None else 0} triangles, d_norm {dn.min():.3f}..{dn.max():.3f} (red spots need < 0)")
    return out


if __name__ == "__main__":
    sys.exit(main())
