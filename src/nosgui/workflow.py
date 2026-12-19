"""Guided workflows: definitions in workflows/<id>.json (schema: docs/workflows-schema.md), one generic panel.
The pure functions (validate, chosen_for, problems_for) do the work; WorkflowPanel only keeps state and shows it."""
import json, os, re, shlex, shutil, subprocess, tempfile
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui.forms import build_argv

HERE = Path(__file__).parent
WORKFLOWS, EXAMPLES = HERE / "workflows", HERE / "examples"
GROUPS = ("Refinement", "Maps and surfaces", "Analysis", "Tools")
TYPES = ("bool", "int", "float", "text", "choice", "checks", "file", "atoms", "repeat", "rows")
NUM = (int, float)
# kind -> (required fields, optional fields); a field not listed is a typo and refused
SPEC = {
    "workflow": ({"id", "title", "summary", "when", "group", "order", "inputs", "outputs"},
                 {"icon", "options", "fixed", "requires", "next", "example"}),
    "input": ({"key", "label", "ext"}, {"required", "help", "structure", "needs", "flag", "missing"}),
    "option": ({"key", "label", "type"}, {"help", "default", "advanced", "flag", "flags", "emit_default", "show_if",
                                          "min", "max", "step", "unit", "decimals", "choices", "items", "base", "sep",
                                          "columns", "ext", "required", "placeholder", "match", "min_text"}),
    "choice": ({"value", "label"}, {"flags", "help"}),
    "column": ({"key", "label"}, {"type", "flag", "ext"}),
    "output": ({"pattern", "kind", "label"}, {"show_if"}),
    "next": ({"text", "workflow"}, {"carry"}),
    "example": ({"folder", "inputs", "test"}, {"options", "differs"}),
    "requires": ({"any", "message"}, set()),
}
FIELD = {"order": NUM, "min": NUM, "max": NUM, "step": NUM, "decimals": int, "base": int,
         "required": bool, "structure": bool, "advanced": bool, "emit_default": bool,
         "inputs": list, "options": list, "outputs": list, "next": list, "requires": list, "ext": list,
         "choices": list, "items": list, "columns": list, "any": list,
         "flags": dict, "fixed": dict, "show_if": dict, "carry": dict, "example": dict, "differs": dict}
EXAMPLE_FIELD = {"inputs": dict, "options": dict}
TOKEN = re.compile(r"\{(\w+)(?:\.(stem|name))?\}")
KEY = re.compile(r"[a-z_][a-z0-9_]*$")


class WorkflowError(ValueError):
    pass


def _fields(obj, kind, where):
    if not isinstance(obj, dict):
        raise WorkflowError(f"{where}: expected an object {{...}}, got {type(obj).__name__}")
    need, may = SPEC[kind]
    if missing := sorted(need - obj.keys()):
        raise WorkflowError(f"{where}: missing {', '.join(missing)}")
    if unknown := sorted(obj.keys() - need - may):
        raise WorkflowError(f"{where}: unknown field {', '.join(unknown)} (allowed: {', '.join(sorted(need | may))})")
    for k, v in obj.items():
        want = (EXAMPLE_FIELD if kind == "example" else {}).get(k) or FIELD.get(k, str if k != "default" else object)
        if not isinstance(v, want) or (want is NUM and isinstance(v, bool)):
            name = want.__name__ if isinstance(want, type) else "number"
            raise WorkflowError(f"{where}: '{k}' must be a {name}, got {json.dumps(v)}")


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


