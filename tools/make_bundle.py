"""Build self-contained zips of the GUI for Windows, Linux or macOS from any host: a relocatable
CPython (python-build-standalone) with the locked dependencies installed, the NoSpherA2 library
you supply (DUSK's basis files and NoSpherA2's licence beside it), a launcher and a README.txt. Users unpack the zip and
start the launcher; they need neither uv nor Python. uv is needed only here.

Nothing is unpacked onto the build host's disk except the wheels (installed with
`uv pip install --target --python-platform`); the Python tarball is streamed into the zip, so
Linux/macOS symlinks, executable bits and case-sensitive names survive a Windows host.

usage: python tools/make_bundle.py [--target windows|linux|macos|<variant>] [--lib-dir .nos-bin/<target>]
                                   [--basis-dir <lib-dir>/basis] [--nos-version TEXT] [--out dist] [--suffix TEXT]
--lib-dir holds everything of NoSpherA2 that ships: the library, its OpenMP runtime, basis/ (DUSK's .gbs files:
bin/basis of a build, dusk/data/basis of the source; --basis-dir names another folder), LICENSE and
THIRD_PARTY_LICENSES.md (taken from .nosphera2/ when the folder has none). No NoSpherA2 clone or build is
needed. --target macos writes two zips (arm64, x86_64) from one universal dylib; a variant (macos-arm64,
windows-x86_64, ...) writes only its own zip, as CI does with each runner's library.
--suffix is appended to the zip's file name (nosgui-<variant><suffix>.zip), not to the folder inside.
"""
import argparse, io, json, re, shutil, stat, subprocess, sys, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = {"win32": "windows", "linux": "linux", "darwin": "macos"}[sys.platform]
TRIPLE = {"windows-x86_64": "x86_64-pc-windows-msvc", "linux-x86_64": "x86_64-unknown-linux-gnu",
          "macos-arm64": "aarch64-apple-darwin", "macos-x86_64": "x86_64-apple-darwin"}
UV_PLATFORM = {"windows-x86_64": "x86_64-pc-windows-msvc", "linux-x86_64": "x86_64-manylinux_2_28",
               "macos-arm64": "aarch64-apple-darwin", "macos-x86_64": "x86_64-apple-darwin"}
VARIANTS = {"windows": ["windows-x86_64"], "linux": ["linux-x86_64"], "macos": ["macos-arm64", "macos-x86_64"]}
LIBS = {"windows": ["NoSpherA2.dll", "libiomp5md.dll"], "linux": ["libNoSpherA2.so", "libiomp5.so"],
        "macos": ["libNoSpherA2.dylib", "libomp.dylib"]}
