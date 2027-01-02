# User guide

Short steps and pictures, in the order a new user meets things.

The same guide is in the program: **Help › User guide**. **F1** opens help for what you are doing.

## 1 Start it

Unzip, start, and the start page lists every task.

1. Unzip the archive for your system into a folder you can write to.
2. Start `NoSpherA2-GUI.cmd` (Windows), `nosphera2-gui` (Linux) or `NoSpherA2-GUI.command` (macOS).
3. Click **Take the tour** for three guided minutes, or **Not now**.

![The start page on the first start](user-guide/start.png)

A yellow line says the NoSpherA2 library was not found? Choose it with **File › Locate NoSpherA2 library…**.

## 2 Open a structure

Any structure, cube or surface file opens in the 3D view.

1. Click **Open file…** (Ctrl+O), or drop the file on the window.
2. Drag to turn, roll the wheel to zoom, press **R** to reset.
3. Open the **Display** tab, next to **Task**, for style, labels and the crystal.

![A CIF just opened](user-guide/open.png)

### Or build one

**Build a molecule** (start page, or **File › Build a molecule**) puts a molecule together with clicks, or changes the
one shown (a copy of it: the file stays as it is).

![The builder with nothing built yet](user-guide/build-empty.png)

1. Choose an element or a group in the panel.
2. Click an empty spot of the 3D view to place it with its hydrogens, a hydrogen to put it there, or any other atom to
   turn it into that element.
3. **Ctrl + click** two atoms to set the bond between them, one to give it a charge. **Undo** takes back every step.
4. **Clean up** optimises the geometry in the background.
5. **Use this molecule…** saves it as an `.xyz` file and opens it, for DUSK and every task.

![A molecule after the clean-up, its C=O bond selected](user-guide/build.png)

## 3 Run your first task

Make the form-factor table for a refinement with non-spherical atoms (HAR) from the built-in example.

1. Click **Home**.
2. On the card **Form factors for a refinement** click **Try example**.
3. Click **Run**.
4. Read the table under **Results**; the file is `experimental.tscb`.

![The window after the run](user-guide/first-task.png)

In the picture: 1 toolbar, 2 **Project** (tick a file to draw it), 3 3D view, 4 **Task** and **Display**, 5 **Log**, **Jobs** and **Results**.

Your own data: click the card itself and give the three files with **Browse…**.

### Go on to the next project

One project is one folder. The folder button in the toolbar, next to **Open file…**, switches between them.

1. Click the folder button, then **Open folder…** (Ctrl+Shift+O), or drop a folder on the window.
2. Its files appear in the **Project** tree. Tick a map to draw it, double-click anything else to open it.
3. To go back, pick the other folder from the same button: its structure, view, tasks and jobs come back.

Jobs of the folder you left keep running; a message tells you when one has finished.

## 4 Look at results

### A table

Tables and plots open under **Results**.

1. **Home**, then **Try example** on **Atomic charges and populations**, then **Run**.
2. Tick **Colour atoms by charge** and **Show dipole arrows** above the table.
3. Click a column title to sort.
4. Select rows to light up their atoms.
5. Right-click the table for **Copy whole table** or **Export CSV…**.

![Charges in the table and on the atoms](user-guide/results.png)

### Points in the 3D view

Critical points are drawn in the 3D view and listed in a table. Black lines are the bond paths, from each bond
critical point to the two atoms it links.

1. **Home**, then **Try example** on **Critical points and basins (QTAIM, ELI-D)**, then **Run**.
2. Click a point in the 3D view: a card shows its values.
3. Set **Show** to **bond** to list only the bond points.
4. **bond paths** under **Display** hides or shows the black lines.

![Critical points, bond paths and the card of a bond point](user-guide/critical-points.png)

### Where the electrons sit

The most likely arrangements of all electrons at once: the Lewis structures inside a wavefunction.

1. **Home**, then **Try example** on **Where the electrons sit (probability density analysis)**, then **Run**.
2. Click a row of the table: its electrons appear in the 3D view, spin-up red, spin-down blue, one of each on one spot violet.
3. The **Bonds** tab adds up how often each bond is shared evenly (1 : 1) or not (2 : 0).

![The most frequent electron arrangement of water](user-guide/electrons.png)

## 5 The 3D view

### What is in the view

The **Display** tab lists everything that is drawn; click a row to change it.

