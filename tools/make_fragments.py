"""Makes src/nosgui/fragments.json, the geometries of the molecule builder's library: the SMILES below, a first geometry
from build.relax and an optimisation with DUSK (B3LYP/def2-SVP). A fragment binds through its first atom.

    python tools/make_fragments.py WORK_FOLDER NoSpherA2.dll     (finished molecules in WORK_FOLDER are taken as they are)
"""
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from nosgui import build as B, dusk, fragments as F
from nosgui.crystal import write_xyz
from nosgui.cube import ANGSTROM
from nosgui.structure import ELEMENTS, load_structure
from nosgui.worker import command, environment

LIBRARY = {"Rings": """
Benzene c1ccccc1
Cyclopropane C1CC1
Cyclobutane C1CCC1
Cyclopentane C1CCCC1
Cyclohexane C1CCCCC1
Cycloheptane C1CCCCCC1
Cyclohexene C1=CCCCC1
Cyclopentadiene C1C=CC=C1
Naphthalene c1ccc2ccccc2c1
Anthracene c1ccc2cc3ccccc3cc2c1
Pyridine c1cccnc1
Pyrimidine c1ncccn1
Pyrazine c1nccnc1
Pyrrole c1ccc[nH]1
Furan c1ccco1
Thiophene c1cccs1
Imidazole c1c[nH]cn1
Pyrazole c1cn[nH]c1
Oxazole c1ncco1
Thiazole c1nccs1
Indole c1c[nH]c2ccccc12
Quinoline c1ccc2ccccc2n1
Pyrrolidine N1CCCC1
Piperidine N1CCCCC1
Piperazine N1CCNCC1
Morpholine N1CCOCC1
Tetrahydropyran C1CCCCO1
Norbornane C1CC2CCC1C2
Adamantane C12CC3CC(C1)CC(C3)C2
""", "Groups": """
n-Propyl C(CC)
n-Butyl C(CCC)
Allyl C(C=C)
Cyclohexyl C1CCCCC1
Ethoxy O(CC)
tert-Butoxy OC(C)(C)C
Phenoxy Oc1ccccc1
Trifluoromethoxy OC(F)(F)F
Methyl_ester C(=O)OC
Ethyl_ester C(=O)OCC
Dimethylamino N(C)C
Acetamido N(C(=O)C)
Azide N=[N+]=[N-]
Isocyanate N=C=O
Isothiocyanate N=C=S
Sulfonic_acid [SH](=O)(=O)O
Sulfonamide [SH](=O)(=O)N
Methylthio SC
Phosphonic_acid [PH](=O)(O)O
Diphenylphosphino P(c1ccccc1)c1ccccc1
Boronic_acid B(O)O
Pinacolboronate_Bpin B1OC(C)(C)C(C)(C)O1
""", "Protecting_groups": """
Acetyl_Ac C(=O)C
Benzoyl_Bz C(=O)c1ccccc1
Pivaloyl_Piv C(=O)C(C)(C)C
Benzyl_Bn Cc1ccccc1
4-Methoxybenzyl_PMB Cc1ccc(OC)cc1
Boc C(=O)OC(C)(C)C
Cbz C(=O)OCc1ccccc1
Fmoc C(=O)OCC1c2ccccc2-c2ccccc12
Trimethylsilyl_TMS [SiH](C)(C)C
tert-Butyldimethylsilyl_TBS [SiH](C)(C)C(C)(C)C
Triisopropylsilyl_TIPS [SiH](C(C)C)(C(C)C)C(C)C
Mesyl_Ms [SH](=O)(=O)C
Tosyl_Ts [SH](=O)(=O)c1ccc(C)cc1
Triflyl_Tf [SH](=O)(=O)C(F)(F)F
Methoxymethyl_MOM COC
Tetrahydropyranyl_THP C1CCCCO1
""", "Ligands": """
Carbonyl_CO [C-]#[O+]
Cyanide_CN⁻ [C-]#N
Aqua_H₂O O
Ammine_NH₃ N
Acetonitrile_MeCN N#CC
Pyridine_py n1ccccc1
Trimethylphosphine_PMe₃ P(C)(C)C
Triphenylphosphine_PPh₃ P(c1ccccc1)(c1ccccc1)c1ccccc1
N-heterocyclic_carbene_IMe [c-]1n(C)cc[n+]1C
Ethylenediamine_en N~CCN~
2,2'-Bipyridine_bpy n1~ccccc1-c1ccccn1~
1,10-Phenanthroline_phen n1cccc2ccc3cccnc3c12
Acetylacetonate_acac⁻ [O-]~C(C)=CC(C)=O~
Acetate_OAc⁻ [O-]C(=O)C
Oxalate_ox²⁻ [O-]~C(=O)C(=O)[O-]~
Cyclopentadienide_Cp⁻ [cH-]1cccc1
""", "Amino_acids": """
Glycine_Gly NCC(=O)O
Alanine_Ala N[C@@H](C)C(=O)O
Valine_Val N[C@@H](C(C)C)C(=O)O
Leucine_Leu N[C@@H](CC(C)C)C(=O)O
Isoleucine_Ile N[C@@H]([C@@H](C)CC)C(=O)O
Methionine_Met N[C@@H](CCSC)C(=O)O
Proline_Pro N1CCC[C@H]1C(=O)O
Phenylalanine_Phe N[C@@H](Cc1ccccc1)C(=O)O
Tyrosine_Tyr N[C@@H](Cc1ccc(O)cc1)C(=O)O
Tryptophan_Trp N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O
Serine_Ser N[C@@H](CO)C(=O)O
Threonine_Thr N[C@@H]([C@@H](C)O)C(=O)O
Cysteine_Cys N[C@@H](CS)C(=O)O
Asparagine_Asn N[C@@H](CC(=O)N)C(=O)O
Glutamine_Gln N[C@@H](CCC(=O)N)C(=O)O
Aspartic_acid_Asp N[C@@H](CC(=O)O)C(=O)O
Glutamic_acid_Glu N[C@@H](CCC(=O)O)C(=O)O
Lysine_Lys N[C@@H](CCCCN)C(=O)O
Arginine_Arg N[C@@H](CCCNC(=N)N)C(=O)O
Histidine_His N[C@@H](Cc1c[nH]cn1)C(=O)O
""", "Solvents": """
Water O
Methanol OC
Ethanol OCC
Acetonitrile CC#N
Acetone CC(=O)C
Dimethyl_sulfoxide_DMSO CS(=O)C
Dimethylformamide_DMF C(=O)N(C)C
Tetrahydrofuran_THF C1CCCO1
1,4-Dioxane C1COCCO1
Diethyl_ether CCOCC
Ethyl_acetate CC(=O)OCC
Dichloromethane C(Cl)Cl
Chloroform C(Cl)(Cl)Cl
Toluene Cc1ccccc1
n-Hexane CCCCCC
"""}


