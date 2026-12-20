# The XCW monitor

An X-ray constrained wavefunction fit runs a scan over the weight λ (lambda): each step is a Hartree-Fock wavefunction
pulled a little harder towards the measured structure factors. The monitor opens under **Results** as soon as the fit
starts and fills in while it runs: a point for every step that has converged, the running step marked. It is built
again from `SCF.log` and the run log when you open an earlier fit (double-click its `NoSpherA2.log` or `SCF.log` in
the Project tree).

## Fit against lambda

The large plot shows the goodness of fit (GooF) of every converged step; tick **Criterion too** for the quantity the
fit minimises. The λ axis covers the whole planned scan from the start, so you see how far it got. The sentence above
says where it stands.

The dashed **target** line (GooF 1.0 unless you change it; it is remembered) is the window's reference: NoSpherA2
itself has no target, it runs the steps the settings ask for. When the last three points fall steadily, the sentence
says where a straight line through them would reach the target. The curve flattens as λ grows, so the real crossing
lies later, if at all.

## Stopping the scan

- Tick **Stop when the target is reached** (off unless you tick it; remembered) and the scan ends after the first step
  whose GooF is at or below the target.
- **Stop after this step** ends the scan once the running step has converged; press it again to let the scan go on.

NoSpherA2 cannot be asked to stop, so the window ends it from outside: it waits until the step has written its files
and the next step has begun, then ends that next step. The job is then listed as finished, with a note such as
"Stopped at λ = 0.02: GooF 4.11 reached the target 4.2. The step that was running (λ = 0.03) was ended and has no
files." Every completed step keeps its files and can be selected as usual; the step that was cut short has none.
**Cancel** in the task still ends the run as cancelled.

**Larger** gives the monitor nearly the whole height of the window, **Smaller** half of it again. The window gives
the monitor half its height when a fit starts and the earlier height back when you close it or open another task.

## How to choose lambda

A larger λ always fits the data better, but past some point it fits the noise and the errors of the model (wrong
displacement parameters, extinction, absorption) instead of the density. Look for the step after which the GooF falls
only slowly while the energy cost keeps rising: that is where further agreement gets expensive. A GooF near 1 is
reached only when the model, the data and their standard uncertainties are all good; do not push λ until it is.

## The tabs below

- **Cost against gain**: E(λ) − E(0), the energy the wavefunction gives up for the better fit, in mEh, against λ and
  against the GooF (an L-curve). Where the second plot turns steep, a small gain in fit costs much energy.
- **R factors**: R1 over the reflections in the fit (I/σ(I) ≥ 2 by default), R1 over all of them and wR2, in percent.
- **A² (gaussian_halt)**, only with the keyword `gaussian_halt` in the settings: the Anderson-Darling A² of the
  normalised residuals against a normal distribution. Lower means the misfit looks more like plain noise. The dashed
  line marks NoSpherA2's recommended halting λ*: the step with the lowest A² so far (it is updated every five steps). When A²
  still falls at the end, NoSpherA2 extends the scan by up to six steps and says so in the list beside the plot; a
  λ* at the end of the scan is a boundary value, not a minimum. Steps whose residuals still show a trend with
  resolution are flagged in the hover text.
- **SCF of the step**: the change of the target quantity (energy plus λ times the Criterion) per iteration on a
  logarithmic axis, and the Criterion, for the running step (or the selected one once the scan is done).
- **CASCI**, only for a CASCI fit: the weights of the determinants and the occupations of the active orbitals.
- **Reflections**: needs **Write F_obs and F_calc of every step** ticked in the task (it is by default). Observed
  against calculated amplitude, the residual (F_obs − F_calc)/σ against resolution (sin θ/λ), and the 15 worst
  reflections. Point at a dot to see its h k l.

An excited-state fit has no scan: the monitor shows its one result instead.

## Choosing a step

Click a point in any of the λ plots to select that step: every plot marks it and the strip under the large plot
lists all its numbers. Then:

- **Show density** computes the step's electron density on a grid and draws it in the 3D view.
- **Change against λ = 0** computes the step's density minus the plain Hartree-Fock density and draws it as a +/−
  isosurface: where the fit moved electrons to (one colour) and from (the other). Both run as short jobs in the fit's
  folder.
- **Form factors** opens the step's table (`NA2_<lambda>.tscb`) for Olex2.
- **What next?** opens another task with this step's wavefunction.

A step reached with a halved λ step after one that did not converge has no files: NoSpherA2 keeps files only of the
steps in the settings, and the strip says so.

## Files in the Project tree

The four files of each step (table, wavefunction, Gaussian checkpoint, reflection list) sit under one folded node per
step, "λ = 0.01" with the step's GooF beside it. Unfold a node to show or open one of them.

## Export

**Export…** saves the lambda table as a CSV file (every column; criterion, GooF², energy and target to all digits
where the log has them), the GooF graph as a PNG picture, or the graphs of the open tab as one, for a notebook or a
paper draft.

The plots zoom with the mouse wheel, pan by dragging, and show everything again on a double-click.
