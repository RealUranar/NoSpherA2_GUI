"""An energy scan for somebody who does not know what a dihedral is, no Qt: out of the atoms clicked for a kind of motion the
atoms DUSK scans, a range that suits the molecule and its reasons in words (plan), or the sentence why it cannot be (ValueError);
the same motion without a calculation (frames). Atoms count from 0, coordinates in bohr, values in angstrom or degrees."""
import math
from itertools import permutations
import numpy as np

from nosgui.cube import ANGSTROM
from nosgui.structure import Structure, bonds, same_atoms

# kind: (its line, what it is, atoms to click, what to click)
KINDS = {"turn": ("Turn about a bond", "The two halves of the molecule turn against each other: the rings of biphenyl, a methyl group.", 2,
                  "the two atoms of the bond, or the bond itself"),
         "stretch": ("Stretch a bond", "Two bonded atoms are pulled apart.", 2, "the two atoms of the bond, or the bond itself"),
         "bend": ("Bend an angle", "The angle between two bonds of one atom opens and closes.", 3, "the three atoms of the angle"),
         "invert": ("Turn an atom inside out (inversion)", "An atom goes through the plane of its three neighbours, as an umbrella turns over in the "
                    "wind: ammonia, amines, phosphines.", 1, "the atom in the middle"),
         "other": ("Other: choose the atoms", "Two atoms: their distance. Three: the angle at the second one. Four: the dihedral angle, the turn "
                   "about the line from the second to the third.", 4, "two, three or four atoms in their order")}


def geometry(xyz, atoms):
    from nosgui.scene_tools import geometry  # late: it brings the 3D view's packages
    return geometry(np.asarray(xyz, float)[list(atoms)])


def graph(s) -> list[set]:
    """The bonded neighbours of every atom."""
    g = [set() for _ in s.z]
    for i, j in bonds(s).tolist():
        g[i].add(j)
        g[j].add(i)
    return g


def beyond(g, a, b):
    """The atoms on b's side of the bond a–b, None when another way leads back to a: a ring."""
    side, todo = {b}, [b]
    while todo:
        k = todo.pop()
        for n in g[k] - side:
            if n == a:
                if k != b:
                    return None
                continue
            side.add(n)
            todo.append(n)
    return side


def turned(xyz, centre, axis, degrees):
    """Points turned about the axis through centre."""
    n, v, t = axis / np.linalg.norm(axis), xyz - centre, math.radians(degrees)
    return centre + v * math.cos(t) + np.cross(n, v) * math.sin(t) + np.outer(v @ n, n) * (1 - math.cos(t))


def period(s, atoms) -> int:
    """Degrees after which a turn about the bond atoms[1]–atoms[2] gives the same molecule again: 360, or less when an end of
    it looks the same after a part of a turn (CH3: 120, a phenyl ring: 180)."""
    g, (_, i, j, _), fold = graph(s), atoms, 1
    for a, b in ((i, j), (j, i)):
        side = beyond(g, a, b)
        if side is None:
            return 360
        side, xyz = sorted(side), np.asarray(s.xyz, float)
        at = Structure(np.asarray(s.z)[side], xyz[side])
        fold = math.lcm(fold, next((n for n in (6, 5, 4, 3, 2) if (same_atoms(
            Structure(at.z, turned(at.xyz, xyz[a], xyz[b] - xyz[a], 360 / n)), at, 0.2 * ANGSTROM) >= 0).all()), 1))
    return 360 // fold if 360 % fold == 0 else 360


def straight(s, three):
    return not 5 <= geometry(s.xyz, three) <= 175  # DUSK's limits


