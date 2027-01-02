"""SceneView: the always-visible 3D centre. Contract in docs/design.md. Scene units are bohr.

Tools (selection, measurements, camera, display, clipping, probe, actions) live in scene_tools.py, crystal views
(packing, ellipsoids, contacts, disorder) in scene_crystal.py, export and session state in scene_io.py; all are mixins
of SceneView.
"""
import re
from copy import deepcopy
from pathlib import Path

import numpy as np
import pyvista as pv
import vtk
from pyvista.plotting.renderer import map_loc_to_pos
from pyvistaqt import QtInteractor
from PySide6 import QtCore, QtGui, QtWidgets

from nosgui import looks, scene_many
from nosgui.cube import ANGSTROM, Cube, read_cube, threads
from nosgui.decimals import DecimalValidator
from nosgui.results import cube_ending
from nosgui.scene_cartoon import Cartoon
from nosgui.scene_crystal import CrystalTools, read_cif_crystal
from nosgui.scene_framework import Framework
from nosgui.scene_interact import Interact
from nosgui.scene_io import Export, read_obj
from nosgui.scene_looks import Looks
from nosgui.scene_many import MANY
from nosgui.scene_style import FONT, LAYER, MOL, SLICE, THEME, colormap, look, new_layer, partials, plain_layers
from nosgui.scene_tools import STYLES, SURFACES, Tools, level_lines, lines_mesh, part_of, segments
from nosgui.scene_undo import step, tag, undoable
from nosgui.structure import Structure, by_element

# Defaults per kind of data, matched on the file name (first match wins). NoSpherA2 cubes are atomic units
# (rho e/bohr^3, ESP Eh/e, MO bohr^-3/2). kind: (name pattern, isovalue, scalar-bar title)
PRESETS = {
    "nci": (r"rdg|nci", 0.5, "RDG"),  # NCIPLOT standard: s = 0.5, coloured by sign(l2)rho in +-0.05, rho > 0.05 cut away
    "eli": (r"eli", 1.5, "ELI-D"),  # 1.5 separates core, bond and lone-pair basins (Kohout)
    "elf": (r"elf", 0.8, "ELF"),  # 0.8: bond and lone-pair localisation domains (Savin/Silvi)
    "fukui": (r"fukui|dual", 0.005, "f (e/bohr³)"),  # frontier-orbital densities: ~10x smaller than orbital amplitudes
    "esp": (r"esp|potential", 0.05, "ESP (Eh/e)"),  # +-0.05: sigma-holes and lone-pair minima clear of the atoms
    "def": (r"hdef|def|diff", 0.0074, "Δρ (e/bohr³)"),  # +-0.05 e/Å³ = 0.0074 e/bohr³, the difference-map convention
    "lap": (r"lap", 0.1, "∇²ρ (e/bohr⁵)"),  # +-0.1: valence-shell charge concentrations without the core shells
    "mo": (r"mo_?\d|homo|lumo|orb|nto", 0.05, "ψ (bohr^-3/2)"),  # +-0.05: the usual orbital picture
    "signed": (r"signed", 0.02, "sign(λ₂)ρ (e/bohr³)"),
    "rho": (r"rho|dens", 0.05, "ρ (e/bohr³)"),  # 0.05 outlines the bonds; mapped (ESP on rho) uses MAPPED_ISO
}
MAPPED_ISO = 0.002  # rho = 0.002 au: the vdW-like surface on which ESP is conventionally shown (= -esp_isosurface default)
NCI_CUT, NCI_LIM = 0.05, 0.05  # NCI: no surface where |rho| > cut (covalent); colours over +-lim
# nor where |rho| < NCI_LOW (e/bohr³), and no piece smaller than NCI_SPECK (bohr²). Measured on epoxide.gbw at 0.1 Å: 314
# pieces, none over 0.3 bohr², 45 % of the points below 1e-3; the contact patches of a dimer start at 7.7 bohr² and
# lose 0.6 % of their area to the lower cut
NCI_LOW, NCI_SPECK = 1e-3, 0.5
# the defaults live in scene_style.THEME (a view draws from its own copy, view.theme); these names stay for importers
SURFACE_OPACITY = THEME["opacity"]
FINE = 0.15  # bohr: coarser cubes are refined to this spacing before contouring
MAX_FINE = 4e6  # points: refinement stops here so a 150^3 cube is contoured as is
BIG = 2e7  # points: a larger cube is held in single precision, with a thinned-out one for whatever must be quick

LO, HI, STEPS = -5, 1, 600  # iso slider spans 1e-5..1e1
BACKGROUNDS, CP_COLOURS, CP_LEGEND = THEME["background"], THEME["cp"], THEME["cp_chip"]
CP_NAMES = {"nuclear": "nuclear (3,−3)", "bond": "bond (3,−1)", "ring": "ring (3,+1)", "cage": "cage (3,+3)"}
CP_THIN = 0.06 * ANGSTROM  # bond radius while critical points are shown; atoms twice that, translucent
CP_SIZE = 2.6  # critical-point sphere radius in bond radii: clearly bigger than a bond, smaller than an atom
ARROW, ARROW_COLOUR = 1.2 * ANGSTROM, THEME["arrow"]  # longest vector arrow: about a bond, so it is seen beside the atoms
RESTYLE = {"opacity", "colours", "style", "visible", "clim", "symmetric", "name", "front"}  # layer fields set on its actors, no redraw
CP_SURFACE = 0.3  # surface opacity while critical points are shown: the points inside a density stay visible
SURF, DIVERGING, NCI_CMAP = THEME["material"], THEME["cmap_diverging"], colormap(THEME["cmap_nci"])


def preset(path, fourier=False):
    """(kind, isovalue, title) from a cube's file name; 'other' when nothing matches. The ending NoSpherA2 writes says
    it alone (helicene_rho is no ELI, nci_dimer_IBO_3 no NCI surface); without one the name's words, else any part of it. fourier: the
    title line names an Olex2 map (load_grids), which is in e/Å³ whatever its name."""
    name = Path(path).stem.lower()
    end = cube_ending(name)
    kinds = (*looks.patterns(), *PRESETS.items())  # the newer kinds first: _s_rho is no rho
    tries = (("", end),) if end else ((r"(?:^|[^a-z0-9])", name), ("", name))
    hits = [(kind, iso, title) for at, text in tries for kind, (pat, iso, title) in kinds if re.search(f"{at}(?:{pat})", text)]
    kind, iso, title = hits[0] if hits else ("other", 0.05, _prop(path))
    if fourier:
        return "fourier", looks.DATA_PRESETS["fourier"]["iso"], looks.DATA_PRESETS["fourier"]["title"] if kind == "def" else "ρ (e/Å³)"
    return kind, iso, title


def iso_cap(kind):
    """The largest share of the cube's largest value its isovalue may start at: a kind named in looks.py keeps its
    isovalue (LOL 0.55 of at most 1), the others start at half the maximum at most."""
    return 0.5 if kind in PRESETS or kind == "other" else 0.9


def default_iso(o, l):
    """The customary isovalue of layer l for this cube's kind of data, as add_cube starts it: what "Reset to default"
    gives and the slider's tooltip names."""
    top = dict.get(o, "top")
    if top is None:
        top = o["top"] = float(np.abs(o["grid"]["values"]).max())
    return max(min(MAPPED_ISO if o["preset"] == "rho" and l["colour_by"] else o["iso0"], iso_cap(o["preset"]) * top), 10.0**LO)


def _prop(path):
    return Path(path).stem.split("_", 1)[-1]  # epoxide_esp -> esp


def _legend_size(window, rows):
    """The critical-point legend about 130 x 20 px a row (scaled with the export like the window): a fraction of the
    view would make it grow with a tall view. window: the widget's size (the render window has none before it is
    first shown, and never off screen)."""
    w, h = max(window[0], 1), max(window[1], 1)
    return min(0.45, 130 / w), min(0.5, 20 * rows / h)


CP_CARD_NAMES = {"G": "G kinetic energy density", "V": "V potential energy density", "K": "K energy density (−H)",
                 "L": "L = −¼∇²ρ", "V_over_G": "|V|/G", "H_over_rho": "H/ρ"}


def cp_card(c, label=lambda i: f"#{i + 1}"):
    """The text a click on a critical point shows: every value its row (read_topology_json, parse_critical_points)
    has, but for how the search went. label: 0-based atom -> its label."""
    sig = {"nuclear": "(3,−3)", "bond": "(3,−1)", "ring": "(3,+1)", "cage": "(3,+3)"}.get(c["kind"], "")
    kind = "Non-nuclear attractor" if c.get("non_nuclear") else f"{c['kind'].capitalize()} critical point"
    lines = [f"{kind} {sig}"]
    atoms, path = c.get("atoms") or [], c.get("bond_path")
    if c["kind"] == "bond" and len(atoms) == 2:
        straight = path and path.get("geometric_length")
        lines.append(f"Bonded atoms {label(atoms[0])}–{label(atoms[1])}" + (f", bond path {path['length'] / ANGSTROM:.3f} Å"
                                                                            if path else "")
                     + (f", straight {straight / ANGSTROM:.3f} Å" if straight else ""))
        lines += [f"The path ends {g / ANGSTROM:.3f} Å from {label(a)}: no density maximum at that nucleus (core potential)"
                  for a, g in zip(atoms, (path or {}).get("gaps", ())) if g and len(atoms) == 2]
    elif c.get("nearest_atoms"):
        lines.append("Nearest atoms " + ", ".join(map(label, c["nearest_atoms"]))
                     + (" (the bond path ends at a non-nuclear attractor)" if path else " (no bond path traced)"))
    elif atoms:
        lines.append(f"On atom {label(atoms[0])}")
    elif c.get("near") is not None:
        lines.append(f"Nearest atom {label(c['near'])}" + (f" at {c['d_near'] / ANGSTROM:.3f} Å" if c.get("d_near") else ""))
    lines.append("Position ({:.4f}, {:.4f}, {:.4f}) Å".format(*(v / ANGSTROM for v in c["xyz"])))
    if c.get("rho") is not None:
        lines.append(f"ρ {c['rho']:.5g} e/bohr³")
    if c.get("laplacian") is not None:
        lines.append(f"∇²ρ {c['laplacian']:.5g} e/bohr⁵")
    if c.get("hessian"):
        lines.append("Hessian eigenvalues " + ", ".join(f"{v:.4g}" for v in c["hessian"]) + " e/bohr⁵")
    if c.get("ellipticity") is not None:
        lines.append(f"Ellipticity {c['ellipticity']:.4f}")
    more = {k: v for k, v in (c.get("more") or {}).items() if k not in ("gradient_norm", "seed")}
    if isinstance(more.get("G"), float) and isinstance(more.get("V"), float):
        g, v = more.pop("G"), more.pop("V")
        more.pop("K", None)  # K = −H: shown as H
        more.pop("H", None)
        first = {"G": g, "V": v, "H = G + V": g + v, **{k: more.pop(k) for k in ("V_over_G", "H_over_rho") if k in more}}
        eh, kj = more.pop("E_espinosa_hartree", None), more.pop("E_espinosa_kJ_mol", None)
        if isinstance(eh, float):  # bond points: Espinosa's estimate from the potential energy density
            first["Bond energy estimate E = V/2"] = f"{eh:.5g} hartree" + (f" ({kj:.1f} kJ/mol)" if isinstance(kj, float) else "")
        more = {**first, **more}
    for k, v in sorted(more.items(), key=lambda kv: not (isinstance(kv[1], float) or kv[0].startswith("Bond energy"))):  # numbers first, then words
        unit = " hartree/bohr³" if k in ("G", "V", "K", "H = G + V") else " hartree per electron" if k == "H_over_rho" else ""
        lines.append(f"{CP_CARD_NAMES.get(k, k.replace('_', ' '))} " + (f"{v:.5g}{unit}" if isinstance(v, float) else str(v)))
    return "\n".join(lines)


def _symmetric(v):
    v = np.abs(v[np.isfinite(v)])
    lim = float(np.percentile(v, 98)) if v.size else 0.0
    return (-lim, lim) if lim > 0 else (-1.0, 1.0)


def _top(v):
    """Largest finite value (1 if none is above 0): the top of a colour bar that starts at 0."""
    v = v[np.isfinite(v)]
    return float(v.max()) if v.size and v.max() > 0 else 1.0


def nice(x):
    """x rounded down to 1, 2 or 5 times a power of ten: contour intervals people can read."""
    e = 10.0 ** np.floor(np.log10(x))
    return max(m * e for m in (1, 2, 5) if m * e <= x * (1 + 1e-9))


def log_levels(first, top):
    """first times 1, 2, 4, 10, 20, 40, ... up to top: the 2, 4, 8 x 10^n lines of Laplacian maps."""
    v = first * np.outer(10.0 ** np.arange(30), (1, 2, 4)).ravel()
    return v[v <= top * (1 + 1e-9)]


def clog(o, l):
    """Whether slice layer l of object o has logarithmic contour lines."""
    return (o["slog0"] if l["slog"] is None else l["slog"]) and not l["interval"] if l["clog"] is None else l["clog"]


def strands(xyz, b, orders):
    """The sticks that draw bonds `b`: (atom pairs, shift of each stick, its width as a share of a single one). Without
    orders one per bond; with them two or three side by side, in the plane of the atoms around, an aromatic one as a
    stick and a thinner one."""
    if orders is None:
        return b, np.zeros((len(b), 3)), np.ones(len(b))
    at, out = {}, []
    for i, j in b:
        at.setdefault(int(i), []).append(int(j))
        at.setdefault(int(j), []).append(int(i))
    for (i, j), o in zip(b, orders):
        d = xyz[j] - xyz[i]
        d = d / (np.linalg.norm(d) or 1.0)
        side = [r - (r @ d) * d for r in (xyz[k] - xyz[p] for p in (i, j) for k in at[int(p)] if k not in (i, j))]
        side = [r for r in side if np.linalg.norm(r) > 0.3] or [np.cross(d, np.eye(3)[np.argmin(abs(d))])]
        side = side[0] / np.linalg.norm(side[0]) * 0.1 * ANGSTROM
        for f, w in {2: ((-1, 0.55), (1, 0.55)), 3: ((-1.6, 0.45), (0, 0.45), (1.6, 0.45)), 1.5: ((-0.6, 0.65), (1.4, 0.3))}.get(o, ((0, 1),)):
            out.append((i, j, f * side, w))
    i, j, shift, w = zip(*out)
    return np.column_stack([i, j]), np.array(shift), np.array(w, float)


