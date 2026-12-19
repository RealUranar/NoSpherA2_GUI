# Quantum chemistry with OCC

OCC is the quantum-chemistry program bundled with NoSpherA2. It computes a [wavefunction](term:wavefunction) for
one molecule, which every other task can then use. Open it from the start page: *Run a quantum-chemical
calculation (OCC)*. **Help › Tours › Running a calculation with OCC** walks through the panel.

## 1 Molecule

Choose an `.xyz` file, or open a structure in the 3D view first and let OCC use it. Set the **charge** and the
**multiplicity** (1 for a closed shell, 2 for one unpaired electron). The line below says how many electrons that gives;
check it.

For a refinement the molecule must sit exactly where the CIF puts it, hydrogens included.

## 2 Method

- **Quick look**: Hartree-Fock / def2-SVP. Seconds for a small molecule; good for checking the setup.
- **Standard DFT for HAR**: r²SCAN / def2-TZVP. The usual choice for Hirshfeld atom refinement.
- **Hybrid DFT**: PBE0 / def2-TZVP. Somewhat slower; often a little better for polar bonds.
- **Correlated**: CCSD / cc-pVTZ. Small closed-shell molecules only (about ten atoms).
- **Choose method and basis set yourself**: type to search the lists, e.g. "b3lyp" or "tzvp".

## Afterwards

Tick what should run on the new wavefunction straight away: density and ESP maps, form factors for a refinement
(give the CIF and the `.hkl`, or a d_min), or the bonding analysis with QTAIM and ELI-D basins.

## 3 Run

The panel shows the SCF converging while it runs. Hartree-Fock and DFT write `<name>.owf.fchk` next to the `.xyz`
file. **Show input file** shows what is sent to OCC; **Save input…** keeps it for later or for a cluster.

## 4 Results

Energies, the orbital levels, and the files. **What next?** opens a task with the new wavefunction filled in.

## Problems

- **It takes long**: choose *Quick look* first, then a larger method. Correlated methods grow steeply with the
  size of the molecule.
- **It does not converge**: check charge and multiplicity; under the advanced settings try second-order SCF
  (SOSCF) or a small orbital smearing.