def plan(s, kind, clicked) -> dict:
    """{"atoms", "from", "to", "points", "text"} of the scan for the atoms clicked, all those of KINDS."""
    g, name = graph(s), lambda k: s.labels[k]
    if kind in ("turn", "stretch"):
        i, j = clicked
        if j not in g[i]:
            raise ValueError(f"{name(i)} and {name(j)} are not bonded to each other: click the two ends of one bond.")
        if kind == "stretch":
            now = geometry(s.xyz, clicked)
            a = round(now - 0.2, 3)
            return {"atoms": [i, j], "from": a, "to": round(a + 1, 3), "points": 11,
                    "text": f"The distance between {name(i)} and {name(j)}, now {now:.3f} Å, from a little pressed together to 0.8 Å longer. A bond that breaks "
                            "leaves two radicals: the methods here give the far end too high an energy."}
        if beyond(g, i, j) is None:
            raise ValueError(f"The bond {name(i)}–{name(j)} is part of a ring, and a ring cannot turn about one of its bonds.")
        outer = []
        for a, b in ((i, j), (j, i)):
            if g[a] == {b}:
                raise ValueError(f"{name(a)} has no other neighbour, so turning about {name(i)}–{name(j)} moves nothing: choose a bond between two atoms with neighbours.")
            if not (ok := [k for k in g[a] - {b} if not straight(s, (k, a, b))]):
                raise ValueError(f"The neighbour of {name(a)} lies in line with the bond {name(i)}–{name(j)}, so turning about it changes nothing.")
            outer.append(min(ok, key=lambda k: (-int(s.z[k]), k)))  # heavy ones first
        atoms = [outer[0], i, j, outer[1]]
        whole, now = period(s, atoms), geometry(s.xyz, atoms)
        step = 15 if whole == 360 else whole / 12
        a = step * round(now / step)  # near the present shape, and through 0, 90 and 180
        part = {360: "A full turn.", 180: "Half a turn"}.get(whole, f"A turn by {whole}°")
        return {"atoms": atoms, "from": a, "to": a + whole, "points": round(whole / step) + 1,
                "text": f"{name(j)} and all that hangs on it turn about the bond {name(i)}–{name(j)}. The angle is the one between {name(outer[0])} and "
                        f"{name(outer[1])}, seen along the bond: at 0° they lie on the same side, at 180° on opposite sides; now {now:.0f}°. {part}"
                        + ("" if whole == 360 else ": after it the molecule looks the same again.")}
    if kind == "bend":
        m = next((k for k in (clicked[1], clicked[0], clicked[2]) if set(clicked) - {k} <= g[k]), None)
        if m is None:
            raise ValueError(f"{', '.join(map(name, clicked))} do not hang together: click an atom and two of its neighbours.")
        a, b = (k for k in clicked if k != m)
        if straight(s, (a, m, b)):
            raise ValueError(f"{name(a)}, {name(m)} and {name(b)} lie in a line: DUSK cannot scan a straight angle.")
        now = geometry(s.xyz, (a, m, b))
        lo, hi = round(max(now - 30, 40), 1), round(min(now + 30, 170), 1)
        return {"atoms": [a, m, b], "from": lo, "to": hi, "points": round((hi - lo) / 5) + 1,
                "text": f"The angle at {name(m)} between {name(a)} and {name(b)}, now {now:.1f}°, closed and opened by about 30°."}
    c, = clicked
    if len(g[c]) != 3:
        raise ValueError(f"{name(c)} has {len(g[c]) or 'no'} neighbour{'s' * (len(g[c]) != 1)}: only an atom with three of them can turn inside out.")
    near = sorted(g[c], key=lambda k: (-int(s.z[k]), k))
    atoms = next(([a, c, b, d] for b, a, d in permutations(near) if not straight(s, (a, c, b)) and not straight(s, (c, b, d))), None)
    if atoms is None:
        raise ValueError(f"The neighbours of {name(c)} lie in a line with it: DUSK cannot scan this inversion.")
    now = geometry(s.xyz, atoms) % 360
    if now > 180:  # the same angle, counted the other way round
        atoms, now = [atoms[3], c, atoms[2], atoms[0]], 360 - now
    # 180° is flat; two steps beyond the present shape and its mirror image, so that both are seen as the lowest points
    step, n = (round((180 - now) / 5, 1), 6) if now < 170 else (10.0, 4)
    return {"atoms": atoms, "from": round(180 - n * step, 1), "to": round(180 + n * step, 1), "points": 2 * n + 1,
            "text": f"{name(c)} goes through the plane of its neighbours {name(near[0])}, {name(near[1])} and {name(near[2])} and comes out on the other side. "
                    f"The scan counts this as an angle that is 180° when {name(c)} lies in the plane; now {now:.0f}°"
                    + (", so it is flat already and is bent to both sides." if now >= 170 else ".")}


