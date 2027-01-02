# Where the density comes from

Every map, surface, charge and form-factor table is computed from an electron density. Many tasks start step 1 with
**Density from**, which offers up to three ways to get it. Each button's tooltip says what it does; a task offers only
the ways that can give what it needs.

## A wavefunction file

The usual way: you give the result of a quantum-chemical calculation made before, with ORCA (`.gbw`), Gaussian
(`.fchk`), another program (`.wfx`, `.wfn`, `.molden`) or the [DUSK panel](help:dusk) (`.owf.fchk`).
[Where your files come from](help:files) says where each kind is written.

**Choose it when** you already have the calculation, or you need a method, basis set or setting that the other two
ways do not offer (a solvent model, a correlated method, a particular program your group uses). Every task and every
choice in it works with a file that has orbitals.

## Calculate it now (DUSK)

You give the **Molecule** (an `.xyz` file) and, under it, the **Method**, the **Basis set**, the **Charge**, the
**Multiplicity** and the **Surroundings**. Run then does two things in a row: DUSK, NoSpherA2's own quantum chemistry, calculates the
wavefunction (step 3 says *Calculating the wavefunction (DUSK)…*), and the task runs on it. To you it is one run:
one Cancel stops both, and if the calculation fails the task does not start and the failure is shown as the run's.

**Choose it when** you have only the geometry and want a result now, without ORCA or Gaussian. r²SCAN with def2-SVP
(the default) is a good start; def2-TZVP for results you report. For a refinement the molecule must sit exactly where
the CIF puts it, hydrogens included.

**Surroundings.** A molecule in a crystal is polarised by its neighbours; a calculation in vacuum knows nothing of them.
A solvent here is not made of molecules: it is a medium around the molecule (C-PCM) that answers to its charges, *Water*
the most, *Toluene* hardly. In a benchmark of Hirshfeld atom refinement on amino acids, 2,496 refinements each, a solvent
model improved almost all structures (Brüx, Meurer & Kleemiss, *Struct. Dyn.* **12** (2025) 054101). *Water* is therefore
the default in the refinement tasks; it takes about half as long again as *Vacuum (none)*. The tasks that look at the
molecule itself (maps, charges, bonds) start in vacuum.

The **Molecule** slot has a **From 3D view** button while the 3D view shows a structure. It takes the molecule in the
view: an `.xyz` file shown whole is used as it is; otherwise (selected atoms, or a crystal, whose whole molecule is
taken, never the cell, and only one part of a disorder: the slot names it) it writes `<name>_molecule.xyz` into the working folder (else next to the source file) and
fills the slot with it. A file of that name with other content (one you edited) is kept: it writes
`<name>_molecule_2.xyz`, `_3`, … instead.

