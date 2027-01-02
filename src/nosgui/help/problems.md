# When something goes wrong

When a job fails, the red message above the 3D view gives NoSpherA2's own reason; **What does this mean?** opens
the entry below that matches it, **Show details** the end of the log. Step 4 of the task says the same, with
**Show log**. NoSpherA2 writes into `NoSpherA2.log` in the working folder, and what it does while it computes maps into
`NoSpherA2_cube.log` beside it; the Log tab shows both.

Run stays disabled while something is missing: the line next to it says what.

## The library was not found

**You see:** "The NoSpherA2 library was not found" (or "… is not a NoSpherA2 library"), and Run stays disabled.
Or a run fails with "… could not be loaded: a file it needs, such as libiomp5md, is missing beside it": copy the whole
folder of the library, not only the library itself.

**Do:** **File › Locate NoSpherA2 library…** and pick `NoSpherA2.dll` (Windows), `libNoSpherA2.so` (Linux) or
`libNoSpherA2.dylib` (macOS) of your installation. It is remembered. Opening and looking at files works without it.

## A file is missing

**You see:** "-wfn: wavefunction does not exist: …", "Could not open …" or "The file … is not there".

**Why:** the file was moved, renamed or deleted after you chose it, or its drive is not connected.

**Do:** choose it again with **Browse…** in step 1. Files of a recent job may have moved since.

## A file is in use

**You see:** "remove: … being used by another process".

**Why:** another program (or a window still reading a large cube) holds the file open, so NoSpherA2 cannot replace it.

**Do:** close the file in the other program, wait a moment and press **Run** again.

## A setting has no value

**You see:** "Option -… needs more values than were given after it".

**Why:** a setting that needs a number or a name was left empty, so the command ended too early.

**Do:** look in step 2 for an empty field (a red line under a setting names it). If all are filled, copy the command
from **Show command** in step 3 and report it: the task built a wrong command.

## Options in the wrong order

**You see:** "No wavefunction specified", or an option seems to be ignored. Usually on the *All options* page with
arguments typed under **Extra**.

**Why:** some NoSpherA2 options do their job the moment they are read; what comes after them is not read.

**Do:** tick the options in the form instead of typing them, so the page puts them in the right order; options
marked *(one-shot)* go last.

## The library does not know an option

**You see:** "Unknown option -…", sometimes with "did you mean …".

**Why:** the NoSpherA2 library is older (or newer) than this window and lacks the feature the task uses.

**Do:** install the library that came with this window, or a newer one, and point **File › Locate NoSpherA2
library…** at it.

## Nothing was computed

**You see:** "Did not understand the task to perform!" in the log.

**Why:** the command selected no job, usually because the library is older than the option the task uses.

**Do:** as for an unknown option: use a current library.

## The CIF does not match the wavefunction

