# Reading an SCF convergence plot

Opened by **Show** on the line *Wavefunction calculated with DUSK (…)*. It plots every iteration of the
self-consistent field (SCF) calculation that DUSK ran for your molecule, on a logarithmic axis.

## The two curves

- **|ΔE|** (solid): how much the total energy changed from the previous iteration, in Eh.
- **‖FDS−SDF‖** (dashed): the DIIS error, how far the orbitals are from being self-consistent.

Both should fall by orders of magnitude and keep falling. Hover over a point for its iteration and values.

## What "converged" means

When the SCF stops because the error became small enough, the plot marks the last iteration with a green ring and the
word *converged*, and the log ends with `converged in N iterations`. The wavefunction is then a solution of the SCF
equations and the files after it can be used.

## If it did not converge

There is no ring. The curves stay flat or wander, and the log ends with `NOT converged`. A wavefunction from such a
run is not a solution, so do not trust form factors, maps or charges made from it. Then:

- Check charge and multiplicity.
- Try Hartree-Fock or a smaller basis set first, then the method you want.

See also [DUSK](help:dusk).
