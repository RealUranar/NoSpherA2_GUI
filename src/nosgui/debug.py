"""Debugging aids: crash.log in the app's data folder for errors that would otherwise be lost (the zip starts
pythonw, which has no console), and `nosgui --doctor`, which checks the installation from a terminal."""
import faulthandler, hashlib, json, os, re, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
import PySide6
from PySide6 import QtCore

FOLDER = None  # where crash.log goes; set by install()
_fault_file = None  # kept open: faulthandler writes to its descriptor when the process dies
_last = (None, 0.0)  # the traceback written last and when: an error in a paint event repeats on every repaint
MAX_LOG = 2 * 1024 * 1024


def version():
    try:
        from importlib.metadata import version
        return version("nosgui")
    except Exception:
        return "development copy"


def data_folder():
    """The app's data folder, as the window uses it (the application name must be set)."""
    from nosgui.project import settings_for
    return settings_for()[1] or Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation))


def _library():
    from nosgui import dusk
    from nosgui.project import find_library, settings_for
    return dusk.LIBRARY or find_library(settings_for()[0].value("dll", ""))


def write_crash(exc_type, exc, tb, where="") -> Path | None:
    """Appends the error to crash.log; None (nothing written) for the same traceback again within 10 s."""
    global _last
    trace = "".join(traceback.format_exception(exc_type, exc, tb))
    if _last[0] == trace and time.monotonic() - _last[1] < 10:
        return None
    _last = (trace, time.monotonic())
    path = Path(FOLDER) / "crash.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > MAX_LOG:  # the newer half stays, from the start of an entry
        old = path.read_bytes()[path.stat().st_size // 2:]
        path.write_bytes(old[max(old.find(b"=== "), 0):])
    try:
        lib = _library()
    except Exception as e:  # the log must still be written
        lib = f"unknown ({e})"
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')}{' in thread ' + where if where else ''}\n"
                f"GUI {version()}, Python {sys.version.split()[0]}, Qt {QtCore.qVersion()}, PySide6 {PySide6.__version__}\n"
                f"Library: {lib}\n" + trace + "\n")
    return path


def _show(path):
    """A banner in the window, or a dialog when there is none yet (an error while it is being built)."""
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance()
    if not isinstance(app, QtWidgets.QApplication):
        return
    text = f"Something went wrong inside the program. The details are in {path}; please send that file with your report."
    win = next((w for w in app.topLevelWidgets() if hasattr(w, "banner") and w.isVisible()), None)
    if win:
        win.banner.say(text, "error")
    elif not getattr(_show, "shown", False):  # once: an error in a paint event would stack dialogs
        _show.shown = True
        QtWidgets.QMessageBox.critical(None, "NoSpherA2", text)


class _Bridge(QtCore.QObject):
    crashed = QtCore.Signal(str)  # queued to the GUI thread when emitted from another thread


_bridge = None


def excepthook(exc_type, exc, tb):
    sys.__excepthook__(exc_type, exc, tb)
    if issubclass(exc_type, KeyboardInterrupt):  # Ctrl+C in a console run is no crash
        return
    path = write_crash(exc_type, exc, tb)
    if path and _bridge:
        _bridge.crashed.emit(str(path))


def thread_excepthook(args):
    if args.exc_type is SystemExit:
        return
    threading.__excepthook__(args)
    path = write_crash(args.exc_type, args.exc_value, args.exc_traceback, args.thread.name if args.thread else "?")
    if path and _bridge:
        _bridge.crashed.emit(str(path))


def install(folder):
    """Called on the GUI thread once the QApplication exists."""
    global FOLDER, _fault_file, _bridge
    FOLDER = Path(folder)
    FOLDER.mkdir(parents=True, exist_ok=True)
    _bridge = _Bridge()
    _bridge.crashed.connect(lambda p: _show(p))
    sys.excepthook, threading.excepthook = excepthook, thread_excepthook
    if sys.platform == "win32":  # there faulthandler also logs caught SEH exceptions (0x8001010d of file dialogs)
        return
    try:
        _fault_file = open(FOLDER / "crash.log", "a", encoding="utf-8")
        faulthandler.enable(_fault_file, all_threads=True)
    except OSError:
        pass


