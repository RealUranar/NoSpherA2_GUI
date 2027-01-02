"""Guided workflows: definitions in workflows/<id>.json (schema: docs/workflows-schema.md), one generic panel.
The pure functions (validate, chosen_for, problems_for) do the work; WorkflowPanel only keeps state and shows it.

Host API (what the main window calls and connects; everything else is the panel's own business):
  runRequested(dict)          {"workflow", "argv", "cwd", "title"}: queue the job. The panel shows itself as queued at once.
  cancelRequested()           Run shows "Cancel" while queued or running; cancel the job of this panel.
  set_job_state(state, info="", fraction=None, elapsed=None)
                              "queued" (info: "1 job ahead"), "running" (info: step title, fraction 0..1 or None for busy,
                              elapsed seconds), "cancelled" (the job was cancelled; the previous results stay, marked as such),
                              "idle". "done"/"failed" come with show_results(outputs, ok, message) as before.
  show_results(outputs, ok, message)
                              step 4; collapses steps 1-2 to one line each and scrolls step 4 into view itself (the host
                              must not scroll the panel). A failure whose message is "Cancelled." counts as a cancel.
  display_plan(outputs) -> list[dict]
                              what to draw and open for a finished job, in order, from the definition's "display":
                              {"key", "path", "as": isosurface|surface|points|table|none, "label", "primary", "output",
                              optional "colour_by" (path), "values" ({"path", "column"}), "iso", "range" ([lo, hi]),
                              "cmap", "centre", "both_signs", "view", "opacity", "style", "colours", "layers" (partial layers of
                              scene_style.LAYER, colour_by a path)}. Draw the one entry with primary=True and select it in
                              Display; open every "table" entry (by its output, its view from the file or "view"); list the rest.
  structureRequested(path|None)
                              the structure that belongs to the task changed (a structure input, the input named by
                              "structure_from", the CIF a crystal .job names); None: clear the view and say the task has
                              none yet. Call structure() for the current one when the panel is shown. This replaces loading
                              on inputChanged for inputs with "structure": true.
  nextRequested(dict)         {"target", "inputs": {key: path}, "options": {key: value}}: open the target panel and call
                              its apply_carry(carry), which clears it before filling in only what was carried.
  values() -> dict / set_values(dict) -> notes
                              the option values (no input files). "Repeat this job": store values() and the inputs in the job
                              record; later open the task, call apply_carry({"inputs": {...}}) and then set_values(values).
                              set_values checks them against the definition as it is now and returns notes on what it skipped
                              or clamped; when they equal a preset, that preset shows as chosen.
  apply_preset(name or dict) -> notes, current_preset() -> str|None, presetChanged(str)
                              presets (nosgui.presets) chosen in the "Settings:" row of step 2; current_preset() is the
                              applied preset's name while the values still equal it, else None; presetChanged carries the
                              same ("" for none) whenever it changes. The settings of each task's last run are remembered
                              (in the app's data folder) and restored when the task is opened again.
"""
import contextlib, copy, fnmatch, functools, itertools, json, os, re, shlex, shutil, subprocess, tempfile, time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.decimals import DecimalSpinBox
from nosgui.forms import build_argv
from nosgui.runner import copy_methods
from nosgui.scene_style import partials
from nosgui import olex2 as OL
from nosgui.worker import letters_problem
from nosgui import presets as P
from nosgui import source as SRC

HERE = Path(__file__).parent
WORKFLOWS, EXAMPLES = HERE / "workflows", HERE / "examples"
GROUPS = ("Refinement", "Maps and surfaces", "Analysis", "Tools")
TYPES = ("bool", "int", "float", "text", "choice", "checks", "file", "atoms", "repeat", "rows")
COLUMN_TYPES = ("text", "int", "float", "file", "atoms", "choice")
NUM = (int, float)
# kind -> (required fields, optional fields); a field not listed is a typo and refused
SPEC = {
    "workflow": ({"id", "title", "summary", "when", "group", "order", "inputs", "outputs"},
                 {"icon", "options", "fixed", "requires", "next", "example", "display", "structure_from", "source_examples", "olex2",
                  "keywords", "same_atoms", "needs"}),
    "input": ({"key", "label"}, {"ext", "kind", "required", "help", "structure", "needs", "flag", "missing", "show_if", "editor",
                                 "sources", "made", "stage", "spherical"}),
    "option": ({"key", "label", "type"}, {"help", "default", "advanced", "flag", "flags", "emit_default", "show_if", "check",
                                          "min", "max", "step", "unit", "decimals", "choices", "items", "base", "sep",
                                          "columns", "ext", "required", "placeholder", "match", "min_text", "ranges", "needs"}),
    "choice": ({"value", "label"}, {"flags", "help", "show_if", "needs"}),
    "column": ({"key", "label"}, {"type", "flag", "ext", "help", "default", "base", "sep", "ranges", "choices", "minus",
                                  "once", "every"}),
    "output": ({"pattern", "kind", "label"}, {"show_if", "key", "needs", "if_taken"}),
    "next": ({"text", "workflow"}, {"carry", "options", "same", "show_if", "needs"}),
    "example": ({"folder", "inputs"}, {"options", "test", "differs", "verified"}),
    "requires": ({"any", "message"}, set()),
    "display": ({"output", "as"}, {"colour_by", "iso", "values", "primary", "pick", "range", "cmap", "centre", "both_signs", "view",
                                    "opacity", "style", "colours", "layers"}),
}
FIELD = {"order": NUM, "min": NUM, "max": NUM, "step": NUM, "decimals": int, "base": int,
         "required": (bool, dict), "spherical": (bool, dict), "keywords": list, "same_atoms": list, "same": list, "once": bool, "every": bool, "structure": bool, "advanced": bool, "emit_default": bool, "ranges": bool,
         "inputs": list, "options": list, "outputs": list, "next": list, "requires": list, "ext": list,
         "choices": list, "items": list, "columns": list, "any": list, "display": list, "range": list,
         "iso": NUM, "centre": NUM, "primary": bool, "both_signs": bool, "sources": list, "made": bool,
         "opacity": NUM, "colours": dict, "layers": list,
         "flags": dict, "fixed": dict, "show_if": dict, "carry": dict, "example": dict, "differs": dict,
         "source_examples": dict}
# where the density comes from (an input with "sources"): the slot's file, or made from a molecule by DUSK or SALTED
SOURCES = {"file": "A wavefunction file", "dusk": "Calculate it now (DUSK)", "salted": "Predict it with a SALTED model"}
SOURCE_KEYS = ("source", "xyz", "salted_model", "dusk_method", "dusk_basis", "dusk_charge", "dusk_mult", "dusk_solvent")
SOURCE_HELP = {"file": "A wavefunction you calculated before with another program (ORCA, Gaussian, ...).",
               "dusk": "NoSpherA2 calculates the wavefunction of the molecule first, with its own SCF program DUSK; "
                       "seconds for small molecules. Choose method and basis set below.",
               "salted": "A machine-learning model predicts the density of the molecule in a fraction of a second. It "
                         "has no orbitals, so orbital-based results are not offered, and it is only as good as the "
                         "molecules it was trained on: check that with “Check a SALTED model against my molecule”."}
KIND_FIELD = {"example": {"inputs": dict, "options": dict}, "next": {"options": dict}}
AS = ("isosurface", "surface", "points", "table", "none")
DRAWN = ("isosurface", "surface", "points")
TOKEN = re.compile(r"\{(\w+)(?:\.(stem|name))?\}")
KEY = re.compile(r"[a-z_][a-z0-9_]*$")


class WorkflowError(ValueError):
    pass


def _type_name(want):
    if want is NUM:
        return "number"
    return " or ".join(t.__name__ for t in want) if isinstance(want, tuple) else want.__name__


def _fields(obj, kind, where):
    if not isinstance(obj, dict):
        raise WorkflowError(f"{where}: expected an object {{...}}, got {type(obj).__name__}")
    need, may = SPEC[kind]
    if missing := sorted(need - obj.keys()):
        raise WorkflowError(f"{where}: missing {', '.join(missing)}")
    if unknown := sorted(obj.keys() - need - may):
        raise WorkflowError(f"{where}: unknown field {', '.join(unknown)} (allowed: {', '.join(sorted(need | may))})")
    for k, v in obj.items():
        want = KIND_FIELD.get(kind, {}).get(k) or FIELD.get(k, str if k != "default" else object)
        if not isinstance(v, want) or (want is NUM and isinstance(v, bool)):
            raise WorkflowError(f"{where}: '{k}' must be a {_type_name(want)}, got {json.dumps(v)}")


def _templates(d):
    """Every flag-dict template string in a definition, with where it sits."""
    yield from (("fixed", t) for t in d.get("fixed", {}).values())
    for o in d.get("options", []):
        for c in [o, *o.get("choices", []), *o.get("items", [])]:
            yield from ((f"option '{o['key']}'", t) for t in c.get("flags", {}).values())


def default(o):
    if "default" in o:
        return o["default"]
    return {"bool": False, "int": o.get("min", 0), "float": o.get("min", 0.0), "text": "", "file": "",
            "choice": o["choices"][0]["value"] if o["type"] == "choice" else None}.get(o["type"], [])


def column_default(c):
    t = c.get("type", "text")
    return c.get("default", [] if t == "atoms" else c["choices"][0]["value"] if t == "choice" else "")


def source_slot(d):
    """The input whose density can come from elsewhere ("sources"), or None."""
    return next((i for i in d["inputs"] if "sources" in i), None)


def _expand(d, name):
    """A definition with a "sources" input gets the inputs and options of the sources (SOURCE_KEYS): the "Density from"
    choice, the molecule, the SALTED model, DUSK's method, basis set, charge and multiplicity. Returns a copy."""
    slot = source_slot(d) if isinstance(d.get("inputs"), list) and all(isinstance(i, dict) for i in d["inputs"]) else None
    if slot is None:
        return d
    keys = {x.get("key") for x in [*d["inputs"], *d.get("options", [])]}
    srcs = slot["sources"]
    if set(SOURCE_KEYS) <= keys:
        return d  # expanded before
    where = f"{name}: input '{slot.get('key')}'"
    if used := sorted(keys & set(SOURCE_KEYS)):
        raise WorkflowError(f"{where}: {', '.join(used)} are keys of the density sources; name yours differently")
    if not isinstance(srcs, list) or not srcs or len(set(srcs)) != len(srcs) or set(srcs) - set(SOURCES) - {"file"} or "file" in srcs:
        raise WorkflowError(f"{where}: sources is a list of 'dusk' and/or 'salted' (the file is always offered), not {json.dumps(srcs)}")
    if sum("sources" in i for i in d["inputs"]) > 1:
        raise WorkflowError(f"{name}: only one input can have sources")
    d, cond = copy.deepcopy(d), slot.get("show_if", {})
    at = next(n for n, i in enumerate(d["inputs"]) if "sources" in i)
    d["inputs"][at:at] = [
        {"key": "xyz", "label": "Molecule", "ext": [".xyz"], "required": True, "structure": True, "show_if": {"source": srcs},
         "missing": "Choose the molecule (an .xyz file) first.", "needs": "An .xyz file: the atoms and their positions in Å.",
         "help": "The molecule whose density is " + " or ".join(
             {"dusk": "calculated (DUSK)", "salted": "predicted (SALTED)"}[x] for x in srcs) + "."},
        *([{"key": "salted_model", "label": "SALTED model", "kind": "folder", "ext": [".salted"], "required": True,
            "show_if": {"source": "salted"}, "missing": "Choose the SALTED model: a folder of models or one .salted file.",
            "needs": "A folder of SALTED models or one .salted file; it must know every element of the molecule.",
            "help": "The trained model that predicts the density."}] if "salted" in srcs else [])]
    choices = [{"value": s, "label": SOURCES[s], "help": SOURCE_HELP[s]} for s in ([] if slot.get("made") else ["file"]) + srcs]
    for c in choices:
        if c["value"] == "salted":
            c["flags"] = {"-SALTED": "{salted_model}"}
    dusk = {"show_if": {"source": "dusk"}}
    d["options"] = [
        {"key": "source", "label": "Density from", "type": "choice", "default": choices[0]["value"], "choices": choices,
         "help": "Where the electron density for this task comes from.", **({"show_if": cond} if cond else {})},
        *([{"key": "dusk_method", "label": "Method", "type": "choice", "default": "r2scan", **dusk,
            "choices": [{"value": v, "label": t} for t, v in SRC.DUSK_METHODS],
            "help": "r2SCAN and PBE0 are good for densities; Hartree-Fock has no electron correlation and is the fastest."},
           {"key": "dusk_basis", "label": "Basis set", "type": "choice", "default": "def2-svp", **dusk,
            "choices": [{"value": v, "label": t} for t, v in SRC.DUSK_BASES],
            "help": "def2-SVP is quick and fine for a first look; def2-TZVP for numbers you publish (slower)."},
           {"key": "dusk_charge", "label": "Charge", "type": "int", "default": 0, "min": -10, "max": 10, **dusk,
            "help": "The molecule's total charge: 0 for a neutral molecule, -1 for an anion."},
           {"key": "dusk_mult", "label": "Multiplicity", "type": "int", "default": 1, "min": 1, "max": 9, **dusk,
            "help": "1 when all electrons are paired; 2 for a radical with one unpaired electron."},
           {"key": "dusk_solvent", "label": "Surroundings", "type": "choice", "default": "water" if d["group"] == "Refinement" else "none", **dusk,
            "choices": [{"value": v, "label": t} for t, v in SRC.DUSK_SOLVENTS],
            "help": "An implicit solvent (C-PCM) polarises the molecule, roughly as its neighbours in a crystal do; Water is the "
                    "strongest and the default for refinements. Takes about half as long again as the vacuum."}] if "dusk" in srcs else []),
        *d.get("options", [])]
    if "salted" in srcs:  # a prediction is only as good as the model's training: offer the check first
        d["next"] = [{"text": "Check how well the SALTED model knows this molecule", "workflow": "salted_check",
                      "carry": {"xyz": "xyz", "model": "salted_model"}, "show_if": {"source": "salted"}}, *d.get("next", [])]
    return d


def lacks(x, state):
    """x (an option, choice, check item, output or next entry) needs orbitals, and the density is a SALTED prediction."""
    return x.get("needs") == "orbitals" and state.get("source") == "salted"


def sourced(i, state):
    """The input is the source slot, and the density does not come from its file."""
    return "sources" in i and state.get("source", "file") != "file"


def effective(d, state, cwd=None):
    """The state with the source slot's path what the chosen source makes of it: the slot's file, the wavefunction DUSK
    writes (<cwd>/<source.dusk_name>.owf.fchk) or the molecule SALTED predicts the density of. Templates, outputs and the
    command use this path; the slot itself is then hidden and not checked."""
    slot, src = source_slot(d), state.get("source", "file")
    if slot is None or src == "file":
        return state
    xyz = state.get("xyz")
    if xyz and src == "dusk":
        xyz = str(SRC.dusk_wfn(xyz, state["dusk_method"], state["dusk_basis"], state["dusk_charge"], state["dusk_mult"], cwd,
                               state.get("dusk_solvent", "none")))
    return {**state, slot["key"]: xyz or ""}


def _check_example(ex, d, keys, inputs, at):
    _fields(ex, "example", at)
    if bad := [k for k in ex["inputs"] if k not in inputs] + [k for k in ex.get("options", {}) if k not in keys or k in inputs]:
        raise WorkflowError(f"{at} names unknown inputs/options {bad}")
    if ("test" in ex) == ("verified" in ex) or ("differs" in ex and "test" not in ex):
        raise WorkflowError(f"{at} needs either 'test' (a tests.toml case, with 'differs') or 'verified' "
                            "(one line on how it was checked)")
    opts = {o["key"]: o for o in d.get("options", [])}
    named = [*ex["inputs"].values(), *(v for k, v in ex.get("options", {}).items() if opts[k]["type"] == "file" and v)]
    named += [row[c["key"]] for k, v in ex.get("options", {}).items() if opts[k]["type"] == "rows"
              for row in v for c in opts[k]["columns"] if c.get("type") == "file" and row.get(c["key"])]
    if missing := [f for f in named if not (EXAMPLES / ex["folder"] / f).exists()]:
        raise WorkflowError(f"{at}: files missing from examples/{ex['folder']}: {missing}")


