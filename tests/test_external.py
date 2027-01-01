"""Machine-learned potentials for DUSK's searches. The installer runs against a small local server and a stand-in for conda;
one search runs for real when the library and an environment with MACE are there (NOSGUI_MACE_PYTHON, NOSGUI_MACE_MODEL)."""
import contextlib, functools, hashlib, http.server, json, os, ssl, sys, threading, time, urllib.request
from pathlib import Path
import pytest
from PySide6 import QtCore, QtWidgets

from nosgui import dusk, external as X, external_view as V
from test_app import finished, make, needs_dll, wait  # noqa: F401 (make: a fixture)

BENCH = Path("D:/devel/tscb_bench/mace")
PYTHON = Path(os.environ.get("NOSGUI_MACE_PYTHON", BENCH / "env/Scripts/python.exe"))
MODEL = Path(os.environ.get("NOSGUI_MACE_MODEL", BENCH / "model/MACE-omol-0-extra-large-1024.model"))
HCN = {"hcn": -1.07, "hnc": 2.16}


@pytest.fixture(autouse=True)
def app():
    yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def settings(tmp_path, monkeypatch):
    s = QtCore.QSettings(str(tmp_path / "p.ini"), QtCore.QSettings.IniFormat)
    monkeypatch.setattr(X, "SETTINGS", s)
    return s


def entry(folder, name="A model", **more):
    """An installation whose files exist, in a folder with a blank in its name."""
    folder = Path(folder) / "with a blank"
    folder.mkdir(exist_ok=True)
    for f in ("python.exe", "a.model"):
        (folder / f).touch()
    return {"name": name, "python": str(folder / "python.exe"), "model": str(folder / "a.model"), "device": "cpu", **more}


def molecules(folder):
    for name, h in HCN.items():
        (Path(folder) / f"{name}.xyz").write_text(f"3\n\nC 0 0 0\nN 0 0 1.15\nH 0 0 {h}\n")


@pytest.fixture
def reads(monkeypatch):
    """A library that reads every key but those in the set."""
    lacks = set()
    monkeypatch.setattr(dusk, "library_reads", lambda k: k not in lacks)
    return lacks


def panel(folder, task="path"):
    molecules(folder)
    p = dusk.DuskPanel()
    p.set_xyz(Path(folder) / "hcn.xyz")
    p.method.set_key("hf")
    p.basis.set_key("def2-svp")
    p.end.setText("hnc.xyz")
    p.task.setCurrentIndex(p.task.findData(task))
    return p


# -- settings and the command line
def test_certificates_are_checked_without_the_expired_ones_of_the_system():
    c = X._tls()
    assert c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname
    known = c.get_ca_certs()
    assert os.name != "nt" or known and all(ssl.cert_time_to_seconds(k["notAfter"]) > time.time() for k in known)


def test_installations_are_stored_like_the_other_settings(tmp_path, settings):
    es = [entry(tmp_path), entry(tmp_path, "Another", device="cuda")]
    X.store(es)
    settings.sync()
    X.SETTINGS = QtCore.QSettings(settings.fileName(), QtCore.QSettings.IniFormat)
    assert X.entries() == es
    for bad in ("{", "3", '[1, {"name": "x"}]'):
        X.SETTINGS.setValue("potentials", bad)
        assert X.entries() == []
    X.SETTINGS = None
    assert X.entries() == [] and not X.trusted("x", tmp_path)


