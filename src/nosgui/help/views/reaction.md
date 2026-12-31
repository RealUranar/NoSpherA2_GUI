# Reading a reaction path

Opened by **Show** on `<name>.path.json`, which DUSK writes for a reaction path, a search for transition states or an
exploration ([DUSK panel](help:dusk)). Minima are called M1, M2 … (M1 is the start, M2 the end when you gave one),
[transition states](term:transition-state) TS1, TS2 …. The first structure appears in the 3D view when the view opens.

## The profile

- Blue levels are minima, orange ones transition states, both relative to M1. The barrier is the highest orange level.
- Click a level (or press the arrow keys): its structure appears in the 3D view.
- **Route**: the ways found from start to end, the one with the lowest barrier first. A step drawn without an orange
  level has no barrier that the search could see. After a search without an end the box says **Step** and holds one
  transition state each.
- **ΔE** is the electronic energy. **ΔG** is the free energy, with the vibrations and at the temperature given; it is
  there when the frequencies were computed, as they are unless the input says `path_frequencies = false`. Compare a rate
  or an experiment with ΔG. *ΔG not computed*: the frequencies of a transition state on this route failed.

## The table

- **Barrier** and **Reaction**: the transition state, and the minimum behind it, relative to the minimum before it.
- **What happens**: the bonds formed and broken. *No bond changes* is a rotation or another change of shape.
- **Imaginary mode**: the frequency of the motion over the barrier. Empty means that no frequencies were computed: DUSK
  then checked the curvature along the reaction only. Compute frequencies at that structure before you trust it. A true transition state has exactly one imaginary frequency; any other number is written out.
- **Show all**: also what the search leaves out, such as the mirror image of a transition state.
- **M?** stands for a side the search did not get to know, because it ended early.

Select a row to see the structure with arrows for its imaginary mode.

- **Animate mode…** moves the atoms along the imaginary mode: over the barrier and back.
- **Animate path…** plays the best route from start to end and back; bonds form and break on the way. Both open the
  Animation window, which saves GIF, WebP or MP4 ([making figures](help:figures)).
- **Vibrations** opens [all frequencies](help:view-frequencies) of the structure.

## What it does not say

The routes are the best ones the search met, not proven to be the best there are. The path is not a trajectory, and
bonds that break into two radicals need an unrestricted calculation: a barrier of a closed-shell one is too high there.

See also [DUSK](help:dusk).
