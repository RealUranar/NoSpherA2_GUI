# Design contracts (guided-app branch)

Read this before writing code. It fixes the interfaces between modules so they can be built in parallel.
Goal of the branch: the GUI should feel like an application that guides a new user through a workflow
(pick a task, give files, set a few options, run, look at results), not a form of command-line flags.

## Ground rules
- Python 3.12, PySide6 (Essentials 6.9), PyVista + pyvistaqt, numpy. No new dependencies.
- Style of the existing code: terse, few comments (only the why), no options nobody asked for, no defensive code
  that cannot fire. Functions over classes where state is not needed. Keep files small.
- Scene units are **bohr** (cubes are bohr). Anything shown to the user is in Angstrom (`ANGSTROM` in `cube.py` = bohr per Å).
- Atom indices are 0-based internally. A label is element + 1-based index in file order (`C1`, `H7`).
- Each module has `tests/test_<module>.py`. Tests run offscreen: `QT_QPA_PLATFORM=offscreen`, `pyvista.OFF_SCREEN = True`.
  Run with `uv run pytest -q -p no:cacheprovider tests/test_<module>.py` from the repo root.
- NoSpherA2 master is cloned at `.nosphera2/` (wiki in `docs/wiki`, fixtures in `tests/`, parser in
  `Src/core/options_parse.cpp`, help text in `Src/core/help_text.cpp`). Read-only: never edit it.
  Library: `.nos-bin/win/NoSpherA2.dll`. In tests use `from test_worker import REPO, DLL, run_worker`.
- Never commit, never touch files outside the ones named in your task. Windows + Git Bash: write files with the
  Write tool, no heredocs. Do not paste long outputs into your report.

## Modules

### `structure.py` (new)
```python
@dataclass
class Structure:
    z: np.ndarray            # (n,) int atomic numbers
    xyz: np.ndarray          # (n,3) bohr
    cell: np.ndarray | None  # (3,3) bohr, rows a b c; None for molecules
    source: Path
    labels -> list[str]      # property: "C1", "H2", ... element + 1-based index
    symbols -> list[str]
def read_structure(path) -> Structure      # .xyz .molden(.input) .fchk/.fch .wfn .wfx .cif .cube .cubeb
def gbw_structure(path, dll) -> Structure  # runs the worker: `-wfn x.gbw -gbw2wfn` in a temp dir, reads converted.wfx
def load_structure(path, dll=None) -> Structure  # dispatches on extension; ValueError with a plain message otherwise
ELEMENTS: symbol -> (Z, colour, covalent radius Å) for the whole periodic table (moves here from viewer.py)
def bonds(s: Structure) -> np.ndarray      # (m,2) index pairs, distance < 1.2 * (rcov_i + rcov_j)
```

### `viewer.py` (extend the existing `CubeViewer`; rename to `SceneView`, keep `CubeViewer = SceneView`)
A scene of named objects over one always-visible structure.
```python
class SceneView(QWidget):
    atomPicked = Signal(int)          # 0-based index of the displayed atom, emitted on left-click on it
    selectionChanged = Signal(str)    # key of the object whose controls are shown
    def set_structure(self, s: Structure | None)
    def add_cube(self, key, path, colour_by=None)        # isosurface(s) of a cube; colour_by = path of a second cube mapped onto it
    def add_surface(self, key, obj_path, values=None, title="")  # .obj mesh, own colours, or per-face values with a scalar bar
    def add_points(self, key, xyz_bohr, kinds, labels=None)      # critical points: kinds in {"nuclear","bond","ring","cage"}
    def remove(self, key); def set_visible(self, key, on: bool); def keys(self) -> list[str]; def select(self, key)
    def highlight_atoms(self, indices)                   # ring/halo around atoms, [] clears
    def colour_atoms(self, values=None, title="")        # per-atom scalar (e.g. NPA charge) with scalar bar; None restores element colours
    def set_labels(self, on: bool); def set_style(self, style)   # "ball-stick" | "sticks" | "spacefill"
    def set_background(self, mode)                       # "light" | "dark"
    def save_image(self, path)
    def load(self, path)                                 # kept: clear scene, show one cube with its own atoms
    controls: QWidget   # panel for the selected object: isovalue (log slider + number box), +/- toggle, opacity,
                        # colour-by, slice plane on/off with axis and a draggable position, contour lines on the slice
```

### `results.py` (new, pure functions, no Qt)
```python
def tsc_summary(path) -> dict                 # {"scatterers": [...], "reflections": int|None, "title": str} for .tsc and .tscb
def read_nbo(path) -> dict                    # {"npa": [rows], "nbos": [rows], "e2": [rows], "nrt": {...}} from *.nbo.json
def read_fingerprint(path) -> tuple[np.ndarray, np.ndarray]   # d_i, d_e in Å from Hirshfeld_surface.dat
def read_face_values(path) -> dict[str, np.ndarray]           # columns of a per-face .dat (header line starts with '#')
def parse_progress(tail: str) -> tuple[str, float] | None     # (step title, fraction 0..1) from the log's in-place bar
def error_summary(log: str) -> str | None                     # the human-readable error at the end of a failed log
def parse_critical_points(log: str) -> list[dict]             # kind, xyz (bohr), rho, laplacian, atoms; from a -topology log
def parse_basins(log: str) -> dict[str, list[dict]]           # "qtaim"/"eli" basin tables from -eli_analysis / -qtaim logs
def classify_outputs(folders, since: float) -> list[dict]     # new files as {"kind","path","label"}; kinds: cube, surface,
                                                              # tsc, nbo, fingerprint, table, wavefunction, log, other
```

### `workflow.py` + `workflows/<id>.json` (new)
One JSON file per workflow; one generic renderer. See `docs/workflows-schema.md` (written by the workflow agent).
```python
def load_workflows() -> list[dict]            # validated, ordered by "order"
class WorkflowPanel(QWidget):                 # the guided steps: 1 Inputs, 2 Settings, 3 Run, 4 Results
    runRequested = Signal(dict)               # {"workflow": id, "argv": [...], "cwd": Path, "title": str}
    inputChanged = Signal(str, str)           # input key, path  (main shows the structure)
    pickRequested = Signal(str)               # option key that wants atoms picked in the 3D view
    def __init__(self, workflow: dict)
    def set_input(self, key, path); def set_option(self, key, value); def add_picked_atom(self, index: int)
    def chosen(self) -> dict[str, str]        # {flag: value text} for forms.build_argv (which orders the arguments)
    def argv(self) -> list[str]
    def problems(self) -> list[str]           # plain sentences; empty means Run is allowed
    def load_example(self, examples_root)     # fills inputs and options from the workflow's "example"
    def show_results(self, outputs: list[dict], ok: bool, message: str)   # step 4 + "What next?"
```
`forms.build_argv(chosen, extra)` already orders arguments the way NoSpherA2's parser needs; reuse it, do not reimplement.

### `runner.py` (extend)
`Runner` gains `progress = Signal(str, float)` (from `results.parse_progress` on the log tail) and keeps a job record
`{"title","argv","cwd","log","started","ended","code","crashed","outputs"}`. A `JobQueue` runs queued jobs one at a time.

### `main.py` (rewrite of the window only)
Dock layout: centre `SceneView`; left "Project" tree (inputs, then one node per job with its results; tick = visible);
right a stack: start page (cards, `start.py`) -> `WorkflowPanel` -> "All options" (`forms.FlagForm` with a search box);
bottom tabs: Log (with progress bar and failure summary), Jobs, Results tables. Toolbar: Home, Open file, style,
labels, background, save image, Help.
