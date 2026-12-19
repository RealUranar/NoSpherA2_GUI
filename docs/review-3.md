# Review 3 (commit a02e164, changes since ab9df64)

Read-only review of the committed state on `guided-app`, done in a detached worktree at a02e164.
Scratch scripts ran offscreen (`QT_QPA_PLATFORM=offscreen`, `NOSGUI_SETTINGS` pointing to a scratch `.ini`).
The review was time-boxed to about 30 minutes, so it follows the priority order of the brief.
"Run" means I ran a reproduction. "Unverified" means I only read the code.

Counts: 0 critical, 6 major, 7 minor.

## Major

### M1. A non-UTF-8 or deeply nested file in a preset folder stops the task from opening
- **Where:** `presets.py:63-67` (`_read`), used by `list_presets` at `:75-79` and `load_last` at `:274-278`.
- **What happens:** `_read` catches only `OSError` and `JSONDecodeError`.
  - Invalid UTF-8 raises `UnicodeDecodeError`, which is a `ValueError` but not a `JSONDecodeError`.
  - `[[[[...` nested 100k deep raises `RecursionError`.
  - Both escape the "one damaged file in a shared folder must not take the task down" guard. `WorkflowPanel(wf)` then raises from `_fill_presets`, so the task cannot be opened at all until someone deletes the file by hand.
  - `load_last` has the same gap for the `_last` file.
- **Run:** I put `zz.json` containing `b"\xff\xfe"` in the user preset folder for `eqc`. `W.WorkflowPanel(we)` raised `UnicodeDecodeError`. With the deep-nesting file, `list_presets` raised `RecursionError`.
- **Fix:** in `_read`, catch `ValueError` (which covers `JSONDecodeError` and `UnicodeDecodeError`) and `RecursionError`, and turn both into `PresetError`.

### M2. Imported preset rows are not type-checked: the preset is saved, then breaks the panel
- **Where:** `presets.py:222-226` (rows branch of `_value`), `presets.py:152` (save before apply), `workflow.py:1450-1455`.
- **What happens:**
  - `rows` values check only that each row is a dict. The cells (atoms, int, choice, file) are copied unchecked.
  - `import_file` saves the preset first. `import_preset` then applies it, and the apply raises `TypeError`.
  - The bad preset stays in the list. The panel keeps the half-applied values, so `argv()` raises on every later `_changed`.
  - A `file` cell (for example `tsc_disorder` `frag.wfn`) is accepted with any path, even though `make()` leaves out file-valued options unless asked.
- **Run:** I imported `{"workflow":"eqc","values":{"frags":[{"atoms":"abc","charge":"1; rm","mult":1}]}}` and got `import EXC TypeError '<' not supported between instances of 'str' and 'int'`. After that, `p.argv()` gave `TypeError can only concatenate str (not "int") to str`. In `check_values`, `tsc_disorder` rows with `mult: {"a":1}` and `ecp: "bogus"` passed with no note.
- **Fix:** validate each cell with `_value(column, cell)`, the same as for top-level options, and skip bad rows with a note. Also apply and check before `save`, so a preset that fails is never written.

### M3. Importing a preset silently replaces your own preset of the same name
- **Where:** `presets.py:152` → `save()` at `:96-104`.
- **What happens:** `save` replaces an existing user preset of the same name. That is right for "Save as…" but not for import. A colleague's "Fast" preset overwrites your own "Fast" with no question and no note.
- **Run:** I saved "Mine" with `aux_names` set, then imported a file named "Mine" with `{}`. Afterwards `find("Mine")["values"]` was `{}`.
- **Fix:** in `import_file`, refuse or rename (for example "Mine (imported)") when `find()` returns a user preset, and say so in the notes.

### M4. A stale results JSON wins over a newer log when no start time is known
- **Where:** `results.py:292-293` (`_json_for`, used by `critical_points_for` and `basins_for`).
- **What happens:** with `since=None` (a log or folder opened directly, not a job just run), any `<stem>.topology.json` or `<stem>.basins.json` next to the log is used, however old it is. This includes one from an earlier run in the same folder with the same stem. The view then labels the JSON as the source and shows the old numbers.
- **Run:** I copied `topology.log` to `epoxide.log` and gave `epoxide.topology.json` an mtime one day older. `critical_points_for(log)` returned source `epoxide.topology.json`. With `since` set, it returned `epoxide.log`.
- **Fix:** when `since` is None, use the mtime of the job's log as the floor, so a JSON older than its log falls back to the log.