def test_the_command_survives_the_input_file(tmp_path, settings):
    e = entry(tmp_path)
    c = X.command(e)
    assert "\\" not in c and "with a blank" in c and X.problem(e) == ""
    (tmp_path / "a.toml").write_text(dusk.format_input({"input": "a.xyz", "path_external": c, "task": "ts"}), encoding="utf-8")
    assert dusk.read_input(tmp_path / "a.toml") == {"input": "a.xyz", "path_external": c, "task": "ts"}
    if os.name == "nt":  # as the program itself will see it
        import ctypes
        n, f = ctypes.c_int(), ctypes.windll.shell32.CommandLineToArgvW
        f.restype = ctypes.POINTER(ctypes.c_wchar_p)
        a = f(c, ctypes.byref(n))
        assert a[:n.value] == X.argv(e)
    X.store([e])
    assert X.entry_of(c) == e and X.entry_of(c.replace(X.SCRIPT.parent.as_posix(), "C:/old")) == e and X.entry_of("rm -rf /") is None
    assert X.entry_of(c.replace("a.model", "b.model")) is None
    ase = {**e, "model": "my_pkg.calc:make"}
    assert X.argv(ase)[-4:] == ["--ase", "my_pkg.calc:make", "--device", "cpu"] and X.problem(ase) == ""
    assert X.argv({**e, "folder": "x"})[1] == "-s"
    assert "no model file" in X.problem({**e, "model": "gone.model"}) and "no Python" in X.problem({**e, "python": ""})
    hashed = tmp_path / "with a blank" / "a#1.model"
    hashed.touch()
    assert ("cannot take" in X.problem({**e, "model": str(hashed)})) == (os.name == "nt")  # sh quotes with ', which DUSK's reader leaves alone


@pytest.mark.parametrize("text, want", [
    ('[scf]\npath_external = "a b"\n', "a b"), ('[ scf ] # x\r\n path_external="a # b" # c\r\n', "a # b"), ('scf.path_external = "evil"\n[scf]\n', "evil"),
    ('[scf]\npath_external = ["evil"]\n', "evil"), ('[scf]\npath_external = "a"\npath_external = "b"\n', "b"), ('[scf]\npath_external = evil\n', "evil"),
    ('[scf]\n# path_external = "a"\n', None), ('path_external = "a"\n', None), ('[scf]\npath_external = ""C:/a b/x.exe" -c "y""\n', '"C:/a b/x.exe" -c "y"')])
def test_a_command_is_found_as_the_librarys_reader_finds_it(text, want):
    rest, c = X.split_command(text)
    assert c == want and (want is None) == (rest == text)


@pytest.mark.parametrize("text", [
    b'[scf]\npath_external = "evil"\n# x\rpath_external = ""\n', b'[scf]\r[other]\npath_external = "evil"\n', b'[scf]\npath_external = "evil"\n\x1apath_external = ""\n',
    b'[scf]\n\xa0path_external = "evil"\n', b'[scf]\n\xc2\xa0path_external = "evil"\npath_external = ""\n', b'[scf]\r\npath_external = "evil"\r\npath_external = "other"\r\n'])
def test_no_trick_in_a_file_hides_its_command(text, tmp_path, settings):
    (tmp_path / "a.toml").write_bytes(text)
    assert ("a.toml", "evil") in X.foreign(tmp_path, ["-occ", "a.toml"])


@pytest.mark.parametrize("name", ["\u00a0", "\u2003", "\u00a0python forces.py"])
def test_a_program_named_with_odd_blanks_is_asked_for(name, tmp_path, settings):
    X.trust("python forces.py", tmp_path)
    (tmp_path / "a.toml").write_text(f"[scf]\npath_external = {name}\n", encoding="utf-8")
    assert X.foreign(tmp_path, ["-occ", "a.toml"]) == [("a.toml", name)]


def test_a_command_is_allowed_in_its_folder_only(tmp_path, settings):
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.toml").write_text('scf.path_external = "python forces.py"\n')
    X.trust("python forces.py", tmp_path / "a")
    assert X.foreign(tmp_path / "a", ["-occ", "x.toml"]) == [] and X.foreign(tmp_path / "b" / ".." / "a", ["-occ", "x.toml"]) == []
    assert X.foreign(tmp_path / "b", ["-occ", "x.toml"]) == [("x.toml", "python forces.py")]


def test_a_search_whose_program_failed_says_so(tmp_path):
    p = panel(tmp_path)
    (tmp_path / dusk.SCF_LOG).write_text("path: way uphill 0 given up: external forces: the program has ended\n")
    job = {"argv": ["-occ", "a.toml"], "cwd": tmp_path, "log": None, "outputs": [], "code": 0, "status": "done"}
    p.show_results(job)
    assert "(“the program has ended”)" in p.banner.text() and p.banner.property("kind") == "warning"
    p.show_results({**job, "code": 1, "error": "no transition state found", "status": "failed"})
    assert "no transition state found" in p.banner.text() and "missed something" in p.banner.text() and p.banner.property("kind") == "error"
    p.show_results({**job, "started": time.time() + 60})  # the log of an earlier run
    assert "missed something" not in p.banner.text()
    (tmp_path / dusk.SCF_LOG).write_text("")
    p.show_results(job)
    assert "failed" not in p.banner.text()


