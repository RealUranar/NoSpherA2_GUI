# Reading a SALTED model check

Made by *Check a SALTED model against my molecule*. One row per atom; the line above the table names the atom that
lies furthest outside the model's training.

## How to read it

- **Novelty**: 0 means the model has seen surroundings like this atom's in its training molecules; towards 1 it has
  not, and its predicted density around this atom is a guess. The bars show it at a glance. There is no fixed limit:
  compare the atoms of your molecule with each other and look for those well above the rest.
- **Similarity**: how close the atom's surroundings come to the nearest ones the model was trained on (1 = the same).
- **Status**: *ok*, or why the model cannot describe this atom.
- **Model**: the model file used for this atom; a folder of several models gives each atom the one that suits it,
  as the prediction itself does.

The check says how familiar each atom is to the model, not how large the error of the predicted density is.

## What to do with it

- **Colour atoms by novelty** is on when the table opens: the 3D view shows where the unfamiliar atoms are, with a
  colour bar. Untick it for the element colours.
- **Select rows**: their atoms light up in 3D.
- Right-click › **Export CSV…** for a spreadsheet (the task also writes `<molecule>_salted_distance.csv`).
- When the atoms you care about are far out, calculate the density instead ([where the density comes
  from](help:sources)).
