# Reading the EQC bond energy

Made by *Bond energy (EQC)*: Rahm and Hoffmann's energy decomposition. The molecule and each fragment are computed
at the molecule's geometry, and the bond energy ΔE (energy of the molecule minus that of the fragments) is split
into two parts.

## The bar

The upper bar is the bond energy, the lower bar its two parts stacked:

- **Δ(nX̄), covalent part**: the change in the electrons' binding energy when the bond forms (sharing electrons).
- **Δ(Vnn − Eee), ionic part**: the change in the classical repulsions of nuclei and electrons (electrostatics).

The line above: **covalency** and **ionicity** in % of the bond energy (they add up to 100 %). **Q** goes from +1
(all covalent) to −1 (all ionic). A part can have the opposite sign of ΔE: then the other part carries the bond.

## The tables

**Energy terms**: ΔE, its parts and the same per electron, in the unit you choose (kJ/mol by default).
**Molecule and fragments**: the energy terms of each wavefunction, its electron count and SCF steps. Check that every
fragment converged before you quote a number. Opened from its run, the table also names each fragment's atoms, and selecting
a row lights them up. The fragments are not relaxed: this is a bond energy at fixed nuclei.
**Orbital pairs (ETS-NOCV)**: a second split of the same bond energy, with the orbitals behind it; see
[the orbital pairs of a bond](help:view-nocv).
