"""Check and replace the running Linux AppImage using the official stable release."""
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen

from filelock import FileLock, Timeout
from patch_manager_config import config_path
from patch_sources import REPOSITORY, fetch, version_key

VERSION = "1.10.0"
FILENAME = "Scrap-Mechanic-Patch-Manager-x86_64.AppImage"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_SIZE = 512 * 1024 * 1024


def running_image():
    appdir = os.environ.get("APPDIR")
    image = os.environ.get("APPIMAGE")
    if appdir and image and Path(__file__).resolve().is_relative_to(Path(appdir).resolve()):
        return Path(image).resolve()
    return None


def identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Only a regular AppImage owned by your user can be updated.")
    return f"{info.st_dev}-{info.st_ino}-{info.st_size}-{info.st_mtime_ns}"


def latest():
    release = json.loads(fetch(LATEST, 1024 * 1024))
    tag = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not tag.startswith("manager-v"):
        raise ValueError("No stable manager release found.")
    version = tag.removeprefix("manager-v")
    if version_key(version) <= version_key(VERSION):
        return None
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{FILENAME}"
    asset = next((a for a in release["assets"] if a["name"] == FILENAME), None)
    if not asset or asset.get("browser_download_url") != url:
        raise ValueError("The manager release has no matching Linux AppImage.")
    size = asset.get("size")
    digest = asset.get("digest") or ""
    if not isinstance(size, int) or not 0 < size <= MAX_SIZE or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("The manager release lacks a valid download size or SHA-256 digest.")
    return {"version": version, "url": url, "size": size, "sha256": digest[7:]}


def download(release, target):
    checksum = hashlib.sha256()
    with urlopen(release["url"], timeout=30) as response, target.open("xb") as output:
        if urlsplit(response.geturl()).scheme != "https":
            raise ValueError("The manager download redirected outside HTTPS.")
        while chunk := response.read(1024 * 1024):
            if output.tell() + len(chunk) > release["size"]:
                raise ValueError("The manager download exceeded the published size.")
            output.write(chunk)
            checksum.update(chunk)
        if output.tell() != release["size"] or checksum.hexdigest() != release["sha256"]:
            raise ValueError("The manager download failed verification.")
        output.flush()
        os.fsync(output.fileno())


def launch_environment():
    env = os.environ.copy()
    for name in ("APPIMAGE", "APPDIR", "ARGV0", "OWD"):
        env.pop(name, None)
    return env


def report_ready():
    """Called once the replacement window is shown and Qt is processing events."""
    fd = os.environ.pop("SM_MANAGER_READY_FD", None)
    if fd is not None:
        with os.fdopen(int(fd), "wb") as ready:
            ready.write(b"1")


def restart(path):
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb") as ready:
        with os.fdopen(writer, "wb"):
            env = launch_environment()
            env["SM_MANAGER_READY_FD"] = str(writer)
            process = subprocess.Popen(
                [str(path)], env=env, pass_fds=(writer,), start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        if select.select([reader], [], [], 30)[0] and ready.read(1) == b"1":
            return
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        raise ValueError("The new manager did not finish starting. Restored the previous version.")


def backup_image(path):
    # A hard link keeps the original inode available without copying the running image.
    base = f"{path.name}.previous-{VERSION}"
    for index in range(100):
        backup = path.with_name(f"{base}.{index}" if index else base)
        try:
            os.link(path, backup)
        except FileExistsError:
            continue
        return backup
    raise ValueError("Too many previous copies. Move older AppImage backups and retry.")


def install(path, original, version, digest):
    if identity(path) != original:
        raise ValueError("The running AppImage changed. Reopen it before updating.")
    release = latest()
    if not release or release["version"] != version or release["sha256"] != digest:
        raise ValueError("The release changed. Check updates again.")
    with tempfile.TemporaryDirectory(prefix=".manager-update-", dir=path.parent) as folder:
        candidate = Path(folder) / FILENAME
        download(release, candidate)
        candidate.chmod(path.stat().st_mode & 0o777)
        check = subprocess.run([str(candidate), "--cli", "manager-version"], env=launch_environment(),
                               capture_output=True, text=True, timeout=30)
        if check.returncode or check.stdout.strip() != version:
            raise ValueError("The downloaded AppImage failed its version check.")
        if identity(path) != original:
            raise ValueError("The AppImage changed during download. Reopen it before updating.")
        backup = backup_image(path)
        try:
            candidate.replace(path)
        except OSError:
            backup.unlink()
            raise
        try:
            restart(path)
        except (OSError, ValueError):
            backup.replace(path)
            raise
    return {"version": version, "backup": str(backup)}


def main(args):
    try:
        path = running_image()
        if not path:
            raise ValueError("Manager updates require the Linux AppImage.")
        if args == ["check"]:
            result = {"release": latest()}
        elif len(args) == 4 and args[0] == "install":
            lock = config_path().with_name("manager-update.lock")
            lock.parent.mkdir(parents=True, exist_ok=True)
            with FileLock(lock, timeout=0):
                result = install(path, *args[1:])
        else:
            raise ValueError("Unknown manager update action.")
    except Timeout:
        result = {"error": "Another manager update is in progress."}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        result = {"error": str(error)}
    print(json.dumps(result))
    return int("error" in result)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
