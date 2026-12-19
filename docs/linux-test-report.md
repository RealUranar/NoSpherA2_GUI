# Linux test report (WSL), branch guided-app at e2a4435

## Environment
- WSL2 Ubuntu 26.04, kernel 6.18.33.2-microsoft-standard-WSL2, glibc 2.43 (library needs 2.28)
- uv 0.13.13 (already installed), Python 3.12.16 (uv-managed venv), PySide6 / Qt 6.9.3, VTK 9.7.1, pyvista 0.49.1
- Working copy: `~/nosgui-linux-test` (git clone of the Windows repo, Linux filesystem), `.nos-bin/linux` copied,
  `.nosphera2` copied without .git, build*, featomic, libcint, mdspan, BasisSetGenerator
- Run: `QT_QPA_PLATFORM=offscreen NOS_REPO NOS_DLL=libNoSpherA2.so OCC_DATA_PATH uv run pytest -q -p no:cacheprovider -rfEs`
  (serial, no xdist/timeout plugins installed), 293 s.
- No passwordless sudo: no apt installs were possible.

## Result: 550 tests: 547 passed, 1 failed, 2 skipped

| file | tests | outcome |
|---|---|---|
| test_app | 22 | all pass |
| test_crystal | 114 | all pass |
| test_cube | 10 | all pass |
| test_flags | 13 | all pass |
| test_gui | 3 | all pass |
| test_help | 13 | all pass |
| test_occ | 20 | all pass |
| test_results | 29 | all pass |
| test_runner | 8 | all pass |
| test_scene_crystal | 11 | all pass |
| test_start | 14 | all pass |
| test_structure | 17 | all pass |
| test_theme | 6 | all pass |
| test_tour | 8 | all pass |
| test_viewer | 40 | all pass |
| test_views | 13 | all pass |
| test_worker | 9 | 1 failed, 2 skipped (Windows-only by design), 6 pass |
| test_workflow | 119 | all pass |
| test_workflows_a / b / c / d | 25 / 5 / 16 / 15 | all pass |
| test_xcw | 20 | all pass |

Skips (both intended): `test_worker.py:44` "Windows ANSI code page only"; `test_worker.py:91` needs the Windows bundle
`dist/nosgui-windows-x86_64/python/python.exe`.

## Failure

| test | cause | class |
|---|---|---|
| `tests/test_worker.py::test_bad_input_is_an_error_exit_not_a_crash` (line 27) | `assert r.returncode == 0xFFFFFFFF`; the library's `exit(-1)` is a 32-bit code on Windows, but a POSIX process exit status is 8-bit, so Python sees 255. The worker itself behaves correctly (log contains the expected "wavefunction does not exist" message). | test-only assumption, app fine |

Real application bugs on Linux: none found.

Fix, verified in the WSL copy (`tests/test_worker.py`: 7 passed, 2 skipped afterwards), reverted there afterwards, never applied to the Windows repo:

```diff
--- a/tests/test_worker.py
+++ b/tests/test_worker.py
@@ -27 +27 @@
-    assert r.returncode == 0xFFFFFFFF  # err_checkf's exit(-1), returned by run_app in the library
+    assert r.returncode in (0xFFFFFFFF, 255)  # err_checkf's exit(-1); POSIX exit status is 8-bit
```

## Beyond the tests
- Smoke (`tools/test_bundle/smoke.py`, which asserts it runs from site-packages): built the wheel (`uv build --wheel`), installed it into a fresh venv
  (`~/wheelenv`), ran `QT_QPA_PLATFORM=offscreen python -I smoke.py libNoSpherA2.so <scratch>`: 26 workflows with examples, 37 help pages,
  "maps" example job done, `SMOKE OK: epoxide_rho.cube 27284 bytes`. (Harmless line "QOpenGLWidget is not supported on this platform" under offscreen.)
- Real app under Xvfb with xcb: NOT run. `xvfb-run`/Xvfb are not installed, and the xcb platform plugin cannot load. Missing shared libraries
  (ldd of `libqxcb.so` and the xcb-dependent Qt libs): `libxkbcommon-x11.so.0`, `libxcb-cursor.so.0`, `libxcb-icccm.so.4`, `libxcb-util.so.1`,
  `libxcb-image.so.0`, `libxcb-keysyms.so.1`, `libxcb-render-util.so.0`, `libxcb-shape.so.0`, `libxcb-xkb.so.1`.
  Fix on a machine with sudo: `sudo apt install xvfb libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libxcb-util1`,
  then `NOSGUI_SETTINGS=linuxtest timeout 20 xvfb-run -a nosgui` (expect exit 124). The earlier Ubuntu 24.04 container run in `dist/linux_all.log` did pass this step.

## Not covered
- Real OpenGL rendering (offscreen/software only); xcb window behaviour; other distros (glibc 2.28 floor itself not tested here, only 2.43).
