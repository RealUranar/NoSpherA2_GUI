# User guide

This guide is for you if you have never used NoSpherA2. You may have heard of Hirshfeld atom refinement, but you do
not need to know NoSpherA2's command line: every task here is a form that leads you through four steps.

The same guide is inside the program: **Help › User guide**. Press **F1** anywhere for help on what you are doing.

## 1 Getting started

### Install

Unzip the archive for your system into a folder whose path you can write to, and start the launcher in it:

- Windows: `NoSpherA2-GUI.cmd`
- Linux: `nosphera2-gui` (the `README.txt` in the zip lists the system packages it needs)
- macOS: `NoSpherA2-GUI.command`

Nothing else is needed: Python, the NoSpherA2 library and DUSK's basis-set files are inside the zip.

### First start

The window opens on the **start page**: one card per task, grouped into Refinement, Maps and surfaces, Analysis and
Tools, with a search box and your recent jobs and files. A blue line offers the tour. Each card's *Needs* line says
what you must bring; where the wavefunction can also be calculated here (DUSK) or predicted (SALTED) from the
molecule, it says so ([where the density comes from](help:sources)).

![The start page on the first start](user-guide/start.png)

If a yellow line says *The NoSpherA2 library was not found*, use **File › Locate NoSpherA2 library…** and choose
`NoSpherA2.dll` (Windows) or `libNoSpherA2.so` (Linux). Without it you can open and look at files, but not run tasks.

### The tours

**Take the tour** runs one complete task with example data in about three minutes: you pick a task, fill in the
example, look at the molecule, read two settings, press Run, and change how the result looks. The tour dims the
window except the control it talks about and moves on by itself when you have done what it asks. A step that waits
for you has **Skip this step**; **Esc** (or **Skip tour**) ends the tour.

**Help › Tours** has five: your first task, the 3D viewer, looking at a crystal, reading results, and running a
calculation with DUSK.

![The tour points at one control at a time](user-guide/tour.png)

## 2 The window

![The main window after a task has run](user-guide/window.png)

1. **Toolbar**: Home (all tasks), Open file, the style of the molecule, the **Look** of the whole scene, labels,
   measuring, reset view, save image;
   on the right the running jobs, dark mode and Help.
2. **Project**: the structure on screen, the files of the current task, and every job with the files it made.
   Tick a result to draw it in 3D.
3. **3D view**: the molecule or crystal and every result you ticked.
4. **Task / Display**: the task you are doing (or the start page); under **Display** the list of what is in the view on
   top, the controls of the row you click there, and the molecule and crystal below.
5. **Log, Jobs, Results**: what NoSpherA2 writes while it runs, the queue of jobs, and one list of result tables
   and plots.

The Project and the bottom panel appear with your first job. Drag the panels' title bars to move them;
**View › Reset layout** puts them back.

## 3 Your first task: maps of the density

Every task has the same four steps: **1 Inputs**, **2 Settings**, **3 Run**, **4 Results**. A step's badge turns
into a tick when it is complete; Run stays disabled, with the reason next to it, until everything is there.

1. On the start page click **Maps of the density and related fields**.
2. Click **Try with example data**. A small molecule (an epoxide computed with ORCA, `epoxide.gbw`) is copied to your
   user folder and filled in, and the molecule appears in 3D.

   ![Step 1: the input](user-guide/maps-inputs.png)

3. Look at step 2. **Which maps** has *Electron density* ticked; **Grid spacing** is 0.5 Å so the example takes
   seconds. Each **?** explains its setting and when to change it. **Settings:** at the top offers presets.

   ![Step 2 and 3: settings and Run](user-guide/maps-settings.png)

4. Press **Run**. While the job runs, Run turns into **Cancel** and step 3 shows the progress; the bottom panel opens
   on the Log. When the job ends, the density appears in 3D, steps 1 and 2 fold into one line each (click one to
   open it again), and step 4 lists the file it made (`epoxide_rho.cube`) with **Show** and **Adjust the look**.

   ![The result](user-guide/maps-result.png)

5. Click **Adjust the look** (or open the **Display** tab). The result is a row under **In the view**; below it,
   under **Surface**, drag the **Isovalue** slider or type a value: the surface encloses everything denser than
   that; smaller values give larger, rounder surfaces. **Colour** (one colour or by another map), **Style** (opacity,
   material) and **Slice** are there too; **Molecule and crystal** below sets
   the style of the atoms.

   ![Display: what is in the view on top, the molecule below](user-guide/display.png)

6. Under **What next?** the task suggests follow-ups that take this run's files over, such as critical points and
   basins from the same wavefunction.

For your own molecule, give your own wavefunction with **Browse…** (or drop the file on the task). ORCA writes a
`.gbw`; Gaussian's `formchk` makes a `.fchk`; if Olex2 ran ORCA for a HAR, look in the `olex2/Wfn_job` folder next to
your structure. **Where your files come from** in the Help panel (F1, then **Contents**) lists every kind. Only the molecule as `.xyz`? Choose
**Density from › Calculate it now (DUSK)** in step 1 (section 13).

## 4 Presets and repeating a job

**Settings:** at the top of step 2 lists *Default settings*, the built-in presets of the task (for maps *Fast preview*
and *Every field at once*) and your own. Choose one and the line below says what it changed; change something
afterwards and the box shows *(modified)*.

![A preset chosen in step 2](user-guide/presets.png)

- **Save as…** keeps the current settings under a name. **⋯** renames or deletes your presets, **exports** one as a
  `.json` file for your group and **imports** one; **Reset to defaults** goes back.
