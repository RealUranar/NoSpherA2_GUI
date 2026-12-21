## In short

The reference case: CIF + `.hkl` + the molecule as `.xyz` in, a table of plain spherical atoms (the
independent atom model, IAM) out. No wavefunction is computed, so it takes seconds. Try the example first.

## What it is for

- **A baseline**: compare a Hirshfeld atom refinement against the spherical-atom table of the same data.
- **A check before an expensive step**: if the CIF and the `.hkl` work here, they fit together; run
  *Form factors for a refinement* with a wavefunction afterwards.

## About the `.xyz`

NoSpherA2 takes the atoms from the `.xyz` file, not from the CIF, and stops with "No xyz specified" without it,
although no wavefunction is involved. Write it from the same model as the CIF (the molecule, at the CIF's
positions); [DUSK](help:dusk) and other tasks produce such files too.

## Using the results

The table (`experimental.tscb`, or `.tsc` as text) is written next to the CIF and summarised under **Results**
([how to read it](help:view-tsc)). Both table formats work here. Use it in Olex2 like any other table. For 3D
electron-diffraction data tick **Electron diffraction** (advanced): the table then holds electron scattering
factors. For a twinned crystal give the **Twin laws** (advanced), nine numbers per law, the 3x3
matrix row by row, which NoSpherA2 applies as h' = M h (each row times h k l): the table then also holds the reflections each law turns yours into.

## Common problems

- **"No xyz specified" or "xyz doesn't exist"**: choose the molecule file.
- **Atoms that do not match the model**: the `.xyz` and the CIF must describe the same molecule.
