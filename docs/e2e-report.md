# End-to-end check of every start-page task (real window, real OpenGL)

## After the wiring pass (2026-12-19, second run of the day)

Same driver, same desktop, window and throw-away settings scope; the driver now also sets `OCC_DATA_PATH` to a folder
that does not exist (the owner's stale value, B1) and records, per task, the plan's primary object, what Display has
selected, which plan tables opened, and whether the first *What next?* button is inside the panel's visible area. It
prints a verdict per task (`verdict()` in the driver: fail = does not load, run or make its files; partial = wrong or
missing result, a cross-check mismatch, a banner, an unusable or hidden next step). Four full runs were needed; the
table is the fourth (screenshots and `docs/e2e/results.json` are from it). No process was left behind (tasklist).

| # | Task | Verdict | What is shown now |
|---|---|---|---|
| 1-5 | tsc_hkl, tsc_dmin, tsc_disorder, tsc_rifit, tsc_salted | pass | molecule + form-factor table; tsc_dmin's next step sets *Write labels* and carries table + CIF |
| 6 | xcw | pass | table of the last λ step |
| 7 | maps | pass | density coloured by ESP, selected in Display |
| 8 | esp_surface | pass | ESP surface |
| 9 | hirshfeld_surface | pass | **d_norm** (red-white-blue, white at 0) + fingerprint |
| 10 | nci | pass | **NCI surface** coloured by signed density (±colour_max) |
| 11 | fukui | pass | f+ |
| 12 | density_difference | pass | **the difference** (±0.003); example now DFT vs HF, 0.2 e moved |
| 13 | deformation | pass | the chosen atom's map |
| 14 | basins | pass | critical points (JSON first) + QTAIM and ELI-D tables |
| 15 | fba | pass | critical points + QTAIM, ELI-D, NBO, bond indices, five-scheme charges, Laplacian profiles |
| 16 | nbo | pass | NBO tabs |
| 17 | charges | pass | **MBIS table** (arrows on demand) |
| 18 | rgbi | pass | **bond index table** |
| 19 | ibo | pass | IBO |
| 20 | eqc | pass | **EQC terms table** |
| 21 | interaction_energy | pass | **the epoxide crystal** (CIF the .job names) + **pair/lattice table** |
| 22 | properties | pass | **atomic dipole table** |
| 23 | polarizability | pass | **tensor table** |
| 24 | convert_wfn | pass | molecule (nothing else to show) |
| 25 | tsc_tools | pass | **its own CIF** + table |
| 26 | cube_tools | pass | **fractal plot** |
| 27 | OCC panel | pass | quick look and DFT + maps both run **with the stale OCC_DATA_PATH**; density coloured by ESP |

**Totals: 27 pass, 0 partial, 0 fail.** Tours *first* (13 steps; "Running" is skipped for a sub-second job), *viewer*
(6) and *occ* (5) complete; every anchor found and on screen, no bubble over its target; the tour's own maps job
now finishes and Display has the new density selected (M7). First-time mistakes: missing .hkl (Run off, slot says
so), wrong file on a slot (slot message only: no banner, not listed under Inputs, view does not try to read it), NBO
with a .wfn (refused with the reason), cancel while running ("Running… 0:02", then step 3 "Cancelled", no "failed"),
same example twice (one table per file, replaced), second task while one runs ("Queued: 1 job ahead.").

What changed (code): the main window uses the panel's host API (job states from the queue, `display_plan` instead
of its own guessing, `structureRequested`, `nextRequested` + `apply_carry`, no scrolling of the panel); every result
kind with a view opens in Results (deduplicated per file), anything else opens as text; atomic dipole arrows in the 3D
view (`SceneView.add_vectors`); hiding the selected object selects a shown one; Project tree and Results titles use the
task's own words, earlier jobs fold away; "Run again with these settings…" in the tree and the Jobs tab opens the task
with the job's files and settings (not run). Found by the driver and fixed: a text cube was held open while it was read,
so a rerun right after opening a task failed on Windows ("remove: … being used by another process") — it is now read
in one go; a long result name widened the bottom dock and squeezed the Project tree to 80 px, pushing *What next?* out
of view.

