## Where the files come from

The three files must describe the same structure: the wavefunction computed for the molecule at the positions of
the CIF, and the `.hkl` your refinement reads. In a HAR they change together: after each refinement cycle that
moved the atoms, a new wavefunction is computed at the new positions.

## Using the results

The table (`experimental.tscb`, or `.tsc` as text) is written next to the CIF. Point `olex2.refine` at it, or
select it in the NoSpherA2 tab of Olex2, and refine as usual. *Form-factor table tools* converts between `.tscb`
and `.tsc` and writes a copy keyed by atom labels.

## Common problems

- **"0 asym atoms" or atoms that do not match**: the wavefunction is not at the geometry of the CIF; see
  [The CIF does not match the wavefunction](help:problems#the-cif-does-not-match-the-wavefunction).
- **Heavy atoms computed with ECPs** (def2 basis sets beyond Kr in ORCA): choose the matching **Core potentials**
  setting, or the cores are missing from the form factors.
- **Charge and multiplicity** must be those of the calculation; for a closed-shell neutral molecule leave them.
