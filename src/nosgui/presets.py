"""Presets: named settings of one guided task, so settings that work are set once and can be shared in a group.

A preset is {"workflow", "name", "values", "note"?, "created", "app", "schema"}; "values" holds only the options that
differ from the definition's defaults, never input files, and file-valued options only when asked for. Built-in
presets ship in presets/<workflow id>/*.json (read-only); the user's live under <data folder>/presets/<workflow id>/,
one JSON file each, and the last-used settings of a task under <data folder>/presets/_last/<workflow id>.json.
No widgets here: the panel (workflow.WorkflowPanel) shows them.
"""
import json, math, os, re, time
from importlib.metadata import version
from pathlib import Path
from PySide6 import QtCore

from nosgui import workflow as W

BUILTIN = Path(__file__).parent / "presets"
SCHEMA = 1
LAST = "_last"


class PresetError(ValueError):
    pass


def data_dir():
    """The app's data folder, resolved as nosgui.project.settings_for and Main do (not imported: project imports this
    module's caller and Qt widgets). None outside the app without NOSGUI_SETTINGS: a test or script never reads or
    writes the owner's presets."""
    scope = os.environ.get("NOSGUI_SETTINGS", "")
    if scope.lower().endswith(".ini"):
        return Path(scope).parent / "data"
    if scope:
        return Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.GenericDataLocation)) / "AKL" / scope
    if QtCore.QCoreApplication.applicationName() != "nosgui":  # main.run() names the app
        return None
    return Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation))


def user_dir(workflow_id):
    d = data_dir()
    return d and d / "presets" / workflow_id


def file_valued(o):
    return o["type"] == "file" or any(c.get("type") == "file" for c in o.get("columns", []))


def changed_values(wf, values, include_files=False):
    """Only the options that differ from the defaults; file-valued options only with include_files."""
    return {k: v for k, v in values.items() if (o := next((o for o in wf.get("options", []) if o["key"] == k), None))
            and v != W.default(o) and (include_files or not file_valued(o))}


def make(wf, name, values, note="", include_files=False):
    name = name.strip()
    if not name:
        raise PresetError("Give the preset a name.")
    p = {"workflow": wf["id"], "name": name, "values": changed_values(wf, values, include_files),
         "created": time.strftime("%Y-%m-%d %H:%M"), "app": version("nosgui"), "schema": SCHEMA}
    return {**p, "note": note.strip()} if note.strip() else p


MAX_BYTES = 1 << 20  # a preset is a few hundred bytes; anything this big is not one
_unreadable = {}  # workflow id -> names of the files the last list_presets skipped


def _read(path):
    try:
        if Path(path).stat().st_size > MAX_BYTES:
            raise PresetError(f"{Path(path).name} is larger than 1 MB, too large for a preset.")
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except PresetError:
        raise
    except (OSError, ValueError, RecursionError) as e:  # ValueError: bad JSON or not UTF-8; RecursionError: nested too deep
        raise PresetError(f"{Path(path).name} is not a readable preset: {str(e)[:200]}") from None


def list_presets(workflow_id):
    """Built-in presets (sorted by file name), then the user's (sorted by name), each with "builtin" and "path".
    Files that cannot be read are skipped and named by unreadable_note()."""
    out, bad = [], []
    for folder, builtin in ((BUILTIN / workflow_id, True), (user_dir(workflow_id), False)):
        got = []
        for f in sorted(folder.glob("*.json")) if folder and folder.is_dir() else []:
            try:
                p = _read(f)
            except PresetError:  # one damaged file in a shared folder must not take the task down
                bad.append(f.name)
                continue
            if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip() and isinstance(p.get("values"), dict):
                got.append({**{k: v for k, v in p.items() if k != "note" or isinstance(v, str)}, "builtin": builtin, "path": f})
            else:
                bad.append(f.name)
        out += got if builtin else sorted(got, key=lambda p: p["name"].lower())
    _unreadable[workflow_id] = bad
    return out


