## Where the files come from

The ORCA `.gbw` of the whole molecule. **Method** and **Basis set name** must be those of that calculation, in
ORCA's spelling. Each fragment row names its atoms (pick them in 3D), its charge and its multiplicity: cutting
ethane's C–C bond gives two methyl radicals, each multiplicity 2.

## Using the results

The bond energy and its covalent and electrostatic parts open under **Results** ([how to read it](help:view-eqc)). Its
last tab splits the energy into pairs of orbitals ([how to read them](help:view-nocv)); set **Orbital pairs to draw in 3D** to see them.

## Common problems

- **A fragment does not converge**, or converges to the wrong state: tick **Also start each fragment from scratch**;
  check its charge and multiplicity.
- **"restricted open-shell, which DUSK does not converge yet"**: compute the molecule unrestricted (UHF/UKS) in ORCA.
- **Fragment charges must add up** to the molecule's charge.
