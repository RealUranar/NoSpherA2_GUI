"""NoSpherA2's output files and logs turned into data the GUI shows. Pure functions, no Qt."""
import json
import math
import re
import struct
from pathlib import Path

import numpy as np


LOG_TAIL = 4 << 20  # bytes of a log that are parsed: its tables and its error are at the end


def read_text(path) -> str:
    """UTF-8, or Latin-1 when that fails (an older CIF or a file written on Windows): never an encoding error."""
    b = Path(path).read_bytes()
    try:
        return b.decode("utf-8-sig")  # without the byte-order mark Windows tools put first
    except UnicodeDecodeError:
        return b.decode("latin-1")


def start_in(w, name=""):
    """Where a file dialog of widget w starts: `name` in the main window's folder (none open: the last one used)."""
    while w is not None and not hasattr(w, "project"):
        w = w.parentWidget()
    folder = w is not None and (w.project or w.settings.value("last_dir", ""))
    return str(Path(folder, name)) if folder else name


def read_log(path, limit=LOG_TAIL) -> str:
    """The last `limit` bytes of a log from a line start, newlines as read_text gives them: a 200 MB log of a long
    run does not freeze the window."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(size - limit, 0))
        b = f.read()
    if size > limit:
        b = b[b.find(b"\n") + 1:]
    return re.sub(r"\r\n?", "\n", b.decode("utf-8", errors="replace"))


def tsc_summary(path, count=True) -> dict:
    """count=False reads a .tsc only up to DATA: (its reflections are then None, or 0 when none follow), for a quick look at the header."""
    path = Path(path)
    if path.suffix.lower() == ".tscb":
        # tsc_block.h: int32 header size, header, int32 scatterer payload size, payload, int32 reflection count, rows
        def read(f, n):
            b = f.read(n) if n >= 0 else b""
            if len(b) < n or n < 0:
                raise ValueError(f"{path.name} is not a complete .tscb file.")
            return b
        with open(path, "rb") as f:
            header = read(f, struct.unpack("<i", read(f, 4))[0]).decode(errors="replace")
            n = struct.unpack("<i", read(f, 4))[0]
            if header.startswith("SCATTERER_IDS"):  # n ids of 16 bytes, shown as tsc_block's to_hex_string
                raw = read(f, 16 * n)
                scatterers = ["%016x%016x" % struct.unpack_from("<QQ", raw, 16 * i) for i in range(n)]
            else:
                scatterers = read(f, n).decode(errors="replace").split()
            reflections = struct.unpack("<i", read(f, 4))[0]
            if path.stat().st_size - f.tell() != reflections * (12 + 16 * len(scatterers)):  # h k l, then a complex number per scatterer
                raise ValueError(f"{path.name} is not a complete .tscb file.")
        title = next((l[6:].strip() for l in header.splitlines() if l.startswith("TITLE:")), "")
        return {"scatterers": scatterers, "reflections": reflections, "title": title}
    info, reflections, last = {}, None, ""
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("DATA:"):
                if count:
                    reflections = 0
                    for l in filter(str.strip, f):
                        reflections, last = reflections + 1, l
                else:
                    reflections = None if any(l.strip() for l in f) else 0
                break
            key, _, value = line.partition(":")
            info[key.strip()] = value.strip()
    scatterers = (info.get("SCATTERERS") or info.get("SCATTERER_IDS", "")).split()
    # shortcut: a file cut exactly at a line end is not noticed, a .tsc does not say how many lines it has
    if last and (len(last.split()) != 3 + len(scatterers) or not re.fullmatch(r"[^,]+,[^,]+", last.split()[-1])):
        raise ValueError(f"{path.name} is not complete: its last line is cut short.")
    return {"scatterers": scatterers, "reflections": reflections,
            "title": info.get("TITLE", "")}


def _json(path):
    try:
        return json.loads(read_text(path))
    except ValueError:
        raise ValueError(f"{Path(path).name} is not a JSON file (it may have been cut short).") from None


def read_nbo(path) -> dict:
    d = _json(path)
    if not isinstance(d, dict):
        raise ValueError(f"{Path(path).name} is not an NBO result (no JSON object).")
    return {"npa": d.get("npa", []), "nbos": d.get("nbos", []), "e2": d.get("e2", []), "nrt": d.get("nrt", {}),
            "density_transfer": d.get("density_transfer")}


def read_face_values(path) -> dict[str, np.ndarray]:
    lines = read_text(path).splitlines()
    names = lines[0].lstrip("#").split() if lines and lines[0].startswith("#") else []
    rows = [l for l in lines[1:] if l.strip() and not l.lstrip().startswith("#")]
    try:
        data = np.loadtxt(rows, ndmin=2) if rows else np.zeros((0, 0))
    except ValueError:
        data = np.zeros((0, 0))
    if not names or not data.size or data.shape[1] != len(names):
        raise ValueError(f"{Path(path).name} is not a complete table (a '#' line of column names, then one number per column).")
    return {n: data[:, i] for i, n in enumerate(names)}


def esp_surface_values(obj):
    """Per-face ESP (Eh/e) of the surface -esp_isosurface writes, read back from the colours NoSpherA2 gave its
    faces: red (-limit), white (0), blue (+limit), the limit as the cube log beside it says (in steps of limit/255).
    None when no log beside it tells of this file."""
    obj = Path(obj)
    try:
        log = read_log(obj.with_name("NoSpherA2_cube.log"))
    except OSError:
        return None
    lim = re.search(r"coloured red \((-?[\d.eE+-]+)\) white \(0\) blue", log)
    if not lim or f'"{obj.name}"' not in log:
        return None
    lim, v, now = abs(float(lim[1])), [], math.nan
    with open(obj, "rb") as f:
        for line in f:
            if line.startswith(b"usemtl"):
                g = re.search(rb"(\d+)_(\d+)_(\d+)\s*$", line)  # FaceMaterial_r_g_b
                now = lim * (int(g[3]) - int(g[1])) / 255 if g else math.nan
            elif line.startswith(b"f "):
                v.append(now)
    return np.array(v) if v else None


def read_fingerprint(path) -> tuple[np.ndarray, np.ndarray]:
    v = read_face_values(path)
    if "d_i" not in v or "d_e" not in v:
        raise ValueError(f"{Path(path).name} has no d_i and d_e columns.")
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
            if width <= 0:
                return None
            return title.group(1).strip(), min(1.0, (len(bar.group(1)) - 1) / width)
    return None


def error_summary(log: str) -> str | None:
    # err_checkf writes "Error in <function>", "\t\tat: <file> line: <n>", then the message on the following lines
    lines = log.splitlines()
    starts = [i for i, l in enumerate(lines) if l.startswith("Error in ")]
    if not starts:
        if len(end := log.rsplit("stopped with an unhandled error: ", 1)) > 1:  # the reason, then two lines of general advice
            return " ".join(l.strip() for l in end[1].splitlines() if l.strip()).replace(" This usually means ", ". This usually means ", 1)
        # "ERROR: <sentence>" and its continuation lines end the output
        last = max((i for i, l in enumerate(lines) if l.startswith("ERROR:")), default=None)
        return None if last is None else " ".join(l.strip() for l in lines[last:] if l.strip()).removeprefix("ERROR:").strip()
    i = starts[-1]
    if " at: " in lines[i]:  # the one-line console form
        return re.sub(r".* line: \d+ ", "", lines[i], count=1).strip()
    message = [l.strip() for l in lines[i + 2:] if l.strip()]
    return " ".join(message) or None


_KINDS = {"attractor": "nuclear", "bond": "bond", "ring": "ring", "cage": "cage"}
# energy densities at a critical point, as the results JSON names them (hartree/bohr^3; E = V/2 at bond points, Espinosa)
CP_ENERGY = ("G", "V", "H", "V_over_G", "H_over_rho", "E_espinosa_hartree", "E_espinosa_kJ_mol")


def parse_critical_points(log: str) -> list[dict]:
    """Critical points of a -topology log (one table row each) or of the "Density Critical Points" blocks of
    -eli_analysis / -qtaim; positions are printed in bohr in both. atoms: 0-based indices of the nucleus a nuclear CP
    sits on, of the two a bond CP links where the log names them (the -topology table names only the nearest)."""
    cps = []
    # topology::report_topology: "#  (3,-1) bond  seed  x y z  rho  lap(rho)  |grad|  it  near  d(near)"
    row = re.compile(r"^\s*\d+\s+\(3,[+-][13]\)\s+(\w+)\s+\w+" + r"\s+(\S+)" * 9 + r"\s*$")
    # its second table: "#  (3,-1) bond  G  V  H  |V|/G  H/rho  [E / Eh  E / kJ/mol]", the last two at bond points only
    energy, numbered = re.compile(r"^\s*(\d+)\s+\(3,[+-][13]\)\s+\w+((?:\s+[-+.\deE]+){5,7})\s*$"), {}
    for line in log.splitlines():
        m = "(3," in line and row.match(line)
        if not m:
            if "(3," in line and (e := energy.match(line)) and numbered.get(int(e.group(1))):
                try:
                    numbered[int(e.group(1))]["more"] = dict(zip(CP_ENERGY, map(float, e.group(2).split())))
                except ValueError:  # a number cut short
                    pass
            continue
        try:
            x, y, z, rho, lap, d = map(float, m.group(2, 3, 4, 5, 6, 10))
            near = None if m.group(9) == "-" else int(re.sub(r"\D", "", m.group(9))) - 1  # labelled from 1 here
        except ValueError:  # a row cut short (cancelled run)
            continue
        cps.append({"kind": _KINDS[m.group(1)], "xyz": [x, y, z], "rho": rho, "laplacian": lap,
                        "atoms": [near] if m.group(1) == "attractor" and d < 0.5 else [], "near": near, "d_near": d})
        numbered[int(line.split()[0])] = cps[-1]
    if cps:
        return cps
    # eli_analysis: "  CP   8  [bond        ]  converged   H5-C4 bond" then Position / Rho / DelSqRho lines
    block = re.compile(r"^\s*CP\s+\d+\s+\[(\w+)\s*\]\s+\S+\s*(.*)$")
    for line in log.splitlines():
        m = "CP" in line and block.match(line)
        if m:
            what = m.group(2).split()
            atoms = [int(a) for a in re.findall(r"[A-Z][a-z]?(\d+)", what[0])] if what else []  # labelled from 0 here
            cps.append({"kind": _KINDS.get(m.group(1), m.group(1)), "xyz": None, "rho": None, "laplacian": None,
                        "atoms": atoms})
        elif cps:
            key, _, value = line.partition(":")
            key = key.strip()
            try:  # a value cut short (cancelled run) stays None
                if key == "Position" and cps[-1]["xyz"] is None and len(value.split()) >= 3:
                    cps[-1]["xyz"] = [float(v) for v in value.split()[:3]]
                elif key == "Rho":
                    cps[-1]["rho"] = float(value)
                elif key == "DelSqRho":
                    cps[-1]["laplacian"] = float(value)
            except ValueError:
                pass
    return cps


FORMATS = {"nosphera2.topology": 1, "nosphera2.basins": 1, "nosphera2.pda": 1}  # format name -> the major version this GUI reads


def _read_json(path, formats) -> dict:
    """A results JSON of one of `formats`, its version checked; ValueError with a plain message otherwise."""
    name = Path(path).name
    d = _plain_topology(_json(path))
    if not isinstance(d, dict) or d.get("format") not in formats:
        raise ValueError(f"{name} is not a NoSpherA2 {' or '.join(f.split('.')[1] for f in formats)} result.")
    major = str(d.get("version", "")).split(".")[0]
    if not major.isdigit():
        raise ValueError(f"{name} has no format version.")
    if int(major) > FORMATS[d["format"]]:
        raise ValueError(f"{name} was written by a newer NoSpherA2 (format version {d['version']}); this program reads "
                         f"version {FORMATS[d['format']]}. Update the program, or use the log.")
    return d


def _plain_topology(d):
    """The <stem>.topology.json of a NoSpherA2 that writes no format line (type, position, atoms by label, with the
    energy densities G, V, H) in the names of format version 1; anything else comes back as it is."""
    if not isinstance(d, dict) or "format" in d or not isinstance(d.get("critical_points"), list):
        return d
    try:
        labels = [a["label"] for a in d.get("atoms") or []]
        index = {l: i for i, l in enumerate(labels)}
        atoms = [{"index": i, "element": re.sub(r"\d+$", "", a["label"]), "label": a["label"], "xyz": a["position"]}
                 for i, a in enumerate(d.get("atoms") or [])]
        cps = []
        for c in d["critical_points"]:
            if c.get("type") == "degenerate":  # no kind the views know: left out; the count above the table shows the gap
                continue
            c = dict(c)
            c.update(kind=c.pop("type"), xyz=c.pop("position"), hessian_eigenvalues=c.pop("eigenvalues", []),
                     nearest_atom=index.get(c.get("nearest_atom")), non_nuclear=bool(c.pop("nna", False)))
            if "atoms" in c:  # a bond point's two nearest nuclei, by label
                c["nearest_atoms"] = [index[a] for a in c.pop("atoms")]
            if p := c.pop("path", None):  # traced; an end at a non-nuclear attractor has no atom
                c["bond_path"] = {**p, "atoms": [index[a] for a in p["atoms"] if a is not None]}
            cps.append(c)
    except (KeyError, TypeError, AttributeError):
        return d
    return {**d, "format": "nosphera2.topology", "version": 1, "atoms": atoms, "critical_points": cps}


def _cp_row(c, topology):
    kind = _KINDS[c["kind"]]
    xyz, near, d = [float(v) for v in c["xyz"]], c.get("nearest_atom"), c.get("nearest_atom_distance")
    row = {"kind": kind, "xyz": xyz, "rho": float(c["rho"]), "laplacian": float(c["laplacian"]), "atoms": [],
           "near": near, "d_near": d, "hessian": [float(v) for v in c.get("hessian_eigenvalues") or []]}
    if kind == "nuclear":
        # the basin run's points carry no non_nuclear flag: an attractor off every nucleus (0.5 bohr, as the log) is one
        nna = c["non_nuclear"] if topology and "non_nuclear" in c else d is None or d >= 0.5
        row["atoms"], row["non_nuclear"] = ([] if nna else [near]), bool(nna)
    if "ellipticity" in c:
        row["ellipticity"] = float(c["ellipticity"])
    if c.get("bond_path"):  # traced: the two atoms the path really links
        row["atoms"] = [int(a) for a in c["bond_path"]["atoms"]]
        row["bond_path"] = {"atoms": row["atoms"], "length": float(c["bond_path"]["length"])}
        if "geometric_length" in c["bond_path"]:  # the straight distance between the two atoms
            row["bond_path"]["geometric_length"] = float(c["bond_path"]["geometric_length"])
        if c["bond_path"].get("points"):  # the curve itself, from atom to atom through the bond point
            row["bond_path"]["points"] = [[float(v) for v in p] for p in c["bond_path"]["points"]]
        if any(gaps := c["bond_path"].get("gaps") or ()):  # an atom without its core: the path ends beside the nucleus
            row["bond_path"]["gaps"] = [float(g) for g in gaps]
    if c.get("nearest_atoms"):  # -topology: the two nearest atoms, not necessarily the ones the path links
        row["nearest_atoms"] = [int(a) for a in c["nearest_atoms"]]
    # whatever else the file has for the point (G, V, K, L, |grad|, ELF, ...): the 3D view's card shows it
    row["more"] = {k: v for k, v in c.items() if k not in _CP_READ and isinstance(v, (int, float, str, bool))}
    return row


_CP_READ = {"index", "signature", "kind", "xyz", "rho", "laplacian", "hessian_eigenvalues", "nearest_atom",
            "nearest_atom_distance", "non_nuclear", "ellipticity", "bond_path", "nearest_atoms"}


def read_topology_json(path) -> list[dict]:
    """Critical points of a <stem>.topology.json (or of a <stem>.basins.json) as parse_critical_points gives them, plus
    near, d_near (bohr), hessian (eigenvalues), ellipticity (bond and ring points), non_nuclear (attractors);
    bond_path {"atoms", "length", "geometric_length", "gaps", "points" (bohr)} only where the path was traced, nearest_atoms for a
    -topology bond point;
    more: the point's other plain fields as the file has them (G, V, K, L, gradient_norm, ...)."""
    d = _read_json(path, ("nosphera2.topology", "nosphera2.basins"))
    try:
        return [_cp_row(c, d["format"] == "nosphera2.topology") for c in d.get("critical_points") or []]
    except (KeyError, TypeError, ValueError, IndexError):
        raise ValueError(f"{Path(path).name} has a critical point without kind, position, density or Laplacian.") from None