### M5. Closing the window kills a running job without asking
- **Where:** `main.py:499-509` (`closeEvent`).
- **What happens:** a running job is cancelled and every queued job is dropped, with no confirmation. A calculation of several hours is lost if the window is closed by accident. If the kill takes longer than 3 s (`waitForFinished(3000)`), `_put_back` may never run, so an earlier `experimental.tsc` stays renamed as `experimental_<n>.tsc`.
- **Unverified:** read only. I did not open a window.
- **Fix:** if `self.queue.current` or queued jobs exist, ask first ("A job is running: stop it and quit?") and call `e.ignore()` on No.

### M6. Two queued form-factor jobs in one folder: the first job's result points at the second job's table
- **Where:** `runner.py:37-52` (`set_aside`) and `runner.py:196-199` (outputs recorded by path).
- **What happens:**
  - Job 1 writes `experimental.tsc` and records that path as its output.
  - Job 2 starts and moves job 1's table to `experimental_2.tsc`, then writes its own `experimental.tsc`.
  - Job 1's result entry, and "Run again" or Results for it, still show `experimental.tsc`, which now holds job 2's table. Nothing is lost on disk, but the result is attached to the wrong data, and both jobs show the same table.
- **Unverified:** reasoned from the code. I did not run a real two-job queue.
- **Fix:** when `set_aside` moves a table, rewrite the `outputs` paths of finished jobs that point at the moved file (the queue can do this in `_next`). Otherwise give the moved file's new name in the job's result.

## Minor

### m1. Non-finite or huge numbers and a string `schema` in an imported preset raise uncaught errors
- **Where:** `presets.py:149, 190, 192`.
- **What happens:**
  - `Infinity` or `1e400` for an int option raises `OverflowError`.
  - An int with 400 digits for a float option raises `OverflowError`.
  - `"schema": "2"` raises `TypeError`.
  - None of these is a `PresetError`, so the `except PresetError` at `workflow.py:1576` does not catch them.
  - `NaN` for a float option is clamped to the maximum with the note "nan is outside 0.01 to 100", and an option with no min or max keeps NaN.
- **Run:** all of these cases gave the results above.
- **Fix:** reject non-finite and over-range numbers with `ValueError` in `_value`, using `math.isfinite` and a `try` around `int()` and `float()`. Check that `schema` is an int.

### m2. Free-text options are split shell-style, so an imported value can add flags
- **Where:** `workflow.py:444` / `forms.py:32-45`, with `tsc_rifit.aux_names` (no `match`).
- **What happens:** `"cc-pvqz-jkfit;def2 -cif C:/x.cif"` becomes `-ri_fit cc-pvqz-jkfit -ri_fit def2 -cif C:/x.cif`.
  - The command preview (`main.py:863`, `workflow.py:1953`) is built from the same `argv()`, so the preview always shows exactly what runs. I found no path where the preview and the run differ.
  - The extra flags are still easy to miss in a preset someone else made.
- **Run:** `check_values` passed this value with no note, and `build_argv` produced the argv shown above.
- **Fix:** give `aux_names` a `match` (names and element symbols, no leading `-`, no `;`). Optionally, list free-text values in the import notes.

### m3. Text from imported presets and from result files reaches rich-text labels unescaped
- **Where:** `workflow.py:1454` (`preset_note`) and `views.py:1652` (polarisability card, `r['label']`).
- **What happens:**
  - `preset_note` is rich text because it carries `<a href="reset">`. It gets the imported preset name and unknown option keys without escaping. Any link in them runs `apply_preset()`, which is Reset.
  - The polarisability card uses `Qt.RichText` and inserts `r['label']` from the file.
  - Harm is limited (no external link handling, but `<img src=file:...>` loads), and it can garble the text.
- **Unverified.**
- **Fix:** run `html.escape` on file-derived and imported strings before they go into these labels.

### m4. CSV export does not neutralise formulas
- **Where:** `views.py:277-281`.
- **What happens:** cells are written raw. A label or file-derived text that starts with `= + - @` (for example a CIF atom label) is evaluated by Excel when the CSV is opened.
- **Unverified.** Read only. The cells are `str()` straight into `csv.writer`.
- **Fix:** prefix text cells (not numbers) that start with `= + - @ \t \r` with `'`.

