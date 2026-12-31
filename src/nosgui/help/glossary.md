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
Gaussian or NoSpherA2's own DUSK compute it; NoSpherA2 reads it from a file (.gbw, .fchk, .wfx, .wfn, .molden).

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

The electron localisability indicator. Its maxima mark atomic cores, bonds and lone pairs; integrating the density
over the region (basin) of each maximum gives the number of electrons in that bond or lone pair.

## ELF

The electron localisation function, a value between 0 and 1 that is high where electron pairs are localised.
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

## SALTED model

The trained model SALTED predicts with: a `.salted` file, or a folder of them, from whoever trained it. It knows only
the elements, and is reliable only for the kinds of surroundings, of the molecules it was trained on.

## novelty

How unlike an atom's surroundings are to everything a SALTED model saw in training: 0 for familiar, towards 1 for
new. Where it is high, the predicted density is a guess.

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

## DUSK

NoSpherA2's own quantum chemistry (Hartree-Fock, DFT, correlated and excited states). It computes a wavefunction for a molecule from its
coordinates, so you do not need ORCA or Gaussian for a first calculation. Run it in its own panel, or let a task run
it first (*Density from › Calculate it now*).

## Fukui function

How the density changes when an electron is added (f+) or removed (f-): large values show where a molecule is
attacked by nucleophiles or electrophiles. It is made from the HOMO and the LUMO, so it needs a HF or DFT calculation.

## localisation index

The number of electrons that stay inside one QTAIM atom, not shared with any other. The localisation index plus
the delocalisation indices of an atom add up to its electron count.

## delocalisation index

δ(A,B): the number of electron pairs two QTAIM atoms share. About 1 for a single covalent bond, 2 for a double bond,
less for a polar or ionic bond, and far less for contacts between molecules such as hydrogen bonds.

## bond index

A number for the strength of a bond in electron pairs. The Roby-Gould indices split it into a covalent part
(electrons shared) and an ionic part (charge passed from one atom to the other).

## covalency

The covalent share of a bond in percent. With Roby-Gould bond indices it is covalent² / total²; in the EQC energy
decomposition it is the share of the bond energy that comes from the electrons' binding energy. 100 % is purely
covalent, 0 % purely ionic. The two scales are different: compare numbers of one kind only.

## RGBI

Roby-Gould bond indices: covalent and ionic bond indices of every pair of atoms, computed from projections of the
density matrix onto the atoms' orbitals.

## EQC

Rahm and Hoffmann's energy decomposition based on the average electron energy: a bond energy is split into the
change in the electrons' binding energy (covalent) and the change in the classical repulsions (electrostatic).

## lattice energy

The energy that holds a crystal together, per molecule: the sum of the interaction energies of one molecule with all
its neighbours, halved because each pair is shared by two molecules. Negative means bound.

## polarisability

How easily the electrons are shifted by an electric field. It is a volume (bohr³ in atomic units, or Å³): larger means
softer. As a tensor it says how much this depends on the direction of the field.

## atomic dipole

How far an atom's own electrons sit off-centre, towards its neighbours or lone pairs, in e bohr. Electrons count as
negative, so the dipole points from the negative to the positive end: away from where the electrons are shifted. With
the atomic charges it describes the atom's electrostatic field better than charges alone.

## ellipticity

How far the density across a bond at its critical point is from round: near 0 for single and triple bonds, larger for
double bonds and strained rings.

## bond path

The ridge of highest density that links two bonded atoms through their bond critical point. It is longer than the
straight distance when the bond is bent. The 3D view draws it as a black line while critical points are shown.

## displacement ellipsoid

The surface within which an atom is found with a given probability (often 50 %), drawn from the anisotropic
displacement parameters (ADPs) of a refinement. Long or flat ellipsoids can point to disorder or a model problem.

## hydrogen bond

A contact D–H···A in which a hydrogen bonded to a donor D points at an acceptor A with a lone pair. This program
draws one where D and A are N, O or F, H···A is up to 2.7 Å and the D–H···A angle at least 110°.

## symmetry code

The name of the symmetry operation and cell shift that made a copy of an atom, such as 2_655: operation 2 of the
space group, moved by one cell along a. Each digit is 5 plus the cells moved; where one digit is not enough the numbers
stand apart: 2_(10,6,6).

## fractal dimension

How rugged a residual-density map is at each value. Plotted against the residual density, pure noise gives one
symmetric parabola with its top near 3; shoulders, a tilt or a low top point to errors in the model or the data.

## residual density

What is left of the measured density after the model is subtracted (the difference Fourier map of a refinement).
Featureless noise means the model explains the data.

## preset

Named settings of one task, saved to use again or to share. Built-in presets come with the program; your own are made
with **Save as…** in step 2.

## transition state

The highest point on the easiest way from one structure to another: every small motion raises the energy, except the
one that leads over to the other side. Its energy above the start is the barrier, which decides how fast the reaction
is. In a frequency calculation it has exactly one imaginary frequency.

## reaction path

The structures a molecule passes on the way from one minimum to another, over one or more transition states. DUSK looks
for it between two structures with the same atoms in the same order.

## restricted

A calculation with one spatial orbital for both spins, for closed shells (multiplicity 1). Unrestricted calculations
give each spin its own orbitals, needed whenever there are unpaired electrons.

## basis functions

The individual functions of a basis set placed on the atoms. Their number sets the cost of a calculation: Hartree-Fock
and DFT grow with about its third power, coupled cluster with the sixth.

## MBIS

Minimal basis iterative stockholder: a partitioning in which each atom's share adapts to the molecule (atoms become
charged and smaller or larger). EMBIS extends it with more shells per atom.

## TFVC

Topological fuzzy Voronoi cells: a partitioning with smooth cell borders placed close to where QTAIM puts them.

## working folder

The folder in which a task runs and writes its files and log: the folder of its first input file, unless you choose
another under Advanced settings.
