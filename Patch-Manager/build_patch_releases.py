"""Build immutable patch ZIPs and GitHub update manifests."""

import argparse
import hashlib
from pathlib import Path
import zipfile

from patch_sources import BUNDLED, BUNDLED_VERSION, PROJECT, REPOSITORY, save_json, version_key

# These can be installed through Patch sources without changing the stable AppImage.
OPTIONAL = {
    "renderer-performance": (
        "Renderer Performance (experimental)",
        "Accelerates visibility checks for camera and shadow rendering on AVX2 CPUs. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "renderer_performance.py",
    ),
    "physics-performance": (
        "Physics Performance (experimental)",
        "Parallelizes physics setup in large worlds and speeds up compound collision checks. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "physics_performance.py",
    ),
    "multiplayer-sync": (
        "Multiplayer Sync (experimental)",
        "Guest catch-up for slow frames and an F6 ping meter. Requires the Networking Fix loader and game 0.7.3.776.",
        ("game",), "multiplayer_sync.py",
    ),
}
RELEASES = {**BUNDLED, **OPTIONAL}

PAYLOADS = {
    "renderer-performance": ("renderer_performance.py", "runtime/RendererPerformance.dll"),
    "physics-performance": ("physics_performance.py", "runtime/PhysicsPerformance.dll"),
    "slim-connect-tool": ("slim_connect_tool.py", "overlay_patch.py", "opacity_shaders.py",
                          "runtime/SlimConnectToolRuntime.dll", "runtime/IMGUI-LICENSE.txt"),
    "scrap-mechanics-mcp": ("scrap_mechanics_mcp.py", "game-mod"),
    "noclip": ("noclip_patch.py", "runtime/NoclipLuaProxy.dll", "runtime/Noclip.lua",
               "runtime/ScrapNoclipSettings.layout"),
    "networking-fix": ("networking_fix.py",),
    "multiplayer-sync": ("multiplayer_sync.py", "runtime/MultiplayerSync.dll",
                         "runtime/MultiplayerSync.layout", "runtime/SyncHud.lua"),
}


def package_files(patch):
    root = PROJECT / "patches" / patch
    for name in PAYLOADS[patch]:
        source = root / name
        if not source.exists():
            raise FileNotFoundError(source)
        files = sorted(source.rglob("*")) if source.is_dir() else [source]
        for item in files:
            relative = item.relative_to(root)
            if item.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                yield item, relative


def build(patch, version, output):
    name, description, paths, entry_point = RELEASES[patch]
    filename = f"{patch}-{version}.zip"
    target = output / filename
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, relative in package_files(patch):
            archive.write(source, relative.as_posix())
    manifest = {
        "schema": 1, "id": patch, "name": name, "description": description,
        "version": version, "entry_point": entry_point, "paths": list(paths),
        "archive": f"https://github.com/{REPOSITORY}/releases/download/{patch}-v{version}/{filename}",
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }
    save_json(output / f"{patch}.json", manifest)
    print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", choices=RELEASES)
    parser.add_argument("--version", default=BUNDLED_VERSION)
    parser.add_argument("--output", type=Path, default=PROJECT / "Patch-Manager/dist/releases")
    args = parser.parse_args()
    version_key(args.version)
    args.output.mkdir(parents=True, exist_ok=True)
    for patch in [args.patch] if args.patch else BUNDLED:
        build(patch, args.version, args.output)


if __name__ == "__main__":
    main()
