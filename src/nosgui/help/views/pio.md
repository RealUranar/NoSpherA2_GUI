# Reading principal interacting orbitals

Made by *Principal interacting orbitals (PIO)*. The molecule is cut into fragments A and B. Each row is one orbital of A and one of B that
interact with each other and with nothing else across the cut.

## How to read it

- **Bond index**: what the pair adds to the bond index between A and B. 1 is a full two-electron bond. In an open shell each spin has its
  own pairs, and a full bond is 0.5 in both.
- **Share**: its part of the whole bond index. The pairs at the top carry the bond.
- **Electrons in A / in B**: about equal means a covalent bond. 0.2 and 1.8 means that B donates into an empty orbital of A;
  1.8 and 0.2 is the way back (back-donation). For one electron pair they add up to 2.
- **Orbital of A / of B**: the atoms and shells it is made of (shares of 5 % and more). An empty cell: no single one reaches 5 %.

## Where it misleads

- **The index is no energy.** A pair with a large index can be weak. For energies use *Bond energy (EQC)* and its orbital pairs.
- **Pairs of equal index** (the two π bonds of a linear ligand) can be mixed with each other at will: look at them together.
- **The result belongs to the cut.** An atom with four neighbours shows four pairs when it is a fragment alone. To see one bond, put each
  side of it into one fragment.
- **Ionic bonds** look weak: nearly all electrons sit on one side, and the index is close to 0.

## What to do with it

- **Select rows**: their atoms light up in 3D.
- **Show pair in 3D** (when pictures were drawn): draws the orbital of A and the one of B, both with their two signs. To draw more, run the
  task again with a larger *Pairs to draw in 3D*.