1. **Home**, then the card **Form factors for a refinement** (it still shows its result).
2. Under **What next?** click **Look at the density and the deformation density as maps**.
3. Both are ticked under **Which maps**: click **Run**.
4. Click into the 3D view and press **Y** to look from the side.
5. Open the **Display** tab and click the row **Isosurface 0.05** under **In the view**.
6. Under **Style** set **Opacity** to 60 %.

![The density, see-through, and its controls](user-guide/density.png)

### Isovalue and colours

Change how big a surface is and which colours it has.

1. In the **Project** tree untick the electron density and tick the deformation density.
2. In the **Display** tab click its **Isosurface** row.
3. Under **Surface** type 0.015 into **Isovalue**, or drag the slider.
4. **Both signs** shows the negative part too.
5. Click a square under **Colour** to change a colour.
6. Set **Opacity** to 70 %.

![The deformation density, both signs](user-guide/deformation.png)

### A plane with contour lines

A map on a plane through the molecule, with lines of equal value.

1. **Home**, then **Try example** on **Maps of the density and related fields**. Under **Which maps** tick only **Laplacian of the density**, then **Run**.
2. In the **Display** tab click its **Isosurface** row and untick the row to hide the surface.
3. Click three atoms in the 3D view with Ctrl held down, then press **Through atoms** under **Slice**: the plane goes through them.
   **View onto plane** in the panel of the selected atoms turns the view to it.
4. Tick **Contour lines**. Positive lines are solid, negative ones dotted.
5. For a map with very large and very small values tick **logarithmic** and type the lowest line, here 0.002.

Without atoms: tick **Show the plane** and choose x, y, z or **free**; with **free** drag the arrow to turn it.
Untick **Handle** to hide the arrow; the plane then stays where it is.

![The Laplacian on a plane with logarithmic contour lines](user-guide/slice.png)

### Looks

A look changes background, shading and outlines of the whole scene in one click.

1. Click **Look** in the toolbar.
2. Click a picture: **Publication** for print, **Dark presentation** for slides.
3. Click **Save current look…** to keep your own.

![The Look pop-up shows the scene in every look](user-guide/look.png)

### Crystals and ellipsoids

All crystal tools are in the **Display** tab under **Molecule and crystal**.

1. Open a CIF.
2. Set **Style** to **Displacement ellipsoids** (key **5**).
3. In the **Crystal** box, under **Ellipsoids**, choose **Octant cut out, with ellipses**.
4. Set **Show** to the unit cell, a packing or a cluster.
5. Tick **hydrogen bonds** or **short contacts** to draw them.

![Displacement ellipsoids with an octant cut out](user-guide/ellipsoids.png)

## 6 Make a figure

The export window draws the view again at the size you ask for.

1. Click the picture icon in the toolbar, **Export image…** (Ctrl+Alt+S).
2. Choose a **Preset**: a journal's column width or a slide.
3. Choose a **Look** and a **Background**.
4. Check the preview, then click **Save…** or **Copy**.
5. Click **Animation…** for a turning molecule as a GIF.

![The export window](user-guide/export.png)

## 7 Calculate a wavefunction (DUSK)

DUSK calculates a wavefunction from an `.xyz` file; no ORCA or Gaussian is needed.

1. **Home**, then the card **Run a quantum-chemical calculation (DUSK)**.
2. Click **Choose .xyz…**, or **Try with example data**; with a structure open, its molecule is already there.
3. Check **Charge** and **Multiplicity**.
4. Choose **Quick look** for a test or **Standard DFT for HAR** for a refinement.
5. Click **Run**.
6. When it has finished, the page goes to the results; **What next?** passes the wavefunction on to another task.

![The results of a quick look](user-guide/dusk.png)

Faster: in most tasks choose **Calculate it now (DUSK)** under **Density from**, and the task runs DUSK first.

### How high is the barrier: energy scan

1. **Home**, then the card **Energy scan: turn, stretch, bend**, and choose a molecule.
2. Say what moves, for example **Turn about a bond**, and click the bond in the 3D view. **Show the motion** plays it.
3. Keep **Relaxed**, choose a method and click **Run**.

![The turn about the central bond of biphenyl, chosen with one click](user-guide/scan.png)

4. The page says how high the barrier is, the curve opens under **Results**; click a point to see that structure.

![The inversion of ammonia and its barrier](user-guide/scan-result.png)

### Transition states, faster: a machine-learned potential searches