def read_pda(path) -> dict:
    """A <stem>.pda.json (-pda): {"determinants", "samples", "lost", "found" (arrangements, listed or not), "d_sim" bohr,
    "arrangements": [{"weight", "error",
    "height" (-ln|Psi|^2 above the highest maximum), "text", "electrons": [{"spin", "xyz" bohr, "kind", "atom"}],
    "coupled": [(i, j)]}] by weight, "bonds": [{"bond", "atoms", "first", "second", "weight"}]}."""
    d = _read_json(path, ("nosphera2.pda",))
    try:
        return {**{k: int(d[k]) for k in ("determinants", "samples", "lost", "found")}, "d_sim": float(d["d_sim_bohr"]),
                "arrangements": [{"weight": float(a["weight"]), "error": float(a["error"]), "height": float(a["minus_ln_p"]), "text": a["text"],
                                  "electrons": [{"spin": int(e["spin"]), "xyz": [float(x) for x in e["bohr"]], "kind": e["kind"], "atom": int(e["atom"])}
                                                for e in a["electrons"]],
                                  "coupled": [(int(i), int(j)) for i, j in a["coupled"]]} for a in d["arrangements"]],
                "bonds": [{"bond": b["bond"], "atoms": [int(i) for i in b["atoms"]], "first": int(s["first"]), "second": int(s["second"]),
                           "weight": float(s["weight"])} for b in d["bonds"] for s in b["split"]]}
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{Path(path).name} lacks part of an electron arrangement (it may have been cut short).") from None


