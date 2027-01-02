"""Looks of the 3D scene: one-click looks, materials, colour scales, the customary way to draw each kind of data, the
renderer state behind them (lights, ambient occlusion, anti-aliasing, depth peeling) and the colour bars' numbers.

Plain data and functions; SceneView's side of it is scene_looks.Looks. Nothing here imports pyvista or matplotlib at
import time: the task definitions check their layers through scene_style without them.
"""
import math
import re
from copy import deepcopy

# ---- materials -----------------------------------------------------------------------------------------------
# What add_mesh gets for a surface; every one has every key, so one replaces another completely.
_M = dict(smooth_shading=True, lighting=True, ambient=0.3, diffuse=0.75, specular=0.25, specular_power=30,
          pbr=False, metallic=0.0, roughness=0.5)
MATERIALS = {
    "matt": _M | dict(ambient=0.35, diffuse=0.7, specular=0.0, specular_power=1),
    "soft": dict(_M),
    "glossy": _M | dict(ambient=0.2, diffuse=0.8, specular=0.9, specular_power=80),
    "metallic": _M | dict(pbr=True, metallic=0.35, roughness=0.3),  # physically based: not on software OpenGL
    "flat": _M | dict(lighting=False),  # the colour as it is, no shading: for line-art figures with outlines
}
MATERIAL_NAMES = {"matt": "Matt", "soft": "Soft", "glossy": "Glossy", "metallic": "Metallic", "flat": "Flat"}

# ---- looks ---------------------------------------------------------------------------------------------------
# A look (scene_style.look): theme entries, molecule settings and layer fields. A built-in look says all of what
# BASE holds, so one look never shows through another.
_RENDER = dict(ao=False, aa=True, peels=8, outline=False, outline_colour="#101010", outline_width=2.0, background=None)
BASE = dict(material=MATERIALS["soft"], lights=None, render=_RENDER, font_scale=1.0)
_WHITE, _DARK = ["#ffffff", "#ffffff", "#101010"], ["#000000", "#161b26", "#f2f2f2"]  # bottom, top, text
LOOKS = {
    "Default": {"theme": {}},
    "Soft": {"theme": dict(material=MATERIALS["matt"], render=_RENDER | dict(ao=True))},
    "Publication": {"theme": dict(material=MATERIALS["matt"], render=_RENDER | dict(outline=True, background=_WHITE))},
    "Illustrative": {"theme": dict(material=MATERIALS["flat"],
                                   render=_RENDER | dict(outline=True, outline_width=3.0, background=_WHITE))},
    "Glossy": {"theme": dict(material=MATERIALS["glossy"], lights="three")},
    "Dark presentation": {"theme": dict(material=MATERIALS["soft"], render=_RENDER | dict(ao=True, background=_DARK),
                                        font_scale=1.25)},
    "Draft": {"theme": dict(render=_RENDER | dict(aa=False, peels=4))},
}
LOOK_NOTES = {
    "Default": "Soft shading on the light or dark background.",
    "Soft": "Matt, with ambient occlusion: contact shadows where atoms and surfaces meet.",
    "Publication": "White background, matt, black outlines.",
    "Illustrative": "Flat colours with outlines on white, like a drawing.",
    "Glossy": "Shiny surfaces under three lights.",
    "Dark presentation": "Dark background, larger text, ambient occlusion: for slides.",
    "Draft": "Fastest: no smoothing of edges, fewer see-through layers.",
}


def names():
    """The built-in looks in the order a chooser shows them."""
    return list(LOOKS)


def resolve(look):
    """(name, look dict) of a built-in look's name or of a look dict (a saved one: scene_style.load_presets): its
    theme laid over BASE, so it is complete."""
    if isinstance(look, str):
        if look not in LOOKS:
            raise ValueError(f"there is no look '{look}' (there are {', '.join(LOOKS)})")
        name, d = look, LOOKS[look]
    elif isinstance(look, dict):
        name, d = str(look.get("name", "Custom")), look
    else:
        raise ValueError(f"a look is one of {', '.join(LOOKS)} or a look read from a file, not {look!r}")
    if not isinstance(d.get("theme", {}), dict):
        raise ValueError('a look is {"theme": {...}, "mol": {...}, "layer": {...}}')
    out = {k: deepcopy(v) for k, v in d.items() if k in ("mol", "layer")}
    theme = deepcopy(BASE)
    for k, v in deepcopy(d.get("theme", {})).items():  # a part of render or material: the rest as in BASE
        theme[k] = {**theme[k], **v} if isinstance(theme.get(k), dict) and isinstance(v, dict) else v
    out["theme"] = theme | {"look": name}
    return name, out


