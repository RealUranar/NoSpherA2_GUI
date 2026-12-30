# Presets and repeating a job

Settings that worked once should not have to be typed again. Three things help: presets, the settings of last time,
and "Run again with these settings".

## Choosing a preset

At the top of step 2, **Settings:** lists:

- **Default settings**: NoSpherA2's own defaults.
- **Example settings**, only after **Try with example data**: quick settings for the example. Choose *Default settings*
  before you use your own files.
- **Built-in presets**: ready-made settings for common cases, e.g. *Fast preview (0.5 Å grid)* for maps or
  *Quick check (accuracy 1)* for form factors. Point at one to read what it is for.
- **Your presets**, below a line.

Choosing one sets the options below it; the line under the box says what changed. Change a setting afterwards and
the box shows *(modified)*. A preset holds settings only, never input files; a table of files, such as the
fragments of a disorder, is saved only with **Include file options**.

## Saving and sharing your own

1. Set the options the way you want them.
2. Click **Save as…** and give a name. The same name again asks before it replaces your preset.
3. **⋯** next to it: **Rename…** and **Delete** (your own presets only), **Export…** writes the preset as a `.json`
   file to share with your group, **Import…** reads one, **Reset to defaults** goes back to NoSpherA2's defaults
   (files and tables of files stay).

An imported preset made for an older version may hold settings the task no longer takes; the line under the box names
what was skipped.

## Your settings from last time

When you open a task again, it starts with the settings of its last run and says *Using your settings from last
time*. **Reset** next to it goes back to the defaults. Input files are not remembered this way.

## Repeating a job

- **Project tree**: right-click a job › **Run again with these settings…**.
- **Jobs** tab: select the job › **Run again…**.
- **Start page › Recent**: click a recent job.

Each opens the task with the job's files and settings filled in, **without running it**: check, change what you
want, then press **Run**. Files that have gone since are left out and named above the task; choose them again.
A job of the *All options* page or of DUSK has no task to fill in: it is queued again at once. A job of the DUSK panel
runs with the settings it had, whatever the panel shows now: its input and its wavefunction get names of their own
(`water_rerun1.toml`, `water_rerun1.owf.fchk`), so those of a later run stay.

## Comparing two runs

A task's earlier results stay listed in the Project tree. Form-factor tables have fixed names, so before a new table is
written an earlier `experimental.tscb` (or `.tsc`) in that folder is kept as `experimental_1.tscb`,
`experimental_2.tscb`, … The same is done for `RI_COEFS.npy`, `combined.tscb` and a converted table.

Every other result has a fixed name too (the log `NoSpherA2.log`, charges, maps, the `NA2_` files of an XCW fit), and a
later run in the same folder writes over it. The earlier job's entry in the Project tree then says *overwritten* (its
tooltip names the later run), and opening it offers the newer result. To keep both, give the second run another **working
folder** under Advanced. The XCW task warns beside **Run** when its folder holds an earlier fit.
