#!/bin/sh
set -eu
cd "$(dirname "$0")"
includes=$(mktemp -d)
trap 'rm -rf "$includes"' EXIT
ln -s "${JSON_INCLUDE:-/usr/include}/nlohmann" "$includes/nlohmann"
x86_64-w64-mingw32-g++ -std=c++17 -I"$includes" -ffile-prefix-map="$includes"=. -Wall -Wextra -Werror -Os -shared -static -s \
    -Wl,--no-insert-timestamp refresh.cpp -o BlueprintRefresh.dll