Still open (none blocks a task): form-factor tables list hashed ids, not labels (old minor 9); Project tree rows of
finished jobs are still elided when the dock is narrow; the OCC panel after the occ tour's Help dock is cut on the left
(old minor); step 3's "This will produce" list stays open after a run, so on long output lists step 4 starts low;
the Log tab still shows citations at its end for tasks whose numbers are in tables now.

## Before the wiring pass

Branch `guided-app` at e2a4435, 2026-12-19, Windows 11, window 1400 x 900, light theme, throw-away settings scope
(`NOSGUI_SETTINGS` in a temp folder; deleted afterwards). Driver: `tools/e2e_drive.py` (rerun with
`uv run python tools/e2e_drive.py [--only id,...] [--out docs/e2e]`; `E2E_KEEP=1` keeps the example folders).
One full run: 337 s (26 tasks 4-9 s each, mistakes 107 s, OCC 12 s, tours 52 s). Raw record of every check:
`docs/e2e/results.json`; screenshots `docs/e2e/<nn>-<id>.png` (final state) and `<nn>-<id>-ready.png` (before Run).

Each task was driven as a new user would: click the card, *Try with example data*, read the step states, click
**Run**, wait, read step 4 / Project tree / 3D view / Results dock / Log, click *Show* on the first non-log output
when no table had opened, then click the first *What next?* and read the carried inputs and the new panel's problems.
Tasks ran one after another in one session (as a user would); 3D results of the previous task were hidden and the
Results dock emptied between tasks. Numbers were cross-checked against the result files with the driver's own parsers
(`check()` in the driver); all those checks agree with what the window shows (list under the table).

## Summary table

Loads = example filled, Run enabled with "Ready to run.", structure in 3D with the right atom count (checked against
the file headers). Outputs = every declared output exists, is fresh and is listed in step 4.

| # | Task | Loads | Runs | Outputs | Shown in 3D | Tables ok | Next step ok | s | Verdict | Note |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | tsc_hkl | yes (18 at.) | done | yes | molecule only (fine) | summary ok | yes (maps) | 5.9 | pass | Table lists hashed ids, not atom labels |
| 2 | tsc_dmin | yes (7) | done | yes | molecule | summary ok | **no** | 5.8 | fail | Next → tsc_tools carries a .tsc, tool defaults to *Binary to text*: Run blocked |
| 3 | tsc_disorder | yes (50) | done | yes | molecule + cell | summary ok (50 at., 5,408 refl.) | yes | 6.0 | pass | Fragment table's last column clipped |
| 4 | tsc_rifit | yes (7) | done | yes | molecule | summary ok | yes | 5.7 | pass | Earlier table set aside as experimental_1.tscb, listed |
| 5 | tsc_salted | yes (14) | done | yes | molecule | summary ok | yes | 5.7 | pass | |
| 6 | xcw | yes (23) | done | yes (18 files) | molecule + cell | shows λ=0 table | yes (last λ .wfn) | 8.9 | pass | Results opens the first λ step, not the last; 21 rows in step 4 |
| 7 | maps | yes (7) | done | yes | density | n/a | yes | 6.5 | pass | |
| 8 | esp_surface | yes (7) | done | yes | ESP surface | n/a | yes | 6.4 | pass | No colour bar; .mtl/.stage1 listed as results; *Show* on .mtl does nothing |
| 9 | hirshfeld_surface | yes (45) | done | yes | **d_e**, not d_norm | fingerprint ok | **no** (carries nothing) | 5.9 | fail | d_e drawn with a symmetric −2.1..2.1 scale for a positive distance |
| 10 | nci | yes (47) | done | yes | **signed-ρ cube**, not the NCI surface | none (Show → raw numbers) | **no** (carries nothing) | 7.1 | fail | |
| 11 | fukui | yes (7) | done | yes | dual descriptor | n/a | yes | 6.7 | pass | |
| 12 | density_difference | yes (7) | done | yes | **second density**, not the difference | n/a | yes | 6.7 | fail | Example pair differs by 1e-7 e: the difference is empty anyway |
| 13 | deformation | yes (7) | done | yes | atom 1's map | n/a | yes | 6.8 | pass | Example chose C2, view shows O1's deformation |
| 14 | basins | yes (7) | done | yes | critical points | ELI-D ok; QTAIM not opened | yes | 6.6 | pass | Numbers cross-checked (below) |
| 15 | fba | yes (7) | done | yes (17 files) | critical points | only ELI-D opens | yes | 6.8 | partial | NBO, bond indices, charges of 5 schemes: no table opens |
| 16 | nbo | yes (7) | done | yes | nothing (fine) | NBO tabs ok | yes | 5.9 | pass | Best result view of all tasks |
| 17 | charges | yes (7) | done | yes | nothing | **none**; *Show* does nothing | yes | 6.4 | fail | The charges are nowhere on screen |
| 18 | rgbi | yes (8) | done | yes | nothing | **none**; *Show* does nothing | yes | 6.5 | fail | |
| 19 | ibo | yes (7) | done | yes | IBO 10 | n/a | yes | 6.7 | pass | |
| 20 | eqc | yes (8) | done | yes | nothing | **none**; *Show* does nothing | yes | 6.7 | fail | |
| 21 | interaction_energy | **stale ethane (8)** | done | yes | wrong molecule | **none**; *Show* does nothing | no next | 6.5 | fail | 3D keeps the EQC ethane for an epoxide crystal |
| 22 | properties | yes (7) | done | log only | nothing | none (numbers in log) | yes | 6.3 | partial | Log tail shows citations, not the dipoles |
| 23 | polarizability | yes (4) | done | yes | nothing | none; *Show* → raw text | no next | 5.8 | partial | |
| 24 | convert_wfn | yes (4) | done | yes | nothing (fine) | n/a | yes | 6.5 | pass | |
| 25 | tsc_tools | **stale formate (4)** | done | yes | wrong molecule | summary ok | no next | 4.4 | pass | Table is epoxide's, view shows formate from the task before |
| 26 | cube_tools | yes (55) | done | yes | nothing | **none**; *Show* does nothing | **no** (carries nothing) | 6.5 | fail | Fractal plot never drawn |
| 27 | OCC panel | yes (7 / 3) | **failed** with the machine's env; done after fixing it | yes | density coloured by ESP | energies, plot, levels ok | n/a | 12.1 | partial | Blocker B1 |

