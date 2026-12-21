# Making figures

## A picture of the 3D view

1. Set up the view: style and labels under **Display › Molecule and crystal**, the surface under **Selected result**.
2. Optional, under **3D view › Look**: **Axes triad**, **Scale bar**, **Depth cue** (far atoms fade),
   **Ambient occlusion** (soft shadows between atoms), **Clip surfaces** (K). **O** gives an orthographic projection,
   usual for crystal structures.
3. **Save image…** (Ctrl + Shift + S, toolbar, File menu) writes a PNG at **twice the size of the 3D view**.
   **Copy image** (Ctrl + Shift + C) puts the same on the clipboard, for a slide. Choosing SVG, PDF or EPS as the file
   type keeps the labels, legends and scale bar as editable text; the 3D part itself stays a picture inside the file.

For more pixels make the 3D view larger first (close the side panels, or maximise the window). Saving draws the scene
again off screen, so it does not disturb the view. The background follows **View › Dark 3D background**; switch it
off for a white figure.

## Settings that print well

- Ellipsoids at **50 %** probability ([crystal tools](help:crystal)), hydrogens as small spheres.
- Labels: **non-hydrogen** rather than all atoms; make atoms smaller with **Atom size** so labels do not overlap.
- A density at 0.05 e/bohr³ and the ESP coloured on it are the usual look; give the colour range in the caption.
- Opacity 60-80 % lets the molecule show through a surface.

## The scene for other programs

**3D view › Export 3D scene…** writes glTF (`.glb`, `.gltf`), OBJ, VRML or POV-Ray (`.pov`): for Blender, a 3D
print service or a ray tracer. The cubes and `.obj` surfaces in the working folder also open directly in VMD,
VESTA and others.

## Plots and tables

- Plots (fingerprint plot, fractal plot, Laplacian along a bond) have **Save image…** under them; every plot,
  including the XCW and DUSK graphs, also has it on right-click. Pick the file type in the dialog: **PNG**, or
  **SVG** / **PDF** drawings whose lines and text stay sharp at any size and can be edited in Inkscape or Illustrator.
  The mouse-over marks are left out.
- Tables: right-click › **Export CSV…** for a spreadsheet, or **Copy whole table** to paste.
