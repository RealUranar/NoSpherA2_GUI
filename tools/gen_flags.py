"""Build src/nosgui/flags.json from NoSpherA2's wiki tables and its option parser.

usage: uv run python tools/gen_flags.py   (repo from NOS_REPO, default below)
"""
import json, os, re
from pathlib import Path

REPO = Path(os.environ.get("NOS_REPO", Path(__file__).resolve().parents[1] / ".nosphera2"))
OUT = Path(__file__).resolve().parents[1] / "src" / "nosgui" / "flags.json"

NBO_PARENTS = {"-nbo", "-nbo_external", "-nbo_native", "-nbo_parse", "-convert_to_47"}
PARSER = "Src/core/options_parse.cpp"
# the wiki row contradicts the parser (nbo.h: nrt_max_arrows = 2, read as a number after the flag)
OVERRIDE = {"-nrt_arrows": {"syntax": "<depth>", "default": "2"},
            "-dusk": {"flag": "-occ", "aliases": ["-dusk"]}}  # the name older libraries know too, and the one the program looks for
BLANK = {"aliases": [], "syntax": "", "nargs": "?", "default": "", "one_shot": False,
         "desc": "Not in the wiki; see the digest_* functions in Src/core/options_parse.cpp.", "section": "12. Undocumented"}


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
                # "Also `-x`, `-y`" names spellings of the row's first flag; several flags in the cell are separate options
                also = re.findall(r"`(-[\w-]+)`", " ".join(re.findall(r"Also ((?:`-[\w-]+`(?:, )?)+)", col.get("meaning", ""))))
                for k, span in enumerate(re.findall(r"`(-[^`]+)`", c[0])):
                    name, _, syntax = span.partition(" ")
                    f = flags.setdefault(norm(name), {
                        "flag": name, "aliases": [], "syntax": syntax.strip(), "nargs": col.get("arguments", "0" if not syntax else "?"),
                        "default": col.get("default", ""), "desc": col.get("meaning", ""), "section": section, "one_shot": False})
                    if k == 0:
                        f["aliases"] += [a for a in also if norm(a) != norm(name)]
    return flags


def parser_branches():
    """{flag: branch source} for every `temp == "-x"` test in the digest_* functions."""
    src = (REPO / PARSER).read_text(encoding="utf-8")
    body = src[src.index("bool options::digest_io_options"):src.index("const char *owning_analysis")]
    parts = re.split(r"\n\s*(?:else\s+)?if\s*\(\s*temp\s*==", body)
    # each part starts right after its first `temp ==`; aliases follow as `|| temp == "-y"`
    return {norm(s): p for p in parts for s in re.findall(r'\A\s*"(-[A-Za-z]\w*)"|temp == "(-[A-Za-z]\w*)"', p)
            for s in s if s}


def nbo_suboptions():
    """The tokens the NBO handlers read after their parent flag (nbo_family_suboptions())."""
    src = (REPO / PARSER).read_text(encoding="utf-8")
    body = src[src.index("&nbo_family_suboptions()"):]
    return set(re.findall(r'"(-\w+)"', body[:body.index("};")])) - NBO_PARENTS


def parser_literals():
    # digest_options itself names the flags look_for_debug() reads (-v, -debug, -h, ...)
    src = (REPO / PARSER).read_text(encoding="utf-8")
    loop = src[src.index("void options::digest_options"):src.index("void options::loadXCWsettings")]
    return set(parser_branches()) | nbo_suboptions() | set(re.findall(r'temp == "(-+[A-Za-z]\w*)"', loop))


def nbo_arity():
    """{flag: "0"|"1"} for the NBO handlers' `arguments[j] == "-x"` branches: does the branch read the next token?"""
    src = (REPO / PARSER).read_text(encoding="utf-8")
    return {m[1]: "1" if "arguments[j + 1]" in m[2] else "0"
            for m in re.finditer(r'arguments\[j\] == "(-\w+)"\)\s*\{?([^;]*;)', src)}


def grid_presets():
    """Analyses that set resolution/radius to their own numbers where they are read: a -resolution or
    -radius must come after them (Troubleshooting.md, under the "Flag order matters" table)."""
    return {f for f, p in parser_branches().items()
            if re.search(r"properties\.resolution\s*=\s*[\d.]+;", p) and not re.search(r"finished\s*=\s*true", p)}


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
    for name in one_shot():
        flags[next(k for k, f in flags.items() if name == k or name in map(norm, f["aliases"]))]["one_shot"] = True
    subs, grid, arity = nbo_suboptions(), grid_presets(), nbo_arity()
    for k, f in flags.items():
        if k in subs and k in arity:
            f["nargs"] = arity[k]  # the parser, where it can be seen, wins over the wiki
        f.update(OVERRIDE.get(k, {}))
        f["nbo_sub"] = k in subs
        f["sets_grid"] = k in grid
    return list(flags.values())


if __name__ == "__main__":
    out = build()
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(out)} flags, {sum(f['one_shot'] for f in out)} one-shot, "
          f"{sum(f['section'].startswith('12.') for f in out)} undocumented -> {OUT}")
