# Building a molecule

Start page › *Build a molecule*, or **File › Build a molecule**. With an empty 3D view you start at once. When a molecule
is shown, choose **New molecule** or **Edit the molecule shown** (of a crystal: its complete molecules; with atoms
selected: those). The file you started from is never changed. **From a Z-matrix…** starts from [numbers](help:build#from-a-z-matrix).

## Draw with the mouse

Three tools are at the top of the panel; the corner of the 3D view names the one in use. With **Draw**, choose an
element (or type its symbol in the 3D view) or a fragment, then:

| Do this | and you get |
|---|---|
| Click an empty spot | the element with its hydrogens, or the fragment |
| Click a hydrogen | the element or fragment in its place |
| Click any other atom | that atom becomes the element; a fragment is attached to it |
| Drag from an atom | a new atom bonded to it. A see-through picture shows it before you let go |
| Drag from one atom to another | a bond between them. This is how you close a ring |
| Click a bond | single, double, triple, then single again, as far as both atoms have room. An aromatic bond stays as it is |
| Right-click an atom or a bond | it is deleted |

To **turn** the molecule, drag beside it, or anywhere with **Alt** held. The wheel zooms, **Shift** + drag shifts the
view. **Esc** ends a stroke you do not want and goes to the tool **Select**.

**Move** drags an atom with its hydrogens, or all selected atoms. With the right button you turn the selected atoms, or
the whole molecule; **Shift** + drag moves the whole molecule.

**Keep hydrogens filled** gives every atom you touch the hydrogens its bonds and its charge leave room for. Metals and
atoms with more bonds than usual get none. **Add missing hydrogens** does it for the selected atoms, or for all.

Every action is one step for **Undo** (Ctrl + Z) and **Redo**.

## Rings and fragments

The list under **Fragments** has rings, groups, protecting groups, ligands, amino acids and solvents. **Search** looks
through all of them by name or formula. The circle in the picture marks the atom that binds.

A ring can also

- **share a bond**: choose it and click the bond. Benzene on a bond of benzene gives naphthalene.
- **share an atom** (spiro): click a carbon with two hydrogens, when the ring binds through such a carbon too. To attach
  it by a bond instead, click a hydrogen.

On a metal, **ligands** and **solvents** keep their hydrogens and bind through the lone pair; **groups** give up a hydrogen.

### Your own fragments

**My fragments** below the list adds the molecule you are building, or only the atoms you selected, or an `.xyz` file.
Give it a name and choose the atom that binds. There you also rename and delete yours. They are kept in your user
folder, so they are still there after an update.

## Selected atoms

**Ctrl + click** selects atoms with every tool.

- **One atom**: **Charge** is its formal charge. An N with +1 takes four bonds, an O with −1 one.
- **Two atoms**: **None**, **Single**, **Double**, **Triple** or **Aromatic** sets the bond between them.
- **Two, three or four atoms along bonds**: type their distance, angle or dihedral. The atom you selected last moves,
  with all that hangs on it. In a ring nothing can move alone.
- **Delete atoms** (Del) removes the selection. The neighbours of a deleted atom get hydrogens; a hydrogen you delete
  does not come back by itself, so that is how you make a radical.

## Without the mouse

**Page Down** and **Page Up** in the 3D view select the next and the previous atom; with **Shift** they add it. The
button **Add … to the selected atom** puts what you chose there, on the bond of two selected atoms, or beside the
molecule when nothing is selected. **Enter** in the list of fragments does the same.

## Clean up the geometry

What you build is a sketch: directions and lengths are typical, nothing more.

- **Tidy up** gives every bond and angle its usual size, at once. Use it after you closed a ring with a long bond.
- **Clean up** optimises the geometry with DUSK, in the background; **Cancel** or a change to the molecule stops it.
- **Mirror image** gives the other hand, for example a D amino acid from the L form in the list.

**Clean up** uses one of two methods:

- **Force field** (UFF): takes a moment, for every element. It goes by the bond orders, so check them first: a double
  bond drawn as single gives a poor geometry.
- **Quick HF calculation**, when your NoSpherA2 library has no force field yet: HF/STO-3G, with the charge of the
  molecule and the lowest multiplicity. Slower, and only for small molecules.

The line below the button says which one ran. Without a force field, a stretched or crowded molecule is tidied up first.
The result is a start for a proper optimisation, not a replacement: use [DUSK](help:dusk), **Optimise the geometry
first**, for a geometry you want to report.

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
