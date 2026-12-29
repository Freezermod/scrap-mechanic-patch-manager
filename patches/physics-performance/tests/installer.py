"""Check installer behavior against a disposable game directory."""

from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics_performance import MODULE, REGIONS, RUNTIME_VERSION, configure


def reject(action):
    try:
        configure(game, action)
    except ValueError:
        return
    raise AssertionError(f"Unexpected success during {action}")


source = Path(sys.argv[1]) / "Release"
with tempfile.TemporaryDirectory() as root:
    game = Path(root)
    release = game / "Release"
    module = release / "DLLModules" / MODULE
    module.parent.mkdir(parents=True)
    other = module.with_name("Other.dll")
    other.write_bytes(b"untouched")
    loader = release / "vcruntime140_1.dll"
    exe = release / "ScrapMechanic.exe"
    shutil.copyfile(source / exe.name, exe)
    assert not configure(game, "status")["enabled"]
    reject("enable")
    shutil.copyfile(source / loader.name, loader)
    assert configure(game, "enable")["runtime_version"] == RUNTIME_VERSION
    assert configure(game, "enable")["enabled"]
    status = configure(game, "status")
    assert status["enabled"] and status["runtime_version"] == RUNTIME_VERSION
    for offset, size, _ in REGIONS:
        with exe.open("r+b") as stream:
            position = offset + size // 2
            stream.seek(position)
            value = stream.read(1)
            stream.seek(position)
            stream.write(bytes([value[0] ^ 1]))
            stream.flush()
            reject("enable")
            assert not configure(game, "status")["enabled"]
            stream.seek(position)
            stream.write(value)
    assert configure(game, "status")["enabled"]
    assert not configure(game, "disable")["enabled"]
    assert not configure(game, "disable")["enabled"]
    assert not module.exists()
    module.write_bytes(b"unknown")
    reject("disable")
    reject("enable")
    assert module.read_bytes() == b"unknown"
    assert other.read_bytes() == b"untouched"
    assert loader.read_bytes() == (source / loader.name).read_bytes()
    print("Installer checks passed")