def validate(d, name="workflow"):
    """Raises WorkflowError with a message that names the file, the place and what is wrong. Returns the definition,
    with the inputs and options of its density sources added (see _expand)."""
    _fields(d, "workflow", name)
    d = _expand(d, name)
    w = f"{name} ({d['id']})"
    if d["group"] not in GROUPS:
        raise WorkflowError(f"{w}: group '{d['group']}' is not one of {', '.join(GROUPS)}")
    if "olex2" in d and d["olex2"] not in OL.ROUTINES:
        raise WorkflowError(f"{w}: olex2 is one of {', '.join(OL.ROUTINES)}, not '{d['olex2']}'")
    keys, inputs = {}, set()
    for n, i in enumerate(d["inputs"]):
        _fields(i, "input", f"{w}: inputs[{n}]")
        inputs.add(i["key"])
        keys.setdefault(i["key"], []).append("input")
        if i.get("kind", "file") not in ("file", "folder"):
            raise WorkflowError(f"{w}: input '{i['key']}': kind is 'file' or 'folder', not '{i['kind']}'")
        if i.get("kind", "file") == "file" and "ext" not in i:
            raise WorkflowError(f"{w}: input '{i['key']}': a file input needs 'ext'")
        if bad := [e for e in i.get("ext", []) if not str(e).startswith(".")]:
            raise WorkflowError(f"{w}: input '{i['key']}': extensions start with a dot, not {bad}")
    files = set(inputs)
    for n, o in enumerate(d.get("options", [])):
        at = f"{w}: options[{n}]"
        _fields(o, "option", at)
        at, t = f"{w}: option '{o['key']}'", o["type"]
        keys.setdefault(o["key"], []).append("option")
        if t not in TYPES:
            raise WorkflowError(f"{at}: type '{t}' is not one of {', '.join(TYPES)}")
        if t == "file":
            files.add(o["key"])
        for list_key, kind in (("choices", "choice"), ("items", "choice"), ("columns", "column")):
            for m, c in enumerate(o.get(list_key, [])):
                _fields(c, kind, f"{at}: {list_key}[{m}]")
        for m, c in enumerate(o.get("columns", [])):
            ct = c.get("type", "text")
            if ct not in COLUMN_TYPES:
                raise WorkflowError(f"{at}: columns[{m}]: type '{ct}' is not one of {', '.join(COLUMN_TYPES)}")
            if (ct == "choice") != bool(c.get("choices")):
                raise WorkflowError(f"{at}: columns[{m}]: 'choices' belong to (and are needed by) a choice column")
            for k, ch in enumerate(c.get("choices", [])):
                _fields(ch, "choice", f"{at}: columns[{m}]: choices[{k}]")
        if t in ("choice", "checks"):
            lk = "choices" if t == "choice" else "items"
            values = [c["value"] for c in o.get(lk, [])]
            if not values:
                raise WorkflowError(f"{at}: a {t} needs a non-empty '{lk}' list")
            if len(set(values)) != len(values):
                raise WorkflowError(f"{at}: {lk} values must be unique, got {values}")
            dv = default(o)
            if (t == "choice" and dv not in values) or (t == "checks" and not set(dv) <= set(values)):
                raise WorkflowError(f"{at}: default {json.dumps(dv)} is not among {values}")
        if t in ("int", "float"):
            dv = default(o)
            if not isinstance(dv, NUM) or isinstance(dv, bool) or (t == "int" and not isinstance(dv, int)):
                raise WorkflowError(f"{at}: default must be a{'n int' if t == 'int' else ' number'}, got {json.dumps(dv)}")
            if not o.get("min", dv) <= dv <= o.get("max", dv):
                raise WorkflowError(f"{at}: default {dv} is outside min/max")
        if t == "bool" and not ("flag" in o or "flags" in o):
            raise WorkflowError(f"{at}: a bool needs 'flag' or 'flags'")
        if t == "rows" and not o.get("columns"):
            raise WorkflowError(f"{at}: rows need 'columns'")
        if t in ("rows", "repeat") and "flag" not in o:
            raise WorkflowError(f"{at}: a {t} option needs 'flag'")
        for c in [o, *o.get("columns", [])]:
            if c.get("base", 0) not in (0, 1):
                raise WorkflowError(f"{at}: base is 0 or 1")
    if dup := [k for k, v in keys.items() if len(v) > 1]:
        raise WorkflowError(f"{w}: key used twice: {', '.join(dup)}")
    if bad := [k for k in keys if not KEY.match(k)]:
        raise WorkflowError(f"{w}: keys are lower_case words, not {bad}")
    used = set()
    for where, t in [*_templates(d), *((f"output '{o.get('pattern')}'", o.get("pattern", "")) for o in d["outputs"])]:
        for k, attr in TOKEN.findall(t):
            if k not in keys:
                raise WorkflowError(f"{w}: {where}: {{{k}}} names no input or option (have {', '.join(keys)})")
            if attr and k not in files:
                raise WorkflowError(f"{w}: {where}: {{{k}.{attr}}} works only for files")
            used.add(k)
    for f in [*d.get("fixed", {}), *(f for _, f in _flags_of(d))]:
        if not f.startswith("-"):
            raise WorkflowError(f"{w}: '{f}' is not a flag (flags start with '-')")

    editors = {i["key"]: i.get("editor") for i in d["inputs"]}

    def check(cond, where, me=None):
        for k, v in cond.items():
            if k not in keys or k == me:
                raise WorkflowError(f"{w}: {where}: show_if names '{k}', which is no other input or option")
            if isinstance(v, dict) and not (set(v) == {"ext"} and isinstance(v["ext"], list) and k in files
                                            or set(v) == {"keyword"} and isinstance(v["keyword"], str) and editors.get(k) == "xcw"):
                raise WorkflowError(f"{w}: {where}: a condition object is {{\"ext\": [...]}} on a file or {{\"keyword\": ...}} on "
                                    f"XCW settings, not {json.dumps(v)} on '{k}'")
    for o in d.get("options", []):
        if "check" in o and o["check"] not in CHECKS:
            raise WorkflowError(f"{w}: option '{o['key']}': check '{o['check']}' is not one of {', '.join(CHECKS)}")
    for i in d["inputs"]:
        if "stage" in i and i["stage"] not in STAGES:
            raise WorkflowError(f"{w}: input '{i['key']}': stage '{i['stage']}' is not one of {', '.join(STAGES)}")
    for x in [*d["inputs"], *d.get("options", [])]:
        check(x.get("show_if", {}), f"'{x['key']}'", x["key"])
        if isinstance(x.get("required"), dict):
            check(x["required"], f"'{x['key']}': required", x["key"])
        if isinstance(x.get("spherical"), dict):
            check(x["spherical"], f"'{x['key']}': spherical", x["key"])
        for c in x.get("choices", []):
            check(c.get("show_if", {}), f"'{x['key']}': choice '{c['value']}'")
    if bad := [k for k in d.get("same_atoms", []) if k not in inputs]:
        raise WorkflowError(f"{w}: same_atoms: {bad} are no inputs")
    slot = source_slot(d)
    for o in d.get("options", []):
        if o["type"] in ("int", "float", "text", "file", "atoms") and "flag" not in o and o["key"] not in used \
                and "olex2" not in d and not (slot and o["key"] in SOURCE_KEYS):  # Olex2's and DUSK's go into their input files
            raise WorkflowError(f"{w}: option '{o['key']}' has no flag and no template uses it, so it would do nothing")
    marked = [(f"'{o['key']}'", o) for o in d.get("options", [])] + \
        [(f"'{o['key']}': {c['value']}", c) for o in d.get("options", []) for c in o.get("choices", []) + o.get("items", [])] + \
        [(f"outputs[{n}]", o) for n, o in enumerate(d["outputs"])] + [(f"next[{n}]", x) for n, x in enumerate(d.get("next", []))]
    for where, x in marked:
        if "needs" in x and (x["needs"] != "orbitals" or not slot or "salted" not in slot["sources"]):
            raise WorkflowError(f"{w}: {where}: needs is 'orbitals', and only in a task whose density can come from "
                                f"SALTED, not {json.dumps(x['needs'])}")
    for n, o in enumerate(d["outputs"]):
        _fields(o, "output", f"{w}: outputs[{n}]")
        if bad := [k for k in o.get("show_if", {}) if k not in keys]:
            raise WorkflowError(f"{w}: outputs[{n}]: show_if names unknown {bad}")
        check(o.get("show_if", {}), f"outputs[{n}]")
    for n, r in enumerate(d.get("requires", [])):
        _fields(r, "requires", f"{w}: requires[{n}]")
        if bad := [k for k in r["any"] if k not in keys]:
            raise WorkflowError(f"{w}: requires[{n}]: unknown {bad}")
    for n, x in enumerate(d.get("next", [])):
        _fields(x, "next", f"{w}: next[{n}]")
        if bad := [s for s in x.get("carry", {}).values() if s not in inputs and not s.startswith("output:")]:
            raise WorkflowError(f"{w}: next[{n}]: carry sources {bad} are neither inputs nor 'output:<kind>'")
        check(x.get("show_if", {}), f"next[{n}]")
    out_keys = [o["key"] for o in d["outputs"] if "key" in o]
    if len(set(out_keys)) != len(out_keys):
        raise WorkflowError(f"{w}: output keys must be unique, got {out_keys}")
    for n, e in enumerate(d.get("display", [])):
        at = f"{w}: display[{n}]"
        _fields(e, "display", at)
        try:  # how it is drawn: fields of the first layer on the entry itself, every layer in "layers"
            ls = partials(e.get("layers"), {k: e[k] for k in ("opacity", "style", "colours") if k in e})
        except ValueError as x:
            raise WorkflowError(f"{at}: {x}")
        named = [e["output"], *([e["colour_by"]] if "colour_by" in e else []), *([e["values"].split(":")[0]] if "values" in e else []),
                 *(l["colour_by"] for l in ls if l.get("colour_by"))]
        if bad := [k for k in named if k not in out_keys]:
            raise WorkflowError(f"{at}: {bad} names no output key (have {out_keys})")
        if e["as"] not in AS:
            raise WorkflowError(f"{at}: 'as' is one of {', '.join(AS)}, not '{e['as']}'")
        if e["as"] == "isosurface" and (bad := sorted({"range", "cmap"} & set(e))):
            raise WorkflowError(f"{at}: {bad} is for 'as': surface (an isosurface of a cube has the viewer's colour scale)")
        if e["as"] == "surface" and any(l.get("colour_by") for l in ls):
            raise WorkflowError(f"{at}: a layer's colour_by is for 'as': isosurface (a surface brings its own values)")
        if "values" in e and ":" not in e["values"]:
            raise WorkflowError(f"{at}: values is '<output key>:<column>'")
        if len(e.get("range", [0, 0])) != 2 or any(not isinstance(v, NUM) and not re.fullmatch(r"-?\{\w+\}", str(v)) for v in e.get("range", [])):
            raise WorkflowError(f"{at}: range is [low, high], numbers or '{{option}}' / '-{{option}}'")
        if bad := [k for k, _ in TOKEN.findall(e.get("pick", "") + " ".join(map(str, e.get("range", [])))) if k not in keys]:
            raise WorkflowError(f"{at}: {bad} names no input or option")
        if "pick" in e and e["pick"] not in ("first", "last", "all") and not TOKEN.search(e["pick"]):
            raise WorkflowError(f"{at}: pick is first, last, all or a file name with {{key}}s")
    if sum(bool(e.get("primary")) for e in d.get("display", [])) > 1:
        raise WorkflowError(f"{w}: only one display entry can be primary")
    if (sf := d.get("structure_from")) and sf != "none" and sf not in inputs:
        raise WorkflowError(f"{w}: structure_from is an input key or 'none', not '{sf}'")
    if ex := d.get("example"):
        _check_example(ex, d, keys, inputs, f"{w}: example")
    for src, ex in d.get("source_examples", {}).items():
        at = f"{w}: source_examples '{src}'"
        if not slot or src not in slot["sources"]:
            raise WorkflowError(f"{at}: the task offers no such source")
        _check_example(ex, d, keys, inputs, at)
        if "source" in ex.get("options", {}) or "salted_model" in ex["inputs"]:
            raise WorkflowError(f"{at}: the source is the key, and the SALTED model comes from NoSpherA2's tests")
    return d


def _flags_of(d):
    for i in d["inputs"]:
        if "flag" in i:
            yield "input", i["flag"]
    for o in d.get("options", []):
        if "flag" in o:
            yield "option", o["flag"]
        for c in [o, *o.get("choices", []), *o.get("items", [])]:
            yield from (("option", f) for f in c.get("flags", {}))
        yield from (("column", c["flag"]) for c in o.get("columns", []) if "flag" in c)


def workflow_flags(d) -> set[str]:
    """Every flag a definition can emit, for checking against flags.json."""
    return {f for _, f in _flags_of(d)} | set(d.get("fixed", {}))


