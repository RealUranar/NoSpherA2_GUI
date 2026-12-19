# Review 2: guided-app branch, the window and the 3D view

Scope: `main.py`, `app_log.py`, `app_results.py`, `app_scene.py`, `project.py`, `viewer.py`, `scene_tools.py`, `scene_io.py`,
`scene_crystal.py`, `occ.py`, `tour.py`, `help.py` (+ `help/*.md`), `cube.py`, and how they work together; plus a spot check of
six review-1 fixes (commit 798e60a). Reviewed on 2026-12-19 at `e2a4435` (clean tree).

Every reproduction below was run by me unless marked **unverified** (read only). All runs used offscreen Qt
(`QT_QPA_PLATFORM=offscreen`, `QT_QPA_FONTDIR=C:/Windows/Fonts`), `Main(QSettings(<tmp>/s.ini, IniFormat), <tmp>/data, DLL)`
as `tests/test_app.py` does, scratch folders outside the repo, the real library `.nos-bin/win/NoSpherA2.dll`. The owner's
settings were not touched. `w` is such a `Main`, `wait(cond)` pumps the event loop until `cond()`.

Counts: **1 critical, 7 major, 16 minor** (6 of the minor ones read only), plus a dead-code list.

---

## Critical

### C1. A result re-made under the same file name is drawn from the old data, for the rest of the session
`src/nosgui/viewer.py:342-350` (`_load`: `self._grids[str(path)]`, never invalidated), `viewer.py:408-417` (`remove` keeps the
cache), `app_results.py:52-53` (an output whose key is already in the scene is only made visible again).
NoSpherA2 writes fixed names (`<wfn>_rho.cube`, `_esp.cube`, ...). Run maps, change a setting (spacing, margin) and run again:
the job is "done", the Project tree lists the new file, the 3D view shows the first run's surface. Unticking, "Remove from view"
and ticking again does not help: `add_cube` reads the cache. The same holds for the cube a surface is coloured by, for big cubes
read in a thread (`_big` even skips the size check for cached paths), and for cubes the session restore preloaded.
The cache is also never emptied: 30 small cubes (0.5 Å, 13x13x12, refined) added and removed again hold 140 MB; at 0.1 Å each
cube is refined up to `MAX_FINE` = 4e6 points (tens of MB per cube).
```python
p = w.show_workflow("maps", example=True); wait(structure loaded); p.run_btn.click(); wait(done)
w.scene.objs["epoxide_rho.cube"]["grid"].dimensions        # (13, 13, 12), file (13, 13, 12)
p.set_option("res", 0.25); p.run_btn.click(); wait(done)   # job 2 done, outputs epoxide_rho.cube
w.scene.objs["epoxide_rho.cube"]["grid"].dimensions        # (13, 13, 12)  -- file now (25, 26, 24)
w.scene.remove(key); w.display(o)                          # still (13, 13, 12)  (verified)
SceneView: add_cube; remove; file rewritten with values x10; add_cube -> max 9.74, file max 97.4 (verified)
```
Fix: key the cache by `(path, st_mtime_ns, st_size)` and drop a path's entries in `remove()`; in `display()`, when the object
in the scene was drawn from an older stamp of its file, re-add it instead of `set_visible`.

---

## Major

### M1. Every OCC run fails when `OCC_DATA_PATH` is set to a folder that no longer holds OCC's data (true on this PC)
`src/nosgui/project.py:37-40` (`job_env`: inherits any `OCC_DATA_PATH`), same in the bundle launchers
`tools/make_bundle.py:30,37,44` (`if not defined OCC_DATA_PATH ...`).
`occ.share_dir()` already knows that a stale variable "is common" and falls back to the clone's data, so the OCC panel validates
against good data, shows no problem and enables Run; the job itself gets the stale variable and stops with
"OCC DATA PATH is invalid! ... OCC basis set data directory not found". The owner's environment has
`OCC_DATA_PATH=C:\Users\Lukas\source\repos\NoSpherA2\Lib\occ\share\occ`, which does not exist.
```python
occ = w.show_workflow("occ"); occ.set_xyz(water); occ.problems()  # []
occ.run_btn.click()  # -> OCC job failed: 'OCC DATA PATH is invalid! ...'; maps job failed: wavefunction does not exist (verified)
```
Fix: let `job_env` use `share_dir()`'s rule (pass the clone's share when `$OCC_DATA_PATH/basis` is missing), and make the
launchers set the variable when `%OCC_DATA_PATH%\basis` does not exist rather than when it is undefined.