def json_labels(path) -> dict[int, str]:
    """0-based atom -> "C2" from a results JSON's atom list (whose own labels count from 0 or 1)."""
    return {int(a["index"]): f"{a['element']}{int(a['index']) + 1}" for a in _read_json(path, FORMATS).get("atoms") or []}


def _basin_rows(rows, eli):
    out = []
    for b in rows:
        x, y, z = (float(v) for v in b["attractor"])
        r = {"index": int(b["index"]) + 1, "label": b["label"], "electrons": float(b["electrons"])}  # numbered from 1, as the log
        if eli:
            r.update(volume=float(b["volume"]), maximum=float(b["eli_d"]), x=x, y=y, z=z, type=b.get("type", ""),
                     atoms=[int(a) for a in b.get("atoms") or []])
            if "n_alpha" in b:
                r.update(n_alpha=float(b["n_alpha"]), n_beta=float(b["n_beta"]), spin=float(b["n_alpha"]) - float(b["n_beta"]))
        else:
            charge = b.get("charge")
            r.update(charge=math.nan if charge is None else float(charge), volume=float(b["volume"]), maximum=float(b["rho"]),
                     x=x, y=y, z=z, li=float(b.get("localisation_index", math.nan)), di=math.nan, atom=b.get("atom"),
                     non_nuclear=bool(b.get("non_nuclear")))
        out.append(r)
    return out


def read_basins_json(path) -> dict:
    """A <stem>.basins.json as parse_basins gives the log: "qtaim" and "eli" rows, plus per QTAIM basin atom (0-based,
    None for a non-nuclear attractor) and non_nuclear, per ELI-D basin type and atoms (0-based) and, when the run
    printed them, contributions [{"from": label, <column title>: electrons}]. Besides: "delocalisation" {"threshold",
    "pairs": [{a, b (labels), atoms (0-based or None), di}]} and "eli_spin" {"alpha-alpha"|...: rows with n_alpha,
    n_beta, spin}. di (sum_B delta(A,B)/2) is not in the file: it stays nan (basins_for takes it from the log)."""
    d = _read_json(path, ("nosphera2.basins",))
    try:
        q, e = d.get("qtaim") or {}, d.get("eli") or {}
        out = {"qtaim": _basin_rows(q.get("basins") or [], False), "eli": _basin_rows(e.get("basins") or [], True)}
        dl = q.get("delocalisation")
        if dl:
            out["delocalisation"] = {"threshold": float(dl["threshold"]), "pairs": [
                {"a": out["qtaim"][i]["label"], "b": out["qtaim"][j]["label"],
                 "atoms": [out["qtaim"][i]["atom"], out["qtaim"][j]["atom"]], "di": float(p["di"])}
                for p in dl["pairs"] for i, j in [p["basins"]]]}
        for col in (e.get("contributions") or {}).get("columns", []):  # one row per contributor, one column per method
            for r, row in zip(out["eli"], col["basins"]):
                by = r.setdefault("_by", {})
                for c in row:
                    by.setdefault(c["from"], {"from": c["from"]})[col["title"]] = float(c["electrons"])
        for r in out["eli"]:
            if "_by" in r:
                r["contributions"] = list(r.pop("_by").values())
        if d.get("eli_spin"):
            out["eli_spin"] = {k: _basin_rows(v["basins"], True) for k, v in d["eli_spin"].items()}
    except (KeyError, TypeError, ValueError, IndexError):
        raise ValueError(f"{Path(path).name} has a basin table with missing or unreadable entries.") from None
    return out


JSON_SLACK = 60  # s; the log is finished after the JSON it names (timings, summary)


def _json_for(outputs, kind, since):
    """The results JSON of `kind` a job wrote: one among its outputs, else one its log names ("wrote x.basins.json") or
    one beside a log or wavefunction of the same stem; written at or after `since` when that is given."""
    suffix = (".topology.json", ".basins.json") if kind == "critical_points" else (".basins.json",)  # a basin run's
    found = [Path(o["path"]) for o in outputs if o["kind"] in (kind, "basins")]                    # points are in its file
    for o in outputs:
        p = Path(o["path"])
        if o["kind"] == "log" and p.is_file():
            found += [p.parent / m for m in re.findall(r"^[Ww]rote (\S+\.json)\s*$", read_log(p), re.M)]
        if o["kind"] in ("log", "wavefunction"):
            found += [p.with_name(p.stem + s) for s in suffix]
    if since is None:  # no start time: a JSON clearly older than the job's log is from an earlier run
        logs = [Path(o["path"]) for o in outputs if o["kind"] == "log" and Path(o["path"]).is_file()]
        since = max(p.stat().st_mtime for p in logs) - JSON_SLACK if logs else None
    return next((p for p in found if p.name.endswith(suffix) and p.is_file()
                 and (since is None or p.stat().st_mtime >= since)), None)


def _outputs(src, since):
    if isinstance(src, (list, tuple)):
        return list(src)
    p = Path(src)
    return classify_outputs([p], since or 0) if p.is_dir() else [classify(p) or {"kind": "log", "path": p}]


def critical_points_for(src, since=None) -> tuple[list[dict], Path | None]:
    """(critical points, the file they came from) for a job's classified outputs, a log or a folder: from the results
    JSON when the job wrote one (newer than `since`, the job's start, when given), else from the log."""
    outputs = _outputs(src, since)
    p = _json_for(outputs, "critical_points", since)
    if p:
        try:
            return read_topology_json(p), p
        except ValueError:  # a newer or broken file: the log still has the table
            pass
    for o in outputs:
        if o["kind"] == "log" and Path(o["path"]).is_file():
            cps = parse_critical_points(read_log(o["path"]))
            if cps:
                return cps, Path(o["path"])
    return [], None


def basins_for(src, since=None) -> tuple[dict, Path | None]:
    """(basin tables, the file they came from) as critical_points_for. From the JSON, the delocalisation index of each
    QTAIM atom (not in the file) is taken from the job's log when it has one."""
    outputs = _outputs(src, since)
    logs = [(parse_basins(read_log(o["path"])), Path(o["path"])) for o in outputs
            if o["kind"] == "log" and Path(o["path"]).is_file()]
    logs = [(b, p) for b, p in logs if b["qtaim"] or b["eli"]]
    p = _json_for(outputs, "basins", since)
    try:
        b = read_basins_json(p) if p else None
    except ValueError:  # a newer or broken file: the log still has the tables
        b = None
    if b:
        di = {r["label"]: r["di"] for log, _ in logs for r in log["qtaim"]}
        for r in b["qtaim"]:
            r["di"] = di.get(r["label"], math.nan)
        return b, p
    return logs[0] if logs else ({"qtaim": [], "eli": []}, None)


def _number(s):
    return math.nan if s == "-" else float(s)


def _tables(lines):
    """Every "basin  label  <columns>" table as (title line above it, column names, rows); a label may hold spaces."""
    for i, line in enumerate(lines):
        head = "label" in line and line.split()
        if not head or head[:2] != ["basin", "label"]:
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
            try:
                row.update((c, _number(v)) for c, v in zip(cols, t[-len(cols):]))
            except ValueError:  # a row cut short (cancelled run)
                continue
            if len(t) > len(cols) + 1:
                rows.append(row)
        yield title, cols, rows


_NAMES = {"N(A)": "electrons", "lambda(A)": "li", "sum_B delta(A,B)/2": "di", "<ELI-q>": "eli_q"}


def parse_basins(log: str) -> dict[str, list[dict]]:
    """QTAIM basins (electrons, charge, volume, maximum, x y z in bohr, li, di) and the spin-summed ELI-D basins; where the
    report has them also "delocalisation", "eli_spin" and the ELI-D rows' "contributions", as read_basins_json gives them."""
    out = {"qtaim": [], "eli": []}
    lines = log.splitlines()
    for title, cols, rows in _tables(lines):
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
        elif (m := re.match(r"ELI-D (alpha-alpha|beta-beta|triplet) Analysis", title)) and rows:
            out.setdefault("eli_spin", {})[m[1]] = rows
    _log_pairs(lines, out)
    _log_contributions(lines, out)
    return out


def _log_pairs(lines, out):
    """The "basin pair  delta(A,B)" table: two labels of 18 characters each (one may hold spaces) and the index."""
    i = next((i for i, l in enumerate(lines) if l.split()[:2] == ["basin", "pair"]), None)
    known, pairs, atom = {r["label"] for r in out["qtaim"]}, [], lambda l: int(m[1]) if (m := re.fullmatch(r"[A-Z][a-z]?(\d+)", l)) else None
    for l in lines[i + 1:] if i is not None else ():
        if not (m := re.fullmatch(r"  (.{18})(.{18})\s*(\d+\.\d+)", l.rstrip())):
            if (m := re.search(r"(?:below|above) (\d+\.\d+)", l)) and pairs:
                out["delocalisation"] = {"threshold": float(m[1]), "pairs": pairs}
            break
        a, b = m[1].strip(), m[2].strip()
        if {a, b} <= known:
            pairs.append({"a": a, "b": b, "atoms": [atom(a), atom(b)], "di": float(m[3])})


