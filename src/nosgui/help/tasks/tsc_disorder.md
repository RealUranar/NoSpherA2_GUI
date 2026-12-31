## Where the files come from

One wavefunction per disorder part (or per molecule), each computed for the atoms of its part together with the
ordered atoms. Olex2 sets these calculations up for a disordered HAR. The part numbers you give in each row refer to
the PART numbers of the CIF; open the CIF in 3D and switch **Disorder** in the [crystal tools](help:crystal) to see
which atoms each part holds.

## Using the results

One table for the whole structure, used in Olex2 like any other. Check the number of scatterers under **Results**
([how to read it](help:view-tsc)) against the number of atoms in the CIF before you refine against it.

## Common problems

- **One atom short or too many**: a row names the wrong part, or an atom sits in no part's wavefunction. The table
  is wrong at nearly the right size, so compare the counts.
- **The table shows hashed ids instead of names**: disorder tables are keyed by atom ID because labels repeat across
  parts. That is correct; *Form-factor table tools* can write a labelled copy.
- **"No atom of the CIF lies where the wavefunction or molecule has one"**: a row's parts match no atom that is still free. The CIF is not at fault: check the
  part numbers, and that no two rows name the same part.
- **A fragment does not match**: each wavefunction must be at the positions of its part in the CIF; see
  [The CIF does not match the wavefunction](help:problems#the-cif-does-not-match-the-wavefunction).
