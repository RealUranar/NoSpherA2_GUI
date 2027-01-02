# Which task do I need?

Find your goal, then click the task. Each link opens the task; its help page (F1) says what it needs.

## I have no wavefunction yet

- I have the molecule as `.xyz`: many tasks can start from it. Choose **Density from › Calculate it now (DUSK)** or
  **Predict it with a SALTED model** in step 1 of the task you want ([where the density comes from](help:sources)).
- I have no file of the molecule at all: [build it](help:build) in the 3D view.
- I want to choose the method myself (correlated, excited states), or keep one wavefunction for several tasks:
  [compute one with DUSK](task:dusk). Every other task takes its `.owf.fchk`.
- I have a CIF only: open it, then start [DUSK](task:dusk): it takes the complete molecules of the asymmetric unit (or the atoms you selected).
- I have a trained SALTED model instead: [form factors from a machine-learned density](task:tsc_salted).
- Can I trust a SALTED prediction for my molecule? [Check a SALTED model against my molecule](task:salted_check).

## I have reflections but no structure yet

- Find the atoms with FLINT in Olex2: [solve a crystal structure](task:flint).

## I want to refine with aspherical form factors (HAR)

- Only a CIF (with its `.res` and `.hkl` inside), and Olex2 on this computer: [the whole refinement](task:har). Start here.
- How much does the result depend on method, basis set or partitioning? [Compare HAR settings on one structure](task:har_compare).
- Wavefunction, CIF and `.hkl`, to refine in Olex2 yourself: [form factors for a refinement](task:tsc_hkl).
- No `.hkl` at hand, or a table to a resolution: [form factors without a reflection file](task:tsc_dmin).
- No wavefunction, a quick spherical-atom table: [spherical-atom form factors (IAM)](task:tsc_iam).
- **I have disorder**, or several molecules each with its own wavefunction: [form factors for disorder and several molecules](task:tsc_disorder). To see and compare the parts of a disordered structure: [disorder](help:crystal#disorder).
- A compact, fitted density (fast for large structures): [form factors from a fitted density (RI)](task:tsc_rifit).
- A structure too large for quantum chemistry: [form factors from a machine-learned density (SALTED)](task:tsc_salted).
- The wavefunction should follow my X-ray data: [X-ray constrained wavefunction (XCW)](task:xcw).
- Convert a table to text or binary, merge two, or put atom names in: [form-factor table tools](task:tsc_tools).

## I want a picture of the density or the ESP

- Density, Laplacian, ELI-D, ELF, ESP, deformation density or an orbital as a surface: [maps of the density](task:maps).
- The ESP coloured on the molecular surface: [ESP on the molecular surface](task:esp_surface).
- Two calculations compared: [difference between two densities](task:density_difference).
- The atoms a HAR works with: [Hirshfeld atom densities](task:deformation).

## I want to see how molecules touch in the crystal

- All contacts of one molecule, with a fingerprint plot: [Hirshfeld surface](task:hirshfeld_surface).
- Hydrogen bonds and van der Waals contacts as patches: [non-covalent interactions (NCI)](task:nci).
- Where two molecules or fragments of one calculation touch: [contacts between two fragments (IGMH)](task:igmh).
- Which pairs hold the crystal together, and the lattice energy: [interaction energies](task:interaction_energy).
- Just look at packing, contacts and ellipsoids: no task needed, open the CIF ([crystal tools](help:crystal)).

## I want atomic charges

- One number per atom, NPA or a density partition (with atomic dipoles): [atomic charges](task:charges).
- QTAIM charges and volumes: [critical points and basins](task:basins).
- Atomic dipoles of the Hirshfeld atoms: [more analyses](task:properties).

## I want to understand bonding

- Not sure which analysis: [full bonding analysis](task:fba) (everything at once, small molecules).
- Bond critical points, delocalisation indices, ELI-D bond and lone-pair populations: [critical points and basins](task:basins).
- A Lewis structure, donations (E2), resonance weights: [natural bond orbitals](task:nbo).
- How covalent or ionic each bond is: [bond indices (Roby-Gould)](task:rgbi).
- Covalent and electrostatic parts of a bond energy: [bond energy (EQC)](task:eqc).
- Which orbitals bind a ligand, a metal or any two fragments: [principal interacting orbitals](task:pio).
- Is my ring aromatic? [critical points and basins](task:basins), then the [Rings](help:view-rings) table.
- Localised orbitals without a Lewis structure: [intrinsic bond orbitals](task:ibo).
- Where the electrons themselves sit, and how often a bond is covalent or ionic: [probability density analysis](task:pda).
- The Laplacian along each bond: [more analyses](task:properties).
- Where a molecule reacts: [Fukui functions](task:fukui).
- How high the barrier is when a bond turns, a bond stretches or an amine turns inside out: [energy scan](task:scan).
- How polarisable each atom is: [atomic polarisabilities](task:polarizability).

## I want to check a refinement

- Is my residual density noise or a model error: [cube file tools › fractal dimension](task:cube_tools).

## I want to change a file

- Wavefunction formats (`.wfn`, `.wfx`, `.fchk`, NBO `.47`): [convert a wavefunction](task:convert_wfn).
- Text and binary cubes, density at points or along a line: [cube file tools](task:cube_tools).

## None of these

Every NoSpherA2 option is on the [All options (expert)](help:expert) page.
