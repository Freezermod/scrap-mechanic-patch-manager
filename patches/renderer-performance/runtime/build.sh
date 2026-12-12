#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
"${CC:-x86_64-w64-mingw32-gcc}" -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
    -Wl,--no-insert-timestamp -o RendererPerformance.dll renderer.c visibility.S
