#!/bin/bash
# libNoSpherA2.so for the Linux zip. Run inside quay.io/pypa/manylinux_2_28_x86_64 (glibc 2.28, gcc-toolset)
# from a NoSpherA2 checkout with submodules, as your own user; see README.md "Building the zips".
set -e
cmake -DNOSPHERA2_BOOTSTRAP_GPU=OFF -P scripts/BootstrapMicromamba.cmake
export PATH="$PATH:$PWD/.mambaenv/env/bin"  # cargo/rustc for featomic and metatensor
cmake --preset release-linux -DNOSPHERA2_BUILD_DLL=ON -DNOSPHERA2_GPU_AUTO=OFF
cmake --build build/release-linux --target NoSpherA2Dll -j "$(nproc)"
ls -la build/release-linux/Src/dll
