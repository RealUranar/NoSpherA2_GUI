"""How the 3D scene looks: every colour, font, bar placement and material in one JSON-ready dict. A SceneView holds a
copy (view.theme) that view.set_theme() changes; a saved scene keeps what differs from THEME."""
import importlib.util
import json
from copy import deepcopy
from pathlib import Path

# VTK's own font has no Greek letters for the scalar-bar titles; a system font has. The first one found, and the first
# three have every sign the view writes: Segoe UI itself and Arial lack the nabla of ∇²ρ (Arial also ₂ and ⁻), so
# Segoe UI Symbol (the same letters) stands first and the DejaVu Sans that comes with matplotlib before those two.
_mpl = importlib.util.find_spec("matplotlib")
FONT = next((str(p) for p in map(Path, (
    "C:/Windows/Fonts/seguisym.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    *([Path(_mpl.origin).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf"] if _mpl and _mpl.origin else []),
    "C:/Windows/Fonts/segoeui.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf")) if p.exists()), None)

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
    electron={"alpha": "#e5402f", "beta": "#2f6fe0", "both": "#8a3ffc"},  # electrons of an arrangement: spin up, down, one of each
    arrow="#ff8c00", plane="#ffb000",  # vector arrows; the slice plane's handle
    hbond="#1c7ed6", contact="#e64980",
    ring="#262626",  # principal ellipses of the ellipsoids
    bond="#bebebe",  # bonds while the atoms are coloured by a value
    background={"light": ["#dde3ea", "white", "#202428"], "dark": ["#07080b", "#272c36", "#e8e8e8"]},  # bottom, top, text
    font=FONT, font_scale=1.0,
    # place: right, left, bottom, hidden; max: bars shown; format None: from the range (looks.bar_format);
    # density "A": e/Å³ instead of atomic units; potential "kJ" (kJ/mol e⁻¹) or "V"
    bar=dict(place="right", max=8, labels=5, format=None, density="au", potential="au"),
    material=dict(smooth_shading=True, lighting=True, ambient=0.3, diffuse=0.75, specular=0.25, specular_power=30,
                  pbr=False, metallic=0.0, roughness=0.5),  # looks.MATERIALS["soft"]
    lights=None,  # None or "kit": the plotter's light kit; "three": three lights; "none"
    # what looks.apply_render puts on a renderer; background [bottom, top, text]: instead of the light or dark one
    render=dict(ao=False, aa=True, peels=8, outline=False, outline_colour="#101010", outline_width=2.0, background=None),
    look="Default",  # the look put on last (SceneView.apply_look)
    ellipsoids="rings",  # plain, rings, cut (an octant cut out, with rings)
    bond_one=False,  # every bond in the colour `bond` instead of its atoms' colours
    label=dict(size=1.0, colour=None, bold=True, plate=False),  # atom labels; colour None: the background's text colour
)


# A layer: one way an object's data is drawn (an isosurface, the slice plane, a surface mesh); an object has a list of
# them. None stands for "as the theme has it" (opacity, colours, cmap) or "automatic" (clim, smooth, origin, slim, slog, clog).
_BASE = dict(id=0, type="iso", name="", visible=True, cmap=None, reversed=False)
LAYER = _BASE | dict(opacity=None, style="solid",  # style: solid, mesh, dots
                     iso=0.05, pm=False, colours={"+": None, "-": None},  # pm: the negative lobe too
                     colour_by=None,  # a cube file for an isosurface; "own" for a mesh that brings values or colours
                     clim=None, symmetric=True,  # automatic range: symmetric about 0, or the values' own ends
                     smooth=None, clip=True,  # clip: the view's clip plane cuts this layer
                     material=None, outline=None,  # looks.MATERIALS name; outline True / False; None: as the look has it
                     front=None,  # see-through with its nearest face only; None: over a protein's cartoon
                     centre=None)  # the value the colour scale's middle colour is pinned to (d_norm: 0)
SLICE = _BASE | dict(type="slice", axis="z", normal=(0.0, 0.0, 1.0), origin=None, contours=True, interval=None,
                     clog=None,  # contour lines at interval times 1, 2, 4, 10, 20, ...; None: on a log-coloured map without an interval
                     handle=True,  # the arrow and frame that turn and move the plane
                     slim=None, slog=None)  # colour range and log scale
ATOM = ("style", "colour", "scale", "hidden", "label")  # what single atoms can be given (SceneView.set_atoms)
NAMES = {"iso": "Isosurface", "slice": "Slice", "surf": "Surface"}


def new_layer(type="iso", **kw):
    """A layer of `type` with the defaults, then `kw`."""
    return deepcopy(SLICE if type == "slice" else LAYER) | dict(type=type, name=NAMES[type]) | kw


def plain_layers(layers):
    """A copy of layers as JSON gives them back (lists for tuples)."""
    return [{k: list(v) if isinstance(v, tuple) else v for k, v in deepcopy(l).items()} for l in layers]


