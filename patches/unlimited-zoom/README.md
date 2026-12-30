# Unlimited Zoom 0.1.0

Use Alt + mouse wheel or C and X as usual. The camera can pull back past the original ten steps. The patch raises the standing and seated counters to 2,147,483,646 and removes the upper distance clamp in memory. The close view and camera collision checks remain active. Terrain streaming and draw distance still limit what you can see.

Requires Scrap Mechanic 0.7.3.776 and SM-DLL-Injector 1.8 (included with Networking Fix). With the game closed, build with `bash patches/unlimited-zoom/runtime/build.sh` using MinGW-w64, then enable **Unlimited Zoom** in the local Patch Manager. Disable it there to remove the DLL.

Tested on foot with both control schemes. Also tested with Alt + wheel in a driver’s seat. Scripted cameras have not been tested.
