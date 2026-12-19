# Overnight progress: guided-app branch

Plan: `C:\Users\Lukas\.claude\plans\i-want-to-create-crispy-kazoo.md`. Contracts: `docs/design.md`.
This file is what a restarted session reads first. Newest entries at the bottom of each section.

## State
- Branch `guided-app` in `D:\Claude_NoSpherA2_GUI`; nothing pushed.
- NoSpherA2 master `1fa19ac` cloned at `.nosphera2/` (gitignored). CI binaries of that commit in `.nos-bin/{win,linux,macos}`.
- Check-ins: all scheduled check-ins are deleted (last one, `92cc17e0`, at 10:28).
  06:04 after the window reset and must re-create a recurring one (delete it at 11:00).
- Meter 03:02: 5-hour 85 %, weekly 75 %, Fable 70 %. Nothing new is launched before 06:00 except small fixes.

## Waves
| Wave | Started | Agents (model: files) | Status |
|---|---|---|---|
| 1 | 01:27 | opus: flags+tests on master (`tools/gen_flags.py`, `flags.json`, `forms.py`, `worker.py`, tests) | running |
| 1 | 01:27 | opus: `structure.py` readers | running |
| 1 | 01:27 | opus: `results.py` parsers + `tests/data` | running |
| 1 | 01:27 | opus: `viewer.py` -> `SceneView` | running |
| 1 | 01:27 | opus: `workflow.py`, `workflows/*.json` (3 entries), `examples/`, `docs/workflows-schema.md` | running |
| 1 | 01:30 | opus: `runner.py` progress, job record, `JobQueue` | running |
| 1 | 01:30 | opus: `xcw.py` settings editor | running |
| 1 | 01:30 | sonnet: `tools/make_bundle.py` for master, 3 targets, `tools/test_bundle/` | running |
| 01:31 | opus: `theme.py` + icons | running |
| 01:31 | opus: `start.py` start page | running |

## Next (in order)
1. When wave 1 lands: run the full suite, commit per module.
2. Wave 2: remaining 9 workflow definitions (3 agents, 3 each, after the schema doc exists); `main.py` dock layout +
   `start.py` cards + project tree + wiring (one opus agent, the integration); result views (`views.py`: NPA/NBO tables,
   fingerprint plot, tsc summary, critical points/basins tables linked to the scene).
3. Wave 3: tour + per-workflow help + user guide with screenshots; style sheet and icons; "All options" search box.
4. Wave 4: review rounds (code, design from screenshots, new-user walkthrough), fixes, wider end-to-end tests,
   presets, final zips (Windows, Linux, macOS) and their tests.
5. Backlog item 5 (JSON output for topology/basins in NoSpherA2, local branch in the clone) only after all of the above.
6. Added by Lukas at 01:40, for the end of the list if time remains:
   a. The molecule viewer as a fully fledged viewer "with all the bells and whistles" (measurements, selections,
      ellipsoids, symmetry/packing, more render styles, animation, export ...), on top of `SceneView`.
   b. A great interface to the OCC component: set up and run SCF, ESP and the other OCC-backed calculations directly
      (`-occ` input, method/basis pickers, convergence display, results). Facts are being collected by a research agent.

## Decisions
- One JSON file per workflow in `src/nosgui/workflows/` instead of a single `workflows.json`, so several agents can
  write definitions at once without conflicts.
- Linux library: the CI artifact needs only glibc 2.28 and has no libstdc++ dependency, so it is used as is. The
  manylinux container build is dropped.
- Library for development and tests comes from the CI artifacts of master, not from a local build.

## Meter log
| Time | 5-hour | Weekly all | Weekly Fable | Note |
|---|---|---|---|---|
| 01:20 | 9 % | 62 % | 63 % | plan approved |
| 01:31 | 17 % | 64 % | 64 % | 8 agents running, 2 more started |

| 01:46 | 38 % | 67 % | 67 % | 9 opus agents in parallel burn about 1.4 points of the 5-hour window per minute |

| 01:51 | 47 % | 68 % | 67 % | 7 opus agents still running (views.py and crystal.py landed) |

