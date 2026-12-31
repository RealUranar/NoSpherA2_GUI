# NoSpherA2 dusk-bite: defects found while porting the GUI

For the developers of NoSpherA2 and DUSK. Build: `dusk-bite` 9202b109 (`build/release-windows`, Windows, CUDA device
present), 2026-12-20. Every command was run from a folder holding the files it names; `NoSpherA2` is
`build/release-windows/bin/NoSpherA2.exe`, `<model>` is `tests/SALTED/Model`. `mol.xyz` is any small organic molecule
(alanine was used: `src/nosgui/examples/alanine/alanine.xyz` of the GUI).

## 1. Basis-set names that resolve to another set, and sets that fail

`BasisSetLibrary::get_basis_set` (`Src/core/wfn/basis_set.cpp`, `find_basis_set_index`) takes a name that is not in the
library as a prefix: `def2-svpd` is not an orbital set of the library, so it becomes `def2-svpd-rifit`, a fitting basis,
and the SCF runs in it and converges. Only NoSpherA2.log says so, glued to the end of the line before
(`... job.tomlBasis set def2-svpd resolved to def2-svpd-rifit`); NoSpherA2_OCC.log names `def2-svpd`. The energy is then silently wrong (water HF: -72.90 Eh, against -75.96 with
def2-SVP). Same for `def2-qzvppd` (-> `def2-qzvppd-rifit`, -75.87 Eh, above def2-TZVP's -76.06). These are names of
DUSK's own `.gbs` files (`dusk/data/basis`), so a user has every reason to type them; `-occ` reads the orbital basis
only from the library and only the ECP from the `.gbs` file. Suggestion: resolve `-occ`'s orbital basis exactly (or
refuse a `-rifit`/`-jkfit` match), or read it from DUSK's file of that name.

Reproduce (water, Å; `job.toml` beside it):

```
3
water
O 0.000000 0.000000 0.117300
H 0.000000 0.757200 -0.469200
H 0.000000 -0.757200 -0.469200
```
```
[scf]
input = "mol.xyz"
method = "hf"
basis = "def2-svpd"
spherical = true
```
`NoSpherA2 -occ job.toml` -> exit 0, NoSpherA2_OCC.log `converged in 9 iterations, E = -72.8999412825`.
Other rows of the table below: the same with `basis = "<name>"`, or `basis = "def2-svp"` and `df-basis = "<name>"`
for a fitting set; H2S is `S 0 0 0.1035 / H 0 0.9668 -0.8280 / H 0 -0.9668 -0.8280`, HI is `tests/hi_occ/hi.xyz`.

Every basis set of the library that the GUI could offer (and the names above) was run this way by the GUI's
`tools/check_dusk_basis.py` (HF on water and H2S; HI for the two sets with an ECP). Verdicts:

- **fails**: the run stops (message below);
- **wrong**: it runs, but on some molecule the energy is above STO-3G's, more than 0.15 Eh above a set with no more
  basis functions, or more than 0.02 Eh below every larger set (the size is that of the set really used);
- **fine**: none of these.

The rule does not flag honest small sets (STO-3G, 3-21G are only compared with smaller ones). It is a screen, not a
proof: def2-SVP on H2S is 0.128 Eh above cc-pVDZ (same size) and correct (DUSK -398.566994, PySCF -398.566892 in
`dusk/tests/ref/pyscf_gradients.inc`, slightly different geometry); a flagged `jorge-dzp-dkh` (0.159 Eh above) is a
DKH-contracted set used without a DKH Hamiltonian, which DUSK does not have, so its energy is expected to be high.

Fitting sets were run as `df-basis` of HF/def2-SVP and are wrong when the energy moves more than 0.01 Eh from the exact
integrals. The GUI offers only the fine ones.

