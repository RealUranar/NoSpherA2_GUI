"""Build src/nosgui/dusk_data.json, the lists the DUSK panel offers, from NoSpherA2's sources:
- keys: the TOML keys the -occ driver reads (Src/core/wfn/ccsd_density.cpp, wavefunction_from_toml);
- functionals: DUSK's aliases (dusk/src/dft/xc.cpp, kAlias) with the libxc functionals they stand for;
- double_hybrids: the double hybrids DUSK has a density for (dusk/src/dft/xc.cpp, dh_table), names without '-' and '_';
- basis: NoSpherA2's built-in basis-set library (Src/basis_data.cpp, which NoSpherA2's build writes: the clone must have been built once), each name with its spherical functions per
  element; orbital sets without their "-basis" suffix, as DUSK resolves them;
- ecp: per .gbs file of DUSK (dusk/data/basis), the core electrons its ECP replaces per atomic number.

usage: uv run python tools/gen_dusk.py   (repo from NOS_REPO, default below)
then tools/check_dusk_basis.py, which runs every basis set: the panel offers only those it found right.
"""
import json, os, re
from pathlib import Path
from nosgui.structure import ELEMENTS

REPO = Path(os.environ.get("NOS_REPO", Path(__file__).resolve().parents[1] / ".nosphera2"))
OUT = Path(__file__).resolve().parents[1] / "src" / "nosgui" / "dusk_data.json"


def functionals():
    text = (REPO / "dusk/src/dft/xc.cpp").read_text(encoding="utf-8")
    block = re.search(r"kAlias = \{(.*?)\};", text, re.S)[1]
    return dict(re.findall(r'\{"([^"]+)",\s*"([^"]+)"\}', block))


def double_hybrids():
    text = (REPO / "dusk/src/dft/xc.cpp").read_text(encoding="utf-8")
    block = re.search(r"dh_table\(\) \{(.*?)\n  \};", text, re.S)
    return re.findall(r'^\s*\{"(\w+)",', block[1], re.M) if block else []  # none before DUSK had them


def basis_sets():
    """name -> {Z: spherical basis functions}; an element's shells are its primitives' distinct shell indices."""
    text = (REPO / "Src/basis_data.cpp").read_text(encoding="utf-8")
    prims = {m[1]: [(int(t), int(s)) for t, s in re.findall(r"\{-?\d+, (\d+), [^,]+, [^,]+, (\d+)\}", m[2])]
             for m in re.finditer(r"SimplePrimitive (\w+)_primitives\[\] = \{(.*?)\n\};", text, re.S)}
    counts = {m[1]: [int(x) for x in re.findall(r"\d+", m[2])]
              for m in re.finditer(r"std::array<int, 118> (\w+)_counts \{\{(.*?)\}\};", text, re.S)}
    out = {}
    for m in re.finditer(r'BasisSetMetadata \w+_metadata = \{\s*"([^"]+)",\s*(\w+)_primitives,\s*[^,]+,\s*(\w+)_counts', text):
        name, p, i, nbf = m[1], prims[m[2]], 0, {}
        if name != name.lower() or "_" in name:  # get_basis_set lower-cases the name and turns '_' into '-': unreachable
            continue
        for z, n in enumerate(counts[m[3]], 1):
            if n:
                nbf[str(z)] = sum(2 * t + 1 for t, _ in set(p[i:i + n]))
            i += n
        out[name.removesuffix("-basis")] = nbf
    return dict(sorted(out.items()))


def ecps():
    out = {}
    for p in sorted((REPO / "dusk/data/basis").glob("*.gbs")):
        e = {ELEMENTS[m[1].capitalize()][0]: int(m[2])
             for m in re.finditer(r"^([A-Za-z]{1,2})-ECP\s+\d+\s+(\d+)", p.read_text(encoding="utf-8"), re.M)}
        out[p.stem.lower()] = {str(z): n for z, n in sorted(e.items())}
    return out


def keys():
    """The TOML keys the -occ driver reads ("scf.<key>", or top-level); any other key stops the run."""
    text = (REPO / "Src/core/wfn/ccsd_density.cpp").read_text(encoding="utf-8")
    return sorted(set(re.findall(r'(?:take|integer)\("([\w.\-]+)"', text[text.index("WFN wavefunction_from_toml"):])))


def build():
    return {"keys": keys(), "functionals": functionals(), "double_hybrids": double_hybrids(), "basis": basis_sets(), "ecp": ecps()}


def dump(d):
    """One line per basis set, so that a diff shows which set changed."""
    sets = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in d["basis"].items())
    return json.dumps({**d, "basis": "@"}, indent=1).replace('"@"', "{\n" + sets + "\n }") + "\n"


if __name__ == "__main__":
    OUT.write_text(dump(build()), encoding="utf-8")
    print(OUT)
