# Linux 3D rendering check (Xvfb + Mesa llvmpipe)

Date 2026-12-19. Bundle: `nosgui-linux-x86_64.zip` built from the snapshot of HEAD dde3978 (343 MB zip,
`dist-linux-render/`, 377 MB with the build cache). Driver: bundled Python, `xvfb-run -a -s "-screen 0 1600x1000x24"`,
`QT_QPA_PLATFORM=xcb`, `LIBGL_ALWAYS_SOFTWARE=1`, `NOSGUI_SETTINGS=linuxrender`, `NOSGUI_LIB` as in the launcher.
Steps: main window shown at 1500x950, the "maps" example run through the app's queue (density + ESP, density coloured
by ESP), then "basins" (wireframe style, critical points), then `copper_complex/test.cif` opened with style
"ellipsoids". Pictures per step: `m.grab()` (window, 3D view blank as on Windows), a Qt screen grab of the Xvfb root
(shows the live 3D view), and `scene.save_image()` (the export path).

## Environments

| | ubuntu:24.04 | rockylinux:8 | ubuntu:20.04 |
|---|---|---|---|
| glibc | 2.39 | 2.28 | 2.31 |
| Mesa | 25.2.8 | 23.1.4 | 21.2.6 |
| GL renderer (VTK) | llvmpipe (LLVM 20.1.2, 256 bits) | llvmpipe (LLVM 17.0.6, 256 bits) | llvmpipe (LLVM 12.0.0, 256 bits) |
| GL version | 4.5 Core Profile Mesa 25.2.8 | 4.5 Core Profile Mesa 23.1.4 | 4.5 Core Profile Mesa 21.2.6 |
| one rotate + render, 708x615 view, 5 repeats | 41-48 ms | 62-104 ms | 55-59 ms |
| bundled smoke test (offscreen) | OK | OK | OK |
| `python -m nosgui` under xvfb, timeout 20 | 124 | 124 | 124 |
| maps (density coloured by ESP), live view and export | OK | OK | OK |
| ellipsoids (copper complex CIF) | OK | OK | OK |
| basins export (critical points), as shipped | **black image** | **legend empty, translucency lost** | **legend empty, translucency lost** |
| basins export with the diff below | OK | OK | OK |

Timing is one container on a shared Windows host, n = 5 per container, not a benchmark.

## Packages

Installed exactly the lines of README.txt plus unzip, Xvfb, xauth (Ubuntu: `unzip xvfb xauth`; Rocky: epel-release,
`unzip xorg-x11-server-Xvfb xorg-x11-xauth`). Nothing else was needed: no extra Mesa package (libgl1 pulls libglx-mesa0,
libgl1-mesa-dri is listed), no libosmesa6. Fonts: only fontconfig was installed; DejaVu came with it on all three, text
is not boxes (Ubuntu 20.04 with libfontconfig1 only also draws text).

Not in README.txt, found while looking: every window creation prints twice on stderr
`vtkX11Functions.cxx:208 WARN| Failed to load Xcursor library` (the only Qt/VTK warning on stderr, deduplicated, all
three containers). That is libXcursor missing (`libxcursor1` / `libXcursor`). Harmless to rendering; whether
installing it removes the warning was not tested. Add it to README.txt if you want a quiet start.

## Defect: critical-point export is black / loses its legend on llvmpipe

Symptom: `SceneView.image()` / `save_image()` / `copy_image()` of a scene with critical points (the "basins" example, any
view with `_draw_points`). Mesa 25.2 (Ubuntu 24.04): the whole PNG is black (1346 bytes). Mesa 23.1 and 21.2 (Rocky 8,
Ubuntu 20.04): the legend box is drawn empty (no text, no coloured symbols) and the translucent hydrogens turn opaque.
The live view on screen is correct in all three (see `u2404-maps-window.png`; the basins window was also correct).
Windows is unaffected (docs/screenshots/12-critical-points.png).

Cause, as far as it was pinned down by experiments in the container (not by reading VTK): only the
`vtkLegendBoxActor` added by `viewer._draw_points` matters. With `add_legend` stubbed out the export is fine; a freshly
created legend is bad in the first off-screen window that draws it (also when created directly in the off-screen
plotter, also with 2 to 6 `render()` calls in the same window, also after rendering the live window), and fine in every
later window. Removing the legend's background opacity, bold or border did not help. Which of VTK's internal steps
fails on first draw was not found.