**Update, 28 December 2026 (NoSpherA2 `64d1b92f`).** The tables below are from `4b2759f5`; the current verdicts are in
`src/nosgui/dusk_basis.json`. Repaired since: 6-31G(d,p), 6-311G(d,p), 6-311++G(2d,2p), def2-SVPD, def2-QZVPPD and
aug-cc-pVTZ. The x2c-*all sets run on water and H2S; with X2C they are fine, without it H2S comes out about 0.13 to
0.19 Eh too high, so the GUI offers them only together with X2C. Still open: DUSK stops on them beyond Kr ("no file for
basis x2c-svpall, so the ECP of its atoms beyond Kr is not known") although they are all-electron sets.

**Orbital sets the panel could offer (HF energies in Eh)**

| Basis | Verdict | water | H2S | HI | Message / reason |
| --- | --- | --- | --- | --- | --- |
| sto-3g | fine | -74.963023 | -394.311358 | - |  |
| 3-21g | fine | -75.585409 | -396.704130 | - |  |
| 6-311++g(2d,2p) | fails | stops | -398.704942 | - | water: orthogonalizer: no overlap eigenvalue above the threshold |
| 6-311g(d,p) | fails | stops | -398.700978 | - | water: orthogonalizer: no overlap eigenvalue above the threshold |
| 6-31g(d,p) | fails | stops | stops | - | water: orthogonalizer: no overlap eigenvalue above the threshold; H2S: orthogonalizer: no overlap eigenvalue above the threshold |
| def2-svp | fine | -75.960984 | -398.566994 | -297.231532 |  |
| def2-tzvp | fine | -76.059005 | -398.706442 | -297.242009 |  |
| def2-tzvpd | fine | -76.061240 | -398.707488 | - |  |
| def2-tzvpp | fine | -76.062478 | -398.707592 | - |  |
| def2-tzvppd | fine | -76.063851 | -398.708436 | - |  |
| cc-pvdz | fine | -76.026772 | -398.694553 | - |  |
| cc-pvqz | fine | -76.064792 | -398.717793 | - |  |
| cc-pvtz | fine | -76.057127 | -398.712830 | - |  |
| jorge-dzp | fine | -76.041717 | -398.691939 | - |  |
| jorge-dzp-dkh | wrong | -76.037066 | -398.535928 | - | H2S: E = -398.535928, 0.159 Eh above a set with at most as many functions |
| jorge-tzp | fine | -76.057708 | -398.709592 | - |  |
| jorge-tzp-dkh | fine | -76.054068 | -398.571231 | - |  |
| ptb-vdzp | fails | -35.513734 | stops | - | H2S: SAD: basis too small for the atomic configuration |

**Names not offered, checked for the record**

| Basis | Verdict | water | H2S | HI | Message / reason |
| --- | --- | --- | --- | --- | --- |
| def2-svpd | wrong | -72.899941 | -328.695488 | - | resolved to def2-svpd-rifit; water: E = -72.899941, above STO-3G (-74.963023) |
| def2-qzvppd | wrong | -75.871773 | -397.009187 | - | resolved to def2-qzvppd-rifit; water: E = -75.871773, 0.193 Eh above a set with at most as many functions |
| aug-cc-pvtz | fails | stops | stops | - | water: Basis set aug-cc-pvtz is ambiguous in BasisSetLibrary, candidates are: aug-cc-pvtz-optri, aug-cc-pvtz-pp-optri, aug-cc-pvtz-pp-rifit, aug-cc-pvtz-rifit. Please give the full name!; H2S: Basis set aug-cc-pvtz is ambiguous in BasisSetLibrary, candidates are: aug-cc-pvtz-optri, aug-cc-pvtz-pp-optri, aug-cc-pvtz-pp-rifit, aug-cc-pvtz-rifit. Please give the full name! |
| cc-pv6z | fails | stops | stops | - | resolved to cc-pv6z-rifit; water: still running after 300 s, stopped; H2S: still running after 300 s, stopped |
| x2c-svpall | fails | stops | stops | - | water: SAD: basis too small for the atomic configuration; H2S: SAD: basis too small for the atomic configuration |
| x2c-tzvpall | fails | stops | stops | - | water: SAD: basis too small for the atomic configuration; H2S: SAD: basis too small for the atomic configuration |
| x2c-tzvppall | fails | stops | stops | - | water: SAD: basis too small for the atomic configuration; H2S: SAD: basis too small for the atomic configuration |

**Fitting sets as df-basis of HF/def2-SVP (energies in Eh; exact integrals: water -75.960984, H2S -398.566994)**

| Basis | Verdict | water | H2S | HI | Message / reason |
| --- | --- | --- | --- | --- | --- |
| aug-cc-pv5z-pp-rifit | fine | - | - | - |  |
| aug-cc-pv5z-rifit | fine | -75.960994 | -398.566942 | - |  |
| aug-cc-pv6z-rifit | fine | -75.960985 | -398.567729 | - |  |
| aug-cc-pvdz-pp-rifit | fine | - | - | - |  |
| aug-cc-pvdz-rifit | wrong | -75.962042 | -398.585881 | - | H2S: -0.0189 Eh from exact integrals |
| aug-cc-pvqz-pp-rifit | fine | - | - | - |  |
| aug-cc-pvqz-rifit | fine | -75.961088 | -398.567402 | - |  |
| aug-cc-pvtz-pp-rifit | fine | - | - | - |  |
| aug-cc-pvtz-rifit | fine | -75.960972 | -398.564555 | - |  |
| aug-cc-pwcv5z-pp-rifit | fine | - | - | - |  |
| aug-cc-pwcv5z-rifit | fine | - | - | - |  |
| aug-cc-pwcvdz-pp-rifit | fine | - | - | - |  |
| aug-cc-pwcvdz-rifit | fine | - | - | - |  |
| aug-cc-pwcvqz-pp-rifit | fine | - | - | - |  |
| aug-cc-pwcvqz-rifit | fine | - | - | - |  |
| aug-cc-pwcvtz-pp-rifit | fine | - | - | - |  |
| aug-cc-pwcvtz-rifit | fine | - | - | - |  |
| cc-pcvdz-f12-rifit | fine | - | - | - |  |
| cc-pcvqz-f12-rifit | fine | - | - | - |  |
| cc-pcvtz-f12-rifit | fine | - | - | - |  |
| cc-pv5z-jkfit | fine | -75.960984 | -398.567000 | - |  |
| cc-pv5z-pp-rifit | fine | - | - | - |  |
| cc-pv5z-rifit | fine | -75.960992 | -398.566936 | - |  |
| cc-pv6z-rifit | fine | -75.960985 | -398.567739 | - |  |
| cc-pvdz-pp-rifit | fine | - | - | - |  |
| cc-pvdz-rifit | wrong | -75.962032 | -398.586082 | - | H2S: -0.0191 Eh from exact integrals |
| cc-pvqz-jkfit | fine | -75.960985 | -398.567001 | - |  |
| cc-pvqz-pp-rifit | fine | - | - | - |  |
| cc-pvqz-rifit | fine | -75.961099 | -398.567377 | - |  |
| cc-pvtz-jkfit | fine | -75.960981 | -398.566996 | - |  |
| cc-pvtz-pp-rifit | fine | - | - | - |  |
| cc-pvtz-rifit | fine | -75.960963 | -398.564449 | - |  |
| cc-pwcv5z-pp-rifit | fine | - | - | - |  |
| cc-pwcv5z-rifit | fine | - | - | - |  |
| cc-pwcvdz-pp-rifit | fine | - | - | - |  |
| cc-pwcvdz-rifit | fine | - | - | - |  |
| cc-pwcvqz-pp-rifit | fine | - | - | - |  |
| cc-pwcvqz-rifit | fine | - | - | - |  |
| cc-pwcvtz-pp-rifit | fine | - | - | - |  |
| cc-pwcvtz-rifit | fine | - | - | - |  |
| def2-mtzvpp-rij | wrong | -75.917938 | -396.203487 | - | water: +0.0430 Eh from exact integrals; H2S: +2.3635 Eh from exact integrals |
| def2-qzvp-rifit | fine | -75.961000 | -398.568021 | - |  |
| def2-qzvpp-rifit | fine | -75.961000 | -398.568021 | - |  |
| def2-qzvppd-rifit | fine | -75.961000 | -398.568014 | - |  |
| def2-sv(p)-jkfit | fine | -75.960928 | -398.566985 | - |  |
| def2-sv(p)-rifit | wrong | -75.963254 | -398.273043 | - | H2S: +0.2940 Eh from exact integrals |
| def2-svp-rifit | wrong | -75.963254 | -398.273043 | - | H2S: +0.2940 Eh from exact integrals |
| def2-svpd-rifit | wrong | -75.963172 | -398.270111 | - | H2S: +0.2969 Eh from exact integrals |
| def2-tzvp-rifit | fine | -75.960955 | -398.568455 | - |  |
| def2-tzvpd-rifit | fine | -75.960964 | -398.568510 | - |  |
| def2-tzvpp-rifit | fine | -75.960958 | -398.569398 | - |  |
| def2-tzvppd-rifit | fine | -75.960966 | -398.569394 | - |  |
| def2-universal-jfit | wrong | -75.959670 | -396.235854 | - | H2S: +2.3311 Eh from exact integrals |
| def2-universal-jkfit | fine | -75.960928 | -398.566985 | - |  |
| dgauss-a1-dftjfit | wrong | -75.316538 | -395.072184 | - | water: +0.6444 Eh from exact integrals; H2S: +3.4948 Eh from exact integrals |
| dgauss-a1-dftxfit | wrong | -75.315865 | -394.600251 | - | water: +0.6451 Eh from exact integrals; H2S: +3.9667 Eh from exact integrals |
| dgauss-a2-dftjfit | wrong | -75.419824 | -395.109818 | - | water: +0.5412 Eh from exact integrals; H2S: +3.4572 Eh from exact integrals |
| dgauss-a2-dftxfit | wrong | -75.478114 | -394.742536 | - | water: +0.4829 Eh from exact integrals; H2S: +3.8245 Eh from exact integrals |
| sarc2-qzv-dkh2-jkfit | fine | - | - | - |  |
| sarc2-qzv-zora-jkfit | fine | - | - | - |  |
| sarc2-qzvp-dkh2-jkfit | fine | - | - | - |  |
| sarc2-qzvp-zora-jkfit | fine | - | - | - |  |
| x2c-jfit | wrong | -75.960735 | -398.165902 | - | H2S: +0.4011 Eh from exact integrals |
| x2c-jfit-universal | wrong | -75.960735 | -398.165902 | - | H2S: +0.4011 Eh from exact integrals |

Notes: the three Pople sets with polarisation stop on water ("orthogonalizer: no overlap eigenvalue above the
threshold") but 6-311G(d,p) and 6-311++G(2d,2p) run on H2S; an earlier look (this GUI's `dusk.py`, not re-checked
here) found the library's Pople sets missing the p shells of their sp shells. `ptb-vdzp` is a valence set (water
-35.51 Eh) and stops on H2S. The x2c sets stop with "SAD: basis too small for the atomic configuration".
`aug-cc-pvtz` is refused as ambiguous, `cc-pv6z` silently becomes `cc-pv6z-rifit` (and runs for minutes on water).
Most fitting sets are fine for RI-J/K; the J-only and RI-MP2 fitting sets (`def2-universal-jfit`, `dgauss-*`,
`def2-svp-rifit` on H2S: +0.29 Eh) are not, which is expected for exchange but worth a refusal or a warning.

