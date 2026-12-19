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

Nothing else is needed: Python, the NoSpherA2 library and the data of the bundled OCC program are inside the zip.

### First start

The window opens on the **start page**: one card per task, grouped into Refinement, Maps and surfaces, Analysis and
Tools. Above the cards a blue line offers the tour.

![The start page on the first start](user-guide/start.png)

If a yellow line says *The NoSpherA2 library was not found*, use **File › Locate NoSpherA2 library…** and choose
`NoSpherA2.dll` (Windows) or `libNoSpherA2.so` (Linux). Without it you can open and look at files, but not run tasks.

### The tour

**Take the tour** runs one complete task with example data in about three minutes: you pick a task, fill in the
example, look at the molecule, read two settings, press Run, and change how the result looks. The tour dims the
window except the control it talks about; it moves on by itself when you have done what it asks. **Esc** (or
**Skip tour**) ends it; it is always under **Help › Tours**, with two shorter tours of the 3D viewer and of OCC.

![The tour points at one control at a time](user-guide/tour.png)

## 2 The window

![The main window after a task has run](user-guide/window.png)

1. **Toolbar**: Home (all tasks), Open file, the look of the molecule, labels, measuring, reset view, save image;
   on the right the running jobs, dark mode and Help.
2. **Project**: the structure on screen, the files of the current task, and every job with the files it made.
   Tick a result to draw it in 3D.
3. **3D view**: the molecule or crystal and every result you ticked.
4. **Task / Display**: the task you are doing (or the start page), and under **Display** how the molecule and the
   selected result look.
5. **Log, Jobs, Results**: what NoSpherA2 writes while it runs, the list of jobs, and tables and plots of results.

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
   seconds. Each **?** explains its setting and when to change it.

   ![Step 2 and 3: settings and Run](user-guide/maps-settings.png)

4. Press **Run**. The bottom panel opens on the Log with a progress bar. When the job ends, the density appears in
   3D as a surface, and step 4 lists the file it made (`epoxide_rho.cube`).

   ![The result](user-guide/maps-result.png)

5. Open the **Display** tab. Under *Selected result*, drag the **Isovalue** slider or type a value: the surface
   encloses everything denser than that. Smaller values give larger, rounder surfaces.

   ![Display: isovalue, colours, slice plane](user-guide/display.png)

6. Under **What next?** the task suggests follow-ups that take this wavefunction over, such as critical points and
   basins.

For your own molecule, give your own wavefunction with **Browse…** (or drop the file on the task). Where wavefunction
files come from is in **Help › Where your files come from**: ORCA writes a `.gbw`; Gaussian's `formchk` makes a
`.fchk`; if Olex2 ran ORCA for a HAR, look in the `olex2/Wfn_job` folder next to your structure.

## 4 The tasks

**Help › Which task do I need?** starts from what you have and what you want. Each task's help page (F1 while it is
open) says what each input is and where it comes from, explains every setting, lists what you get and how to use it,
and names the common problems.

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
3. Press **Run**. The table, `experimental.tscb`, is written next to the CIF; its summary opens under **Results**.
4. In Olex2, select this table in the NoSpherA2 tab (or point `olex2.refine` at it) and refine as usual.

![A finished form-factor table](user-guide/tsc-result.png)

The three files must describe the same structure: the wavefunction computed at the atom positions of the CIF. If they
do not match, the job stops with "0 asym atoms is imposible!"; **What does this mean?** on the red message explains it.

### Maps and surfaces

Maps of the density and its relatives (section 3), the electrostatic potential on the molecular surface, Hirshfeld
surfaces with fingerprint plots, non-covalent interactions, Fukui functions, density differences and Hirshfeld atom
densities. Results are cubes (`.cube`) and surfaces (`.obj`) that the 3D view draws.

For a **Hirshfeld surface** you need the molecule and its surroundings as two `.xyz` files. With a CIF open in the 3D
view, the task offers **Make asu.xyz and pack.xyz**, which writes both from the crystal.

### Analysis

