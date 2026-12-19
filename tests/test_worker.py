import json, os, shutil, subprocess, sys
from pathlib import Path
import pytest

REPO = Path(os.environ.get("NOS_REPO", Path(__file__).resolve().parents[1] / ".nosphera2"))
DLL = Path(os.environ.get("NOS_DLL", REPO.parent / ".nos-bin" / ("win/NoSpherA2.dll" if os.name == "nt" else "linux/libNoSpherA2.so")))


def run_worker(cwd, argv):
    job = json.dumps({"dll": str(DLL), "cwd": str(cwd), "argv": argv})
    return subprocess.run([sys.executable, "-m", "nosgui.worker"], input=job, text=True, capture_output=True, timeout=600)


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_rho_cube_from_dll(tmp_path):
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    r = run_worker(tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-out", "job.log"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "epoxide_rho.cube").stat().st_size > 1000
    assert "Properties calculation done" in (tmp_path / "job.log").read_text(errors="replace")


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_bad_input_is_an_error_exit_not_a_crash(tmp_path):
    r = run_worker(tmp_path, ["-wfn", "does_not_exist.gbw", "-rho", "-out", "job.log"])
    assert r.returncode == 0xFFFFFFFF  # err_checkf's exit(-1), returned by run_app in the library
    assert "-wfn: wavefunction does not exist: does_not_exist.gbw" in (tmp_path / "job.log").read_text(errors="replace")


def test_missing_instruction_set_is_one_clear_line(monkeypatch, capsys):
    import ctypes, io
    from nosgui import worker
    fake = type("Lib", (), {"nosphera2_run": staticmethod(lambda argc, argv: 86)})()
    monkeypatch.setattr(ctypes, "CDLL", lambda path: fake)
    monkeypatch.setattr(worker.os, "add_dll_directory", lambda d: None, raising=False)
    monkeypatch.setattr(worker.os, "chdir", lambda d: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"dll": "x", "cwd": ".", "argv": []}'))
    with pytest.raises(SystemExit) as e:
        worker.main()
    assert "instruction set" in str(e.value.code)


@pytest.mark.skipif(not DLL.exists() or os.name != "nt", reason="Windows ANSI code page only")
def test_non_ansi_argument_is_refused_with_a_message(tmp_path):
    r = run_worker(tmp_path, ["-wfn", "Ж.gbw"])
    assert r.returncode == 1 and "ANSI code page" in r.stderr


def test_out_without_a_name_is_refused_before_starting(tmp_path):
    from PySide6 import QtCore
    from nosgui.runner import Runner
    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    with pytest.raises(ValueError):
        Runner().start(DLL, tmp_path, ["-wfn", "a.gbw", "-out"])
