"""Child process: has a released Olex2's console do one step file, and ends when it is done.

python -m nosgui.olex2_serve <console> <step>.txt, in the step's folder with Olex2.env(). A released console runs no
script file ("olex2c script" is newer) and on Windows reads keys, not stdin; what it has is the server Olex2 itself
refines through (PyToolLib/method_imp/client.py): it listens on 127.0.0.1 and takes commands as lines of text."""
import os, re, socket, subprocess, sys, time
from pathlib import Path

START, IDLE = 180, 60  # seconds: for the console to come up (3 s, 20 s on a busy computer); until one left alone ends


def tie(proc):
    """Windows ends proc when this process ends, killed included (Cancel): the job object dies with its only handle."""
    import ctypes
    from ctypes import wintypes as T
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = T.HANDLE
    k.SetInformationJobObject.argtypes = [T.HANDLE, ctypes.c_int, ctypes.c_void_p, T.DWORD]
    k.AssignProcessToJobObject.argtypes = [T.HANDLE, T.HANDLE]
    job = k.CreateJobObjectW(None, None)
    info = (ctypes.c_ubyte * (144 if sys.maxsize > 2**32 else 112))()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    info[16:20] = (0x2000).to_bytes(4, "little")  # its LimitFlags: JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (k.SetInformationJobObject(job, 9, info, len(info)) and k.AssignProcessToJobObject(job, int(proc._handle))):
        raise ctypes.WinError(ctypes.get_last_error())
    return job


def _free(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def main(console, script):
    out, log = Path(script).with_suffix(".json.out"), Path(script).with_suffix(".xlog")
    log.unlink(missing_ok=True)
    me = f"nosgui{os.getpid()}"
    # from the process number: two of these starting together never try the same one
    port = next(p for p in range(20000 + os.getpid() % 20000, 65535) if _free(p))
    env = dict(os.environ)
    if home := env.pop("NOSGUI_OLEX2_HOME", ""):
        env["PYTHONHOME"] = home
    proc = subprocess.Popen([console, "server", str(port), me, f"-tm={IDLE}"], stdin=subprocess.DEVNULL, env=env,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    job = tie(proc) if os.name == "nt" else None  # noqa: F841  kept open until this process ends

    def say(text):
        try:
            with socket.create_connection(("127.0.0.1", port), 2) as s:
                s.settimeout(5)
                s.sendall(text.encode())
                return s.recv(1024).decode(errors="replace").strip()
        except OSError:  # not up yet, or busy
            return ""

    seen = 0

    def show():
        """What Olex2 printed since, without the server's marks around it."""
        nonlocal seen
        if log.is_file():
            with open(log, "rb") as f:
                f.seek(seen)
                new = f.read()
            new = new[:new.rfind(b"\n") + 1]
            seen += len(new)
            sys.stdout.write(re.sub(r"(?m)^(>>>\w+<<<|<<<\w+>>>)\r?\n", "", new.replace(b"\0", b"").decode(errors="replace")))
            sys.stdout.flush()

    try:
        end = time.time() + START
        while say(f"reserve:{me}\n") != "ready":
            if proc.poll() is not None or time.time() > end:
                sys.exit("Olex2's console did not start its server.")
            time.sleep(0.2)
        say("\n".join([f"run:{me}", f"xlog:{log.resolve()}", *Path(script).read_text(encoding="utf-8").splitlines()]))
        done = None
        while proc.poll() is None and say("status\n") != "ready":
            done = done or out.is_file() and time.time()
            if done and time.time() > done + 10:  # answered, yet still busy with nothing of ours
                break
            show()
            time.sleep(0.3)
        show()
    finally:
        proc.kill()
        proc.wait()
    sys.exit(0 if out.is_file() else "Olex2 ended the step without an answer.")


if __name__ == "__main__":
    main(*sys.argv[1:])
