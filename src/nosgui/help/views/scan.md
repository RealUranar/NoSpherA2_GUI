# Reading an energy scan

Opened by **Show** on `<name>.scan.json`, which DUSK writes for an [energy scan](help:scan): one distance, angle or
dihedral was set to each value in turn, and everything else optimised (relaxed) or kept (unrelaxed).

- The plot shows the energy above the lowest point; the tops of barriers and the minima are marked. Click a point to see
  its structure in the 3D view.
- The line above it gives the height of the highest point and, when there are several barriers, each of them, counted from the
  lowest point. An end of the scan is never called a barrier. It also warns of a jump and of a turn that does not close.
- **Animate scan…** plays the points one after another, there and back.
- A sudden drop means that the rest of the molecule snapped into another shape between two points. Scan back from the
  other end, or look for the [transition state](term:transition-state) itself: the top of a scan is an estimate of it,
  no more.
- The line above the plot says how many points did not converge.

See also [energy scan](help:scan) and [DUSK](help:dusk).