def _log_contributions(lines, out):
    """The "ELI-D basin contributions" table: a block per basin, its columns (QTAIM atoms, orbitals of each kind) side by
    side between bars, each cell a contributor and its electrons."""
    i = next((i for i, l in enumerate(lines) if l.startswith("ELI-D basin contributions (")), None)
    if i is None or not out["eli"]:
        return
    if m := re.search(r">= ([\d.]+)", lines[i]):
        out["contribution_threshold"] = float(m[1])
    rows, titles, by = {r["index"]: r for r in out["eli"]}, None, None
    for l in lines[i + 1:]:
        cells = [c.strip() for c in l.split("|")]
        if titles is None:
            titles = cells[1:] if len(cells) > 1 else None
        elif len(cells) == len(titles) + 1:
            if m := re.match(r"(\d+) ", cells[0]):
                by = {}
                rows.get(int(m[1]), {})["_by"] = by
            for t, c in zip(titles, cells[1:]):
                if by is not None and (m := re.fullmatch(r"(.+?)\s+(-?\d+\.\d+)", c)):
                    by.setdefault(m[1], {"from": m[1]})[t] = float(m[2])
        elif not l.strip().startswith("---"):
            break
    for r in out["eli"]:
        if by := r.pop("_by", None):  # the atoms, then the orbitals; what the columns leave unlisted comes last
            r["contributions"] = sorted(({"from": n, **{t: c[t] for t in titles if t in c}} for n, c in by.items()),
                                        key=lambda c: (c["from"] == "(rest)", titles[0] not in c))


_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def _floats(tokens):
    return [float(t) for t in tokens]


def _label_atom(label):
    """("O", 1) from "O1"."""
    m = re.fullmatch(r"([A-Z][a-z]?)(\d+)", label)
    if not m:
        raise ValueError(f"'{label}' is not an atom label.")
    return m[1], int(m[2])


def _section(lines, start):
    """Lines after the first one that starts with `start` (stripped), up to the next blank line."""
    i = next((i for i, l in enumerate(lines) if l.strip().startswith(start)), None)
    if i is None:
        return []
    out = []
    for l in lines[i + 1:]:
        if not l.strip():
            break
        out.append(l)
    return out


def parse_npa(log: str) -> list[dict]:
    """Natural charges of an -npa run, rows as in read_nbo's "npa"; empty when the log has none.
    Only in the log: keyed on "Natural population analysis (total density):" and, for open shells,
    "Natural charges and spin populations:" (nbo/nao.cpp print_one)."""
    lines = log.splitlines()
    starts = [i for i, l in enumerate(lines) if l.startswith("Natural population analysis (total density)")]
    if not starts:
        return []
    rows = []
    for l in _section(lines[starts[-1]:], "Natural population analysis")[1:]:
        t = l.split()
        if t[0] == "total":
            break
        try:
            element, atom = _label_atom(t[0])
            rows.append({"atom": atom, "element": element, **dict(zip(("charge", "core", "valence", "rydberg", "total"),
                                                                      _floats(t[1:6])))})
        except (ValueError, IndexError):  # a row cut short (cancelled run)
            break
    spin = {t[0]: float(t[2]) for t in (l.split() for l in _section(lines, "Natural charges and spin populations")[1:])
            if len(t) == 3}
    for r in rows:
        if f"{r['element']}{r['atom']}" in spin:
            r["spin_density"] = spin[f"{r['element']}{r['atom']}"]
    return rows


IBO_KINDS = {"Core": "core", "Lone pairs": "lone pair", "Bond-like": "bond", "Delocalised": "delocalised"}


def parse_ibo(log: str) -> dict:
    """The IAO charges and IBO list of an -ibo / -ibo_cube run (nbo/ibo.cpp print_ibo); empty lists when the log has none.
    {"charges": [{atom (1-based), element, label, charge}], "orbitals": [{ibo, kind, energy Eh, atoms: [{label, atom,
    share (IAO population), mulliken}], "_atoms" 0-based}], "drawn": [IBO numbers that got a cube in this run]}."""
    lines = log.splitlines()
    d = {"charges": [], "orbitals": [], "drawn": [int(m[1]) for m in re.finditer(r"^Calculating IBO (\d+)", log, re.M)]}
    for t in (l.split() for l in _section(lines, "IAO partial charges")):
        if len(t) < 2 or t[0] == "Total":  # the end, or a row cut short (cancelled run)
            break
        element, atom = _label_atom(t[0])
        d["charges"].append({"atom": atom, "element": element, "label": t[0], "charge": float(t[1])})
    start = next((i for i, l in enumerate(lines) if l.startswith("IBO, orbital energy")), None)
    kind = None
    for l in lines[start + 1:] if start is not None else ():
        s = l.strip()
        if not s:
            continue
        if head := next((k for h, k in IBO_KINDS.items() if s.startswith(h)), None):
            kind = head
            continue
        m = re.fullmatch(r"(\d+)\s+(\S+)((?:\s+[A-Z][a-z]?\d+\s+\S+\s+\[\S+\])+)", s)
        if not m:
            break  # the list ends ("Calculating IBO ...", the end of the run)
        atoms = [{"label": a, "atom": _label_atom(a)[1], "share": float(q), "mulliken": float(mu)}
                 for a, q, mu in re.findall(r"([A-Z][a-z]?\d+)\s+(\S+)\s+\[(\S+)\]", m[3])]
        d["orbitals"].append({"ibo": int(m[1]), "kind": kind, "energy": float(m[2]), "atoms": atoms,
                              "_atoms": [a["atom"] - 1 for a in atoms]})
    return d


def _atom0(label, base=1):
    """The atom (from 0) of a label that counts from `base`: "C2" of the QTAIM report is atom 2, of a PIO log atom 1."""
    return _label_atom(label)[1] - base


def _from_one(label):
    """"C0-C5" of the QTAIM report, which counts from 0, as the 3D view numbers the atoms: "C1-C6"."""
    return re.sub(r"\d+", lambda m: str(int(m[0]) + 1), label)


def parse_rings(log: str) -> dict:
    """The ring table of a QTAIM analysis (analysis/rings.cpp report_rings): {"basis": that of ICOBI ("" without), "rings":
    [{n, pdi, flu, homa, icobi (nan where the report has "-"), ring "C1-C2-...", atoms 0-based}]}."""
    lines = log.splitlines()
    at = max((i for i, l in enumerate(lines) if l.split() == ["n", "PDI", "FLU", "HOMA", "ICOBI(n)", "ring"]), default=None)
    d = {"basis": "", "rings": []}
    if at is None:
        return d
    for l in lines[max(at - 12, 0):at]:
        if m := re.match(r"ICOBI\(n\) in the basis of (\w+)", l):
            d["basis"] = m[1]
    for l in lines[at + 1:]:
        if not (m := re.fullmatch(r"\s*(\d+)((?:\s+(?:-?\d+\.\d+|-)){4})\s+((?:[A-Z][a-z]?\d+-?){3,})", l)) or m[3].count("-") != int(m[1]) - 1 or m[3].endswith("-"):
            break  # the end, or a row cut short (cancelled run)
        pdi, flu, homa, icobi = map(_number, m[2].split())
        d["rings"].append({"n": int(m[1]), "pdi": pdi, "flu": flu, "homa": homa, "icobi": icobi, "ring": _from_one(m[3]),
                           "atoms": [_atom0(a, 0) for a in m[3].split("-")]})
    return d


def parse_fields(log: str) -> dict:
    """Potential, field and field gradient (analysis/electrostatics.cpp report_electrostatics), atomic units: {"nuclei": [{label, V, E,
    Vzz, eta, cq (MHz), isotope, splitting (57Fe, mm/s), atoms}], "bonds": [{label, V, E, atoms}]}, labels from 1, atoms from 0. An
    atom with a core potential has no Vzz, eta and cq."""
    lines, d = log.splitlines(), {"nuclei": [], "bonds": []}
    at = max((i for i, l in enumerate(lines) if l.startswith("Electrostatic potential V, field |E|")), default=None)
    part = None
    for l in lines[at + 1:] if at is not None else ():
        t = l.split()
        if t[:1] == ["nucleus"]:
            part = "nuclei"
        elif l.strip() == "bond critical point":
            part = "bonds"
        elif part is None or t[:1] == ["V"]:
            continue
        elif m := re.match(r"  ((?:[A-Z][a-z]?\d+-?){1,2})\s*(-?\d+\.\d+)\s+(\d+\.\d+)(.*)$", l):
            row = {"label": _from_one(m[1]), "V": float(m[2]), "E": float(m[3]), "atoms": [_atom0(a, 0) for a in m[1].split("-")]}
            t = m[4].split()
            if part == "nuclei":
                if len(t) < 2:  # cut short
                    break
                row.update(Vzz=_number(t[0]), eta=_number(t[1]))
                if f := re.search(r"(\w+) splitting (\S+) mm/s", m[4]):
                    row.update(isotope=f[1], splitting=float(f[2]))
                elif len(t) == 4:
                    row.update(cq=float(t[2]), isotope=t[3])
            d[part].append(row)
        else:
            break
    return d


