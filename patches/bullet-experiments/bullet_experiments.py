"""Install optional Bullet solver profiles for Scrap Mechanic 0.7.3.776."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from filelock import FileLock, Timeout


MODULE = "BulletExperiments.dll"
RUNTIME_VERSION = "0.13.0"
PAYLOAD = Path(__file__).resolve().parent / "runtime" / MODULE
PREVIOUS_RUNTIMES = {
    "5cd4531e3348c09c7c510457346be328574518c7ec919965a9e8d3417f8c7e76": "0.12.0",
    "e481c40d19a6309a117f8eb33f12634a5a48f041d8a47733b713aeafafbc856f": "0.11.0",
    "354e4c2a0c15c8dff3c2418061eb702362ecc7da89130ce681f41ccc5765f8c6": "0.10.0",
    "cbee14a659ff464c7acec8ea02398cf13d54cd13cb4ecde54c7e483a11470f58": "0.9.0",
    "baeb60d10bc46bd7f43449f7184a7a275f75835bded81b9c64fbae7fd1c2d088": "0.8.0",
    "2bdb04a7bca643699253f9bd9f02a9415b0acf3b335bf2e8eb32abfa8360241c": "0.7.0",
    "976f6dc6324019d194c8cd9560ac8863c01eeaf3699fdbd304c756d16bdaf15b": "0.6.0",
    "46b37171baa23279aedeafa15e608ee82ad7b479cb83b9ba18420f64d2ee2108": "0.5.0",
    "9adeab0caef39a40c46ca3e7a5c2f44ae983e25121a57f23403737da3c2c811b": "0.4.0",
    "ce971c787b31d59894fc819bc659b0682498d24cc07e57d5d4e98a86ea4519aa": "0.3.0",
    "13deeaca8fb39466fb962fb9614596e1da5f56a036f2a6909db0d11a18235af7": "0.3.0",
    "46d4e8c606ef0368635e53397c09710925761072783471b310f0b080e66a8900": "0.2.0",
    "cc99283d74857f4c82b77b5128dc09d46c327533af7b22dbd3f3c160b413e229": "0.1.0",
}
ORIGINAL_PROFILES = ("callbacks", "contact160", "190", "baseline")
V2_PROFILES = ("combined", "all", *ORIGINAL_PROFILES)
V3_PROFILES = ("performance", *V2_PROFILES)
V4_PROFILES = ("continuous", "sprint", "adaptive", "turbo", *V3_PROFILES)
V5_PROFILES = ("traction", *V4_PROFILES)
V6_PROFILES = ("parallel", "express", *V5_PROFILES)
V7_PROFILES = ("momentum", "momentum120", *V6_PROFILES)
V8_PROFILES = ("auto", *V7_PROFILES)
PROFILES = ("native", "dynamic", "parallel4", "parallel6", "parallel8", *V8_PROFILES)
DEFAULT_PROFILE = "parallel"
LOADER_HASH = "ed379e2fe4063a2e183a6240534e684e0fa942cba061783c77be8599f5b03e64"
PROTOTYPE_HASH = "32d27a9e814ffa0f7291b82932e407e6eaef675211ab27ffbe3c11266d36ed4f"
REGIONS = (
    (0xa5abd0, 0x2867, "7e3e82ac34b6dc41abdfc3600fd2de62fa84e85fbc8244f1c36a4d86b23f3bc1"),
    (0xcf0e50, 0x102, "467ad3f88e5663651414482d392775ec4b63ebfb097f7098889b2491df0141c9"),
    (0xcf14d0, 0x12c, "7ab1cc6ed0d7665973aa096e68171dc6688bab9f2d29f896f27027b790e7483c"),
    (0xcf1af0, 0x77c, "b5e924af294466df19ff3b7f039195220a75c6a666c5412eebbc022a6f0eacb5"),
    (0xcee2c0, 0x91a, "14907a03d67769eeb5eabcbb3495e11d32116f77bb5e6649d8a29bd4d91b4e00"),
    (0x2494c0, 0x3, "b6cbececf1b07e74f37d57710c68c31f0b92cb08d51093252b321b07542e177b"),
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def supported(executable):
    with executable.open("rb") as stream:
        for offset, length, expected in REGIONS:
            stream.seek(offset)
            if hashlib.sha256(stream.read(length)).hexdigest() != expected:
                return False
    return True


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


def ensure_closed():
    if sys.platform != "linux":
        return
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = process.read_bytes().split(b"\0", 1)[0]
        except OSError:
            continue
        if command.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"scrapmechanic.exe":
            raise ValueError("Close Scrap Mechanic before installing or removing Bullet Experiments.")


def configure(game, action, profile=None):
    release = game / "Release"
    executable = release / "ScrapMechanic.exe"
    loader = release / "vcruntime140_1.dll"
    module = release / "DLLModules" / MODULE
    mode = release / "BulletExperiments.mode"
    record = game / ".bullet-experiments.json"
    if not executable.is_file():
        raise ValueError("Choose the folder containing Release/ScrapMechanic.exe.")
    if any(path.is_symlink() for path in (release, module.parent, module, mode, record)):
        raise ValueError("Bullet Experiments requires local game files.")
    installed = digest(module) if module.exists() else None
    known = json.loads(record.read_text()) if record.exists() else []
    if not isinstance(known, list) or not all(isinstance(item, str) for item in known):
        raise ValueError("Invalid Bullet Experiments install record.")
    if installed and installed not in known and installed != PROTOTYPE_HASH:
        raise ValueError(f"Unrecognized {MODULE}. Move it aside before continuing.")
    if action == "disable":
        module.unlink(missing_ok=True)
        mode.unlink(missing_ok=True)
        record.unlink(missing_ok=True)
        return {"enabled": False}

    valid = supported(executable)
    loaded = loader.is_file() and digest(loader) == LOADER_HASH
    selected = mode.read_text().strip() if mode.is_file() else None
    current_payload = digest(PAYLOAD) if installed else None
    installed_version = PREVIOUS_RUNTIMES.get(installed)
    if installed and not installed_version and installed == current_payload:
        installed_version = RUNTIME_VERSION
    if action == "status":
        return {"enabled": bool(installed and installed != PROTOTYPE_HASH and valid and loaded),
                "supported": valid, "loader_installed": loaded,
                "profile": selected if selected in PROFILES else "baseline",
                "runtime_version": installed_version}
    if not valid:
        raise ValueError("Bullet Experiments requires the original solver from game build 0.7.3.776.")
    if not loaded:
        raise ValueError("Install SM-DLL-Injector 1.8 first. Networking Fix includes this loader.")
    if action == "profile":
        if not installed or installed == PROTOTYPE_HASH:
            raise ValueError("Enable the current Bullet Experiments build before choosing a profile.")
        if profile not in PROFILES:
            raise ValueError("Choose a supported Bullet Experiments profile.")
        supported_profiles = (PROFILES if installed_version in (RUNTIME_VERSION, "0.12.0", "0.11.0") else
                              V8_PROFILES if installed_version in ("0.8.0", "0.9.0", "0.10.0") else
                              V7_PROFILES if installed_version == "0.7.0" else
                              V6_PROFILES if installed_version == "0.6.0" else
                              V5_PROFILES if installed_version == "0.5.0" else
                              V4_PROFILES if installed_version == "0.4.0" else
                              V3_PROFILES if installed_version == "0.3.0" else
                              V2_PROFILES if installed_version == "0.2.0" else ORIGINAL_PROFILES)
        if profile not in supported_profiles:
            raise ValueError(f"Update Bullet Experiments to {RUNTIME_VERSION} before choosing this profile.")
        selected = profile
    else:
        payload = PAYLOAD.read_bytes()
        fingerprint = hashlib.sha256(payload).hexdigest()
        if fingerprint in PREVIOUS_RUNTIMES:
            raise ValueError(f"Rebuild or reinstall Bullet Experiments {RUNTIME_VERSION}. The bundled DLL is outdated.")
        if installed != fingerprint:
            module.parent.mkdir(exist_ok=True)
            write(record, json.dumps([fingerprint] + ([installed] if installed else [])).encode())
            write(module, payload)
        if selected == "balanced":  # Retired local preview
            selected = "combined"
        if selected not in PROFILES:
            selected = DEFAULT_PROFILE
        installed_version = RUNTIME_VERSION
    write(mode, (selected + "\n").encode("ascii"))
    return {"enabled": True, "profile": selected, "runtime_version": installed_version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("action", choices=("enable", "disable", "status", "profile"))
    parser.add_argument("profile", nargs="?", choices=PROFILES)
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    try:
        if args.action == "status":
            result = configure(game, args.action)
        else:
            with FileLock(game / ".bullet-experiments.lock", timeout=5):
                if args.action in ("enable", "disable"):
                    ensure_closed()
                result = configure(game, args.action, args.profile)
        print(json.dumps(result))
    except Timeout:
        parser.exit(1, "Another installer is changing Bullet Experiments.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
