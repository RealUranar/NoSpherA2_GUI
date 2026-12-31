"""The main window's smaller promises: what a message, a menu, a button or a list says and does."""
import json, os, shutil
import numpy as np
import pytest
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
from test_app import DATA, REPO, XYZ, _folders, _job, _rows, make, needs_dll, wait  # noqa: F401 (make: a fixture)

CIF = "data_x\n_cell_length_a 10\n_cell_length_b 11\n_cell_length_c 12\n_cell_angle_alpha 90\n_cell_angle_beta 90\n_cell_angle_gamma 90\n" \
      "loop_\n_atom_site_label\n_atom_site_type_symbol\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nO1 O 0.1 0.2 0.3\n"


@pytest.fixture
def menus(monkeypatch):
    """Context menus are not opened: their entries are kept, {text: action}."""
    got = []

    class Menu(QtWidgets.QMenu):
        def exec(self, *a):
            got.append({x.text(): x for x in self.actions()})
    monkeypatch.setattr(QtWidgets, "QMenu", Menu)
    return got


def _menu(w, it, menus):
    w.tree.scrollToItem(it)
    w._tree_menu(w.tree.visualItemRect(it).center())
    return menus[-1]


# ---- files that cannot be opened, and those opened before ------------------------------------------------------------
def test_a_file_that_belongs_to_a_task_says_where(make, tmp_path):
    w = make()
    for name, word in (("a.hkl", "Form factors for a refinement"), ("a.res", "CIF"), ("a.npy", "fitted density"), ("a.toml", "DUSK")):
        (tmp_path / name).write_text("x")
        w.open_path(tmp_path / name)
        assert word in w.banner.text.text() and "cannot open" not in w.banner.text.text()


