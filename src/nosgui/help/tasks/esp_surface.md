## Using the results

The surface is drawn in the 3D view, coloured by the potential: the regions a positive charge is attracted to (lone
pairs, anions) stand out against those it is repelled from. Compare molecules only on the same colour range. The
`.obj` file opens in other 3D programs too.

## Common problems

- **The surface looks faceted**: the grid is coarse; use 0.1 Å for figures.
- **Two runs give different files**: the triangle order changes between runs; the surfaces are the same.
- **No surface for a very low density on an anion**: raise **Margin around the molecule**.
- **A predicted density of a protein takes long**: set **Potential: exact only within** (16 bohr is a good start).
  Atoms further from a triangle then count only as their net charge, which changes the colours very little. Only
  offered for a SALTED density.
