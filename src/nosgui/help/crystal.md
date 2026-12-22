# Crystal tools

Open a CIF (**File › Open**, or drop it on the window) and it is shown as a crystal: complete molecules in a frame
of the unit cell. No task and no library are needed for anything on this page. **Help › Tours › Looking at a crystal**
walks through it with the bundled example.

The controls are in **Display › Molecule and crystal › Crystal**, and the same in the menu **3D view › Crystal**.
The first line names the space group, Z and the number of atoms in the asymmetric unit.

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
30, 50 (the usual choice for a paper), 70 or 90 %. **hydrogens as small spheres** draws riding hydrogens as small
fixed spheres. Atoms whose displacement parameters are not positive definite are named in the first line and drawn
as cubes: check them in your refinement.

## Hydrogen bonds and short contacts

- **hydrogen bonds**: D–H···A with H···A up to 2.7 Å and an angle of at least 110°, dashed blue.
- **short contacts**: atoms of different molecules closer than the sum of their van der Waals radii, dashed red.
- **3D view › Crystal › Table of contacts** lists them with distances and angles under **Results**.
- **symmetry codes in labels** adds to each copied atom's label the symmetry that made it.

## Disorder

**Disorder** chooses which PART is shown together with the ordered atoms. The same part is used when you make the
Hirshfeld-surface inputs or hand the molecule to DUSK.

## From the crystal to a task

- **Hirshfeld surface**: open the task while the crystal is shown; the line above it offers **Make asu.xyz and
  pack.xyz**. It writes the molecule and the molecules within 4 Å of it into a folder next to the CIF
  (`<name>_hirshfeld`) and fills both inputs.
- **DUSK**: takes the complete molecules of the asymmetric unit, or the atoms you selected.
- **Measuring**: distances and angles between any atoms shown, symmetry copies included ([measuring](help:measuring)).