def test_only_files_that_opened_are_remembered(make, tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.app_scene.ASYNC_BYTES", 10)  # maps are read in a thread
    w = make()
    a, _ = _folders(tmp_path)
    text = (a / "map.cube").read_text()
    for name, body in (("cut.cube", text[:len(text) // 2]), ("empty.cube", ""), ("a.hkl", "1"), ("bad.xyz", "3\nx\nO 0\n"), ("cut.nbo.json", "{")):
        (tmp_path / name).write_text(body)
        w.banner.hide()
        w.open_path(tmp_path / name)
        assert wait(lambda: not w.banner.isHidden() and w.banner.tag == "file", 30000), name
        assert str(tmp_path) not in w.banner.text.text() and w.banner.text.text().count(name) <= 2
    assert not w._load("recent_files")
    w.open_path(a / "one.xyz")
    w.open_path(a / "map.cube")
    assert wait(lambda: len(w._load("recent_files")) == 2, 30000)
    assert [Path(r["path"]).name for r in w._recent()] in (["map.cube", "one.xyz"], ["one.xyz", "map.cube"])


def test_open_recent_tells_two_files_of_one_name_apart(make, tmp_path):
    w = make()
    for d in ("a & b", "c"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "one.xyz").write_text(XYZ)
        w.open_path(tmp_path / d / "one.xyz")
        assert wait(lambda: not w.reading, 30000)
    texts = [x.text() for x in w.recent_menu.actions()]
    assert len(set(texts)) == 2 and "a && b" in texts[1] and w.recent_menu.toolTipsVisible()


def test_damaged_files_are_told_in_plain_words(tmp_path):
    from nosgui.crystal import read_crystal
    from nosgui.cube import read_cube
    from nosgui.results import read_nbo, read_salted_distance
    from nosgui.scene_io import read_obj
    for name, body, read, words in (
            ("a.nbo.json", '{"npa": [1, ', read_nbo, "a.nbo.json is not a JSON file (it may have been cut short)."),
            ("a_salted_distance.json", '{"atoms": [', read_salted_distance, "it may have been cut short"),
            ("a.cube", "", read_cube, "a.cube is not a complete cube file: its header is empty, cut short or garbled"),
            ("b.cube", "t\nt\n1 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n1 1 0 0 0\n1 2 3\n", read_cube, "b.cube is not a complete cube file: 3 values, expected 2*2*2*1"),
            ("a.cif", CIF.replace("_a 10", "_a 0"), read_crystal, "a.cif has a unit cell with a length or angle of 0."),
            ("a.obj", "v 0 0 0\nv 1 0 0\nv 0 1 0\n", read_obj, "it has no triangles")):
        (tmp_path / name).write_text(body)
        with pytest.raises(ValueError) as e:
            read(tmp_path / name)
        assert words in str(e.value) and str(tmp_path) not in str(e.value)


@needs_dll
def test_a_cut_wavefunction_says_what_is_wrong_with_it(tmp_path):
    from nosgui.structure import load_structure
    from test_worker import DLL
    data = (REPO / "tests/epoxide_gbw/epoxide.gbw").read_bytes()
    (tmp_path / "cut.gbw").write_bytes(data[:len(data) // 2])
    with pytest.raises(ValueError, match="cut.gbw: it is incomplete or not an ORCA file") as e:
        load_structure(tmp_path / "cut.gbw", DLL)
    assert "4294967295" not in str(e.value)


# ---- letters NoSpherA2 cannot be given --------------------------------------------------------------------------------
def test_letters_outside_the_code_page_are_named_before_run(make, tmp_path, monkeypatch):
    monkeypatch.setattr("nosgui.worker.refused_letters", lambda texts: "".join(c for c in "γ中" if c in "".join(texts)))  # as Windows' 1252 has it
    w = make()
    w.set_library(None)
    p = w.show_workflow("maps", example=True)
    assert not any("cannot take the letters" in x for x in p.problems())
    d = tmp_path / "γ中"
    d.mkdir()
    shutil.copy(p.files["wfn"], d / "epoxide.gbw")
    p.set_input("wfn", str(d / "epoxide.gbw"))
    assert any("“γ中”" in x and str(d) in x and "ANSI code page" in x for x in p.problems())
    q = w.show_workflow("dusk")
    for name, refused in (("one.xyz", False), ("one γ.xyz", True)):  # DUSK is given names relative to its folder
        (d / name).write_text(XYZ)
        q.set_xyz(d / name)
        assert [x for x in q.problems() if "letters “γ”" in x] == q.problems() and bool(q.problems()) == refused


@pytest.mark.skipif(os.name != "nt", reason="Windows ANSI code page only")
def test_the_letters_refused_are_those_of_the_code_page():
    from nosgui.worker import refused_letters
    assert refused_letters(["C:/plain (1) & more", "D:/x"]) == ""
    try:
        "\u4e2d".encode("mbcs", "strict")
    except UnicodeEncodeError:
        assert refused_letters(["C:/a\u4e2d", "\u4e2db"]) == "\u4e2d"


# ---- project folder and tree ------------------------------------------------------------------------------------------
def test_the_list_of_files_follows_the_folder(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    w.tree.folder.child(1).setCheckState(0, QtCore.Qt.Checked)
    assert wait(lambda: len(w.scene.keys()) == 1, 30000)
    w.tree.setCurrentItem(w.tree.folder.child(1))
    w.tree.folder.setExpanded(False)
    shutil.copyfile(a / "map.cube", a / "a new.cube")
    w.refresh_folder()  # as when the window is activated
    assert wait(lambda: "a new.cube" in _rows(w), 30000)
    assert [it.checkState(0) for it in w.tree.items_for(a / "map.cube")] == [QtCore.Qt.Checked]  # ticks, selection and fold stay
    assert w.tree.currentItem() in w.tree.items_for(a / "map.cube") and not w.tree.folder.isExpanded()
    w.tree.folder.setExpanded(True)
    for i in range(80):
        (a / f"z{i:02}.xyz").write_text(XYZ)
    w.refresh_folder()
    assert wait(lambda: w.tree.folder.childCount() > 80, 30000)
    bar = w.tree.verticalScrollBar()
    bar.setValue(bar.maximum() - 1)
    at = bar.value()
    (a / "z99.xyz").write_text(XYZ)
    w.refresh_folder()
    assert wait(lambda: "z99.xyz" in _rows(w), 30000) and bar.value() == at > 0  # nor does the tree jump
    j = _job(w, a, 1, "done")
    w.tree.set_outputs(j, [{"kind": "cube", "path": a / "a new.cube", "label": "New"}], w.can_show)
    w.refresh_folder(True)
    assert wait(lambda: "a new.cube" not in _rows(w), 30000)  # listed once, under its job
    w._tree_remove(w.tree.jobs[1])
    assert wait(lambda: "a new.cube" in _rows(w), 30000)


def test_a_file_listed_while_its_job_ran_is_then_only_under_the_job(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    j = _job(w, a, 1, "running")
    shutil.copyfile(a / "map.cube", a / "a new.cube")
    w.refresh_folder()  # the user came back to the window before the job ended
    assert wait(lambda: "a new.cube" in _rows(w), 30000)
    j.update(status="done", ended=2.0, code=0, outputs=[{"kind": "cube", "path": a / "a new.cube", "label": "New"}])
    w._job_finished(j)
    assert wait(lambda: "a new.cube" not in _rows(w), 30000) and w.tree.items_for(a / "a new.cube")


def test_a_folder_that_is_gone_is_said_at_the_start_and_leaves_the_list(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    w.close()
    shutil.rmtree(a)
    w = make()
    assert not w.banner.isHidden() and str(a) in w.banner.text.text() and w.project is None
    assert str(a) in [r["path"] for r in w._load("recent_folders")]  # a network drive may only be off
    w.banner.button.click()
    assert str(a) not in [r["path"] for r in w._load("recent_folders")] and not w.settings.value("project") and w.banner.isHidden()


def test_atoms_that_come_from_a_map_are_named_in_the_tree(make, tmp_path):
    w = make()
    a, _ = _folders(tmp_path)
    (a / "one.xyz").unlink()
    w.open_folder(a)
    w.tree.folder.child(0).setCheckState(0, QtCore.Qt.Checked)
    assert wait(lambda: len(w.scene.keys()) == 1, 30000)
    assert w.tree.structure.child(0).text(0) == "map.cube" and w.tree.structure.child(0).text(1) == "3 atoms"


def test_menus_of_the_project_tree(make, tmp_path, menus):
    w = make()
    w.show()
    a, _ = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str(a / "one.xyz"), 30000)
    w.project_dock.show()
    assert "Open" in _menu(w, w.tree.folder.child(0), menus)
    j = _job(w, a, 1, "done")
    j["ended"] = 2.0
    w.queue.ended.append(j)
    w.queue.changed.emit()
    before = list(_menu(w, w.tree.jobs[1], menus))
    w.queue.clear_finished()
    assert list(_menu(w, w.tree.jobs[1], menus)) == before and "Open log" in before and "Remove from this list" in before


def test_flags_for_olex2_are_no_results_and_numbers_sort_as_numbers(tmp_path):
    from nosgui.results import classify_outputs
    for n in ("x_MO_10.cube", "x_MO_6.cube", "x_rho_esp_shape.obj.stage1", "x_rho_esp_shape.obj"):
        (tmp_path / n).write_text("1")
    assert [Path(o["path"]).name for o in classify_outputs([tmp_path], 0)] == ["x_MO_6.cube", "x_MO_10.cube", "x_rho_esp_shape.obj"]


def test_each_bond_of_an_analysis_has_its_name():
    from nosgui.results import classify
    from nosgui.workflow import declared, load_workflows, output_label
    wf = next(d for d in load_workflows() if d["id"] == "fba")
    names = []
    for f in ("e.gbw_bond_path_0_1.dat", "e.gbw_bond_path_0_2.dat"):
        names.append(output_label(declared(wf, {"wfn": "e.gbw"}, f), classify(f)))
    assert names == ["Bond path, atoms 1-2", "Bond path, atoms 1-3"]


def test_the_inputs_shown_and_recorded_are_those_the_run_reads(make, tmp_path):
    w = make()
    p = w.show_workflow("maps", example=True)
    wfn = p.files["wfn"]
    (tmp_path / "m.xyz").write_text(XYZ)
    p.set_input("xyz", str(tmp_path / "m.xyz"))
    names = lambda: [w.tree.inputs.child(i).text(0) for i in range(w.tree.inputs.childCount())]
    assert names() == [Path(wfn).name]
    p.set_option("source", "dusk")
    assert names() == ["m.xyz"] and p.files["wfn"] == wfn  # kept in its hidden slot
    assert {k: Path(v).name for k, v in p.used_files().items() if v} == {"xyz": "m.xyz"}


# ---- jobs ----------------------------------------------------------------------------------------------------------------
def test_buttons_under_the_job_list_are_on_only_where_they_act(make, tmp_path):
    w = make()
    on = lambda: [n for n, b in w.job_buttons.items() if b.isEnabled()]
    assert on() == [] and w.job_buttons["Remove"].toolTip() == "Select a job first"
    a, _ = _folders(tmp_path)
    for n, s in enumerate(("done", "running", "queued"), 1):
        _job(w, a, n, s)
    w.queue.changed.emit()
    assert on() == ["Clear finished"]
    for row, want in enumerate((["Remove", "Run again…", "Clear finished"], ["Cancel", "Run again…", "Clear finished"], ["Cancel", "Remove", "Run again…", "Clear finished"])):
        w.jobs.setCurrentItem(w.jobs.topLevelItem(row))
        assert on() == want
    w.queue.changed.emit()  # the list is made anew, the job stays chosen
    assert on() == want
    w.queue.jobs.clear()


def test_a_cancelled_job_has_no_error(tmp_path, monkeypatch):
    from nosgui.runner import JobQueue
    from test_runner import FakeRunner
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    q, got = JobQueue(), []
    q.jobFinished.connect(got.append)
    id = q.add("x.dll", tmp_path, ["-rho"], "a")
    q.runner.job["error"] = "GPU in use: XCW J/K on the device"  # what a cut-off run had printed
    q.cancel(id)
    assert got[0]["status"] == "cancelled" and got[0]["error"] is None
    assert "GPU" not in Path(got[0]["record"]).read_text()


# ---- tasks -----------------------------------------------------------------------------------------------------------------
def test_a_result_without_a_view_is_shown_in_its_folder(make, tmp_path, monkeypatch):
    w = make()
    shown = []
    monkeypatch.setattr("nosgui.app_results.show_in_folder", shown.append)
    p = w.show_workflow("tsc_rifit")
    p.set_option("table", "tshb")
    f = tmp_path / "experimental.tshb"
    f.write_bytes(b"\0\1\2" * 9)
    p.show_results([{"kind": "other", "path": f, "label": f.name}], True, "Took 1 s.")
    b, lab = p.findChild(QtWidgets.QPushButton, "showButton"), p.findChild(QtWidgets.QLabel, "outputLabel")
    assert b.text() == "Show in folder" and lab.text() == "Fitted densities for olex2.refine (experimental.tshb)" and lab.isVisibleTo(p)
    b.click()
    assert shown == [f] and p.findChild(QtWidgets.QLabel, "missingOutputs") is None


def test_dusk_has_an_example_and_shows_its_results(make, tmp_path):
    from nosgui import tour
    w = make()
    w.show()
    card = next(c for c in w.start.cards if c.wf["id"] == "dusk")
    card.example.click()
    d = w.dusk
    assert w.pages.currentWidget() is d and d.xyz.name == "epoxide.xyz" and tmp_path in d.xyz.parents and len(d.mol.z) == 7
    d.set_xyz(tmp_path / "gone.xyz")
    d.findChild(QtWidgets.QPushButton, "exampleButton").click()
    assert d.xyz.name == "epoxide.xyz"
    bar = d.scroll.verticalScrollBar()
    assert wait(lambda: bar.maximum() > 0, 30000) and bar.value() == 0
    d.show_results({"argv": ["-occ", "x.toml"], "cwd": str(tmp_path), "outputs": [], "code": 0, "status": "done"})
    assert wait(lambda: bar.value() > 0, 30000)
    bar.setValue(0)
    d.show_results({"argv": ["-wfn", "x"], "cwd": str(tmp_path), "outputs": [], "code": 0, "status": "done"})  # a job after it
    QtWidgets.QApplication.processEvents()
    assert bar.value() == 0
    own = tmp_path / "own.xyz"
    own.write_text(XYZ)
    d.set_xyz(own)
    tour.run_action(w, "dusk-example")
    assert d.xyz == own  # the tour leaves the user's molecule


def test_a_tour_points_at_the_input_that_is_shown(make):
    w = make()
    p = w.show_workflow("maps", example=True)
    assert w.tour_anchor("panel:inputSlot") is p.slots["wfn"]


# ---- look and keyboard ------------------------------------------------------------------------------------------------------
def _contrast(a, b):
    def lum(c):
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF()))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    x, y = sorted((lum(a), lum(b)))
    return (y + 0.05) / (x + 0.05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_secondary_text_is_readable(make, mode):
    from nosgui import theme
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    old = app.styleSheet(), app.palette()
    try:
        theme._apply(app, mode)
        w = make()
        p = w.show_workflow("maps")
        w.show()
        bg = QtGui.QColor(theme.TOKENS[mode]["bg"])
        labels = [l for c in w.start.cards for l in c.findChildren(QtWidgets.QLabel, "hintLabel")]
        for name in ("slotNeeds", "slotState", "stepBadge", "stepStatus", "resultsPlaceholder"):
            labels += p.findChildren(QtWidgets.QLabel, name)
        for l in labels:
            l.ensurePolished()
            c = l.palette().color(l.foregroundRole())
            assert c.alpha() == 255 and (l.text() == "✓" or _contrast(c, bg) > 4.5), (l.objectName(), l.text(), c.name())
        from nosgui.xcw import XcwEditor
        e = XcwEditor()
        e.problem_label.ensurePolished()
        assert _contrast(e.problem_label.palette().color(e.problem_label.foregroundRole()), bg) > 4.5
    finally:
        app.setStyleSheet(old[0])
        app.setPalette(old[1])


def test_a_switch_in_a_menu_shows_its_tick_not_its_icon(make):
    w = make()
    acts = [a for m in w.findChildren(QtWidgets.QMenu) for a in m.actions() if a.isCheckable() and not a.icon().isNull()]
    assert w.a_dark in acts and w.a_labels in acts and not [a.text() for a in acts if a.isIconVisibleInMenu()]


def test_dark_mode_can_follow_the_system_again(make, monkeypatch):
    asked = []
    monkeypatch.setattr("nosgui.main.theme.apply", lambda app, mode: asked.append(mode))
    w = make()
    assert w.a_auto.isChecked()
    w.a_dark.trigger()
    w._retheme()
    assert w.settings.value("theme") in ("dark", "light") and not w.a_auto.isChecked()
    w.a_auto.trigger()
    assert w.settings.value("theme") == "auto" and asked[-1] == "auto"


def test_tab_goes_from_home_to_the_task(make):
    w = make()
    w.show()
    for page in (lambda: w.show_workflow("maps"), lambda: w.show_workflow("esp_surface"), lambda: w.show_workflow("maps"), lambda: w.show_workflow("dusk")):
        page()
        x, at = w.home_link.nextInFocusChain(), w.pages.currentWidget()
        while not (x.isVisible() and x.isEnabled() and x.focusPolicy() & QtCore.Qt.TabFocus):
            x = x.nextInFocusChain()
        assert at.isAncestorOf(x)


def test_the_empty_view_fits_a_narrow_window(make):
    w = make()
    w.show()
    row = w.empty_examples[0].parentWidget()
    row.setParent(None)  # alone: the page around it would give it back its own width
    row.show()
    for width, narrow in ((1200, False), (max(b.sizeHint().width() for b in w.empty_examples) + 20, True)):
        row.resize(width, 200)
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.LayoutRequest)
        row.layout().activate()
        assert (len({b.y() for b in w.empty_examples}) == 3) == narrow
        assert all(b.x() >= 0 and b.geometry().right() < width for b in w.empty_examples)


def test_the_list_of_shortcuts_has_undo_and_the_layer_keys():
    from nosgui.main import SHORTCUTS
    keys = " ".join(k for k, _ in SHORTCUTS)
    assert all(k in keys for k in ("Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+Z", "F2", "Ctrl+D", "Del"))


# ---- All options -----------------------------------------------------------------------------------------------------------
def test_all_options_takes_a_tasks_command_and_can_be_cleared(make, tmp_path):
    w = make()
    (tmp_path / "x.gbw").write_text("")
    w.extra.setText(f'NoSpherA2 -wfn "{tmp_path / "x.gbw"}" -MO 3;5')
    assert w.expert_argv() == ["-wfn", str(tmp_path / "x.gbw"), "-MO", "3;5"] and w._expert_folder() == tmp_path  # as typed
    w.extra.clear()
    for flag in ("-nbo", "-rho_cube"):
        w.form.rows[flag][0].setChecked(True)
    first, second = [a for a in w.expert_argv() if a in ("-nbo", "-rho_cube")]
    assert f"Only {first} runs; {second} is ignored" in w.expert_note.text()
    w.form.rows["-wfn"][1].setText("a.gbw")
    w.extra.setText("-x")
    w.expert_clear.click()
    assert not w.expert_argv() and not w.form.rows["-wfn"][1].text()


def test_descriptions_of_all_options_have_the_height_of_their_text(make):
    w = make()
    w.show()
    w.show_expert()
    QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.LayoutRequest)
    labels = [l for l in w.form.findChildren(QtWidgets.QLabel, "hintLabel") if l.wordWrap()]
    assert len(labels) > 200 and not [l.text() for l in labels if "**" in l.text()]
    assert wait(lambda: not [l for l in labels if l.isVisible() and l.height() < l.heightForWidth(l.width())], 30000)


def test_the_project_panel_keeps_its_width_from_start_to_start(make, tmp_path):
    a, _ = _folders(tmp_path)
    w = make(library=None)
    w.resize(1100, 700)
    w.show()
    w.open_folder(a)
    assert wait(lambda: w.scene.structure is not None and w.project_dock.isVisible() and w.project_dock.width() > 200, 20000)
    was = w.project_dock.width()
    for _ in range(2):
        w.close()
        w = make(library=None)
        w.resize(1100, 700)
        w.show()
        assert wait(lambda: w.scene.structure is not None, 20000)
        assert wait(lambda: abs(w.project_dock.width() - was) < 10, 5000), (w.project_dock.width(), was)


@pytest.mark.skipif(os.name != "nt", reason="the widths are those of the Windows font")
def test_the_crystal_controls_fit_the_panel_of_a_small_window(make, tmp_path):
    from nosgui import theme
    app = QtWidgets.QApplication.instance()
    was = app.styleSheet(), app.palette(), app.font(), app.style().objectName()
    w = make(library=None)
    theme.apply(app, "light")
    try:
        w.resize(1100, 700)
        w.show()
        w.load_structure(shutil.copy(REPO / "tests/disorder/thpp.cif", tmp_path))
        assert wait(lambda: w.scene.crystal is not None, 20000)
        w.side.setCurrentIndex(1)
        w.scene.set_crystal_view("packing", wait=True)
        area = w.scene.crystal_box.parentWidget()
        while not isinstance(area, QtWidgets.QScrollArea):
            area = area.parentWidget()
        assert w.scene.x_pack.isVisible() and w.scene.x_compare.isVisible()
        assert wait(lambda: area.widget().minimumSizeHint().width() <= area.viewport().width(), 5000)
    finally:
        app.setStyleSheet(was[0]), app.setPalette(was[1]), app.setFont(was[2]), app.setStyle(was[3])
