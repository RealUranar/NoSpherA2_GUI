## Where the files come from

The settings file is a short text file of keywords and values (basis set, the lambda steps, ...); **Edit…** next to
it opens an editor for it, and the example has one to start from. No wavefunction file is needed: the fit computes
its own from the basis set named there, for the molecule of the CIF.

Three more files are needed only when the settings ask for them, and their slots appear only then: **Grown
molecule** (an .xyz file of the complete molecule) when *Grown molecule* is ticked, **Solvent mask** (a .fab file)
when *Solvent mask* is ticked, and **Start wavefunction** (an .fchk) when *Restart from a wavefunction* is ticked.
Run stays off until the file is chosen.

A **grown molecule** keeps the crystal symmetry it has: the density, the orbitals and the form factors of equivalent
atoms stay equivalent during the fit. Older NoSpherA2 versions did not do this, so a fit of a grown molecule
can now give somewhat other numbers. Untick *Keep the crystal symmetry of the grown molecule* in the settings
only to compare with such a fit.

**Unrestricted (UHF)** with multiplicity 1 starts, in newer NoSpherA2 versions, from slightly different alpha and beta orbitals (a
*Broken-symmetry angle* of 5 degrees, under Advanced settings), so that the fit can reach a solution in which they
stay different. Set the angle to 0 for the plain start.

## Going on with a scan, or restarting it

*Restart from a wavefunction* (under Performance and restart in the settings) starts the first lambda from orbitals
you choose instead of a fresh guess. Choose them as **Start wavefunction**: an .fchk of this molecule in the
settings' basis set, usually `NA2_<lambda>.fchk` of an earlier scan. NoSpherA2 reads the start orbitals only from
`NA2_<first lambda>.fchk` in the working folder, so the app copies your file there when the run starts; a file of
that name from an earlier run is kept as `earlier_NA2_<lambda>_1.fchk`, and if the run fails the copy is removed and
that file comes back. To go on with a scan that stopped after lambda 0.94, choose its `NA2_0940000.fchk` and set
*First lambda* to 0.94 (that step is computed again, in a few iterations) or 0.95. Before Run the app checks that the
file holds orbitals in spherical functions, that its atoms are the fit's atoms in the fit's order, and that it has as
many basis functions as the basis set gives; NoSpherA2 itself would take the orbitals of another molecule in the same
basis without a word.

## What is fitted

Usually the fit changes the orbitals. **What is fitted** offers two narrower fits for a closed-shell molecule (`rhf`,
multiplicity 1 in the settings); both keep the Hartree-Fock orbitals of lambda 0 fixed:

- **The CI weights of an active space (CASCI)**: each lambda step changes only the weights of the configurations of
  the active space (**Active orbitals**, **Active electrons**; 2 and 2 is the smallest, e.g. a stretched bond). The
  monitor gets a **CASCI** tab with the weights and natural occupations against lambda.
- **The population of an excited state**: fits one number, how much of the chosen excited singlet state is mixed into
  the ground state. There is no lambda scan: the run writes one set of files, `NA2_0000000`, and the monitor shows the
  population, its energy and the fit.

Under the advanced settings, **Atom shares from** a density fit (RI) divides the density among the atoms differently
from the usual Hirshfeld weights, and **Build the Fock matrix from the change of the density** can save time on large
molecules. Both are for the orbital fit only.

## Using the results

The **XCW monitor** opens under **Results** as soon as the fit starts and fills in while it runs, with the time
left once three steps after the first have finished (beside the progress bar, in this task and in the monitor's
sentence; it counts down while a step runs): the goodness of fit
against lambda, the energy each step costs, the R factors, the running step's SCF and, with **Write F_obs and F_calc
of every step**, each reflection ([how to read it](help:view-xcw)). NoSpherA2 itself has no target and runs every
planned step; tick **Stop when the target is reached** beside the target GooF, or press **Stop after this step**, to
end the scan there. The job then counts as finished with a note saying where it stopped; the completed steps keep
their files, the step running then has none. Each lambda step writes a table (`NA2_<lambda>.tscb`) and its
wavefunction; the Project tree holds each step's files under one node, "λ = 0.01" with its GooF. Click the step you
want to keep: the monitor draws its density, or its change against lambda 0, in the 3D view, opens its table for
Olex2, or carries its wavefunction to another task (**What next?** there; the buttons in step 4 carry the last
step's). **Export…** on the monitor saves the lambda table as CSV and the graphs as pictures.

## Common problems

- **It is slow**: Low accuracy checks quickly that everything runs; Normal is for results.
- **Results differ slightly between computers**: with and without a graphics card the numbers differ far below the
  experimental uncertainty. Tick **Do not use the graphics card** when you need to compare runs exactly.
- **A step does not converge**: NoSpherA2 retries it with half the step, down to 1/128 of it, and the monitor lists
  each retry; if even that fails the scan stops there and the steps before it are kept. Smaller steps or more SCF
  iterations (`max_iter` in the settings) help.
- **The GooF never reaches the target**: usual when the model (displacement parameters, extinction, absorption) or
  the standard uncertainties are not good enough; push lambda no further than the energy cost allows.
- **The CIF does not match**: the molecule is taken from the CIF, so its atoms and displacement parameters must be
  complete and sensible.
