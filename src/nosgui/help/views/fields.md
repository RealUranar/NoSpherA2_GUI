# Reading potential, field and field gradient

Made by every QTAIM analysis (*Critical points and basins*, *Full bonding analysis*) when the file holds the basis set (not `.wfn` or
`.wfx`). The values come from exact integrals, so the grid settings do not change them.

## At the nuclei

- **Potential V**: from all electrons and all other nuclei. Compare atoms of one element only: the less negative, the fewer electrons
  around the atom (V follows the core-level shifts of XPS).
- **Field |E|**: near 0 at an optimised geometry.
- **Field gradient Vzz** and **asymmetry η**: how far the surroundings of the nucleus are from round. Both vanish at a site with cubic
  symmetry.
- **C_Q**: the quadrupole coupling constant of the isotope in the last column, in MHz, as NMR and NQR measure it.
- **Mössbauer splitting**: for iron, the quadrupole splitting of the 57Fe line in mm/s.

## Where it misleads

- **The field gradient comes from the core region.** A small basis set (def2-SVP) is too stiff there. Use def2-TZVP or better and compare
  compounds at one method. At PBE0/def2-TZVP C_Q comes out 4-9 % larger than measured in the gas phase; Hartree-Fock is 20-25 % too
  large for nitrogen in N2 and HCN.
- **Metals depend on the functional**: the splitting of ferrocene is 2.4 mm/s by experiment, 2.44 with PBE and 3.20 with PBE0.
- **Atoms with a core potential (ECP)** have no field gradient: their core is missing. V of such an atom does not compare with an
  all-electron one.
- **Crystals**: the calculation is of one molecule. Neighbours change the field gradient, above all with hydrogen bonds.
- **A field well above 0.1** on a light atom means the geometry is not relaxed or the basis set is poor.

## At the bond critical points

Potential and field where the density along the bond is lowest, nuclei included. Useful to compare the same bond in similar molecules.
Selecting a row lights up the atoms in 3D.