Numbers on bonding: critical points and QTAIM / ELI-D basins, natural bond orbitals and resonance, charges, bond
indices, localised orbitals, energy decompositions, interaction energies and polarisabilities.

**Worked example: critical points and basins.**

1. Start page › **Critical points and basins (QTAIM, ELI-D)** › **Try with example data** (the epoxide again).
2. **What to compute**: *QTAIM and ELI-D basins*. The example also ticks *Split each ELI-D basin into atoms and
   orbitals*. *Critical points only* takes seconds and needs no settings.
3. Press **Run**. The critical points are drawn in 3D (here with the molecule as a wireframe, **Display › Molecule ›
   Style**, so they are not hidden inside the atoms); the QTAIM table (charges, volumes, delocalisation indices) and
   the ELI-D table (electrons in each core, bond and lone pair) open under **Results**.

![Basins of the epoxide](user-guide/basins-result.png)

Keep the grid spacing at 0.05 Å or finer for basins: a coarser grid can invent attractors in the middle of bonds.

### Tools

Convert a wavefunction (to `.wfn`/`.wfx`, a Gaussian checkpoint, an NBO input), convert and evaluate cubes, and
convert, merge or relabel form-factor tables.

## 5 The 3D viewer

Open any structure, cube or surface with **File › Open** (Ctrl+O), by dropping it on the window, or from **File ›
Open recent**. A CIF opens as a crystal. Click into the view first so its keys work.

- **Rotate**: left-drag, or the arrow keys. **Zoom**: wheel or right-drag. **Move**: middle-drag or Shift+drag.
- **Reset** the view: R. **Look along** x, y, z: X, Y, Z (a, b, c of a crystal: A, B, C).
- **Select**: click an atom; Ctrl+click adds, Shift+click takes the molecule.
- **Measure**: M (distance), Shift+M (angle), Ctrl+Shift+M (dihedral); Esc ends the tool.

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
| Ctrl+Shift+S | Save image… |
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

### Crystals

Under **Display › Molecule › Crystal**: show the asymmetric unit, complete molecules, the unit cell contents, a
packing of cells or a cluster around the molecule; hydrogen bonds and short contacts; the disorder part; the
probability of the displacement ellipsoids (style *Displacement ellipsoids*). **3D view › Crystal › Table of
contacts** lists the contacts.

![The epoxide crystal: one unit cell packed with whole molecules](user-guide/crystal.png)

### Figures

**Save image** (Ctrl+Shift+S) writes a PNG at twice the size of the view; **Copy image** (Ctrl+Shift+C) puts it on the
clipboard. **3D view › Look** adds axes, a scale bar, depth cueing and ambient occlusion. **3D view › Export 3D
scene…** writes glTF, OBJ, VRML or POV-Ray for other programs.

## 6 Results, log and jobs

- **Project tree**: tick to draw, click to adjust under Display, double-click a table to open it, right-click for
  *Show in folder*, *Open log*, *Rerun with these settings* and *Copy command*.
- **Log**: NoSpherA2's output with progress and elapsed time; **Cancel** stops the job. The same text is in
  `NoSpherA2.log` in the working folder.
- **Jobs**: every job of the session. Jobs run one after another; cancel, remove or rerun them here.
- **Results**: tables and plots (charges, basins, NBO, form-factor tables, fingerprint plots).

Every task writes into its working folder: the folder of its first input, unless you choose another under
**Advanced settings**.

## 7 Computing a wavefunction with OCC

No ORCA or Gaussian at hand? Start page › **Run a quantum-chemical calculation (OCC)**.

1. **Molecule**: choose an `.xyz` file, or open a structure in the 3D view and let OCC use it. Set charge and
   multiplicity and check the electron count.
2. **Method**: *Quick look* (Hartree-Fock / def2-SVP) checks the setup in seconds; *Standard DFT for HAR*
   (r²SCAN / def2-TZVP) is the usual choice for a refinement.
3. **Afterwards**: tick maps, form factors or the bonding analysis to run them right after on the new wavefunction.
4. **Run**. The panel shows the SCF converging. Hartree-Fock and DFT write `<name>.owf.fchk` next to the `.xyz`.

