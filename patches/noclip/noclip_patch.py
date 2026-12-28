"""Manage the shared Lua runtime and the optional Noclip player script."""

import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile


RUNTIME = Path(__file__).resolve().parent / "runtime"
STOCK_LUA = "ad2909db22208e39c8d87352ce998ce8413f44e00623d93868597a76d289ebd1"
LEGACY_HOOK = b'\n\n-- Scrap Mechanic Patch Manager: Noclip\ndofile( "$GAME_DATA/ScrapNoclip/Noclip.lua" )\n'
HOOK_START = b"\n\n-- BEGIN Scrap Mechanic Patch Manager: Noclip\ndo\n"
HOOK_END = b"\nend\n-- END Scrap Mechanic Patch Manager: Noclip\n"
KEY_CODES = {key: ord(key) for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
KEY_CODES.update({f"F{index}": 111 + index for index in range(1, 13)})
DEFAULT_KEY = "V"


def player_without_noclip(source):
    source = source.replace(LEGACY_HOOK, b"", 1)
    before, start, rest = source.partition(HOOK_START)
    if not start:
        return source
    _, end, after = rest.partition(HOOK_END)
    if not end:
        raise ValueError("BasePlayer.lua contains an incomplete Noclip patch.")
    return before + after


def read_key(binding):
    if not binding.is_file():
        return DEFAULT_KEY
    key = json.loads(binding.read_text()).get("key")
    if key not in KEY_CODES:
        raise ValueError("Noclip has an invalid key in binding.json.")
    return key


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data, mode=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        staging = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary.close()
            if mode is not None:
                staging.chmod(mode)
            staging.replace(path)
        finally:
            staging.unlink(missing_ok=True)


def configure_noclip(game, action, key=None, *, profile=None):
    if not (game / "Release" / "ScrapMechanic.exe").is_file():
        raise ValueError("Choose the Scrap Mechanic folder containing Release/ScrapMechanic.exe.")
    if action == "status":
        return apply_noclip(game, action, profile=profile)

    from filelock import FileLock, Timeout

    data = game / "Data" / "ScrapNoclip"
    data.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(data / "install.lock", timeout=0):
            return apply_noclip(game, action, key, profile=profile)
    except Timeout as error:
        raise ValueError("Another Patch Manager is changing Noclip.") from error


def apply_noclip(game, action, key=None, *, profile=None):
    library = game / "Release" / "lua51.dll"
    original = game / "Release" / "ScrapNoclipLuaOriginal.dll"
    player_script = game / "Data" / "Scripts" / "game" / "BasePlayer.lua"
    data = game / "Data" / "ScrapNoclip"
    legacy_script = data / "Noclip.lua"
    binding = data / "binding.json"
    settings_layout = game / "Data" / "Gui" / "Layouts" / "Interactable" / "ScrapNoclipSettings.layout"
    manifest = data / "proxy.json"
    library_data = library.read_bytes()
    player_data = player_script.read_bytes()
    is_stock = sha256(library_data) == STOCK_LUA
    base_player = player_without_noclip(player_data)
    has_hook = base_player != player_data
    has_runtime = False
    installed = json.loads(manifest.read_text()) if manifest.is_file() else {}
    mcp_enabled = bool(installed.get("mcp"))
    gravity = set(installed.get("gravity", []))
    if not is_stock:
        if sha256(library_data) not in installed.get("known", []):
            raise ValueError("The shared patch runtime requires the stock Lua library from Scrap Mechanic 0.7.3.776.")
        if not original.is_file() or sha256(original.read_bytes()) != STOCK_LUA:
            raise ValueError("The stock Lua runtime backup is missing or has changed.")
        has_runtime = True

    if action in ("enable", "enable_mcp", "enable_gravity"):
        payload = RUNTIME / "NoclipLuaProxy.dll"
        if not payload.is_file():
            raise ValueError("Build NoclipLuaProxy.dll with noclip/runtime/build.py first.")
        if action == "enable" and b"BasePlayer = class(" not in player_data:
            raise ValueError("The selected game's BasePlayer.lua uses an unsupported structure.")
        backup = library_data if is_stock else original.read_bytes()
        if original.is_file() and sha256(original.read_bytes()) != STOCK_LUA:
            raise ValueError(f"A different Lua backup already exists at {original}.")
        mode = stat.S_IMODE(library.stat().st_mode)
        if not original.is_file():
            atomic_write(original, backup, mode)
        if action == "enable":
            settings_layout.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(settings_layout, (RUNTIME / settings_layout.name).read_bytes())
            runtime_script = (RUNTIME / "Noclip.lua").read_bytes().rstrip(b"\r\n")
            patched = base_player + HOOK_START + runtime_script + HOOK_END
            if patched != player_data:
                atomic_write(player_script, patched, stat.S_IMODE(player_script.stat().st_mode))
            legacy_script.unlink(missing_ok=True)
            has_hook = True
        elif action == "enable_mcp":
            mcp_enabled = True
        else:
            gravity.add(profile)
        proxy = payload.read_bytes()
        # Keep the previous runtime hash recoverable until replacement succeeds.
        known = {sha256(proxy)}
        if has_runtime:
            known.add(sha256(library_data))
        atomic_write(manifest, json.dumps({**installed, "known": sorted(known), "mcp": mcp_enabled,
                                           "gravity": sorted(gravity)}).encode())
        if proxy != library_data:
            atomic_write(library, proxy, mode)
        has_runtime = True
    elif action in ("disable", "disable_mcp", "disable_gravity"):
        if action == "disable":
            if has_hook:
                atomic_write(player_script, base_player, stat.S_IMODE(player_script.stat().st_mode))
            for path in (legacy_script, settings_layout, data / "input.json"):
                path.unlink(missing_ok=True)
            has_hook = False
        elif action == "disable_gravity":
            gravity.discard(profile)
            atomic_write(manifest, json.dumps({**installed, "gravity": sorted(gravity)}).encode())
        elif mcp_enabled:
            mcp_enabled = False
            atomic_write(manifest, json.dumps({**installed, "mcp": False}).encode())
        if has_runtime and not has_hook and not mcp_enabled and not gravity:
            atomic_write(library, original.read_bytes(), stat.S_IMODE(library.stat().st_mode))
            has_runtime = False
    elif action == "bind":
        if key not in KEY_CODES:
            raise ValueError("Choose an A–Z or F1–F12 key for Noclip.")
        settings = json.loads(binding.read_text()) if binding.is_file() else {}
        settings.update(key=key, virtual_key=KEY_CODES[key])
        atomic_write(binding, json.dumps(settings).encode())

    result = {"enabled": has_runtime and has_hook, "binding": read_key(binding)}
    if profile and profile in gravity and has_runtime:
        result["gravity_input"] = True
    if has_runtime and mcp_enabled:
        result["native_gate_settings"] = True
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("status", "enable", "disable", "enable_mcp", "disable_mcp", "bind"))
    parser.add_argument("key", nargs="?")
    args = parser.parse_args()
    try:
        print(json.dumps(configure_noclip(args.game, args.action, args.key)))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
