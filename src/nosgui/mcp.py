"""Lets an AI assistant run tasks in the open window (Model Context Protocol, https://modelcontextprotocol.io).

The assistant starts `python -m nosgui --mcp` (serve): JSON-RPC, one message a line, on stdin and stdout. It only passes
tool calls on to the window's Listener, over a local socket of this user. The jobs are the window's own: set in the
task's panel, checked by it, in its queue, their results in the Project tree and the 3D view.
Off until the user clicks "MCP: off" at the bottom right: whoever reaches the socket can start jobs as the user."""
import functools, hashlib, json, shlex, subprocess, sys, time
from pathlib import Path
from PySide6 import QtNetwork

from nosgui import presets
from nosgui.project import settings_for
from nosgui.workflow import BUSY

VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]  # of the protocol; what is used here is the same in all
OFF = ("NoSpherA2's window does not answer. Ask the user to open it and to switch on “MCP” at its bottom right.")
ABOUT = ("Runs NoSpherA2 tasks (form-factor tables, density maps, charges, bonding analysis ...) in the user's open window. "
         "list_tasks, then describe_task for a task's inputs and options, then run_task, then job_status until it ended. "
         "Paths are absolute. A task run here replaces what the user had set in that task's panel.")


class Refused(Exception):
    """Why a call was not carried out, in words for the assistant."""


# ---- the tools: functions of the window --------------------------------------------------------------------
def list_tasks(w):
    return [{k: wf[k] for k in ("id", "title", "group", "summary")} | ({"cannot_run": why} if (why := w.cannot_run(wf)) else {})
            for wf in w.workflows.values()]


def describe_task(w, task):
    wf = _task(w, task)
    return {k: wf[k] for k in ("id", "title", "when", "inputs", "options", "requires", "outputs") if k in wf}


def run_task(w, task, inputs=None, options=None, folder=""):
    wf, inputs, options = _task(w, task), inputs or {}, options or {}
    if w.scene is None:
        raise Refused("The window is still starting; try again in a few seconds.")
    if (p := w.panels.get(task)) and p.job in BUSY:  # its Run is Cancel now
        raise Refused(f"“{wf['title']}” is already waiting or running; wait for that job or cancel it.")
    if unknown := inputs.keys() - {i["key"] for i in wf["inputs"]}:
        raise Refused(f"This task has no input {', '.join(sorted(unknown))}.")
    for path in [*inputs.values(), *([folder] if folder else [])]:
        if not Path(path).is_absolute() or not Path(path).exists():
            raise Refused(f"{path} is not there, or is not an absolute path.")
    values, notes = presets.check_values(wf, options)
    if notes:  # the panel would skip or change these and go on; whoever is not looking must be told instead
        raise Refused(" ".join(notes))
    p = w.show_workflow(task, carry={"inputs": inputs, "options": {}})
    p.folder.setText(folder)
    p.set_values(values)
    if problems := p.problems():
        raise Refused(" ".join(problems))
    w.panel_jobs.pop(task, None)
    p.run_btn.click()
    if not (id := w.panel_jobs.get(task)):
        raise Refused(f"The job was not started: {w.banner.text.text() if w.banner.isVisible() else p.problem.text()}")
    return _state(w, id)


def job_status(w, job=None):
    return _state(w, job) if job is not None else [{k: j[k] for k in ("id", "title", "status")} for j in w.queue.jobs]


def cancel_job(w, job):
    j = _current(w, job)
    if j["status"] not in BUSY:
        raise Refused(f"Job {job} is not waiting or running: {j['status']}.")
    w.queue.cancel(j["id"])
    return {"job": job, "status": "cancelled"}


def _task(w, task):
    if task not in w.workflows:
        raise Refused(f"There is no task {task}; list_tasks names them.")
    return w.workflows[task]


