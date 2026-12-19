# Which task do I need?

Start from what you have and what you want.

## I have no wavefunction yet

- [Run a quantum-chemical calculation (OCC)](help:occ): give an `.xyz` file (or the molecule in the 3D view), pick a method, run. Every other task can take the result.

## I want to refine my structure with non-spherical atoms

- I have a wavefunction, the CIF and the `.hkl`: [Form factors for a refinement](task:tsc_hkl).
- I have no `.hkl` at hand, or want a table for every reflection to a resolution: [Form factors without a reflection file](task:tsc_dmin).
- My structure is disordered, or has several molecules each with its own wavefunction: [Form factors for disorder and several molecules](task:tsc_disorder).
- I want a compact fitted density: [Form factors from a fitted density (RI)](task:tsc_rifit).
- I have no wavefunction, but a SALTED model: [Form factors from a machine-learned density (SALTED)](task:tsc_salted).
- I want the wavefunction to follow my X-ray data: [Fit a wavefunction to your X-ray data (XCW)](task:xcw).
- I want to convert, merge or relabel tables: [Form-factor table tools](task:tsc_tools).

## I want to see the electrons

- Density, Laplacian, ELI-D, ELF, ESP, deformation density or an orbital as a surface: [Maps of the density](task:maps).
- The ESP on the molecular surface: [Electrostatic potential on the molecular surface](task:esp_surface).
- How molecules touch in the crystal: [Hirshfeld surface and fingerprint plot](task:hirshfeld_surface).
- Hydrogen bonds and other weak contacts: [Non-covalent interactions (NCI)](task:nci).
- Where a molecule reacts: [Fukui functions](task:fukui).
- Two densities compared: [Difference between two densities](task:density_difference).
- Atoms cut out of the density: [Hirshfeld atom densities and their deformation](task:deformation).

## I want numbers on bonding

- Bond critical points, atomic charges and volumes, electrons per bond and lone pair: [Critical points and basins](task:basins).
- Lewis structure, bond polarity, donations, resonance weights: [Natural bond orbitals and resonance](task:nbo).
- Just the charges: [Atomic charges and populations](task:charges).
- How covalent and how ionic each bond is: [Bond indices (Roby-Gould)](task:rgbi).
- Localised orbitals: [Intrinsic bond orbitals (IBO)](task:ibo).
- Everything at once for a small molecule: [Full bonding analysis](task:fba).
- Covalent and electrostatic parts of a bond energy: [Bond energy (EQC)](task:eqc).
- Energies between molecules in a crystal: [Interaction energies](task:interaction_energy).
- Atomic dipoles, the Laplacian along bonds, atomic polarisabilities: [More analyses](task:properties), [Atomic polarisabilities](task:polarizability).

## I want to change files

- Wavefunction formats: [Convert a wavefunction](task:convert_wfn).
- Cubes (text and binary, density at points or along a bond, fractal dimension of a residual density): [Cube file tools](task:cube_tools).

## None of these

Every NoSpherA2 option is on the [All options (expert)](help:expert) page.
