## Using the results

The new files are listed in step 4 and the Project tree; right-click › *Show in folder*. Give `.wfn`/`.wfx` to
AIMAll or Multiwfn, the `.fchk` to viewers that read Gaussian files, the `.47` to NBO 7. **What next?** opens maps or
the bonding analysis on the original wavefunction.

## Common problems

- **The `.wfn`/`.wfx` cannot be used for NBO or bond indices**: these formats drop the basis set. Keep the original
  file for those analyses.
- **Nothing was recomputed**: converting only rewrites the orbitals; to change the method, compute again.
