"""The main window around the tasks: messages, project folders, the Project tree, logs, the job queue and the XCW monitor."""
import io, json, os, shutil, time
import numpy as np
import pytest
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
from test_app import DATA, REPO, _folders, _job, finished, make, needs_dll, wait  # noqa: F401 (make: a fixture)
from test_runner import DLL, FakeRunner


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)


def _expert(w, folder, extra, now=None):
    w.folder_edit.setText(str(folder))
    w.extra.setText(extra)
    return w.run_expert()


def _put(folder, **files):
    for n, text in files.items():
        (folder / n.replace("__", ".")).write_text(text)


# ---- files a run would write over ----------------------------------------------------------------------------------
def test_what_a_command_writes_over_is_kept(tmp_path):
    from nosgui.runner import set_aside
    _put(tmp_path, p1__tscb="1", p2__tscb="2", p1__tsc="mine", combined__tscb="old", RI_COEFS__npy="old")
    assert {a.name: b.name for a, b in set_aside(tmp_path, ["-merge", "p1.tscb", "p2.tscb"]).items()} == \
        {"p1.tsc": "p1_1.tsc", "combined.tscb": "combined_1.tscb"}
    assert (tmp_path / "p1_1.tsc").read_text() == "mine" and (tmp_path / "p1.tscb").is_file()
    assert [k.name for k in set_aside(tmp_path, ["-wfn", "a.gbw", "-write_ri_coefs"]).values()] == ["RI_COEFS_1.npy"]
    _put(tmp_path, p1__tsc="mine", combined__tscb="read")
    assert [k.name for k in set_aside(tmp_path, ["-tscb", "p1.tscb"]).values()] == ["p1_2.tsc"]
    set_aside(tmp_path, ["-merge", "combined.tscb", "p2.tscb"])  # read and written over: it stays for the run, a copy is kept
    assert (tmp_path / "combined.tscb").read_text() == (tmp_path / "combined_2.tscb").read_text() == "read"


@needs_dll
def test_a_merge_gives_the_users_table_back_and_leaves_no_copies(tmp_path):
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    for p in ("p1.tscb", "p2.tscb"):
        shutil.copy(DATA / "labels.tscb", tmp_path / p)
    (tmp_path / "p1.tsc").write_text("mine")
    r, got = Runner(), []
    r.finished.connect(got.append)
    r.start(DLL, tmp_path, ["-merge", "p1.tscb", "p2.tscb"])
    assert wait(lambda: got) and got[0]["code"] == 0, got[0]["error"]
    assert (tmp_path / "p1.tsc").read_text() == "mine" and not (tmp_path / "p2.tsc").exists()
    assert not list(tmp_path.glob("p1_*")) and any(Path(o["path"]).name.startswith("combined") for o in got[0]["outputs"])


@needs_dll
def test_the_cube_log_is_followed(tmp_path):
    from nosgui.runner import Runner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    (tmp_path / "NoSpherA2_cube.log").write_text("an earlier run's\n" * 500)
    r, got, text = Runner(), [], []
    r.finished.connect(got.append)
    r.detail.connect(text.append)
    r.start(DLL, tmp_path, ["-wfn", "epoxide.gbw", "-lap", "-resolution", "0.5"])
    assert wait(lambda: got) and got[0]["code"] == 0, got[0]["error"]
    assert "".join(text) == (tmp_path / "NoSpherA2_cube.log").read_bytes().decode(errors="replace") and "Calculating" in "".join(text)


def test_a_library_without_the_files_it_needs_is_not_called_another_library(tmp_path, monkeypatch):
    from nosgui import worker
    from nosgui.help import for_error
    dll = tmp_path / "NoSpherA2.dll"
    dll.write_bytes(b"")
    monkeypatch.chdir(tmp_path)

    def load(e):
        def cdll(path):
            raise e
        monkeypatch.setattr(worker.ctypes, "CDLL", cdll)
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"dll": str(dll), "cwd": str(tmp_path), "argv": []})))
        with pytest.raises(SystemExit) as x:
            worker.main()
        return str(x.value)
    said = load(FileNotFoundError("Could not find module"))
    assert "a file it needs" in said and "libiomp5md" in said and "is not a NoSpherA2 library" not in said
    assert for_error(said) == for_error(load(OSError("not a valid Win32 application")))


