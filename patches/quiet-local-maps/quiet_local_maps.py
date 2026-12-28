"""Install Quiet Error Popups for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "QuietLocalMaps.dll"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
VERSION = "0.2.0"
LEGACY = "d728984950f1615f68ddd340144977a763eba01dd979277e8eed6b0007269b2f"
MODES = ("tiles", "all")
REGIONS = (
    (0x51a6a0, 0x1660, "625a4e19e6892b1116c74f8fbfb1e2827debaf811df6461bdd636668781cb9b0"),
    (0x2768e0, 0x652, "124be3037471a076056e7467d7bf8a1c0cbb406f763e7028b451b61f73000486"),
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
            raise ValueError("Close Scrap Mechanic before changing Quiet Error Popups.")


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


def configure(game, action, mode=None):
    release = game / "Release"
    module = release / "DLLModules" / MODULE
    setting = release / "QuietLocalMaps.mode"
    record = game / ".quiet-local-maps.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record, setting)):
        raise ValueError("Quiet Error Popups requires local game files.")
    if module.parent.exists() and any(p.name.lower() == MODULE.lower() and p.name != MODULE
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Quiet Error Popups install record.")
    current = sha256(module.read_bytes()).hexdigest() if module.exists() else None
    if current and current not in known:
        raise ValueError(f"Unrecognized {MODULE}. Move it aside before continuing.")
    if action == "disable":
        setting.unlink(missing_ok=True)
        module.unlink(missing_ok=True)
        record.unlink(missing_ok=True)
        return {"enabled": False}
    if action == "mode" and (not current or mode not in MODES):
        raise ValueError("Enable Quiet Error Popups and choose tiles or all.")
    if action == "status" and not current:
        return {"enabled": False}

    with (release / "ScrapMechanic.exe").open("rb") as stream:
        supported = supported_build(stream)
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    data = (Path(__file__).resolve().parent / "runtime" / MODULE).read_bytes()
    digest = sha256(data).hexdigest()
    selected = "all" if setting.is_file() and setting.read_bytes() == b"all" else "tiles"
    if action == "status":
        version = VERSION if current == digest else "0.1.0" if current == LEGACY else None
        return {"enabled": supported and loaded, "module_installed": True,
                "mode": selected if current == digest else "tiles", "runtime_version": version,
                "supported": supported, "loader_installed": loaded}
    if not supported:
        raise ValueError("Quiet Error Popups requires the original 0.7.3.776 popup routines.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    if current != digest:
        module.parent.mkdir(exist_ok=True)
        # Keep both versions recognizable across interrupted upgrades and rollbacks.
        write(record, json.dumps([digest] + ([current] if current else [])).encode())
        write(module, data)
    if action == "mode":
        selected = mode
        write(setting, selected.encode("ascii"))
    return {"enabled": True, "mode": selected, "runtime_version": VERSION}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("status", "enable", "disable", "mode"))
    parser.add_argument("mode", nargs="?", choices=MODES)
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if not (game / "Release/ScrapMechanic.exe").is_file():
            raise ValueError("Choose the folder containing Release/ScrapMechanic.exe.")
        if args.action == "status":
            result = configure(game, args.action, args.mode)
        else:
            with FileLock(game / ".quiet-local-maps.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action, args.mode)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Quiet Error Popups.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
