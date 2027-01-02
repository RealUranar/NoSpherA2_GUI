"""Quick sanity checks around a form-factor table: counts and sums read from headers and the log, no extra run."""
import contextlib, functools, itertools, os, re
from pathlib import Path

from nosgui.results import read_log, tsc_summary

_SCHEMES = {"hirshfeld": "Hirshfeld", "becke": "Becke", "tfvc": "TFVC", "mbis": "MBIS", "embis": "EMBIS"}
_NAMES = {"CubePart": "Cube-partition", "ML": "SALTED", "Charge_RI": "RI-fit"}  # the one-column tables of other routes


def cif_atoms(path) -> int:
    """Atoms of the CIF's asymmetric unit, as NoSpherA2 reads them (all disorder parts, no dummy atoms)."""
    from nosgui.crystal import cif_blocks, read_crystal
    z = read_crystal(path).z
    block = next(b for _, b in cif_blocks(path) if "_atom_site_fract_x" in b)
    col = lambda tag: block[tag] if tag in block and len(block[tag]) == len(z) else ["."] * len(z)
    # a dummy (type Du, which reads as D, or Q peaks, or calc_flag dum) is no atom
    dummy = [f.lower() == "dum" or re.match(r"(du|q)", t if t not in "?." else l, re.I) is not None
             for t, l, f in zip(col("_atom_site_type_symbol"), col("_atom_site_label"), col("_atom_site_calc_flag"))]
    return sum(int(a > 0 and not d) for a, d in zip(z, dummy))


def wfn_atoms(path) -> int | None:
    """Atom count from the first lines of an .xyz, .fchk or .wfn; None for anything not that cheap to read (.gbw ...)."""
    ext = Path(path).suffix.lower()
    if ext not in (".xyz", ".fchk", ".fch", ".wfn"):
        return None
    try:
        with open(path, errors="replace") as f:
            head = list(itertools.islice(f, 40))
        if ext == ".xyz":
            return int(head[0].split()[0])
        pat = r"^Number of atoms\s+I\s+(\d+)" if ext != ".wfn" else r"(\d+)\s+NUCLEI"
        return next(int(m[1]) for l in head if (m := re.search(pat, l)))
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def atom_count_note(wfn, cif) -> str | None:
    """A warning when the wavefunction and the CIF's asymmetric unit have different atom counts (not a block: a molecule
    on a symmetry element legitimately has more)."""
    n = wfn_atoms(wfn)
    try:
        m = cif_atoms(cif) if n is not None else None
    except (OSError, ValueError):
        return None
    if m is None or n == m:
        return None
    what = "the .xyz file" if Path(wfn).suffix.lower() == ".xyz" else "the wavefunction"
    return (f"{what} has {n} atom{'s' * (n != 1)}, the CIF's asymmetric unit {m}. Atoms are matched by position: fine for a "
            "molecule on a symmetry element, otherwise check both describe the same molecule.")


# From this atomic number on, how many core electrons a calculation of the kind leaves out (NoSpherA2's constants.h,
# ECP_electrons, _xTB and _pTB), under the name the tasks' "Core potentials" gives it
_CORES = {"def2 ECPs (ORCA)": ((1, 0), (37, 28), (55, 46), (58, 28), (72, 60), (87, 78), (89, 60)),
          "Cores of an xTB calculation": ((1, 0), (3, 2), (11, 10), (19, 18), (30, 28), (37, 36), (48, 46), (55, 54),
                                          *((z, z - 3) for z in range(58, 72)), (72, 68), (80, 78), (87, 0)),
          "Cores of a pTB calculation": ((1, 0), (5, 2), (13, 10), (31, 28), (49, 46), (72, 60), (81, 78), (87, 0))}


def element(label) -> str | None:
    """The element an atom label starts with; "Ha" and "Hb" are hydrogens. A guess: "Ca1" may be an alpha carbon."""
    from nosgui.structure import ELEMENTS
    m = re.match(r"[A-Z][a-z]?", label)
    return m and (m[0] if m[0] in ELEMENTS else m[0][0])


def missing_cores(labels, charge) -> str | None:
    """The kind of calculation (a "Core potentials" choice) whose left-out core electrons are just what the summed
    charge of these atoms is short of; None when it is not."""
    from nosgui.structure import ELEMENTS
    z = [ELEMENTS.get(element(l), (0,))[0] for l in labels]
    for name, table in _CORES.items():
        n = sum(next((c for first, c in reversed(table) if a >= first), 0) for a in z)
        if n and abs(charge - n) < 0.5:
            return name


