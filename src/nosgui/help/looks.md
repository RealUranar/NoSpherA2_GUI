# Looks, materials and colours

How the 3D view draws is one setting, the **look**; everything below it can also be set on its own. Every change
here can be undone (Ctrl + Z) and is saved with the scene.

## Looks

**Look** in the toolbar of the 3D view puts on one of these with one click:

| Look | What it is for |
|---|---|
| Default | Soft shading on the light or dark background. |
| Soft | Matt surfaces with ambient occlusion: a soft shadow where atoms and surfaces meet, which shows depth. |
| Publication | White background, matt, black outlines. Prints well. |
| Illustrative | Flat colours with outlines on white, like a drawing. |
| Glossy | Shiny surfaces under three lights. |
| Dark presentation | Dark background, larger text, ambient occlusion: for slides. |
| Draft | Fastest: edges are not smoothed, see-through surfaces get fewer layers. For a large packing. |

Each of these looks is complete: choosing another one leaves nothing of the one before. They do not change what is
shown (isovalues, colours, the molecule's style, labels).

### Your own looks

When you have changed a look's settings (a material, the outlines, the background, the molecule's style), **Look ›
Save current look…** keeps the result under a name of your choice. Saved looks are listed below the built-in ones:
in the **Look** button, in the right-click menu of the empty view and in the export window. **Look › Delete a saved
look** removes one. A saved look cannot have the name of a built-in one.

A saved look also holds the molecule's settings and the colours, opacity and style of the layer chosen when it was
saved, and puts them on every surface. It leaves out the colour scale, the units of the colour bars and the labels:
they belong to the data. A built-in look put on afterwards does not take these extra settings back; Undo (Ctrl + Z)
does.

**Ambient occlusion** can also be switched on its own under **3D view › Scene extras**. There are no cast shadows: they
would hide what lies inside a see-through surface.

On a computer that draws in software (Mesa, as on a remote desktop of the cluster) ambient occlusion and the
metallic material are left out and see-through surfaces get fewer layers; the program says so once.

## Surfaces

Each layer of a result has a **material** (matt, soft, glossy, metallic, flat; otherwise the look's) and can have an
**outline** of its own.

- A see-through closed lobe is drawn with its front only, so its far side does not darken it.
- With **Clip surfaces** (K) the cut shows the inside of a lobe in a lighter shade.
- Outlines are left out on very large surfaces (above 300 000 triangles), where they would slow the view.

## Colour scales

| Group | Scales | Use |
|---|---|---|
| Two-sided | RdBu, bwr, coolwarm, PuOr, BrBG, vik | Values around zero: ESP, deformation density, d_norm. |
| One-sided | viridis, cividis, magma, YlGnBu, YlOrRd | Values from zero up: a density on a slice, values per atom. |
| Customary | NCI, NCI (colour-blind safe), Red-green-blue | NCI: blue attractive, green van der Waals, red steric. Red-green-blue: shape index and curvedness. |

cividis, viridis and the colour-blind safe NCI scale can be told apart with red-green colour blindness; RdBu and
PuOr too.

**d_norm** on a Hirshfeld surface is white at exactly 0 (contacts at the van der Waals distance), red below and
blue above, each side stretched over its own range.

### What each kind of data starts with

| Data | Isovalue (atomic units) | Drawn as |
|---|---|---|
| Electron density | 0.05; 0.002 when coloured by the ESP | one surface |
| Deformation density | ±0.0074 (±0.05 e/Å³) | both signs |
| Fourier map written by Olex2 (a residual map) | ±3 σ of the map, in e/Å³ | both signs |
| Laplacian | ±0.1 | both signs |
| ELI-D, ELF | 1.5, 0.8; at most half the largest value, so ELF (at most 1) starts near 0.5 | one surface |
| NCI (reduced density gradient) | 0.5 | coloured by sign(λ₂)ρ over ±0.05 |
| Orbitals | ±0.05 | both signs |
| Fukui functions | ±0.005 | both signs |
| Spin density (`_s_rho`) | ±0.002 | both signs |
| Kinetic energy density G (`_ked`) | 0.1 | one surface |
| Potential energy density V (`_ped`) | −0.3 | the negative surface (V is negative everywhere) |
| Total energy density H (`_ted`) | ±0.1 | both signs; negative H marks covalent bonding |
| Localised orbital locator (`_lol`) | 0.55 | one surface; above 0.5 electrons are localised |

The kind is read from the ending NoSpherA2 gives the file (`_rho`, `_esp`, …), else from the words in its name. An Olex2
map is known by the title inside the file; its numbers are e/Å³ and stay so. These are starting points; the isovalue slider changes them, and its
tooltip names the value this map started with. No surface starts above half the largest value of its map (nine
tenths for an Olex2 map, the spin density, G, V, H and LOL), so that there is always something to see. For the energy
densities G, V and H in particular they are only somewhere to begin: their ranges differ widely from one molecule
to the next (in the epoxide example G reaches 260, V −309 and H −49 Eh/bohr³, all at the nuclei).

## Colour bars

- The numbers have as many decimals as the range needs, and the two ends show the range itself.
- The bars can show **e/Å³** instead of e/bohr³ for densities (× 6.7483), and **kJ/mol e⁻¹** (× 2625.5) or
  **V** (× 27.211) instead of Eh/e for potentials. For densities the unit button beside the isovalue (Display tab)
  switches both, the bar and the isovalue box, and with them the row in the list and the tooltip on the surface; for a
  slice the button stands beside **Range**. What is saved stays in atomic units. The two numbers under **Range**, the
  interval of a slice's contour lines and the value shown under the mouse are in the unit of the bar too.
- **3D view › Scene extras › Save colour bar…** writes the bar alone as SVG or PDF: a true vector drawing with the numbers
  and the unit as text, to place beside a figure. See [making figures](help:figures).

## Molecule

Under **Display › Molecule and crystal**:

- **Label style**: size, colour, bold, and a **backing plate** behind each label, which keeps it readable in front of
  a surface.
- **Bonds in one colour**: grey bonds instead of each half in its atom's colour.

## Displacement ellipsoids

In the **Crystal** box ([crystal tools](help:crystal)):

- **Ellipsoids**: 30, 50, 70 or 90 % probability, or any level from 1 to 99 % in the box beside the list.
- Style: **Plain**, **With principal ellipses**, or **Octant cut out, with ellipses**: one eighth of each ellipsoid
  is cut away and the cut faces are lighter, as ORTEP draws them. The cut faces the viewer: it turns
  to you when the view comes to rest after you rotate it, and a saved picture has it as the view shows it.
  Hydrogens drawn as small spheres are not cut.
