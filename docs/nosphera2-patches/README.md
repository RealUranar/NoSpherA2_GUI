# NoSpherA2 patches from the overnight GUI session (2026-12-19)

Four series against NoSpherA2 GitHub master `1fa19ac`, one of them with a companion patch for the `occ` submodule.
They were written by agents; nothing is pushed anywhere. **The FULL NoSpherA2 test suite was not rerun for any of
them.** Test counts below are what each agent reported in its validation note (a selection of `ctest` on a CPU-only
`release-windows-tests` build), not something I reran. I did only one thing myself: apply every series on a clean
checkout of `1fa19ac` (see "Conflict matrix").

## The series

| Series | Branch (where) | Commits | What it does | Files (short) | Tested (reported by the agent) | Risk |
|---|---|---|---|---|---|---|
| wiki | `wiki-master-gaps` tip `9af8781` (`.nosphera2-wiki`) | 2 | 38 missing flags get a command-reference row, one-shot and flag-order rules completed, wrong examples fixed | `docs/wiki/{Command-Reference,Troubleshooting,Use-Cases}.md` | none (docs only) | low: docs only, but overlaps parser-fixes |
| results-json | `results-json` tip `55d143d` (`.nosphera2-json`) | 3 | `-topology` writes `<stem>.topology.json`, `-eli_analysis`/`-qtaim`/`-fba` write `<stem>.basins.json` | `topology.cpp/.h`, `eli_analysis.cpp`, `delocalization.cpp`, `b2c.h`, 7 `.good` goldens, `.gitignore`, new `tests/src/ResultsJsonTests.cpp`, wiki, status files | 159 passed, 0 failed, 6 skipped of 165 (`ELI\|QTAIM\|...\|ResultsJson\|...` selection); 2 new tests | low-medium: new file written on every run of three flags, goldens change |
| parser-fixes | `parser-fixes` tip `3b8ae18` (`.nosphera2-json`) | 11 (6 code, 4 wiki, 1 notes) | six option/parse crashes or silent drops become errors or are fixed | `options_parse.cpp`, `properties_calculation.cpp`, `ccsd_density.cpp/.h`, `integrator.cpp`, `wfn_io.cpp`, 3 test files, wiki, status files | 599 passed, 0 failed, 13 skipped of 612 (CLI/NBO/Fukui/properties/fitting/OCC/TOML selection); 4 new `CliRefusal` tests, 1 new `CcsdDensity` test | medium: `-fukui` now aborts the run, `-occ` behaviour changes |
| occ-fixes | `occ-solvent` tip `95ae23b` on top of `parser-fixes` (`.nosphera2-json`); occ branch `nosphera2-solvent-driver` tip `dc016af` (`.nosphera2-json/occ`) | 1 + 1 (occ) | `-occ` really runs SMD solvent instead of refusing it; occ reads `output = "fchk"` as a string | occ: `single_point.cpp`, `occ_input.cpp`; parent: `ccsd_density.cpp/.h`, `CcsdDensityTests.cpp`, submodule pointer, status files, wiki | 178 passed, 0 failed, 10 skipped of 188 (`-R "occ\|Occ\|OCC\|Ccsd\|Alanine\|TomlIntegration"`) | medium: needs the occ commit on the occ fork first; touches a numerical driver |

Branch tips: the GUI's `docs/progress.md` names `92aa801` (parser-fixes) and `dde3978` (occ); those are commits of the
GUI repo that added the patch files, not the NoSpherA2 branch tips above. The tips above are from `git log` and match
the `From <hash>` lines in the patch files.

## Per series

### wiki (`0001`, `0002` in this folder)
- `4bf616f` Wiki: every flag the option parser accepts has a row in the command reference
- `9af8781` Wiki: complete the one-shot list and the flag-order rules

Behaviour change: none in code. Corrects rows that contradicted the parser: `-hirsh` needs an atom index,
`-nrt_arrows` takes a depth, `-nbo_47` reads a FILE47, `-nrt` is native only, `-SALTED_COEFS` takes the model.
Judgement call: parser-fixes `0007`..`0010` change some of the same rows (`-hirsh`, `-nrt_arrows`, `-nbo_47`,
`-partition`), so the two series overlap in content, not only in lines. Take wiki first and then adapt parser-fixes,
or the other way round (see matrix), and re-read `Command-Reference.md` after.

