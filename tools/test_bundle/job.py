"""Run one real NoSpherA2 job through nosgui.worker. Run it with the bundle's own python:
    python -I job.py <library> <epoxide.gbw>
Exit code 0 only if the worker returns 0 and the cube exists and is not empty."""
import json, shutil, subprocess, sys, tempfile
from pathlib import Path

lib, gbw = Path(sys.argv[1]), Path(sys.argv[2])
with tempfile.TemporaryDirectory(prefix="nosjob ") as d:  # a space in the path on purpose
    shutil.copy(gbw, d)
    job = {"dll": str(lib), "cwd": d,
           "argv": ["-wfn", gbw.name, "-rho", "-resolution", "0.5", "-radius", "2.0"]}
    r = subprocess.run([sys.executable, "-I", "-m", "nosgui.worker"], input=json.dumps(job), text=True,
                       capture_output=True, timeout=300)
    cube = Path(d, gbw.stem + "_rho.cube")
    size = cube.stat().st_size if cube.exists() else -1
    print(f"worker exit {r.returncode}, {cube.name}: {size} bytes")
    if r.returncode or size <= 0:
        print(r.stdout[-2000:], r.stderr[-2000:])
        sys.exit(1)
