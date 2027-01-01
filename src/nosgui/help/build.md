# Building a molecule

Start page › *Build a molecule*, or **File › Build a molecule**. With an empty 3D view you start at once. When a molecule
is shown, choose **New molecule** or **Edit the molecule shown** (of a crystal: its complete molecules; with atoms
selected: those). The file you started from is never changed. **From a Z-matrix…** starts from [numbers](help:build#from-a-z-matrix).

## Add and change atoms

Choose an **element** or a **group** in the panel, then click in the 3D view:

- **An empty spot**: the element with its hydrogens is placed there. Carbon gives methane.
- **A hydrogen**: the element or group takes its place. Carbon on a hydrogen of methane gives ethane.
- **Any other atom**: it becomes that element and gets the hydrogens that fit. A group cannot go there.

Drag to turn the molecule as usual. **Esc** in the view, or the button **Build with clicks in the 3D view**, gives the
clicks back their usual meaning (selecting).

**Keep hydrogens filled** gives every atom you touch the hydrogens its bonds and its charge leave room for. Metals and
atoms with more bonds than usual get none. **Add missing hydrogens** does it for the selected atoms, or for all.

## Bonds, charges, deleting

**Ctrl + click** selects atoms.

- **Two atoms** selected: **None**, **Single**, **Double**, **Triple** or **Aromatic** sets the bond between them. The
  view draws double and triple bonds as two and three sticks, an aromatic one as a stick with a thinner one beside it.
- **One atom** selected: **Charge** is its formal charge. An N with +1 takes four bonds, an O with −1 one.
- **Delete atoms** (Del) removes the selection. The neighbours of a deleted atom get hydrogens; a hydrogen you delete
  does not come back by itself, so that is how you make a radical.

Every action is one step for **Undo** (Ctrl + Z) and **Redo**.

## Clean up the geometry

What you build is a sketch: directions and lengths are typical, nothing more. **Clean up** optimises it with DUSK, in the
background; **Cancel** or a change to the molecule stops it.

- **Force field** (UFF): takes a moment, for every element. It goes by the bond orders, so check them first: a double
  bond drawn as single gives a poor geometry.
- **Quick HF calculation**, when your NoSpherA2 library has no force field yet: HF/STO-3G, with the charge of the
  molecule and the lowest multiplicity. Slower, and only for small molecules.

The line below the button says which one ran. It is a start for a proper optimisation, not a replacement: use
[DUSK](help:dusk), **Optimise the geometry first**, for a geometry you want to report.

## Bond orders of a molecule from a file

An `.xyz` file says nothing about bonds. They are found by distance, and their orders and the charges are guessed from
the lengths and the usual valences. Check them, above all in charged molecules and around metals, and correct them with
the bond buttons.

## From a Z-matrix

**From a Z-matrix…** opens a field with an example to type over. The matrix replaces the molecule being built, as one step
for Undo, and is taken as written: no hydrogens are added. Distances are in Å, angles in degrees:

```
O
O 1 1.45
H 1 0.97 2 100
H 2 0.97 1 100 3 a1

a1 = 115
```

- An atom is named by its number, counted from 1, or by its label if you give labels (`C1`, `H3`).
- Below a blank line you can give variables; `-a1` in the matrix takes one with a minus sign.
- `X` is a dummy atom: others may refer to it, and it is left out at the end. A linear molecule needs one, because a
  dihedral about atoms on one line has no meaning.
- A first line such as `1 1` is charge and multiplicity; only the charge is used.
- ORCA's `* gzmt` block has the same form. Its `* int` block (three atoms first, then distance, angle, dihedral) is read
  too, when the first atom has its zeros: `O 0 0 0 0 0 0`.

A mistake is named with its line. Bonds, their orders and the charges are found as for a file.

## Use the molecule

**Use this molecule…** saves an `.xyz` file and opens it, ready for [DUSK](help:dusk) and every task. An `.xyz` file does
not keep the charge: a message reminds you when it is not 0. If you open something else before you save, the builder
offers to **Go on with** the molecule. It is gone when you start another one or close the program; you are asked before.
