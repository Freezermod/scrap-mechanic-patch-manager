#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
imgui_version=1.92.5
imgui_sha256=0eb50fe9aeba1a51f96b5843c7f630a32ed2e9362d693c61b87e4fa870cf826d

if [[ -n "${IMGUI_SOURCE:-}" ]]; then
    imgui_dir="$(realpath -- "$IMGUI_SOURCE")"
else
    build_dir="$(mktemp -d)"
    trap 'rm -rf -- "$build_dir"' EXIT
    curl -fsSL "https://codeload.github.com/ocornut/imgui/tar.gz/refs/tags/v$imgui_version" -o "$build_dir/imgui.tar.gz"
    printf '%s  %s\n' "$imgui_sha256" "$build_dir/imgui.tar.gz" | sha256sum --check --status
    tar -xzf "$build_dir/imgui.tar.gz" -C "$build_dir"
    imgui_dir="$build_dir/imgui-$imgui_version"
fi

"${CXX:-x86_64-w64-mingw32-g++}" -std=c++20 -O2 -s -shared -static -Wall -Wextra \
    -ffile-prefix-map="$imgui_dir"=imgui \
    -I"$imgui_dir" -I"$imgui_dir/backends" \
    slimct_runtime.cpp "$imgui_dir/imgui.cpp" "$imgui_dir/imgui_draw.cpp" \
    "$imgui_dir/imgui_tables.cpp" "$imgui_dir/imgui_widgets.cpp" "$imgui_dir/backends/imgui_impl_dx11.cpp" \
    -ld3dcompiler -luser32 -o SlimConnectToolRuntime.dll
