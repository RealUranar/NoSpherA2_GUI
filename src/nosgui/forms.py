import json, re, shlex
from pathlib import Path
from PySide6 import QtCore, QtWidgets

from nosgui.results import start_in

SCHEMA = json.loads((Path(__file__).with_name("flags.json")).read_text(encoding="utf-8"))
FILE_ARG = re.compile(r"file|wfn|cif|hkl|tsc|npy|cube|xyz|toml|dir|<in>|<out>|<table>", re.I)
ARG = re.compile(r"<[^<>]*>|\[[^\[\]]*\]")  # one argument in a syntax
NUMBERS = {"<d>", "<r>", "<w>", "<f>", "<F>", "<n>", "<kcal>", "<MB>", "<bohr>", "<eps>", "<0..4>", "<root>"}  # syntaxes of one number


def one_file(syntax):
    """True for an option whose first argument is its only file."""
    files = [bool(FILE_ARG.search(a)) and "files" not in a for a in ARG.findall(syntax)]
    return files[:1] == [True] and sum(files) == 1 and "..." not in ARG.sub("", syntax)


def split_reps(text, sep=";"):
    """Shell-style split, backslashes kept (Windows paths), an unquoted ';' starts a repetition (sep="": it is a letter like any other).
    Returns a list of argument lists; [[]] for empty text."""
    lex = shlex.shlex(text.replace("\\", "\\\\"), posix=True, punctuation_chars=sep)
    lex.whitespace_split = True
    lex.commenters = ""  # nothing on a NoSpherA2 command line is a comment; D:\run#2 is a path
    try:
        tokens = list(lex)
    except ValueError:  # unbalanced quote while typing
        tokens = text.split()
    reps = [[]]
    for t in tokens:
        if sep and set(t) == {";"}:
            reps.append([])
        else:
            reps[-1].append(t)
    return [r for r in reps if r] or [[]]


def split_args(text):
    return [a for r in split_reps(text) for a in r]