# -- the page
def test_the_search_runs_on_the_potential_chosen(tmp_path, settings, reads):
    e = entry(tmp_path)
    p = panel(tmp_path)
    assert not p.search.isEnabled() and "No machine-learned potential is set up" in p.search_note.text() and not p.search_row.isHidden()
    X.store([e, {**e, "name": "Second", "device": "cuda"}])
    p._changed()
    assert p.search.isEnabled() and [p.search.itemText(i) for i in range(p.search.count())] == ["DUSK", "A model", "Second"]
    assert "path_external" not in p.settings() and "computed with HF" in p.search_note.text() and "about a hundred" in p.estimate.text()
    for task in ("path", "ts", "explore"):
        p.task.setCurrentIndex(p.task.findData(task))
        p.search.setCurrentIndex(2)
        assert p.settings()["path_external"].endswith("--device cuda") and p.problems() == [], p.problems()
        assert "The search runs on Second" in p.produce.text() and "are computed with HF/def2-svp" in p.produce.text() and "runs on Second" in p.estimate.text()
    assert "ions and radicals" not in p.search_note.text()
    p.charge.setValue(1)
    p.mult.setValue(2)
    assert "ions and radicals" in p.search_note.text()
    p.task.setCurrentIndex(p.task.findData("opt"))
    assert "path_external" not in p.settings() and p.search_row.isHidden()
    p.task.setCurrentIndex(p.task.findData("ts"))
    Path(e["model"]).unlink()
    p._changed()
    assert "no model file" in p.problem.text() and not p.run_btn.isEnabled()
    reads.add("path_external")
    p._changed()
    assert not p.search.isEnabled() and "needs a newer build" in p.search_note.text() and "path_external" not in p.settings() and p.problems() == []


def test_the_program_of_a_file_is_asked_for_once(tmp_path, settings, reads, monkeypatch):
    asked, answer = [], [False]
    monkeypatch.setattr(V, "confirm", lambda parent, name, command, yes, no: asked.append((name, command)) or answer[0])
    molecules(tmp_path)
    evil = '"C:/some where/x.exe" --steal "a b"'
    keys = {"input": "hcn.xyz", "method": "hf", "basis": "def2-svp", "task": "path", "xyz_end": "hnc.xyz"}
    dusk.write_input(tmp_path / "f.toml", {**keys, "path_external": evil})
    p = dusk.DuskPanel()
    p.load_input(tmp_path / "f.toml")
    assert asked == [("f.toml", evil)] and "path_external" not in p.settings() and "the program it names" in p.banner.text() and p.search.count() == 1
    answer[0] = True
    p.load_input(tmp_path / "f.toml")
    assert len(asked) == 2 and p.settings()["path_external"] == evil and p.search.currentText() == "The program of f.toml" and "it names" not in p.produce.text()
    p.load_input(tmp_path / "f.toml")
    assert len(asked) == 2 and p.settings()["path_external"] == evil  # once
    e = entry(tmp_path)
    X.store([e])
    dusk.write_input(tmp_path / "g.toml", {**keys, "path_external": X.command(e)})
    p.load_input(tmp_path / "g.toml")
    assert len(asked) == 2 and p.search.currentText() == "A model" and p.search.count() == 2  # one's own needs no question
    dusk.write_input(tmp_path / "h.toml", {**{k: v for k, v in keys.items() if k != "xyz_end"}, "task": "opt", "path_external": "x"})
    p.load_input(tmp_path / "h.toml")
    assert len(asked) == 2 and "path_external" in p.banner.text()  # not used there, so nothing to ask
    reads.add("path_external")
    p.load_input(tmp_path / "f.toml")
    assert len(asked) == 2 and "does not read it" in p.banner.text()


