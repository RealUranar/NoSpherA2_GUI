# The 3D viewer

The middle of the window shows the structure you opened or the input of the task, and every result you ticked in
the Project tree. Open any structure, cube or surface with **File › Open** (Ctrl + O) or by dropping it on the
window. **Help › Tours › The 3D viewer** shows the main tools on an example crystal.

## Moving the view

- **Rotate**: drag with the left mouse button, or the arrow keys.
- **Zoom**: the mouse wheel, right-drag, or + and -.
- **Move**: drag with the middle button, or Shift + drag.
- **Reset**: R. **Fit to the selection**: F. **View along an axis**: X, Y, Z; for a crystal A, B, C (Shift: a*, b*, c*).
- **Spin** (Space) and **rock** (Shift + Space) the molecule; O switches to an orthographic projection.

The keys work while the 3D view has the focus: click into it first.

The strip at the top left of the view switches the **hydrogens**, the **labels**, the unit **cell**, the
orientation **axes** and the **orthographic** projection. The axes are clickable: a click on an axis end looks
along it. **Views** keeps camera positions, each with a small picture: **Save this view** (Ctrl + B) adds the one
you see, a click on a picture goes back to it. The views are kept with the scene.

With two atoms selected, **View along bond** (in the box of the selected atoms, under Display) looks down the
line through them; with three, **View onto plane** looks straight at their plane.

## Right-click, hover, double-click

- **Right-click an atom**: select its molecule, hide it, give it a style or colour of its own, label it, measure
  from it, or centre the view on it. On a selected atom this applies to the whole selection.
- **Right-click a surface**: hide it, show only this one, a colour, the opacity, or select it in the list.
- **Right-click the empty view**: put on a **Look**, select atoms, reset the view, export an image. Right-drag still zooms.
- **Rest the mouse** on an atom for its label and element; on a coloured surface or a slice for the value under
  the cursor; on an isosurface for its name and isovalue.
- **Double-click** an atom or a surface to centre the view there.
- **Double-click a colour bar** to set its range: **Automatic**, **Symmetric about zero** or **Fixed**
  with two numbers. **Keep this range** fixes the range shown now, so two results are coloured alike.

## The Display tab

**Display** (next to Task) has three parts:

1. **In the view**, on top: the molecule and everything you ticked in the Project tree, each with its layers.
2. The controls of the row you clicked there, in sections you can fold: **Surface**, **Colour**, **Style**,
   **Slice**.
3. **Molecule and crystal**, below (click its title to fold it): style, atom and bond size, labels, colouring by
   element or by molecule, hydrogens, the list of measurements, and for a CIF the [crystal tools](help:crystal).
   While a table colours the atoms, by charge for example, **Colour** says **By value**; choosing another one ends that.
   **Element colours…** lists the elements of the structure: click a swatch for a colour of your own, **Reset**
   for the usual one.

While atoms are selected, a box on top of this part says how many ("7 atoms selected (C, N)") and gives them a
style of their own: **Style**, size, **Colour…**, **Label**, **Hide**; **Reset atoms** draws them like the others again.
**Select** changes the selection: by element, the whole molecule, one bond further (Ctrl + G), inverted, the
hydrogens, or everything within 4 Å of it.

### Layers

A layer is one way a map is drawn: an isosurface, the slice plane, or a surface mesh. One map can have several,
for example two isosurfaces at different values.

- **Tick** a row to show or hide it. The **swatch** shows its colour (two for both signs, a strip for a colour
  scale); click it to choose another colour.