def _cell_box(cell):
    corners = np.array([i * cell[0] + j * cell[1] + k * cell[2] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    edges = [(p, p | b) for p in range(8) for b in (1, 2, 4) if not p & b]
    return pv.PolyData(corners, lines=np.array([(2, p, q) for p, q in edges]).ravel())


def refine(v, f):
    """Cubic (Catmull-Rom) refinement by an integer factor along each axis, keeping the cube's own values.
    Where the four samples are monotone the result stays between its two neighbours, so a step (RDG's 101 plateau)
    cannot ring into a false surface; around a maximum or minimum the cubic is kept (a lobe is not flattened), but a
    cube of one sign stays of that sign (beside a nucleus the cubic swings below zero)."""
    pos, neg = v.min() >= 0, v.max() <= 0
    for ax in range(3):
        n = v.shape[ax]
        if f == 1 or n < 2:
            continue
        t = np.arange((n - 1) * f + 1) / f
        i = np.minimum(t.astype(int), n - 2)
        u = (t - i)[:, None]
        w = np.hstack([-0.5 * u**3 + u**2 - 0.5 * u, 1.5 * u**3 - 2.5 * u**2 + 1,
                       -1.5 * u**3 + 2 * u**2 + 0.5 * u, 0.5 * u**3 - 0.5 * u**2])
        m = np.zeros((len(t), n))
        for k in range(4):
            np.add.at(m, (np.arange(len(t)), np.clip(i + k - 1, 0, n - 1)), w[:, k])
        out = np.moveaxis(np.tensordot(m, v, axes=(1, ax)), 0, ax)
        a0, a, b, b1 = (np.take(v, np.clip(i + k, 0, n - 1), ax) for k in (-1, 0, 1, 2))
        mono = ((a0 <= a) & (a <= b) & (b <= b1)) | ((a0 >= a) & (a >= b) & (b >= b1))
        v = np.where(mono, np.clip(out, np.minimum(a, b), np.maximum(a, b)), out)
    return np.maximum(v, 0) if pos else np.minimum(v, 0) if neg else v


def _in_blocks(f, n):
    """f(slice) for blocks of 0 to n on several threads: numpy lets go of Python's lock while it copies."""
    with threads() as pool:
        list(pool.map(f, (slice(i, i + 16) for i in range(0, n, 16))))


def _x_fastest(v):
    """v.ravel(order="F"), as VTK wants it. That walks a large cube against the grain of its memory: in blocks here."""
    if v.size <= BIG:
        return v.ravel(order="F")
    out = np.empty(v.shape[::-1], v.dtype)
    _in_blocks(lambda k: np.copyto(out[k], v[:, :, k].T), v.shape[2])
    return out.ravel()


def make_grid(values, origin, axes):
    """ImageData for axis-aligned cubes (fast filters), a StructuredGrid otherwise; values on the points as 'values'."""
    if np.allclose(axes, np.diag(np.diag(axes))) and (np.diag(axes) > 0).all():
        g = pv.ImageData(dimensions=values.shape, spacing=np.diag(axes), origin=origin)
    else:
        idx = np.stack(np.meshgrid(*map(np.arange, values.shape), indexing="ij"), -1)
        p = origin + idx @ axes
        g = pv.StructuredGrid(p[..., 0], p[..., 1], p[..., 2])
    g.point_data["values"] = _x_fastest(values)
    return g


def load_grids(path):
    """(cube, grid, fine): the cube (a path or an already-read Cube), its grid and the grid refined to ~FINE bohr
    (the same object when fine enough)."""
    c = path if isinstance(path, Cube) else read_cube(path)
    if c.values.size > BIG:
        return _big_grids(c)
    c.values = np.nan_to_num(c.values)
    g = make_grid(c.values, c.origin, c.axes)
    f = int(np.ceil(np.linalg.norm(c.axes, axis=1).max() / FINE - 1e-6))
    while f > 1 and np.prod([(n - 1) * f + 1 for n in c.values.shape]) > MAX_FINE:
        f -= 1
    fine = make_grid(refine(c.values, f), c.origin, c.axes / f) if f > 1 else g
    g.field_data["h"] = [np.linalg.norm(c.axes, axis=1).max()]
    fine.field_data["h"] = [np.linalg.norm(c.axes, axis=1).max() / f]
    fine.field_data["fourier"] = [int(bool(re.search("fourier.*olex2", c.comment, re.I)))]  # "... fourier synthesis map created by Olex2"
    return c, g, fine


def _big_grids(c):
    """load_grids for a cube of a macromolecule: `fine` is the cube itself, `grid` every n-th point of it, about
    MAX_FINE / 2 of them. The cube's own values become the thinned-out ones: colour ranges are found on those."""
    # shortcut: the largest value (at a nucleus) may lie between the points kept; only the text for an empty surface names it
    v = np.empty(c.values.shape, np.float32)
    _in_blocks(lambda i: np.nan_to_num(np.copyto(v[i], c.values[i], "same_kind") or v[i], copy=False), len(v))
    c.values = None  # the double-precision ones go before the next copy is made
    n = int(np.ceil((v.size / (MAX_FINE / 2)) ** (1 / 3)))
    fine = make_grid(v, c.origin, c.axes)
    c.values = v[::n, ::n, ::n].copy()
    g = make_grid(c.values, c.origin, c.axes * n)
    h = np.linalg.norm(c.axes, axis=1).max()
    g.field_data["h"], fine.field_data["h"], fine.field_data["fourier"] = [h * n], [h], [0]
    return c, g, fine


def _as_image(g):
    """make_grid's g for VTK's threaded filters, which take images only: g itself, or for a skewed grid an image of the
    same values with where it starts and its three steps (rows)."""
    if isinstance(g, pv.ImageData):
        return g, None, None
    im = pv.ImageData(dimensions=g.dimensions)
    im.point_data.update(g.point_data, copy=False)
    nx, ny, _ = g.dimensions
    o, *ends = (np.array(g.GetPoint(i)) for i in (0, 1, nx, nx * ny))
    return im, o, np.array(ends) - o


def _run(f, g):
    f.SetInputData(g)
    f.SetInputArrayToProcess(0, 0, 0, 0, "values")
    f.InterpolateAttributesOn()
    f.Update()
    return pv.wrap(f.GetOutput())


def contoured(g, iso):
    """The surface of make_grid's g at `iso`, with normals and every array of g on its points: g.contour(), threaded."""
    if min(g.dimensions) < 2:
        return g.contour([iso], scalars="values", compute_normals=True)
    im, o, step = _as_image(g)
    f = vtk.vtkFlyingEdges3D()
    f.SetValue(0, iso)
    f.ComputeNormalsOn()
    m = _run(f, im)
    if step is not None and m.n_points:
        m.points = (o + m.points @ step).astype(np.float32)
        n = m.point_data["Normals"] @ np.linalg.inv(step).T
        m.point_data["Normals"] = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)).astype(np.float32)
        if np.linalg.det(step) < 0:
            m = m.flip_faces()
    m.set_active_scalars("values")
    return m


def cut(g, normal, origin):
    """The plane through make_grid's g, in triangles: g.slice(), threaded."""
    if min(g.dimensions) < 2:
        return g.slice(normal=normal, origin=origin)
    im, o, step = _as_image(g)
    p, f = vtk.vtkPlane(), vtk.vtkFlyingEdgesPlaneCutter()
    p.SetNormal(normal if step is None else step @ np.array(normal, float))
    p.SetOrigin(origin if step is None else (np.array(origin, float) - o) @ np.linalg.inv(step))
    f.SetPlane(p)
    f.ComputeNormalsOff()
    m = _run(f, im)
    if step is not None and m.n_points:
        m.points = (o + m.points @ step).astype(np.float32)
    if m.n_points:
        m.set_active_scalars("values")
    return m


def _frame(g):
    """Where make_grid's g starts and its three steps (rows)."""
    if isinstance(g, pv.ImageData):
        return np.array(g.origin), np.diag(g.spacing)
    return _as_image(g)[1:]


def sampled(g, x):
    """g's values at the points x (n,3), interpolated between the eight around each; nan outside."""
    o, step = _frame(g)
    n, x = np.array(g.dimensions), (np.asarray(x, float) - o) @ np.linalg.inv(step)
    i = np.clip(np.floor(x), 0, n - 2).astype(int)
    f, v, out = x - i, np.asarray(g.point_data["values"]), 0.0
    for c in np.ndindex(2, 2, 2):
        out = out + np.where(c, f, 1 - f).prod(1) * v[(i + c) @ (1, n[0], n[0] * n[1])]
    return np.where(((x > -1e-6) & (x < n - 1 + 1e-6)).all(1), out, np.nan)


def crossing(g, iso, p, q):
    """How far along the line from p to q (0 to 1) it first meets g's surface at `iso`; None: it does not. From the values
    along the line, whatever the size of the surface."""
    o, step = _frame(g)
    a, b = ((np.asarray(e) - o) @ np.linalg.inv(step) for e in (p, q))
    with np.errstate(divide="ignore", invalid="ignore"):
        ends = np.array([-a, np.array(g.dimensions) - 1 - a]) / (b - a)  # of the grid
    lo, hi = max(0.0, np.nanmax(ends.min(0))), min(1.0, np.nanmin(ends.max(0)))
    if not lo < hi:
        return None
    at = lambda t: sampled(g, p + np.reshape(t, (-1, 1)) * (q - p)) - iso
    t = np.linspace(lo, hi, int(2 * np.linalg.norm(b - a) * (hi - lo)) + 2)
    v = at(t)
    i = np.flatnonzero((v[:-1] < 0) != (v[1:] < 0))
    if not len(i):
        return None
    (x, y), up = t[i[0] : i[0] + 2], v[i[0]] < 0
    for _ in range(12):
        z = (x + y) / 2
        x, y = (z, y) if (at(z)[0] < 0) == up else (x, z)
    return float((x + y) / 2)


