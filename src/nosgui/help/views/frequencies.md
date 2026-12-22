# Reading the table of frequencies

Opened by **Show** on `<name>.freq.molden`, which DUSK writes when you ask for frequencies in the
[DUSK panel](help:dusk). The table lists the vibrations of your molecule, harmonic and at the geometry DUSK used.

## The table

- **Frequency** in cm⁻¹, one line per vibration, numbered from the lowest. The reduced masses are in the DUSK
  panel's table of vibrations.
- Select a line to draw that mode as arrows on the atoms in the 3D view. The arrows show the direction of the
  motion of each atom.
- **Animate…** under the table moves the atoms of the 3D view along the selected mode: **Play** to watch it,
  **Save…** for a GIF, animated PNG or WebP ([making figures](help:figures)). The structure itself is not changed.

## Imaginary frequencies

An imaginary frequency is shown as a negative number, marked *imaginary*. The sentence above the table says how
many there are. If there is one or more,
the structure is not an energy minimum: it is a saddle point, and the banner says so. Optimise the geometry again,
and run the frequencies at the optimised geometry.

Select the mode with the negative number to see which way the atoms want to move.

## What the numbers are good for

Frequencies are only meaningful at a geometry optimised with the same method and basis set. The zero-point energy,
the enthalpy H and the free energy G (at the temperature you set, ideal gas at 1 atm) are in the energy table of the
DUSK panel.

See also [DUSK](help:dusk).