def validate(d, name="workflow"):
    """Raises WorkflowError with a message that names the file, the place and what is wrong."""
    _fields(d, "workflow", name)
    w = f"{name} ({d['id']})"
    if d["group"] not in GROUPS:
        raise WorkflowError(f"{w}: group '{d['group']}' is not one of {', '.join(GROUPS)}")
    keys, inputs = {}, set()
    for n, i in enumerate(d["inputs"]):
        _fields(i, "input", f"{w}: inputs[{n}]")
        inputs.add(i["key"])
        keys.setdefault(i["key"], []).append("input")
        if bad := [e for e in i["ext"] if not str(e).startswith(".")]:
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
        if t in ("rows", "atoms", "repeat") and "flag" not in o:
            raise WorkflowError(f"{at}: a {t} option needs 'flag'")
        if o.get("base", 0) not in (0, 1):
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
    for o in d.get("options", []):
        if o["type"] in ("int", "float", "text", "file") and "flag" not in o and o["key"] not in used:
            raise WorkflowError(f"{w}: option '{o['key']}' has no flag and no template uses it, so it would do nothing")
        for k in o.get("show_if", {}):
            if k not in keys or k == o["key"]:
                raise WorkflowError(f"{w}: option '{o['key']}': show_if names '{k}', which is no other input or option")
    for n, o in enumerate(d["outputs"]):
        _fields(o, "output", f"{w}: outputs[{n}]")
        if bad := [k for k in o.get("show_if", {}) if k not in keys]:
            raise WorkflowError(f"{w}: outputs[{n}]: show_if names unknown {bad}")
    for n, r in enumerate(d.get("requires", [])):
        _fields(r, "requires", f"{w}: requires[{n}]")
        if bad := [k for k in r["any"] if k not in keys]:
            raise WorkflowError(f"{w}: requires[{n}]: unknown {bad}")
    for n, x in enumerate(d.get("next", [])):
        _fields(x, "next", f"{w}: next[{n}]")
        if bad := [s for s in x.get("carry", {}).values() if s not in inputs and not s.startswith("output:")]:
            raise WorkflowError(f"{w}: next[{n}]: carry sources {bad} are neither inputs nor 'output:<kind>'")
    if ex := d.get("example"):
        _fields(ex, "example", f"{w}: example")
        if bad := [k for k in ex["inputs"] if k not in inputs] + [k for k in ex.get("options", {}) if k not in keys or k in inputs]:
            raise WorkflowError(f"{w}: example names unknown inputs/options {bad}")
        if missing := [f for f in ex["inputs"].values() if not (EXAMPLES / ex["folder"] / f).is_file()]:
            raise WorkflowError(f"{w}: example files missing from examples/{ex['folder']}: {missing}")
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
        validate(d, p.name)
        if d["id"] != p.stem:
            raise WorkflowError(f"{p.name}: id '{d['id']}' must match the file name")
        defs.append(d)
    by_id = {d["id"]: d for d in defs}
    for d in defs:
        for x in d.get("next", []):
            target = by_id.get(x["workflow"])
            if not target:
                raise WorkflowError(f"{d['id']}.json: next goes to unknown workflow '{x['workflow']}'")
            if bad := [k for k in x.get("carry", {}) if k not in {i["key"] for i in target["inputs"]}]:
                raise WorkflowError(f"{d['id']}.json: next to '{x['workflow']}' carries into unknown inputs {bad}")
    return sorted(defs, key=lambda d: d["order"])


# ---- from state to command line -------------------------------------------------------------

def matches(value, want):
    """show_if test: true = any non-empty value; a list = one of them; a list value (checks) = contains."""
    if want is True:
        return bool(value)
    wants = want if isinstance(want, list) else [want]
    return any(w in value for w in wants) if isinstance(value, list) else value in wants


def visible(d, o, state):
    by_key = {x["key"]: x for x in d.get("options", [])}
    return all(matches(state.get(k), v) and (k not in by_key or visible(d, by_key[k], state))
               for k, v in o.get("show_if", {}).items())


def at_default(o, v):
    if o["type"] in ("int", "float", "text", "choice"):
        return not o.get("emit_default") and v == default(o)
    return not v


def quote(s):
    return f'"{s}"' if re.search(r'[\s;"]', s) else s


def path_text(p, cwd):
    p = Path(p)
    try:
        s = str(p.resolve().relative_to(Path(cwd).resolve())) if cwd else str(p)
    except ValueError:
        s = str(p)
    return quote(s)


def value_text(o, v):
    t = o["type"]
    if t == "float":
        return f"{v:g}"
    if t == "atoms":
        return o.get("sep", ",").join(str(i + o.get("base", 0)) for i in v)
    if t == "repeat":
        return ";".join(v)  # build_argv repeats the flag per ';'
    return str(v)


def render(template, d, state, cwd):
    """'{wfn} [{res} {radius}]': placeholders filled, a [...] group dropped when all its values are defaults."""
    opts = {o["key"]: o for o in d.get("options", [])}

    def idle(k):
        return at_default(opts[k], state.get(k)) if k in opts else not state.get(k)

    def fill(m):
        k, attr = m[1], m[2]
        v = state.get(k)
        if k not in opts or opts[k]["type"] == "file":
            return quote(getattr(Path(v), attr)) if attr and v else path_text(v, cwd) if v else ""
        return quote(value_text(opts[k], v))
    template = re.sub(r"\[([^\]]*)\]", lambda m: "" if all(idle(k) for k, _ in TOKEN.findall(m[1])) else m[1], template)
    return " ".join(TOKEN.sub(fill, template).split())


