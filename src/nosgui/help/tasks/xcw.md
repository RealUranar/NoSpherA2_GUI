## Where the files come from

The settings file is a short text file of keywords and values (basis set, the lambda steps, ...); **Edit…** next to
it opens an editor for it, and the example has one to start from. No wavefunction file is needed: the fit computes
its own from the basis set named there, for the molecule of the CIF.

## Using the results

Each lambda step writes a table (`NA2_<lambda>.tscb`) and its wavefunction; the table of the last step opens under
**Results**. Pick the step you want to keep and use its table in Olex2, or its wavefunction in the analysis tasks
(**What next?**).

## Common problems

- **It is slow**: Low accuracy checks quickly that everything runs; Normal is for results.
- **Results differ slightly between computers**: with and without a graphics card the numbers differ far below the
  experimental uncertainty. Tick **Do not use the graphics card** when you need to compare runs exactly.
- **The CIF does not match**: the molecule is taken from the CIF, so its atoms and displacement parameters must be
  complete and sensible.
