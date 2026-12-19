# Glossary

Short explanations of the words this program uses. In every help page these words are underlined with dots:
point at one to read its entry.

## HAR

Hirshfeld atom refinement. A crystal-structure refinement in which every atom scatters with its own
non-spherical form factor, cut out of a quantum-chemical electron density, instead of the spherical free-atom
form factors of the standard model (IAM). Hydrogen positions and bond densities come out much better.
NoSpherA2 computes those form factors; Olex2 (olex2.refine) does the refinement.

## IAM

Independent atom model: the standard refinement model, in which every atom is a spherical free atom. HAR replaces it.

## form factor

How strongly one atom scatters X-rays in the direction of a given reflection. It is the Fourier transform of the
atom's electron density. A table of form factors for every atom and every reflection is what a non-spherical
refinement needs.

## .tsc

The file that holds a table of form factors: one value per atom and reflection. `.tsc` is text, `.tscb` the same
table in binary (smaller and faster to read). Olex2's refinement reads both.

## wavefunction

The result of a quantum-chemical calculation of a molecule: its orbitals and the basis set they are made of.
From it every property of the electrons follows: the density, the potential, bonds. Programs such as ORCA,
Gaussian or the bundled OCC compute it; NoSpherA2 reads it from a file (.gbw, .fchk, .wfx, .wfn, .molden).

## basis set

The set of functions centred on the atoms from which a calculation builds its orbitals, named like def2-SVP or
def2-TZVP. Larger sets are more accurate and slower. Some analyses (NBO, bond indices) need the basis set itself,
which .wfn and .wfx files do not keep.

## partitioning

The rule that cuts a molecule's electron density into atoms. Hirshfeld is the classic one for HAR; Becke, TFVC,
MBIS and EMBIS are alternatives with sharper or more chemical boundaries.

## Hirshfeld

Hirshfeld partitioning gives each atom the share of the density that its spherical free atom would have at that
point (the "stockholder" rule). It is the partitioning that gave HAR its name.

## Hirshfeld surface

The surface around a molecule in a crystal where its own (promolecule) density and that of all its neighbours are
equal. Coloured by distances it shows which atoms touch the neighbours. Not the same thing as Hirshfeld
partitioning, though it uses the same idea.

## d_norm

The distance from a point on the Hirshfeld surface to the nearest atom inside plus the nearest atom outside,
each relative to that atom's van der Waals radius. Red spots (negative) are contacts shorter than the sum of the
radii, such as hydrogen bonds.

## fingerprint plot

A two-dimensional histogram of the Hirshfeld surface: the distance to the nearest atom inside (d_i) against the
distance to the nearest atom outside (d_e). Each kind of contact has its own shape.

## d_min

The resolution of a data set: the smallest lattice-plane spacing (in Å) whose reflection was measured. Smaller is
better. A form-factor table can be made for every reflection up to a d_min instead of from a reflection file.

## CIF

Crystallographic Information File: the text file a refinement program writes with the cell, the symmetry, the atom
positions and their displacement parameters.

## asymmetric unit

The smallest part of a crystal structure from which the symmetry builds the whole crystal. A CIF lists its atoms.

## cube

A file with the values of one quantity (density, potential, ...) on a regular three-dimensional grid. The 3D view
draws it as a surface at one value (the isovalue). `.cube` is text, `.cubeb` the same in binary.

## isovalue

The value at which a surface is drawn through a cube: everything inside has a higher value. A smaller isovalue
gives a larger, smoother surface. Change it under Display.

## ESP

The electrostatic potential of the nuclei and electrons: what a positive test charge would feel. Negative (red in
most colourings) where it would be attracted, as near lone pairs; positive (blue) where it would be repelled.

## Laplacian

The Laplacian of the electron density, its second derivative. Negative where charge is concentrated (bonds, lone
pairs), positive where it is depleted.

## deformation density

The molecule's density minus the density of spherical free atoms at the same positions: what forming bonds moved.

## ELI-D

The electron localizability indicator. Its maxima mark atomic cores, bonds and lone pairs; integrating the density
over the region (basin) of each maximum gives the number of electrons in that bond or lone pair.

## ELF

The electron localization function, a value between 0 and 1 that is high where electron pairs are localised.
An older relative of ELI-D.

## QTAIM

The quantum theory of atoms in molecules (Bader). It divides a molecule into atoms along the surfaces where the
density's gradient has no flux, and characterises bonds by the density's critical points.

## critical point

A point where the gradient of the density is zero. Each atom has one at its nucleus; a bond critical point lies on
each bond path, a ring critical point inside each ring, a cage critical point inside each cage.

## basin

The region of space that belongs to one maximum: in QTAIM the atom around a nucleus, for ELI-D a core, bond or lone
pair. Integrating over a basin gives its electron count, charge or volume.

## NBO

Natural bond orbitals: the orbitals of a wavefunction rewritten as one- and two-centre pieces that match a Lewis
structure, i.e. lone pairs and bonds. Their donations into empty orbitals (second-order energies, E2) measure
hyperconjugation and other delocalisation.

## NPA

Natural population analysis: atomic charges from the natural atomic orbitals. Less dependent on the basis set than
Mulliken charges.

## NRT

Natural resonance theory: the weight of each resonance structure in a molecule, and bond orders averaged over them.

## RDG

The reduced density gradient. Small where the density is nearly flat between molecules: low RDG at low density
marks non-covalent interactions (NCI).

## NCI

Non-covalent interactions such as hydrogen bonds or van der Waals contacts, made visible as surfaces of low RDG
coloured by the sign of the second density eigenvalue times the density.

## ECP

Effective core potential: the core electrons of a heavy atom replaced by a potential in the calculation. Form factors
must then add the missing core back, which the ECP setting of a table task does.

## RI fit

Density fitting (resolution of the identity): the density written as a sum of atom-centred auxiliary functions.
It gives a compact density from which form factors are quick to compute.

## SALTED

A machine-learning model that predicts a molecule's fitted electron density from its geometry alone, without a
quantum-chemical calculation.

## XCW

X-ray constrained wavefunction fitting: a wavefunction computed so that it also reproduces the measured
structure factors, weighted by a factor lambda.

## multiplicity

2S + 1, from the number of unpaired electrons: 1 for a closed shell (all paired), 2 for one unpaired electron,
3 for two.

## Hartree-Fock

The simplest quantum-chemical method: each electron moves in the average field of the others. Quick, but without
electron correlation.

## DFT

Density functional theory: a quantum-chemical method that includes electron correlation through a functional
(r²SCAN, PBE0, B3LYP, ...). The usual choice for the wavefunction of a HAR.

## OCC

The quantum-chemistry program bundled with NoSpherA2. It computes a wavefunction for a molecule from its
coordinates, so you do not need ORCA or Gaussian for a first calculation.

## Fukui function

How the density changes when an electron is added (f+) or removed (f-): large values show where a molecule is
attacked by nucleophiles or electrophiles.