## 2. One command cannot do the SCF and the maps

`NoSpherA2 -occ job.toml -rho` (job.toml as above, `basis = "def2-svp"`, `output = "fchk"`) exits 127 without running
the SCF: `Error in void __cdecl properties_calculation(options &) ... properties_calculation.cpp line: 36 Error, no wfn
file specified!`. Any map flag does the same. The GUI runs `-occ job.toml`, then `-wfn job.owf.fchk -rho`.

## 3. Analyses of a SALTED prediction that run but give nothing or nonsense

`NoSpherA2 -SALTED <model> <flags>`, all exit 0 unless said:

| Flags | What happens |
| --- | --- |
| `-wfn mol.xyz -elf` | writes only NoSpherA2_cube.log, no cube |
| `-wfn mol.xyz -MO all` | same |
| `-wfn mol.xyz -s_rho` | same |
| `-wfn mol.xyz -fukui` | same |
| `-partition mol.xyz` | `mol.xyzq` with every charge equal to the nuclear charge (C 6.000000, H 1.000000), dipoles 0, "molecular dipole ... 1887.03 Debye" |
| `-wfn mol.xyz -mbis` (also `-becke`, `-tfvc`, `-embis`) | writes nothing, says nothing |
| `-wfn mol.xyz -dipole_moments` | a table of zeros |
| `-wfn mol.xyz -npa` | "WFN Origin 7 not recognized, tread carefully! No normalisation was performed ...", then charges equal to the nuclear charges and all populations 0 |
| `-eli_analysis mol.xyz` | writes `mol.eli_log` (and `mol.qtaim_log`) although the log says "ELI-D needs orbitals and is skipped" and "No orbitals: the ELI-D basins are skipped" |
| `-topology mol.xyz` | exits -1: "Poincare-Hopf ... = 0 - 0 + 0 - 0 = 0 (expected 13)", "-topology: the set of critical points printed above is INCOMPLETE" |

