# Reading a fractal plot

Made by *Cube file tools › Fractal dimension* from a residual-density map (the difference Fourier map of a
refinement, as a cube in e Å⁻³), after Meindl and Henn.

The plot shows the [fractal dimension](term:fractal-dimension) df of the map at each residual density ρ0.

- **Pure noise** gives one symmetric parabola with its top close to 3 at ρ0 = 0: the model explains the data.
- **Shoulders, a tilt or a low top** point to errors in the model (missing bonding density, wrong displacement
  parameters, unmodelled disorder) or in the data.

The line under the plot gives the map's range, **e_gross** (all residual electrons, half the sum of |ρ0|) and
**e_net** (near 0 when positive and negative residuals balance). Compare plots of the same structure refined two
ways: the flatter, more symmetric one with the smaller e_gross is the better model.