**You see:** "No atom of the CIF lies where the wavefunction or molecule has one" (in the log: "0 asym atoms is
imposible! something is wrong with reading the CIF!"), "More asymmetric unit atoms detected than in the
wavefunction", or a log line saying a CIF atom "was not matching". Before Run, *Ready to run,
but the wavefunction has n atoms, the CIF's asymmetric unit m*; after it, step 4 in orange when the table's
scatterers and the CIF's atoms differ.

**Why:** NoSpherA2 finds each CIF atom in the wavefunction by its position. A calculation at another geometry, of
another molecule, or with the atoms of a different asymmetric unit matches nothing. In *Form factors for disorder and
several molecules* it can also be the **Parts** of a row, when no atom left in the CIF has them.

**Do:** use the CIF of the model the wavefunction was computed for, or recompute the wavefunction at the geometry of
your current CIF. Check that the CIF has an atom loop with fractional coordinates.

## An input file cannot be read

**You see:** "NoSpherA2 stopped with an unhandled error: …", "This usually means one of the input files is
malformed or an option is missing", "The CIF … is missing _cell_length_a …", "No reflections read from …", or
"CIF ends inside an atom loop row, last line: …".

**Do:** open each input in a text editor (or in this window's 3D view): a file cut short, an empty file or the wrong
kind of file under a name that looks right are the usual causes. Export or copy a file cut short again. For DUSK, check the basis set and method names.

## The density has no orbitals

**You see:** "… needs orbitals", or ELF, orbital and RDG maps that are all zero.

**Why:** a fitted or machine-learned density (RI fit, SALTED) has no orbitals. ELF, single orbitals and the reduced
density gradient need them. The Laplacian is still exact; ELI-D is an approximation.

**Do:** use the wavefunction of the quantum-chemical calculation instead of the fitted density. In a task whose
**Density from** is *Predict it with a SALTED model*, the choices that need orbitals are hidden; choose *Calculate it
now (DUSK)* or a wavefunction file to get them back ([where the density comes from](help:sources)).

## The SALTED model does not know an element

**You see:** "The SALTED model does not cover every atom of mol.xyz" (your molecule's name in place of mol).

**Why:** a SALTED model can predict the density only around elements it was trained on; the molecule has at least
one other (a model trained on organic molecules may know H, C, N, O and S, but not Cl).

**Do:** use a model, or a folder of models, that covers every element of the molecule; ask whoever trained it which
elements it knows. Otherwise calculate the density instead (*Density from › Calculate it now (DUSK)*).

## The SALTED model cannot be checked

**You see**, in *Check a SALTED model against my molecule*: "keeps no reference features (ENVW, folded at zeta = 1)".

**Why:** the check compares your atoms with those the model was trained on. A compact model file no longer holds them. It
predicts densities as well as before; only this check is not possible.

**Do:** ask whoever trained the model for the unfolded files, or compare one prediction with a calculated density (*Density
from › Calculate it now (DUSK)*).

## The molecule is not an .xyz file

**You see**, next to Run: "mol.cif is a .cif file; “Molecule” takes .xyz." (or another extension).

**Why:** with *Calculate it now (DUSK)* or *Predict it with a SALTED model*, and in *Check a SALTED model*, the
molecule is read from a plain `.xyz` file: the atoms and their positions in Å, nothing else.

**Do:** write the molecule as `.xyz`. From a CIF: open it, and the DUSK panel writes the complete molecules of the
asymmetric unit as `<name>_dusk.xyz` when it runs; the Hirshfeld-surface task makes `asu.xyz` from an open CIF.
Molecule editors and Olex2 save `.xyz` too. From a wavefunction file you already have, choose
*A wavefunction file* instead: then no molecule is needed.

## DUSK's input file is yours

**You see**, next to Run: "mol_r2scan_def2-svp.toml in the working folder is not one this app wrote, and DUSK's
input would replace it."

**Why:** *Calculate it now (DUSK)* writes DUSK's input as `<molecule>_<method>_<basis>.toml` beside the molecule
(see [where the density comes from](help:sources)). A file of that name
that this window did not write (one you wrote for DUSK yourself) is never overwritten.

**Do:** move or rename your `.toml`, or choose another working folder under Advanced settings.

## This analysis needs the basis set

**You see:** NBO or bond indices (RGBI) refuse a `.wfn` or `.wfx` file ("primitive-only").

**Why:** `.wfn` and `.wfx` keep the orbitals but not the basis set they were built from, and these analyses work in it.

**Do:** use the ORCA `.gbw`, the Gaussian `.fchk` or an ORCA `.molden` of the same calculation.

## A table cannot be relabelled

**You see:** a message about `SCATTERER_IDS` from *Form-factor table tools*.

**Why:** a copy with atom names needs a table that stores atom IDs; tables from old builds do not.

**Do:** make the table again with the current library, then relabel it.

## The calculation did not converge

**You see:** "SCF did not converge", or a localisation that "did not converge". For an XCW fit: "The fit has no result,
its first step did not converge".

With *Density from › Calculate it now (DUSK)* the message reads "the DUSK SCF of mol_r2scan_def2-svp.toml did not converge in
… iterations", and the task itself did not run.

**Do:** check charge and multiplicity first (a task's DUSK starts at charge 0, multiplicity 1, whatever the
molecule is). Then try another basis set, or Hartree-Fock (in the task's method list, or in the DUSK panel). For EQC, an ORCA `.gbw` computed restricted open-shell (ROHF/ROKS) does not converge: compute it unrestricted
(UHF/UKS).

## DUSK has no ECP for a heavy atom

**You see:** "I needs an ECP, which DUSK has only for def2-svp, def2-tzvp", or in the log "DUSK has no file for
basis ..., so the ECP of its atoms beyond Kr is not known".

**Do:** choose def2-SVP or def2-TZVP. If the log says so although you chose one of them, DUSK did not find its basis
files: the folder `basis` beside the NoSpherA2 library (the window points DUSK at it), or the folder named by the
environment variable `DUSK_BASIS_DIR`.

## DUSK refuses the input

**You see**, in the DUSK panel: "18 electrons cannot have multiplicity 2", "def2-svp has no functions for …",
"DUSK refuses Cartesian basis functions", "DUSK does not know the method …", "DUSK does not read …"; or in the log
"… is not read by the DUSK driver", "… not available yet".

**Do:** what the line says: an even electron count needs an odd multiplicity (1, 3, …) and an odd count an even one;
pick a basis set that covers every element; a loaded input file loses the lines DUSK does not read (the panel says
which). Density-fitted correlation (df-mp2, df-ccsd) and ROHF are not in DUSK yet: use mp2, ccsd or UHF.

## The machine-learned potential does not work

**You see** "external forces: …" in the log of a search for a reaction path or transition states.

**Do:** DUSK could not start the program that was chosen under **Search with**, or it ended; the rest of the line is what that program
said. Open *File › Machine-learned potentials…* and press **Test with water**. "torch.cuda.is_available() is False" means that this
Python has no PyTorch for the GPU: set **Runs on** to the processor. An element or a charge the model does not know needs another
model, or *DUSK* under **Search with**. See [Machine-learned potentials](help:potentials).

## The working folder is missing

**You see:** "The working folder does not exist: …".

**Do:** choose an existing folder under **Advanced settings › Working folder** (or on the *All options* page), or
leave it empty to use the folder of the first input.

## The run stopped without a message

**You see:** "NoSpherA2 stopped with code …; the last lines of the log may say why", or the job ended as crashed.

**Do:** open the log (**Show details**) and read its last lines. If it ends without a reason, run the job again
(Jobs tab › **Run again…**); if it fails again, report it with the log.

## Something went wrong inside the program

**You see:** "Something went wrong inside the program. The details are in …crash.log", or the window closed
by itself.

**Do:** send `crash.log` with your report. It lies in the app's data folder (on Windows
`%APPDATA%\AKL\nosgui`) and holds, for every error, the time, the versions and the library in use; on macOS and
Linux a hard crash of the window appends Python's stack there too. The same error repeated within 10 s is written
once, and above 2 MB the older half of the file is dropped. Errors inside a job do not land here: those are in the
job's `NoSpherA2.log`.

## The window does not open

**Do:** check the installation from a terminal: `nosgui --doctor` (or `python -m nosgui --doctor`; in the zip
`NoSpherA2-GUI.cmd --doctor` on Windows, `./nosphera2-gui --doctor` on Linux). It prints the GUI, Python and Qt
versions, whether a Qt window can start, the library with its size and SHA-256 and whether it loads, the basis
folder beside it, whether the library knows `-occ task`, and where the settings and `crash.log` are. A failed
check is written in capitals, and the command then ends with exit code 1. On Linux it also names the libraries
Qt's X11 plugin cannot find and gives the `sudo dnf install` line for them.

## The 3D view cannot start

**What it means:** the computer offers only an old version of OpenGL, the graphics interface the 3D view draws with.
It needs OpenGL 3.2 or newer. This happens in some remote desktops and virtual machines, and without a current
graphics driver.

**Do:** install the driver of the graphics card's maker, or start the program while you sit at the computer. Tasks,
tables and plots work without the 3D view.

## The processor is too old for this build

**You see:** "NoSpherA2 cannot run on this computer: the processor lacks the instruction set (AVX/AVX2)".

**Do:** run on a newer computer, or ask for a build of NoSpherA2 without AVX2.

## Special characters in a file name

**You see:** "NoSpherA2 cannot take this argument (characters outside the ANSI code page)"; next to Run, before the run,
the letters and the path they are in.

**Why:** on Windows NoSpherA2 takes file names in the system's code page; some characters (many accents outside your
language, Greek, Chinese, emoji) do not fit.

**Do:** rename the file or folder, or move it to a folder whose path has plain letters only.

## A result is missing or not drawn

- **"Expected but not made: …"** in step 4: the job ended without writing that file; the log says why.
- **Results disappeared from the 3D view**: they belong to another structure, which you replaced; they come back
  with it, or tick them in the Project tree ([results](help:results#results-belong-to-their-structure)).
- **"… was made for X, not for Y shown now"**: the map belongs to another molecule; **Show X** opens it.
- **"There is no table or plot for …"**: the window has no view for that file; right-click it › *Show in folder*.

## The maps miss electrons or show strange attractors

**Why:** the box cuts off the density beyond **Margin around the molecule**, so diffuse densities (anions, heavy
atoms) lose electrons at its edge. A grid spacing of 0.1 Å is too coarse for QTAIM: it can invent attractors in the
middle of C-C bonds.

**Do:** check the integrated electron count in the log before you trust a cube; raise the margin for diffuse
densities; use 0.05 Å or finer for critical points and basins.

## Maps with a CIF take much longer

A CIF in *Maps of the density* computes the maps in the crystal, about 30 times the cost of the molecule alone. That
is expected. Leave the CIF empty for the isolated molecule.

## A .molden file gives a wrong density

NoSpherA2 reads `.molden` files in ORCA's convention; one from another program can be misread by orders of magnitude
without a warning. Give the `.gbw` or `.fchk` of that calculation instead.

## A form-factor table is much larger than expected

A table for a resolution (*Form factors without a reflection file*) covers the full sphere of reflections to d_min:
about twice what a complete data set needs, many times a partial one. With the `.hkl`, use *Form factors for a
refinement*: it computes exactly the measured reflections.

## Two runs give surfaces whose files differ

The triangle order of surface files (`.obj`, `Hirshfeld_surface.dat`) changes from run to run because they are
computed in parallel. The surfaces are the same; compare sorted tables, not files.
