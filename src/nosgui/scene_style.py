"""How the 3D scene looks: every colour, font, bar placement and material in one JSON-ready dict. A SceneView holds a
copy (view.theme) that view.set_theme() changes; a saved scene keeps what differs from THEME."""
from pathlib import Path

from matplotlib.colors import LinearSegmentedColormap

# VTK's own font has no Greek letters for the scalar-bar titles; a system font has
FONT = next((str(p) for p in map(Path, ("C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                                         "/System/Library/Fonts/Supplemental/Arial.ttf")) if p.exists()), None)

THEME = dict(
    lobe_pos="#2f6fe0", lobe_neg="#e5402f",  # isosurface lobes
    surface_plain="#c8c8c8",  # a surface without colours of its own
    nan="#b0b0b0",  # no value there
    opacity=0.75,  # the molecule shows through every surface
    cmap_diverging="RdBu",  # red negative, blue positive: the ESP convention
    cmap_sequential="YlGnBu",  # one-signed data on a slice
    cmap_atoms="YlOrRd",  # one-signed values per atom
    cmap_nci=["#1f3fff", "#22c55e", "#ff2a1a"],  # attractive, vdW, steric
    contour="#202020", contour_width=2,  # contour lines on a slice
    cp={"nuclear": "#b08cff", "bond": "#f2b705", "ring": "#ff5a3c", "cage": "#4aa8ff"},  # bright: on the legend's dark chip
    cp_chip="#20242c",  # the critical-point legend and card in both backgrounds: the colours on it stay readable
    halo="#ffc400", select="#1d8bff",
    annotation="#e8590c",  # measurements: readable on light and dark backgrounds
    arrow="#ff8c00", plane="#ffb000",  # vector arrows; the slice plane's handle
    hbond="#1c7ed6", contact="#e64980",
    ring="#262626",  # principal ellipses of the ellipsoids
    bond="#bebebe",  # bonds while the atoms are coloured by a value
    background={"light": ["#dde3ea", "white", "#202428"], "dark": ["#07080b", "#272c36", "#e8e8e8"]},  # bottom, top, text
    font=FONT, font_scale=1.0,
    bar=dict(place="right", max=8, labels=5, format="%-#6.2g"),  # place: right, left, bottom, hidden; max: bars shown
    material=dict(smooth_shading=True, ambient=0.3, diffuse=0.75, specular=0.25, specular_power=30),
    lights=None,  # None: the plotter's own light kit
)


def colormap(c):
    """What add_mesh takes as cmap: a matplotlib name as it is, a list of colours as a map through them."""
    return c if isinstance(c, str) else LinearSegmentedColormap.from_list("theme", list(c))