def _current(w, id):
    """The queue job a run is at: a task on DUSK's density is two jobs, a refinement many, which share the inputs they were started with."""
    run = w.meta.get(id, {}).get("inputs")
    jobs = [j for j in w.queue.jobs if j["id"] == id or run is not None and w.meta.get(j["id"], {}).get("inputs") is run]
    if not jobs:
        raise Refused(f"There is no job {id} (a waiting job that was cancelled leaves the list).")
    return max(jobs, key=lambda j: j["id"])


def _state(w, id):
    j = _current(w, id)
    try:
        log = [] if j.get("overwritten") else Path(j["log"]).read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
    except (KeyError, TypeError, OSError):  # not started yet
        log = []
    return {"job": id, "title": j["title"], "error": j.get("error"), "stopped": j.get("stopped"), "note": j.get("note"), "folder": j["cwd"],
            "status": "failed" if j.get("error") and j["status"] == "done" else j["status"],  # DUSK ended without its file
            "seconds": round((j.get("ended") or time.time()) - j["started"]) if j.get("started") else 0,
            "outputs": [{k: o.get(k) for k in ("kind", "label", "path", "overwritten") if k in o} for o in j.get("outputs") or []], "log_end": log}


_S, _I, _O = {"type": "string"}, {"type": "integer"}, {"type": "object"}
TOOLS = {  # name: (function, what it does, its arguments, those it needs)
    "list_tasks": (list_tasks, "The tasks NoSpherA2 offers.", {}, []),
    "describe_task": (describe_task, "A task's input files, options (type, default, choices, limits) and what it writes.",
                      {"task": _S}, ["task"]),
    "run_task": (run_task, "Sets up a task in the window and runs it. Returns its job at once; follow it with job_status.",
                 {"task": _S, "inputs": {**_O, "description": "input key: absolute path of the file"},
                  "options": {**_O, "description": "option key: value; those left out keep their default"},
                  "folder": {**_S, "description": "where to run and write; default: the first input's folder"}}, ["task"]),
    "job_status": (job_status, "How a job stands: status, error, files written, end of its log. Without job: all jobs.",
                   {"job": _I, "wait": {**_I, "description": "seconds to wait for its end, at most 50"}}, []),
    "cancel_job": (cancel_job, "Stops a running job or takes a waiting one out of the queue.", {"job": _I}, ["job"]),
}
_TYPES = {"string": str, "integer": int, "object": dict}


def call(w, name, args):
    """One tool call on the window; Refused says what is wrong with it."""
    if name not in TOOLS:
        raise Refused(f"There is no tool {name}.")
    f, _, props, need = TOOLS[name]
    bad = [k for k, v in args.items() if k not in props or not isinstance(v, _TYPES[props[k]["type"]])]
    if bad or (bad := [k for k in need if k not in args]):
        raise Refused(f"Missing, unknown or of the wrong type: {', '.join(bad)}.")
    if not all(isinstance(v, str) for v in args.get("inputs", {}).values()):
        raise Refused("Every input is a path.")
    return f(w, **{k: v for k, v in args.items() if k != "wait"})  # wait is serve's: the window never blocks


# ---- the window's end --------------------------------------------------------------------------------------
def address(settings):
    """One name per user and settings scope, so a test run never answers for the user's own window."""
    return "nosgui-" + hashlib.sha256(f"{Path.home()}|{settings.fileName()}".encode()).hexdigest()[:16]


