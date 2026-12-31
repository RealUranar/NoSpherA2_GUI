# Reading critical points

Made by *Critical points and basins* and *Full bonding analysis*. Points where the gradient of the density is zero
(Bader's [QTAIM](term:qtaim)), drawn as small spheres in 3D; while they are shown the molecule is drawn as thin sticks
so none hides. Black lines are the [bond paths](term:bond-path): they run from each bond critical point to the two
atoms it links.

## The line above the table

*n nuclear, b bond, r ring, c cage* and the Poincaré-Hopf check n − b + r − c. For a molecule it must be 1; if not,
points are missing (use a finer grid) or the structure is a crystal, where the sum is 0. A heavy atom with a core
potential (ECP) has no density maximum at its nucleus, so its nuclear point is missing on any grid. The line names such atoms and
says whether the sum is 1 with them counted.

## The table

- **Kind**: nuclear (on an atom), bond (on the path between two bonded atoms), ring (inside a ring), cage. **Show**
  limits the table to one kind.
- **Density ρ** (e/bohr³) at the point: larger for stronger bonds.
- **Laplacian ∇²ρ** (e/bohr⁵): negative where density is concentrated (shared, covalent bonds), positive where it is
  depleted (ionic bonds, hydrogen bonds, van der Waals contacts).
- **[Ellipticity](term:ellipticity)**: near 0 for single and triple bonds, larger for double bonds and strained rings.
- **[Bond path](term:bond-path)** length against the straight distance: longer when the bond is bent. *not to the nucleus*: the path stops
  beside an atom with a core potential, so its length is too short to compare.

### Energy densities

A run of **Critical points only** on a wavefunction with orbitals adds, for every point (hartree/bohr³):

- **Kinetic G**: positive everywhere; larger where the electron density changes quickly.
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
(hartree/bohr³), |V|/G, H/ρ, at a bond point the bond energy estimate E = V/2 in hartree and kJ/mol, and the other
values NoSpherA2 wrote for the point. The point's row is selected in the critical
points table if that is open. Clicking empty space takes the card away, and so does the next result. A log without a results JSON gives fewer
values (kind, position, ρ and ∇²ρ).

In **Display**, *nuclear critical points too* shows or hides the points on the nuclei.

## Bond paths

NoSpherA2 follows the density uphill from each bond critical point to the two atoms, and the 3D view draws that curve
as a black line (white on the dark background). While the lines are shown, the straight sticks of the molecule are
see-through: a line that leaves its stick is a bent bond, as in a three-membered ring. A stick without a line is a
bond guessed from the distance that the density does not have; a line without a stick is a contact, such as a
hydrogen bond.

**bond paths** in **Display** shows or hides the lines. It is grey for results of an earlier NoSpherA2, which did not
save the curves: run the analysis again.

A line can end beside an atom. A heavy atom with a core potential has no density maximum at its nucleus, so the line
stops in the shell around it, and the card gives the distance. A line that ends between atoms has reached a non-nuclear
attractor.
