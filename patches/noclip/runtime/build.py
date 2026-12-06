"""Build the Noclip proxy with the stock Lua library's export names and ordinals."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent
FORWARD_TO = "ScrapNoclipLuaOriginal"
EXPORTS = re.compile(r"^\s*\[\s*\d+\]\s+\+base\[\s*(\d+)\]\s+[\da-f]+\s+(\w+)\s*$", re.MULTILINE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_library", type=Path)
    args = parser.parse_args()
    objdump = os.environ.get("NOCLIP_OBJDUMP", "x86_64-w64-mingw32-objdump")
    compiler = os.environ.get("NOCLIP_CC", "x86_64-w64-mingw32-gcc")
    listing = subprocess.check_output([objdump, "-p", str(args.stock_library)], text=True)
    marker = "[Ordinal/Name Pointer] Table"
    if marker not in listing:
        parser.error("The selected DLL has no named exports.")
    exports = EXPORTS.findall(listing.split(marker, 1)[1])
    if len(exports) != 324 or not any(name == "lua_newstate" for _, name in exports):
        parser.error("Choose the original lua51.dll from Scrap Mechanic 0.7.3.776.")
    with tempfile.TemporaryDirectory() as scratch:
        definition = Path(scratch) / "proxy.def"
        lines = ["LIBRARY lua51", "EXPORTS"]
        for ordinal, name in exports:
            target = name if name == "luaL_register" else f"{name}={FORWARD_TO}.{name}"
            lines.append(f"    {target} @{ordinal}")
        definition.write_text("\n".join(lines) + "\n", encoding="ascii")
        subprocess.run([compiler, "-std=c11", "-O2", "-shared", "-static", "-s",
                        "-Wall", "-Wextra", "-Werror", "-o", str(ROOT / "NoclipLuaProxy.dll"),
                        str(ROOT / "input_proxy.c"), str(ROOT / "character_motion.c"),
                        str(definition), "-luser32"], check=True)


if __name__ == "__main__":
    main()
