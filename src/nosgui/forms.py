import json, re, shlex
from pathlib import Path
from PySide6 import QtCore, QtWidgets

SCHEMA = json.loads((Path(__file__).with_name("flags.json")).read_text(encoding="utf-8"))
FILE_ARG = re.compile(r"file|wfn|cif|hkl|tsc|npy|cube|xyz|toml|dir|<in>|<out>|<table>", re.I)


def split_reps(text):
    """Shell-style split, backslashes kept (Windows paths), an unquoted ';' starts a repetition.
    Returns a list of argument lists; [[]] for empty text."""
    lex = shlex.shlex(text.replace("\\", "\\\\"), posix=True, punctuation_chars=";")
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:  # unbalanced quote while typing
        tokens = text.split()
    reps = [[]]
    for t in tokens:
        if set(t) == {";"}:
            reps.append([])
        else:
            reps[-1].append(t)
    return [r for r in reps if r] or [[]]


def split_args(text):
    return [a for r in split_reps(text) for a in r]


def build_argv(chosen, extra=""):
    """chosen: {flag: value text}, in any order. A ';' in the value repeats the flag (-MO 3;5).
    The parser stops at a one-shot flag (Troubleshooting.md "flag order matters"), and the NBO
    parents are one-shot flags that read their -nbo_*/-nrt* sub-options from the tokens after them.
    -eli_analysis/-qtaim/-fba reset -resolution/-radius written before them.
    So: grid presets, plain options, -mtc_* after the -mtc list, the extra text, one-shot flags, NBO sub-options."""
    grid, head, mtc, shots, subs = [], [], [], [], []
    for f in SCHEMA:
        if f["flag"] not in chosen:
            continue
        group = shots if f["one_shot"] else subs if f["nbo_sub"] else grid if f["sets_grid"] else \
            mtc if f["flag"].startswith("-mtc_") else head
        for rep in split_reps(chosen[f["flag"]]):
            group += [f["flag"], *rep]
    return grid + head + mtc + split_args(extra) + shots + subs


class FlagForm(QtWidgets.QTabWidget):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = {}
        pages = {}
        for f in SCHEMA:
            if f["section"] not in pages:
                page = QtWidgets.QWidget()
                pages[f["section"]] = QtWidgets.QFormLayout(page)
                scroll = QtWidgets.QScrollArea(widgetResizable=True)
                scroll.setWidget(page)
                self.addTab(scroll, f["section"].split(". ", 1)[1][:24])
                self.setTabToolTip(self.count() - 1, f["section"])
            pages[f["section"]].addRow(*self._row(f))

    def _row(self, f):
        box = QtWidgets.QCheckBox(f["flag"] + (" (one-shot)" if f["one_shot"] else ""))
        tip = f["desc"] + (f"\nDefault: {f['default']}" if f["default"] else "") + \
            (f"\nAlso: {' '.join(f['aliases'])}" if f["aliases"] else "") + \
            ("\nOne-shot: the parser stops here, so it is placed last." if f["one_shot"] else "")
        box.setToolTip(tip)
        box.toggled.connect(self.changed)
        edit = None
        right = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        if f["nargs"] != "0":
            edit = QtWidgets.QLineEdit(placeholderText=f["syntax"] or "values (see tooltip)")
            edit.setToolTip(tip + "\nSeparate repetitions of the flag with ';'.")
            edit.textEdited.connect(lambda t, b=box: b.setChecked(bool(t.strip())) or self.changed.emit())
            edit.setMinimumWidth(160)
            lay.addWidget(edit, 2)
            if FILE_ARG.search(f["syntax"]):
                pick = QtWidgets.QToolButton(text="…")
                pick.clicked.connect(lambda _=False, e=edit, b=box: self._pick(e, b))
                lay.addWidget(pick)
        desc = re.sub(r"`|\[([^\]]*)\]\([^)]*\)", lambda m: m[1] or "", f["desc"])  # strip markdown
        label = QtWidgets.QLabel(desc[:70] + ("…" if len(desc) > 70 else ""), toolTip=tip)
        label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        lay.addWidget(label, 3)
        self.rows[f["flag"]] = (box, edit)
        return box, right

    def _pick(self, edit, box):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self)
        if path:
            path = f'"{path}"' if " " in path else path
            edit.setText((edit.text() + " " + path).strip())
            box.setChecked(True)
            self.changed.emit()

    def chosen(self):
        return {f: (e.text().strip() if e else "") for f, (b, e) in self.rows.items() if b.isChecked()}

    def value(self, flag):
        box, edit = self.rows[flag]
        return split_args(edit.text()) if box.isChecked() and edit else []
