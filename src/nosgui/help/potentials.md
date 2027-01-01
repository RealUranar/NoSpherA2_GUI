# Machine-learned potentials: a faster search for reaction paths

A search for a reaction path or for transition states needs the energy and the forces of hundreds of structures. With an
expensive functional or a larger molecule that takes hours. A machine-learned potential such as MACE has learned these
numbers from millions of calculations and gives them in a fraction of a second.

So the work is shared: **the model searches, DUSK calculates.** DUSK asks the model for energies and forces while it looks for
the way, and then computes what was found itself, with the method and basis set you chose: minima, transition states, barriers,
frequencies and the wavefunction. No energy of the model ends up in your result.

## Use one

1. *File › Machine-learned potentials…*, then **Install one…** (below), or **Add one I have**.
2. On the [DUSK page](help:dusk#reactions) choose **Reaction path**, **Transition states** or **Explore**.
3. Under **Search with** choose the model instead of *DUSK*. The line below says who computes what.

The choice is grey when no potential is set up, or when the NoSpherA2 library in use cannot do it yet (it needs one that reads
`path_external`). The line below then says which of the two it is.

## When it is worth it

- **Worth it** with an expensive functional and a large basis set, or with an NVIDIA GPU for the model. In one trial (a proton
  moving in triazole, ωB97M-V/def2-TZVP, no GPU) the run took 80 seconds instead of 15 minutes and gave the same barrier.
- **No gain** with a cheap functional, a small basis set and a small molecule: the same search with PBE/def2-SVP took 71 seconds
  with the model and 59 without. Loading the model alone takes about ten seconds.
- **It may find less.** The model's landscape is not quite DUSK's. In a trial with a Claisen rearrangement the search with the
  model found 3 transition states, DUSK's own 6: some that differ only by the turn of a bond were missing. When it matters that
  nothing is missed, search with DUSK, too.

These are single runs on one computer, not a benchmark.

## Ions and radicals: check them

Models are weakest where they saw few examples. MACE-OMOL-0 knows charge and spin, but it puts the cation of a single water
molecule about 0.45 hartree (280 kcal/mol) too low. The energies in your result are DUSK's in any case, but a search on a wrong
landscape can miss the way or look in the wrong place. The page reminds you when the charge is not 0 or the
[multiplicity](term:multiplicity) not 1: repeat such a search with *DUSK*, at least once with a small basis set.

Models for **materials** (MACE-MPA-0 and others) know neither charge nor spin and were not made for reactions of molecules. An
element the model does not know ends the run with a message.

## Install one

**Install one…** shows the models with what they are for, their elements, size and licence.

1. Choose a model.
2. **Read the licence** opens each text in your browser. Tick those you accept. Nothing is downloaded before every one is ticked
   and you press **Install**.
3. Choose a folder with enough space, and what makes the Python environment: a conda, mamba or Python found on your computer, or
   micromamba, which is downloaded for this and removed afterwards.
4. **Install**. It takes some minutes, and the log shows each step. **Cancel** deletes what was installed so far.

At the end the installation is tested with a water molecule. Everything lies in one folder: the environment, the model and
`installed.json`, which says which licences you accepted and when. Your other Python environments are left alone. **Remove…** asks,
and then deletes that folder and nothing else.

**The licences.** MACE-OMOL-0 is under the *Academic Software Licence* (ASL): academic, non-commercial use only, **commercial use
is not allowed**. MACE-MPA-0 and the program mace-torch are under the MIT licence, PyTorch under a BSD licence. With a GPU, NVIDIA's
licence for its libraries comes in addition. When you publish, cite the model as its web page asks.

## One you have already

**Add one I have** needs three things:

- **Python**: the interpreter of the environment with the model's package. For MACE: Python 3.11 or 3.12 with `mace-torch`. MACE 0.3.17
  does not run with PyTorch 2.16; 2.12 works.
- **Model**: a MACE `.model` file. For any other package, a function of a module installed in that Python that takes no arguments and
  returns an ASE calculator, written `package.module:function`.
- **Runs on**: the processor, or an NVIDIA GPU when that PyTorch has CUDA.

**Test with water** starts it as DUSK would. It says how long loading and one structure take, and whether the forces fit the
energies. Do not use a model that fails this.

## An input file asks to start a program

The choice is stored in DUSK's input file as a command line (`path_external`), which DUSK starts **with your rights**. An input file
from somebody else could name any program. So when a file names a command that is none of your installations, the window shows it and asks
before anything runs, once for each command and folder. Leave it out if you do not know it: DUSK then searches by itself.