def parse_force_constants(log: str) -> dict:
    """The relaxed force constants a frequency run ends with (analysis/force_constants.cpp): {"bonds": [{bond, atoms 0-based,
    d (A), k (mdyn/A), contact: a hydrogen bond}], "warning": why they mean little here, or ""}."""
    lines, d = log.splitlines(), {"bonds": [], "warning": ""}
    at = max((i for i, l in enumerate(lines) if l.startswith("Relaxed force constants of the bonds")), default=None)
    for l in lines[at + 1:] if at is not None else ():
        if "WARNING:" in l:
            d["warning"] = l.split("WARNING:", 1)[1].strip()
        elif m := re.fullmatch(r"  ([A-Z][a-z]?\d+)(-|\.\.\.)([A-Z][a-z]?\d+)\s*(\d+\.\d+)\s+(-?\d+\.\d+)\s*", l):
            d["bonds"].append({"bond": f"{m[1]}{'···' if m[2] == '...' else '-'}{m[3]}", "atoms": [_atom0(m[1]), _atom0(m[3])],
                               "contact": m[2] == "...", "d": float(m[4]), "k": float(m[5])})
        elif d["bonds"]:
            break
    return d


def _fragments(lines):
    """{"A": [labels], "B": [labels]} of the "Fragment A: C1 H2 ..." lines of a PIO or IGMH log."""
    return {m[1]: re.findall(r"[A-Z][a-z]?\d+", m[2].split("NPA")[0]) for l in lines if (m := re.match(r"\s+Fragment ([AB]):(.*)", l))}


def _written(text):
    """Names of the cube files a log says it wrote ("  wrote m_PIO_1_A.cube"): those of this run, not an earlier one's."""
    return re.findall(r"^  wrote (\S.*\.cubeb?)\s*$", text, re.M)


def parse_pio(text: str) -> dict:
    """A .pio_log (nbo/pio.cpp): {"fragments": {A, B: labels}, "charge": {A, B}, "total", "pairs": [{spin ("" closed shell), nr,
    index, percent, na, nb, a, b: compositions, _atoms 0-based}], "cubes": their names}."""
    lines = text.splitlines()
    d = {"fragments": _fragments(lines), "pairs": [], "cubes": _written(text), "charge": {m[1]: float(m[2]) for m in re.finditer(r"Fragment ([AB]):.*NPA charge (-?\d+\.\d+)", text)}}
    total = re.search(r"Bond index between the fragments: (\S+)", text)
    if not total or len(d["fragments"]) != 2:
        raise ValueError("No principal interacting orbitals in this file.")
    d["total"], spin = float(total[1]), ""
    for l in lines:
        if l.strip() in ("alpha", "beta"):
            spin = l.strip()
        elif m := re.fullmatch(r"\s*(\d+)\s+(\d\.\d+)\s+(\d+\.\d+)\s+(-?\d\.\d+)\s+(-?\d\.\d+)\s+([^|]*)\|(.*)", l):  # a side is empty when no share reaches 5 %
            d["pairs"].append({"spin": spin, "nr": int(m[1]), "index": float(m[2]), "percent": float(m[3]), "na": float(m[4]), "nb": float(m[5]),
                               "a": m[6].strip(), "b": m[7].strip(),
                               "_atoms": sorted({_atom0(a) for a in re.findall(r"([A-Z][a-z]?\d+) [a-z]", f"{m[6]} {m[7]}")})})
    return d


def parse_igmh(text: str) -> dict:
    """An .igmh_log (analysis/igmh.cpp): {"fragments", "inter": integral of delta g between them (a.u.), "total": over the pairs,
    "pairs": [{pair, atoms 0-based, d (A), dg, percent, ibsiw}], "atoms": [{atom (from 1), label, dg, percent}], "cubes": their names}."""
    lines = text.splitlines()
    m = re.search(r"Integral of delta g between the fragments: (\S+) a\.u\., sum over the pairs of atoms (\S+) a\.u\.", text)
    if not m:
        raise ValueError("No IGMH analysis in this file.")
    d = {"fragments": _fragments(lines), "inter": float(m[1]), "total": float(m[2]), "pairs": [], "atoms": [], "cubes": _written(text)}
    for l in lines:
        t = l.split()
        if re.fullmatch(r"  ([A-Z][a-z]?\d+-[A-Z][a-z]?\d+)((?:\s+\d+\.\d+){4})", l):
            d["pairs"].append({"pair": t[0], "atoms": [_atom0(a) for a in t[0].split("-")], **dict(zip(("d", "dg", "percent", "ibsiw"), _floats(t[1:])))})
        elif re.fullmatch(r"  ([A-Z][a-z]?\d+)((?:\s+\d+\.\d+){2})", l):
            d["atoms"].append({"atom": _label_atom(t[0])[1], "label": t[0], "dg": float(t[1]), "percent": float(t[2])})
    return d


def read_xyzq(path) -> dict:
    """<stem>.xyzq of -partition: {"scheme", "atoms": [{label, element, atom (1-based), xyz Å, charge, dipole [3] e bohr,
    quadrupole [xx yy zz xy xz yz] e bohr²}], "dipole": molecular [3] e bohr, "debye"}."""
    lines = read_text(path).splitlines()
    name = Path(path).name
    try:
        n = int(lines[0])
        atoms = []
        for l in lines[2:2 + n]:
            t = l.split()
            element, atom = _label_atom(t[0])
            v = _floats(t[1:14])
            if len(v) != 13:
                raise ValueError
            atoms.append({"label": t[0], "element": element, "atom": atom, "xyz": v[:3], "charge": v[3],
                          "dipole": v[4:7], "quadrupole": v[7:13]})
        if len(atoms) != n or not n:
            raise ValueError
    except (ValueError, IndexError):
        raise ValueError(f"{name} is not a complete .xyzq table (atom count, a comment, then label, x y z, charge, "
                         "3 dipole and 6 quadrupole numbers per atom).") from None
    m = re.search(rf"molecular dipole ({_NUM}) ({_NUM}) ({_NUM}) \[e bohr\], ({_NUM}) Debye", lines[1])
    return {"scheme": lines[1].split()[0], "atoms": atoms, "dipole": _floats(m.groups()[:3]) if m else None,
            "debye": float(m[4]) if m else None}


def read_partition_log(text: str) -> dict:
    """The "Table of Charges in electrons" of a .partition_log (-fba): {"schemes": [...], "atoms": [{label, element, atom
    (1-based), <scheme>: charge}], "electrons": {scheme: total}}. The labels there count from 0 ("O0")."""
    lines = text.splitlines()
    head = _section(lines, "Table of Charges in electrons")
    if not head or head[0].split()[0] != "Atom":
        raise ValueError("No table of charges in this file.")
    schemes, rows = head[0].split()[1:], []
    for l in head[1:]:
        t = l.split()
        if len(t) != len(schemes) + 1 or not re.fullmatch(r"[A-Z][a-z]?\d+", t[0]):
            break
        rows.append((t[0], _floats(t[1:])))
    base = 0 if any(_label_atom(l)[1] == 0 for l, _ in rows) else 1  # the -partition table counts from 1
    atoms = []
    for label, values in rows:
        element, n = _label_atom(label)
        atoms.append({"label": f"{element}{n - base + 1}", "element": element, "atom": n - base + 1,
                      **dict(zip(schemes, values))})
    electrons = {m[1].replace("TVFC", "TFVC"): float(m[2]) for m in re.finditer(rf"^\s*(\w+):\s+({_NUM})\s*$", text, re.M)}
    return {"schemes": schemes, "atoms": atoms, "electrons": electrons}


_RGBI = ("n_a", "n_b", "n_ab", "s_ab", "covalent", "ionic", "total", "pyth", "arak")


