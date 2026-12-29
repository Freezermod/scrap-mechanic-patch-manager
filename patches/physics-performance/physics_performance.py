"""Install the optional physics optimizations for Scrap Mechanic 0.7.3.776."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "PhysicsPerformance.dll"
RUNTIME_VERSION = "0.12.0"
PAYLOAD = Path(__file__).resolve().parent / "runtime" / MODULE
# Identify a previous release for status only. The install record is still
# required before replacing or removing any existing DLL.
PREVIOUS_RUNTIMES = {
    "750f56059bf048195fefbaa90faeeb05f1a93e2ad956d73e83b7ce6c3083e2ab": "0.11.0",
    "c90e2bbf3a29d2710949a3686449e2870eea9e16d220c512f5d4274784085148": "0.10.0",
    "c5d825e06ba9e5468a7d239e1a47d0087cc74c7139b4cecd6350afd9d473daea": "0.9.0",
    "0f4cb35593dbd5aa63f72b28a834b4b3d70294d81a83117661ce4ca8c0e7be61": "0.8.0",
    "834ae8c1bd2097443e0e8a9ce87a75a2380aad839f19704ef07ac9ea39a2a12e": "0.7.0",
    "07d00063417e8ec627d9682739b9c2dde8972e3a14019d4934bc427930c410d3": "0.6.0",
    "67e9d61605833e0a1d990665977d709a7b97931ebcfdc0cea6cb1dfbe8113b25": "0.5.0",
    "89757a38ae29894ca98eeabd291f56a2b17b443f00873973316c7099e5e38c26": "0.4.0",
    "f8fd1d82b0f645cfab8d9a9a518009c7b712e871d7008b82d4b8f3eafc7dbb4e": "0.3.0",
    "bafd2342b1d0651e4342dee0798d6160daeb123174f6cb3f1d2b1df58038bc5f": "0.2.0",
    "b60e11b7e57dbccb07fa4909c5feba0b3c739d6a424f40c4688dfe2cc7572a78": "0.1.0",
}
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
REGIONS = (
    (0x89e177, 0x668, "5c1bf6d76b531b17509598e15072100c2d052623bf127fee7132091eeec124f5"),
    (0xcac5b0, 0x435, "f171f49bc06ac973243d984035b8e44700a0b0e4fee2a013d0df42dafd8f58d8"),
    (0xcddab0, 0x19b8, "c713fde8530ab247d79c1c60a22c3938501f74f75ab4787b72bd75ef87188219"),
    (0xca22e0, 0x1eb, "9332fb3c08a586b2a1325dec8aa4229b4cb7cfa53c58a87f5d18b43ce47c0f52"),
    (0xca2620, 0x47f, "752f3f2a5876e452401169d745f185223b0ecab176d4c56654651f6aca882936"),
    (0xcaecb0, 0x163, "cd0a125205a2fad1dc14d0bda8a0f84228251606079797e5c6be5cdf44718e15"),
    (0xcdc480, 0x2f8, "9dc1621c64f1813a769110bc871da681af759894e442a8c79bb7026ef2867257"),
    (0xca4290, 0x5a2, "a9e9bd7db07151bbda2b0bdd1e6f507e35f5169904a8cb95b7f598dc10cd58da"),
    (0x967c80, 0x96, "42d5be93f6176e7b28845f07f59a918eab25e2873e5790b60b833d65bb06f980"),
    (0xca5e60, 0x42, "38094e7c7a099d3924115a85dcdb019c8279d684a31e4b2395a9c74bd7e6dfb0"),
    (0xca4fe0, 0x435, "a93878855a7c98582fa80bfa5816cf6a63717d9bfeddbd0e0df5cef8aa488bd4"),
    (0xca7870, 0x1704, "5ff4f5b45d00380a248f36941cbad9aff8089ec250932ba76c1beb892354527d"),
    (0xca1610, 0x27, "b2bf3cf46a789252b02ae29bc88241f0153e0fbf0b3c019b5c1a4b35fc867bfe"),
    (0xcaad60, 0x7b, "c3d36ed77f982ddc1efb0356c82a2022d00ce9d0c2f6a5267686b5b94e0e1c33"),
    (0x7ab410, 0x3fb, "5590af382cf0810006bf975d5bd73eced3bb417957fde3b5afec76bf25da5414"),
    (0xcc8f00, 0x1fc9, "1294447220ad31cab4e6650bbdb2a2a02ac226ef93c1abd2c3f60b97ad3e0f10"),
    (0xcf1af0, 0x77c, "b5e924af294466df19ff3b7f039195220a75c6a666c5412eebbc022a6f0eacb5"),
    (0xd4adb0, 0x27e, "ecfe496543e3f9445c276f0dbb7f4f2ed22a5ec2f97497a3a47a2d6d5bdae46f"),
    (0xcf7dd0, 0x80, "6f640073b06271d8ee98e9505a08af14443a0778d3dbdfce0b63829e928b7e7f"),
    (0xced6a0, 0x15e, "968eafd20bb9a2f25512ba40817d85262201c96e6c3d89d3dcca4f45344f9f7f"),
    (0xcedc80, 0x104, "c7e0f85ec12aa690c19bc3c725e7058bc3fdbc812603e39e8c77158f8b40b81c"),
    (0xa5abd0, 0x2867, "7e3e82ac34b6dc41abdfc3600fd2de62fa84e85fbc8244f1c36a4d86b23f3bc1"),
    (0xcf14d0, 0x12c, "7ab1cc6ed0d7665973aa096e68171dc6688bab9f2d29f896f27027b790e7483c"),
    (0xcf3910, 0x110, "961dd899694046e5255a01e304fc407f49e40e90d63b6cda9de186e6687e17d0"),
    (0xceb540, 0x28, "7ae9da0e3232824f43df5071c094c73ca8b7ec3a0988eb5acb664123075bcc67"),
    (0xcec580, 0x60, "72e55f231a4a0c27228c3e7c8b5c1ba80fc35966b4bf32e2e5b0742b24c90c7b"),
    (0xcee2c0, 0x91a, "14907a03d67769eeb5eabcbb3495e11d32116f77bb5e6649d8a29bd4d91b4e00"),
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
        supported = supported_build(stream)
    loader = release / "vcruntime140_1.dll"
    loaded = loader.is_file() and sha256(loader.read_bytes()).hexdigest() == LOADER_HASH
    if action == "status":
        version = PREVIOUS_RUNTIMES.get(current)
        if not version and PAYLOAD.is_file() and current == sha256(PAYLOAD.read_bytes()).hexdigest():
            version = RUNTIME_VERSION
        return {"enabled": supported and loaded, "module_installed": True,
                "supported": supported, "loader_installed": loaded, "runtime_version": version}
    if not supported:
        raise ValueError("Physics Performance requires the original 0.7.3.776 physics and task manager routines.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    data = PAYLOAD.read_bytes()
    digest = sha256(data).hexdigest()
    if current != digest:
        module.parent.mkdir(exist_ok=True)
        # Keep both versions recognizable across interrupted upgrades and rollbacks.
        write(record, json.dumps([digest] + ([current] if current else [])).encode())
        write(module, data)
    return {"enabled": True, "runtime_version": PREVIOUS_RUNTIMES.get(digest, RUNTIME_VERSION)}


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