def named(theme):
    """The name a theme that was edited by hand goes by: the built-in look it equals in all a look says, else
    "Custom"."""
    return next((n for n in LOOKS if all(theme[k] == v for k, v in resolve(n)[1]["theme"].items() if k != "look")),
                "Custom")


def thumbnail(view, name, size=(160, 120)):
    """The view's scene as it would be in look `name`, as an (h, w, 3) uint8 picture; the view stays as it is."""
    return view.look_thumbnail(name, size)


# ---- renderer state ------------------------------------------------------------------------------------------
SOFTWARE = ("llvmpipe", "softpipe", "swrast")  # Mesa's software renderers, as the cluster's remote desktops have
_software = None  # found once for the process


def is_software(capabilities):
    """True / False from vtkRenderWindow.ReportCapabilities(); None when that text names no OpenGL (no context yet)."""
    s = (capabilities or "").lower()
    return any(x in s for x in SOFTWARE) if "opengl" in s else None


def software_gl(ren_win=None, probe=False):
    """Whether OpenGL is drawn in software here. ren_win: a window that has drawn; probe: when that does not say,
    open a small off-screen window to find out (about a second, once). False while unknown."""
    global _software
    if _software is None and ren_win is not None:
        try:
            _software = is_software(ren_win.ReportCapabilities())
        except Exception:  # shortcut: a window that cannot say counts as unknown
            pass
    if _software is None and probe:
        import pyvista as pv
        try:
            p = pv.Plotter(off_screen=True, window_size=(16, 16))
            p.render()
            _software = bool(is_software(p.ren_win.ReportCapabilities()))
            p.close()
        except Exception:
            _software = False
    return bool(_software)


def needs_gpu(theme):
    """The theme asks for what software OpenGL is spared: ambient occlusion or a physically based material."""
    return bool(theme["render"]["ao"] or theme["material"].get("pbr"))


def ao_radius(bounds, ribbons=False):
    """Ambient-occlusion radius (bohr) for a scene with these bounds: about an atom for a molecule, wider for a
    packing, where the shadows should separate molecules; ribbons: a macromolecule's cartoon, where they show what lies
    deep inside."""
    b = [float(x) for x in bounds]
    diag = math.dist(b[0::2], b[1::2]) if b[0] <= b[1] else 0.0  # VTK's bounds of nothing: (1, -1, ...)
    return min(max(0.06 * diag, 0.95), 30.0 if ribbons else 3.8)  # 0.5 to 2 Å (16 Å)


def apply_render(p, theme, export=False, software=False, ribbons=False):
    """The renderer state of a look on plotter p: the one place for it, used by the live view and by every
    off-screen copy. Lights, depth peeling (8 layers, twice that for an export), ambient occlusion with a radius from
    the scene's size, anti-aliasing. Software OpenGL gets no ambient occlusion and four peels. Never shadows: they
    hide translucent surfaces."""
    r = theme["render"]
    p.enable_depth_peeling(number_of_peels=min(r["peels"], 4) if software else r["peels"] * (2 if export else 1))
    lights = theme.get("lights") or "kit"
    if lights == "three":
        p.enable_3_lights()
    elif lights == "none":
        p.remove_all_lights()
    else:
        p.enable_lightkit()
    p.renderer.SetAutomaticLightCreation(lights != "none")
    try:
        if r["ao"] and not software:
            radius = ao_radius(p.renderer.ComputeVisiblePropBounds(), ribbons)
            p.enable_ssao(radius=radius, bias=0.01 * radius, kernel_size=128 if export else 64)
        else:
            p.disable_ssao()
        if r["aa"]:
            p.enable_anti_aliasing("ssaa" if export else "fxaa")
        else:
            p.disable_anti_aliasing()
    except Exception:  # shortcut: some drivers refuse a pass; the picture is only less smooth
        pass


def material(theme, name=None, software=False):
    """The add_mesh keywords of material `name` (None: the theme's); software OpenGL gets glossy for metallic."""
    m = MATERIALS.get(name, theme["material"])  # a name of a newer program: the theme's
    return MATERIALS["glossy"] if software and m.get("pbr") else m