def unreadable_note(workflow_id):
    """"1 preset file could not be read: x.json" while list_presets skips files of the task; "" otherwise."""
    new = _unreadable.get(workflow_id, [])
    return f"{len(new)} preset file{'s' * (len(new) != 1)} could not be read: {', '.join(new)}." if new else ""


def find(workflow_id, name):
    return next((p for p in list_presets(workflow_id) if p["name"] == name), None)


def _clean(p):
    return {k: v for k, v in p.items() if k not in ("builtin", "path")}


def save(preset):
    """Writes a user preset; one of the same name is replaced, a built-in name is refused. Returns its path."""
    wid, name = preset["workflow"], preset["name"]
    old = find(wid, name)
    if old and old["builtin"]:
        raise PresetError(f"“{name}” is a built-in preset; choose another name.")
    folder = user_dir(wid)
    if folder is None:
        raise PresetError("There is no folder for your presets (the app's data folder is not set).")
    if old:
        path = old["path"]
    else:
        path = folder / file_name(name, {f.name.casefold() for f in folder.iterdir()} if folder.is_dir() else set())
    folder.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(_clean(preset), indent=1, ensure_ascii=False), encoding="utf-8")
    return Path(path)


RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{d}{n}" for d in ("COM", "LPT") for n in range(10))}


def file_name(name, taken=()):
    """A file name for a preset that is safe on every file system: letters, digits, _ and - only, at most 60
    characters, no Windows device name, and not in `taken` (lower-case names already in the folder). The preset's
    own name, as shown, stays inside the JSON."""
    taken = {t.casefold() for t in taken}
    stem = re.sub(r"[^\w-]+", "_", name).strip("_")[:60].strip("_") or "preset"
    if stem.upper() in RESERVED:
        stem += "_"
    out, n = f"{stem}.json", 1
    while out.casefold() in taken:
        n += 1
        out = f"{stem}_{n}.json"
    return out


def _user(workflow_id, name):
    p = find(workflow_id, name)
    if not p:
        raise PresetError(f"There is no preset “{name}”.")
    if p["builtin"]:
        raise PresetError(f"“{name}” is built in; it cannot be changed or deleted.")
    return p


def delete(workflow_id, name):
    Path(_user(workflow_id, name)["path"]).unlink()


def rename(workflow_id, old, new):
    p, new = _user(workflow_id, old), new.strip()
    if not new:
        raise PresetError("Give the preset a name.")
    if new != old and find(workflow_id, new):
        raise PresetError(f"There is already a preset “{new}”.")
    Path(p["path"]).write_text(json.dumps({**_clean(p), "name": new}, indent=1, ensure_ascii=False), encoding="utf-8")


def export(preset, path):
    Path(path).write_text(json.dumps(_clean(preset), indent=1, ensure_ascii=False), encoding="utf-8")


def import_file(wf, path, replace=False):
    """Reads a preset someone exported, checks every value against the task as it is now and saves it as a user
    preset. Returns (preset, notes): notes say what was skipped or adjusted. A preset of another task is refused.
    A name already taken (any case) is never replaced silently: the import is saved as "Name (2)" with a note,
    unless replace=True and the existing one is the user's own."""
    p = _read(path)
    schema = p.get("schema", SCHEMA) if isinstance(p, dict) else None
    if not isinstance(p, dict) or not isinstance(p.get("values"), dict) or not isinstance(p.get("name"), str) \
            or not p["name"].strip() or not isinstance(schema, int) or isinstance(schema, bool):
        raise PresetError(f"{Path(path).name} is not a preset of this app.")
    values, notes = check(wf, p)
    if schema > SCHEMA:
        notes.insert(0, "It was made by a newer version of the app; settings it may rely on are missing here.")
    name = re.sub(r"[\x00-\x1f\x7f]+", " ", p["name"]).strip()[:100]
    names = {q["name"].casefold(): q for q in list_presets(wf["id"])}
    old = names.get(name.casefold())
    if old and (old["builtin"] or not replace or old["name"] != name):
        n = 2
        while f"{name} ({n})".casefold() in names:
            n += 1
        notes.insert(0, f"There is already a {'built-in ' if old['builtin'] else ''}preset “{old['name']}”; "
                        f"the imported one is kept as “{name} ({n})”.")
        name = f"{name} ({n})"
    q = {"workflow": wf["id"], "name": name, "values": values, "schema": SCHEMA,
         **{k: p[k] for k in ("note", "created", "app") if isinstance(p.get(k), str)}}
    save(q)
    return q, notes


