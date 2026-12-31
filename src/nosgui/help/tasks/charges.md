## Using the results

The charges open as a table under **Results** ([how to read it](help:view-charges)): select rows to light up atoms,
**Colour atoms by charge** to colour the molecule, and for a density partition **Show dipole arrows** for the atomic
dipoles. The partition's table file (`<name>.xyzq`) holds positions, charges, dipoles and quadrupoles for your own
scripts.

## Common problems

- **Charges from two schemes disagree**: they always do. Compare trends within one scheme.
- **NPA refuses a `.wfn` or `.wfx`**: natural populations need the basis set; use the `.gbw`, `.fchk` or `.molden`.
  A `.fchk` with Cartesian d or f shells (Gaussian's 6D or 10F) does not work either; one written by **Convert** does.
- **Dipoles and quadrupoles for a paper**: use High accuracy; Normal is enough for charges.
