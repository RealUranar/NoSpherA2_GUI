"""Atoms and bonds by the hundred thousand: each is one point that the graphics card draws as a perfect sphere or stick
(ray cast in its shader), where a ball of triangles per atom would fill its memory. Used above MANY atoms."""
import numpy as np
import pyvista as pv
from pyvista.plotting.mapper import _BaseDataSetMapper
from vtkmodules.vtkRenderingOpenGL2 import vtkOpenGLSphereMapper, vtkOpenGLStickMapper


MANY = 20_000  # atoms: more than this are drawn only when asked for, and then by this module


class Spheres(_BaseDataSetMapper, vtkOpenGLSphereMapper):
    pass


class Sticks(_BaseDataSetMapper, vtkOpenGLStickMapper):
    pass


def _take_over(actor, m, colours):
    """Mapper m draws what `actor` did, coloured by the same array."""
    old = actor.mapper
    m.ShallowCopy(old)
    m.SetInterpolateScalarsBeforeMapping(False)
    clim = old.scalar_range
    m.dataset = old.dataset
    m.SetScalarModeToUsePointFieldData()
    m.SelectColorArray(colours)
    m.scalar_range = clim
    actor.SetMapper(m)


def spheres(actor, colours):
    """The points of `actor` as spheres of the radii in their array "r"."""
    d = actor.mapper.dataset
    d.points = np.asarray(d.points, np.float32)  # the shader's buffers are filled from single precision: anything else crashes VTK
    d["r"] = np.asarray(d["r"], np.float32)
    m = Spheres()
    _take_over(actor, m, colours)
    m.SetScaleArray("r")


def sticks_mesh(a, b, r, rgb):
    """Points that sticks() draws: sticks from a to b of radius r."""
    d = b - a
    n = np.linalg.norm(d, axis=1)
    m = pv.PolyData(((a + b) / 2).astype(np.float32))
    m["dir"] = (d / np.maximum(n, 1e-9)[:, None]).astype(np.float32)
    m["size"] = np.column_stack([n, r, np.zeros(len(n))]).astype(np.float32)
    m["rgb"] = rgb
    return m


def sticks(actor):
    m = Sticks()
    _take_over(actor, m, "rgb")
    m.SetScaleArray("size")
    m.SetOrientationArray("dir")


TURNING = 1_000_000  # atoms or half bonds drawn while the camera moves


def thinned(m):
    """Every n-th of the points m, at most TURNING of them, as spheres (or sticks) that cover as much of the picture."""
    n = -(-m.n_points // TURNING)
    out = pv.PolyData(np.asarray(m.points)[::n])
    for k in m.point_data.keys():
        out[k] = np.asarray(m[k])[::n]
    if "r" in m.point_data:
        out["r"] = np.asarray(out["r"] * n**0.5, np.float32)
    return out


def lighter(actor, mesh, kept=None):
    """`actor` draws `mesh` the way it drew its own; returns the mapper it had, to be put back with SetMapper, and the one
    it has now, to be passed as `kept` the next time. Not another mesh in the same mapper: the graphics card would be sent
    the full one again after every turn of the view (1 s for 11 million triangles)."""
    full = actor.mapper
    m = kept or type(full)()
    m.ShallowCopy(full)
    if m.GetInput() is not mesh:
        m.SetInputData(mesh)  # not m.dataset: that finds the colours a new range
    if isinstance(m, Spheres):
        m.SetScaleArray("r")
    elif isinstance(m, Sticks):
        m.SetScaleArray("size")
        m.SetOrientationArray("dir")
    actor.SetMapper(m)
    return full, m


def drawn(actor):
    """Whether `actor` is drawn this way: it then has points only, no faces to pick, outline or write to a file."""
    return isinstance(actor.GetMapper(), (Spheres, Sticks))


def solid(actor):
    """The same as triangles: for a 3D file."""
    d = actor.mapper.dataset
    if isinstance(actor.GetMapper(), Spheres):
        return d.glyph(scale="r", orient=False, geom=pv.Sphere(radius=1, theta_resolution=7, phi_resolution=7))
    half = d["dir"] * d["size"][:, :1] / 2
    n = d.n_points
    k = np.arange(n)
    m = pv.PolyData(np.concatenate([d.points - half, d.points + half]), lines=np.column_stack([np.full(n, 2), k, n + k]).ravel())
    m["rgb"], m["r"] = np.tile(d["rgb"], (2, 1)), np.tile(d["size"][:, 1], 2)
    return m.tube(scalars="r", absolute=True, n_sides=6, capping=False)


def ray(renderer, x, y):
    """(start, direction) of the line of sight through display point (x, y)."""
    p = []
    for z in (0.0, 1.0):
        renderer.SetDisplayPoint(x, y, z)
        renderer.DisplayToWorld()
        w = np.array(renderer.GetWorldPoint())
        p.append(w[:3] / w[3])
    d = p[1] - p[0]
    return p[0], d / np.linalg.norm(d)


def hit(xyz, r, start, direction):
    """(index, distance along the ray) of the first sphere a ray meets; (-1, inf) for none."""
    v = xyz - start
    along = v @ direction
    inside = r * r - np.maximum((v * v).sum(1) - along * along, 0)
    i = np.flatnonzero((inside > 0) & (along > 0))
    if not len(i):
        return -1, np.inf
    t = along[i] - np.sqrt(inside[i])
    k = int(t.argmin())
    return int(i[k]), float(t[k])


def depth(renderer, x, y, point):
    """How far along the line of sight through (x, y) a world point lies: comparable with hit()."""
    start, d = ray(renderer, x, y)
    return float((np.asarray(point) - start) @ d)
