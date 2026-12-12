# Renderer Performance (experimental)

This optional patch for Scrap Mechanic 0.7.3.776 accelerates two CPU checks used to decide whether a bounding sphere intersects the camera frustum. It requires x86-64 with AVX2 and SM-DLL-Injector 1.8. Physics Performance is independent.

## Installation

Close the game. Install the shared loader if needed. Networking Fix also provides it. In Patch Manager, open **Patch sources → Add a patch**, paste this URL, then download and enable **Renderer Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/renderer-performance.json
```

The installer checks the game routines and loader before adding `Release/DLLModules/RendererPerformance.dll`. At startup the module checks the game build, the two routines, AVX2 and operating system support for the registers. Any mismatch leaves both routines alone. Close the game and select **Disable** to remove the module. The executable, saves, shaders and other modules stay untouched.

## What changes

The renderer already tests bounds against the six planes of a view. It can also check individual submeshes against those planes. The patch evaluates the six sphere distances in parallel, keeping the original pairing of floating-point additions, inclusive boundary and rejection of unordered comparisons. The original bounding box checks, level of detail, render queues and drawing order stay in place.

Frustum tests only answer whether an object could be in the view. The patch never hides one object because another is in front of it. Glass, foliage, cutouts and modded materials continue through the game's existing depth, alpha and blending paths.

## Results and limits

On one AVX2 system, an isolated benchmark took about 2.7 ns per sphere with the patch versus 5.4 to 14.2 ns originally, depending on how many spheres were visible. Real scenes spend much of their time elsewhere. Two short offline runs per version on a train scene under Proton CachyOS averaged 43.7 FPS without the module and 44.8 FPS with it. A separate pair with CPU profiling averaged 43.9 and 43.7 FPS respectively. These measurements at 1280×720 with Physics Performance 0.3.0 enabled are inconclusive for overall FPS.

To compare, restart between runs and use the same camera, save, graphics settings and other patches. Check objects near the screen edges and visible through glass as you move the camera. Performance varies with the world and CPU.

## Build and reproduce

Use x86-64 Linux with AVX2, GCC, MinGW-w64, Python and filelock. Set `GAME` to the game installation folder. The comparison harness extracts verified instructions from the local game into a temporary directory and compares both replacement paths with their originals. It checks one million inputs including equality, adjacent floating-point values and non-finite inputs. The installer test uses a disposable copy.

```sh
bash patches/renderer-performance/runtime/build.sh
python patches/renderer-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
python patches/renderer-performance/tests/installer.py "$GAME"
python Patch-Manager/build_patch_releases.py --patch renderer-performance --version 0.1.0
```
