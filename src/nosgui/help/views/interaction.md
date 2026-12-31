# Reading interaction energies

Made by *Interaction energies between molecules*. The energies are built from fitted densities: good for ranking
contacts, not a replacement for a high-level dimer calculation.

## Every pair in a crystal

One row per neighbour of the reference molecule, strongest first:

- **Partner**: the symmetry operation that makes the neighbour; **Cell shift** the whole cells it is moved by.
- **Distance** between the two molecules' centres (Å).
- **Total** of the parts **Electrostatic**, **Polarisation**, **Dispersion**, **Repulsion** and **Exchange** (kJ/mol by
  default; switch the unit). Negative holds the pair together. The bars show the totals.

Selecting a pair centres the 3D view between the two molecules. The pairs with the most negative totals are the
contacts that hold the crystal together; look at them with hydrogen bonds switched on ([crystal tools](help:crystal)).

**Lattice energy** (above the table): the sum over all pairs within the radius, halved because each pair is shared,
per molecule, with its parts. It is there when the job file has a `lattice <radius>` line.

## Energy framework

Tick **Show energy framework** to draw the table in 3D: one cylinder from the centre of the reference molecule to
the centre of each neighbour, as thick as the pair's energy is large. The strong contacts, and the directions in
which the crystal is held, stand out at a glance.

- **Energy**: what the cylinders show. *Total* is blue, with pairs that repel (a total above zero) in yellow;
  *Electrostatic* is red; *Dispersion* is green.
- **Thickness**: the scale of the radii. The line at the bottom of the 3D view gives it, e.g. *radius 0.1 Å per
  10 kJ/mol*.
- **Leave out pairs weaker than**: a cut-off in kJ/mol (either sign), to clear away the weak contacts.

Selecting a row marks its cylinder with a shell in the selection colour. The cylinders start at the reference
molecule only, not between the neighbours as in a full energy framework, and a pair that stands for two neighbours
(**Neighbours** 2) is drawn once, for the one in the table. To see them among the neighbours, show a cluster or packed cells in the [crystal tools](help:crystal).
The framework is gone when the table is closed. A picture exported with **Embed session** keeps it; the scene
remembered for the structure's file does not.

## Two molecules

The energy terms of the pair, and **By atom pair**: which atoms of A and B contribute most.
