## Where the files come from

Seven calculations of the same molecule with your quantum-chemistry program: one without a field and one each with
a field along +x, −x, +y, −y, +z and −z. Same geometry, method and basis set; only the field changes.
**Field strength** must be the field you used.

## Using the results

The polarisability tensors per atom open under **Results** ([how to read them](help:view-polarizability)).

## Common problems

- **Nonsense values**: a field file is in the wrong slot (sign or axis swapped), or the field strength differs from
  the one of the calculations.
- **The partitions disagree**: they divide the molecule differently; compare atoms within one.
