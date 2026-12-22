# The 3D viewer

The middle of the window shows the structure you opened or the input of the task, and every result you ticked in
the Project tree. Open any structure, cube or surface with **File › Open** (Ctrl + O) or by dropping it on the
window. **Help › Tours › The 3D viewer** shows the main tools on an example crystal.

## Moving the view

- **Rotate**: drag with the left mouse button, or the arrow keys.
- **Zoom**: the mouse wheel, right-drag, or + and -.
- **Move**: drag with the middle button, or Shift + drag.
- **Reset**: R. **Fit to the selection**: F. **Look along an axis**: X, Y, Z; for a crystal A, B, C (Shift: a*, b*, c*).
- **Spin** (Space) and **rock** (Shift + Space) the molecule; O switches to an orthographic projection.

The keys work while the 3D view has the focus: click into it first.

The strip at the top left of the view switches the **hydrogens**, the **labels**, the unit **cell**, the
orientation **axes** and the **orthographic** projection. The axes are clickable: a click on an axis end looks
along it. **Views** keeps camera positions, each with a small picture: **Save this view** (Ctrl + B) adds the one
you see, a click on a picture goes back to it. The views are kept with the scene.

With two atoms selected, **Look along bond** (in the box of the selected atoms, under Display) looks down the
line through them; with three, **Look at plane** looks straight at their plane.

## Right-click, hover, double-click

- **Right-click an atom**: select its molecule, hide it, give it a style or colour of its own, label it, measure
  from it, or centre the view on it. On a selected atom this applies to the whole selection.
- **Right-click a surface**: hide it, show only this one, a colour, the opacity, or select it in the list.
- **Right-click the empty view**: select atoms, reset the view, export an image. Right-drag still zooms.
- **Rest the mouse** on an atom for its label and element; on a coloured surface or a slice for the value under
  the cursor; on an isosurface for its name and isovalue.
- **Double-click** an atom or a surface to centre the view there.
- **Double-click a colour bar** to set its range: **Automatic**, **Symmetric** (0 in the middle) or **Fixed**
  with two numbers. **Keep this range** fixes the range shown now, so two results are coloured alike.

## The Display tab

**Display** (next to Task) has two parts:

1. **Selected result**, on top: the map or surface you clicked in the Project tree (or opened with *Adjust the
   look* in step 4). [Isovalue](term:isovalue) (slider or a number and Enter), **±** to show the negative lobe too
   (orbitals, difference maps), **Opacity**, **Colour by** another map of the same run (the ESP on the density;
   for a surface that brings its own colours, such as the ESP surface, **None** shows the bare shape),
   a **Slice plane** with contour lines, and for critical points whether nuclear points are shown.
2. **Molecule and crystal**, below (click its title to fold it): style, atom and bond size, labels, colouring by
   element or by molecule, hydrogens, the list of measurements, and for a CIF the [crystal tools](help:crystal).
   **Element colours…** lists the elements of the structure: click a swatch for a colour of your own, **Reset**
   for the usual one.

While atoms are selected, a box on top of this part says how many ("7 atoms selected (C, N)") and gives them a
look of their own: **Style**, size, **Colour…**, **Label**, **Hide**; **Clear** draws them like the others again.
**Select** changes the selection: by element, the whole molecule, one bond further (Ctrl + G), inverted, the
hydrogens, or everything within 4 Å of it. Every step is undone with Ctrl + Z.

The styles are ball and stick, sticks, space filling, wireframe and displacement ellipsoids (keys 1 to 5, also on the
toolbar). While critical points are shown, the molecule turns into thin sticks with see-through atoms and surfaces
become see-through, so no point hides inside an atom; it goes back when you hide the points. Click a point to see its
values ([critical points](help:view-critical-points)).

## Selecting, measuring, probing

Click an atom to select it, Ctrl + click for more, Shift + click for its whole molecule. See
[measuring and selecting](help:measuring) for distances, angles, hiding atoms and the probe.

## Clipping

**Clip surfaces** (K, 3D view › Look) cuts the near half of every surface away along a plane through the centre of
the view, so you see inside a density; the molecule stays whole. Drag the plane's handle to move it.

## Pictures and scenes

**Save image** (Ctrl + Shift + S) and **Copy image** (Ctrl + Shift + C); see [making figures](help:figures).

## All keys

These come from the viewer itself (the same list as **Help › Keyboard shortcuts**). The window also has Ctrl + O
(open), Alt + Home (all tasks), Ctrl + E (all options), Ctrl + L (log), Alt + R (Run in a task) and F1 (help).
