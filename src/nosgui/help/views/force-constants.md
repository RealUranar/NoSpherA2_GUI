# Reading relaxed force constants

Made by a DUSK calculation with frequencies (task *freq* or *opt+freq* in the [DUSK panel](help:dusk)), read from its log. One row per
bond, and per hydrogen bond (marked ···).

## How to read it

**Force constant** (mdyn/Å, 1 mdyn/Å = 100 N/m): how stiff the bond is when you stretch it and everything else may follow. It does not
depend on how the coordinates of the molecule are chosen. At PBE0/def2-SVP:

- C-C 4.5 (ethane), 6.9 (benzene), 10.2 (ethene), 17.7 (ethyne)
- HCl 5.2, HBr 4.2, Br2 2.6, I2 1.9
- the hydrogen bond of the water dimer 0.2

## Where it misleads

- **Small rings.** In a ring of three or four atoms the other bonds hold the two atoms as well, and the number is too large for the bond
  alone. Across the ring of S2N2 the two sulfurs give 4.4 although they are hardly bonded. The **Note** column marks these bonds;
  the same happens in chelates, which it does not mark.
- **Not at a minimum.** At a geometry that was not optimised with the same method the numbers mean nothing. The warning above the table
  says so: use *opt+freq*.
- **Stiff is not strong.** It is the curvature at the minimum, not the energy to break the bond.
- **Heavy atoms**: a long bond between heavy atoms is soft even when it is a full bond (Na2 0.16). Compare bonds of the same elements.

Select a row: the two atoms light up in 3D.