- A task opened again starts with the settings of its last run (*Using your settings from last time · Reset*).
- To repeat a job, right-click it in the Project tree › **Run again with these settings…**, or select it in the Jobs
  tab › **Run again…**, or click it under *Recent* on the start page. The task opens with the job's files and
  settings, **not yet run**: check, then press Run. Files that have gone are named above the task.

A new form-factor table never overwrites an earlier one: `experimental.tscb` already in the folder is kept as
`experimental_1.tscb` (then `_2`, …).

## 5 The job queue

Press Run in one task, go on and press Run in the next: the jobs wait and run one after another (NoSpherA2 writes
fixed file names, so two jobs in one folder would collide). Step 3 says *Queued: 1 job ahead*, then *Running*;
the toolbar shows *1 running, 2 queued*.

![Three jobs: one running, two queued](user-guide/queue.png)

The **Jobs** tab lists every job of the session with its status (Queued, Running, Done, Failed, Cancelled; Stopped early: an XCW fit ended at its target), start and
duration: **Cancel**, **Remove**, **Run again…**, **Clear finished**. A cancelled job keeps the previous results in its
task, marked *From the previous run*; a failed or cancelled job does not stop the queue. Closing the window while a
job runs or waits asks first, then cancels it.

## 6 The tasks

**Which task do I need?** in the Help panel (F1, then **Contents**) starts from your goal: refine with aspherical form factors, a picture of the
density or ESP, atomic charges, bonding, disorder, no wavefunction yet. Each task's help page (F1 while it is open)
says what each input is and where it comes from, explains every setting, says what you get and what to do with it,
and lists the common problems with their fix.

### Refinement

These tasks make the form-factor table (`.tsc` / `.tscb`) for a refinement with non-spherical atoms (HAR) in Olex2.
Use *Form factors for a refinement* when you have a wavefunction, the CIF and the `.hkl`; the others cover tables
without an `.hkl`, disorder, fitted and machine-learned densities, X-ray constrained wavefunctions and table tools.

**Worked example: form factors for a refinement.**

1. Start page › **Form factors for a refinement** › **Try with example data**. This fills in a copper complex:
   the wavefunction `test.wfn`, the model `test.cif` and the reflections `test.hkl`.
2. In step 2 the example sets **Accuracy** to *Low (quick test)*; for a real refinement keep *Normal*. Leave
   **Partitioning** at *Hirshfeld (standard)* unless you want to compare schemes. **Charge** and **Spin multiplicity**
   must be those of the calculation.
3. Press **Run**. The table, `experimental.tscb`, is written next to the CIF; its summary opens under **Results**:
   the number of atoms must be that of your asymmetric unit.
4. In Olex2, select this table in the NoSpherA2 tab (or point `olex2.refine` at it) and refine as usual.

![A finished form-factor table](user-guide/tsc-result.png)

The three files must describe the same structure: the wavefunction computed at the atom positions of the CIF. If they
do not match, the job stops with "0 asym atoms is imposible!"; **What does this mean?** on the red message explains it.

**X-ray constrained wavefunction (XCW).** *Fit a wavefunction to your X-ray data* runs a scan over the weight λ
(lambda) with which the measured structure factors pull on a Hartree-Fock wavefunction. While it runs, the **XCW
monitor** under **Results** fills in step by step and step 3 says "Step k of n, λ = …"; how to read it and how to
choose λ is under *The XCW monitor* in section 7. Each step leaves its table (`NA2_<lambda>.tscb`, λ in
millionths) and its wavefunction; keep the one you choose.

### Maps and surfaces

Maps of the density and its relatives (section 3), the electrostatic potential on the molecular surface, Hirshfeld
surfaces with fingerprint plots, non-covalent interactions, Fukui functions, density differences and Hirshfeld atom
densities. Results are cubes (`.cube`) and surfaces (`.obj`) that the 3D view draws.

For a **Hirshfeld surface** you need the molecule and its surroundings as two `.xyz` files. With a CIF open in the 3D
view, the task offers **Make asu.xyz and pack.xyz**, which writes both from the crystal.

### Analysis

Numbers on bonding: critical points and QTAIM / ELI-D basins, natural bond orbitals and resonance, charges, bond
indices, localised orbitals, energy decompositions, interaction energies and polarisabilities. Section 7 shows how to
read each result.

**Worked example: critical points and basins.**

1. Start page › **Critical points and basins (QTAIM, ELI-D)** › **Try with example data** (the epoxide again).
2. **What to compute**: *QTAIM and ELI-D basins*. The example also ticks *Split each ELI-D basin into atoms and
   orbitals*. The preset *Critical points only* takes seconds and needs no grid.
3. Press **Run**. The critical points are drawn in 3D; while they are shown the molecule turns into thin sticks so
   none hides inside an atom. The tables open under **Results**.

Keep the grid spacing at 0.05 Å or finer for basins: a coarser grid can invent attractors in the middle of bonds.

### Tools

Convert a wavefunction (to `.wfn`/`.wfx`, a Gaussian checkpoint, an NBO input), convert and evaluate cubes (with the
fractal dimension of a residual map), convert, merge or relabel form-factor tables, and check a SALTED model against
your molecule. No wavefunction yet? DUSK (section 12), or let the task calculate or predict the density (section 13).

## 7 Reading the results

Tables and plots open under **Results** in the bottom panel: the list on the left has one entry per result, the
chosen one fills the rest. A result with several parts has **buttons** above it to switch between them; **×** closes
it. In every table, click a column title to sort, type in the filter box to find rows, select rows to light up their
atoms in 3D, and right-click for **Copy selection**, **Copy whole table** and **Export CSV…**. F1 on a table opens the
page that explains it.

