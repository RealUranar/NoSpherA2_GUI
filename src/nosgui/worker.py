"""Child process for one NoSpherA2 job: reads {"dll", "cwd", "argv"} as JSON on stdin,
loads the library and returns nosphera2_run's code as the exit code.

A separate process because the library's cout redirect, cwd and globals are process-wide
and a crash inside an OpenMP region cannot be caught."""
import ctypes, json, os, sys


def command():
    """The worker's command line. -I: neither the job folder (the cwd) nor PYTHON* variables can put modules on
    sys.path, so a json.py lying in a data folder is never imported; nosgui comes from site-packages (or the
    editable install's .pth there)."""
    exe = os.path.abspath(sys.executable)
    if os.path.basename(exe).lower() == "pythonw.exe":  # the worker needs real stdout for NoSpherA2's errors
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    return [exe, "-I", "-m", "nosgui.worker"]


def main():
    job = json.load(sys.stdin)
    if not os.path.isfile(job["dll"]):
        sys.exit(f"NoSpherA2 library not found: {job['dll']}")
    if os.name == "nt":
        os.add_dll_directory(os.path.dirname(os.path.abspath(job["dll"])))  # tbb12.dll, libiomp5md.dll
    os.chdir(job["cwd"])
    run = ctypes.CDLL(job["dll"]).nosphera2_run
    run.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
    # the C++ side takes narrow paths: the ANSI code page on Windows, bytes as the filesystem has them elsewhere
    try:
        args = [a.encode("mbcs", errors="strict") if os.name == "nt" else os.fsencode(a)
                for a in ["NoSpherA2", *job["argv"]]]
    except UnicodeEncodeError as e:
        sys.exit(f"NoSpherA2 cannot take this argument (characters outside the ANSI code page): {e.object!r}")
    code = run(len(args), (ctypes.c_char_p * len(args))(*args))
    if code == 86:  # nos_isa_refused in Src/dll/api.cpp
        sys.exit("NoSpherA2 cannot run on this computer: the processor lacks the instruction set (AVX/AVX2) this build was compiled for.")
    sys.exit(code)


if __name__ == "__main__":
    main()