# ---- colour scales -------------------------------------------------------------------------------------------
CUSTOM = {  # colour scales that are not matplotlib's: the colours they run through
    "NCI": ["#1f3fff", "#22c55e", "#ff2a1a"],  # attractive, van der Waals, steric (NCIPLOT)
    "NCI (colour-blind safe)": ["#0072b2", "#f0e442", "#d55e00"],  # the same reading in Okabe-Ito colours
    "vik": ["#001261", "#033e7d", "#1e6f9d", "#71a8c4", "#c9dde7", "#eacebd", "#d39774", "#be6533", "#8b2706", "#590008"],
    "Red-green-blue": ["#ff0000", "#00ff00", "#0000ff"],  # shape index and curvedness as CrystalExplorer draws them
}
CMAPS = {  # what a colour-scale chooser offers, by use
    "Two-sided": ["RdBu", "bwr", "coolwarm", "PuOr", "BrBG", "vik"],
    "One-sided": ["viridis", "cividis", "magma", "YlGnBu", "YlOrRd"],
    "Customary": ["NCI", "NCI (colour-blind safe)", "Red-green-blue"],
}


def cmap(name, reverse=False):
    """The matplotlib colour map of a name in CMAPS (or any matplotlib name, or a list of colours)."""
    import matplotlib
    from nosgui.scene_style import colormap
    c = colormap(name, reverse)
    return matplotlib.colormaps[c] if isinstance(c, str) else c


def strip(name, n=64, reverse=False):
    """n colours along a colour scale as an (n, 3) uint8 array: what a chooser paints."""
    import numpy as np
    return (cmap(name, reverse)(np.linspace(0, 1, n))[:, :3] * 255).round().astype(np.uint8)


def pinned(name, lo, hi, centre=0.0, reverse=False, n=256):
    """A colour map for the range lo..hi whose middle colour sits at `centre`, each side stretched on its own:
    d_norm from -0.3 to 1.4 is white at 0."""
    import numpy as np
    from matplotlib.colors import ListedColormap
    v = np.linspace(lo, hi, n)
    t = np.where(v >= centre, 0.5 + 0.5 * (v - centre) / max(hi - centre, 1e-30), 0.5 - 0.5 * (centre - v) / max(centre - lo, 1e-30))
    return ListedColormap(cmap(name, reverse)(np.clip(t, 0, 1)))


# ---- the customary way to draw each kind of data -------------------------------------------------------------
# kind: pattern (of the file name, for the kinds viewer.PRESETS does not know), iso, title, and "layer": the layer
# fields a new object of that kind starts with. The entries without a pattern say what viewer.py does for the kinds
# it knows, for a "reset to customary" control. Isovalues in atomic units.
DATA_PRESETS = {
    "spin": dict(pattern=r"_s_rho|spin[_-]?dens", iso=0.002, title="ρs (e/bohr³)", layer=dict(pm=True)),  # alpha excess blue
    # energy densities and LOL by NoSpherA2's file-name endings ("ted" in "salted" is not theirs)
    "ked": dict(pattern=r"_ked$", iso=0.1, title="G (Eh/bohr³)", layer={}),  # >= 0; 0.1: the cores and the polar bonds
    "ped": dict(pattern=r"_ped$", iso=0.3, title="V (Eh/bohr³)", layer=dict(pm=True)),  # <= 0; -0.3 wraps the bonds
    "ted": dict(pattern=r"_ted$", iso=0.1, title="H (Eh/bohr³)", layer=dict(pm=True)),  # H = -0.1: the covalent regions
    "lol": dict(pattern=r"_lol$", iso=0.55, title="LOL", layer={}),  # just above 0.5: where electrons are localised
    "pio": dict(pattern=r"_pio_\d+_(?:(?:alpha|beta)_)?[ab]$", iso=0.05, title="ψ (bohr^-3/2)", layer=dict(pm=True)),
    "nocv": dict(pattern=r"_nocv_(?:(?:alpha|beta)_)?\d+$", iso=0.003, title="Δρ (e/bohr³)", layer=dict(pm=True)),  # the contour of ETS-NOCV papers
    "igmh": dict(pattern=r"_igmh_inter$", iso=0.005, title="δg (a.u.)", layer=dict(cmap="NCI", clim=[-0.05, 0.05])),  # weak contacts; bonds 0.05
    # Olex2's Fourier maps (told by the cube's title line): e/Å³. The isovalue only stands for 3 sigma (viewer.add_cube)
    "fourier": dict(iso=0.1, title="Δρ (e/Å³)", layer={}),
    "rho": dict(iso=0.05, layer={}),
    "esp on rho": dict(iso=0.002, layer=dict(cmap="RdBu", symmetric=True)),
    "def": dict(iso=0.0074, layer=dict(pm=True)),
    "lap": dict(iso=0.1, layer=dict(pm=True)),
    "eli": dict(iso=1.5, layer={}),
    "elf": dict(iso=0.8, layer={}),
    "nci": dict(iso=0.5, layer=dict(cmap="NCI", clim=[-0.05, 0.05])),
    "mo": dict(iso=0.05, layer=dict(pm=True)),
    "fukui": dict(iso=0.005, layer=dict(pm=True)),
    # surface meshes, matched on the title of their values
    "d_norm": dict(surface=r"d[_ ]?norm", layer=dict(cmap="RdBu", centre=0.0, symmetric=False)),  # white at 0
    "shape_index": dict(surface=r"shape[_ ]?index", layer=dict(cmap="Red-green-blue", clim=[-1.0, 1.0])),
    "curvedness": dict(surface=r"curvedness", layer=dict(cmap="Red-green-blue", clim=[-4.0, 0.4])),
}


