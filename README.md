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

The GUI looks for it at `build/release-windows/Src/dll/NoSpherA2.dll`. You can change the path in the window; the setting is remembered.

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
