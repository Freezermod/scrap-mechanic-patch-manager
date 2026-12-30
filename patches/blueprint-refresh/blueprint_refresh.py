"""Install the Blueprint Refresh preview for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "BlueprintRefresh.dll"
RUNTIME_VERSION = "0.1.0"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
REGIONS = (
    (0x394410, 0x15e, "f2b9ed4082b512c79e3433fe54b96fa39339749a313a55264dcda6f4b81c1da4"),
    (0x31d960, 0x74, "2d71643507f3af360f04bde6a639b36109b36b5e6ba360dd640e30bf0d842663"),
    (0x6141d0, 0xb30, "1af5a5c610a339018fabbfa646b94a0f31d5d468f5e2a1c4c64198a05532e518"),
    (0x53fbd0, 0x50, "24d760ba509dbab4d894a73b21c4221791ce4b3046d9af766febe90709a309cd"),
    (0x26bf70, 0x40, "8c031324d174142d30b737175df8b0fcfc079a38dceb00f2debd267da8194793"),
    (0x61e390, 0x70, "f66c9b77092dec8caaf8720b1c71cd58f97b4879a74cc11ac00cce7be5a7150e"),
    (0x28b380, 0x50, "5ec9b2bd0fc0462ba62268105ffe183f69ffb3d7336865a2953fe3cc0cc4bfa5"),
)


def supported_build(stream):
    for offset, size, expected in REGIONS:
        stream.seek(offset)
        if sha256(stream.read(size)).hexdigest() != expected:
            return False
    return True


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if command.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before changing Blueprint Refresh.")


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
    record = game / ".blueprint-refresh.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record)):
        raise ValueError("Blueprint Refresh requires local game files.")
    if module.parent.exists() and any(p.name.lower() == MODULE.lower() and p.name != MODULE
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Blueprint Refresh install record.")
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
        supported = supported_build(stream)
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    payload = Path(__file__).resolve().parent / "runtime" / MODULE
    if action == "status":
        version = None
        if payload.is_file() and current == sha256(payload.read_bytes()).hexdigest():
            version = RUNTIME_VERSION
        return {"runtime_version": version, "enabled": supported and loaded, "module_installed": True,
                "supported": supported, "loader_installed": loaded}
    if not supported:
        raise ValueError("Blueprint Refresh requires the original 0.7.3.776 lift and UGC routines.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    data = payload.read_bytes()
    digest = sha256(data).hexdigest()
    if current != digest:
        module.parent.mkdir(exist_ok=True)
        # Keep both versions recognizable across interrupted upgrades and rollbacks.
        write(record, json.dumps([digest] + ([current] if current else [])).encode())
        write(module, data)
    return {"enabled": True, "runtime_version": RUNTIME_VERSION}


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
            with FileLock(game / ".blueprint-refresh.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Blueprint Refresh.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
