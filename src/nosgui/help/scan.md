# Energy scan: turn, stretch, bend

How much energy does it cost to turn one half of a molecule against the other, to stretch a bond, or to turn an amine
inside out? An energy scan changes one such value step by step and computes the energy at each step. The result is a
curve; its top is the barrier. [DUSK](help:dusk), NoSpherA2's own quantum chemistry, does the calculation: all you need
is the molecule.

[Start this task](task:scan) · [Try it with the example data](task:scan?example) (ammonia turning inside out, well under
a minute). **Second example: biphenyl** on the page is the turn about the bond between its two rings, which takes minutes.

## 1 Molecule

Choose an `.xyz` file, or take the molecule shown in the 3D view. Check the charge, and the
[multiplicity](term:multiplicity) for a radical. A structure that is already optimised is best: one from a crystal is
bent a little by its neighbours.

## 2 What moves

Choose the kind of motion, then click in the 3D view. The atoms that define the motion light up.

- **Turn about a bond**: click the two atoms of the bond, or the bond itself. The program picks the atom at each end by
  which the turn is measured (the heaviest neighbour). Their angle, seen along the bond, is the *dihedral angle*: 0° when
  they lie on the same side, 180° on opposite sides. When the molecule looks the same again after a part of a turn (a CH3
  group: 120°, a phenyl ring: 180°), only that part is scanned.
- **Stretch a bond**: click its two atoms, or the bond.
- **Bend an angle**: click the three atoms of the angle.
- **Turn an atom inside out (inversion)**: click the atom in the middle. It needs exactly three neighbours. The scan
  goes from a little beyond the present shape through the flat one to the mirror image, and counts this as an angle that
  is 180° when everything is flat.
- **Other: choose the atoms**: two atoms make a distance, three an angle, four a dihedral.

**Show the motion** plays it without any calculation. **From**, **To** and **Points** are filled in from the present shape;
more points make a smoother curve and take longer. Points matter: a barrier or a minimum between two points is missed.

A bond in a ring cannot be turned, because the ring would have to break. Three atoms in a line make no angle that can be
scanned.

## 3 How

- **Relaxed**: at every point all other atoms move to their best places. **This is the barrier to quote.** A real
  molecule bends and stretches a little to get over the top as cheaply as it can, and an experiment measures that way.
- **Unrelaxed**: nothing else moves, one energy per point. This is many times faster and good for a first look, but the
  atoms run into each other, so the barrier is wrong, usually too high. It needs a NoSpherA2 library that can
  do it; without one the choice is grey. It is refused where no part of the molecule can move as a whole: for atoms of a
  ring, an inversion with more than hydrogens on the atom (trimethylamine), or two molecules that are not pulled apart
  at their closest atoms.

*Standard DFT* is a good first choice. A barrier changes by a kcal/mol or so between methods, so name the method with the
number. **All settings of DUSK for this scan** opens the same scan with every method, solvents and dispersion.

## 4 Result

The green line says how high the highest point lies above the lowest, in kcal/mol and kJ/mol, and lists the barriers
when there are several. The curve opens under **Results** with its tops and minima marked
([how to read it](help:view-scan)); a click on a point shows that structure, **Animate scan…** plays and saves the motion,
**Save image…** saves the curve.

**Find the transition state from the highest point** takes the top of the curve as a start and looks for the exact
[transition state](term:transition-state), with its frequencies: exactly one must be imaginary. The points of a scan are not
exact ones. The wavefunction of the last point can be used for maps and the bonding analysis.

These are energies of the molecule without its vibrations and in vacuum. Measured barriers contain the vibrations, and for
ammonia the hydrogens even tunnel through the barrier.

## Why biphenyl has two barriers

The two rings of biphenyl do not like to lie in one plane: there the hydrogen atoms next to the central bond push each
other apart. They do not like to stand at right angles either: there the electrons of the two rings no longer
overlap. The best compromise is about 40 to 45° in between. So a full turn goes over two different tops, one at 0° (and
180°) and one at 90°. Both are only about 1 to 3 kcal/mol high, and which of them is higher depends on the method:
Hartree-Fock makes the flat one higher, PBE the upright one. High-level calculations find them nearly equal.

Ammonia has one barrier, since both sides of it are mirror images: 5 to 6 kcal/mol at the flat shape.

## Common problems

- **The energy jumps between two points**: the rest of the molecule fell into another arrangement there. The heights
  on the two sides belong to different arrangements. Take smaller steps, or start from a structure after the jump.
- **The first and the last point should be the same and are not**: after a full period the rest of the molecule did not
  come back. The lower of the two is the better one: start again from its structure.
- **The energy rises to the end of the range**: there is no barrier inside it. Bonds that break have none.
- **Stretching goes far too high**: a broken bond leaves two radicals, which these methods describe badly with all
  electrons paired. Trust the curve only near the minimum.
- **It takes long**: choose *Quick look* or fewer points first. The line under the method guesses the time.