### results-json (`results-json/`)
- `c5da7ee` -topology writes `<stem>.topology.json` beside the wavefunction
- `6cebf5e` Basin analysis writes `<stem>.basins.json`
- `55d143d` ResultsJson tests on epoxide, wiki rows and test status for the JSON files

Behaviour: every `-topology`, `-eli_analysis`, `-qtaim`, `-fba` run now also writes a JSON file next to the input
wavefunction and logs one line `wrote <file>`; that line is the only change to the seven basin goldens (`nh3li_eli`,
`nh3li_eli_ri`, `nh3li_qtaim`, `hgh2_ecp_eli`, `uh6_eli`, `eli_contributions`, `eli_contributions_orca7`), appended at
their end. `report_delocalization` now returns its result (signature change in `b2c.h`). `.gitignore` gets
`tests/**/*.basins.json` and `tests/**/*.topology.json`.
Judgement calls and things I noticed in the diff:
- `nlohmann::ordered_json` is used for both writers (the commit notes say "as `-SALTED_distance` does"). I found no
  hand-written NBO JSON emitter in the patches or in `1fa19ac` (`nbo.cpp` only parses JSON with nlohmann).
- The golden line carries the path as typed, e.g. `wrote ../RGBI_groups/nh3li.basins.json`, so the goldens depend on
  how the test passes the file.
- `nh3li_eli`, `nh3li_eli_ri` and `nh3li_qtaim` all write the same `tests/RGBI_groups/nh3li.basins.json`; under
  `ctest -j` they write it at the same time. Harmless for the goldens, not for anyone who reads the file.
- A write failure (read-only input folder) now stops the run with `Could not write ...` (`err_checkf`) where
  `-topology` used to succeed.
- Atom labels differ between the two formats: `topology.json` says `O1 C2 H3 ...` (1-based), `basins.json` says
  `O0 C1 H2 ...` (0-based suffix). Check against `samples/` before a GUI keys on labels; the `index` is consistent.
- Bond points in `topology.json` get `nearest_atoms` (two nearest nuclei) because `-topology` traces no bond path;
  `basins.json` has real `bond_path` (atoms, length) from the basin analysis.
Test tolerance: nuclear attractors lie 1.5e-5 bohr off C and O and up to 0.066 bohr off H in this Gaussian basis, so
`ResultsJson` bounds the distance (5e-5 / 0.1 bohr) instead of asking 1e-6.

### parser-fixes (`parser-fixes/`)
- `fc7e6b3` -calc_dens_1D and -eli_basin_cube stop reading values at the next option
- `591411c` -nbo_47 and -nbo_keep47 are refused after -convert_to_47 and -nbo_external
- `2464c66` -fukui stops with an error when the wavefunction has no virtual orbitals
- `9e2dc36` -occ refuses solvent_name instead of crashing in occ
- `ce489ab` -occ honours output = "fchk" written as a string
- `dd6f100` -ri_fit stops on an fchk with cartesian shells instead of crashing
- `e7378e4` Wiki: -hirsh takes an atom and -nrt_arrows a depth
- `585c74a` Wiki: -repulsion_overlap replaces the Gordon-Kim repulsion -repulsion_exchange sets
- `e800efc` Wiki: the ESP of -hirshfeld_surface comes from its first file
- `23c3d5e` Wiki: -partition row
- `3b8ae18` Validation notes for the parser fixes

Behaviour changes a user sees:
- `-calc_dens_1D 0 1 -out job.log` no longer reads `job.log` as the padding; `-eli_basin_cube` refuses an option as atom.
- `-nbo_47`/`-nbo_keep47` after `-convert_to_47` or `-nbo_external` stop with an error instead of being dropped.
- **`-fukui` on a wavefunction without virtual orbitals now stops the whole run** (it used to exit 0, write nothing,
  warn only in `NoSpherA2_cube.log`). Judgement call: a multi-flag job with a `.wfn` (which keeps only occupied
  orbitals) now aborts instead of skipping Fukui. `-nbo` sub-option errors name `-nbo` (progress.md).
