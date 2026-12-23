"""The assistant's way in: tool calls on a window, and the whole path from stdin of `--mcp` to a job in it."""
import json, os, runpy, subprocess, sys
from pathlib import Path
import pytest
from PySide6 import QtCore

from nosgui import mcp
from nosgui.project import example_root
from test_app import finished, make, needs_dll, wait  # noqa: F401 (make is a fixture)



@pytest.fixture
def epoxide(tmp_path):
    return example_root("epoxide", tmp_path) / "epoxide/epoxide.gbw"


def refused(*a):
    with pytest.raises(mcp.Refused) as e:
        mcp.call(*a)
    return str(e.value)


def test_the_command_starts_a_python_with_stdin(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "a b/python/bin/pythonw.exe"))
    assert mcp.command() == f'"{tmp_path / "a b/python/bin/python.exe"}" -m nosgui --mcp'
    (tmp_path / "a b").mkdir()
    launchers = runpy.run_path(str(Path(__file__).parents[1] / "tools/make_bundle.py"))["LAUNCHERS"]
    for system in ("linux", "macos"):
        sh = tmp_path / "a b" / launchers[system][0]
        sh.touch()
        assert mcp.command() == f"'{sh}' --mcp"
        sh.unlink()


def test_tasks_are_listed_and_described(make):
    w = make(library=None)
    assert {t["id"] for t in mcp.call(w, "list_tasks", {})} == set(w.workflows)
    d = mcp.call(w, "describe_task", {"task": "maps"})
    assert "wfn" in [i["key"] for i in d["inputs"]] and "options" in d and "display" not in d
    json.dumps([mcp.call(w, "describe_task", {"task": t}) for t in w.workflows])


def test_a_wrong_call_says_why_and_leaves_the_panel_alone(make, epoxide):
    w = make(library=None)
    p = w.show_workflow("maps")
    p.set_option("res", 0.3)
    run = lambda **k: refused(w, "run_task", {"task": "maps", "inputs": {"wfn": str(epoxide)}, **k})
    assert "no task" in refused(w, "run_task", {"task": "nope"})
    assert "task" in refused(w, "run_task", {}) and "no tool" in refused(w, "nope", {})
    assert "no input" in run(inputs={"wave": str(epoxide)}) and "is a path" in run(inputs={"wfn": 1})
    assert "absolute" in run(inputs={"wfn": "epoxide.gbw"}) and "not there" in run(folder=str(epoxide.parent / "gone"))
    assert "not a setting" in run(options={"nope": 1})
    assert "outside" in run(options={"res": 99})  # the panel would quietly take 1.0
    assert "own" in run(options={"mo": ["-rho"]}) or "fit" in run(options={"mo": ["-rho"]})  # no flag through a value
    assert p.values["res"] == 0.3 and not p.files["wfn"] and not w.queue.jobs
    assert "library" in run() and not w.queue.jobs  # a sound call, but this window has none
    assert "no job 7" in refused(w, "job_status", {"job": 7})


def test_a_run_of_two_jobs_is_one_job_to_the_assistant(make, tmp_path, monkeypatch):
    """DUSK's SCF, then the task: the id of the first follows the run to its end; a second run while it lives is refused
    (the panel's Run is Cancel then)."""
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    monkeypatch.setattr(FakeRunner, "cancel", lambda self: self.end(-1), raising=False)
    xyz = example_root("alanine", tmp_path) / "alanine/alanine.xyz"
    w = make()
    if not w.dll:
        pytest.skip("no library")
    args = {"task": "charges", "inputs": {"xyz": str(xyz)}, "options": {"source": "dusk"}}
    job = mcp.call(w, "run_task", args)["job"]
    assert "already" in refused(w, "run_task", args) and len(w.queue.jobs) == 1
    assert mcp.call(w, "job_status", {"job": job})["status"] == "running"
    Path(w.meta[job]["makes"]).write_text("wavefunction")  # what DUSK would write
    w.queue.runner.end(0)
    s = mcp.call(w, "job_status", {"job": job})
    assert len(w.queue.jobs) == 2 and s["status"] in ("queued", "running") and s["title"] == w.workflows["charges"]["title"]
    assert wait(lambda: mcp.call(w, "job_status", {"job": job})["status"] == "running")
    assert mcp.call(w, "cancel_job", {"job": job})["status"] == "cancelled"
    assert w.queue.jobs[-1]["status"] == "cancelled"
    Path(w.meta[job]["makes"]).unlink()
    job = mcp.call(w, "run_task", args)["job"]
    w.queue.runner.end(0)  # DUSK ends well but wrote no file: failed, and the assistant is told so
    s = mcp.call(w, "job_status", {"job": job})
    assert s["status"] == "failed" and "wrote no new" in s["error"]


