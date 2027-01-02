## Using the results

The table of pairs opens under **Results** ([how to read it](help:view-pio)). Draw two or three pairs to recognise the σ and the π bonds;
**Show pair in 3D** puts both orbitals of a pair on screen.

## Common problems

- **Too many pairs**: the fragment has several neighbours. Put everything on one side of the bond you want into fragment A.
- **Pictures are refused**: a file of natural orbitals (MP2, CCSD, CASCI) has no set of SCF orbitals. Use the file of the HF or DFT calculation.
- **A `.fchk` with Cartesian d functions is refused**: the analysis needs spherical ones (`5D 7F` in Gaussian).
- **A `.wfn` or `.wfx` cannot be used**: the analysis needs the basis set.