def read(smiles):
    """(molecule without places, {centre: (its neighbours in order, True for @@)}, the atoms marked ~: a chelate's two)."""
    z, q, hs, aro, bonds, order, hand, mark = [], [], [], [], [], {}, {}, []
    back, last, kind, rings = [], None, None, {}

    def bond(i, j, o):
        bonds.append((i, j, {"-": 1, "=": 2, "#": 3}[o] if o else 1.5 if aro[i] and aro[j] else 1))
    for t in re.findall(r"\[[^]]+\]|Cl|Br|[BCNOPSFIbcnops]|[-=#()~]|\d", smiles):
        if t == "(":
            back.append(last)
        elif t == ")":
            last = back.pop()
        elif t in "-=#":
            kind = t
        elif t == "~":
            mark.append(last)
        elif t.isdigit():
            if t in rings:
                i, o, slot = rings.pop(t)
                bond(i, last, kind or o)
                order[i][slot] = last
                order[last].append(i)
            else:
                rings[t] = last, kind, len(order[last])
                order[last].append(None)
            kind = None
        else:
            m = re.fullmatch(r"\[([A-Za-z][a-z]?)(@{0,2})(H?)([+-]?)\]", t)
            el, at, h, c = m.groups() if m else (t, "", None, "")
            i = len(z)
            z.append(ELEMENTS[el.capitalize()][0])
            aro.append(el.islower())
            q.append({"+": 1, "-": -1, "": 0}[c])
            hs.append(None if h is None else len(h))
            order[i] = []
            if last is not None:
                bond(last, i, kind)
                order[last].append(i)
                order[i].append(last)
            if at:
                order[i].append("H")
                hand[i] = at == "@@"
            last, kind = i, None
    mol = B.make(z, np.zeros((len(z), 3)), bonds, q)
    for i, h in enumerate(hs):
        for _ in range(B.missing(mol, i) if h is None else h):
            n = len(mol.z)
            mol = B.make((*mol.z, 1), (*mol.xyz, (0, 0, 0)), (*mol.bonds, (i, n, 1)), (*mol.charges, 0))
    centres = {i: ([B._own_h(mol, i)[0] if k == "H" else k for k in order[i]], cw) for i, cw in hand.items()}
    return mol, centres, mark


