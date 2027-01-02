# Where your files come from

Every task asks for files. This page says which program writes each kind and where to find it.

## .gbw

**.gbw**: written by ORCA next to its output, with the name of the input (`mol.inp` gives `mol.gbw`). If Olex2
ran the calculation for a HAR, it is usually in the `olex2/Wfn_job` folder next to your structure.

## .fchk .fch

**.fchk**: Gaussian writes a binary checkpoint (`.chk`); its `formchk` utility turns it into a formatted `.fchk`.
NoSpherA2's own DUSK writes `<name>.owf.fchk` for Hartree-Fock and DFT, and the task *Convert a wavefunction* can make one.

## .wfx .wfn

**.wfx / .wfn**: written by Gaussian (`output=wfx` or `output=wfn`) and by most quantum-chemistry programs
for AIM analyses. The task *Convert a wavefunction* makes both from a .gbw. They keep the orbitals but not the
basis set, so NBO and bond indices cannot use them.

## .molden

**.molden**: ORCA's `orca_2mkl <name> -molden` writes it. NoSpherA2 reads moldens in ORCA's convention; from
another program prefer a .gbw or .fchk, which cannot be misread.

## .xtb

**.xtb**: a pTB wavefunction file.

## .cif

**.cif**: written by the refinement program (Olex2, SHELXL) for your current model. For form factors it must
belong to the same molecule, at the same geometry, as the wavefunction.

A `.cif` from the Protein Data Bank (mmCIF) is another format: it opens as a protein, see
[Proteins, RNA and DNA](help:proteins).

## .pdb .ent

**.pdb**: a protein, RNA or DNA from the Protein Data Bank, or from any program for macromolecules. It opens as
[ribbons](help:proteins).

## .hkl

**.hkl**: the reflection file your refinement reads, from the data reduction of your measurement.

## .xyz

**.xyz**: plain coordinates in Å: a line with the number of atoms, a comment line, then one atom per line.
Every molecule editor writes it; Olex2 exports the molecule and its surroundings as `asu.xyz` and `pack.xyz`, and
this window makes both from an open CIF (**Make asu.xyz and pack.xyz** above the Hirshfeld-surface task).

## .cube .cubeb

**.cube / .cubeb**: written by the map tasks of this program (and by Gaussian's `cubegen`).

## .tsc .tscb

**.tsc / .tscb**: form-factor tables written by the Refinement tasks of this program.

## .npy

**.npy**: density-fitting coefficients (from *Form factors from a fitted density* or a SALTED prediction).

## .salted

**.salted**: a trained SALTED model: the elements it knows, its fitting basis and its weights. It comes from whoever
trained the model; it is not made by this program.

## .job

**.job**: a short text file for *Interaction energies* in a crystal that names the CIF and, per molecule of the
asymmetric unit, its wavefunction; paths in it are relative to the file. The bundled example `crystal.job` is a
template.

## .toml

**.toml**: the input file of a DUSK calculation. The DUSK panel writes it when you press Run (a file of your
own with that name is first copied to `earlier_<name>_1.toml`; **Save input…** keeps a copy) and reads one with **Load input…**.
