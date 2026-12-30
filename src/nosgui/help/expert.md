# All options (expert)

**View › All options** (Ctrl + E), or the link under the start page's search when no task matches, shows every
NoSpherA2 option as a form, for what no task covers. Tick an option, give its values; the command below the form is
exactly what runs.

1. **Search** the options by name or description, e.g. "resolution", "esp", "hkl".
2. Tick the options you need and fill in their values (point at one for its syntax).
3. **Folder** is where NoSpherA2 runs and writes; empty means the folder of the `-wfn` file, or
   without one the folder that is open.
4. **Extra** takes arguments verbatim, for anything the form does not list, or a task's whole command.
   **…** beside an option that takes one file replaces the file; beside one that takes several it adds to them.
5. **Run** queues the job like any task; its files appear in the Project tree. **Clear** unticks everything.

Options marked *(one-shot)* run their job while the command line is read and end it: anything after them is ignored.
With more than one ticked, only the first runs; the page says which. The form already puts the options in the order
NoSpherA2 needs.

A task's **Show command** (step 3) shows the command the task builds, a good start for this page or for a script. To use it
here, paste it into **Extra** and choose the task's folder as **Folder**: file names in it are relative to that folder.
**Run again** on a job of this page queues the same command again.
