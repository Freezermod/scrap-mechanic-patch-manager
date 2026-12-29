# Lift Performance 0.1.0

Optional experiment for Scrap Mechanic 0.7.3.776. It targets the pause when placing a large creation on the lift and the repeated work while aiming. It preserves the save, import and network paths.

Close the game, enable Lift Performance in **Physics → Lift** in Patch Manager 1.9.0 and restart. Use a copy of a single-player Creative world. The module requires SM-DLL-Injector 1.8 and the original `Data/Scripts/game/Lift.lua`. Networking Fix includes that loader. The installer refuses an unknown DLL, a modified original Lua file or an unsupported game binary. Disable the patch with the game closed to remove `Release/DLLModules/LiftPerformance.dll` and restore the original script byte for byte. Keep a copy if you edit the script yourself. The installer refuses to discard intervening edits.

## Placement

The game tests whether the lift platform supports a connected component. In the verified placement routine it gathers all connected bodies, then for each one gathers the whole component again and checks its shapes against the same platform. The first successful check leaves the component unchanged. A negative check can remove a body.

The DLL verifies five code regions, then replaces a single iterator setup at RVA `0x670838` in memory. It asks the original code to collect the live set. The optimization requires 8 to 2,048 bodies, resolved endpoints and a reciprocal joint list within a bounded validation budget. It invokes the original support test on the first member with a fresh shared reference. If that test succeeds, the other members would see the same set and support. Returning the iterator sentinel lets the game release the original references normally. If the test fails or validation is incomplete, the complete original loop runs. No result survives the invocation. No placement collision, removal or server permission check is disabled.

## Client preview

The installer inserts marked blocks around the original client selection and collision code. A successful selection may be reused for passive frames within one simulation tick when the same root and selection are still active. It rechecks that the root exists and is dynamic and liftable. While carrying, the collision preview also requires the same grid coordinates and rotation. A click, a cancellation, a forced import or a new tick recomputes the original checks. The preview can lag behind a change during that single tick. Placement still uses a fresh collision check. The script is shared by Creative, Survival and Challenge. Multiplayer and the other modes need separate tests.

## Developer checks

Run these commands from this directory. Set `SM_LIFT_LUA` to an unmodified local script to include the LuaJIT interaction test. The installer tests use disposable files.

```sh
sh runtime/build.sh
cc -std=c11 -Wall -Wextra -Werror -O2 -fsanitize=address,undefined test_component.c -o /tmp/sm-lift-test
/tmp/sm-lift-test
SM_LIFT_LUA="/path/to/Scrap Mechanic/Data/Scripts/game/Lift.lua" python -B -m unittest discover
```

The normal DLL writes no diagnostic file. In a private benchmark only, compile with `-DMEASURE` to record the first six 32-bit counters in `lift-report.bin` in the working directory. They count installation, collections, collected bodies, eligible groups, positive results and skipped repeated tests, respectively. This diagnostic build overwrites its report on launch.
