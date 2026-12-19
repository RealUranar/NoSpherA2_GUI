# Reading a fingerprint plot

Made by *Hirshfeld surface and fingerprint plot* (Spackman and Jayatilaka's Hirshfeld surfaces). Each point of the
[Hirshfeld surface](term:hirshfeld-surface) is plotted by its distance to the nearest nucleus inside (d_i, across)
and outside (d_e, up), in Å; the colour says how many surface points fall there (blue few, red many).

## How to read it

- **Two sharp spikes** pointing to the lower left: hydrogen bonds; the lower one (short d_i) is the donor side, the
  upper (short d_e) the acceptor side. The shorter the tip, the shorter the contact.
- **Wings** at the sides: C–H···π contacts.
- **A broad region around d_i ≈ d_e**: H···H and other van der Waals contacts.
- **Points near the diagonal at 1.8-2.0 Å**: π-π stacking.

Compare plots of related structures side by side: a contact that appears or vanishes shows at once.

**Distributions** shows the histogram of each value on the surface (d_norm, the ESP when computed, …).
**Save image…** under the plot writes it as a PNG.

In 3D the surface is coloured by [d_norm](term:d-norm): red spots are contacts shorter than the van der Waals radii,
white about equal, blue longer.
