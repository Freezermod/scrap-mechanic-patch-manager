"""Manage Scrap-Mods Networking Fix and preserve any existing SM-DLL-Injector."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
from urllib.request import urlopen

from filelock import FileLock, Timeout


MODULE = "NetworkingFix.dll"
LOADER = "vcruntime140_1.dll"
ORIGINAL = "vcruntime140_1_.dll"
STOCK_HASH = "26e470b29bed3d873e0c328186e53f95e9edbfe0b0fd0cda44743a0b1a04a828"
ASSETS = {
    MODULE: (
        "https://github.com/Scrap-Mods/networking-fix/releases/download/v1.0.3/NetworkingFix.dll",
        "4411a7859515b0def05dc07d2d9813230186d4e0712fb1e5e45ba8f7444d6544",
    ),
    LOADER: (
        "https://github.com/QuestionableM/SM-DLL-Injector/releases/download/v1.8/vcruntime140_1.dll",
        "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64",
    ),
}


def digest(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to manage a symbolic link at {path.name}.")
    return sha256(path.read_bytes()).hexdigest() if path.exists() else None


def write_file(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staged.chmod(mode)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def asset(cache, name):
    url, expected = ASSETS[name]
    saved = cache / expected / name
    if digest(saved) == expected:
        return saved.read_bytes()
    with urlopen(url, timeout=25) as response:
        data = response.read(1024 * 1024)
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"The upstream download for {name} failed SHA-256 verification.")
    write_file(saved, data)
    return data


def check_build(executable):
    # VS_FIXEDFILEINFO encodes each version pair as the high and low words of a DWORD.
    data = executable.read_bytes()
    offset = data.find(struct.pack("<II", 0xFEEF04BD, 0x10000))
    if offset >= 0 and offset + 16 <= len(data):
        minor, major, build, patch = struct.unpack_from("<4H", data, offset + 8)
        if (major, minor, patch, build) in ((0, 7, 3, 776), (0, 7, 4, 778)):
            return
    raise ValueError("Networking Fix 1.0.3 supports Scrap Mechanic 0.7.3.776 and 0.7.4.778.")


def other_modules(directory):
    return directory.exists() and any(
        path.suffix.lower() == ".dll" and path.name != MODULE for path in directory.iterdir()
    )


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            executable = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if executable.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before changing Networking Fix.")


def configure(game, action):
    release = game / "Release"
    executable = release / "ScrapMechanic.exe"
    if not executable.is_file():
        raise ValueError("Choose the game folder containing Release/ScrapMechanic.exe.")
    cache = game / ".networking-fix"
    modules = release / "DLLModules"
    if modules.is_symlink() or cache.is_symlink():
        raise ValueError("Networking Fix requires local DLLModules and cache directories.")
    module = modules / MODULE
    if modules.exists() and any(
        path.name.casefold() == MODULE.casefold() and path.name != MODULE for path in modules.iterdir()
    ):
        raise ValueError("Use the exact filename NetworkingFix.dll in DLLModules.")
    loader = release / LOADER
    original = release / ORIGINAL
    owned = cache / "loader-installed"
    module_hash = digest(module)
    if module_hash and module_hash != ASSETS[MODULE][1]:
        raise ValueError("Unrecognized NetworkingFix.dll. Move it out of DLLModules before continuing.")
    loader_hash = digest(loader)
    if loader_hash not in (ASSETS[LOADER][1], STOCK_HASH):
        raise ValueError("Expected the original vcruntime140_1.dll or SM-DLL-Injector 1.8.")
    loaded = loader_hash == ASSETS[LOADER][1]
    backup_hash = digest(original)
    if backup_hash != STOCK_HASH and (loaded or backup_hash):
        raise ValueError("The original vcruntime140_1_.dll backup is missing or unrecognized.")

    if action == "status":
        return {"enabled": bool(module_hash and loaded), "loader_installed": loaded,
                "loader_managed": loaded and owned.is_file(), "module_installed": bool(module_hash)}

    if action == "disable":
        restore_loader = owned.is_file() and not other_modules(modules)
        if module_hash:
            # Keep an adopted manual module outside the scanned directory for offline re-enabling.
            saved = cache / module_hash / MODULE
            saved.parent.mkdir(parents=True, exist_ok=True)
            module.replace(saved)
        if restore_loader:
            if loaded:
                try:
                    write_file(loader, original.read_bytes(), stat.S_IMODE(original.stat().st_mode))
                except OSError:
                    if module_hash:
                        saved.replace(module)
                    raise
            owned.unlink()
        return configure(game, "status")

    check_build(executable)
    if not loaded and other_modules(modules):
        raise ValueError("Other DLL modules are present. Set up the shared loader separately before enabling.")
    module_data = None if module_hash else asset(cache, MODULE)
    if not loaded:
        loader_data = asset(cache, LOADER)
        mode = stat.S_IMODE(loader.stat().st_mode)
        if not backup_hash:
            write_file(original, loader.read_bytes(), mode)
        write_file(owned, b"SM-DLL-Injector 1.8\n")
        write_file(loader, loader_data, mode)
    if module_data:
        try:
            write_file(module, module_data)
        except OSError:
            if not loaded:
                write_file(loader, original.read_bytes(), mode)
                owned.unlink(missing_ok=True)
            raise
    return configure(game, "status")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("status", "enable", "disable"))
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if args.action == "status":
            result = configure(game, args.action)
        else:
            if not (game / "Release/ScrapMechanic.exe").is_file():
                raise ValueError("Choose the game folder containing Release/ScrapMechanic.exe.")
            with FileLock(game / ".networking-fix.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Networking Fix.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
