# Larger Block Selection

Drag to place or delete up to **80 × 80 blocks** in one layer. The usual limit is 16 × 16. The first block still has to be within reach. Use the normal build and delete buttons and check the preview before releasing, especially when removing blocks near a support.

## Install

Close Scrap Mechanic. This patch requires game version 0.7.3.776 and SM-DLL-Injector 1.8, which Networking Fix also provides. In Patch Manager, open **Patch sources → Add a patch** and paste this link.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/larger-block-selection.json
```

Download and enable **Larger Block Selection**. No world mod or new key binding is needed. To restore the original limits, close the game and disable the patch. Blocks already placed or deleted stay that way.

## Scope and testing

The installer adds `Release/DLLModules/LargerBlockSelection.dll`. At launch it verifies the game build and three code regions before changing the drag limits in memory. The executable stays unchanged. The placement limit counts the first block plus 79 more along each selected axis. The deletion routine also serves the paint tool, so the module checks which tool requested the selection. It preserves the existing paint and Challenge Builder Bot limits.

Tested in single-player Creative. Multiplayer and Survival are unverified. A large deletion can detach parts of a creation and trigger extra physics work.

## Build and check

From this directory run `./runtime/build.sh` with MinGW-w64 installed, then `python tests/installer.py "/path/to/Scrap Mechanic"`. The test uses copies of the executable and loader.

For an in-game check, use a disposable Creative world. Drag well past the limit on a wall with at least 80 blocks available on both axes. Check the cutout after release and repeat with a new slab. At four blocks per metre the maximum square measures 20 × 20 metres. Disable the patch and repeat on a fresh wall to check the stock 4 × 4 metre limit.
