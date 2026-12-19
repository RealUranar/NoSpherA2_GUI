# Overnight progress: guided-app branch

Plan: `C:\Users\Lukas\.claude\plans\i-want-to-create-crispy-kazoo.md`. Contracts: `docs/design.md`.
This file is what a restarted session reads first. Newest entries at the bottom of each section.

## State
- Branch `guided-app` in `D:\Claude_NoSpherA2_GUI`; nothing pushed.
- NoSpherA2 master `1fa19ac` cloned at `.nosphera2/` (gitignored). CI binaries of that commit in `.nos-bin/{win,linux,macos}`.
- Check-in cron job `5a8741b3` fires at :07/:27/:47 while the session is idle. Delete it at 11:00.

## Waves
| Wave | Started | Agents (model: files) | Status |
|---|---|---|---|
| 1 | 01:27 | opus: flags+tests on master (`tools/gen_flags.py`, `flags.json`, `forms.py`, `worker.py`, tests) | running |
| 1 | 01:27 | opus: `structure.py` readers | running |
| 1 | 01:27 | opus: `results.py` parsers + `tests/data` | running |
| 1 | 01:27 | opus: `viewer.py` -> `SceneView` | running |
| 1 | 01:27 | opus: `workflow.py`, `workflows/*.json` (3 entries), `examples/`, `docs/workflows-schema.md` | running |
| 1 | 01:30 | opus: `runner.py` progress, job record, `JobQueue` | running |
| 1 | 01:30 | opus: `xcw.py` settings editor | running |
| 1 | 01:30 | sonnet: `tools/make_bundle.py` for master, 3 targets, `tools/test_bundle/` | running |
| 01:31 | opus: `theme.py` + icons | running |
| 01:31 | opus: `start.py` start page | running |

## Next (in order)
1. When wave 1 lands: run the full suite, commit per module.
2. Wave 2: remaining 9 workflow definitions (3 agents, 3 each, after the schema doc exists); `main.py` dock layout +
   `start.py` cards + project tree + wiring (one opus agent, the integration); result views (`views.py`: NPA/NBO tables,
   fingerprint plot, tsc summary, critical points/basins tables linked to the scene).
3. Wave 3: tour + per-workflow help + user guide with screenshots; style sheet and icons; "All options" search box.
4. Wave 4: review rounds (code, design from screenshots, new-user walkthrough), fixes, wider end-to-end tests,
   presets, final zips (Windows, Linux, macOS) and their tests.
5. Backlog item 5 (JSON output for topology/basins in NoSpherA2, local branch in the clone) only after all of the above.
6. Added by Lukas at 01:40, for the end of the list if time remains:
   a. The molecule viewer as a fully fledged viewer "with all the bells and whistles" (measurements, selections,
      ellipsoids, symmetry/packing, more render styles, animation, export ...), on top of `SceneView`.
   b. A great interface to the OCC component: set up and run SCF, ESP and the other OCC-backed calculations directly
      (`-occ` input, method/basis pickers, convergence display, results). Facts are being collected by a research agent.

## Decisions
- One JSON file per workflow in `src/nosgui/workflows/` instead of a single `workflows.json`, so several agents can
  write definitions at once without conflicts.
- Linux library: the CI artifact needs only glibc 2.28 and has no libstdc++ dependency, so it is used as is. The
  manylinux container build is dropped.
- Library for development and tests comes from the CI artifacts of master, not from a local build.

## Meter log
| Time | 5-hour | Weekly all | Weekly Fable | Note |
|---|---|---|---|---|
| 01:20 | 9 % | 62 % | 63 % | plan approved |
| 01:31 | 17 % | 64 % | 64 % | 8 agents running, 2 more started |

## Skipped or blocked
(none yet)
