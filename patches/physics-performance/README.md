# Physics Performance (experimental)

This optional patch targets Scrap Mechanic 0.7.3.776 on x86-64. Version 0.2.0 optimizes collision searches, body updates and constraint solving. It has been tested in an offline creative world with multiple trains under Proton CachyOS. Results depend on the scene and CPU.

## Installation

Close the game. The patch uses SM-DLL-Injector 1.8, which the Networking Fix installer also provides. In Patch Manager, open **Patch sources → Add a patch**, paste the URL below, then download and enable **Physics Performance (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/physics-performance.json
```

The installer checks the game routines and loader before installing `Release/DLLModules/PhysicsPerformance.dll`. The module checks all six code regions again at startup and skips the changes if they differ. The game executable and saves stay untouched. Close the game and select **Disable** to remove the module. Other modules and the shared loader remain installed.

For a comparison, load the same busy scene with the patch disabled and enabled. Restart between runs. Keep the camera, physics quality and other patches fixed. Compare tick rate and FPS for the same moving mechanism over a minute each, after the world has loaded. Smart mode can change settings during a run, so a fixed quality is easier to compare. Check for changes in motion or contacts too.

## What changes

Once two compound bodies are selected, the game walks trees of bounding boxes to find pairs of individual shapes worth checking. One large body can represent many shapes. Nearby or interlocking bodies can force the search to descend many branches. Each surviving pair also needs two transforms to put the shapes in world coordinates.

Version 0.2.0 retains the first release's packed SSE2 math and adds the following changes.

- Prepare the relative rotation, absolute rotation and contact threshold once per body pair. The tree walk reuses them for every box in that search.
- Process three coordinates together when rechecking previously detected pairs. This pass has its own floating-point addition order, which is preserved.
- Ask the CPU to fetch upcoming bodies in three scans that check activation and group connected bodies into simulation islands. The lookahead stops at the array boundary. The game still visits bodies and assigns groups in the same order.
- Keep the maximum squared solver error in a register across constraints. On the game's existing AVX/FMA path, overlap division with velocity updates and use separate masks for lower and upper limits. The original dot products, fused multiply-add boundaries, iteration counts and constraint order are preserved.

The patch leaves Smart mode, simulation timing, contact thresholds and sleeping rules unchanged. Rendering, scripting and networking can still limit performance. For comparison with the previous release, use **Rollback** in Patch Manager if you upgraded from 0.1.0.

## Verification

The test harness uses the installed game's original instructions and the exact machine code assembled for the DLL. It checks all 16 edit boundaries, validates region fingerprints and verifies the activation callback target. It compares one million cases for bounds, overlap decisions, new and cached transforms and maximum solver errors. The AVX/FMA test compares two million solver updates bit for bit, including returned residuals, impulses and velocities. It also checks callback order, body state and island parent links across different array lengths.

A synthetic test submits all 190 pairs of 20 bodies on a 5 by 4 grid to the game's tree walk. Each body contains 64 unit cubes. The original and patched searches emitted identical ordered lists of candidate pairs for separated, touching and overlapping arrangements. Search times exclude contact generation, solving and rendering. The harness reports individual timings as well. A single box check includes setup that the full walk shares across many boxes. Solver performance also depends on how many consecutive constraints share the same bodies.

## Build and reproduce

Use Linux x86-64 with GCC, MinGW-w64, Python and filelock. Set `GAME` to your game directory. The comparison extracts verified code from your local executable into a temporary directory, runs it against the replacement blocks and removes the temporary files. The installer test uses a disposable copy and requires the shared loader.

```sh
bash patches/physics-performance/runtime/build.sh
python patches/physics-performance/tests/compare.py "$GAME/Release/ScrapMechanic.exe"
python patches/physics-performance/tests/installer.py "$GAME"
python Patch-Manager/build_patch_releases.py --patch physics-performance --version 0.2.0
```