def parse_rgbi(text: str) -> dict:
    """Roby-Gould bond indices of a .rgbi_log (or the run log): {"pairs": [{a, b (0-based), elements, n_a, n_b, n_ab, s_ab,
    covalent, ionic, total, pyth, arak (% covalent)}], "groups": {name: {"atoms": [0-based], "formula"}},
    "group_pairs": [{a, b (group names), ...}], "electrons", "accounted" (%)}. The eigenvalue and theta reports
    between the tables are skipped."""
    lines = text.splitlines()
    out = {"pairs": [], "groups": {}, "group_pairs": [], "electrons": None, "accounted": None}
    for i, l in enumerate(lines):
        t = l.split()
        if l.startswith("Atom Nr") or l.startswith("Group ") and "s_G1G2" in l:
            rows, group = [], t[0] == "Group"
            for r in lines[i + 2:]:
                t = r.replace(" - ", " ").split()
                if r.startswith("---") or len(t) < 11:
                    break
                try:
                    if group:
                        rows.append({"a": t[0], "b": t[1], **dict(zip(_RGBI, _floats(t[2:11])))})
                    else:
                        rows.append({"a": int(t[0]), "b": int(t[1]), "elements": f"{t[2]}-{t[3]}",
                                     **dict(zip(_RGBI, _floats(t[4:13])))})
                except ValueError:
                    break
            out["group_pairs" if group else "pairs"] = rows
        elif re.match(r"\s+G\d+: atoms ", l):
            name, _, atoms = l.strip().partition(": atoms ")
            out["groups"][name] = {"atoms": [int(a) for a in re.findall(r"(\d+)\(", atoms)], "formula": ""}
        elif m := re.match(r"\s+Population of (G\d+) \((.*)\)", l):
            out["groups"].setdefault(m[1], {"atoms": []})["formula"] = m[2]
        elif l.startswith("Number of electrons in system:"):
            out["electrons"] = float(t[-1])
        elif l.startswith("Percentage of electrons accounted for:"):
            out["accounted"] = float(t[-2])
    if not out["pairs"] and not out["group_pairs"]:
        raise ValueError("No bond index table in this file.")
    return out


_EQC_TERMS = {"Delta E": "dE", "Delta(nX-bar)": "dnX", "Delta(Vnn-Eee)": "dV", "Delta(E/n)": "dE_n",
              "Delta(X-bar)": "dX", "Delta(Vnn/n)": "dVnn_n", "Delta(Eee/n)": "dEee_n", "Delta(Vnn-Eee)/n": "dV_n",
              "Q": "Q", "Delta|Eee/E| (%)": "dEeeE", "Covalency (%)": "covalency", "Ionicity (%)": "ionicity"}


_NOCV_TERMS = {"Delta E(electrostatic)": "elstat", "Delta E(Pauli)": "pauli", "Delta E(orbital)": "orbital", "Delta E": "dE", "sum of all NOCV": "sum"}


def parse_nocv(text: str) -> dict:
    """The ETS-NOCV part an .eqc_log ends with (analysis/nocv.cpp): {"terms": {elstat, pauli, orbital, dE, sum: eV}, "pairs": [{spin ("" closed
    shell), nr, v, E (eV), flow: electrons each fragment gains}], "cubes": their names}; empty when the log has none."""
    d, spin = {"terms": {}, "pairs": [], "cubes": []}, ""
    lines = text.splitlines()
    at = next((i for i, l in enumerate(lines) if l.startswith("ETS-NOCV: fragments -> parent")), None)
    if at is not None:
        d["cubes"] = _written(text)
    for l in lines[at + 1:] if at is not None else ():
        if l.strip() in ("alpha", "beta"):
            spin = l.strip()
        elif (m := re.fullmatch(rf"  (\S.*?)\s+({_NUM})\s+({_NUM})", l)) and m[1] in _NOCV_TERMS:
            d["terms"][_NOCV_TERMS[m[1]]] = float(m[2])
        elif re.fullmatch(r"\s+\d+(?:\s+-?\d+\.\d+){5,}", l):
            t = l.split()
            d["pairs"].append({"spin": spin, "nr": int(t[0]), "v": float(t[1]), "E": float(t[2]), "flow": _floats(t[4:])})
    return d


def parse_eqc(text: str) -> dict:
    """EQC energy decomposition of a .eqc_log: {"wavefunctions": [{name, n, E, nX, Vnn, Eee (eV), iter, source}],
    "terms": {key of _EQC_TERMS: value (eV, % or plain)}, "title", "nocv": parse_nocv}; keyed on "Terms per
    wavefunction" and "Fragments -> parent"."""
    lines = text.splitlines()
    wfns = []
    f = r"\s+(-?\d+\.\d+)"  # energies have a decimal point, so "fragment 1" stays one name
    for l in _section(lines, "Terms per wavefunction")[1:]:
        m = re.match(r"(\S.*?)\s+(\d+)" + f * 4 + r"\s+(\d+)\s+\S+\s+(.*)$", l)
        if not m:
            break
        wfns.append({"name": m[1], "n": int(m[2]), **dict(zip(("E", "nX", "Vnn", "Eee"), _floats(m.group(3, 4, 5, 6)))),
                     "iter": int(m[7]), "source": m[8].strip()})
    terms = {}
    for l in _section(lines, "Fragments -> parent"):
        m = re.match(rf"\s+(\S.*?)\s+({_NUM})\s*$", l)
        if m and m[1] in _EQC_TERMS:
            terms[_EQC_TERMS[m[1]]] = float(m[2])
    if "dE" not in terms or not wfns:
        raise ValueError("No EQC energy terms in this file.")
    title = next((l.strip() for l in lines if l.startswith("EQC analysis, ")), "")
    return {"wavefunctions": wfns, "terms": terms, "title": title, "nocv": parse_nocv(text)}


def parse_scf(text: str) -> dict:
    """NoSpherA2_OCC.log of a DUSK SCF: {"toml": its input, "settings": "r2scan, def2-svp, ...", "iterations":
    [(n, E, dE, commutator)] of its last run, "converged": the iteration count or None, "energy": the last E in Eh or None}."""
    head = re.search(r"^DUSK SCF of (\S+): (.*)$", text, re.M)
    its = [(int(m[1]), float(m[2]), float(m[3]), float(m[4]))
           for m in re.finditer(rf"^\s*(\d+)\s+({_NUM})\s+({_NUM})\s+({_NUM})\s*$", text, re.M)]
    its = its[max((i for i in range(1, len(its)) if its[i][0] <= its[i - 1][0]), default=0):]  # an SCF started again counts from 1
    done = re.search(rf"(NOT )?converged in (\d+) iterations, E = ({_NUM})", text)
    return {"toml": head and head[1], "settings": head and head[2].strip(), "iterations": its,
            "converged": int(done[2]) if done and not done[1] else None,
            "energy": float(done[3]) if done else its[-1][1] if its else None}


def read_salted_distance(path) -> list[dict]:
    """<stem>_salted_distance.json of -SALTED_distance: per atom {atom (from 1), label ("C1"), element, nov0, kmax0,
    cosine, status, model (file name)}; nov0 is 0 inside the model's training span and towards 1 outside it."""
    rows = _json(path)["atoms"]
    return [{"atom": r["atom"], "label": f"{r['element']}{r['atom']}", "element": r["element"], "nov0": r["nov0"],
             "kmax0": r["kmax0"], "cosine": r["cosine"], "status": r["status"], "model": Path(r["model"]).name} for r in rows]


def read_interaction_energies(path) -> dict:
    """interaction_energies.txt of -interaction_energies: {"pairs": [{A, B, symop, n [3], R (Å), a, b (centroids, Å),
    E_elst ... E_total (kJ/mol)}], "energies": [column names], "lattice": {R, pairs, E_...} | None}."""
    cols, pairs, lattice, lattice_cols = None, [], None, None
    for l in read_text(path).splitlines():
        t = l.split()
        if l.startswith("# A B symop"):
            cols = t[1:]
        elif l.startswith("# lattice") and len(t) > 2:
            if re.fullmatch(_NUM, t[2]):
                lattice = dict(zip(lattice_cols or [], _floats(t[2:])))
            else:
                lattice_cols = t[2:]  # zip stops at the values, before the "(kJ/mol per molecule ...)" note
        elif t and not l.startswith("#") and cols and len(t) == len(cols):
            try:
                r = dict(zip(cols, [t[0], t[1], t[2], *_floats(t[3:])]))
            except ValueError:
                continue
            pairs.append({"A": int(r["A"]), "B": int(r["B"]), "symop": r["symop"], "n": [int(r[k]) for k in ("n1", "n2", "n3")],
                          "R": r["R_AB"], "a": [r["xA"], r["yA"], r["zA"]], "b": [r["xB"], r["yB"], r["zB"]],
                          **{k: v for k, v in r.items() if k.startswith("E_")}})
    if not pairs:
        raise ValueError(f"{Path(path).name} has no pair energies (a '# A B symop ...' line, then one row per pair).")
    if lattice is not None:  # names as in the pair columns: "R pairs E_elst ... E_total E_total+dE_dip"
        lattice["pairs"] = int(lattice.get("pairs", 0))
    return {"pairs": pairs, "energies": [c for c in cols if c.startswith("E_")], "lattice": lattice}


_PAIR_NAMES = {"E_ele": "E_elst", "E_tot": "E_total", "E_tot_dipole_corrected": "E_total+dE_dip", "radius": "R"}