def talk(ini, *messages):
    """`--mcp` as an assistant starts it; returns the process, its answers come on stdout."""
    p = QtCore.QProcess()
    env = QtCore.QProcessEnvironment.systemEnvironment()
    env.insert("NOSGUI_SETTINGS", str(ini))
    p.setProcessEnvironment(env)
    p.start(sys.executable, ["-m", "nosgui", "--mcp"])
    p.write("".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages).encode())
    p.closeWriteChannel()
    assert wait(lambda: p.state() == QtCore.QProcess.NotRunning, 60000)
    return [json.loads(l) for l in bytes(p.readAllStandardOutput()).splitlines()]


def tool(id, name, **args):
    return {"id": id, "method": "tools/call", "params": {"name": name, "arguments": args}}


def test_protocol_without_a_window(tmp_path):
    env = {**os.environ, "NOSGUI_SETTINGS": str(tmp_path / "s.ini")}
    lines = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
             {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}, {"id": "x", "method": "ping"},
             {"id": 3, "method": "nope"}, tool(4, "list_tasks")]
    text = "".join(json.dumps(l) + "\n" for l in lines) + "no json\n"
    r = subprocess.run([sys.executable, "-m", "nosgui", "--mcp"], input=text, capture_output=True, text=True, timeout=60, env=env)
    init, tools, ping, none, off, bad = map(json.loads, r.stdout.splitlines())
    assert init["result"]["protocolVersion"] == "2025-06-18" and "tools" in init["result"]["capabilities"]
    assert {t["name"] for t in tools["result"]["tools"]} == set(mcp.TOOLS)
    assert all(t["inputSchema"]["type"] == "object" for t in tools["result"]["tools"])
    assert ping == {"jsonrpc": "2.0", "id": "x", "result": {}}
    assert none["error"]["code"] == -32601 and bad["error"]["code"] == -32600
    assert off["result"]["isError"] and "bottom right" in off["result"]["content"][0]["text"]


@needs_dll
def test_an_assistant_runs_a_task_in_the_open_window(make, tmp_path, epoxide):
    w, ini = make(), tmp_path / "s.ini"
    run = tool(1, "run_task", task="maps", inputs={"wfn": str(epoxide)}, options={"res": 0.5})
    assert talk(ini, run)[0]["result"]["isError"] and not w.queue.jobs  # off until the user allows it
    w.mcp_btn.click()
    assert w.mcp_btn.text() == "MCP: on" and w.mcp.isListening()
    assert w.banner.button.text() == "Copy" and mcp.command() in w.banner.text.text()  # the one step left to the user
    second = make()
    second.mcp_btn.click()
    assert second.mcp_btn.text() == "MCP: off" and not second.mcp_btn.isChecked() and "Another" in second.banner.text.text()
    started, ended = talk(ini, run, tool(2, "job_status", job=1, wait=50))
    assert not started["result"]["isError"], started
    s = json.loads(ended["result"]["content"][0]["text"])
    assert s["status"] == "done" and any(o["path"].endswith("epoxide_rho.cube") for o in s["outputs"]) and s["log_end"]
    assert finished(w) and w.queue.jobs[0]["task"]["options"]["res"] == 0.5  # the window's own job, recorded as one
    w.mcp_btn.click()
    assert talk(ini, tool(1, "list_tasks"))[0]["result"]["isError"]