### M2. OCC's follow-up jobs run even when the OCC job failed or was cancelled, on the previous run's wavefunction
`src/nosgui/occ.py:1119-1142` (`jobs()` returns OCC + maps + basins), `main.py:726-729` (`_run_occ` queues them all),
`runner.JobQueue` (a failed job does not stop the queue, by design).
The maps/basins jobs name `<xyz stem>.owf.fchk`. If OCC fails or is cancelled and an older `.owf.fchk` is there, the follow-ups
compute maps of the old method and report "done"; the 3D view shows them. Without an older file they fail with "wavefunction
does not exist", a second red banner that hides the real cause.
```python
run 1: HF/def2-SVP + "Then compute density and ESP maps" -> both done, water.owf.fchk written
run 2: PBE0, cancel the OCC job as soon as it runs
-> jobs: [... ('OCC PBE0/def2-svp', 'cancelled'), ('Density and ESP maps: water.owf.fchk', 'done')]
   fchk rewritten in run 2: False; maps outputs water.owf_rho.cube, water.owf_esp.cube; scene shows water.owf_rho.cube (verified)
```
Fix: queue the follow-ups from `_job_finished` only after the OCC job ended "done" (keep them in `meta` until then), or delete
the old `.owf.fchk`/`.molden` before the OCC job starts.

### M3. The OCC log poller appends the whole log every second: the panel's text grows quadratically
`src/nosgui/main.py:731-737` (`_poll_occ` reads `NoSpherA2_OCC.log` and passes all of it), `occ.py:1223-1235`
(`update_from_log(text)` takes `text` as *new* output and does `self.outlog += text`, then re-reads the same file itself and
parses both).
After n seconds `outlog` holds n copies of the log and every poll re-parses all of it on the GUI thread. The timer also runs
during the maps/basins follow-ups (they carry `occ: True`), and resets the finished run's green banner to "Iteration N".
```python
occ.started = time.time(); for _ in range(60): occ.update_from_log(log)   # 3.8 kB log (occ_alanine_pbe0.log)
len(occ.outlog) == 229_680 (verified); parse_occ_log of 6 MB (30 min of polls) takes 0.45 s (verified),
i.e. about one second of every second after an hour (extrapolated)
```
Fix: call `self.occ.update_from_log()` without text (the panel reads the OCC log itself), or feed it `queue.output` text only;
start `occ_timer` only for the job whose argv starts with `-occ`.

### M4. Results of a run started before its structure finished loading are hidden as "another structure's"
`src/nosgui/main.py:746` (`meta["structure"] = self.shown_structure()` at submit), `app_results.py:46-47`,
`app_scene.py:42-71` and `:73-85` (`_drop_foreign`).
A `.gbw` input is read through the library in a thread (about a second). Run pressed before that (the example is ready
instantly, the Run button is enabled): the job records `structure = None`; if it ends first, its cube is drawn and, with no
structure in the view, brings its own atoms as the structure (`source = the cube`). When the .gbw arrives, `_drop_foreign`
removes the result because it "belongs" to the cube, unticks it and says so in the status bar. With another structure shown at
submit time, the results are attributed to that one instead and drawn with a wrong "made for X" banner.
```python
p = w.show_workflow("maps", example=True); p.run_btn.click()     # at once
wait(done) -> status done, outputs epoxide_rho.cube; scene keys [] ; tree item unchecked
status bar: "Results of another structure were hidden (epoxide_rho.cube); they come back with their structure, ..." (verified)
```
Fix: record the job's structure from the panel's `"structure": true` input (resolved path) in `_run_panel`, not what the view
shows; and give a cube shown without a structure the owner of the job it came from.

### M5. Per-atom colours or highlights that do not fit the shown atoms break the 3D view until another structure is loaded
`src/nosgui/viewer.py:224-232, 281, 303`; connected without any mapping in `app_results.py:124-127`.
Result views send one value per *file* atom and 0-based *file* indices. The view uses them as *displayed* indices:
- a CIF shown with symmetry copies (molecule on an inversion centre: 3 file atoms, 6 shown): "colour by charge" raises
  `IndexError: boolean index did not match`;