Pacing rule from 01:46: nine parallel Opus agents would empty the window by about 02:30 and agents cut off mid-task
lose their work. After the current wave finishes, run at most 2 agents at a time until 06:00 (target: window full at
about 05:45), then the same pace in the second window (target: full at about 10:50). Integration and review come
before more breadth.

## Done and committed (01:46)
structure.py, results.py (+tests/data), viewer.py (SceneView), workflow.py + 3 workflows + examples, start.py, runner.py
(JobQueue), xcw.py, theme.py + icons, gen_flags/flags.json/forms ordering for master, make_bundle (3 targets) +
tools/test_bundle, tools/known_commands.py + tests/data/known_commands.json (106 verified commands),
docs/nosphera2-patches (wiki patch for master, branch wiki-master-gaps in .nosphera2-wiki). Suite: 143 passed.

## Running (01:46), all opus
main.py integration; workflows A (tsc_dmin, tsc_disorder, tsc_rifit, tsc_salted, tsc_tools); B (esp_surface,
hirshfeld_surface, nci, fukui, density_difference, deformation); C (nbo, charges, rgbi, ibo, fba, eqc); D (convert_wfn,
cube_tools, xcw, interaction_energy, properties); views.py; viewer v2 (quality + tools); crystal.py; occ.py.

## Landed 01:50-02:10 (all committed)
views.py, crystal.py, occ.py, and 23 more workflow definitions (26 in total) with examples (12 MB).

## To route next (one agent at a time)
1. workflow.py schema gaps reported by the four workflow authors:
   - crash: a `file` option without `flag` used only in a template raises KeyError when visible and filled;
   - inputs and `requires` cannot depend on a choice (`show_if` / conditional `required` for inputs; `requires`
     ignores visibility); with no input set the working folder is unknown and Run is still allowed;
   - `example.test` must be optional (no tests.toml case for -nbo, -npa/-partition, -ibo, -fba, interaction energy);
   - `atoms`: cannot be a rows column, cannot feed a template/positional, no max count, shows 0-based numbers while
     the 3D labels are 1-based (show labels, emit the base the flag needs);
   - rows: columns have no help/default; the table gets only ~130 px; example file/rows paths are not resolved
     against the example folder; no folder input; `carry` takes the first output of a kind;
   - an output's `show_if` cannot test a file extension; a choice cannot depend on an input's extension;
   - main.py finds the XCW settings slot by matching the word "setting": give the schema an explicit `editor: "xcw"`.
   Then let the authors' workarounds be simplified where the schema now allows (tsc_disorder, nci, cube_tools, rgbi, eqc).
2. flags.json says `-nrt_arrows` takes 0 arguments; it takes a depth (the wiki patch fixes the wiki, regenerate after).
3. results.py labels `_rho_esp_shape.obj` "Shape index"; it is the uncoloured surface.
4. Wire views.py, occ.py, crystal.py and the viewer v2 tools into main.py (after the main-window agent reports).

## NoSpherA2 findings for Lukas (not GUI bugs)
- `[scf] solvent_name` in an `-occ` input crashes the library (access violation).
- RI-fitting an .fchk that NoSpherA2 wrote itself crashes (0xC0000005).
- `-repulsion_overlap` above 0 silently drops the `-repulsion_exchange` setting.
- `-calc_dens_1D`, `-hirsh`, `-eli_basin_cube` read their values without checking they exist; `-eli_analysis`/`-qtaim`
  call stod on any two following non-option tokens.
- `-nbo_47`/`-nbo_keep47` after `-convert_to_47` or `-nbo_external` are dropped without a warning.
- `-fukui` on a wavefunction without virtual orbitals exits 0, writes nothing, warns only in NoSpherA2_cube.log.
- Wiki: `-hirshfeld_surface asu.xyz pack.xyz -wfn mol.gbw -esp` gives no ESP (ESP comes only from the first positional
  file); the interaction-energies job file needs `cif`, and `cutoff`/`lattice`/`output` are undocumented; the wiki example
  `-nrt -nrt_arrows -nbo_e2min 0.5` fails ("invalid stoi").
- OCC input: `output` as a string is ignored (must be an array); correlated methods write no wavefunction file; XDM and
  CHELPG keys are never evaluated on the `-occ` path; density fitting cannot be switched off.
