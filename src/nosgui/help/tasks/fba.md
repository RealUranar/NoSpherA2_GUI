## Using the results

Critical points in 3D and one entry per table under **Results**: QTAIM and ELI-D basins, natural bond orbitals,
bond indices, the charges of five partitions, the Laplacian along each bond. How to read them:
[basins](help:view-basins), [critical points](help:view-critical-points), [NBO](help:view-nbo),
[bond indices](help:view-bond-indices), [rings](help:view-rings), [potential and field](help:view-fields), [charges](help:view-charges), [Laplacian along bonds](help:view-bond-profile).

## Common problems

- **The run stops** when one part fails (e.g. the orbital localisation of some metal complexes): run the separate
  tasks instead.
- **It takes long**: the time grows steeply with atoms and basis functions; use the separate tasks for large
  molecules.
- **A `.wfn` or `.wfx` cannot be used**: NBO and bond indices need the basis set; give the `.gbw`, `.fchk` or `.molden`.
