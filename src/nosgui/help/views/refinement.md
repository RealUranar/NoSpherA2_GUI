# Is a refinement sound?

The table under **What to look at** sets the refined model (**Now**) beside the one the refinement started from
(**Before**). Select a line: it says what the number means, and the atoms that stand out are marked in the 3D view.

| Line | Usually | When not |
|---|---|---|
| Reflections / parameter | 10 or more | the model can follow the noise: fewer parameters for the hydrogen atoms |
| Goodness of fit | close to 1 | the model misses something, or the data's uncertainties are too small |
| Largest shift / s.u. | below 0.01 | stopped before it settled |
| Residual peak, residual hole | up to 5 rms | a wrong element, disorder or absorption near that atom |
| Impossible ellipsoids | 0 | the data cannot carry those displacements: isotropic, or RIGU |
| Bonds not rigid | 0 | wrong element, disorder or absorption; at a metal it can be real |
| X–H against neutron data | within 0.03 Å of the neutron value | about 0.1 Å too short is what spherical atoms give; longer in a strong hydrogen bond is real |
| H vibrating less than parent | 0 | the data did not see that atom |

A line is left out when the CIF does not hold its numbers or nothing of the kind was refined (riding hydrogen atoms have
no refined distances). There is no overall verdict on purpose: a wrong structure can pass every line, and a sound one can
miss one for a good reason. The same lines stand at the end of `<name>_har.log`.

The other tab, **Rounds**, holds R1, wR2 and the largest shift of every round.

## Several settings beside each other

[Compare HAR settings](task:har_compare) ends with a table: one line for each setting.

| Column | Meaning |
|---|---|
| R1, wR2 | fit to the reflections; all lines use the same weights, so their wR2 can be compared |
| Peak, Hole | highest and lowest residual density |
| X–H off, ± | mean of the refined X–H distances minus their neutron values, and its 95 % interval from the spread of the distances |
| Rounds | how many it took until the atoms stayed |

Differences of a few hundredths of a percent in wR2 say little on one structure. Settings that agree in the geometry are
the reassuring result; one that stands out deserves a look at its own table (**Show** beside its `…_har.log`).
