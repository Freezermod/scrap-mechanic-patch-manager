"""Optional, reversible lift placement and client preview optimizations for Scrap Mechanic 0.7.3.776."""

import argparse
import hashlib
import json
from pathlib import Path
import stat
import sys
import tempfile

from filelock import FileLock, Timeout

VERSION = "0.1.0"
MODULE = "LiftPerformance.dll"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
REGIONS = (
    (0x66fae0, 0x70a, "7b82b703e1854ccc8181b28b0eca82da0e309bdf4d0cb05c072b735767de0be8"),
    (0x8c9a40, 0x350, "794495eb5ada094ca049f1dec23112794b7004600e622b4e8b86298c83ae6b72"),
    (0x5f08d0, 0xd1, "ba49a4de60a224fe1b0d30a5609257e7e195ff86f0c81506a8418b40e7561ecc"),
    (0x5efcb0, 0x14c, "06ea9e02e48a9b968a2aadc58a99d3a4c88764c6908dd0130cfc245c50c87f4f"),
    (0x5efe00, 0x329, "d26e60ed12d3780b86aa604a7b0761e6ea92257dc9096f47b832cff38119582d"),
)
ORIGINAL = "7f7bf1e0cf006dc9d55036fec9e4685336dcbcf3a78e408e9f39e0a9f280e1f5"
PATCH = Path(__file__).with_name("runtime") / "preview.lua"
START = b"\t-- BEGIN Lift Performance " + VERSION.encode() + b"\n"
END = b"\t-- END Lift Performance\n"
COLLISION = b"\tlocal okPosition, liftLevel = sm.tool.checkLiftCollision( self.selectedBodies, self.liftPos, self.rotationIndex )\n"


def patched(source):
    if hashlib.sha256(source).hexdigest() != ORIGINAL:
        raise ValueError("Lift Performance requires the original Lift.lua from game 0.7.3.776.")
    before, sep, after = source.partition(b"\tlocal isCarryable = false\n")
    index = after.index(b"\t-- Unselect invalid bodies")
    middle, _, tail = after[index:].partition(COLLISION)
    begin, remain = PATCH.read_bytes().split(b"-- STOCK SELECTION\n")
    resume, collision = remain.split(b"-- STOCK UNSELECT\n")
    return (before + sep + START + begin + END + after[:index] + START + resume + END
            + middle + START + collision + END + tail)


def original(data):
    if START not in data:
        return data
    prefix, a, b, c = data.split(START)
    source = (prefix + a.split(END, 1)[1] + b.split(END, 1)[1] + COLLISION + c.split(END, 1)[1])
    if patched(source) != data:
        raise ValueError("Lift.lua changed after installation. Keep the file and check its edits.")
    return source


def write(path, data):
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def supported(executable):
    with executable.open("rb") as stream:
        for offset, size, expected in REGIONS:
            stream.seek(offset)
            if hashlib.sha256(stream.read(size)).hexdigest() != expected:
                return False
    return True


def configure(game, action):
    path = game
    for part in ("Data", "Scripts", "game", "Lift.lua"):
        path = path / part
        if path.is_symlink():
            raise ValueError("Lift Performance requires local game files.")
    release = game / "Release"
    module = release / "DLLModules" / MODULE
    loader = release / "vcruntime140_1.dll"
    executable = release / "ScrapMechanic.exe"
    if any(item.is_symlink() for item in (release, module.parent, module, loader, executable)):
        raise ValueError("Lift Performance requires local game files.")
    if module.parent.exists() and any(other.name.lower() == MODULE.lower() and other != module
                                      for other in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    binary = PATCH.with_name(MODULE).read_bytes()
    installed = module.is_file()
    if installed and module.read_bytes() != binary:
        raise ValueError(f"Unrecognized {MODULE}. Move it aside before changing Lift Performance.")

    data = path.read_bytes() if path.is_file() else b""
    try:
        stock = original(data)
    except (ValueError, IndexError) as error:
        raise ValueError("Modified Lift.lua detected. Check your edits before changing Lift Performance.") from error
    modified = data != stock

    if action == "disable":
        if modified:
            write(path, stock)
        if installed:
            module.unlink()
        return {"enabled": False}

    valid = hashlib.sha256(stock).hexdigest() == ORIGINAL and supported(executable)
    loaded = loader.is_file() and hashlib.sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    if action == "status":
        return {"enabled": installed and modified and valid and loaded,
                "module_installed": installed, "preview_installed": modified,
                "supported": valid, "loader_installed": loaded,
                "runtime_version": VERSION if installed and modified else None}
    if not valid:
        raise ValueError("Lift Performance requires the original Lift.lua and a supported game 0.7.3.776.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    preview = patched(stock)
    if not installed:
        module.parent.mkdir(exist_ok=True)
        write(module, binary)
    if not modified:
        try:
            write(path, preview)
        except OSError:
            if not installed:
                module.unlink(missing_ok=True)
            raise
    return {"enabled": True, "runtime_version": VERSION}


def ensure_closed():
    if sys.platform == "linux":
        for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                process = cmdline.read_bytes().split(b"\0", 1)[0]
            except OSError:
                continue
            if process.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
                raise ValueError("Close Scrap Mechanic before changing Lift Performance.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("enable", "disable", "status"))
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if not (game / "Release/ScrapMechanic.exe").is_file():
            raise ValueError("Choose the folder containing Release/ScrapMechanic.exe.")
        if args.action == "status":
            result = configure(game, args.action)
        else:
            with FileLock(game / ".lift-performance.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Lift Performance.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