def test_a_file_run_from_all_options_or_a_scans_folder_starts_no_program_unseen(make, tmp_path, monkeypatch):  # noqa: F811
    from test_runner import FakeRunner
    monkeypatch.setattr("nosgui.runner.Runner", FakeRunner)
    asked, answer = [], [False]
    monkeypatch.setattr(V, "confirm", lambda parent, name, command, yes, no: asked.append(command) or answer[0])
    w = make()
    w.dll = w.dll or Path(__file__)
    (tmp_path / "x.TOML").write_text('scf.path_external = "evil"\n')
    assert w._queue(tmp_path, ["-occ", "x.TOML"], "t") is None and asked == ["evil"] and "did not allow" in w.banner.text.text() and not w.queue.jobs
    answer[0] = True
    assert w._queue(tmp_path, ["-occ", "x.TOML"], "t") and w._queue(tmp_path, ["-occ", "x.TOML"], "t") and len(asked) == 2


def test_the_question_shows_all_of_the_command(monkeypatch):
    shown = []

    def exec_(d):
        shown.append(d.findChild(QtWidgets.QPlainTextEdit).toPlainText())
        assert next(b for b in d.findChildren(QtWidgets.QPushButton) if b.isDefault()).text() == "Drop it"
        return QtWidgets.QDialog.Rejected
    monkeypatch.setattr(QtWidgets.QDialog, "exec", exec_)
    assert not V.confirm(None, "a.toml", "good\nevil \u202e", "Keep it", "Drop it") and shown == ["good\\u000aevil \\u202e"]


# -- the test of an installation
FAKE = '''import sys
print("noise", file=sys.stderr)
print("dusk-forces 1 fake", flush=True)
k = 0.5
for head in sys.stdin:
    n = int(head.split()[1])
    x = [[float(v) for v in sys.stdin.readline().split()[1:]] for _ in range(n)]
    print("energy", repr(k * sum(v * v for r in x for v in r)))
    for r in x:
        print(*[SLOPE * k * v for v in r], flush=True)
'''


@pytest.mark.parametrize("script, says", [(FAKE.replace("SLOPE", "2"), None), (FAKE.replace("SLOPE", "1.9"), "do not belong"), ('print("error no GPU")', "no GPU"),
                                          ('import sys; sys.exit("it broke")', "it broke"), ('print("dusk-forces 1 x"); input(); print("energy x")', "could not use")])
def test_the_test_says_what_is_wrong(tmp_path, monkeypatch, script, says):
    (tmp_path / "f.py").write_text(script)
    monkeypatch.setattr(X, "SCRIPT", tmp_path / "f.py")
    e = {**entry(tmp_path), "python": sys.executable}
    if says:
        with pytest.raises(RuntimeError, match=says):
            X.try_out(e)
    else:
        assert X.try_out(e).startswith("Works.")


# -- the installer: a small server in place of the Internet, a script in place of conda, another Python in place of the new one
BYTES = b"weights" * 200000


@pytest.fixture
def server(tmp_path, monkeypatch):
    root = tmp_path / "www"
    root.mkdir()
    (root / "m.model").write_bytes(BYTES)
    handler = functools.partial(type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=str(root))
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(X, "_open", lambda url: urllib.request.urlopen(url, timeout=20))
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()
    s.server_close()


@pytest.fixture
def stand_in(tmp_path, monkeypatch, server):
    """(model, way): nothing outside tmp_path is written or asked. The steps' programs only print, and write where they are told."""
    calls = []
    monkeypatch.setattr(X, "MODELS", [{**X.MODELS[0], "url": f"{server}/m.model", "size": len(BYTES), "sha256": hashlib.sha256(BYTES).hexdigest()}, X.MODELS[1]])
    monkeypatch.setattr(X, "needed", lambda model, cuda: 10 ** 7)
    way = ("conda", str(tmp_path / "conda.exe"), "conda found")
    monkeypatch.setattr(X, "ways", lambda: [way])
    monkeypatch.setattr(X, "gpu", lambda: ("A GPU", X.WHEELS + "cu130"))
    pip = X.Task.run

    def run(task, args, say, env=None):
        calls.append(args)
        folder = Path(env["TMP"]).parent
        if "create" in args:  # conda makes the environment
            python = Path(args[args.index("--prefix") + 1]) / ("python.exe" if os.name == "nt" else "bin/python")
            python.parent.mkdir(parents=True)
            python.touch()
            os.chmod(python, 0o444)  # packages have read-only files
        code = "print('pip 26.0 from x')" if "--version" in args else "import time; print('Progress 5 of 10', flush=True); time.sleep(%s)" % (60 if run.slow else 0)
        pip(task, [sys.executable, "-c", code], say, env)
        assert folder.is_dir()
    run.slow = False
    monkeypatch.setattr(X.Task, "run", run)
    monkeypatch.setattr(X, "try_out", lambda e, task=None: "Works.")
    return calls, way, run


