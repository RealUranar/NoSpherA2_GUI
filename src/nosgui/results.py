"""NoSpherA2's output files and logs turned into data the GUI shows. Pure functions, no Qt."""
import json
import math
import re
import struct
from pathlib import Path

import numpy as np


def tsc_summary(path) -> dict:
    path = Path(path)
    if path.suffix.lower() == ".tscb":
        # tsc_block.h: int32 header size, header, int32 scatterer payload size, payload, int32 reflection count, rows
        with open(path, "rb") as f:
            header = f.read(struct.unpack("<i", f.read(4))[0]).decode(errors="replace")
            n = struct.unpack("<i", f.read(4))[0]
            if header.startswith("SCATTERER_IDS"):  # n ids of 16 bytes, shown as tsc_block's to_hex_string
                raw = f.read(16 * n)
                scatterers = ["%016x%016x" % struct.unpack_from("<QQ", raw, 16 * i) for i in range(n)]
            else:
                scatterers = f.read(n).decode(errors="replace").split()
            reflections = struct.unpack("<i", f.read(4))[0]
        title = next((l[6:].strip() for l in header.splitlines() if l.startswith("TITLE:")), "")
        return {"scatterers": scatterers, "reflections": reflections, "title": title}
    info, reflections = {}, None
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("DATA:"):
                reflections = sum(1 for l in f if l.strip())
                break
            key, _, value = line.partition(":")
            info[key.strip()] = value.strip()
    return {"scatterers": (info.get("SCATTERERS") or info.get("SCATTERER_IDS", "")).split(), "reflections": reflections,
            "title": info.get("TITLE", "")}


def read_nbo(path) -> dict:
    d = json.loads(Path(path).read_text())
    return {"npa": d.get("npa", []), "nbos": d.get("nbos", []), "e2": d.get("e2", []), "nrt": d.get("nrt", {})}


def read_face_values(path) -> dict[str, np.ndarray]:
    with open(path) as f:
        names = f.readline().lstrip("#").split()
    data = np.loadtxt(path, comments="#", ndmin=2)
    return {n: data[:, i] for i, n in enumerate(names)}


def read_fingerprint(path) -> tuple[np.ndarray, np.ndarray]:
    v = read_face_values(path)
    return v["d_i"], v["d_e"]


_TITLE = re.compile(r"^\[([^\]]*)\]$")
_BAR = re.compile(r"^\[([#=\-]+)$")


def parse_progress(tail: str) -> tuple[str, float] | None:
    # progress_bar.cpp: a title line "[  text  ]" one wider than the bar, then "[" + done+1 fill characters rewritten in
    # place; only a finished bar gets "] 100%", so an open "[====" as the last line is a bar in progress
    lines = re.split(r"\r?\n|\r", tail)
    bar = _BAR.match(lines[-1])
    if not bar:
        return None
    for line in reversed(lines[:-1]):
        title = _TITLE.match(line)
        if title:
            width = len(title.group(1)) - 1
            return title.group(1).strip(), min(1.0, (len(bar.group(1)) - 1) / width)
    return None


def error_summary(log: str) -> str | None:
    # err_checkf writes "Error in <function>", "\t\tat: <file> line: <n>", then the message on the following lines
    lines = log.splitlines()
    starts = [i for i, l in enumerate(lines) if l.startswith("Error in ")]
    if not starts:
        return None
    i = starts[-1]
    if " at: " in lines[i]:  # the one-line console form
        return re.sub(r".* line: \d+ ", "", lines[i], count=1).strip()
    message = [l.strip() for l in lines[i + 2:] if l.strip()]
    return " ".join(message) or None


_KINDS = {"attractor": "nuclear", "bond": "bond", "ring": "ring", "cage": "cage"}


