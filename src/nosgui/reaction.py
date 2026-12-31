"""Reaction paths, transition states and relaxed scans of DUSK: <stem>.path.json (dusk-path-1) and <stem>.scan.json
(dusk-scan-1) read, no Qt. Minima are called M1, M2 … (M1: the start) and transition states TS1 …, in file order."""
import json, math, re
from pathlib import Path
import numpy as np

from nosgui.cube import ANGSTROM
from nosgui.disorder import superpose
from nosgui.structure import BY_Z, ELEMENTS

KCAL = 627.5094740631
STATIONARY = re.compile(r"\.(min|ts)(\d+)\.freq\.molden$")  # the frequency runs of one search


def _load(path, form):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise ValueError("it is not complete (is DUSK still writing it?)") from None
    if d.get("format") != form:
        raise ValueError(f"its format is “{d.get('format')}”, and this program reads {form}")
    if unknown := [a for a in d["atoms"] if a not in ELEMENTS]:
        raise ValueError(f"“{unknown[0]}” is no element")
    d["z"] = np.array([ELEMENTS[a][0] for a in d["atoms"]])
    return d


def _laid(geometry, z, on=None):
    """(bohr, R): a geometry of the file laid on `on`, so that the molecule does not jump from one structure to the next."""
    xyz = np.array(geometry, float) * ANGSTROM
    if xyz.shape != (len(z), 3):
        raise ValueError(f"a structure in it does not have {len(z)} atoms")
    if on is None:
        return xyz, np.eye(3)
    r, t, _ = superpose(xyz, on)
    return xyz @ r.T + t, r


def read_path(path) -> dict:
    """The file's keys, and "z"; every minimum, transition state and image with "xyz" (bohr, laid on M1), "mode" turned along."""
    d = _load(path, "dusk-path-1")
    if not d["minima"]:
        raise ValueError("it holds no minimum")
    start = _laid(d["minima"][0]["geometry"], d["z"])[0]
    for m in [*d["minima"], *d["transition_states"], *d["images"]]:
        m["xyz"], r = _laid(m["geometry"], d["z"], start)
        if m.get("mode"):
            m["mode"] = np.array(m["mode"], float) @ r.T
    return d


def read_scan(path) -> dict:
    """The file's keys, "z" and "xyz": the structure of every point (bohr), each laid on the one before."""
    d, on = _load(path, "dusk-scan-1"), None
    n = len(d["values"])
    if not n or any(len(d[k]) != n for k in ("energies", "converged", "geometries")):
        raise ValueError("its lists are not equally long")
    d["xyz"] = []
    for g in d["geometries"]:
        on = _laid(g, d["z"], on)[0]
        d["xyz"].append(on)
    return d


def _known(items, k):
    """Item k; an empty one for -1, a side DUSK did not get to know."""
    return items[k] if k >= 0 else {}


def names(d, atoms):
    return "–".join(f"{d['atoms'][i]}{i + 1}" for i in atoms)


def energy(d, m, free=False):
    """Energy (Eh) of a minimum or transition state above M1, None where it was not computed."""
    k = "free_energy" if free else "energy"
    e, start = m.get(k), d["minima"][0].get(k)
    return None if e is None or start is None else e - start


def routes(d) -> list[list[dict]]:
    """The steps of every route, best first; without two ends each transition state worth showing is a route of its own."""
    if d["routes"]:
        return [r["steps"] for r in d["routes"]]
    return [[{"from": t["from"], "to": t["to"], "saddle": k}] for k in shown(d) for t in [d["transition_states"][k]]]


def shown(d) -> list[int]:
    """The transition states to list first: the search's selection, empty when nothing it met is worth showing; a path makes none: all."""
    return d.get("selection") or ([] if d.get("task") in ("ts", "explore") else list(range(len(d["transition_states"]))))


def levels(d, steps, free=False) -> list[tuple]:
    """[("min" | "ts", index, energy above M1 in Eh or None)] along a route; a step without a barrier has no "ts", an unknown side no "min"."""
    at = [("min", steps[0]["from"])] if steps else [("min", 0)]
    for s in steps:
        at += [("ts", s["saddle"]), ("min", s["to"])]
    return [(kind, k, energy(d, d["minima" if kind == "min" else "transition_states"][k], free)) for kind, k in at if k >= 0]


def top(lv):
    """The highest transition state among levels, None without one."""
    return max((x for x in lv if x[0] == "ts" and x[2] is not None), key=lambda x: x[2], default=None)


def change(d, t):
    """What a transition state's bonds do, in words."""
    parts = [f"{verb} {', '.join(names(d, b) for b in t[key])}" for verb, key in (("forms", "formed"), ("breaks", "broken")) if t[key]]
    return "; ".join(parts) or "no bond changes"


def transitions(d, free=False) -> list[dict]:
    """A row per transition state: barrier and reaction energy in Eh, seen from the minimum it leads from."""
    out, first = [], shown(d)
    diff = lambda x, y: None if None in (x, y) else x - y
    minimum = lambda k: f"M{k + 1}" if k >= 0 else "M?"
    for k, t in enumerate(d["transition_states"]):
        e, a, b = energy(d, t, free), *(energy(d, _known(d["minima"], t[x]), free) for x in ("from", "to"))
        out.append({"ts": k, "name": f"TS{k + 1}: {minimum(t['from'])} → {minimum(t['to'])}", "change": change(d, t),
                    "barrier": diff(e, a), "reaction": diff(b, a),
                    "imag": t.get("imaginary_frequency"), "count": t.get("imaginary"), "first": k in first})
    return sorted(out, key=lambda r: (not r["first"], math.inf if r["barrier"] is None else r["barrier"]))


