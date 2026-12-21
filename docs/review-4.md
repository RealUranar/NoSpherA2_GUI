# Review 4

## Review, 20 December 2026

Seven defects, each reproduced by a test that failed before the fix.

1. **A task could run on a wavefunction made for another run** (critical). Cause: every DUSK-sourced run on one
   molecule shared `<stem>.toml` and `<stem>.owf.fchk`, and the task was queued at the end once its SCF ended, so a
   later Run came in between. Fix: the stage is named `<stem>_<method>_<basis>[_q<charge>][_m<mult>]`
   (`source.dusk_name`), and the task goes ahead of every waiting job (`JobQueue.add(first=True)`).
2. **A stale wavefunction was reused after the molecule was replaced** (critical). Cause: `reusable()` compared only
   the toml text, which names the .xyz by file name, and file times, which a copy keeps. Fix: the toml's marker line
   carries a hash of the .xyz content; the time check stays.
3. **The XCW monitor of a running fit could stop following it** (major). Cause: a job added in a `jobFinished` slot
   started inside that signal, and `xcw_finished` of the ended job then stopped the new fit's monitor. Fix:
   `xcw_finished` acts only for its monitor's job, and `add` leaves the start to `_finished`'s deferred `_next`.
4. **"From 3D view" overwrote an existing file** (major). Cause: it wrote `<stem>_molecule.xyz` whatever was there.
   Fix: it takes the first of `<stem>_molecule.xyz`, `_2`, `_3`, … that is free or holds the same content.
5. **XCW step file names could be wrong** (minor). Cause: the logs print lambda with 5 decimals, the files are named
   from 6 (0.020625 logged 0.02063), and `NA2_(\d{7})` misread lambda >= 10. Fix: a row resolves to the file on disk
   nearest within half a printed digit (`xcw_monitor.step_stem`); 7 or more digits are read.
6. **`parse_scf` read "NOT converged in 100 iterations" as converged** (minor). Cause: the pattern matched the tail
   of the line. Fix: the NOT is read; converged is None, the energy is kept.
7. **The chained task was recorded as the panel was when the SCF ended** (minor). Cause: `_run_panel` read inputs,
   values and structure from the panel each time it was called. Fix: the snapshot is taken at Run and carried by the
   chained job.