The DUSK page also looks for reaction paths and transition states (**Calculation**, under the method). With an expensive functional
a model such as MACE can do the searching; DUSK then calculates the transition states found and their barriers with your method.

1. *File › Machine-learned potentials…*, then **Install one…**. Read the licences, tick those you accept and click **Install**.
   MACE-OMOL-0 is for academic, non-commercial use only.

![The installation: nothing is downloaded before the licences are ticked](user-guide/potentials.png)

2. On the DUSK page choose **Transition states out of this minimum**, and the model under **Search with**.

![DUSK looks for transition states with MACE](user-guide/search-with.png)

3. Click **Run**. Check ions and radicals with a search by DUSK itself: models are often wrong there.

## 8 Fit a wavefunction to X-ray data (XCW)

Fit a wavefunction to your measured data, one λ step after another.

1. **Home**, then **Try example** on **Fit a wavefunction to your X-ray data (XCW)**, then **Run**.
2. Watch the **XCW monitor** under **Results**: one point per λ step.
3. Click a point, then **Density**, **Change from λ = 0** or **Form factors** to see that step.
4. To end early click **Stop after this step**.
5. Click **Export…** to save the table and the graphs.

![The XCW monitor after the example's scan](user-guide/xcw.png)

## 9 Refine or solve a crystal structure (with Olex2)

Two tasks need nothing but a CIF, and Olex2 on this computer. The line at the bottom right names the Olex2 in use.

### Refine with aspherical form factors (HAR)

1. **Home**, then **Try example** on **Refine with aspherical form factors (HAR)**; for your own structure choose its CIF.
2. Under **Settings** choose how the hydrogen atoms are treated; the default suits any data. The molecule is
   calculated in water, roughly as its neighbours in the crystal polarise it; **Surroundings** in step 1 changes that.
3. Click **Run**. Each round is a wavefunction, its form factors and a refinement; the rounds end when the atoms stay.
4. Read step 4: *Converged after … cycles*, with R1 before and after.
5. Go through **What to look at** under **Results**: the refined model beside the one you started from. Click a line to read
   what it means and to see its atoms.
6. Open `<name>_har.res` in Olex2 to go on from there.

![A finished refinement](user-guide/har.png)

![What to look at, before and after the refinement](user-guide/har-check.png)

### Compare settings on one structure

1. **Home**, then **Try example** on **Compare HAR settings on one structure**.
2. Step 1 sets the first refinement. Under **Settings** tick what to try instead: other methods, basis sets, surroundings or
   partitionings. Each tick is one more complete refinement with only that changed.
3. Click **Run**, and read the table under **Results**: a line for each, the first one on top.

![One structure refined with different settings](user-guide/har-compare.png)

**Solve a crystal structure (FLINT)** works the same way: cell, composition and reflections are read from the CIF,
and a new structure comes out.

### Choose the Olex2 and NoSpherA2 to use

1. Click **Olex2: …** at the bottom right.
2. Select a line, then click **Use**. One that cannot be used says why.
3. **Add…** takes a folder or a file that was not found.

![The installations found on a computer](user-guide/installations.png)

## 10 Jobs and the queue

Jobs run one after another; you can start the next while one runs.

1. Start three tasks one after the other: **Try example**, then **Run**, for each.
2. Open the **Jobs** tab; the toolbar counts "1 running, 2 queued".
3. Select a job, then click **Cancel**, **Remove** or **Run again…**.
4. Click **Clear finished** to tidy the list.

![One job running, two queued](user-guide/queue.png)

### Let an AI assistant run jobs

Claude, or another assistant that speaks MCP, can run tasks in your open window.

1. Click **MCP: off** at the bottom right; it then reads **MCP: on**.
2. Click **Copy** in the message above the 3D view and give the command to your assistant once.
   Claude Code: `claude mcp add nosphera2 -- <the command>`.
3. Ask it for a task and name the file, for example "map the ESP of epoxide.gbw".
4. Its jobs appear under **Jobs**, their results in the 3D view.
5. Click **MCP: on** to switch it off again.

![An assistant's job in the window](user-guide/assistant.png)

## 11 When something goes wrong

A failed job says why, and the help says what to do.

1. Read the red message above the 3D view.
2. Click **What does this mean?** for the cause and the fix.
3. Click **Show details** for the end of the log.

![A failed job explains itself](user-guide/failure.png)

Everything else is in the Help panel: press **F1**, then **Contents**.
