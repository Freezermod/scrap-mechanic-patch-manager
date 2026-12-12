"""Install the standalone Gravity Tool mod for one Scrap Mechanic profile."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
import shutil
import tempfile

from filelock import FileLock, Timeout

SOURCE = Path(__file__).resolve().parent / "game-mod"
MOD_ID = "1730bd20-f186-4101-a9d8-829f8526a5da"


# Published ZIPs include the same shared runtime as Noclip. In the source
# tree use its canonical directory. Enabling the tool never enables flight.
shared = SOURCE.parent / "shared"
sys.path.insert(0, str(shared if shared.is_dir() else SOURCE.parent.parent / "noclip"))
from noclip_patch import configure_noclip


def configure(game, user, action):
    profile = hashlib.sha256(str(user).encode()).hexdigest()
    mods = user / "Mods"
    target = mods / MOD_ID
    if not user.is_dir() or mods.is_symlink() or target.is_symlink():
        raise ValueError("Select a local Scrap Mechanic User_<Steam ID> folder.")
    installed = target.exists()
    if installed:
        description = target / "description.json"
        if not description.is_file() or json.loads(description.read_text()).get("localId") != MOD_ID:
            raise ValueError("Another folder occupies the Gravity Tool mod path.")
    if action == "status":
        helper = configure_noclip(game, "status", profile=profile)
        return {"enabled": installed, "gravity_input": helper.get("gravity_input", False)}
    with tempfile.TemporaryDirectory(dir=user, prefix=".gravity-tool-") as staging:
        new = Path(staging) / "new"
        old = Path(staging) / "old"
        if action == "enable":
            shutil.copytree(SOURCE, new)
            if json.loads((new / "description.json").read_text())["localId"] != MOD_ID:
                raise ValueError("Invalid Gravity Tool package.")
            mods.mkdir(exist_ok=True)
        if installed:
            target.rename(old)
        try:
            if action == "enable":
                new.rename(target)
            configure_noclip(game, action + "_gravity", profile=profile)
        except Exception:
            if action == "enable" and target.exists() and not new.exists():
                target.rename(new)
            if installed:
                old.rename(target)
            raise
    return {"enabled": action == "enable"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--user-data", type=Path, required=True)
    parser.add_argument("action", choices=["status", "enable", "disable"])
    args = parser.parse_args()
    user = args.user_data.expanduser().resolve()
    try:
        if args.action == "status":
            print(json.dumps(configure(args.game, user, args.action)))
        else:
            if not user.is_dir():
                raise ValueError("Select an existing Scrap Mechanic profile.")
            with FileLock(user / ".gravity-tool.lock", timeout=5):
                print(json.dumps(configure(args.game, user, args.action)))
    except (OSError, ValueError, Timeout) as exc:
        parser.exit(1, f"{exc}\n")
