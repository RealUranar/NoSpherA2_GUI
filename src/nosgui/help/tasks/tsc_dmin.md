## Where the molecule comes from

With **Density from** *Calculate it now (DUSK)* or a SALTED model, the molecule is taken from the CIF and rebuilt
on every Run, as in *Form factors for a refinement* ([how](help:sources)): after each refinement cycle press Run
again for a table at the new positions.

## Using the results

The table covers every reflection to the resolution you gave, written next to the CIF; its summary opens under
**Results** ([how to read it](help:view-tsc)). Use it in Olex2 like a table from *Form factors for a refinement*.
For 3D electron-diffraction data tick **Electron diffraction** (advanced): the table then holds electron scattering factors, and NoSpherA2 builds it for every reflection down to d_min/2 - 0.001 Å: about eight times as many reflections, and the index range is ignored.
For a twinned crystal give the **Twin laws** (advanced), nine numbers per law, the 3x3 matrix row by row, which NoSpherA2 applies as h' = M h (each row times h k l): the
table then also holds the reflections each law turns the generated ones into, which can lie outside the sphere or
the index range.

## Common problems

- **The table is huge**: a resolution makes the full sphere of reflections, about twice what a complete data set
  needs and many times a partial one; finer resolutions grow quickly. When you have the `.hkl`, use
  *Form factors for a refinement*.
- **The CIF does not match the wavefunction**: see [this entry](help:problems#the-cif-does-not-match-the-wavefunction).
- **d_min too large**: the table then lacks the reflections beyond it; give a d_min at or below that of your data.
