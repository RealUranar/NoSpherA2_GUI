# Reading interaction energies

Made by *Interaction energies between molecules*. The energies are built from fitted densities: good for ranking
contacts, not a replacement for a high-level dimer calculation.

## Every pair in a crystal

One row per neighbour of the reference molecule, strongest first:

- **Partner**: the symmetry operation that makes the neighbour; **Cell shift** the whole cells it is moved by.
- **Distance** between the two molecules' centres (Å).
- **Electrostatic**, **Polarisation**, **Dispersion**, **Repulsion**, **Exchange** and their **Total** (kJ/mol by
  default; switch the unit). Negative holds the pair together. The bars show the totals.

Selecting a pair centres the 3D view between the two molecules. The pairs with the most negative totals are the
contacts that hold the crystal together; look at them with hydrogen bonds switched on ([crystal tools](help:crystal)).

**Lattice energy** (above the table): the sum over all pairs within the radius, halved because each pair is shared,
per molecule, with its parts. It is there when the job file has a `lattice <radius>` line.

## Two molecules

The energy terms of the pair, and **By atom pair**: which atoms of A and B contribute most.