# ---- All options ---------------------------------------------------------------------------------------------------
def test_all_options_replaces_the_one_file_and_checks_values(make, tmp_path, monkeypatch):
    w = make()
    box, edit = w.form.rows["-wfn"]
    picks = iter(["C:/b c.gbw", "C:/d.wfn"])
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", lambda *a, **k: (next(picks), ""))
    pick = box.parentWidget().findChildren(QtWidgets.QToolButton)
    row = next(b for b in pick if b.parentWidget().isAncestorOf(edit))
    edit.setText("C:/a.gbw")
    row.click()
    assert w.form.value("-wfn") == ["C:/b c.gbw"]
    row.click()
    assert w.form.value("-wfn") == ["C:/d.wfn"]
    edit.setText("")
    edit.textEdited.emit("")  # deleted by hand: this unticks it
    box.setChecked(True)
    assert not w.expert_run.isEnabled() and "-wfn needs a file" in w.expert_note.text()
    picks = iter(["C:/d.wfn"])
    row.click()
    assert w.expert_run.isEnabled() and not w.expert_note.text()
    r, redit = w.form.rows["-resolution"]
    r.setChecked(True)
    redit.setText("0,3")
    redit.textEdited.emit("0,3")
    assert not w.expert_run.isEnabled() and "0,3 is not a number" in w.expert_note.text() and "0.3" in w.expert_note.text()
    redit.setText("0.3")
    redit.textEdited.emit("0.3")
    assert w.expert_run.isEnabled()


def test_one_file_or_several():
    from nosgui.forms import SCHEMA, one_file
    s = {f["flag"]: f["syntax"] for f in SCHEMA}
    assert one_file(s["-wfn"]) and one_file(s["-cif"]) and not one_file(s["-merge"])
    assert not one_file("<wfn1> <wfn2>") and one_file("<file> [aux basis...]")