Fix, verified inside each container by replacing the installed `nosgui/scene_io.py` and re-running the driver (basins
export non-black with a complete legend on all three; maps and ellipsoids exports the same size as in the unpatched run):
draw the scene once in a throw-away off-screen window when it contains a legend, then return the real one. It costs one
extra render only for scenes with critical points.

```diff
--- a/src/nosgui/scene_io.py
+++ b/src/nosgui/scene_io.py
@@ -61,7 +61,7 @@
 
 class Export:
     # ---- pictures --------------------------------------------------------------------------------------------
-    def _offscreen(self, publication=False, scale=1):
+    def _offscreen(self, publication=False, scale=1, _warm=True):
         """An off-screen plotter showing the same props and camera: exports never disturb the live view, and work
         before the widget has ever been painted (and under Qt's offscreen platform, which has no OpenGL)."""
         from nosgui.viewer import BACKGROUNDS
@@ -79,6 +79,12 @@
             p.enable_ssao(radius=0.5 * ANGSTROM, kernel_size=128)
         if self.depth_cue:
             p.enable_eye_dome_lighting()
+        # Mesa llvmpipe (Linux): the first off-screen window that draws a new vtkLegendBoxActor (the critical-point legend)
+        # comes out entirely black; a throw-away window of the same scene takes that frame instead.
+        if _warm and any(isinstance(props.GetItemAsObject(i), vtk.vtkLegendBoxActor) for i in range(props.GetNumberOfItems())):
+            w = self._offscreen(publication, 1, _warm=False)
+            w.render()
+            w.close()
         return p
 
     def image(self, scale=2, transparent=False, publication=False, path=None):
```

(The repository file has CRLF line endings in this checkout; the diff is shown with LF.) Things that did NOT work and are
not recommended: a second `p.render()` before the screenshot, rendering the live window first, a throw-away window
containing only the legend (64x64), releasing the legend's graphics resources.
No test was added; tests run offscreen (no GL) and cannot see this. A real check needs the xvfb driver in
`tools/test_bundle` to save one basins export and assert it is not constant.

## What looked right (compared with docs/screenshots/02-maps-result.png and 12-critical-points.png)

- Density isosurface: smooth, translucent, molecule visible inside, ESP colours (blue positive, red negative) and the
  scalar bar with readable labels, same as Windows. On llvmpipe depth peeling and transparency work; no opaque or
  garbled surfaces in the maps export on any of the three.
- Basins (after the fix): yellow bond points, red ring point, labelled legend, translucent hydrogens, same as Windows.
- Ellipsoids: thermal ellipsoids with principal-axis rings, cell box with a/b/c labels, element colours. The molecule is
  small because the view fits the whole cell (Reset view); not a rendering problem.
- Qt widgets: text and icons fine, no missing-glyph boxes (DejaVu).

## PNGs (docs/linux-render/)

- `u2404-maps-window.png`: whole window on Ubuntu 24.04 (Qt screen grab), live 3D view.
- `rocky8-maps-export.png`: export of the maps view on Rocky 8.
- `u2404-basins-export-BLACK-unpatched.png`: the black export on Mesa 25.2.
- `u2404-basins-export-patched.png`: the same with the diff.
- `u2004-basins-export-empty-legend-unpatched.png`: empty legend, opaque hydrogens on Mesa 21.2.
- `u2404-ellipsoids-export.png`: copper complex with ellipsoids.

## Not checked

Real GPU drivers (Intel, AMD, NVIDIA, also VTK's choice of GLX versus EGL on them), Wayland (xcb only; XWayland not
tried), non-default `QT_SCALE_FACTOR` or high-DPI, other desktops' font sets, aarch64, ESP/other maps beyond the
density+ESP example, interactive use (picking, sliders, dragging the isovalue: only one scripted rotate was timed),
whether the Xcursor warning disappears with libxcursor1, the app's other legends/labels (only the critical-point
legend uses `vtkLegendBoxActor`; grep suggests nothing else, not exhaustively checked), and the missing-library check
(`ldd`) of tools/test_bundle/in_container.sh, which was not run (the render and smoke runs import the same libraries).
