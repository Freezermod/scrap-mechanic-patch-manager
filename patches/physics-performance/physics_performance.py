"""Install the optional compound collision optimization for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "PhysicsPerformance.dll"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
COLLISION_HASH = "d8ab30fb9fc9a8e0c03398c22d7347553d003ca0f4715a51de01429ad20f6538"


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if command.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before changing Physics Performance.")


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


def configure(game, action):
    release = game / "Release"
    module = release / "DLLModules" / MODULE
    record = game / ".physics-performance.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record)):
        raise ValueError("Physics Performance requires local game files.")
    if module.parent.exists() and any(p.name.lower() == MODULE.lower() and p.name != MODULE
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Physics Performance install record.")
    current = sha256(module.read_bytes()).hexdigest() if module.exists() else None
    if current and current not in known:
        raise ValueError(f"Unrecognized {MODULE}. Move it aside before continuing.")
    if action == "disable":
        module.unlink(missing_ok=True)
        record.unlink(missing_ok=True)
        return {"enabled": False}
    if action == "status" and not current:
        return {"enabled": False}

    with (release / "ScrapMechanic.exe").open("rb") as stream:
        stream.seek(0xcc8f00)
        supported = sha256(stream.read(0x1018)).hexdigest() == COLLISION_HASH
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    if action == "status":
        return {"enabled": supported and loaded, "module_installed": True,
                "supported": supported, "loader_installed": loaded}
    if not supported:
        raise ValueError("Physics Performance requires the original 0.7.3.776 collision routines.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    data = (Path(__file__).resolve().parent / "runtime" / MODULE).read_bytes()
    digest = sha256(data).hexdigest()
    if current != digest:
        module.parent.mkdir(exist_ok=True)
        # Keep both versions recognizable across interrupted upgrades and rollbacks.
        write(record, json.dumps([digest] + ([current] if current else [])).encode())
        write(module, data)
    return {"enabled": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("status", "enable", "disable"))
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if not (game / "Release/ScrapMechanic.exe").is_file():
            raise ValueError("Choose the folder containing Release/ScrapMechanic.exe.")
        if args.action == "status":
            result = configure(game, args.action)
        else:
            with FileLock(game / ".physics-performance.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Physics Performance.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
