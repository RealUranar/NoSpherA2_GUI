## Where the files come from

With a CIF open in the 3D view, the line above this task offers **Make asu.xyz and pack.xyz**: it writes the
molecule and the molecules within 4 Å of it from the crystal shown and fills both inputs
([crystal tools](help:crystal)). Olex2 exports the same two files.

**Electrostatic potential from** says where the density for the potential comes from: *A wavefunction file* (optional)
or *Predict the density with a SALTED model*. With the model the potential is calculated from the density it predicts
for the molecule's `.xyz` file, in seconds and without a wavefunction; the model must know every element of the molecule
([where the density comes from](help:sources)).

## Using the results

The d_norm surface is drawn in the 3D view (red spots: contacts shorter than the van der Waals radii); tick the other
surfaces (d_i, d_e, the ESP) in the Project tree. The fingerprint plot opens under **Results**
([how to read it](help:view-fingerprint)).

## Common problems

- **Two runs give different files**: the triangle order changes between runs; the surfaces are the same.
- **No ESP surface**: the ESP needs a wavefunction of the molecule or a SALTED model; without either only the distance
  surfaces are made.
- **The fingerprint is grainy**: use a grid spacing of 0.1-0.2 Å.