def load_workflows(folder=WORKFLOWS):
    """All definitions, validated (each alone, then the cross-references of 'next'), ordered by 'order'."""
    defs = []
    for p in sorted(Path(folder).glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise WorkflowError(f"{p.name}: not valid JSON: {e}") from None
        d = validate(d, p.name)
        if d["id"] != p.stem:
            raise WorkflowError(f"{p.name}: id '{d['id']}' must match the file name")
        defs.append(d)
    by_id = {d["id"]: d for d in defs}
    for d in defs:
        for x in d.get("next", []):
            target = by_id.get(x["workflow"])
            if not target:
                raise WorkflowError(f"{d['id']}.json: next goes to unknown workflow '{x['workflow']}'")
            if bad := carry_problems(d, x, target):
                raise WorkflowError(f"{d['id']}.json: next to '{x['workflow']}': {bad[0]}")
    return sorted(defs, key=lambda d: d["order"])


def output_exts(d, o):
    """The extensions an output's file can have ('.{table}' gives one per choice); None when the pattern does not say."""
    m = re.search(r"\.(\{(\w+)\}|\w+)$", o["pattern"])
    if not m:
        return None
    opt = next((x for x in d.get("options", []) if x["key"] == m[2]), None)
    if m[2]:
        return ["." + c["value"] for c in opt["choices"]] if opt and opt["type"] == "choice" else None
    return ["." + m[1]]


def carry_problems(d, x, target):
    """What is wrong with a 'next' entry against its target: unknown inputs or options, a carried file the target
    input cannot take (no extension in common), an option value the target does not have."""
    tin, out = {i["key"]: i for i in target["inputs"]}, []
    topt = {o["key"]: o for o in target.get("options", [])}
    mine = {i["key"]: i for i in d["inputs"]}
    for k, src in x.get("carry", {}).items():
        if k not in tin:
            out.append(f"carries into unknown input '{k}'")
            continue
        if src.startswith("output:"):
            kind = src.split(":")[1]
            outs = [o for o in d["outputs"] if o["kind"] == kind]
            exts = {e for o in outs for e in (output_exts(d, o) or [])}
            if not outs:
                out.append(f"'{src}': this workflow declares no output of kind {kind}")
            elif exts and not {e.lower() for e in exts} & {e.lower() for e in tin[k].get("ext", [])}:
                out.append(f"'{src}' ({', '.join(sorted(exts))}) cannot go into '{k}' ({', '.join(tin[k].get('ext', []))})")
        elif (mine[src].get("kind") == "folder") != (tin[k].get("kind") == "folder") or \
                not {e.lower() for e in mine[src].get("ext", [])} & {e.lower() for e in tin[k].get("ext", [])} and tin[k].get("kind") != "folder":
            out.append(f"input '{src}' ({', '.join(mine[src].get('ext', []))}) cannot go into '{k}' ({', '.join(tin[k].get('ext', []))})")
    for k, v in x.get("options", {}).items():
        if k not in topt:
            out.append(f"sets unknown option '{k}'")
        elif topt[k]["type"] == "choice" and v not in [c["value"] for c in topt[k]["choices"]]:
            out.append(f"option '{k}' has no choice {json.dumps(v)}")
    types = {o["key"]: o["type"] for o in d.get("options", [])}
    out += [f"'same' names '{k}', which is not an option of one type in both tasks" for k in x.get("same", ())
            if k not in topt or topt[k]["type"] != types.get(k)]
    if not out:  # with its defaults and the options set here, the target must show every input carried into it
        st = {**{o["key"]: default(o) for o in target.get("options", [])}, **x.get("options", {}),
              **{k: "carried" + (tin[k].get("ext") or [""])[0] for k in x.get("carry", {})}}
        out += [f"carries into '{k}', which the target hides; set the option that shows it under 'options'"
                for k in x.get("carry", {}) if not visible(target, tin[k], st)]
    return out


# ---- from state to command line -------------------------------------------------------------

@functools.lru_cache(maxsize=32)
def _settings_of(path, stamp):
    from nosgui.xcw import read_settings
    return read_settings(path)


def settings_have(path, keyword):
    """The XCW settings file at path sets keyword (read once per version of the file; one that cannot be read, maybe
    half written, is read again next time)."""
    try:
        st = Path(path).stat()
        return bool(_settings_of(str(path), (st.st_mtime_ns, st.st_size)).get(keyword))
    except (OSError, ValueError):
        return False


@functools.lru_cache(maxsize=32)
def _atom_note(wfn, cif, stamps):
    from nosgui.checks import atom_count_note
    return atom_count_note(wfn, cif)


def atom_count_warning(d, state):
    """Before Run of a table from a wavefunction: a warning (not a problem) when its atom count, read from a cheap header,
    differs from the CIF's asymmetric unit; None otherwise. Read once per version of the two files."""
    if d["id"] not in ("tsc_hkl", "tsc_dmin", "tsc_salted", "tsc_rifit", "tsc_iam") or not state.get("cif"):
        return None
    # DUSK: its molecule; the IAM table has no wavefunction at all
    wfn = state.get("xyz") if source_slot(d) and state.get("source", "file") != "file" else state.get("wfn", state.get("xyz"))
    try:
        return wfn and _atom_note(str(wfn), str(state["cif"]), tuple(os.stat(p).st_mtime_ns for p in (wfn, state["cif"])))
    except OSError:
        return None


def input_warning(d, state, atoms_of=lambda path: None):
    """Before Run: a warning (not a problem) when a file cannot be what its slot asks for (empty, a CIF without a cell) or
    inputs that belong together do not: the same file twice, two files whose results get one name, different molecules
    ("same_atoms"), or a .fchk without the spherical shells the task needs, or two atoms of an .xyz sit in one place;
    None otherwise. atoms_of(path): a file's Structure, None while it is being read (asked again), or the error."""
    from nosgui.checks import close_atoms, file_doubt, orbital_head
    from nosgui.structure import same_atoms
    given = {i["key"]: i for i in d["inputs"] if state.get(i["key"]) and visible(d, i, state) and not sourced(i, state)
             and i.get("kind") != "folder"}
    if msg := next(filter(None, (check(state[k]) for k in given for check in (file_doubt, close_atoms))), None):
        return msg
    full = lambda k: os.path.normcase(os.path.abspath(state[k]))
    for a, b in itertools.combinations(given, 2):
        if full(a) == full(b):
            return f"“{given[a]['label']}” and “{given[b]['label']}” are the same file."
    outs = {}
    for o in shown_outputs(d, state):
        if (first := outs.setdefault(output_name(o, d, state), o)) is not o:
            return (f"“{first['label']}” and “{o['label']}” both get the name {output_name(o, d, state)}, so only the second is "
                    "kept. To have both, rename one of the input files.")
    for k, i in given.items():
        if (s := i.get("spherical")) and (s is True or holds(d, s, state)) and (orbital_head(state[k]) or {}).get("cartesian"):
            return (f"{Path(state[k]).name} has Cartesian d or f shells, and this needs spherical "
                    "ones: it will probably fail. Use the .gbw or .molden of the same calculation.")
    first = None
    for k in d.get("same_atoms", []):
        if k not in given:
            continue
        s = atoms_of(state[k])
        if s is None or isinstance(s, Exception):
            return None  # one at a time: a .gbw is read by the library; an unreadable file is said elsewhere
        if first is None:
            first = k, s
        elif len(first[1].z) != len(s.z) or (same_atoms(first[1], s) < 0).any():
            return (f"“{given[first[0]]['label']}” and “{given[k]['label']}” do not hold the same atoms at the same places: "
                    "check that both are the same molecule.")
    return None


def xcw_overwrites(d, cwd):
    """Beside Run of an XCW fit: a warning (not a problem: a restart runs there on purpose) when its folder holds the files
    of an earlier fit; "" otherwise."""
    if d["id"] != "xcw" or not cwd or next(Path(cwd).glob("NA2_*"), None) is None:
        return ""
    return ("This folder holds the results of an earlier fit (NA2_ files). Run writes over its log and every λ step that has the same "
            "λ: to keep them, choose another working folder under Advanced.")


def cube_overwrites(d, state, cwd):
    """Beside Run of a cube conversion: a warning when it writes over a cube older than its source, so not one made from it."""
    if d["id"] != "cube_tools" or state.get("task") not in ("binary", "text") or not cwd or not state.get("cube"):
        return ""
    old = Path(cwd) / output_name(expected_outputs(d, state)[0], d, state)
    try:
        return f"{old.name} exists and will be replaced." if old.stat().st_mtime < Path(state["cube"]).stat().st_mtime else ""
    except OSError:
        return ""


def _xcw_start_check(path, d, state):
    from nosgui.structure import load_structure
    from nosgui.xcw import start_problem
    if settings_have(state.get("settings"), "grown"):
        model = None  # NoSpherA2 orders a grown model as the CIF's atoms, then the xyz's others: only the file is checked
    else:
        try:
            model = load_structure(state["cif"]) if state.get("cif") else None
        except (OSError, ValueError, KeyError, IndexError):
            model = None
    return start_problem(path, state.get("settings"), model)


def _xcw_start_target(path, state, cwd):
    from nosgui.xcw import start_target
    return start_target(state["settings"], cwd)


# input "stage": a file the job needs under another name in its folder, copied there when the job starts
# (runner.Runner.start): (where it goes, why the chosen file cannot be used or None)
STAGES = {"xcw_start": (_xcw_start_target, _xcw_start_check)}


def _xcw_fit_check(value, d, state):
    """CASCI and excited-state fits keep the closed-shell RHF of lambda 0 and scan no gaussian_halt (XCW_wrapper's
    run_casci / run_excited refuse both, but only after the whole setup)."""
    if value == "casci":
        n, m = state["casci_electrons"], state["casci_orbitals"]
        if n > 2 * m:
            return f"“Active electrons”: {m} active orbital{'s' * (m > 1)} hold at most {2 * m} electrons, not {n}."
        if n % 2:
            return f"“Active electrons”: a closed shell needs an even number, not {n}."
    if value in (None, "orbitals") or not state.get("settings"):
        return None
    try:
        st = Path(state["settings"]).stat()
        s = _settings_of(str(state["settings"]), (st.st_mtime_ns, st.st_size))
    except (OSError, ValueError):
        return None  # the settings slot reports its own problem
    what = {"casci": "A CASCI fit", "excited": "An excited-state fit"}.get(value, "This fit")
    if s.get("gaussian_halt"):
        return f"{what} cannot run with “Suggest where to stop” (gaussian_halt) in the settings: untick it there."
    if s.get("method", "rhf") != "rhf" or int(s.get("mult", 1)) != 1:
        return f"{what} needs a closed shell: Hartree-Fock type rhf and multiplicity 1 in the settings."
    return None


def _index_range_check(value, d, state):
    n = [int(x) for x in value.split()]
    if bad := next((x for x, lo, hi in zip("hkl", n[::2], n[1::2]) if lo > hi), None):
        return f"“Index range h k l”: the smallest {bad} comes before the largest, for example -3 3, not 3 -3."


def _cif_parts_check(value, d, state):
    """The parts of each fragment row against the CIF they are parts of: NoSpherA2 blames the CIF when none matches."""
    from nosgui.checks import cif_parts
    for r, row in enumerate(value, 1):
        text = row["parts"].strip()
        if not re.fullmatch(r"-?\d+([.,]-?\d+)*", text):
            return f"Row {r}: give the parts as numbers joined by a comma, such as 0,1, not {text}."
        if text.startswith("-"):  # the library takes it for the next option
            return f"Row {r}: a negative part cannot come first: write 0,{text}."
        cif = row.get("cif") or state.get("cif")
        if (there := cif_parts(cif) if cif else None) is None:
            continue
        if missing := [p for p in map(int, re.split("[.,]", text)) if p and p not in there]:
            return (f"Row {r}: part {missing[0]} is not in {Path(cif).name} "
                    f"({'parts there: ' + ', '.join(map(str, there)) if there else 'it has no disorder parts, only 0'}).")


def _orbital_check(value, d, state):
    """One number beyond the last orbital fails the whole run, the other maps included."""
    from nosgui.checks import orbital_head
    wfn = state.get("wfn")
    head = orbital_head(wfn)
    n = head and head["alpha"] + head["beta"]
    if n and (bad := next((x for x in value if x.isdigit() and int(x) > n), None)):
        return f"There is no orbital {bad}: {Path(wfn).name} has {n}" + (
            f", {head['alpha']} alpha and then {head['beta']} beta." if head["beta"] else ".")


def _nbo_label_check(value, d, state):
    """NoSpherA2 skips a label it does not know with a line in its log."""
    atom = r"([A-Z][a-z]?)(\d+)"
    for tok in value.split(","):
        if m := re.fullmatch(f"{atom}[:-]{atom}", tok):
            (a, i), (b, j) = sorted(((m[1], int(m[2])), (m[3], int(m[4]))), key=lambda x: x[1])
            return f"{tok}: name the type of orbital first, for example BD:{a}{i}-{b}{j} for the bond."


def _other_atom_check(value, d, state):
    if value and value == state.get("atom1"):
        return "“First atom” and “Second atom” are the same atom: choose two different ones."


def _other_fragment_check(value, d, state):
    if both := set(value or ()) & set(state.get("a") or ()):
        n = len(both)
        return f"“Fragment A” and “Fragment B” share {n} atom{'s' * (n > 1)}: an atom can be in one of them only."


# option "check": why the chosen value cannot run with the other inputs, or None
CHECKS = {"xcw_fit": _xcw_fit_check, "index_range": _index_range_check, "cif_parts": _cif_parts_check, "orbital_numbers": _orbital_check,
          "nbo_labels": _nbo_label_check, "other_atom": _other_atom_check, "other_fragment": _other_fragment_check}


def stage_files(d, state, cwd):
    """[(source, target)] of the staged inputs the run uses; target is a function the runner calls when the job
    starts, so a settings file edited while the job waits still gives the name NoSpherA2 will read."""
    return [(str(state[i["key"]]), functools.partial(STAGES[i["stage"]][0], state[i["key"]], dict(state), cwd))
            for i in d["inputs"] if "stage" in i and state.get(i["key"]) and visible(d, i, state)]


def matches(value, want):
    """show_if test: true = any non-empty value; a list = one of them; a list value (checks) = contains;
    {"ext": [...]} = a file with one of these extensions; {"keyword": k} = XCW settings that set k."""
    if want is True:
        return bool(value)
    if isinstance(want, dict):
        return bool(value) and (settings_have(value, want["keyword"]) if "keyword" in want else ext_ok(want["ext"], value))
    wants = want if isinstance(want, list) else [want]
    return any(w in value for w in wants) if isinstance(value, list) else value in wants


def holds(d, cond, state):
    """Every condition holds, and every input or option it names is itself shown."""
    items = {x["key"]: x for x in [*d["inputs"], *d.get("options", [])]}
    return all(matches(state.get(k), v) and visible(d, items[k], state) for k, v in cond.items())


def visible(d, o, state):
    return holds(d, o.get("show_if", {}), state) and not lacks(o, state)


def required(d, x, state):
    r = x.get("required")
    return visible(d, x, state) and (holds(d, r, state) if isinstance(r, dict) else bool(r))


def at_default(o, v):
    if o["type"] in ("int", "float", "text", "choice"):
        return not o.get("emit_default") and v == default(o)
    return not v


def path_text(p, cwd):
    p = Path(p)
    try:
        return str(p.resolve().relative_to(Path(cwd).resolve())) if cwd else str(p)
    except ValueError:
        return str(p)


def atom_numbers(o, v):
    """0-based indices as the flag wants them: shifted by `base`, runs of 3+ as a-b where `ranges` allows."""
    nums, out, b = sorted(set(v)) if o.get("ranges") else list(v), [], o.get("base", 0)
    while nums:
        n = 1
        while o.get("ranges") and n < len(nums) and nums[n] == nums[0] + n:
            n += 1
        out.append(f"{nums[0] + b}-{nums[n - 1] + b}" if n >= 3 else str(nums[0] + b))
        n = n if n >= 3 else 1
        nums = nums[n:]
    return o.get("sep", ",").join(out)


def atoms_text(v, labels=()):
    """What the user sees: structure labels (C1, O3), or 1-based numbers without a structure and for a label two atoms have."""
    return ", ".join(labels[i] if i < len(labels) and labels.count(labels[i]) == 1 else str(i + 1) for i in v)


def parse_atoms(text, labels=(), most=None):
    """'C1, O3', '1,3' or '2-4' -> (0-based indices, the tokens that are no atom)."""
    by_label, lower = {}, {}
    for n, s in enumerate(labels):
        by_label.setdefault(s, []).append(n)
        lower.setdefault(s.lower(), []).append(n)
    out, bad = [], []

    def one(s):
        if hit := by_label.get(s) or lower.get(s.lower()):
            return hit[0] if len(hit) == 1 else None  # two atoms have this label (not_atoms says so)
        m = re.fullmatch(r"([A-Za-z]{0,2})(\d+)", s)
        if m and int(m[2]) >= 1 and not (labels and (m[1] or int(m[2]) > len(labels))):
            return int(m[2]) - 1
    for tok in (t for t in re.split(r"[,\s;]+", text) if t):
        ends = [one(s) for s in tok.split("-", 1)] if re.fullmatch(r"[^-]+-[^-]+", tok) and tok not in by_label else [one(tok)]
        if None in ends:
            bad.append(tok)
        else:
            out += [i for i in range(min(ends), max(ends) + 1) if i not in out]
    return out, bad


def not_atoms(o, bad, labels):
    """The sentence for tokens parse_atoms refused."""
    twice = next((s for s in bad if sum(s.lower() == x.lower() for x in labels) > 1), None)
    if twice:
        nums = [str(n + 1) for n, x in enumerate(labels) if x.lower() == twice.lower()]
        return f"“{o['label']}”: {len(nums)} atoms are called {twice}. Pick the atom in 3D, or type its number ({' or '.join(nums)})."
    return f"“{o['label']}”: {', '.join(bad)} is not an atom (type labels like C1, or numbers counted from 1)."


def value_text(o, v):
    t = o["type"]
    if t == "float":
        return f"{v:g}"
    if t == "atoms":
        return atom_numbers(o, v)
    if t == "repeat":  # build_argv repeats the flag per ';'; numbers typed from 1 are shifted to a flag's `base`
        return ";".join(str(int(x) - 1 + o["base"]) if "base" in o and x.isdigit() else x for x in v)
    return str(v)


def render(template, d, state, cwd):
    """'{wfn} [{res} {radius}]' -> arguments: each word of the template is one argument (a value never splits
    it, whatever it contains), a [...] group is dropped when all its values are defaults, an empty word is left out."""
    opts = {o["key"]: o for o in d.get("options", [])}

    def idle(k):
        return at_default(opts[k], state.get(k)) if k in opts else not state.get(k)

    def fill(m):
        k, attr = m[1], m[2]
        v = state.get(k)
        if k not in opts or opts[k]["type"] == "file":
            return getattr(Path(v), attr) if attr and v else path_text(v, cwd) if v else ""
        return value_text(opts[k], v)
    template = re.sub(r"\[([^\]]*)\]", lambda m: "" if all(idle(k) for k, _ in TOKEN.findall(m[1])) else m[1], template)
    return [a for w in template.split() if (a := TOKEN.sub(fill, w))]


def cell_text(c, v, cwd):
    t = c.get("type", "text")
    if t == "file":
        return path_text(v, cwd)
    s = atom_numbers(c, v) if t == "atoms" else str(v).strip()
    # a flag whose list a leading '-' would end takes the minus as this prefix (-mtc_charge: n1 is -1)
    return c["minus"] + s[1:] if "minus" in c and s.startswith("-") else s


def chosen_for(d, state, cwd=None):
    """{flag: argument list, or value text for typed values (split shell-style, ';' repeats)} for forms.build_argv.
    Paths and template values are lists so that nothing in them (#, spaces, quotes) is ever re-split."""
    out = {}

    def put(flags):
        out.update({f: render(t, d, state, cwd) for f, t in flags.items()})
    for i in d["inputs"]:
        if "flag" in i and state.get(i["key"]) and visible(d, i, state):
            out[i["flag"]] = [path_text(state[i["key"]], cwd)]
    put(d.get("fixed", {}))
    for o in d.get("options", []):
        v, t = state.get(o["key"], default(o)), o["type"]
        if not visible(d, o, state) or at_default(o, v):
            continue
        if t == "bool":
            put(o.get("flags") or {o["flag"]: ""})
        elif t == "choice":
            c = next(c for c in o["choices"] if c["value"] == v)
            if holds(d, c.get("show_if", {}), state) and not lacks(c, state):
                put(c.get("flags", {}))
        elif t == "checks":
            for it in o["items"]:
                if it["value"] in v and not lacks(it, state):
                    put(it.get("flags", {}))
        elif t == "rows":
            main, per = [], {}
            for row in v:
                for c in o["columns"]:
                    (per.setdefault(c["flag"], []) if "flag" in c else main).append(cell_text(c, row[c["key"]], cwd))
            out[o["flag"]] = main
            out.update(per)
        elif t == "file":
            if "flag" in o:  # without one it is only used where a template names it
                out[o["flag"]] = [path_text(v, cwd)]
        elif "flag" in o:
            out[o["flag"]] = value_text(o, v)
    return out


def ext_ok(exts, path):
    return any(str(path).lower().endswith(e.lower()) for e in exts)


def file_problem(label, exts, path, folder=False):
    p = Path(path)
    if folder:  # a folder slot with extensions takes such a file too (a SALTED model: a folder or one .salted file)
        from nosgui.checks import holds_file
        if p.is_dir() and exts and not holds_file(p, exts):
            return f"The folder {p.name} for “{label}” holds no {' or '.join(exts)} file."
        if p.is_dir() or (exts and p.is_file() and ext_ok(exts, p)):
            return None
        return f"{p.name} for “{label}” is neither a folder nor a {', '.join(exts)} file." if exts and p.exists() else \
            f"The folder {p.name} for “{label}” does not exist (any more)."
    if not p.is_file():
        return f"{p.name} for “{label}” does not exist (any more)."
    if not ext_ok(exts, p):
        return f"{p.name} is a {p.suffix or 'extension-less'} file; “{label}” takes {', '.join(exts)}."


def model_folder(path):
    """The folder with the SALTED models when a published set's top folder is given (<set>/model). NoSpherA2 finds them from
    the top too, but only from here does it take the models of the structure's class first (<set>/model/organometallic)."""
    m = Path(path) / "model"
    return str(m if any(m.glob("*.salted")) and not any(Path(path).glob("*.salted")) else path)


def input_problem(i, path):
    msg = file_problem(i["label"], i.get("ext", []), path, i.get("kind") == "folder")
    suffix = Path(path).suffix.lower()
    # the reason a refused kind of file cannot be used, when the slot's note names it ("A .wfn file cannot be used")
    return f"{msg} {i['needs']}" if msg and suffix and re.search(re.escape(suffix) + r"\b", i.get("needs", "").lower()) \
        and Path(path).is_file() else msg


def unmet(d, cond, state):
    """Why a condition fails, in words (for a choice that does not fit the files given)."""
    items = {x["key"]: x for x in [*d["inputs"], *d.get("options", [])]}
    for k, v in cond.items():
        if isinstance(v, dict) and not matches(state.get(k), v):
            return f"“{v['keyword']}” in the {items[k]['label']}" if "keyword" in v else f"a {' or '.join(v['ext'])} file as “{items[k]['label']}”"
    return "other settings"


def empty(v):
    return v in (None, [], "") or (isinstance(v, str) and not v.strip())


def row_problem(o, v):
    for r, row in enumerate(v, 1):
        for c in o["columns"]:
            cell, t = row.get(c["key"]), c.get("type", "text")
            if empty(cell):
                return f"Fill in every cell of “{o['label']}”, or remove the empty row."
            try:
                {"int": int, "float": float}.get(t, str)(cell)
            except ValueError:
                return f"“{o['label']}”, row {r}: “{c['label']}” must be a {'whole ' if t == 'int' else ''}number, not {cell}."
            if t == "file" and (msg := file_problem(c["label"], c.get("ext") or [""], cell)):
                return f"“{o['label']}”, row {r}: {msg}"


def problems_for(d, state, errors=None):
    """Plain sentences, in the order the user meets them; empty means Run is allowed."""
    out = []
    for i in d["inputs"]:
        p = state.get(i["key"])
        if not visible(d, i, state) or sourced(i, state):
            continue
        if not p:
            if required(d, i, state):
                out.append(i.get("missing") or f"Choose the {i['label'].lower()} {'folder' if i.get('kind') == 'folder' else 'file'} first.")
        elif msg := input_problem(i, p):
            out.append(msg)
        elif "stage" in i and (msg := STAGES[i["stage"]][1](p, d, state)):
            out.append(msg)
    for o in d.get("options", []):
        v = state.get(o["key"], default(o))
        if not visible(d, o, state):
            continue
        if (errors or {}).get(o["key"]):
            out.append(errors[o["key"]])
        elif required(d, o, state) and empty(v):
            out.append(f"Fill in “{o['label']}”{' under Advanced settings' * bool(o.get('advanced'))}.")
        elif o["type"] == "file" and v and (msg := file_problem(o["label"], o.get("ext") or [""], v)):
            out.append(msg)
        elif o["type"] == "rows" and (msg := row_problem(o, v)):
            out.append(msg)
        elif o["type"] == "atoms" and o.get("max") and len(v) > o["max"]:
            out.append(f"“{o['label']}”: pick at most {o['max']} atom{'s' * (o['max'] > 1)}.")
        elif o["type"] == "choice" and (c := next((c for c in o["choices"] if c["value"] == v), None)) \
                and not holds(d, c.get("show_if", {}), state):
            out.append(f"“{c['label']}” needs {unmet(d, c['show_if'], state)}.")
        elif o["type"] == "choice" and c and lacks(c, state):
            out.append(f"“{c['label']}” needs orbitals, which a density predicted by SALTED does not have.")
        elif "check" in o and (msg := CHECKS[o["check"]](v, d, state)):
            out.append(msg)
    items ={x["key"]: x for x in [*d["inputs"], *d.get("options", [])]}
    def given(k):  # ticked items a SALTED density cannot have do not count
        v = state.get(k)
        if items[k].get("type") == "checks" and isinstance(v, list):
            return any(not lacks(it, state) for it in items[k]["items"] if it["value"] in v)
        return bool(v)
    for r in d.get("requires", []):
        shown = [k for k in r["any"] if visible(d, items[k], state)]
        if shown and not any(given(k) for k in shown):
            out.append(r["message"])
    return out


def output_name(o, d, state):
    """The output's file name (a glob where the pattern has '*'); <key> for an input not given yet."""
    files = {i["key"] for i in d["inputs"]} | {x["key"] for x in d.get("options", []) if x["type"] == "file"}
    opts = {x["key"]: x for x in d.get("options", [])}
    return TOKEN.sub(lambda m: (getattr(Path(state[m[1]]), m[2] or "name") if m[1] in files else value_text(opts[m[1]], state[m[1]]))
                     if state.get(m[1]) not in (None, "", []) else f"<{m[1]}>", o["pattern"])


def shown_outputs(d, state):
    """The outputs of this state; one whose file name an earlier one has goes by its "if_taken", if it has that."""
    outs, names = [], set()
    for o in d["outputs"]:
        if holds(d, o.get("show_if", {}), state) and not lacks(o, state):
            if "if_taken" in o and os.path.normcase(output_name(o, d, state)) in names:  # Windows: Orca_rho.cube is orca_rho.cube
                o = {**o, "pattern": o["if_taken"]}
            names.add(os.path.normcase(output_name(o, d, state)))
            outs.append(o)
    return outs


def expected_outputs(d, state):
    """The outputs a run makes: of two with one file name (two inputs called alike) the later, which is written last."""
    return list({output_name(o, d, state): o for o in shown_outputs(d, state)}.values())


def declared(d, state, path):
    """The declared output (shown in this state) a produced file is, or None."""
    return next((o for o in expected_outputs(d, state) if fnmatch.fnmatch(Path(path).name, output_name(o, d, state))), None)


MANY = {"MO": "Orbital", "IBO": "Intrinsic bond orbital", "NBO": "Bond orbital", "NLMO": "Localised orbital"}


def output_label(decl, o, state=None, atoms=()):
    """The declared output's words for the file o; where its pattern stands for many files, which of them this is
    (atoms: the labels of the structure's atoms)."""
    from nosgui.checks import orbital_name
    if decl is None:
        return o.get("label") or o["kind"]
    if "O_*" in decl["pattern"] and (name := orbital_name(o["path"], (state or {}).get("wfn"))):
        return name
    m = re.search(r"_(MO|IBO|NBO|NLMO|HDEF)_(\d+)$", Path(o["path"]).stem)
    if m and f"}}_{m[1]}_*." in decl["pattern"]:  # HDEF and MO files count from 0
        n = int(m[2])
        return f"{MANY[m[1]]} {n + (m[1] == 'MO')}" if m[1] in MANY else f"Deformation of {atoms[n] if n < len(atoms) else f'atom {n + 1}'}"
    return o["label"] if re.search(r"\}_(eli|PIO|NOCV)_\*", decl["pattern"]) or o.get("kind") == "bond_profile" else decl["label"]


def display_plan_for(d, state, outputs):
    """The definition's "display" list resolved against the files a run made (see WorkflowPanel.display_plan)."""
    from nosgui.results import natural
    outs = {o["key"]: o for o in expected_outputs(d, state) if "key" in o}

    def files(key, pick="first"):
        if key not in outs:
            return []
        pat = output_name(outs[key] if pick in ("first", "last", "all") else {"pattern": pick}, d, state)
        hits = sorted((o for o in outputs if fnmatch.fnmatch(Path(o["path"]).name, pat)), key=lambda o: natural(Path(o["path"]).name))
        return hits if pick == "all" else hits[-1:] if pick == "last" else hits[:1]

    def number(v):  # "-{colour_max}" -> -0.015
        return v if isinstance(v, NUM) else -float(state[v[2:-1]]) if v.startswith("-") else float(state[v[1:-1]])
    plan, seen = [], set()
    for e in d.get("display", []):
        for f in files(e["output"], e.get("pick", "first")):
            if (str(f["path"]), e["as"]) in seen:
                continue
            seen.add((str(f["path"]), e["as"]))
            item = {"key": e["output"], "path": str(f["path"]), "as": e["as"], "label": outs[e["output"]]["label"],
                    "primary": bool(e.get("primary")), "output": f}
            item.update({k: e[k] for k in ("iso", "cmap", "centre", "both_signs", "view", "opacity", "style", "colours") if k in e})
            if "layers" in e:  # a layer coloured by another output: by its file, or plain when the run made none
                item["layers"] = [{k: v for k, v in l.items() if k != "colour_by"}
                                  | ({"colour_by": str(c[0]["path"])} if (c := files(l.get("colour_by"))) else {}) for l in e["layers"]]
            if "range" in e:
                item["range"] = [number(v) for v in e["range"]]
            if "colour_by" in e and (c := files(e["colour_by"])):
                item["colour_by"] = str(c[0]["path"])
            if "values" in e and (v := files(e["values"].split(":")[0])):
                item["values"] = {"path": str(v[0]["path"]), "column": e["values"].split(":", 1)[1]}
            plan.append(item)
    drawn = [p for p in plan if p["as"] in DRAWN]
    first = next((p for p in drawn if p["primary"]), drawn[0] if drawn else None)
    for p in plan:
        p["primary"] = p is first
    return plan


@functools.lru_cache(4)
def _cif_problem(path, routine, stamp):
    return OL.cif_problem(path, routine)


def job_cif(path):
    """The CIF a crystal .job file names ("cif <file>", relative to the job), or None."""
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            if (w := line.split(maxsplit=1)) and w[0].lower() == "cif" and len(w) > 1:
                return str(Path(path).parent / w[1].strip())
    except OSError:
        return None


def structure_for(d, state):
    """The file the 3D view should show for this task: the first shown structure input that is set, else the input
    named by "structure_from" (a .job: the CIF it names); None when there is none. A file its slot refuses (wrong
    extension) is none: the slot says what is wrong, the view does not try to read it."""
    shown = [i for i in d["inputs"] if state.get(i["key"]) and visible(d, i, state) and not sourced(i, state)
             and (i.get("kind") == "folder" or ext_ok(i["ext"], state[i["key"]]))]
    p = next((state[i["key"]] for i in shown if i.get("structure")
              and not ("olex2" in d and i["key"] == "xyz")), None)  # there every round writes its own molecule
    if p is None and d.get("structure_from", "none") != "none":
        p = next((state[i["key"]] for i in shown if i["key"] == d["structure_from"]), None)
    if p and str(p).lower().endswith(".ins"):  # a structure still to be solved
        return None
    return job_cif(p) if p and str(p).lower().endswith(".job") else p and str(p)


def carried(src, outputs):
    """A carry source 'output:<kind>' (the first of that kind), 'output:<kind>:last' or 'output:<kind>:<glob>'
    (the last in file-name order, e.g. the final lambda step); '' when nothing fits."""
    _, kind, *pick = src.split(":", 2)
    paths = [o["path"] for o in outputs if o["kind"] == kind]
    if not pick:
        return paths[0] if paths else ""
    paths = sorted((p for p in paths if pick[0] == "last" or fnmatch.fnmatch(Path(p).name, pick[0])), key=lambda p: Path(p).name)
    return paths[-1] if paths else ""


def command_line(argv):
    return subprocess.list2cmdline(["NoSpherA2", *argv]) if os.name == "nt" else shlex.join(["NoSpherA2", *argv])


@functools.cache
def _definitions():
    return {d["id"]: d for d in load_workflows()}


def next_missing(x, carry):
    """Labels of the target's required inputs that a carry (WorkflowPanel.carry) leaves empty, for "then add: ...";
    None when one of them was meant to be carried: this run has nothing to give, so the suggestion is not offered."""
    t = _definitions().get(x["workflow"])
    if not t:
        return []
    st = {**{o["key"]: default(o) for o in t.get("options", [])}, **carry["options"], **carry["inputs"]}
    missing = [i for i in t["inputs"] if required(t, i, st) and not st.get(i["key"]) and not sourced(i, st)]
    return None if any(i["key"] in x.get("carry", {}) for i in missing) else [i["label"].lower() for i in missing]


# ---- the panel --------------------------------------------------------------------------------

class Elided(QtWidgets.QLabel):
    """A path with the start elided, so the file name always shows; full path in the tooltip."""
    def __init__(self, text=""):
        super().__init__()
        self.full = text
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(40)
        self.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)

    def set_full(self, text):
        self.full = text
        self.setToolTip(text)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        self.setText(self.fontMetrics().elidedText(self.full, QtCore.Qt.ElideLeft, max(self.width(), 40)))