Either refuse these with a sentence (as `-eli_analysis` half does) or compute them from the fitted density where that
makes sense (charges, dipoles, topology). `-rho` and `-rdg` work.

## 4. Wiki statements the code contradicts (`docs/wiki/Command-Reference.md`)

- Line 409: "A fitted or predicted density has **no orbitals**, so ELF, MO and RDG are not available from it." -
  `NoSpherA2 -SALTED <model> -wfn mol.xyz -rdg` writes `mol_rdg.cube`, `mol_rho.cube` and `mol_signed_rho.cube`.
- Line 120, of the `-occ` TOML keys: "any other key stops the run, and so do ECP atoms" - `tests/hi_occ/hi.toml`
  (HI, def2-SVP, ECP on I) runs: `NoSpherA2 -occ hi.toml` converges (HF -297.2315 Eh; def2-TZVP -297.2420).
- `OCC_DATA_PATH` is read by nothing any more; only `.github/copilot-memory/*.md` still tell agents to set it
  (help text and wiki no longer mention it).

## 5. Progress bars

Only the table paths draw a bar into the `-out` log in this build ("Calculating Scattering Factors",
"Generating scattering factors..."). `NoSpherA2 -wfn epoxide.gbw -rho -resolution 0.03 -radius 5 -out job.log`
(15 s; `tests/epoxide_gbw`) shows no bar in job.log, NoSpherA2_cube.log or on the console, nor do `-esp`, `-elf`,
`-MO 1` or `-wfn sucrose.wfx -cif sucrose.cif -lap -rdg` (9.6 s), although `properties.cpp` and `wfn_class.cpp` create
`ProgressBar`s ("Calculating Rho", "Calculating Values") on `std::cout`. The bar's format and flushing
(`progress_bar.cpp`) are as before. Even the table bars are not seen while they run on an idle machine: polling the
log every 10 ms during `NoSpherA2 -wfn sucrose.gbw -cif sucrose.cif -dmin 0.3 -acc 4 -no_gpu -cpus 2 -out job.log`
(`tests/RI_Test_2`, 8.3 s, Fourier transform 0.52 s), the log stays at 4800 bytes from 7.86 s to 8.37 s and then holds
the title and the complete bar at once. The GUI, polling every 300 ms, caught an open bar in 3 of 8 runs of
`-dmin 0.3 -ri_fit combo_basis_fit` on an idle machine (11 of 12 under heavy CPU load); at d_min 0.8 the job is over
in under a second.