def _once(f):
    """f(path) read once per version of the file; a file that cannot be read gives None."""
    @functools.lru_cache(maxsize=32)
    def read(path, stamp):
        try:
            return f(path)
        except (OSError, ValueError, KeyError, IndexError, StopIteration):
            return None

    def cached(path):
        try:
            st = os.stat(path)
        except (OSError, TypeError):
            return None
        return read(str(path), (st.st_mtime_ns, st.st_size))
    return cached


@_once
def file_doubt(path):
    """Why a chosen file is probably not what it should be: it is empty, or a CIF without a unit cell. None when it looks right."""
    p = Path(path)
    if not p.is_file():
        return None
    if not p.stat().st_size:
        return f"{p.name} is empty."
    if p.suffix.lower() == ".cif" and not re.search(rb"_cell[._]length_a\b", p.read_bytes(), re.I):
        return f"{p.name} has no unit cell, so it is not the CIF of a crystal structure."
    from nosgui.biomol import is_mmcif
    if p.suffix.lower() == ".cif" and is_mmcif(p.read_bytes()):
        return f"{p.name} is a macromolecule's mmCIF without fractional coordinates, not the CIF of a crystal structure."


@_once
def close_atoms(path):
    """The sentence when two atoms of an .xyz are closer than 0.4 Å (two positions of a disorder, a copying mistake); else None."""
    if Path(path).suffix.lower() != ".xyz":
        return None
    import numpy as np
    from nosgui.structure import ANGSTROM, close_pairs, load_structure
    s = load_structure(path)
    if len(p := close_pairs(s.xyz, np.full(len(s.z), 0.2 * ANGSTROM))):
        a, b = p[0]
        return f"{s.labels[a]} and {s.labels[b]} in {Path(path).name} are only {np.linalg.norm(s.xyz[a] - s.xyz[b]) / ANGSTROM:.2f} Å apart."


@_once
def cif_parts(path):
    """The disorder parts (without 0) of a CIF's atoms; None when it cannot be read."""
    from nosgui.crystal import parts, read_crystal
    return parts(read_crystal(path))


@_once
def orbital_head(path):
    """{"alpha", "beta": how many orbitals (a closed shell: beta 0), "cartesian": it has Cartesian d or f shells, other than
    those NoSpherA2 writes for a spherical basis set and reads back as such (its first line is TITLE)} from the
    lines of a .fchk before its coefficients or the header of a .wfn (alpha is then all of them); None for other files."""
    ext, out, types = Path(path).suffix.lower(), {"alpha": 0, "beta": 0, "cartesian": False}, False
    if ext not in (".fchk", ".fch", ".wfn"):
        return None
    with open(path, errors="replace") as f:
        if ext == ".wfn":
            return {**out, "alpha": next(int(m[1]) for l in itertools.islice(f, 40) if (m := re.search(r"(\d+)\s+MOL ORBITALS", l)))}
        own = next(f, "").strip() == "TITLE"
        for l in f:
            if types and l[:1] == " ":
                out["cartesian"] |= not own and any(int(t) > 1 for t in l.split())  # NoSpherA2 and Gaussian: pure shells are negative
                continue
            types = l.startswith("Shell types")
            if m := re.match(r"(Alpha|Beta) Orbital Energies\s+R\s+N=\s+(\d+)", l):
                out[m[1].lower()] = int(m[2])
            elif re.match(r"(Alpha|Beta) MO coefficients", l):
                break
    return out


def holds_file(folder, exts):
    """The folder or one below it holds a file of these extensions. shortcut: True after 2000 entries without one, so that a
    whole drive chosen by mistake does not hold up the window; NoSpherA2 then says it itself."""
    seen = 0
    for _, _, names in os.walk(folder):
        if any(n.lower().endswith(tuple(exts)) for n in names):
            return True
        if (seen := seen + len(names) + 1) > 2000:
            return True
    return False


