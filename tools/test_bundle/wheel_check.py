"""Check a built wheel against src/nosgui: python tools/test_bundle/wheel_check.py <wheel>.
Prints size and the 10 largest members; exit 1 if a file of src/nosgui is missing or the wheel holds repo-only trees."""
import sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
whl = Path(sys.argv[1])
z = zipfile.ZipFile(whl)
names = set(z.namelist())
pkg = ROOT / "src" / "nosgui"
want = {p.relative_to(ROOT / "src").as_posix() for p in pkg.rglob("*")
        if p.is_file() and p.suffix != ".pyc" and "__pycache__" not in p.parts}
missing = sorted(want - names)
bad = sorted(n for n in names if n.split("/")[0] in ("tests", "docs", ".nosphera2", ".nos-bin", "tools")
             or "/.nosphera2/" in n or "/.nos-bin/" in n)
print(f"{whl.name}: {whl.stat().st_size / 2**20:.2f} MB, {len(names)} members, {len(want)} files expected from src/nosgui")
for i in sorted(z.infolist(), key=lambda i: -i.compress_size)[:10]:
    print(f"  {i.compress_size / 2**10:9.0f} KB packed {i.file_size / 2**10:9.0f} KB  {i.filename}")
by_ext = {}
for n in want:
    by_ext[Path(n).suffix] = by_ext.get(Path(n).suffix, 0) + 1
print("expected by suffix:", dict(sorted(by_ext.items())))
print("MISSING from wheel:", missing or "none")
print("repo-only trees in wheel:", bad or "none")
sys.exit(1 if missing or bad else 0)