def patterns():
    """(kind, (file-name pattern, isovalue, bar title)) of the kinds named here: viewer.preset() tries them before
    its own."""
    return [(k, (d["pattern"], d["iso"], d["title"])) for k, d in DATA_PRESETS.items() if "pattern" in d]


def data_preset(kind):
    """The layer fields data of `kind` is customarily drawn with ({} for a kind not known here)."""
    return deepcopy(DATA_PRESETS.get(kind, {}).get("layer", {}))


def surface_preset(title):
    """The layer fields for a surface whose values have this title (d_norm, shape index, curvedness), else {}."""
    for d in DATA_PRESETS.values():
        if "surface" in d and re.search(d["surface"], title or "", re.I):
            return deepcopy(d["layer"])
    return {}


# ---- colour bars ---------------------------------------------------------------------------------------------
BOHR = 0.529177210903  # Å
UNITS = {  # atomic unit in a bar's title: {choice in theme["bar"]: (factor, unit shown)}
    "e/bohr³": ("density", {"A": (BOHR**-3, "e/Å³")}),  # x 6.7483
    "e/bohr⁵": ("density", {"A": (BOHR**-5, "e/Å⁵")}),
    "Eh/e": ("potential", {"kJ": (2625.4996, "kJ/mol e⁻¹"), "V": (27.211386, "V")}),
}


def bar_unit(title, bar):
    """(factor, title) of a colour bar in the unit theme["bar"] chooses: the bar's numbers are the data's times
    factor."""
    for au, (what, alts) in UNITS.items():
        if au in title and bar.get(what) in alts:
            f, unit = alts[bar[what]]
            return f, title.replace(au, unit)
    return 1.0, title


def bar_format(lo, hi, labels=5):
    """A printf format for the tick labels of a bar from lo to hi: as many decimals as tell two neighbours apart,
    so the ends are printed as they are (-0.050 and 0.050, not -0.05 and 0.05 beside 0.025)."""
    big, step = max(abs(lo), abs(hi)), abs(hi - lo) / max(labels - 1, 1)
    if not (math.isfinite(big) and step > 0):
        return "%g"
    if big >= 1e5 or big < 1e-3:
        return "%.2e"
    return f"%.{min(max(math.ceil(-math.log10(step)) + 1, 0), 6)}f"


def save_legend(path, colours, clim, title="", log=False, horizontal=False, labels=5, fmt=None):
    """A colour bar alone as a drawing (.svg, .pdf; .png works too): every colour a filled shape, the text kept as
    text. colours: (n, 3 or 4) floats from the low end to the high end."""
    import numpy as np
    import matplotlib
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import ListedColormap, LogNorm, Normalize
    from matplotlib.figure import Figure  # no pyplot: nothing of a window system is touched
    from matplotlib.ticker import FormatStrFormatter
    with matplotlib.rc_context({"svg.fonttype": "none", "pdf.fonttype": 42}):
        fig = Figure(figsize=(4.2, 1.0) if horizontal else (1.5, 4.2))
        ax = fig.add_axes([0.08, 0.5, 0.84, 0.22] if horizontal else [0.12, 0.05, 0.2, 0.82])
        norm = LogNorm(*clim) if log else Normalize(*clim)
        cb = fig.colorbar(ScalarMappable(norm, ListedColormap(np.asarray(colours, float)[:, :3])), cax=ax,
                          orientation="horizontal" if horizontal else "vertical")
        cb.solids.set_rasterized(False)  # true vector: matplotlib would embed a picture above 50 colours
        cb.solids.set_edgecolor("face")
        if not log:
            cb.set_ticks(np.linspace(clim[0], clim[1], labels))
            cb.formatter = FormatStrFormatter(fmt or bar_format(clim[0], clim[1], labels))
            cb.update_ticks()
        ax.set_title(title, fontsize=10, fontweight="bold", loc="center" if horizontal else "left")
        fig.savefig(str(path), transparent=True)
    return path
