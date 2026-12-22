"""Child process: has a released Olex2's console do one step file, and ends when it is done.

python -m nosgui.olex2_serve <console> <step>.txt, in the step's folder with Olex2.env(). A released console runs no
script file ("olex2c script" is newer) and on Windows reads keys, not stdin; what it has is the server Olex2 itself
refines through (PyToolLib/method_imp/client.py): it listens on 127.0.0.1 and takes commands as lines of text."""
import os, re, socket, subprocess, sys, time
from pathlib import Path

IDLE = 3600  # seconds from its start until a console nobody talks to ends; it needs a minute to come up on a busy computer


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
    for again in (True, True, False):
        t = time.time()
        code = _step(console, script, out, log)
        if out.is_file() or log.is_file() or not again:
            break
        # seen twice on an overloaded computer, cause unknown: it said ready, then quit. Without a log it never had the step
        print(f"Olex2's console quit after {time.time() - t:.0f} s (code {code}) before it had the step; starting it again.", flush=True)
    sys.exit(0 if out.is_file() else "Olex2 ended the step without an answer." if log.is_file() else "Olex2's console did not take the step.")


def _step(console, script, out, log):
    """One console, one try. Returns its exit code, None if it had to be ended."""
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
        while say(f"reserve:{me}\n") != "ready":  # 3 s, minutes on an overloaded computer: no limit, a job can be cancelled
            if proc.poll() is not None:
                return proc.returncode
            time.sleep(0.2)
        run = "\n".join([f"run:{me}", f"xlog:{log.resolve()}", *Path(script).read_text(encoding="utf-8").splitlines()])
        say(run)
        done = None
        while proc.poll() is None:
            if say("status\n") == "ready":
                if log.is_file() or out.is_file():
                    break
                say(run)  # it never got it
            done = done or out.is_file() and time.time()
            if done and time.time() > done + 10:  # answered, yet still busy with nothing of ours
                break
            show()
            time.sleep(0.3)
        show()
        return proc.poll()
    finally:
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main(*sys.argv[1:])