def rigid_order(s, atoms) -> list | None:
    """The atoms in the order in which DUSK can scan them without relaxation: the side of the last one moves, which must not be
    the ring in C–C–H at a ring. The value is the same both ways. None when neither will do."""
    return next((a for a in (list(atoms), list(atoms)[::-1]) if moves_whole(s, a)), None)


def moves_whole(s, atoms) -> bool:
    """A scan of these atoms without relaxation means something: DUSK (with_value in opt/internals.cpp) finds a part of the
    molecule that moves as a whole, or the molecule has no other atoms, which would stay behind (the inversion of ammonia).
    shortcut: bonds as the view finds them, DUSK's reach up to 10 % further; take its radii if scans start from half-made bonds."""
    g, xyz, atoms = graph(s), np.asarray(s.xyz, float), list(atoms)
    while len(side := reach(g, 0)) < len(g):  # as DUSK does: molecules are joined where they are closest
        a, b = sorted(side), sorted(set(range(len(g))) - side)
        d = np.linalg.norm(xyz[a][:, None] - xyz[b][None], axis=2)
        i, j = np.unravel_index(d.argmin(), d.shape)
        g[a[i]].add(b[j])
        g[b[j]].add(a[i])
    a, b = atoms[-3:-1] if len(atoms) == 4 else atoms[-2:]
    side = beyond(g, a, b)
    k = atoms.index(b)
    return len(atoms) == len(g) or side is not None and set(atoms[k:]) <= side and not set(atoms[:k]) & side


def reach(g, i) -> set:
    """The atoms that hang together with atom i."""
    side, todo = {i}, [i]
    while todo:
        new = g[todo.pop()] - side
        side |= new
        todo += new
    return side


def inversion(s, atoms) -> bool:
    """The dihedral is that of an atom with its three neighbours, as plan makes it."""
    return len(atoms) == 4 and {atoms[0], atoms[2], atoms[3]} <= graph(s)[atoms[1]]


def frames(s, atoms, values) -> list:
    """The structures at these values when all else keeps its shape: a preview. Empty in a ring, where all else must adapt."""
    g, xyz, atoms = graph(s), np.asarray(s.xyz, float), list(atoms)
    now, out = geometry(xyz, atoms), []
    if inversion(s, atoms):
        c, near = atoms[1], [atoms[0], *atoms[2:]]
        sides = [beyond(g, c, k) for k in near]
        if None in sides:
            return []
        u = [(xyz[k] - xyz[c]) / np.linalg.norm(xyz[k] - xyz[c]) for k in near]
        normal = np.cross(u[1] - u[0], u[2] - u[0])
        normal /= np.linalg.norm(normal)
        tilt, now = [math.degrees(math.asin(x @ normal)) for x in u], now % 360
        for v in values:
            x = xyz.copy()
            for side, d, t in zip(sides, u, tilt):
                to = t * (180 - v) / (180 - now) if now < 170 else (180 - v) / 2
                x[list(side)] = turned(x[list(side)], xyz[c], np.cross(d, normal), to - t)
            out.append(x)
        return out
    a, b = atoms[-3:-1] if len(atoms) == 4 else atoms[-2:]
    side = beyond(g, a, b)
    if side is None or not set(atoms[atoms.index(b):]) <= side or set(atoms[:atoms.index(b)]) & side:
        return []
    side = list(side)
    for v in values:
        x = xyz.copy()
        if len(atoms) == 2:
            x[side] += (xyz[b] - xyz[a]) * (v / now - 1)
        else:
            x[side] = turned(x[side], xyz[a], np.cross(xyz[atoms[0]] - xyz[a], xyz[b] - xyz[a]) if len(atoms) == 3 else xyz[b] - xyz[a], v - now)
        out.append(x)
    return out
