## In short

The standard first step of a Hirshfeld atom refinement: wavefunction + CIF + `.hkl` in, a form-factor table for
Olex2 out. Try the example first: it takes seconds.

## Where the files come from

The three files must describe the same structure: the wavefunction computed for the molecule at the positions of
the CIF, and the `.hkl` your refinement reads. In a HAR they change together: after each refinement cycle that
moved the atoms, a new wavefunction is computed at the new positions.

**A HAR cycle in one click**: choose **Density from** *Calculate it now (DUSK)* (or a SALTED model). The molecule is
then taken from the CIF and rebuilt on every Run ([how](help:sources)), so a cycle is: refine in Olex2, press Run
here, load the new table in Olex2. The wavefunction is calculated again only when the atoms moved, starting from the
previous cycle's orbitals. When the CIF is newer than the last table, the line under the box says so.

## Using the results

The table (`experimental.tscb`, or `.tsc` as text) is written next to the CIF and summarised under **Results**
([how to read it](help:view-tsc)); step 4 checks that its atom count is that of your asymmetric unit and shows the
electron balance of the partition. Before Run, a `.wfn`, `.fchk` or `.xyz` whose atom count differs from the CIF's
asymmetric unit gets a warning (it does not stop the run: a molecule on a symmetry element has more atoms). Point
`olex2.refine` at it, or select it in the NoSpherA2 tab of Olex2, and refine as usual. A second run keeps the
earlier table as `experimental_1.tscb`. *Form-factor table tools* converts between `.tscb` and `.tsc` and writes
a copy keyed by atom names.
For 3D electron-diffraction data tick **Electron diffraction** (advanced): the table then holds electron scattering factors.
For a twinned crystal give the **Twin laws** (advanced), nine numbers per law, the 3x3 matrix row by row, which NoSpherA2 applies as h' = M h (each row times h k l): the
table then also holds the reflections each law turns yours into, so it has more reflections than your `.hkl` (in
one test 42 instead of 23).

## Common problems

- **"No atom of the CIF lies where …" or atoms that do not match**: the wavefunction is not at the geometry of the CIF; see
  [The CIF does not match the wavefunction](help:problems#the-cif-does-not-match-the-wavefunction).
- **Heavy atoms computed with ECPs** (def2 basis sets beyond Kr in ORCA): choose the matching **Core potentials**
  setting, or the cores are missing from the form factors. Step 4 warns when the charges add up to the missing cores.
- **Charge and multiplicity**: a wavefunction file holds its own, so leave them; step 4 says when the charge you set
  does not fit the file. A SALTED prediction needs the charge.
- **It is slow**: *Quick check (accuracy 1)* shows in a minute that the files fit together; use Normal for the
  refinement itself.
