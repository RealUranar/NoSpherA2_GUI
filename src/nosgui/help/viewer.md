# The 3D viewer

The middle of the window shows the structure you opened or the input of the task, and every result you tick in the
Project tree. Open any structure, cube or surface with **File › Open** or by dropping it on the window.
**Help › Tours › The 3D viewer** shows the main tools on an example crystal.

## Moving the view

- **Rotate**: drag with the left mouse button, or the arrow keys.
- **Zoom**: the mouse wheel, right-drag, or + and -.
- **Move**: drag with the middle button, or Shift + drag.
- **Reset**: R. **Fit to the selection**: F. **Look along an axis**: X, Y, Z (and A, B, C for a crystal).

The keys work while the 3D view has the focus: click into it first.

## Selecting and measuring

Click an atom to select it; Ctrl + click adds or removes one, Shift + click takes the whole molecule. The status
bar names the atom, and for a crystal the symmetry that made it. Ctrl + H hides the selection, Shift + H shows
only the selection, Ctrl + Shift + H shows everything again.

**Measure distance** (M, also on the toolbar): click two atoms. Shift + M measures an angle (three atoms),
Ctrl + Shift + M a dihedral (four). Esc ends the tool. The measurements are listed under **Display › Molecule**,
where you can delete them.

**Probe field values** (P): click on a map to read its value there.

## How the molecule looks

Under **Display › Molecule**: the style (ball and stick, sticks, space filling, wireframe, displacement ellipsoids
for a CIF; keys 1 to 5), atom and bond size, labels (all atoms, non-hydrogen, selected), colouring by element or by
molecule, and hydrogens on or off. The toolbar has the style and the labels too.

## Crystals

A CIF opens as a crystal. Under **Display › Molecule › Crystal** choose what to show: the asymmetric unit, complete
molecules, the unit cell contents, a packing of several cells, or a cluster of molecules around the central one
(with a radius). There you also switch on hydrogen bonds (dashed blue) and short contacts (dashed red), choose a
disorder part, and set the ellipsoid probability. **3D view › Crystal › Table of contacts** lists the contacts.

## Maps and surfaces

Tick a result in the Project tree to draw it; click it to select it. **Display › Selected result** then sets its
[isovalue](term:isovalue) (slider or number), shows the negative lobe too (for orbitals and difference maps), its
opacity, colours it by another map of the same run (the ESP on the density, for example), and lays a slice plane
with contour lines through it.

## Saving pictures

**Save image** (Ctrl + Shift + S, toolbar) writes a PNG at twice the size of the view. **Copy image**
(Ctrl + Shift + C) puts it on the clipboard. **3D view › Export 3D scene…** writes the scene as glTF, OBJ, VRML or
POV-Ray for other programs. Under **3D view › Look** you find axes, a scale bar, depth cueing and ambient occlusion
for figures.

## All keys

These come from the viewer itself (the same list as **Help › Keyboard shortcuts**):
