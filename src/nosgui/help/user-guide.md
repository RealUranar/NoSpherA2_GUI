# User guide

Short steps and pictures, in the order a new user meets things.

The same guide is inside the program: **Help › User guide**. **F1** opens help for whatever you are doing.

## 1 Start it

Unzip, start the launcher, and the start page lists every task.

1. Unzip the archive for your system into a folder you can write to.
2. Start `NoSpherA2-GUI.cmd` (Windows), `nosphera2-gui` (Linux) or `NoSpherA2-GUI.command` (macOS).
3. Click **Take the tour** for three guided minutes, or **Not now**.

![The start page on the first start](user-guide/start.png)

On Linux the `README.txt` in the zip lists the system packages it needs. If a yellow line says the NoSpherA2
library was not found, choose it with **File › Locate NoSpherA2 library…**.

## 2 Open a structure

Any structure, cube or surface file opens in the 3D view.

1. Click **Open file…** (Ctrl+O), or drop the file on the window. A CIF opens as complete molecules in its cell.
2. Drag to turn, wheel to zoom, **R** to reset. **X**, **Y**, **Z** look along an axis.
3. Open the **Display** tab (next to **Task**) for style, labels and the crystal.

![A CIF just opened](user-guide/open.png)

## 3 Run your first task

The form-factor table for a refinement with non-spherical atoms (HAR), from the built-in example.

1. Click **Home**, then **Try example** on the card **Form factors for a refinement**.
2. Click **Run**.
3. Read the table under **Results**. The file, `experimental.tscb`, is what Olex2 refines against.

![The window after the run](user-guide/first-task.png)

The numbers in the picture:

1. **Toolbar**: Home, Open file…, Style, Look, Export image…; on the right the running jobs and Help.
2. **Project**: the structure, the task's files, every job with its files. Tick a file to draw it.
3. **3D view**.
4. **Task** and **Display**: the four steps of the task; how the view looks.
5. **Log**, **Jobs**, **Results**.

With your own data, give the three files with **Browse…** in step 1. They must describe the same structure.

**View › Reset layout** puts moved panels back.

## 4 Look at results

Tables and plots open under **Results**; maps and points are drawn in the 3D view.

1. **Home**, **Try example** on **Atomic charges and populations**, **Run**.
2. Tick **Colour atoms by charge** and **Show dipole arrows** above the table.
3. Click a column title to sort. Type in **Filter rows…** to find rows. Select rows to light up their atoms.
4. Right-click the table for **Copy selection**, **Copy whole table** and **Export CSV…**.

![Charges in the table and on the atoms](user-guide/results.png)

5. **Home**, **Try example** on **Critical points and basins (QTAIM, ELI-D)**, **Run**.
6. Click a point in the 3D view: a card shows its values.

![A bond critical point and its card](user-guide/critical-points.png)

**F1** on a table says how to read it.

## 5 The 3D view

### What is in the view

The **Display** tab lists everything that is drawn; click a row to change how it looks.

1. Open the first task again: **Home**, then its card.
2. Under **What next?** click **Look at the density and the deformation density as maps**.
3. Under **Which maps** tick **Deformation density** as well. Click **Run**.
4. Click into the 3D view and press **Y** to see the complex from the side.
5. Open the **Display** tab. Under **In the view** click the row **Isosurface 0.05**.
6. Under **Style** set **Opacity** to 60 %: the molecule shows through.

![The density, see-through, and its controls](user-guide/density.png)

### Isovalue and colours

A surface is drawn where the map has one value, the isovalue; a smaller value gives a larger surface.

1. In the **Project** tree untick the electron density and tick the deformation density.
2. Click its **Isosurface** row in the **Display** tab.
3. Under **Surface** type 0.015 into **Isovalue**, or drag the slider.
4. **Both signs** shows the negative part too. The two squares under **Colour** set the colours.
5. Set **Opacity** to 70 %.

![The deformation density, both signs](user-guide/deformation.png)

To colour a surface by another map, choose it under **Colour › By property**. If the colours come out nearly
white, set **Range** to **Fixed** and type the two ends.

### Looks

A look changes background, shading and outlines of the whole scene in one click.

