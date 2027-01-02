# Run a quantum-chemical calculation (DUSK)

DUSK is NoSpherA2's own quantum-chemistry code. It computes a [wavefunction](term:wavefunction) for one molecule,
which every other task can then use. Start page › *Run a quantum-chemical calculation (DUSK)*.
**Help › Tours › Running a calculation with DUSK** walks through the panel.

You do not always need this panel: many tasks can run DUSK for you first (step 1, **Density from › Calculate it now
(DUSK)**), with a short list of methods and basis sets. Use the panel when you want every method DUSK has (correlated,
CI, excited states), to see the energies and orbitals, or one wavefunction for several tasks;
[where the density comes from](help:sources) compares the ways.

## 1 Molecule

- **Choose .xyz…**, or open a structure in the 3D view first: the panel takes the molecule shown by itself, that is
  the selected atoms, or for a CIF the complete molecules of the asymmetric unit with one disorder part (written as `<name>_dusk.xyz` next to
  it when you press Run). The button **Use the molecule shown in the 3D view** appears below it only when the view
  shows another structure, disorder part or selection than the panel has.
- Set the **charge** and the [multiplicity](term:multiplicity): 1 for a closed shell, 2 for one unpaired electron.
  The line below counts the electrons; check it. Choosing another molecule sets them back to 0 and 1.

For a refinement the molecule must sit exactly where the CIF puts it, hydrogens included.

## 2 Method: which one?

| Preset | Method / basis set | Good for |
| --- | --- | --- |
| **Quick look** | Hartree-Fock / def2-SVP | Checking the setup in seconds; not for results. |
| **Standard DFT for HAR** | r²SCAN / def2-TZVP | The usual wavefunction for a Hirshfeld atom refinement and for maps. |
| **Hybrid DFT** | PBE0 / def2-TZVP | Somewhat slower; often a little better for polar bonds. |
| **Correlated** | CCSD / cc-pVTZ | Small molecules (about ten atoms); its natural orbitals are used like any wavefunction. |

