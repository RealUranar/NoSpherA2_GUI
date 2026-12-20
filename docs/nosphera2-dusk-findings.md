# What the GUI would need from NoSpherA2 (branch dusk-bite)

## XCW

Found while building the XCW monitor (`src/nosgui/xcw_monitor.py`), which reads `SCF.log` and the run log as they
grow. Each line: what is missing, and the file it concerns.

- Per-iteration convergence measures (|ΔE|, commutator ‖FDS − SDF‖, orbital gradient) in SCF.log: the iteration callback writes only the fit columns although `dusk::IterationInfo` has them, so the monitor can show only the change of the target quantity (`Src/core/xcw/dusk_scf.cpp`, `dusk_solver` constructor; `SCF_log_writer.h` `iteration_line`).
- Scale factor and extinction in every lambda row, not only in the final-model line and a separate extinction line (`Src/core/xcw/SCF_log_writer.h`, the row writer; `XCW_wrapper.cpp` around line 1097).
- A per-reflection in-fit flag (I/σ(I) ≥ cutoff) and its weight in the `-print_F` table, so the monitor can tell the fitted reflections from the rest (`Src/core/xcw/structure_factors.cpp`, `write_F_calc`).
- The planned number of steps and the lambda list at the start of the scan, in SCF.log and the run log; the window now reads the settings file itself and learns extensions only from the gaussian_halt notes (`Src/core/xcw/XCW_wrapper.cpp`, `run`).
- A user-set target or stop on GooF (or on the Criterion) with a clean end: stopping the scan from outside means killing the process, which the GUI reports as a failed job, so "stop at the target" was not built (`Src/core/xcw/XCW_wrapper.cpp`, `run`; settings in `options::loadXCWsettings`).
- CASCI: one line per Newton step of the CI fit (Criterion, step norm), today only "XCW CASCI lambda x: n Newton steps" after it (`Src/core/xcw/XCW_wrapper.cpp` around line 984).
- The run log has no "XCW lambda row:" prefix and the rows have no header that a reader can rely on across versions; one machine-readable line per step (e.g. `key=value` pairs) in both logs would make parsers independent of the column order (`Src/core/xcw/SCF_log_writer.h`).
- Retried steps print "XCW: retrying lambda …" with different wording in SCF.log ("from converged lambda …") and on the console; one wording would avoid the GUI's normalising (`Src/core/xcw/XCW_wrapper.cpp`, `approach_lambda`).
- Intermediate lambdas reached by a retry get a row but no files (`NA2_<lambda>.*`); a line saying so, or the files, would let the monitor explain why such a step cannot be shown in 3D (`Src/core/xcw/XCW_wrapper.cpp`, `approach_lambda`).
- `SCF.log` is truncated at the start of a run but a second run in the same folder silently overwrites every `NA2_*` file; a run id or start time in the first line of SCF.log would let the GUI tell runs apart without file times (`Src/core/xcw/SCF_log_writer.h`).
