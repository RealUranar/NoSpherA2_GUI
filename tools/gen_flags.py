"""Build src/nosgui/flags.json from NoSpherA2's wiki tables and its option parser.

usage: uv run python tools/gen_flags.py   (repo from NOS_REPO, default below)
"""
import json, os, re
from pathlib import Path

REPO = Path(os.environ.get("NOS_REPO", r"C:\Users\Lukas\source\repos\NoSpherA2_TEST"))
OUT = Path(__file__).resolve().parents[1] / "src" / "nosgui" / "flags.json"

# wiki rows that disagree with the parser (convenience.cpp), or flags the wiki does not list
OVERRIDES = {
    "-hirsh": {"syntax": "<atom-index>", "nargs": "1", "desc": "Hirshfeld weight cube of one atom, written as <stem>_hirsh.cube."},
    "-ri_cube": {"syntax": "<coef.npy>", "nargs": "1"},
    "-refine": {"desc": "Takes a value unconditionally: always give [acc], or the next flag is read as a number."},
    "-ECP": {"syntax": "[mode]", "nargs": "0-1"},
    "-BECKE": {"alias_of": "-becke"},
    "-Ecp": {"alias_of": "-ECP"},
    "-ecp": {"alias_of": "-ECP"},
    "-adaptive_step": {"nargs": "0", "desc": "Enable the adaptive basin step (convenience.cpp:2854)."},
    "-no_adaptive_step": {"nargs": "0", "desc": "Disable the adaptive basin step (convenience.cpp:2852)."},
    "-basin_analytic": {"nargs": "0", "desc": "Accepted and ignored: analytic basin walking is the default (convenience.cpp:2840)."},
    "-basin_gpu": {"nargs": "0", "desc": "Force the streaming QTAIM basin evaluation onto the GPU (convenience.cpp:2846)."},
    "-no_basin_gpu": {"nargs": "0", "desc": "Keep the streaming QTAIM basin evaluation off the GPU (convenience.cpp:2848)."},
    "-basin_step": {"syntax": "<scale>", "nargs": "1", "desc": "Basin trajectory step scale (convenience.cpp:2842)."},
    "-basin_timing": {"nargs": "0", "desc": "Print per-stage wall-clock timings of the basin analysis (convenience.cpp:2844)."},
    "-beta_spheres": {"nargs": "0", "desc": "Enable beta spheres in the basin analysis (convenience.cpp:2856)."},
    "-no_beta_spheres": {"nargs": "0", "desc": "Disable beta spheres in the basin analysis (convenience.cpp:2850)."},
    "-fba": {"syntax": "<wfn>", "nargs": "1", "desc": "FBA run on this wavefunction, resolution 0.05 and radius 3.0 (convenience.cpp:3476)."},
    "-nbo_cube": {"syntax": "<list>", "nargs": "1", "desc": "Write <wfn>_NBO_<n>.cube for the NBOs in <list> (convenience.cpp:3992)."},
    "-nlmo_cube": {"syntax": "<list>", "nargs": "1", "desc": "Write <wfn>_NLMO_<n>.cube for the NLMOs in <list> (convenience.cpp:3992)."},
    "-nbo_lewis": {"syntax": "<file.json>", "nargs": "1", "desc": "Lewis structure to use for the NBO analysis (convenience.cpp:3996)."},
    "-no_date": {"nargs": "0", "desc": "No date, GPU notes or timings in the log (convenience.cpp:2972)."},
    "-no_date_but_gpu": {"nargs": "0", "desc": "As -no_date but keep the GPU notes (convenience.cpp:2974)."},
    "-no_spin_eli": {"nargs": "0", "desc": "Skip the spin-resolved ELI-D basins (convenience.cpp:2838)."},
    "-rgbi_legacy_cutoff": {"nargs": "0", "desc": "RGBI with the old occupation-threshold cutoff (convenience.cpp:4020)."},
    "-salted_ecp": {"syntax": "<model> <out> <mode>", "nargs": "3", "desc": "Write a SALTED model with ECP mode <mode> (convenience.cpp:3159)."},
    "-salted_fold": {"syntax": "<model> <out>", "nargs": "2", "desc": "Fold a SALTED model file (convenience.cpp:3153)."},
    "-tune": {"syntax": "NAME[=VALUE]", "nargs": "1", "desc": "Set a tuning knob; position-independent, repeatable (convenience.cpp:4378)."},
    # look_for_debug(), outside the digesters
    "-v": {"nargs": "0", "desc": "Verbose output.", "section": "11. Diagnostics, testing and developer flags"},
    "-v2": {"nargs": "0", "desc": "More verbose output.", "section": "11. Diagnostics, testing and developer flags"},
    "-debug": {"nargs": "0", "desc": "Debug output.", "section": "11. Diagnostics, testing and developer flags"},
}
NBO_PARENTS = {"-nbo", "-nbo_native", "-nbo_parse", "-convert_to_47"}
BLANK = {"aliases": [], "syntax": "", "nargs": "?", "default": "", "one_shot": False,
         "desc": "Not in the wiki; see the digest_* functions in Src/core/convenience.cpp.", "section": "12. Undocumented"}