def read_pair_energies(path) -> dict:
    """The pair JSON of -interaction_energies (<output stem>.json; kJ/mol and Å) as read_interaction_energies gives the
    table, in full precision, plus per pair "weight" (neighbours with this energy) and, besides, "model" (repulsion, D4
    functional, "scale": the factor of each term in the total)."""
    name = Path(path).name
    try:
        d = json.loads(read_text(path))
    except ValueError:
        raise ValueError(f"{name} is not a JSON file (it may have been cut short).") from None
    if not isinstance(d, dict) or not isinstance(d.get("pairs"), list) or not d["pairs"]:
        raise ValueError(f"{name} has no pair energies (a 'pairs' list with one entry per pair).")
    try:
        pairs = [{"A": int(r["A"]), "B": int(r["B"]), "symop": str(r["symop"]), "n": [int(v) for v in r["n"]],
                  "R": float(r["distance"]), "a": [float(v) for v in r["centroid_A"]], "b": [float(v) for v in r["centroid_B"]],
                  "weight": float(r.get("weight", 1)),
                  **{_PAIR_NAMES.get(k, k): float(v) for k, v in r.items() if k.startswith("E_")}} for r in d["pairs"]]
        if "E_total" not in pairs[0] or any(len(r["a"]) != 3 or len(r["b"]) != 3 for r in pairs):
            raise KeyError("E_tot")
        lat = d.get("lattice")
        lattice = lat and {_PAIR_NAMES.get(k, k): int(v) if k == "pairs" else float(v) for k, v in lat.items()}
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{name} has a pair without centroids, distance or energies.") from None
    return {"pairs": pairs, "energies": [k for k in pairs[0] if k.startswith("E_")], "lattice": lattice or None,
            "model": d.get("model") or {}}


def pair_energies_for(path) -> dict:
    """The pair energies of an -interaction_energies table or of its JSON: from the JSON written beside the table
    (<stem>.json, or <stem>.pairs.json when the table itself is called .json) when it is there and readable, else from
    the table."""
    p = Path(path)
    if p.name.endswith(".pairs.json"):
        return read_pair_energies(p)
    for j in (p.with_suffix(".json"), p.with_name(p.stem + ".pairs.json")):
        if j != p and j.is_file() and j.stat().st_mtime >= p.stat().st_mtime - JSON_SLACK:
            try:
                return read_pair_energies(j)
            except ValueError:  # cut short, or another program's: the table has the same numbers, rounded
                break
    return read_pair_energies(p) if p.suffix.lower() == ".json" else read_interaction_energies(p)


def parse_pair_energy(log: str) -> dict:
    """-interaction_energy A B: {"terms": [(name, Eh)], "atom_pairs": {"a": [...], "b": [...], "values": [[kcal/mol]]}}
    or {} when the log has none. Only in the log: keyed on the "<name>  <x> Eh  <y> kcal/mol" lines after
    "Electrostatic interaction energy" and the "By atom pair" matrix."""
    lines = log.splitlines()
    i = next((i for i, l in enumerate(lines) if l.startswith("Electrostatic interaction energy")), None)
    if i is None:
        return {}
    terms = [(m[1], float(m[2])) for m in (re.match(rf"\s+(\S.*?)\s+({_NUM}) Eh\s+{_NUM} kcal/mol\s*$", l)
                                            for l in lines[i:]) if m]
    block = _section(lines, "By atom pair")
    matrix = {}
    if block:
        b = block[0].split()[:-1]
        rows = [l.split() for l in block[1:]]
        try:
            matrix = {"a": [r[0] for r in rows], "b": b, "values": [_floats(r[1:1 + len(b)]) for r in rows]}
        except ValueError:
            matrix = {}
    return {"terms": terms, "atom_pairs": matrix}


_TENSOR = ("xx", "yy", "zz", "xy", "xz", "yz")


def read_polarizabilities(path) -> list[dict]:
    """polarizabilities.dat of -polarizabilities, one row per scheme and atom: {boundary, scheme, atom (1-based), label,
    Q, a, p, c} with a (total), p (polarisation), c (charge translation) as [xx yy zz xy xz yz] in bohr³ (a.u.)."""
    rows = []
    for l in read_text(path).splitlines():
        t = l.split()
        if l.startswith("#") or not t:
            continue
        try:
            v = _floats(t[5:])
            if len(v) != 18:
                raise ValueError
            rows.append({"boundary": t[0], "scheme": t[1], "atom": int(t[2]), "label": t[3], "Q": float(t[4]),
                         "a": v[0:6], "p": v[6:12], "c": v[12:18]})
        except (ValueError, IndexError):
            raise ValueError(f"{Path(path).name} is not a polarisability table (boundary, scheme, atom, label, charge, "
                             "then 18 tensor components per line).") from None
    if not rows:
        raise ValueError(f"{Path(path).name} has no polarisabilities.")
    return rows


def tensor(six) -> np.ndarray:
    """3x3 symmetric matrix of [xx yy zz xy xz yz]."""
    xx, yy, zz, xy, xz, yz = six
    return np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]], float)


def parse_dipoles(log: str) -> list[dict]:
    """-dipole_moments: [{atom (1-based), element, dipole [x y z] in a.u. (e bohr)}]. Only in the log: keyed on the
    "  0 (O) |  x,  y,  z" rows under " atom   |  dipole moment x, ..." (atoms counted from 0 there). NoSpherA2
    counts the electrons as positive in this table alone: turned round here, so that it agrees with .xyzq."""
    rows = []
    lines = log.splitlines()
    i = next((i for i, l in enumerate(lines) if "|  dipole moment x" in l), None)
    for l in lines[i + 2:] if i is not None else []:
        m = re.match(rf"\s*(\d+) \((\w+)\) \|\s*({_NUM}),\s*({_NUM}),\s*({_NUM})\s*$", l)
        if not m:
            break
        rows.append({"atom": int(m[1]) + 1, "element": m[2], "dipole": [-x for x in _floats(m.groups()[2:])]})
    return rows


def bond_elements(log: str) -> dict[int, int]:
    """0-based atom -> atomic number from the "Bond between 0 (8) and 1 (6)" or "Bond path 0 (8) - 1 (6)" lines of a
    bond-wise analysis log."""
    return {int(a): int(z) for m in re.finditer(r"^Bond (?:between|path) (\d+) \((\d+)\) (?:and|-) (\d+) \((\d+)\)", log, re.M)
            for a, z in (m.group(1, 2), m.group(3, 4))}


def read_bond_profile(path) -> dict:
    """*_bondwise_laplacian_<i>_<j>.dat (distance, Laplacian) or *_bond_path_<i>_<j>.dat (s x y z rho Laplacian):
    {"atoms": (i, j) 0-based, "s": bohr from atom i, "laplacian": a.u., "rho": a.u. or None, "bcp": row or None}."""
    p = Path(path)
    m = re.search(r"_(\d+)_(\d+)$", p.stem)
    text = read_text(p)
    rows = [l for l in text.splitlines() if l.strip() and not l.startswith("#")]
    try:
        d = np.loadtxt(rows, ndmin=2)
    except ValueError:
        d = np.zeros((0, 0))
    if not m or d.shape[0] < 2 or d.shape[1] not in (2, 6):
        raise ValueError(f"{p.name} is not a bond profile (distance and Laplacian, or s x y z rho Laplacian, per line).")
    bcp = re.search(r"bond critical point is point (\d+)", text)
    return {"atoms": (int(m[1]), int(m[2])), "s": d[:, 0], "laplacian": d[:, -1], "rho": d[:, 4] if d.shape[1] == 6 else None,
            "bcp": int(bcp[1]) if bcp else None}


def read_fukui(path) -> dict:
    """<name>_fukui.dat: {"HOMO", "LUMO" (numbers counted from 1), "partitions": {name: [{atom (1-based), label, f_plus,
    f_minus, dual}]}}."""
    d, rows = {"partitions": {}}, None
    for l in read_text(path).splitlines():
        t = l.split()
        if l.startswith("#") or not t:
            continue
        if t[0] == "partition" and len(t) > 1:
            rows = d["partitions"][t[1]] = []
        elif t[0] in ("HOMO_index", "LUMO_index"):
            d[t[0][:4]] = int(t[1]) + 1
        elif rows is not None and len(t) == 4:
            rows.append({"atom": len(rows) + 1, "label": f"{t[0]}{len(rows) + 1}", **dict(zip(("f_plus", "f_minus", "dual"), _floats(t[1:])))})
    if not any(d["partitions"].values()):
        raise ValueError(f"{Path(path).name} has no Fukui values per atom.")
    return d


def read_columns(path) -> tuple[list[str], np.ndarray]:
    """(column names from the first "#" line, numbers) of a plain table such as <a>_<b>_values.dat or Density_C1.dat."""
    head, rows = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for l in f:
            if not l.startswith("#"):
                rows.append(l)
            elif not head:
                head = l[1:].split()
    d = np.loadtxt(rows, ndmin=2) if rows else np.zeros((0, 0))
    if not head or d.shape[1] != len(head):
        raise ValueError(f"{Path(path).name} is not a table of numbers under one line of names.")
    return head, d