def chosen_for(d, state, cwd=None):
    """{flag: value text} for forms.build_argv."""
    out = {}

    def put(flags):
        out.update({f: render(t, d, state, cwd) for f, t in flags.items()})
    for i in d["inputs"]:
        if "flag" in i and state.get(i["key"]):
            out[i["flag"]] = path_text(state[i["key"]], cwd)
    put(d.get("fixed", {}))
    for o in d.get("options", []):
        v, t = state.get(o["key"], default(o)), o["type"]
        if not visible(d, o, state) or at_default(o, v):
            continue
        if t == "bool":
            put(o.get("flags") or {o["flag"]: ""})
        elif t == "choice":
            put(next(c for c in o["choices"] if c["value"] == v).get("flags", {}))
        elif t == "checks":
            for it in o["items"]:
                if it["value"] in v:
                    put(it.get("flags", {}))
        elif t == "rows":
            main, per = [], {}
            for row in v:
                for c in o["columns"]:
                    cell = path_text(row[c["key"]], cwd) if c.get("type") == "file" else quote(str(row[c["key"]]))
                    (per.setdefault(c["flag"], []) if "flag" in c else main).append(cell)
            out[o["flag"]] = " ".join(main)
            out.update({f: " ".join(cells) for f, cells in per.items()})
        elif t == "file":
            out[o["flag"]] = path_text(v, cwd)
        elif "flag" in o:
            out[o["flag"]] = value_text(o, v)
    return out


def ext_ok(exts, path):
    return any(str(path).lower().endswith(e.lower()) for e in exts)


def file_problem(label, exts, path):
    p = Path(path)
    if not p.is_file():
        return f"{p.name} for “{label}” does not exist (any more)."
    if not ext_ok(exts, p):
        return f"{p.name} is a {p.suffix or 'extension-less'} file; “{label}” takes {', '.join(exts)}."


def problems_for(d, state, errors=None):
    """Plain sentences, in the order the user meets them; empty means Run is allowed."""
    out = []
    for i in d["inputs"]:
        p = state.get(i["key"])
        if not p:
            if i.get("required"):
                out.append(i.get("missing") or f"Choose the {i['label'].lower()} file first.")
        elif msg := file_problem(i["label"], i["ext"], p):
            out.append(msg)
    for o in d.get("options", []):
        v = state.get(o["key"], default(o))
        if not visible(d, o, state):
            continue
        if (errors or {}).get(o["key"]):
            out.append(errors[o["key"]])
        elif o.get("required") and not v:
            out.append(f"Fill in “{o['label']}”.")
        elif o["type"] == "file" and v and (msg := file_problem(o["label"], o.get("ext") or [""], v)):
            out.append(msg)
        elif o["type"] == "rows" and any(str(c).strip() == "" for row in v for c in row.values()):
            out.append(f"Fill in every cell of “{o['label']}”, or remove the empty row.")
    for r in d.get("requires", []):
        if not any(state.get(k) for k in r["any"]):
            out.append(r["message"])
    return out


def output_name(o, d, state):
    """The output's file name (a glob where the pattern has '*'); <key> for an input not given yet."""
    files = {i["key"] for i in d["inputs"]} | {x["key"] for x in d.get("options", []) if x["type"] == "file"}
    return TOKEN.sub(lambda m: (getattr(Path(state[m[1]]), m[2] or "name") if m[1] in files else str(state[m[1]]))
                     if state.get(m[1]) else f"<{m[1]}>", o["pattern"])


def expected_outputs(d, state):
    return [o for o in d["outputs"] if all(matches(state.get(k), v) for k, v in o.get("show_if", {}).items())]


def command_line(argv):
    return subprocess.list2cmdline(["NoSpherA2", *argv]) if os.name == "nt" else shlex.join(["NoSpherA2", *argv])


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