- **+ Add** gives the chosen map another **Isosurface**, a **Slice**, or a **Surface coloured by** another map.
- The **…** button (or a right click) has **Rename** (F2), **Duplicate** (Ctrl + D), **Delete** (Del),
  **Show only this**, **Show all**, **Reset to default**, **Apply this style to all of this kind** (every layer of
  the same kind of data takes this one's colours, opacity and style) and **Remove from view**.
- Drag a map (from this list or from the Project tree) onto an isosurface row to colour the surface by it: the
  ESP on the density.

### Surface

The [isovalue](term:isovalue): the slider, or a number and Enter. Above it is a histogram of the map's values
(how often each value occurs, negative values tinted) with one marker for every isosurface; drag a marker to set
that surface. For densities the button beside the number switches between e/bohr³ and e/Å³, here and on the colour bars. **Both signs** shows
the negative lobe too (orbitals, difference maps).

### Colour and colour ranges

**One colour** (click the swatch), or **By property**: another map of the same run. For a surface that brings its
own colours, such as the ESP surface, **One colour** shows the bare shape. Pick a **Colour scale** from the
painted strips (two-sided scales for signed data, one-sided for the rest); **Reverse** turns it round.

**Range** says which values the ends of the scale stand for:

- **Automatic**: the lowest and highest value on the surface.
- **Symmetric about zero**: the same distance to both sides, so the middle colour is zero. This is the default.
- **Fixed**: the two numbers you type, in the unit the colour bar shows. A decimal comma is read as a point.

An automatic range follows the surface: change the isovalue and the colours shift. **Keep this range** fixes the
range shown now, so that two pictures can be compared colour for colour.

### Style and slice

**Solid**, **Mesh** or **Dots**, the **Opacity**, a material and an outline, and whether the clip plane cuts this
layer.

**Slice** shows a plane through the map, along x, y, z or **free**: then drag the arrow to turn it and the plane to
move it. **Through atoms** lays it through the atoms you have selected, three or more. Untick **Handle** to hide the arrow and
its frame; the plane then stays where it is. While you drag you see a coarser map without lines, and the full one when you let go. **Contour lines**
switches the lines on it on and off; positive ones are solid, negative ones dotted. Beside it, after **every**, you
give the interval between two lines in the unit of the slice's colour bar; empty means a fitting one is chosen. **logarithmic** draws the
lines at 1, 2, 4, 10, 20, 40, … times the lowest one, up to the highest value on the plane: the usual choice for a
Laplacian. The number, now after **from**, is that lowest line: 0.002 gives ±0.002, 0.004, 0.008, 0.02 and so on.

For critical points you choose whether nuclear points and [bond paths](help:view-critical-points) are shown.

A small arrow (↺) appears beside every setting that differs from its default; click it to go back.

### Undo

**Edit › Undo** (Ctrl + Z) and **Redo** (Ctrl + Y), also on the toolbar, take back and repeat changes to the 3D
view: layers, colours, ranges, the molecule's style, hidden atoms, measurements, the clip plane, the background. A slider or a slice plane you drag is one step. The menu names the step it
would undo. Removing a result from the view empties the list of steps.

The styles are ball and stick, sticks, space filling, wireframe and displacement ellipsoids (keys 1 to 5, also on the
toolbar). While critical points are shown, the molecule turns into thin sticks with see-through atoms and surfaces
become see-through, so no point hides inside an atom; it goes back when you hide the points. Click a point to see its
values ([critical points](help:view-critical-points)).

## Selecting, measuring, probing

Click an atom to select it, Ctrl + click for more, Shift + click for its whole molecule. See
[measuring and selecting](help:measuring) for distances, angles, hiding atoms and the probe.

## Clipping

**Clip surfaces** (K, 3D view › Scene extras) cuts the near half of every surface away along a plane through the centre of
the view, so you see inside a density; the molecule stays whole. Drag the plane's handle to move it.

## Pictures and scenes

**Export image…** (Ctrl + Alt + S: size, DPI, background, animations), **Export image again** (Ctrl + Shift + S) and
**Copy image** (Ctrl + Shift + C); see [making figures](help:figures).

## All keys

These come from the viewer itself (the same list as **Help › Keyboard shortcuts**). The window also has Ctrl + O
(open), Alt + Home (all tasks), Ctrl + E (all options), Ctrl + L (log), Alt + R (Run in a task) and F1 (help).
