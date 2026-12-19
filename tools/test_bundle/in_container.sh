#!/bin/sh
# Runs inside the container (mounted by linux.sh): /zip, /job.py, /epoxide.gbw, $INSTALL are given.
# Install only what the README lists plus Xvfb and unzip, then unzip, ldd, job, GUI under Xvfb.
set -u
eval "$INSTALL" > /tmp/install.log 2>&1 || { tail -20 /tmp/install.log; echo "INSTALL FAILED"; exit 1; }
cd /tmp && unzip -q /zip && cd nosgui-linux-x86_64 || exit 1
B=$PWD
fail=0
export QT_QPA_PLATFORM=xcb
P=$B/python/bin/python3
SP=$(echo $B/python/lib/python3.12/site-packages)

echo "== unresolved libraries"
for f in $B/nosphera2/libNoSpherA2.so $SP/PySide6/Qt/plugins/platforms/libqxcb.so \
         $SP/PySide6/Qt/lib/libQt6Widgets.so.6 $SP/PySide6/Qt/lib/libQt6Gui.so.6 $SP/PySide6/Qt/lib/libQt6OpenGL.so.6 \
         $(ls $SP/vtkmodules/vtkRenderingOpenGL2*.so $SP/vtkmodules/vtkRenderingCore*.so $SP/vtkmodules/vtkGUISupportQt*.so 2>/dev/null); do
    LD_LIBRARY_PATH=$(dirname $f):$SP/PySide6/Qt/lib:$SP/vtkmodules:$SP/vtk.libs ldd $f | grep "not found" | sed "s|^|$(basename $f): |"
done
echo "(end)"

echo "== imports"
$P -I -c "import nosgui.main, nosgui.worker, vtk, pyvista, PySide6.QtWidgets; print('imports ok')" || { echo "IMPORT FAILED"; fail=1; }
echo "== job"
$P -I /job.py $B/nosphera2/libNoSpherA2.so /epoxide.gbw || { echo "JOB FAILED"; fail=1; }
echo "== smoke (offscreen)"
QT_QPA_PLATFORM=offscreen $P -I /smoke.py $B/nosphera2/libNoSpherA2.so /tmp/smoke_scratch || { echo "SMOKE FAILED"; fail=1; }
echo "== gui"
timeout 20 xvfb-run -a $B/nosphera2-gui > /tmp/gui.log 2>&1
rc=$?
echo "launcher exit $rc (124 = still running when killed)"
[ $rc -eq 124 ] || { tail -20 /tmp/gui.log; fail=1; }
[ $fail -eq 0 ] && echo "LINUX BUNDLE OK" || echo "LINUX BUNDLE FAILED"
exit $fail
