# Reading critical points

Made by *Critical points and basins* and *Full bonding analysis*. Points where the gradient of the density is zero
(Bader's [QTAIM](term:qtaim)), drawn as small spheres in 3D; while they are shown the molecule is drawn as thin sticks
so none hides.

## The line above the table

*n nuclear, b bond, r ring, c cage* and the Poincaré-Hopf check n − b + r − c. For a molecule it must be 1; if not,
points are missing (use a finer grid) or the structure is a crystal, where the sum is 0.

## The table

- **Kind**: nuclear (on an atom), bond (on the path between two bonded atoms), ring (inside a ring), cage. **Show**
  limits the table to one kind.
- **Density ρ** (e/bohr³) at the point: larger for stronger bonds.
- **Laplacian ∇²ρ** (e/bohr⁵): negative where density is concentrated (shared, covalent bonds), positive where it is
  depleted (ionic bonds, hydrogen bonds, van der Waals contacts).
- **[Ellipticity](term:ellipticity)**: near 0 for single and triple bonds, larger for double bonds and strained rings.
- **[Bond path](term:bond-path)** length against the straight distance: longer when the bond is bent.

Selecting a row lights up its atoms and centres the view on the point. In **Display**, *nuclear critical points too*
shows or hides the points on the nuclei.
