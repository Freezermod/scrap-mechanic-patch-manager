"""Package the Linux x86-64 patch manager and its patch payloads."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from build_patch_releases import package_files
from patch_sources import BUNDLED, PREVIEW_PATCHES
from manager_update import FILENAME


HERE = Path(__file__).resolve().parent
DESKTOP_ID = "scrap-mechanic-patch-manager"
PACKAGES = ("PySide6-Essentials==6.8.3", "Pillow==12.2.0", "filelock>=3,<4", "mcp==2.3.0", "lz4==4.4.5",
            "numpy==2.5.5", "assimp-py==1.2.0", "moderngl==5.13.0", "python-fcl==0.7.0.11", "pyjson5==2.1.0")
APP_RUN = """#!/bin/sh
set -eu
root=${APPDIR:-$(dirname "$(readlink -f "$0")")}
projects="$root/usr/share/scrap-mechanic"
python="$root/usr/python/bin/python3"
export PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH
case "${1:-}" in
    --cli) shift; exec "$python" "$projects/Patch-Manager/patch_manager.py" "$@" ;;
    --world-mcp) shift; exec "$python" "$projects/Patch-Manager/patch_manager.py" world-mcp "$@" ;;
    --mcp) shift; exec "$python" "$projects/Patch-Manager/patch_manager.py" mcp "$@" ;;
esac
export QT_QPA_PLATFORMTHEME="${QT_QPA_PLATFORMTHEME:-xdgdesktopportal}"
exec "$python" "$projects/Patch-Manager/patch_manager_gui.py" "$@"
"""


def managed_python():
    path = subprocess.check_output(["uv", "python", "find", "--managed-python", "3.12"], text=True)
    return Path(path.strip()).parent.parent


def copy_payloads(projects):
    manager = projects / "Patch-Manager"
    manager.mkdir(parents=True)
    for name in ("patch_manager.py", "patch_manager_gui.py", "patch_manager_config.py", "patch_sources.py", "manager_update.py"):
        shutil.copy2(HERE / name, manager / name)
    # Include all published manifests for discovery on the first offline launch.
    for manifest in (HERE.parent / "updates").glob("*.json"):
        (projects / "updates").mkdir(exist_ok=True)
        shutil.copy2(manifest, projects / "updates" / manifest.name)
        (projects / "updates" / manifest.name).chmod(0o644)
    for patch in BUNDLED:
        for source, relative in package_files(patch):
            destination = projects / "patches" / patch / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def relocate_python_config(python_dir, source):
    # uv's sysconfig metadata records the absolute path of the installed interpreter.
    for config in (python_dir / "lib/python3.12").glob("_sysconfigdata_*.py"):
        contents = config.read_text(encoding="utf-8")
        for prefix in {source, source.resolve()}:
            contents = contents.replace(str(prefix), "{appimage_python_prefix}")
        if "{appimage_python_prefix}" in contents:
            contents += """
import sys
build_time_vars = {
    name: value.replace("{appimage_python_prefix}", sys.base_prefix) if isinstance(value, str) else value
    for name, value in build_time_vars.items()
}
"""
            config.write_text(contents, encoding="utf-8")


def build(appimagetool, output, previews=None):
    with tempfile.TemporaryDirectory(prefix="scrap-appimage-") as temporary:
        appdir = Path(temporary) / "ScrapMechanic.AppDir"
        projects = appdir / "usr/share/scrap-mechanic"
        copy_payloads(projects)
        if previews:
            target = projects / "previews"
            target.mkdir()
            for patch in PREVIEW_PATCHES:
                manifest = previews / f"{patch}.json"
                if manifest.is_file():
                    shutil.copy2(manifest, target)
                    (target / manifest.name).chmod(0o644)
            for archive in previews.glob("*.zip"):
                shutil.copy2(archive, target)
                (target / archive.name).chmod(0o644)
        python_dir = appdir / "usr/python"
        python_source = managed_python()
        shutil.copytree(python_source, python_dir, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        relocate_python_config(python_dir, python_source)
        runtime = python_dir / "bin/python3"
        packages = python_dir / "lib/python3.12/site-packages"
        subprocess.run(["uv", "pip", "install", "--python", str(runtime), "--target", str(packages),
                        *PACKAGES], check=True)

        launcher = appdir / "AppRun"
        launcher.write_text(APP_RUN, encoding="utf-8")
        launcher.chmod(0o755)
        desktop = appdir / f"{DESKTOP_ID}.desktop"
        desktop.write_text(
            "[Desktop Entry]\nType=Application\nName=Scrap Mechanic Patch Manager\n"
            f"Exec=AppRun\nIcon={DESKTOP_ID}\nCategories=Game;Utility;\nTerminal=false\n",
            encoding="utf-8",
        )
        shutil.copy2(projects / "patches/scrap-mechanics-mcp/game-mod/Gui/IconMap.png", appdir / f"{DESKTOP_ID}.png")
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(appimagetool), "--appimage-extract-and-run", "--no-appstream", str(appdir), str(output)],
                       env={**os.environ, "ARCH": "x86_64"}, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--appimagetool", type=Path, required=True, help="Path to the x86-64 appimagetool AppImage")
    parser.add_argument("--output", type=Path, default=HERE / "dist" / FILENAME)
    parser.add_argument("--previews", type=Path, help="Embed private performance patch version lists and SHA-256 named ZIPs")
    args = parser.parse_args()
    build(args.appimagetool.resolve(), args.output.resolve(), args.previews)


if __name__ == "__main__":
    main()