def imaginary_mode(path, t):
    """The displacements (n, 3) of a transition state's imaginary mode at its "xyz": the lowest of its .freq.molden beside the
    JSON, else "mode" of the JSON (the curvature along the path); None without either."""
    from nosgui.results import read_freq_molden
    f = t.get("freq") and Path(path).with_name(Path(t["freq"]).name)
    if f and f.is_file():
        try:
            m = read_freq_molden(f)
            k = int(np.argmin(m["freq"]))
            if m["freq"][k] < 0 and m["xyz"].shape == t["xyz"].shape:
                return m["modes"][k] @ superpose(m["xyz"], t["xyz"])[0].T
        except ValueError:  # cut short: the JSON's then
            pass
    return t.get("mode")


def renumbered(text) -> str:
    """A message of DUSK with its minima and transition states, counted from 0, as M1 … and TS1 …."""
    name = lambda m: ("TS" if m[1][0] == "t" else "M") + str(int(m[2]) + 1) + (f" {m[3]} M{int(m[4]) + 1}" if m[3] else "")
    return re.sub(r"\b(minimum|minima|transition state) (\d+)\b(?: (and|to) (\d+)\b)?", name, text)


def remark(d) -> str:
    """What DUSK says beyond its plain success: a limit reached, an early end, frequencies that failed."""
    said = d["message"].split("; ")
    if d["connected"] and said[0] in ("connected", "explored", "transition state found"):
        said = said[1:]
    return renumbered("; ".join(said))


def incomplete(d) -> bool:
    """Whether the remark is a reason to warn: that two minima need no barrier between them is none."""
    return any(x and not x.endswith(("with equivalent end atoms exchanged", "are the same separate molecules in two arrangements"))
               for x in remark(d).split("; "))


def wavefunction_of(d) -> str:
    """The structure whose wavefunction NoSpherA2 writes at the end: the highest transition state of the best route, without one M1;
    without routes the lowest transition state listed."""
    if d["routes"]:
        return f"TS{t[1] + 1}" if (t := top(levels(d, d["routes"][0]["steps"]))) else "M1"
    return f"TS{min(shown(d), key=lambda k: d['transition_states'][k]['energy']) + 1}" if shown(d) else "M1"


def summary(d) -> str:
    """One line for the DUSK panel and above the profile."""
    ts, n = d["transition_states"], len(d["routes"])
    count = f"{len(ts)} transition state{'s' * (len(ts) != 1)}" + (", none of them worth listing" if ts and not n and not shown(d) else "")
    if n:
        t = top(levels(d, d["routes"][0]["steps"]))
        best = f"the best over TS{t[1] + 1}, {t[2] * KCAL:.1f} kcal/mol" if t else "no barrier found on the way"
        text = f"{n} route{'s' * (n != 1)} from start to end, {best}; {count}"
    else:
        low = min((e for k in shown(d) if (e := energy(d, ts[k])) is not None), default=None)
        text = count + (f", the lowest {low * KCAL:.1f} kcal/mol above the start" if low is not None else "")
    if not d["connected"]:
        text = f"Not connected: {remark(d)}. {text}"
    elif note := remark(d):
        text = f"{note[0].upper()}{note[1:]}. {text}"
    if hidden := d.get("trivial_left_out"):
        text += f"; {hidden} trivial one{'s' * (hidden != 1)} left out"
    if loose := d.get("unconnected"):
        text += f"; {', '.join(f'M{k + 1}' for k in loose)} reached without a transition state"
    return text


def scan_summary(d) -> str:
    e = np.array(d["energies"], float)
    i, bad = int(e.argmax()), sum(not c for c in d["converged"])
    unit = " Å" if d["unit"] == "angstrom" else "°"
    return (f"{names(d, d['scan_atoms'])} from {d['values'][0]:.4g} to {d['values'][-1]:.4g}{unit}: highest at {d['values'][i]:.4g}{unit}, "
            f"{(e[i] - e.min()) * KCAL:.1f} kcal/mol above the lowest") + (f"; {bad} point{'s' * (bad != 1)} not converged" if bad else "")


def end_problem(a, b) -> str:
    """Why structure b cannot be the other end of a path from a: the same atoms in the same order are needed. "" when it can."""
    an, bn = Path(a.source).name, Path(b.source).name
    if len(a.z) != len(b.z):
        return f"{bn} has {len(b.z)} atoms and {an} {len(a.z)}: both ends of a path need the same atoms."
    if len(wrong := np.flatnonzero(np.asarray(a.z) != np.asarray(b.z))):
        i, sym = int(wrong[0]), lambda s: BY_Z[int(s.z[i])][0]
        same = sorted(a.z) == sorted(b.z)
        return (f"Atom {i + 1} is {sym(a)} in {an} and {sym(b)} in {bn}: both ends need the same atoms in the same order"
                + (". The atoms are the same; sort one of the files." if same else "."))
    if superpose(b.xyz, a.xyz)[2] < 0.01:
        return f"{bn} is the same structure as {an}: a path needs two different ones."
    return ""
