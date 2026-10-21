# nosgui

Desktop GUI for NoSpherA2. It runs jobs through `NoSpherA2.dll` (`nosphera2_run`) and shows the `.cube` files they write.

```
uv run nosgui
```

## Building the DLL

Build it once in the NoSpherA2 checkout, from an x64 VS developer shell:

```
cmake --preset release-windows-tests -DNOSPHERA2_BUILD_DLL=ON
cmake --build build/release-windows --target NoSpherA2Dll
```

From a checkout, the GUI looks for it at `build/release-windows/Src/dll/NoSpherA2.dll`. From a zip, it uses the library the launcher names in `NOSGUI_LIB`. You can change the path in the window; the setting is remembered.

## Building the zips

Each zip is self-contained, so recipients need neither uv nor Python. It holds:
- a relocatable CPython 3.12 with the locked dependencies;
- the NoSpherA2 library and its TBB/OpenMP runtimes;
- occ's data directory and NoSpherA2's licence;
- a launcher: `NoSpherA2-GUI.cmd` on Windows, `nosphera2-gui` on Linux.

Building them needs uv. It also needs the `NOSPHERA2_BUILD_DLL` fixes on NoSpherA2's `gui-shared-lib` branch: `DllMain` only on Windows, and PIC dependencies.

**Windows.** Build the DLL as above, then run from this repository:

```
uv run python tools/make_bundle.py --lib <dll dir>/NoSpherA2.dll <dll dir>/tbb12.dll <dll dir>/libiomp5md.dll --occ <NoSpherA2>/occ/share --license <NoSpherA2>/LICENSE
```

**Linux.** Build in the `manylinux_2_28` container so the library needs only glibc 2.28. This is also why PySide6 is pinned to 6.9: it is the last Qt with `manylinux_2_28` wheels. Run from a NoSpherA2 checkout with its submodules, on a Linux host or WSL with Docker:

```
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v $PWD:$PWD -v <this repo>:/gui -w $PWD quay.io/pypa/manylinux_2_28_x86_64 bash /gui/tools/linux/build_lib.sh
docker run --rm -e HOST_UID=$(id -u) -e HOST_GID=$(id -g) -v $PWD:$PWD -v <this repo>:/gui -w $PWD quay.io/pypa/manylinux_2_28_x86_64 bash /gui/tools/linux/bundle.sh
```

If the checkout is a git worktree, mount the directory that holds it and the main checkout instead of `$PWD`, so the `.git` pointers resolve.

Both zips land in `dist/`. Tested from a fresh unzip with no uv or Python on the system:
- Windows 11 (the launcher and a job).
- Rocky Linux 8, Ubuntu 20.04 and Ubuntu 24.04: a job on the X11 platform, with only the packages the zip's `README.txt` lists.

## How it works

- **Jobs.** Each job runs in its own worker process (`nosgui.worker`). That process loads the DLL and calls `nosphera2_run`. A crash or Cancel kills only the worker. The window streams the job's `-out` log.
- **Flag tabs.** `src/nosgui/flags.json` lists every flag, built by `tools/gen_flags.py` from `docs/wiki/Command-Reference.md` and the parser in `Src/core/convenience.cpp`. Rerun the script after NoSpherA2 gains a flag. `tests/test_flags.py` fails until you do.
- **Argument order.** Arguments are emitted in the order the parser needs:
  1. plain options;
  2. `-mtc_*` (it must follow the `-mtc` list);
  3. the Extra text;
  4. the one-shot flag (NBO parents count as one-shot);
  5. that parent's `-nbo_*`/`-nrt*` sub-options.
- **Repeating a flag.** Separate the values with `;`, for example `-MO` = `3;5`.

## Tests

`uv run pytest`. Point `NOS_REPO` and `NOS_DLL` elsewhere if needed.