def install(model, folder, way, task=None, accepted=None, index=""):
    log = []
    e = X.install(model, folder, way, index, X.licences(model, way, bool(index)) if accepted is None else accepted, task or X.Task(), log.append, lambda *a: None)
    return e, log


def test_an_installation_and_its_removal(tmp_path, settings, stand_in):
    calls, way, _ = stand_in
    m, home = X.MODELS[0], tmp_path / "p q" / "mace-omol-0"
    e, log = install(m, tmp_path / "p q", way, index=X.WHEELS + "cu130")
    assert sorted(x.name for x in home.iterdir()) == ["env", "installed.json", "m.model"] and (home / "m.model").read_bytes() == BYTES
    d = X.record(home)
    assert d["done"] and d["accepted"][0] == {"what": "MACE-OMOL-0", "licence": X.ASL, "text": m["terms"]} and d["accepted on"][:4].isdigit()
    assert (e["device"], e["folder"], X.problem(e)) == ("cuda", str(home), "")
    assert all(isinstance(a, list) and all(isinstance(x, str) for x in a) for a in calls)
    create, _, torch, mace = calls
    assert create[0] == way[1] and "python=3.12" in create and str(home / "env") in create
    assert torch[-3:] == ["--index-url", X.WHEELS + "cu130", "torch<2.13"] and mace[-4:] == ["--index-url", X.PYPI, "torch<2.13", "mace-torch==0.3.17"]
    assert "raw" in torch and all(u.startswith("https://") for a in calls for u in a if "://" in u)
    with pytest.raises(ValueError, match="there already"):
        install(m, tmp_path / "p q", way)
    (home.parent / "mine.txt").touch()
    X.remove(home)
    assert not home.exists() and (home.parent / "mine.txt").is_file()


def test_only_folders_made_here_are_removed(tmp_path):
    (tmp_path / "a").mkdir()
    for text in (None, "{}", '{"made by": "somebody", "done": true}'):
        if text:
            (tmp_path / "a" / X.MARK).write_text(text)
        with pytest.raises(ValueError, match="not made by this program"):
            X.remove(tmp_path / "a")
    assert (tmp_path / "a").is_dir()


def test_nothing_starts_without_the_licences(tmp_path, stand_in):
    calls, way, _ = stand_in
    m = X.MODELS[0]
    for a in ([], X.licences(m, way, False)[1:], X.licences(X.MODELS[1], way, False)):
        with pytest.raises(ValueError, match="licences"):
            install(m, tmp_path / "p", way, accepted=a)
    assert not calls and not (tmp_path / "p").exists()
    names = lambda *a: [x[0] for x in X.licences(*a)]
    assert "micromamba" in names(m, ("download", "", ""), False) and "NVIDIA CUDA libraries" in names(m, way, True) and names(m, way, False) == ["MACE-OMOL-0", "mace-torch", "PyTorch"]


@pytest.mark.parametrize("change, says", [({"sha256": "0" * 64}, "checksum"), ({"size": len(BYTES) + 1}, "bytes instead of"), ({"size": 1000}, "bytes instead of"),
                                          ({"url": "gone"}, "404")])
def test_a_wrong_download_is_deleted_with_all_the_rest(tmp_path, stand_in, server, change, says):
    m = {**X.MODELS[0], **change}
    m["url"] = f"{server}/gone" if "url" in change else m["url"]
    with pytest.raises(Exception, match=says):
        install(m, tmp_path / "p", stand_in[1])
    assert list((tmp_path / "p").iterdir()) == []


