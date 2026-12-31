# Making figures

## A picture of the 3D view

1. Set up the view: style and labels under **Display › Molecule and crystal**, the surfaces under **Display › In the view** (click a row for its controls).
2. Choose a look: **Publication** (white, matt, black outlines) or **Illustrative** (flat, like a drawing) for
   print, **Dark presentation** for slides: the **Look** button in the toolbar of the 3D view. See [looks, materials and colours](help:looks).
3. Optional, under **3D view › Scene extras**: **Axes triad**, **Scale bar**, **Ambient occlusion** (soft shadows where
   atoms and surfaces meet, which show depth), **Clip surfaces** (K), **Save colour bar…** (the colour bar alone as an
   SVG or PDF drawing). **O** gives an orthographic projection, usual for crystal structures.
4. **Export image…** (Ctrl + Alt + S, toolbar, File menu) opens the export window. It stays open while you turn the
   molecule; **Refresh preview** shows the view as it is now.
5. Choose the size, look at the preview on the left, then **Save…** or **Copy**.

The picture is drawn again off screen at the size you ask for, so it does not depend on the size of the window, and
text and lines keep their proportions.

| Setting | What it does |
|---|---|
| **Preset** | *Screen* (the view as it is), *Slide 16:9* (1920 x 1080 px), and the column widths of RSC (8.3 / 17.1 cm), Elsevier (9 / 19 cm) and ACS (3.25 / 7 in) journals at 300 DPI. Changing anything below makes it *Custom*. |
| **Width**, **DPI** | The width in pixels, cm or inches. DPI: 300 for pictures, 600 for line drawings, or type a value. The line below says the size in pixels and in cm. |
| **Shape** | *As view*, a fixed ratio (1:1, 4:3, 3:2, 16:9), or *Crop to content*: only what is drawn, with the **Margin** around it; the width stays as chosen and the height follows. |
| **Background** | *As shown*, *White* (plain white, dark text) or *Transparent* (for a slide or a composed figure). |
| **Look** | *As shown*, or a built-in or saved [look](help:looks) put on for the picture only; the view keeps its own. |
| **Supersampling** | Draws the picture 2 or 3 times larger and scales it down: smoother edges, slower. |
| **Include** | Leave out the colour bars, the scale bar or the labels without changing the view. |

The longer edge, times the supersampling, can be at most 8192 pixels; the window says so when a size is too large.

### File types

- **PNG**: the usual choice; keeps transparency.
- **TIFF** (LZW compressed): what many journals ask for.
- **JPEG** (quality 95): small files; it cannot be transparent, so choose another background first.
- **WebP**: small files for web pages.
- **PDF**: one page of exactly the picture's size (width in cm at the DPI), with the picture inside.

Every file stores its DPI, so it arrives in Word, PowerPoint or LaTeX at the width you chose.

The 3D picture is always made of pixels: there is no SVG or EPS of the 3D view any more (those files only wrapped
the same pixels). For a sharp print use 600 DPI. Plots and colour legends are still saved as true drawings, see
below.

### Copy, and export again

- **Copy** (in the window) puts the picture on the clipboard with its transparency: paste it into PowerPoint or
  Word. **Copy image** (Ctrl + Shift + C) copies the view at twice its size without opening the window.
- **Ctrl + Shift + S** saves the next picture with the settings of the last one, under the next free name
  (`view.png`, `view-2.png`, `view-3.png`). Before anything was saved it opens the window.

### Several pictures at once

Under **Save** choose **Each saved view** (one picture per named view) or **Each object alone** (one per shown
cube or surface, the others hidden). The files are named after what you type: `fig_top.png`, `fig_rho.png`. The window asks before it
replaces any of them.

### A figure you can open again

Tick **Embed session (contains file paths)** and save a PNG or TIFF. The file then also holds the scene: which
files were shown, isovalues, colours, the camera. **File › Open session from image…** brings that scene back,
as long as the files are still where they were. The picture carries the paths of your files (not their content):
leave the box unticked for a picture you pass on.

## Animations

**Animation…** in the export window, or **Animate…** under a table of vibrations ([DUSK](help:dusk) frequencies), a
[reaction path](help:view-reaction) or a scan:

- **Turntable**: once around the vertical of the view.
- **Rock**: 20° to each side and back.
- **Vibration**: the atoms move along the selected mode (the largest step is 0.3 Å; the structure itself is not
  changed).
- **Reaction path** or **Relaxed scan**: through the structures and back; bonds are drawn as they form and break.

Set the number of frames, how long one loop takes and the width, **Play** it in the window, then **Save…** as
**GIF**, **animated PNG** (`.apng`, keeps transparency) or **WebP**. **MP4** video is offered when the program
`ffmpeg` is installed. Background, labels and colour bars follow the export window. A GIF or MP4 has no
transparency: a transparent background becomes white there.

## Settings that print well

- Ellipsoids at **50 %** probability ([crystal tools](help:crystal)), hydrogens as small spheres; the style with an
  octant cut out shows their shape best in print.
- Labels: **non-hydrogen** rather than all atoms; make atoms smaller with **Atom size** so labels do not overlap.
- A density at 0.05 e/bohr³ and the ESP coloured on it are the usual look; give the colour range in the caption.
- Opacity 60-80 % lets the molecule show through a surface.
- Background **White** for a paper, **Transparent** for a slide with its own background.

## The scene for other programs

**Export 3D scene…** (export window, or the 3D view menu) writes glTF (`.gltf`), OBJ, VRML, X3D or POV-Ray
(`.pov`): for Blender, a web page, a 3D print service or a ray tracer. Lengths in the file are in ångström. The
file holds the atoms, bonds and surfaces; labels, colour bars, legends and the scale bar are not part of it. The
cubes and `.obj` surfaces in the working folder also open directly in VMD, VESTA and others.

## Plots and tables

- Plots (fingerprint plot, fractal plot, Laplacian along a bond) have **Save image…** under them; every plot,
  including the XCW and DUSK graphs, also has it on right-click. Pick the file type in the dialog: **PNG**, or
  **SVG** / **PDF** drawings whose lines and text stay sharp at any size and can be edited in Inkscape or Illustrator.
  The mouse-over marks are left out.
- Tables: right-click › **Export CSV…** for a spreadsheet, or **Copy whole table** to paste.
