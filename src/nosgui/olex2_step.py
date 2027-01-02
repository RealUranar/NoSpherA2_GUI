"""Runs inside Olex2's console program, not in this app: one step of a refinement or a structure solution.

The app (nosgui.olex2) hands Olex2's console one line that executes this file; the step is described by the
JSON file named in NOSGUI_OLEX2_STEP and answers with <that file>.out: {"ok": true, ...} or {"ok": false, "error"}.
Everything happens on copies in the step's own folder. Written for the Python of any Olex2 (3.8+)."""
import json, os, re, sys, traceback


def _model():
  """What the loaded model is, in numbers a person checks first."""
  import olx
  from olexFunctions import OV
  n = {}
  for i in range(int(olx.xf.au.GetAtomCount())):
    if str(olx.xf.au.IsAtomDeleted(i)).lower() == "true":  # a released Olex2 still counts them
      continue
    t = str(olx.xf.au.GetAtomType(i))
    n[t] = n.get(t, 0) + 1
  num = lambda k: _float(OV.GetParam("snum.refinement." + k))
  return {"atoms": n, "space_group": str(olx.xf.au.GetCellSymm()), "r1": num("last_R1"), "wr2": num("last_wR2"),
          "goof": num("goof"), "max_peak": num("max_peak"), "max_hole": num("max_hole")}


def _float(x):
  try:
    return float(x)
  except (TypeError, ValueError):
    return None


def _save(name):
  """The model as <name>.ins and as the CIF NoSpherA2 reads (<name>.cif is the refinement's own)."""
  import olx
  from olexFunctions import OV
  OV.File(name + ".ins")
  olx.File(name + "_model.cif")


def _load(path):
  import olex
  olex.m('reap "%s"' % path.replace("\\", "/"))
  import olx
  if not os.path.samefile(olx.FileFull(), path):
    raise RuntimeError("Olex2 could not read %s" % os.path.basename(path))


def _from_cif(step):
  """Model and reflections out of the CIF: <name>.ins and <name>.hkl beside it. An .ins brings its own .hkl.
  As RunPrg.AnalyseRefinementSource does it, but with @export: `export` is in macro.xld, which a released console
  does not load."""
  import olx, olex
  ins, hkl, res = (os.path.abspath(step["name"] + e) for e in (".ins", ".hkl", ".res"))
  if not step["cif"].lower().endswith(".ins"):  # else copied here as <name>.ins, with its .hkl
    _load(step["cif"])
    olex.m("@export '%s'" % hkl)
    if not os.path.isfile(hkl):
      raise RuntimeError("the CIF holds no reflections Olex2 can refine against")
    if os.path.isfile(res):  # the instructions in the CIF
      _load(res)
    olx.File(ins)
  _load(ins)
  olx.HKLSrc(hkl)


def prepare(step):
  """The CIF's model as the refinement starts from it: hydrogen atoms as chosen."""
  import olx, olex
  _from_cif(step)
  with open(step["name"] + ".ins") as f:
    refuse(f.read())
  # riding H first go to neutron distances whatever follows, as in Olex2's own HAR
  # (NeutronHDist, spelled out: a released console does not load the macro file it is in)
  olex.m("UpdateAfix '%s/etc/neutron.dist' '%s/etc/neutron.dist'" % (olx.BaseDir().rstrip("/\\"), olx.app.SharedDir().rstrip("/\\")))
  if step["h_pos"] == "distance":
    olex.m("RefineHDist")
  elif step["h_pos"] == "free":
    olex.m("Afix 0 $H")
    olex.m("free xyz $H")
  if step["h_adp"] == "iso":
    olex.m("free Uiso $H")
  elif step["h_adp"] in ("aniso", "rigu"):
    olx.Anis("$H", h=True)
    if step["h_adp"] == "rigu":
      _rigu_per_parent()
  _save(step["name"])
  return {"hkl_args": _table_range()}


def refuse(ins):
  """What a table for the crystal's plain reflections cannot serve, said before hours go into it."""
  words = [l.split() for l in ins.upper().splitlines() if l.strip()]
  has = {w[0] for w in words}
  if has & {"TWIN", "BASF"} or ["HKLF", "5"] in [w[:2] for w in words]:
    raise RuntimeError("the crystal is refined as a twin, which this task cannot do yet: refine it in Olex2")
  if "ABIN" in has:
    raise RuntimeError("the model has a solvent mask (ABIN), which this task cannot do yet: refine it in Olex2")


def _table_range():
  """NoSpherA2's arguments for every reflection the refinement looks up: the measured index box to the measured
  resolution, with its symmetry images. A table made from the .hkl file itself lacks the images."""
  import olex_core
  from cctbx_olex_adapter import OlexCctbxAdapter
  s = olex_core.GetHklStat()
  box = [str(int(x)) for pair in zip(s["FileMinIndices"], s["FileMaxIndices"]) for x in pair]
  return ["-hkl_min_max"] + box + ["-dmin", str(OlexCctbxAdapter().reflections.f_sq_obs.d_min())]


def _rigu_per_parent():
  """One rigid-bond restraint per atom that carries hydrogen: that atom and all its H (C + 3 H of a methyl group)."""
  import olex
  from olexex import OlexRefinementModel
  atoms = {a["aunit_id"]: a for a in OlexRefinementModel()._atoms}
  for i, a in atoms.items():
    if a["type"] in ("H", "D", "Q") or a.get("adp") is None:  # an isotropic parent has no direction to restrain
      continue
    h = [n for n in a["neighbours"] if isinstance(n, int) and atoms.get(n, {}).get("type") in ("H", "D")]
    if h:
      olex.m("RIGU " + " ".join("#c%d" % n for n in [i] + h))


