# Reading the aromaticity of rings

Made by every QTAIM analysis (*Critical points and basins*, *Full bonding analysis*). One row per ring closed by bond paths, up to ten
atoms; a ring that a metal is bound to is listed as well as the small rings through the metal.

## The four indices

- **PDI**: electrons shared between opposite atoms of a six-membered ring. 0.105 in benzene, 0.010 in cyclohexane.
- **FLU**: how unevenly the electrons are shared along the ring. 0 in benzene, 0.10 in cyclobutadiene. Only for rings of C-C, C-N and
  B-N bonds.
- **HOMA**: from the bond lengths alone. 1 in benzene, 0 for benzene with fixed single and double bonds, negative in cyclobutadiene.
- **ICOBI**: the bond index over all atoms of the ring at once. 0.050 in benzene, 0.0002 in cyclohexane.

An empty cell means the index does not exist for this ring (wrong size, or no reference for one of its bonds).
ICOBI also needs the basis set, which `.wfn` and `.wfx` files do not hold, and is calculated for rings of up to nine atoms.

## Where they mislead

- **HOMA sees only bond lengths.** Borazine has six equal bonds and gets 0.96, almost benzene. Its electrons stay on the nitrogens: PDI
  (0.016) and ICOBI (0.017) say so. The **Note** column marks such rings.
- **FLU of a B-N ring is measured against borazine itself**: 0.0001 there means "like borazine", not "aromatic".
- **ICOBI and PDI depend on the ring size**: compare six-membered rings with six-membered rings.
- **Rings on a metal** share electrons with the metal and lose aromaticity by PDI and ICOBI while their shape stays even: in
  bis(benzene)chromium PDI falls to 0.03 and HOMA stays at 0.87.
- **Three-membered rings through a metal** (M-C-C) are not aromatic rings. They follow from the metal's bond paths.
- **The level of theory**: FLU's references are for PBE0/def2-TZVP; with another method benzene is not exactly 0.

## What to do with it

Select a row: its atoms light up in 3D. Call a ring aromatic when the indices agree, and say which ones you used.
