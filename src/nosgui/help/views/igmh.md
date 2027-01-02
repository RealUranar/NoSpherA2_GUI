# Reading contacts between two fragments (IGMH)

Made by *Contacts between two fragments (IGMH)*. Where two atoms interact, the gradients of their densities point against each other
and cancel. δg measures how much they cancel between fragment A and fragment B.

## The surface

**Show contact surface in 3D** draws δg between the fragments, coloured by the signed density:

- **blue**: attraction, such as a hydrogen bond or a bond
- **green**: weak, van der Waals contact
- **red**: repulsion, such as the middle of a ring

The isovalue starts at 0.005, right for weak contacts. Raise it to 0.05 or more for a chemical bond, or the surface swallows the atoms.

## The tables

- **δG** of a pair of atoms: the integral of its δg. **Share**: its part of all pairs.
- **IBSIW** = 100 δG / d²: puts short bonds and long contacts on one scale. A hydrogen bond is near 1, a single bond above 10.
- **Atoms**: how much each atom takes part. **Colour atoms by their share of the contact** shows it on the molecule.

## Where it misleads

- **δG is no energy.** It says where two atoms touch and how closely, not whether the contact holds the fragments together. For energies
  use *Interaction energies* or *Bond energy (EQC)*.
- **The colour is not the strength.** It tells attraction from repulsion by the shape of the density at that point only.
- **The pairs add up to more than the whole**, because gradients inside a fragment cancel too.
- **The reference atoms matter a little**: other programs take other free atoms, which changes δG by 1-3 %.