**Choose method and basis set yourself** offers every method DUSK can run and the basis sets that passed a check with
this NoSpherA2 version (Hartree-Fock on small molecules: a set that stopped with an error or gave a wrong energy is
left out; the basis box's tooltip names them); type to search, e.g. "b3lyp" or "tzvp". A functional DUSK has no name for can be given as libxc names, e.g. `gga_x_pbe,gga_c_pbe`. In plain
words: the method decides how electron correlation is treated (Hartree-Fock: not at all; DFT: through a functional;
MP2, CCSD: explicitly and expensively); the [basis set](term:basis-set) decides how flexible the orbitals are (SVP
small, TZVP the usual size, larger sets for numbers you publish).

**Basis functions and time.** Under the method the panel says e.g. *180 basis functions · expect seconds (rough
guess)*. The cost of Hartree-Fock and DFT grows with about the third power of the number of basis functions, MP2 with
the fifth, CCSD with the sixth: twice the molecule is about 8 times the DFT time and 64 times the CCSD time.

**Restricted or unrestricted.** A closed shell (multiplicity 1) runs restricted: one orbital for both spins. Any
multiplicity above 1 runs unrestricted (separate orbitals per spin) by itself; the line under the method says which.
The method **UHF** (type it) is unrestricted Hartree-Fock for a singlet. Correlated methods also run on an open shell
(UHF reference), and so do excited states (CIS, TDA, TDHF, TD-DFT; no triplets there); CI needs a closed shell.

**Fitted integrals and double hybrids.** *RI-MP2* and *DF-CCSD* are MP2 and CCSD with density-fitted correlation
integrals: much faster for larger molecules, with a small fitting error. RI-MP2 needs a **Fitting basis** under
Advanced (an RI set such as def2-svp-rifit); DF-CCSD builds its own when none is chosen, and gives the unrelaxed
density without the local option. *Double hybrids* (B2PLYP, DSD-PBEP86, PWPB95, …) are DFT with an MP2 part; with a
fitting basis that part is computed as RI-MP2.

**Heavy elements.** Beyond krypton DUSK needs an effective core potential (ECP); it has them for def2-SVP and
def2-TZVP. The electron count under the molecule leaves out the core electrons the ECP replaces.

**Settings of the method.** A box under the method holds the settings of its kind:

- Correlated methods: the **frozen core** (a number of orbitals in a loaded file is kept); for CCSD **Local CCSD** and its **LNO threshold** (1e-6 by default).
  Local natural orbitals with a smaller occupation are left out: 1e-7 is closer to canonical CCSD and slower, 1e-5
  faster and rougher.
- CI (CASCI, full CI): for CASCI the active space (with **Valence orbitals** its empty orbitals are the antibonding partners of the bonds; the
  lowest Hartree-Fock ones are diffuse and describe bonds poorly), the **spin of the states** (singlet, triplet, quintet, or the lowest states
  of any spin), how many states, and the state whose density is written. The reference is always the closed-shell
  Hartree-Fock; a triplet state needs at least two active electrons with room to unpair.
- Excited states: how many, the state whose density is written, the functional (PBE0 to start with; with
  Hartree-Fock, TD-DFT is TDHF and the Tamm-Dancoff form is CIS), triplets, the relaxed density, and
  the **solver**. Both solvers give the same states: *Dense* builds the whole response matrix (quick for small
  molecules), *Davidson* finds the lowest states one by one (for larger ones). *Automatic* chooses by size.

**Advanced**: a **fitting basis** makes the SCF faster for larger molecules (density fitting of the Coulomb part, and
of the exchange unless that goes by COSX, see **Exchange** below; *none* means exact integrals), the **DFT grid**, and the number of **threads**. When you run Hartree-Fock
or DFT again in the same folder, the SCF starts from the orbitals of the last run, which saves iterations; tick
**Start from scratch** if it should start afresh, e.g. when it keeps ending in the same wrong state. **Do not use the molecule's symmetry** is for a comparison: the density
of a closed-shell molecule with at least four symmetry operations and no transition metal is otherwise computed with
its symmetry, which is faster, moves atoms by at most 1e-4 bohr and changes the energy by about 1e-5 Eh (DFT) to 1e-4 Eh
(Hartree-Fock with COSX). When the symmetric solution turns out not to be a minimum, DUSK repeats the SCF without
symmetry, and the results say so. An older NoSpherA2 library does not use symmetry, and the box is hidden.

A few keys of the input file have no control: `ccsd_tol` and `ci_tol` (convergence), `ci_max_memory_mb` (memory),
`ci_internal` (moves the active space away from the HOMO-LUMO gap) and `ccsd_backend` (the method *DF-CCSD* is the
same). Write them into the file by hand; a loaded file keeps them.

**Spherical basis functions** are always used: DUSK refuses Cartesian ones, so the panel does not offer the choice.

**Geometry and frequencies** (Hartree-Fock and DFT only). The box offers under **Calculation**:

- **Density at this geometry** (the default): the atoms stay where they are.
- **Optimise the geometry first**: DUSK moves the atoms to the nearest energy minimum (a quasi-Newton RFO optimiser
  in redundant internal coordinates). Everything written afterwards, the `.owf.fchk` wavefunction and the maps, belongs to the
  optimised geometry, not to the one you loaded. That is why form factors cannot be chained to an optimisation: a
  refinement needs the crystal's geometry. **Convergence** (Normal, Tight, Loose)
  appears only with an optimisation.
- **Frequencies and thermochemistry**: harmonic frequencies at the geometry as given. **Temperature** appears only
  with frequencies (298.15 K by default, ideal gas at 1 atm).
- **Optimise, then frequencies**: both, in that order.
- **Reaction path to a second structure**, **Transition states out of this minimum**, **Explore** and **Relaxed
  scan**: see [Reactions](help:dusk#reactions).

Frequencies are only meaningful at a geometry optimised with the same method and basis set; a molecule taken from a
crystal structure is usually not at a minimum. DUSK uses its analytic Hessian where it has one (Hartree-Fock, LDA,
GGA and hybrid functionals); otherwise it takes finite differences of gradients, which is slower (6N+1 gradients for
N atoms). Correlated, CI and excited-state methods cannot be optimised: DUSK has no gradients for them.

The box appears only when the NoSpherA2 library in use supports it (it needs a build with the `-occ` key `task`);
with an older library it is hidden.

### Reactions

Four calculations of the same box look at how the molecule changes (Hartree-Fock and DFT only). They need hundreds of
energies with their gradients, so start with a small basis set. While one runs, the line under **Results** says how far
it is. The first three also compute the frequencies of the transition states listed and of the minima beside them, and
from these free energies at the **Temperature** given (298.15 K by default).

Each ends with the wavefunction of one structure, `<name>.owf.fchk`: the highest transition state on the best route (the
optimised start when there is no barrier), the lowest transition state found when there is no second structure, or the
last point of a scan. **Then compute density and ESP maps** and the bonding analysis work on it. Form factors do not:
its atoms are not where the crystal has them. For another structure, use it as the molecule of a new calculation.

- **Reaction path to a second structure**: the way from your molecule to the **Second structure** (an `.xyz`): minima
  and [transition states](term:transition-state) between them, and the barrier. Both files need **the same atoms in the
  same order**: the order says which atom goes where, and the panel says which one does not fit. Both ends are optimised
  first. More **starting paths** look for other ways, at a higher cost.
- **Transition states out of this minimum**: only your molecule is needed, best optimised before. DUSK turns every bond
  that can turn and pushes close atoms together, and lists what it finds up to the **highest barrier**. Rotations of CH3
  and the like are left out unless you tick **Show trivial ones too**.
- **Explore**: the network of minima and transition states around your molecule, and with a second structure also the
  routes to it. The second structure can stay empty.
- **Search with**, for the three above: DUSK itself, or a machine-learned potential such as MACE that searches while DUSK
  computes the result. That saves a lot of time with expensive functionals: [machine-learned potentials](help:potentials).
- **Energy scan** (as a guided task: [energy scan](help:scan)): a distance (2 atoms), an angle (3) or a dihedral (4) is set
  to each value from **From** to **To** and everything else optimised, or kept as it is (**Unrelaxed**, with a library that reads
  `scan_relax`). Press **Pick in 3D** and click the atoms in order, or type them (`C1, N2`). An angle
  goes from 5° to just below 175°, and three atoms in a line make no angle or dihedral that can be scanned.

A yellow line in the results means that DUSK ended early, reached a limit (`path_max_evaluations`, `path_max_minima`)
or could not finish a part: something may be missing. The line says what.

None of the searches is exhaustive, and a transition state is proven only by frequencies: exactly one imaginary one.
The results open as an [energy profile](help:view-reaction) or a [curve](help:view-scan). *Reaction path* under the
examples on the start page shows one without a calculation.

These choices appear only when the NoSpherA2 library in use reads their keys (`xyz_end`, `ts_max_barrier`,
`scan_atoms`; `path_external` for a search with a machine-learned potential). Other keys of DUSK for them (`path_images`, `path_workers`, `ts_directions` …) can be written into the
input file by hand; a loaded file keeps those that the chosen calculation uses, and the panel names the others.

### Environment and corrections

This box holds four options, each shown only for the methods that take it:

- **Dispersion** (D3(BJ), D3 with zero damping, D4): Grimme's correction for the London dispersion that DFT and
  Hartree-Fock miss, with the published parameters of the method. It matters for **geometry optimisations** and for
  **weak interactions** (stacking, hydrogen-bonded or packing contacts); it does not change the density, so form
  factors and maps are the same with or without it. The results show it as its own row and **SCF + dispersion**.
  HF, DFT and double hybrids only. All three also work in optimisations, reaction paths and frequencies. A functional
  without published parameters stops the run with "no D3(BJ) parameters for functional ...". revDSD-PBEP86-D4 has its
  D4 built in, so it takes none.
- **Solvent** (implicit, a polarisable continuum: C-PCM, IEF-PCM or COSMO): mostly for a **molecule or ion that is
  in solution**, or to mimic a polar surrounding, e.g. a charged fragment that in the crystal sits among counter-ions.
  It changes the density; its energy (**Solvation**) is part of the SCF energy. Pick a solvent from the list or give
  its dielectric constant. HF, DFT and excited states; not correlated methods, double hybrids or CI. Frequencies with
  a solvent go by finite differences.
- **Scalar-relativistic X2C**: relativistic contraction of the core of **heavy atoms** in an **all-electron** basis
  set. With an ECP basis (def2 beyond Kr) the ECP already carries the relativistic effects, so X2C is refused there.
  This version has no X2C basis set for elements beyond krypton: switch X2C off for those and use def2-SVP or def2-TZVP. (The
  minimal set STO-3G does run with X2C, but is far too small for results.)
  Frequencies with X2C go by finite differences, which takes longer. The total energy shifts a lot (HBr: about -25 Eh), the valence
  density much less.
- **Exchange**: how the SCF makes the exchange of Hartree-Fock and hybrid functionals.
  - *Automatic* is what NoSpherA2 picks, and the box names it: exact without a **fitting basis** (under Advanced);
    with one, COSX for a density at this geometry, and fitted exchange for an optimisation, frequencies and TD-DFT.
    Older NoSpherA2 versions fit the exchange in every run with a fitting basis.
  - *COSX* is semi-numerical exchange, the fastest for **large molecules**. The **COSX grid** (1 to 5), shown when
    COSX is used, is chosen automatically: 1 for a density, 2 for an optimisation or frequencies, which need at least 2.
    Not for correlated, CI or excited-state methods.
  - *Fitted (RI)* makes Coulomb and exchange in the fitting basis: faster than COSX below about 100 atoms.
  - *Exact* fits nothing; a fitting basis is then not used.

  Total energies of COSX and fitted runs lie 0.1 to 3 mEh apart: compare energies only between runs of one kind. For a
  functional without exact exchange (PBE, r²SCAN) COSX and *Fitted (RI)* are the same. *Fitted (RI)* and *Exact*
  appear only when the NoSpherA2 library in use knows them.

The results list the options DUSK used ("DUSK options: ..."). The box appears only when the NoSpherA2 library in use
reads these keys (`dispersion`, `solvent`, `relativistic`, `jk`); with an older library it is hidden.

## Afterwards

Tick what should run on the result:

- **density and ESP maps** (grid spacing and margin below it),
- **form factors for refinement**: give the CIF (filled in when the molecule came from one), and the `.hkl` or a d_min; the table is made in the same run,
- **bonding analysis** (QTAIM and ELI-D basins).

Maps and the bonding analysis start only when DUSK finished and wrote a new wavefunction; after a failure they are
not started.

## 3 Run

Run stays disabled while the panel lists a problem (an impossible multiplicity, a basis set without functions for an
element, …): fix what it says. **Show input file** shows what is sent to DUSK; **Save input…** keeps it, **Load
input…** reads one back (lines DUSK does not read are left out, and the panel says which). The SCF is plotted
while DUSK runs, one point for each iteration.

**A second method for the same molecule replaces the first one's files**, because they are named after the input file. The
older entry in the Project tree then says that it was overwritten. To keep both, press **Save input…** and give another
name, such as `water_pbe.toml`, then **Load input…** it: its results are `water_pbe.owf.fchk` and so on.

Run writes the input as `<molecule>.toml` beside the molecule (after **Load input…**: into the file you loaded). If a
file of that name is there that this program did not write, for example your own input or one kept with **Save
input…**, it is first copied to `earlier_<molecule>_1.toml` in the same folder, and a message at the top says so. A
file this program wrote starts with the line `# Written by the NoSpherA2 GUI` and is replaced without a copy: remove
that line if you changed the file by hand and want it kept.

## 4 Results

- The green line: method, basis set and molecule of the run, iterations, the energy in Eh (hartree; for a correlated method, CI or
  an excited state its own total energy, not that of the SCF), time.
- The **convergence plot** of the SCF (energy change and the DIIS error per iteration), the **energies** (switch the
  unit; correlated methods add their correlation energy), the **natural occupations** of correlated, CI and excited
  states, the **states** of CI and the **excitations** of CIS/TD-DFT with their oscillator strengths as a table and a
  stick spectrum, and for Hartree-Fock and DFT the **orbital energies** as a level diagram with the HOMO-LUMO gap.
- **Files**: Hartree-Fock, DFT and correlated methods write `<name>.owf.fchk` (correlated: the natural orbitals); CI
  and excited states write `<name>.molden` with the natural orbitals of the chosen state.
- **After an optimisation**: `<name>.opt.xyz` is the final geometry (its **Show** button loads it into the 3D view)
  and `<name>.opt_traj.xyz` holds every step. A plot shows the energy per optimisation step.
- **After frequencies**: a table of the vibrations (cm⁻¹ and reduced mass), the zero-point energy, and the enthalpy H
  and free energy G at your temperature, in the energy table. `<name>.freq.molden` holds the normal modes; **Show** on
  it opens [the table of frequencies](help:view-frequencies), where selecting a mode draws arrows on the atoms in the
  3D view. A negative frequency is an imaginary one: the banner then warns that the structure is not a minimum.
- **What next?**: form factors, maps or the bonding analysis with this wavefunction filled in.

## Problems

- **It takes long**: run *Quick look* first, then the larger method; see *Basis functions and time* above.
- **It does not converge**: check charge and multiplicity; try another basis set or Hartree-Fock first.
- **DUSK refuses the input**: see [DUSK refuses the input](help:problems#dusk-refuses-the-input).
