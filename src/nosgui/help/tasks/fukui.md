## Using the results

f+ is drawn first; tick f−, f0 and the dual descriptor (both signs) in the Project tree. The largest lobes mark the
reactive atoms. The per-atom values, summed for five ways of dividing the molecule into atoms, are in
`<name>_fukui.dat` and open as a table under **Results** ([how to read it](help:view-table)).

## Common problems

- **No Fukui function is made, and the log names a fractional occupation**: the file holds natural orbitals (CASSCF,
  MP2, CC) or a smeared SCF. These have no HOMO and LUMO. Use the wavefunction of a HF or DFT calculation of the molecule.
- **A function is cut off**: the per-atom table says how much of each function the grid caught; if clearly less than
  all of it, raise **Margin around the molecule**.
- **With a CIF it takes much longer**: maps in the crystal cost far more than for the molecule alone.
- **Per-atom values differ between the parts of the table**: they come from different partitions; compare atoms within one part.