**Totals: 14 pass, 4 partial, 9 fail** (27 tasks).

Independent cross-checks (all agree with the window):
- basins/fba: ELI-D C2 core 2.0935 e, 0.7973 bohr³ = 0.1181 Å³ in the table; QTAIM charges of 7 atoms sum to +0.0145 e;
  critical points 7 nuclear, 7 bond, 1 ring, 0 cage, n−b+r−c = 1 (Poincaré-Hopf).
- nbo/fba: NPA charges in the .json equal the report for all 7 atoms, sum 0.00000; Charges tab O1 −0.5610 (json −0.560974768).
- charges: MBIS charges in `epoxide.xyzq` sum to +0.0011 e, O1 −0.365. rgbi: N–B covalent 1.016, ionic 0.612, total 1.186.
  eqc: C–C covalency 59.5 %. interaction_energy: 9 pairs, strongest −17.313 kJ/mol (= sum of its terms), lattice −43.6 kJ/mol.
  polarizability: 40 rows, Becke charges sum −0.0005, C1 α_zz 12.12 a.u. All plausible; none of these are shown in a table.
- tsc tasks: scatterer count of every table = rows shown = atom rows in the CIF (18, 7, 50, 7, 14, 23); reflections 23 / 155 / 5,408 / 402.
- hirshfeld: 1,560 triangles, d_norm −0.662..1.220 (red spots exist, but the view shows d_e).
- OCC (after fixing the environment): HF/def2-SVP epoxide E = −152.70499229 Eh in the panel = −152.704992290844 in the OCC log;
  HOMO −0.45278 / LUMO 0.19923 Eh = fchk (−0.452783996 / 0.199228095); 8 iterations in the plot.
  r²SCAN/def2-TZVP water E = −76.41954349 Eh = log; HOMO −0.27263 / LUMO 0.03552 Eh = fchk; maps follow-up made rho and ESP,
  density coloured by the ESP shown in 3D.

## Findings

### Blocker