Results belong to the structure they were computed for: open another structure and they leave the 3D view; they come
back with their structure.

### Critical points

Points where the gradient of the density is zero (Bader's QTAIM): nuclear, bond, ring and cage points, with the
density and its Laplacian (negative: shared, covalent; positive: ionic or closed-shell contacts), the ellipticity and
the bond path. The line above the table checks that the set is complete (Poincaré-Hopf: 1 for a molecule). Selecting
a row centres the view on the point.

![Critical points and their table](user-guide/basins-result.png)

### QTAIM atoms, delocalisation and ELI-D basins

**QTAIM atoms**: electrons, charge and volume of each atom; the **localisation index** (LI, electrons that stay
on the atom) and the **delocalisation index** (DI, half the electrons it shares). **Colour atoms by QTAIM charge** colours the
molecule. **Delocalisation** (only when NoSpherA2 writes `<name>.basins.json`; from the logs of the bundled library the
QTAIM atoms table gives the indices per atom): δ(A,B), the electron pairs two atoms share (about 1 for a single bond, 2 for a double bond), as a
matrix and a list. **ELI-D basins** (Kohout's electron localisability): electrons in each core, bond and
lone pair, about 2 for a single bond or lone pair; select a basin to see which atoms and orbitals its electrons come
from.

![QTAIM atoms: charges, localisation and delocalisation indices](user-guide/delocalisation.png)

### Natural bond orbitals

Weinhold's NBO analysis: **Charges** (natural charges), **Orbitals** (bonds BD, antibonds BD\*, lone pairs LP, cores
CR; occupancy near 2 for a filled one, the hybrid composition), **Donor-acceptor** (E(2) in kcal/mol: how strongly a
filled orbital gives electrons into an empty one) and **Resonance** (weights of the resonance structures, bond
orders). Compare resonance structures by rank and quote the threshold with any weight.

![Natural bond orbitals](user-guide/nbo-result.png)

### Charges and atomic multipoles

One row per atom: the charge (negative: the atom gained electrons), for a density partition also the atomic dipole and
quadrupole. **Colour atoms by charge** colours the molecule red (negative) to blue (positive); **Show dipole arrows**
draws the atomic dipoles. Different schemes give different numbers: compare trends within one scheme.

![MBIS charges with dipole arrows](user-guide/charges-result.png)

### Bond indices (Roby-Gould)

Gould and Roby's indices per bond: **covalent** (electron pairs shared, about 1 for a single bond), **ionic** (charge
passed across the bond), **total** (about 1 for a single, 2 for a double bond) and the **covalency** in %
(covalent² / total²: 100 % purely covalent, 0 % ionic). With groups, one index between whole fragments.

![Bond indices of NH3BH3](user-guide/rgbi-result.png)

### Bond energy (EQC)

Rahm and Hoffmann's decomposition of a bond energy at fixed nuclei: the upper bar is the bond energy, the lower bar
its two parts, the **covalent** change in the electrons' binding energy and the **ionic** change in the classical
repulsions. The line above gives covalency and ionicity in %; the tables give every term per molecule and fragment.

![EQC of the C-C bond of ethane](user-guide/eqc-result.png)

### Interaction energies and the lattice energy

One row per neighbour of the reference molecule, strongest first: the symmetry that makes the partner, the distance,
and the electrostatic, polarisation, dispersion, repulsion and exchange terms with their total (negative holds the pair
together). Selecting a pair centres the view between the molecules. The **lattice energy** above the table is the sum
over all pairs within the radius of the job file's `lattice` line, halved, per molecule. The numbers are a model:
good for ranking contacts.

![Pair energies in the epoxide crystal](user-guide/interaction-result.png)

### Polarisabilities

How easily each atom's electrons are pushed by a field, as a volume (bohr³ or Å³): isotropic value and anisotropy per
atom, the molecule last; select an atom for its tensor and principal axes. **Atoms by** chooses the partitioning,
**Part** the atom's own response (α_p) or the charge flowing between atoms (α_c).

![Atomic polarisabilities](user-guide/polarizability-result.png)

### Laplacian along a bond

The Laplacian ∇²ρ along the chosen bond: negative where electrons are concentrated (covalent), positive where they are
depleted. Near the nuclei the curve dives: that is the atoms' cores.

![The Laplacian along a bond](user-guide/profile-result.png)

### Fractal plot

