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

### Energy densities

A run of **Critical points only** on a wavefunction with orbitals adds, for every point (hartree/bohr³):

- **Kinetic G**: always positive; large where electrons are squeezed, as in closed-shell contacts.
- **Potential V**: always negative; the more negative, the more the electrons are held at the point.
- **Total H** = G + V: negative at a bond point means covalent character; positive means a closed-shell contact
  (ionic, hydrogen bond, van der Waals).
- **|V|/G**: above 2 a covalent (shared) bond, below 1 a closed-shell contact, in between partly covalent.
- **H/ρ**: the total energy density per electron; the more negative, the more covalent.
- **Bond energy estimate** (bond points only, kJ/mol): Espinosa's E = V/2. It was fitted to hydrogen bonds and is
  meant for those and other weak contacts; for covalent bonds it is far too large and only useful to compare like
  with like.

Files of an earlier NoSpherA2, and logs of the basin analyses, have no energy densities: the columns are then left
out.

Selecting a row lights up its atoms, centres the view on the point and marks it with a blue shell.

## Clicking a point in 3D

Click a critical point in the 3D view to see all its values on a card in the upper right corner: its kind in words
with the signature, the bonded atoms and bond path (or the nearest atoms), the position in Å, ρ, ∇²ρ, the three
Hessian eigenvalues, the ellipticity and, where the file has them, the energy densities G, V and H = G + V
(hartree/bohr³), |V|/G, H/ρ, at a bond point the bond energy estimate E = V/2 in hartree and kJ/mol, and every other
value NoSpherA2 wrote for the point. The point's row is selected in the critical
points table if that is open. Clicking empty space takes the card away. A log without a results JSON gives fewer
values (kind, position, ρ and ∇²ρ).

In **Display**, *nuclear critical points too* shows or hides the points on the nuclei.
