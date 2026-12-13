# Water Performance

Water Performance 0.1.0 reduces the CPU cost of a spatial lookup used during water physics in Scrap Mechanic 0.7.3.776. The lookup keeps the native traversal order and overlap tests, returning the first hit directly. Deep trees can use the original lookup.

## Install

In [Patch Manager 1.2.0](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/manager-v1.2.0) or later, close Scrap Mechanic and enable **Water Performance (preview)**. A source checkout can download the patch from the built-in catalog. After a change, launch the game again.

To add the patch to an older Patch Manager, open **Patch sources** and add `github://Freezermod/scrap-mechanic-patch-manager/main/updates/water-performance.json`. Click **Download** and then **Enable**.

The patch requires SM-DLL-Injector 1.8, included with Networking Fix. It has been tested in single-player alongside Physics Performance 0.9.0. It can be disabled from its own Patch Manager row.

## Measurements

In a large custom-map boat test at Simple 4, the median native physics step dropped from 25.9–26.2 ms to 16.7 ms with the preview. A second test applied the same impulse in both runs and measured 25.6 ms with the original query and 16.6 ms with the preview. More than 224,000 sampled fast-path results agreed with the original lookup across both scenes.

## Build

From the repository root, use x86-64 MinGW.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/water-performance/runtime/water_first.c \
  -o patches/water-performance/runtime/WaterFirstQuery.dll
```

Set `SM_WATER_FIRST_VERIFY=1` for validation in a test installation. Comparison counters are written to `Release/water-first.bin`.
