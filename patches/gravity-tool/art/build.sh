#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
python -B export.py
python -B beam.py
blender -b --factory-startup -P icon.py
magick preview.png -filter Lanczos -resize 96x96 -strip PNG32:../game-mod/Gui/IconMap.png
magick preview.png -background '#1b2a38' -alpha remove -resize 512x512 -quality 92 -strip ../game-mod/preview.jpg
