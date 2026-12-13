"""Install 5× block selection for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "LargerBlockSelection.dll"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
REGIONS = (
    (0x2c5187, 0x7c, "cfa2176dbcb2ac6788d11b523f15896f97ba3294f2675ba40662b48478ee7bad"),
    (0x2ac510, 0x496, "f1dde609f8837113c745a3dc175d0e0c53205a6af18eee156a39856bf8a13fe6"),
    (0x33070a, 0x13, "9b1af164662ce536761560505f4b2a07fca94752284c39faaecd845faeac7932"),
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
            raise ValueError("Close Scrap Mechanic before changing Larger Block Selection.")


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
    record = game / ".larger-block-selection.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record)):
        raise ValueError("Larger Block Selection requires local game files.")
    if module.parent.exists() and any(p.name.lower() == MODULE.lower() and p.name != MODULE
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Larger Block Selection install record.")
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
    if action == "status":
        return {"enabled": supported and loaded, "module_installed": True,
                "supported": supported, "loader_installed": loaded}
    if not supported:
        raise ValueError("Larger Block Selection requires the original 0.7.3.776 block selection routine.")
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
            with FileLock(game / ".larger-block-selection.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Larger Block Selection.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
