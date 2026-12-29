#!/bin/sh
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-gcc -std=c11 -Wall -Wextra -Werror -O3 -shared -s -static \
    -Wl,--no-insert-timestamp lift.c -o LiftPerformance.dll
