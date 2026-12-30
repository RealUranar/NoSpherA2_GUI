# Reading QTAIM and ELI-D basins

Made by *Critical points and basins* and *Full bonding analysis*. Buttons above the table switch between the parts.

## QTAIM atoms

Bader's atoms in molecules ([QTAIM](term:qtaim)): space is cut along the surfaces where the density's gradient has no
flux, one basin per nucleus.

- **Electrons** and **Charge** (e): the electrons inside the atom's basin and the nuclear charge minus them.
  QTAIM charges are usually larger than Hirshfeld charges of the same atom.
- **Volume** (Å³): out to the density cut-off of the run.
- **[Localisation index](term:localisation-index)** (LI): electrons that stay on this atom.
- **Delocalisation index** (DI): half the electrons this atom shares with all others; about 1 per single bond.

With core potentials (ECPs) the line above the table names the core electrons they replace: they are counted in **Electrons** and
not in LI and DI, and not in the ELI-D basins.

**Colour atoms by QTAIM charge** colours the molecule (red negative, blue positive); selecting rows lights up atoms.

## Delocalisation

δ(A,B), the [delocalisation index](term:delocalisation-index) between pairs of atoms: the number of electron pairs
they share. About 1 for a C–C single bond, about 2 for a double bond, less for polar bonds and much less between
molecules. The matrix shows all pairs at once (darker is more); click a cell or a row to light up both atoms.

## ELI-D basins

Kohout's electron localisability indicator ([ELI-D](term:eli-d)): one basin per core shell, bond and lone pair.

- **Electrons** in the basin: about 2 for a single bond or a lone pair, more for a multiple bond; the total row adds
  up to the electrons of the molecule.
- **Volume** and **ELI-D at attractor** (how localised the pair is).
- With *Split each basin into atoms and orbitals*: select a basin to see which atoms (QTAIM) and which localised
  orbitals its electrons come from (the smallest contributors are summed up as *(rest)*). A bond basin split 50 / 50 between its atoms is non-polar.
- Selecting a row centres the 3D view on the basin's attractor.

**ELI-D by spin** (open shells only): the same per spin, with the unpaired electrons of each basin.
