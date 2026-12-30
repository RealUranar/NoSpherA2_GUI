# Measuring and selecting

Click into the 3D view first, so its keys work. **Esc** ends any tool.

## Selecting atoms

- **Click** an atom: it is selected and the status bar names it (for a crystal also the symmetry that made the copy,
  e.g. *a copy of O1 by symmetry 2_655*).
- **Ctrl + click** adds or removes one; **Shift + click** takes its whole molecule.
- **Ctrl + A** all, **Ctrl + Shift + A** none, **Ctrl + I** inverts.
- **Ctrl + H** hides the selection, **Shift + H** shows only the selection, **Ctrl + Shift + H** shows everything again.
  Undo (Ctrl + Z) takes each back.
- When you show another part of a crystal (its cell, a disorder part), the atoms that are still shown keep their
  selection, measurements, colours and styles. A message says when some were dropped with their atoms.

A task that asks for atoms (*Pick in 3D* next to the field) takes clicked atoms, or the selection with **Use
selection**. The marked atoms are those in the field; a click on a marked atom takes it out. Esc, **Done**, the same
button again, closing the message or going to another task ends picking. DUSK takes the selected atoms as its molecule.

The task uses the atom of its own molecule that lies where you click (same element, within 0.1 Å), so you may also pick
in the CIF the molecule comes from. Choose the task's file before you pick. The field then shows and takes the labels of the CIF. When the 3D view shows another
molecule, or the atoms have moved (after an optimisation, for example), the atom is not taken and a message says so:
**Show …** there brings the task's own molecule into the view. When two atoms have the same label, type the atom's number.

## Distances, angles, dihedrals

1. Press **M** (or *Measure distance* on the toolbar) for a distance, **Shift + M** for an angle, **Ctrl + Shift + M** for a
   dihedral.
2. Click two, three or four atoms. The value appears in the view, in Å or degrees.
3. Keep clicking for more; Esc ends the tool.

Every measurement is listed under **Display › Molecule and crystal › Measurements**; **Delete** removes the
selected one, **Clear** all (also Ctrl + Shift + Del). In a crystal, measure between symmetry copies just the same:
the distance is the one shown.

## Reading a map's value

**Probe field values** (P): click on a surface; the values of every map shown (and of the map it is coloured by) at
that point appear in the lower left corner, with the position in Å, until Esc ends the tool.

## Atoms in a table

Selecting rows in a result table (charges, basins, bond indices, critical points) lights up their atoms in 3D
(Esc, a click into empty space or closing the table takes the marks away);
**Colour atoms by charge** in a charges table colours them red (negative) to blue (positive), with a colour bar.
See [results](help:results).
