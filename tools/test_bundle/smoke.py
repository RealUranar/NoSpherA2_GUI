"""Headless smoke test of the installed app. Run with the bundle's own python:
    python -I smoke.py <library> <scratch dir>
Builds Main under a throw-away settings scope, checks workflows, example folders and help, then runs the
"maps" example through the app's own queue (worker started as `python -I -m nosgui.worker`)."""
import os, sys, time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NOSGUI_SETTINGS"] = "smoke-test"
lib, scratch = Path(sys.argv[1]), Path(sys.argv[2])
from PySide6 import QtCore, QtWidgets
import nosgui, nosgui.help as help_, nosgui.workflow as wfm
from nosgui.main import Main

print("nosgui from", Path(nosgui.__file__).parent)
assert "site-packages" in Path(nosgui.__file__).parts, "not running from the installed wheel"
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
wfs = wfm.load_workflows()
assert len(wfs) >= 26, len(wfs)
no_ex = [w["id"] for w in wfs if w.get("example") and not (wfm.EXAMPLES / w["example"]["folder"]).is_dir()]
assert not no_ex, f"example folders missing: {no_ex}"
print(f"{len(wfs)} workflows, {sum(bool(w.get('example')) for w in wfs)} with examples, all folders present")

pages = help_.pages(wfs)
empty = [k for k, v in pages.items() if not v.strip()]
assert not empty, f"empty help pages: {empty}"
assert len(pages["user-guide"]) > 500 and help_.glossary() and help_.files(), "guide, glossary or files page missing"
import re
pics = re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", pages["user-guide"])
gone = [p for p in pics if not (help_.GUIDE_DIR / p).is_file()]
assert pics and not gone, f"user guide pictures: {len(pics)} referenced, missing: {gone}"
print(f"user guide pictures: {len(pics)} referenced, all shipped")
print(f"{len(pages)} help pages, glossary {len(help_.glossary())} terms, user guide {len(pages['user-guide'])} chars")

settings = QtCore.QSettings(str(scratch / "s.ini"), QtCore.QSettings.IniFormat)
w = Main(settings, scratch / "data", lib)
basis = w.queue.runner.proc.processEnvironment().value("DUSK_BASIS_DIR")  # DUSK's ECPs need its .gbs files
assert basis == str(lib.parent / "basis") and any(Path(basis).glob("*.gbs")), f"DUSK_BASIS_DIR {basis!r}"
print("DUSK_BASIS_DIR", basis)
p = w.show_workflow("maps", example=True)
assert not p.problems(), p.problems()
p.run_btn.click()
t = time.time()
while not (w.queue.jobs and w.queue.jobs[0].get("ended")) and time.time() - t < 300:
    app.processEvents(QtCore.QEventLoop.AllEvents, 50)
j = w.queue.jobs[0]
print("job status:", j["status"], "| outputs:", [str(o["path"]) for o in j["outputs"]])
if j["status"] != "done":
    print(w.log.toPlainText()[-2000:])
    sys.exit(1)
cube = [Path(str(o["path"])) for o in j["outputs"] if str(o["path"]).endswith("_rho.cube")]
assert cube and cube[0].is_file() and cube[0].stat().st_size > 0, f"no rho cube in {j['outputs']}"
w.close()
print(f"SMOKE OK: {cube[0].name} {cube[0].stat().st_size} bytes")
