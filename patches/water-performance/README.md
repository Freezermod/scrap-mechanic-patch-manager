# Water Performance

Water Performance reduces the CPU cost of a spatial lookup used during water physics in Scrap Mechanic 0.7.3.776. The lookup keeps the native traversal order and overlap tests, returning the first hit directly.

Version 0.2.0 keeps up to 448 deferred branches on the stack. If the stack fills, the game searches the current subtree. On a miss, the patch resumes the deferred branches in order. The previous version restarted the entire query after 256 deferred branches.

## Install

In [Patch Manager 1.2.0](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/manager-v1.2.0) or later, close Scrap Mechanic and enable **Water Performance (preview)**. A source checkout can download the patch from the built-in catalog. After a change, launch the game again.

To add the patch to an older Patch Manager, open **Patch sources** and add `github://Freezermod/scrap-mechanic-patch-manager/main/updates/water-performance.json`. Click **Download** and then **Enable**.

The patch requires SM-DLL-Injector 1.8, included with Networking Fix. It can be disabled in Patch Manager.

## Measurements

The 0.2.0 lookup matched the original game's first result on 103,502 generated queries, including 960 that used the extra stack space and 1,261 that used native subtree searches. The test covers misses, ties, non-finite values, ignored padding and trees up to 700 levels deep.

On a Ryzen 7 5800XT, five paired runs compared the 0.1.0 and 0.2.0 algorithms in isolation. Values are median nanoseconds per query on synthetic trees with every branch overlapping and the first hit at the end of a right-hand chain. The harness uses preallocated output storage and local memory allocation for the native traversal. Short searches showed little benefit and sometimes took longer. Actual gains depend on the tree shape. The new version still needs an in-game boat test.

| Chain depth | 0.1.0 | 0.2.0 |
|---|---:|---:|
| 16 | 13.8 | 16.0 |
| 256 | 261.5 | 275.3 |
| 300 | 1,551.5 | 320.1 |
| 500 | 2,281.4 | 747.3 |
| 600 | 2,779.1 | 1,133.6 |

### Earlier in-game results for 0.1.0

In a large single-player custom-map boat test at Simple 4 with Physics Performance 0.9.0, the median native physics step dropped from 25.9–26.2 ms to 16.7 ms with 0.1.0. A second test applied the same impulse in both runs and measured 25.6 ms with the original query and 16.6 ms with 0.1.0. More than 224,000 sampled fast-path results agreed with the original lookup across both scenes. Around 2.4–2.6% of queries exceeded 256 deferred branches in these captures.

## Build

From the repository root, use x86-64 MinGW.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/water-performance/runtime/water_first.c \
  -o patches/water-performance/runtime/WaterFirstQuery.dll
```

On x86-64 Linux with GCC, Python and filelock, set `GAME` to the installation directory. The test extracts the verified native query into a temporary directory and compares its results and timings with the current implementation.

```sh
python patches/water-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
```

Set `SM_WATER_FIRST_VERIFY=1` for validation in a test installation. The patch compares every query exceeding the old limit and every 64th query against a full native search. It returns the native result for these calls. The five 64-bit counters in `Release/water-first.bin` record the latest sampled query number, checks, mismatches, queries using native subtrees, and extra indices returned across checks.