def build_argv(chosen, extra=""):
    """chosen: {flag: value text or list of arguments}, in any order. Text is split shell-style and a ';' in it
    repeats the flag (-MO 3;5); a list (paths from pickers) is taken as it is, never split.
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
        v = chosen[f["flag"]]
        for rep in split_reps(v) if isinstance(v, str) else [v]:
            group += [f["flag"], *rep]
    return grid + head + mtc + split_reps(extra, "")[0] + shots + subs


class FlagForm(QtWidgets.QWidget):
    """Every NoSpherA2 flag, one row each under its section heading; the search box filters rows and sections."""
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows, self.text, self.sections = {}, {}, {}
        self.search = QtWidgets.QLineEdit(placeholderText="Search flags and descriptions, e.g. resolution, esp, hkl",
                                          clearButtonEnabled=True)
        self.search.setAccessibleName("Search options")
        self.search.textChanged.connect(self.filter)
        self.none = QtWidgets.QLabel("No option matches.", objectName="hintLabel", visible=False)
        page = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(page)
        for f in SCHEMA:
            if f["section"] not in self.sections:
                head = QtWidgets.QLabel(f["section"].split(". ", 1)[1], objectName="groupHeading")
                form = QtWidgets.QFormLayout()
                form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
                col.addSpacing(6)
                col.addWidget(head)
                col.addLayout(form)
                self.sections[f["section"]] = (head, form, [])
            head, form, flags = self.sections[f["section"]]
            form.addRow(*self._row(f))
            flags.append(f["flag"])
            self.text[f["flag"]] = " ".join([f["flag"], *f["aliases"], f["desc"]]).lower()
        col.addStretch(1)
        scroll = QtWidgets.QScrollArea(widgetResizable=True, frameShape=QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.search)
        lay.addWidget(self.none)
        lay.addWidget(scroll, 1)

    def filter(self, text):
        """Shows the rows whose flag, alias or description holds every word of text (ticked rows always). Returns the count."""
        words, n = text.lower().split(), 0
        for head, form, flags in self.sections.values():
            shown = 0
            for flag in flags:
                ok = all(w in self.text[flag] for w in words) or self.rows[flag][0].isChecked()
                form.setRowVisible(self.rows[flag][0], ok)
                shown += ok
            head.setVisible(bool(shown))
            n += shown
        self.none.setVisible(not n)
        return n

    def _row(self, f):
        box = QtWidgets.QCheckBox(f["flag"] + (" (one-shot)" if f["one_shot"] else ""))
        tip = f["desc"] + (f"\nDefault: {f['default']}" if f["default"] else "") + \
            (f"\nAlso: {' '.join(f['aliases'])}" if f["aliases"] else "") + \
            ("\nOne-shot: the parser stops here, so it is placed last." if f["one_shot"] else "")
        box.setToolTip(tip)
        box.toggled.connect(self.changed)
        edit = None
        right = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        if f["nargs"] != "0":
            line = QtWidgets.QHBoxLayout()
            edit = QtWidgets.QLineEdit(placeholderText=f["syntax"] or "values (see tooltip)")
            edit.setToolTip(tip + "\nSeparate repetitions of the flag with ';'.")
            edit.setAccessibleName(f"Value of {f['flag']}")
            edit.textEdited.connect(lambda t, b=box: b.setChecked(bool(t.strip())) or self.changed.emit())
            line.addWidget(edit, 1)
            if FILE_ARG.search(f["syntax"]):
                pick = QtWidgets.QToolButton(text="…")
                pick.setAccessibleName(f"Choose a file for {f['flag']}")
                pick.clicked.connect(lambda _=False, e=edit, b=box, one=one_file(f["syntax"]): self._pick(e, b, one))
                line.addWidget(pick)
            lay.addLayout(line)
        desc = re.sub(r"`|\[([^\]]*)\]\([^)]*\)", lambda m: m[1] or "", f["desc"].replace("**", ""))  # strip markdown
        label = QtWidgets.QLabel(desc.split("\n")[0], toolTip=tip, wordWrap=True, objectName="hintLabel")
        policy = label.sizePolicy()  # its own, which keeps the height for the wrapped text
        policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Ignored)
        label.setSizePolicy(policy)
        lay.addWidget(label)
        self.rows[f["flag"]] = (box, edit)
        return box, right

    def _pick(self, edit, box, one=False):
        """one: the option takes one file, so the new one replaces it (what follows it stays); else it is added."""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose file", start_in(self))
        if path:
            path = f'"{path}"' if re.search(r"[\s;']", path) else path
            text = edit.text().strip()
            if one and len(split_reps(text)) == 1 and not text.endswith(";"):
                old = re.match(r"""("[^"]*"|'[^']*'|\S+)\s*""", text)
                if old and re.search(r"[\\/.]", old[1]) and not re.fullmatch(r"[-+.\d]+", old[1]):  # a file, not the value after it
                    text = text[old.end():]
                edit.setText(f"{path} {text}".strip())
            else:
                edit.setText(f"{text} {path}".strip())
            box.setChecked(True)
            self.changed.emit()

    def clear(self):
        """No option ticked, no value left."""
        with QtCore.QSignalBlocker(self):
            for box, edit in self.rows.values():
                box.setChecked(False)
                if edit:
                    edit.clear()
        self.search.clear()
        self.changed.emit()

    def chosen(self):
        return {f: (e.text().strip() if e else "") for f, (b, e) in self.rows.items() if b.isChecked()}

    def problem(self):
        """What is wrong with a ticked option's value, as far as its syntax says for certain; "" when nothing is."""
        for f in SCHEMA:
            box, edit = self.rows[f["flag"]]
            if not box.isChecked() or edit is None:
                continue
            reps = split_reps(edit.text())
            if re.match(r"[1-9]", f["nargs"]) and f["syntax"] and reps == [[]]:
                return f"{f['flag']} needs a {'file' if one_file(f['syntax']) else 'value'}: give it, or untick the option."
            for v in (r[0] for r in reps if r and f["syntax"] in NUMBERS):
                try:
                    float(v)
                except ValueError:
                    return f"{f['flag']}: {v} is not a number." + (f" Write {v.replace(',', '.')}, with a point." if re.fullmatch(r"-?\d*,\d+", v) else "")
        return ""

    def value(self, flag):
        box, edit = self.rows[flag]
        return split_args(edit.text()) if box.isChecked() and edit else []
