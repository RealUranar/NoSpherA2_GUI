import os, subprocess, sys, threading
import pytest
from PySide6 import QtWidgets
from test_worker import DLL

from nosgui import debug
from nosgui.project import DEV_LIB


def boom():
    raise ValueError("a bad value")


def test_excepthook_writes_crash_log(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(debug, "FOLDER", tmp_path / "data")
    try:
        boom()
    except ValueError:
        debug.excepthook(*sys.exc_info())
    text = (tmp_path / "data" / "crash.log").read_text(encoding="utf-8")
    assert "ValueError: a bad value" in text and "in boom" in text
    assert f"Python {sys.version.split()[0]}" in text and "Qt " in text and "Library: " in text
    assert "ValueError" in capsys.readouterr().err  # still printed for a console


def test_thread_excepthook_appends_with_thread_name(tmp_path, monkeypatch):
    monkeypatch.setattr(debug, "FOLDER", tmp_path)
    monkeypatch.setattr(threading, "excepthook", debug.thread_excepthook)
    monkeypatch.setattr(threading, "__excepthook__", lambda args: None)
    (tmp_path / "crash.log").write_text("earlier\n")
    t = threading.Thread(target=boom, name="reader")
    t.start()
    t.join()
    text = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert text.startswith("earlier\n") and "in thread reader" in text and "a bad value" in text


def test_crash_shows_in_the_window_banner():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    said = []
    w = QtWidgets.QWidget()
    w.banner = type("B", (), {"say": lambda self, text, kind: said.append((text, kind))})()
    w.show()
    try:
        debug._show("X:/data/crash.log")
    finally:
        w.close()
    assert said and "X:/data/crash.log" in said[0][0] and said[0][1] == "error"


def doctor(tmp_path, lib):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "NOSGUI_LIB": str(lib),
           "NOSGUI_SETTINGS": str(tmp_path / "s.ini")}
    return subprocess.run([sys.executable, "-m", "nosgui", "--doctor"], capture_output=True, text=True, env=env,
                          timeout=300, cwd=tmp_path)


@pytest.mark.skipif(not DLL.exists(), reason=f"no DLL at {DLL}")
def test_doctor_checks_the_library(tmp_path):
    r = doctor(tmp_path, DLL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"Library    {DLL.resolve()}" in r.stdout and "SHA-256 " in r.stdout
    assert "loads in a worker: This Executable was built on" in r.stdout
    assert "platform plugin offscreen" in r.stdout and "All checks passed." in r.stdout
    assert not (tmp_path / "NoSpherA2.log").exists()  # -h ran in a temporary folder


@pytest.mark.skipif(DEV_LIB.exists(), reason="the development build would be found")
def test_doctor_fails_without_a_library(tmp_path):
    r = doctor(tmp_path, tmp_path / "none.dll")
    assert r.returncode == 1 and "Library    NOT FOUND" in r.stdout
