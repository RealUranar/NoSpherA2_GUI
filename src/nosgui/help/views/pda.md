# Reading electron arrangements

Made by *Where the electrons sit (probability density analysis)*, read from `<name>.pda.json`. |Ψ|² gives the probability of
finding **all** electrons at given places at once. Its maxima are the most likely arrangements; every snapshot of the
electrons belongs to one of them.

## How to read it

- **Weight**: the share of the snapshots that belong to this arrangement, with its statistical uncertainty (**±**).
- **Below the highest**: how much lower |Ψ|² is at this maximum (natural logarithm). The highest peak is not always the most frequent
  arrangement: a lower but wider one can hold more snapshots.
- **Electrons**: `C1-H2 1:1` has one electron between the atoms nearer to C1 and one nearer to H2, a covalent pair;
  `2:0` has both nearer to C1, an ionic arrangement. An atom alone (`O1 4`) has that many electrons that are not between two
  atoms: its lone pairs. Core electrons are left out.

In 3D: **red** is a spin-up (α) electron, **blue** a spin-down (β) one, **violet** one of each on the same spot. A **line** joins two
electrons on different spots whose spins are opposite in every maximum of the arrangement: a shared pair.

- **Bonds** tab: the same count for each bond over all arrangements. *even*: as many electrons at either atom.
- **Plot** tab: every arrangement by weight and height; click a dot to see it.

**A radical**: the unpaired electron is not named. NoSpherA2 counts it with one of the bonds of its atom, so bonds that are
equivalent, as in CH3, can look different. Look at where the electrons sit in 3D instead.

## What to do with it

- **Compare bonds, not decimals**: the ionic share grows with the difference in electronegativity.
- **One determinant?** The note above the table says so. Then the ionic arrangements weigh too much: 50 % for a bond between equal atoms.
- Untick **Show the electrons in 3D**, or close the table, to get the molecule back.
- Right-click › **Export CSV…** for a spreadsheet.

The method: S. Heuer, L. Reuter, A. Lüchow, *Molecules* 2021, 26, 911.
