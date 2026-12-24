## In short

The refinement of [Refine with aspherical form factors](task:har), several times on the same CIF. The first one uses the
settings of step 1; each of the others changes **one** of them: the method, the basis set, the surroundings, the
spin state or the partitioning. A table at the end sets R1, wR2, the residual density and the X–H distances side by side.

## What it needs

The same as [the refinement itself](task:har): Olex2 on this computer, and a CIF with its `.res` and `.hkl` inside.

**Time.** Every ticked setting is a complete refinement of 4 to 8 rounds. Ten settings on a molecule of 50 atoms can take
a day. Begin with two or three; the job list shows which one is running.

## Choosing what to compare

- **Methods and basis sets** are the usual question. Tick one method and one larger basis set first.
- **Surroundings**: the first one is in water; vacuum beside it shows how much the neighbours in the crystal matter for this
  molecule.
- **Multiplicities** (advanced) compare the spin states of a metal complex: which one describes the data best? Set the most
  likely one in step 1. An impossible one, for example 2 for an even number of electrons, becomes a line that says *failed*.
- **Partitionings** share the same density out among the atoms in different ways.

Settings are changed one at a time, not in all combinations. To see the effect of a basis set together with another
method, choose that method in step 1 and run again.

**Hydrogen positions** are *Riding, distances refined* here, not *Riding* as in the single refinement: riding atoms stay at
standard distances whatever the density, so there would be nothing to compare.

## Using the results

The table opens under **Results** ([what the columns mean](help:view-refinement)). Every setting keeps its own files,
numbered in the table's order: `<name>_compare_01_…_har.cif`, `.res`, `.hkl`, `.tscb` and `.log`. **Show** beside a
`.log` opens *What to look at* for that model. `<name>_compare.log` is the table as text, for a report.

All refinements start from the CIF's model and keep one weighting scheme, the one the first ended with. The numbers of
a single refinement can therefore differ a little from those here.

## Common problems

- **"failed" in a line**: that setting did not work, for example because the basis set has no functions for an element.
  The others are not affected. When the first one fails, the run ends, because the others need its weights.
- **"not converged"**: do not compare that line. Raise the largest number of rounds (advanced).
- **Cancelled**: the settings that were finished are kept, and so is the table with them.
