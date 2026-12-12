"""Toggle the experimental guest timing and connection HUD on Scrap Mechanic 0.7.3.776."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from filelock import FileLock, Timeout


RUNTIME = Path(__file__).resolve().parent / "runtime"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
FRAME_HASH = "604e1d8097c46c91741050a02290c4bb05a7a5a5cc1044df7829f917294bb074"
START = b"\n\n-- BEGIN Scrap Mechanic Patch Manager: Multiplayer Sync\ndo\n"
END = b"\nend\n-- END Scrap Mechanic Patch Manager: Multiplayer Sync\n"


def without_hud(script):
    before, start, rest = script.partition(START)
    if not start and END not in script:
        return script
    if script.count(START) != 1 or script.count(END) != 1 or END not in rest:
        raise ValueError("BasePlayer.lua has an incomplete or duplicate Multiplayer Sync block.")
    return before + rest.partition(END)[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def check_game(game):
    with (game / "Release/ScrapMechanic.exe").open("rb") as executable:
        executable.seek(0x42d700)
        if digest(executable.read(719)) != FRAME_HASH:
            raise ValueError("Multiplayer Sync requires the 0.7.3.776 frame update routine.")
    loader = game / "Release/vcruntime140_1.dll"
    if not loader.is_file() or digest(loader.read_bytes()) != LOADER_HASH:
        raise ValueError("Enable Networking Fix to install SM-DLL-Injector 1.8 first.")


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if command.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before changing Multiplayer Sync.")


def configure(game, action):
    player = game / "Data/Scripts/game/BasePlayer.lua"
    module = game / "Release/DLLModules/MultiplayerSync.dll"
    layout = game / "Data/Gui/Layouts/Hud/MultiplayerSync.layout"
    data = game / "Data/MultiplayerSync"
    record = data / "installed.json"
    for path in (player, module, module.parent, layout, data, record):
        if path.is_symlink():
            raise ValueError(f"Cannot manage a symbolic link at {path.name}.")
    script = player.read_bytes()
    base = without_hud(script)
    files = (module, layout)
    installed = json.loads(record.read_text()) if record.is_file() else {}
    if not isinstance(installed, dict) or any(not isinstance(values, list) for values in installed.values()):
        raise ValueError("Invalid Multiplayer Sync install record.")
    for path in files:
        if path.exists() and digest(path.read_bytes()) not in installed.get(path.name, []):
            raise ValueError(f"Unrecognized {path.name}. Move it aside before changing Multiplayer Sync.")
    enabled = base != script and all(path.exists() for path in files)
    if action == "status":
        return {"enabled": enabled}

    if action == "enable":
        check_game(game)
        if b"function BasePlayer.cl_localPlayerUpdate" not in base:
            raise ValueError("Unsupported BasePlayer.lua.")
        hud = (RUNTIME / "SyncHud.lua").read_bytes().rstrip(b"\r\n")
        assets = {path: (RUNTIME / path.name).read_bytes() for path in files}
        # Record both versions before replacing files so a retry can finish a partial update.
        known = {}
        for path, content in assets.items():
            hashes = {digest(content)}
            if path.exists():
                hashes.add(digest(path.read_bytes()))
            known[path.name] = sorted(hashes)
        changes = {record: json.dumps(known).encode(), layout: assets[layout],
                   player: base + START + hud + END, module: assets[module]}
    else:
        changes = {module: None, player: base, layout: None, record: None}
    previous = {}
    try:
        for path, content in changes.items():
            old = path.read_bytes() if path.exists() else None
            if old != content:
                replace(path, content)
                previous[path] = old
    except OSError:
        for path, old in reversed(previous.items()):
            replace(path, old)
        raise
    if action == "disable" and data.is_dir():
        for name in ("status.json", "status.tmp"):
            (data / name).unlink(missing_ok=True)
    return {"enabled": action == "enable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path)
    parser.add_argument("action", choices=("status", "enable", "disable"))
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if not (game / "Release/ScrapMechanic.exe").is_file():
            raise ValueError("Choose the game folder containing Release/ScrapMechanic.exe.")
        if args.action == "status":
            result = configure(game, args.action)
        else:
            with FileLock(game / ".multiplayer-sync.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Multiplayer Sync.\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
