# Quiet Local Maps

This optional Patch Manager toggle hides the unpublished world and tile notifications when starting a new custom map on Scrap Mechanic 0.7.3.776. The change applies to the running game. It leaves the executable, worlds, saves and Workshop metadata on disk unchanged.

Patch Manager 1.5.2 bundles this patch. On earlier versions with catalog support, click **Refresh**, then **Download** on the Quiet Local Maps row.

Close the game and enable **Quiet Local Maps**. Launch the game normally with SM-DLL-Injector 1.8 installed. The Networking Fix package includes this loader. Disable the toggle with the game closed to restore the prompts on the next launch.

The patch does not upload content or make an unpublished map available to friends. The game still performs dependency checks. Warnings for other local content, including mods, can still appear.

## Build

From the repository root, build the module before building the AppImage.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/quiet-local-maps/runtime/quiet_maps.c \
  -o patches/quiet-local-maps/runtime/QuietLocalMaps.dll
```
