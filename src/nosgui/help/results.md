# Results, log and jobs

## The Project tree (left)

The Project tree lists the structure on screen, the files the current task uses, and one entry per job with the
files it made. It appears with the first job.

- **Tick** a map or surface to draw it in the 3D view, untick to hide it.
- **Click** a drawn result to adjust it under **Display** (isovalue, colours, slice).
- **Double-click** a table, an NBO result, a fingerprint or a form-factor table to open it in the **Results** tab.
- **Right-click** for *Show in folder*, *Open log*, *Rerun with these settings* and *Copy command*.

After a run the most useful result is shown at once: the density (coloured by the ESP when both were made), or the
first map, surface or table.

## The bottom panel

- **Log**: what NoSpherA2 writes while it runs, with a progress bar and the elapsed time. **Cancel** stops the job.
  NoSpherA2 also writes this into `NoSpherA2.log` in the working folder.
- **Jobs**: every job of this session, queued ones too. Jobs run one after another. Select one to cancel, remove or
  rerun it. The toolbar button at the top right shows how many are running.
- **Results**: tables and plots: charges, basins, NBO, form-factor tables, fingerprint plots. Clicking a row often
  highlights its atoms in 3D.

## Where the files are

Every task writes into its working folder: the folder of its first input file, unless you chose another one under
**Advanced settings › Working folder**. The example data are copied into your user folder before they run, so the
originals stay untouched; right-click the job and use *Show in folder* to find them.

## Step 4 of a task

When a job ends, step 4 of the task lists what it made with a **Show** button each, and **What next?** suggests
follow-up tasks that take these files over.
