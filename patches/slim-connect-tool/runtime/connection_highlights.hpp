#pragma once

#include <algorithm>
#include <cstdint>
#include <vector>

namespace slimct {
constexpr std::uint32_t input_orange = 0xFF6600;
constexpr std::uint32_t output_green = 0x39FF14;
constexpr std::uint32_t no_tint = 0x1000000;
constexpr int default_background_opacity = 35;

constexpr int connection_focus(int hovered, int drag_source) noexcept {
    return drag_source > 0 ? drag_source : hovered;
}

constexpr unsigned color_channel(std::uint32_t rgb, int shift) noexcept {
    return (rgb >> shift) & 0xFF;
}

constexpr std::uint32_t blend_colors(std::uint32_t input, std::uint32_t output) noexcept {
    std::uint32_t result = 0;
    for (int shift : {16, 8, 0}) {
        const unsigned channel = (color_channel(input, shift) + color_channel(output, shift)) / 2;
        result |= channel << shift;
    }
    return result;
}

struct ConnectionHighlights {
    int focused = 0;
    std::uint32_t input_color = no_tint;
    std::uint32_t output_color = no_tint;
    std::vector<int> sources;
    std::vector<int> destinations;
    int drag_target = 0;
    int background_opacity = 100;

    std::uint32_t wire_color(int source, int destination, std::uint32_t stock) const noexcept {
        if (destination <= 0)
            return stock; // Joint wires keep their native direction color.
        const auto color = source == focused ? output_color
            : destination == focused ? input_color : no_tint;
        return color == no_tint ? stock : (color << 8) | (stock & 0xFF);
    }

    std::uint32_t marker_color(int id) const noexcept {
        if (id == focused)
            return no_tint;
        const bool incoming = std::binary_search(sources.begin(), sources.end(), id);
        const bool outgoing = std::binary_search(destinations.begin(), destinations.end(), id);
        if (incoming && outgoing)
            return blend_colors(input_color, output_color);
        if (incoming)
            return input_color;
        return outgoing ? output_color : no_tint;
    }

    unsigned wire_alpha(int source, int destination) const noexcept {
        // Controller and joint wires share the same packed line alpha byte.
        if (focused <= 0 || (source == focused && output_color != no_tint) ||
            (destination == focused && input_color != no_tint)) {
            return 255;
        }
        return (background_opacity * 255 + 50) / 100;
    }

    int marker_opacity(int id, std::uint32_t tint) const noexcept {
        // Keep a prospective destination clear during a drag, even when the
        // starting node and destination are not connected yet.
        return (focused <= 0 || id == focused || id == drag_target || tint != no_tint)
            ? 100 : background_opacity;
    }
};
} // namespace slimct