![The OCC panel](user-guide/occ.png)

For a refinement the molecule must sit exactly where the CIF puts it.

## 8 All options (expert)

**View › All options** (Ctrl+E) lists every NoSpherA2 option, for what no task covers. Tick an option, give its values;
the command shown is exactly what runs. A task's **Show command** (step 3) is a good starting point.

![All options](user-guide/expert.png)

## 9 Help

- **F1** opens help for what you are doing: the task, the setting under the cursor, the 3D view, the results.
- The Help panel follows you: on the start page it explains what NoSpherA2 does, in a task it shows that task's page.
- Dotted-underlined words explain themselves when you point at them.
- The search box searches every help page.

![Help for a setting, opened with F1](user-guide/help.png)

## 10 Troubleshooting

When a job fails, the red message above the 3D view gives NoSpherA2's reason. **What does this mean?** opens the
matching help entry, **Show details** the end of the log. The most frequent ones:

- *wavefunction does not exist*: a file moved or was renamed; choose it again.
- *0 asym atoms is imposible!*: the CIF and the wavefunction are not the same structure at the same geometry.
- *Unknown option* or *Did not understand the task*: the NoSpherA2 library is older than this window.
- *needs orbitals*: a fitted (RI or SALTED) density has no orbitals; use the original wavefunction.
- NBO or bond indices refuse a `.wfn` / `.wfx`: use the `.gbw`, `.fchk` or `.molden`.
- Maps miss electrons: raise *Margin around the molecule* for anions and heavy atoms.

**Help › When something goes wrong** has every entry.

## 11 Glossary

<!-- glossary -->
**HAR**: Hirshfeld atom refinement. A crystal-structure refinement in which every atom scatters with its own non-spherical form factor, cut out of a quantum-chemical electron density, instead of the spherical free-atom form factors of the standard model (IAM). Hydrogen positions and bond densities come out much better. NoSpherA2 computes those form factors; Olex2 (olex2.refine) does the refinement.

**IAM**: Independent atom model: the standard refinement model, in which every atom is a spherical free atom. HAR replaces it.

**form factor**: How strongly one atom scatters X-rays in the direction of a given reflection. It is the Fourier transform of the atom's electron density. A table of form factors for every atom and every reflection is what a non-spherical refinement needs.

**.tsc**: The file that holds a table of form factors: one value per atom and reflection. `.tsc` is text, `.tscb` the same table in binary (smaller and faster to read). Olex2's refinement reads both.

**wavefunction**: The result of a quantum-chemical calculation of a molecule: its orbitals and the basis set they are made of. From it every property of the electrons follows: the density, the potential, bonds. Programs such as ORCA, Gaussian or the bundled OCC compute it; NoSpherA2 reads it from a file (.gbw, .fchk, .wfx, .wfn, .molden).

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

**ELI-D**: The electron localizability indicator. Its maxima mark atomic cores, bonds and lone pairs; integrating the density over the region (basin) of each maximum gives the number of electrons in that bond or lone pair.

**ELF**: The electron localization function, a value between 0 and 1 that is high where electron pairs are localised. An older relative of ELI-D.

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

**XCW**: X-ray constrained wavefunction fitting: a wavefunction computed so that it also reproduces the measured structure factors, weighted by a factor lambda.

**multiplicity**: 2S + 1, from the number of unpaired electrons: 1 for a closed shell (all paired), 2 for one unpaired electron, 3 for two.

**Hartree-Fock**: The simplest quantum-chemical method: each electron moves in the average field of the others. Quick, but without electron correlation.

**DFT**: Density functional theory: a quantum-chemical method that includes electron correlation through a functional (r²SCAN, PBE0, B3LYP, ...). The usual choice for the wavefunction of a HAR.

**OCC**: The quantum-chemistry program bundled with NoSpherA2. It computes a wavefunction for a molecule from its coordinates, so you do not need ORCA or Gaussian for a first calculation.

**Fukui function**: How the density changes when an electron is added (f+) or removed (f-): large values show where a molecule is attacked by nucleophiles or electrophiles.

<!-- /glossary -->