def check(wf, preset):
    """(values, notes) of a preset against the current definition: unknown options are skipped, numbers outside
    their range clamped, each with a note. A preset of another task raises PresetError."""
    if preset.get("workflow") != wf["id"]:
        other = next((d["title"] for d in W._definitions().values() if d["id"] == preset.get("workflow")), preset.get("workflow"))
        raise PresetError(f"This preset is for the task “{other}”, not for “{wf['title']}”.")
    return check_values(wf, preset["values"])


def check_values(wf, values):
    """(values, notes): every value checked, down to each cell of a table; what does not fit is left out with a note,
    so applying the result can never fail."""
    if not isinstance(values, dict):
        raise PresetError("The preset has no settings in a form this app reads.")
    opts, out, notes = {o["key"]: o for o in wf.get("options", [])}, {}, []
    for k, v in values.items():
        o = opts.get(k)
        if not o:
            notes.append(f"“{k[:40]}” is not a setting of this task (any more); skipped.")
            continue
        try:
            out[k], note = _value(o, v)
        except ValueError as e:
            notes.append(f"“{o['label']}”: {e}; skipped.")
            continue
        except (TypeError, ArithmeticError, RecursionError):
            notes.append(f"“{o['label']}”: the value cannot be read; skipped.")
            continue
        if note:
            notes.append(f"“{o['label']}”: {note}.")
    return out, notes


def _short(v):
    """A value for a note: as JSON, cut to 40 characters."""
    try:
        s = json.dumps(v, ensure_ascii=False)
    except (ValueError, TypeError, RecursionError):
        s = "the value"
    return s if len(s) <= 40 else s[:37] + "..."


def text_problem(o, v):
    """Why a free-text value (typed or from a preset) cannot be used, or None. With a `match` the value must fit it;
    without one, text is split into arguments, so no word may start with '-': it would add an option of its own
    (e.g. "def2 -cif other.cif")."""
    from nosgui.forms import split_args
    if o.get("match"):
        return f"{_short(v)} is not allowed here" if v and not re.fullmatch(o["match"], v) else None
    if dash := next((w for w in split_args(v) if w.startswith("-")), None):
        return f"{_short(dash)} would be read as an option of its own; a word here cannot start with '-'"
    return None


def _cell(c, v):
    """A table cell, checked; a number stays the text the table on screen gives, so the row equals the one it was."""
    number = {"int": int, "float": float}.get(c.get("type"))
    return str(_value(c, number(v))[0]) if number and isinstance(v, str) else _value(c, v)[0]