- `-occ` with `[scf] solvent_name` is refused with a message (this is replaced by occ-fixes if that is applied).
- `-occ` with `output = "fchk"` as a string now writes the fchk. **`tests/alanine_integrated_occ/alanine.owf.json`
  is tracked but no longer produced** (the run writes `alanine.owf.fchk`); the patch does not delete the file.
  `AlanineIntegratedOcc` now checks the fchk instead.
- `-ri_fit` on an fchk with cartesian d/f shells (what NoSpherA2's own `-fchk` writes) stops with a message instead of
  access violation 0xC0000005. The check is `dm.extent(0) == nao`; any other input whose density matrix does not match
  the spherical basis is refused too (e.g. a cartesian molden), which was wrong before as well.
- Wiki rows corrected, verdicts from the agent: `-repulsion_overlap` dropping `-repulsion_exchange` and `-partition`
  printing to the console, not the `-out` log, are intended and now documented.

### occ-fixes (`occ-fixes/occ/`, `occ-fixes/parent/`)
- occ `dc016af` single_point runs the gas-phase SCF before a solvated one; output as a string
  (parent `01e86c2` -> `dc016af`)
- NoSpherA2 `95ae23b` -occ runs occ's SMD solvent; occ reads output = "fchk" itself

Behaviour: `-occ` with `[scf] solvent_name` runs SMD (water in water, HF/def2-SVP, dG(solv) = -35.2 kJ/mol; PBE
-29.1, experiment -26.4, per the commit's status note). An unknown solvent name stops in
`wavefunction_from_occ_input` before occ runs, because occ throws and nothing catches it. The refusal and the
`output` workaround from parser-fixes `0004`/`0005` are removed. Tests `SolvatedScfLiesBelowTheGasPhase` and
`UnknownSolventNameStopsBeforeOccRuns` replace `SolventNameIsRefusedBeforeOccRuns` (accepts -4 to -10 kcal/mol).
Judgement calls:
- **The parent patch moves the `occ` submodule pointer to `dc016af`, which exists only in the local repo.** Apply the
  occ patch to the occ fork (`.gitmodules` says `https://github.com/MilitaoLucas/occ.git`) and push it there first,
  otherwise a fresh `git submodule update` cannot fetch the pointer. If the fork's hash differs, the pointer line in
  the parent patch has to be redone.
- It must go on top of parser-fixes (it edits lines parser-fixes adds).

## What is deliberately NOT fixed (root causes left)
- `-fchk` writes cartesian d/f shells and the fchk reader leaves the density matrix empty for them; `-ri_fit` only
  stops. Real fix: a spherical `-fchk` writer for spherical input, or cartesian shells in `Int_Params`.
- `-topology` traces no bond paths (the JSON carries nearest atoms instead).
- GFN2-xTB with a solvent throws inside occ (`occ/src/driver/single_point.cpp`: "GFN2-xTB solvation is not yet wired
  into the ..."); the occ patch does not touch it. The `-occ` path does not catch occ's exceptions.

## Conflict matrix (tested)
Method: `git worktree add --detach <scratch> 1fa19ac` in `.nosphera2-json`, `git am` of the files, reset between
runs, worktree removed afterwards. W = wiki, R = results-json, P = parser-fixes, O = occ-fixes/parent (without the occ
submodule checkout, only the pointer line is applied).
**Use `git am --keep-cr`.** Plain `git am` strips the CRLF from `results-json/0002` (the `.good` goldens are CRLF in
the repo) and the series then fails alone on `uh6_eli.good`, `nh3li_eli.good`, `nh3li_eli_ri.good`.

| Applied to `1fa19ac` | Plain `--keep-cr` | With `--3way` |
|---|---|---|
| W, R, P alone | clean | clean |
| P then O | clean | clean |
| O alone, O before P | fails (`ccsd_density.cpp`, `CcsdDensityTests.cpp`, status, `AGENTS.md`, `CLAUDE.md`) | conflicts in the same 5 files |
| W+P, P+W, W+R, R+W | fails in `docs/wiki/Command-Reference.md` | 1 conflict hunk in `Command-Reference.md` (W+P: stops at P `0002`; P+W, R+W: at W `0001`; W+R: at R `0003`) |
| R then P | fails (`UNIT_TESTS_STATUS.md`) | conflict in `UNIT_TESTS_STATUS.md` at P `0001` |
| P then R | fails (`AGENTS.md`, `CLAUDE.md`, `UNIT_TESTS_STATUS.md`) | R `0001`, `0002` apply; `0003` conflicts in those 3 files (1 hunk each, adjacent additions) |
| any three or four, in the 8 orders tried (W R P, W P R, R W P, R P W, P W R, P R W, W R P O, P O R W, ...) | fail at the first of the above | same first conflict |

So only the pairs P+O apply with no manual work; every other combination needs hand resolution, in 1 to 3 files:
`docs/wiki/Command-Reference.md` (W vs R vs P), and `AGENTS.md`, `CLAUDE.md`, `UNIT_TESTS_STATUS.md` (R vs P, new
paragraph at the same anchor). The status-file conflicts are two added paragraphs at the same place (keep both); the
wiki conflicts need reading because W and P edit the same rows.

## How to apply
From a NoSpherA2 checkout at `1fa19ac` or current master, with the patch files from this folder:
```
git switch -c gui-patches
git am --keep-cr <wiki>/0001-*.patch <wiki>/0002-*.patch           # wiki
git am --keep-cr results-json/*.patch                              # results-json
git am --keep-cr parser-fixes/*.patch                              # parser-fixes
git am --keep-cr occ-fixes/parent/*.patch                          # after parser-fixes and after the occ push
```
Recommended order: parser-fixes, then occ-fixes (push the occ commit first: `git -C occ am --keep-cr
../occ-fixes/occ/0001-*.patch` on a branch of the fork, `git push` it), then results-json, then wiki. Each later step
will stop with a conflict as in the matrix; `git am --3way` leaves markers, fix them, `git add <files>`,
`git am --continue`. Wiki last because its rows are the ones to reconcile by reading. Alternative without hand merging:
apply one series only, or cherry-pick from the branches (`git cherry-pick 3b8ae18~10..3b8ae18` etc., same
conflicts). `git am --abort` undoes a stopped run.

Tests the agents ran (same preset for all, `-j 8`):
```
ctest --preset release-windows-tests -j 8 -R "ELI|QTAIM|Qtaim|Topology|Delocalization|Nbo|ResultsJson|StreamingBasin|BetaSphere|Bondwise"
ctest --preset release-windows-tests -j 8 -R "occ|Occ|OCC|Ccsd|Alanine|TomlIntegration"
```
The first is results-json's; the second is occ-fixes'. For parser-fixes the note only names the selection (CLI,
NBO, Fukui, properties, fitting, OCC, TOML) with 599 of 612, not the regex; use `-R "CliRefusal|Nbo|Fukui|Ccsd|Alanine|TomlIntegration|Fit"`
as a starting point (my guess, not the agents' filter). Names of the new tests: `CliRefusal.FukuiWithoutVirtualOrbitalsExitsNonZero`,
`CliRefusal.RiFitOfACartesianFchkExitsNonZero` (+2 more `CliRefusal` for `-calc_dens_1D`/`-eli_basin_cube` and `-nbo_47`),
`ResultsJson.TopologyJsonHasTheNucleiAndClosesPoincareHopf`, `ResultsJson.BasinsJsonCarriesTheNumbersOfTheLogTables`.
Run the full `ctest` before merging anything; nobody has.

## JSON formats (samples in `samples/`)
`<stem>.topology.json` (`samples/epoxide.topology.json`), numbers in bohr, written beside the wavefunction:
```
format "nosphera2.topology", version 1, source, units
atoms[]: index, element, label (1-based suffix), xyz
critical_points[]: index, signature ("(3,-3)" etc., null if none), kind, seed, xyz, rho, laplacian, gradient_norm,
  hessian_eigenvalues[3], nearest_atom, nearest_atom_distance;
  bond points add ellipticity and nearest_atoms[2]; attractors add non_nuclear
poincare_hopf: n_attractor n_nna n_bond n_ring n_cage n_degenerate, sum, expected, satisfied, graph_consistent, complete, diagnosis
```
`<stem>.basins.json` (`samples/epoxide.basins.json` for `-eli_analysis`, `samples/epoxide.qtaim.basins.json` for `-qtaim`):
```
format "nosphera2.basins", version 1, source, units
settings: resolution_angstrom radius_angstrom accuracy basin_grid qtaim_basins eli_basins density qtaim_only eli_only ecp_core_fill
atoms[]: index, element, label (0-based suffix), xyz;   poincare_hopf: as above without graph_consistent, diagnosis
critical_points[]: index signature kind converged xyz rho laplacian gradient_norm hessian_eigenvalues nearest_atom
  nearest_atom_distance V G K L; bond points: ellipticity, bond_path {atoms[2], length, geometric_length, end_gaps[2]}
qtaim: total, outside, basins[] {index label atom non_nuclear electrons charge volume attractor rho localisation_index},
  delocalisation {threshold, exact, pairs[] {basins[2], di}}
eli (absent with -qtaim): total, outside, basins[] {index label type atoms electrons volume attractor eli_d},
  contributions {threshold, columns[] {title, skipped, basins[][] {from, electrons}}}
eli_spin: null when the wavefunction is restricted
```
Fields are at full precision (shortest round-trip doubles).

## Build notes that cost time
- `RUNNER_TEMP`: featomic's `get_tempdir` needs `mktemp` or `pwsh` (PowerShell 7); with only Windows PowerShell 5.1 the
  configure stops ("Could not find mktemp or powsershell"). `CMakeLists.txt` of these branches already sets
  `RUNNER_TEMP` to `<build>/_deps/featomic-tmp` when neither exists; set it by hand on an older checkout.
- `CMAKE_POLICY_VERSION_MINIMUM=3.5` was set in the agents' cache (`build/release-windows/CMakeCache.txt`) for the
  dependency sub-builds that declare an old minimum.
- Build with the preset: `cmake --preset release-windows`, `cmake --build --preset release-windows`; tests need
  `-DNOSPHERA2_BUILD_TESTS=ON` or the `release-windows-tests` preset (the agents used the latter, clang-cl, CPU only).
- `NOSPHERA2_GPU_AUTO` (default ON) picks CUDA/HIP from the card present; it was OFF in the agents' build, so the
  numbers above say nothing about GPU builds.
- `tests/src/*.cpp` is a `GLOB_RECURSE`, so `ResultsJsonTests.cpp` needs no CMake edit, but re-run the configure.
- Test runs leave `tests/**/*.basins.json` untracked unless results-json's `.gitignore` lines are applied.

## Found but not patched (progress.md, "NoSpherA2 findings for Lukas")
- `-eli_analysis`/`-qtaim` call `stod` on any two following non-option tokens; `-hirsh` reads its value unchecked
  (the wiki was fixed, the parser only for `-calc_dens_1D` and `-eli_basin_cube`).
- `-repulsion_overlap` above 0 silently drops `-repulsion_exchange` (agent: intended; wiki only).
- `-hirshfeld_surface asu.xyz pack.xyz -wfn mol.gbw -esp` gives no ESP (ESP only from the first file; wiki fixed).
  The interaction-energies job file needs `cif`; `cutoff`/`lattice`/`output` are undocumented (not covered by the
  wiki patches I read).
- OCC input: correlated methods write no wavefunction file; XDM and CHELPG keys are never evaluated on the `-occ`
  path; density fitting cannot be switched off.
- `-partition` prints its table to stdout, not the `-out` log (documented, not changed). `-write_ri_coefs` ends the run.
- Ni(CO)4 `-fba` fails after 19 s (Boys localisation not converged).
- `-nbo` sub-option errors name `-nbo` (parser-fixes note).

## Update, 19 Dec, after this README was written

`results-json` now has six commits (three more: ef6ff81, 5147dcc, 016a214) and the patch folder holds 0001-0006.

- Both JSON files carry `"label_base"` (topology 1, basins 0) next to `"units"`, so the label difference noted above is explicit. `version` stays 1: only a key was added.
- A failed JSON write now only warns in the log (`could not write <file>: <reason>`); the run keeps its exit status. Test: `ResultsJson.AnUnwritableJsonWarnsAndTheRunFinishes`.
- The parallel-test concern above does not hold: the three tests that write `nh3li.basins.json` already share one resource lock (checked with `ctest --show-only=json-v1`).
- Reported by the agent: the basin/topology selection at `-j 8`, three runs in a row, 63 passed, 0 failed, 3 skipped (no GPU) of 66 each time. The full NoSpherA2 suite was not rerun.
- Apply with `git am --keep-cr` (three CRLF golden files are patched).
