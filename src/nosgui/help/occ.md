# Quantum chemistry with OCC

OCC is the quantum-chemistry program inside NoSpherA2. It computes a [wavefunction](term:wavefunction) for one
molecule, which every other task can then use. Start page › *Run a quantum-chemical calculation (OCC)*.
**Help › Tours › Running a calculation with OCC** walks through the panel.

## 1 Molecule

- **Choose .xyz…**, or open a structure in the 3D view first and click **Use the molecule shown in the 3D view**:
  the selected atoms, or for a CIF the complete molecules of the asymmetric unit (written as `<name>_occ.xyz` next to
  it when you press Run).
- Set the **charge** and the [multiplicity](term:multiplicity): 1 for a closed shell, 2 for one unpaired electron.
  The line below counts the electrons; check it.

For a refinement the molecule must sit exactly where the CIF puts it, hydrogens included.

## 2 Method: which one?

| Preset | Method / basis set | Good for |
| --- | --- | --- |
| **Quick look** | Hartree-Fock / def2-SVP | Checking the setup in seconds; not for results. |
| **Standard DFT for HAR** | r²SCAN / def2-TZVP | The usual wavefunction for a Hirshfeld atom refinement and for maps. |
| **Hybrid DFT** | PBE0 / def2-TZVP | Somewhat slower; often a little better for polar bonds. |
| **Correlated** | CCSD / cc-pVTZ | Small closed-shell molecules (about ten atoms); its density is used for form factors. |

**Choose method and basis set yourself** offers every method and basis set OCC has; type to search, e.g. "b3lyp"
or "tzvp". In plain words: the method decides how electron correlation is treated (Hartree-Fock: not at all; DFT:
through a functional; MP2, CCSD: explicitly and expensively); the [basis set](term:basis-set) decides how flexible the
orbitals are (SVP small, TZVP the usual size, larger sets for numbers you publish).

**Basis functions and time.** Under the method the panel says e.g. *180 basis functions · expect seconds (rough
guess)*. The cost of Hartree-Fock and DFT grows with about the third power of the number of basis functions, MP2 with
the fifth, CCSD with the sixth: twice the molecule is about 8 times the DFT time and 64 times the CCSD time.

**Restricted or unrestricted.** A closed shell (multiplicity 1) runs restricted: one orbital for both spins. Any
multiplicity above 1 runs unrestricted (separate orbitals per spin) by itself; the line under the method says which.
**Advanced › Unrestricted even for a singlet** is for a broken-symmetry singlet. Correlated and excited-state methods
need a closed shell here.

**Spherical basis functions** are always used: OCC refuses Cartesian ones, so the panel does not offer the choice.

**No solvent.** OCC has solvent models, but the NoSpherA2 library shipped with this program crashes with them, so
the panel runs every calculation in the gas phase.

## Afterwards

Tick what should run on the result:

- **density and ESP maps** (grid spacing and margin below it),
- **form factors for refinement**: give the CIF, and the `.hkl` or a d_min; the table is made in the same run,
- **bonding analysis** (QTAIM and ELI-D basins).

Maps and the bonding analysis start only when OCC finished and wrote a new wavefunction; after a failure they are not
started. Correlated methods (MP2, CCSD, …) write no wavefunction file: only the form factors can use their density.

## 3 Run

Run stays disabled while the panel lists a problem (an impossible multiplicity, a basis set without functions for an
element, …): fix what it says. **Show input file** shows what is sent to OCC; **Save input…** keeps it, **Load
input…** reads one back. The SCF energy is plotted while it runs.

## 4 Results

- The green line: iterations, the energy in Eh (hartree), basis functions, time.
- The **convergence plot** of the SCF, the **energies** (switch the unit), and the **orbital energies** as a level
  diagram with the HOMO-LUMO gap.
- **Files**: Hartree-Fock and DFT write `<name>.owf.fchk` next to the `.xyz`.
- **What next?**: form factors, maps or the bonding analysis with this wavefunction filled in.

## Problems

- **It takes long**: run *Quick look* first, then the larger method; see *Basis functions and time* above.
- **It does not converge**: check charge and multiplicity; under **Advanced** try **Second-order SCF (SOSCF)** or a
  small orbital smearing.
- **"OCC's data folder … was not found"**: see [OCC cannot find its data](help:problems#occ-cannot-find-its-data).