def trimmed(m, box):
    """The part of the triangles m within the box (x0, x1, y0, y1, z0, z1)."""
    for i, at in enumerate(box):
        side = 1 if i % 2 == 0 else -1
        if m.n_points and side * (at - m.bounds[i]) > 1e-6:
            p, f = vtk.vtkPlane(), vtk.vtkPolyDataPlaneClipper()
            p.SetNormal(side * np.eye(3)[i // 2])
            p.SetOrigin(at * np.eye(3)[i // 2])
            f.SetPlane(p)
            f.SetInputData(m)
            f.CappingOff()
            f.Update()
            m = pv.wrap(f.GetOutput(0))
    return m


def thin(g, box, n=48):
    """Grid g cut to `box` along its own axes and with at most ~n points along each: quick to slice."""
    p, b = g.points, np.reshape(box, (3, 2))
    inside = ((p >= b[:, 0]) & (p <= b[:, 1])).all(1).reshape(g.dimensions, order="F")
    voi = []
    for ax, size in enumerate(g.dimensions):
        i = np.flatnonzero(inside.any(axis=tuple({0, 1, 2} - {ax})))
        voi += [i[0], i[-1]] if len(i) > 1 else [0, size - 1]
    rate = [max(1, -(-(hi - lo) // n)) for lo, hi in zip(voi[::2], voi[1::2])]
    return g.extract_subset(voi, rate, boundary=True)


def stamp(path):
    """(path, mtime, size): a cube read under this key is the file's current content."""
    st = Path(path).stat()
    return str(path), st.st_mtime_ns, st.st_size


def surface_stamps(path):
    """The stamps of a surface file and of the .dat its per-face values are read from (app_results.face_values)."""
    p = Path(path)
    dat = p.with_name("Hirshfeld_surface.dat") if p.stem.startswith("Hirshfeld_surface") else p.with_suffix(".dat")
    return {stamp(f) for f in (p, dat) if f.is_file()}


def _same_frame(a, b):
    ends = [np.array([g.GetPoint(i) for i in (0, g.n_points - 1)]) for g in (a, b)]  # .points of a whole cube is 24 bytes a point
    return a.dimensions == b.dimensions and np.allclose(*ends)


class Obj(dict):
    """A scene object. A cube or a surface is drawn as its layers (o["layers"], scene_style.new_layer); a layer's field
    read as o["iso"] is the active layer's, or that of the first layer that has it, so code written for one surface per
    object keeps working. Writing goes through SceneView.edit."""
    def __init__(self, theme, **kw):
        super().__init__(kw)
        self.theme = theme

    def layer(self, id=None, field=None):
        """Layer `id` (None: the active one); with `field`, the first layer that has it when that one has not."""
        ls = dict.get(self, "layers", ())
        id = dict.get(self, "active") if id is None else id
        l = next((l for l in ls if l["id"] == id), None)
        if field is None or l is not None and field in l:
            return l
        return next((l for l in ls if field in l), None)

    def __missing__(self, k):
        if k == "slice":  # the slice plane is shown
            l = self.layer(field="axis")
            return bool(l and l["visible"])
        if k == "plain" and self.layer(field="colour_by"):  # a mesh shown without its colours
            return self["colour_by"] is None
        if k == "cb":  # the grid the surface is coloured by; "same" when it is on the cube's own frame
            g = self["maps"].get(self["colour_by"])
            return "same" if g is not None and self["colour_by"] in self["fine"].point_data else g
        l = self.layer(field=k)
        if l is not None:
            return self.theme["opacity"] if k == "opacity" and l[k] is None else l[k]
        if k in SLICE and dict.get(self, "kind") == "cube":  # no slice yet: what it would start with
            return tuple(self["grid"].center) if k == "origin" else SLICE[k]
        raise KeyError(k)

    def get(self, k, default=None):
        try:
            return self[k]
        except KeyError:
            return default


GL_NEEDED = (3, 2)  # VTK's shaders


class Interactor(QtInteractor):
    """The 3D widget, which leaves VTK out where OpenGL is older than GL_NEEDED (Qt's own software driver on a Windows
    without graphics gives 3.0): VTK would end the process there. VTK then draws nothing, as before the first paint."""
    glTooOld = QtCore.Signal(int, int)

    def initializeGL(self):
        v = tuple(self.context().format().version())
        if v >= GL_NEEDED:
            super().initializeGL()
            return self._live or self.iren is None or self._begin()
        self._drop_fallback_context()
        looks._software = True  # else software_gl() asks this window, which cannot answer
        self.glTooOld.emit(*v)

    # One change, one frame. pyvistaqt draws a frame for every render() and then the same frame again when Qt repaints the
    # widget, and it repaints five times a second though nothing happened: a drag over a large map stuttered.
    def __init__(self, parent=None):
        self._live, self._drawn = False, None
        super().__init__(parent)

    def _begin(self):
        """There is something to draw on: from now on every request only asks Qt for a repaint, and paintGL draws."""
        self._live = True
        self.iren.interactor.EnableRenderOff()  # the mouse and the handles render through it
        self.iren.interactor.AddObserver("RenderEvent", lambda *_: self._in_paint or self.update())

    def _render(self, *args, **kw):
        self.update() if self._live else super()._render(*args, **kw)

    def _changed(self):
        """When what is shown was last changed."""
        r = self.renderer
        return max([r.GetMTime(), r.GetActiveCamera().GetMTime(), *(p.GetRedrawMTime() for p in r.GetViewProps())])

    def _auto_render(self):
        """pyvistaqt's timer: draws what was changed without a render()."""
        if not self._live:
            super()._auto_render()
        elif self.isVisible() and self._changed() != self._drawn:
            self.update()

    def paintGL(self):
        if not self._live:
            return super().paintGL()
        self.iren.interactor.EnableRenderOn()
        try:
            super().paintGL()
        finally:
            self.iren.interactor.EnableRenderOff()
        self._drawn = self._changed()


class SceneView(Tools, Cartoon, CrystalTools, Export, Looks, Framework, QtWidgets.QWidget):
    atomPicked = QtCore.Signal(int)  # every click on an atom, whatever the mode: the displayed atom (asu_index: its atom in the file)
    bondPicked = QtCore.Signal(int, int)  # a click on a bond while bond_wanted(): its two displayed atoms
    atomClicked = QtCore.Signal(dict)  # the same click described: atom_info() (label, parent atom, symmetry code)
    selectionChanged = QtCore.Signal(str)  # key of the scene object whose controls are shown
    atomSelectionChanged = QtCore.Signal(list)  # selected atoms (0-based) after any change
    measurementsChanged = QtCore.Signal()
    valuesDropped = QtCore.Signal()  # another colouring was chosen while the atoms were coloured by values
    probed = QtCore.Signal(dict)
    buildClicked = QtCore.Signal(int, object)  # in mode 'build': the atom clicked, or -1 and the point (bohr)
    modeChanged = QtCore.Signal(str)
    crystalChanged = QtCore.Signal()  # a new crystal view was built
    comparePartsRequested = QtCore.Signal()  # the Crystal box's "Compare parts…"
    contactPicked = QtCore.Signal(dict)  # a row of contacts_table()
    contactsChanged = QtCore.Signal()  # contacts_table() has other rows now
    pointPicked = QtCore.Signal(dict)  # a critical point clicked: its row (kind, xyz in bohr, rho, ...)
    notice = QtCore.Signal(str, str)  # (kind, text) for the window's message bar: "warning", "error"
    themeChanged = QtCore.Signal()
    layersChanged = QtCore.Signal(str)  # key of the object whose layers were edited, added or removed
    objectsChanged = QtCore.Signal()  # an object was removed, shown or hidden, or the molecule drawn anew (the "In the view" list follows)
    _built = QtCore.Signal(int, object, object)  # a crystal build from its thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pl = Interactor(self)
        self.pl.glTooOld.connect(self._no_gl, QtCore.Qt.QueuedConnection)  # not inside the paint it comes from
        QtWidgets.QVBoxLayout(self).addWidget(self.pl)
        self.pl.installEventFilter(self)  # a click or wheel in the view: the camera is the user's (Tools.eventFilter)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.undo, self._muted = QtGui.QUndoStack(self), False  # every step is a scene_undo.Change
        self._gesture = 0  # counts drags: steps merge within one only (settle)
        self.theme = deepcopy(THEME)
        self._init_looks()  # the renderer state of the look (scene_looks)
        vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()  # contour lines drawn on the slice stay in front
        self.structure, self.objs, self.sel, self.bars, self._grids = None, {}, "", {}, {}
        self._trees = {}  # actor: (its mesh, the search tree of that), for picking on a heavy one (_meet)
        self._ahead = set()  # the keys in _grids that preload() read and nothing has drawn yet
        self.style, self.labels_on, self.halo, self.atom_values, self.atom_title = "ball-stick", False, [], None, ""
        self.atom_seq = False
        self.atom_r, self._bonds, self._coarse = np.zeros(0), np.zeros((0, 2), int), False
        self._cp_pick = None  # (key, index) of the critical point whose card is shown
        self._px = 1  # pixel sizes (fonts, lines) are multiplied by this while an image is rendered larger
        self.bg = "light"
        self._init_cartoon()
        self._init_tools()
        self._init_crystal()
        self._build_crystal_controls()
        self._build_controls()
        self.set_background("light")
        self._watch_turning()
        self.interact = Interact(self)  # selection chip, menus, tooltips, views (scene_interact.py)
        self.undo.clear()

    def _no_gl(self, major, minor):
        """Says in place of the picture why there is none."""
        text = QtWidgets.QLabel(
            f"The 3D view cannot start: this computer offers only OpenGL {major}.{minor}, and it needs {GL_NEEDED[0]}.{GL_NEEDED[1]} or newer.\n\n"
            "This happens in some remote desktops and virtual machines, or without a current graphics driver. "
            "Tasks, tables and plots work all the same.", objectName="noOpenGL", wordWrap=True, alignment=QtCore.Qt.AlignCenter)
        text.setMargin(40)
        self.pl.hide()
        self.layout().addWidget(text)

    # ---- structure -------------------------------------------------------------------------------------------
    def set_structure(self, s, crystal=None):
        """Show s. A structure read from a CIF brings its crystal (read here unless given): then the view shows what
        show_mode asks for (complete molecules first) and picked atoms map back to the asymmetric unit."""
        self.crystal = crystal if crystal is not None else read_cif_crystal(s)
        self.origin = self._U = self.part_marks = None
        self.npd = []
        self.undo.clear()  # the steps were this structure's
        if self.crystal is not None:
            self.show_mode, self.part = "molecules", None
            self.rebuild(wait=True)
            if self.origin is not None:
                return
            self.crystal = None  # the builders failed (said so): show the file's atoms as they are
        self._show(s)

    def _show(self, s, was=None, still=False):
        """Draw structure s. was (_atoms_kept): it is another part of the crystal shown, whose atoms keep what they had;
        still: the camera stays (a molecule being built, too), as it also does when the atoms are the same ones."""
        first, had = self.structure is None, (self.meas, self.selected)
        was_bio = self.bio is not None
        self.structure, self.halo, self.atom_values = s, [], None
        self._init_bio(s)
        self._find_bonds()
        self._reset_atoms_state()
        if was is not None:
            self._keep_atoms(was)
        still = still or was is not None and set(was["sites"]) == set(self._sites())
        self._update_contacts(draw=False)
        self._draw_structure()
        if was_bio != (self.bio is not None):  # a surface over ribbons is drawn otherwise (_front)
            for k, o in self.objs.items():
                if o["kind"] in ("cube", "surface"):
                    self._draw(k)
        self._check_actions()
        if s is not None and (first or not self.objs and not still):
            self.reset_view()
        self.objectsChanged.emit()
        if had[0] or self.meas:
            self.measurementsChanged.emit()
        if had[1] or self.selected:
            self.atomSelectionChanged.emit(list(self.selected))
        self.pl.render()

    @undoable("atom style", "style")
    def set_style(self, style):
        self.style = {"licorice": "sticks", "ball-and-stick": "ball-stick"}.get(style, style)
        self._draw_structure()
        self._check_actions()
        self.pl.render()

    @undoable("labels", "labels_on")
    def set_labels(self, on):
        self.labels_on = bool(on)
        self._draw_labels()
        self._check_actions()
        self.pl.render()

    def highlight_atoms(self, indices):
        """Halo around displayed atoms; indices this structure does not have are left out."""
        n = len(self.structure.z) if self.structure is not None else 0
        self.halo = [int(i) for i in indices if 0 <= int(i) < n]
        self._draw_structure()
        self.pl.render()

    def colour_atoms(self, values=None, title="", sequential=False):
        """One value per atom of the file (asymmetric unit of a crystal: every copy shown takes its atom's value)."""
        v = None if values is None else np.asarray(values, float)
        n = len(self.crystal.labels) if self.origin is not None else len(self.structure.z) if self.structure is not None else 0
        if v is not None and len(v) != n:
            v = None
            self.notice.emit("warning", f"These {len(values)} values belong to another structure ({n} atoms here): the "
                                        "atoms keep their element colours.")
        if v is not None and self.origin is not None:
            v = v[self.origin.atom]
        self.atom_values, self.atom_title, self.atom_seq = v, title, sequential  # NaN: no value, grey
        self._draw_structure()
        self._check_actions()  # the panel's Colour names them
        self.pl.render()

    def _cp_on(self):
        """Critical points or electrons are shown: the molecule turns into thin sticks with see-through atoms so none hides."""
        return any(o["kind"] in ("points", "electrons") and o["visible"] for o in self.objs.values())

    def _paths_on(self):
        """Bond paths are shown: the straight sticks turn see-through, so the path in or beside each is seen."""
        return any(o["kind"] == "points" and o["visible"] and o["paths"] and self._bond_paths(o) for o in self.objs.values())

    def _opacity(self, l):
        """A layer's opacity; see-through while critical points are shown, so the points inside stay visible."""
        v = self.theme["opacity"] if l["opacity"] is None else l["opacity"]
        return min(v, CP_SURFACE) if self._cp_on() else v

    def _cp_follow(self):
        """Critical points shown or not: thin sticks and see-through surfaces while they are."""
        self._draw_structure()
        if (on := self._cp_on()) != getattr(self, "_cp_shown", False):
            self._cp_shown = on
            self._check_actions()  # the sizes that count for nothing now
            self.interact.sync()
            for k, x in self.objs.items():
                if x["kind"] in ("cube", "surface") and x["visible"]:
                    self._draw(k)

    def _radii(self, s):
        if self._cp_on():
            return np.full(len(s.z), 2 * CP_THIN * self.bond_scale)
        if self.style == "ellipsoids" and (r := self._adp_radii()) is not None:
            return r
        rc = by_element(s.z, lambda e: e[2]) * ANGSTROM
        st = self._atom_styles()
        ball = np.isin(st, ("ball-stick", "ellipsoids"))  # ellipsoids without ADPs (not a crystal): ball and stick
        r = np.select([ball, st == "sticks", st == "spacefill"],  # rcov + 0.8 A ~ vdW radius; else wireframe
                      [(0.15 * ANGSTROM + 0.35 * rc) * self.atom_scale, 0.2 * ANGSTROM, (rc + 0.8 * ANGSTROM) * self.atom_scale], 0.1 * ANGSTROM)
        if self.style != "ellipsoids":
            for i, f in self._over("scale").items():
                r[i] *= f
        return r

    def _atom_styles(self):
        """The style each atom is drawn in: the view's, or its own (set_atoms; not among ellipsoids)."""
        st = np.broadcast_to(np.array(self.style, "U12"), len(self.structure.z))
        if self.style != "ellipsoids" and (own := self._over("style")):
            st = st.copy()
            for i, v in own.items():
                st[i] = v
        return st

    def _draw_structure(self):
        try:
            self._build_structure()
        except Exception as e:  # per-atom values or halos that cannot be drawn: never leave half the atoms drawn
            if self.atom_values is None and not self.halo:
                raise
            self.atom_values, self.halo = None, []
            self.notice.emit("error", f"The atoms could not be drawn that way ({e}); they are shown in element colours.")
            self._build_structure()
        self._dress_mol()

    def _build_structure(self):
        for n in ("atoms", "rings", "bonds", "bondlines", "halo", "cell", "cellaxes", *(f"cellaxis-{a}-labels" for a in "abc")):
            self.pl.remove_actor(n, reset_camera=False, render=False)
            self._light.pop(n, None)
        self._bar("atoms", None)
        self._draw_cartoon()
        s = self.structure
        if s is None or not len(s.z):
            self.atom_r = np.zeros(0)
            self.atoms_actor = self._many = None
            self._draw_selection()
            self._draw_labels()
            self._draw_measurements()
            return
        fg = self._fg()
        vis = self.visible_mask()
        fine, many = vis.sum() < 500, vis.sum() > MANY
        r = self.atom_r = self._radii(s)
        rgb = self.atom_rgb()
        pts = pv.PolyData(np.asarray(s.xyz, float)[vis])
        pts["r"] = r[vis]
        n = 28 if fine else 12
        sphere = pv.Sphere(radius=1, theta_resolution=n, phi_resolution=n)
        balls = lambda: pts if many else pts.glyph(scale="r", orient=False, geom=sphere)
        self._many = (np.flatnonzero(vis), np.asarray(pts.points), pts["r"]) if many else None  # what a click looks through
        m = self._material()  # atoms shine a little more than surfaces in the soft material; another one is kept
        look = dict(m, specular=0.35 if m == looks.MATERIALS["soft"] else m["specular"], reset_camera=False, render=False)
        thin = self._cp_on()
        arrows = any(o["kind"] == "vectors" and o["visible"] for o in self.objs.values())  # they start inside the atoms
        atom_look = dict(look, opacity=0.35) if thin or arrows else look
        if not vis.any():
            self.atoms_actor = None
        elif self.style == "ellipsoids" and not thin and (a := self._draw_ellipsoids(vis, rgb, atom_look)) is not None:
            self.atoms_actor = a
        elif self.atom_values is None:
            pts["rgb"] = rgb[vis]
            self.atoms_actor = self.pl.add_mesh(balls(), scalars="rgb", rgb=True, name="atoms", **atom_look)
            if many:
                scene_many.spheres(self.atoms_actor, "rgb")
        else:
            pts["q"] = self.atom_values[vis]
            top = _top(self.atom_values if self.atom_seq else np.abs(self.atom_values))  # a few atoms: the largest is on the scale
            a = self.atoms_actor = self.pl.add_mesh(balls(), scalars="q",
                                                    cmap=self.theme["cmap_atoms" if self.atom_seq else "cmap_diverging"],
                                                    clim=(0.0 if self.atom_seq else -top, top),
                                                    nan_color=self.theme["nan"], show_scalar_bar=False, name="atoms", **atom_look)
            if many:
                scene_many.spheres(a, "q")
            self._bar("atoms", a, self.atom_title or "value")
        # nothing of a bond shows where every atom fills its space
        b = np.zeros((0, 2), int) if self.style == "spacefill" and not thin and not self._over("style") else self._bonds
        orders = None if thin or s.links is None or not len(b) else np.array([o for *_, o in s.links])
        shown = vis[b[:, 0]] & vis[b[:, 1]]
        if len(b) and not thin:  # nothing to see between two space-filling atoms
            st = self._atom_styles()
            shown &= (st[b[:, 0]] != "spacefill") | (st[b[:, 1]] != "spacefill")
        b, orders = b[shown], None if orders is None else orders[shown]
        if len(b):
            b, shift, size = strands(s.xyz, b, orders)
            # each half of a bond is its atom's: the colour, and the width its style has (0: a line)
            bw = self.bond_scale * (np.full(len(s.z), CP_THIN) if thin else ANGSTROM * np.select(
                [st == "sticks", st == "ellipsoids", st == "wireframe"], [0.2, 0.07, 0.0], 0.12))
            one = self.atom_values is not None or self.theme["bond_one"]
            col = np.tile(np.array(pv.Color(self.theme["bond"]).int_rgb, np.uint8), (len(s.z), 1)) if one else rgb
            h, mid = b.T.ravel(), (s.xyz[b[:, 0]] + s.xyz[b[:, 1]]) / 2
            shift, size = np.tile(shift, (2, 1)), np.tile(size, 2)
            ends, line = np.r_[mid, mid] + shift, bw[h] == 0
            for sel in (~line, line):
                if not (m := int(sel.sum())):
                    continue
                if many and sel is not line:
                    a = self.pl.add_mesh(scene_many.sticks_mesh(s.xyz[h[sel]] + shift[sel], ends[sel], (bw[h] * size)[sel], col[h[sel]]), scalars="rgb", rgb=True,
                                         name="bonds", pickable=False, **look)
                    scene_many.sticks(a)
                    continue
                k = np.arange(m)
                seg = pv.PolyData(np.concatenate([s.xyz[h[sel]] + shift[sel], ends[sel]]), lines=np.column_stack([np.full(m, 2), k, m + k]).ravel())
                seg["rgb"], seg["r"] = np.tile(col[h[sel]], (2, 1)), np.tile((bw[h] * size)[sel], 2)
                if sel is line:  # "bonds" when every bond is a line: the one bond actor, as before single-atom styles
                    self.pl.add_mesh(seg, scalars="rgb", rgb=True, line_width=3 * self._px, name="bondlines" if (~line).any() else "bonds",
                                     pickable=False, lighting=False, reset_camera=False, render=False)
                else:  # a tube whose two halves may differ in width: then capped, the wider half would stand open
                    self.pl.add_mesh(seg.tube(scalars="r", absolute=True, n_sides=20 if fine else 8, capping=bool(np.ptp(seg["r"]))),
                                     scalars="rgb", rgb=True, name="bonds", pickable=False,
                                     **(atom_look if arrows or self._paths_on() else look))
        if self.halo:
            h = pv.PolyData(np.asarray(s.xyz, float)[self.halo])
            h["r"] = r[self.halo] * 1.5 + 0.35
            self.pl.add_mesh(h.glyph(scale="r", orient=False, geom=pv.Sphere(radius=1)), color=self.theme["halo"], opacity=0.35,
                             name="halo", pickable=False, **look)
        if s.cell is not None and self.cell_on:
            cell = np.asarray(s.cell, float)
            self.pl.add_mesh(_cell_box(cell), color=fg, opacity=0.5, line_width=1.5 * self._px, name="cell", pickable=False,
                             reset_camera=False, render=False)
            ax = pv.PolyData(np.r_[np.zeros((1, 3)), cell], lines=[2, 0, 1, 2, 0, 2, 2, 0, 3])
            ax.cell_data["rgb"] = np.array([[214, 39, 40], [44, 160, 44], [31, 119, 180]], np.uint8)
            self.pl.add_mesh(ax, scalars="rgb", rgb=True, line_width=4 * self._px, name="cellaxes", pickable=False, lighting=False,
                             reset_camera=False, render=False)
            for a, end, colour in zip("abc", cell, ("#d62728", "#2ca02c", "#1f77b4")):  # the axis colours
                self.pl.add_point_labels(end[None] * 1.06, [a], name=f"cellaxis-{a}", bold=True, text_color=colour,
                                         font_size=self._pt(int(np.clip(self.height() / 24, 16, 34))), shape=None,
                                         show_points=False, always_visible=True, reset_camera=False, render=False)
        self._draw_selection()
        self._draw_labels()
        self._draw_measurements()
        self._draw_contacts()
        self._draw_parts()

    # ---- scene objects ---------------------------------------------------------------------------------------
    def keys(self):
        return list(self.objs)

    @property
    def grid(self):  # the selected cube's grid (the old CubeViewer attribute)
        o = self.objs.get(self.sel)
        return o["grid"] if o and o["kind"] == "cube" else None

    def _new(self, key, fit=None, **o):
        fit = not self.objs if fit is None else fit
        self.remove(key, release=False)  # the new object's grids are still to be taken from the cache
        self.objs[key] = Obj(self.theme, visible=True, actors=set(), widget=None, **o)
        try:
            self._draw(key)
        except Exception:
            self.objs.pop(key)
            raise
        if fit:  # first thing in the scene: frame it, later additions keep the camera
            self.reset_view()
        self.select(key)

    def _load(self, path):
        """The grids of a cube file, read again whenever the file changed (NoSpherA2 rewrites fixed names)."""
        k = stamp(path)
        if k not in self._grids:
            self._grids[k] = load_grids(path)
        return self._grids[k]

    def preload(self, path):
        """Read and grid a cube file ahead of add_cube; safe to call from a worker thread (numpy and VTK data only)."""
        r = self._load(path)
        self._ahead.add(stamp(path))
        return r

    def unread(self, paths):
        """Cubes read ahead that will not be drawn after all: their memory is given back."""
        gone = set(map(str, paths)) - {str(p) for o in self.objs.values() for p in (o.get("path"), *o.get("maps", ())) if p}
        self._ahead = {k for k in self._ahead if k[0] not in gone}
        for k in [k for k in self._grids if k[0] in gone]:
            del self._grids[k]

    def cached(self, path):
        return stamp(path) in self._grids

    def fits(self, key):
        """False when a cube brings a different number of atoms than the structure (its file or its displayed
        atoms) has: it was made for another molecule. For a protein or nucleic acid the atoms' places decide."""
        o, s = self.objs[key], self.structure
        n = o.get("natoms")
        if n and s is not None and s.bio is not None:
            return self.same_place(key)
        return not n or s is None or n in (len(s.z), len(self.crystal.labels) if self.origin is not None else len(s.z))

    def stale(self, key):
        """True when the file a cube or a surface was drawn from has changed since."""
        o = self.objs[key]
        if o["kind"] not in ("cube", "surface") or o.get("stamp") is None:
            return False
        try:
            if o["kind"] == "surface":
                return not surface_stamps(o["path"]) <= o["stamp"]
            # a colouring cube is current while the grid read for its file as it is now is the one drawn from
            return stamp(o["path"]) != o["stamp"] or any(self._grids.get(stamp(p), (None,) * 3)[2] is not g
                                                         for p, g in o["maps"].items())
        except OSError:  # deleted meanwhile: keep what is drawn
            return False

    def _release(self):
        """Forget grids no object shows: the objects hold their own, a removed cube's memory goes with it."""
        used = {str(p) for o in self.objs.values() for p in (o.get("path"), *o.get("maps", ())) if p}
        self._ahead = {k for k in self._ahead if k[0] not in used} if self.objs else set()
        for k in [k for k in self._grids if k[0] not in used and k not in self._ahead]:
            del self._grids[k]

    def add_cube(self, key, path, colour_by=None, iso=None, layers=None, **first):
        """Isosurfaces of a cube: a file path, or an already-read Cube (then `key` stands for the file name). layers:
        partial layers (scene_style.LAYER), one surface each, where one would do; `first`: fields of the first one."""
        ls = partials(layers, first)
        colour_by, iso = colour_by or ls[0].get("colour_by"), ls[0].pop("iso", iso)
        if isinstance(path, Cube):
            c, g, fine = load_grids(path)
            path, st = key, None
        else:
            (c, g, fine), st = self._load(path), stamp(path)
        v = c.values
        fit = not self.objs
        if self.structure is None:
            self.set_structure(Structure(c.atoms_z, c.atoms_xyz, source=Path(path)))
        kind, iso0, title = preset(path, fine.field_data["fourier"][0])
        custom, top = looks.data_preset(kind) if kind not in PRESETS else {}, iso_cap(kind)  # a kind named in looks.py
        a = np.abs(v)
        signed = bool(v.min() < 0 < v.max())
        if signed:
            lim = float(np.percentile(a[a > 0], 99.5))  # the slice keeps colour where the surfaces are drawn
            slim, slog = (-lim, lim), False
        else:  # one-signed data (densities) spans decades: log colours
            pos = a[a > 0]
            hi = float(np.percentile(pos, 99.5)) if pos.size else 1.0
            slim, slog = (max(float(np.percentile(pos, 5)) if pos.size else 1e-6, hi * 1e-4), hi), True
        pair = {"nci": ("rdg", "signed_rho"), "igmh": ("_IGMH_inter", "_IGMH_signed_rho")}.get(kind)  # the cube that colours the surface
        sib = Path(path).with_name(re.sub(*pair, Path(path).name)) if pair else None
        if colour_by is None and sib is not None and sib.exists():
            colour_by = sib
        if iso is None:
            iso = MAPPED_ISO if colour_by and kind == "rho" else iso0
        level = 3 * float(v.std()) if kind == "fourier" else iso0  # above the noise of this map: 3 sigma
        thr = 0.02 * max(abs(slim[0]), abs(slim[1])) if signed else slim[0]
        self._new(key, fit, kind="cube", path=str(path), stamp=st, natoms=len(c.atoms_z), atoms=Structure(c.atoms_z, c.atoms_xyz), grid=g, fine=fine, preset=kind, title=title,
                  iso0=level, slim0=slim, slog0=slog, signed=signed, box=self._data_box(fine if fine.n_points <= BIG else g, thr), maps={}, active=0,
                  layers=[new_layer(id=n, iso=max(min(level if iso == iso0 else iso, top * float(a.max())), 10.0**LO), pm=bool(v.min() < 0) and kind != "nci")
                          | custom | {**l, "colour_by": None} for n, l in enumerate(ls)])
        for n, by in enumerate([colour_by, *(l.get("colour_by") for l in ls[1:])]):
            if by:  # part of adding it: not a step to undo; an isovalue asked for is not swapped for the customary one
                own = {"iso": self.objs[key].layer(n)["iso"]} if n == 0 or "iso" in ls[n] else {}
                self._apply(key, n, colour_by=str(by), **own)
        o = self.objs[key]
        o["drawn"] = deepcopy(o["layers"])  # as asked for, before the user's changes (carry_layers)
        o["drawn"][0]["iso"] = iso  # not cut to this map's own values
        self._release()

    @staticmethod
    def _data_box(g, thr):
        """Bounds (x0,x1,y0,y1,z0,z1) of the region where |value| > thr: the slice stays on the data."""
        p = g.points[np.abs(g["values"]) > thr]
        if not len(p):
            return g.bounds
        lo, hi = p.min(0) - 0.5, p.max(0) + 0.5
        return tuple(np.ravel([lo, hi], order="F"))

    def add_surface(self, key, obj_path, values=None, title="", mesh=None, cmap=None, clim=None, layers=None, **first):
        """An .obj mesh (`mesh`: the file already read with scene_io.read_obj, e.g. in a worker thread). Per-face values
        are coloured with `cmap` over `clim` (default: the diverging map, symmetric about 0). layers, first: as add_cube."""
        ls = partials(layers, first)
        if bad := [l["colour_by"] for l in ls if l.get("colour_by") not in (None, "own")]:
            raise ValueError(f"a surface mesh is coloured by its own values, not by {bad[0]}")
        m = read_obj(obj_path) if mesh is None else mesh.copy()  # NoSpherA2 writes .obj in bohr: no scaling
        if values is not None:
            m.cell_data["values"] = np.asarray(values, float)[: m.n_cells]
            # drawn from the corners, as read_obj blends colours: face by face, a quantity that changes sign from one
            # triangle to the next (sign(λ₂)ρ on an NCI surface) is a checkerboard
            m.point_data["values"] = m.cell_data_to_point_data()["values"]
        # the customary colours of d_norm, shape index and curvedness, unless the caller chose
        custom = looks.surface_preset(title) if values is not None and cmap is None and clim is None else {}
        self._new(key, kind="surface", path=str(obj_path), mesh=m, title=title or _prop(obj_path),
                  has_values=values is not None, maps={}, active=0,
                  layers=[new_layer("surf", id=n, colour_by="own", cmap=cmap, clim=clim and list(clim)) | custom | l
                          for n, l in enumerate(ls)])
        self.objs[key].update(stamp=surface_stamps(obj_path), drawn=deepcopy(self.objs[key]["layers"]))

    def add_vectors(self, key, xyz_bohr, vectors, title=""):
        """Arrows (e.g. atomic dipoles) from xyz (bohr; None: the shown structure's atoms in file order, every copy of
        a crystal's atom takes its vector), scaled so the longest is ARROW bohr; the legend gives the scale."""
        v = np.asarray(vectors, float).reshape(-1, 3)
        if xyz_bohr is None:
            s, n = self.structure, len(v)
            if s is not None and self.origin is not None and len(self.crystal.labels) == n:
                xyz, v = np.asarray(s.xyz, float), v[self.origin.atom]
            elif s is not None and len(s.z) == n:
                xyz = np.asarray(s.xyz, float)
            else:
                return self.notice.emit("warning", f"These {n} arrows belong to another structure: they are not drawn.")
        else:
            xyz = np.asarray(xyz_bohr, float).reshape(-1, 3)
        big = float(np.linalg.norm(v, axis=1).max()) if len(v) else 0.0
        self._new(key, fit=False, kind="vectors", xyz=xyz, vec=v, title=title, scale=ARROW / big if big else 1.0, opacity=1.0)

    def add_electrons(self, key, electrons, coupled=(), title="", spot=0.2):
        """An arrangement of electrons ({"spin", "xyz" bohr}): α and β ones closer than `spot` bohr become one marker, a
        line joins the markers of the pairs (i, j) in `coupled`. The molecule turns thin and see-through around them."""
        xyz = np.array([e["xyz"] for e in electrons], float).reshape(-1, 3)
        mark, at, kinds = {}, [], []
        beta = [i for i, e in enumerate(electrons) if e["spin"] < 0]
        for i, e in enumerate(electrons):
            if e["spin"] > 0:
                j = min(beta, key=lambda j: np.linalg.norm(xyz[i] - xyz[j]), default=None)
                both = j is not None and np.linalg.norm(xyz[i] - xyz[j]) < spot
                mark[i] = len(at)
                if both:
                    beta.remove(j)
                    mark[j] = len(at)
                at.append((xyz[i] + xyz[j]) / 2 if both else xyz[i])
                kinds.append("both" if both else "alpha")
        for j in beta:
            mark[j] = len(at)
            at.append(xyz[j])
            kinds.append("beta")
        pairs = sorted({tuple(sorted((mark[i], mark[j]))) for i, j in coupled if i in mark and j in mark and mark[i] != mark[j]})
        self._new(key, fit=False, kind="electrons", xyz=np.array(at, float).reshape(-1, 3), kinds=kinds, pairs=np.array(pairs, int).reshape(-1, 2),
                  title=title, opacity=0.85)

    def add_points(self, key, xyz_bohr, kinds, labels=None, nuclear=False, path=None, cps=None, paths=True):
        """Critical points (from the log at `path`); nuclear ones (on the atoms) only when asked for. cps: one row per
        point (read_topology_json), shown on the card a click on the point opens. paths: draw their traced bond paths."""
        p = pv.PolyData(np.asarray(xyz_bohr, float).reshape(-1, 3))
        self._new(key, kind="points", mesh=p, kinds=list(kinds), labels=labels, opacity=1.0, nuclear=nuclear,
                  path=path and str(path), cps=cps if cps and len(cps) == p.n_points else None, paths=paths)

    # ---- critical point picking -----------------------------------------------------------------------------------
    def _cp_at(self, p):
        """(key, index) of the shown critical point whose sphere holds world point p (bohr), else None."""
        r, best = CP_SIZE * CP_THIN * self.bond_scale, None
        for k, o in self.objs.items():
            if o["kind"] != "points" or not o["visible"] or not o["mesh"].n_points:
                continue
            d = np.linalg.norm(o["mesh"].points - np.asarray(p, float), axis=1)
            d[[x == "nuclear" and not o["nuclear"] for x in o["kinds"]]] = np.inf
            i = int(np.argmin(d))
            if d[i] <= 1.2 * r + 0.05 and (best is None or d[i] < best[0]):
                best = (d[i], k, i)
        return best and best[1:]

    def _pick_cp(self, x, y):
        """World position (bohr) of a click on a critical-point sphere, else None."""
        acts = [a for n, a in self.pl.actors.items() if n.endswith(":pts")]
        if not acts:
            return None
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0005)
        picker.PickFromListOn()
        for a in acts:
            a.SetPickable(True)  # drawn unpickable: a probe or surface click goes through them
            picker.AddPickList(a)
        try:
            return picker.GetPickPosition() if picker.Pick(x, y, 0, self.pl.renderer) else None
        finally:
            for a in acts:
                a.SetPickable(False)

    def click_point(self, p):
        """A click at world point p (bohr): the critical point there gets its card; False when there is none."""
        hit = self._cp_at(p)
        if hit:
            self.pick_point(*hit)
        return bool(hit)

    def point_row(self, key, i):
        """Everything known about point i of `key`: its row (when given to add_points), else kind and position."""
        o = self.objs[key]
        return {**(o["cps"][i] if o.get("cps") else {}), "kind": o["kinds"][i], "xyz": [float(v) for v in o["mesh"].points[i]]}

    def pick_point(self, key=None, i=-1):
        """Point i of `key` marked and its values shown on a card in the view (pointPicked carries them); no key
        takes the mark and card away."""
        old, self._cp_pick = self._cp_pick, (key, i) if key in self.objs else None
        if old and old[0] in self.objs:
            self._clear(old[0], self.objs[old[0]], parts=("pick", "card"))
        if self._cp_pick:
            self._draw_cp_pick(key, self.objs[key])
            self.pointPicked.emit(self.point_row(key, i))
        self.pl.render()

    def mark_point(self, xyz):
        """A result table chose the point at xyz (bohr): the shown critical point there is picked, if there is one."""
        hit = self._cp_at(xyz)
        if hit and hit != self._cp_pick:
            self.pick_point(*hit)

    def _draw_cp_pick(self, key, o):
        i = self._cp_pick[1]
        if not o["visible"] or (o["kinds"][i] == "nuclear" and not o["nuclear"]):
            return
        r = CP_SIZE * CP_THIN * self.bond_scale
        self._mesh(key, "pick", pv.Sphere(radius=1.7 * r, center=o["mesh"].points[i]), color=self.theme["select"], opacity=0.4,
                   pickable=False, **self._material())
        lab = self.crystal.labels if self.origin is not None else self.structure.labels if self.structure is not None else []
        o["actors"].add(f"{key}:card")
        text = cp_card(self.point_row(key, i), lambda j: lab[j] if 0 <= j < len(lab) else f"#{j + 1}")
        a = self.pl.add_text(text.replace("|", "∣"),  # U+2223: VTK starts a new column at a plain |
                             position="upper_right", font_size=self._pt(10), color="white", name=f"{key}:card")
        t = a.GetTextProperty()
        t.SetBackgroundColor(pv.Color(self.theme["cp_chip"]).float_rgb)  # the legend's chip: one look for both
        t.SetBackgroundOpacity(0.9)
        if self.theme["font"]:  # VTK's own font has no ρ or ∇
            t.SetFontFamily(vtk.VTK_FONT_FILE)
            t.SetFontFile(self.theme["font"])

    def remove(self, key, release=True):
        o = self.objs.pop(key, None)
        if o is None:
            return
        self.undo.clear()  # its steps have nothing to act on
        self._clear(key, o)
        if self._cp_pick and self._cp_pick[0] == key:
            self._cp_pick = None
        if release:
            self._release()
        if o["kind"] in ("points", "electrons", "vectors"):
            self._cp_follow()  # back to the chosen style
            for k, x in self.objs.items():  # the legend is one for all: the points still shown bring theirs back
                if x["kind"] == "points" and x["visible"]:
                    self._draw(k)
        if self.sel == key:
            self.select(next((k for k, x in reversed(self.objs.items()) if x["visible"]), ""))
        self.objectsChanged.emit()
        self.pl.render()

    def set_visible(self, key, on):
        self.objs[key]["visible"] = bool(on)
        if not on and self._cp_pick and self._cp_pick[0] == key:  # hidden: its card goes and does not come back
            self._cp_pick = None
        self._draw(key)
        if not on and self.sel == key:  # the Display tab never adjusts something hidden
            self.select(next((k for k, o in reversed(self.objs.items()) if o["visible"]), ""))
        elif on:
            self.select(key)
        self.objectsChanged.emit()
        self.pl.render()

    def select(self, key):
        self.sel = key if key in self.objs else ""
        self._sync()
        self.selectionChanged.emit(self.sel)

    def _drop(self, o, names):
        """Object o's actors `names` taken out of the renderer. Not pl.remove_actor: that lists every actor of the
        scene anew for each name, which made a redraw of many objects quadratic."""
        acts = self.pl.actors if names else {}
        for n in names:
            if n in acts:
                self.pl.renderer.RemoveActor(acts[n])
            o["actors"].discard(n)
            self._outlines.pop(n, None)
            self._trees.pop(n, None)
            self._light.pop(n, None)

    def _clear(self, key, o, parts=None):
        self._drop(o, [n for n in o["actors"] if parts is None or part_of(n)[0] in parts])
        for n in [n for n in self.bars if n.startswith(key + ":") and (parts is None or part_of(n)[0] in parts)]:
            self._bar(n, None)
        if parts is None or "widget" in parts:
            if o["widget"] is not None:
                o["widget"].Off()
                self.pl.widgets.plane_widgets.remove(o["widget"])
                o["widget"] = None
            o.pop("held", None)
            self.pl.renderer.SetUseDepthPeeling(True)  # taken away while held: see _light_drag
        if parts is None and o.get("kind") == "points":
            self.pl.remove_legend(render=False)

    def _mesh(self, key, part, mesh, **kw):
        name = f"{key}:{part}"
        fresh = name not in self.objs[key]["actors"]  # none of that name to replace: add_mesh need not look for it
        self.objs[key]["actors"].add(name)
        a = self.pl.add_mesh(mesh, name=None if fresh else name, reset_camera=False, render=False, **kw)
        a.name = name
        kind, i = part_of(name)
        if kind in SURFACES:
            l = self.objs[key].layer(i) or {}
            self._apply_clip(a, l.get("clip", True))
            self._dress(key, name, a, l)  # outline, faces (scene_looks)
        return a

    def _draw(self, key):
        o = self.objs[key]
        try:
            self._draw_object(key, o)
        except Exception:  # nothing half drawn stays; the caller says what failed
            self._clear(key, o)
            raise

    def _draw_object(self, key, o):
        self._clear(key, o)
        if not o["visible"]:
            pass
        elif o["kind"] in ("cube", "surface"):
            self._draw_layers(key, o)
        elif o["kind"] == "vectors":
            self._draw_vectors(key, o)
        elif o["kind"] == "electrons":
            self._draw_electrons(key, o)
        elif o["kind"] == "framework":
            self._draw_framework(key, o)
        else:
            self._draw_points(key, o)
        if o["kind"] in ("points", "electrons", "vectors"):
            self._cp_follow()

    def _draw_vectors(self, key, o):
        p = pv.PolyData(o["xyz"])
        p["vec"] = o["vec"] * o["scale"]
        arrow = pv.Arrow(tip_length=0.3, tip_radius=0.12, shaft_radius=0.045)
        self._mesh(key, "arrows", p.glyph(orient="vec", scale="vec", factor=1.0, geom=arrow), color=self.theme["arrow"],
                   opacity=o["opacity"], pickable=False, **self._material())
        name, _, unit = o["title"].partition(" / ")
        big = float(np.linalg.norm(o["vec"], axis=1).max()) if len(o["vec"]) else 0.0
        o["actors"].add(f"{key}:legend")
        self.pl.add_text(f"{name or 'Arrows'}: longest {big:.3g} {unit}".strip(), position="lower_left",
                         font_size=self._pt(10), color=self._fg(), name=f"{key}:legend")

    def _draw_electrons(self, key, o):
        r = CP_SIZE * CP_THIN * self.bond_scale  # wider than the thin atoms: an electron on a proton stays visible
        m = pv.PolyData(o["xyz"])
        m["rgb"] = np.array([pv.Color(self.theme["electron"][k]).int_rgb for k in o["kinds"]], np.uint8).reshape(-1, 3)
        ball = pv.Sphere(radius=r, theta_resolution=20, phi_resolution=20)
        self._mesh(key, "electrons", m.glyph(orient=False, scale=False, geom=ball), scalars="rgb", rgb=True, opacity=o["opacity"],
                   pickable=False, **self._material())
        if len(o["pairs"]):
            n = len(o["pairs"])
            seg = pv.PolyData(o["xyz"][o["pairs"]].reshape(-1, 3), lines=np.column_stack([np.full(n, 2), 2 * np.arange(n), 2 * np.arange(n) + 1]).ravel())
            self._mesh(key, "pairs", seg.tube(radius=0.2 * r, n_sides=12), color=self._fg(), pickable=False, **self._material())
        o["actors"].add(f"{key}:legend")
        names = {"alpha": "red: α electron", "beta": "blue: β electron", "both": "violet: one α and one β"}
        text = ", ".join(v for k, v in names.items() if k in o["kinds"]) + ("; line: always opposite spins" if len(o["pairs"]) else "")
        self.pl.add_text(f"{o['title']}\n{text}".strip(), position="lower_left", font_size=self._pt(10), color=self._fg(),
                         font_file=self.theme["font"] or None, name=f"{key}:legend")  # VTK's own font has no α

    def _draw_points(self, key, o):
        curves = [p["points"] for p in self._bond_paths(o)] if o["paths"] else []
        if curves:
            fg = pv.Color(self._fg())
            self._mesh(key, "paths", lines_mesh(np.concatenate([segments(c) for c in curves])).tube(
                radius=0.45 * CP_THIN * self.bond_scale, n_sides=10), pickable=False, lighting=False,
                color="black" if sum(fg.int_rgb) < 384 else fg)
        keep = np.array([k != "nuclear" or o["nuclear"] for k in o["kinds"]], bool)
        if not keep.any():
            return
        m = pv.PolyData(o["mesh"].points[keep])
        m["rgb"] = np.array([pv.Color(self.theme["cp"].get(k, "#ff00ff")).int_rgb for k in np.asarray(o["kinds"])[keep]],
                            np.uint8).reshape(-1, 3)
        sphere = pv.Sphere(radius=CP_SIZE * CP_THIN * self.bond_scale, theta_resolution=16, phi_resolution=16)
        self._mesh(key, "pts", m.glyph(orient=False, scale=False, geom=sphere), scalars="rgb", rgb=True,
                   opacity=o["opacity"], pickable=False, **self._material())
        if o["labels"]:
            o["actors"].add(f"{key}:lab-labels")
            self.pl.add_point_labels(m.points, [l for l, k in zip(o["labels"], keep) if k], name=f"{key}:lab",
                                     font_size=self._pt(10), text_color=self._fg(), shape=None, show_points=False,
                                     always_visible=True, reset_camera=False, render=False)
        kinds = [k for k in CP_NAMES if k in np.asarray(o["kinds"])[keep]]
        leg = self.pl.add_legend([[CP_NAMES[k], self.theme["cp"][k]] for k in kinds], bcolor=self.theme["cp_chip"], border=False,
                                 face="circle", size=_legend_size((self.width(), self.height()), len(kinds)), loc="upper left")
        leg.SetBackgroundOpacity(0.9)
        leg.GetEntryTextProperty().BoldOn()
        self._fit_legend()
        if self._cp_pick and self._cp_pick[0] == key:  # redrawn (size, nuclear on/off): the picked point keeps its card
            self._draw_cp_pick(key, o)

    @staticmethod
    def _bond_paths(o):
        """The bond paths of a points object whose curve is known."""
        return [c["bond_path"] for c in o.get("cps") or [] if (c.get("bond_path") or {}).get("points")]

    def _fit_legend(self):
        """The critical-point legend at its size in pixels in the view as large as it is now (resizeEvent)."""
        leg = self.pl.legend
        if leg is not None:
            size = _legend_size((self.width(), self.height()), leg.GetNumberOfEntries())
            x, y, size = map_loc_to_pos("upper left", size, border=0.05)  # as add_legend places it
            leg.SetPosition(x, 1 - size[1] - 48 / max(self.height(), 1))  # 48 px down: under the quick toggles of this corner
            leg.SetPosition2(*size)

    def _draw_layers(self, key, o, only=None):
        if only is None and "lobes" in o:  # a removed layer's surfaces are not kept
            o["lobes"] = {k: c for k, c in o["lobes"].items() if o.layer(k[0]) is not None}
        for l in o["layers"]:
            if not l["visible"] or only is not None and l is not only:
                continue
            if l["type"] != "slice":
                self._draw_layer(key, o, l)
                continue
            self._draw_slice(key)
            if l["handle"] and o["widget"] is None and self.pl.iren is not None:
                free = l["axis"] == "free"
                o["widget"] = self.pl.add_plane_widget(
                    lambda n, p, key=key: self._drag(key, n, p), normal=l["normal"], origin=l["origin"],
                    bounds=o["box"], factor=1.0, assign_to_axis=None if free else l["axis"], normal_rotation=free,
                    interaction_event="always", outline_opacity=0.15, color=self.theme["plane"], test_callback=False)
                self._light_drag(o["widget"], lambda key=key: self._dropped(key))
                for p in (o["widget"].GetPlaneProperty(), o["widget"].GetSelectedPlaneProperty()):
                    p.SetOpacity(0)  # drawn during a drag, right on top of the map

    def _redraw_layer(self, key, o, l):
        """Layer l alone drawn again: the object's other layers keep their actors (no second contouring)."""
        mine = lambda n: n.startswith(key + ":") and part_of(n)[0] in SURFACES and part_of(n)[1] == l["id"]
        try:
            if l["type"] == "slice":  # one at most, its actors carry no id
                self._clear(key, o, ("slice", "lines", "widget"))
            self._drop(o, list(filter(mine, o["actors"])))
            for n in filter(mine, list(self.bars)):
                self._bar(n, None)
            if o["visible"]:
                self._draw_layers(key, o, only=l)
        except Exception:  # as _draw: nothing half drawn stays
            self._clear(key, o)
            raise

    def _restyle(self, key, o, l, fields):
        """Opacity, colours, style, range and visibility of surface layer l put on the actors it has, which stay the
        same objects (nothing is contoured). False when it has none and should: then it is drawn."""
        if l.get("centre") is not None and fields & {"clim", "symmetric"}:
            return False  # a pinned colour scale is made for its range: drawn again
        sfx, shown = f"#{l['id']}" if l["id"] else "", self.pl.actors
        acts = [(part, shown[n]) for part in SURFACES if (n := f"{key}:{part}{sfx}") in o["actors"] and n in shown]
        if not acts:
            return not (l["visible"] and o["visible"])
        surf = l["type"] == "surf"
        mapped = bool(l["colour_by"] and o["has_values"]) if surf else l["colour_by"] in o["maps"]
        kw = self._layer_kw(o, l)
        for part, a in acts:
            a.SetVisibility(l["visible"])
            for k, v in kw.items():  # what add_mesh would have set on the actor's property
                if hasattr(a.prop, k):
                    setattr(a.prop, k, v)
            if not mapped and not surf:
                a.prop.color = l["colours"][part] or self.theme["lobe_pos" if part == "+" else "lobe_neg"]
        if mapped and fields & {"clim", "symmetric"}:
            acts[0][1].mapper.Update()  # the pipeline's output: the values the automatic range is taken from
            clim = self._clim(o, l, acts[0][1].mapper.dataset["values" if surf else "mapped"])
            for _, a in acts:
                a.mapper.scalar_range = a.mapper.lookup_table.scalar_range = clim
        bar = f"{key}:{'surf' if surf else '+'}{sfx}"  # where _draw_layer puts it
        if mapped and l["visible"] != (bar in self.bars):
            self._bar(bar, acts[-1][1] if l["visible"] else None, self.bar_title(o, l))
        self._restyled(key, o, l, acts, fields)
        return True

    def _layer_kw(self, o, l):
        """What add_mesh gets for every surface of layer l: material, opacity, solid / mesh / dots."""
        return dict(self._material(l.get("material")), opacity=self._opacity(l),
                    style={"mesh": "wireframe", "dots": "points"}.get(l["style"], "surface"))

    def _cmap(self, l, auto, clim=None):
        """Layer l's colour scale; with its range `clim` and a centre inside it, the middle colour pinned there."""
        c = l.get("centre")
        if clim is not None and c is not None and clim[0] < c < clim[1]:
            return looks.pinned(l["cmap"] or self.theme[auto], clim[0], clim[1], c, l["reversed"])
        return colormap(l["cmap"] or self.theme[auto], l["reversed"])

    @staticmethod
    def bar_title(o, l):
        """The title, in atomic units, of the colour bar of layer l."""
        if l["type"] != "iso" or not l["colour_by"]:
            return o["title"]
        cf = o["maps"].get(l["colour_by"])
        return preset(l["colour_by"], cf is not None and cf.field_data["fourier"][0])[2]

    def bar_factor(self, o, l):
        """What the numbers of layer l's colour bar are times the data's (the unit theme["bar"] chooses)."""
        return looks.bar_unit(self.bar_title(o, l), self.theme["bar"])[0]

    def iso_factor(self, o):
        """What the isovalues of o's map are shown times: 1 but for a density shown in e/Å³."""
        return ANGSTROM**3 if "e/bohr³" in o["title"] and self.theme["bar"]["density"] == "A" else 1.0

    def iso_text(self, o, iso, digits=3):
        """An isovalue of o's map in the unit of the isovalue box; without a unit it is in atomic units."""
        f = self.iso_factor(o)
        return f"{f * iso:.{digits}g}" + (" e/Å³" if f != 1.0 or "e/Å³" in o["title"] else "")

    @staticmethod
    def _clim(o, l, v):
        if l["clim"]:
            return tuple(l["clim"])
        if l["type"] == "iso" and o["preset"] == "nci":
            return -NCI_LIM, NCI_LIM
        return _symmetric(v) if l["symmetric"] else (float(np.nanmin(v)), float(np.nanmax(v)))

    contoured, sampled = staticmethod(contoured), staticmethod(sampled)

    def _meet(self, name, mesh, p, q):
        """(where from 0 to 1, point id, cell id) the line from p to q first meets the heavy mesh of actor `name`, else
        None. The ids are -1 on a cube's surface, which is found in the cube."""
        o, (part, i) = self.objs.get(name.rsplit(":", 1)[0]), part_of(name)
        c = o and part in ("+", "-") and o["preset"] != "nci" and o.get("lobes", {}).get((i, 1 if part == "+" else -1))
        if c:  # not of an RDG: parts of that surface are cut away
            t = crossing(c[0], c[2][0], p, q)
            return t if t is None else (t, -1, -1)
        kept = self._trees.get(name)
        if kept is None or kept[0] is not mesh:
            f = vtk.vtkStaticCellLocator()
            f.SetDataSet(mesh)
            f.BuildLocator()
            kept = self._trees[name] = (mesh, f)
        t, sub, cell, x, pc = vtk.mutable(0.0), vtk.mutable(0), vtk.mutable(0), [0.0] * 3, [0.0] * 3
        if not kept[1].IntersectWithLine(p, q, 0.0, t, x, pc, sub, cell):
            return None
        ids = vtk.vtkIdList()
        mesh.GetCellPoints(int(cell), ids)
        ids = [ids.GetId(k) for k in range(ids.GetNumberOfIds())]
        return float(t), min(ids, key=lambda k: np.linalg.norm(np.subtract(mesh.GetPoint(k), x))), int(cell)

    def _lobe(self, o, l, g, sign):
        """Layer l's surface at sign * its isovalue on grid g, with the values it is coloured by ("mapped"). Kept on
        the object until what it is made from changes: a redraw for another look, theme or picture size, or an undo,
        contours nothing."""
        by = l["colour_by"]
        cf = o["maps"].get(by)
        smooth = bool(l["smooth"] or l["smooth"] is None and g.field_data["h"][0] > 1.5 * FINE and g.n_points <= BIG) and not self._coarse
        made, kept = (sign * l["iso"], smooth, by), o.setdefault("lobes", {})
        c = kept.get((l["id"], sign))
        if c is not None and c[0] is g and c[1] is cf and c[2] == made:
            return c[3]
        m = contoured(g, sign * l["iso"])
        if not m.n_points and sign > 0 and not self._coarse:
            low, high = o["grid"].get_data_range("values")
            if not (l["pm"] and low <= -l["iso"] <= high):
                self.notice.emit("info", f"No surface at isovalue {self.iso_text(o, l['iso'], 4)}: the values of {Path(o['path']).name} go from "
                                         f"{self.iso_text(o, low, 4)} to {self.iso_text(o, high, 4)}.")
        if m.n_points and smooth:  # too big to refine: smooth the mesh instead (does not shrink it)
            m = m.smooth_taubin(n_iter=20, pass_band=0.05, normalize_coordinates=True)
        if m.n_points and cf is not None:
            if by in m.point_data:  # on the cube's own frame: contoured along with it
                m["mapped"] = m[by]
            else:  # another grid: sample it at the surface (refined, so colours stay smooth)
                q = m.sample(cf, pass_point_data=False)
                m["mapped"] = np.where(q["vtkValidPointMask"] > 0, q["values"], np.nan)
            if o["preset"] == "nci":  # NCIPLOT's density cut: the covalent part of the RDG surface is not an interaction
                m["abs"] = np.abs(np.nan_to_num(m["mapped"], nan=1.0))
                m = m.clip_scalar(scalars="abs", invert=True, value=NCI_CUT)
                if m.n_points:  # nor is the density's far tail, where the RDG is numerical noise: a shell of specks
                    m = m.clip_scalar(scalars="abs", invert=False, value=NCI_LOW)
                if m.n_cells:  # and what the cuts leave of the surface around the bonds: slivers
                    c = m.connectivity()
                    area = np.bincount(c.cell_data["RegionId"], weights=c.compute_cell_sizes(length=False, volume=False).cell_data["Area"])
                    m = c.remove_cells(area[c.cell_data["RegionId"]] < NCI_SPECK)
                if not m.n_cells and not self._coarse:  # a molecule on its own: say why nothing is drawn
                    self.notice.emit("info", f"No non-covalent contact shows at RDG = {l['iso']:g}: the surface lies only where the "
                                             f"density is above {NCI_CUT} or below {NCI_LOW} e/bohr³, or in specks.")
        kept[(l["id"], sign)] = (g, cf, made, m)
        return m

    def _draw_layer(self, key, o, l):
        """The surfaces of one layer. The first layer's actors are key:+, key:- (a mesh: key:surf); a later layer's
        carry its id, key:+#2."""
        sfx, kw, by = f"#{l['id']}" if l["id"] else "", self._layer_kw(o, l), l["colour_by"]
        if l["type"] == "surf":
            m = o["mesh"]
            if by and o["has_values"]:
                clim = self._clim(o, l, m["values"])
                a = self._mesh(key, "surf" + sfx, m, scalars="values", cmap=self._cmap(l, "cmap_diverging", clim),
                               clim=clim, show_scalar_bar=False, **kw)
                self._bar(f"{key}:surf{sfx}", a, o["title"])
            elif by and "rgb" in m.point_data:
                self._mesh(key, "surf" + sfx, m, scalars="rgb", rgb=True, **kw)
            else:  # "Colour by: None", or nothing to colour by: the bare shape
                self._mesh(key, "surf" + sfx, m, color=self.theme["surface_plain"], **kw)
            return
        # the coarse grid while the iso slider is dragged, and for a big potential: smooth, but folded without end around a ribosome
        g = o["grid"] if self._coarse or o["preset"] == "esp" and o["fine"].n_points > BIG else o["fine"]
        cf = o["maps"].get(by)
        clim = None  # shared by both lobes, from the first one drawn
        for sign, part in ((1, "+"), (-1, "-")):
            if sign < 0 and not l["pm"]:
                continue
            m = self._lobe(o, l, g, sign)
            if not m.n_cells:
                continue
            if cf is None:
                self._mesh(key, part + sfx, m, color=l["colours"][part] or self.theme["lobe_pos" if sign > 0 else "lobe_neg"], **kw)
                continue
            nci = o["preset"] == "nci"
            clim = clim or self._clim(o, l, m["mapped"])
            a = self._mesh(key, part + sfx, m, scalars="mapped", cmap=self._cmap(l, "cmap_nci" if nci else "cmap_diverging", clim),
                           clim=clim, nan_color=self.theme["nan"], show_scalar_bar=False, **kw)
            self._bar(f"{key}:+{sfx}", a, self.bar_title(o, l))

    def _drag(self, key, normal, origin):
        """The plane while its handle is dragged: a thinned-out cube is cut and handed to the actor already shown; no
        contour lines, no new actors. _dropped draws it in full afterwards."""
        o = self.objs[key]
        l = o.layer(field="axis")
        o.setdefault("held", (l["normal"], l["origin"]))  # where the drag began
        l["normal"], l["origin"] = tuple(normal), tuple(origin)
        a = self.pl.actors.get(f"{key}:slice")
        if a is None:  # the plane was outside the data
            return self._draw_slice(key)
        if "thin" not in o:
            o["thin"] = thin(o["fine"] if o["fine"].n_points <= BIG else o["grid"], o["box"])
        s = cut(o["thin"], normal, origin)
        a.SetVisibility(s.n_points > 0)
        if s.n_points:
            if o["slog0"] if l["slog"] is None else l["slog"]:
                s["values"] = np.maximum(s["values"], (l["slim"] or o["slim0"])[0])
            s.set_active_scalars("values")
            a.mapper.dataset = s
        if lines := self.pl.actors.get(f"{key}:lines"):
            lines.SetVisibility(False)

    def _dropped(self, key):
        """The plane's handle let go: its drag is one undo step, and the plane is drawn in full."""
        o = self.objs[key]
        l = o.layer(field="axis")
        now = {k: l[k] for k in ("normal", "origin")}
        l["normal"], l["origin"] = o.pop("held", tuple(now.values()))
        with step(self, f"change of {key}", lambda: self._layer_state(key, ()), lambda s: self._put_layers(key, s)):
            l.update(now)
        self._draw_slice(key)

    def _draw_slice(self, key):
        o = self.objs[key]
        l = o.layer(field="axis")
        self._clear(key, o, ("slice", "lines"))
        at = (tuple(l["normal"]), tuple(l["origin"]), tuple(o["box"]))
        kept = o.get("cut")  # another range or colour scale, or other lines: the same plane
        if kept is None or kept[0] is not o["fine"] or kept[1] != at:
            kept = o["cut"] = (o["fine"], at, trimmed(cut(o["fine"], l["normal"], l["origin"]), o["box"]))
        s = kept[2].copy(deep=False)
        if not s.n_points:
            return
        lo, hi = slim = l["slim"] or o["slim0"]  # the layer's range, else the one found in the data
        slog = o["slog0"] if l["slog"] is None else l["slog"]
        if slog:
            s["raw"] = s["values"].copy()  # what the map has there, for the tooltip
            s["values"] = np.clip(s["values"], lo, None)
            alpha = np.clip(np.linspace(0, 1, 33) * 2.5, 0, 0.92)  # the faint outskirts fade out
        else:
            alpha = np.clip(np.abs(np.linspace(-1, 1, 33)) * 8, 0.0, 0.75)  # translucent where |value| is tiny
        # control points (pyvista takes an array of n_colors as 0-1 but shorter ones as 0-255: keep it short)
        a = self._mesh(key, "slice", s, scalars="values", cmap=self._cmap(l, "cmap_diverging" if o["signed"] else "cmap_sequential"),
                       clim=slim, log_scale=slog, show_scalar_bar=False, pickable=True, lighting=False,
                       opacity=alpha.tolist())
        self._bar(f"{key}:slice", a, o["title"])
        if l["contours"]:
            d, low = l["interval"], lo if slog else 0.0  # a log-coloured map is cut off at lo
            if clog(o, l):  # up to the map's own highest value: a Laplacian rises far above the colour range at a nucleus
                pos = log_levels(d or 2 * 10.0 ** np.floor(np.log10(low or hi / 1000)), np.nanmax(np.abs(s["values"])))
            else:
                d = d or nice(hi / 7)
                pos = np.arange(d, hi + 1e-12, d)
            pos = pos[pos > low * (1 + 1e-6)][:100]
            # crystallographic convention: positive solid, negative dotted: short enough to follow a tight curve, but not
            # finer than a large map can show
            seg = level_lines(s if s.is_all_triangles else s.triangulate(), pos if slog else np.r_[-pos[::-1], pos],
                              max(0.03 * ANGSTROM, s.length / 4000)) if len(pos) else ()
            if len(seg):
                self._mesh(key, "lines", lines_mesh(seg), color=self.theme["contour"],
                           line_width=self.theme["contour_width"] * self._px, pickable=False, lighting=False)

    # ---- scalar bars -----------------------------------------------------------------------------------------
    def _bar(self, name, actor, title=""):
        """Scalar bar `name` for `actor`'s lookup table; actor None removes it. Bars stack from the right edge."""
        if name in self.bars:
            self._bar_src.pop(self.bars[name], None)
            self.pl.remove_actor(self.bars.pop(name), reset_camera=False, render=False)
        if actor is not None:
            b = vtk.vtkScalarBarActor()
            b.SetLookupTable(actor.mapper.lookup_table)
            b.SetTitle(title)
            b.SetBarRatio(0.3)
            b.UnconstrainedFontSizeOn()
            b.SetUseOpacity(False)
            self.bars[name] = b
            self._bar_src[b] = (actor.mapper.lookup_table, title)  # the bar may show them in another unit
            self.pl.add_actor(b, reset_camera=False, render=False, pickable=False)
        self._style_bars()

    def _style_bars(self):
        fg, bar = pv.Color(self._fg()).float_rgb, self.theme["bar"]
        for i, b in enumerate(reversed(list(self.bars.values()))):
            b.SetVisibility(bar["place"] != "hidden" and i < bar["max"])
            b.SetNumberOfLabels(bar["labels"])
            self._dress_bar(b, bar)  # unit, title, number format (scene_looks)
            if bar["place"] == "bottom":  # lying bars stack upwards
                b.SetOrientationToHorizontal()
                b.SetPosition(0.3, 0.02 + 0.12 * i)
                b.SetPosition2(0.4, 0.1)
            else:
                b.SetOrientationToVertical()
                b.SetPosition(0.01 + 0.11 * i if bar["place"] == "left" else 0.89 - 0.11 * i, 0.08)
                b.SetPosition2(0.1, 0.42)
            b.SetVerticalTitleSeparation(self._pt(10))  # the top tick label had touched the title
            fit = 0.1 * max(self.width(), 1) / (0.65 * max(len(b.GetTitle()), 1))  # a title wider than the bar is clipped
            for t, size in ((b.GetTitleTextProperty(), max(9, min(15, fit))), (b.GetLabelTextProperty(), 13)):
                t.SetColor(fg)
                t.SetFontSize(self._pt(size))
                t.ShadowOff()
                t.ItalicOff()
                t.SetBold(t is b.GetTitleTextProperty())
                if self.theme["font"]:
                    t.SetFontFamily(vtk.VTK_FONT_FILE)
                    t.SetFontFile(self.theme["font"])

    # ---- look ------------------------------------------------------------------------------------------------
    def _pt(self, size):
        """A font size in pixels: scaled by the theme, and with an image rendered larger than the view."""
        return round(size * self.theme["font_scale"] * self._px)

    def set_theme(self, **kw):
        """Change entries of the theme (scene_style.THEME) and redraw. An entry that is a dict (cp, bar, material,
        background) takes the keys given and keeps its others."""
        for k, v in kw.items():
            if isinstance(old := self.theme[k], str) and old.startswith("#"):  # KeyError: not a theme entry
                pv.Color(v)  # ValueError: not a colour
        if kw.get("bar", {}).get("place", "right") not in ("right", "left", "bottom", "hidden"):
            raise ValueError(f"the colour bars are placed right, left, bottom or hidden, not {kw['bar']['place']!r}")
        with step(self, "look", lambda: self.theme, self._put_theme, tag("theme", **kw)):
            before = deepcopy(self.theme)
            try:
                for k, v in kw.items():
                    old = self.theme[k]
                    self.theme[k] = {**old, **v} if isinstance(old, dict) else v
                if kw and "look" not in kw and self.theme != before:  # edited by hand: the saved name stays true
                    self.theme["look"] = looks.named(self.theme)
                self._show_theme()
            except Exception:  # an entry the scene cannot be drawn with: the theme from before, so the view still draws
                self.theme.clear()
                self.theme.update(before)
                self._show_theme()
                raise
        self._sync()  # the contour interval's unit
        self.themeChanged.emit()
        self.pl.render()

    def _show_theme(self):
        bottom, top, _ = self._bg()
        self.pl.set_background(bottom, top=top)
        self._redraw_all()
        self._render_state()

    def _put_theme(self, t):
        self.theme.clear()  # in place: the scene objects read from this dict
        self.theme.update(t)
        self.set_theme()

    def apply_preset(self, d):
        """Put on a look (scene_style.look, e.g. one of load_presets): its theme entries, its molecule settings, and
        its layer part on every surface shown. One undo step."""
        d = look(d)
        if d.get("mol", {}).get("style", self.style) not in STYLES:
            raise ValueError(f"a molecule's style is one of {', '.join(STYLES)}, not {d['mol']['style']!r}")
        with step(self, "look", self._look_state, self._put_look):
            before = deepcopy(self._look_state())
            try:
                if d.get("theme"):
                    self.set_theme(**d["theme"])
                self._put_mol(d.get("mol", {}))
                for key, o in self.objs.items() if d.get("layer") else ():
                    for l in dict.get(o, "layers", ()):
                        if l["type"] != "slice":
                            self.edit(key, l["id"], **d["layer"])
            except Exception:  # half a look is none: everything as it was
                self._put_look(before)
                raise

    def _look_state(self):
        """Everything a look can change, as apply_preset's undo step keeps it."""
        return dict(theme=self.theme, mol={k: getattr(self, "labels_on" if k == "labels" else k) for k in MOL},
                    layers={k: self._layer_state(k) for k, o in self.objs.items() if "layers" in o})

    def _put_look(self, s):
        """Only what differs is set and drawn again: undoing a change of opacity builds no molecule."""
        self._put_mol(s["mol"])  # first: a theme is drawn with the molecule as it is
        if s["theme"] != self.theme:
            self._put_theme(s["theme"])
        for k, state in s["layers"].items():
            if state != self._layer_state(k):
                self._put_layers(k, state)

    def _put_mol(self, mol):
        """Molecule settings (scene_style.MOL) set together: the structure is built once, and not at all for none new."""
        new = {a: v for k, v in mol.items() if getattr(self, a := "labels_on" if k == "labels" else k) != v}
        for a, v in new.items():
            setattr(self, a, v)
        if new:
            self._redraw_atoms()

    def set_background(self, mode):
        self.bg = mode
        bottom, top, _ = self._bg()
        self.pl.set_background(bottom, top=top)
        self._draw_structure()
        for k, o in self.objs.items():
            if o["kind"] in ("points", "vectors", "framework", "electrons"):  # their labels take the background's text colour
                self._draw(k)
        self._style_bars()
        self.pl.render()

    def load(self, path):
        """Kept from CubeViewer: clear the scene and show one cube with its own atoms."""
        for k in list(self.objs):
            self.remove(k)
        self.structure = None
        self.add_cube(Path(path).name, path)

    # ---- property panel --------------------------------------------------------------------------------------
    def _build_controls(self):
        c = self.controls = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(c)
        self.c_title = QtWidgets.QLabel()
        self.c_title.setStyleSheet("font-weight: bold")
        self.c_iso = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=0, maximum=STEPS)
        self.c_iso_box = QtWidgets.QLineEdit(maximumWidth=80)
        v = DecimalValidator(10.0**LO, 10.0**HI, 8)
        v.fixup = lambda _: self._iso_shown()  # nothing, or out of range: the value in use again
        self.c_iso_box.setValidator(v)
        iso = QtWidgets.QHBoxLayout()
        iso.addWidget(self.c_iso, 1)
        iso.addWidget(self.c_iso_box)
        self.iso_unit = 1.0  # the isovalue box shows iso times this (scene_panel's unit button: e/Å³)
        self.c_pm = QtWidgets.QCheckBox("Show the negative lobe too")
        self.c_opacity = QtWidgets.QSlider(QtCore.Qt.Horizontal, minimum=5, maximum=100)
        self.c_cb = QtWidgets.QComboBox()
        self.c_cb.setToolTip(f"Colour the surface by another cube. A density coloured this way is drawn at\n"
                             f"ρ = {MAPPED_ISO} au, the vdW-like surface on which the ESP is usually shown.")
        self.c_nuclear = QtWidgets.QCheckBox("nuclear critical points too")
        self.c_nuclear.setToolTip("(3,−3) points sit on the nuclei, inside the atoms; off, the others stand out")
        self.c_paths = QtWidgets.QCheckBox("bond paths")
        self.c_paths.setToolTip("The ridge of highest density from each bond critical point to its two atoms, as black lines\n"
                                "(white on the dark background). Straight sticks are the bonds guessed from distances.")
        self.c_slice = QtWidgets.QCheckBox("Show")
        self.c_axis = QtWidgets.QComboBox()
        self.c_axis.addItems(["x", "y", "z", "free"])
        self.c_contours = QtWidgets.QCheckBox("Contour lines")
        self.c_interval = QtWidgets.QLineEdit(maximumWidth=70, placeholderText="auto")
        n = DecimalValidator(10.0**LO, 1e6, 8)  # in any unit
        n.validate = lambda t, p: DecimalValidator.validate(n, t, p) if t else (QtGui.QValidator.Acceptable, t, p)  # empty: automatic
        n.fixup = lambda _: (self._sync(), self.c_interval.text())[1]
        self.c_interval.setValidator(n)
        self.c_interval.setToolTip("Interval between two contour lines, in the unit of the slice's colour bar; empty: automatic.\n"
                                   "Negative contours are dotted.\n"
                                   "Logarithmic: the lowest line, 0.002 gives ±0.002, 0.004, 0.008, 0.02, …")
        self.c_every = QtWidgets.QLabel("every")
        self.c_log = QtWidgets.QCheckBox("logarithmic")
        self.c_log.setToolTip("Lines at 1, 2, 4, 10, 20, 40, … times the lowest one instead of equal steps:\n"
                              "for maps that span orders of magnitude, such as a Laplacian")
        self.c_handle = QtWidgets.QCheckBox("Handle")
        self.c_handle.setToolTip("The arrow and frame that turn and move the plane.\nOff: they are hidden and the plane stays where it is.")
        # the form's labels are not buddies (the rows are layouts): screen readers get these names instead
        for w, name in ((self.c_iso, "Isovalue"), (self.c_iso_box, "Isovalue"), (self.c_opacity, "Opacity"),
                        (self.c_cb, "Colour by"), (self.c_slice, "Show the slice plane"), (self.c_axis, "Slice axis"),
                        (self.c_interval, "Contour interval"), (self.c_log, "Logarithmic contour lines"),
                        (self.c_handle, "Show the slice plane's handle")):
            w.setAccessibleName(name)
        sl = QtWidgets.QHBoxLayout()
        for w in (self.c_slice, self.c_axis, self.c_handle, self.c_contours, self.c_every, self.c_interval, self.c_log):
            sl.addWidget(w)
        f.addRow(self.c_title)
        for label, w in (("Isovalue", iso), ("±", self.c_pm), ("Opacity", self.c_opacity), ("Colour by", self.c_cb),
                         ("Slice plane", sl), ("Points", self.c_nuclear), ("Paths", self.c_paths)):
            f.addRow(label, w)
        self.c_iso.valueChanged.connect(lambda v: self._edit(self.sel, iso=10 ** (LO + (HI - LO) * v / STEPS)))
        self.c_iso.sliderPressed.connect(lambda: setattr(self, "_coarse", True))
        self.c_iso.sliderReleased.connect(self._refine)
        self.c_opacity.sliderReleased.connect(self.settle)
        self.c_iso_box.editingFinished.connect(  # the number shown is a rounded one: not set when it was not changed
            lambda: (t := self.c_iso_box.text()) != self._iso_shown() and self._typed(iso=float(t) / self.iso_unit))
        self.c_pm.toggled.connect(lambda on: self._edit(self.sel, pm=on))
        self.c_opacity.valueChanged.connect(lambda v: self._edit(self.sel, opacity=v / 100))
        self.c_cb.currentIndexChanged.connect(self._pick_colour)
        self.c_slice.toggled.connect(lambda on: self._edit(self.sel, slice=on))
        self.c_axis.currentTextChanged.connect(lambda a: self._edit(self.sel, axis=a))
        self.c_contours.toggled.connect(lambda on: self._edit(self.sel, contours=on))
        self.c_log.toggled.connect(lambda on: self._edit(self.sel, clog=on))
        self.c_handle.toggled.connect(lambda on: self._edit(self.sel, handle=on))
        self.c_nuclear.toggled.connect(lambda on: self._edit(self.sel, nuclear=on))
        self.c_paths.toggled.connect(lambda on: self._edit(self.sel, paths=on))
        self.c_interval.editingFinished.connect(
            lambda: self._typed(interval=float(self.c_interval.text()) / self._interval_unit() if self.c_interval.text() else None))
        self._sync()

    def _iso_shown(self):
        o = self.objs.get(self.sel)
        return f"{o['iso'] * self.iso_unit:.4g}" if o is not None and o["kind"] == "cube" else ""

    def _interval_unit(self):
        """The contour interval's box shows the data's number times this: the unit of the slice's colour bar."""
        o = self.objs.get(self.sel)
        return looks.bar_unit(o["title"], self.theme["bar"])[0] if o is not None and o["kind"] == "cube" else 1.0

    def _pick_colour(self, i):
        """Colour by: another cube for an isosurface; for a surface that brings colours, these or none."""
        if self.objs.get(self.sel, {}).get("kind") == "surface":
            self._edit(self.sel, plain=self.c_cb.itemData(i) is None)
        else:
            self._edit(self.sel, colour_by=self.c_cb.itemData(i))

    def _refine(self):
        """Iso slider released: the coarse preview drawn while dragging is replaced by the refined surface."""
        self._coarse = False
        if self.sel in self.objs:
            self._edit(self.sel, iso=self.objs[self.sel]["iso"])  # that layer alone
        self.settle()

    def settle(self):
        """A drag has ended (a slider released): the next change is a new undo step, also when it is of the same
        kind."""
        self._gesture += 1

    def _typed(self, **kw):
        """A value typed into a box: always a step of its own."""
        self.settle()
        self._edit(self.sel, **kw)
        self.settle()

    # ---- layers ----------------------------------------------------------------------------------------------
    def layers(self, key):
        """The layers of `key` (the list itself: change them through edit)."""
        return self.objs[key].get("layers", [])

    def set_active(self, key, id):
        """The layer the Display controls, and o["iso"]-style reads, stand for."""
        if self.objs[key].layer(id) is None:
            raise KeyError(f"{key} has no layer {id}")
        self.objs[key]["active"] = id
        self._sync()
        self.layersChanged.emit(key)

    def slice_through_atoms(self):
        """The slice of the map in hand, laid through the selected atoms (their best plane when there are more than three)."""
        x = np.asarray(self.structure.xyz, float)[self.selected] if self.structure is not None else np.zeros((0, 3))
        spread, v = np.linalg.svd(x - x.mean(axis=0))[1:] if len(x) > 2 else (np.zeros(3), None)
        if spread[1] < 1e-3:
            self.notice.emit("info", "Select three or more atoms that are not on one line, then press Through atoms again.")
            return
        self.edit(self.sel, slice=True, axis="free", normal=tuple(map(float, v[2])), origin=tuple(map(float, x.mean(axis=0))))

    def _slice_layer(self, o):
        """The cube's slice layer (one at most: the plane's handle is the object's), made hidden when there is none."""
        l = o.layer(field="axis")
        if l is None:
            l = new_layer("slice", id=1 + max(x["id"] for x in o["layers"]), visible=False, origin=tuple(o["grid"].center))
            o["layers"].append(l)
        return l

    def add_layer(self, key, type="iso", **kw):
        """Another layer of `key`: a second isosurface (starting from the first one's isovalue), or the slice. It becomes
        the active one; returns its id."""
        o = self.objs[key]
        if type not in {"cube": ("iso", "slice"), "surface": ("surf",)}.get(o["kind"], ()):
            raise ValueError(f"{key} cannot have a layer of type {type}")
        with step(self, "new layer", lambda: self._layer_state(key), lambda s: self._put_layers(key, s)):
            if type == "slice":
                l = self._slice_layer(o)
                kw = {"visible": True, **kw}
            else:
                src = o.layer(field="iso")
                l = new_layer(type, id=1 + max(x["id"] for x in o["layers"]), iso=src["iso"], pm=src["pm"])
                o["layers"].append(l)
            o["active"] = l["id"]
            self.edit(key, l["id"], **kw)
        return l["id"]

    def remove_layer(self, key, id):
        """Take a layer away; the last surface of an object stays (remove the object instead)."""
        o = self.objs[key]
        l = o.layer(id)
        if l is None or l["type"] != "slice" and sum(x["type"] != "slice" for x in o["layers"]) < 2:
            return
        with step(self, "removed layer", lambda: self._layer_state(key), lambda s: self._put_layers(key, s)):
            o["layers"].remove(l)
            if o["active"] == id:
                o["active"] = o["layers"][0]["id"]
            self.edit(key)
        self._release()  # the cube it was coloured by (read again if the layer is brought back)

    def set_layers(self, key, layers, active=None):
        """Replace the layers of `key` by saved ones (dicts; fields they lack take the defaults). A colouring cube that
        is gone or cannot be read is left out; without any surface among them the object keeps the layers it has."""
        o = self.objs[key]
        ls = [new_layer(**l) for l in layers]
        if all(l["type"] == "slice" for l in ls):
            return
        for l in ls:
            if o["kind"] == "cube" and l.get("colour_by"):
                try:
                    self._load(l["colour_by"])
                except (OSError, ValueError):
                    l["colour_by"] = None
            for k in ("normal", "origin"):  # lists in a saved scene
                if l.get(k) is not None:
                    l[k] = tuple(l[k])
        o["layers"], o["active"] = ls, active if any(l["id"] == active for l in ls) else ls[0]["id"]
        self.edit(key)

    def carry_layers(self, key, old):
        """`key`, drawn anew from a rewritten file, takes the layers of `old`, the object before: the user's changes
        stay, but a field the new run asks for otherwise than the old one did (o["drawn"]) is as the new run wants it."""
        o = self.objs[key]
        was, now = ({l["id"]: l for l in plain_layers(ls)} for ls in (old["drawn"] or o["drawn"], o["drawn"]))
        new = {l["id"]: l for l in o["layers"]}
        ls = [l | {k: new[i][k] for k, v in now[i].items() if v != was[i].get(k, ...)} if (i := l["id"]) in now and i in was else l
              for l in old["layers"] if l["id"] in now or l["id"] not in was]
        for i, l in new.items():
            if i not in was:
                ls.append(l | {"id": 1 + max((x["id"] for x in ls), default=-1)})
        self.set_layers(key, ls, old["active"])

    def _maps(self, o):
        """Load the cubes this cube's layers are coloured by: o["maps"] {path: refined grid}. One on the cube's own
        frame (NoSpherA2 writes all cubes of a run on one grid) is also put on its grids, named by the path: exact
        colours without sampling."""
        want = {l["colour_by"] for l in o["layers"] if l.get("colour_by")}
        for p in set(o["maps"]) - want:
            del o["maps"][p]
            for g in (o["grid"], o["fine"]):
                g.point_data.pop(p, None)
        for p in want - set(o["maps"]):
            _, cg, cf = self._load(p)
            o["maps"][p] = cf
            if _same_frame(o["grid"], cg) and _same_frame(o["fine"], cf):
                o["grid"][p], o["fine"][p] = cg["values"], cf["values"]

    def edit(self, key, layer=None, **kw):
        """Set fields of a layer of `key` (None: its active layer) and redraw. A field that layer has not goes to the
        first layer that has it, the slice plane's fields to the slice layer (made when first needed; slice=True/False
        shows and hides it), anything else to the object itself. One step of view.undo; a drag (numbers set on the
        same layer again and again) is one step too."""
        i = layer if layer is not None or key not in self.objs else dict.get(self.objs[key], "active")
        with step(self, f"change of {key}", lambda: self._layer_state(key, kw), lambda s: self._put_layers(key, s),
                  tag(key, i, **kw)):
            self._apply(key, layer, **kw)

    _edit = edit  # the name from before layers

    def _layer_state(self, key, fields=None):
        """What a change of `key` reads and puts back: its layers, and those of `fields` the object itself holds (...
        for one it has not). Without `fields` (a layer added or removed) the active layer too; an edit leaves the
        choice of layer alone."""
        o = self.objs.get(key)
        return o and (dict.get(o, "layers"), dict.get(o, "active") if fields is None else None,
                      {k: dict.get(o, k, ...) for k in fields or () if o.layer(field=k) is None})

    def _put_layers(self, key, state):
        """Undo and redo: `key` as _layer_state() read it."""
        o = self.objs.get(key)
        if not o or not state:
            return
        layers, active, own = state
        hit = None  # layer id: the fields that differ, when that is all that does: drawn as the edit itself was
        if layers is not None:
            old = dict.get(o, "layers") or []
            if not own and [(l["id"], l["type"]) for l in old] == [(l["id"], l["type"]) for l in layers]:
                hit = {n["id"]: f for a, n in zip(old, layers) if (f := {k for k in a.keys() | n.keys() if a.get(k, ...) != n.get(k, ...)})}
            o["layers"] = layers
            active = dict.get(o, "active") if active is None else active
            o["active"] = active if o.layer(active) is not None else layers[0]["id"]
        for k, v in own.items():
            o.pop(k, None) if v is ... else o.__setitem__(k, v)
        try:
            self._apply(key, _hit=hit)
        except Exception as e:  # a colouring cube that is gone meanwhile: those layers are drawn plain
            self.notice.emit("error", f"{key} could not be drawn as it was: {e}")
            for l in o["layers"]:
                if l.get("colour_by") not in (None, "own", *dict.get(o, "maps", ())):
                    l["colour_by"] = None
            self._apply(key)
        self._release()

    def _apply(self, key, layer=None, _hit=None, **kw):
        """Fields `kw` set on a layer of `key` and what follows from them drawn; without any, the whole object is
        drawn again, or only the layers of `_hit` {layer id: fields already set on it} (_put_layers)."""
        o = self.objs.get(key)
        if o is None:
            return
        if layer is not None and o.layer(layer) is None:  # not the first layer in its place
            raise KeyError(f"{key} has no layer {layer}")
        if self._held:
            self._turning(False)
        if kw.get("axis", "free") != "free":  # a normal given beside the axis wins
            kw = {"normal": tuple(float(kw["axis"] == a) for a in "xyz"), **kw}
        cube = o["kind"] == "cube"
        by = cube and o.layer(layer, "colour_by")
        was = by and by["colour_by"]
        hit, whole = dict(_hit or {}), not kw and _hit is None  # layer id: the fields set on it; whole: the object itself changed
        for k, v in kw.items():
            if k == "slice":
                if not (v or o["slice"]):  # hiding a plane that is not there
                    continue
                l, k, v = self._slice_layer(o), "visible", bool(v)
            elif k == "plain":
                l, k, v = o.layer(layer, "colour_by"), "colour_by", None if v else "own"
            elif cube and k in SLICE and k not in LAYER:
                l = self._slice_layer(o)
            else:
                l = o.layer(layer, k)
            if l is not None:
                l[k] = v
                hit.setdefault(l["id"], set()).add(k)
            else:
                o[k], whole = v, True
        if cube:
            try:
                self._maps(o)
            except Exception:  # a colouring cube that cannot be read: the caller says so, the layer stays as it was
                by["colour_by"] = was
                raise
            if by["colour_by"] != was and "iso" not in kw and o["preset"] == "rho" and by["iso"] in (PRESETS["rho"][1], MAPPED_ISO):
                by["iso"] = MAPPED_ISO if by["colour_by"] else PRESETS["rho"][1]  # the customary surface for each
        try:
            if whole:
                self._draw(key)
            for i, fields in () if whole else hit.items():
                l = o.layer(i)
                if l["type"] == "slice" and fields <= {"contours", "interval", "clog", "slim", "slog", "cmap", "reversed", "name"}:
                    if l["visible"] and o["visible"]:
                        self._draw_slice(key)
                elif l["type"] == "slice" or not (fields <= RESTYLE and self._restyle(key, o, l, fields)):
                    self._redraw_layer(key, o, l)
        except Exception as e:  # a control's slot: say so, keep the window
            self.notice.emit("error", f"{key} could not be drawn: {e}")
        self._sync()
        self.layersChanged.emit(key)
        self.pl.render()

    def _sync(self):
        o = self.objs.get(self.sel)
        self.controls.setEnabled(o is not None)
        cube = o is not None and o["kind"] == "cube"
        ws = (self.c_iso, self.c_iso_box, self.c_pm, self.c_cb, self.c_slice, self.c_axis, self.c_contours, self.c_interval,
              self.c_log, self.c_handle)
        for w in ws:
            w.setEnabled(cube)
        for w in (self.c_axis, self.c_handle, self.c_contours, self.c_interval, self.c_log):
            w.setEnabled(cube and o["slice"])  # nothing to see of them without the plane
        coloured = o is not None and o["kind"] == "surface" and (o["has_values"] or "rgb" in o["mesh"].point_data)
        self.c_cb.setEnabled(cube or coloured)
        points = o is not None and o["kind"] == "points"
        if (f := self.controls.layout()).indexOf(self.c_nuclear) >= 0:  # else scene_panel.Inspector has taken the controls
            f.setRowVisible(self.c_nuclear, points)
            f.setRowVisible(self.c_paths, points)
        self.c_paths.setEnabled(paths := points and bool(self._bond_paths(o)))
        ws += (self.c_opacity, self.c_nuclear, self.c_paths)
        for w in ws:
            w.blockSignals(True)
        self.c_nuclear.setChecked(points and o["nuclear"])
        self.c_paths.setChecked(paths and o["paths"])
        self.c_title.setText(self.sel or "Nothing selected")
        self.c_cb.clear()
        self.c_cb.addItem("None", None)
        if coloured:
            self.c_cb.addItem(o["title"] or "Its own colours", "own")
            self.c_cb.setCurrentIndex(0 if o.get("plain") else 1)
        if o is not None:
            self.c_opacity.setValue(round(o["opacity"] * 100))
        if cube:
            self.c_iso.setValue(round((np.log10(o["iso"]) - LO) / (HI - LO) * STEPS))
            self.c_iso_box.setText(self._iso_shown())
            self.c_iso.setToolTip(f"{o['title']}: default {default_iso(o, o.layer(None, 'iso')):.4g} for this data")
            self.c_pm.setChecked(o["pm"])
            for k, x in self.objs.items():
                if x["kind"] == "cube" and k != self.sel:
                    self.c_cb.addItem(k, x["path"])
            if o["colour_by"] and self.c_cb.findData(o["colour_by"]) < 0:
                self.c_cb.addItem(Path(o["colour_by"]).name, o["colour_by"])
            self.c_cb.setCurrentIndex(max(self.c_cb.findData(o["colour_by"]), 0))
            self.c_slice.setChecked(o["slice"])
            self.c_axis.setCurrentText(o["axis"])
            self.c_contours.setChecked(o["contours"])
            self.c_interval.setText(f"{o['interval'] * self._interval_unit():g}" if o["interval"] else "")
            log = clog(o, l) if (l := o.layer(field="axis")) else False
            self.c_log.setChecked(log)
            self.c_handle.setChecked(o["handle"])
            self.c_every.setText("from" if log else "every")
        for w in ws:
            w.blockSignals(False)


CubeViewer = SceneView

