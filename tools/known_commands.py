"""Run every non-full case of .nosphera2/tests/tests.toml through the GUI worker; write tests/data/known_commands.json.

Argv rule = tests/src/IntegrationTests.cpp run_inprocess_test: [defaults] first, then each `[name.args]` key as `-key`
followed by its values; a value that is true/""/"true" is dropped, false is dropped (the `-key` stays).
Run from the repo root: python tools/known_commands.py [name ...]
"""
import json, os, posixpath, shutil, sys, tempfile, time, tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))
from test_worker import DLL, REPO, run_worker  # noqa: E402

TESTS = REPO / "tests"
OUT = ROOT / "tests" / "data" / "known_commands.json"
DEFAULTS = [("all_charges", "true"), ("no_date", "true"), ("no_gpu_grid", "true")]
TIMEOUT = 180


def val_str(v):
    return str(v).lower() if isinstance(v, bool) else str(v)


def build_argv(args):
    argv = []
    for k, v in DEFAULTS + list(args.items()):
        argv.append("-" + k)
        for x in v if isinstance(v, list) else [v]:
            s = val_str(x)
            if s not in ("true", "True", "", "false", "False"):
                argv.append(s)
    return argv


def skip_reason(name, case):
    a = case.get("args", {})
    if case.get("full"):
        return "full (slow)"
    if "gpu_grid" in a or "gpu" in name.lower().split("_"):
        return "GPU only"
    if any("gennbo" in str(x).lower() for x in a) or "gennbo" in name.lower():
        return "gennbo not available"
    return None


def snapshot(d):
    return {str(p.relative_to(d)).replace("\\", "/"): (p.stat().st_size, p.stat().st_mtime_ns) for p in d.rglob("*") if p.is_file()}


def run_case(name, case):
    t0 = time.time()
    rec = {"name": name, "directory": case["directory"]}
    args = case.get("args", {})
    argv = build_argv(args)
    rec["argv"] = argv
    tmp = Path(tempfile.mkdtemp(prefix="kc_"))
    try:
        # copy the case's top-level folder, plus any sibling folder referenced as ../x
        tops = {case["directory"].split("/")[0]}
        for v in (x for vs in args.values() for x in (vs if isinstance(vs, list) else [vs])):
            if isinstance(v, str) and "../" in v:
                tops.add(posixpath.normpath(posixpath.join(case["directory"], v)).split("/")[0])
        for t in tops:
            if (TESTS / t).is_dir():
                shutil.copytree(TESTS / t, tmp / t)
        cwd = tmp / case["directory"]
        rec["inputs"] = sorted(v for vs in args.values() for v in (vs if isinstance(vs, list) else [vs])
                               if isinstance(v, str) and v and (cwd / v).is_file())
        run_argv = list(argv)
        if "out" not in args:
            run_argv += ["-out", "gui_job.log", "-no_date"]
        if "cpus" not in args:
            run_argv += ["-cpus", "4"]
        before = snapshot(cwd)
        try:
            r = run_worker_timeout(cwd, run_argv)
            code = r.returncode & 0xFFFFFFFF if r.returncode < 0 else r.returncode
        except Exception as e:  # subprocess.TimeoutExpired
            rec.update(status="timeout", exit=None, seconds=round(time.time() - t0, 1), error=type(e).__name__)
            return rec
        rec["exit"] = code
        rec["status"] = "ok" if code == 0 else "failed"
        rec["seconds"] = round(time.time() - t0, 1)
        after = snapshot(cwd)
        rec["outputs"] = [[k, v[0]] for k, v in sorted(after.items()) if before.get(k) != v][:40]
        if code != 0:
            logname = args.get("out") or "gui_job.log"
            log = cwd / logname
            lines = [l.strip() for l in log.read_text(errors="replace").splitlines() if l.strip()] if log.is_file() else []
            errs = [l for l in lines if "error" in l.lower() or "fail" in l.lower() or "not exist" in l.lower()]
            rec["error"] = (errs or lines or [r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "no output"])[-1][:300]
        return rec
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_worker_timeout(cwd, argv):
    import subprocess
    job = json.dumps({"dll": str(DLL), "cwd": str(cwd), "argv": argv})
    return subprocess.run([sys.executable, "-m", "nosgui.worker"], input=job, text=True, capture_output=True,
                          timeout=TIMEOUT, env={**os.environ, "OCC_DATA_PATH": str(REPO / "occ" / "share"),
                                                "PYTHONPATH": str(ROOT / "src")})


def main():
    cases = {k: v for k, v in tomllib.loads((TESTS / "tests.toml").read_text(encoding="utf-8")).items()
             if k != "defaults" and "directory" in v}
    only = sys.argv[1:]
    recs, todo = [], []
    for n, c in sorted(cases.items()):
        if only and n not in only:
            continue
        why = skip_reason(n, c)
        if why:
            recs.append({"name": n, "directory": c["directory"], "argv": build_argv(c.get("args", {})), "status": "skipped", "reason": why})
        else:
            todo.append((n, c))
    with ThreadPoolExecutor(4) as ex:
        recs += list(ex.map(lambda t: run_case(*t), todo))
    recs.sort(key=lambda r: r["name"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(recs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    c = {s: sum(r["status"] == s for r in recs) for s in ("ok", "failed", "timeout", "skipped")}
    print("ok %(ok)d  failed %(failed)d  timeout %(timeout)d  skipped %(skipped)d" % c)
    ran = [r for r in recs if "seconds" in r]
    print("slowest:", ", ".join(f"{r['name']} {r['seconds']}s" for r in sorted(ran, key=lambda r: -r["seconds"])[:10]))
    for r in recs:
        if r["status"] in ("failed", "timeout"):
            print(f"{r['status']} {r['name']}: {r.get('error', '')}")


if __name__ == "__main__":
    main()