**B1 OCC: every job fails on a machine with a stale `OCC_DATA_PATH`** (OCC panel; `occ-1-quick.png`).
Did: opened the epoxide, OCC card, *Quick look*, Run. Happened: "OCC DATA PATH is invalid! … No valid OCC data directory
found near executable directory: \"C:\\\\Users\\\\…\"" (raw, multi-line, doubled backslashes). The user environment here has
`OCC_DATA_PATH=C:\Users\…\NoSpherA2\Lib\occ\share\occ`, which does not exist. `occ.share_dir()` already treats such a value
as stale (the panel lists methods and basis sets from the clone), but `project.job_env()` passes any set `OCC_DATA_PATH`
through to the job (and the bundle launchers use `if not defined OCC_DATA_PATH`). With the DFT preset and *Then compute
density and ESP maps*, the maps job still ran after OCC failed and failed too ("wavefunction does not exist:
water.owf.fchk"), so the user gets two red errors. Should: jobs get the folder `share_dir()` chose whenever the inherited
one has no `basis` folder; follow-ups are skipped when the OCC job fails; the error is one plain sentence.
After overriding the job environment the whole OCC path works (`occ-1-quick-fixed-env.png`, `occ-2-dft-maps.png`).

### Major

**M1 Table-like results with no view; "Show" silently does nothing** (charges, rgbi, eqc, interaction_energy, fba,
cube_tools, polarizability, properties; `17-charges.png`, `21-interaction_energy.png`, `26-cube_tools.png`).
Did: ran the example, looked at Results, clicked *Show* on the first non-log output. Happened: Results stays empty; for
.xyzq, .rgbi_log, .eqc_log, interaction_energies.txt, the fractal plot and .mtl the click has no visible effect at all
(no tab, no message); polarizabilities.dat opens as raw text. The Log tail shows the citation block, not the numbers.
Should: each of these opens a table automatically (charges per atom, bond indices, energy terms, pair energies +
lattice energy, polarisability tensors, fractal plot), and *Show* on anything without a view opens the text with a line
saying so.

**M2 The wrong result is drawn in 3D** (density_difference `12-density_difference.png`, hirshfeld_surface
`09-hirshfeld_surface.png`, nci `10-nci.png`). `auto_show` prefers any `_rho` cube, else the first drawable output in
file order. density_difference shows `epoxide_61_rho.cube` (the second density) instead of the difference; hirshfeld
shows the d_e surface (first alphabetically) with a symmetric −2.1..2.1 colour bar for a positive distance, instead of
d_norm; nci shows the signed-density cube as red blobs instead of the coloured NCI surface (.obj). Should: the
definition names what to show first (difference, d_norm with its red-white-blue scale, the NCI surface).

**M3 A running or queued job shows the previous run as finished** (maps, charges; `m4-running.png`, `m6-queued.png`).
Did: Run again with a 0.02 Å grid (81 s), and in another test started charges while maps ran. Happened: while running or
queued, steps 3 and 4 say "Done", the panel says "Ready to run.", Run stays enabled (a second click queues a duplicate)
and step 4 still lists the old files. After Cancel: "**The run failed.** Cancelled." with "Fix what it says and press
Run again." and step 3 "Failed" (`m4-cancelled.png`). Should: "Running…" / "Queued, 1 ahead" in step 3, old results
cleared or greyed, Run disabled or "Queue another run"; a cancel is neutral ("Cancelled. Nothing new was written.").

**M4 *What next?* leads to a task that cannot run or to unrelated files** (tsc_dmin, hirshfeld_surface, nci, cube_tools;
`02-tsc_dmin.png`). tsc_dmin → *tsc_tools* carries `experimental.tsc`, the tool's default task is *Binary to text*, and
the new panel says "“Binary to text” needs a .tscb file". hirshfeld → esp_surface, nci → basins and cube_tools → maps
carry nothing (no wavefunction in those examples); because panels keep their state, the target opens with the epoxide
from an earlier example, unrelated to the sucrose or the NCI pair. Should: offer only suggestions whose carry is
complete (or say what to add), set the target's mode to match the carried file, and clear inputs that do not belong.

**M5 The 3D view keeps an unrelated molecule** (interaction_energy `21-interaction_energy.png`, tsc_tools
`25-tsc_tools.png`). Tasks whose inputs carry no `structure` leave the previous molecule on screen: the epoxide crystal's
interaction energies are shown next to the ethane from EQC; the epoxide form-factor table next to formate. A new user
reads this as "the program used the wrong molecule". Should: show the task's own structure (the CIF / the wavefunction
named in crystal.job) or empty the view with a sentence.