class Slot(QtWidgets.QFrame):
    """One input file: label, file name, Browse…, a state line and the requirement note. Takes drops."""
    def __init__(self, spec, panel):
        super().__init__(objectName="inputSlot", acceptDrops=True)
        self.spec, self.panel = spec, panel
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        lay = QtWidgets.QGridLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setVerticalSpacing(2)
        title = QtWidgets.QLabel(f"<b>{spec['label']}</b>" + ("" if spec.get("required") else " <i>(optional)</i>"))
        title.setObjectName("slotTitle")
        self.name = Elided()
        self.name.setObjectName("slotFile")
        self.browse = QtWidgets.QPushButton("Browse…", objectName="browseButton")
        self.browse.setAccessibleName(f"Browse for the {spec['label'].lower()} file")
        self.browse.clicked.connect(self._browse)
        self.icon = QtWidgets.QLabel(objectName="slotIcon")
        self.state = QtWidgets.QLabel(objectName="slotState", wordWrap=True)
        lay.addWidget(title, 0, 0, 1, 2)
        lay.addWidget(self.name, 1, 0)
        lay.addWidget(self.browse, 1, 1)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.icon, 0, QtCore.Qt.AlignTop)
        row.addWidget(self.state, 1)
        lay.addLayout(row, 2, 0, 1, 2)
        lay.setColumnStretch(0, 1)
        if spec.get("needs"):
            needs = QtWidgets.QLabel(spec["needs"], objectName="slotNeeds", wordWrap=True)
            needs.setForegroundRole(QtGui.QPalette.PlaceholderText)
            lay.addWidget(needs, 3, 0, 1, 2)
        help_ = spec.get("help", "")
        self.setToolTip(help_)
        self.setAccessibleName(f"{spec['label']} file")
        self.setAccessibleDescription(help_)

    def show_state(self, path, problem):
        self.name.set_full(str(path) if path else "")
        if not path:
            self.name.set_full("No file yet")
        kind = "problem" if problem else "ok" if path else "empty"
        self.setProperty("state", kind)
        icon = {"problem": QtWidgets.QStyle.SP_MessageBoxWarning, "ok": QtWidgets.QStyle.SP_DialogApplyButton}.get(kind)
        self.icon.setPixmap(self.style().standardIcon(icon).pixmap(16, 16) if icon else QtGui.QPixmap())
        self.icon.setVisible(bool(icon))
        self.state.setText(problem or ("Ready." if path else "Drop a file here or use Browse…"))
        self.state.setForegroundRole(QtGui.QPalette.WindowText if path else QtGui.QPalette.PlaceholderText)
        self.style().polish(self)

    def _browse(self):
        exts = " ".join(f"*{e}" for e in self.spec["ext"])
        start = self.panel.files.get(self.spec["key"]) or str(self.panel.cwd() or "")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, self.spec["label"], start, f"{self.spec['label']} ({exts});;All files (*)")
        if path:
            self.panel.set_input(self.spec["key"], path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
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


class WorkflowPanel(QtWidgets.QWidget):
    runRequested = QtCore.Signal(dict)
    inputChanged = QtCore.Signal(str, str)
    pickRequested = QtCore.Signal(str)
    nextRequested = QtCore.Signal(str, dict)
    backRequested = QtCore.Signal()
    showRequested = QtCore.Signal(dict)

    def __init__(self, workflow, parent=None):
        super().__init__(parent, acceptDrops=True)
        self.wf = workflow
        self.opts = {o["key"]: o for o in workflow.get("options", [])}
        self.files = {i["key"]: "" for i in workflow["inputs"]}
        self.values = {k: default(o) for k, o in self.opts.items()}
        self.errors, self.setters, self.rows = {}, {}, {}
        self.picking, self.outputs, self.ran = None, [], False
        scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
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
        if "example" in self.wf:
            ex = QtWidgets.QPushButton("Try with &example data", objectName="exampleButton")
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
        status.setForegroundRole(QtGui.QPalette.PlaceholderText)
        h.addWidget(badge)
        h.addWidget(label, 1)
        h.addWidget(status)
        box = QtWidgets.QWidget(objectName="stepBody")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(34, 0, 0, 0)
        self.lay.addWidget(head)
        self.lay.addWidget(box)
        self.steps.append((head, badge, label, status, n, title))
        return v

    def _inputs(self, v):
        self.slots = {}
        for i in self.wf["inputs"]:
            self.slots[i["key"]] = Slot(i, self)
            v.addWidget(self.slots[i["key"]])
        self.drop_note = QtWidgets.QLabel(objectName="dropNote", wordWrap=True, visible=False)
        v.addWidget(self.drop_note)

    def _form(self):
        f = QtWidgets.QFormLayout()
        f.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        return f

    def _settings(self, v):
        common = [o for o in self.opts.values() if not o.get("advanced")]
        advanced = [o for o in self.opts.values() if o.get("advanced")]
        self.common_form, self.adv_form = self._form(), self._form()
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

    def _option_row(self, form, o):
        key, t, label = o["key"], o["type"], o["label"]
        help_ = o.get("help", "") + "".join(f"\n• {c['label']}: {c['help']}" for c in o.get("choices", []) + o.get("items", []) if c.get("help"))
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
        else:
            name = QtWidgets.QLabel(label, objectName="optionLabel", wordWrap=True)
            name.setToolTip(o.get("help", ""))
            form.addRow(name, field)
        self.rows[key] = (form, field, err)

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
            w = name(QtWidgets.QSpinBox() if t == "int" else QtWidgets.QDoubleSpinBox())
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
            checks = {}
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
                self, acc, str(self.cwd() or ""), f"{acc} ({exts or '*'});;All files (*)")[0]) and w.setText(p))
            row.addWidget(b)
        if t == "atoms":
            b = QtWidgets.QPushButton("Pick in 3D", objectName="pickButton")
            b.setAccessibleName(f"Pick atoms for {acc} in the 3D view")
            b.setToolTip("Click atoms in the 3D view; each click adds one.")
            b.clicked.connect(lambda: self._pick(key))
            row.addWidget(b)
        return lambda v: w.setText(value_text(o, v).replace(";", " ") if t in ("atoms", "repeat") else str(v))

    def _rows_control(self, o, row, name):
        cols = o["columns"]
        table = name(QtWidgets.QTableWidget(0, len(cols)))
        table.setHorizontalHeaderLabels([c["label"] for c in cols])
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.setMinimumHeight(90)
        table.setTabKeyNavigation(False)  # Tab leaves the table, arrows move inside

        def read():
            return [{c["key"]: (table.item(r, n).text() if table.item(r, n) else "") for n, c in enumerate(cols)}
                    for r in range(table.rowCount())]

        def browse(r, n):
            if cols[n].get("type") == "file":
                exts = " ".join(f"*{e}" for e in cols[n].get("ext", []))
                p, _ = QtWidgets.QFileDialog.getOpenFileName(self, cols[n]["label"], str(self.cwd() or ""), f"Files ({exts or '*'})")
                if p:
                    table.setItem(r, n, QtWidgets.QTableWidgetItem(p))
        table.cellChanged.connect(lambda *_: self._set(o["key"], read()))
        table.cellDoubleClicked.connect(browse)
        side = QtWidgets.QVBoxLayout()
        add = QtWidgets.QPushButton("Add row", objectName="addRowButton")
        rem = QtWidgets.QPushButton("Remove", objectName="removeRowButton")
        add.clicked.connect(lambda: table.insertRow(table.rowCount()) or self._set(o["key"], read()))
        rem.clicked.connect(lambda: table.removeRow(table.currentRow() if table.currentRow() >= 0 else table.rowCount() - 1)
                            or self._set(o["key"], read()))
        side.addWidget(add)
        side.addWidget(rem)
        side.addStretch()
        row.addWidget(table, 1)
        row.addLayout(side)

        def set_(rows):
            table.setRowCount(len(rows))
            for r, cells in enumerate(rows):
                for n, c in enumerate(cols):
                    table.setItem(r, n, QtWidgets.QTableWidgetItem(str(cells.get(c["key"], ""))))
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
        toggle = _disclosure("Show &command", "commandToggle")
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
        self.placeholder.setForegroundRole(QtGui.QPalette.PlaceholderText)
        v.addWidget(self.placeholder)
        self.result_box = None

    # -- state
    def state(self):
        return {**self.files, **self.values}

    def cwd(self):
        if self.folder.text().strip():
            return Path(self.folder.text().strip())
        main = next((self.files[i["key"]] for i in self.wf["inputs"] if self.files[i["key"]]), "")
        return Path(main).resolve().parent if main else None

    def chosen(self):
        return chosen_for(self.wf, self.state(), self.cwd())

    def argv(self):
        return build_argv(self.chosen())

    def problems(self):
        out = problems_for(self.wf, self.state(), self.errors)
        if self.folder.text().strip() and not Path(self.folder.text().strip()).is_dir():
            out.append("The working folder under Advanced settings does not exist.")
        return out

    def set_input(self, key, path):
        self.files[key] = str(path)
        self.ran = False
        self._changed()
        self.inputChanged.emit(key, str(path))

    def set_option(self, key, value):
        self.values[key] = value
        self.errors.pop(key, None)
        with QtCore.QSignalBlocker(self.findChild(QtWidgets.QWidget, f"option_{key}")):
            self.setters[key](value)
        self._changed()

    def add_picked_atom(self, index: int):
        key = self.picking or next((k for k, o in self.opts.items() if o["type"] == "atoms"), None)
        if key and index not in self.values[key]:
            self.set_option(key, [*self.values[key], int(index)])

    def drop_files(self, paths):
        """Each file to the first empty slot that takes its extension, else the first that takes it. Returns {key: path}."""
        got, unused = {}, []
        for p in paths:
            fits = [i["key"] for i in self.wf["inputs"] if ext_ok(i["ext"], p)]
            key = next((k for k in fits if not self.files[k] and k not in got), fits[0] if fits else None)
            if key:
                got[key] = p
                self.set_input(key, p)
            else:
                unused.append(Path(p).name)
        self.drop_note.setText(f"Not used: {', '.join(unused)} (no input here takes that kind of file)." if unused else "")
        self.drop_note.setVisible(bool(unused))
        return got

    def load_example(self, examples_root):
        ex = self.wf["example"]
        for k in self.files:
            self.files[k] = ""
        for k, o in self.opts.items():
            self.set_option(k, default(o))
        for k, v in ex.get("options", {}).items():
            self.set_option(k, v)
        for k, name in ex["inputs"].items():
            self.set_input(k, str(Path(examples_root) / ex["folder"] / name))

    def show_results(self, outputs, ok, message):
        self.outputs, self.ran = list(outputs), True
        if self.result_box:
            self.result_box.setParent(None)  # gone at once, not at the next event loop turn
        self.placeholder.hide()
        box = self.result_box = QtWidgets.QWidget(objectName="resultBox")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        icon = QtWidgets.QLabel()
        icon.setPixmap(self.style().standardIcon(QtWidgets.QStyle.SP_DialogApplyButton if ok else QtWidgets.QStyle.SP_MessageBoxCritical).pixmap(20, 20))
        status = QtWidgets.QLabel(objectName="resultStatus", wordWrap=True)
        status.setText(("<b>Finished.</b> " if ok else "<b>The run failed.</b> ") + message.replace("&", "&amp;").replace("<", "&lt;"))
        status.setProperty("state", "ok" if ok else "problem")
        h = QtWidgets.QHBoxLayout()
        h.addWidget(icon, 0, QtCore.Qt.AlignTop)
        h.addWidget(status, 1)
        v.addLayout(h)
        if ok and not outputs:
            v.addWidget(QtWidgets.QLabel("It made no new files; the numbers are in the log.", wordWrap=True))
        for o in outputs:
            r = QtWidgets.QHBoxLayout()
            lab = QtWidgets.QLabel(f"{o.get('label') or o['kind']}: {Path(o['path']).name}", objectName="outputLabel", wordWrap=True)
            lab.setToolTip(str(o["path"]))
            b = QtWidgets.QPushButton("Show", objectName="showButton")
            b.setAccessibleName(f"Show {Path(o['path']).name}")
            b.clicked.connect(lambda _=False, o=o: self.showRequested.emit(o))
            r.addWidget(lab, 1)
            r.addWidget(b, 0, QtCore.Qt.AlignTop)
            v.addLayout(r)
        if ok and self.wf.get("next"):
            v.addWidget(QtWidgets.QLabel("<b>What next?</b>", objectName="nextTitle"))
            for x in self.wf["next"]:
                b = QtWidgets.QPushButton(x["text"], objectName="nextButton")
                b.setStyleSheet("text-align: left; padding: 4px 8px;")
                b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
                b.setToolTip(x["text"])
                b.clicked.connect(lambda _=False, x=x: self.nextRequested.emit(x["workflow"], self.carry(x)))
                v.addWidget(b)
        self.results.addWidget(box)
        self._changed()

    def carry(self, x):
        out = {}
        for target, src in x.get("carry", {}).items():
            if src.startswith("output:"):
                p = next((o["path"] for o in self.outputs if o["kind"] == src[7:]), "")
            else:
                p = self.files.get(src, "")
            if p:
                out[target] = str(p)
        return out

    # -- reactions
    def _set(self, key, value):
        self.values[key] = value
        self.ran = False
        self._changed()

    def _parse(self, o, text):
        key, t, err = o["key"], o["type"], None
        if t in ("atoms", "repeat"):
            toks = [s for s in re.split(r"[,\s;]+", text) if s]
            if t == "atoms":
                bad = [s for s in toks if not s.isdigit() or int(s) < o.get("base", 0)]
                value = [] if bad else [int(s) - o.get("base", 0) for s in toks]
                if bad:
                    err = f"“{o['label']}”: {', '.join(bad)} is not an atom number (numbers start at {o.get('base', 0)})."
            else:
                bad = [s for s in toks if not re.fullmatch(o.get("match", r"\S+"), s)]
                value = toks
                if bad:
                    err = f"“{o['label']}”: {', '.join(bad)} is not allowed here."
        else:
            value = text.strip()
            if t == "text" and o.get("match") and value and not re.fullmatch(o["match"], value):
                err = f"“{o['label']}”: {value} does not look right."
        self.errors[key] = err
        self._set(key, value)

    def _pick(self, key):
        self.picking = key
        self.pickRequested.emit(key)

    def _pick_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Working folder", str(self.cwd() or ""))
        if path:
            self.folder.setText(path)

    def _try_example(self):
        root = Path(tempfile.mkdtemp(prefix=f"nosgui-{self.wf['id']}-"))
        shutil.copytree(EXAMPLES / self.wf["example"]["folder"], root / self.wf["example"]["folder"])
        self.load_example(root)

    def _emit_run(self):
        if not self.problems():
            self.ran = True
            self.runRequested.emit({"workflow": self.wf["id"], "argv": self.argv(), "cwd": self.cwd(), "title": self.wf["title"]})
            self._changed()

    def _changed(self):
        state, probs = self.state(), self.problems()
        for i in self.wf["inputs"]:
            p = self.files[i["key"]]
            self.slots[i["key"]].show_state(p, p and file_problem(i["label"], i["ext"], p))
        for k, o in self.opts.items():
            form, field, err = self.rows[k]
            form.setRowVisible(field, visible(self.wf, o, state))
            err.setText(self.errors.get(k) or "")
            err.setVisible(bool(self.errors.get(k)))
        self.folder.setPlaceholderText(f"Automatic: {self.cwd()}" if self.cwd() and not self.folder.text() else "Automatic: the folder of the first input")
        outs = expected_outputs(self.wf, state)
        self.produce.setText("This will produce:\n" + "\n".join(
            f"•  {o['label']} ({output_name(o, self.wf, state).replace('*', '<n>')})" for o in outs) if outs else "")
        self.run_btn.setEnabled(not probs)
        self.problem.setText(probs[0] if probs else "Ready to run.")
        self.problem.setProperty("state", "problem" if probs else "ok")
        self.command.setPlainText(command_line(self.argv()))
        n_in = sum(1 for i in self.wf["inputs"] for p in [self.files[i["key"]]]
                   if (not p and i.get("required")) or (p and file_problem(i["label"], i["ext"], p)))
        done = [n_in == 0, n_in == 0 and not probs, self.ran, self.result_box is not None and self.ran]
        current = done.index(False) if False in done else None
        texts = {"done": "Done", "current": "Now", "todo": ""}
        for n, (head, badge, label, status, num, title) in enumerate(self.steps):
            s = "done" if done[n] else "current" if n == current else "todo"
            head.setProperty("state", s)
            badge.setText("✓" if s == "done" else str(num))
            badge.setStyleSheet({"done": "background: palette(highlight); color: palette(highlighted-text); border-radius: 13px;",
                                 "current": "border: 2px solid palette(highlight); border-radius: 13px; font-weight: bold;",
                                 "todo": "border: 1px solid palette(mid); color: palette(mid); border-radius: 13px;"}[s])
            badge.setAccessibleName(f"Step {num}, {title}: {s}")
            status.setText(texts[s])
            label.setEnabled(s != "todo")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.drop_files(paths)
            e.acceptProposedAction()
