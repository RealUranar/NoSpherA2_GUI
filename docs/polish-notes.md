# Polish notes (2026-12-19)

Judged from real screenshots on the Windows desktop: the end-to-end driver's 27 tasks at 1400 x 900 plus the start
page, the Display tab, six Results views, the Jobs tab, a failed job, OCC beside Help at 1280 x 800 and 1400 x 900, a
1256 x 669 window (what a 1366 x 768 screen gets) and five views in dark mode. Ordered by how much a new user notices.
"Fixed" means changed and seen again in a new screenshot; "open" means not done in this pass.

## Wiring diff (dde3978..48e593f), reviewed before the polish

| Defect | Status |
|---|---|
| A planned result table that cannot be parsed vanished silently (`open_view(quiet=True)` also hid parse errors) | fixed: a parse error always says so |
| "Run again with these settings" and recent jobs: a folder input (SALTED model folder) counted as gone (`is_file`), and "Run again" did not say which files were gone | fixed: one `reopen_task` for both, `exists()`, the task banner names gone files and skipped settings |
| `structureRequested(None)` cleared a molecule the user had opened if a task had shown the same file before | fixed: opening a structure makes it the user's |
| Refilling a panel ("Run again", "What next?") while its job runs dropped the running job's settings (`run_state`), so its outputs were labelled from the new settings | fixed: `reset` keeps `run_state` while busy |
| Text cube read "in one go": 125 MB peak for a 162^3 cube (3.7 x the array; the test claimed < 3 x on a small cube with tiny chunks) | fixed: 1 MB parse chunks, 98 MB peak (file bytes + 1.0 x array); the test bound is now file size + 1.25 x array, plus a test that the file can be replaced mid-parse |
| Dipole arrows stayed in the scene when another molecule was loaded (drawn over the wrong atoms) and when their table was closed | fixed: they belong to the molecule shown and to the table that drew them |
| `add_vectors` units and scaling | checked: Å positions converted to bohr, longest arrow 1.2 Å, legend gives the longest in the table's unit; looked right on the desktop (charges, properties) |
| OCC energy table rows | checked: nuclear + kinetic + e-n + e-e = total to 1e-8 Eh in four OCC logs (HF, PBE, PBE0, MP2); test added |
| Job-state transitions, queue signals vs. panel state | no defect found (Cancel cannot start a second job; a job cancelled while queued reaches its panel through `_sync_panels`) |
| `display_plan` "view" field | not used by the host: the view comes from the file kind; all 27 tasks open the intended table, so left as is |

## Seen in the screenshots

| # | Flaw | Status |
|---|---|---|
| 1 | Opening a tall plot (fingerprint) or a table with many segments made the bottom dock grow for good: the 3D view shrank to ~270 px and the Project tree to 150 px for the rest of the session | fixed: each Results page scrolls inside its own area |
| 2 | Project tree: every job row elided to "Form factors for ..." (five tasks look the same); dock 224 px | fixed: 18 % of the width (252 px at 1400), middle elision, remembered width |
| 3 | Failed run: the message was a C++ signature ("Error in auto __cdecl WFN::read_gbw(...) at: D:\a\...") instead of NoSpherA2's sentence | fixed: the worker's console line goes through the same parser as the log |
| 4 | Failed run: "The run failed: ..." under Run was green | fixed: problem colour |
| 5 | Results list: horizontal scrollbar, names cut ("Positions, charges, dipoles and q") | fixed: names wrap, no sideways scrolling, list 150 px |
| 6 | Results page title clipped ("Energy terms of every contacting pair in kJ/mol, plus the lattice energ") | fixed: the title wraps and takes the room before the file name |
| 7 | Bottom dock opened at 24 % of the height: a table showed two or three rows | fixed: 30 % and compact table rows (row height from the font, not the header padding: 30 -> 24 px) |
| 8 | OCC panel cut on the right next to Help at 1280 x 800 and 1400 x 900 | fixed: Task tab min 360 px, Help opens at 320 px below 1500 px window width, the widest OCC check box shortened |
| 9 | Dark mode: the icon-only toolbar buttons (labels, measure, save image) almost invisible | fixed: re-coloured with the theme |
| 10 | Step 3 "This will produce" list stays open after a successful run, step 4 starts low | fixed: folded once step 4 lists the files |
| 11 | Form-factor tables listed 32-digit ids | fixed: resolved to the CIF's labels as NoSpherA2's `-tsc_labels` does (exact atomID match), from the job's CIF or the CIF shown; the file is not changed |
| 12 | Display tab: lower-case controls ("show the negative lobe too", "none", "off", "element", "show hydrogens") next to sentence-case ones elsewhere | fixed: sentence case |
| 13 | Display tab: empty Measurements list with Delete/Clear, nothing says how to measure | fixed: "None yet: press M, then click two atoms" until there is one |
| 14 | Log tab after a job: a greyed-out Cancel button | fixed: shown only while a job runs |
| 15 | Opened tables (interaction energies, polarisabilities, charges...) had a plain file icon in the tree | fixed: table / chart icons for every viewable kind |
| 16 | Critical-point legend grew with the view's height (a tall view: a large dark box) | fixed: about 130 x 20 px per row |
| 17 | First window 1500 x 950 regardless of the screen: off-screen on 1366 x 768 | fixed: at most 94 % of the free area, centred; checked at 1256 x 669 (nothing essential off-screen) |
| 18 | Keyboard: no Ctrl+Enter, Ctrl+1/2/3; Esc ended picking only when the 3D view had focus | fixed; listed in Help > Keyboard shortcuts |
| 18a | Export options (size, transparent, publication, clipboard, 3D scene) existed in code but no menu reached them | fixed: "Export image…" dialog from the toolbar button and the 3D view menu |
| 18b | Linux software OpenGL: an export of a scene with critical points came out black / without legend (docs/linux-render-report.md) | fixed: the legend is drawn once in a throw-away window first (verified in the containers by that report; Windows export unchanged, checked non-black on the desktop) |
| 19 | The Log tab ends with NoSpherA2's citation block for tasks whose numbers are in tables | open |
| 20 | Wide tables (atomic dipoles and quadrupoles, interaction energies) still scroll sideways in the 670 px Results area | open (needs column choice per view) |
| 21 | Breadcrumb repeats the task title right above the same title in large type | open |
| 22 | Basins table mixes 1.165e+06 and 0.4624 in one column (nuclear vs bond Laplacians) | open (scientific notation is right for the nuclear values) |
| 23 | Density isosurface at the default isovalue hides the atoms (opaque blue) | open (Display has opacity) |
| 24 | Step 2 summary line is cut without an ellipsis when several settings changed | open |
| 25 | Toolbar mixes icon-only buttons and "Reset view" as text | open |
| 26 | Cold start 3.9-4.0 s to first paint (3 runs), 2.7 s of it importing pyvista/VTK/matplotlib; deferring them needs SceneView created after first paint, which touches the actions, shortcuts and every mixin: not a small change | open |
