# Renderer Performance (experimental)

This optional patch for Scrap Mechanic 0.7.3.776 accelerates CPU visibility checks used for camera and shadow rendering. It requires x86-64 with AVX2 and SM-DLL-Injector 1.8. Physics Performance is independent.

## Version 0.4.0

This optional CPU change also vectorizes the standalone six-plane box test used by individual submeshes. The game keeps its original register saves and restores. The replacement checks both coordinate products on each axis, preserves the order of additions, and returns the original visibility decision. The validated game uses masked floating-point exceptions. The test compares decisions, including unordered inputs, rather than exception flags.

Run `python patches/renderer-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe" --standalone` after building to compare the actual DLL code with the game. The new path matched 400,000 generated cases across rounding and denormal settings, 768 boundary cases and 24,576 scene boxes. Four short solo runs with four trains and Dynamic produced 42.62, 42.66, 44.30 and 41.27 FPS in 0.3/0.4/0.4/0.3 order. Treat the small difference as provisional. Keep Renderer fixed when comparing physics profiles.

## Installation

Close the game. Install the shared loader if needed. Networking Fix also provides it. In Patch Manager 1.10.0, search for Renderer Performance, then download or update it. To add the source manually in older versions, open **Patch sources → Add a patch**, paste this URL, then download and enable **Renderer Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/renderer-performance.json
```

The installer checks the game routines and loader before adding `Release/DLLModules/RendererPerformance.dll`. At startup the module checks the game build, all four code regions, AVX2 and operating system support for the registers. Any mismatch leaves all routines alone. Close the game and select **Disable** to remove the module. The executable, saves, shaders and other modules stay untouched.

## What changes

The renderer already tests bounds against the six planes of a view. It can also check individual submeshes against those planes. The patch evaluates the six sphere distances in parallel, keeping the original pairing of floating-point additions, inclusive boundary and rejection of unordered comparisons. Version 0.2.0 also accelerates a separate loop that checks groups of objects against a viewing volume. CPU profiling on a train scene showed that this loop runs much more often with shadows enabled.

For each nonempty group, the loop loads the six planes once and evaluates all six in parallel. A sphere that passes still gets a box test. A plane passes if any corner is on or inside it. The game still appends visible objects to its queue. The patch keeps the same level of detail and leaves shadow map updates to the game.

Version 0.3.0 chooses the largest valid product on each axis separately for each plane. This finds the corner with the greatest signed distance without evaluating all eight sums. It keeps the game's addition order and treats an unordered product as unusable for that corner. A NaN at one endpoint still allows the other endpoint to pass.

Frustum tests only answer whether an object could be in the view. The patch never hides one object because another is in front of it. Glass, foliage, cutouts and modded materials continue through the game's existing depth, alpha and blending paths.

## Results and limits

The 0.3.0 loop matched the original visible identifiers and their order across 6,887,649 generated objects and 4,251,528 extreme boxes. The latter test covers combinations of NaNs, infinities, overflow and subnormal inputs with flush-to-zero both enabled and disabled. An additional 288 single-object comparisons covered all six planes and eight corners.

The table gives median nanoseconds per object across five paired runs on a Ryzen 7 5800XT. These synthetic workloads include queue insertion and exclude the rest of the frame. Whole-frame performance for 0.3.0 remains unmeasured.

| Generated scene | 0.2.0 | 0.3.0 |
|---|---:|---:|
| Mixed sphere and box rejections | 2.34 | 1.90 |
| All spheres pass, some boxes fail | 4.49 | 3.45 |
| All objects pass | 4.72 | 3.46 |

### Earlier in-game results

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
python Patch-Manager/build_patch_releases.py --patch renderer-performance --version 0.4.0
```
