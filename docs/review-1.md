# Review 1: guided-app branch, non-GUI modules and workflow definitions

Scope: `workflow.py` + 26 `workflows/*.json` + `docs/workflows-schema.md`, `runner.py`, `worker.py`, `forms.py`,
`results.py`, `structure.py`, `crystal.py`, `views.py`, `xcw.py`, `start.py`, `theme.py` (skimmed), `tools/gen_flags.py`,
`tools/make_bundle.py`. Reviewed on 2026-12-19 against the working tree of `guided-app` (uncommitted edits included).
`main.py`, `project.py`, `viewer.py`, `scene_*.py`, `occ.py` were only skimmed for how they call these modules.

Every reproduction below was run by me unless marked **unverified**. Scratch scripts live outside the repo; the
snippets here are the minimal versions. `S` is any scratch folder; run from the repo root with `uv run python`.

Counts: **2 critical, 8 major, 16 minor**, plus 15 text findings.

---

## Critical

### C1. A job whose working folder does not exist hangs the queue for good
`src/nosgui/runner.py:57-61` (start), `:163-171` (`JobQueue._next`).
`QProcess.start` with a missing working directory fails with `FailedToStart`; `finished` is never emitted, `errorOccurred`
is not connected, so `Runner.finished` never fires. The job stays "running", `JobQueue.current` is never cleared, every
later job stays "queued" forever, and Cancel cannot help (`proc.kill()` on a process that never started does nothing).
Reachable from the guided panel when the folder is renamed/deleted while earlier jobs are queued, and from the All-options
form directly.
```python
q = JobQueue(); fin = []; q.jobFinished.connect(fin.append)
q.add(DLL, S / "missing", ["-wfn", "epoxide.gbw", "-rho"], "first")
q.add(DLL, good_dir, ["-wfn", "epoxide.gbw", "-rho", "-resolution", "0.5"], "second")
# after 20 s of event loop: [('first', 'running'), ('second', 'queued')]
```
Fix: connect `proc.errorOccurred` and, for `FailedToStart`, finish the job as failed with a plain message (and check
`Path(cwd).is_dir()` in `Runner.start`/`JobQueue._next` before starting).

