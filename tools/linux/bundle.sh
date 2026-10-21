#!/bin/bash
# The Linux zip into /gui/dist. Run as root inside quay.io/pypa/manylinux_2_28_x86_64 from the NoSpherA2 checkout
# build_lib.sh built, with this repository mounted at /gui and HOST_UID/HOST_GID set; see README.md.
set -e
NOS=$PWD
dnf install -y -q mesa-libGL mesa-libEGL libxkbcommon-x11 fontconfig dbus-libs xcb-util-cursor > /dev/null  # for the import check
export PATH=/opt/python/cp312-cp312/bin:$PATH
python -m pip install -q --root-user-action=ignore uv
L=/tmp/lib
mkdir -p $L
# libquadmath: a GCC runtime minimal installs lack
cp -L build/release-linux/Src/dll/libNoSpherA2.so build/release-linux/Src/dll/libtbb.so.12 build/release-linux/Src/dll/libiomp5.so \
    /lib64/libquadmath.so.0 $L/
patchelf --set-rpath '$ORIGIN' $L/*.so*
LD_LIBRARY_PATH= ldd $L/libNoSpherA2.so
cd /gui
# staged on the container's own filesystem: terminfo has q/Q style names a Windows-backed mount cannot hold
python tools/make_bundle.py --lib $L/* --occ "$NOS/occ/share" --license "$NOS/LICENSE" --out /tmp/dist
mkdir -p /gui/dist && cp /tmp/dist/*.zip /gui/dist/
chown -R "$HOST_UID:$HOST_GID" /gui/dist
