## In short

A SALTED model learned the density from a set of training molecules. This task compares the surroundings of each
atom of your molecule with what the model saw in training, before you trust a predicted density
([where the density comes from](help:sources)). It computes no density and changes no file of yours.

## Where the files come from

The molecule is the same `.xyz` you give the prediction (*Predict it with a SALTED model* in step 1 of a task). The
model comes from whoever trained it; this program does not train models. After a run with a predicted density,
**What next?** opens this task with both filled in.

## Using the results

The table opens under **Results** and the atoms in the 3D view are coloured by their novelty
([how to read it](help:view-salted-distance)). Compare the atoms with each other: most atoms of a molecule like the
training molecules sit close to 0, and the atoms that stand well above the rest are where the prediction is least
reliable. If those are the atoms you care about (the ones in the bond you study, the ones near a heavy-atom site),
calculate the density instead (*Calculate it now (DUSK)*), or look for a model trained on molecules more like yours.
**Predict the density and draw it as maps** under **What next?** goes on with the same molecule and model.

## Common problems

- **Every atom is far out**: the model was trained on very different molecules; a prediction from it is not
  meaningful for yours.
- **A low novelty everywhere, yet the density looks wrong**: the check says how familiar each atom's surroundings are
  to the model, not how large the error of its density is. Compare once with a calculated density of a small molecule
  like yours.
- **The molecule is not an .xyz file**: see [The molecule is not an .xyz file](help:problems#the-molecule-is-not-an-xyz-file).
