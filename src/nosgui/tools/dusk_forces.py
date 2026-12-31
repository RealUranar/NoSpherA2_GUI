"""Energies and forces for DUSK from a machine-learned potential or any other ASE calculator (dusk/external.hpp).

    python dusk_forces.py --mace MODEL.model [--device cpu|cuda]
    python dusk_forces.py --ase package.module:function      the function takes no arguments and returns an ASE calculator

Runs in the Python environment that has the model's package (for MACE: pip install mace-torch); DUSK starts it with this
command line and keeps it running. Models are trained by others and have licences of their own.
"""
import argparse, importlib, os, sys

HARTREE, BOHR = 27.211386245988, 0.529177210903  # eV, angstrom

answers = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
os.dup2(2, 1)  # what the packages print goes to stderr


def say(text):
    answers.write(text + "\n")
    answers.flush()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--mace", metavar="MODEL")
    g.add_argument("--ase", metavar="MODULE:FUNCTION")
    p.add_argument("--device", default="cpu")
    a = p.parse_args()
    try:
        from ase import Atoms
        if a.mace:
            if not os.path.isfile(a.mace):
                raise FileNotFoundError(f"no model file {a.mace}")
            from mace.calculators import MACECalculator
            calc, name = MACECalculator(model_paths=a.mace, device=a.device, default_dtype="float64"), os.path.basename(a.mace)
        else:
            module, _, function = a.ase.partition(":")
            sys.path.insert(0, os.getcwd())
            calc, name = getattr(importlib.import_module(module), function)(), a.ase
    except Exception as e:
        return say("error " + f"{type(e).__name__}: {e}".replace("\n", " "))
    say(f"dusk-forces 1 {name}")
    for head in sys.stdin:
        word, n, charge, mult = head.split()
        rows = [sys.stdin.readline().split() for _ in range(int(n))]
        try:
            m = Atoms([int(r[0]) for r in rows], [[float(x) * BOHR for x in r[1:]] for r in rows])
            m.info.update(charge=int(charge), spin=int(mult))  # MACE-OMOL and UMA: the spin is the multiplicity
            m.calc = calc
            f, e = m.get_forces(), m.get_potential_energy()
            say("\n".join([f"energy {float(e) / HARTREE:.17g}", *(" ".join(f"{-float(x) * BOHR / HARTREE:.17g}" for x in r) for r in f)]))
        except Exception as e:
            say("error " + f"{type(e).__name__}: {e}".replace("\n", " "))


main()