def orbital_name(path, wfn):
    """What an orbital's cube shows: "Orbital 54 (beta 5)" for <wfn>_MO_53.cube, whose number counts from 0; "NBO 6, BD C2-C5"
    for an NBO or NLMO cube, from the table in the NoSpherA2_cube.log beside it. None when there is nothing to add."""
    path = Path(path)
    if not (m := re.search(r"_(MO|NBO|NLMO)_(\d+)$", path.stem)):
        return None
    if m[1] == "MO":
        n, head = int(m[2]) + 1, orbital_head(wfn) or {}
        spin = f" (alpha {n})" if n <= head.get("alpha", 0) else f" (beta {n - head.get('alpha', 0)})"
        return f"Orbital {n}{spin if head.get('beta') else ''}"
    try:
        log = read_log(path.with_name("NoSpherA2_cube.log"))
    except (OSError, ValueError):
        return None
    line = re.search(rf"^{m[1]} {m[2]} (.+?)(?:, [\d.]+ % parent NBO)?, atoms \(%\):", log, re.M)
    return line and f"{m[1]} {m[2]}, {line[1]}"


def log_warnings(logs) -> str:
    """The first three WARNING lines of a run's logs, or ""."""
    found = []
    for log in logs:
        with contextlib.suppress(OSError, ValueError):
            found += [l.strip() for l in read_log(log).splitlines() if "WARNING" in l and l.strip() not in found]
    return " ".join(found[:3])


def charge_tables(text: str, partition=None) -> list[dict]:
    """Each "Table of Charges in electrons" of a run log: {"scheme", "sum" (charges, e), "partitioned", "electrons"
    (the molecule's, from the last "Number of electrons:" before it, or None)}, with "ecp" (core electrons NoSpherA2 added
    to them) and "missing" (missing_cores) where they apply. A multi-column table (-all_charges) is
    read in the run's partition (`partition`, e.g. "hirshfeld"), else Hirshfeld, else its first column."""
    if (at := text.find("Table of Charges in electrons")) < 0:
        return []
    # only from the electron count before the first table: a long log is split into lines in milliseconds, not 100
    text = text[e if (e := text.rfind("Number of electrons:", 0, at)) >= 0 else at:]
    lines, out, electrons, ecp = text.splitlines(), [], None, 0
    for i, l in enumerate(lines):
        if m := re.match(r"Number of electrons:\s+(\S+)", l):
            electrons, ecp = float(m[1]), 0
        elif m := re.match(r"Number of ECP electrons:\s+(\d+)", l):
            ecp = int(m[1])
        if l.strip() != "Table of Charges in electrons" or i + 1 >= len(lines):
            continue
        schemes = lines[i + 1].split()[1:]
        if not schemes:
            continue
        want = _SCHEMES.get(partition or "", "Hirshfeld")
        col = schemes.index(want) if want in schemes else 0
        total, partitioned, j, labels = 0.0, None, i + 2, []
        while j < len(lines) and not lines[j].startswith("Total number of"):
            try:
                total += float(lines[j].split()[1 + col])
                labels.append(lines[j].split()[0])
            except (ValueError, IndexError):
                break
            j += 1
        if j < len(lines) and lines[j].startswith("Total number of"):
            if v := lines[j].split(":", 1)[1].strip():  # "... from cube: 182.0012", "... analytical Electrons: 182"
                partitioned = float(v)
            else:  # " Hirshfeld:  181.998665" lines, one per scheme (TFVC's is spelt TVFC)
                names = {schemes[col], "TVFC" if schemes[col] == "TFVC" else schemes[col]}
                for r in lines[j + 1:j + 1 + len(_SCHEMES)]:
                    if (t := r.split()) and t[0].rstrip(":") in names:
                        partitioned = float(t[1])
        out.append({"scheme": _NAMES.get(schemes[col], schemes[col]), "sum": total, "partitioned": partitioned,
                    "electrons": electrons, **({"ecp": ecp} if ecp else {}),
                    **({"missing": name} if not ecp and (name := missing_cores(labels, total)) else {})})
    return out


def salted_warnings(text: str) -> list[str]:
    """What a run log says about a density predicted by a SALTED model that does not cover the structure: the atoms it
    filled with spherical densities (the list wraps, each may carry its charge), a wrong electron count."""
    out = []
    for m in re.finditer(r"WARNING: \d+ atom\(s\) are NOT described by the SALTED model.*\n(?:!!! .*\n)??!!! atoms(?: \(charge\))?:"
                         r"(.*(?:\n!!! {6}.*)*)", text):
        a = re.sub(r"\n!!!|\([^)]*\)", " ", m[1]).split()
        out.append(f"The SALTED model does not describe {len(a)} atom{'s' * (len(a) != 1)}: {', '.join(a[:12])}"
                   + (f" and {len(a) - 12} more" if len(a) > 12 else "") + f". {'Its form factor is' if len(a) == 1 else 'Their form factors are'} "
                   "spherical (IAM), not aspherical: use a model that covers these elements and surroundings.")
    if "WARNING: the prediction misses the electron count" in text:
        out.append("The predicted density misses the electron count by more than 0.5 e: check the charge and whether the model covers "
                   "this structure.")
    return out


