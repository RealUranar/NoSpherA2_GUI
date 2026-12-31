## Using the results

Each map is a cube next to the wavefunction (`epoxide_rho.cube` for the density). The density is drawn at once
(coloured by the ESP when both were made); tick the others in the Project tree. **Adjust the look** in step 4 opens
the map's isovalue, colours and slice in the **Display** tab: for the density 0.05 e/bohr³ is a good start, smaller
values give larger surfaces. For a picture see [making figures](help:figures). Cubes open in other programs too
(VMD, Avogadro, VESTA and others read the cube format).

## Energy densities and LOL

Four maps say how the electrons are held, not only where they are. They need orbitals.

- **Kinetic energy density G** (`_ked`, hartree/bohr³): always positive; high in the cores and where electrons are
  squeezed between closed shells.
- **Potential energy density V** (`_ped`): always negative; most negative in the cores and in covalent bonds.
- **Total energy density H** = G + V (`_ted`): negative where holding wins. A negative H at a bond
  [critical point](term:critical-point) means covalent character, a positive one a closed-shell contact (ionic,
  hydrogen bond, van der Waals). The surface drawn first is H = −0.1: the covalent bonding regions.
- **LOL**, the localised orbital locator (`_lol`): between 0 and 1 like [ELF](term:elf), with sharper features.
  Above 0.5 the electrons are localised (bonds, lone pairs, cores); 0.5 is the uniform electron gas. For an
  open-shell wavefunction it is the closed-shell formula on the total density, not a spin-resolved LOL.

The numbers at the bond critical points themselves (G, V, H, |V|/G and a bond energy estimate) are in the table of
*Critical points and basins* ([how to read them](help:view-critical-points)).

## Common problems

- **Files are large and slow**: halve the grid spacing and the file grows eight times. Use 0.2-0.5 Å to look
  (*Fast preview*), 0.1 Å for figures.
- **Electrons are missing at the edge**: for anions and heavy atoms raise **Margin around the molecule**.
- **With a CIF it takes much longer**: maps in the crystal cost about 30 times as much as for the molecule alone.
- **Sharp spots at the nuclei of heavy atoms in the deformation density**: the calculation used core potentials (ECPs). NoSpherA2
  adds the missing core electrons from tabulated free atoms, which is not exact right at the nucleus. The bonds and the space
  between the atoms can be read; use an all-electron calculation for the cores.
- **With a CIF the surface is cut open**: the map then covers one unit cell, and a molecule that reaches over a cell
  face is cut there; the rest of it is on the other side of the cell.
- **Which orbital is which in an open shell**: the alpha orbitals come first, then the beta ones. With 49 of each,
  number 50 is beta 1. With more alpha than beta electrons the unpaired electron is in the highest occupied alpha
  orbital. Step 4 names each map, such as *Orbital 54 (beta 5)*; the number in the file name counts from 0 (`_MO_53`).
- **The potential of a predicted density of a large molecule takes long**: set **Potential: exact only within** (16
  bohr is a good start). Atoms further from a grid point then count only as their net charge; the file names stay
  the same. Only offered for a SALTED density.
- **ELF, LOL, the energy densities, orbitals or RDG are all zero or missing**: the wavefunction is a fitted density without orbitals
  ([why](help:problems#the-density-has-no-orbitals)).