LAUNCHERS = {
    "windows": ("NoSpherA2-GUI.cmd", """@echo off
rem NoSpherA2 GUI: everything it needs is in this folder
set "NOSGUI_LIB=%~dp0nosphera2\\NoSpherA2.dll"
rem --doctor needs a console, which pythonw has not
if /i "%~1"=="--doctor" ( "%~dp0python\\python.exe" -m nosgui --doctor & pause & exit /b )
if /i "%~1"=="--mcp" ( "%~dp0python\\python.exe" -m nosgui --mcp & exit /b )
start "" "%~dp0python\\pythonw.exe" -m nosgui %*
""".replace("\n", "\r\n")),
    "linux": ("nosphera2-gui", """#!/bin/sh
# NoSpherA2 GUI: everything it needs is in this folder
D=$(dirname "$(readlink -f "$0")")
export NOSGUI_LIB="$D/nosphera2/libNoSpherA2.so"
exec "$D/python/bin/python3" -m nosgui "$@"
"""),
    "macos": ("NoSpherA2-GUI.command", """#!/bin/sh
# NoSpherA2 GUI: everything it needs is in this folder
D=$(cd "$(dirname "$0")" && pwd)
export NOSGUI_LIB="$D/nosphera2/libNoSpherA2.dylib"
exec "$D/python/bin/python3" -m nosgui "$@"
"""),
}
README = """NoSpherA2 GUI
=============

Start: {launcher}
Nothing needs to be installed; the folder can live anywhere and be moved.
If the window does not open, run "{launcher} --doctor" in a terminal: it checks Qt, the
library and its basis sets and says what is missing. Errors go to crash.log in the app's
data folder (the doctor prints where).

  python/      a private Python {pyver} with the GUI and its packages (PySide6, PyVista, VTK, numpy)
  nosphera2/   the NoSpherA2 library the GUI runs, its runtime library, DUSK's basis sets (basis/),
               NoSpherA2's licence (LICENSE) and the notices of its third-party code (THIRD_PARTY_LICENSES.md)

Jobs run in a separate process that loads the library, so a crash or Cancel never takes
the window down. The library can be changed in the window (DLL field).

Built from: GUI {gui}, NoSpherA2 {nos}
{extra}"""
EXTRA = {
    "windows": "",
    "linux": """
Linux needs glibc 2.28 or newer (RHEL/Rocky 8+, Ubuntu 20.04+) and the usual desktop
libraries Qt and VTK load. A desktop install has them; on a minimal system:
Ubuntu/Debian
  sudo apt install libgl1 libegl1 libgl1-mesa-dri libglib2.0-0 libxkbcommon-x11-0 libxcb-cursor0 \\
                   libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libfontconfig1 libdbus-1-3
RHEL/Rocky (xcb-util-cursor is in EPEL on 8: sudo dnf install epel-release)
  sudo dnf install mesa-libGL mesa-libEGL mesa-dri-drivers libxkbcommon-x11 xcb-util-cursor \\
                   xcb-util-wm xcb-util-keysyms fontconfig dbus-libs
Optional: libxcursor1 (apt) / libXcursor (dnf) may silence the "Failed to load Xcursor library"
line every window prints; it does not change what is drawn.
""",
    "macos": """
macOS: this zip is for {arch} Macs. It has not been run on a Mac by hand.
The app is not signed or notarised, so Gatekeeper blocks the first start. After
unzipping, once:
  xattr -dr com.apple.quarantine <this folder>
then double-click NoSpherA2-GUI.command (or run it in Terminal). If the .command file does not
start, run: chmod +x NoSpherA2-GUI.command
""",
}


THIRD = "THIRD_PARTY_LICENSES.md"  # NoSpherA2's CMake installs it with the binaries


def sh(*cmd, **kw):
    print("+", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), check=True, **kw)


def out(*cmd, cwd=ROOT):
    return subprocess.run(list(map(str, cmd)), check=True, capture_output=True, text=True, cwd=cwd).stdout.strip()


def python_tarball(variant, version, cache):
    """URL scheme from uv's own list of python-build-standalone assets, with the target triple swapped."""
    listing = json.loads(out("uv", "python", "list", version, "--all-platforms", "--output-format", "json"))
    cands = [d["url"] for d in listing if d.get("implementation") == "cpython" and d.get("variant") == "default"
             and d.get("url") and "install_only" in d["url"]]
    if not cands:  # a host's uv may list fewer assets; show what it did list
        sys.exit(f"no cpython {version} standalone asset in uv's list: " + json.dumps([(d.get("key"), d.get("url")) for d in listing])[:2000])
    # keep the release and flavour of any listed asset, swap only the target triple
    url = re.sub(r"(cpython-[\d.]+%2B\d+-).+?(-install_only)", lambda m: m[1] + TRIPLE[variant] + m[2], cands[0])
    dest = cache / url.rsplit("/", 1)[1].replace("%2B", "+")
    if not dest.exists():
        print("downloading", url, flush=True)
        cache.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "nosgui-make-bundle"})  # the default urllib agent gets a 403
        with urllib.request.urlopen(req) as r, open(dest.with_suffix(".part"), "wb") as f:
            shutil.copyfileobj(r, f)
        dest.with_suffix(".part").rename(dest)
    return dest, re.search(r"cpython-([\d.]+)", dest.name).group(1)


