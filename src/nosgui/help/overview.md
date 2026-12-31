# What NoSpherA2 does

NoSpherA2 turns the result of a quantum-chemical calculation into things a crystallographer and a chemist can use:
form factors for a refinement, maps and surfaces to look at, and numbers that describe the bonding.

New here? **Help › Tours › Your first task** runs one complete task with example data in three minutes. Not sure
which task you need? [Which task do I need?](help:which-task) starts from your goal. A tour step that waits for you
has **Skip this step**; **Esc** ends the tour.

Moved or closed a panel? **View › Reset layout** puts them all back. **View › Dark mode** switches between light and
dark; **View › Follow the system's dark mode** leaves the choice to the system, as at first.

## How every task works

1. **Inputs**: drop your files on the task or use **Browse…**. **Try with example data** fills in a small example.
2. **Settings**: the defaults are sensible; each **?** says when to change a setting. **Settings:** at the top
   offers ready-made [presets](help:presets).
3. **Run**: stays disabled, with the reason beside it, until the task is complete. While the job waits or runs,
   Run turns into **Cancel**.
4. **Results**: the files it made, each with **Show**; maps also with **Adjust the look**; **What next?** opens a
   follow-up task with these files filled in. Steps 1 and 2 fold into one line each; click a line to open it again.

## Refinement with non-spherical atoms (HAR)

A standard refinement treats every atom as a sphere ([IAM](term:iam)). In a [HAR](term:har) every atom gets its real,
non-spherical shape, cut out of the electron density of a quantum-chemical calculation of your molecule. NoSpherA2
does the cutting and the Fourier transform and writes a [form-factor table](term:tsc); Olex2 then refines your
structure against it. You get better hydrogen positions and displacement parameters.

## The wavefunction: where everything starts

Almost every task starts from a [wavefunction](term:wavefunction) file: the result of a quantum-chemical calculation
of your molecule.

- **ORCA** writes a `.gbw` file. If Olex2 ran ORCA for a HAR, look in the `olex2/Wfn_job` folder next to your structure.
- **Gaussian** writes a `.chk`; its `formchk` utility makes the `.fchk` that NoSpherA2 reads.
- **Other programs** write `.wfx`, `.wfn` or `.molden` files.
- **No program at hand?** NoSpherA2's own [DUSK](help:dusk) computes one.

For a refinement the calculation must be of the same molecule at the geometry of your current model.
[Where your files come from](help:files) lists every kind of file.

## What the maps mean

The map tasks write [cubes](term:cube): one quantity on a grid around the molecule, drawn in the 3D view as a surface.

- **Electron density**: where the electrons are; its surface looks like a space-filling model.
- **[Laplacian](term:laplacian)** and **[ELI-D](term:eli-d)**: where electron pairs concentrate: bonds, lone pairs, cores.
- **[Electrostatic potential](term:esp)**: where a molecule attracts or repels charges; usually drawn coloured on the density surface.
- **[Deformation density](term:deformation-density)**: what bonding moved compared with free atoms.
- **[RDG / NCI](term:nci)**: weak interactions such as hydrogen bonds.

## Where to go next

- [Which task do I need?](help:which-task)
- [The 3D viewer](help:viewer), [crystals](help:crystal), [proteins](help:proteins), [measuring](help:measuring), [figures](help:figures)
- [Results, log and jobs](help:results), [the job queue](help:queue), [presets and repeating a job](help:presets)
- [When something goes wrong](help:problems)
- [User guide](help:user-guide)