1. Click **Look** in the toolbar.
2. Click a picture: **Publication** for print, **Dark presentation** for slides.
3. **Save current look…** keeps your own under a name.

![The Look pop-up shows the scene in every look](user-guide/look.png)

### Crystals and ellipsoids

All crystal tools are in the **Display** tab, under **Molecule and crystal**.

1. Open a CIF.
2. Set **Style** to **Displacement ellipsoids** (key **5**).
3. In the **Crystal** box, under **Ellipsoids**, choose **Octant cut out, with ellipses**.
4. **Show** switches to the asymmetric unit, the unit cell contents, a packing or a cluster.
5. Tick **hydrogen bonds** or **short contacts** to draw them.

![Displacement ellipsoids with an octant cut out](user-guide/ellipsoids.png)

### Select, measure, keep a view

- Click an atom to select it; Ctrl+click adds one, Shift+click takes the whole molecule.
- A box in the **Display** tab then gives the selected atoms their own **Style**, **Colour…** or **Label**.
- **M**, then two atoms: a distance. **Shift+M**: an angle. **Esc** ends measuring.
- **Views**, at the top left of the view: **Save this view** (Ctrl+B) keeps the camera position.
- Ctrl+Z takes back any change to the view.

## 6 Make a figure

The export window draws the view again at the size you ask for.

1. Click **Export image…** in the toolbar (Ctrl+Alt+S).
2. Choose a **Preset**: a journal's column width, or a slide.
3. Choose a **Look** and a **Background** for the picture; the view keeps its own.
4. Check the preview. **Save…** writes PNG, TIFF, JPEG, WebP or PDF; **Copy** puts it on the clipboard.
5. **Animation…** makes a turntable or a rocking molecule as GIF, animated PNG or WebP.

![The export window](user-guide/export.png)

A plot is saved with a right-click, **Save image…**.

## 7 Calculate a wavefunction (DUSK)

No ORCA or Gaussian at hand: DUSK, NoSpherA2's own quantum chemistry, calculates the wavefunction from an
`.xyz` file.

1. **Home**, then the card **Run a quantum-chemical calculation (DUSK)**.
2. Click **Choose .xyz…**. If a structure is open, the panel has taken its molecule already.
3. Check **Charge** and **Multiplicity**.
4. Choose **Quick look** for a test, **Standard DFT for HAR** for a refinement.
5. Click **Run**.
6. Under **What next?** hand the wavefunction to form factors, maps or the bonding analysis.

![DUSK after a quick look](user-guide/dusk.png)

Shorter: in most tasks, step 1 has **Density from**. Choose **Calculate it now (DUSK)** there and the task runs
DUSK first.

## 8 Fit a wavefunction to X-ray data (XCW)

An XCW fit pulls a wavefunction towards your measured data in steps of the weight λ.

1. **Home**, **Try example** on **Fit a wavefunction to your X-ray data (XCW)**, **Run**.
2. Watch the **XCW monitor** under **Results**: one point per λ step.
3. Click a point. **Density**, **Change from λ = 0** and **Form factors** show that step.
4. To end early, tick **Stop when the target is reached** or click **Stop after this step**.
5. **Export…** saves the table and the graphs.

![The XCW monitor after the example's scan](user-guide/xcw.png)

## 9 Jobs and the queue

Jobs run one after another; you can queue the next one while the first runs.

1. Click **Run** in one task, open another task and click **Run** again.
2. Open the **Jobs** tab. The toolbar counts the jobs: "1 running, 2 queued".
3. Select a job for **Cancel**, **Remove** or **Run again…**. **Clear finished** tidies the list.

![One job running, two queued](user-guide/queue.png)

## 10 When something goes wrong

A failed job says why, and the help says what to do about it.

1. Read the red message above the 3D view.
2. Click **What does this mean?** for the cause and the fix.
3. Click **Show details** for the end of the log.

![A failed job explains itself](user-guide/failure.png)

Everything else is in the Help panel: press **F1**, then **Contents**. **Which task do I need?** starts from your
goal, **When something goes wrong** lists every message, the **Glossary** explains the words, and
**Help › Keyboard shortcuts** lists the keys.
