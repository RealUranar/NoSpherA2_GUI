import shutil
import pytest
from test_worker import DLL, REPO, run_worker


def _make(tmp, src, argv):
    for f in src:
        shutil.copy(REPO / "tests" / f, tmp)
    r = run_worker(tmp, argv)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture(scope="session")
def cubes(tmp_path_factory):
    """Cubes made once per session through the library on coarse grids; the fresh clone tracks only sucrose_diff.cube."""
    if not DLL.exists():
        pytest.skip(f"no DLL at {DLL}")
    tmp = tmp_path_factory.mktemp("cubes")
    _make(tmp, ["epoxide_gbw/epoxide.gbw"], ["-wfn", "epoxide.gbw", "-rho", "-MO", "5", "-resolution", "0.5", "-radius", "2.0"])
    _make(tmp, ["intermolecular_nci/unit.xyz", "intermolecular_nci/surrounding.xyz"],
          ["-resolution", "0.5", "-radius", "0.5", "-promol_nci", "unit.xyz", "surrounding.xyz"])
    return {"rho": tmp / "epoxide_rho.cube", "mo": tmp / "epoxide_MO_5.cube", "nci": tmp / "unit_surrounding_rdg.cube",
            "suc": REPO / "tests/sucrose_fchk_SF/sucrose_diff.cube"}


@pytest.fixture(autouse=True)
def no_shared_settings(monkeypatch):
    """A NOSGUI_SETTINGS left in the shell would be one settings folder for every test: a remembered choice would leak."""
    monkeypatch.delenv("NOSGUI_SETTINGS", raising=False)