### C2. The worker imports Python modules from the job's folder (code execution from data folders)
`src/nosgui/runner.py:57-61`; same pattern in `structure.gbw_structure` (`structure.py`, `subprocess.run([... "-m", "nosgui.worker"])`, GUI's cwd).
The worker is started as `python -m nosgui.worker` with the job folder as working directory; `-m` puts the cwd first on
`sys.path`, so a `json.py`, `ctypes.py` (or a `nosgui/` folder) in the user's data folder is imported and executed when
the user presses Run. A downloaded dataset folder is enough. Also applies to the bundled build.
```text
mkdir S/shadow; copy epoxide.gbw; write S/shadow/json.py containing: raise SystemExit(3)
JobQueue().add(DLL, S/"shadow", ["-wfn","epoxide.gbw","-rho","-resolution","0.5"])
-> status failed, code 3, error 'USER json.py WAS IMPORTED' (verified)
```
Fix: start the worker with `-P` (Python 3.11+: do not prepend the cwd) or `-I`, or start it in a neutral directory and
let the worker `chdir` (it already does).

---

## Major

### M1. A path containing `#` (and no space) is cut at the `#`
`src/nosgui/workflow.py:281` (`quote`), `src/nosgui/forms.py:12` (`split_reps`).
`build_argv` re-splits every value with `shlex.shlex(posix=True)`, whose default `commenters` is `#`. `quote()` quotes only
whitespace, `;` and `"`, so `D:\data\run#2\x.gbw` becomes `-wfn D:\data\run`, and the run fails with "wavefunction does not
exist". The same happens in the All-options form (`FlagForm._pick` quotes only paths with spaces).
```python
st = {"wfn": r"S\odd\run#2\epoxide.gbw", "cif": "", "maps": ["rho"], "mo": [], "res": 0.5, "radius": 2.0, "format": "cube", "cpus": 0}
build_argv(W.chosen_for(maps_def, st, S))  # -> ['-wfn', 'odd\\run', ...]  (verified)
```
Spaces, `'`, `;`, a backslash in a folder name and cp1252 letters (Ünïcode) all survived and ran (verified).
Fix: set `lex.commenters = ""` in `split_reps` (nothing on a NoSpherA2 command line is a comment).

### M2. "Add atom labels" (tsc_tools) runs without a CIF, exits 0 and writes nothing
`src/nosgui/workflows/tsc_tools.json:40` (`labels` choice), input `cif` has no `required`.
Without the CIF the command is `-tsc_labels fixture.tscb`; the parser then only sets `label_tsc_output` and, with nothing
else to do, prints the help and returns 0 (`options_parse.cpp:1001-1019`). The panel reports "Finished", the promised
`fixture.labels.tsc` does not exist.
```python
q = WorkflowPanel(tsc_tools); q.load_example(root); q.set_option("task", "labels")
q.problems()  # [] ; q.argv() == ['-tsc_labels', 'fixture.tscb']  -> exit 0, no output (verified)
```
Fix: on input `cif` add `"required": {"task": "labels"}` (and a `missing` sentence).

### M3. Run stays enabled and silently does nothing when an input file vanished after it was chosen
`src/nosgui/workflow.py:1242-1246` (`_emit_run`).
`problems()` is re-checked on click and refuses, but `_changed()` is not called, so the button stays enabled, the label
still says "Ready to run." and nothing happens.
```python
p = WorkflowPanel(maps); p.load_example(root); os.remove(root/"epoxide/epoxide.gbw"); p.run_btn.click()
# emitted 0 runRequested, enabled True, problem label 'Ready to run.' (verified)
```
Fix: call `self._changed()` in the refusing branch of `_emit_run` (it then shows "epoxide.gbw ... does not exist (any more)").

### M4. Unit cell and cluster contain duplicate atoms for polymers and molecules on special positions
`src/nosgui/crystal.py:359-380` (`_cell_molecules`), used by `packing`/`unit_cell` (`:409-436`) and `cluster` (`:439`).
`complete_molecules` stops a network after one repeat; the fragments that `_cell_molecules` then images by every operation
overlap, and its de-duplication (same atom count and centroid) does not catch it. Atoms are drawn several times on the same
site, and anything written from these structures (e.g. a surroundings `.xyz`) carries the duplicates.
```python
c = read_crystal("src/nosgui/examples/copper_complex/test.cif")   # the bundled tsc_hkl example, Pbca, Z = 8
unit_cell(c)[0]  # 288 atoms, 72 pairs closer than 0.05 Å; cluster(c, 5.0): 1476 atoms, 576 such pairs (verified)
# NaCl (Fm-3m, Na 0 0 0, Cl ½ ½ ½): unit_cell 256 atoms (128 Na, 128 Cl, 1600 duplicate pairs), cluster 4700 (verified)
```
All other 70 test CIFs gave no duplicates. Fix: after assembling, drop atoms whose (asu atom, fractional position modulo
the box translation) already occurs, i.e. de-duplicate per site with `_same_site`, not per molecule centroid.

### M5. Form-factor runs in one folder overwrite each other's table; "What next ... for comparison" destroys the first table
`src/nosgui/workflows/tsc_rifit.json:116`, outputs `experimental.{table}` in `tsc_hkl.json:73`, `tsc_dmin.json:74`, `tsc_rifit.json:111`.
NoSpherA2 always writes `experimental.tscb`/`.tsc`. tsc_rifit's second "What next" button carries the same wfn/cif/hkl into
tsc_hkl "for comparison", whose run overwrites the RI table in the same folder. The bundled examples make it worse:
`project.example_root` keeps one persistent copy per example folder, and 9 workflows share `epoxide/` (tsc_dmin and
tsc_rifit both write `experimental.tscb` there, verified in separate copies).
Fix: give the comparison step its own working folder (or copy the earlier table aside, e.g. `experimental_RI.tscb`, before
the next run); at least say in the button text that it replaces the table.

### M6. Non-nuclear attractors shift the QTAIM charge colouring and labels of every later atom
`src/nosgui/views.py:468` (`BasinsView.values`), `:877-880` (`log_labels`).
QTAIM basin labels can be `NNA near C3` (`b2c.cpp:1572`). `_atoms("NNA near C0", 0)[0]` is the nearest atom, so the NNA row
sorts in as an extra atom: `values` gets one entry more than there are atoms (every atom after it is coloured with its
neighbour's charge) and `log_labels` overwrites C1's label with "NNA near C1".
```python
BasinsView({"qtaim": [{"label": "C0", "charge": .1}, {"label": "NNA near C0", "charge": -.5}, {"label": "H1", "charge": .2}]}).values
# [0.1, -0.5, 0.2] for 2 atoms ; log_labels("", same) == {0: 'NNA near C1', 1: 'H2'}  (verified with synthetic rows, not a real NNA log)
```
Fix: keep only rows whose label is an atom label (`re.fullmatch(r"[A-Z][a-z]?\d+", label)`) for `values` and `log_labels`;
show NNAs in the table only.

### M7. A UTF-8 CIF with letters such as Ł, Á, Í, Ý cannot be shown in 3D
`src/nosgui/structure.py:81-149` (every reader uses `path.read_text()` without an encoding); same in `results.read_nbo:39`
and `read_face_values` (`open(path)`).
On Windows the locale codec is cp1252, which has no mapping for bytes 0x81/0x8D/0x8F/0x90/0x9D (second byte of
Á, Í, Ï, Ð, Ý, Ł, ...). An author name in the CIF header is enough. `crystal.read_crystal` reads the same file fine
(`errors="replace"`), so the 3D structure and the crystal side disagree.
```python
p.write_text("_publ_contact_author_name 'Łukasz Ábel'\n" + epoxide_cif, encoding="utf-8")
load_structure(p)  # UnicodeDecodeError: 'charmap' codec can't decode byte 0x81 ... (verified); read_crystal(p) -> 7 atoms
```
Fix: `read_text(encoding="utf-8", errors="replace")` in the readers of `structure.py` and `results.py`.

### M8. Opening a big log freezes the window for seconds
`src/nosgui/views.py:900` (`view_for`, kind "log"), `app_results.py:22,57` (call `parse_critical_points` on every log output),
`runner.py:115-119` (whole log read for `error_summary` on failure).
On a 200 MB log: `parse_critical_points` + `parse_basins` take 16 s, `error_summary` 1.5 s with a 295 MB peak (verified,
synthetic log). Whether these run on the GUI thread is **unverified** (main/app_results are being edited); `runner._finished`
does run there.
Fix: parse only logs below a size limit (or only the tail for `error_summary`), and only the `.qtaim_log`/`.eli_log`/
topology logs, not every `*.log`.

---

## Minor

| # | Where | What happens | Reproduction | Fix |
| --- | --- | --- | --- | --- |
| m1 | `results.py:16-23` | Truncated/empty/garbage `.tscb` raises `struct.error` (not ValueError) | `tsc_summary` on the first 10 bytes of `tests/data/ids.tscb` (verified) | wrap the binary reads, raise `ValueError(f"{name} is not a complete .tscb")` |
| m2 | `results.py:44-51` | Empty `Hirshfeld_surface.dat` → `KeyError: 'd_i'`; 10-byte file → `IndexError`; header with more names than columns → `IndexError` | verified on cut copies of `tests/data/Hirshfeld_surface.dat` | check `data.shape[1] == len(names)` and the column names; raise ValueError |
| m3 | `results.py:38-40` | `read_nbo` on JSON that is a list → `AttributeError` | `[1,2]` in a `.nbo.json` (verified) | `isinstance(d, dict)` check, ValueError |
| m4 | `results.py:69-70` | `parse_progress("[x]\n[##")` → `ZeroDivisionError` inside the runner's timer slot; `"[]\n[##"` gives a negative fraction | verified | `if width <= 0: return None` |
| m5 | `views.py:570` | Fingerprint with a NaN distance → `ValueError: cannot convert float NaN to integer` | `FingerprintView(np.array([1.0, np.nan]), np.array([1.0, 1.2]))` (verified) | drop non-finite pairs first |
| m6 | `results.py` `parse_basins`/`parse_critical_points` | A log cut mid-table (cancelled run) raises `ValueError: could not convert string to float: 'O0'` instead of returning the complete rows | truncating `tests/data/eli_analysis.log` at 400 places: 57 failures (verified) | skip rows whose numeric cells do not parse |
| m7 | `tsc_tools.json:34` | "Text to binary" with a `.tscb` input writes the same `-tscb x.tscb` as "Binary to text", i.e. converts the other way; the expected output is the input file itself | `set_option("task","to_binary")` on the example: `['-tscb','fixture.tscb']`, no problem (verified) | `show_if: {"table": {"ext": [".tsc"]}}` on the choice, and the reverse on `to_text` |
| m8 | `tsc_tools.json:36` | Merge runs with one table (table2 not required) | `task=merge` with only `table`: exit 0, `combined.tscb` (verified) | `"required": {"task": ["merge","merge_nocheck"]}` on `table2` |
| m9 | `worker.py:12` | Wrong library path: the job error is a raw Python traceback (`FileNotFoundError ... add_dll_directory`) | `JobQueue().add(Path("C:/nope/NoSpherA2.dll"), ...)` (verified) | check `Path(dll).is_file()` first and `sys.exit("NoSpherA2 library not found: ...")` |
| m10 | `runner.py:13-20` | `-out` into a missing folder: NoSpherA2 runs, status "done", no log anywhere, Log tab stays empty | `-out nofolder/job.log` (verified) | refuse in `log_path` when the parent folder does not exist |
| m11 | `runner.py:112` | A cancelled job lists its partial (truncated) cube as a result | cancel `-rho -resolution 0.05` after 300 ms: outputs contain `epoxide_rho.cube` (verified) | no outputs (or mark them "incomplete") for cancelled/crashed jobs |
| m12 | `start.py:214-215` | `itemActivated` and `itemClicked` both emit `recentChosen`; a double-click on Windows emits it up to three times | **unverified** (read) | connect `itemActivated` only, or `itemClicked` only |
| m13 | `start.py:22-23` | `needs()` treats a conditional `required` dict as true: cards list every alternative ("Atom positions, Structure (CIF), SALTED model, SALTED model folder, Saved coefficients") | `needs()` of tsc_salted, nci, interaction_energy, cube_tools (verified) | count only `required is True` |
| m14 | `structure.py:_cif` vs `crystal.read_crystal` | `alanine_occ/O.cif` and `Zn.cif` (`_data` header) load as a structure but `read_crystal` refuses them; the two CIF readers can disagree | all 72 CIFs of `.nosphera2/tests` (verified) | one CIF tokenizer (`crystal.cif_blocks`) for both |
| m15 | `workflow.py:1238`, `project.py:43-49` | "Try with example data" without a host root leaves a `nosgui-<id>-*` temp folder per click; with the host root the example copy is made once and never refreshed when the bundled example changes | read | remove on panel close; compare a version stamp in `example_root` |
| m16 | `tools/make_bundle.py:188` | The "+uncommitted changes" marker ignores untracked files, yet the wheel is built from the working tree: today it ships the untracked `app_log.py`, `app_results.py`, `app_scene.py`, `scene_crystal.py` with a clean-looking version | wheel built to scratch lists them (verified) | drop `--untracked-files=no`, or refuse to build with untracked files under `src/` |

Also noted, not a defect today: `Zip._info` (`make_bundle.py`) silently skips case-clashing names (prints one line) and
still produces the zip; `value_text` formats floats with `:g` (6 significant digits) - no current option needs more.
Large structures (informational, same machine, single runs): 1EJG (1504 atoms, P1) `complete_molecules` 3.0 s, `unit_cell`
3.1 s, `cluster(5 Å)` 8.2 s; crambin (642 atoms) `cluster` 3.1 s; `DataTable` with 20 000 rows: build 1.1 s, sort 1.9 s,
filter 0.07 s.

---

## Text findings (26 workflows, read as a new PhD student)

Overall the texts are good: no flag names leak into labels or help, "wavefunction" and "form factor" are used
consistently (0 hits for "wave function"/"scattering factor"), units are shown on the spin boxes. The 15 weakest:

| # | Where | Now | Problem | Rewrite |
| --- | --- | --- | --- | --- |
| 1 | maps `mo` vs convert_wfn `mos1`/`mos2` | "counted from 0 ... HOMO is N/2 - 1" vs "counted from 1 ... HOMO is N/2" | Same thing, two numberings in two tasks; a student will draw the wrong orbital | Label both "Orbital numbers (HOMO = N/2 for N electrons)" and let the panel convert to the flag's base (as `base` does for atoms) |
| 2 | tsc_* `cpus` next to `ecp` | "Processor cores" / "Core potentials (ECP)" | "cores" means CPU cores and core electrons in the same form | "CPU cores to use" |
| 3 | tsc_* `ecp` choices | "Automatic / none", "def2 ECPs (ORCA)", "xTB", "pTB", "Gaussian core shape" | Last three are jargon; "Automatic / none" merges two cases | "Automatic (found in ORCA .gbw files)", "def2 ECPs (ORCA)", "Cores of an xTB calculation", "Cores of a pTB calculation", "Generic Gaussian core (other programs)" |
| 4 | tsc_* `partition` choices | "TFVC", "MBIS", "EMBIS" | Acronym-only labels in the drop-down (help is in the tooltip only) | "TFVC (smooth QTAIM-like cells)", "MBIS (atoms adapt to the molecule)", "EMBIS (MBIS with more shells)" |
| 5 | tsc_* `partition.help` | "Hirshfeld is what HAR means" | HAR unexplained | "Hirshfeld is the partition of Hirshfeld atom refinement (HAR) and what most papers use; change it only to compare schemes." |
| 6 | tsc_disorder `frag`/`cfrag` column | "Mult" | Abbreviation; eqc says "Spin multiplicity" | "Spin multiplicity" |
| 7 | tsc_disorder charge column help | "For a negative charge type n in front (n1 means -1): a minus sign would end the list." | Parser workaround pushed onto the user | Accept "-1" in the cell and write `n1` in `cell_text`; help: "The fragment's total charge, e.g. -1." |
| 8 | tsc_disorder `mode` + both tables | "Fragment CIFs" / "Fragments" / "Fragments" | Two different tables carry the same label | "Fragments: one shared CIF, or one CIF each"; tables "Fragments (shared CIF)" and "Fragments (each with its own CIF)" |
| 9 | tsc_dmin/disorder/rifit/salted `dmin.help` | "a full sphere that is about twice what a complete data set needs" | Unclear what "twice" refers to | "The table then covers every reflection up to this resolution, Friedel mates included, so about twice as many as a unique data set." |
| 10 | tsc_salted `coef_basis` | "Their fitting basis" | Dangling pronoun as a label | "Fitting basis of the saved coefficients" |
| 11 | nbo `arrows`, `nrt_max` | "Resonance search depth", "Most structures tried" | Opaque without the help | "Electron-pair shifts from the main Lewis structure", "Stop after this many candidate structures" |
| 12 | maps/basins/cube_tools/nci margins | "Margin around the molecule" / "Margin around the atoms" / "Extend beyond the atoms by" | Three wordings for related settings | "Margin around the molecule" everywhere; cube_tools line: "Line continues past each atom by" |
| 13 | maps `eli`/`elf` items vs other texts | "electron localizability", "electron localization function" | American z among British "localised", "colour" | "ELI-D (electron localisability)", "ELF (electron localisation function)" |
| 14 | accuracy choices | tsc_hkl/dmin/disorder offer "Rough (only to see that it runs)", rifit/basins/fba/xcw do not | Same label "Accuracy", different lists | Same four choices everywhere (drop "Rough", or offer it everywhere) |
| 15 | nci `colour_max`; polarizability `efield`; interaction_energy `k` | "Colour range" (e/bohr³), "Field strength" (a.u.), "Overlap constant" (no unit) | What the number scales is not in the label; `k` has no unit | "Colour scale limit of sign(λ2)ρ", "Field strength (a.u.; 0.005 ≈ 2.6 V/nm)", "Overlap constant (Eh per e²/bohr³)" |

Also: the start cards' "needs" line lists alternatives as if all were needed (see m13).

---

## Checked and found sound (no need to re-check)

- **Every workflow, every single-option deviation, through the library**: 213 runs (26 examples + 187 deviations; bool
  flipped, every other choice, every checks item toggled, int/float ± step, atoms [0,1]), 25 s limit, 8 parallel:
  194 exit 0, 0 failures, 6 timeouts (xcw example and its 4 deviations, tsc_disorder acc=4: just slow), 13 blocked by a
  correct problem sentence. Every declared output pattern matched a file after its run, except tsc_tools `labels` (M2).
  Only one deviation changed nothing in the command (tsc_tools `to_binary`, m7).
- **Help text vs parser**, defaults and semantics checked against `options_parse.cpp`/`options.h`/`nbo.h`: `-acc` 2,
  `-mem` 1000 MB, `-e_field` 0.005, `-nbo_e2min` 0.5, `-nrt_arrows` 2, `-nrt_max` 4000, `-eqc_method` hf,
  `-multipole_strength` 1.0, `-esp_isosurface` 0.002, `-hirsh` 0-based (base 0 in deformation.json), `-dmin` 99 = none
  (tsc_dmin emits its 0.8 via `emit_default`), `-tscb` direction by extension, `-tsc_labels` arity, `-promol_nci`
  positional cut-offs, `-repulsion_exchange` values, `-write_ri_coefs` placed after `-ri_fit`/`-multipole_moments`,
  `-cmos1` 1-based and `-MO` 0-based (texts match the flags; see text #1), `-nbo_threads` "all" default. All consistent.
- **Paths**: spaces, apostrophes (balanced and not), `;`, backslash in a folder name, cp1252 non-ASCII, input on another
  folder than the working folder (absolute path written) all produce one correct token and run. Only `#` fails (M1).
  Non-ANSI characters are refused by the worker with a plain message (existing test).
- **Runner**: cancel at 0 ms and at 300 ms ends the job as "cancelled" and the queue goes on; a failed job does not
  stop the queue; the previous run's log is not streamed again.
- **gen_flags**: a fresh `build()` equals the committed `flags.json` (254 flags, identical). One-shot classification
  checked automatically for every parser branch (the `finished = true` it keys on lies inside the branch itself for all
  of them); `sets_grid` = `-eli_analysis`, `-qtaim`, `-fba`, matching the source; 32 NBO sub-options. Read by hand:
  `-tscb`, `-tsc_labels` (one-shot only with table + CIF; placing it last is still correct), `-merge`, `-merge_nocheck`,
  `-write_ri_coefs`, `-topology`, `-dipole_moments`, `-cube_convert`, `-rho_at_points`, `-nbo`, `-convert_to_47`,
  `-laplacian_bonds`, `-interaction_energy` (one-shot) vs `-interaction_energies` (not), `-eli_analysis`/`-qtaim`/`-fba`
  (grid presets), `-ECP`, `-old_tsc`, `-all_charges`, `-cpus`, `-hkl_min_max`.
- **xcw.py**: all 24 settings fixtures in `.nosphera2/tests` round-trip `read_settings → format_settings → parse_settings`
  to identical values.
- **CIFs**: all 72 CIFs in `.nosphera2/tests` load in `read_crystal` except `alanine_occ/O.cif` and `Zn.cif` (no `data_`
  block; message "has no atom list with fractional coordinates." is clear enough); no NaN coordinates; NaCl
  `site_multiplicity` [4, 4] and `complete_molecules` of molecules on inversion centres (031_centro_00) correct.
- **views.py**: every view with empty data builds and paints; 20 000-row `DataTable` timings above.
- **Wheel** (`uv build --wheel` to scratch): 2.3 MB zipped / 12.5 MB raw, 150 entries: all 26 workflow JSONs,
  `flags.json`, 36 icons, 55 example files (11.7 MB raw); no `tests/`, `tests/data`, `.nosphera2`, `__pycache__` or
  logs. `make_bundle`'s check that every file under `src/nosgui` is in the wheel is right.

## Not done

- `theme.py` only skimmed (no defects looked for beyond structure); `start.py` read, not run.
- No zip was built (as instructed); launchers, the macOS and Linux bundles and `tools/test_bundle/*` were read only for
  how they call the package, not exercised.
- Deviations were single-option only; no pairs, no `rows`/`text`/`file`/`repeat` option values other than the examples'.
- The 200 MB log through the real Runner/Log tab (only the parsers were timed); M8's GUI-thread claim is unverified.
- Non-nuclear attractors (M6) tested with synthetic rows, not a real NoSpherA2 NNA log.
- Concurrent use of one example folder by two running jobs (the queue is serial, so only sequential overwrite, M5).