class StepSummary(QtWidgets.QPushButton):
    """A folded step's one line, cut with an ellipsis to the width it gets; the arrow always shows."""
    INDENT = 46  # the style sheet's margin and padding, which the text does not get

    def __init__(self):
        super().__init__(objectName="stepSummary", flat=True, visible=False)
        self.full = ""

    def set_full(self, text):
        self.full = text
        self.setToolTip(f"{text}\nClick to show this step again")
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        fm = self.fontMetrics()
        room = max(self.width() - self.INDENT - fm.horizontalAdvance("   ▸"), 40)
        self.setText(fm.elidedText(self.full, QtCore.Qt.ElideRight, room) + "   ▸")


class NextButton(QtWidgets.QPushButton):
    """A "What next?" step, cut with an ellipsis where it is too narrow (its tooltip has it whole)."""
    def paintEvent(self, e):
        o = QtWidgets.QStyleOptionButton()
        self.initStyleOption(o)
        o.text = o.fontMetrics.elidedText(o.text, QtCore.Qt.ElideRight, self.width() - 22)  # padding and border
        QtWidgets.QStylePainter(self).drawControl(QtWidgets.QStyle.CE_PushButton, o)


class Slot(QtWidgets.QFrame):
    """One input file (or folder): label, name, Browse…, a state line and the requirement note. Takes drops."""
    def __init__(self, spec, panel):
        super().__init__(objectName="inputSlot", acceptDrops=True)
        self.spec, self.panel = spec, panel
        self.folder = spec.get("kind") == "folder"
        self.what = "folder" if self.folder else "file"
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        lay = QtWidgets.QGridLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setVerticalSpacing(2)
        self.title = QtWidgets.QLabel(objectName="slotTitle")
        self.name = Elided()
        self.name.setObjectName("slotFile")
        self.browse = QtWidgets.QPushButton("Browse…", objectName="browseButton")
        self.browse.setAccessibleName(f"Browse for the {spec['label'].lower()} {self.what}")
        self.browse.clicked.connect(self._browse)
        self.icon = QtWidgets.QLabel(objectName="slotIcon")
        self.state = QtWidgets.QLabel(objectName="slotState", wordWrap=True)
        lay.addWidget(self.title, 0, 0, 1, 2)
        lay.addWidget(self.name, 1, 0)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.browse)
        self.edit = None
        if spec.get("editor"):
            self.edit = QtWidgets.QPushButton("Edit…", objectName="editButton", visible=False)
            self.edit.setAccessibleName(f"Edit the {spec['label'].lower()}")
            self.edit.setToolTip("Make or change this file in an editor.")
            self.edit.clicked.connect(lambda: panel.editRequested.emit(spec["key"], spec["editor"]))
            buttons.addWidget(self.edit)
        self.view, self.note = None, ""
        if spec["key"] == "xyz":  # the density source's molecule: the host shows it while the 3D view has a structure
            self.view = QtWidgets.QPushButton("From 3D view", objectName="viewMoleculeButton", visible=False)
            self.view.setToolTip("Writes the molecule shown in the 3D view (the selected atoms, or a crystal's whole "
                                 "molecule) as an .xyz file into the working folder and uses it here.")
            self.view.clicked.connect(panel.viewMoleculeRequested)
            buttons.addWidget(self.view)
        lay.addLayout(buttons, 1, 1)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.icon, 0, QtCore.Qt.AlignTop)
        row.addWidget(self.state, 1)
        lay.addLayout(row, 2, 0, 1, 2)
        lay.setColumnStretch(0, 1)
        if spec.get("needs"):
            needs = QtWidgets.QLabel(spec["needs"], objectName="slotNeeds", wordWrap=True)
            lay.addWidget(needs, 3, 0, 1, 2)
        help_ = spec.get("help", "")
        self.setToolTip(help_)
        self.setAccessibleName(f"{spec['label']} {self.what}")
        self.setAccessibleDescription(help_)

    def show_state(self, path, problem, needed, doubt=None):
        """doubt: the file is taken, but is probably not what it should be."""
        self.title.setText(f"<b>{self.spec['label']}</b>" + ("" if needed else " <i>(optional)</i>"))
        self.name.set_full(str(path) if path else f"No {self.what} yet")
        kind = "problem" if problem else "warning" if doubt else "ok" if path else "empty"
        self.setProperty("state", kind)
        icon = {"problem": QtWidgets.QStyle.SP_MessageBoxWarning, "warning": QtWidgets.QStyle.SP_MessageBoxWarning, "ok": QtWidgets.QStyle.SP_DialogApplyButton}.get(kind)
        self.icon.setPixmap(self.style().standardIcon(icon).pixmap(16, 16) if icon else QtGui.QPixmap())
        self.icon.setVisible(bool(icon))
        self.state.setText(problem or doubt or ((self.note or "Ready.") if path else f"Drop a {self.what} here or use Browse…"))
        self.style().polish(self)

    def _browse(self):
        start = self.panel.files.get(self.spec["key"]) or str(self.panel.cwd() or self.panel.home)
        if self.folder and self.spec.get("ext"):  # a folder, or one file of these extensions
            exts = " ".join(f"*{e}" for e in self.spec["ext"])
            menu = QtWidgets.QMenu(self)
            menu.addAction("A &folder…", lambda: self._chosen(QtWidgets.QFileDialog.getExistingDirectory(self, self.spec["label"], start)))
            menu.addAction(f"One &file ({exts})…", lambda: self._chosen(QtWidgets.QFileDialog.getOpenFileName(
                self, self.spec["label"], start, f"{self.spec['label']} ({exts});;All files (*)")[0]))
            return menu.exec(self.browse.mapToGlobal(QtCore.QPoint(0, self.browse.height())))
        if self.folder:
            path = QtWidgets.QFileDialog.getExistingDirectory(self, self.spec["label"], start)
        else:
            exts = " ".join(f"*{e}" for e in self.spec["ext"])
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, self.spec["label"], start, f"{self.spec['label']} ({exts});;All files (*)")
        self._chosen(path)

    def _chosen(self, path):
        if path:
            self.panel.set_input(self.spec["key"], path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            # a single file no other shown place takes stays here: the slot then says what it wants
            t = input_problem(self.spec, paths[0]) and self.panel.takes(paths[0])
            if len(paths) > 1 or t and (t[1] or self.panel.slots[t[0][0]].isVisibleTo(self.panel)):
                self.panel.drop_files(paths)
            else:
                self.panel.set_input(self.spec["key"], paths[0])
            e.acceptProposedAction()


def _help_button(label, text):
    b = QtWidgets.QToolButton(text="?", objectName="helpButton", autoRaise=True)
    b.setToolTip(text)
    b.setWhatsThis(text)
    b.setAccessibleName(f"Help for {label}")
    b.setAccessibleDescription(text)
    b.clicked.connect(lambda: QtWidgets.QToolTip.showText(b.mapToGlobal(QtCore.QPoint(0, b.height())), text, b))
    return b


def _disclosure(text, name):
    b = QtWidgets.QToolButton(text=text, objectName=name, checkable=True, autoRaise=True)
    b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
    b.setArrowType(QtCore.Qt.RightArrow)
    b.toggled.connect(lambda on: b.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow))
    return b


BUSY = ("queued", "running")
JOB_WORDS = {"queued": "Queued", "running": "Running…", "cancelled": "Cancelled"}
OUTPUT_ROWS = 6  # more produced files than this fold under "n more files"


class Values(dict):
    """The panel's option values. Callable because values() is the host API while values[key] is older use."""
    def __call__(self):
        return dict(self)


def _ago(seconds):
    s = int(seconds)
    return "just now" if s < 5 else f"{s} s ago" if s < 60 else f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago"