From a residual-density map (Meindl and Henn's fractal dimension): pure noise gives one symmetric parabola with its
top near 3; shoulders, a tilt or a low top point to errors in the model or the data. e_gross counts all residual
electrons.

![Fractal plot of a residual map](user-guide/fractal-result.png)

### Hirshfeld surface and fingerprint plot

Spackman and Jayatilaka's Hirshfeld surface, coloured by d_norm (red: contacts shorter than the van der Waals radii),
and its fingerprint plot: every surface point by its distance to the nearest atom inside (d_i) and outside (d_e).
Two sharp spikes are hydrogen bonds; the broad middle is H···H contacts.

![Hirshfeld surface and fingerprint plot](user-guide/fingerprint-result.png)

### The XCW monitor

The fit against λ fills the top: the goodness of fit (GooF) of every converged step, the λ axis already spanning the
whole planned scan, the running step marked. The dashed **target** line (GooF 1.0 unless you change it) is the window's
own reference: NoSpherA2 itself has no target and runs every planned step. The sentence above says where the scan
stands and, while the last three steps fall steadily, where a straight line through them would meet the target (the
curve flattens, so later).

To end the scan early, tick **Stop when the target is reached** (remembered) or press **Stop after this step**. The
window waits until the step has written its files and ends the next one, which NoSpherA2 had already begun; the job
then counts as finished, with a note such as "Stopped at λ = 0.02: GooF 4.11 reached the target 4.2. The step that
was running (λ = 0.03) was ended and has no files." **Cancel** still cancels the run. **Larger** gives the monitor
nearly the whole height of the window, **Smaller** half again. Below, in tabs:

- **Cost against gain**: E(λ) − E(0), the energy given up for the better fit, against λ and against the GooF. Where
  the second curve turns steep, more agreement costs much energy and starts fitting noise: a good place to stop.
- **R factors**: R1 of the reflections in the fit, R1 of all and wR2.
- **A² (gaussian_halt)**, with that keyword in the settings: how noise-like the residuals are (lower is better). The
  dashed line is NoSpherA2's recommended λ*, the step with the lowest A²; when A² still falls at the end NoSpherA2
  extends the scan by up to six steps, and a λ* at the very end is a boundary value, not a minimum.
- **SCF of the step**: the running step's iterations, so a slow step shows itself.
- **Reflections** (written by default, *Write F_obs and F_calc of every step*): observed against calculated
  amplitudes, the residual in σ against resolution and the worst reflections; point at a dot for its h k l.
- **CASCI**, for a CASCI fit: determinant weights and natural occupations against λ.

Click a point to select that step everywhere. **Density** draws its electron density in 3D; **Change from λ = 0**
draws its density minus the plain Hartree-Fock one as a +/− isosurface (both are computed in the job's folder in a
second or so); **Form factors** opens its table; **What next?** carries its wavefunction to another task. A step
reached with a halved λ step after a failed one has no files, and the strip says so. In the Project tree each step's
four files sit under one folded node, "λ = 0.01" with its GooF beside it. **Export…** saves the lambda table as CSV
(every column, to all digits where the log has them), the GooF graph or the open tab's graphs as PNG pictures or
SVG / PDF drawings. An earlier fit opens the same way: double-click its `NoSpherA2.log` or `SCF.log` in the Project
tree.

![The XCW monitor after the example's scan](user-guide/xcw-result.png)

## 8 The 3D viewer

Open any structure, cube or surface with **File › Open** (Ctrl+O), by dropping it on the window, or from **File ›
Open recent**. A CIF opens as a crystal. Click into the view first so its keys work.

- **Rotate**: left-drag, or the arrow keys. **Zoom**: wheel or right-drag. **Move**: middle-drag or Shift+drag.
- **Reset** the view: R. **View along** x, y, z: X, Y, Z (a, b, c of a crystal: A, B, C).
- **Clip surfaces** (K) cuts the near half of every surface away so you see inside; **Probe** (P) reads the values of
  the maps at a click.

All keys and mouse actions:

<!-- shortcuts -->
| Key or mouse | Does |
| --- | --- |
| Left drag | rotate |
| Right drag / wheel | zoom |
| Middle drag / Shift+drag | pan |
| Click | select an atom |
| Ctrl+Click | add or remove an atom |
| Shift+Click | select the whole molecule |
| R | Reset view |
| F | Fit to selection |
| O | Orthographic projection |
| Space | Spin |
| Shift+Space | Rock |
| + | Zoom in |
| - | Zoom out |
| Left | Rotate left |
| Right | Rotate right |
| Up | Rotate up |
| Down | Rotate down |
| L | Atom labels |
| H | Show hydrogens |
| M | Measure distance |
| Shift+M | Measure angle |
| Ctrl+Shift+M | Measure dihedral |
| P | Probe field values |
| Esc | End tool |
| Ctrl+Shift+Del | Clear measurements |
| Ctrl+A | Select all atoms |
| Ctrl+Shift+A | Select none |
| Ctrl+I | Invert selection |
| Ctrl+H | Hide selected atoms |
| Shift+H | Show only selected atoms |
| Ctrl+Shift+H | Show all atoms |
| K | Clip surfaces |
| Ctrl+Alt+S | Export image… |
| Ctrl+Shift+S | Export image again |
| Ctrl+Shift+C | Copy image |
| 1 | Ball and stick |
| 2 | Sticks |
| 3 | Space filling |
| 4 | Wireframe |
| 5 | Displacement ellipsoids |
| X | View along x |
| Y | View along y |
| Z | View along z |
| A | View along a |
| B | View along b |
| C | View along c |
| Shift+A | View along a* |
| Shift+B | View along b* |
| Shift+C | View along c* |
<!-- /shortcuts -->

## 9 Crystal tools

A CIF opens as complete molecules in the frame of the unit cell. **Display › Molecule and crystal › Crystal** (and the
**3D view › Crystal** menu) sets what to show: the asymmetric unit, complete molecules, the unit-cell contents, a
**packing** of cells (with whole molecules) or a **cluster** around the molecule; **hydrogen bonds** (dashed blue) and
**short contacts** (dashed red), listed by **3D view › Crystal › Table of contacts**; the **disorder** part; symmetry
codes in labels. **Help › Tours › Looking at a crystal** walks through it.

![The epoxide crystal packed, with hydrogen bonds](user-guide/crystal.png)

**Displacement ellipsoids**: style *Displacement ellipsoids* (key 5) and the probability under **Ellipsoids**
(30, 50, 70 or 90 %); hydrogens as small spheres. Atoms with non-positive-definite displacement parameters are named
and drawn as cubes.

![Displacement ellipsoids at 50 %](user-guide/ellipsoids.png)

For a Hirshfeld surface, **Make asu.xyz and pack.xyz** above the task writes the molecule and its neighbours within
4 Å from the crystal shown. DUSK takes the complete molecules of the asymmetric unit.

## 10 Measuring and selecting

- **Select**: click an atom (the status bar names it and, for a crystal, the symmetry that made it); Ctrl+click adds,
  Shift+click takes the molecule. Ctrl+H hides the selection, Shift+H shows only it, Ctrl+Shift+H shows all.
- **Measure**: M (distance), Shift+M (angle), Ctrl+Shift+M (dihedral), then click the atoms; Esc ends the tool. The
  values are listed under **Display › Molecule and crystal › Measurements** with **Delete** and **Clear**.

![Two distances measured](user-guide/measure.png)

## 11 Making figures

1. Set the style, labels (*non-hydrogen* is often clearest) and the surface under **Display**.
2. **Look** in the toolbar puts a whole look on the scene (*Publication* for print, *Dark presentation* for
   slides). **3D view › Scene extras**: axes triad, scale bar, ambient occlusion; **O** for an orthographic view.
3. **Export image…** (Ctrl+Alt+S) opens a window with a preview: a journal's column width or any size in pixels, cm
   or inches at a DPI, a white or transparent background, PNG, TIFF, JPEG, WebP or PDF. **Ctrl+Shift+S** then saves
   the next picture with the same settings; **Copy image** (Ctrl+Shift+C) puts the view on the clipboard. The same
   window makes turntable and vibration animations; see F1 › *Making figures*.
4. Plots save as PNG, SVG or PDF: **Save image…** under them or right-click › **Save image…**; the file type you pick
   in the dialog is the format. SVG and PDF stay sharp at any size and open in Inkscape or Illustrator.

**3D view › Export 3D scene…** writes glTF, OBJ, VRML, X3D or POV-Ray for Blender and other programs. Plots have **Save
image…** under them; tables **Export CSV…** in their right-click menu.

## 12 Computing a wavefunction with DUSK

No ORCA or Gaussian at hand? Start page › **Run a quantum-chemical calculation (DUSK)**. (For a single task you
often do not need the panel: the task can run DUSK itself, section 13. The panel offers every method and shows the
energies and orbitals.)

1. **Molecule**: choose an `.xyz` file, or open a structure in 3D first: the panel takes the molecule shown by itself
   (the selected atoms, or a crystal's complete molecules). **Use the molecule shown in the 3D view** appears below it
   only when the view shows another structure or selection than the panel has. Set charge and multiplicity and check the electron count.
2. **Method**: *Quick look* (Hartree-Fock / def2-SVP) checks the setup in seconds; *Standard DFT for HAR*
   (r²SCAN / def2-TZVP) is the usual choice for a refinement; *Hybrid DFT* (PBE0) is a little slower; *Correlated*
   (CCSD / cc-pVTZ) is for about ten atoms. The line below says how many basis functions that is and roughly how long
   it takes: DFT time grows with about the cube of that number, CCSD with its sixth power. Closed shells run
   restricted, any multiplicity above 1 unrestricted. Spherical basis functions are always used; there is no solvent
   model. Beyond krypton only def2-SVP and def2-TZVP work (DUSK has their effective core potentials).
3. **Afterwards**: tick maps, form factors or the bonding analysis; maps and the analysis start only if DUSK succeeded.
4. **Run**. The panel lists problems first (an impossible multiplicity, a basis set without an element) and keeps Run
   off until they are fixed.

![The DUSK panel](user-guide/dusk.png)

After the run the panel shows the SCF convergence, the energies (switch the unit), the orbital levels with the
HOMO-LUMO gap (Hartree-Fock, DFT), the states or excitations of CI and excited-state methods (with a stick spectrum),
and the files: Hartree-Fock, DFT and correlated methods write `<name>.owf.fchk` next to the `.xyz`, CI and excited
states `<name>.molden`. **What next?** opens form factors, maps or the bonding analysis with it.

![DUSK after a quick look](user-guide/dusk-result.png)

For a refinement the molecule must sit exactly where the CIF puts it.

## 13 Starting from a molecule: where the density comes from

Many tasks (maps, the ESP surface, form factors, charges, NBO, …) begin step 1 with **Density from**:

- **A wavefunction file**: a calculation you made before (ORCA, Gaussian, the DUSK panel). Everything works with it.
- **Calculate it now (DUSK)**: give the molecule as `.xyz`, a method, a basis set, charge and multiplicity. Run
  calculates the wavefunction first and then does the task, as one run with one Cancel.
- **Predict it with a SALTED model**: give the molecule and a trained SALTED model. A machine-learning model predicts
  the density in under a second. It has no orbitals, so choices that need them (ELF, orbitals, critical points, ELI-D
  basins, …) are hidden, and it is only as good as the molecules it was trained on.

A task offers only the ways that can give what it needs (NBO needs orbitals, so it offers no SALTED). The help page
*Where the density comes from* compares the three in more detail.

The **Molecule** slot has a **From 3D view** button while the 3D view shows a structure. It takes the molecule in the
view: an `.xyz` file shown whole is used as it is; otherwise (selected atoms, or a crystal, whose whole molecule is
taken, never the cell) it writes `<name>_molecule.xyz` into the working folder (else next to the source file) and fills
the slot with it.

The basis sets that Calculate it now (DUSK) and the DUSK panel offer are those that passed a check with this NoSpherA2
version: a set that stopped with an error or gave a wrong energy is left out.

SALTED is also offered by two tasks that do not use **Density from**: the *Hirshfeld surface* task under
**Electrostatic potential from** (*Predict the density with a SALTED model*), and the *Interaction energy* task as the
mode **Two molecules, densities predicted by a SALTED model** (both molecules as `.xyz` files).

**Worked example: maps of alanine calculated by DUSK.**

1. Start page › **Maps of the density and related fields**. In step 1 click **Calculate it now (DUSK)**.
2. Click **Try with example data**: `alanine.xyz` is filled in as the **Molecule** and shown in 3D. Under it:
   **Method** r²SCAN, **Basis set** def2-SVP, **Charge** 0, **Multiplicity** 1, good defaults for a neutral organic
   molecule. Step 2 has *Electron density* and *Electrostatic potential* ticked on a 0.5 Å grid.

   ![Density from: Calculate it now (DUSK)](user-guide/source-dusk.png)

3. Press **Run**. Step 3 first says *Calculating the wavefunction (DUSK)…*, then runs the maps; for alanine the
   whole run takes seconds. Step 4 lists the wavefunction, `alanine_r2scan_def2-svp.owf.fchk`, with the SCF's
   iterations and energy, and the two maps (`alanine_r2scan_def2-svp.owf_rho.cube`, `…owf_esp.cube`); the density appears coloured by the ESP.

   ![The maps after DUSK calculated the wavefunction](user-guide/source-dusk-result.png)

4. Press **Run again** without changing anything: the calculation is not repeated, step 4 says *Using the
   wavefunction calculated before*. Change the `.xyz`, and it is calculated anew; another method, basis set, charge
   or multiplicity writes files of its own.

DUSK's input is written as `alanine_r2scan_def2-svp.toml` next to the molecule: the files are named after the molecule,
method and basis set, with `_q<charge>` and `_m<multiplicity>` when these are not 0 and 1, so runs with other settings
never share a file. A `.toml` of that name that you wrote yourself is
never overwritten: Run stays disabled and says so. The `.owf.fchk` is an ordinary wavefunction: any other task takes
it as *A wavefunction file*. For correlated methods, excited states or other basis sets use the DUSK panel
(section 12).

**Worked example: maps of alanine predicted by SALTED.**

1. Start page › **Maps of the density and related fields**. In step 1 click **Predict it with a SALTED model**.
2. Click **Try with example data**: `alanine.xyz` and, as **SALTED model**, the small test model that comes with
   NoSpherA2's source code (`tests/SALTED/Model`; it knows H, C, N, O and S). The zip does not include it, so there the
   button is disabled for this source: give your own model, a folder of models or one `.salted` file, with
   **Browse…**.
3. Press **Run**: in under a second the predicted density appears coloured by the ESP. The maps are named after the
   molecule (`alanine_rho.cube`, `alanine_esp.cube`). Notice that **Which maps** no longer offers ELF or orbitals.

   ![Maps of a density predicted by SALTED](user-guide/source-salted-result.png)

**Can I trust the prediction?** The first entry under **What next?** is *Check how well the SALTED model knows this
molecule*. It opens **Check a SALTED model against my molecule** with the same molecule and model; press **Run**.
For every atom you get a **novelty** between 0 (the model has seen surroundings like this) and 1 (it has not), as a
table under **Results** and as atom colours in 3D. Compare the atoms with each other: those well above the rest are
where the predicted density is a guess. If they are the atoms you care about, calculate the density with DUSK
instead. The check computes no density and takes a second; it measures how familiar each atom is to the model, not
the error of the density.

![The SALTED check: novelty per atom](user-guide/salted-check-result.png)

## 14 All options (expert)

**View › All options** (Ctrl+E) lists every NoSpherA2 option, with a search box, for what no task covers. Tick an
option, give its values; the command shown is exactly what runs. A task's **Show command** (step 3) is a good start.

![All options](user-guide/expert.png)

## 15 Help

- **F1** opens help for what you are doing: the task, the setting under the cursor, the 3D view, a result table.
- The Help panel follows you: on the start page it explains what NoSpherA2 does, in a task it shows that task's page.
- Dotted-underlined words explain themselves when you point at them.
- The search box searches every help page; **Contents** lists them.

![Help for a setting, opened with F1](user-guide/help.png)

## 16 If something goes wrong

When a job fails, the red message above the 3D view gives NoSpherA2's reason. **What does this mean?** opens the
matching help entry, **Show details** the end of the log; step 4 of the task says the same with **Show log**.

![A failed job explains itself](user-guide/failure.png)

The most frequent ones:

- *wavefunction does not exist*: a file moved or was renamed; choose it again.
- *0 asym atoms is imposible!*: the CIF and the wavefunction are not the same structure at the same geometry.
- *needs more values than were given*: a setting is empty; step 2 marks it.
- *Unknown option* or *Did not understand the task*: the NoSpherA2 library is older than this window.
- *needs orbitals*: a fitted (RI or SALTED) density has no orbitals; use the original wavefunction.
- NBO or bond indices refuse a `.wfn` / `.wfx`: use the `.gbw`, `.fchk` or `.molden`.
- *SCF did not converge* (DUSK): check charge and multiplicity, then try Hartree-Fock or another basis set first.
- *The SALTED model does not cover every atom*: the model does not know one of the elements; use another model or DUSK.
- Maps miss electrons: raise *Margin around the molecule* for anions and heavy atoms.
- Results vanished from the 3D view: they belong to another structure; open it again.

**When something goes wrong** in the Help panel (F1, then **Contents**) has every entry.

## 17 Glossary

<!-- glossary -->
**HAR**: Hirshfeld atom refinement. A crystal-structure refinement in which every atom scatters with its own non-spherical form factor, cut out of a quantum-chemical electron density, instead of the spherical free-atom form factors of the standard model (IAM). Hydrogen positions and bond densities come out much better. NoSpherA2 computes those form factors; Olex2 (olex2.refine) does the refinement.

**IAM**: Independent atom model: the standard refinement model, in which every atom is a spherical free atom. HAR replaces it.

**form factor**: How strongly one atom scatters X-rays in the direction of a given reflection. It is the Fourier transform of the atom's electron density. A table of form factors for every atom and every reflection is what a non-spherical refinement needs.

**.tsc**: The file that holds a table of form factors: one value per atom and reflection. `.tsc` is text, `.tscb` the same table in binary (smaller and faster to read). Olex2's refinement reads both.

**wavefunction**: The result of a quantum-chemical calculation of a molecule: its orbitals and the basis set they are made of. From it every property of the electrons follows: the density, the potential, bonds. Programs such as ORCA, Gaussian or NoSpherA2's own DUSK compute it; NoSpherA2 reads it from a file (.gbw, .fchk, .wfx, .wfn, .molden).

**basis set**: The set of functions centred on the atoms from which a calculation builds its orbitals, named like def2-SVP or def2-TZVP. Larger sets are more accurate and slower. Some analyses (NBO, bond indices) need the basis set itself, which .wfn and .wfx files do not keep.

**partitioning**: The rule that cuts a molecule's electron density into atoms. Hirshfeld is the classic one for HAR; Becke, TFVC, MBIS and EMBIS are alternatives with sharper or more chemical boundaries.

**Hirshfeld**: Hirshfeld partitioning gives each atom the share of the density that its spherical free atom would have at that point (the "stockholder" rule). It is the partitioning that gave HAR its name.

**Hirshfeld surface**: The surface around a molecule in a crystal where its own (promolecule) density and that of all its neighbours are equal. Coloured by distances it shows which atoms touch the neighbours. Not the same thing as Hirshfeld partitioning, though it uses the same idea.

**d_norm**: The distance from a point on the Hirshfeld surface to the nearest atom inside plus the nearest atom outside, each relative to that atom's van der Waals radius. Red spots (negative) are contacts shorter than the sum of the radii, such as hydrogen bonds.

**fingerprint plot**: A two-dimensional histogram of the Hirshfeld surface: the distance to the nearest atom inside (d_i) against the distance to the nearest atom outside (d_e). Each kind of contact has its own shape.

**d_min**: The resolution of a data set: the smallest lattice-plane spacing (in Å) whose reflection was measured. Smaller is better. A form-factor table can be made for every reflection up to a d_min instead of from a reflection file.

**CIF**: Crystallographic Information File: the text file a refinement program writes with the cell, the symmetry, the atom positions and their displacement parameters.

**asymmetric unit**: The smallest part of a crystal structure from which the symmetry builds the whole crystal. A CIF lists its atoms.

**cube**: A file with the values of one quantity (density, potential, ...) on a regular three-dimensional grid. The 3D view draws it as a surface at one value (the isovalue). `.cube` is text, `.cubeb` the same in binary.

**isovalue**: The value at which a surface is drawn through a cube: everything inside has a higher value. A smaller isovalue gives a larger, smoother surface. Change it under Display.

**ESP**: The electrostatic potential of the nuclei and electrons: what a positive test charge would feel. Negative (red in most colourings) where it would be attracted, as near lone pairs; positive (blue) where it would be repelled.

**Laplacian**: The Laplacian of the electron density, its second derivative. Negative where charge is concentrated (bonds, lone pairs), positive where it is depleted.

**deformation density**: The molecule's density minus the density of spherical free atoms at the same positions: what forming bonds moved.

**ELI-D**: The electron localisability indicator. Its maxima mark atomic cores, bonds and lone pairs; integrating the density over the region (basin) of each maximum gives the number of electrons in that bond or lone pair.

**ELF**: The electron localisation function, a value between 0 and 1 that is high where electron pairs are localised. An older relative of ELI-D.

**QTAIM**: The quantum theory of atoms in molecules (Bader). It divides a molecule into atoms along the surfaces where the density's gradient has no flux, and characterises bonds by the density's critical points.

**critical point**: A point where the gradient of the density is zero. Each atom has one at its nucleus; a bond critical point lies on each bond path, a ring critical point inside each ring, a cage critical point inside each cage.

**basin**: The region of space that belongs to one maximum: in QTAIM the atom around a nucleus, for ELI-D a core, bond or lone pair. Integrating over a basin gives its electron count, charge or volume.

**NBO**: Natural bond orbitals: the orbitals of a wavefunction rewritten as one- and two-centre pieces that match a Lewis structure, i.e. lone pairs and bonds. Their donations into empty orbitals (second-order energies, E2) measure hyperconjugation and other delocalisation.

**NPA**: Natural population analysis: atomic charges from the natural atomic orbitals. Less dependent on the basis set than Mulliken charges.

**NRT**: Natural resonance theory: the weight of each resonance structure in a molecule, and bond orders averaged over them.

**RDG**: The reduced density gradient. Small where the density is nearly flat between molecules: low RDG at low density marks non-covalent interactions (NCI).

**NCI**: Non-covalent interactions such as hydrogen bonds or van der Waals contacts, made visible as surfaces of low RDG coloured by the sign of the second density eigenvalue times the density.

**ECP**: Effective core potential: the core electrons of a heavy atom replaced by a potential in the calculation. Form factors must then add the missing core back, which the ECP setting of a table task does.

**RI fit**: Density fitting (resolution of the identity): the density written as a sum of atom-centred auxiliary functions. It gives a compact density from which form factors are quick to compute.

**SALTED**: A machine-learning model that predicts a molecule's fitted electron density from its geometry alone, without a quantum-chemical calculation.

**SALTED model**: The trained model SALTED predicts with: a `.salted` file, or a folder of them, from whoever trained it. It knows only the elements, and is reliable only for the kinds of surroundings, of the molecules it was trained on.

**novelty**: How unlike an atom's surroundings are to everything a SALTED model saw in training: 0 for familiar, towards 1 for new. Where it is high, the predicted density is a guess.

**XCW**: X-ray constrained wavefunction fitting: a wavefunction computed so that it also reproduces the measured structure factors, weighted by a factor lambda.

**multiplicity**: 2S + 1, from the number of unpaired electrons: 1 for a closed shell (all paired), 2 for one unpaired electron, 3 for two.

**Hartree-Fock**: The simplest quantum-chemical method: each electron moves in the average field of the others. Quick, but without electron correlation.

**DFT**: Density functional theory: a quantum-chemical method that includes electron correlation through a functional (r²SCAN, PBE0, B3LYP, ...). The usual choice for the wavefunction of a HAR.

**DUSK**: NoSpherA2's own quantum chemistry (Hartree-Fock, DFT, correlated and excited states). It computes a wavefunction for a molecule from its coordinates, so you do not need ORCA or Gaussian for a first calculation. Run it in its own panel, or let a task run it first (*Density from › Calculate it now*).

**Fukui function**: How the density changes when an electron is added (f+) or removed (f-): large values show where a molecule is attacked by nucleophiles or electrophiles.

**localisation index**: The number of electrons that stay inside one QTAIM atom, not shared with any other. The localisation index plus the delocalisation indices of an atom add up to its electron count.

**delocalisation index**: δ(A,B): the number of electron pairs two QTAIM atoms share. About 1 for a single covalent bond, 2 for a double bond, less for a polar or ionic bond, and far less for contacts between molecules such as hydrogen bonds.

**bond index**: A number for the strength of a bond in electron pairs. The Roby-Gould indices split it into a covalent part (electrons shared) and an ionic part (charge passed from one atom to the other).

**covalency**: The covalent share of a bond in percent. With Roby-Gould bond indices it is covalent² / total²; in the EQC energy decomposition it is the share of the bond energy that comes from the electrons' binding energy. 100 % is purely covalent, 0 % purely ionic. The two scales are different: compare numbers of one kind only.

**RGBI**: Roby-Gould bond indices: covalent and ionic bond indices of every pair of atoms, computed from projections of the density matrix onto the atoms' orbitals.

**EQC**: Rahm and Hoffmann's energy decomposition based on the average electron energy: a bond energy is split into the change in the electrons' binding energy (covalent) and the change in the classical repulsions (electrostatic).

**lattice energy**: The energy that holds a crystal together, per molecule: the sum of the interaction energies of one molecule with all its neighbours, halved because each pair is shared by two molecules. Negative means bound.

**polarisability**: How easily the electrons are shifted by an electric field. It is a volume (bohr³ in atomic units, or Å³): larger means softer. As a tensor it says how much this depends on the direction of the field.

**atomic dipole**: How far an atom's own electrons sit off-centre, towards its neighbours or lone pairs, in e bohr. With the atomic charges it describes the atom's electrostatic field better than charges alone.

**ellipticity**: How far the density across a bond at its critical point is from round: near 0 for single and triple bonds, larger for double bonds and strained rings.

**bond path**: The ridge of highest density that links two bonded atoms through their bond critical point. It is longer than the straight distance when the bond is bent.

**displacement ellipsoid**: The surface within which an atom is found with a given probability (often 50 %), drawn from the anisotropic displacement parameters (ADPs) of a refinement. Long or flat ellipsoids can point to disorder or a model problem.

**hydrogen bond**: A contact D–H···A in which a hydrogen bonded to a donor D points at an acceptor A with a lone pair. This program draws one where H···A is up to 2.7 Å and the D–H···A angle at least 110°.

**symmetry code**: The name of the symmetry operation and cell shift that made a copy of an atom, such as 2_655: operation 2 of the space group, moved by one cell along a.

**fractal dimension**: How rugged a residual-density map is at each value. Plotted against the residual density, pure noise gives one symmetric parabola with its top near 3; shoulders, a tilt or a low top point to errors in the model or the data.

**residual density**: What is left of the measured density after the model is subtracted (the difference Fourier map of a refinement). Featureless noise means the model explains the data.

**preset**: Named settings of one task, saved to use again or to share. Built-in presets come with the program; your own are made with **Save as…** in step 2.

**restricted**: A calculation with one spatial orbital for both spins, for closed shells (multiplicity 1). Unrestricted calculations give each spin its own orbitals, needed whenever there are unpaired electrons.

**basis functions**: The individual functions of a basis set placed on the atoms. Their number sets the cost of a calculation: Hartree-Fock and DFT grow with about its third power, coupled cluster with the sixth.

**MBIS**: Minimal basis iterative stockholder: a partitioning in which each atom's share adapts to the molecule (atoms become charged and smaller or larger). EMBIS extends it with more shells per atom.

**TFVC**: Topological fuzzy Voronoi cells: a partitioning with smooth cell borders placed close to where QTAIM puts them.

**working folder**: The folder in which a task runs and writes its files and log: the folder of its first input file, unless you choose another under Advanced settings.

<!-- /glossary -->
