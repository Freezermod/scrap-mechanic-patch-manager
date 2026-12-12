# Physics Performance (experimental)

This optional patch targets Scrap Mechanic 0.7.3.776 on x86-64. It speeds up two calculations in Bullet's collision search for bodies built from multiple shapes. It has been tested against isolated game code and synthetic scenes. Its effect on live game FPS and simulation speed is still unknown.

## Installation

Close the game. The patch uses SM-DLL-Injector 1.8, which the Networking Fix installer also provides. In Patch Manager, open **Patch sources → Add a patch**, paste the URL below, then download and enable **Physics Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/physics-performance.json
```

The installer checks the game routines and loader before installing `Release/DLLModules/PhysicsPerformance.dll`. The module checks both routines again at startup and skips the changes if they differ. The game executable and saves stay untouched. Close the game and select **Disable** to remove the module. Other modules and the shared loader remain installed.

For a comparison, load the same busy scene with the patch disabled and enabled. Restart between runs. Keep the camera, physics quality and other patches fixed. Compare tick rate and FPS for the same moving mechanism over a minute each, after the world has loaded. Smart mode can change settings during a run, so a fixed quality is easier to compare. Check for changes in motion or contacts too.

## What changes

Once two compound bodies are selected, the game walks trees of bounding boxes to find pairs of individual shapes worth checking. One large body can represent many shapes. Nearby or interlocking bodies can force the search to descend many branches. Each surviving pair also needs two transforms to put the shapes in world coordinates.

The module uses packed SSE2 arithmetic to process several coordinates together in those two places. It preserves the grouping of floating-point sums and uses separate multiplies and adds. Collision thresholds, pair order, contact generation, joints, solver iterations, Smart mode and simulation timing are unchanged. This targets only one part of simulation cost. Worlds limited by rendering, scripts or joint solving may see little benefit.

## Test results

On a Ryzen 7 5800XT, one million generated inputs matched the original game instructions bit for bit for transformed bounds, overlap decisions and both child transforms. The tests include touching boxes and a one-float separation. Median time including the test wrappers fell from 17.5 to 5.9 ns for the bounds check and from 34.8 to 16.1 ns for the two transforms.

A second test runs the game's tree traversal on 20 synthetic bodies in a 5 by 4 grid. Each body consists of 64 unit cubes in a 4 by 4 by 4 arrangement. All 190 body pairs are submitted to the search. The test records candidate pairs in order in place of the contact callback. The lists were identical across both versions.

| Arrangement | Candidate shape pairs | Original search | Patched search |
| --- | ---: | ---: | ---: |
| One unit apart | 0 | 7.4 µs | 4.7 µs |
| Touching | 3,340 | 326 µs | 176 µs |
| Overlapping by one unit | 11,460 | 725 µs | 404 µs |

Times are medians over 11 runs. These are search times only. The benchmark excludes initial body selection, individual contact processing, constraint solving and rendering. Candidate pairs can include boxes that touch at just an edge or corner.

## Build and reproduce

Use Linux x86-64 with GCC, MinGW-w64, Python and filelock. Set `GAME` to your game directory. The comparison extracts verified code from your local executable into a temporary directory, runs it against the replacement blocks and removes the temporary files. The installer test uses a disposable copy and requires the shared loader.

```sh
bash patches/physics-performance/runtime/build.sh
python patches/physics-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
python patches/physics-performance/tests/installer.py "$GAME"
python Patch-Manager/build_patch_releases.py --patch physics-performance --version 0.1.0
```
