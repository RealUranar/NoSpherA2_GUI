## Using the results

The tables (natural charges, the bonds and lone pairs, the donor-acceptor energies, the resonance structures) open
under **Results** ([how to read them](help:view-nbo)). Orbitals you asked to draw are cubes in the Project tree.

## Correlated densities

ORCA's natural orbitals of an MP2 or CCSD run (`job.mp2nat`, `job.mdci.nat`) can be analysed like an SCF. Charges,
bonds and resonance weights then describe the correlated density. Donor-acceptor energies E(2) need the orbital
energies of a single determinant, so their table stays empty. The report lists instead how many electrons each
donation moves. With the SCF `job.gbw` of the same calculation, beside the input or chosen under **SCF of the same
calculation**, it also gives each donation's energy, E2(D), in kcal/mol.

## Common problems

- **A .wfn or .wfx file is refused**: they lack the basis set. Use the `.gbw`, `.fchk` or `.molden` of the same
  calculation.
- **No orbital of that name**: write a label as the report does, with the type first and the atom with the lower number
  first: `BD:C2-C5`, not `C2:C5` or `BD:C5-C2`.
- **Resonance weights**: compare structures by their rank, and always quote the threshold along with a weight.
- **No resonance tab content**: NRT runs only when asked for in the settings.