class Listener(QtNetwork.QLocalServer):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setSocketOptions(self.SocketOption.UserAccessOption)
        self.newConnection.connect(self._accept)

    def start(self):
        """Starts to listen; returns why not, or ""."""
        name = address(self.main.settings)
        probe = QtNetwork.QLocalSocket()
        probe.connectToServer(name)
        if probe.waitForConnected(300):  # Windows would let two windows share the name and take turns
            return "Another NoSpherA2 window already takes the assistant's jobs."
        self.removeServer(name)  # a socket file a crash left behind (Linux, macOS)
        return "" if self.listen(name) else self.errorString()

    def _accept(self):
        while s := self.nextPendingConnection():
            s.disconnected.connect(s.deleteLater)
            s.readyRead.connect(functools.partial(self._read, s))
            self._read(s)

    def _read(self, s):
        while s.canReadLine():
            try:
                out = {"result": call(self.main, *json.loads(bytes(s.readLine())))}
            except Refused as e:
                out = {"error": str(e)}
            except Exception as e:  # the assistant gets an answer whatever happens; the window goes on
                out = {"error": f"The window could not do this: {e!r}"}
            s.write(json.dumps(out, default=str).encode() + b"\n")
            s.flush()


# ---- the assistant's end (its own process) -----------------------------------------------------------------
def ask(name, tool, args):
    """The window's answer to one tool call."""
    s = QtNetwork.QLocalSocket()
    s.connectToServer(name)
    if not s.waitForConnected(2000):
        raise Refused(OFF)
    s.write(json.dumps([tool, args]).encode() + b"\n")
    while not s.canReadLine():
        if not s.waitForReadyRead(60000):  # a large structure being drawn holds the window up for seconds
            raise Refused("NoSpherA2's window did not answer within a minute, or was closed.")
    out = json.loads(bytes(s.readLine()))
    if "error" in out:
        raise Refused(out["error"])
    return out["result"]


def _tool(name, tool, args):
    end = time.time() + min(args.get("wait") or 0, 50) if isinstance(args.get("wait"), int) else 0  # clients give up at 60 s
    while True:
        out = ask(name, tool, args)
        if tool != "job_status" or not isinstance(out, dict) or out["status"] not in BUSY or time.time() >= end:
            return out
        time.sleep(1)


def reply(name, msg):
    """The answer to one JSON-RPC message, None for a notification."""
    if not isinstance(msg, dict) or "method" not in msg:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Not a request."}}
    if "id" not in msg:
        return None
    method, params, out = msg["method"], msg.get("params") or {}, {}
    if method == "initialize":
        v = params.get("protocolVersion")
        out = {"protocolVersion": v if v in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
               "serverInfo": {"name": "nosphera2", "version": presets.version("nosgui")}, "instructions": ABOUT}
    elif method == "tools/list":
        out = {"tools": [{"name": k, "description": d, "inputSchema": {"type": "object", "properties": p, "required": need}}
                         for k, (_, d, p, need) in TOOLS.items()]}
    elif method == "tools/call":
        try:
            text, bad = json.dumps(_tool(name, params.get("name"), params.get("arguments") or {}), ensure_ascii=False, indent=1), False
        except Refused as e:
            text, bad = str(e), True
        out = {"content": [{"type": "text", "text": text}], "isError": bad}
    elif method != "ping":
        return {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"No method {method}."}}
    return {"jsonrpc": "2.0", "id": msg["id"], "result": out}


def command():
    """What an assistant has to start to reach this installation, as one line."""
    exe = Path(sys.executable)
    if exe.stem.lower() == "pythonw":  # the desktop shortcut's; it has no stdin and stdout
        exe = exe.with_name("python" + exe.suffix)
    for name in ("nosphera2-gui", "NoSpherA2-GUI.command"):  # Linux, macOS: a zip's launcher (tools/make_bundle.py)
        if (sh := exe.parent.parent.parent / name).is_file():
            return shlex.join([str(sh), "--mcp"])
    return subprocess.list2cmdline([str(exe), "-m", "nosgui", "--mcp"])


def serve():
    """`python -m nosgui --mcp`, until the assistant closes stdin. Nothing else may print to stdout."""
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    name = address(settings_for()[0])
    for line in sys.stdin:
        if line.strip():
            try:
                msg = json.loads(line)
            except ValueError:
                msg = None
            if out := reply(name, msg):
                print(json.dumps(out), flush=True)
