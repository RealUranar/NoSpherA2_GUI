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

Each zip is self-contained, so recipients need neither uv nor Python: a relocatable CPython 3.12 (python-build-standalone) with the locked dependencies and this project's wheel, NoSpherA2's library and OpenMP runtime, occ's data, NoSpherA2's licence, a launcher (`NoSpherA2-GUI.cmd`, `nosphera2-gui`, `NoSpherA2-GUI.command`) and a `README.txt` with both commit hashes. All zips can be built on this Windows machine; only uv is needed.

1. Download the library from NoSpherA2 master's CI (run id from `gh run list --repo AK-Kleemiss/NoSpherA2 --branch master --workflow c-cpp_all.yml --status success`), and keep a clone of the same commit for `occ/share` and `LICENSE`:

   ```
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-windows-x64 -D .nos-bin/win
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-linux-x86_64 -D .nos-bin/linux
   gh run download <run id> --repo AK-Kleemiss/NoSpherA2 -n NoSpherA2-macos-universal -D .nos-bin/macos
   ```

2. One command per target (`--lib-dir` and `--nos-repo` default to `.nos-bin/<win|linux|macos>` and `.nosphera2`):

   ```
   uv run python tools/make_bundle.py --target windows
   uv run python tools/make_bundle.py --target linux
   uv run python tools/make_bundle.py --target macos
   ```

   The zips land in `dist/`; `macos` writes two (`arm64`, `x86_64`), each with the universal dylib. The Python tarball is streamed into the zip and the wheels are installed with `uv pip install --target --python-platform` (Linux: `x86_64-manylinux_2_28`, which is why PySide6 is pinned to 6.9), so symlinks, executable bits and names differing only in case survive a Windows build host. The build stops if a file in `src/nosgui` is missing from the wheel.

3. Test from a fresh unzip with no uv or Python reachable:

   ```
   powershell -File tools\test_bundle\win.ps1
   sh tools/test_bundle/linux.sh ubuntu:24.04 "<install command>"
   python -I tools/test_bundle/macos_check.py dist/nosgui-macos-arm64.zip
   ```

   `win.ps1` unzips into a path with a space, imports the GUI, runs a cube job through `nosgui.worker`, runs `smoke.py` (offscreen: builds `Main`, loads the workflows, example folders and help pages, runs the "maps" example through the app's queue and checks the cube; `linux.sh` does the same) and starts the launcher until a window titled `NoSpherA2` has lived 5 s. `linux.sh` does the same in a clean Docker container (Linux engine) under Xvfb with only the packages from the zip's `README.txt` (plus `unzip` and Xvfb), and lists unresolved libraries; the install command is `apt-get update && apt-get install -y unzip xvfb xauth <packages>` or `dnf install -y epel-release && dnf install -y unzip xorg-x11-server-Xvfb xorg-x11-xauth <packages>`. `macos_check.py` only inspects the zip (dylibs, modes, Mach-O architecture, no Windows/Linux binaries): the macOS zips are untested, there is no Mac here.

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