### m5. The cube text reader allocates before it validates
- **Where:** `cube.py:40-41`.
- **What happens:** `np.empty(n0*n1*n2*nmo)` comes straight from the header.
  - A 100000³ header raised `MemoryError`. That is not the `ValueError` that `read_cube` documents, so callers that catch `ValueError` crash.
  - A 1000³ header on a file of a few bytes reserved 8 GB of commit before it failed with the expected count error.
  - Interleaved MO cubes allocate `nmo` times the needed array, although only the first MO is kept.
- **Run:** I ran both headers.
- **Fix:** before allocating, refuse a count above `remaining_bytes // 2` (each value needs at least a digit and a separator).

### m6. `file:` links in help are passed to the OS
- **Where:** `help.py:440-441`.
- **What happens:** `QDesktopServices.openUrl` on a `file:` URL opens or runs whatever the link names (an `.exe` runs). Help pages and workflow definitions are shipped with the app, so the risk is low. I found no path from result files or logs into the help browser.
- **Unverified.**
- **Fix:** allow only http and https, or allow `file:` only for paths under the help folder.

### m7. A table resolved against a CIF that matches only partly mixes labels and ids silently
- **Where:** `views.py` TscView (commit f77fd29).
- **What happens:** with the wrong CIF there are no matches, ids stay ids, and the notice says so. That part is sound. With a CIF edited after the run (one atom moved or re-parted), the rows mix CIF labels and hashed ids, and no note explains the mixture. The source note appears only when all ids are named.
- **Unverified.**
- **Fix:** when only some ids match, say "n of m scatterers matched <cif>".

## Checked and sound
- **Preset file names:**
  - The stem regex `[^\w-]+` and `strip("_")` block path traversal (`..\..\evil` gave `evil.json`).
  - Long names are cut to 60 characters.
  - `Foo` and `foo` become `Foo.json` and `foo_2.json` on the case-insensitive file system.
  - `CON` and `nul` gave `CON.json` and `nul.json`, which work on Windows 11 (run). Windows 10 may refuse `CON.json` (not checked).
- **Preset and last-used behaviour:**
  - A built-in name is refused on save and on rename.
  - A preset for another task is refused.
  - Last-used settings with a removed option skip it. Last-used never stores files (`changed_values` without `include_files`).
- **Command preview:** it is always `command_line(self.argv())` of the same `chosen_for`, so it equals what runs.
- **`reopen_task`:** leaves out files that are gone and names them in the banner.
- **Runner:**
  - `_finished` ignores a job already ended by the start timeout.
  - `_fail` is deferred.
  - Cancel of a queued job removes it.
  - A failed job restores the earlier table and keeps its own table as `_failed`.
- **Energy constants:** 2625.4996394799 kJ/mol, 627.5094740631 kcal/mol and 27.211386245988 eV per Eh (CODATA 2018).
- **Volume conversion:** bohr³ to Å³ uses the factor 1/ANGSTROM³ (0.1482). The Debye value is taken from the log, not converted.
- **Results JSON:** `_read_json` checks the format and its major version. `read_topology_json` and `read_basins_json` turn missing keys and wrong types into `ValueError`, with fallback to the log.
- **Plot range:** a single point and NaN values are handled (`isfinite` filter, padding when lo equals hi). The plots have no log axes.
- **.cubeb reader:** checks the value count against the header (`frombuffer` with no allocation).

## Not reached
- **Job path:** rapid Run, Cancel, Run in one second against a real worker; cancel while the worker is still Starting.
- **Results:** structures reopened through a symlink, a different drive-letter case or a network path; huge or malformed outputs in the display plan.
- **Parsers:** the seven new log parsers beyond the JSON readers; NaN coming through `read_topology_json` (rho NaN passes into the rows; its effect on the views was not checked).
- **Views and viewer:** unit switches keeping the selection; tables with 0 rows; `add_vectors`; the Export image dialog; the legend warm-up in `scene_io`.
- **Last-used settings:** atom indices that are out of range for the structure now loaded (`[0, 999999]` was restored and put into the argv unchanged; I did not check whether `problems()` catches it once labels are set).