def read_fractal(path) -> dict:
    """<cube>_fractal_plot of -fractal (cube.cpp fractal_dimension): first line steps, map minimum and maximum, e_gross
    (sum |ρ|/2 dV) and e_net (sum ρ dV); then residual value and fractal dimension per line."""
    lines = read_text(path).split("\n")
    try:
        head = lines[0].split()
        steps, (rmin, rmax, gross, net) = int(head[0]), _floats(head[1:5])
        d = np.loadtxt([l for l in lines[1:] if l.strip()], ndmin=2)
        if d.shape != (steps, 2):
            raise ValueError
    except (ValueError, IndexError):
        raise ValueError(f"{Path(path).name} is not a fractal-dimension plot file.") from None
    return {"rho": d[:, 0], "df": d[:, 1], "rho_min": rmin, "rho_max": rmax, "e_gross": gross, "e_net": net}


_CUBES = [  # stem suffix -> label, most specific first
    (r"_PIO_(\d+)_([AB])", "PIO {}, fragment {}"), (r"_PIO_(\d+)_(alpha|beta)_([AB])", "PIO {} ({}), fragment {}"),
    (r"_NOCV_(\d+)", "NOCV pair {}"), (r"_NOCV_(alpha|beta)_(\d+)", "NOCV pair {1} ({0})"),
    (r"_IGMH_inter", "IGMH: δg between the fragments"), (r"_IGMH_signed_rho", "IGMH: sign(λ2)ρ"),
    (r"_rho_diff_RI", "Density difference (RI fit)"), (r"_(?:rho_RI|RI_rho)", "Electron density (RI fit)"),
    (r"_signed_rho", "sign(λ2)ρ"), (r"_s_rho", "Spin density"), (r"_rho(?:_WFN)?", "Electron density"),
    (r"_lap", "Laplacian"), (r"_ked", "Kinetic energy density G"), (r"_ped", "Potential energy density V"),
    (r"_ted", "Total energy density H"), (r"_lol", "LOL (localised orbital locator)"), (r"_elf", "ELF"), (r"_eli_aa", "ELI-D (alpha-alpha)"), (r"_eli_bb", "ELI-D (beta-beta)"),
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
    (r".*_rho_esp_shape", "Density surface (no colours)"), (r".*_rho_esp", "ESP on the density surface"),
    (r".*_nci", "NCI surface"),
]
_TABLES = [
    (r".*_nci", "NCI surface values"), (r".*_values", "NCI points (sign(λ2)ρ, RDG)"),
    (r".*fukui.*", "Fukui values"),
]
_PROFILES = [(r".*_bond_path_(\d+)_(\d+)", "Bond path, atoms {}-{}"),
             (r".*_bondwise_laplacian_(\d+)_(\d+)", "Laplacian along the bond, atoms {}-{}")]
_NAMED = {  # extension or whole name -> (kind, label)
    ".xyzq": ("charges", "Atomic charges, dipoles and quadrupoles"),
    ".partition_log": ("charges", "Atomic charges of five partitions"),
    ".rgbi_log": ("bond_indices", "Bond indices (Roby-Gould)"), ".eqc_log": ("eqc", "Bond energy split (EQC)"),
    ".pio_log": ("pio", "Principal interacting orbitals (PIO)"), ".igmh_log": ("igmh", "Contacts between two fragments (IGMH)"),
    ".cube_fractal_plot": ("fractal", "Fractal dimension plot"),
    "interaction_energies.txt": ("interaction", "Interaction energies of the crystal's pairs"),
    "interaction_energies.json": ("interaction", "Interaction energies of the crystal's pairs, with the molecules' centres"),
    "polarizabilities.dat": ("polarizability", "Atomic polarisabilities"),
}
_REPORTS = {".eli_log": "ELI-D report", ".qtaim_log": "QTAIM report", ".nbo_log": "NBO report"}


def cube_ending(stem):
    """The ending NoSpherA2 gave a cube's name ("_rho", "_MO_3"); None for a file somebody else named."""
    return next((m[0] for pattern, _ in _CUBES if (m := re.search(f"(?:{pattern})$", stem, re.I))), None)


def _label(stem, patterns):
    for pattern, label in patterns:
        m = re.fullmatch(r"(?:.*?)" + pattern if pattern.startswith("_") else pattern, stem)
        if m:
            # HDEF counts atoms from 0; the GUI's labels from 1
            groups = [str(int(g) + 1) for g in m.groups()] if "HDEF" in pattern else m.groups()
            return label.format(*groups)
    return stem


def classify(path) -> dict | None:
    """{"kind", "path", "label"} of one file as classify_outputs describes it; None for a kind it does not know.
    Kinds with a result view besides the design's: charges, bond_indices, eqc, interaction, polarizability,
    bond_profile, fractal, pio, igmh, critical_points (<stem>.topology.json), basins (<stem>.basins.json)."""
    p = Path(path)
    kind, label = _classify(p)
    return None if kind == "other" else {"kind": kind, "path": p, "label": label}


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
    if name.endswith(".path.json"):
        return "reaction", "Reaction path and transition states"
    if name.endswith(".scan.json"):
        return "scan", "Energy scan"
    if m := re.search(r"\.(min|ts)(\d+)\.freq\.molden$", name):  # numbered from 0 in the file's name, from 1 in the program
        return "frequencies", f"Vibrations of {'minimum M' if m[1] == 'min' else 'transition state TS'}{int(m[2]) + 1}"
    if name.endswith(".freq.molden"):
        return "frequencies", "Vibrational frequencies and normal modes"
    if name.endswith(".opt.xyz"):
        try:
            with open(p, errors="replace") as f:
                title = f.readline() and f.readline()
        except OSError:
            title = ""
        return "structure", "Last geometry of the optimisation (not converged)" if "not converged" in title else "Optimised geometry"
    if name.endswith(".topology.json"):
        return "critical_points", "Critical points"
    if name.endswith(".basins.json"):
        return "basins", "Atomic and ELI-D basins"
    if name.endswith(".pda.json"):
        return "pda", "Electron arrangements (PDA)"
    if name.endswith(".pairs.json"):  # the pair JSON of a table that is itself called .json
        return _NAMED["interaction_energies.json"]
    if name.endswith("_salted_distance.json"):
        return "salted_distance", "How far each atom lies outside the SALTED model"
    if name == "Hirshfeld_surface.dat":
        return "fingerprint", "Fingerprint plot"
    if name in _NAMED or ext in _NAMED:
        return _NAMED.get(name) or _NAMED[ext]
    for pattern, label in _PROFILES if ext == ".dat" else ():
        if m := re.fullmatch(pattern, p.stem):
            return "bond_profile", label.format(*(int(g) + 1 for g in m.groups()))  # the file counts atoms from 0
    if ext == ".dat":
        return "table", _label(p.stem, _TABLES)
    if ext in (".wfn", ".wfx", ".fchk", ".molden"):
        return "wavefunction", f"Wavefunction ({ext[1:]})"
    if ext == ".log" or ext in _REPORTS:
        return "log", _REPORTS.get(ext, "Log")
    return "other", name


def read_freq_molden(path) -> dict:
    """[FREQ], [FR-COORD] and [FR-NORM-COORD] of a Molden file: {"freq": [cm^-1, imaginary negative], "symbols",
    "xyz": (n, 3) bohr, "modes": (modes, n, 3) Cartesian displacements}."""
    import numpy as np
    sec, d = None, {"freq": [], "symbols": [], "xyz": [], "modes": []}
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("["):
            sec = s.lower()
        elif not s:
            continue
        elif sec == "[freq]":
            d["freq"].append(float(s.split()[0]))
        elif sec == "[fr-coord]":
            t = s.split()
            d["symbols"].append(t[0])
            d["xyz"].append([float(x) for x in t[1:4]])
        elif sec == "[fr-norm-coord]":
            if s.lower().startswith("vibration"):
                d["modes"].append([])
            elif d["modes"]:
                d["modes"][-1].append([float(x) for x in s.split()[:3]])
    if not d["xyz"] or len(d["modes"]) != len(d["freq"]) or any(len(m) != len(d["xyz"]) for m in d["modes"]):
        raise ValueError("no complete [FREQ] / [FR-COORD] / [FR-NORM-COORD] sections")
    return {**d, "xyz": np.array(d["xyz"]), "modes": np.array(d["modes"]).reshape(len(d["freq"]), len(d["xyz"]), 3)}


def natural(name):
    """Sorts file names with their numbers as numbers: MO_6 before MO_10."""
    return [(int(t), "") if t.isdecimal() else (-1, t) for t in re.split(r"(\d+)", name.lower())]


def classify_outputs(folders, since: float) -> list[dict]:
    """The files written since; not NoSpherA2's flags for Olex2 (*.obj.stage1)."""
    out, seen = [], set()
    for folder in folders:
        for p in sorted(Path(folder).iterdir(), key=lambda p: natural(p.name)):
            if p.is_file() and p.suffix != ".stage1" and p.stat().st_mtime >= since and p.resolve() not in seen:
                seen.add(p.resolve())
                kind, label = _classify(p)
                out.append({"kind": kind, "path": p, "label": label})
    return out