def merge_warning(text: str) -> str | None:
    """What the log of -merge says about reflections that not every table has."""
    m = re.search(r"WARNING: (\d+) reflection\(s\) are not in every table and are left out(?:, e\.g\. (-?\d+ -?\d+ -?\d+))?", text)
    return m and (f"{m[1]} reflection{'s' * (m[1] != '1')} not in every table {'is' if m[1] == '1' else 'are'} missing from the merged one"
                  + (f", for example {m[2]}" if m[2] else "") + ": make the tables again for the same reflections.")


def table_check(tsc, cif=None, logs=(), partition=None, charge=None) -> tuple[str, bool]:
    """One line for step 4 of a table job and whether it is a warning: scatterers against the CIF's asymmetric unit,
    a table without reflections, the electron balance of the log's charge table(s), atoms a SALTED model left spherical,
    and reflections a merge left out. charge: the one set for a wavefunction file, which decides its electrons itself."""
    parts, warn = [], False
    try:
        s = tsc_summary(tsc, count=False)
        n, none = len(s["scatterers"]), s["reflections"] == 0
    except Exception:  # advisory: a check that cannot be made never breaks step 4
        n, none = None, False
    try:
        m = cif_atoms(cif) if cif else None
    except Exception:
        m = None
    if n is not None and m is not None:
        warn = n != m
        parts.append(f"{n} scatterer{'s' * (n != 1)} in the table, {m} atom{'s' * (m != 1)} in the CIF's asymmetric unit"
                     + (": they differ, so check that every atom you refine has a form factor." if warn else "."))
    elif n is not None:
        parts.append(f"{n} scatterer{'s' * (n != 1)} in the table.")
    if none:
        parts, warn = ["The table holds no reflections, so a refinement cannot use it: check the reflection file, the resolution "
                       "limit and the index range.", *parts], True
    for log in logs:
        try:
            text = read_log(log)
            tables, warnings = charge_tables(text, partition), [*salted_warnings(text), *filter(None, [merge_warning(text)])]
        except Exception:
            continue
        if tables:
            many = len(tables) > 1
            for k, t in enumerate(tables, 1):
                s = f"{'Fragment %d: ' % k if many else ''}{t['scheme']} charges sum to {round(t['sum'], 3) + 0.0:+.3f} e"
                if t["partitioned"] is not None:
                    s += f"; {t['partitioned']:.3f} electrons partitioned" + (
                        f" of {t['electrons']:g}" + (f" in the file plus {t['ecp']} core electrons" if t.get("ecp") else "")
                        if t["electrons"] is not None else "")
                if t["scheme"] in ("SALTED", "RI-fit") and (off := abs(t["sum"] - round(t["sum"]))) > 0.1:
                    s += (f". That is {off:.2f} e away from a whole number: the density holds that much more or less than the "
                          "molecule's electrons")
                parts.append(s + ".")
                if t.get("missing"):
                    warnings.append(f"The charges add up to {t['sum']:+.0f} e, just the core electrons of these atoms: the wavefunction seems to "
                                    f"hold valence electrons only. Set Core potentials (ECP) to “{t['missing']}” and run again.")
                elif t.get("ecp") and abs(t["sum"] + t["ecp"]) < 0.5:
                    warnings.append(f"The charges add up to {t['sum']:+.0f} e: {t['ecp']} core electrons were added to a wavefunction that has "
                                    "them already. Set Core potentials (ECP) to Automatic and run again.")
                elif charge and abs(t["sum"] - charge) > 0.5:
                    warnings.append(f"Charge is set to {charge:+d}, but the electrons of the wavefunction give {round(t['sum']) or 0:+d}: the table "
                                    "is made from the wavefunction, so check that it is the right file.")
        if warnings:
            parts, warn = warnings + parts, True
        if tables or warnings:
            break
    return " ".join(parts), warn