def norm(flag):
    # the parser turns every '-' after the leading one into '_' (digest_options)
    return flag[0] + flag[1:].replace("-", "_") if len(flag) > 1 and flag[1].isalpha() else flag


def cells(row):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row.strip())[1:-1]]


def wiki_flags():
    text = (REPO / "docs/wiki/Command-Reference.md").read_text(encoding="utf-8")
    flags, section, header = {}, None, None
    for line in text.splitlines():
        if m := re.match(r"## (\d+)\. (.*)", line):
            section = f"{m[1]}. {m[2].replace('`', '')}"
        elif line.startswith("## "):
            section = None
        elif section and line.startswith("|"):
            c = cells(line)
            if c[0] == "Flag":
                header = [h.lower() for h in c]
            elif c[0].startswith("`-") and header:
                col = dict(zip(header, c))
                names = re.findall(r"`(-[^`\s]+)", c[0])
                syntax = c[0].split("`")[1][len(names[0]):].strip()
                also = re.findall(r"Also `(-[\w-]+)`", col.get("meaning", ""))
                f = flags.setdefault(norm(names[0]), {
                    "flag": names[0], "aliases": [], "syntax": syntax, "nargs": col.get("arguments", "0" if not syntax else "?"),
                    "default": col.get("default", ""), "desc": col.get("meaning", ""), "section": section, "one_shot": False})
                f["aliases"] += [n for n in names[1:] + also if norm(n) != norm(names[0])]
    return flags


def parser_branches():
    """{flag: branch source} for every `temp == "-x"` test in the digest_* functions."""
    src = (REPO / "Src/core/convenience.cpp").read_text(encoding="utf-8")
    body = src[src.index("bool options::digest_io_options"):src.index("void options::digest_options")]
    parts = re.split(r"\n\s*(?:else\s+)?if\s*\(\s*temp\s*==", body)
    # each part starts right after its first `temp ==`; aliases follow as `|| temp == "-y"`
    return {norm(s): p for p in parts for s in re.findall(r'\A\s*"(-[A-Za-z]\w*)"|temp == "(-[A-Za-z]\w*)"', p)
            for s in s if s}


def nbo_suboptions():
    """The tokens the NBO handlers read after their parent flag (nbo_family_suboptions())."""
    src = (REPO / "Src/core/convenience.cpp").read_text(encoding="utf-8")
    body = src[src.index("&nbo_family_suboptions()"):]
    return set(re.findall(r'"(-\w+)"', body[:body.index("};")])) - NBO_PARENTS


def parser_literals():
    return set(parser_branches()) | nbo_suboptions()


def one_shot():
    # the wiki's list plus every branch that ends the parse itself
    text = (REPO / "docs/wiki/Troubleshooting.md").read_text(encoding="utf-8")
    para = text[text.index("**One-shot options**"):]
    para = para[:para.index("\n\n")]
    return {norm(f) for f in re.findall(r"`(-[\w-]+)", para)} | \
        {f for f, p in parser_branches().items() if re.search(r"finished\s*=\s*true", p)}


def build():
    flags = wiki_flags()
    known = set(flags) | {norm(a) for f in flags.values() for a in f["aliases"]}
    for name in sorted(parser_literals() - known):
        flags[name] = {"flag": name, **BLANK}
    for name, o in OVERRIDES.items():
        if "alias_of" in o:
            flags.pop(name, None)
            flags[o["alias_of"]]["aliases"].append(name)
        else:
            flags.setdefault(name, {"flag": name, **BLANK}).update(o)
    for name in one_shot():
        flags[next(k for k, f in flags.items() if name == k or name in map(norm, f["aliases"]))]["one_shot"] = True
    subs = nbo_suboptions()
    for k, f in flags.items():
        f["nbo_sub"] = k in subs
    return list(flags.values())


if __name__ == "__main__":
    out = build()
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(out)} flags, {sum(f['one_shot'] for f in out)} one-shot, "
          f"{sum(f['section'].startswith('12.') for f in out)} undocumented -> {OUT}")
