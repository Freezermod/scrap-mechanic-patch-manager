"""Install Unlimited Zoom for Scrap Mechanic 0.7.3.776."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
# Release archives bundle the installer next to the entry point.
sys.path.insert(0, str(ROOT if (ROOT / "native_installer.py").is_file() else ROOT.parent))
from native_installer import Patch, main

REGIONS = (
    (0x3c1b7c, 0x1e, "983aa674a6e2e8622d406000a7be2969868aa087048645e3b7d0f71e87756a61"),
    (0x410594, 0x42, "4f5c47b85593cfddabab7fe21c036dd4a3b3260b8ac1e185e7c7c7eae234d82b"),
)

if __name__ == "__main__":
    main(Patch(ROOT, "unlimited-zoom", "Unlimited Zoom", "UnlimitedZoom.dll", "0.1.0", REGIONS))
