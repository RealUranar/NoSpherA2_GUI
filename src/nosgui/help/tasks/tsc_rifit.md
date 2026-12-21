## Using the results

The table (`experimental.tscb`) is written next to the CIF and summarised under **Results**
([how to read it](help:view-tsc)); use it in Olex2 like any other. With **Only save the fitted coefficients** you get
`RI_COEFS.npy` instead: *Form factors from a machine-learned density* and *Interaction energies* can read such
coefficients. **What next?** makes the table from the full density for comparison; the RI table is then kept under a
numbered name.

To look at a fit, tick **Only draw saved coefficients as a density map** and choose the `.npy` file under **Saved
coefficients**: no fit and no table are made, only `_PySCF_COEFS_rho.cube`, drawn in the 3D view. Its grid is fixed
(about 0.19 bohr). The fitting basis must be the one the coefficients were made with; for SALTED coefficients
(`SALTED_COEFS.npy`) type the model's basis under **Fitting basis › Other**, e.g. `cc-pvqz-jkfit`.

## Common problems

- **Hydrogens on O or N get odd populations**: choose **Fitting basis › Generated, def2 for H**; it takes about twice
  as long.
- **A `.wfn` or `.wfx` cannot be used**: the fit needs the basis set of the calculation; give the `.gbw`, `.fchk` or
  `.molden`.
- **The density map is empty or nonsense**: the coefficients belong to another fitting basis or another molecule. The
  log says how many coefficients it read and how many the basis has (`522 vs. 522`); they must be equal.
- **The CIF does not match the wavefunction**: see [this entry](help:problems#the-cif-does-not-match-the-wavefunction).
