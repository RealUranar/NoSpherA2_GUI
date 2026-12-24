## In short

Finds the atoms from the reflections: Olex2's FLINT tries several space groups and starting points, keeps the best
solution, names the elements and tidies up. Small structures take well under a minute.

## What it needs

- **Olex2 on this computer**, revision 7982 or newer, with FLINT in it. Without FLINT's geometry model
  (`etc/geometry_aid_model.npz`) the elements come from the density alone, and the result says so. The
  line at the bottom right names the Olex2 in use; click it for the others.
- An `.ins` with cell, space group and composition (`SFAC`, `UNIT`) and the `.hkl` beside it, or a CIF with the
  reflections inside. Of a CIF, the atoms are not used, so it is also a check of a finished structure.

## Using the results

`<name>_flint.res` and its `.hkl` open in Olex2; `<name>_flint.cif` is shown in 3D. Step 4 gives the correlation of the
best trial (close to 1 is good), R1, and the atoms found. Everything is in a new folder, `<name>_flint`.

This is a first model, not a finished structure: the elements are a proposal, hydrogen atoms are missing and the
displacements are isotropic. Compare the atoms found with the composition you expect, then refine. R1 around 10 to 15 %
is normal at this point.

## Common problems

- **No solution found**: check the composition and the cell first. A wrong space group in the file is not fatal,
  since others are tried. Weak data beyond the crystal's real resolution hurt more than they help.
- **An element looks wrong**: C, N and O differ little. Look at the distances and the displacement parameters; an atom
  given too light an element gets a small one, too heavy an element a large one.
- **"does not contain FLINT with its model"**: this Olex2 has no FLINT, or its model file is missing. Choose another
  installation at the bottom right.
