"""Shared installer for standalone DLL patches."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"


@dataclass(frozen=True)
class Patch:
    root: Path
    id: str
    name: str
    module: str
    version: str
    regions: tuple


def supported_build(stream, regions):
    for offset, size, expected in regions:
        stream.seek(offset)
        if sha256(stream.read(size)).hexdigest() != expected:
            return False
    return True


def ensure_closed(name):
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if command.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError(f"Close Scrap Mechanic before changing {name}.")


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def configure(game, action, patch):
    name = patch.name
    release = game / "Release"
    module = release / "DLLModules" / patch.module
    record = game / f".{patch.id}.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record)):
        raise ValueError(f"{name} requires local game files.")
    if module.parent.exists() and any(p.name.lower() == patch.module.lower() and p.name != patch.module
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {patch.module} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError(f"Invalid {name} install record.")
    current = sha256(module.read_bytes()).hexdigest() if module.exists() else None
    if current and current not in known:
        raise ValueError(f"Unrecognized {patch.module}. Move it aside before continuing.")
    if action == "disable":
        module.unlink(missing_ok=True)
        record.unlink(missing_ok=True)
        return {"enabled": False}
    if action == "status" and not current:
        return {"enabled": False}

    with (release / "ScrapMechanic.exe").open("rb") as stream:
        supported = supported_build(stream, patch.regions)
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    payload = patch.root / "runtime" / patch.module
    if action == "status":
        version = None
        if payload.is_file() and current == sha256(payload.read_bytes()).hexdigest():
            version = patch.version
        return {"runtime_version": version, "enabled": supported and loaded, "module_installed": True,
                "supported": supported, "loader_installed": loaded}
    if not supported:
        raise ValueError(f"{name} requires unmodified game routines from 0.7.3.776.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    data = payload.read_bytes()
    digest = sha256(data).hexdigest()
    if current != digest:
        module.parent.mkdir(exist_ok=True)
        # Keep both versions recognizable across interrupted upgrades and rollbacks.
        write(record, json.dumps([digest] + ([current] if current else [])).encode())
        write(module, data)
    return {"enabled": True, "runtime_version": patch.version}


def main(patch):
    parser = argparse.ArgumentParser(description=patch.name)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("status", "enable", "disable"))
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if not (game / "Release/ScrapMechanic.exe").is_file():
            raise ValueError("Choose the folder containing Release/ScrapMechanic.exe.")
        if args.action == "status":
            result = configure(game, args.action, patch)
        else:
            with FileLock(game / f".{patch.id}.lock", timeout=5):
                ensure_closed(patch.name)
                result = configure(game, args.action, patch)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, f"Another installer is changing {patch.name}.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
