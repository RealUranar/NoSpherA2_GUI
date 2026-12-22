## Where the files come from

For two molecules: two structures in the same coordinate frame, as they touch (e.g. two molecules exported from the
crystal). For a crystal: a job file (`.job`) that names the CIF and the wavefunction of each molecule of the
asymmetric unit; the bundled example `crystal.job` explains every line. A `lattice <radius>` line adds the lattice
energy. The mode **Two molecules, densities predicted by a SALTED model** takes both molecules as `.xyz` files and a
SALTED model, which must know every element of both; no calculation is needed, and the charge of each molecule is set
in the options ([where the density comes from](help:sources)).

## Using the results

The crystal is shown and the pair energies open under **Results**, strongest first, with the lattice energy above
them ([how to read them](help:view-interaction)). Select a pair to centre the view between its molecules; switch on
hydrogen bonds in the [crystal tools](help:crystal) to see what holds it. **Show energy framework** above the table
draws every pair as a cylinder between the two molecules, as thick as the pair is strong
([energy framework](help:view-interaction#energy-framework)).

Besides the table (`interaction_energies.txt`) the crystal mode writes `interaction_energies.json`: the same pairs at
full precision with the centres of both molecules, the symmetry operation and the lattice energy, for scripts and
other programs. If the job file names another table with `output`, the JSON takes that name with `.json` (or
`.pairs.json` when the table itself ends in `.json`).

## Common problems

- **A file in the job is not found**: paths in it are relative to the job file.
- **No lattice energy**: add a `lattice <radius>` line (in Å) to the job file.
- **The numbers are a model**: good for ranking contacts and comparing packings, not a replacement for a high-level
  dimer calculation.
