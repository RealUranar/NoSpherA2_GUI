# Reading intrinsic bond orbitals

Made by *Intrinsic bond orbitals (IBO)*, read from its log. One row per occupied orbital, with a second tab of the
intrinsic atomic (IAO) charges.

## How to read it

- **IBO**: the orbital's number, the one *Orbitals to draw* and the cube files use.
- **Type**: **core**; **lone pair** (on one atom); **bond** (two atoms hold at least 0.85 of it); **delocalised**
  (spread over more atoms: aromatic rings, multicentre bonds).
- **Occupation**: always 2 e; the orbitals are the occupied orbitals of a closed shell, rotated.
- **Energy** (Eh): the orbital's diagonal Fock matrix element; cores lowest, lone pairs highest.
- **Atoms and their shares**: each atom with at least 0.01 of the orbital's charge, largest first. A C-H bond reads
  about C 0.59, H 0.41; an even share means a non-polar bond.
- **Picture**: *yes* when the run drew this orbital as a cube.
- **IAO charges** (second tab): nuclear charge minus the electrons in the atom's intrinsic atomic orbitals, with the
  total last. Like every scheme's, compare them within the scheme only.

## What to do with it

- **Select rows**: their atoms light up in 3D.
- **Show orbital in 3D** (when pictures were drawn): draws the selected orbitals' cubes. To draw others, run the task
  again with *Draw chosen orbitals in 3D* and their numbers.
- **IAO charges › Colour atoms by charge**: red negative, blue positive.
- Right-click › **Export CSV…** for a spreadsheet.