def refine(step):
  """Least squares against the table step["table"]; shift: the largest shift over its s.u. against the model the
  table was made for, worked out by Olex2 (the last column of <name>.NoSpherA2)."""
  import olx
  from olexFunctions import OV
  import RunPrg
  _load(os.path.abspath(step["name"] + ".ins"))
  olx.HKLSrc(os.path.abspath(step["name"] + ".hkl"))
  import olex
  from utilities import nsa2_adopt_tsc_file
  from variableFunctions import nsa2_set_param
  OV.SetParam("snum.refinement.program", "olex2.refine")
  OV.SetParam("snum.refinement.method", "Gauss-Newton")
  nsa2_set_param("use_aspherical", True)
  nsa2_adopt_tsc_file(step["table"], "NoSpherA2 GUI")
  nsa2_set_param("source", "  " + step["table"])  # a table as the source: one refinement against it, no table made
  nsa2_set_param("run_refine", True)
  olex.m("spy.SetMaxCycles(%d)" % step["cycles"])
  OV.SetParam("snum.refinement.last_R1", None)
  if step.get("weight"):  # suggested after the last round: Olex2 applies it itself only within one session
    olx.UpdateWght(*step["weight"])
  OV.SetParam("snum.refinement.suggested_weight", None)
  prg = RunPrg.RunRefinementPrg(update_html=False)
  failed = [str(x) for x in prg.refinement_has_failed if str(x).startswith("Error") or "failed" in str(x)]
  if prg.terminate or failed:
    raise RuntimeError("; ".join(failed) or "Olex2 stopped the refinement")
  with open(step["name"] + ".NoSpherA2") as f:
    rows = [l.split() for l in f if re.match(r"\s*1\s+---", l)]
  if not rows:
    raise RuntimeError("Olex2 did not say how far the atoms moved")
  _save(step["name"])
  _whole_cif(step)
  weight = OV.GetParam("snum.refinement.suggested_weight")
  weight = weight.split() if isinstance(weight, str) else [str(x) for x in weight or ()]
  return {"shift": float(rows[-1][6]), "shift_of": rows[-1][7], "weight": weight}


def _whole_cif(step):
  """The refinement's CIF with what only the deposited one knows (measurement, crystal, authors) and its reflections."""
  import cif_block
  old, new = cif_block.read_cif(step["cif"]), cif_block.read_cif(step["name"] + ".cif")
  block = cif_block.blocks(old)[0][0]
  text = cif_block.refined_block(cif_block.get_block(old, block), cif_block.get_block(new, cif_block.blocks(new)[0][0]), block)
  with open(step["name"] + ".cif", "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
    f.write(text)


def solve(step):
  """FLINT on the reflections, from the cell and the composition alone; the switch is on for this run only (the app gives
  Olex2 a settings folder of its own)."""
  import olx, olex
  import smtbx.ab_initio.multi_trial  # noqa: F401
  import ExternalPrgParameters as EPP
  from olexFunctions import OV
  _from_cif(step)
  OV.SetParam("user.solution.flint", True)
  EPP.SPD, EPP.RPD = EPP.defineExternalPrograms()
  OV.SetParam("snum.solution.program", "olex2.solve")
  OV.SetParam("snum.solution.method", "FLINT")
  OV.SetParam("snum.solution.retype_after_tidy", True)
  OV.SetParam("snum.solution.remember_seeds", False)
  OV.SetParam("user.alert_solve_anyway", "N")
  log, real = [], sys.stdout

  class Tee(object):
    def write(self, s):
      log.append(s)
      real.write(s)

    def __getattr__(self, n):
      return getattr(real, n)
  sys.stdout = Tee()
  try:
    olex.m("spy.RunSolutionPrg()")
  finally:
    sys.stdout = real
  log = "".join(log)
  if "No solution found" in log or not int(olx.xf.au.GetAtomCount()) or "Best of" not in log:
    raise RuntimeError("FLINT found no solution")
  cc = re.search(r"Best of \d+ trial\(s\): correlation ([0-9.]+)", log)
  OV.File(step["name"] + ".res")
  olx.File(step["name"] + ".cif")
  return {"cc": cc and float(cc.group(1)), "geometry": not re.search(r"using (the )?density (call )?only", log)}


def probe(step):
  """Whether this Olex2 can do the steps at all; asked once per installation."""
  import cif_block, cif_refine, RunPrg  # noqa: F401
  from utilities import nsa2_adopt_tsc_file  # noqa: F401
  from variableFunctions import nsa2_set_param  # noqa: F401
  if not (hasattr(RunPrg, "AnalyseRefinementSource") and hasattr(cif_block, "refined_block")):
    raise RuntimeError("it cannot refine a structure given only as a CIF")
  try:
    import smtbx.ab_initio.multi_trial  # noqa: F401
    flint = True
  except ImportError:
    flint = False
  return {"flint": flint}


def main():
  path = os.environ["NOSGUI_OLEX2_STEP"]
  with open(path, encoding="utf-8") as f:
    step = json.load(f)
  try:
    os.chdir(step["folder"])
    out = globals()[step["do"]](step)
    out = dict({} if step["do"] == "probe" else _model(), ok=True, **out)
  except Exception as e:
    traceback.print_exc()
    out = {"ok": False, "error": str(e) or repr(e)}
  with open(path + ".out", "w", encoding="utf-8") as f:
    json.dump(out, f)


main()
