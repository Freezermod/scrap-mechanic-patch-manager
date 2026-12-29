"""Install the optional AVX2 renderer optimizations for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "RendererPerformance.dll"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
REGIONS = (
    (0x7218c0, 0x166, "f6210fbf9349252a3b23209c524192c60527da87c371571e81d59c072ea1c33e"),
    (0x6db5b0, 0x6b, "7b0440edfa412418a8d2e5ad9ade81f8efb3f4d2c0962d33c3922e443243dcae"),
    (0x6ddb80, 0x1b6, "b76f86ea3e0910e07d17a9013974a63b167d90c342bdcd08fcd68a11794e5409"),
    (0x8b7ba0, 0x29e, "9e0ebc0197241ac422d140345cad698142762acea8160bf0954fc68ddb308a2a"),
    (0x8b7e3e, 0x78, "2bdcb47e8a3ed270ecccfae3834d25636f141ae426a1227ba3f98937efb53471"),
)


def supports_avx2():
    if sys.platform != "linux":
        return True  # The DLL also checks CPUID and OS support at launch.
    flags = [line.split() for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.startswith("flags")]
    return bool(flags) and all("avx2" in core for core in flags)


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
            raise ValueError("Close Scrap Mechanic before changing Renderer Performance.")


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
    record = game / ".renderer-performance.json"
    if any(path.is_symlink() for path in (release, module.parent, module, record)):
        raise ValueError("Renderer Performance requires local game files.")
    if module.parent.exists() and any(p.name.lower() == MODULE.lower() and p.name != MODULE
                                      for p in module.parent.iterdir()):
        raise ValueError(f"Use the exact filename {MODULE} in DLLModules.")
    known = json.loads(record.read_bytes()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Renderer Performance install record.")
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
    cpu = supports_avx2()
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    if action == "status":
        return {"enabled": supported and loaded and cpu, "module_installed": True,
                "avx2": cpu, "supported": supported, "loader_installed": loaded}
    if not cpu:
        raise ValueError("Renderer Performance requires an AVX2-capable system.")
    if not supported:
        raise ValueError("Renderer Performance requires the original 0.7.3.776 visibility routines.")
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
            with FileLock(game / ".renderer-performance.lock", timeout=5):
                ensure_closed()
                result = configure(game, args.action)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Renderer Performance.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
