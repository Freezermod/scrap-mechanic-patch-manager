# Lift Retention 0.1.0

Carry an existing creation across a procedural world without losing the lift selection when the starting area streams out. Select and place the creation normally. Right-click to cancel.

Requires Scrap Mechanic 0.7.3.776 and SM-DLL-Injector 1.8 (included with Networking Fix). With the game closed, build with `bash patches/lift-retention/runtime/build.sh` using MinGW-w64 and enable **Lift Retention** in the local Patch Manager. Disable it there to remove the DLL. Lift Performance is optional.

Each lift collision preview records the first selected body's current physics cell and world ID. The patch adds one temporary streaming request with the game's normal loadCell radii. This keeps nearby simulation active and can increase the cost of carrying an object. Empty previews clear the request. If the tool stops sending previews, the request expires after 1.5 seconds. The game still checks whether the original creation exists and can be moved. The patch leaves saves, Lua scripts and the executable on disk unchanged.

Tested in single-player Better Map with a driver’s seat. Multiplayer, very large creations spanning multiple cells and custom tools that replace the lift preview have not been verified. A remote server controls its own streaming.