class WorkflowPanel(QtWidgets.QWidget):
    runRequested = QtCore.Signal(dict)
    inputChanged = QtCore.Signal(str, str)
    pickRequested = QtCore.Signal(str)        # the option whose "Pick in 3D" was pressed, "" to end picking
    pickedChanged = QtCore.Signal()           # picked_atoms() changed
    nextRequested = QtCore.Signal(dict)       # {"target", "inputs", "options"}: target panel's apply_carry
    cancelRequested = QtCore.Signal()         # "Cancel" while this panel's job is queued or running
    structureRequested = QtCore.Signal(object)  # the task's structure file, or None (see structure())
    backRequested = QtCore.Signal()
    home = ""  # where file dialogs start before the task has a file (the host: its project folder)
    record = None  # the run record of the job step 4 shows (the host sets it before show_results)
    showRequested = QtCore.Signal(dict)
    adjustRequested = QtCore.Signal(dict)     # an output drawn in 3D whose isovalue, colours, opacity the user wants
    editRequested = QtCore.Signal(str, str)   # input key, editor name ("xcw")
    exampleRequested = QtCore.Signal()        # before the example is loaded: the host may prepare examples_root
    logRequested = QtCore.Signal()            # "Show log" after a failed run
    presetChanged = QtCore.Signal(str)        # current_preset() or ""
    viewMoleculeRequested = QtCore.Signal()   # "From 3D view" on the molecule slot

    def __init__(self, workflow, parent=None, examples_root=None):
        super().__init__(parent, acceptDrops=True)
        self.wf = workflow
        self.opts = {o["key"]: o for o in workflow.get("options", [])}
        self.files = {i["key"]: "" for i in workflow["inputs"]}
        self.values = Values({k: default(o) for k, o in self.opts.items()})
        self._preset, self._preset_values, self._emitted = None, dict(self.values), None  # see _sync_preset
        self.preset_combo, self._presets = None, {}
        self.errors, self.setters, self.rows, self.tables = {}, {}, {}, {}
        self.picking, self.pick_row, self.outputs = None, None, []
        self.pick_buttons, self._picked_seen = {}, []
        self.job, self.job_info, self.fraction, self.started = "idle", "", None, 0.0  # see set_job_state
        self.run_state, self.offered, self._structure, self._batch = None, [], None, False
        self.finished = None  # time of the last successful run while nothing changed since
        self._clock = QtCore.QTimer(self, interval=10_000, timeout=self._changed)  # keeps "Finished 12 s ago" true
        self._tick = QtCore.QTimer(self, interval=1000, timeout=self._changed)  # the running time
        self.labels, self.labels_of, self.examples_root, self.blocked_reason = [], None, examples_root, None
        self.atoms_of = lambda path: None  # the host's reader of a file's atoms, for input_warning
        self.checks, self.reused, self._source_seen = {}, False, "file"  # check boxes per item; see _emit_run, _fit_source
        self.mol_own, self._cifmol = False, (None, None)  # see cif_mode, cif_molecule
        self._fitted, self._cif_run, self._example = {}, None, None  # see _fit_source, _stale_table, _sync_preset
        self._places_seen = None  # the inputs shown in step 1, see _changed
        self.scroll = scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        body = QtWidgets.QWidget(objectName="workflowPanel")
        scroll.setWidget(body)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.lay = QtWidgets.QVBoxLayout(body)
        self.lay.setSpacing(10)
        self._header()
        self.steps = []
        self._inputs(self._step(1, "Inputs"))
        self._settings(self._step(2, "Settings"))
        self._run(self._step(3, "Run"))
        self._results(self._step(4, "Results"))
        self.lay.addStretch()
        for k, v in self.values.items():
            self.set_option(k, v)
        self._changed()
        self._restore_last()

    # -- layout
    def _header(self):
        back = QtWidgets.QToolButton(text="‹ All tasks", objectName="backButton", autoRaise=True)
        back.setAccessibleName("Back to all tasks")
        back.clicked.connect(self.backRequested)
        title = QtWidgets.QLabel(self.wf["title"], objectName="workflowTitle", wordWrap=True)
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.4)
        f.setBold(True)
        title.setFont(f)
        when = QtWidgets.QLabel(self.wf["when"], objectName="workflowWhen", wordWrap=True)
        for w in (back, title, when):
            self.lay.addWidget(w, 0, QtCore.Qt.AlignLeft if w is back else QtCore.Qt.Alignment())
        self.example_btn = None
        if "example" in self.wf:
            ex = self.example_btn = QtWidgets.QPushButton("Try with example data", objectName="exampleButton")
            ex.setToolTip("Copies a small bundled example into a new temporary folder and fills in the inputs.")
            ex.clicked.connect(self._try_example)
            self.lay.addWidget(ex, 0, QtCore.Qt.AlignLeft)

    def _step(self, n, title):
        head = QtWidgets.QWidget(objectName="stepHeader")
        h = QtWidgets.QHBoxLayout(head)
        h.setContentsMargins(0, 8, 0, 0)
        badge = QtWidgets.QLabel(str(n), objectName="stepBadge", alignment=QtCore.Qt.AlignCenter)
        badge.setFixedSize(26, 26)
        label = QtWidgets.QLabel(f"<b>{title}</b>", objectName="stepTitle")
        status = QtWidgets.QLabel(objectName="stepStatus")
        h.addWidget(badge)
        h.addWidget(label, 1)
        h.addWidget(status)
        box = QtWidgets.QWidget(objectName="stepBody")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(34, 0, 0, 0)
        summary = StepSummary()  # a collapsed step, one line
        summary.setStyleSheet("text-align: left; padding: 2px 4px; margin-left: 30px;")
        summary.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        summary.clicked.connect(lambda: (box.show(), summary.hide()))
        self.lay.addWidget(head)
        self.lay.addWidget(summary)
        self.lay.addWidget(box)
        self.steps.append((head, badge, label, status, n, title, box, summary))
        return v

    def _inputs(self, v):
        self.slots = {}
        if source_slot(self.wf):
            self._source_box(v)
        for i in self.wf["inputs"]:
            if i["key"] == "xyz" and self._cif_task():
                self.mol_cif = QtWidgets.QCheckBox("Take the molecule from the CIF, rebuilt on every Run", objectName="moleculeFromCif")
                self.mol_cif.setToolTip("Untick to give a molecule file (.xyz) of your own instead.")
                self.mol_cif.toggled.connect(lambda on: (setattr(self, "mol_own", not on), self._touched(), self._changed()))
                self.mol_line = QtWidgets.QLabel(objectName="cifMolecule", wordWrap=True)
                self.mol_line.setTextFormat(QtCore.Qt.PlainText)
                v.addWidget(self.mol_cif)
                v.addWidget(self.mol_line)
            self.slots[i["key"]] = Slot(i, self)
            v.addWidget(self.slots[i["key"]])
            if i["key"] == "xyz" and "dusk_method" in self.opts:
                self._dusk_box(v)
        self.drop_note = QtWidgets.QLabel(objectName="dropNote", wordWrap=True, visible=False)
        v.addWidget(self.drop_note)

    def _source_box(self, v):
        """“Density from”: one radio button per source, at the top of step 1."""
        o = self.opts["source"]
        box = QtWidgets.QGroupBox("Density from", objectName="option_source")
        box.setAccessibleName("Density from")
        col = QtWidgets.QVBoxLayout(box)
        col.setSpacing(2)
        buttons = {}
        for c in o["choices"]:
            b = buttons[c["value"]] = QtWidgets.QRadioButton(c["label"], objectName=f"source_{c['value']}")
            b.setToolTip(c["help"])
            b.toggled.connect(lambda on, val=c["value"]: on and self._set("source", val))
            col.addWidget(b)

        def set_(val):
            for b in buttons.values():
                b.blockSignals(True)
            buttons[val].setChecked(True)
            for b in buttons.values():
                b.blockSignals(False)
        self.setters["source"], self.rows["source"] = set_, (None, box, QtWidgets.QLabel())
        v.addWidget(box)

    def _dusk_box(self, v):
        """DUSK's method and basis set, charge and multiplicity on one line, then the solvent, under the molecule."""
        box = QtWidgets.QWidget(objectName="duskBox")
        grid = QtWidgets.QGridLayout(box)
        grid.setContentsMargins(8, 0, 0, 4)
        at = {"dusk_method": (0, 0, 3), "dusk_basis": (1, 0, 3), "dusk_charge": (2, 0, 1), "dusk_mult": (2, 2, 1),
              "dusk_solvent": (3, 0, 3)}
        for key, (r, c, span) in at.items():
            o, row = self.opts[key], QtWidgets.QHBoxLayout()
            self.setters[key] = self._control(o, row)
            w = row.itemAt(0).widget()
            w.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)  # fits the 380 px panel
            w.setMinimumWidth(50)
            grid.addWidget(QtWidgets.QLabel(o["label"], objectName="optionLabel", buddy=w), r, c)
            grid.addLayout(row, r, c + 1, 1, span)
            self.rows[key] = (None, box, QtWidgets.QLabel())
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        v.addWidget(box)

    def _form(self):
        f = QtWidgets.QFormLayout()
        f.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        return f

    def _settings(self, v):
        own = [o for o in self.opts.values() if not (source_slot(self.wf) and o["key"] in SOURCE_KEYS)]  # the source's are in step 1
        common = [o for o in own if not o.get("advanced")]
        advanced = [o for o in own if o.get("advanced")]
        self.common_form, self.adv_form = self._form(), self._form()
        if self.opts:
            self._preset_row(v)
        v.addLayout(self.common_form)
        if not common:
            v.addWidget(QtWidgets.QLabel("Nothing to choose here: the defaults are right for this task.", wordWrap=True))
        for o in common:
            self._option_row(self.common_form, o)
        self.adv_toggle = _disclosure("&Advanced settings", "advancedToggle")
        v.addWidget(self.adv_toggle, 0, QtCore.Qt.AlignLeft)
        adv = QtWidgets.QWidget(objectName="advancedBox", visible=False)
        adv.setLayout(self.adv_form)
        self.adv_form.setContentsMargins(0, 0, 0, 0)
        self.adv_toggle.toggled.connect(adv.setVisible)
        v.addWidget(adv)
        for o in advanced:
            self._option_row(self.adv_form, o)
        self.folder = QtWidgets.QLineEdit(objectName="folderEdit")
        self.folder.setAccessibleName("Working folder")
        self.folder.textChanged.connect(lambda _: self._changed())
        pick = QtWidgets.QPushButton("Browse…", objectName="browseButton")
        pick.setAccessibleName("Browse for the working folder")
        pick.clicked.connect(self._pick_folder)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(pick)
        row.addWidget(_help_button("Working folder", "Where NoSpherA2 runs and writes its files and its log. "
                                   "Empty means the folder of the first input file."))
        self.adv_form.addRow("Working folder", row)

    def _preset_row(self, v):
        row = QtWidgets.QWidget(objectName="presetRow")
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 4)
        h.setSpacing(3)  # at the default 380 px "Default settings" needs the room the gaps took
        combo = self.preset_combo = QtWidgets.QComboBox(objectName="presetCombo")
        combo.setAccessibleName("Settings preset")
        combo.setAccessibleDescription("Settings saved under a name; choosing one sets the options below.")
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(6)
        combo.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        combo.activated.connect(lambda n: self._choose(combo.itemData(n)))
        label = QtWidgets.QLabel("Se&ttings:", buddy=combo)
        save = QtWidgets.QPushButton("Save as…", objectName="presetSave")
        save.setAccessibleName("Save these settings as a preset")
        save.setToolTip("Save the settings below under a name, to use them again or share them.")
        save.clicked.connect(self._save_dialog)
        more = QtWidgets.QToolButton(text="⋯", objectName="presetMenu", popupMode=QtWidgets.QToolButton.InstantPopup)
        more.setAccessibleName("More preset actions")
        more.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")  # the arrow made it too wide at 380 px
        more.setFixedWidth(24)
        more.setToolTip("Rename, delete, export, import; reset to defaults")
        menu = QtWidgets.QMenu(more)
        rename = menu.addAction("&Rename…", self._rename_dialog)
        delete = menu.addAction("&Delete", self._delete_dialog)
        menu.addSeparator()
        menu.addAction("&Export…", self._export_dialog)
        menu.addAction("&Import…", self._import_dialog)
        menu.addSeparator()
        menu.addAction("Reset to &defaults", self.apply_preset)
        menu.aboutToShow.connect(lambda: [a.setEnabled(bool(self._preset and not self._presets[self._preset]["builtin"]))
                                          for a in (rename, delete)])
        more.setMenu(menu)
        h.addWidget(label)
        h.addWidget(combo, 1)
        h.addWidget(save)
        h.addWidget(more)
        v.addWidget(row)
        self.preset_note = QtWidgets.QLabel(objectName="presetNote", wordWrap=True, visible=False)
        self.preset_note.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)  # the Reset link takes Tab
        self.preset_note.linkActivated.connect(lambda _: self.apply_preset())
        v.addWidget(self.preset_note)
        self._fill_presets()

    def _fill_presets(self):
        c, self._presets = self.preset_combo, {p["name"]: p for p in P.list_presets(self.wf["id"])}
        with QtCore.QSignalBlocker(c):
            c.clear()
            c.addItem("Default settings", "")
            c.setItemData(0, "NoSpherA2's own defaults", QtCore.Qt.ToolTipRole)
            last = None
            for p in self._presets.values():
                if p["builtin"] != last:
                    c.insertSeparator(c.count())
                    last = p["builtin"]
                c.addItem(p["name"], p["name"])
                c.setItemData(c.count() - 1, ("Built in. " if p["builtin"] else "") + p.get("note", ""), QtCore.Qt.ToolTipRole)
        self._note(self.preset_note.text())  # names preset files that could not be read

    def _option_row(self, form, o):
        key, t, label = o["key"], o["type"], o["label"]
        subs = o.get("choices", []) + o.get("items", []) + o.get("columns", [])
        help_ = o.get("help", "") + "".join(f"\n• {c['label']}: {c['help']}" for c in subs if c.get("help"))
        field = QtWidgets.QWidget(objectName="optionField")
        col = QtWidgets.QVBoxLayout(field)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        row = QtWidgets.QHBoxLayout()
        col.addLayout(row)
        set_ = self._control(o, row)
        row.addWidget(_help_button(o["label"], help_.strip() or o["label"]), 0, QtCore.Qt.AlignTop)
        err = QtWidgets.QLabel(objectName="optionError", wordWrap=True, visible=False)
        col.addWidget(err)
        self.setters[key] = set_
        if t == "bool":
            form.addRow(field)
        elif t == "rows":  # a table needs the full width: its label goes above it
            field.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Maximum)
            name = QtWidgets.QLabel(label, objectName="optionLabel", wordWrap=True)
            name.setToolTip(o.get("help", ""))
            col.insertWidget(0, name)
            form.addRow(field)
        else:
            name = QtWidgets.QLabel(label, objectName="optionLabel", wordWrap=True)
            name.setToolTip(o.get("help", ""))
            form.addRow(name, field)
        self.rows[key] = (form, field, err)

    def _pick_button(self, acc, key):
        b = self.pick_buttons[key] = QtWidgets.QPushButton("Pick in 3D", objectName="pickButton", checkable=True)
        b.setAccessibleName(f"Pick atoms for {acc} in the 3D view")
        b.setToolTip("Click atoms in the 3D view: a click adds an atom, a second one takes it out. Press the button again when done.")
        b.clicked.connect(lambda on: self._pick(key) if on else self.pickRequested.emit(""))
        return b

    def _control(self, o, row):
        """Builds the control for one option into row; returns a setter that shows a value without signalling."""
        key, t = o["key"], o["type"]
        tip, acc = o.get("help", ""), o["label"]

        def name(w):
            w.setObjectName(f"option_{key}")
            w.setAccessibleName(acc)
            w.setToolTip(tip)
            return w
        if t == "bool":
            w = name(QtWidgets.QCheckBox(o["label"]))
            w.toggled.connect(lambda on: self._set(key, on))
            row.addWidget(w, 1)
            return w.setChecked
        if t in ("int", "float"):
            w = name(QtWidgets.QSpinBox() if t == "int" else DecimalSpinBox())
            if t == "float":
                step = o.get("step", 0.1)
                w.setLocale(QtCore.QLocale.c())  # the same decimal point as the command line
                w.setDecimals(o.get("decimals", max(len(f"{step:g}".partition(".")[2]), len(f"{default(o):g}".partition(".")[2]), 1)))
            w.setRange(o.get("min", -10**9), o.get("max", 10**9))
            w.setSingleStep(o.get("step", 1 if t == "int" else 0.1))
            if o.get("unit"):
                w.setSuffix(" " + o["unit"])
            w.setSpecialValueText(o.get("min_text", ""))
            w.valueChanged.connect(lambda x: self._set(key, x))
            row.addWidget(w, 1)
            return w.setValue
        if t == "choice":
            w = name(QtWidgets.QComboBox())
            w.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(8)
            for n, c in enumerate(o["choices"]):
                w.addItem(c["label"], c["value"])
                w.setItemData(n, c.get("help", ""), QtCore.Qt.ToolTipRole)
            w.currentIndexChanged.connect(lambda n: self._set(key, w.itemData(n)))
            row.addWidget(w, 1)
            return lambda v: w.setCurrentIndex(w.findData(v))
        if t == "checks":
            box = QtWidgets.QWidget(objectName=f"option_{key}")
            box.setAccessibleName(acc)
            grid = QtWidgets.QVBoxLayout(box)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(2)
            checks = self.checks[key] = {}
            for it in o["items"]:
                c = QtWidgets.QCheckBox(it["label"], toolTip=it.get("help", ""))
                c.setAccessibleName(it["label"])
                c.toggled.connect(lambda _: self._set(key, [v for v, b in checks.items() if b.isChecked()]))
                checks[it["value"]] = c
                grid.addWidget(c)
            row.addWidget(box, 1)
            return lambda vs: [c.setChecked(v in vs) for v, c in checks.items()]
        if t == "rows":
            return self._rows_control(o, row, name)
        w = name(QtWidgets.QLineEdit(placeholderText=o.get("placeholder", "")))
        w.textChanged.connect(lambda s: self._parse(o, s))
        row.addWidget(w, 1)
        if t == "file":
            b = QtWidgets.QPushButton("Browse…", objectName="browseButton")
            b.setAccessibleName(f"Browse for {acc}")
            exts = " ".join(f"*{e}" for e in o.get("ext", []))
            b.clicked.connect(lambda: (p := QtWidgets.QFileDialog.getOpenFileName(
                self, acc, str(self.cwd() or self.home), f"{acc} ({exts or '*'});;All files (*)")[0]) and w.setText(p))
            row.addWidget(b)
        if t == "atoms":
            row.addWidget(self._pick_button(acc, key))
            return lambda v: w.setText(atoms_text(v, self.labels))
        return lambda v: w.setText(value_text(o, v).replace(";", " ") if t == "repeat" else str(v))

    def _rows_control(self, o, row, name):
        key, cols = o["key"], o["columns"]
        table = self.tables[key] = name(QtWidgets.QTableWidget(0, len(cols)))
        table.setHorizontalHeaderLabels([c["label"] for c in cols])
        head = table.horizontalHeader()
        for n, c in enumerate(cols):
            table.horizontalHeaderItem(n).setToolTip(c.get("help", ""))
            wide = c.get("type") in ("file", "atoms", "choice")  # a drop-down sized to its text pushed the last column out
            head.setSectionResizeMode(n, QtWidgets.QHeaderView.Stretch if wide else QtWidgets.QHeaderView.ResizeToContents)
        if not any(c.get("type") in ("file", "atoms") for c in cols):
            head.setStretchLastSection(True)
        table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        table.setTextElideMode(QtCore.Qt.ElideLeft)  # the file name, not the drive, stays visible
        table.verticalHeader().setVisible(False)
        table.setTabKeyNavigation(False)  # Tab leaves the table, arrows move inside
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        busy = []

        def file_item(path):
            item = QtWidgets.QTableWidgetItem(Path(path).name if path else "double-click to choose")
            item.setData(QtCore.Qt.UserRole, path)
            item.setToolTip(path or "Double-click to choose the file.")
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
            return item

        def fit():  # every row visible up to ten, then it scrolls
            n = min(max(table.rowCount(), 2), 10)
            table.setFixedHeight(head.sizeHint().height() + n * table.verticalHeader().defaultSectionSize() + 2 * table.frameWidth() + 2)

        def read():
            out, bad = [], []
            for r in range(table.rowCount()):
                cells = {}
                for n, c in enumerate(cols):
                    t = c.get("type", "text")
                    if t == "choice":
                        cells[c["key"]] = table.cellWidget(r, n).currentData()
                        continue
                    item = table.item(r, n)
                    text = (item.data(QtCore.Qt.UserRole) if t == "file" else item.text()) if item else ""
                    if t == "atoms":
                        cells[c["key"]], b = parse_atoms(text, self.labels)
                        bad += b
                    else:
                        cells[c["key"]] = text.strip()
                out.append(cells)
            self.errors[key] = not_atoms(o, bad, self.labels) if bad else None
            return out

        def typed(editor):  # set_atom_labels reads such a cell again once the task's own atoms are known
            if (it := table.itemAt(editor.geometry().center())) is not None and cols[it.column()].get("type") == "atoms":
                it.setData(QtCore.Qt.UserRole, True)

        def changed(*_):
            if not busy:
                fit()
                self._set(key, read())

        def browse(r, n):
            if cols[n].get("type") == "file":
                exts = " ".join(f"*{e}" for e in cols[n].get("ext", []))
                p, _ = QtWidgets.QFileDialog.getOpenFileName(self, cols[n]["label"], str(self.cwd() or self.home), f"Files ({exts or '*'})")
                if p:
                    table.setItem(r, n, file_item(p))

        def set_(rows, keep=0):
            """keep: this many rows stay as they are, with what was typed there."""
            busy.append(1)
            table.setRowCount(len(rows))
            for r, cells in list(enumerate(rows))[keep:]:
                for n, c in enumerate(cols):
                    v, t = cells.get(c["key"], column_default(c)), c.get("type", "text")
                    if t == "choice":
                        box = table.cellWidget(r, n)
                        if box is None:
                            box = QtWidgets.QComboBox()
                            box.setAccessibleName(c["label"])
                            for ch in c["choices"]:
                                box.addItem(ch["label"], ch["value"])
                            box.currentIndexChanged.connect(changed)
                            table.setCellWidget(r, n, box)
                        box.setCurrentIndex(max(box.findData(v), box.findData(str(v))))
                    else:
                        if t == "file":
                            item = file_item(str(v))
                        else:
                            item = QtWidgets.QTableWidgetItem(atoms_text(v, self.labels) if t == "atoms" else str(v))
                            item.setToolTip(c.get("help", ""))
                        table.setItem(r, n, item)
            busy.pop()
            fit()

        def add():
            set_([*self.values[key], {c["key"]: column_default(c) for c in cols}], table.rowCount())
            table.selectRow(table.rowCount() - 1)
            self._set(key, read())

        def remove():
            r = table.currentRow() if table.currentRow() >= 0 else table.rowCount() - 1
            if r >= 0:
                busy.append(1)
                table.removeRow(r)
                busy.pop()
                if self.picking == key:  # Qt names the row selected next by its number before the removal
                    self.pick_row = table.currentRow() if table.currentRow() >= 0 else None
                changed()
        table.cellChanged.connect(changed)
        table.cellDoubleClicked.connect(browse)
        table.itemDelegate().commitData.connect(typed)
        # another row selected while picking: the clicks go there from now on
        table.currentCellChanged.connect(lambda r, *_: r >= 0 and not busy and key in self.pick_buttons and self.pick_buttons[key].isChecked()
                                         and (setattr(self, "pick_row", r), self._changed()))
        side = QtWidgets.QHBoxLayout()
        b_add = QtWidgets.QPushButton("Add row", objectName="addRowButton")
        b_add.setAccessibleName(f"Add a row to {o['label']}")
        b_add.clicked.connect(add)
        b_rem = QtWidgets.QPushButton("Remove row", objectName="removeRowButton")
        b_rem.setAccessibleName(f"Remove the selected row from {o['label']}")
        b_rem.clicked.connect(remove)
        side.addWidget(b_add)
        side.addWidget(b_rem)
        if any(c.get("type") == "atoms" for c in cols):
            b = self._pick_button(o["label"], key)
            b.setAccessibleName(f"Pick atoms for the selected row of {o['label']} in the 3D view")
            b.setToolTip("Select a row, then click atoms in the 3D view: a click adds an atom to that row, a second one takes it out. "
                         "Press the button again when done.")
            side.addWidget(b)
        side.addStretch()
        box = QtWidgets.QVBoxLayout()  # the table gets the full width, its buttons go underneath
        box.addWidget(table)
        box.addLayout(side)
        row.addLayout(box, 1)
        fit()
        return set_

    def _run(self, v):
        self.produce = QtWidgets.QLabel(objectName="produceLabel", wordWrap=True)
        self.produce.setTextFormat(QtCore.Qt.PlainText)
        v.addWidget(self.produce)
        row = QtWidgets.QHBoxLayout()
        self.run_btn = QtWidgets.QPushButton("&Run", objectName="runButton", default=True)
        self.run_btn.setMinimumSize(110, 34)
        f = self.run_btn.font()
        f.setBold(True)
        self.run_btn.setFont(f)
        self.run_btn.clicked.connect(self._emit_run)
        self.problem = QtWidgets.QLabel(objectName="problemLabel", wordWrap=True)
        row.addWidget(self.run_btn, 0, QtCore.Qt.AlignTop)
        row.addWidget(self.problem, 1)
        v.addLayout(row)
        self.now = QtWidgets.QCheckBox("Start &now, beside the running job", objectName="startNow", visible=False)
        self.now.setToolTip("Another job is running. Ticked, this one starts now in its own worker instead of waiting in the queue: fine for small jobs; two large ones at once share the processor and memory.")
        v.addWidget(self.now)
        self.progress = QtWidgets.QProgressBar(objectName="runProgress", textVisible=False, visible=False)
        self.progress.setMaximumHeight(10)
        self.progress.setAccessibleName("Progress of the run")
        v.addWidget(self.progress)
        toggle = _disclosure("Show command", "commandToggle")
        v.addWidget(toggle, 0, QtCore.Qt.AlignLeft)
        box = QtWidgets.QWidget(objectName="commandBox", visible=False)
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        self.command = QtWidgets.QPlainTextEdit(objectName="commandText", readOnly=True)
        self.command.setAccessibleName("Command line")
        self.command.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.command.setFixedHeight(self.command.fontMetrics().lineSpacing() * 4 + 12)
        self.command.setTabChangesFocus(True)
        copy = QtWidgets.QPushButton("Copy", objectName="copyButton")
        copy.setAccessibleName("Copy the command line")
        copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.command.toPlainText()))
        h.addWidget(self.command, 1)
        h.addWidget(copy, 0, QtCore.Qt.AlignTop)
        toggle.toggled.connect(box.setVisible)
        v.addWidget(box)

    def _results(self, v):
        self.results = v
        self.placeholder = QtWidgets.QLabel("After the run, its result and the files it made appear here.",
                                            objectName="resultsPlaceholder", wordWrap=True)
        v.addWidget(self.placeholder)
        self.result_box = None

    # -- state
    @property
    def ran(self):  # kept for callers that ask whether the last run finished
        return self.job == "done"

    def state(self):
        """Input paths and option values; the source slot holds what its source makes (see effective)."""
        return effective(self.wf, {**self._files(), **self.values}, self.cwd())

    def _cif_task(self):
        """A form-factor task whose molecule (for DUSK or SALTED) can come from its CIF."""
        return self.wf["group"] == "Refinement" and {"xyz", "cif"} <= self.files.keys() and source_slot(self.wf) is not None

    def cif_mode(self):
        """The molecule is taken from the CIF: the default while the density is calculated or predicted, until the user
        gives a molecule file of their own (Browse, a drop, From 3D view, an example) or unticks the box."""
        return self._cif_task() and ("olex2" in self.wf or not self.mol_own) and self.source() != "file"

    def cif_molecule(self):
        """(path, line, problem) of the molecule taken from the CIF: <CIF stem>_from_cif.xyz in the working folder (else
        next to the CIF), rebuilt when the CIF changed and rewritten only when its atoms did (so DUSK's wavefunction is
        reused while they stay). path is None with a problem when the CIF gives no molecule."""
        if not self.files["cif"]:
            return None, "Molecule: from the CIF, once you choose it.", None
        cif = Path(self.files["cif"])
        try:
            key = (cif.resolve(), cif.stat().st_mtime_ns, cif.stat().st_size)
        except OSError:
            return None, "", None  # the CIF's slot says what is wrong
        if self._cifmol[0] != key:
            try:
                self._cifmol = key, SRC.cif_molecule(cif)
            except ValueError as e:
                self._cifmol = key, str(e)
        got = self._cifmol[1]
        if isinstance(got, str):
            return None, f"Molecule: not from the CIF. {got}", got + " Or untick “Take the molecule from the CIF” and give a molecule file." * ("olex2" not in self.wf)
        _, note, warn = got
        # the working folder: the one given, else the CIF's (the CIF is the first input cwd() looks at)
        path = (Path(self.folder.text().strip()) if self.folder.text().strip() else cif.parent) / f"{cif.stem}_from_cif.xyz"
        return str(path), f"Molecule: from {cif.name} ({note}), rebuilt on every Run." + f" {warn}" * bool(warn), None

    def _write_cif_molecule(self):
        """On Run: write the CIF's molecule, only when its atoms changed (an unchanged file keeps its time, so DUSK's
        wavefunction is reused). The stage's toml is written on the same Run, so a stable name is safe. Error or ""."""
        path = self.cif_molecule()[0]
        text = self._cifmol[1][0]
        try:
            if not Path(path).is_file() or Path(path).read_text(encoding="utf-8", errors="replace") != text:
                Path(path).write_text(text, encoding="utf-8", newline="\n")
        except OSError as e:
            return f"Could not write the molecule {path}: {e.strerror or e}."
        return ""

    def _files(self):
        """The input files, with the molecule taken from the CIF in cif_mode."""
        return {**self.files, "xyz": self.cif_molecule()[0] or ""} if self.cif_mode() else self.files

    def used_files(self):
        """The input files a run reads now: not one kept in a slot that the chosen source or setting hides."""
        st, from_cif = self.state(), self.cif_mode()
        return {i["key"]: self.files[i["key"]] if visible(self.wf, i, st) and not sourced(i, st)
                and not (from_cif and i["key"] == "xyz") else "" for i in self.wf["inputs"]}

    def _stale_table(self):
        """The warning when the CIF is newer than the task's last table in the working folder, or changed while that table was
        being made (its time is not the one it had at Run), else ""."""
        st, cwd = self.state(), self.cwd()
        if not self.files.get("cif") or not cwd:
            return ""
        try:
            cif = Path(self.files["cif"]).stat().st_mtime
            tables = [f.stat().st_mtime for o in expected_outputs(self.wf, st) if o["kind"] == "tsc"
                      for f in cwd.glob(output_name(o, self.wf, st))]
        except OSError:
            return ""
        if not tables:
            return ""
        if cif > max(tables):
            return "The CIF changed after the last table was written: Run makes a new one."
        path, then = self._cif_run or ("", cif)
        return "The CIF changed while the last table was being made: Run makes a new one." if path == self.files["cif"] and then != cif else ""

    def cwd(self):
        if self.folder.text().strip():
            return Path(self.folder.text().strip())
        files = self._files()
        st = {**files, **self.values}
        main = next((files[i["key"]] for i in self.wf["inputs"] if files[i["key"]] and visible(self.wf, i, st)
                     and not sourced(i, st)), "")
        if not main:  # the fragments' files stand in a table
            main = next((r[c["key"]] for o in self.opts.values() if o["type"] == "rows" and visible(self.wf, o, st) for r in self.values[o["key"]]
                         for c in o["columns"] if c.get("type") == "file" and r.get(c["key"])), "")
        return Path(main).resolve().parent if main else None

    def dusk_stage(self):
        """The DUSK calculation this run needs first (source.dusk_stage), or None."""
        st = self.state()
        if st.get("source") != "dusk" or not visible(self.wf, self.opts["source"], st) or not st.get("xyz") or not self.cwd():
            return None
        return SRC.dusk_stage(st["xyz"], st["dusk_method"], st["dusk_basis"], st["dusk_charge"], st["dusk_mult"], self.cwd(), st["dusk_solvent"])

    def chosen(self):
        return chosen_for(self.wf, self.state(), self.cwd())

    def argv(self):
        return build_argv(self.chosen())

    def problems(self):
        out = problems_for(self.wf, self.state(), self.errors)
        if self.cif_mode():  # the molecule slot is hidden and its file written on Run: say only why the CIF gives none
            path, _, problem = self.cif_molecule()
            spec = self.slots["xyz"].spec
            drop = {spec["missing"], path and input_problem(spec, path)}
            out = [problem] * bool(problem) + [p for p in out if p not in drop]
        if msg := self._atom_problem():
            out.append(msg)
        if self.folder.text().strip() and not Path(self.folder.text().strip()).is_dir():
            out.append("The working folder under Advanced settings does not exist.")
        elif not out and self.cwd() is None:
            out.append("Choose a working folder under Advanced settings: no input file says where to run.")
        elif not out and "olex2" in self.wf:  # works in a new folder of its own
            st = Path(self.files["cif"]).stat()
            out += filter(None, [_cif_problem(self.files["cif"], self.wf["olex2"], (st.st_mtime_ns, st.st_size))])
        elif not out and (stage := self.dusk_stage()) and SRC.foreign_toml(stage):
            out.append(f"{stage['path'].name} in the working folder is not one this app wrote, and DUSK's input would replace "
                       "it. Move it, or choose another working folder under Advanced settings.")
        if not out and (msg := self._spin_problem()):
            out.append(msg)
        if not out and (msg := letters_problem([str(self.cwd()), *self.argv()])):
            out.append(msg)
        if self.blocked_reason:
            out.append(self.blocked_reason)
        return out

    def _atom_problem(self):
        """An atom beyond the task's own molecule (picked or typed for another one): the sentence, or ""."""
        st = self.state()
        if msg := self._group_problem(st):
            return msg
        if not self._own_labels():
            return ""
        for k, o in self.opts.items():
            cols = [c["key"] for c in o.get("columns", []) if c.get("type") == "atoms"]
            if (cols or o["type"] == "atoms") and visible(self.wf, o, st):
                at = [i for r in self.values[k] for c in cols for i in r.get(c, [])] if cols else self.values[k]
                if max(at, default=-1) >= len(self.labels):
                    return f"Atom {max(at) + 1} does not exist: {Path(self.labels_of).name} has {len(self.labels)} atoms."
        return ""

    def _own_labels(self):
        """The labels name the atoms of the task's own molecule one by one."""
        return bool(self.labels and self.labels_of) and self.labels_of == self.structure()

    def _group_problem(self, st):
        """Tables of atom groups: an atom in two rows ("once"), one in no row, or a row whose electrons cannot have its charge
        and multiplicity ("every"), by its label. The sentence, or ""."""
        for k, o in self.opts.items():
            c = next((c for c in o.get("columns", []) if c.get("once")), None)
            if not c or not visible(self.wf, o, st) or self.errors.get(k) or row_problem(o, self.values[k]):
                continue
            rows = [r[c["key"]] for r in self.values[k]]
            name = lambda i: atoms_text([i], self.labels)
            row_of = {}
            for r, atoms in enumerate(rows, 1):
                if twice := [i for i in atoms if i in row_of]:
                    return f"{name(twice[0])} is in row {row_of[twice[0]]} and row {r} of “{o['label']}”: an atom belongs in one row only."
                row_of.update(dict.fromkeys(atoms, r))
            if not c.get("every") or not rows:
                continue
            if len(rows) < 2:
                return f"“{o['label']}” needs at least two rows."
            if not self._own_labels():
                continue
            if out := [i for i in range(len(self.labels)) if i not in row_of]:
                return f"{atoms_text(out[:6], self.labels)}{' and more' * (len(out) > 6)} {'are' if len(out) > 1 else 'is'} in no row of " \
                       f"“{o['label']}”: every atom belongs in one."
            from nosgui.structure import _z
            for r, row in enumerate(self.values[k], 1):
                try:
                    z = [_z(self.labels[i]) for i in row[c["key"]]]
                except (ValueError, IndexError):  # an atom named by its number only; one that does not exist: _atom_problem
                    break
                if 0 in z:
                    break
                # a core potential takes an even number of electrons: odd or even is right with one too
                odd, mult = (sum(z) - int(row["charge"])) % 2, int(row["mult"])
                if mult < 1 or odd == mult % 2:
                    return (f"“{o['label']}”, row {r}: an {'odd' if odd else 'even'} number of electrons cannot have multiplicity {mult}; "
                            f"it needs {'2, 4, 6' if odd else '1, 3, 5'} … Check its charge, multiplicity and atoms.")
        return ""

    def _spin_problem(self):
        """With DUSK as the source: the molecule's electrons against charge and multiplicity and its elements against the
        basis set, which DUSK would refuse only after Run ("-occ: charge and multiplicity do not fit the number of
        electrons"). The sentence or ""."""
        st = self.state()
        if st.get("source") != "dusk" or not visible(self.wf, self.opts["source"], st):
            return ""
        from types import SimpleNamespace
        from nosgui.dusk import spin_problem, validate as dusk_problems
        from nosgui.structure import _z
        try:  # the .xyz as it is now (small); the CIF's molecule is written only on Run
            text = self._cifmol[1][0] if self.cif_mode() else Path(st["xyz"]).read_text(encoding="utf-8", errors="replace")
            rows = text.splitlines()
            z = [int(r[0]) if r[0].isdigit() else _z(r[0]) for r in (l.split() for l in rows[2:2 + int(rows[0])])]
            if msg := spin_problem(SimpleNamespace(z=z), st["dusk_charge"], st["dusk_mult"], st["dusk_basis"]):
                return f"{msg} Set Charge or Multiplicity."
            return next(iter(dusk_problems({"method": st["dusk_method"], "basis": st["dusk_basis"], "charge": st["dusk_charge"],
                                            "multiplicity": st["dusk_mult"]}, SimpleNamespace(z=z))), "")
        except (OSError, ValueError, IndexError, KeyError, TypeError):  # no molecule yet: its slot says so
            return ""

    def set_blocked(self, reason=None):
        """Refuse to run for a reason of the host's ("The NoSpherA2 library was not found"); None allows it again."""
        self.blocked_reason = reason or None
        self._changed()

    def set_examples_root(self, path):
        """The folder holding the example folders; "Try with example data" then loads from there, not a temp copy."""
        self.examples_root = path and Path(path)

    def set_atom_labels(self, labels, of=None):
        """Labels of the atoms (C1, O3, ...): they are shown by these, typed as these or numbers. of: the structure file they
        name one by one, when it is the task's own (structure()): an atom beyond it is then a problem."""
        labels = list(labels or [])
        if (labels, of) == (self.labels, self.labels_of):
            return
        first = not self.labels_of  # until now the labels were another structure's, or there were none
        was, self.labels, self.labels_of = self.labels, labels, of
        for k, o in self.opts.items():
            cols = [n for n, c in enumerate(o.get("columns", [])) if c.get("type") == "atoms"]
            if not cols and o["type"] != "atoms":
                continue
            w = self.findChild(QtWidgets.QWidget, f"option_{k}")
            if first and not cols and w.isModified():  # typed before the task had its molecule: the name counts, not that structure's index
                w.textChanged.emit(w.text())
                continue
            # words refused so far stay in their field and are read again: the new labels may know them
            words = lambda text, v: ", ".join(filter(None, [atoms_text(v, labels), *parse_atoms(text, was)[1]]))
            typed = lambda r, n: first and w.item(r, n).data(QtCore.Qt.UserRole)  # in a table: as above
            bad = self.errors.get(k) or any(typed(r, n) for r in range(len(self.values[k])) for n in cols)
            with QtCore.QSignalBlocker(w):
                if not bad:
                    self.setters[k](self.values[k])
                elif cols:
                    for r, cells in enumerate(self.values[k]):
                        for n in cols:
                            if not typed(r, n):
                                w.item(r, n).setText(words(w.item(r, n).text(), cells[o["columns"][n]["key"]]))
                else:
                    w.setText(words(w.text(), self.values[k]))
            if bad:
                w.cellChanged.emit(0, cols[0]) if cols else w.textChanged.emit(w.text())
        self._changed()

    def set_input(self, key, path, note=""):
        """note: shown in the slot in place of "Ready." (what a file made for it holds)."""
        if ".salted" in self.slots[key].spec.get("ext", []):
            path = model_folder(path)
        self.files[key] = str(path)
        self.mol_own |= key == "xyz"  # a molecule file given is the user's choice over the CIF's
        ext = lambda c: c.get("show_if", {}).get(key)
        for k, o in self.opts.items():  # a choice for the other kind of file (text to binary, binary to text) turns round
            now = next((c for c in o.get("choices", []) if c["value"] == self.values[k]), {}) if path and o["type"] == "choice" else {}
            if isinstance(ext(now), dict) and not matches(path, ext(now)) and \
                    (to := next((c for c in o["choices"] if isinstance(ext(c), dict) and matches(path, ext(c))), None)):
                self.set_option(k, to["value"])
                note = note or f"Ready. “{o['label']}” was set to “{to['label']}”."
        self.slots[key].note = note
        self._touched()
        self._changed()
        self.inputChanged.emit(key, str(path))

    def offer_view_molecule(self, on):
        """Show "From 3D view" on the molecule slot (the host has a structure to give)."""
        if (s := self.slots.get("xyz")) is not None:
            s.view.setVisible(on)

    def set_option(self, key, value):
        self.values[key] = value
        self._touched()
        self.errors.pop(key, None)
        with QtCore.QSignalBlocker(self.findChild(QtWidgets.QWidget, f"option_{key}")):
            self.setters[key](value)
        self._changed()

    # -- presets and repeatable settings (see nosgui.presets)
    def set_values(self, values):
        """Option values as values() gave them, checked against the definition; options not named keep theirs.
        Returns the notes of the check. When the result equals a preset, that preset shows as chosen."""
        vals, notes = P.check_values(self.wf, values)
        self._put(vals)
        p = next((p for p in P.list_presets(self.wf["id"]) if self._preset_full(p) == self.values), None)
        self._preset = p and p["name"]
        self._preset_values = self._preset_full(p)
        self._changed()
        return notes

    def current_preset(self):
        """The applied preset's name while the values still equal it; None for the defaults or once changed."""
        return self._preset if self._preset and self.values == self._preset_values else None

    def apply_preset(self, preset=None):
        """A preset by name (built-in or the user's) or as a dict; None or "" is the default settings. Options it does
        not name go back to their defaults, except file options, which keep their files. Returns the notes of the
        check against this task (values skipped or clamped); raises presets.PresetError for another task's preset."""
        if isinstance(preset, str) and preset:
            p = P.find(self.wf["id"], preset)
            if p is None:
                raise P.PresetError(f"There is no preset “{preset}”.")
        else:
            p = preset or None
        notes = P.check(self.wf, p)[1] if p else []
        before, full = dict(self.values), self._preset_full(p)
        self._put(full)
        self._preset, self._preset_values = p and p.get("name"), full
        changed = [k for k in self.opts if self.values[k] != before[k]]
        self._flash(changed)
        labels = [self.opts[k]["label"] for k in changed]
        kept = [o["label"] for k, o in self.opts.items() if P.file_valued(o) and self.values[k] == before[k] != default(o)]
        self._note(" ".join([f"Changed: {', '.join(labels)}." if labels else "Nothing changed.",
                             *([f"Your files under {', '.join(kept)} are kept."] if kept else []), *notes]))
        self._changed()
        return notes

    def save_preset(self, name, note="", include_files=False):
        """Saves the current settings as the user's preset `name` (one of that name is replaced) and selects it."""
        p = P.make(self.wf, name, self.values, note, include_files)
        P.save(p)
        self._fill_presets()
        self._preset, self._preset_values = p["name"], self._preset_full(p)
        left = [o["label"] for k, o in self.opts.items() if P.file_valued(o) and self.values[k] != default(o) and not include_files]
        self._note(f"Saved as “{p['name']}”" + (f", but without {', '.join(left)}, which holds files: tick “Include file options” "
                                              "when saving to keep it." if left else "."))
        self._changed()
        return p

    def rename_preset(self, old, new):
        P.rename(self.wf["id"], old, new)
        self._fill_presets()
        if self._preset == old:
            self._preset = new.strip()
        self._note(f"Renamed to “{new.strip()}”.")
        self._changed()

    def delete_preset(self, name):
        """Deletes the user's preset; the settings stay as they are (now a change of the defaults)."""
        P.delete(self.wf["id"], name)
        self._fill_presets()
        if self._preset == name:
            self._preset, self._preset_values = None, self._preset_full(None)
        self._note(f"Deleted “{name}”. The settings below stay as they are.")
        self._changed()

    def export_preset(self, path):
        """Writes the chosen preset, or the current settings as one, to a file to share."""
        p = self._presets.get(self.current_preset()) if self.preset_combo else None
        P.export(p or P.make(self.wf, self._preset or f"{self.wf['title']}: my settings", self.values), path)

    def import_preset(self, path):
        """Reads a preset file (checked against this task), adds it to the list and applies it; returns the notes."""
        p, notes = P.import_file(self.wf, path)
        self._fill_presets()
        self.apply_preset(p["name"])
        self._note(" ".join([f"Imported “{p['name']}”.", *notes, self.preset_note.text()]))
        return notes

    def _preset_full(self, p):
        """Every option's value once preset p (None: the defaults) is applied; file options it does not name keep theirs."""
        vals = P.check(self.wf, p)[0] if p else {}
        return {k: vals[k] if k in vals else self.values[k] if P.file_valued(o) else default(o) for k, o in self.opts.items()}

    def _put(self, values):
        self._batch = True
        self._fitted.clear()
        for k, v in values.items():
            if self.values[k] != v:
                self.set_option(k, v)
        self._batch = False

    def _note(self, text):
        if self.preset_combo:
            warn = P.unreadable_note(self.wf["id"])  # a damaged file in the preset folder is skipped and named here
            text = " ".join(filter(None, [text, "" if warn in text else warn]))
            self.preset_note.setText(text)
            self.preset_note.setVisible(bool(text))

    def _flash(self, keys):
        """Briefly tints the rows a preset changed (and opens Advanced settings when one of them is there)."""
        if not keys:
            return
        c = self.palette().color(QtGui.QPalette.Highlight)
        for k in keys:
            field = self.rows[k][1]
            field.setAttribute(QtCore.Qt.WA_StyledBackground)
            field.setStyleSheet(f"#optionField {{ background: rgba({c.red()}, {c.green()}, {c.blue()}, 60); border-radius: 3px; }}")
        if any(self.opts[k].get("advanced") and visible(self.wf, self.opts[k], self.state()) for k in keys):
            self.adv_toggle.setChecked(True)
        QtCore.QTimer.singleShot(1500, self, lambda: [self.rows[k][1].setStyleSheet("") for k in keys])

    def _sync_preset(self):
        """The combo shows the applied preset, with "(modified)" once the values differ from it. An example's settings, which
        are no preset, have an entry of their own (without data) until something else is applied."""
        if self._batch or not self.preset_combo:
            return
        c, modified = self.preset_combo, self.values != self._preset_values
        name, mark = "Example settings", QtCore.Qt.UserRole + 1  # found by its mark: a preset of the user may have that name
        at = c.findData(True, mark)
        example = self._preset is None and self._preset_values is self._example
        with QtCore.QSignalBlocker(c):
            if example and at < 0:
                c.insertItem(1, name)
                c.setItemData(1, True, mark)
            elif at >= 0 and not example:
                c.removeItem(at)
        idx = 1 if example else max(c.findData(self._preset or ""), 0)
        if example:
            c.setItemText(1, name + " (modified)" * modified)
        for i in range(c.count()):
            if (name := c.itemData(i)) is not None:
                c.setItemText(i, (name or "Default settings") + (" (modified)" if i == idx and modified else ""))
        with QtCore.QSignalBlocker(c):
            c.setCurrentIndex(idx)
        if modified and self.preset_note.text().startswith(("Changed:", "Nothing changed")):
            self._note("")  # that note was about the preset as applied
        if (now := self.current_preset() or "") != self._emitted:
            self._emitted = now
            self.presetChanged.emit(now)

    def _restore_last(self):
        last = P.load_last(self.wf)
        if not last or not last[0]:
            return
        self._put(last[0])
        p = last[1] and P.find(self.wf["id"], last[1])
        self._preset, self._preset_values = p and p["name"], self._preset_full(p or None)
        self._note('Using your settings from last time · <a href="reset">Reset</a>')
        self._changed()

    def _choose(self, name):
        if name is not None:
            self.apply_preset(name)

    def _ask(self, title, text, value=""):
        s, ok = QtWidgets.QInputDialog.getText(self, title, text, text=value)
        return s.strip() if ok else None

    def _warn(self, title, e):
        QtWidgets.QMessageBox.warning(self, title, str(e))

    def _save_dialog(self):
        d = QtWidgets.QDialog(self, windowTitle="Save settings as a preset")
        d.setMinimumWidth(420)
        f = QtWidgets.QFormLayout(d)
        mine = p if self._preset and not (p := self._presets[self._preset])["builtin"] else {}
        name = QtWidgets.QLineEdit(mine.get("name", ""))
        name.setAccessibleName("Preset name")
        note = QtWidgets.QLineEdit(mine.get("note") or "", placeholderText="optional: when to use these settings")
        note.setAccessibleName("Note")
        f.addRow("&Name", name)
        f.addRow("N&ote", note)
        files = QtWidgets.QCheckBox("&Include file options (paths on this computer)")
        files.setToolTip("Input files are never saved; this keeps files chosen under the settings, such as a basis file.")
        files.setVisible(any(P.file_valued(o) for o in self.opts.values()))
        f.addRow(files)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        f.addRow(buttons)
        while d.exec():
            old = P.find(self.wf["id"], name.text().strip())
            if old and not old["builtin"] and QtWidgets.QMessageBox.question(
                    self, "Save preset", f"Replace your preset “{old['name']}”?") != QtWidgets.QMessageBox.Yes:
                continue
            try:
                return self.save_preset(name.text(), note.text(), files.isChecked())
            except P.PresetError as e:
                self._warn("Save preset", e)

    def _rename_dialog(self):
        if (new := self._ask("Rename preset", "New name:", self._preset)) is not None:
            try:
                self.rename_preset(self._preset, new)
            except P.PresetError as e:
                self._warn("Rename preset", e)

    def _delete_dialog(self):
        if QtWidgets.QMessageBox.question(self, "Delete preset", f"Delete your preset “{self._preset}”? "
                                          "This cannot be undone.") == QtWidgets.QMessageBox.Yes:
            self.delete_preset(self._preset)

    def _export_dialog(self):
        stem = re.sub(r"[^\w-]+", "_", self._preset or self.wf["id"]).strip("_")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export preset", str(Path.home() / f"{stem}.json"), "Presets (*.json)")
        if path:
            try:
                self.export_preset(path)
            except OSError as e:
                self._warn("Export preset", f"{Path(path).name} could not be written: {e.strerror or e}.")

    def _import_dialog(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import preset", str(Path.home()), "Presets (*.json);;All files (*)")
        if path:
            try:
                self.import_preset(path)
            except P.PresetError as e:
                self._warn("Import preset", e)

    def show_picking(self, on):
        """The host takes clicks in the 3D view for this task, or no longer: the button of the field stays pressed meanwhile."""
        for k, b in self.pick_buttons.items():
            b.setChecked(on and k == self.picking)

    def _pick_key(self):
        return self.picking or next((k for k, o in self.opts.items() if o["type"] == "atoms"), None)

    def _pick_cell(self, rows):
        """(row, column) of a table that receives the picked atoms."""
        return (self.pick_row if self.pick_row is not None and self.pick_row < len(rows) else len(rows) - 1,
                next(c["key"] for c in self.opts[self._pick_key()]["columns"] if c.get("type") == "atoms"))

    def picked_atoms(self):
        """The atoms in the field, or the row of the table, that picking fills."""
        key = self._pick_key()
        v = self.values[key] if key else []
        if v and self.opts[key]["type"] == "rows":
            r, col = self._pick_cell(v)
            v = v[r].get(col, [])
        return list(v)

    def add_picked_atom(self, index: int, toggle=False):
        """toggle: an atom that is there already is taken out."""
        key = self._pick_key()
        if not key:
            return
        o, index = self.opts[key], int(index)
        if o["type"] == "rows":
            rows = [dict(r) for r in self.values[key]]
            if not rows:
                rows.append({c["key"]: column_default(c) for c in o["columns"]})
            r, col = self._pick_cell(rows)
            if index not in rows[r][col]:
                rows[r][col] = [*rows[r][col], index]
            elif toggle:
                rows[r][col] = [i for i in rows[r][col] if i != index]
            if len(rows) > len(self.values[key]):
                self.set_option(key, rows)
            else:  # this cell only: what was typed in the others, a refused label too, stays
                n = next(n for n, c in enumerate(o["columns"]) if c["key"] == col)
                self.tables[key].item(r, n).setText(atoms_text(rows[r][col], self.labels))
            self.tables[key].selectRow(r)
        elif index not in self.values[key]:
            self.set_option(key, [*self.values[key], index][-o["max"]:] if o.get("max") else [*self.values[key], index])
        elif toggle:
            self.set_option(key, [i for i in self.values[key] if i != index])

    def takes(self, p):
        """(the inputs that take this file, those shown first; the shown table with a column for it as (option, column) or None)."""
        st = self.state()
        fits = sorted((i for i in self.wf["inputs"] if (Path(p).is_dir() or i.get("ext") and Path(p).is_file() and ext_ok(i["ext"], p)
                                                        if i.get("kind") == "folder" else ext_ok(i["ext"], p))),
                      key=lambda i: not visible(self.wf, i, st) or sourced(i, st))
        table = next(((o, c) for o in self.opts.values() if o["type"] == "rows" and visible(self.wf, o, st)
                      for c in o["columns"] if c.get("type") == "file" and ext_ok(c.get("ext", []), p)), None)
        if fits and not visible(self.wf, fits[0], st) and table:
            fits = []
        return ([i["key"] for i in fits], table) if fits or table else None

    def drop_files(self, paths):
        """Each file to the first empty shown slot that takes it, else the first that takes it, else to a table with a column
        for it: the first row without one, or a new row. Returns {key: path}."""
        got, unused, st = {}, [], self.state()
        for p in paths:
            fits, table = self.takes(p) or ([], None)
            key = next((k for k in fits if not self.files[k] and k not in got), fits[0] if fits else None)
            if key and sourced(next(i for i in self.wf["inputs"] if i["key"] == key), st):
                self.set_option("source", "file")  # a wavefunction file dropped while DUSK or SALTED was chosen
            if key:
                got[key] = p
                self.set_input(key, p)
            elif table:
                o, c = table
                rows = [dict(r) for r in self.values[o["key"]]]
                row = next((r for r in rows if empty(r.get(c["key"]))), None)
                if row is None:
                    rows.append(row := {x["key"]: column_default(x) for x in o["columns"]})
                row[c["key"]] = p
                self.set_option(o["key"], rows)
            else:
                unused.append(Path(p).name)
        self.drop_note.setText(f"Not used: {', '.join(unused)} (no input here takes that kind of file)." if unused else "")
        self.drop_note.setVisible(bool(unused))
        return got

    def reset(self, results=True):
        """A fresh start: no files, default settings, no results (unless told to keep them), every step open.
        A queued or running job keeps its state."""
        self._batch = True
        for k in self.files:
            self.files[k] = ""
        self.mol_own = False
        self._fitted.clear()
        for k, o in self.opts.items():
            self.set_option(k, default(o))
        self.folder.clear()
        self.drop_note.hide()
        if self.result_box and results:
            self.result_box.setParent(None)
            self.result_box = None
            self.placeholder.show()
            busy = self.job in BUSY  # the running job's settings still name what it will make
            self.outputs, self.run_state, self.offered = [], self.run_state if busy else None, []
        self.finished = None
        if self.job not in BUSY:
            self.job = "idle"
        self._preset, self._preset_values = None, dict(self.values)
        self._note("")
        self._expand()
        self._batch = False
        self._changed()

    def _fill(self, inputs, options, results=True):
        self.reset(results)
        self._batch = True
        for k, v in options.items():
            self.set_option(k, v)
        for k, path in inputs.items():
            self.set_input(k, path)
        self._batch = False
        self._changed()

    def source(self):
        """Where the density comes from: "file", "dusk" or "salted" ("file" in a task without sources)."""
        return self.values["source"] if source_slot(self.wf) else "file"

    def example(self):
        """The example "Try with example data" loads: the one of the chosen density source; None when that source has
        none here (or it is SALTED's and NoSpherA2's test model is not on this computer)."""
        src = self.source()
        ex = self.wf.get("example") if src == "file" else self.wf.get("source_examples", {}).get(src)
        if not ex or SRC.example_model():
            return ex
        st = {**{k: default(o) for k, o in self.opts.items()}, **ex.get("options", {}), "source": src}  # as the example sets the panel
        return None if any(visible(self.wf, i, st) for i in self.wf["inputs"] if i["key"] in self._example_model_slots(ex)) else ex

    def _example_model_slots(self, ex):
        """The SALTED model slots the example leaves to NoSpherA2's test model (28 MB, not bundled)."""
        src = self.source()
        return [i["key"] for i in self.wf["inputs"] if i.get("kind") == "folder" and ".salted" in i.get("ext", []) and i["key"] not in ex["inputs"]
                and (src == "salted" or not source_slot(self.wf))]

    def load_example(self, examples_root):
        ex, src = self.example(), self.source()
        folder = Path(examples_root) / ex["folder"]
        options = {} if src == "file" else {"source": src}
        for k, v in ex.get("options", {}).items():
            o = self.opts[k]
            if o["type"] == "file" and v:
                v = str(folder / v)
            elif o["type"] == "rows":
                v = [{c["key"]: str(folder / row[c["key"]]) if c.get("type") == "file" and row.get(c["key"]) else row.get(c["key"], column_default(c))
                      for c in o["columns"]} for row in v]
            options[k] = v
        inputs = {k: str(folder / name) for k, name in ex["inputs"].items()}
        inputs.update({k: str(SRC.example_model() or "") for k in self._example_model_slots(ex)})
        self._fill(inputs, options, results=False)
        plain = self.values == self._preset_full(None)
        self._preset_values = dict(self.values)  # the example's own values are its starting point, not a modification
        self._example = None if plain else self._preset_values
        self._sync_preset()

    def apply_carry(self, carry):
        """Starts this task from another one's result (the dict of nextRequested): clears the panel, then sets only
        the carried options and inputs, so nothing of an earlier example or run stays behind."""
        self._fill({k: v for k, v in carry.get("inputs", {}).items() if k in self.files},
                   {k: v for k, v in carry.get("options", {}).items() if k in self.opts})

    def structure(self):
        """The structure file that belongs to the task as it is set now, or None (see structureRequested)."""
        path = structure_for(self.wf, self.state())
        # the CIF's molecule is written on the first Run: until then the CIF itself shows what will be calculated
        return self.files["cif"] if path and self.cif_mode() and not Path(path).is_file() else path

    def display_plan(self, outputs):
        """What to show of a finished job, in the definition's order (see the module docstring for the fields);
        outputs are the job's files as {"kind", "path", "label"}; outputs the run did not make are left out."""
        return display_plan_for(self.wf, self.run_state or self.state(), outputs)

    def set_queue_busy(self, busy):
        """Another job runs: offer to start this one beside it."""
        self.now.setHidden(not busy)

    def set_job_state(self, state, info="", fraction=None, elapsed=None):
        """The job of this panel: "queued" (info: "1 job ahead"), "running" (info: the step, fraction 0..1 or None,
        elapsed seconds), "cancelled", "idle"; "done" and "failed" arrive with show_results."""
        if state == "running" and (self.job != "running" or elapsed is not None):
            self.started = time.time() - (elapsed or 0)
        self.job, self.job_info, self.fraction = state, info, fraction
        if self.result_box and state in BUSY + ("cancelled",):
            self._mark_previous(state)
        self._tick.start() if state == "running" else self._tick.stop()
        self._changed()

    def _mark_previous(self, state):
        note = self.result_box.findChild(QtWidgets.QLabel, "previousNote")
        if note is None:
            note = QtWidgets.QLabel(objectName="previousNote", wordWrap=True)
            self.result_box.layout().insertWidget(0, note)
        busy = state in BUSY
        note.setText("<i>From the previous run. The new run replaces these when it finishes.</i>" if busy else
                     "<i>From the previous run; the new one was cancelled.</i>")
        for w in self.result_box.findChildren(QtWidgets.QWidget):
            if w is not note:
                w.setEnabled(not busy)

    def show_results(self, outputs, ok, message):
        if not ok and message.strip() == "Cancelled.":  # the host's word for a job the user stopped: not a failure
            return self.set_job_state("cancelled")
        self.outputs, self.job = list(outputs), "done" if ok else "failed"
        self._tick.stop()
        self.finished = time.time() if ok else None
        st = self.run_state or self.state()
        message = re.sub(r"\bTook 0 s\b", "Took under a second", message)  # main's duration() rounds down
        if self.result_box:
            self.result_box.setParent(None)  # gone at once, not at the next event loop turn
        self.placeholder.hide()
        box = self.result_box = QtWidgets.QWidget(objectName="resultBox")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        made = {Path(o["path"]).name for o in outputs}
        missing = [f"{o['label']} ({output_name(o, self.wf, st).replace('*', '<n>')})" for o in expected_outputs(self.wf, st)
                   if o["kind"] != "log" and not any(fnmatch.fnmatch(n, output_name(o, self.wf, st)) for n in made)]
        icon = QtWidgets.QLabel()
        icon.setPixmap(self.style().standardIcon(QtWidgets.QStyle.SP_MessageBoxCritical if not ok else QtWidgets.QStyle.SP_MessageBoxWarning
                                                 if missing else QtWidgets.QStyle.SP_DialogApplyButton).pixmap(20, 20))
        status = QtWidgets.QLabel(objectName="resultStatus", wordWrap=True)
        status.setText(("<b>Finished.</b> " if ok else "<b>The run failed.</b> ") + message.replace("&", "&amp;").replace("<", "&lt;"))
        status.setProperty("state", "problem" if not ok else "warning" if missing else "ok")
        h = QtWidgets.QHBoxLayout()
        h.addWidget(icon, 0, QtCore.Qt.AlignTop)
        h.addWidget(status, 1)
        v.addLayout(h)
        if not ok:
            r = QtWidgets.QHBoxLayout()
            log = QtWidgets.QPushButton("Show log", objectName="logButton")
            log.setAccessibleName("Show the log of the failed run")
            log.clicked.connect(self.logRequested)
            r.addWidget(log)
            r.addWidget(QtWidgets.QLabel("Fix what it says and press Run again.", wordWrap=True), 1)
            v.addLayout(r)
        if st.get("source") == "dusk" and "olex2" not in self.wf and (ok or Path(st[source_slot(self.wf)["key"]]).is_file()):  # a failed SCF wrote none
            v.addLayout(self._output_row(self._scf_output(st), None))
        if ok and missing:  # exit code 0 is not the whole story: say what did not come, and what the logs warn of
            from nosgui.checks import log_warnings
            why = QtWidgets.QLabel("Expected but not made: " + ", ".join(missing) + ". " + (log_warnings([o["path"] for o in self.outputs if o["kind"] == "log"]) or "The log may say why."),
                                   objectName="missingOutputs", wordWrap=True)
            why.setTextFormat(QtCore.Qt.PlainText)
            v.addWidget(why)
        elif ok and not outputs:
            v.addWidget(QtWidgets.QLabel("It made no new files; the numbers are in the log.", wordWrap=True))
        elif ok and self.wf["id"] in ("maps", "fukui") and st.get("cif"):
            v.addWidget(QtWidgets.QLabel("With a CIF the maps cover one unit cell: a molecule that reaches over a cell face is cut there.",
                                         objectName="cellNote", wordWrap=True))
        shown = [p["path"] for p in display_plan_for(self.wf, st, self.outputs)]
        main, minor = [], []  # what the task is for first, in the definition's display order; logs and helper files fold away
        lam = lambda o: -int(m[1]) if (m := re.match(r"NA2_(\d{7,})", Path(o["path"]).name)) else 0  # an XCW fit: the last step first
        for o in sorted(self.outputs, key=lambda o: (shown.index(str(o["path"])) if str(o["path"]) in shown else len(shown), lam(o))):
            decl = None if o.get("step") else declared(self.wf, st, o["path"])  # a step before the task made nothing of the task's
            kind = decl["kind"] if decl else o["kind"]
            (minor if kind in ("log", "other") and str(o["path"]) not in shown else main).append((o, decl))
        for n, (o, decl) in enumerate(main[:OUTPUT_ROWS]):
            v.addLayout(self._output_row(o, decl))
        if rest := main[OUTPUT_ROWS:] + minor:
            more = _disclosure(f"Other files ({len(rest)})" if not main[OUTPUT_ROWS:] else f"{len(rest)} more files", "moreOutputs")
            v.addWidget(more, 0, QtCore.Qt.AlignLeft)
            hidden = QtWidgets.QWidget(visible=False)
            hv = QtWidgets.QVBoxLayout(hidden)
            hv.setContentsMargins(0, 0, 0, 0)
            for o, decl in rest:
                hv.addLayout(self._output_row(o, decl))
            more.toggled.connect(hidden.setVisible)
            v.addWidget(hidden)
        if ok and self.record:
            cite = QtWidgets.QPushButton("Copy for methods", objectName="methodsButton")
            cite.setToolTip("Puts one sentence for a paper's methods section on the clipboard: the program, its library's "
                            "SHA-256 and the settings of this run, from " + Path(self.record).name)
            cite.clicked.connect(lambda _=False, r=self.record: copy_methods(r))
            v.addWidget(cite, 0, QtCore.Qt.AlignLeft)
        if ok and (self.wf["id"] != "tsc_tools" or str(st.get("task")).startswith("merge")) and (tsc := next((o for o in self.outputs if o["kind"] == "tsc"), None)):
            from nosgui.checks import table_check
            logs = [p for p in [tsc.get("log"), *(o["path"] for o in self.outputs if o["kind"] == "log")] if p]
            charge = st.get("charge") if "wfn" in st and st.get("source", "file") == "file" else None  # what the user says of the file
            text, warn = table_check(tsc["path"], tsc.get("cif") or st.get("cif"), logs, st.get("partition"), charge)
            if text:
                check = QtWidgets.QLabel(text, objectName="tableCheck", wordWrap=True)
                check.setTextFormat(QtCore.Qt.PlainText)
                check.setProperty("state", "warning" if warn else "ok")
                v.addWidget(check)
        from nosgui.results import read_log
        if m := next((m for o in self.outputs if o["kind"] == "log" and Path(o["path"]).is_file()
                      and (m := re.search(r"WARNING: no core density for the (\d+) ECP electrons of (\S+):", read_log(o["path"])))), None):
            note = QtWidgets.QLabel(f"Deformation density: NoSpherA2 has no core density for the {m[1]} electrons that a core potential (ECP) replaces "
                                    f"in {m[2]}, so the map shows a deep hole there that is not real.", objectName="tableCheck", wordWrap=True)
            note.setProperty("state", "warning")
            v.addWidget(note)
        self.offered = []
        if ok:
            for x in self.wf.get("next", []):
                if not holds(self.wf, x.get("show_if", {}), st) or lacks(x, st):
                    continue
                c = self.carry(x)
                missing = next_missing(x, c)
                if missing is not None:
                    self.offered.append((x, c))
                    text = x["text"] + (f" (then add: {', '.join(missing)})" if missing else "")
                    b = NextButton(text, objectName="nextButton")
                    b.setStyleSheet("text-align: left; padding: 4px 8px;" + (" font-weight: bold;" if len(self.offered) == 1 else ""))
                    b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
                    b.setToolTip(text)
                    b.clicked.connect(lambda _=False, c=c: self.nextRequested.emit(c))
                    if len(self.offered) == 1:
                        v.addWidget(QtWidgets.QLabel("<b>What next?</b>", objectName="nextTitle"))
                    v.addWidget(b)
        self.results.addWidget(box)
        if ok:
            self._collapse()
        self._changed()
        QtCore.QTimer.singleShot(0, self._reveal_results)

    def _scf_output(self, st):
        """The wavefunction DUSK made for this run, as an output row: how its SCF went (from NoSpherA2_OCC.log)."""
        from nosgui.results import parse_scf, read_log
        wfn = Path(st[source_slot(self.wf)["key"]])
        names ={v: t.split(" (")[0] for t, v in SRC.DUSK_METHODS + SRC.DUSK_BASES}
        log = wfn.parent / "NoSpherA2_OCC.log"
        scf = parse_scf(read_log(log)) if log.is_file() else {}
        toml = wfn.with_name(wfn.name.removesuffix(".owf.fchk") + ".toml")
        cosx = toml.is_file() and 'jk = "cosx"' in toml.read_text(encoding="utf-8", errors="replace")
        how = f"{names[st['dusk_method']]}/{names[st['dusk_basis']]}" + f" in {st['dusk_solvent']}" * (st["dusk_solvent"] != "none") + f", {'COSX exchange, ' * cosx}density fitting"
        if scf.get("toml") != toml.name or scf.get("energy") is None:  # the log of another calculation
            text = f"Wavefunction calculated with DUSK ({how})"
        else:
            n = scf["converged"]
            text = (f"Wavefunction calculated with DUSK ({how}): " + (f"converged in {n} iterations" if n else
                    f"NOT converged after {len(scf['iterations'])} iterations") + f", E = {scf['energy']:.6f} Eh")
        if self.reused:
            text = "Using the wavefunction calculated before. " + text
        return {"kind": "wavefunction", "path": wfn, "label": text, **({"scf_log": log} if scf.get("iterations") else {})}

    def _output_row(self, o, decl):
        r = QtWidgets.QHBoxLayout()
        name = Path(o["path"]).name
        lab = QtWidgets.QLabel(f"{o['group'] + ': ' if o.get('group') else ''}{o.get('declared') or output_label(decl, o, self.run_state or self.state())} ({name})", objectName="outputLabel", wordWrap=True)
        lab.setTextFormat(QtCore.Qt.PlainText)
        lab.setToolTip(str(o["path"]))
        from nosgui.app_results import show_in_folder, text_of
        unseen = o["kind"] == "other" and text_of(o["path"]) is None  # coefficients, a .tshb: no table, plot or text
        b = QtWidgets.QPushButton("Show in folder" if unseen else "Show", objectName="showButton")
        b.setAccessibleName(f"{b.text()}: {name}" if unseen else f"Show {name}")
        b.clicked.connect(lambda _=False, o=o: show_in_folder(o["path"]) if unseen else self.showRequested.emit(o))
        r.addWidget(lab, 1)
        r.addWidget(b, 0, QtCore.Qt.AlignTop)
        if o["kind"] in ("cube", "surface"):
            a = QtWidgets.QPushButton("Adjust the look", objectName="adjustButton")
            a.setAccessibleName(f"Adjust the look of {name}")
            a.setToolTip("Isovalue, colours, opacity and slice of this result, in the Display tab")
            a.clicked.connect(lambda _=False, o=o: self.adjustRequested.emit(o))
            r.addWidget(a, 0, QtCore.Qt.AlignTop)
        return r

    def _reveal_results(self):
        """Step 4's header at the top of the view: with steps 1-2 folded, its files and What next? fit below it."""
        if not self.result_box:
            return
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.LayoutRequest)
        head = self.steps[3][0]
        self.scroll.verticalScrollBar().setValue(head.mapTo(self.scroll.widget(), QtCore.QPoint(0, 0)).y() - 6)

    def _collapse(self):
        for *_, box, summary in self.steps[:2]:
            box.hide()
            summary.show()
        self._summarise()

    def _summarise(self):
        """The one line a folded step 1 or 2 shows, of the inputs and settings as they are now."""
        if not any(summary.isVisibleTo(self) for *_, summary in self.steps[:2]):
            return
        st, files = self.state(), self._files()
        ins = [f"{i['label']}: {Path(files[i['key']]).name}" for i in self.wf["inputs"]
               if files[i["key"]] and visible(self.wf, i, st) and not sourced(i, st)]
        if st.get("source") == "dusk":
            word = lambda k: next(c["label"] for c in self.opts[k]["choices"] if c["value"] == st[k]).split(" (")[0]
            ins.insert(1, f"DUSK {word('dusk_method')}/{word('dusk_basis')}" + f" in {st['dusk_solvent']}" * (st["dusk_solvent"] != "none"))
        changed = [o["label"] for k, o in self.opts.items() if visible(self.wf, o, st) and self.values[k] != default(o)
                   and not (source_slot(self.wf) and k in SOURCE_KEYS)]
        texts = [" · ".join(ins) or "No input files",
                 f"{len(changed)} setting{'s' * (len(changed) != 1)} changed: {', '.join(changed[:3])}{', …' if len(changed) > 3 else ''}"
                 if changed else "Default settings"]
        if self._preset:  # the preset by name, so a reader knows where the settings came from
            texts[1] = f"“{self._preset}”{' (modified)' if self.values != self._preset_values else ''} · {texts[1]}"
        for (*_, box, summary), text in zip(self.steps[:2], texts):
            summary.set_full(text)
            summary.setAccessibleName(f"{text}. Click to show this step.")

    def _expand(self):
        for *_, box, summary in self.steps[:2]:
            box.show()
            summary.hide()

    def carry(self, x):
        """The nextRequested dict of a "What next?" entry: only the files this run used or made, never anything else."""
        st = self.run_state or self.state()
        target = _definitions().get(x["workflow"])
        tin = {i["key"]: i for i in target["inputs"]} if target else {}
        mine = {i["key"]: i for i in self.wf["inputs"]}
        inputs, options, slot = {}, dict(x.get("options", {})), source_slot(self.wf)
        for k, src in x.get("carry", {}).items():
            if slot and src == slot["key"] and st.get("source") == "salted":  # the prediction goes on as molecule + model
                if "salted" in tin.get(k, {}).get("sources", []):
                    inputs.update(xyz=st["xyz"], salted_model=st["salted_model"])
                    options["source"] = "salted"
                continue
            if src.startswith("output:"):
                p = carried(src, self.outputs)
            else:
                p = st.get(src, "") if src in mine and visible(self.wf, mine[src], st) else ""
            if p and (k not in tin or tin[k].get("kind") == "folder" or ext_ok(tin[k]["ext"], p)):
                inputs[k] = str(p)
        options.update({k: copy.deepcopy(st[k]) for k in x.get("same", ()) if st.get(k)})
        return {"target": x["workflow"], "inputs": inputs, "options": options}

    # -- reactions
    def _touched(self):
        """Something changed: a finished run no longer describes what Run would do (a running one still runs)."""
        if self.job not in BUSY:
            self.job, self.finished = "idle", None

    def _set(self, key, value):
        self.values[key] = value
        self._touched()
        self._changed()

    def _parse(self, o, text):
        key, t, err = o["key"], o["type"], None
        if t == "atoms":
            value, bad = parse_atoms(text, self.labels)
            if bad:
                err = not_atoms(o, bad, self.labels)
        elif t == "repeat":
            value = [s for s in re.split(r"[,\s;]+", text) if s]
            if bad := [s for s in value if not re.fullmatch(o.get("match", r"\S+"), s)]:
                err = f"“{o['label']}”: {', '.join(bad)} is not allowed here."
        else:
            value = text.strip()
            if t == "text" and o.get("match") and value and not re.fullmatch(o["match"], value):
                err = f"“{o['label']}”: {value} does not look right."
            elif t == "text" and (problem := P.text_problem(o, value)):  # "-cif x" would add an option of its own
                err = f"“{o['label']}”: {problem}."
        self.errors[key] = err
        self._set(key, value)

    def _pick(self, key):
        self.picking = key
        if key in self.tables:  # the selected row receives the atoms (the last one, or a new one, without a selection)
            self.pick_row = self.tables[key].currentRow() if self.tables[key].currentRow() >= 0 else None
        self.pickRequested.emit(key)

    def _pick_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Working folder", str(self.cwd() or self.home))
        if path:
            self.folder.setText(path)

    def _try_example(self):
        self.exampleRequested.emit()
        if self.examples_root:
            return self.load_example(self.examples_root)
        if not getattr(self, "_tmp_examples", None):  # one copy per panel, removed with it
            self._tmp_examples = root = Path(tempfile.mkdtemp(prefix=f"nosgui-{self.wf['id']}-"))
            self.destroyed.connect(lambda _=None, r=root: shutil.rmtree(r, ignore_errors=True))
        if not (self._tmp_examples / (folder := self.example()["folder"])).exists():  # each source's folder, once
            shutil.copytree(EXAMPLES / folder, self._tmp_examples / folder)
        self.load_example(self._tmp_examples)

    def _rdg_apart(self):
        """NoSpherA2 (library of Dec 2026) writes sign(lambda2)*rho into <stem>_rho.cube when -rdg and -def run in one
        call; every other file is right. The RDG then runs as a step of its own before the rest (its files are the
        task's: "keep"). (the RDG's command, the rest's command), or None when the two are not ticked together."""
        st = self.state()
        maps = st.get("maps") if self.wf["id"] == "maps" else None
        if not maps or not {"rdg", "def"} <= set(maps):
            return None
        argv = lambda **over: build_argv(chosen_for(self.wf, {**st, **over}, self.cwd()))
        return argv(maps=["rdg"], mo=default(self.opts["mo"])), argv(maps=[m for m in maps if m != "rdg"])

    def _emit_run(self):
        if self.job in BUSY:
            return self.cancelRequested.emit()
        if not self.problems():
            if self.cif_mode() and "olex2" not in self.wf and (err := self._write_cif_molecule()):  # before the stage's hash and the command
                return self.show_results([], False, err)
            job = {"workflow": self.wf["id"], "argv": self.argv(), "cwd": self.cwd(), "title": self.wf["title"], "before": [],
                   "now": not self.now.isHidden() and self.now.isChecked(), "stage": stage_files(self.wf, self.state(), self.cwd())}
            stage, self.reused = None if "olex2" in self.wf else self.dusk_stage(), False  # there every cycle has its own SCF
            if stage:  # the SCF first, as one job to the user (the host chains them); skipped when its result is there
                self.reused = SRC.reusable(stage, self._files()["xyz"])
                job["dusk_toml"] = stage["toml"]  # into the task's run record: what made its wavefunction
                if not self.reused:
                    try:
                        SRC.write_stage(stage)
                    except OSError as e:
                        return self.show_results([], False, f"Could not write DUSK's input {stage['path']}: {e.strerror or e}.")
                    job["before"] =[{"argv": stage["argv"], "title": "Calculating the wavefunction (DUSK)…", "makes": str(stage["wfn"])}]
            if split := self._rdg_apart():
                rdg, job["argv"] = split
                job["before"].append({"argv": rdg, "title": "Calculating the reduced density gradient…", "keep": True})
            self.run_state, self.finished = dict(self.state()), None
            with contextlib.suppress(OSError):  # none, or a hidden one that is gone
                self._cif_run = self.files.get("cif"), Path(self.files.get("cif") or "").stat().st_mtime
            self.set_job_state("queued")
            self.now.setChecked(False)  # once: a later run waits in the queue unless ticked again
            self.runRequested.emit(job)
            with contextlib.suppress(OSError):  # not remembering the settings must not stop the run
                P.save_last(self.wf, self.values, self._preset)
        self._changed()  # a file gone since it was chosen: Run turns off and the sentence says which

    def _fit_source(self):
        """A SALTED density has no orbitals: a choice that needs them moves to the first one that does not, and back with
        a source that has them, unless the user chose another meanwhile."""
        st = self.state()
        if st.get("source") != "salted":
            for k, (was, to) in self._fitted.items():
                if self.values[k] == to:
                    self.set_option(k, was)
            self._fitted.clear()
        for k, o in self.opts.items():
            c = next((c for c in o.get("choices", []) if c["value"] == self.values[k]), None) if o["type"] == "choice" else None
            if c and lacks(c, st) and (ok := next((c for c in o["choices"] if not lacks(c, st)), None)):
                self._fitted[k] = c["value"], ok["value"]
                self.set_option(k, ok["value"])

    def _changed(self):
        if not self._batch and self.source() != self._source_seen:
            self._source_seen = self.source()
            self._fit_source()
            self.inputChanged.emit("source", self.source())  # other places of step 1 count now: the host's offer of files follows
        from nosgui.checks import file_doubt
        state, probs, files, from_cif = self.state(), self.problems(), self._files(), self.cif_mode()
        if self._cif_task():
            on = self.source() != "file"
            line = " ".join(filter(None, [self.cif_molecule()[1] if from_cif else "", self._stale_table() if on else ""]))
            with QtCore.QSignalBlocker(self.mol_cif):
                self.mol_cif.setChecked(not self.mol_own)
            self.mol_cif.setVisible(on and "olex2" not in self.wf)
            self.mol_line.setText(line)
            self.mol_line.setVisible(on and bool(line))
        for i in self.wf["inputs"]:
            p, shown = files[i["key"]], visible(self.wf, i, state)
            slot = self.slots[i["key"]]
            slot.setVisible(shown and not sourced(i, state) and not (from_cif and i["key"] == "xyz"))
            slot.show_state(p, p and input_problem(i, p), required(self.wf, i, state), p and file_doubt(p))
            if slot.edit:  # shown only once the host listens
                slot.edit.setVisible(self.receivers(QtCore.SIGNAL("editRequested(QString,QString)")) > 0)
        for k, o in self.opts.items():
            form, field, err = self.rows[k]
            if form is None:  # the source's own controls in step 1
                field.setVisible(visible(self.wf, o, state))
            else:
                form.setRowVisible(field, visible(self.wf, o, state))
            err.setText(self.errors.get(k) or "")
            err.setVisible(bool(self.errors.get(k)))
            if o["type"] == "choice" and any("needs" in c for c in o["choices"]):
                w = self.findChild(QtWidgets.QComboBox, f"option_{k}")
                for n, c in enumerate(o["choices"]):
                    w.view().setRowHidden(n, lacks(c, state))
            for it in o.get("items", []) if k in self.checks else []:
                self.checks[k][it["value"]].setVisible(not lacks(it, state))
        if self.example_btn and bool(self.example()) != self.example_btn.isEnabled():  # the tooltip is the host's otherwise
            b, has = self.example_btn, bool(self.example())
            if not has:
                b.setProperty("tip", b.toolTip())
            b.setToolTip(b.property("tip") if has else "No example for this source of the density" + (
                " here: it takes the SALTED model of NoSpherA2's tests, which is not on this computer."
                if self.source() == "salted" else "."))
            b.setEnabled(has)
        self.folder.setPlaceholderText(f"Automatic: {self.cwd()}" if self.cwd() and not self.folder.text() else "Automatic: the folder of the first input")
        outs = expected_outputs(self.wf, state)
        self.produce.setText("This will produce:\n" + "\n".join(
            f"•  {o['label']} ({output_name(o, self.wf, state).replace('*', '<n>')})" for o in outs) if outs else "")
        self.produce.setVisible(bool(outs) and not (self.result_box is not None and self.job == "done"))  # step 4 lists them
        busy = self.job in BUSY
        self.run_btn.setEnabled(busy or not probs)
        again = bool(self.finished and not probs and not busy)
        self.run_btn.setText("&Cancel" if busy else "&Run again" if again else "&Run")
        self.run_btn.setToolTip("Stop this run" if busy else "")
        secs = int(time.time() - self.started)
        if self.job == "queued":
            text = f"Queued: {self.job_info}." if self.job_info else "Queued: waiting to start."
        elif self.job == "running":
            clock = f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}" if secs >= 3600 else f"{secs // 60}:{secs % 60:02d}"
            text = f"Running: {self.job_info or 'working'}  ·  {clock}"
        elif probs:
            text = probs[0]
        elif self.job == "cancelled":
            text = "You cancelled this run. Press Run to start it again."
        elif self.job == "failed":
            text = "The run failed: Results below says why. Press Run again once it is fixed."
        else:
            text = f"Finished {_ago(time.time() - self.finished)}. Run again to recompute." if again else "Ready to run."
        note = ""
        if text == "Ready to run.":
            if note := atom_count_warning(self.wf, state):
                text = f"Ready to run, but {note}"
            elif note := input_warning(self.wf, state, self.atoms_of):
                text = f"Ready to run, but check this: {note}"
        elif again and not probs and self.job == "done" and (note := self._stale_table()):  # the line in step 1 is folded away after a run
            text = note
        if not probs and not busy and (kept := xcw_overwrites(self.wf, self.cwd()) or cube_overwrites(self.wf, state, self.cwd())):  # also before "Run again"
            text, note = f"{text} {kept}", True
        self.problem.setText(text)
        self.progress.setVisible(self.job == "running")
        self.progress.setRange(0, 0 if self.fraction is None else 100)
        self.progress.setValue(int(100 * (self.fraction or 0)))
        if again != self._clock.isActive():
            self._clock.start() if again else self._clock.stop()
        from nosgui import theme  # late: theme pulls in the icon machinery
        theme.set_prop(self.problem, "state", "problem" if (probs or self.job == "failed") and not busy else "warning" if note else "ok")
        self.command.setPlainText(command_line(self.argv()))
        n_in = sum(1 for i in self.wf["inputs"] for p in [files[i["key"]]] if visible(self.wf, i, state) and not sourced(i, state)
                   and not (from_cif and i["key"] == "xyz") and ((not p and required(self.wf, i, state)) or (p and input_problem(i, p))))
        if n_in and self.steps[0][-2].isHidden():  # folded after a run, but now a file is missing there
            self.steps[0][-2].show()
            self.steps[0][-1].hide()
        done = [n_in == 0, n_in == 0 and not probs, self.job == "done", self.result_box is not None and self.job == "done"]
        current = done.index(False) if False in done else None
        texts = {"done": "Done", "current": "Now", "todo": "", "problem": "Failed"}
        for n, (head, badge, label, status, num, title, *_) in enumerate(self.steps):
            s = "problem" if n == 2 and self.job == "failed" else "done" if done[n] else "current" if n == current else "todo"
            word = texts[s]
            if n == 2 and self.job in JOB_WORDS:
                s, word = "current", JOB_WORDS[self.job]
            elif n == 3 and busy:
                s, word = "todo", "Waiting for the run"
            theme.set_prop(head, "state", s)
            badge.setText("✓" if s == "done" else "!" if s == "problem" else str(num))
            badge.setAccessibleName(f"Step {num}, {title}: {'failed' if s == 'problem' else word.lower() or s}")
            status.setText(word)
            label.setEnabled(s != "todo")
        self._sync_preset()
        self._summarise()
        if not self._batch and (places := [i["key"] for i in self.wf["inputs"] if visible(self.wf, i, state)]) != self._places_seen:
            self._places_seen = places
            self.inputChanged.emit("", "")  # a setting brought or took a file's place: the host's list and offer of files follow
        if not self._batch and (path := self.structure()) != self._structure:
            self._structure = path
            self.structureRequested.emit(path)
        if (at := self.picked_atoms()) != self._picked_seen:
            self._picked_seen = at
            self.pickedChanged.emit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.drop_files(paths)
            e.acceptProposedAction()
