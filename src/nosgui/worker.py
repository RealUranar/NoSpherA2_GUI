"""Child process for one NoSpherA2 job: reads {"dll", "cwd", "argv"} as JSON on stdin,
loads the library and returns nosphera2_run's code as the exit code.

A separate process because the library's cout redirect, cwd and globals are process-wide
and a crash inside an OpenMP region cannot be caught."""
import ctypes, json, os, sys


def command():
    """The worker's command line, to run with environment() and outside the job folder (START_DIR). -P: the folder
    it starts in is not put on sys.path, so a json.py lying in a data folder is never imported; nosgui comes from
    site-packages, the user's site-packages (a `pip install --user`, which -I would hide) or an editable install's
    .pth there. The worker changes into the job folder only after its imports."""
    exe = os.path.abspath(sys.executable)
    if os.path.basename(exe).lower() == "pythonw.exe":  # the worker needs real stdout for NoSpherA2's errors
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    return [exe, "-P", "-m", "nosgui.worker"]


START_DIR = os.path.dirname(os.path.abspath(sys.executable))  # the interpreter's own folder, never a data folder
UNSAFE = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT")  # would put modules or code in the worker


def environment(base=None):
    """This process's environment for the worker, without the variables that inject modules or code."""
    return {k: v for k, v in (os.environ if base is None else base).items() if k.upper() not in UNSAFE}


def is_program(path):
    """The user chose NoSpherA2's program instead of its library: it is started itself, without this worker."""
    name = os.path.basename(path).lower()
    return name.endswith(".exe") or os.name != "nt" and ".so" not in name and ".dylib" not in name


def launch(lib, cwd, argv):
    """(command line, folder to start in, what goes to its stdin) of a NoSpherA2 job with this library or program."""
    if is_program(lib):
        return [str(lib), *argv], str(cwd), ""
    return command(), START_DIR, json.dumps({"dll": str(lib), "cwd": str(cwd), "argv": argv})


def refused_letters(texts):
    """The letters in these arguments that NoSpherA2 cannot be given (main): those the ANSI code page of Windows lacks."""
    def bad(c):
        try:
            c.encode("mbcs", "strict")
        except UnicodeEncodeError:
            return True
    return "".join(c for c in dict.fromkeys("".join(texts)) if not c.isascii() and bad(c)) if os.name == "nt" else ""


def letters_problem(args):
    """The sentence next to Run for arguments NoSpherA2 cannot be given, or ""."""
    return (bad := refused_letters(args)) and (f"NoSpherA2 cannot take the letters “{bad}” (characters outside the ANSI code page) in "
                                               f"{next(a for a in args if set(a) & set(bad))}: rename the file or folder, or move it.")


def main():
    job = json.load(sys.stdin)
    if not os.path.isfile(job["dll"]):
        sys.exit(f"NoSpherA2 library not found: {job['dll']}")
    if os.name == "nt":
        os.add_dll_directory(os.path.dirname(os.path.abspath(job["dll"])))  # tbb12.dll, libiomp5md.dll
    os.chdir(job["cwd"])
    try:
        run = ctypes.CDLL(job["dll"]).nosphera2_run
    except (OSError, AttributeError) as e:  # not a library at all, or another one (python.exe, a wrong architecture)
        if isinstance(e, FileNotFoundError) or "cannot open shared object" in str(e):  # the file is there: one it loads is not
            sys.exit(f"{job['dll']} could not be loaded: a file it needs, such as libiomp5md, is missing beside it. "
                     "Keep all files of the NoSpherA2 library together in one folder.")
        sys.exit(f"{job['dll']} is not a NoSpherA2 library.")
    run.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
    # the C++ side takes narrow paths: the ANSI code page on Windows, bytes as the filesystem has them elsewhere
    try:
        args = [a.encode("mbcs", errors="strict") if os.name == "nt" else os.fsencode(a)
                for a in ["NoSpherA2", *job["argv"]]]
    except UnicodeEncodeError as e:
        sys.stderr.reconfigure(encoding="utf-8")  # as the window reads it: the name stays readable
        sys.exit(f"NoSpherA2 cannot take this argument (characters outside the ANSI code page): {e.object}")
    code = run(len(args), (ctypes.c_char_p * len(args))(*args))
    if code == 86:  # nos_isa_refused in Src/dll/api.cpp
        sys.exit("NoSpherA2 cannot run on this computer: the processor lacks the instruction set (AVX/AVX2) this build was compiled for.")
    sys.exit(code)


if __name__ == "__main__":
    main()
