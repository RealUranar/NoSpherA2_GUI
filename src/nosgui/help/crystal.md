# Crystal tools

Open a CIF (**File › Open**, or drop it on the window) and it is shown as a crystal: complete molecules in a frame
of the unit cell. No task and no library are needed for anything on this page. **Help › Tours › Looking at a crystal**
walks through it with the bundled example.

The controls are in **Display › Molecule and crystal › Crystal**, and the same in the menu **3D view › Crystal**.
The first line names the space group, Z and the number of atoms in the asymmetric unit. Below it stands what the file
lacks: no symmetry operations (only the listed atoms can then be shown), atoms without a position (left out), or more
than one structure in the file (the first one is shown).

## What to show

- **Asymmetric unit**: the atoms of the CIF, as listed.
- **Complete molecules**: the asymmetric unit completed by symmetry into whole molecules. What a CIF opens with.
- **Unit cell contents**: everything inside one cell.
- **Packing**: a block of cells (**Cells** a × b × c, up to 6 each); tick **whole molecules** to complete the
  molecules cut by the cell edges.
- **Cluster around the molecule**: the molecules with an atom closer than **Radius** to the central one.

**View along** an axis with the keys A, B, C (Shift: a*, b*, c*), or X, Y, Z for the screen axes.

## Displacement ellipsoids

Choose the style **Displacement ellipsoids** (key 5, or Display › Style). **Ellipsoids** sets the probability level:
30, 50 (the usual choice for a paper), 70 or 90 %; choosing a level or an ellipsoid style switches to this style.
**hydrogens as small spheres** draws all hydrogens as small fixed spheres: untick it to see the ellipsoids of
hydrogens refined with their own. Atoms whose displacement parameters are not positive definite are named below the
first line and drawn as cubes in this style: check them in your refinement.

## Hydrogen bonds and short contacts

- **hydrogen bonds**: D–H···A with H···A up to 2.7 Å and an angle of at least 110°, dashed blue. D and A are N, O or
  F; a contact to another acceptor, such as N–H···Cl, is among the short contacts.
- **short contacts**: atoms of different molecules closer than the sum of their van der Waals radii, dashed red.
- **3D view › Crystal › Table of contacts** lists them with distances and angles under **Results**. The
  table follows what the 3D view shows.
- **symmetry codes in labels** adds to each copied atom's label the symmetry that made it.

## Disorder

**Disorder** chooses which PART is shown together with the ordered atoms; its share of the molecules (the occupancy)
stands beside it. A second disordered site then shows its most occupied part. Sites are those the file names
(assemblies); in a file without these names, sites with the same parts at the same occupancies count as one. The same choice is used when you make the
Hirshfeld-surface inputs or hand the molecule to DUSK or another task. With **all parts** shown these take the most
occupied part, because one molecule cannot hold them all; the text beside the molecule names the part. Atoms of two parts are never drawn as bonded to each other.

- **show the other parts faintly**: the chosen part stays the molecule you work with, the others are only hinted at.
- **Molecule › Colour › Disorder part**: one colour per part, the ordered atoms grey.

### Compare two parts

**Compare parts…** (also **3D view › Crystal › Compare disorder parts…**) opens a table under **Results**. From the CIF
alone it shows

- which atom of one part stands in for which of the other and how far apart they are. Atoms are matched by label, by
  their order in the file or by place, whichever changes the shape least: check the pairs in the table **Atoms**;
- the displacement parameters, bonds and angles of both parts and their differences.

**Calculate both parts** lets DUSK calculate each part as a whole molecule at its place in the crystal. It adds

- the energy, HOMO–LUMO gap and dipole moment of each molecule (**Overview**);
- each atom's MBIS charge and dipole in both parts, and the change (**Atoms**). The ordered atoms are listed too: they
  feel the disorder without moving;
- with **bond critical points** ticked, the density and its Laplacian in each bond (**Bonds**);
- **Show density difference**: second part minus first. Most of it shows that the atoms moved.

**Use my own wavefunctions…** takes one file per part instead, for example from ORCA, calculated at the crystal's
coordinates. Give both files: a wavefunction of yours is not compared with one DUSK made with another method.
Set charge and multiplicity for your files too: the form factors use them. **Use DUSK instead** goes back.
**Form factors…** hands both wavefunctions to the task for a refinement with disorder. Atoms that neither
of them holds, such as those of a third part, are named above the task: add a row with a wavefunction for them.

**Colour by** paints a value of the comparison on the atoms, **Join matching atoms** draws a line from each atom to its
counterpart, and **Lay second over first** moves the second molecule onto the first, which shows a difference in
shape apart from one in place (from four matching non-hydrogen atoms on). Both show with **Asymmetric unit** and
**Complete molecules** only.

**Do not read occupancies from the energies.** They are of single molecules at the refined coordinates: an error of
0.05 Å in one C–N bond is worth about 4 kJ/mol, while occupancies of 86 and 14 % at 100 K stand for 1.5 kJ/mol, and the
neighbours in the crystal are left out. With a temperature in the CIF, **Overview** says what the occupancies stand for.
The files are in `<name>_parts` next to the CIF.

## From the crystal to a task

- **Hirshfeld surface**: open the task while the crystal is shown; the line above it offers **Make asu.xyz and
  pack.xyz**. It writes the molecule and the molecules within 4 Å of it into a folder next to the CIF
  (`<name>_hirshfeld`) and fills both inputs.
- **DUSK**: takes the complete molecules of the asymmetric unit, or the atoms you selected.
- **Measuring**: distances and angles between any atoms shown, symmetry copies included ([measuring](help:measuring)).
