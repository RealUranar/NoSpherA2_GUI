"""What can be verified about a macOS zip without a Mac.
usage: python tools/test_bundle/macos_check.py dist/nosgui-macos-arm64.zip   (or ...-x86_64.zip)"""
import collections, stat, struct, sys, zipfile

path = sys.argv[1]
want = {"arm64": 0x0100000C, "x86_64": 0x01000007}[path.rsplit("-", 1)[1].split(".")[0]]
z = zipfile.ZipFile(path)
infos = z.infolist()
mode = lambda i: i.external_attr >> 16
kinds = collections.Counter()
bad = []


def cpus(head):
    """cputypes of a Mach-O or fat file, or None if neither."""
    magic = head[:4]
    if magic in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
        return {struct.unpack("<I", head[4:8])[0]}
    if magic == b"\xca\xfe\xba\xbe":
        n = struct.unpack(">I", head[4:8])[0]
        return {struct.unpack(">I", head[8 + 20 * k:12 + 20 * k])[0] for k in range(n)} if n < 10 else None
    return None


for i in infos:
    if i.is_dir() or stat.S_ISLNK(mode(i)):
        kinds["symlink" if stat.S_ISLNK(mode(i)) else "dir"] += 1
        continue
    head = z.open(i).read(8 + 20 * 4)
    if (head[:2] == b"MZ" or head[:4] == b"\x7fELF") and "pip/_vendor/distlib/" not in i.filename:  # pip ships its own launchers
        bad.append(i.filename)
    c = cpus(head)
    if c is not None:
        kinds["mach-o"] += 1
        if want not in c:
            bad.append(f"{i.filename}: wrong arch {c}")

names = {i.filename.split("/", 1)[1]: i for i in infos if "/" in i.filename}
for n in ("nosphera2/libNoSpherA2.dylib", "nosphera2/libomp.dylib", "NoSpherA2-GUI.command", "python/bin/python3.12"):
    i = names[n]
    print(f"{n}: mode {mode(i) & 0o777:o}, {i.file_size} bytes")
assert mode(names["python/bin/python3.12"]) & 0o111 and mode(names["NoSpherA2-GUI.command"]) & 0o111
print("python/bin/python3 ->", z.read(names["python/bin/python3"]).decode() if stat.S_ISLNK(mode(names["python/bin/python3"])) else "(regular file)")
sp = [n for n in names if n.startswith("python/lib/python3.12/site-packages/")]
so = [n for n in sp if n.endswith(".so")]
print(f"{len(infos)} entries; {dict(kinds)}; {len(so)} .so in site-packages")
print("PySide6 QtCore:", [n for n in so if "/PySide6/QtCore." in n])
print("ELF/PE/wrong-arch files:", bad or "none")
sys.exit(1 if bad else 0)