class Zip:
    """zipfile with Unix modes and symlinks; refuses names that clash on case-insensitive disks."""

    def __init__(self, path, case_insensitive):
        self.z = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6)
        self.names, self.ci, self.skipped = set(), case_insensitive, []

    def _info(self, arc, mode):
        key = arc.lower() if self.ci else arc
        if key in self.names:
            self.skipped.append(arc)
            return None
        self.names.add(key)
        zi = zipfile.ZipInfo(arc, (2026, 1, 1, 0, 0, 0))
        zi.create_system = 3
        zi.external_attr = mode << 16
        zi.compress_type = zipfile.ZIP_DEFLATED
        return zi

    def file(self, arc, data, mode=0o644):
        if zi := self._info(arc, stat.S_IFREG | mode):
            self.z.writestr(zi, data)

    def link(self, arc, target):
        if zi := self._info(arc, stat.S_IFLNK | 0o777):
            self.z.writestr(zi, target)


def add_tarball(z, tarpath, prefix):
    with tarfile.open(tarpath) as tf:
        for m in tf:
            arc = prefix + "/" + m.name
            if m.isdir():
                continue
            if m.issym():
                z.link(arc, m.linkname)
            elif m.isfile() or m.islnk():
                z.file(arc, tf.extractfile(m).read(), 0o755 if m.mode & 0o111 else 0o644)
            else:
                sys.exit(f"unhandled tar member {m.name} ({m.type!r})")


def is_binary_exec(path):
    with open(path, "rb") as f:
        h = f.read(4)
    return h[:2] == b"#!" or h in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def add_tree(z, root, prefix, skip_dirs=(), exec_magic=False):
    for p in sorted(root.rglob("*")):
        if p.is_dir() or "__pycache__" in p.parts or p.relative_to(root).parts[0] in skip_dirs:
            continue
        z.file(prefix + "/" + p.relative_to(root).as_posix(), p.read_bytes(),
               0o755 if exec_magic and is_binary_exec(p) else 0o644)


def check_record_clashes(site):
    """A wheel with names differing only by case would have merged on NTFS: compare each RECORD with the disk."""
    for rec in site.glob("*.dist-info/RECORD"):
        files = [l.split(",")[0] for l in rec.read_text(encoding="utf-8").splitlines() if l]
        files = [f for f in files if not f.endswith(".pyc") and not f.startswith("../")]
        if len({f.lower() for f in files}) != len(set(files)):
            sys.exit(f"{rec.parent.name}: file names differing only in case; build in WSL/Linux instead")


