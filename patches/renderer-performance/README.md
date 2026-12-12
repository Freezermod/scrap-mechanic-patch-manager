# Renderer Performance (experimental)

This optional patch for Scrap Mechanic 0.7.3.776 accelerates CPU visibility checks used for camera and shadow rendering. It requires x86-64 with AVX2 and SM-DLL-Injector 1.8. Physics Performance is independent.

## Installation

Close the game. Install the shared loader if needed. Networking Fix also provides it. In Patch Manager, open **Patch sources → Add a patch**, paste this URL, then download and enable **Renderer Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/renderer-performance.json
```

The installer checks the game routines and loader before adding `Release/DLLModules/RendererPerformance.dll`. At startup the module checks the game build, all four code regions, AVX2 and operating system support for the registers. Any mismatch leaves all routines alone. Close the game and select **Disable** to remove the module. The executable, saves, shaders and other modules stay untouched.

## What changes

The renderer already tests bounds against the six planes of a view. It can also check individual submeshes against those planes. The patch evaluates the six sphere distances in parallel, keeping the original pairing of floating-point additions, inclusive boundary and rejection of unordered comparisons. Version 0.2.0 also accelerates a separate loop that checks groups of objects against a viewing volume. CPU profiling on a train scene showed that this loop runs much more often with shadows enabled.

For each nonempty group, the new loop loads the six planes once and evaluates all six in parallel. A sphere that passes still gets the original eight-corner box test, with the same floating-point addition order. A plane passes if any corner is on or inside it. The game still appends visible objects to its queue. The patch keeps the same level of detail and leaves shadow map updates to the game.

Frustum tests only answer whether an object could be in the view. The patch never hides one object because another is in front of it. Glass, foliage, cutouts and modded materials continue through the game's existing depth, alpha and blending paths.

## Results and limits

The new loop matched the original visible identifiers and their order across 6,887,649 generated objects. An additional 288 single-object comparisons covered all six planes and eight corners with boundary and non-finite values. Three synthetic workloads took about 3 to 6 ns per object with the new loop versus 8 to 22 ns originally. These timings include queue insertion and exclude the rest of the frame.

On one offline train scene at 2560×1440 under Proton CachyOS, the following short runs used the same save copy, camera sequence, full shadows and Physics Performance 0.3.0. The machine had a Ryzen 7 5800XT and RTX 2060.

| Visibility code | Estimated FPS in each run | Mean FPS |
|---|---|---:|
| 0.1.0 | 29.70, 29.97, 28.28 | 29.32 |
| 0.2.0 | 30.95, 31.93, 31.74 | 31.54 |

These estimates use frame counts and simulation ticks at approximately 40 Hz over about 30 seconds per run. Two of the new runs used the prototype with the same loop and the last used the packaged DLL. One run per version included CPU sampling. The last baseline was unusually slow. Treat the difference as a result for this particular scene. A separate diagnostic with shadows disabled reached 37.9 FPS and visibly changed the lighting.

In the original 0.1.0 tests on one AVX2 system, an isolated benchmark took about 2.7 ns per sphere with the patch versus 5.4 to 14.2 ns originally, depending on how many spheres were visible. Real scenes spend much of their time elsewhere. Two short offline runs per version on a train scene under Proton CachyOS averaged 43.7 FPS without the module and 44.8 FPS with it. A separate pair with CPU profiling averaged 43.9 and 43.7 FPS respectively. These measurements at 1280×720 with Physics Performance 0.3.0 enabled are inconclusive for overall FPS.

To compare, restart between runs and use the same camera, save, graphics settings and other patches. Check objects near the screen edges and visible through glass as you move the camera. Performance varies with the world and CPU.

## Build and reproduce

Use x86-64 Linux with AVX2, GCC, MinGW-w64, Python and filelock. Set `GAME` to the game installation folder. The comparison harness extracts verified instructions from the local game into a temporary directory and compares the replacement paths with their originals. It checks one million sphere inputs plus the batch and corner tests above. The installer test uses a disposable copy.

```sh
bash patches/renderer-performance/runtime/build.sh
python patches/renderer-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
python patches/renderer-performance/tests/installer.py "$GAME"
python Patch-Manager/build_patch_releases.py --patch renderer-performance --version 0.2.0
```
