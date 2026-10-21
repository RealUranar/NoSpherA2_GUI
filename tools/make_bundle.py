"""Build a self-contained zip of the GUI for the OS this runs on: a relocatable CPython
(python-build-standalone via uv) with the locked dependencies installed into it, the
NoSpherA2 library, occ's data directory and a launcher. Users unpack it and start the
launcher; they need neither uv nor Python. uv is needed only here, at build time.

usage: python tools/make_bundle.py --lib <library and its runtime libs ...> --occ <occ/share> [--out dist]
"""
import argparse, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = os.name == "nt"
NAME = f"nosgui-{'windows' if WIN else 'linux'}-x86_64"
LAUNCHER_WIN = r"""@echo off
rem NoSpherA2 GUI: everything it needs is in this folder
set "NOSGUI_LIB=%~dp0nosphera2\NoSpherA2.dll"
if not defined OCC_DATA_PATH set "OCC_DATA_PATH=%~dp0nosphera2\occ"
start "" "%~dp0python\pythonw.exe" -m nosgui %*
"""
LAUNCHER_LINUX = """#!/bin/sh
# NoSpherA2 GUI: everything it needs is in this folder
D=$(dirname "$(readlink -f "$0")")
export NOSGUI_LIB="$D/nosphera2/libNoSpherA2.so"
export OCC_DATA_PATH="${OCC_DATA_PATH:-$D/nosphera2/occ}"
exec "$D/python/bin/python3" -m nosgui "$@"
"""
README = """NoSpherA2 GUI
=============

Start: {launcher}
Nothing needs to be installed; the folder can live anywhere and be moved.

  python/      a private Python {pyver} with the GUI and its packages (PySide6, PyVista, VTK, numpy)
  nosphera2/   the NoSpherA2 library the GUI runs, its runtime libraries, occ's data and NoSpherA2's licence

Jobs run in a separate process that loads the library, so a crash or Cancel never takes
the window down. The library can be changed in the window (DLL field).
{extra}"""
EXTRA_LINUX = """
Linux needs glibc 2.28 or newer (RHEL/Rocky 8+, Ubuntu 20.04+) and the usual desktop
libraries Qt and VTK load. A desktop install has them; on a minimal system:
Ubuntu/Debian
  sudo apt install libgl1 libegl1 libgl1-mesa-dri libglib2.0-0 libxkbcommon-x11-0 libxcb-cursor0 \\
                   libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libfontconfig1 libdbus-1-3
RHEL/Rocky (xcb-util-cursor is in EPEL on 8: sudo dnf install epel-release)
  sudo dnf install mesa-libGL mesa-libEGL mesa-dri-drivers libxkbcommon-x11 xcb-util-cursor \\
                   xcb-util-wm xcb-util-keysyms fontconfig dbus-libs
"""


def run(*cmd, **kw):
    print("+", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", nargs="+", required=True, type=Path, help="NoSpherA2 library plus tbb/iomp runtime libraries")
    ap.add_argument("--occ", required=True, type=Path, help="occ's share directory (contains basis/ and methods/)")
    ap.add_argument("--license", type=Path, help="NoSpherA2's LICENSE, copied beside the library")
    ap.add_argument("--out", default=ROOT / "dist", type=Path)
    ap.add_argument("--python", default="3.12")
    a = ap.parse_args()
    lib_name = "NoSpherA2.dll" if WIN else "libNoSpherA2.so"
    assert any(p.name == lib_name for p in a.lib), f"--lib must include {lib_name}"
    assert (a.occ / "basis").is_dir() and (a.occ / "methods").is_dir(), f"{a.occ} is not occ's data directory"

    stage = a.out / NAME
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        run("uv", "python", "install", a.python, "--install-dir", tmp / "py")
        src = next(p for p in (tmp / "py").iterdir() if p.is_dir() and p.name.startswith("cpython-"))
        shutil.copytree(src, stage / "python", symlinks=True)
        py = stage / "python" / ("python.exe" if WIN else "bin/python3")
        run("uv", "build", "--wheel", "-o", tmp / "wheel", cwd=ROOT)
        run("uv", "export", "--no-dev", "--no-hashes", "--no-emit-project", "--frozen", "-o", tmp / "req.txt", cwd=ROOT)
        run("uv", "pip", "install", "--python", py, "--break-system-packages", "--link-mode", "copy",
            "-r", tmp / "req.txt", *(tmp / "wheel").glob("*.whl"))
    pyver = subprocess.run([py, "-c", "import sys; print(sys.version.split()[0])"], capture_output=True, text=True).stdout.strip()

    lib = stage / "nosphera2"
    lib.mkdir()
    for p in a.lib:
        shutil.copy2(p, lib)
    shutil.copytree(a.occ, lib / "occ")
    if a.license:
        shutil.copy2(a.license, lib / "LICENSE")
    launcher = stage / ("NoSpherA2-GUI.cmd" if WIN else "nosphera2-gui")
    launcher.write_text(LAUNCHER_WIN if WIN else LAUNCHER_LINUX, newline="\r\n" if WIN else "\n")
    if not WIN:
        launcher.chmod(0o755)
    (stage / "README.txt").write_text(README.format(launcher=launcher.name, pyver=pyver, extra="" if WIN else EXTRA_LINUX))

    # import check with the bundled interpreter alone, no uv or system Python on PATH
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    run(py, "-I", "-c", "import nosgui.main, nosgui.worker, vtk, pyvista, PySide6.QtWidgets; print('imports ok')", env=env)
    archive = shutil.make_archive(str(a.out / NAME), "zip", a.out, NAME)
    print(f"{archive}: {Path(archive).stat().st_size / 2**20:.0f} MB")


if __name__ == "__main__":
    main()