- `-partition` prints its charge table to stdout, not to the `-out` log. `-write_ri_coefs` ends the run.
- Ni(CO)4 `-fba` fails after 19 s (Boys localisation not converged).

## 02:25
Committed: viewer v2 (scene_tools.py, scene_io.py), main window (main.py, project.py, forms search), screenshots in
docs/screenshots. Meter 02:10: 5-hour 61 %, weekly 71 %, Fable 68 %.
Running (2 agents, the cap until 06:00):
- workflow.py schema gaps + 4 panel API items from the main window (examples root, set_blocked, ok-state label,
  failed-run state) + results label + -nrt_arrows arity.
- integration pass 2: crystal features in the viewer (scene_crystal.py: packing, ellipsoids, contacts, parts),
  cube reading off the GUI thread, session state, OCC structure signal, main.py split, workflow/scene glue.
Queue after these (one or two at a time, in this order):
1. Full code review of the branch (one opus agent, findings ranked) -> fix agent.
2. New-user guidance: first-run tour, per-workflow help panel, docs/user-guide.md with screenshots, Help menu.
3. End-to-end run of every workflow through the real window (script-driven) + design review from screenshots -> fixes.
4. Final zips for the three targets + tools/test_bundle runs (sonnet).
5. Presets per workflow; "rerun with other settings".
6. NoSpherA2 JSON output for topology/basins (clone branch) - only if everything above is done.
Still open from "To route next": results.classify public (main uses the private name).

## 02:40
Committed: workflow schema fixes (a7d0d35), theme ok-label, integration pass 2 with crystal view (c669c19).
Full suite: 389 passed in 4 min. Meter 02:38: 5-hour 75 %, weekly 73 %, Fable 70 %.
Running: code review of stable modules -> docs/review-1.md (read-only); new-user guidance (tour.py, help.py,
help/, docs/user-guide.md, tools/make_guide.py).
Then, in this window (about 12 points left after these two): fix agent for review-1; end-to-end run of all workflows
through the real window + design review; fixes. Stop launching at about 93 % and wait for the 06:00 reset.
After 06:00: second review round, final zips (3 targets) + test_bundle, presets, more viewer polish (Display tab is
long; axis labels small; labels overlap ellipsoids), results.classify public, NoSpherA2 JSON patch if time.

## 03:05
Committed: docs/review-1.md (e1bf463), tours + help + user guide (786c741).
Running: fix agent for review-1 (runner, worker, forms, workflow, crystal, structure, results, views, texts).
UX bugs found by the guide writer, to route after the fix agent (main.py, app_*.py, viewer, start.py):
1. Earlier results stay drawn over a new structure: untick/hide other structures' outputs when the structure changes.
2. Critical points hide inside ball-and-stick atoms; legend tiny and pale: larger points or switch atoms to wireframe.
3. Results tab has three nested tab bars: flatten.
4. After a run the isovalue lives under Display while Task stays open: add an "Adjust look" button in step 4.
5. Step 3 still says "Ready to run." after a finished run.
6. Start cards clip text when the panel narrows; the Project tree truncates job names.
7. Inline code loses its monospace font in the guide shown in the Help pane.
8. Display tab is long (selected-result controls below the fold); a/b/c axis labels small; labels overlap ellipsoids;
   the non-positive-definite banner appears at every load.
9. results.classify should be public (main uses the private name).

## 03:15
Committed: review-1 fixes (798e60a); full suite 536 passed. Meter 03:11: 5-hour 87 %, weekly 75 %, Fable 71 %.
Running (last launches before the 06:00 reset): opus UX fix round (the nine items under "03:05"; writes
docs/screenshots/10-14); sonnet interim zips for all targets + tools/test_bundle/smoke.py.
After 06:00 (second window, at most 2 agents at a time):
1. Review round 2 (whole branch incl. main/viewer/tour/help/occ) -> fixes.
2. Script-driven end-to-end run of all 26 workflows + OCC through the real window; design review from screenshots.
3. Presets per workflow, "rerun with other settings"; rubber-band selection and clip box in the viewer.
4. Final zips (3 targets) + all test_bundle runs; README; final report here.
5. NoSpherA2 JSON output for topology/basins (clone branch) if time remains.