**In a form-factor task the molecule comes from the CIF.** *Form factors for a refinement*, *Form factors without a
reflection file* and *Form factors from a fitted density (RI)* tick **Take the molecule from the CIF, rebuilt on every Run**: there is no Molecule
slot, and under the box a line says *Molecule: from `<name>.cif` (n atoms), rebuilt on every Run*. On every Run the
CIF is read again and its molecule built as **From 3D view** builds a crystal's (every molecule of the asymmetric unit
made whole, atoms on a special position once, so Z' > 1 gives all of them in one calculation); it is written on Run as
`<name>_from_cif.xyz` in the working folder (the CIF's, unless you chose one), only when its atoms moved. So a HAR cycle is: refine in
Olex2, press Run, load the new table. The calculation is repeated only when the molecule changed, and it then starts
from the orbitals of the previous cycle, which is quicker. A CIF with disorder parts is refused (*Form factors for
disorder and several molecules* is the task for those), and so is one that cannot be read or completed; a CIF with
carbon but no hydrogen atoms is used with a warning. When the CIF is newer than the task's last table, the line says
so, and after a run also the text beside Run: Run makes a new one. Untick the box to use an `.xyz` of your own instead (the Molecule slot then shows: Browse, From 3D
view), or drop one on the panel: it is then used as it is, and the CIF does not change it.

**What it writes**, in the molecule's folder (the working folder), named after the molecule and the settings, so that
runs with other settings never share a file: `<molecule>_<method>_<basis>`, with `_q<charge>` when the charge is not 0
`_m<multiplicity>` when the multiplicity is not 1 and `_<solvent>` when there is one (`alanine_r2scan_def2-svp`, `water_hf_sto-3g_q1_m2`):

- `<molecule>_<method>_<basis>.owf.fchk`: the wavefunction. Step 4 lists it with the number of SCF iterations and the
  energy. It is an ordinary wavefunction file: choose it under *A wavefunction file* in any other task.
- `<molecule>_<method>_<basis>.toml`: DUSK's input, written by this window.

The calculation uses **density fitting** (fitting basis def2-universal-jkfit), which is faster; Hartree-Fock and the hybrid functionals
(PBE0, B3LYP, ωB97X) make their exchange by [COSX](help:dusk#environment-and-corrections) (older NoSpherA2
versions: fitted too). The [DUSK panel](help:dusk) uses exact integrals unless you choose a fitting basis there, so its energy for
the same method and basis set differs a little (with def2-SVP 0.03 mEh for water, 0.04 to 0.12 mEh for alanine).

**It is reused.** Press Run again with the same molecule and the same method, basis set, charge, multiplicity
and surroundings, and the calculation is not repeated: step 4 says *Using the wavefunction calculated before*. Edit the `.xyz` (or put
another molecule under its name), and it is calculated again, overwriting that `.owf.fchk`; other settings write files
of their own. A task waits for its own calculation and runs right after it, even when another Run came in between.

**Your own input is safe.** A `.toml` of that name that this window did not write (one you wrote for DUSK yourself) is
never overwritten: Run stays disabled and says so. Move that file, or choose another working folder under Advanced
settings.

**How long it takes**: for a molecule of about ten atoms with the default settings, seconds (alanine, 13 atoms,
r²SCAN/def2-SVP: a few seconds on a desktop computer); def2-TZVP takes longer. The cost grows with about the third
power of the molecule's size: twice the atoms, about eight times the time.

**What it cannot do**: here you choose from a short list of methods and basis sets that were tested. Every basis set
the window offers (here and in the [DUSK panel](help:dusk)) passed a check with this NoSpherA2 version: a set that
stopped with an error or gave a wrong energy in it is not offered. Correlated
methods (MP2, coupled cluster), CI, excited states, other basis sets and the finer settings are in the
[DUSK panel](help:dusk): calculate there, then give its `.owf.fchk` as a file. DUSK computes one molecule by itself,
not the crystal around it. Elements beyond krypton need def2-SVP or def2-TZVP (see
[DUSK has no ECP for a heavy atom](help:problems#dusk-has-no-ecp-for-a-heavy-atom)).

## Predict it with a SALTED model

You give the **Molecule** (an `.xyz` file) and a **SALTED model**: a folder of models or one `.salted` file, which
comes from whoever trained it (this program does not train models). A machine-learning model then predicts the
density from the geometry alone, in about a second, and the task runs on it.

**Choose it when** the molecule is large or there are many of them, and a model trained on similar molecules exists.

**What it cannot do**:

- **No orbitals.** A predicted density is a sum of atom-centred functions, not a wavefunction. Everything that needs
  orbitals (ELF, single orbitals, critical points and ELI-D basins, NBO, bond indices, …) is hidden while this source
  is chosen, and tasks built only on orbitals do not offer it. See
  [The density has no orbitals](help:problems#the-density-has-no-orbitals).
- **Only what it was trained on.** The model must know every element of the molecule, or the run stops (see
  [The SALTED model does not know an element](help:problems#the-salted-model-does-not-know-an-element)). The
  form-factor tasks do not stop: an atom the model does not know gets a spherical form factor (IAM), and an orange
  warning under **Results** names it. And the model is only reliable for atoms whose surroundings look like those in its training molecules.

**Two tasks use a SALTED model in their own way.** The *Hirshfeld surface* task offers it under **Electrostatic
potential from** (*Predict the density with a SALTED model*): the molecule's `.xyz` file and the model give the
potential on the surface, without a wavefunction. The *Interaction energy* task has the mode **Two molecules, densities
predicted by a SALTED model**, offered once both molecules are `.xyz` files: the model predicts each density.

**Check the model first.** After a run with a predicted density, the first entry under **What next?** is *Check how
well the SALTED model knows this molecule*: the task [Check a SALTED model against my molecule](help:salted_check).
For every atom it gives a novelty between 0 (the model has seen surroundings like this) and 1 (it has not), as a
table and as atom colours in the 3D view. Atoms well above the rest are where the predicted density is a guess. It
says how familiar each atom is to the model, not how large the error of the density is; for a number on that, compare
once with a density from a real calculation (*Calculate it now (DUSK)*) of a small molecule like yours.

## Which one?

| You have | Choose |
| --- | --- |
| A calculation already done, or you need full control | A wavefunction file |
| Only the geometry, a molecule of up to a few dozen atoms | Calculate it now (DUSK) |
| Only the geometry, a large molecule, and a model trained on similar ones | Predict it with a SALTED model, then check the model |
