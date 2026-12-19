## Where the files come from

With a CIF open in the 3D view, the line above this task offers **Make asu.xyz and pack.xyz**: it writes the
molecule and the molecules within 4 Å of it from the crystal shown and fills both inputs
([crystal tools](help:crystal)). Olex2 exports the same two files.

## Using the results

The d_norm surface is drawn in the 3D view (red spots: contacts shorter than the van der Waals radii); tick the other
surfaces (d_i, d_e, the ESP) in the Project tree. The fingerprint plot opens under **Results**
([how to read it](help:view-fingerprint)).

## Common problems

- **Two runs give different files**: the triangle order changes between runs; the surfaces are the same.
- **No ESP surface**: the ESP needs a wavefunction of the molecule; without one only the distance surfaces are made.
- **The fingerprint is grainy**: use a grid spacing of 0.1-0.2 Å.
