"""Build immutable patch ZIPs and GitHub update manifests."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from patch_sources import BUNDLED, BUNDLED_VERSION, DOWNLOADABLE, LOCAL_VERSIONS, PROJECT, REPOSITORY, release_list, save_json, version_key

# These can be installed through Patch sources without changing the stable AppImage.
OPTIONAL = {
    "larger-block-selection": (
        "Larger Block Selection",
        "Place or delete up to 80 × 80 blocks per drag. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "larger_block_selection.py",
    ),
    "gravity-tool": (
        "Gravity Tool",
        "Move, rotate, snap and freeze individual sections of a creation. Enable Gravity Tool in the Creative world mod list.",
        ("game", "user_data"), "gravity_tool.py",
    ),
    "renderer-performance": (
        "Renderer Performance (experimental)",
        "Accelerates visibility checks for camera and shadow rendering on AVX2 CPUs. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "renderer_performance.py",
    ),
    "physics-performance": (
        "Physics Performance (experimental)",
        "Speeds up sensor scans and compound collisions, and parallelizes physics setup. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "physics_performance.py",
    ),
    "multiplayer-sync": (
        "Multiplayer Sync (experimental)",
        "Guest catch-up for slow frames and an F6 ping meter. Requires the Networking Fix loader and game 0.7.3.776.",
        ("game",), "multiplayer_sync.py",
    ),
}
RELEASES = {**BUNDLED, **DOWNLOADABLE, **OPTIONAL}

PAYLOADS = {
    "lift-retention": ("lift_retention.py", "runtime/LiftRetention.dll"),
    "unlimited-zoom": ("unlimited_zoom.py", "runtime/UnlimitedZoom.dll"),
    "blueprint-refresh": ("blueprint_refresh.py", "runtime/BlueprintRefresh.dll", "runtime/JSON-LICENSE.txt"),
    "quiet-local-maps": ("quiet_local_maps.py", "runtime/QuietLocalMaps.dll"),
    "world-builder-mcp": ("world_builder_mcp.py", "projects.py", "tile_format.py", "world_format.py", "landscape.py",
                          "studio.py", "studio_tools.py", "models.py", "native_scene.py", "intersection.py",
                          "workshop.py", "viewport.py", "desktop.py"),
    "water-performance": ("water_performance.py", "runtime/WaterFirstQuery.dll"),
    "larger-block-selection": ("larger_block_selection.py", "runtime/LargerBlockSelection.dll"),
    "gravity-tool": ("gravity_tool.py", "game-mod"),
    "renderer-performance": ("renderer_performance.py", "runtime/RendererPerformance.dll"),
    "physics-performance": ("physics_performance.py", "runtime/PhysicsPerformance.dll"),
    "lift-performance": ("lift_performance.py", "runtime/preview.lua", "runtime/LiftPerformance.dll"),
    "bullet-experiments": ("bullet_experiments.py", "runtime/BulletExperiments.dll"),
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
    if patch in ("lift-retention", "unlimited-zoom"):
        yield root.parent / "native_installer.py", Path("native_installer.py")
    if patch == "gravity-tool":
        for name in ("noclip_patch.py", "runtime/NoclipLuaProxy.dll"):
            yield root.parent / "noclip" / name, Path("shared") / name
    for name in PAYLOADS[patch]:
        source = root / name
        if not source.exists():
            raise FileNotFoundError(source)
        files = sorted(source.rglob("*")) if source.is_dir() else [source]
        for item in files:
            relative = item.relative_to(root)
            if item.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                yield item, relative


def older_releases(patch, version):
    """Carry published versions forward even in shallow checkouts."""
    source = PROJECT / "updates" / f"{patch}.json"
    if not source.is_file():
        return []
    releases = release_list(json.loads(source.read_text(encoding="utf-8")),
                            f"github://{REPOSITORY}/main/updates/{patch}.json")
    if releases[0].id != patch or releases[0].paths != RELEASES[patch][2]:
        raise ValueError("Published patch ID or install paths differ.")
    if version_key(version) < version_key(releases[0].version):
        raise ValueError("Cannot build an update older than the published version.")
    return [dict(version=r.version, archive=r.archive, sha256=r.sha256, entry_point=r.entry_point)
            for r in releases if r.version != version]


def build(patch, version, output):
    name, description, paths, entry_point = RELEASES[patch]
    history = older_releases(patch, version)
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
    if history:
        manifest["history"] = history
    save_json(output / f"{patch}.json", manifest)
    print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", action="store_true", help="Rebuild catalog.json from published manifests")
    parser.add_argument("--patch", choices=RELEASES)
    parser.add_argument("--version")
    parser.add_argument("--output", type=Path, default=PROJECT / "Patch-Manager/dist/releases")
    args = parser.parse_args()
    if args.catalog:
        links = [f"updates/{path.name}" for path in sorted((PROJECT / "updates").glob("*.json"))]
        save_json(PROJECT / "catalog.json", {"schema": 1, "patches": links})
        return
    args.output.mkdir(parents=True, exist_ok=True)
    patches = [args.patch] if args.patch else [patch for patch in BUNDLED if patch not in LOCAL_VERSIONS]
    for patch in patches:
        version = args.version or LOCAL_VERSIONS.get(patch, BUNDLED_VERSION)
        version_key(version)
        build(patch, version, args.output)


if __name__ == "__main__":
    main()