def partial(d):
    """d checked as part of a surface layer, as a task's display plan, a saved look or add_cube gives it: ValueError
    says what does not fit. Returns d."""
    if not isinstance(d, dict):
        raise ValueError(f"a layer is an object {{...}}, not {d!r}")
    if bad := sorted(set(d) - set(LAYER) | set(d) & {"id", "type"}):
        raise ValueError(f"a layer has no {', '.join(bad)} (it has {', '.join(sorted(set(LAYER) - {'id', 'type'}))})")
    if d.get("style", "solid") not in ("solid", "mesh", "dots"):
        raise ValueError(f"a layer's style is solid, mesh or dots, not {d['style']!r}")
    v = d.get("opacity")
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
        raise ValueError(f"a layer's opacity is a number from 0 to 1, not {v!r}")
    if "colours" in d and (not isinstance(d["colours"], dict) or set(d["colours"]) - {"+", "-"}):
        raise ValueError(f"a layer's colours are {{\"+\": colour, \"-\": colour}}, not {d['colours']!r}")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if "iso" in d and not num(d["iso"]):
        raise ValueError(f"a layer's iso is a number, not {d['iso']!r}")
    v = d.get("clim")
    if v is not None and not (isinstance(v, (list, tuple)) and len(v) == 2 and all(map(num, v))):
        raise ValueError(f"a layer's clim is [low, high], not {v!r}")
    from nosgui.looks import MATERIALS  # here: looks imports nothing of this module
    if d.get("material") not in (None, *MATERIALS):
        raise ValueError(f"a layer's material is one of {', '.join(MATERIALS)}, not {d['material']!r}")
    if d.get("outline") not in (None, True, False):
        raise ValueError(f"a layer's outline is true, false or null, not {d['outline']!r}")
    if d.get("front") not in (None, True, False):
        raise ValueError(f"a layer's front is true, false or null, not {d['front']!r}")
    if d.get("centre") is not None and not num(d["centre"]):
        raise ValueError(f"a layer's centre is a number, not {d['centre']!r}")
    for k in ("pm", "visible", "reversed", "symmetric", "clip"):
        if not isinstance(d.get(k, True), bool):
            raise ValueError(f"a layer's {k} is true or false, not {d[k]!r}")
    return d


def partials(layers, first):
    """The layers a caller asks for as checked partial layers: `first` (fields given on their own) counts for the
    first one, under what that one says itself."""
    ls = [dict(partial(l)) for l in layers or [{}]]
    return [partial(first) | ls[0], *ls[1:]]


# A look: what SceneView.apply_preset puts on and a file in the user's looks folder holds. Its parts, all optional:
# "theme" (entries of THEME), "mol" (molecule settings, MOL) and "layer" (LOOK_LAYER, for every surface shown).
MOL = ("style", "labels", "label_mode", "colouring", "atom_scale", "bond_scale", "hydrogens")
LOOK_LAYER = ("opacity", "style", "colours", "cmap", "reversed", "material", "outline")


def look(d):
    """d as a look: its three parts with the entries known here (those of a newer program are left out). ValueError
    when it is not one."""
    known = dict(theme=THEME, mol=MOL, layer=LOOK_LAYER)
    if not isinstance(d, dict) or not all(isinstance(d.get(k, {}), dict) for k in known):
        raise ValueError('a look is {"theme": {...}, "mol": {...}, "layer": {...}}')
    out = {k: {f: v for f, v in d[k].items() if f in known[k]} for k in known if k in d}
    partial(out.get("layer", {}))
    return out


def load_presets(folder):
    """{name: look} of the *.json files in `folder` (none when there is no such folder); a file that holds no look
    is left out."""
    out = {}
    for p in sorted(Path(folder).glob("*.json")):
        try:
            out[p.stem] = look(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):  # unreadable, not JSON, not a look
            continue
    return out


def save_preset(folder, name, d):
    """Look d written as <folder>/<name>.json (replacing one of that name); returns the path."""
    if not name.strip() or set(name) & set('<>:"/\\|?*') or name != Path(name).name:
        raise ValueError(f"'{name}' cannot be a file name")
    p = Path(folder) / f"{name}.json"
    text = json.dumps(look(d), indent=1)  # before anything is written: a look that does not fit leaves no file
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def upgrade(d):
    """A saved scene (SceneView.state()) of an earlier version as today's; today's comes back as it is."""
    if d.get("version", 1) >= 2:
        return d
    objs = []
    op = lambda o: None if (v := o.pop("opacity", None)) == 0.75 else v  # version 1's default: the theme's from now on
    for o in d.get("objects", []):
        o = dict(o)
        if o["kind"] == "cube":  # version 1: one surface per cube, its fields and the slice plane's on the object
            ls = [new_layer(opacity=op(o), **{k: o.pop(k) for k in ("iso", "pm", "colour_by") if k in o})]
            sl = {k: o.pop(k) for k in ("axis", "contours", "interval", "normal", "origin") if k in o}
            shown = o.pop("slice", False)
            if shown or sl:  # a hidden plane keeps where it was dragged to
                ls.append(new_layer("slice", id=1, visible=shown, **sl))
            o |= dict(layers=ls, active=0)
        elif o["kind"] == "surface":
            o |= dict(active=0, layers=[new_layer("surf", colour_by="own", opacity=op(o),
                                                  cmap=o.pop("cmap", None), clim=o.pop("clim", None))])
        objs.append(o)
    return {**d, "version": 2, "objects": objs, "theme": {}}


def colormap(c, reverse=False):
    """What add_mesh takes as cmap: a matplotlib name as it is, a list of colours as a map through them."""
    from nosgui.looks import CUSTOM  # the colour scales that are lists of colours under a name
    c = CUSTOM.get(c, c) if isinstance(c, str) else c
    if isinstance(c, str):
        return (c[:-2] if c.endswith("_r") else c + "_r") if reverse else c
    from matplotlib.colors import LinearSegmentedColormap  # here: the task definitions check their layers without it
    return LinearSegmentedColormap.from_list("theme", list(c)[::-1] if reverse else list(c))
