# Reading atomic charges and multipoles

Made by *Atomic charges*, *Natural bond orbitals*, *Full bonding analysis* and *More analyses*. One row per atom.

## How to read it

- **Charge** (e): nuclear charge minus the electrons the scheme gives the atom. Negative: the atom gained electrons.
  The bars show the sign at a glance; the last row is the total, which should equal the molecule's charge.
- **NPA** (natural population analysis) also splits each atom's electrons into **core**, **valence** and
  **Rydberg** (small values are normal) and, for open shells, the **spin density**: where the unpaired electron sits.
- **A density partition** (Hirshfeld, MBIS, TFVC, …) adds each atom's [dipole](term:atomic-dipole) |μ| and its
  components in e bohr, and the traceless quadrupole in e bohr²; the line above the table gives the molecule's dipole
  in debye. For an ion it is measured from the centre of nuclear charge, because the dipole of an ion depends on the point it
  is measured from. The electrons count as negative: a dipole points away from where they are shifted, and a negative Qxx, Qyy
  or Qzz means they are stretched along that axis.
- **The charges add up to the core electrons**: a file of valence electrons only (an xTB calculation, or one with core
  potentials after a conversion) gives charges that are too positive by each atom's core. The line above the table then says so and names the
  **Core potentials (ECP)** setting of *Atomic charges* that adds them.
- **Core potentials (ECPs)**: the core electrons they replace are not in the wavefunction, so the electron counts of a
  heavy atom are smaller by them (its charge is not). The line above the table names them.
- **Five schemes side by side** (*Full bonding analysis*): the same atoms divided five ways.

Charges depend on the scheme: Hirshfeld charges are small, QTAIM and MBIS charges larger. Compare trends within one
scheme, never values across schemes.

## What to do with it

- **Select rows**: their atoms light up in 3D.
- **Colour atoms by charge**: red negative, blue positive, with a colour bar; with several schemes choose one beside it.
- **Show dipole arrows**: each atomic dipole as an arrow on its atom, from its negative to its positive end. The
  electrons are shifted the other way. The atoms are see-through while arrows are shown.
- Right-click › **Export CSV…** for a spreadsheet.