- a result of structure A while B is shown (double-click an older job's charges in the Project tree): same error;
- the bad `atom_values` stay set, so every later structure redraw (highlight from a table, style, selection) raises too;
- a highlight from a table marks only the first copy of the atom (displayed 2, not its copy 5).
```python
v.set_structure(load_structure(".nosphera2/tests/xcw_chemspace/cases/031_centro_00/*.cif"))   # 3 file atoms, 6 shown
v.colour_atoms(np.arange(3.0), "q")        # IndexError (verified)
v.set_structure(water); v.colour_atoms(np.arange(7.0)); v.highlight_atoms([5])   # both IndexError, view stuck (verified)
```
Fix: in `colour_atoms`, accept only `len(values) == number of file atoms`, expand by `values[self.origin.atom]` for crystals,
otherwise notice "these values belong to another structure" and keep element colours; route highlights through `displayed()`.

### M6. Opening OCC while a crystal is packed hands every shown atom to OCC and writes an .xyz next to the CIF
`src/nosgui/main.py:719-720` (`_show_occ` calls `_occ_use_view` when OCC has no molecule yet), `app_scene.py:277-283`
(`_view_molecule`: all displayed atoms), `occ.py:1144-1155` (writes `<stem>_occ.xyz` beside the source, overwriting).
```python
w.open_path(copper test.cif); w.scene.set_crystal_view("packing", n=(2, 2, 2), wait=True)
w.show_workflow("occ") -> OCC molecule: 1152 atoms, test_occ.xyz written next to the CIF, problems [] -> Run enabled (verified)
```
Hidden atoms are included as well. Fix: hand over the complete molecule(s) of the asymmetric unit (`complete_molecules`) or the
selected fragment, never cell/packing/cluster; do not write a file before the user presses Run.

### M7. Reading a big text cube costs about 100 bytes of Python objects per value
`src/nosgui/cube.py:42` (`np.array(" ".join(lines[pos:]).split(), dtype=float)` after `read_text().split("\n")`).
Big cubes are read in a thread (`app_scene.ASYNC_BYTES`), so the window does not freeze, but memory and time scale badly.
```text
synthetic 162^3 text cube (60 MB): read_cube 6.7 s, peak 409 MB (tracemalloc); load_grids afterwards 0.1 s, 89 MB (verified)
300^3 (27 M values): about 45 s and 2.6 GB peak (extrapolated, unverified) - enough to kill the app on an 8 GB laptop
```
Fix: read the header lines, then `np.fromstring(rest, sep=" ")` (or `np.loadtxt`-free `np.fromfile(f, sep=" ")`) on the
remaining text.

---

## Minor

| # | Where | What happens | Reproduction | Fix |
| --- | --- | --- | --- | --- |
| m1 | `cube.py:36,46` | A cube with 0 atoms (other programs write them) cannot be opened: `IndexError: too many indices` | header atom count set to 0 on a library cube (verified) | `atoms.reshape(-1, 5)` |
| m2 | `app_log.py:139-145`, `project.py:152-164` | Removing a queued job (Jobs › Remove/Cancel) leaves its Project-tree node saying "queued" forever | 3 jobs queued, middle cancelled: tree node `('job1', 'queued')`, queue has job0/job2 only (verified) | remove the tree node of a job that never started |
| m3 | `main.py:558-562`, `worker.py:26` | Any existing file is accepted and saved as the library; every run then fails with a raw Python traceback (`OSError`/`AttributeError`) in the red banner, and the next start finds it again | a text file named NoSpherA2.dll, and `python.exe` (verified) | in the worker, catch `OSError`/`AttributeError` around `CDLL(...).nosphera2_run` and `sys.exit("... is not a NoSpherA2 library")`; do not save it |
| m4 | `app_results.py:46-47` | A cube of another molecule opened over a structure is drawn without the "may not line up" banner (an opened file inherits the shown structure as owner) | water.xyz shown, epoxide_rho.cube (7 atoms) opened: no banner (verified) | compare the cube's atoms with the structure (count, or nearest-atom distance) |
| m5 | `viewer.py:626-656`, `scene_tools.py:844`, `app_log.py:40` | Controls without an accessible name: isovalue slider and box, slice axis combo, contour interval, measurement list, the Jobs tree | focus-chain walk of the Display tab and the bottom dock with `QAccessible` names (verified) | `setAccessibleName` on each (the form labels are not buddies: the rows are layouts) |
| m6 | `app_results.py:72`, `app_scene.py:52` | Malformed files give the parser's exception text: "list index out of range" (cube), "'NoneType' object is not subscriptable" (.wfx), "unpack_from requires a buffer..." (.cubeb), the VTK normals message (.obj) | 9 malformed files through `open_path` (verified; .cif/.nbo.json/.dat/.tscb/empty .xyz messages are good) | wrap the readers' low-level errors in `ValueError(f"{name} is not a complete <kind> file")` |
| m7 | `main.py:496-499` | Closing the window while a job runs records it as "failed" (and adds it to the recent jobs) instead of "cancelled" | close during a 0.05 Å maps run: `('Maps ...', 'failed')` (verified; worker gone, close instant) | `self.queue.cancel(current id)` instead of `runner.cancel()` |
| m8 | `occ.py:197`, `:1406` | Electron count ignores ECP electrons: HI in def2-SVP shows "54 electrons" (I carries a 28-electron ECP) | `electrons(HI)` = 54; def2-svp.json has `ecp_electrons` for 50 elements (verified; OCC's own count not checked) | subtract the basis' `ecp_electrons` when the basis has them |
| m9 | `runner.py:28-41` | `set_aside` renames `experimental.tscb` to `experimental_1.tscb` for the whole run of *every* job in that folder, also maps or basins that never write a table; Olex2 reading the table meanwhile finds none; a crash of the GUI leaves it renamed | during a maps job the folder holds only `experimental_1.tscb` (verified; crash part unverified) | set aside only for argv that make a table (`-cif`/`-hkl`/`-dmin`/`-merge`...) |
| m10 | `worker.py:16` (review-1 C2 fix) | `-I` also disables the user site-packages, so an install made with `pip install --user` cannot start any job (nosgui not importable in the worker) | `python -I`: `sys.flags.no_user_site == 1` (verified); a --user install not tried (**unverified**) | `-P -E -s` only when not a user install, or pass `site.getusersitepackages()` explicitly via the job JSON |
| m11 | `workflow.py:1177` | A run that exits 0 without its declared outputs says "Finished." and lists only the logs (the -out log is always new, so "made no new files" never shows) | **unverified** (read; review 1 found one such case, fixed) | compare the declared `outputs` patterns with what came and say which are missing |
| m12 | `app_scene.py:200-201` | Each new contacts table removes the old page from the Results list without deleting it | **unverified** (read) | `removeTab(..., delete=True)` |
| m13 | `app_scene.py:165-173` | A big cube unticked while it is being read is drawn and ticked again when the read ends | **unverified** (read) | in `_loaded`, draw only if the tree item is still checked |
| m14 | `viewer.py:440-441` | Removing one critical-point object removes the legend of another one still shown | **unverified** (read) | redraw the remaining points objects after removing the legend |
| m15 | `project.py:48-54` | "Try with example data" restores every bundled file the user changed, e.g. edits saved with "Edit settings…" into `p1_xcw/test_settings.txt` | **unverified** (read) | copy only files that are missing; or say in the tooltip that the example is reset |
| m16 | `app_scene.py:51-53` | An error of a structure the user no longer waits for (a later file was asked for) is still shown as a red banner | **unverified** (read) | check `path != self._loading` before the error branch |

---

## Dead code and duplication (house style: terse; nothing here is called by the app)

| Where | Lines | What |
| --- | --- | --- |
| `main.py:33-38` `_optional` + 29 `hasattr`/`getattr(..., None)` guards in `main.py`, `app_scene.py`, `app_results.py`, `tour.py` | ~45 | scaffolding from the parallel build: `occ`, `views`, `set_blocked`, `exampleRequested`, `mol_controls`, `centre_on`, `notice`, ... all exist now |
| `main.py:316-325`, `:336-337`, `:342` | ~13 | the window's own style menu, labels and save actions, replaced at once because `scene.actions()` is always a dict |
| `main.py:655-656`, `:677-685` `_xcw_button` | 11 | never called: `WorkflowPanel` has `editRequested` |
| `main.py:576-578`, `:637-639` | 6 | `_block` fallback and the `elif ex:` example branch (both alternatives exist) |
| `main.py:12` re-export of `face_values`, `show_in_folder` | 1 | nothing imports them from `main` |
| `cube.py:76-82` `to_grid` | 7 | duplicate of `viewer.make_grid`; used by `tests/test_cube.py` only |
| `viewer.py:615-620` `load`, `:747` `CubeViewer` | 7 | tests only |
| `viewer.py:750-778` `__main__` | 29 | developer command line |
| `scene_tools.py:534-538` `save_view`/`restore_view`, `:186-187` `select_element` | 7 | no menu, button or key reaches them (tests only) |
| `tour.py:412-420` `Tour.grab` | 9 | unused; `tools/make_guide.py:52-62` and `tools/e2e_drive.py:63-73` re-implement it instead of calling it (~20) |
| `viewer.py:150,153` signals `probed`, `contactPicked` | 2 | not connected anywhere in the app |
| `app_scene.py:313-316` `occ_structure` callable/attribute switch | 4 | `OccPanel.structure` is a method |
| `help.py:302-312` `HelpPane.links` | 11 | tests only |

---

## Checked and found sound (no need to re-check)

- **No duplicate submissions**: Home → task three times, one click on Run queues one job (panels are cached and wired once;
  the tour connects each panel once).
- **Colour-by across grids** (`viewer._colour_by`/`_draw_cube`): a linear field on a shifted grid with another spacing, and on a
  skewed (non-orthogonal) grid, sampled onto a density surface: max error 7e-7 against the analytic value, all points valid;
  the same-grid path is exact. Mapped density surfaces use ρ = 0.002 au as documented.
- **Units**: distance 1.000 Å, angle 90.0°, dihedral 90.0° from bohr coordinates; scale bar length and fraction for a known
  parallel scale; probe reports Å; critical points (topology log "Positions in bohr") and `.obj` vertices (grid coordinates
  in `isosurface.cpp`) drawn in bohr unscaled; ellipsoid radii converted Å → bohr in `crystal.ellipsoid_axes`; basis-function
  estimate 24 for water in def2-SVP, cc-pVDZ and 6-31G(d,p); Hartree/eV/kJ·mol⁻¹ constants.
- **Atom bases**: views send 0-based file indices (ELI/QTAIM labels read with base 0, topology and NBO shifted by 1);
  picking returns asymmetric-unit indices (`asu_index`), `use_selection` maps too. Only the drawing side is wrong (M5).
- **Help**: `for_error` maps all four `tests/data/error_*.log` to an existing `problems.md` anchor; every `help:`, `task:`,
  `term:` link and anchor of every page (general, generated task pages, contents) resolves; the 13 guide images exist under
  `docs/user-guide`; no `file:` or external links in the pages (the `file`/`http` branch of `open_link` is unreachable today).
  Error text from logs is HTML-escaped in the banner and in step 4.
- **Security**: no `eval`, `startfile`, or shell strings; `show_in_folder` passes a list to `explorer /select,` and only folders
  to `QDesktopServices`; help and shortcut browsers do not open links themselves; workflow texts are escaped before Markdown.
- **Lifetime**: closing during a running job kills the worker (gone from `tasklist`), returns at once, leaves no thread; geometry,
  state, scenes, recent files went to the throw-away ini only. Timers: runner poll and tick stop at job end; tour timer at close.
- **Keyboard**: in maps, tsc_hkl, basins, the OCC panel and the start page every visible interactive control is reached by Tab
  and has an accessible name (scroll bars aside); the window's Tab cycle reaches the 3D view and the Project tree; Alt+R/F1/Ctrl+L
  exist. Display tab: see m5.
- **Tour** (offscreen): Esc in the bubble ends it; a job that fails or is cancelled turns the waiting step into "failed" with Next
  enabled; no step waits without Back/Skip; anchors that are missing (closed dock, other page) centre the bubble without a hole.
- **Malformed input** (.cif without atoms, list-valued `.nbo.json`, short `Hirshfeld_surface.dat`, 3-byte `.tscb`, 0-atom `.xyz`):
  a clear banner, the window keeps working (raw texts for the others: m6).
- **Review-1 fixes, six spot checks**:
  C1 (queue hang): a folder deleted after queueing fails that job with "The working folder ... does not exist (any more)" and
  the next job runs (verified). C2 (isolated worker): `-I` keeps the job folder off `sys.path` (see m10 for the side effect).
  M1 (paths as lists): `#` no longer a comment; every template placeholder and table cell of all 26 workflows checked: the
  multi-value ones (atoms, NBO/IBO orbitals, disorder parts) are comma-joined or limited by `match`, so one argument each is
  right; no regression found. M4 (duplicate atoms): copper complex unit cell 144, cluster(5 Å) 684, packing 2x2x2 1152 atoms,
  0 pairs closer than 0.05 Å (verified). M5 (tables kept): a failed and a cancelled job in a folder with `experimental.tscb` put
  it back unchanged (verified; see m9). M8 (bounded log reads): `read_log` reads the last 4 MB from a line start.

## Not reached

- The real desktop (by instruction): tour focus and Esc/F6 with real window activation, drag and drop with the mouse,
  `explorer /select,` with a comma in the path, high-DPI layout.
- A 300^3 cube (M7 is extrapolated from 162^3); memory of the whole app over a long session beyond the cube cache.
- OCC: unrestricted and odd-electron runs, HOMO/LUMO from a real UHF `.fchk`, CI/TD outputs, the ECP count inside OCC (m8).
- A wrong-architecture DLL (only a text file and `python.exe` were tried as "library"), a `pip install --user` (m10).
- Session restore with moved or replaced files (read: missing files are filtered, replaced ones would be shown fresh because
  the cache starts empty in a new process).
- `classify_outputs` on FAT/exFAT or network folders with coarse timestamps.
