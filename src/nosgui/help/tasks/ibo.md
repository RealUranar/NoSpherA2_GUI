## Using the results

Run the list first: it opens as a table in Results with each orbital, its type and the atoms it sits on (with
atomic charges; see [reading intrinsic bond orbitals](help:view-ibo)). Then draw the ones
you want: by number, `all`, or two atom labels such as `C2:C5` for the bond orbitals between them. The pictures are
cubes drawn with both signs; tick more in the Project tree.

## Common problems

- **"IBO: localisation did not converge"**: happens with some metal complexes; compare with *Natural bond orbitals*.
- **"only closed-shell wavefunctions with occupations 0 or 2 are supported"**: the file holds natural orbitals (CASSCF,
  MP2, CCSD) or an open shell; use *Natural bond orbitals and resonance*, which takes both.
- **Only `.gbw`, `.molden` or `.fchk`**: the localisation needs the basis set and all orbitals of the calculation, with spherical functions.
- **Faceted pictures**: use a finer grid spacing (0.1 Å) for figures.