## 6. XCW: what a better monitor would need

Found while building the XCW monitor (`src/nosgui/xcw_monitor.py`), which reads `SCF.log` and the run log as they
grow. Each line: what is missing, and the file it concerns.

- Per-iteration convergence measures (|ΔE|, commutator ‖FDS − SDF‖, orbital gradient) in SCF.log: the iteration callback writes only the fit columns although `dusk::IterationInfo` has them, so the monitor can show only the change of the target quantity (`Src/core/xcw/dusk_scf.cpp`, `dusk_solver` constructor; `SCF_log_writer.h` `iteration_line`).
- Scale factor and extinction in every lambda row, not only in the final-model line and a separate extinction line (`Src/core/xcw/SCF_log_writer.h`, the row writer; `XCW_wrapper.cpp` around line 1097).
- A per-reflection in-fit flag (I/σ(I) ≥ cutoff) and its weight in the `-print_F` table, so the monitor can tell the fitted reflections from the rest (`Src/core/xcw/structure_factors.cpp`, `write_F_calc`).
- The planned number of steps and the lambda list at the start of the scan, in SCF.log and the run log; the window now reads the settings file itself and learns extensions only from the gaussian_halt notes (`Src/core/xcw/XCW_wrapper.cpp`, `run`).
- A stop inside NoSpherA2 (a target GooF or Criterion in the settings, or a stop file it checks between steps) that ends the scan cleanly after a step: the GUI's "stop at the target" now ends the worker process once the next step has begun, which throws away that step's work and skips the final-model line (`Src/core/xcw/XCW_wrapper.cpp`, `run`; settings in `options::loadXCWsettings`).
- CASCI: one line per Newton step of the CI fit (Criterion, step norm), today only "XCW CASCI lambda x: n Newton steps" after it (`Src/core/xcw/XCW_wrapper.cpp` around line 984).
- The run log has no "XCW lambda row:" prefix and the rows have no header that a reader can rely on across versions; one machine-readable line per step (e.g. `key=value` pairs) in both logs would make parsers independent of the column order (`Src/core/xcw/SCF_log_writer.h`).
- Retried steps print "XCW: retrying lambda …" with different wording in SCF.log ("from converged lambda …") and on the console; one wording would avoid the GUI's normalising (`Src/core/xcw/XCW_wrapper.cpp`, `approach_lambda`).
- Intermediate lambdas reached by a retry get a row but no files (`NA2_<lambda>.*`); a line saying so, or the files, would let the monitor explain why such a step cannot be shown in 3D (`Src/core/xcw/XCW_wrapper.cpp`, `approach_lambda`).
- `SCF.log` is truncated at the start of a run but a second run in the same folder silently overwrites every `NA2_*` file; a run id or start time in the first line of SCF.log would let the GUI tell runs apart without file times (`Src/core/xcw/SCF_log_writer.h`).
