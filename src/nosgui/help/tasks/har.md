## In short

A complete Hirshfeld atom refinement from one CIF. Each round calculates the molecule's density at the current
positions, makes the form factors from it and lets Olex2 refine the structure against them. The rounds repeat until
the atoms stay where they are, usually after 4 to 8. Every step is a job of its own in the job list.

## What it needs

- **Olex2 on this computer**, revision 7982 or newer. The line at the bottom right names the Olex2 in use; click it
  to see all installations, choose another one or add a folder. An installation that cannot be used says why.
- **A CIF with the refinement inside**: the `.res` and the `.hkl`, as SHELXL and Olex2 write them. Your CIF is only
  read; everything is written to a new folder beside it, `<name>_har`.
- X-ray data of one ordered molecule or several. Disorder, twins and data on F need Olex2 itself.

## The molecule's surroundings

The molecule is calculated in water (C-PCM), which polarises it roughly as the crystal does. A published benchmark found a
solvent better than vacuum for almost all of its small polar molecules; see [Where the density comes from](help:sources).
Change it under **Surroundings** in step 1; *Vacuum (none)* is faster.

## The partitioning

**Partitioning** (advanced) shares the molecule's density out among the atoms. *EMBIS* is the default, as in Olex2;
*Hirshfeld* gives the method its name. Do not mix schemes when you compare structures.

## Hydrogen atoms

**Positions.** *Riding* first moves hydrogen atoms that ride in the CIF to the distances neutron diffraction finds,
then keeps them riding. *Riding, distances refined* lets each group's X-H distance refine. *Free* refines x, y and z.

**Displacements.** *Riding* keeps what the CIF's model does. *Isotropic* and *Anisotropic* refine one or six
numbers per hydrogen atom. *Anisotropic, with RIGU for each group* adds one rigid-bond restraint for every parent
atom together with its own hydrogen atoms: a CH3 group is one restraint over four atoms, a CH2 group over three.

Riding is safe with any data. Try free positions with isotropic displacements when the data are good, and compare.

## Using the results

`<name>_har.log` lists R1, wR2 and the largest shift of every round; it opens under **Results**. The first line to
read is the one in step 4: *Converged after 5 cycles*, with R1 before and after. `<name>_har.res` opens in Olex2 with
its `.hkl` and form-factor table (`.tscb`) beside it, to go on from there; `<name>_har.cif` is the CIF of the result.

The first round uses the weighting scheme of the CIF, every later one the scheme Olex2 suggested after the round before,
as Olex2 does by default. So wR2 is not comparable with the CIF's number for number; R1 is.

The R1 it starts from is that of the CIF's model with ordinary, spherical atoms. A HAR usually lowers it and
flattens the residual density at the bonds.

## Is the refinement sound?

**What to look at** opens by itself under **Results** when the run ends (later: **Show** beside `<name>_har.log`). It sets
the refined model beside the one you started from, with the atoms that stand out:
[Is a refinement sound?](help:view-refinement) explains every line.

## Common problems

- **NOT converged**: the atoms still moved after the largest number of rounds. Raise that number (advanced), or look
  in the log at which atom moves: often a hydrogen atom refined freely against data that cannot place it.
- **The refinement diverged**: R1 rose by more than 10 points in one round. The model of the round before is kept.
  Use riding hydrogen atoms.
- **The task cannot be started, "needs Olex2, revision 7982"**: the released Olex2 1.5 may be older. Update Olex2, or
  add the folder of a newer one (File › *NoSpherA2 and Olex2 installations…*).
- **Heavy atoms, large molecules**: each round is a full quantum-chemical calculation. Take the density from a SALTED
  model when one covers your elements.
