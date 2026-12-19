#!/bin/sh
# Test the Linux zip in a clean container. Run from the repository root (Git Bash/WSL/Linux; Docker).
# usage: tools/test_bundle/linux.sh <image> "<install command>" [zip]
#   tools/test_bundle/linux.sh ubuntu:24.04 "apt-get update && apt-get install -y unzip xvfb xauth libgl1 ..."
# The install command must be what README.txt lists plus unzip and Xvfb (xvfb / xorg-x11-server-Xvfb).
set -e
IMAGE=$1; INSTALL=$2; ZIP=${3:-dist/nosgui-linux-x86_64.zip}
H=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$H/../.." && pwd)
export MSYS_NO_PATHCONV=1   # Git Bash: keep /zip etc. as container paths
docker run --rm -e INSTALL="$INSTALL" \
    -v "$ROOT/$ZIP:/zip:ro" -v "$H/job.py:/job.py:ro" -v "$H/smoke.py:/smoke.py:ro" -v "$H/in_container.sh:/in_container.sh:ro" \
    -v "$ROOT/.nosphera2/tests/epoxide_gbw/epoxide.gbw:/epoxide.gbw:ro" \
    "$IMAGE" sh /in_container.sh