def parse_critical_points(log: str) -> list[dict]:
    """Critical points of a -topology log (one table row each) or of the "Density Critical Points" blocks of
    -eli_analysis / -qtaim; positions are printed in bohr in both. atoms: 0-based indices of the nucleus a nuclear CP
    sits on, of the two a bond CP links where the log names them (the -topology table names only the nearest)."""
    cps = []
    # topology::report_topology: "#  (3,-1) bond  seed  x y z  rho  lap(rho)  |grad|  it  near  d(near)"
    row = re.compile(r"^\s*\d+\s+\(3,[+-][13]\)\s+(\w+)\s+\w+" + r"\s+(\S+)" * 9 + r"\s*$")
    for line in log.splitlines():
        m = row.match(line)
        if m:
            x, y, z, rho, lap = map(float, m.group(2, 3, 4, 5, 6))
            near = None if m.group(9) == "-" else int(re.sub(r"\D", "", m.group(9))) - 1  # labelled from 1 here
            cps.append({"kind": _KINDS[m.group(1)], "xyz": [x, y, z], "rho": rho, "laplacian": lap,
                        "atoms": [near] if m.group(1) == "attractor" and float(m.group(10)) < 0.5 else [],
                        "near": near, "d_near": float(m.group(10))})
    if cps:
        return cps
    # eli_analysis: "  CP   8  [bond        ]  converged   H5-C4 bond" then Position / Rho / DelSqRho lines
    block = re.compile(r"^\s*CP\s+\d+\s+\[(\w+)\s*\]\s+\S+\s*(.*)$")
    for line in log.splitlines():
        m = block.match(line)
        if m:
            what = m.group(2).split()
            atoms = [int(a) for a in re.findall(r"[A-Z][a-z]?(\d+)", what[0])] if what else []  # labelled from 0 here
            cps.append({"kind": _KINDS.get(m.group(1), m.group(1)), "xyz": None, "rho": None, "laplacian": None,
                        "atoms": atoms})
        elif cps:
            key, _, value = line.partition(":")
            key = key.strip()
            if key == "Position" and cps[-1]["xyz"] is None:
                cps[-1]["xyz"] = [float(v) for v in value.split()[:3]]
            elif key == "Rho":
                cps[-1]["rho"] = float(value)
            elif key == "DelSqRho":
                cps[-1]["laplacian"] = float(value)
    return cps


def _number(s):
    return math.nan if s == "-" else float(s)


def _tables(lines):
    """Every "basin  label  <columns>" table as (title line above it, column names, rows); a label may hold spaces."""
    for i, line in enumerate(lines):
        head = line.split()
        if head[:2] != ["basin", "label"]:
            continue
        cols = head[2:]
        if "sum_B" in cols:  # the LI/DI table, whose third column name has a space
            cols = ["N(A)", "lambda(A)", "sum_B delta(A,B)/2", "residual"]
        title = next((l for l in reversed(lines[:i]) if l.strip() and not l.startswith("[")), "")
        rows = []
        for l in lines[i + 1:]:
            t = l.split()
            if not t or not t[0].isdigit():
                if rows:
                    break
                continue
            row = {"index": int(t[0]), "label": " ".join(t[1:-len(cols)])}
            row.update((c, _number(v)) for c, v in zip(cols, t[-len(cols):]))
            rows.append(row)
        yield title, cols, rows


_NAMES = {"N(A)": "electrons", "lambda(A)": "li", "sum_B delta(A,B)/2": "di", "<ELI-q>": "eli_q"}


def parse_basins(log: str) -> dict[str, list[dict]]:
    """QTAIM basins (electrons, charge, volume, maximum, x y z in bohr, li, di) and the spin-summed ELI-D basins."""
    out = {"qtaim": [], "eli": []}
    for title, cols, rows in _tables(log.splitlines()):
        rows = [{_NAMES.get(k, k.lower()): v for k, v in r.items()} for r in rows]
        if title.startswith("QTAIM Analysis"):
            out["qtaim"] = rows
        elif "lambda(A)" in cols and out["qtaim"]:  # localisation and delocalisation of the same basins
            extra = {r["label"]: r for r in rows}
            for r in out["qtaim"]:
                e = extra.get(r["label"], {})
                r.update(li=e.get("li", math.nan), di=e.get("di", math.nan))
        elif title.startswith("ELI-D Analysis"):  # the spin-resolved tables are titled "ELI-D alpha-alpha Analysis" etc.
            out["eli"] = rows
    return out


