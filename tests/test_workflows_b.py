"""Branches of the maps-and-surfaces workflows that their examples do not take (the generic tests run the examples)."""
import json
from nosgui import workflow as W
from test_workflow import flat
from nosgui.forms import build_argv


def load(wid):
    return W.validate(json.loads((W.WORKFLOWS / f"{wid}.json").read_text(encoding="utf-8")), f"{wid}.json")


def names(d, st):
    return [W.output_name(o, d, st) for o in W.expected_outputs(d, st)]


def test_hirshfeld_surface_takes_the_wavefunction_for_the_esp(tmp_path):
    d = load("hirshfeld_surface")
    st = {"asu": str(tmp_path / "asu.xyz"), "pack": str(tmp_path / "pack.xyz"), "wfn": "", "esp": True, "res": 0.1,
          "esp_from": "file", "salted_model": ""}
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-hirshfeld_surface": "asu.xyz pack.xyz"}
    assert "Hirshfeld_surface_esp.obj" not in names(d, st)
    st["wfn"] = str(tmp_path / "mol.gbw")
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-hirshfeld_surface": "mol.gbw pack.xyz"}
    assert "Hirshfeld_surface_esp.obj" in names(d, st)
    st["esp"] = False
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-hirshfeld_surface": "asu.xyz pack.xyz"}
    assert "Hirshfeld_surface_esp.obj" not in names(d, st)
    st.update(esp=True, esp_from="salted", salted_model=str(tmp_path / "Model"))  # the wavefunction is then hidden
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-hirshfeld_surface": "asu.xyz pack.xyz", "-SALTED": "Model"}
    assert "Hirshfeld_surface_esp.obj" in names(d, st)


def test_nci_wavefunction_and_quick_method(tmp_path):
    d = load("nci")
    st = {"wfn": str(tmp_path / "e.gbw"), "unit": "", "surround": "", "method": "wfn", "res": 0.1, "radius": 2.0,
          "colour_max": 0.03, "cpus": 0}
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-rdg": "e.gbw"}  # the colour range belongs to the quick method only
    assert names(d, st) == ["e_rdg.cube", "e_signed_rho.cube", "e_rho.cube", "NoSpherA2_cube.log"]
    st.update(method="promol", unit=str(tmp_path / "a.xyz"), surround=str(tmp_path / "b.xyz"))
    assert flat(W.chosen_for(d, st, tmp_path))["-promol_nci"] == "a.xyz b.xyz 0.95 0.75 0.5 1.0 0.03"
    st["colour_max"] = 0.015
    assert flat(W.chosen_for(d, st, tmp_path))["-promol_nci"] == "a.xyz b.xyz"
    assert "a_b_nci.obj" in names(d, st)
    assert W.problems_for(d, {**st, "wfn": "", "unit": "", "surround": ""}) == [
        "Choose the first molecule (.xyz).", "Choose the second molecule or the surroundings (.xyz)."]
    # the wavefunction method asks for a wavefunction, whatever .xyz files are lying around
    st.update(method="wfn", wfn="")
    assert W.problems_for(d, st) == ["Choose a wavefunction file, or switch the method under Settings to the quick one from two .xyz files."]
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-rdg": ""} and "a_b_nci.obj" not in names(d, st)


def test_hirshfeld_atom_is_counted_from_zero(tmp_path):
    d = load("deformation")
    st = {"wfn": str(tmp_path / "e.gbw"), "hdef": False, "atom": [], "res": 0.1, "radius": 2.0, "cpus": 0}
    assert W.problems_for(d, st)[-1] == "Tick the deformation of every atom, or pick an atom."
    st["atom"] = [0]  # C1 picked in the 3D view
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-wfn": "e.gbw", "-hirsh": "0"}
    assert names(d, st) == ["e_hirsh.cube", "NoSpherA2_cube.log"]


def test_esp_surface_bare_flag_at_the_default_isovalue(tmp_path):
    d = load("esp_surface")
    st = {"wfn": str(tmp_path / "e.gbw"), "iso": 0.002, "res": 0.1, "radius": 2.0, "cpus": 0}
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-wfn": "e.gbw", "-esp_isosurface": ""}
    assert build_argv(flat(W.chosen_for(d, st, tmp_path))) == ["-wfn", "e.gbw", "-esp_isosurface"]


def test_fukui_binary_cubes(tmp_path):
    d = load("fukui")
    st = {"wfn": str(tmp_path / "e.gbw"), "cif": "", "res": 0.1, "radius": 2.0, "format": "cubeb", "cpus": 0}
    assert flat(W.chosen_for(d, st, tmp_path)) == {"-wfn": "e.gbw", "-fukui": "", "-cubeb": ""}
    assert "e_fukui_plus.cubeb" in names(d, st)