def test_all_options_runs_in_the_open_folder(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert w._expert_folder() == a
    w.form.rows["-wfn"][0].setChecked(True)
    w.form.rows["-wfn"][1].setText(str(tmp_path / "b" / "x.gbw").replace("\\", "/"))
    assert w._expert_folder() == tmp_path / "b"


# ---- messages ------------------------------------------------------------------------------------------------------
def test_a_message_about_a_file_goes_with_the_next_file(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    w.open_path(tmp_path / "gone.xyz")
    assert not w.banner.isHidden() and "is not there" in w.banner.text.text()
    w.open_path(a / "one.xyz", keep=True)  # opened together with it
    assert not w.banner.isHidden()
    w.open_path(a / "one.xyz")
    assert w.banner.isHidden()
    w.open_path(tmp_path / "gone.xyz")
    w.open_folder(b)
    assert w.banner.isHidden()


def test_an_unreadable_structure_does_not_hide_why_a_run_failed(make, tmp_path):
    w = make()
    w.banner.say("Maps failed.", "error", tag="job")
    w._loading = tmp_path / "x.xyz"
    w._structure_read(tmp_path / "x.xyz", None, ValueError("no atoms"))
    assert w.banner.text.text() == "Maps failed." and "no atoms" in w.statusBar().currentMessage()


def test_the_guide_stays_open_while_its_steps_are_done(make):
    w = make()
    w.show()
    w.show_help("user-guide")
    bar = w.help.text.verticalScrollBar()
    assert wait(lambda: bar.maximum() > 400, 5000)
    wait(lambda: False, 500)  # the pictures find their size
    bar.setValue(300)
    w.show_workflow("maps")
    wait(lambda: False, 300)  # the docks take their widths, the text flows anew
    at = bar.value()
    assert w.help.current[0] == "user-guide" and at > 100
    w.help.show_page("queue")
    w.help.go_back()
    assert w.help.current[0] == "user-guide" and abs(bar.value() - at) < 10
    w.help.show_page("queue")
    w.show_workflow("charges")
    assert w.help.current[0] != "queue"  # any other page still follows


def test_the_guide_keeps_its_place_when_its_width_changes(make):
    w = make()
    w.show()
    w.show_help("user-guide")
    text = w.help.text
    bar = text.verticalScrollBar()
    assert wait(lambda: bar.maximum() > 1500, 5000)
    wait(lambda: False, 500)
    bar.setValue(int(0.9 * bar.maximum()))
    top = lambda: text.cursorForPosition(QtCore.QPoint(0, 0)).position()
    at, width = top(), text.width()
    w.resizeDocks([w.help_dock], [w.help_dock.width() - 40], QtCore.Qt.Horizontal)  # as when a first table opens
    assert wait(lambda: text.width() < width and text.place is None and abs(top() - at) < 60, 5000)  # about a line


def test_a_gallery_example_does_not_bring_back_another_ones_maps(make, tmp_path, monkeypatch):
    w = make()
    monkeypatch.setattr(w, "run_current", lambda: None)
    w.open_gallery("density")
    assert wait(lambda: w.scene.structure is not None and not w.reading, 20000)
    a, _ = _folders(tmp_path)
    w.display({"kind": "cube", "path": a / "map.cube", "label": "map", "structure": w.shown_structure()})
    assert wait(lambda: w.scene.keys(), 10000)
    w.open_gallery("critical")  # of the same molecule
    assert wait(lambda: w.scene.structure is not None and not w.reading, 20000)
    wait(lambda: False, 500)
    assert not w.scene.keys()


def test_a_gallery_example_is_shown_alone(make, tmp_path, monkeypatch):
    from nosgui import main
    w = make()
    a, _ = _folders(tmp_path)
    w.open_path(a / "one.xyz")
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.open_path(a / "map.cube")
    assert w.scene.keys()
    opened = []
    monkeypatch.setattr(w, "open_path", lambda p, **k: opened.append(p))
    w.open_gallery(next(g["id"] for g in main.GALLERY if "file" in g))
    assert opened and not w.scene.keys() and w.scene.structure is None
    assert w.tree.items_for(a / "map.cube")[0].checkState(0) == QtCore.Qt.Unchecked
    monkeypatch.undo()
    w.open_path(a / "one.xyz")
    assert wait(lambda: len(w.scene.keys()) == 1, 10000)  # the map comes back with its structure


# ---- project folders and the Project tree --------------------------------------------------------------------------
def test_a_half_filled_task_is_there_when_its_folder_is_opened_again(make, tmp_path):
    w = make()
    a, b = _folders(tmp_path)
    w.open_folder(a)
    p = w.show_workflow("maps")
    p.set_input("wfn", str(a / "one.xyz"))
    p.set_option("res", 0.33)
    d = w._show_dusk()
    d.charge.setValue(1)
    w.open_folder(b)
    assert not w.panels and w.dusk is None
    assert not any(w.show_workflow("maps").files.values()) and w._show_dusk() is not d
    w.open_folder(a)
    assert w.show_workflow("maps") is p and p.values["res"] == 0.33 and p.files["wfn"] == str(a / "one.xyz")
    assert w._show_dusk() is d and d.charge.value() == 1
    w.open_folder(b)
    assert not any(w.show_workflow("maps").files.values())


def test_a_waiting_task_cancelled_from_another_folder_keeps_its_page(make, tmp_path, fake):
    w = make()
    a, b = _folders(tmp_path)
    w.open_folder(a)
    _expert(w, a, "-wfn one.xyz -rho")
    p = w.show_workflow("maps")
    p.set_option("res", 0.33)
    w._run_panel(p, {"argv": ["-wfn", "one.xyz", "-lap"], "cwd": a, "title": "Maps"})
    assert p.job == "queued"
    w.open_folder(b)
    w.queue.cancel(w.queue.jobs[-1]["id"])
    w.open_folder(a)
    assert w.show_workflow("maps") is p and p.values["res"] == 0.33 and p.job == "cancelled"


def test_only_the_last_folders_keep_their_task_pages(make, tmp_path):
    import shiboken6
    from nosgui.app_project import KEPT
    w = make()
    pages = []
    for i in range(KEPT + 2):
        (tmp_path / f"f{i}").mkdir()
        w.open_folder(tmp_path / f"f{i}")
        pages.append(w.show_workflow("maps"))
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    assert not shiboken6.isValid(pages[0]) and all(shiboken6.isValid(p) for p in pages[1:])


def test_opening_the_same_folder_again_keeps_the_ticks(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.scene.structure is not None, 10000)
    w.tree.items_for(a / "map.cube")[0].setCheckState(0, QtCore.Qt.Checked)
    assert wait(lambda: w.scene.keys(), 10000)
    w.open_folder(a)
    assert w.tree.items_for(a / "map.cube")[0].checkState(0) == QtCore.Qt.Checked


def test_rows_of_the_project_tree_name_their_file(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    shutil.copy(a / "map.cube", a / "mol_rho.cube")
    w.open_folder(a)
    row = w.tree.items_for(a / "mol_rho.cube")[0]
    assert row.text(0) == "mol_rho.cube" and "Electron density" in row.toolTip(0) and row.isFirstColumnSpanned()
    j = _job(w, a, 1, "done")
    o = {"kind": "cube", "path": a / "new_rho.cube", "label": "Electron density"}
    w.tree.set_outputs(j, [o], w.can_show)
    row = w.tree.items_for(o["path"])[0]
    assert row.text(0) == "Electron density (new_rho.cube)" and row.isFirstColumnSpanned()
    o["overwritten"] = "Maps"
    w.tree.mark_overwritten()
    assert row.text(1) == "overwritten" and not row.isFirstColumnSpanned()
    shutil.copy(a / "map.cube", tmp_path / "far_rho.cube")
    w.open_path(tmp_path / "far_rho.cube")
    assert w.tree.items_for(tmp_path / "far_rho.cube")[0].text(0) == "far_rho.cube (Electron density)"


def test_one_of_many_files_says_which_it_is():
    from nosgui.workflow import output_label
    cube = lambda n, label="": {"path": f"d/{n}.cube", "label": label}
    d = {"pattern": "{wfn.stem}_HDEF_*.cube", "label": "Deformation of each atom"}
    assert output_label(d, cube("m_HDEF_0"), atoms=["O1", "C2"]) == "Deformation of O1"
    assert output_label(d, cube("m_HDEF_4"), atoms=["O1", "C2"]) == "Deformation of atom 5"
    assert output_label({"pattern": "{wfn.stem}_MO_*.{format}", "label": "Orbitals"}, cube("m_MO_5")) == "Orbital 6"
    assert output_label({"pattern": "{wfn.stem}_NBO_*.cube", "label": "x"}, cube("m_NBO_5")) == "Bond orbital 5"
    assert output_label({"pattern": "{wfn.stem}_eli_*.{format}", "label": "ELI-D per spin"}, cube("m_eli_aa", "ELI-D (alpha-alpha)")) == "ELI-D (alpha-alpha)"
    assert output_label({"pattern": "{wfn.stem}_rho.cube", "label": "Electron density"}, cube("m_rho")) == "Electron density"


def test_a_molecule_file_written_anew_is_read_again(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    p = w.show_workflow("maps")
    w._panel_structure(p, str(a / "one.xyz"))
    assert wait(lambda: w.scene.structure is not None, 10000)
    n = len(w.scene.structure.z)
    w._panel_structure(p, str(a / "one.xyz"))
    assert w.reading is None
    (a / "one.xyz").write_text(f"{n + 1}\n\n" + "".join(f"H 0 0 {i}\n" for i in range(n + 1)))
    os.utime(a / "one.xyz", (time.time() + 5,) * 2)
    w._panel_structure(p, str(a / "one.xyz"))
    assert wait(lambda: len(w.scene.structure.z) == n + 1, 10000)


# ---- logs ----------------------------------------------------------------------------------------------------------
def test_new_lines_leave_a_scrolled_log_and_its_selection_alone(make):
    w = make()
    w.show()
    w.show_bottom(0)
    w._append("".join(f"line {i}\n" for i in range(500)))
    bar = w.log.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    w._append("more\n")
    assert bar.value() == bar.maximum()
    bar.setValue(100)
    c = QtGui.QTextCursor(w.log.document().findBlockByNumber(101))
    c.select(QtGui.QTextCursor.LineUnderCursor)
    w.log.setTextCursor(c)
    at = bar.value()
    w._append("again\n")
    assert bar.value() == at and w.log.textCursor().selectedText() == "line 101" and w.log.toPlainText().endswith("again\n")


def test_the_log_still_follows_after_its_dock_became_smaller(make):
    w = make()
    w.show()
    w.show_bottom(0)
    wait(lambda: False, 300)  # the docks take their sizes
    w._append("".join(f"line {i}\n" for i in range(500)))
    bar = w.log.verticalScrollBar()
    was = bar.maximum()
    w.resizeDocks([w.bottom_dock], [w.bottom_dock.height() - 60], QtCore.Qt.Vertical)
    assert wait(lambda: bar.maximum() > was, 5000) and bar.value() == bar.maximum()
    w._append("more\n")
    assert bar.value() == bar.maximum()


def test_the_log_of_a_job_that_never_started_is_not_an_earlier_runs(make, tmp_path, fake):
    w = make()
    (tmp_path / "NoSpherA2.log").write_text("an earlier run\n")
    _expert(w, tmp_path, "-wfn x.gbw -rho")
    w.queue.runner.job["error"] = "x.gbw is gone"
    w.queue.runner.end(1)
    j = w.queue.jobs[0]
    assert wait(lambda: j["status"] == "failed", 5000)
    w.log_job = None  # the next job has the Log tab
    w.show_job_log(j)
    assert w.results.widget(w.results.currentIndex()).toPlainText() == "x.gbw is gone"


def test_show_log_is_the_log_of_that_job(make, tmp_path, fake):
    w = make()
    (tmp_path / "x.gbw").write_text("")
    first = _expert(w, tmp_path, "-wfn x.gbw -rho")
    w._append("why the first one failed\n")
    w.queue.runner.end(1)
    j = w.queue.jobs[0]
    assert wait(lambda: j["status"] == "failed", 5000)
    w.banner.button.click()  # "Show details": it is still in the Log tab
    assert w.bottom.currentIndex() == 0
    _expert(w, tmp_path, "-wfn x.gbw -lap")
    w._append("the second one\n")
    (tmp_path / "NoSpherA2.log").write_text("the second one\n")
    w.show_job_log(j)
    v = w.results.widget(w.results.currentIndex())
    assert w.bottom.currentIndex() == 2 and v.toPlainText() == "why the first one failed\n" and w.log_job != first
    w.show_job_log(w.queue.jobs[1])
    assert w.bottom.currentIndex() == 0


def test_a_long_log_shows_its_end_and_says_so(make, tmp_path):
    from nosgui.results import LOG_TAIL
    w = make()
    log = tmp_path / "NoSpherA2.log"
    log.write_text("start\n" + "x" * 99 + "\n" + ("y" * 99 + "\n") * 6000 + "the end\n")
    v = w.open_view({"kind": "log", "path": log, "label": "Log"}, text=True)
    assert v.toPlainText().endswith("the end\n") and v.toPlainText().startswith("start") and "shortened" not in w.results.tabText(0)
    log.write_text("start\n" + ("y" * 99 + "\n") * (LOG_TAIL // 100 + 100) + "the end\n")
    v = w.open_view({"kind": "log", "path": log, "label": "Log"}, text=True)
    assert v.toPlainText().endswith("the end\n") and "the last 4 MB" in w.results.tabText(0) and v.textCursor().atEnd()
    (tmp_path / "a.txt").write_text("z" * 500_000)
    w.open_view({"kind": "other", "path": tmp_path / "a.txt", "label": "a"}, text=True)
    assert "the first 400 kB" in w.results.tabText(1)


# ---- runs one after another ----------------------------------------------------------------------------------------
def test_a_run_of_all_options_leaves_the_maps_of_other_runs(make, tmp_path, fake):
    w = make()
    a, _ = _folders(tmp_path)
    for n, flag in (("one_rho", "-rho"), ("one_lap", "-lap")):
        _expert(w, a, f"-wfn one.xyz {flag}")
        shutil.copy(a / "map.cube", a / f"{n}.cube")
        w.queue.runner.job["outputs"] = [{"kind": "cube", "path": a / f"{n}.cube", "label": n}]
        k = len(w.queue.ended)
        w.queue.runner.end(0)
        assert wait(lambda: len(w.queue.ended) > k and w.queue.current is None, 5000)
    assert wait(lambda: len(w.scene.keys()) == 2, 10000), w.scene.keys()


def test_the_map_the_run_before_drew_makes_room_for_this_runs(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    outs = []
    for n in ("one_rho", "one_esp"):
        shutil.copy(a / "map.cube", a / f"{n}.cube")
        outs.append({"kind": "cube", "path": a / f"{n}.cube", "label": n})

    class P:
        def display_plan(self, outs):
            return [{"path": str(o["path"]), "as": "isosurface", "primary": o is outs[-1], "output": o} for o in outs]
    first = _job(w, a, 1, "done", workflow="maps", panel=P())
    first["outputs"] = outs[:1]
    w.show_plan(P().display_plan(outs[:1]), w.meta[1])
    key = w.keys[str(outs[0]["path"])]
    assert w.scene.objs[key]["visible"]
    w.replace_earlier(_job(w, a, 2, "done", workflow="maps", panel=P()), outs)
    assert not w.scene.objs[key]["visible"]


# ---- XCW -----------------------------------------------------------------------------------------------------------
FIT = "-XCW_settings test_settings_halt.txt -do_XCW -cif x.cif"


def _fit(w, tmp_path):
    d = shutil.copytree(DATA / "xcw/halt", tmp_path / "fit")
    logs = {n: (d / n).read_text().splitlines(keepends=True) for n in ("SCF.log", "NoSpherA2.log")}
    for n in logs:
        (d / n).unlink()
    id = _expert(w, d, FIT)
    return d, logs["SCF.log"], id, w._xcw_lives[id]


def _until(lines, lam):
    return "".join(lines[:next(i for i, l in enumerate(lines) if l.startswith(f"Starting XCW SCF solver with lambda = {lam}")) + 1])


def test_closing_the_monitor_of_a_running_fit_only_hides_it(make, tmp_path, fake):
    w = make()
    d, scf, id, mon = _fit(w, tmp_path)
    next(b for b in w.results.findChildren(QtWidgets.QToolButton) if b.accessibleName() == "Close XCW monitor").click()
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    (d / "SCF.log").write_text(_until(scf, "0.01"))
    mon.refresh()  # it goes on reading
    assert mon.model.rows and w.results.count() == 0
    assert w.open_view({"kind": "log", "path": w.queue.jobs[0]["log"], "label": "Log"}) is mon
    assert w.results.count() == 1 and w.results.widget(0) is mon and not mon.isHidden()


def test_the_log_of_a_later_job_is_not_the_closed_monitor(make, tmp_path, fake):
    w = make()
    d, scf, id, mon = _fit(w, tmp_path)
    next(b for b in w.results.findChildren(QtWidgets.QToolButton) if b.accessibleName() == "Close XCW monitor").click()
    w.queue.runner.end(0)
    assert wait(lambda: w.queue.jobs[0].get("ended") and w.queue.current is None, 5000)
    _expert(w, d, "-wfn x.gbw -npa")
    (d / "NoSpherA2.log").write_text("charges\n")
    os.utime(d / "NoSpherA2.log", (time.time() + 5,) * 2)  # coarse clocks
    j = w.queue.jobs[1]
    v = w.open_view({"kind": "log", "path": j["log"], "label": "Log", "job": j}, text=True)
    assert v is not mon and v.toPlainText() == "charges\n"


def test_a_cancelled_fit_says_so(make, tmp_path, fake):
    w = make()
    d, scf, id, mon = _fit(w, tmp_path)
    (d / "SCF.log").write_text(_until(scf, "0.01"))
    mon.refresh()
    w.queue.cancel(id)
    assert wait(lambda: w.queue.jobs[0].get("ended"), 5000)
    assert mon.status.text().startswith("Cancelled at λ = 0.01.") and "keep their files" in mon.status.text()


def test_a_cancelled_fit_lists_its_finished_steps(tmp_path):
    from nosgui.xcw_monitor import read_run
    scf = (DATA / "xcw/halt/SCF.log").read_text().splitlines(keepends=True)
    (tmp_path / "SCF.log").write_text(_until(scf, "0.02"))
    m = read_run(tmp_path, tmp_path / "NoSpherA2.log", None)
    assert [m.has_files(f"NA2_{n}.wfn") for n in ("0000000", "0010000", "0020000")] == [True, True, False]
    assert m.has_files("SCF.log")


def test_a_fit_without_a_step_is_a_failure(tmp_path):
    from nosgui.help import for_error
    from nosgui.runner import Runner
    from nosgui.xcw_monitor import XcwMonitor
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    _put(tmp_path, SCF__log="Starting XCW SCF solver with lambda = 0.00000\nXCW: unable to converge lambda 0.0; stopping the scan\n",
         NoSpherA2__log="NoSpherA2\n")
    r = Runner()
    r.job = {"cwd": tmp_path, "argv": FIT.split(), "started": 0, "stopped": None, "error": None, "title": ""}
    r.log, r.old, r.pos, r.stdout, r.bar, r.kept, r.staged, r.stage_kept = tmp_path / "NoSpherA2.log", None, 0, "", None, {}, [], {}
    r._collect(0, False)
    assert "did not converge" in (r.job["error"] or "") and for_error(r.job["error"])
    w = XcwMonitor(tmp_path)
    assert "unable to converge" in w.status.text()


def test_a_step_asked_for_twice_is_computed_once(make, tmp_path, fake):
    w = make()
    d, _, id, mon = _fit(w, tmp_path)
    _put(d, NA2_0000000__wfn="", NA2_0010000__wfn="")
    w.xcw_step(mon, "density", str(d / "NA2_0010000.wfn"))
    assert len(w.queue.jobs) == 2 and "waits in the job queue" in w.banner.text.text()
    w.xcw_step(mon, "density", str(d / "NA2_0010000.wfn"))
    assert len(w.queue.jobs) == 2 and "already in the job queue" in w.banner.text.text()


def test_the_settings_window_closes_only_when_saved(make, tmp_path, monkeypatch):
    from nosgui.xcw import XcwEditor
    w = make()
    p = w.show_workflow("xcw")
    said, open_after = [], []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    names = iter(["", str(tmp_path / "locked.txt"), str(tmp_path / "s.txt")])
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", lambda *a, **k: (next(names), ""))
    save = XcwEditor.save

    def refuse(self, path):
        if "locked" in str(path):
            raise PermissionError(13, "Permission denied")
        return save(self, path)
    monkeypatch.setattr(XcwEditor, "save", refuse)

    def run(dlg):
        dlg.show()
        ok = dlg.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Save)
        for _ in range(3):
            ok.click()
            open_after.append(dlg.isVisible())
        return dlg.result()
    monkeypatch.setattr(QtWidgets.QDialog, "exec", run)
    w.edit_xcw(p, "settings")
    assert open_after == [True, True, False] and "locked.txt could not be written" in said[0]
    assert (tmp_path / "s.txt").is_file() and p.files["settings"] == str(tmp_path / "s.txt")


# ---- tables and plots ----------------------------------------------------------------------------------------------
def test_values_that_are_not_finite_do_not_break_a_plot(tmp_path):
    from nosgui import views
    from nosgui.xcw_monitor import XcwMonitor
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = np.linspace(0, 2, 40)
    lap = np.where((s > 0.7) & (s < 0.9), np.inf, (s - 1) ** 2 - 0.1)
    v = views.BondProfileView([{"atoms": (0, 1), "s": s, "laplacian": lap, "rho": None}])
    assert np.all(np.isfinite(v.plot.ylim)) and not v.grab().isNull()
    lap[:] = np.nan
    assert not views.BondProfileView([{"atoms": (0, 1), "s": s, "laplacian": lap, "rho": None}]).grab().isNull()
    shutil.copytree(DATA / "xcw/halt", tmp_path / "fit")
    m = XcwMonitor(tmp_path / "fit")
    next(iter(m.model.rows.values()))["goof"] = float("inf")
    m.redraw()
    assert np.all(np.isfinite(m.fit.ylim)) and not m.fit.grab().isNull()


def test_a_table_that_cannot_be_written_is_a_message(tmp_path, monkeypatch):
    from nosgui import views
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    v, said = views.view_for({"kind": "nbo", "path": DATA / "epoxide.native.nbo.json"}), []
    t = v.findChild(views.DataTable)
    monkeypatch.setattr(views.QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path), ""))  # a folder: not writable
    monkeypatch.setattr(views, "QMessageBox", type("Box", (), {"warning": lambda *a: said.append(a[2])}), raising=False)
    t._export()
    assert "could not be written" in said[0]


def test_a_result_with_many_parts_leaves_its_table_the_room(make):
    w = make()
    w.show()
    w.open_view({"kind": "nbo", "path": DATA / "epoxide.native.nbo.json", "label": "Natural bond orbitals of a molecule with a very long name"})
    page = w.results.stack.currentWidget()
    assert page.title.sizePolicy().horizontalPolicy() == QtWidgets.QSizePolicy.Ignored and not page.title.wordWrap()
    b = page.findChildren(QtWidgets.QToolButton, "segment")
    assert b and all(x.geometry().top() >= page.title.geometry().bottom() for x in b)