def build(variant, a, wheel, req, cache):
    target = variant.split("-")[0]
    arch = variant.split("-", 1)[1]
    name = f"nosgui-{variant}"
    lib_dir = Path(a.lib_dir) if a.lib_dir else ROOT / ".nos-bin" / {"windows": "win"}.get(target, target)
    for f in LIBS[target]:
        assert (lib_dir / f).is_file(), f"{lib_dir / f} missing (see README, Building the zips)"
    # DUSK's .gbs files (ECPs of -occ, -eqc_basis); the GUI points jobs at nosphera2/basis (project.job_env)
    basis = Path(a.basis_dir) if a.basis_dir else lib_dir / "basis"
    assert any(basis.glob("*.gbs")), f"{basis} must hold DUSK's .gbs files (bin/basis of a NoSpherA2 build or dusk/data/basis; --basis-dir)"
    assert (lib_dir / "LICENSE").is_file(), f"{lib_dir / 'LICENSE'} missing: NoSpherA2's licence has to ship with its library"
    notices = next((p for p in (lib_dir / THIRD, ROOT / ".nosphera2" / THIRD) if p.is_file()), None)
    assert notices, f"{lib_dir / THIRD} missing: the MIT, BSD and MPL notices of NoSpherA2's dependencies ship with it"

    tar, pyver = python_tarball(variant, a.python, cache)
    gui = out("git", "rev-parse", "--short", "HEAD")
    if out("git", "status", "--porcelain", "--", "src"):  # untracked files under src/ go into the wheel too
        gui += "+uncommitted changes"
    site_rel = "python/Lib/site-packages" if target == "windows" else f"python/lib/python{a.python}/site-packages"
    launcher, text = LAUNCHERS[target]

    a.out.mkdir(parents=True, exist_ok=True)
    archive = a.out / f"{name}{a.suffix}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        sh("uv", "pip", "install", "--target", site, "--python-platform", UV_PLATFORM[variant],
           "--python-version", a.python, "--only-binary", ":all:", "--link-mode", "copy",
           "-r", req, *wheel.glob("*.whl"))
        check_record_clashes(site)
        z = Zip(archive, case_insensitive=target != "linux")
        # tarball members are rooted at python/: prefix with the zip's top folder
        add_tarball(z, tar, name)
        add_tree(z, site, f"{name}/{site_rel}", skip_dirs=("bin", "Scripts"), exec_magic=target != "windows")
        for f in LIBS[target]:
            z.file(f"{name}/nosphera2/{f}", (lib_dir / f).read_bytes(), 0o755)
        add_tree(z, basis, f"{name}/nosphera2/basis")
        z.file(f"{name}/nosphera2/LICENSE", (lib_dir / "LICENSE").read_bytes())
        z.file(f"{name}/nosphera2/{THIRD}", notices.read_bytes())
        z.file(f"{name}/{launcher}", text.encode(), 0o755)
        z.file(f"{name}/README.txt", README.format(launcher=launcher, pyver=pyver, gui=gui, nos=a.nos_version,
                                                    extra=EXTRA[target].format(arch=arch)).encode())
        z.z.close()
        if z.skipped:
            print(f"left out {len(z.skipped)} names that clash by case on {target}, e.g. {z.skipped[:3]}")
    print(f"{archive}: {archive.stat().st_size / 2**20:.0f} MB", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=[*VARIANTS, *TRIPLE], default=HOST, help="a platform (all its zips) or one variant")
    ap.add_argument("--lib-dir", help="folder with the NoSpherA2 library, OpenMP runtime, basis/ and LICENSE (default .nos-bin/win, linux or macos)")
    ap.add_argument("--basis-dir", help="DUSK's .gbs files (default <lib-dir>/basis; or dusk/data/basis of the NoSpherA2 source)")
    ap.add_argument("--nos-version", default="version not recorded", help="what the zip's README.txt says about the library, e.g. a commit hash")
    ap.add_argument("--out", default=ROOT / "dist", type=Path)
    ap.add_argument("--suffix", default="", help="appended to the zip's file name, e.g. --suffix=-v1.2")
    ap.add_argument("--python", default="3.12")
    a = ap.parse_args()
    cache = a.out / ".cache"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sh("uv", "build", "--wheel", "-o", tmp / "wheel", cwd=ROOT)
        wheel = tmp / "wheel"
        names = set(zipfile.ZipFile(next(wheel.glob("*.whl"))).namelist())
        pkg = ROOT / "src" / "nosgui"
        missing = [p.relative_to(ROOT / "src").as_posix() for p in pkg.rglob("*")
                   if p.is_file() and p.suffix != ".pyc" and "__pycache__" not in p.parts
                   and p.relative_to(ROOT / "src").as_posix() not in names]
        if missing:
            sys.exit(f"files in src/nosgui missing from the wheel (fix package data in pyproject.toml): {missing}")
        sh("uv", "export", "--no-dev", "--no-hashes", "--no-emit-project", "--frozen", "-o", tmp / "req.txt", cwd=ROOT)
        for v in VARIANTS.get(a.target, [a.target]):
            build(v, a, wheel, tmp / "req.txt", cache)


if __name__ == "__main__":
    main()
