# Results, log and jobs

## Step 4 of a task

When a job ends, step 4 says *Finished* (or why it failed) and lists what it made, the most useful file first:

- **Show** draws a map or surface in 3D, or opens a table or plot under **Results**.
- **Adjust the look** (maps and surfaces) shows it and opens its isovalue, colours and slice in the **Display** tab.
- **Other files (n)** unfolds logs and helper files.
- *Expected but not made* names files the task should have written; the log says why.
- **Copy for methods** puts one sentence for a paper's methods section on the clipboard, made from the run record
  (below): the program, its library's build and SHA-256, and the settings this run used, e.g. *Aspherical form
  factors were computed with NoSpherA2 (library SHA-256 …), from a r2scan/def2-tzvp wavefunction computed with DUSK,
  Hirshfeld partition, integration accuracy 2.* It says only what the record holds; add the rest yourself.
- After a form-factor table, one line checks it: its scatterers against the atoms of the CIF's asymmetric unit
  (shown in orange when they differ), and the electron balance from the log, e.g. *Hirshfeld charges sum to
  +0.001 e; 23.999 electrons partitioned of 24*. The charges should sum to the molecule's charge.
- **What next?** opens a follow-up task with this run's files (and only those) filled in.

Steps 1 and 2 fold into one line each (the files, and *Default settings* or what you changed). Click a line to see
the step again.

## The Project tree (left)

The structure on screen, the files the current task uses, and one entry per job with the files it made.

- **Tick** a map or surface to draw it, untick to hide it. **Click** a drawn one to adjust it under **Display**.
- **Double-click** a table, charges, basins, NBO, fingerprint or form-factor result to open it under **Results**.
- **Right-click a job**: *Show in folder*, *Open log*, *Run again with these settings…*, *Copy command*, *Copy for
  methods* (a job that finished), and for a job that has ended (also a failed one) *Remove from this list*: it leaves the tree, the 3D view and the job list.
  Its files stay in their folder.
- **Right-click a result**: *Show in folder*, *Remove from view*, *Open table or text*, *Open as text*; a file under **Opened files**
  also has *Remove from this list*. Any other file has *Open* and *Show in folder*.

## One folder at a time

The **folder button** in the toolbar (also **File › Folder**) opens a folder to work in and lists the last ones. The
window then shows that folder alone: its files under **Files in the folder**, the structure and view you left there
(the first time: its only structure, or its only CIF), its jobs of this session, and the tasks as you left them
(the first time: with empty inputs; the pages of the last eight folders are kept until you close the window). File
dialogs start there, and **Recent** on the start page shows only what belongs to it.

- A job of another folder keeps running, and **Jobs** still lists it. When it has finished, a message offers to open
  its folder; nothing of it is drawn over what you look at now.
- Files a run made in an earlier session are listed with the other files. To run one again with its settings, use
  **Recent** on the start page.
- The list follows the folder: files that came or went show when you return to the window.
- At most 200 files are listed; **Open file…** reaches the rest. Files in subfolders are not listed.

## Results belong to their structure

A result is drawn over the structure it was computed for. Open another structure and the results of the first
leave the 3D view (the status bar says which); they come back when you open their structure again, or tick them.
A map made for a different molecule than the one shown gets a warning instead of being drawn over it.

## The bottom panel

- **Log**: what NoSpherA2 writes while it runs, with a progress bar, the elapsed time and **Cancel**. The same text
  is in `NoSpherA2.log` in the working folder (for maps also in `NoSpherA2_cube.log`). Scroll up to read or copy: new
  lines leave the view where it is until you scroll back to the end.
- **Jobs**: every job of this session; see [the job queue](help:queue).
- **Results**: one list of opened tables and plots on the left, the chosen one on the right. A result with several
  parts (QTAIM atoms, delocalisation, ELI-D basins; or NBO orbitals, donor-acceptor, resonance) has **buttons**
  above it to switch between them. **×** closes it. Opening the same file again replaces its old entry.

In every table: click a column title to sort, type in the filter box to find rows (the total row is hidden meanwhile), select rows to light up their
atoms in 3D, right-click for *Copy selection*, *Copy whole table* and *Export CSV…*. F1 on a table explains how to
read it:

- [Charges and atomic multipoles](help:view-charges), [QTAIM and ELI-D basins](help:view-basins),
  [critical points](help:view-critical-points), [natural bond orbitals](help:view-nbo)
- [Bond indices](help:view-bond-indices), [EQC bond energy](help:view-eqc),
  [interaction energies](help:view-interaction), [polarisabilities](help:view-polarizability)
- [Laplacian along bonds](help:view-bond-profile), [fingerprint plot](help:view-fingerprint),
  [form-factor table](help:view-tsc), [fractal plot](help:view-fractal),
  [Fukui values, contact plots and density lines](help:view-table), [tables read from a log](help:view-log)

## Where the files are

Every task writes into its working folder: the folder of its first input file, unless you chose another one under
**Advanced settings › Working folder**. Example data are copied into your user folder before they run, so the
originals stay untouched; right-click the job › *Show in folder* finds them.

## The run record

Every job that ends (also a failed or cancelled one) writes a record of its own next to its log, named after the
log, the start time and the job's number, e.g. `NoSpherA2.20261221-143005-3.run.json`: the command line and
folder, the task and its inputs and settings, the version of this program, the library's path, build line and
SHA-256, start and end time, exit code and status, and the text of the XCW settings file or the DUSK `.toml` the
run read (for a task whose wavefunction DUSK calculated first, also that `.toml`). Keep it with your data: it says
exactly what made a result. A later job never replaces it.