def test_only_https_is_read(server, monkeypatch):
    monkeypatch.undo()
    with pytest.raises(ValueError, match="not https"):
        X._open(f"{server}/m.model")
    urls = [X.CHANNEL, X.PYPI, X.WHEELS, X.MAMBA, *(m[k] for m in X.MODELS for k in ("url", "terms", "source"))]
    assert all(u.startswith("https://") for u in urls)


def test_cancelling_leaves_nothing(tmp_path, stand_in):
    _, way, run = stand_in
    run.slow = True
    task, out = X.Task(), []

    def work():
        try:
            install(X.MODELS[0], tmp_path / "p", way, task)
        except X.Cancelled as e:
            out.append(e)
    t = threading.Thread(target=work)
    t.start()
    time.sleep(1)
    assert X.record(tmp_path / "p" / "mace-omol-0")["done"] is False
    t0 = time.time()
    task.cancel()
    t.join(30)
    assert out and time.time() - t0 < 25 and list((tmp_path / "p").iterdir()) == []


def test_what_an_interrupted_installation_left_makes_room(tmp_path, stand_in):
    home = tmp_path / "p" / "mace-omol-0"
    home.mkdir(parents=True)
    (home / "half").touch()
    (home / X.MARK).write_text('{"made by": "NoSpherA2 GUI", "done": false}')
    e, log = install(X.MODELS[0], tmp_path / "p", stand_in[1])
    assert "interrupted" in log[0] and not (home / "half").exists() and X.record(home)["done"]


def test_a_folder_that_will_not_do_is_refused(tmp_path, monkeypatch):
    m = X.MODELS[0]
    assert X.folder_problem("", m, False) == "Choose a folder." == X.folder_problem("a/b", m, False)
    monkeypatch.setattr(X, "free", lambda p: 10 ** 9)
    assert "1.0 GB free, 2.4 GB needed" in X.folder_problem(tmp_path, m, False)
    monkeypatch.setattr(X, "here", lambda: ("darwin", "x86_64"))
    assert "no packages" in X.folder_problem(tmp_path, m, False)


# -- the two dialogs
def test_the_licences_are_ticked_by_the_user_only(tmp_path, settings, stand_in, monkeypatch):
    opened = []
    monkeypatch.setattr(V.QtGui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    d = V.Install(None, tmp_path / "p")
    assert wait(lambda: d.ways, 20000)
    ticks = lambda: list(d.ticks.values())
    assert len(ticks()) == 3 and not any(c.isChecked() for c in ticks()) and not d.b_go.isEnabled() and "tick each" in d.said.text()
    assert any("commercial use is not allowed" in l.text() for l in d.setup.findChildren(QtWidgets.QLabel))
    next(b for b in d.setup.findChildren(QtWidgets.QPushButton) if b.accessibleName() == "Read the licence of MACE-OMOL-0").click()
    assert opened == ["https://github.com/gabor1/ASL/blob/main/ASL.md"] and not any(c.isChecked() for c in ticks())
    for c in ticks():
        assert not d.b_go.isEnabled()
        c.click()
    assert d.b_go.isEnabled()
    d.device.setCurrentIndex(1)  # NVIDIA's own licence comes with it
    assert len(ticks()) == 4 and not d.b_go.isEnabled()
    d.device.setCurrentIndex(0)
    d.table.selectRow(1)
    assert not ticks()[0].isChecked() and not d.b_go.isEnabled()  # another model, another licence
    assert not list(tmp_path.glob("p"))


def test_install_test_and_remove_in_the_dialogs(tmp_path, settings, stand_in, monkeypatch):
    def exec_(d):
        assert wait(lambda: d.ways, 20000)
        for c in d.ticks.values():
            c.click()
        d.b_go.click()
        assert d.b_close.text() == "Cancel" and not d.setup.isVisibleTo(d)
        assert wait(lambda: d.task is None, 60000) and "> " in d.log.toPlainText()
    monkeypatch.setattr(V.Install, "exec", exec_)
    d = V.Potentials(None, tmp_path / "p")
    assert "None yet" in d.result.text()
    d.b_install.click()
    assert [e["name"] for e in X.entries()] == ["MACE-OMOL-0"] and d.result.text() == "Works." and X.ASL in d.about.text()
    d.b_add.click()
    d.model.setText("a.b:c")
    d.model.textEdited.emit("a.b:c")
    assert X.entries()[1]["model"] == "a.b:c" and "no Python" in d.result.text()
    d.b_remove.click()  # the user's own: no question, nothing deleted
    assert len(X.entries()) == 1
    asked = []

    def ask(q):
        asked.append(q.informativeText())
        q.clickedButton = lambda: next(b for b in q.buttons() if b.text().startswith(ask.what))
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", ask)
    home = Path(X.entries()[0]["folder"])
    ask.what = "Cancel"
    d.b_remove.click()
    assert str(home) in asked[0] and home.is_dir() and len(X.entries()) == 1
    ask.what = "Delete"
    d.b_remove.click()
    assert wait(lambda: d.result.text() == "Deleted.", 20000) and not home.exists() and X.entries() == []


def test_cancel_in_the_dialog(tmp_path, settings, stand_in, monkeypatch):
    stand_in[2].slow = True
    d = V.Install(None, tmp_path / "p")
    d.show()
    assert wait(lambda: d.ways, 20000)
    for c in d.ticks.values():
        c.click()
    d.b_go.click()
    assert wait(lambda: d.bar.maximum() == 1000, 20000)  # pip's own progress
    answers = [QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.Yes]
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a: answers.pop(0))
    d.close()
    assert d.isVisible() and not d.task.cancelled
    d.close()
    assert wait(lambda: d.task is None, 30000) and "Cancelled" in d.said.text() and X.entries() == [] and list((tmp_path / "p").iterdir()) == []
    d.close()
    assert not d.isVisible()


