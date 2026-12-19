## Using the results

The table (`experimental.tscb`) is written next to the CIF and summarised under **Results**
([how to read it](help:view-tsc)); use it in Olex2 like any other. With **Only save the fitted coefficients** you get
`RI_COEFS.npy` instead: *Form factors from a machine-learned density* and *Interaction energies* can read such
coefficients. **What next?** makes the table from the full density for comparison; the RI table is then kept under a
numbered name.

## Common problems

- **Hydrogens on O or N get odd populations**: choose **Fitting basis › Generated, def2 for H**; it takes about twice
  as long.
- **A `.wfn` or `.wfx` cannot be used**: the fit needs the basis set of the calculation; give the `.gbw`, `.fchk` or
  `.molden`.
- **The CIF does not match the wavefunction**: see [this entry](help:problems#the-cif-does-not-match-the-wavefunction).
