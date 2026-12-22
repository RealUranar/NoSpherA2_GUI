"""Energy frameworks: the pair interaction energies of a crystal drawn as cylinders between the molecules' centres,
as thick as the pair is strong (after CrystalExplorer). A mixin of SceneView; the scene object's kind is "framework".
"""
import numpy as np
import pyvista as pv

from nosgui.cube import ANGSTROM

# the energy a framework can show: key in a pair -> (word, colour); the customary blue, red and green
COMPONENTS = {"E_total": ("total", "#2f6fdb"), "E_elst": ("electrostatic", "#d62728"), "E_disp": ("dispersion", "#2ca02c")}
REPULSIVE = "#e6c700"  # a total above zero pushes the pair apart: yellow
RADIUS = 0.01  # Å of cylinder radius per kJ/mol at scale 1: a 20 kJ/mol contact is as thick as a bond stick


class Framework:
    def add_framework(self, key, pairs, component="E_total", scale=1.0, cutoff=0.0):
        """Cylinders between the centres of molecule pairs. pairs: one dict per pair with "a" and "b" (the two centres,
        Å, in the frame of the structure shown) and the energies it has of E_total, E_elst, E_disp (kJ/mol), as
        results.read_pair_energies gives them. The radius is scale x RADIUS Å per kJ/mol of `component`; pairs weaker than
        `cutoff` (kJ/mol) are left out. Called again with the same pairs it only changes the settings (one undo step)."""
        if component not in COMPONENTS:
            raise ValueError(f"An energy framework shows one of {', '.join(COMPONENTS)}, not {component}.")
        rows = [{"a": [float(v) for v in p["a"]], "b": [float(v) for v in p["b"]],
                 **{k: float(p[k]) for k in COMPONENTS if k in p}} for p in pairs]
        o = self.objs.get(key)
        if o is not None and o["kind"] == "framework" and o["pairs"] == rows:
            return self.edit(key, component=component, scale=float(scale), cutoff=float(cutoff))
        self._new(key, fit=False, kind="framework", pairs=rows, component=component, scale=float(scale),
                  cutoff=float(cutoff), pick=None, shown=[], opacity=1.0)

    def framework_shown(self, key):
        """Indices (into its pairs) of the cylinders drawn: those at or above the cut-off."""
        return list(self.objs[key]["shown"])

    def pick_pair(self, key, i=None):
        """Mark the cylinder of pair `i` (None: none) with a shell in the selection colour."""
        o = self.objs.get(key)
        if o is None or o["kind"] != "framework":
            return
        o["pick"] = None if i is None else int(i)
        self._draw(key)
        self.pl.render()

    @staticmethod
    def _tubes(pairs, radii, rgb=None):
        """One mesh of a capped cylinder per pair, from centre to centre (bohr)."""
        n = len(pairs)
        pts = np.array([[p["a"], p["b"]] for p in pairs], float).reshape(-1, 3) * ANGSTROM
        m = pv.PolyData(pts, lines=np.column_stack([np.full(n, 2), np.arange(0, 2 * n, 2), np.arange(1, 2 * n, 2)]).ravel())
        m["r"] = np.repeat(np.asarray(radii, float), 2)
        if rgb is not None:
            m["rgb"] = np.repeat(np.asarray(rgb, np.uint8).reshape(-1, 3), 2, axis=0)
        return m.tube(scalars="r", absolute=True, n_sides=24, capping=True)

    def _draw_framework(self, key, o):
        word, colour = COMPONENTS[o["component"]]
        e = [p.get(o["component"]) for p in o["pairs"]]
        o["shown"] = shown = [i for i, v in enumerate(e) if v is not None and v != 0 and abs(v) >= o["cutoff"]]
        per = o["scale"] * RADIUS  # Å per kJ/mol
        if shown:
            rgb = [pv.Color(REPULSIVE if o["component"] == "E_total" and e[i] > 0 else colour).int_rgb for i in shown]
            radii = [abs(e[i]) * per * ANGSTROM for i in shown]
            self._mesh(key, "tubes", self._tubes([o["pairs"][i] for i in shown], radii, rgb), scalars="rgb", rgb=True,
                       opacity=o["opacity"], pickable=False, **self.theme["material"])
            if o["pick"] in shown:
                r = radii[shown.index(o["pick"])] * 1.5 + 0.05 * ANGSTROM
                self._mesh(key, "pick", self._tubes([o["pairs"][o["pick"]]], [r]), color=self.theme["select"], opacity=0.4,
                           pickable=False, **self.theme["material"])
        left = f"; pairs weaker than {o['cutoff']:g} kJ/mol left out" if o["cutoff"] > 0 else ""
        o["legend"] = f"Energy framework, {word}: radius {10 * per:.2g} Å per 10 kJ/mol{left}"
        o["actors"].add(f"{key}:legend")
        self.pl.add_text(o["legend"], position="lower_left", font_size=self._pt(10), color=self._fg(), name=f"{key}:legend")

    def _framework_state(self, o):
        """What state() keeps of a framework."""
        return {k: o[k] for k in ("pairs", "component", "scale", "cutoff", "pick", "opacity")}

    def _framework_restore(self, key, d):
        self.add_framework(key, d["pairs"], d.get("component", "E_total"), d.get("scale", 1.0), d.get("cutoff", 0.0))
        self.objs[key]["opacity"] = d.get("opacity", 1.0)
        self.pick_pair(key, d.get("pick"))
