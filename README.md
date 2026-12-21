# nosgui

A desktop application for [NoSpherA2](https://github.com/AK-Kleemiss/NoSpherA2) (PySide6 + PyVista) that guides you through a task instead of asking for command-line flags: pick a task, give files, set a few options, run, look at the results in 3D and in tables. Jobs run through NoSpherA2's shared library, each in its own worker process, so a crash or Cancel never takes the window down. Every task is one JSON definition; "All options" still offers every flag for experts.

![The start page](docs/screenshots/01-start.png)
![A finished task: density surface, project tree, log](docs/screenshots/02-maps-result.png)
![A crystal packed, with hydrogen bonds](docs/screenshots/20-crystal.png)
![Results: MBIS charges on the atoms, dipole arrows and the table](docs/screenshots/21-results.png)
![The DUSK panel after a quick look: convergence, energies, orbital levels, What next?](docs/screenshots/22-dusk.png)

The user-facing description is [docs/user-guide.md](docs/user-guide.md) (also inside the program: Help > User guide). This file is for people who install, build or change the program; the code is mapped in [docs/architecture.md](docs/architecture.md).

## Run it

**From a zip.** Unzip into a folder you can write to and start the launcher: `NoSpherA2-GUI.cmd` (Windows), `nosphera2-gui` (Linux; the zip's `README.txt` lists the system packages), `NoSpherA2-GUI.command` (macOS). No Python, uv or install. Then follow the [user guide](docs/user-guide.md). Zips are built as described under "Building the zips".

**From a checkout.** `uv run nosgui` (Python >= 3.12). Running tasks also needs the NoSpherA2 library (with DUSK's basis files in `basis/` beside it); neither is in git (`.nos-bin/` and `.nosphera2*/` are ignored):

- `.nos-bin/<win|linux|macos>/`: the NoSpherA2 library you supply (your own build, or CI binaries of NoSpherA2 master with the `gh run download` lines under "Building the zips" step 1; you only need your platform). NoSpherA2 is not a submodule and is never compiled here.
- `.nosphera2/`: a NoSpherA2 clone, needed only for development, not for building zips: the tests' fixtures, regenerating `flags.json` and `dusk_data.json`: `git clone --depth 1 --branch dusk-bite --recurse-submodules --shallow-submodules https://github.com/AK-Kleemiss/NoSpherA2.git .nosphera2` (to pin the commit of a CI run: `git -C .nosphera2 fetch --depth 1 origin <sha> && git -C .nosphera2 checkout <sha>`).

Without the library the window still opens and shows files; Run is disabled with a banner.

**This branch needs a NoSpherA2 library built from NoSpherA2's `dusk-bite` branch**: DUSK (`-occ <file.toml>`) and `-d4` come from there. There are no CI binaries for `dusk-bite`: build it with that branch's `build.ps1` (Windows; `powershell -ExecutionPolicy Bypass -File build.ps1`, needs git and the Visual Studio C++ build tools) and point `NOSGUI_LIB` at `build/release-windows/bin/NoSpherA2.dll`; DUSK's basis files are the `basis/` folder beside it (see "DUSK's basis files" below). The tests' SALTED examples use the model in that checkout's `tests/SALTED/Model` (`NOS_REPO`).

Lookup, exactly (`src/nosgui/project.py`):

- **Library** (`find_library`): the first existing file of `NOSGUI_LIB`, then the path saved by File > Locate NoSpherA2 library (setting `dll`), then `.nos-bin/win/NoSpherA2.dll` (Windows) or `.nos-bin/linux/libNoSpherA2.so` (everything else, so on macOS set `NOSGUI_LIB`).
- **DUSK's basis files** (`job_env`): jobs get `DUSK_BASIS_DIR=<library folder>/basis` when that folder exists and the environment does not set `DUSK_BASIS_DIR` already. DUSK needs its `.gbs` files for the ECPs of `-occ` (elements beyond Kr) and for `-eqc_basis`; on its own it looks beside the executable (python.exe here) and then in a source-tree path compiled into the library, which exists only on the build machine. From a checkout, put `basis/` (the build's `bin/basis`) next to the library or set `DUSK_BASIS_DIR`.
- **Settings** (`settings_for`): normally Qt's per-user store (`AKL` / `nosgui`) and the app data folder. `NOSGUI_SETTINGS` redirects them for tests and screenshots: a path ending in `.ini` (data in `data/` next to it) or a bare name (store `AKL/<name>`, data under `AKL/<name>` in the generic data location).

## What a user can do

Four groups, 27 tasks (generated from `src/nosgui/workflows/*.json`, in start-page order), each with the same four steps Inputs, Settings, Run, Results:

| Id | Task | Group |
|---|---|---|
| `tsc_hkl` | Form factors for a refinement | Refinement |
| `tsc_dmin` | Form factors without a reflection file | Refinement |
| `tsc_disorder` | Form factors for disorder and several molecules | Refinement |
| `tsc_rifit` | Form factors from a fitted density (RI) | Refinement |
| `tsc_salted` | Form factors from a machine-learned density (SALTED) | Refinement |
| `xcw` | Fit a wavefunction to your X-ray data (XCW) | Refinement |
| `maps` | Maps of the density and related fields | Maps and surfaces |
| `esp_surface` | Electrostatic potential on the molecular surface | Maps and surfaces |
| `hirshfeld_surface` | Hirshfeld surface and fingerprint plot | Maps and surfaces |
| `nci` | Non-covalent interactions (NCI) | Maps and surfaces |
| `fukui` | Fukui functions: where a molecule reacts | Maps and surfaces |
| `density_difference` | Difference between two densities | Maps and surfaces |
| `deformation` | Hirshfeld atom densities and their deformation | Maps and surfaces |
| `basins` | Critical points and basins (QTAIM, ELI-D) | Analysis |
| `fba` | Full bonding analysis | Analysis |
| `nbo` | Natural bond orbitals and resonance (NBO, NRT) | Analysis |
| `charges` | Atomic charges and populations | Analysis |
| `rgbi` | Bond indices (Roby-Gould) | Analysis |
| `ibo` | Intrinsic bond orbitals (IBO) | Analysis |
| `eqc` | Bond energy: covalent and electrostatic parts (EQC) | Analysis |
| `interaction_energy` | Interaction energies between molecules | Analysis |
| `properties` | More analyses: atomic dipoles, Laplacian along bonds | Analysis |
| `polarizability` | Atomic polarisabilities from finite-field calculations | Analysis |
| `convert_wfn` | Convert a wavefunction | Tools |
| `tsc_tools` | Form-factor table tools | Tools |
| `cube_tools` | Cube file tools | Tools |
| `salted_check` | Check a SALTED model against my molecule | Tools |

Around the tasks:

- **Presets** per task (built in under `src/nosgui/presets/`, or saved by the user; import/export to share in a group); last-used settings are remembered. **Try with example data** on tasks that have bundled examples (`src/nosgui/examples/`).
- **DUSK panel**: set up and run a calculation with DUSK, NoSpherA2's own quantum chemistry (`-occ <file.toml>`: HF/DFT, correlated, CI and excited-state methods, basis sets, maps afterwards) without writing the TOML input. Its lists of functionals, basis sets, ECPs and TOML keys are `src/nosgui/dusk_data.json`, generated by `uv run python tools/gen_dusk.py` from the clone in `NOS_REPO`; `tests/test_dusk.py::test_committed_data_is_current` fails until it is regenerated after NoSpherA2 changes them.
- **Density sources**: in most tasks step 1 starts with "Density from": *A wavefunction file*, *Calculate it now (DUSK)* (a molecule `.xyz` with method, basis set, charge and multiplicity; the window runs DUSK first and the task on its `<molecule>_<method>_<basis>.owf.fchk` as one run, and reuses that file while nothing changed) or *Predict it with a SALTED model* (molecule and model; choices that need orbitals are hidden). Which task offers which is `"sources"` and `"needs": "orbitals"` in `src/nosgui/workflows/*.json` ([docs/workflows-schema.md](docs/workflows-schema.md), "Density sources"); the user-facing description is the help page "Where the density comes from" (`src/nosgui/help/sources.md`) and section 13 of the user guide. `salted_check` (`-SALTED_distance`) says per atom how far the molecule lies outside a model's training.
  ![Density from: Calculate it now (DUSK)](docs/screenshots/24-source-dusk.png)
- **3D viewer**: molecule or crystal with isosurfaces, slices, surfaces, critical points, selection and measurements, clipping, field probe, image/scene export. Crystal tools for a CIF: packing, ellipsoids, contacts, disorder parts.
- **Result views** in the Results tab: tsc summary, NBO/NPA, charges, bond indices, EQC, interaction energies, polarisabilities, dipoles, bond profiles, fingerprint plot, critical points and basins, fractal plot, SALTED novelty per atom. XCW has its own settings editor.
- **Help**: F1 help for what you are doing, glossary popovers, failure messages mapped to troubleshooting, three tours (first task, viewer, DUSK). **All options** is the search-able expert form of every flag.

## For maintainers

**A task is one file**: `src/nosgui/workflows/<id>.json`, validated by `workflow.load_workflows()` (unknown fields are an error). The schema and the authoring rules are in [docs/workflows-schema.md](docs/workflows-schema.md).

**Add a task:**

1. Find a working command in `.nosphera2/tests/tests.toml` or the wiki (`Use-Cases.md`); check flags in `Src/core/options_parse.cpp`.
2. Copy the closest existing definition to `src/nosgui/workflows/<id>.json` and edit: texts for a new PhD student, inputs, options, outputs, `display`, `next`.
3. Put a small example in `src/nosgui/examples/<folder>/` and name it under `example`.
4. Optionally add `src/nosgui/help/tasks/<id>.md` and built-in presets in `src/nosgui/presets/<id>/`.
5. `uv run pytest -q tests/test_workflow.py`: it checks the schema, that the example reproduces its `tests.toml` case (or says how it was verified), and runs it through the library.

**flags.json** (every flag, used by "All options" and the argument ordering) is generated: `uv run python tools/gen_flags.py` reads the wiki's `Command-Reference.md`, `Troubleshooting.md` and the parser of the clone in `NOS_REPO` (default `.nosphera2`). After NoSpherA2 gains a flag, `tests/test_flags.py` fails (`test_every_parser_flag_is_in_the_schema`, `test_committed_schema_is_current`) until you regenerate and commit.

**Known-good commands**: `python tools/known_commands.py [name ...]` runs every non-full case of `.nosphera2/tests/tests.toml` through the worker and rewrites `tests/data/known_commands.json`; it is a reference of commands known to work (the workflow tests compare examples with `tests.toml` itself). Rebuild it after NoSpherA2 changes a test case.

**User guide screenshots**: `uv run python tools/make_guide.py` drives the real window (needs a desktop with OpenGL; `--text` only refreshes the shortcut table and the copy inside the package). Edit `docs/user-guide.md`; the program shows the packaged copy.

**End-to-end driver**: `uv run python tools/e2e_drive.py [--only id,...] [--out docs/e2e]` clicks through every task on the real desktop (examples, Run, checks of what the window shows against the files) and writes `docs/e2e/`. It opens a window; takes about six minutes in full.

**Tests**: `uv run pytest` (offscreen Qt; a few hundred tests, about five minutes on Windows, no GUI window). `NOS_REPO` (the NoSpherA2 clone, default `.nosphera2`) and `NOS_DLL` (the library, default `.nos-bin/win/NoSpherA2.dll` or `.nos-bin/linux/libNoSpherA2.so`) point elsewhere; tests that need the library skip without it. Tests never compare wall time.

**Reports in `docs/`:**

- [design.md](docs/design.md): the contracts written before the code (see architecture.md for where the code differs).
- [progress.md](docs/progress.md): log of the overnight build, current state and open items, NoSpherA2 findings.
- [review-1.md](docs/review-1.md): code review of the non-GUI modules and workflow definitions.
- [review-2.md](docs/review-2.md): code review of the window, 3D view, OCC, tours and help.
- [e2e-report.md](docs/e2e-report.md): every task driven through the real window, with findings.
- [linux-test-report.md](docs/linux-test-report.md): the suite and a wheel smoke test on Linux (WSL).
- `docs/nosphera2-patches/`: wiki patches and the JSON-output patches for NoSpherA2 (see below), with samples.

## Building the zips

Each zip is self-contained, so recipients need neither uv nor Python: a relocatable CPython 3.12 (python-build-standalone) with the locked dependencies and this project's wheel, NoSpherA2's library and OpenMP runtime, DUSK's basis files, NoSpherA2's licence and third-party notices, a launcher (`NoSpherA2-GUI.cmd`, `nosphera2-gui`, `NoSpherA2-GUI.command`) and a `README.txt` with the GUI's commit and the library version you name. All zips can be built on this Windows machine; only uv is needed. No NoSpherA2 clone or build is involved.

1. Fill one folder per target, `.nos-bin/<win|linux|macos>/`, with everything of NoSpherA2 that ships:

   - the library and its OpenMP runtime: `NoSpherA2.dll` + `libiomp5md.dll`, `libNoSpherA2.so` + `libiomp5.so`, `libNoSpherA2.dylib` + `libomp.dylib`;
   - `basis/`: DUSK's `.gbs` basis files (`bin/basis` of a NoSpherA2 build, or `dusk/data/basis` in the source), the same for every target; the GUI hands the folder to jobs as `DUSK_BASIS_DIR`;
   - `LICENSE`: NoSpherA2's licence, and `THIRD_PARTY_LICENSES.md`, the notices of its third-party code (when the folder has none, the one of the NoSpherA2 checkout in `.nosphera2/` is used).

   The library can be your own build, or master's CI binaries (run id from `gh run list --repo AK-Kleemiss/NoSpherA2 --branch master --workflow c-cpp_all.yml --status success`):

   ```
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-windows-x64 -D .nos-bin/win
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-linux-x86_64 -D .nos-bin/linux
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-macos-universal -D .nos-bin/macos
   ```

2. One command per target (`--lib-dir` defaults to `.nos-bin/<win|linux|macos>`; `--nos-version "<text>"` is what the zip's `README.txt` says about the library, for example its commit hash):

   ```
   uv run python tools/make_bundle.py --target windows
   uv run python tools/make_bundle.py --target linux
   uv run python tools/make_bundle.py --target macos
   ```

   The zips land in `dist/`; `macos` writes two (`arm64`, `x86_64`), each with the universal dylib. The Python tarball is streamed into the zip and the wheels are installed with `uv pip install --target --python-platform` (Linux: `x86_64-manylinux_2_28`, which is why PySide6 is pinned to 6.9), so symlinks, executable bits and names differing only in case survive a Windows build host. The build stops if a file in `src/nosgui` is missing from the wheel.

3. Test from a fresh unzip with no uv or Python reachable:

   ```
   powershell -File tools\test_bundle\win.ps1
   sh tools/test_bundle/linux.sh ubuntu:24.04 "<install command>"
   python -I tools/test_bundle/macos_check.py dist/nosgui-macos-arm64.zip
   ```

   Options for scripts and CI: `--target` also takes one variant (`windows-x86_64`, `linux-x86_64`, `macos-arm64`, `macos-x86_64`) and writes only that zip; `--basis-dir` takes DUSK's `.gbs` files from elsewhere (for example `dusk/data/basis` of a NoSpherA2 clone) instead of `<lib-dir>/basis`; `--suffix=-v1.2` is appended to the zip's file name.

   `win.ps1` unzips into a path with a space, imports the GUI, runs a cube job through `nosgui.worker`, runs `smoke.py` (offscreen: builds `Main`, loads the workflows, example folders and help pages, runs the "maps" example through the app's queue and checks the cube; `linux.sh` does the same) and starts the launcher until a window titled `NoSpherA2` has lived 5 s. `linux.sh` does the same in a clean Docker container (Linux engine) under Xvfb with only the packages from the zip's `README.txt` (plus `unzip` and Xvfb), and lists unresolved libraries; the install command is `apt-get update && apt-get install -y unzip xvfb xauth <packages>` or `dnf install -y epel-release && dnf install -y unzip xorg-x11-server-Xvfb xorg-x11-xauth <packages>`. `macos_check.py` only inspects the zip (dylibs, modes, Mach-O architecture, no Windows/Linux binaries): the macOS zips are untested, there is no Mac here.

### Zips from GitHub Actions

`.github/workflows/zips.yml` builds all four zips on GitHub's runners: for each platform it builds NoSpherA2's library from source (its own presets and micromamba bootstrap, release, tests off, SSE4.2 as NoSpherA2's CI ships; Linux with the bootstrap's clang and glibc 2.28 sysroot), runs `make_bundle.py --target <variant>` with that library and `dusk/data/basis`, unzips the result and runs one real job with the zip's own Python (`tools/test_bundle/job.py`), and uploads `nosgui-<variant>` as an artifact. Each macOS zip carries its own architecture's library, not a universal one.

- **Start it by hand**: Actions, "Zips", "Run workflow"; the inputs choose the NoSpherA2 repository and ref (default `AK-Kleemiss/NoSpherA2`, `dusk-bite`). From a shell: `gh workflow run zips.yml -R RealUranar/NoSpherA2_GUI -f nosphera2_ref=dusk-bite`, then `gh run download <run id> -R RealUranar/NoSpherA2_GUI`.
- **Automatically**: on every push to `main` that touches `src/`, `tools/`, `uv.lock`, `pyproject.toml` or the workflow (with `dusk-bite`), and on a tag `v*`, which also attaches the zips (named `nosgui-<variant>-<tag>.zip`) to a **draft** release; publishing it is left to you.
- **Caches**: micromamba package downloads (keyed on NoSpherA2's environment files), Cargo downloads, sccache for all C++/Rust compilation (one entry per platform, restored from the newest; older entries are deleted after each save), uv's package cache and the python-build-standalone tarball.
- **Cost**, estimated from NoSpherA2's own CI runs of 15-21 Dec 2026, which build the same presets with tests on (this build leaves the tests out, so somewhat less): build step without a usable cache 22-36 min Linux, 28-43 min Windows, 29-33 min macOS arm64, 35-46 min macOS x86_64; with a warm sccache 9-16, 21-24, 5-13 and 17-25 min. Add about 5 min per job for checkout, bootstrap, the zip and the test. The four jobs run in parallel, so a run takes about 45 min cold and 25 min warm. On a public repository Actions minutes are free; on a private one Windows minutes count twice and macOS minutes ten times against the plan's quota. The cache budget is 10 GB per repository; each sccache entry is up to 3 GB.

The workflow has not run yet (it cannot be run from here); expect the first run to need fixes.

## Known limits

Read [docs/e2e-report.md](docs/e2e-report.md) and the "NoSpherA2 findings" in [docs/progress.md](docs/progress.md); fixes landed after those reports, so for the current state see docs/progress.md.

- **macOS**: the zips are only inspected, never run. Linux zips ran on Windows 11, Ubuntu 20.04/24.04 and Rocky 8 (interim build); the Linux test suite passed on WSL (one test assumed a 32-bit exit code). A real xcb window was not run in WSL.
- **End-to-end state** at the time of the report (`e2a4435`): 14 of 27 tasks passed, 4 partial, 9 failed, mostly "result not shown" (charges, bond indices, EQC, interaction energies, NCI surface, Hirshfeld d_norm, cube tools), plus stale molecule in 3D after switching tasks. The wiring since then is in progress; rerun `tools/e2e_drive.py` before trusting a task.
- **3D needs OpenGL**: Qt's offscreen platform has none, so screenshots and e2e runs need a real desktop. The library needs a CPU with AVX/AVX2.
- **JSON results**: the topology and basin JSON files come from patches to NoSpherA2 not yet in master (`docs/nosphera2-patches/results-json`); with the CI library the GUI reads the logs instead.
- **NoSpherA2 itself** has bugs the GUI cannot fix, among them: DUSK fails with the library's 6-31G(d,p), 6-311G(d,p), 6-311++G(2d,2p) (their sp shells lost the p part) and x2c sets ("SAD: basis too small"), so the DUSK panel does not offer them; RI-fitting an `.fchk` NoSpherA2 wrote crashes; `-fukui` without virtual orbitals exits 0 and writes nothing; `-partition` prints its table to stdout, not the log; `-fba` fails on Ni(CO)4. Full list in progress.md.
