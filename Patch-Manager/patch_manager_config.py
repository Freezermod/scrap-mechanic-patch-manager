"""Store the Patch Manager's local settings."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import tempfile


APP_ID = "scrap-mechanic-patch-manager"


def config_path():
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / APP_ID / "config.json"


@dataclass(frozen=True)
class Settings:
    game: str = ""
    user_data: str = ""

    @classmethod
    def read(cls, path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("Settings must be a JSON object.")
        fields = {name: data.get(name, "") for name in ("game", "user_data")}
        if not all(isinstance(value, str) for value in fields.values()):
            raise ValueError("Game and user-data paths must be text.")
        return cls(**fields)

    def write(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            try:
                json.dump(asdict(self), output, indent=2, ensure_ascii=False)
                output.write("\n")
                output.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
