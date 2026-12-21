## Where the files come from

The settings file is a short text file of keywords and values (basis set, the lambda steps, ...); **Edit…** next to
it opens an editor for it, and the example has one to start from. No wavefunction file is needed: the fit computes
its own from the basis set named there, for the molecule of the CIF.

Two more files are needed only when the settings ask for them: **Grown molecule** (an .xyz file of the complete
molecule) when *Grown molecule* is ticked, and **Solvent mask** (a .fab file) when *Solvent mask* is ticked. Without
the file the fit stops at once and says which one is missing.

## Using the results

The **XCW monitor** opens under **Results** as soon as the fit starts and fills in while it runs: the goodness of fit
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
