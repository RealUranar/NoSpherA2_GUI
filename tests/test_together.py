"""Parts of the window that meet: a table's colours and marks with the crystal view, messages with picking, pages with folders."""
import shutil
from pathlib import Path
import nosgui, pytest
from test_app import DATA, _folders, cif, make, open_cif, wait  # noqa: F401 (make: a fixture)
from test_window import _expert, fake  # noqa: F401 (fake: a fixture)

EXAMPLES = Path(nosgui.__file__).with_name("examples")


def test_a_result_with_several_parts_colours_the_atoms_by_one(make, tmp_path):
    w = make(library=None)
    w.load_structure(shutil.copy(EXAMPLES / "epoxide_xyz/epoxide.xyz", tmp_path))
    assert wait(lambda: w.scene.structure is not None)
    v = w.open_view({"kind": "table", "path": shutil.copy(DATA / "epoxide_fukui.dat", tmp_path / "e_fukui.dat")})
    a, b = v.widget(0), v.widget(1)
    a.colour.setChecked(True)
    b.colour.setChecked(True)
    assert b.colour.isChecked() and not a.colour.isChecked() and w.scene.atom_values[0] == pytest.approx(b.values[0])
    b.colour.setChecked(False)
    assert w.scene.atom_values is None


def test_marked_rows_stay_marked_in_another_crystal_view(make, tmp_path):
    w = make(library=None)
    open_cif(w, cif(tmp_path))
    f = tmp_path / "a.xyzq"
    s = w.scene.structure
    f.write_text((DATA / "epoxide.xyzq").read_text())
    v = w.open_view({"kind": "charges", "path": f})
    v.atomsSelected.emit([0])
    assert w.scene.halo == [0]
    w.scene.set_crystal_view("cell", wait=True)
    assert wait(lambda: len(w.scene.structure.z) > len(s.z), 20000)
    assert wait(lambda: len(w.scene.halo) > 1, 5000) and {w.scene.asu_index(i) for i in w.scene.halo} == {0}
    w.scene.select_atoms([len(w.scene.structure.z) - 1])
    w.scene.set_crystal_view("asu", wait=True)  # without the atom selected: the row's marks stay all the same
    assert wait(lambda: len(w.scene.structure.z) == len(s.z), 20000) and w.scene.selected == [] and w.scene.halo == [0]
    w.scene.set_crystal_view("cell", wait=True)
    assert wait(lambda: len(w.scene.halo) > 1, 20000)
    v.atomsSelected.emit([])
    assert w.scene.halo == [] and w._marked is None
    w.scene.set_crystal_view("asu", wait=True)
    assert wait(lambda: len(w.scene.structure.z) == len(s.z), 20000) and w.scene.halo == []


def test_a_map_read_meanwhile_does_not_end_picking(make, tmp_path, monkeypatch):
    import nosgui.app_scene
    monkeypatch.setattr(nosgui.app_scene, "ASYNC_BYTES", 0)
    w = make(library=None)
    a, _ = _folders(tmp_path)
    w.load_structure(a / "one.xyz")
    assert wait(lambda: w.scene.structure is not None)
    p = w.show_workflow("interaction_energy")
    w.start_pick(p)
    w.display({"kind": "cube", "path": a / "map.cube", "label": "map"})  # as a finished job of another task does
    assert wait(lambda: "map.cube" in w.scene.keys()) and w.picking is p and "Click atoms" in w.banner.text.text()


def test_each_folders_dusk_page_has_its_own_button(make, tmp_path):
    w = make(library=None)
    if not w.DuskPanel:
        pytest.skip("no DUSK panel")
    a, b = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.scene.structure is not None)
    d = w._show_dusk()
    w.open_folder(b)
    assert wait(lambda: w.scene.structure is not None)
    w._show_dusk().set_xyz(a / "one.xyz")
    w.open_folder(a)
    assert wait(lambda: w.shown_structure() == str((a / "one.xyz").resolve()))
    assert w._show_dusk() is d and d.isAncestorOf(w.dusk_use) and not w.dusk_use.isVisibleTo(d)
    w.scene.select_atoms([0])
    assert w.dusk_use.isVisibleTo(d)


def test_a_dusk_run_that_waited_and_ended_elsewhere_is_not_cancelled(make, tmp_path, fake):
    w = make()
    if not w.DuskPanel:
        pytest.skip("no DUSK panel")
    a, b = _folders(tmp_path)
    w.open_folder(a)
    assert wait(lambda: w.scene.structure is not None)
    d = w._show_dusk()
    _expert(w, a, "-wfn one.xyz -rho")
    d.run_btn.click()
    assert d.waiting
    w.open_folder(b)
    w.queue.runner.end()
    assert wait(lambda: w.queue.current is not None, 10000)
    w.queue.runner.end()
    w.open_folder(a)
    assert w._show_dusk() is d and "SCF converged" in d.banner.text() and not d.busy


def test_a_message_about_a_table_stays_in_its_folder(make, tmp_path):
    w = make(library=None)
    a, b = _folders(tmp_path)
    w.open_folder(a)
    w._table_refused("This table was made for x.xyz.", str(a / "one.xyz"))
    w.open_folder(b)
    assert w.banner.isHidden()