## 03:36 - first window used up; idle until the 06:00 reset
Committed: usability round (85ea688), bundle smoke tests (7ce9c5a). Full suite: 550 passed in 5 min.
Meter 03:35: 5-hour 93 %, weekly 76 %, Fable 71 %. No agent is running. Interim zips of a dirty tree at 798e60a
passed on Windows 11, Ubuntu 20.04/24.04, Rocky 8 (macOS inspected only); rebuild at the end.
Left over from the usability round, to include in the next fix pass:
- an open density surface hides the critical points;
- critical points restored in a new session show in 3D but are not ticked in the Project tree;
- docs/user-guide.md still describes the old Display order and Results tabs (rerun tools/make_guide.py + edit text);
- screenshot 13: only the "b" axis label is inside the frame.
Second window queue (from 06:04; at most 2 agents at a time; target full at about 10:50):
1. Review round 2 over the whole branch (main, app_*, viewer, scene_*, tour, help, occ, workflow after the fixes).
2. Script-driven end-to-end run of all 26 workflows + OCC through the real window, with a design review of the
   screenshots as a new user would see them.
3. Fix pass for 1 and 2 and the leftovers above; update the user guide and its screenshots.
4. Presets per workflow and "rerun with other settings"; rubber-band selection and clip box in the viewer.
5. Final zips (3 targets) from a clean tree + all tools/test_bundle runs; README; final report here; delete the cron.
6. NoSpherA2 JSON output for topology/basins (clone branch), only if time remains.

## 06:10 - second window
Meter 06:04: 5-hour 8 %, weekly 77 %, Fable 74 %. Recurring check-in `92cc17e0` at :13/:43 (delete at 10:50-11:00).
Running: opus review round 2 -> docs/review-2.md; opus end-to-end run of all 27 tasks on the real desktop ->
docs/e2e-report.md, docs/e2e/, tools/e2e_drive.py; sonnet Linux run of the test suite in WSL -> docs/linux-test-report.md.
All three are read-only for the source. Next: one fix pass over their findings and the leftovers listed under 03:36.

## 06:25
Meter 06:22: 5-hour 16 %, weekly 79 %, Fable 74 %. Pace needed: about 18 points per hour (2-3 opus agents at once).
Committed: Linux test report (547/550 pass on Linux; one test assertion fixed), docs/review-2.md (ab9df64).
Running: opus end-to-end desktop run (docs/e2e-report.md); opus review-2 fix pass in an isolated agent worktree
(branch to merge into guided-app when it reports; includes the 03:36 leftovers); opus NoSpherA2 JSON output for
topology and basins in `.nosphera2-json` (branch results-json; patches + samples go to docs/nosphera2-patches/).
Next: merge the fix branch; fix pass for the e2e findings; GUI readers for the new JSON files (prefer JSON, fall back to
log parsing); presets + "rerun with other settings"; user guide refresh (tools/make_guide.py); final zips; final report.

## 07:15
Meter 06:48: 5-hour 32 %, weekly 81 %, Fable 75 %.
Committed: e2e report (14/27 tasks pass; ef3b885), NoSpherA2 results-json patches + samples (d002356), result views for
seven more output kinds (282e0e6), workflow display intents + panel job states + validated next steps (c386571).
KNOWN BROKEN until the wiring pass: main.py still connects the old `nextRequested` signature and does not yet use
`display_plan`, `set_job_state`, `cancelRequested`, `structureRequested`, `apply_carry`, nor the new view kinds
(`VIEWABLE` in app_results.py: charges, bond_indices, eqc, interaction, polarizability, bond_profile, fractal) and
`vectorsRequested`.
Running: opus review-2 fixes in an isolated agent worktree (main, app_*, viewer, scene_*, occ, cube, project);
opus JSON readers for topology/basins in results.py + views.py.
Next, strictly in this order:
1. Merge the review-2 worktree branch into guided-app (resolve conflicts; full suite).
2. Wiring pass in main/app_*: the host API of c386571, the new view kinds, vectorsRequested arrows in the scene,
   JSON-first results, e2e items handed to main (M7 select primary in Display, "Made n files", Project tree labels,
   drop banner, breadcrumb), then rerun tools/e2e_drive.py until all 27 tasks pass; fix what it shows.
