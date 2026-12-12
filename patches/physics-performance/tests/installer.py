"""Check installer behavior against a disposable game directory."""

from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from physics_performance import MODULE, configure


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
    assert configure(game, "enable")["enabled"]
    assert configure(game, "enable")["enabled"]
    assert configure(game, "status")["enabled"]
    with exe.open("r+b") as stream:
        stream.seek(0xcc8f00)
        value = stream.read(1)[0]
        stream.seek(0xcc8f00)
        stream.write(bytes([value ^ 1]))
    reject("enable")
    assert not configure(game, "status")["enabled"]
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
