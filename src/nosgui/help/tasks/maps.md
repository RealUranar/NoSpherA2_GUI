## Using the results

Each map is a cube next to the wavefunction (`epoxide_rho.cube` for the density). The density is drawn at once;
tick the others in the Project tree. Select one and set its isovalue under **Display**: for the density 0.05 e/bohr³
is a good start, smaller values give larger surfaces. When both the density and the ESP were made, the density is
drawn coloured by the ESP. Cubes open in other programs too (VMD, Avogadro, VESTA and others read the cube format).

## Common problems

- **Files are large and slow**: halve the grid spacing and the file grows eight times. Use 0.2-0.5 Å to look,
  0.1 Å for figures.
- **Electrons are missing at the edge**: for anions and heavy atoms raise **Margin around the molecule**.
- **With a CIF it takes much longer**: maps in the crystal cost about 30 times as much as for the molecule alone.
