## Where the files come from

The SALTED model (`.salted`, or a folder of models) comes from whoever trained it; this program does not train
models. The atom positions can be any structure file, usually the `.xyz` of your molecule at the CIF's geometry.
Saved coefficients (`.npy`) come from an earlier prediction or from *Form factors from a fitted density*; they must
be in the atom order of the structure file, and **Fitting basis of the saved coefficients** must name the basis they
were fitted in.

## Using the results

The table is written next to the CIF and summarised under **Results** ([how to read it](help:view-tsc)); use it in
Olex2 like any other.

With saved coefficients, **Table format › No table: a density map of the coefficients** draws them instead: you get
`_PySCF_COEFS_rho.cube` (fixed grid of about 0.19 bohr) in the 3D view and no table. It needs **Fitting basis of the
saved coefficients**.

## Common problems

- **The model does not know an element** or has never seen molecules like yours: the prediction is only as good as
  the training set. Check against a table from a real wavefunction on a small test structure.
- **Charge**: give the molecule's net charge; the prediction is corrected to that electron count unless you tick
  **Keep the model's electron count**. A prediction short of electrons shifts the whole electrostatic potential.
- **The density has no orbitals**: ELF, orbitals and RDG maps cannot be made from it
  ([why](help:problems#the-density-has-no-orbitals)).
