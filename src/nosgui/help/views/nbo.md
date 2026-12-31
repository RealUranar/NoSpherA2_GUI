# Reading natural bond orbitals

Made by *Natural bond orbitals and resonance* and *Full bonding analysis*. The method is Weinhold's NBO analysis,
computed by NoSpherA2 itself. Buttons above the table switch between the parts.

## Charges

Natural charges (NPA) per atom; see [charges](help:view-charges).

## Orbitals

The molecule's electrons as a Lewis structure: **BD** bonds, **BD\*** antibonds, **LP** lone pairs, **CR** cores
(Rydberg orbitals are hidden; tick to show them). **Occupancy** is near 2 for a filled bond or lone pair (1 per spin
for open shells); clearly less means the orbital gives electrons away (see Donor-acceptor). **Energy** is a dash when the wavefunction has no
Fock matrix (many converted files, natural orbitals); then there are no E(2) values either. **Hybrid composition** gives each atom's share and hybrid:
*sp2.00* has twice as much p as s character, and a 70 % / 30 % split marks a polar bond.

## Donor-acceptor

Electrons leaking from a filled orbital (donor) into an empty one (acceptor). **E(2)** in kcal/mol is the
stabilisation this brings: the larger, the stronger the delocalisation (hyperconjugation; a hydrogen bond shows as a
lone pair donating into an X–H antibond). Sort by E(2) to see the strongest first; only donations above the
analysis' threshold are listed.

## Resonance

With NRT asked for: the resonance structures by **weight** (%) and how each differs from the leading one, and the
**natural bond orders** split into covalent and ionic parts. Compare structures by rank, and give the threshold with
any weight you quote.

In an open shell the alpha and the beta electrons have their own resonance structures: they are ranked per spin, and the
weights of each spin add up to 100 %. The bond order to compare with other molecules is the row *alpha + beta*.