**M6 After a run, step 4 is only half in view** (maps, basins, tsc_disorder, esp_surface, hirshfeld, deformation;
`07-maps.png`, `14-basins.png`). The panel scrolls so that only the "Finished. Took …" line shows at the bottom edge;
the output list and *What next?* are below the fold, so the guidance a new user needs next is invisible.

**M7 Display keeps a stale "selected result"** (tour *first*, step 10; `tour-first-10.png`). After earlier tasks, the
maps result is drawn but the Display tab's isovalue belongs to `IBO 10.cube` (hidden). The tour's "type 0.1 and press
Enter: the surface shrinks" changes nothing visible. Should: a newly shown result becomes the selected object.

### Minor

- **Output labels** (all tasks; `17-charges.png`, `08-esp_surface.png`): step 4 and the tree use the file name as label
  ("epoxide.xyzq: epoxide.xyzq", "nh3bh3.rgbi_log: …", "epoxide_rho_esp.mtl: …", "….obj.stage1: …"); labels differ from
  "This will produce" ("QTAIM table: charges, volumes…" becomes "QTAIM report"); "Made 1 file." above three rows (logs).
- **Form-factor tables list 16-byte hashed ids** (all tsc tasks, `01-tsc_hkl.png`): "Scatterers are stored as hashed ids,
  not names" even when the CIF that maps them is next to the table; the Element column is empty.