3. User guide + help refresh (tools/make_guide.py), README, final zips + test_bundle, final report. Presets only if
   time remains.

## 07:30
Meter 07:11: 5-hour 43 %, weekly 83 %, Fable 76 %.
Committed/merged: JSON readers (b0defb6), presets (25a0164), review-2 fixes merged from the agent worktree (4a279e1;
its suite: 594 passed), README + docs/architecture.md (a722b5d).
Running: ONE opus integrator = the wiring pass (host API, new view kinds, vectors, JSON-first, repeat-job, OCC data
path check, then tools/e2e_drive.py on the real desktop until all 27 tasks pass; updates docs/e2e-report.md; full
suite; commits itself). Nothing else may edit source while it runs.
After it: user guide + help refresh for presets/new views/layout (tools/make_guide.py crashed on --help: check);
final zips (3 targets) + test_bundle runs; third short review of the wiring diff if budget allows; final report.

## 07:55
Meter 07:51: 5-hour 57 %, weekly 86 %, Fable 77 %.
Committed: NoSpherA2 `parser-fixes` patches (92aa801): 11 commits in `.nosphera2-json`, 6 code fixes + wiki fixes,
599 related NoSpherA2 tests pass. Verdicts: solvent crash and RI-fit-of-own-fchk crash got guards (root causes: occ
`single_point` uses an empty guess with a solvent; `-fchk` writes cartesian d/f shells whose density the reader
leaves empty); `-repulsion_overlap` and `-partition` behaviour are intended (wiki fixed).
For the maintainer: should `-fukui` without virtual orbitals stop the whole run (it now does)?
`tests/alanine_integrated_occ/alanine.owf.json` is tracked but no longer produced; `-nbo` sub-option errors name `-nbo`.
Running: opus integrator (wiring pass + e2e until 27/27); opus occ fixes in `.nosphera2-json` (branch occ-solvent on
top of parser-fixes: real solvent support in occ's driver, `output` string form) -> docs/nosphera2-patches/occ-fixes.
After the integrator: user guide/help refresh, final zips + tests, short review of the wiring diff, final report.

## 08:15
Meter 08:10: 5-hour 62 %, weekly 86 %, Fable 78 %.
The wiring pass is done and committed by the integrator (40dd48a .. 48e593f): the end-to-end driver now passes
27 of 27 tasks on the real desktop, all three tours complete, suite 692 passed. occ solvent patches committed (dde3978).
Running: opus polish pass (review of the wiring diff, leftovers a-e, visual polish from screenshots ->
docs/polish-notes.md, startup time; owns all source except help/tour/guide; commits itself); opus help + tours +
user guide text refresh (help/, help.py, tour.py, docs/user-guide.md, tools/make_guide.py; commits itself);
sonnet Linux rendering check in Docker from a snapshot -> docs/linux-render-report.md.
Then, in order: run tools/make_guide.py on the real desktop for the guide's screenshots; final zips for the three
targets from a clean tree + tools/test_bundle runs (sonnet); final report section here; delete cron `92cc17e0`.

## 09:00
Meter 08:57: 5-hour 77 %, weekly 89 %, Fable 79 %.
Committed: Linux rendering report (274103b; 3D view renders on software OpenGL in three containers); help/tours/guide
refresh (8e02ef4: 55 help pages, 5 tours, guide text; screenshots pending); polish pass (a01dd1c..a02e164: wiring
review fixes, labels in form-factor tables, Export image dialog, llvmpipe legend fix, shortcuts; suite 741 passing,
e2e 27/27; startup 3.9 s cold, of which 2.7 s is importing pyvista/VTK - left as is).
Running: opus guide screenshots on the desktop + last polish rows + guide walkthrough (owns source and desktop; commits
itself); opus review 3 of everything since review 2, read-only -> docs/review-3.md.
Then: fix the critical/major findings of review 3 if any (one opus agent, short); full suite; final zips for the three
targets from the clean tree + tools/test_bundle runs (sonnet); final report section; delete cron `92cc17e0`.
Latest possible start of the zips: 10:00.

## 09:25
Meter 09:22: 5-hour 83 %, weekly 90 %, Fable 79 %.
Committed: review 3 (ec895c4) and its fixes (0a5ae1f, 7c48753, 256fd3c, 9fa5ccb); guide screenshots regenerated
(29 pictures, 7.3 MB, shipped in the package), last polish rows, README pictures (27b999d, 01b01ad, 0b34951, 3944de0).
Running: opus, 25-minute box: window first, 3D view afterwards (first paint), two walkthrough leftovers; sonnet README
for the NoSpherA2 patch series (docs/nosphera2-patches/README.md).
Then, in this order, no further source edits afterwards:
1. Full suite (`uv run pytest -q -p no:cacheprovider`, about 15 min) - run by the controller in the background.
2. Final zips for windows, linux, macos from the clean tree + tools/test_bundle (win.ps1; linux.sh on ubuntu:24.04,
   ubuntu:20.04, rockylinux:8; macos_check.py) - sonnet.
3. Final report section at the end of this file; delete cron `92cc17e0`.

## FINAL REPORT (written 10:05, 19 Dec; amended below if the last two agents report before 10:50)

### Where everything is
- GUI: `D:\Claude_NoSpherA2_GUI`, local branch `guided-app` (about 90 commits on top of `main`; `main` is untouched;
  nothing pushed). Start from the checkout with `uv run nosgui`.
- Zips, built from commit 5de4c13 with NoSpherA2 library 1fa19ac: `dist/nosgui-windows-x86_64.zip` (259 MB),
  `dist/nosgui-linux-x86_64.zip` (367 MB), `dist/nosgui-macos-arm64.zip`, `dist/nosgui-macos-x86_64.zip`;
  `dist/SHA256SUMS.txt`, `dist/README-zips.txt`. Commits after 5de4c13 changed only docs, test scripts and patch files
  (and, if the last agent reports, `runner.py`: see the amendment).
- NoSpherA2 work (nothing pushed): `docs/nosphera2-patches/README.md` explains four patch series and how to apply them.
  Branches live in `D:\Claude_NoSpherA2_GUI\.nosphera2-wiki` (`wiki-master-gaps`) and `.nosphera2-json`
  (`results-json`, `parser-fixes`, `occ-solvent`, occ submodule branch `nosphera2-solvent-driver`).
- Your own NoSpherA2 checkout and the WSL repos were not touched.

### What the application is now
Start page with 26 guided tasks in plain words + an OCC calculation panel; each task is four steps (files, settings,
run, results) with bundled example data, presets, queued/running/cancelled states and working "What next?" links.
3D viewer in the centre (smooth lit surfaces, colour-by, slices, selection, measurements, camera tools, clip plane,
image and scene export; from a CIF: packing, ellipsoids, hydrogen bonds, disorder parts). Result views for every task
(charges, NBO/NRT, basins and critical points, fingerprint, bond indices, EQC, interaction energies, polarisability,
bond profiles, fractal plot, form-factor table summary with atom labels). Five tours, 55 help pages, a user guide with
29 screenshots. Expert "All options" page with search. Flags and library are NoSpherA2 master 1fa19ac.

### Evidence
- Full suite on the frozen tree: 758 passed, 1 failed in 19 min; the one failure was a regenerated sample file
  (fixed in fcd6224; `tests/test_views.py` + `tests/test_results.py` rerun: 82 passed). Not rerun as a whole after that.
- End-to-end driver on the real desktop (`tools/e2e_drive.py`): all 26 tasks + OCC pass, tours complete
  (first run before the wiring pass: 14 of 27). Report: `docs/e2e-report.md`, screenshots `docs/e2e/`.
- Three independent reviews (`docs/review-1.md`, `-2.md`, `-3.md`): 3 critical, 21 major, 39 minor findings; all
  critical and major ones fixed with tests; skipped minors are listed in the agents' commits and `docs/polish-notes.md`.
- Linux: 547 of 550 tests pass in WSL (the rest are Windows-only by design); the 3D view renders on software OpenGL in
  Ubuntu 24.04, 20.04 and Rocky 8 (`docs/linux-test-report.md`, `docs/linux-render-report.md`).
- Zips: Windows 11 from a fresh unzip (smoke + launcher window), Ubuntu 24.04 / 20.04 / Rocky 8 containers (smoke +
  launcher under Xvfb). macOS zips: inspected only, never run.

### Known problems and open points
- Once, on a heavily loaded machine, a bundle smoke run left a finished job in state "running" for 300 s; two reruns
  passed. An agent is investigating `Runner._finished` (see amendment).
- Cold start takes about 4 s before the window appears (2.7 s is importing the 3D libraries). A fix is being tried on
  a separate branch (see amendment); it is not in the zips.
- The default density surface (opacity 0.75) can look nearly opaque; lowering the default is a matter of taste.
- `docs/polish-notes.md` lists the remaining cosmetic rows (wide tables scroll sideways in a narrow dock, etc.).
- OCC: solvent is not offered because the shipped library crashes on it; the `occ-solvent` patches fix that.
- The delocalisation tab and both-atom bond-point names need the `results-json` patch in the library.
- macOS: untested. Wayland and real Linux GPU drivers: untested.

### Decisions for you
1. Merge `guided-app` into `main`? (I did not.)
2. Which NoSpherA2 patch series to apply; `-fukui` without virtual orbitals now stops the run; the occ commit must go
   to your occ fork before `occ-solvent` is usable by others (`docs/nosphera2-patches/README.md`).
3. Housekeeping when you are done looking: the worktrees `.nosphera2`, `.nosphera2-wiki`, `.nosphera2-json` (the last
   holds a 45-minute NoSpherA2 build), `.nos-bin`, `dist/`, the WSL copy `~/nosgui-linux-test`, and the Docker images
   pulled tonight; Docker Desktop is still running.

### Usage
Window 1 (01:20-06:00): 9 % -> 93 %. Window 2 (06:04-10:50): 8 % -> about 95 % (90 % at 09:52). Weekly meter:
62 % -> 91 % at 09:52. The 5-hour windows, not the weekly limit, capped what could be used, as planned.

### Amendment 2 (10:28): fast start is ready on its own branch
- Branch `fast-start` (commit 04e5c47, one commit on top of guided-app at fcd6224-era state; worktree
  `.claude/worktrees/agent-afbec408d09058126`). NOT merged and NOT in the zips.
- Measured on the real desktop, three runs each, from process launch: first paint 1.90 / 1.87 / 1.88 s with the
  branch against 3.94 / 3.93 / 4.01 s without; the 3D view is ready at 4.08 / 4.10 / 4.04 s (about 0.1 s later than
  before). n = 3 per variant, same sitting, alternating runs.
- How: `run()` shows the window with a placeholder, then imports the viewer on the GUI thread; `Main()` constructed
  directly (all tests) stays synchronous. 352 GUI tests pass on the branch including the new `tests/test_faststart.py`.
- Known gaps: input waits about 2.2 s while the 3D libraries load; the Display tab and the 3D view menu appear only
  once the view has arrived. The branch was cut before the runner fix 20f0d56: rebase or merge before use.
- Decision for you: try it (`git switch fast-start`, `uv run nosgui`) and merge if you like the feel.
- Leftover: branch `worktree-agent-ab53d7629c9887925` is the already-merged review-2 fix branch; it and its
  worktree folder can be deleted.

### Amendment 1 (10:15)
- The final report above was written at 09:54, not 10:05.
- Stuck job: not reproduced in 300 stress jobs under load, so the one observed hang is unexplained. A real hole that
  would cause exactly this was closed (20f0d56): if collecting a finished job's results raised, the queue never heard
  the job had ended. Three new fault tests hang without the fix and pass with it.
- The zips in `dist/` were REBUILT from 20f0d56 (they supersede the 5de4c13 ones mentioned above): windows
  258,942,867 bytes, linux 367,317,139, macos-arm64 358,506,695, macos-x86_64 371,786,423; hashes in
  `dist/SHA256SUMS.txt`. Tested again: Windows smoke + launcher twice (94 s and 95 s, both OK), Rocky 8, Ubuntu 24.04
  and 20.04 containers (smoke + launcher under Xvfb), macOS zips inspected only.
- The full GUI suite was not rerun after 20f0d56; `tests/test_runner.py`, `test_worker.py`, `test_app.py` were (83 passed).

## Skipped or blocked
(none yet)