def shape(smiles):
    """A first geometry: the best of several random starts, with every centre of the hand asked for."""
    mol, centres, mark = read(smiles)
    n, best = len(mol.z), None
    if n == 1:
        return mol
    for seed in range(300):
        x = np.random.default_rng(seed).normal(0, 1.5 * ANGSTROM * n**(1 / 3), (n, 3))
        if mark:  # the two donors start side by side
            x[mark[1]] = x[mark[0]] + 2
        m = B.relax(mol, 600, x)
        y = np.array(m.xyz)
        hands = [(np.linalg.det([y[k] - y[i] for k in nb[1:]]) > 0) == cw for i, (nb, cw) in centres.items()]
        if len(hands) == 1 and not hands[0]:
            m, hands = B.make(m.z, y * [1, 1, -1], m.bonds, m.charges), [True]
        if not all(hands) or B.strained(m) or mark and not 2.3 < np.linalg.norm(y[mark[0]] - y[mark[1]]) / ANGSTROM < 3.2:
            continue
        d = np.linalg.norm(y[:, None] - y[None], axis=-1) / ANGSTROM
        cost = np.exp(-np.maximum(d[np.triu_indices(n, 1)], 2.2) / 0.3).sum() + 0.02 * sum(
            abs(d[i, j] - B.typical(m, i, j, o) / ANGSTROM) for i, j, o in m.bonds)
        best = min(best or (np.inf, None), (cost, m), key=lambda b: b[0])
        if seed > 30:
            break
    return best[1]


def optimised(job):
    name, group, smiles, work, dll = job
    folder = work / re.sub(r"\W", "_", f"{group}_{name}", flags=re.A)
    done, mol = folder / "m.opt.xyz", shape(smiles)
    if len(mol.z) > 1 and not (folder / "ok").exists():
        folder.mkdir(parents=True, exist_ok=True)
        write_xyz(B.structure(mol, None), folder / "m.xyz", "")
        dusk.write_input(folder / "m.toml", {"input": "m.xyz", "task": "opt", "method": "b3lyp", "basis": "def2-svp",
                                             "charge": mol.charge, "multiplicity": 1})
        r = subprocess.run(command(), input=json.dumps({"dll": dll, "cwd": str(folder), "argv": ["-occ", "m.toml"]}), text=True,
                           capture_output=True, cwd=folder, env={**environment(), "OMP_NUM_THREADS": "8"})
        if r.returncode:
            print("FAILED", name, r.stdout[-300:], r.stderr[-300:], flush=True)
            return None
        (folder / "ok").touch()
    if len(mol.z) > 1:
        mol = B.make(mol.z, load_structure(done).xyz, mol.bonds, mol.charges)
    far = max((abs(np.linalg.norm(np.subtract(mol.xyz[i], mol.xyz[j])) / B.typical(mol, i, j, o) - 1) for i, j, o in mol.bonds), default=0)
    print(f"{name}: {mol.formula}, {len(mol.z)} atoms, largest deviation of a bond {far:.0%}", flush=True)
    return F.to_dict(B.Fragment(name.replace("_", " "), F.flat(mol), 0, group.replace("_", " ")))


if __name__ == "__main__":
    work, dll = Path(sys.argv[1]).resolve(), str(Path(sys.argv[2]).resolve())
    jobs = [(*reversed(line.rsplit(" ", 1)[:1]), g, line.rsplit(" ", 1)[1], work, dll) for g, t in LIBRARY.items() for line in t.strip().splitlines()]
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 8) // 16)) as pool:
        made = list(pool.map(optimised, jobs))
    if None not in made:
        out = Path(__file__).parents[1] / "src/nosgui/fragments.json"
        out.write_text("[\n" + ",\n".join(json.dumps(d, ensure_ascii=False) for d in made) + "\n]\n", encoding="utf-8", newline="\n")
        print(f"{len(made)} fragments in {out}")
