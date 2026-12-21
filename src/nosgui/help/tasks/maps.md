## Using the results

Each map is a cube next to the wavefunction (`epoxide_rho.cube` for the density). The density is drawn at once
(coloured by the ESP when both were made); tick the others in the Project tree. **Adjust the look** in step 4 opens
the map's isovalue, colours and slice in the **Display** tab: for the density 0.05 e/bohr³ is a good start, smaller
values give larger surfaces. For a picture see [making figures](help:figures). Cubes open in other programs too
(VMD, Avogadro, VESTA and others read the cube format).

## Common problems

- **Files are large and slow**: halve the grid spacing and the file grows eight times. Use 0.2-0.5 Å to look
  (*Fast preview*), 0.1 Å for figures.
- **Electrons are missing at the edge**: for anions and heavy atoms raise **Margin around the molecule**.
- **With a CIF it takes much longer**: maps in the crystal cost about 30 times as much as for the molecule alone.
- **The potential of a predicted density of a large molecule takes long**: set **Potential: exact only within** (16
  bohr is a good start). Atoms further from a grid point then count only as their net charge; the file names stay
  the same. Only offered for a SALTED density.
- **ELF, orbitals or RDG are all zero**: the wavefunction is a fitted density without orbitals
  ([why](help:problems#the-density-has-no-orbitals)).
