"""Create clickable Linux shortcuts for the Scrap Mechanic Patch Manager."""

import os
from pathlib import Path
import sys

from patch_manager_config import APP_ID


TITLE = "Scrap Mechanic Patch Manager"
PROJECT = Path(__file__).resolve().parent


def exec_argument(value):
    value = str(value).replace("%", "%%")
    quoted = "".join("\\" + char if char in '\\"$`' else char for char in value)
    return '"' + quoted.replace("\\", "\\\\") + '"'


def main():
    if not sys.platform.startswith("linux"):
        sys.exit("This installer creates Linux desktop shortcuts.")
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    command = " ".join(map(exec_argument, (Path(sys.executable).absolute(), PROJECT / "patch_manager_gui.py")))
    entry = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={TITLE}\n"
        "Comment=Enable, disable, and check Scrap Mechanic patches\n"
        f"Exec={command}\n"
        "Icon=applications-games\n"
        "Terminal=false\n"
        "Categories=Game;\n"
    )
    shortcuts = (
        data_home / "applications" / f"{APP_ID}.desktop",
        PROJECT / f"{TITLE}.desktop",
    )
    for path in shortcuts:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(entry, encoding="utf-8")
        path.chmod(0o755)
        print(path)


if __name__ == "__main__":
    main()