# -- nosgui --doctor
def _xcb_missing():
    """The libraries Qt's xcb plugin (the X11 window) cannot load, from ldd; [] when ldd finds them all."""
    plugin = Path(QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath)) / "platforms" / "libqxcb.so"
    if not plugin.is_file():
        return None
    try:
        out = subprocess.run(["ldd", str(plugin)], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return sorted(set(re.findall(r"^\s*(\S+) => not found", out, re.M)))


def doctor() -> int:
    """Print what the app depends on, with a real check of each; 0 when the window and the library can start."""
    from nosgui import dusk, worker
    from nosgui.project import find_library, job_env, settings_for
    QtCore.QCoreApplication.setOrganizationName("AKL")
    QtCore.QCoreApplication.setApplicationName("nosgui")
    ok = True
    print(f"GUI        {version()} ({Path(__file__).parent})")
    print(f"Python     {sys.version.split()[0]} ({sys.executable})")
    print(f"Qt         {QtCore.qVersion()}, PySide6 {PySide6.__version__}")
    # a subprocess: a platform plugin that cannot load aborts the process that tries
    r = subprocess.run([sys.executable, "-c", "from PySide6 import QtGui; print(QtGui.QGuiApplication([]).platformName())"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        print(f"Qt window  platform plugin {r.stdout.strip()}")
    else:
        ok = False
        print(f"Qt window  CANNOT START (platform {os.environ.get('QT_QPA_PLATFORM') or 'default'}): "
              + " ".join(r.stderr.strip().splitlines()[-2:]))
    if sys.platform.startswith("linux"):
        missing = _xcb_missing()
        if missing:
            print("           libqxcb.so cannot load: " + ", ".join(missing))
            print("           install them with: sudo dnf install " + " ".join(f"'{m}()(64bit)'" for m in missing))
        elif missing == []:
            print("           libqxcb.so finds all its libraries")
    settings, _ = settings_for()
    lib = find_library(settings.value("dll", ""))
    if lib is None:
        ok = False
        print("Library    NOT FOUND (set NOSGUI_LIB or choose it in the window)")
    else:
        lib = lib.resolve()
        print(f"Library    {lib}")
        print(f"           {lib.stat().st_size:,} bytes, SHA-256 {hashlib.sha256(lib.read_bytes()).hexdigest()}")
        with tempfile.TemporaryDirectory() as d:  # -h writes NoSpherA2.log into the working folder
            job = json.dumps({"dll": str(lib), "cwd": d, "argv": ["-h"]})
            try:
                r = subprocess.run(worker.command(), input=job, capture_output=True, text=True, errors="replace",
                                   timeout=120, cwd=worker.START_DIR, env={**worker.environment(), **job_env(lib)})
                built = re.search(r"This Executable was built on: .*", r.stdout)
                good, why = r.returncode == 0, built.group(0) if built else (r.stderr.strip() or f"exit code {r.returncode}")
            except subprocess.TimeoutExpired:
                good, why = False, "no answer within 120 s"
        ok &= good
        print(f"           {'loads in a worker' if good else 'DOES NOT LOAD in a worker'}: {why}")
        basis = lib.parent / "basis"
        print(f"Basis      {basis} ({len(list(basis.glob('*.gbs')))} .gbs files)" if basis.is_dir() else f"Basis      none beside the library ({basis})")
        dusk.LIBRARY = lib
        print(f"-occ paths {'yes' if dusk.can_run('explore') else 'no (reaction paths and transition states need a newer library)'}")
        print(f"-occ task  {'yes' if dusk.can_opt() else 'no (geometry optimisation and frequencies need a newer library)'}")
    print(f"DUSK_BASIS_DIR {os.environ.get('DUSK_BASIS_DIR') or 'not set'}")
    print(f"Settings   {settings.fileName()}")
    print(f"Data       {data_folder()} (crash.log goes here)")
    print("All checks passed." if ok else "Some checks failed (see the lines in capitals).")
    return 0 if ok else 1
