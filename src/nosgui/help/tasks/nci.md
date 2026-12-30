## Using the results

With a wavefunction: the reduced-density-gradient surface, coloured by the signed density (blue attractive, green
weak, red repulsive). With two `.xyz` files: the interaction surface between them, in the same colours, plus the
points of the scatter plot (signed density against gradient), which opens under **Results** ([how to read it](help:view-table)), and a
Python script that draws it. Each
patch between the molecules is one contact: a small blue disc is a hydrogen bond, broad green sheets are van der
Waals contacts.

## Common problems

- **The second molecule is not drawn** (two-file method): the 3D view shows the atoms of the first file only; the patches
  lie towards those of the second.
- **Patches inside one molecule are missing** (two-file method): only interactions between the two files are shown.
- **Patchy or holed surfaces**: the grid is coarse; use a finer grid spacing.
- **The quick method is a model**: it uses free-atom densities. For numbers on a contact use *Critical points and
  basins* or *Interaction energies*.