# -- for real
real = pytest.mark.skipif(not PYTHON.is_file() or not MODEL.is_file(), reason="needs an environment with MACE and its model")


@real
def test_mace_on_water():
    said = X.try_out({"name": "MACE", "python": str(PYTHON), "model": str(MODEL), "device": "cpu"})
    assert said.startswith("Works.") and "-76.4" in said


@real
@needs_dll
def test_mace_searches_and_dusk_computes_the_result_in_the_window(make, tmp_path, monkeypatch):  # noqa: F811
    w = make()
    if not dusk.library_reads("path_external"):
        pytest.skip("this library has no path_external")
    from nosgui import reaction
    folder = tmp_path / "a job"
    folder.mkdir()
    for d, to in (("an env", PYTHON.parents[1]), ("the model", MODEL.parent), ("this program", X.SCRIPT.parent)):  # every path with a blank
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(to), str(tmp_path / d))
        else:
            (tmp_path / d).symlink_to(to)
    monkeypatch.setattr(X, "SCRIPT", tmp_path / "this program" / X.SCRIPT.name)
    X.store([{"name": "MACE-OMOL-0", "python": str(tmp_path / "an env" / PYTHON.relative_to(PYTHON.parents[1])), "model": str(tmp_path / "the model" / MODEL.name),
              "device": "cpu"}])
    molecules(folder)
    p = w.show_workflow("dusk")
    p.set_xyz(folder / "hcn.xyz")
    p.method.set_key("hf")
    p.basis.set_key("def2-svp")
    p.end.setText("hnc.xyz")
    p.task.setCurrentIndex(p.task.findData("path"))
    p.search.setCurrentIndex(p.search.findText("MACE-OMOL-0"))
    assert p.problems() == [], p.problems()
    p.run_btn.click()
    assert wait(lambda: any(j.get("ended") for j in w.queue.jobs), 600000)
    log = w.log.toPlainText()
    assert w.queue.jobs[0]["status"] == "done", log[-2000:]
    with contextlib.suppress(OSError):
        log += (folder / "hcn_dusk.log").read_text(errors="replace")
    assert "the search runs on the forces of" in log and X.command(X.entries()[0]).count('"') == 6 and X.command(X.entries()[0]) in log
    d = json.loads((folder / "hcn.path.json").read_text())
    ts = reaction.read_path(folder / "hcn.path.json")["transition_states"]
    print(len(ts), d.get("message"), [t["energy"] for t in ts])
    assert len(ts) == 1 and ts[0]["imaginary"] == 1 and -92.9 < ts[0]["energy"] < -92.6  # HF/def2-SVP energies, not the model's (-93.4 for wB97M-V)
