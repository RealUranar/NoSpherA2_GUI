
## Using the results

The table opens in Results with the most frequent arrangement drawn in 3D; select another row to see that one. The *Bonds*
tab adds up all arrangements for each bond: how often its electrons are shared evenly and how often they are nearer to one
atom. For more than a few atoms that tab is the useful one, because every combination of the bonds is an arrangement of its own.
See [reading electron arrangements](help:view-pda).

## Getting weights you can trust

Hartree-Fock and DFT orbitals say nothing about electrons of opposite spin avoiding each other. The two electrons of an
H-H bond are then on the same atom half of the time, whatever the basis set. To correct that:

1. Open [DUSK](help:dusk), choose **CASCI (active space)** and give the bonding orbitals, their antibonding partners and their
   electrons as the active space (H2: 2 orbitals, 2 electrons; N2: 6 and 6; water with its lone pairs: 6 and 8). Leave **Valence
   orbitals** ticked: the lowest empty Hartree-Fock orbitals would barely change the weights.
2. When it has run, press **Where the electrons sit** under *What next?*.

A CASSCF from ORCA works as well: add `PrintWF det` to its `%casscf` block (inside `ci ... end`: `TPrintWF 1e-10`) and keep the
output (`.out`) beside the `.gbw` under the same name.

## Common problems

- **It wants determinants**: the file holds natural orbitals with fractional occupations. They alone do not define |Ψ|²; keep the
  `.ci_dets` (DUSK) or the `.out` (ORCA) beside it.
- **It takes long**: the time grows with the snapshots, the electrons and, for a CASCI, the size of the active space. Start with 2,000 snapshots.
- **Hundreds of arrangements below 1 %**: normal for more than about four bonds. Use the *Bonds* tab.
- **The published percentages are different**: those come from wavefunctions with a Jastrow factor, which NoSpherA2 does not have.
