"""Child process for one NoSpherA2 job: reads {"dll", "cwd", "argv"} as JSON on stdin,
loads the DLL and returns nosphera2_run's code as the exit code.

A separate process because the DLL's cout redirect, cwd and globals are process-wide
and a crash inside an OpenMP region cannot be caught."""
import ctypes, json, os, sys


def main():
    job = json.load(sys.stdin)
    os.add_dll_directory(os.path.dirname(os.path.abspath(job["dll"])))  # tbb12.dll, libiomp5md.dll
    os.chdir(job["cwd"])
    run = ctypes.CDLL(job["dll"]).nosphera2_run
    run.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
    # the C++ side takes narrow paths, i.e. the ANSI code page on Windows
    try:
        args = [a.encode("mbcs", errors="strict") for a in ["NoSpherA2", *job["argv"]]]
    except UnicodeEncodeError as e:
        sys.exit(f"NoSpherA2 cannot take this argument (characters outside the ANSI code page): {e.object!r}")
    sys.exit(run(len(args), (ctypes.c_char_p * len(args))(*args)))


if __name__ == "__main__":
    main()
