# Multiplayer Sync (experimental)

This optional guest-side patch targets Scrap Mechanic 0.7.3.776 with SM-DLL-Injector 1.8. The host can play with the standard game. Install Networking Fix first for its loader. The two patches address different sources of delay.

Close the game. In Patch Manager, open **Patch sources → Add a patch**, paste the following URL, then download and enable **Multiplayer Sync (experimental)**.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/multiplayer-sync.json
```

When joining a host, **F6** hides or shows the meter at the top left. Steam reports ping in milliseconds, the estimated local outgoing queue delay, and the percentage of packets delivered in order as measured locally. A dash indicates an unavailable reading. The meter also shows the local simulation tick rate and approximate FPS. The game must log its client connection handle for Steam measurements to work. The add-on reads connection notifications from the local game log and writes only numerical measurements and HUD visibility to `Data/MultiplayerSync/status.json`.

The standard guest simulation runs up to two 25 ms ticks per rendered frame. At 15 FPS that caps local simulation at 30 ticks/s. This add-on allows a third tick on a slow guest frame and submits the corresponding inputs in order. It keeps the host limit at two. Extra physics work may reduce FPS on CPU-bound machines. Long network travel times and host slowdowns can still cause corrections.

The module verifies the frame routine before making in-memory changes. The installer adds a marked HUD block to `BasePlayer.lua` and a separate layout. **Disable** with the game closed to remove both and the module. The original Networking Fix stays independently selectable.

The timing paths have been exercised in emulation. Live multiplayer behavior needs confirmation. To build from source, run `bash patches/multiplayer-sync/runtime/build.sh` with x86-64 MinGW-w64 and then `python Patch-Manager/build_patch_releases.py --patch multiplayer-sync --version 0.1.0`.

## Local diagnostics

To record the existing meter, enter a world and run the following command from this directory. Substitute the game folder on the machine being measured. This requires Python 3 and the installed Multiplayer Sync module.

```sh
python record_session.py --game "/path/to/Scrap Mechanic" --seconds 120
```

The CSV is created in the current directory. It contains elapsed time, local tick number, local ticks per second and available Steam network counters. The guest should leave F6 visible. Missing network readings are blank, including on the host in a local game. The recorder reads only the numeric status file. Neither positional corrections nor remote physics states are measured.

For a headless timing check, build the module first and run `uv run --with unicorn python check_frame.py` here with x86-64 MinGW installed. The check verifies that the assembled frame blocks match bytes in the DLL, emulates tick accounting and collects the guest input tick numbers with a stubbed send. No network session is opened.
