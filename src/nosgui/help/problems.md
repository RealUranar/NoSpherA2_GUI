# When something goes wrong

When a job fails, the red message above the 3D view gives NoSpherA2's own reason, and **What does this mean?**
opens the entry below that matches it. **Show details** jumps to the end of the log, where the full message is.
NoSpherA2 writes everything into `NoSpherA2.log` in the working folder; the Log tab shows the same text.

## The library was not found

**What you see:** a yellow message "The NoSpherA2 library was not found", and Run stays disabled.

**What to do:** use **File › Locate NoSpherA2 library…** and pick `NoSpherA2.dll` (Windows) or `libNoSpherA2.so`
(Linux) from your NoSpherA2 installation. The choice is remembered. You can open and look at files without it.

## A file is missing

**What you see:** "-wfn: wavefunction does not exist: …", "Could not open …" or "The file … is not there".

**Why:** a file was moved, renamed or deleted after you chose it, or it sits on a drive that is not connected.

**What to do:** choose the file again with **Browse…** in step 1 of the task. A file from the Recent list may have
moved since you last used it.

## A setting has no value

**What you see:** "Option -… needs more values than were given after it".

**Why:** a setting that needs a number or a name was left empty, so the command ended too early.

**What to do:** look at step 2 for an empty field (a red line under a setting names it). If all fields are filled,
open **Show command** in step 3, copy it, and report it: the task built a wrong command.

## The library does not know an option

**What you see:** "Unknown option -…", sometimes with "did you mean …".

**Why:** the NoSpherA2 library is older (or newer) than this window and does not have the feature the task uses.

**What to do:** install the NoSpherA2 version that came with this window, or a newer one, and point
**File › Locate NoSpherA2 library…** at it.

## The CIF does not match the wavefunction

**What you see:** "0 asym atoms is imposible! something is wrong with reading the CIF!", or "More asymmetric unit
atoms detected than in the wavefunction", or a log line saying a CIF atom "was not matching".

**Why:** NoSpherA2 finds each CIF atom in the wavefunction by its position. If the calculation was done at another
geometry, for another molecule, or with the atoms of a different asymmetric unit, nothing matches.

**What to do:** use the CIF of the model the wavefunction was computed for, or recompute the wavefunction at the
geometry of your current CIF. Check that the CIF has an atom loop with fractional coordinates.

## Nothing was computed

**What you see:** "Did not understand the task to perform!" in the log.

**Why:** the command selected no job, usually because the library is older than the option the task uses.

**What to do:** as for an unknown option: use a current library.

## The density has no orbitals

**What you see:** "… needs orbitals", or ELF, orbitals and RDG maps that are all zero.

**Why:** a fitted or machine-learned density (RI fit, SALTED) is a density without orbitals. ELF, single orbitals
and the reduced density gradient need orbitals. The Laplacian is still exact; ELI-D is an approximation.

**What to do:** use the wavefunction from the quantum-chemical calculation instead of the fitted density.

## This analysis needs the basis set

**What you see:** NBO or bond indices (RGBI) refuse a `.wfn` or `.wfx` file.

**Why:** `.wfn` and `.wfx` keep the orbitals but not the basis set they were built from, and these analyses work in
that basis.

**What to do:** use the ORCA `.gbw`, the Gaussian `.fchk` or an ORCA `.molden` of the same calculation.

## The processor is too old for this build

**What you see:** "NoSpherA2 cannot run on this computer: the processor lacks the instruction set (AVX/AVX2)".

**What to do:** run on a newer computer, or ask for a build of NoSpherA2 without AVX2.

## Special characters in a file name

**What you see:** "NoSpherA2 cannot take this argument (characters outside the ANSI code page)".

**Why:** NoSpherA2 takes file names in the system's code page on Windows; some characters (many accents outside
your language, Greek, Chinese, emoji) do not fit.

**What to do:** rename the file or folder, or move it to a folder whose path has plain letters only.

## The run stopped without a message

**What you see:** "NoSpherA2 stopped with code …; the last lines of the log may say why", or the job ended as
crashed.

**What to do:** open the log (**Show details**) and read its last lines. If the log ends without a reason, rerun the job from the Jobs tab; if it fails again, report it with the log.

## The maps miss electrons or show strange attractors

**Why:** the box around the molecule cuts off the density beyond **Margin around the molecule**, so diffuse
densities (anions, heavy atoms) lose electrons at the edge. A grid spacing of 0.1 Å is too coarse for QTAIM: it
can invent attractors in the middle of C-C bonds.

**What to do:** check the integrated electron count in the log before you trust a cube; raise the margin for
diffuse densities; use 0.05 Å or finer for critical points and basins.

## Maps with a CIF take much longer

Adding a CIF to *Maps of the density* computes the maps in the crystal (with its periodicity), which costs about
30 times as much as the molecule on its own. That is expected. Leave the CIF empty for the isolated molecule.

## A .molden file gives a wrong density

NoSpherA2 reads `.molden` files in the convention ORCA writes. A molden from another program can be misread by
orders of magnitude without a warning. Give the `.gbw` or `.fchk` of that calculation instead.

## A form-factor table is much larger than expected

A table made for a resolution (*Form factors without a reflection file*) covers the full sphere of reflections up to
d_min, which for a partial data set is many times what was measured. When you have the `.hkl` file, use
*Form factors for a refinement* instead: it computes exactly the measured reflections.

## Two runs give surfaces whose files differ

The order of the triangles in surface files (`.obj`, `Hirshfeld_surface.dat`) changes from run to run because they
are computed in parallel. The surfaces are the same; compare sorted tables, not files.
