# Reading the orbital pairs of a bond (ETS-NOCV)

The third tab of [the bond energy](help:view-eqc), made by *Bond energy (EQC)*. It splits the same bond energy in another way, in three
steps of bringing the fragments together.

## The three parts

- **Electrostatic**: the frozen fragments attract each other.
- **Pauli repulsion**: electrons of the same spin avoid each other. It includes the change of the exchange-correlation energy.
- **Orbital interaction**: the electrons relax: sharing, charge transfer and polarisation.

## The table

It splits the orbital interaction into pairs of orbitals, strongest first.

- **Energy**: how much the pair lowers the energy.
- **Electrons moved**: from the separate fragments into the bond.
- **Gained by** each fragment: the sign tells donation from back-donation. Near 0 for all: sharing or polarisation inside a fragment.
- When the fragments are radicals, the two spins have their own pairs. **Add them before you speak of charge transfer**: in ethane cut into two
  methyls the first α pair moves 0.31 e one way and the first β pair 0.31 e the other way. That is a shared bond, and no charge moves.

**Show flow in 3D** (when pictures were drawn) shows where electrons arrive and where they leave, at ± 0.003 e/bohr³. Two lobes along
the axis are a σ bond; lobes above and below the axis are a π bond.

## Where it misleads

- **The cut decides the answer.** Silver chloride cut into Ag+ and Cl- is electrostatic; cut into atoms it is covalent. Take the cut with the
  smallest orbital interaction, and always say which fragments you used.
- **The three parts are not measurable**; compare them only within a series made with one method, one basis set and the same cut.
- **Not the covalency of the first tab.** That one comes from the energies of the electrons (Rahm and Hoffmann) and can disagree.
- With a density functional the pairs add up to the orbital interaction within 1.5 %. Dispersion is in none of the parts.
