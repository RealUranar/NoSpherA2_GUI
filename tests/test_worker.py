import json, os, shutil, subprocess, sys
from pathlib import Path
import pytest

REPO = Path(os.environ.get("NOS_REPO", Path(__file__).resolve().parents[1] / ".nosphera2"))
DLL = Path(os.environ.get("NOS_DLL", REPO.parent / ".nos-bin" / ("win/NoSpherA2.dll" if os.name == "nt" else "linux/libNoSpherA2.so")))


def run_worker(cwd, argv, dll=DLL):
    """The worker as the app starts it, but started in the job folder (the worst case for module shadowing)."""
    from nosgui.worker import command, environment
    job = json.dumps({"dll": str(dll), "cwd": str(cwd), "argv": argv})
    return subprocess.run(command(), input=job, text=True, capture_output=True, timeout=600, cwd=cwd, env=environment())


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
    assert r.returncode in (0xFFFFFFFF, 255)  # run_app's -1; a POSIX exit status keeps 8 bits
    assert "-wfn: wavefunction does not exist: does_not_exist.gbw" in (tmp_path / "job.log").read_text(errors="replace")


def test_missing_instruction_set_is_one_clear_line(monkeypatch, capsys):
    import ctypes, io
    from nosgui import worker
    fake = type("Lib", (), {"nosphera2_run": staticmethod(lambda argc, argv: 86)})()
    monkeypatch.setattr(ctypes, "CDLL", lambda path: fake)
    monkeypatch.setattr(worker.os, "add_dll_directory", lambda d: None, raising=False)
    monkeypatch.setattr(worker.os, "chdir", lambda d: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"dll": __file__, "cwd": ".", "argv": []})))
    with pytest.raises(SystemExit) as e:
        worker.main()
    assert "instruction set" in str(e.value.code)


@pytest.mark.skipif(not DLL.exists() or os.name != "nt", reason="Windows ANSI code page only")
def test_non_ansi_argument_is_refused_with_a_message(tmp_path):
    r = run_worker(tmp_path, ["-wfn", "Ж.gbw"])
    assert r.returncode == 1 and "ANSI code page" in r.stderr


def test_out_without_a_name_is_refused_before_starting(tmp_path):
    from PySide6 import QtWidgets
    from nosgui.runner import Runner
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # a later GUI test in the same process needs widgets
    with pytest.raises(ValueError):
        Runner().start(DLL, tmp_path, ["-wfn", "a.gbw", "-out"])


PLANTED = ("json", "ctypes", "os", "nosgui")


def plant(folder):
    """Modules the worker imports, planted in a data folder; each leaves a marker file when imported."""
    for m in PLANTED:
        mark = (folder / f"{m}.imported").as_posix()
        code = f"open({mark!r}, 'w').close()\nraise SystemExit(3)\n"
        if m == "nosgui":
            (folder / m).mkdir()
            (folder / m / "__init__.py").write_text(code)
        else:
            (folder / f"{m}.py").write_text(code)
    return [folder / f"{m}.imported" for m in PLANTED]


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_modules_in_the_job_folder_are_never_imported(tmp_path, monkeypatch):
    shutil.copy(REPO / "tests/epoxide_gbw/epoxide.gbw", tmp_path)
    marks = plant(tmp_path)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))  # left out of the worker's environment
    r = run_worker(tmp_path, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert not any(m.exists() for m in marks) and (tmp_path / "epoxide_rho.cube").exists()


BUNDLED = Path(__file__).resolve().parents[1] / "dist/nosgui-windows-x86_64/python/python.exe"


@pytest.mark.parametrize("exe", [sys.executable, BUNDLED], ids=["source-checkout", "bundled"])
def test_worker_imports_under_isolated_mode(exe, tmp_path, monkeypatch):
    """The worker's flags keep nosgui importable from the editable install (uv run) and from the bundle's
    site-packages, and a planted module in the folder it starts in is never imported."""
    from nosgui.worker import command, environment
    if not Path(exe).exists():
        pytest.skip(f"no {exe}")
    marks = plant(tmp_path)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    flags = command()[1:-2]
    r = subprocess.run([str(exe), *flags, "-c", "import nosgui.worker, json, ctypes, os; print(nosgui.worker.__file__)"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=60, env=environment())
    assert r.returncode == 0, r.stderr
    assert not any(m.exists() for m in marks) and Path(r.stdout.strip()).parent.name == "nosgui"


def test_worker_keeps_the_user_site_packages(tmp_path):
    """A `pip install --user` puts nosgui in the user site-packages: the worker must see it (-I hid it)."""
    from nosgui.worker import command, environment
    r = subprocess.run([*command()[:-2], "-c", "import sys; print(sys.flags.no_user_site, sys.flags.safe_path)"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=60, env=environment())
    assert r.stdout.split() == ["0", "True"], r.stderr


def test_missing_library_is_one_plain_line(tmp_path):
    r = run_worker(tmp_path, ["-wfn", "a.gbw"], dll=tmp_path / "nope" / "NoSpherA2.dll")
    assert r.returncode == 1 and r.stderr.strip() == f"NoSpherA2 library not found: {tmp_path / 'nope' / 'NoSpherA2.dll'}"


@pytest.mark.parametrize("what", ["text file", "python.exe"])
def test_a_file_that_is_not_the_library_is_one_plain_line(tmp_path, what):
    dll = tmp_path / "NoSpherA2.dll"
    if what == "text file":
        dll.write_text("not a library")
    else:
        dll = Path(sys.executable).with_name("python.exe" if os.name == "nt" else Path(sys.executable).name)
    r = run_worker(tmp_path, ["-wfn", "a.gbw"], dll=dll)
    assert r.returncode == 1 and r.stderr.strip() == f"{dll} is not a NoSpherA2 library.", r.stderr
