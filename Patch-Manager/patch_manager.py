"""Install, update, or remove Scrap Mechanic patches."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from patch_manager_config import Settings, config_path
from patch_sources import (
    BUNDLED, BUNDLED_VERSION, LOCAL_VERSIONS, Manifest, add_source, bundled_path, cache_package, catalog, install_record,
    installed_package, local_json, local_release, package_path, pause_catalog, published_versions, read_manifest,
    refresh_catalogs, save_json, version_key,
)


SLIM = "slim-connect-tool"
MCP = "scrap-mechanics-mcp"
WORLD_MCP = "world-builder-mcp"
NOCLIP = "noclip"
QUIET_POPUPS = "quiet-local-maps"
POPUP_MODES = {"tiles": "Unpublished tiles and worlds", "all": "All error popups"}
BULLET_EXPERIMENTS = "bullet-experiments"
VERSIONED_RUNTIMES = (BULLET_EXPERIMENTS, QUIET_POPUPS, "water-performance", "unlimited-zoom", "lift-retention", "lift-performance", "blueprint-refresh")
BULLET_PROFILES = {
    "parallel": "Parallel (two threads per group)",
    "native": "Native Parallel (all rows)",
    "dynamic": "Dynamic (shared thread pool)",
    "parallel4": "Parallel 4 (up to 4 threads per group)",
    "parallel6": "Parallel 6 (up to 6 threads per group)",
    "parallel8": "Parallel 8 (up to 8 threads per group)",
    "auto": "Auto (Traction or Parallel)",
    "traction": "Traction (single thread, zero friction shortcut)",
    "momentum": "Momentum (150 passes, impulse prediction)",
    "momentum120": "Momentum 120 (aggressive prediction)",
    "express": "Express (150 on large groups, 210 otherwise)",
    "combined": "Combined (210 joint / 160 contact passes)",
    "performance": "Performance beta (150 joint / 110 contact passes)",
    "continuous": "Continuous (90 joint / 90 contact passes)",
    "sprint": "Sprint (105 joint / 75 contact passes)",
    "adaptive": "Adaptive (150 / 110) — train instability observed",
    "turbo": "Turbo (105 / 75) — train instability observed",
    "all": "All experiments",
    "callbacks": "Skip redundant joint callbacks",
    "contact160": "160 contact passes (aggressive)",
    "190": "190 solver passes",
    "baseline": "Baseline",
}


def selected_entry(patch, metadata):
    if metadata:
        return package_path(metadata)[1]
    return bundled_path(patch)[1] if patch in BUNDLED else None


def invoke(script, arguments):
    if not script.is_file():
        raise ValueError(f"Missing patch entry point: {script}")
    result = subprocess.run([sys.executable, str(script), *arguments],
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"Patcher exited with code {result.returncode}")
    response = json.loads(result.stdout)
    if not isinstance(response, dict) or not isinstance(response.get("enabled"), bool):
        raise ValueError("The installer must report a JSON object with an enabled boolean.")
    return response


def apply_patch(patch, metadata, action, game, user_data, key=None):
    script = selected_entry(patch, metadata)
    if script is None:
        if action == "status":
            return {"enabled": False}
        raise ValueError("Download the patch with Update before enabling it.")

    if patch == NOCLIP:
        return invoke(script, ["--game", str(game), action, *([key] if key else [])])
    if patch == SLIM:
        command = {"enable": "install", "disable": "restore"}.get(action, action)
        return invoke(script, ["--game", str(game), "--json", command])
    if patch == MCP:
        status = invoke(script, ["--user-data", str(user_data), action])
        if game is not None:
            runtime_action = {"enable": "enable_mcp", "disable": "disable_mcp"}.get(action, "status")
            runtime = installed_package(NOCLIP, game, user_data)
            try:
                result = apply_patch(NOCLIP, runtime, runtime_action, game, user_data)
            except (ValueError, OSError) as error:
                status["native_settings_error"] = str(error)
            else:
                status["native_gate_settings"] = status["enabled"] and result.get("native_gate_settings", False)
        return status

    arguments = []
    paths = metadata["paths"] if metadata else BUNDLED[patch][2]
    for name, path in (("game", game), ("user_data", user_data)):
        if name in paths:
            flag = "--" + name.replace("_", "-")
            arguments.extend([flag, str(path)])
    if (patch, action) in ((QUIET_POPUPS, "mode"), (BULLET_EXPERIMENTS, "profile")):
        return invoke(script, [*arguments, action, key])
    return invoke(script, [*arguments, action])


def version_of(patch, metadata):
    if metadata:
        return metadata["version"]
    if patch in LOCAL_VERSIONS:
        return LOCAL_VERSIONS[patch]
    if patch in (NOCLIP, SLIM):
        package, _ = bundled_path(patch)
        filename = "NoclipLuaProxy.dll" if patch == NOCLIP else "SlimConnectToolRuntime.dll"
        if not (package / "runtime" / filename).is_file():
            return None
    return BUNDLED_VERSION if patch in BUNDLED else None


def installed_version(patch, metadata, status, game, user_data):
    if patch in VERSIONED_RUNTIMES and not metadata and status.get("enabled"):
        return status.get("runtime_version")
    if metadata or not status.get("enabled") or patch not in (NOCLIP, SLIM, MCP):
        return version_of(patch, metadata)
    package, _ = bundled_path(patch)
    if patch == NOCLIP:
        installed = game / "Release/lua51.dll"
        expected = package / "runtime/NoclipLuaProxy.dll"
        script = package / "runtime/Noclip.lua"
        if script.read_bytes().rstrip(b"\r\n") not in (game / "Data/Scripts/game/BasePlayer.lua").read_bytes():
            return None
    elif patch == MCP:
        installed = user_data / "Mods/6f28c93b-99e0-44d8-9b58-e36b768a08e2/Scripts/MCPBridge.lua"
        expected = package / "game-mod/Scripts/MCPBridge.lua"
    else:
        installed = game / "Release/SlimConnectToolRuntime.dll"
        expected = package / "runtime/SlimConnectToolRuntime.dll"
    if not installed.is_file() or not expected.is_file():
        return None
    return version_of(patch, None) if installed.read_bytes() == expected.read_bytes() else None


def apply_selected(patch, metadata, state, game, user_data):
    if state == "native":
        result = apply_patch(patch, metadata, "enable_mcp", game, user_data)
        if not result.get("native_gate_settings"):
            raise ValueError("The installer did not enable the shared runtime.")
    elif state == "enabled":
        result = apply_patch(patch, metadata, "enable", game, user_data)
        if not result.get("enabled") or result.get("native_settings_error"):
            raise ValueError(result.get("native_settings_error") or "The installer did not enable the patch.")


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            argv = process.read_bytes().split(b"\0")
        except OSError:
            continue
        if argv and argv[0].replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before applying an update or rollback.")


def change_package(patch, entry, action, record, state, game, user_data, version=None, digest=None):
    current = state.get("current")
    previous_status = apply_patch(patch, current, "status", game, user_data)
    current_version = installed_version(patch, current, previous_status, game, user_data)
    if action in ("update", "select"):
        if action == "update" and state.get("staged"):
            staged = state["staged"]
            candidate = Manifest.parse(staged, staged["archive"])
            if candidate.id != patch or candidate.paths != tuple(entry["paths"]):
                raise ValueError("The staged package does not match this patch.")
        elif action == "select":
            version_key(version)
            releases = published_versions(patch, entry)
            candidate = next((item for item in releases if item.version == version), None)
            if not candidate:
                raise ValueError(f"Version {version} is not listed by this patch source.")
            if digest is not None and candidate.sha256 != digest:
                raise ValueError("The selected release changed. Refresh Versions and try again.")
        else:
            bundled = LOCAL_VERSIONS.get(patch)
            if (patch in VERSIONED_RUNTIMES and current is None and previous_status.get("enabled")
                    and bundled and (not current_version or version_key(current_version) < version_key(bundled))):
                status = apply_patch(patch, None, "enable", game, user_data)
                return {**status, "version": bundled, "can_rollback": False}
            if not entry["source"]:
                raise ValueError("This locally bundled patch has no update source.")
            candidate = read_manifest(entry["source"])
            if candidate.id != patch or candidate.paths != tuple(entry["paths"]):
                raise ValueError("The source changed the patch ID or required install paths.")
        for known in (current, state.get("previous")):
            if known and known["version"] == candidate.version and known["sha256"] != candidate.sha256:
                raise ValueError("The source changed an existing release. Publish a new patch version.")
        if current_version == candidate.version or (
                action == "update" and current_version and version_key(candidate.version) < version_key(current_version)):
            return {**previous_status, "version": current_version, "can_rollback": state.get("has_previous", False)}
        target = cache_package(candidate)
    else:
        if not state.get("has_previous"):
            raise ValueError("There is no previous patch version to restore.")
        target = state.get("previous")
    enabled = previous_status.get("enabled")
    native_only = patch == NOCLIP and previous_status.get("native_gate_settings")
    check = apply_patch(patch, target, "status", game, user_data)
    mode = "enabled" if enabled else "native" if native_only else None
    if mode:
        ensure_closed()
        save_json(record, {**state, "pending": mode})
        try:
            apply_selected(patch, target, mode, game, user_data)
        except (ValueError, OSError) as error:
            try:
                apply_selected(patch, current, mode, game, user_data)
            except (ValueError, OSError) as restore_error:
                raise ValueError(f"Update failed and recovery is pending. {error}. {restore_error}") from restore_error
            save_json(record, state)
            raise ValueError(f"Update failed and the previous patch was reapplied. {error}") from error
    can_rollback = version_of(patch, current) is not None
    save_json(record, dict(current=target, previous=current, has_previous=can_rollback))
    status = apply_patch(patch, target, "status", game, user_data) if mode else check
    return {**status, "version": version_of(patch, target), "can_rollback": can_rollback}


def run_patch(patch, action, game, user_data, key=None, version=None, digest=None):
    from filelock import FileLock, Timeout

    patch = MCP if patch == "blueprint-editor" else patch
    entry = catalog().get(patch)
    if entry is None:
        raise ValueError(f"Unknown patch {patch}. Add its source first.")
    if action == "versions":
        return {"versions": [{"version": release.version, "sha256": release.sha256}
                             for release in published_versions(patch, entry)]}
    provided = dict(game=game, user_data=user_data)
    for path in entry["paths"]:
        if provided[path] is None:
            raise ValueError(f"Set the {'game installation' if path == 'game' else 'user data'} path.")
    game = game.expanduser().resolve() if game else None
    user_data = user_data.expanduser().resolve() if user_data else None
    record = install_record(patch, game, user_data)

    def run_action():
        state = local_json(record, {})
        current = state.get("current")
        if state.get("pending"):
            if action in ("status", "check"):
                return {"error": "Update recovery pending. Run Update to recover the previous version.",
                        "version": version_of(patch, current), "can_rollback": state.get("has_previous", False)}
            ensure_closed()
            apply_selected(patch, current, state.pop("pending"), game, user_data)
            save_json(record, state)
        if action == "stage":
            # Cache a local build for the Update button without running its installer.
            path = Path(key)
            candidate = Manifest.parse(json.loads(path.read_text(encoding="utf-8")), path.resolve().as_uri())
            if candidate.id != patch or candidate.paths != tuple(entry["paths"]):
                raise ValueError("The local build does not match this patch.")
            installed = version_of(patch, current)
            if installed and version_key(candidate.version) <= version_key(installed):
                raise ValueError("Stage a newer version than the installed patch.")
            archive = path.with_name(f"{patch}-{candidate.version}.zip")
            staged = cache_package(candidate, archive_path=archive)
            save_json(record, {**state, "staged": staged})
            return {"version": installed, "available_version": candidate.version, "update_available": True}
        if action in ("update", "rollback", "select"):
            return change_package(patch, entry, action, record, state, game, user_data, version, digest)
        status = apply_patch(patch, current, "status" if action == "check" else action, game, user_data, key)
        installed = installed_version(patch, current, status, game, user_data)
        status.update(version=installed, can_rollback=state.get("has_previous", False))
        if patch in VERSIONED_RUNTIMES and current is None and status.get("enabled"):
            bundled = LOCAL_VERSIONS.get(patch)
            if bundled and (installed is None or version_key(installed) < version_key(bundled)):
                status.update(available_version=bundled, update_available=True)
        if state.get("staged"):
            status.update(available_version=state["staged"]["version"], update_available=True)
        if action == "check" and entry["source"] and not status.get("update_available"):
            manifest = read_manifest(entry["source"])
            if manifest.id != patch or manifest.paths != tuple(entry["paths"]):
                raise ValueError("The source changed the patch ID or required install paths.")
            status["available_version"] = manifest.version
            status["update_available"] = installed is None or version_key(manifest.version) > version_key(installed)
        return status

    def run():
        status = run_action()
        # The GUI replaces a row with each action result, including a rollback.
        # Keep staged builds, bundled upgrades and explicit online checks authoritative.
        installed = status.get("version")
        if installed and "enabled" in status and "available_version" not in status:
            release = local_release(patch, entry)
            if release and version_key(release.version) > version_key(installed):
                status.update(available_version=release.version, update_available=True)
        return status

    if action in ("status", "check"):
        return run()
    lock = config_path().with_name("patch-install.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(lock, timeout=5):
            return run()
    except Timeout as error:
        raise ValueError("Another Patch Manager is changing patches.") from error


def launch_mcp(arguments):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--user-data", type=Path)
    args, _ = parser.parse_known_args(arguments)
    if args.user_data is None and arguments == ["serve"]:
        saved = Settings.read(config_path()).user_data
        if not saved:
            parser.error("Set user data in Patch Manager or pass --user-data.")
        args.user_data = Path(saved)
        arguments = ["--user-data", saved, "serve"]
    installed = installed_package(MCP, None, args.user_data.expanduser().resolve()) if args.user_data else None
    script = selected_entry(MCP, installed)
    os.execv(sys.executable, [sys.executable, str(script), *arguments])


def launch_world_mcp(arguments):
    parser = argparse.ArgumentParser(description="Serve Tile Editor and World Builder tools")
    parser.add_argument("--game", type=Path)
    parser.add_argument("--user-data", type=Path)
    parser.add_argument("action", choices=("serve", "studio"), default="serve", nargs="?")
    args = parser.parse_args(arguments)
    settings = Settings.read(config_path())
    if not (args.game or settings.game) or not (args.user_data or settings.user_data):
        parser.error("Set game and user data in Patch Manager or pass --game and --user-data.")
    game = Path(args.game or settings.game).expanduser().resolve()
    user = Path(args.user_data or settings.user_data).expanduser().resolve()
    script = selected_entry(WORLD_MCP, installed_package(WORLD_MCP, game, user))
    os.execv(sys.executable, [sys.executable, str(script), "--game", str(game), "--user-data", str(user), args.action])


def main():
    if sys.argv[1:] == ["manager-version"]:
        from manager_update import VERSION
        print(VERSION)
        return 0
    if sys.argv[1:2] == ["world-mcp"]:
        launch_world_mcp(sys.argv[2:])
    if sys.argv[1:2] == ["mcp"]:
        launch_mcp(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, help="Scrap Mechanic installation directory")
    parser.add_argument("--user-data", type=Path, help="Scrap Mechanic User_<Steam ID> directory")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "check"):
        commands.add_parser(action).add_argument("patch", nargs="?")
    for action in ("enable", "disable", "update", "rollback"):
        commands.add_parser(action).add_argument("patch")
    stage = commands.add_parser("stage", help="Prepare a local release for manual installation with Update")
    stage.add_argument("patch")
    stage.add_argument("key", metavar="MANIFEST", type=Path)
    commands.add_parser("versions").add_argument("patch")
    select = commands.add_parser("select")
    select.add_argument("patch")
    select.add_argument("version")
    select.add_argument("--sha256")
    bind = commands.add_parser("bind")
    bind.add_argument("patch", choices=(NOCLIP,))
    bind.add_argument("key", type=str.upper)
    mode = commands.add_parser("mode")
    mode.add_argument("patch", choices=(QUIET_POPUPS,))
    mode.add_argument("key", choices=tuple(POPUP_MODES))
    profile = commands.add_parser("profile", description=(
        "Bullet Experiments supports Simple 1–8 for Parallel, Auto and Traction since 0.9.0. "
        "Version 0.11.0 adds Native Parallel, Dynamic and Parallel 4/6/8 with the native pass count. "
        "Native Parallel keeps all rows and works with Collisions 0.9 through 0.12. "
        "Turn Collisions off to compare against the original row functions. "
        "Dynamic optimizes row calculations since 0.12.0 and pairs dot products in 0.13.0. "
        "Thread limits depend on available CPUs and concurrent groups. "
        "Older experiments target Simple 4 only. "
        "Changing profiles leaves the game quality setting unchanged."
    ))
    profile.add_argument("patch", choices=(BULLET_EXPERIMENTS,))
    profile.add_argument("key", choices=tuple(BULLET_PROFILES))
    commands.add_parser("refresh", help="Discover new patches from subscribed catalogs")
    commands.add_parser("pause-catalog").add_argument("url")
    add = commands.add_parser("add-source")
    add.add_argument("url")
    add.add_argument("--patch")
    args = parser.parse_args()
    if args.action in ("add-source", "pause-catalog", "refresh"):
        try:
            if args.action == "refresh":
                result = refresh_catalogs()
            elif args.action == "pause-catalog":
                pause_catalog(args.url)
                result = {"paused": args.url}
            else:
                result = add_source(args.url, args.patch)
        except (ValueError, OSError) as error:
            print(json.dumps({"error": str(error)}))
            return 1
        print(json.dumps(result))
        return int(bool(result.get("errors")))
    result = {}
    failed = False
    if args.action == "check" and not args.patch:
        for url, error in refresh_catalogs()["errors"].items():
            print(f"Could not refresh {url}. {error}", file=sys.stderr)
            failed = True
    for patch in (args.patch,) if args.patch else catalog():
        try:
            result[patch] = run_patch(patch, args.action, args.game, args.user_data, getattr(args, "key", None),
                                      getattr(args, "version", None), getattr(args, "sha256", None))
        except (ValueError, OSError, zipfile.BadZipFile) as error:
            result[patch] = {"error": str(error)}
            failed = True
    print(json.dumps(result, indent=2))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
