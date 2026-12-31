## Using the results

The critical points are drawn in the 3D view; while they are shown the molecule is drawn thin so none hides. Black lines are the [bond paths](term:bond-path). The
critical-point table, the QTAIM table (charges, volumes, localisation and delocalisation indices) and the ELI-D table
(populations of cores, bonds and lone pairs) open under **Results**. How to read them:
[critical points](help:view-critical-points), [QTAIM and ELI-D basins](help:view-basins).

## Common problems

- **Strange attractors in the middle of bonds**: the grid is too coarse. Keep the grid spacing at 0.05 Å or finer.
- **ELI-D from a fitted density** (RI or SALTED) is only an approximation, because such a density has no orbitals.
- **Poincaré-Hopf is not 1**: points are missing; use a finer grid or *High accuracy*. If the line above
  the table names a heavy atom without a density maximum, nothing is missing: its core is replaced by a core potential.
