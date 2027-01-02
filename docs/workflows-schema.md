# Workflow definitions

A workflow is one task in plain words ("Maps of the density and related fields"). The panel leads the user
through **1 Inputs → 2 Settings → 3 Run → 4 Results** and builds the NoSpherA2 command from the definition;
the user never sees a flag unless they open "Show command".

One JSON file per workflow in `src/nosgui/workflows/<id>.json`. `workflow.load_workflows()` validates every
file (unknown fields are refused, so a typo is an error, not a silently ignored setting) and sorts them by
`order`. Run `uv run pytest -q -p no:cacheprovider tests/test_workflow.py` after adding one: it checks the
schema, that the example reproduces its `tests.toml` case (or says how it was verified), and runs the example
through the library.

## Writing a new workflow

1. Find the working command lines in `.nosphera2/tests/tests.toml` and `.nosphera2/docs/wiki/Use-Cases.md`;
   check each flag, its arguments and its default in `.nosphera2/Src/core/options_parse.cpp`
   (the wiki's Command-Reference.md has the defaults).
2. Copy the closest existing definition (`maps.json` for "flags that switch outputs on",
   `basins.json` for positional commands such as `-topology <wfn>`, `tsc_hkl.json` for many settings).
3. Write the texts for a new PhD student: what it is for, when to change a setting and why. No flags in texts.
4. Pick a small `tests.toml` case for `example`; copy its input files into `src/nosgui/examples/<folder>/`
   (keep them small; prefer `tests/epoxide_gbw`). If no case runs this feature, do not borrow an unrelated one:
   write `verified` instead (see Example).
5. Run the tests; then look at the panel (see `tests/test_workflow.py` for how it is built offscreen).

## Fields

### Workflow (top level)

| Field | Req. | Meaning |
| --- | --- | --- |
| `id` | yes | Lower-case name, the same as the file name. |
| `title` | yes | Plain words, shown as the panel heading and on the start card. |
| `summary` | yes | One sentence for the start card. |
| `when` | yes | 2-3 sentences: when to use this and what you get. |
| `group` | yes | `"Refinement"`, `"Maps and surfaces"`, `"Analysis"` or `"Tools"`. |
| `order` | yes | Number; cards and lists sort by it. |
| `icon` | no | Generic icon name for the start card. |
| `inputs` | yes | List of file slots (below). |
| `options` | no | List of settings (below). |
| `fixed` | no | Flag dict always emitted, e.g. `{"-all_charges": ""}`. |
| `requires` | no | `[{"any": [keys], "message": "..."}]`: at least one of these inputs/options must be non-empty. Only the shown ones count; when none of them is shown the rule is skipped. For "this file is needed in this mode" prefer a conditional `required` on the input. |
| `outputs` | yes | What the run will produce, shown before it runs (below). |
| `next` | no | "What next?" buttons after a successful run (below). |
| `display` | yes in practice | What to draw and open after a run, in order (below). A test requires it in every definition. |
| `structure_from` | no | For tasks whose inputs have no `"structure": true`: the input whose file is the task's structure (a CIF, an .xyz; a crystal `.job` stands for the CIF it names), or `"none"`. The panel emits `structureRequested(path or None)`; a test checks that every example names a structure. |
| `example` | no | Bundled example; gives the "Try with example data" button (below). |
| `olex2` | no | `"har"` or `"flint"`: Olex2 does steps of this task. Run then queues the chain of jobs of `olex2.ROUTINES[...]` in a new folder beside the input, and the task is locked until a usable Olex2 is found. Its options may have no flag: the chain reads them. |
| `keywords` | no | More words the start page's search finds the task by (`["HAR", "tsc"]`): what people type that the title and summary do not say. File types of the inputs are found without. |
| `needs` | no | The "Needs" line of the start card, when the inputs do not say it (files that stand in a table). |
| `same_atoms` | no | Input keys whose files must hold the same atoms at the same places (`["wfn", "wfn2"]`): a warning beside Run when they do not. |
| `source_examples` | no | `{"dusk": {...}, "salted": {...}}`: one example per density source, same fields as `example` (see Density sources). |

### Input slot (`inputs[]`)

| Field | Req. | Meaning |
| --- | --- | --- |
| `key` | yes | Lower-case name; unique among inputs and options; used in templates as `{key}`. |
| `label` | yes | Plain words ("Wavefunction"). |
| `ext` | yes (files) | Accepted extensions with the dot, e.g. `[".gbw", ".fchk"]`. Dropped files go to the first empty shown slot that takes them, else to a row of a shown `rows` option with a `file` column for them. |
| `kind` | no | `"file"` (default) or `"folder"`: Browse picks a directory, a dropped folder lands here, no `ext` (`tsc_salted.json`: a folder of SALTED models). A folder slot with `ext` also takes one file of those extensions, and Browse asks which (a SALTED model: a folder or a `.salted` file); a folder without any such file in it is refused. |
| `spherical` | no | `true` or a condition: a `.fchk` with Cartesian d or f shells gets a warning beside Run, because the task needs spherical ones. |
| `flag` | no | Emitted as `flag path`. Without a flag the file is only used where a template names it. |
| `show_if` | no | Condition (as for options, below): the slot is shown, emitted, checked and used for the working folder only while it holds. |
| `required` | no | `true`: Run is disabled until it is given (only while the slot is shown). A condition such as `{"mode": "pair"}`: required only while that holds. |
| `editor` | no | Name of an editor the host window offers for this file (`"xcw"`): the slot gets an "Edit…" button that emits `editRequested(key, editor)`. The button shows once something is connected to that signal. |
| `missing` | no | The sentence shown when it is missing ("Choose a wavefunction file first."). Word it for the mode the slot belongs to. |
| `needs` | no | Plain-language requirement, always shown under the slot ("needs a contracted basis: .gbw, .fchk or .molden"). |
| `help` | no | Tooltip: what the file is for. |
| `structure` | no | `true`: the 3D view shows this file when it is set (main window listens to `inputChanged`). |
| `made` | no | `true` with `sources`: the run makes this density itself, a file is not offered. |
| `sources` | no | `["dusk", "salted"]` (either or both): the density this wavefunction slot gives can also be calculated now or predicted; see Density sources. One input per task. |

Paths are written relative to the working folder when they are inside it, else absolute; a path with a space is quoted.

### Option (`options[]`)

Common fields: `key`, `label`, `type` (required); `help` (plain language: why and when you would change it),
`default`, `advanced` (`true`: in the collapsed "Advanced settings"), `show_if`, `required` (`true` or a condition,
as for inputs), `placeholder`.

| `type` | Value | Turns into |
| --- | --- | --- |
| `bool` | true/false | `flag` (or the `flags` dict) when ticked. |
| `int`, `float` | number; `min`, `max`, `step`, `unit`, `decimals`, `min_text` (shown instead of the minimum, e.g. "All") | `flag value` when it differs from `default`. |
| `text` | string; optional `match` (regex) | `flag text` when not empty and not `default`. |
| `choice` | one of `choices[].value` (`default`: the first) | the chosen entry's `flags` dict, when it differs from `default`. |
| `checks` | list of `items[].value` | each ticked item's `flags` dict. |
| `file` | path; `ext` | `flag path`, or `{key}` in a template (then no `flag`). Example values are file names in the example folder. |
| `atoms` | list of 0-based indices; `base` (0 or 1 on the command line), `sep` (default `,`), `max` (most atoms; a new pick then replaces the oldest), `ranges` (`true`: runs of three or more written `2-4`, for flags that read ranges) | `flag 1,5`, or `{key}` in a template. Shown as the structure's labels (`C1, O3`), or 1-based numbers before a structure is loaded; typed as labels, numbers counted from 1, or ranges (`C2-C4`). A "Pick in 3D" button emits `pickRequested(key)`; `add_picked_atom(i)` appends. |
| `repeat` | list of strings; `match` validates each; `base` (0 or 1): numbers are typed counted from 1 and written counted from `base` | the flag once per value: `-MO 3 -MO 5`. |
| `rows` | list of `{column key: value}`; `columns` (below) | columns without `flag` go, row after row, after the option's `flag` (`-mtc a.gbw 0.1 b.gbw 0.2`); a column with its own `flag` collects its cells there (`-mtc_mult 1 1`). |

**Columns of `rows`**: `{key, label, type?, flag?, help?, default?, minus?, ...}` (`minus`: the prefix written for a
leading minus sign, for flags whose list a `-` would end: `"n"` turns -1 into `n1` for `-mtc_charge`; for `atoms` columns
`once`: an atom may be in one row only, and `every`: every atom of the molecule must be in a row, whose `charge` and `mult`
must fit its electrons). `type` is `text` (default), `int`,
`float` (checked as numbers), `file` (`ext`; double-click the cell to browse; example values are file names in
the example folder), `atoms` (`base`, `sep`, `ranges` as for the option; the value is a list of 0-based indices;
"Pick in 3D" beside the table adds picked atoms to the selected row) or `choice` (`choices: [{value, label}]`, a
drop-down per cell; default the first). `default` fills a new row; `help` is the column header's tooltip and is
listed under the option's "?". The table shows every row up to ten and grows as rows are added; its label sits
above it so it gets the full width.

`choices[]` and `items[]` entries: `value`, `label`, optional `flags`, optional `help` (listed under the option's "?").

**Defaults and `emit_default`.** For `int`, `float`, `text` and `choice`, `default` should be NoSpherA2's own
default; the value is then left out of the command while it equals it, which keeps the command short. Set
`"emit_default": true` when the default has to be written anyway, e.g. a choice between commands where the
default choice *is* the command (`basins.json`: "QTAIM and ELI-D basins" → `-eli_analysis`). The other types
emit only when ticked / non-empty.

**`show_if`** `{"other_key": wanted}`: the option is shown, and emitted, only while every condition holds.
`wanted` is a value, a list of values (any of them), or `true` (any non-empty value). For a `checks` option
it means "this item is ticked". It may name inputs too (`{"cif": true}`), and test a file's extension:
`{"wfn": {"ext": [".fchk", ".gbw"]}}`. A condition on a hidden input or option fails. Hidden options emit nothing.
The same conditions work for inputs (`show_if`, `required`), outputs and single choices: a choice entry with
`show_if` writes its flags only while it holds, and while it is chosen but does not hold Run is blocked with
"“Text cube to binary (.cubeb)” needs a .cube file as “Cube file”." (`cube_tools.json`).

### Flag dicts and templates

`fixed`, `flags` of bool/choice/check entries are `{"-flag": "value template"}`; `""` means a flag with no value.
In a template `{key}` is an input's path or an option's value (`{key.stem}`, `{key.name}` for files), and a
`[...]` group is left out when every option in it is at its default (and every input in it empty) — for trailing
optional positionals:

```
"-eli_analysis": "{wfn} [{res} {radius}]"   ->  -eli_analysis e.gbw         (res, radius at defaults)
                                            ->  -eli_analysis e.gbw 0.05 4  (radius changed)
"-topology": "{wfn}"                        ->  -topology e.gbw
"-hirshfeld_surface": "{asu} {pack}"        ->  -hirshfeld_surface asu.xyz pack.xyz
"-density_difference": "{wfn2}"             ->  with a "file" option or an input called wfn2
```

The panel gives the result to `forms.build_argv`, which orders the arguments (one-shot flags last, `-mtc_*`
after `-mtc`, NBO sub-options after their parent) — a definition never has to care about order. A flag that is
missing from `flags.json` is dropped by `build_argv`; `workflow.workflow_flags(defn)` lists every flag a
definition can emit so a test can check them.

### Outputs (`outputs[]`)

`{"key"?, "pattern", "kind", "label", "show_if"?, "if_taken"?}` (`if_taken`: the pattern when an earlier output already has that file name; `key`: a short unique name that `display` refers to; give every
output one). `pattern` is a file name relative to the working folder with
`{key}`/`{key.stem}` placeholders and `*` for "a number" (`{wfn.stem}_MO_*.{format}`); an option's value can
choose the extension (`format` is `"cube"` or `"cubeb"`). `kind` is one of `results.classify_outputs`' kinds:
cube, surface, tsc, nbo, fingerprint, table, wavefunction, log, other. Step 3 shows
"This will produce: • label (file name)" for every output whose `show_if` holds; the end-to-end test checks
that the example run makes each of them. The runner's log is `NoSpherA2.log`.
Step 4 labels each produced file with the label of the output it matches; logs and `other` files that `display`
does not name fold under "Other files (n)", and more than six results under "n more files".

### Display (`display[]`)

What the window shows first after a run, in order of preference: `{"output": <output key>, "as": ...}` plus

| Field | Meaning |
| --- | --- |
| `as` | `isosurface` (a cube), `surface` (an .obj), `points` (critical points parsed from a log), `table` (opened in Results by the view for that file, or `view`), `none` (only listed). |
| `primary` | `true`: this is drawn and selected when it was made; otherwise the first drawn (isosurface/surface/points) entry that was made is. At most one. |
| `colour_by` | Another output key mapped onto the surface (density coloured by the ESP, RDG by the signed density). |
| `values` | `"<output key>:<column>"`: per-face values from a table (`fingerprint:d_norm`, `surface_values:signed_rho`). |
| `iso`, `both_signs` | Starting isovalue; draw the negative lobe too (differences, orbitals, Laplacian). |
| `range`, `cmap`, `centre` | Colour range `[low, high]` (numbers, or `"{option}"` / `"-{option}"`), a matplotlib colour map name, the value drawn in the middle colour (white for `bwr_r`, d_norm 0). |
| `pick` | Which file of a `*` pattern: `first` (default, file-name order), `last` (the final lambda step), `all`, or a file name with `{key}`s (`{wfn.stem}_HDEF_{atom}.cube`: the atom the user chose). |
| `view` | A hint for the host which table to make of a log or plain file (`critical_points`, `npa`, `dipoles`, `charges`, `rgbi`, `eqc`, `pair_energies`, `interaction_energy`, `polarizabilities`, `fukui`, `fractal`, `bond_laplacian`, `bond_paths`, `bond_path_lengths`, `nci_scatter`, `fingerprint`, `xcw_lambda`: the XCW monitor, built from the job folder's `SCF.log` and the run log). |

Outputs the run did not make are skipped (a `colour_by` that is missing leaves the surface plain).
`WorkflowPanel.display_plan(outputs)` returns the resolved list: `{"key", "path", "as", "label", "primary", "output"}`
plus the optional fields that apply, paths resolved. The host draws the `primary` entry, opens every `table` entry
and lists the rest. `tests/test_workflow.py` (`SHOWN`) pins what each example run shows.

### What next (`next[]`)

`{"text": "Draw the density as maps", "workflow": "maps", "carry": {"wfn": "wfn", "tsc": "output:tsc"}}`, optional
`"options": {target option: value}` (the mode the carried file needs: `{"task": "to_binary"}` for a .tsc table), `"same": [option keys]` (what the
user set here goes on into the option of the same key and type there: the fragments of `pio.json` and `igmh.json`) and
`"show_if"` (a condition on this workflow: offer "to binary" only when the table made was text).
`carry` maps an input key **of the target** to an input key of this workflow, or to an output of this run:
`output:<kind>` (the first produced output of that kind), `output:<kind>:last` (the last in file-name order) or
`output:<kind>:<glob>` (the last matching file name, e.g. `output:wavefunction:NA2_*.wfn`, the final lambda step
of `xcw.json`). `load_workflows` refuses a target or option that does not exist, a carried input whose extensions
have nothing in common with the target's, and a carry into an input the target hides with its defaults plus `options`.
After a run only files the run used (shown inputs) or made are carried, and only when the target slot takes them; a
suggestion is offered only when every required target input it names in `carry` got a file (otherwise this run has
nothing to give: hirshfeld without a wavefunction offers no ESP surface). Required target inputs it does not carry are
named on the button: "… (then add: reflection file (.hkl))". The button emits `nextRequested({"target", "inputs",
"options"})`; the host opens the target and calls its `apply_carry(carry)`, which clears the panel first.

### Density sources (`"sources"`, `needs`, `source_examples`)

Most tasks read a wavefunction made beforehand with another program. An input with `"sources": ["dusk", "salted"]`
lets the user get the density in the same run instead. `load_workflows` adds (`workflow._expand`; these keys are
reserved in such a task):

| Key | What |
| --- | --- |
| `source` | choice "Density from": `file` (default, the slot as before), `dusk` "Calculate it now (DUSK)", `salted` "Predict it with a SALTED model" (writes `-SALTED {salted_model}`). Radio buttons at the top of step 1; it takes the slot's `show_if`. |
| `xyz` | input "Molecule" (.xyz), shown and required for dusk and salted; the task's structure. |
| `salted_model` | input "SALTED model", a folder or a `.salted` file (salted only). |
| `dusk_method`, `dusk_basis`, `dusk_charge`, `dusk_mult` | DUSK's settings under the molecule (dusk only); the lists are `source.DUSK_METHODS` / `DUSK_BASES`. |

and, with salted, a first "What next?" entry, after a prediction only: "Check how well the SALTED model knows this
molecule" (`salted_check.json`, `-SALTED_distance`).

The slot's path, which `{wfn}`, `{wfn.stem}`, its flag, the outputs and the carried files use, is then
`workflow.effective(d, state, cwd)`: the file; `<working folder>/<name>.owf.fchk` for dusk, `<name>` being
`source.dusk_name`: `<xyz stem>_<method>_<basis>[_q<charge>][_m<mult>]` (charge and multiplicity only when not 0 / 1,
other than letters, digits and `.+-` turned into `_`), so runs with other settings never share a file; the .xyz for salted.
The slot itself is hidden and not checked, and the working folder is the molecule's. `source` works in `show_if` like any
option (`{"source": ["file", "dusk"]}`). For what a prediction cannot give, mark the option, choice, check item, output
or next entry `"needs": "orbitals"` (only in a task that offers salted; `load_workflows` refuses other values): it is
hidden while the source is salted, a chosen choice moves to the first one allowed, outputs are not expected.

dusk is a stage before the task: Run writes `<name>.toml` (first line `source.MARK` and a hash of the .xyz content; a
toml of that name without the mark is the user's and blocks Run) and emits `"before": [{"argv": ["-occ", "<name>.toml"],
"title": "Calculating the wavefunction (DUSK)…", "makes": <the .owf.fchk>}]` in `runRequested`; the host runs it first
and the task once it ended and wrote that file anew, ahead of every job waiting then (`JobQueue.add(first=True)`), with
the inputs and values the panel had at Run (one run to the user: one Cancel, a failed SCF is the task's failure). When
the .owf.fchk is newer than the molecule and the toml, and the toml is the one Run would write (so the same molecule's
content as well), `before` is empty and step 4 says
"Using the wavefunction calculated before". After a dusk run step 4 lists the wavefunction with the SCF's
iterations and energy from `NoSpherA2_OCC.log`.

`source_examples` holds the example per source (`{"folder", "inputs", "options"?, "verified"}`, inputs naming `xyz`
and the task's other files, without `source`, which is the key); "Try with example data" loads the one of the chosen
source. A folder slot taking `.salted` that an example leaves out gets the model of NoSpherA2's tests
(`source.example_model()`: `NOS_REPO/tests/SALTED/Model`, 28 MB, not bundled); without it the button is disabled for
that source and the tests skip. `tests/test_workflow_sources.py` runs every task's example per source through the
library and pins what is drawn and opened (`SHOWN`).

A task whose density is not one wavefunction slot offers SALTED with plain schema: a choice whose `salted` entry writes
`-SALTED {salted_model}` and a `salted_model` folder input (`ext: [".salted"]`, which the example then gets from
`source.example_model()`) shown for it. `hirshfeld_surface.json`: "Electrostatic potential from" a wavefunction file or a
prediction of the molecule's .xyz (an output of its own, `esp_salted`, since show_if cannot say "wfn or salted");
`interaction_energy.json`: the mode "Two molecules, densities predicted by a SALTED model" (both molecules .xyz, a
charge each, no fitting basis). `tests/test_workflows_d.py` runs both.

### Example (`example`)

`{"folder", "inputs": {key: file name}, "options"?: {key: value}, "test": "<tests.toml case>", "differs"?: {flag: why}}`,
or, when no `tests.toml` case runs the feature, `"verified": "<one line: how it was checked>"` in place of `test`
and `differs` (exactly one of `test` and `verified`).
Files live in `src/nosgui/examples/<folder>/`; `file` options and `file` columns of rows name files there too.
"Try with example data" copies that folder to a new temporary folder (or loads from the host's
`examples_root`) and fills the panel. The test compares the panel's command with the case's `args` as flag →
value mappings (numbers compared as numbers, `[defaults]` not included); every deliberate difference is listed in
`differs` with the reason, and each listed flag must really differ. Do not point `test` at an unrelated case just
to have one (a long `differs` list is the sign): say in `verified` what really was checked.

## A complete example, commented

`basins.json`, shortened to one option of each kind it uses. JSON has no comments; strip the `//` lines.

```jsonc
{
  "id": "basins",                                   // = file name
  "title": "Critical points and basins (QTAIM, ELI-D)",
  "summary": "Find the bond and ring critical points of the density, or integrate atomic charges and ELI-D bond and lone-pair populations.",
  "when": "Use this to put numbers on bonding: ... The tables go into the log and into text files next to the wavefunction.",
  "group": "Analysis",
  "order": 30,
  "icon": "basins",
  "inputs": [
    {"key": "wfn", "label": "Wavefunction", "required": true, "structure": true,   // shown in the 3D view
     "ext": [".gbw", ".fchk", ".fch", ".wfx", ".wfn", ".molden", ".ffn"],
     "missing": "Choose a wavefunction file first.",                               // Run's first problem
     "needs": "With orbitals: .gbw, .fchk, .wfx, .wfn or .molden. A fitted density (.npy) has none.",
     "help": "The calculation whose density is analysed."}                         // no "flag": positional
  ],
  "options": [
    {"key": "analysis", "label": "What to compute", "type": "choice", "default": "basins",
     "emit_default": true,                         // the default choice is itself a command: always write it
     "help": "Critical points take seconds and need no settings. The basin integrations take longer ...",
     "choices": [
       {"value": "basins", "label": "QTAIM and ELI-D basins",
        "flags": {"-eli_analysis": "{wfn} [{res} {radius}]"},   // trailing pair only when changed
        "help": "Atomic charges, volumes and delocalisation indices, plus ..."},
       {"value": "topology", "label": "Critical points only", "flags": {"-topology": "{wfn}"}}
     ]},
    {"key": "acc", "label": "Accuracy", "type": "choice", "default": "2",        // NoSpherA2's -acc default
     "show_if": {"analysis": ["basins", "qtaim"]},                              // not for critical points
     "help": "How fine the integration grid is. Use Very high for numbers you publish ...",
     "choices": [
       {"value": "1", "label": "Low (quick test)", "flags": {"-acc": "1"}},
       {"value": "2", "label": "Normal", "flags": {"-acc": "2"}},              // at default: not written
       {"value": "4", "label": "Very high (slow)", "flags": {"-acc": "4"}}
     ]},
    {"key": "contributions", "label": "Split each ELI-D basin into atoms and orbitals",
     "type": "bool", "flag": "-eli_contributions", "show_if": {"analysis": "basins"},
     "help": "Adds a table saying which atoms and which localised orbitals fill each basin ..."},
    {"key": "res", "label": "Grid spacing", "type": "float", "default": 0.05,   // no flag: used in the template
     "min": 0.01, "max": 0.5, "step": 0.01, "unit": "Å", "advanced": true,
     "show_if": {"analysis": ["basins", "qtaim"]},
     "help": "Keep 0.05 Å: coarser grids can invent attractors in the middle of C-C bonds."},
    {"key": "radius", "label": "Margin around the molecule", "type": "float", "default": 3.0,
     "min": 1.0, "max": 30.0, "step": 0.5, "unit": "Å", "advanced": true,
     "show_if": {"analysis": ["basins", "qtaim"]}, "help": "..."}
  ],
  "outputs": [
    {"key": "qtaim", "pattern": "{wfn.stem}.qtaim_log", "kind": "table",
     "label": "QTAIM table: charges, volumes, delocalisation indices", "show_if": {"analysis": ["basins", "qtaim"]}},
    {"key": "eli", "pattern": "{wfn.stem}.eli_log", "kind": "table",
     "label": "ELI-D table: bond, lone-pair and core populations", "show_if": {"analysis": "basins"}},
    {"key": "log", "pattern": "NoSpherA2.log", "kind": "log", "label": "Critical points of the density, in the run log"}
  ],
  "display": [                                      // what the window shows first after the run
    {"output": "log", "as": "points", "view": "critical_points", "primary": true},
    {"output": "qtaim", "as": "table"}, {"output": "eli", "as": "table"}
  ],
  "next": [
    {"text": "Draw the density, Laplacian or ELI-D as maps", "workflow": "maps", "carry": {"wfn": "wfn"}}
  ],
  "example": {
    "folder": "epoxide",                                   // src/nosgui/examples/epoxide/epoxide.gbw
    "inputs": {"wfn": "epoxide.gbw"},
    "options": {"contributions": true, "no_spin_eli": true},
    "test": "ELI_contributions_epoxide"     // -no_spin_eli -eli_contributions -eli_analysis epoxide.gbw
  }
}
```

## The panel (`workflow.WorkflowPanel`)

Signals: `runRequested(dict)` (`{"workflow", "argv", "cwd", "title", "before"}`; `before`: jobs to run first, see Density sources), `cancelRequested()` (Run reads "Cancel"
while the job is queued or running), `inputChanged(key, path)`, `structureRequested(path or None)` (the task's
structure changed: show it, or empty the view when None), `pickRequested(option key, "" to end picking)`, `pickedChanged()` (`picked_atoms()` is another list now), `nextRequested(dict)`
(`{"target", "inputs", "options"}`), `backRequested()`, `showRequested(output dict)`, `adjustRequested(output dict)`,
`editRequested(input key, editor)`, `exampleRequested()` (before the example loads), `logRequested()` ("Show log"
after a failed run), `viewMoleculeRequested()` ("From 3D view" on the source's Molecule slot, shown by
`offer_view_molecule(on)`: the host writes the view's molecule as DUSK takes it and sets it with a note).
Methods: `WorkflowPanel(workflow, parent=None, examples_root=None)`, `set_input(key, path, note="")` (note: shown in
the slot in place of "Ready."), `set_option`, `source()` ("file", "dusk" or "salted"), `example()` (the one "Try with example data" loads now), `dusk_stage()`, `add_picked_atom`,
`set_atom_labels(labels)` (the structure's `C1, O3, ...`; call it when a structure loads), `set_blocked(reason)`
(Run refused for a reason of the host's, shown like a problem; `None` lifts it), `set_examples_root(path)`,
`chosen`, `argv`, `problems`, `load_example(root)`, `apply_carry(carry)`, `reset()`, `structure()`,
`set_job_state(state, info="", fraction=None, elapsed=None)` (`queued` with "1 job ahead", `running` with the step,
a fraction or None for busy and the elapsed seconds, `cancelled`, `idle`: step 3 says Queued / Running… / Cancelled,
the previous results are greyed and marked "From the previous run" while a new one is on its way; a cancel is not a
failure), `show_results(outputs, ok, message)` (done or failed; a failure with the message "Cancelled." is a cancel;
after success steps 1-2 fold to one line each, "Wavefunction: epoxide.gbw" and "2 settings changed: …", that open on
a click, and the panel scrolls step 4 to the top itself), `display_plan(outputs)`, `drop_files(paths)`, `cwd()`.
Pure helpers for tests and other modules: `validate`, `effective(defn, state, cwd)`, `source_slot`, `sourced`, `lacks`, `chosen_for(defn, state, cwd)`, `problems_for`,
`expected_outputs`, `output_name`, `declared`, `display_plan_for`, `structure_for`, `carry_problems`, `next_missing`,
`workflow_flags`, `parse_atoms`, `atoms_text`, `carried`.

Settings and presets: `values()` (option values, no input files) and `set_values(dict)` (checked against the
definition; returns notes on what it skipped or clamped) let the host repeat a job: store `values()` with the inputs,
later `apply_carry({"inputs": ...})` then `set_values(...)`. `apply_preset(name or dict)` (None: default settings),
`current_preset()` (the name while the values equal it, else None) and `presetChanged(str)`; `save_preset`,
`rename_preset`, `delete_preset`, `export_preset(path)`, `import_preset(path)` are what the "Settings:" row calls.

The working folder is the folder of the first shown input that is set; "Working folder" under Advanced overrides
it. When neither gives one, Run is blocked: "Choose a working folder under Advanced settings: no input file says
where to run."

## Presets (`presets.py`, `presets/<workflow id>/*.json`)

A preset is a named set of option values for one workflow, so settings that work are set once and can be shared:
`{"workflow", "name", "values", "note"?, "created", "app", "schema"}`. `values` holds only options that differ from
the defaults; input files are never in it, file-valued options (a `file` option, `rows` with a `file` column) only
when "Include file options" was ticked. Built-in presets ship in `src/nosgui/presets/<workflow id>/` (read-only; take
values from the wiki and say where in `note`, which is the combo's tooltip); the user's live in
`<data folder>/presets/<workflow id>/`, one file each, and the last run's settings of each task in
`<data folder>/presets/_last/<workflow id>.json` (restored when the task is opened: "Using your settings from last
time · Reset"). The data folder follows `NOSGUI_SETTINGS` as `project.settings_for` does; outside the app without it
there is none, so tests and scripts never touch the owner's presets.
`presets.check(workflow, preset)` validates against the definition as it is now: a preset of another workflow is
refused, unknown options skipped, numbers outside min/max clamped, unknown choices skipped, each with a note.
`tests/test_presets.py` checks every built-in preset and runs it with the workflow's example.

## Styling hooks

Object names (all plain Qt widgets; colours come from the palette, so light and dark both work).
Dynamic property `state` is `"done" | "current" | "todo" | "problem"` (a failed run) on `stepHeader`, `"ok" | "problem" | "empty"` on
`inputSlot`, `"ok" | "problem"` on `problemLabel` and `resultStatus`.

| objectName | Widget |
| --- | --- |
| `workflowPanel` | the scrolled body |
| `backButton` | "‹ All tasks" |
| `workflowTitle`, `workflowWhen` | heading and the "when" text |
| `exampleButton` | "Try with example data" |
| `stepHeader`, `stepBadge`, `stepTitle`, `stepStatus`, `stepBody` | one per step; the badge shows the number or ✓ (coloured in theme.py by `#stepBadge` and the header's `state`) |
| `inputSlot`, `slotTitle`, `slotFile`, `slotIcon`, `slotState`, `slotNeeds`, `browseButton`, `editButton` | an input slot |
| `dropNote` | "Not used: …" after a drop |
| `optionLabel`, `optionField`, `optionError`, `helpButton`, `option_<key>` | a settings row; the control is `option_<key>` |
| `pickButton`, `addRowButton`, `removeRowButton` | atoms and rows controls |
| `presetRow`, `presetCombo`, `presetSave`, `presetMenu`, `presetNote` | "Settings: [preset ▾] [Save as…] [⋯]" at the top of step 2; the note under it ("Changed: …", "Using your settings from last time · Reset") |
| `advancedToggle`, `advancedBox`, `folderEdit` | Advanced settings |
| `option_source`, `source_<file|dusk|salted>`, `duskBox` | "Density from" and its radio buttons; DUSK's settings under the molecule |
| `produceLabel` | "This will produce: …" |
| `stepSummary` | the one-line summary of a folded step 1 or 2 (click: open it) |
| `runButton`, `problemLabel`, `runProgress` | Run (Cancel while busy) and the first problem / "Ready to run." / "Running: …"; the progress bar |
| `previousNote`, `moreOutputs` | "From the previous run" above greyed results; "Other files (n)" / "n more files" |
| `commandToggle`, `commandBox`, `commandText`, `copyButton` | Show command |
| `resultsPlaceholder`, `resultBox`, `resultStatus`, `logButton`, `outputLabel`, `showButton`, `nextTitle`, `nextButton` | Results |
