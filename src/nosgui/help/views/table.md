# Reading Fukui values, contact plots and density lines

Three kinds of plain number files (`.dat`) open as a table or a plot instead of as text.

## Fukui values per atom

Made by *Fukui functions*. One row per atom, one part per way of dividing the molecule into atoms.

- **f+**: the share of the LUMO on the atom. Large where the molecule takes electrons up (attack by a nucleophile).
- **f−**: the share of the HOMO on the atom. Large where it gives electrons away (attack by an electrophile).
- **Dual descriptor**: f+ minus f−. Positive atoms rather take electrons up, negative ones rather give them away.

The line above the table names the HOMO and the LUMO, counted from 1. The totals are close to 1; if they are clearly
smaller, raise **Margin around the molecule** and run again. Compare atoms within one part, not across parts.
**Colour atoms by** shows a column in 3D; selecting rows lights up their atoms.

## Points of the contact plot (NCI)

Made by *Non-covalent interactions* from two `.xyz` files. Each dot is a grid point: the signed density sign(λ2)ρ
against the reduced density gradient. Spikes that reach down to a small gradient are contacts: on the left (negative)
attractive, such as hydrogen bonds; near zero weak (van der Waals); on the right (positive) repulsive. Of more than
20,000 points only an even selection is drawn; the file has all.

## Density along a line

Made by *Cube file tools* › *Density between two atoms*: the density against the distance along the line, and each
atom's share of it for every way of dividing the molecule into atoms.

In a plot the wheel zooms, dragging moves and a double-click shows everything again. The numbers themselves are in
the file: right-click it in the Project tree › *Open as text*.