- **XCW** (`06-xcw.png`): Results opens `NA2_0000000.tscb` (λ = 0), not the last step's table; step 4 has 21 rows.
- **basins/fba**: only the ELI-D table opens; the QTAIM table (charges, volumes, DIs) needs a double-click in the tree.
- **Running the same example twice** (`m5-twice.png`): Results gets a second identical "ELI-D report" entry.
- **Wrong file dropped on a slot** (maps, `m2-wrong-drop-slot.png`): the slot message is right ("fixture.tscb is a .tscb
  file; “Wavefunction” takes …"), but a red banner "Could not read fixture.tscb … no atoms the viewer can read" appears as
  well and the Project tree lists it as an input. The panel-level drop note "Not used: fixture.tscb" stays after *Try with
  example data* (`m4-running.png`, `tour-first-03.png`).
- **NBO with a .wfn** (`m3-nbo-wfn.png`): refused before Run (good), but the text says only which extensions are taken;
  the reason (no contracted basis) is in the grey note below.
- **density_difference example**: the two wavefunctions differ by 1.2e-7 electrons (RSR 5e-9): the difference map is empty.
- **deformation**: the example asks for C2, the view shows atom 1 (O1).
- **Project tree** (every screenshot): names elided in the middle to "Form f…inary)", "Maps of …d fields", "Hirs…d_e)";
  with 26 jobs the tree is a long list of unreadable rows.
- **OCC energy table** (`occ-2-dft-maps.png`): "Exchange–correlation (DFT)" is listed as its own row, but it is already
  inside "Electron–electron repulsion": the rows do not add up to the total (−85.72 vs −76.42 Eh). HF rows do add up.
- **OCC panel after a run** stays scrolled at the top; the convergence plot and orbital diagram are below the fold.
- **OCC with a newly chosen .xyz** (first run, before the env fix): the water molecule sat at the left edge of the view
  (camera not reset) and the Project tree's Inputs still listed epoxide.gbw.
- **ESP surface** (`08-esp_surface.png`): no colour bar or unit, while OCC's density+ESP map has one (`occ-2-dft-maps.png`).
- **Tour *occ*, step 3** (`tour-occ-03.png`): spotlight on the *Quick look* card only, text also explains *Standard DFT*;
  the Help dock opened by the first tour's last step stays open and narrows the task column so the OCC panel is cut off on
  the left ("ntum chemistry with OCC") without a horizontal scrollbar.

### Polish

- tsc_disorder fragment table: the last column (ECP) is cut off at the right (`03-tsc_disorder.png`).
- Tour *first*: step 8 "Running" is skipped for a sub-second job (the job ends before the bubble updates); harmless.
- Tour bubbles sometimes cover the heading of what they talk about (`tour-first-10.png`: "Selected result" → "esult").
- With the Log tab in front, the 3D view is reduced to ~270 px height (`10-nci.png`, `17-charges.png`).
- Breadcrumb overlaps the first line of the task description when the panel is scrolled (`14-basins.png`).

### Checked and fine

Missing required file (tsc_hkl without .hkl, `m1-missing-file.png`): Run disabled, "Choose the reflection file (.hkl).",
step 1 "Now". Queue of two jobs: toolbar "1 running, 1 queued", both finish, each panel gets its own results. All three
tours run end to end; every spotlight target exists and is on screen; no bubble covers its target. Every example loads
with all required inputs and the right atom count; every job ends "done"; every declared output exists and is listed.

## Ten changes that would most help a new user

1. **OCC jobs use the data folder the panel uses** (B1): in `project.job_env()` take `occ.share_dir()` (ignore an inherited
   `OCC_DATA_PATH` without a `basis` folder), same check in the launchers; skip queued follow-ups of a failed OCC job; show
   "OCC could not find its basis sets (OCC_DATA_PATH points to a folder that does not exist)".
2. **A view for every table-like output, opened automatically** (M1): parsers + `DataTable` views for `.xyzq` (atom,
   charge, dipole), `.rgbi_log` (bond, covalent, ionic, total), `.eqc_log` (terms, covalency), `interaction_energies.txt`
   (pairs sorted by energy, lattice energy as a total line), `polarizabilities.dat` (per scheme), the fractal plot;
   `auto_show` opens it. *Show* on a file without a view opens the text view titled "No table for this file; its text:".
3. **Let each workflow name what to show first** (M2): an output field such as `"show": true`; set it for the difference
   cube (two-colour ± isosurface), `Hirshfeld_surface_norm.obj` (fixed d_norm red-white-blue scale), the NCI .obj surface,
   the chosen atom's deformation map, the last XCW table; `auto_show` uses it before the `_rho` rule.
4. **Honest run state in the panel** (M3): on Run clear `result_box`, set step 3 to "Running…" or "Queued (n ahead)",
   disable Run until the job ends (or label it "Queue another run"); on cancel show a neutral "Cancelled. Nothing new
   was written." without "failed".
5. **Show the whole of step 4 after a run** (M6): scroll so the last *What next?* button is visible (ensureWidgetVisible on
   it, not on the box top), and make the first *What next?* button primary.
6. **Only runnable suggestions in *What next?*** (M4): hide a suggestion whose carry is empty, or show it as "Choose a
   wavefunction first"; let `carry` set options (tsc_dmin → tsc_tools with task "Text to binary"); reset inputs of the
   target panel that were not carried.
7. **The 3D view follows the task** (M5): when a task opens or its example loads, show its first structure-like input
   (CIF, the wavefunction named in a .job, a table's CIF), else clear the view with "This task has no molecule to show".
8. **Readable output list** (minor): label outputs with the definition's words, put logs, .mtl, .stage1, .vmd, .py under
   "Other files (n)", and count "Made n files" from the visible rows; same labels in the Project tree.
9. **Form-factor table with atom labels** (minor): read the CIF next to the table (or the job's CIF) and show label and
   element per scatterer instead of hashed ids; show reflections and d_min in the summary line.
10. **New result = selected object; tidy Project tree** (M7, minor): select the newest drawn result in Display; elide tree
   names at the end with the job's short title, group finished jobs under "Earlier jobs (n)" collapsed.

## dusk-bite, density sources (2026-12-20)

Branch `dusk` at 2988d12 plus the help and driver commits on top, NoSpherA2 library built from `dusk-bite` (9202b109,
`.nosphera2-dusk/build/release-windows/bin/NoSpherA2.dll`), SALTED examples with that checkout's `tests/SALTED/Model`
(knows H, C, N, O, S). Real desktop (Windows 11, OpenGL), 1400 x 900, throw-away settings scope. One full pass
`uv run python tools/e2e_drive.py` (all tasks, the new source runs, mistakes, the DUSK panel, five tours); results in
`docs/e2e/results.json`, pictures beside it. New in the driver: `<task>@<source>` runs click **Density from** and load
that source's example, wait for the chained DUSK stage, record the jobs and what is drawn, and for DUSK press Run a
second time to see the wavefunction reused; `salted_check` is checked against its JSON and must colour the atoms.

| Task | Density from | Verdict | Jobs (s) | Drawn in 3D | Pictures |
| --- | --- | --- | --- | --- | --- |
| maps@dusk | DUSK r²SCAN/def2-SVP, alanine | pass | `-occ` 3.5, maps 0.6; Run again: maps only | density coloured by ESP (`alanine.owf_rho.cube`) | `s1-maps-dusk*.png` |
| maps@salted | SALTED test model, alanine | pass | maps 0.7, no `-occ` | density coloured by ESP (`alanine_rho.cube`) | `s2-maps-salted*.png` |
| esp_surface@salted | SALTED test model, alanine | pass | 0.6 | ESP surface (`alanine_rho_esp.obj`) | `s3-esp_surface-salted*.png` |
| salted_check | epoxide.xyz + test model | pass | 0.4 | atoms coloured by novelty; 7 table rows = 7 atoms, most novel C5 0.138 | `27-salted_check*.png` |
| DUSK panel, quick look | epoxide from the open .gbw | done | 3.4 | molecule; SCF plot, levels; HOMO/LUMO match the .fchk | `dusk-1-*.png` |
| DUSK panel, r²SCAN/def2-TZVP + maps | water.xyz | done | SCF 3.7, then maps | density + ESP | `dusk-2-*.png` |
| 26 file-based tasks (regression) | wavefunction file | 26 pass | all done | every declared output found and listed | `01-…26-*.png` |
| mistakes, five tours | | as before; every tour completed, no step stuck, every anchor found | | | `m*.png`, `tour-*.png` |

"What next?" after both SALTED runs opens *Check a SALTED model* with molecule and model carried and Run enabled;
after maps@dusk it opens basins with `alanine.owf.fchk`. The "drawn" share of non-background pixels (0.64-0.74) only
says the view is not empty: the molecule alone fills about 0.65, so for result surfaces the recorded `scene_shown` is
the evidence. `tour-dusk-01.png` still shows the old first-step text (the tour text changed while this run was going).

Guide pictures retaken on the same desktop: `dusk.png`, `dusk-result.png` (they showed the OCC panel), new
`source-dusk.png`, `source-dusk-result.png`, `source-salted-result.png`, `salted-check-result.png`.

### Defects seen (application files, not fixed here)

- **SALTED check fails on the molecule it is meant for** (`views.salted_distance_view`): for an atom whose element the
  model does not know, `-SALTED_distance` writes `"status": "filled", "nov0": null` (chloromethane: Cl). The view
  takes `max(..., key=nov0)` and the window says "Could not read mecl_salted_distance.json: '>' not supported between
  instances of 'NoneType' and 'float'" and shows no table (checked offscreen with `Main.open_path`).
- **Novelty colours** (`27-salted_check.png`, `docs/user-guide/salted-check-result.png`): a red-white-blue bar
  symmetric around 0 for a quantity of 0 … 1, so half the bar is unused and small values look alarming (alanine: max
  0.077 dark blue); for alanine the bar ended at 0.064 while the table's maximum is 0.077; the bar title is clipped to
  "SALTED novel".
- **Run time after a DUSK stage**: step 4 says "Took under a second" for maps@dusk although the SCF took 3.5 s
  (`s1-maps-dusk.png`): only the task's job is counted.
- **Show on the DUSK wavefunction row** opens the `.owf.fchk` as text ("no table for this file", `s1-maps-dusk-show.png`).
- **DUSK panel, once**: after the SALTED runs the epoxide was drawn small at the lower right of the 3D view
  (`dusk-1-quick-offcentre.png`, a run of the new entries only); not reproduced in the full pass.
- **Project tree "Inputs"** keeps the previous task's files (alanine.xyz, Model) while the DUSK panel shows another
  molecule (`dusk-1-quick-offcentre.png`, `dusk-2-dft-maps.png`).
- **ESP colour bar**: the top tick label touches the title "ESP (Eh/e)" (`docs/user-guide/source-dusk-result.png`).
- `docs/screenshots/24-source-dusk.png` (380 px panel): the preset box reads "Default settin".
- The help text of **Molecule** says "calculated (DUSK) or predicted (SALTED)" also in tasks that offer DUSK only
  (NBO, charges, …): `workflow._expand` uses one text for every task.