def _value(o, v):
    """(value, note or None) for one option, or one table column; ValueError when the value cannot be used at all."""
    t, bad = o.get("type", "text"), f"{_short(v)} does not fit"
    if t == "bool":
        if not isinstance(v, bool):
            raise ValueError(f"{_short(v)} is not on or off")
        return v, None
    if t in ("int", "float"):
        whole = "a whole number" if t == "int" else "a number"
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{_short(v)} is not {whole}")
        try:
            finite = math.isfinite(v)
        except OverflowError:  # an int too large for a float
            finite = False
        if not finite or (t == "int" and v != int(v)):
            raise ValueError(f"{_short(v)} is not {whole} this app can use")
        v = int(v) if t == "int" else float(v)
        lo, hi = o.get("min", v), o.get("max", v)
        if not lo <= v <= hi:
            to = lo if v < lo else hi
            return to, f"{v:g} is outside {lo:g} to {hi:g}, set to {to:g}"
        return v, None
    if t == "choice":
        if not isinstance(v, (str, int)) or isinstance(v, bool) or str(v) not in [c["value"] for c in o["choices"]]:
            raise ValueError(f"{_short(v)} is not one of its choices")
        return str(v), None
    if t in ("text", "file"):
        if not isinstance(v, str):
            raise ValueError(bad)
        if t == "text" and (problem := text_problem(o, v)):
            raise ValueError(problem)
        return v, None
    if not isinstance(v, list):
        raise ValueError(bad)
    if t == "checks":
        known = [it["value"] for it in o["items"]]
        unknown = [x for x in v if x not in known]
        return [x for x in v if x in known], unknown and f"{', '.join(map(str, unknown))} left out (not offered any more)"
    if t == "atoms":
        if not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in v):
            raise ValueError(bad)
        return v, None
    if t == "repeat":  # each item is one argument: without a match none may start with '-'
        if not all(isinstance(x, str) and re.fullmatch(o.get("match", r"[^\s-]\S*"), x) for x in v):
            raise ValueError(bad)
        return v, None
    if t != "rows":
        raise ValueError(bad)
    cols = {c["key"]: c for c in o["columns"]}
    if not all(isinstance(r, dict) for r in v):
        raise ValueError(bad)
    rows, dropped = [], 0
    for r in v:
        try:  # every cell checked as an option of its column's type; a row with a cell that does not fit is left out
            rows.append({k: _cell(c, r[k]) if k in r else W.column_default(c) for k, c in cols.items()})
        except (ValueError, TypeError, ArithmeticError, RecursionError):
            dropped += 1
    extra = sorted({k for r in v for k in r} - cols.keys())
    notes = [f"columns {', '.join(k[:40] for k in extra)} left out"] * bool(extra) + \
        [f"{dropped} row{'s' * (dropped != 1)} left out (a cell that does not fit)"] * bool(dropped)
    return rows, "; ".join(notes) or None


def shown(o, v):
    """A value as the panel shows it, for diff."""
    t = o["type"]
    if t == "bool":
        return "on" if v else "off"
    if t == "choice":
        return next((c["label"] for c in o["choices"] if c["value"] == v), str(v))
    if t == "checks":
        return ", ".join(it["label"] for it in o["items"] if it["value"] in v) or "none"
    if t == "rows":
        return f"{len(v)} row{'s' * (len(v) != 1)}"
    if t in ("int", "float"):
        if o.get("min_text") and v == o.get("min"):
            return o["min_text"]
        return (f"{v:g}" if t == "float" else str(v)) + (f" {o['unit']}" if o.get("unit") else "")
    if t == "atoms":
        return W.atoms_text(v) or "none"
    if t == "repeat":
        return " ".join(v) or "none"
    if t == "file":
        return Path(v).name if v else "none"
    return v or "empty"


def diff(wf, values):
    """[(label, default, value)] for every option whose value differs from its default, as the panel shows them."""
    return [(o["label"], shown(o, W.default(o)), shown(o, values[o["key"]]))
            for o in wf.get("options", []) if o["key"] in values and values[o["key"]] != W.default(o)]


def save_last(wf, values, preset=None):
    """Remembers the settings of a task's last run (not its files); no-op without a data folder."""
    if (d := data_dir()) is None:
        return
    (d / "presets" / LAST).mkdir(parents=True, exist_ok=True)
    (d / "presets" / LAST / f"{wf['id']}.json").write_text(json.dumps(
        {"workflow": wf["id"], "values": changed_values(wf, values), "preset": preset, "schema": SCHEMA}, indent=1,
        ensure_ascii=False), encoding="utf-8")


def load_last(wf):
    """(values, preset name or None) of the task's last run, checked against the definition; None if none."""
    f = (d := data_dir()) and d / "presets" / LAST / f"{wf['id']}.json"
    if not f or not f.is_file():
        return None
    try:
        p = _read(f)
        return check(wf, p)[0], p.get("preset")
    except (PresetError, KeyError, AttributeError, TypeError):  # a damaged file is forgotten, not an error at start-up
        return None
