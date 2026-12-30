"""Install Lift Retention for Scrap Mechanic 0.7.3.776."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
# Release archives bundle the installer next to the entry point.
sys.path.insert(0, str(ROOT if (ROOT / "native_installer.py").is_file() else ROOT.parent))
from native_installer import Patch, main

REGIONS = (
    (0x46c4f0, 0x450, "e287b692d23f50fbde12afe3e689b9c463ec72a2df514b3fe96a527acf49fd5f"),
    (0x708c30, 0x17b0, "6b3d359db60ed7b2c616ab741d5aea6bf2fbf4fe554de4b1a37ebe51f9dd2322"),
    (0x70c500, 0x1d0, "b1bf4c6b6288b69546b4ebb1c77b0a0e249b231108d2359a2883e290f364099b"),
    (0x70e600, 0x70, "9c70131e9336c7b3868c837b3c63a6b0e29032314e498bb433ef30073ed134e7"),
    (0x667d30, 0x1c0, "cb0d579000ed8a1f76bc2c65fc558c0ae6263a9512794cbff037c73d7036e9bc"),
    (0x5f08d0, 0xe0, "3a403c414ea1b92a93a37b53cd7387b14880f359284a6c6dedfaa658569c5157"),
    (0xd3e768, 0x10, "6aac15fd365a8ccc7a3ad8189819afd69cd2a0f83b1bf1b47b94034e291b1829"),
)

if __name__ == "__main__":
    main(Patch(ROOT, "lift-retention", "Lift Retention", "LiftRetention.dll", "0.1.0", REGIONS))