_CUBES = [  # stem suffix -> label, most specific first
    (r"_rho_diff_RI", "Density difference (RI fit)"), (r"_(?:rho_RI|RI_rho)", "Electron density (RI fit)"),
    (r"_signed_rho", "sign(λ2)ρ"), (r"_s_rho", "Spin density"), (r"_rho(?:_WFN)?", "Electron density"),
    (r"_lap", "Laplacian"), (r"_elf", "ELF"), (r"_eli_aa", "ELI-D (alpha-alpha)"), (r"_eli_bb", "ELI-D (beta-beta)"),
    (r"_eli_triplet", "ELI-D (triplet)"), (r"_eli_in_.+", "ELI-D in basins"), (r"_eli", "ELI-D"), (r"_esp", "ESP"),
    (r"_def", "Deformation density"), (r"_hirsh", "Hirshfeld atom density"), (r"_rdg", "Reduced density gradient"),
    (r"_diff", "Density difference"), (r"_spher", "Spherical atom density"), (r"_fukui_plus", "Fukui f+"),
    (r"_fukui_minus", "Fukui f−"), (r"_fukui_zero", "Fukui f0"), (r"_dual_descriptor", "Dual descriptor"),
    (r"_?qtaim_masked", "QTAIM basins"), (r"_MO_(\d+)", "MO {}"), (r"_IBO_(\d+)", "IBO {}"), (r"_NBO_(\d+)", "NBO {}"),
    (r"_NLMO_(\d+)", "NLMO {}"), (r"_HDEF_(\d+)", "Deformation density of atom {}"),
]
_SURFACES = [
    (r"Hirshfeld_surface_norm", "Hirshfeld surface (d_norm)"), (r"Hirshfeld_surface_i", "Hirshfeld surface (d_i)"),
    (r"Hirshfeld_surface_e", "Hirshfeld surface (d_e)"), (r"Hirshfeld_surface_esp", "Hirshfeld surface (ESP)"),
    (r".*_rho_esp_shape", "Shape index on the density surface"), (r".*_rho_esp", "ESP on the density surface"),
    (r".*_nci", "NCI surface"),
]
_TABLES = [
    (r".*_nci", "NCI surface values"), (r".*_values", "NCI points (sign(λ2)ρ, RDG)"),
    (r".*_bond_path_(\d+)_(\d+)", "Bond path {}-{}"), (r".*_bondwise_laplacian_(\d+)_(\d+)", "Laplacian along bond {}-{}"),
    (r"polarizabilities", "Polarizabilities"), (r".*fukui.*", "Fukui values"),
]
_REPORTS = {".eli_log": "ELI-D report", ".qtaim_log": "QTAIM report", ".nbo_log": "NBO report"}


def _label(stem, patterns):
    for pattern, label in patterns:
        m = re.fullmatch(r"(?:.*?)" + pattern if pattern.startswith("_") else pattern, stem)
        if m:
            # HDEF counts atoms from 0; the GUI's labels from 1
            groups = [str(int(g) + 1) for g in m.groups()] if "HDEF" in pattern else m.groups()
            return label.format(*groups)
    return stem


def _classify(p: Path) -> tuple[str, str]:
    ext, name = p.suffix.lower(), p.name
    if ext in (".cube", ".cubeb"):
        return "cube", _label(p.stem, _CUBES)
    if ext == ".obj":
        return "surface", _label(p.stem, _SURFACES)
    if ext == ".tsc":
        return "tsc", "Form factors"
    if ext == ".tscb":
        return "tsc", "Form factors (binary)"
    if name.endswith(".nbo.json"):
        return "nbo", "NBO analysis"
    if name == "Hirshfeld_surface.dat":
        return "fingerprint", "Fingerprint plot"
    if ext == ".dat":
        return "table", _label(p.stem, _TABLES)
    if ext in (".wfn", ".wfx", ".fchk", ".molden"):
        return "wavefunction", f"Wavefunction ({ext[1:]})"
    if ext == ".log" or ext in _REPORTS:
        return "log", _REPORTS.get(ext, "Log")
    return "other", name


def classify_outputs(folders, since: float) -> list[dict]:
    out, seen = [], set()
    for folder in folders:
        for p in sorted(Path(folder).iterdir()):
            if p.is_file() and p.stat().st_mtime >= since and p.resolve() not in seen:
                seen.add(p.resolve())
                kind, label = _classify(p)
                out.append({"kind": kind, "path": p, "label": label})
    return out
