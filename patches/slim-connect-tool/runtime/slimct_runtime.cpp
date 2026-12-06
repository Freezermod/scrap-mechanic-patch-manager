#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <wrl/client.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cfloat>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <new>
#include <string>
#include <utility>

#include "connection_highlights.hpp"
#include "imgui.h"
#include "imgui_impl_dx11.h"

namespace {
using Microsoft::WRL::ComPtr;

// RVAs and object fields in the stock 0.7.3.776 Windows executable.
constexpr std::uintptr_t state_rva = 0x13ea000;
constexpr std::uintptr_t dx11_device_rva = 0x12698b8;
constexpr std::uintptr_t bind_constant_buffer_rva = 0x94d880;
constexpr std::uintptr_t process_raw_input_rva = 0x53c730;
constexpr std::uintptr_t process_key_rva = 0x53c230;
constexpr std::uintptr_t release_mouse_button_rva = 0x53c540;
constexpr std::uintptr_t controller_manager_rva = 0x1267740;
constexpr std::uintptr_t lookup_controller_rva = 0x66ce70;
constexpr std::uintptr_t release_controller_rva = 0x24acd0;
constexpr std::uintptr_t draw_connections_rva = 0x2bbf50;
constexpr std::uintptr_t submit_billboard_rva = 0x772030;
constexpr std::uintptr_t logic_controller_vtable_rva = 0xfccbe0;
constexpr std::size_t hovered_controller_offset = 0x63c;
// The primary connect action captures this ID on press and clears it on release.
constexpr std::size_t drag_source_controller_offset = 0x5ac;
constexpr std::size_t controller_id_offset = 0x20;
constexpr std::size_t controller_inputs_offset = 0x90;
constexpr std::size_t controller_outputs_offset = 0xa0;
constexpr std::size_t logic_mode_offset = 0xe3;
constexpr int min_size = 25;
constexpr int max_size = 100;
constexpr float stock_wire_width = 0.0125f;
constexpr float stock_circle_size = 0.25f;
constexpr float previous_opacity_marker = -123.0f;
constexpr float opacity_marker = -124.0f;

struct alignas(16) WireConstants {
    float width;
    float texture_aspect;
    float scroll;
    float padding;
};

struct alignas(16) PatchState {
    WireConstants wires;
    float circle_size;
    std::uint32_t gate_icons;
    std::uint32_t menu_open;
};

static_assert(sizeof(WireConstants) == 16);
static_assert(offsetof(PatchState, circle_size) == 16 && offsetof(PatchState, gate_icons) == 20);
static_assert(offsetof(PatchState, menu_open) == 24);

struct Settings {
    int wires = 45;
    int circles = 60;
    bool icons = true;
    bool highlight_inputs = true;
    bool highlight_outputs = true;
    std::uint32_t input_color = slimct::input_orange;
    std::uint32_t output_color = slimct::output_green;
    int background_opacity = slimct::default_background_opacity;
};

template <typename T>
T game_address(std::uintptr_t rva) {
    static const auto base = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    return reinterpret_cast<T>(base + rva);
}

PatchState& patch_state() {
    return *game_address<PatchState*>(state_rva);
}

bool uses_opacity_shaders() noexcept {
    const float marker = patch_state().wires.padding;
    return marker == opacity_marker || marker == previous_opacity_marker;
}

template <typename T>
const T& game_field(const void* object, std::size_t offset) noexcept {
    return *reinterpret_cast<const T*>(static_cast<const std::byte*>(object) + offset);
}

struct ControllerReference {
    const void* controller = nullptr;
    void* control_block = nullptr;

    ~ControllerReference() {
        if (control_block)
            game_address<void (*)(ControllerReference*)>(release_controller_rva)(this);
    }
};

struct ConnectionNode {
    const ConnectionNode* next;
    const ConnectionNode* previous;
    const void* controller;
};

struct ConnectionList {
    const ConnectionNode* sentinel;
    std::size_t size;
};

struct BillboardMarker {
    std::array<float, 3> position;
    float texture_index;
    std::array<float, 4> color;
    std::array<float, 4> scale_and_transform;
};

static_assert(offsetof(ConnectionNode, controller) == 0x10);
static_assert(offsetof(BillboardMarker, texture_index) == 0xC);
static_assert(offsetof(BillboardMarker, color) == 0x10 && sizeof(BillboardMarker) == 0x30);

bool is_menu_open() {
    return std::atomic_ref(patch_state().menu_open).load() != 0;
}

void set_menu_open(bool open) {
    std::atomic_ref(patch_state().menu_open).store(open ? 1u : 0u);
}

// The raw-input hook runs on the window thread. Dear ImGui and D3D11 calls
// run in Present, so only small input events cross between the two threads.
enum class EventKind { key, button, wheel };

struct Event {
    EventKind kind;
    int code;
    bool down;
    float wheel = 0;
};

std::mutex input_mutex;
std::array<Event, 256> events;
std::size_t event_count = 0;
bool input_overflow = false;
std::atomic<HWND> game_window = nullptr;
std::atomic_bool f4_held = false;

struct HeldKey {
    USHORT virtual_key = 0;
    USHORT scan_code = 0;
    bool extended = false;
};

std::array<HeldKey, 512> gameplay_keys;
std::array<bool, 512> menu_keys;
std::array<bool, 5> gameplay_buttons;
std::array<bool, 5> menu_buttons;
constexpr std::array<USHORT, 5> mouse_down_flags{
    RI_MOUSE_LEFT_BUTTON_DOWN, RI_MOUSE_RIGHT_BUTTON_DOWN, RI_MOUSE_MIDDLE_BUTTON_DOWN,
    RI_MOUSE_BUTTON_4_DOWN, RI_MOUSE_BUTTON_5_DOWN,
};
constexpr std::array<USHORT, 5> mouse_up_flags{
    RI_MOUSE_LEFT_BUTTON_UP, RI_MOUSE_RIGHT_BUTTON_UP, RI_MOUSE_MIDDLE_BUTTON_UP,
    RI_MOUSE_BUTTON_4_UP, RI_MOUSE_BUTTON_5_UP,
};

Settings settings;
std::atomic<std::uint32_t> input_highlight = slimct::input_orange;
std::atomic<std::uint32_t> output_highlight = slimct::output_green;
std::atomic<int> background_opacity = slimct::default_background_opacity;
thread_local const slimct::ConnectionHighlights* active_highlights = nullptr;
std::wstring config_path;
bool dirty = false;
bool save_failed = false;
ULONGLONG last_edit = 0;
bool last_frame_open = false;
bool was_focused = false;
LARGE_INTEGER clock_frequency{};
LARGE_INTEGER last_frame{};
IDXGISwapChain* current_swap_chain = nullptr;
ImGuiContext* imgui = nullptr;
ComPtr<ID3D11Device> device;
ComPtr<ID3D11DeviceContext> immediate_context;

int controller_id(const void* controller) noexcept {
    return controller ? game_field<int>(controller, controller_id_offset) : 0;
}

void collect_neighbors(std::vector<int>& result, const ConnectionList& list) {
    if (!list.sentinel)
        return;
    const auto* node = list.sentinel->next;
    for (std::size_t i = 0; i < list.size && node && node != list.sentinel; ++i, node = node->next) {
        if (const auto id = controller_id(node->controller); id > 0)
            result.push_back(id);
    }
    std::sort(result.begin(), result.end());
}

slimct::ConnectionHighlights collect_highlights(const void* tool) {
    slimct::ConnectionHighlights highlights;
    highlights.input_color = input_highlight.load();
    highlights.output_color = output_highlight.load();
    const int hovered = game_field<int>(tool, hovered_controller_offset);
    const int drag_source = game_field<int>(tool, drag_source_controller_offset);
    const int focused = slimct::connection_focus(hovered, drag_source);
    if (focused <= 0 || (highlights.input_color == slimct::no_tint && highlights.output_color == slimct::no_tint))
        return highlights;
    auto* manager = *game_address<void**>(controller_manager_rva);
    if (!manager)
        return highlights;
    ControllerReference selected;
    using LookupController = void (*)(void*, ControllerReference*, int);
    game_address<LookupController>(lookup_controller_rva)(manager, &selected, focused);
    if (!selected.controller)
        return highlights;

    highlights.focused = focused;
    highlights.drag_target = drag_source > 0 ? hovered : 0;
    highlights.background_opacity = background_opacity.load();
    if (highlights.input_color != slimct::no_tint)
        collect_neighbors(highlights.sources, game_field<ConnectionList>(selected.controller, controller_inputs_offset));
    if (highlights.output_color != slimct::no_tint)
        collect_neighbors(highlights.destinations, game_field<ConnectionList>(selected.controller, controller_outputs_offset));
    return highlights;
}

void apply_settings() {
    auto& state = patch_state();
    std::atomic_ref(state.wires.width).store(stock_wire_width * settings.wires / 100.0f);
    std::atomic_ref(state.circle_size).store(stock_circle_size * settings.circles / 100.0f);
    std::atomic_ref(state.gate_icons).store(settings.icons ? 1u : 0u);
    input_highlight.store(settings.highlight_inputs ? settings.input_color : slimct::no_tint);
    output_highlight.store(settings.highlight_outputs ? settings.output_color : slimct::no_tint);
    background_opacity.store(settings.background_opacity);
}

std::wstring find_config_path() {
    std::array<wchar_t, 32768> path{};
    const DWORD length = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    if (length == 0 || length >= path.size())
        return {};
    std::wstring parent(path.data(), length);
    for (int i = 0; i < 2; ++i) {
        const auto separator = parent.find_last_of(L"\\/");
        if (separator == std::wstring::npos)
            return {};
        parent.resize(separator);
    }
    return parent + L"\\.slim-connect-tool\\settings.txt";
}

void load_settings() {
    config_path = find_config_path();
    if (FILE* file = _wfopen(config_path.c_str(), L"rb")) {
        int wires = 0, circles = 0, icons = 0, inputs = 1, outputs = 1;
        unsigned input_rgb = slimct::input_orange, output_rgb = slimct::output_green;
        int opacity = slimct::default_background_opacity;
        char extra = 0;
        const int parsed = std::fscanf(file, "%d %d %d %d %d %x %x %d %c",
                                      &wires, &circles, &icons, &inputs, &outputs, &input_rgb, &output_rgb,
                                      &opacity, &extra);
        const bool known_format = parsed == 8 || ((parsed == 3 || parsed == 7) && std::feof(file));
        std::fclose(file);
        const auto valid_toggle = [](int value) { return value == 0 || value == 1; };
        if (known_format && wires >= min_size && wires <= max_size && circles >= min_size && circles <= max_size &&
            valid_toggle(icons) && valid_toggle(inputs) && valid_toggle(outputs) &&
            input_rgb < slimct::no_tint && output_rgb < slimct::no_tint && opacity >= 0 && opacity <= 100) {
            settings = {wires, circles, icons != 0, inputs != 0, outputs != 0, input_rgb, output_rgb, opacity};
        }
    }
    apply_settings();
}

bool save_settings() {
    if (config_path.empty())
        return false;
    const auto temporary = config_path + L"." + std::to_wstring(GetCurrentProcessId()) + L".tmp";
    FILE* file = _wfopen(temporary.c_str(), L"wb");
    if (!file)
        return false;
    const bool wrote = std::fprintf(file, "%d %d %d %d %d %06X %06X %d\n",
                                    settings.wires, settings.circles, settings.icons,
                                    settings.highlight_inputs, settings.highlight_outputs,
                                    unsigned(settings.input_color), unsigned(settings.output_color),
                                    settings.background_opacity) > 0;
    const bool closed = std::fclose(file) == 0;
    if (!wrote || !closed || !MoveFileExW(temporary.c_str(), config_path.c_str(), MOVEFILE_REPLACE_EXISTING)) {
        DeleteFileW(temporary.c_str());
        return false;
    }
    return true;
}

void flush_settings() {
    if (dirty) {
        save_failed = !save_settings();
        dirty = save_failed;
    }
}

void add_event(Event event) {
    std::lock_guard lock(input_mutex);
    if (event_count < events.size())
        events[event_count++] = event;
    else
        input_overflow = true;
}

void clear_pending_events() {
    std::lock_guard lock(input_mutex);
    event_count = 0;
    input_overflow = false;
}

void release_game_input(void* input) {
    using ProcessKey = void (*)(void*, unsigned, unsigned, unsigned, bool, wchar_t, unsigned);
    using ReleaseButton = void (*)(void*, unsigned, unsigned);
    const auto key_up = game_address<ProcessKey>(process_key_rva);
    const auto button_up = game_address<ReleaseButton>(release_mouse_button_rva);
    for (auto& key : gameplay_keys) {
        if (key.virtual_key != 0)
            key_up(input, key.virtual_key, key.scan_code, 0, key.extended, 0, 1);
        key = {};
    }
    for (unsigned i = 0; i < gameplay_buttons.size(); ++i) {
        if (gameplay_buttons[i])
            button_up(input, i, 0);
        gameplay_buttons[i] = false;
    }
}

ImGuiKey ui_key(unsigned virtual_key) {
    switch (virtual_key) {
    case VK_TAB: return ImGuiKey_Tab;
    case VK_LEFT: return ImGuiKey_LeftArrow;
    case VK_RIGHT: return ImGuiKey_RightArrow;
    case VK_UP: return ImGuiKey_UpArrow;
    case VK_DOWN: return ImGuiKey_DownArrow;
    case VK_HOME: return ImGuiKey_Home;
    case VK_END: return ImGuiKey_End;
    case VK_RETURN: return ImGuiKey_Enter;
    case VK_SPACE: return ImGuiKey_Space;
    default: return ImGuiKey_None;
    }
}

bool handle_key(void* input, const RAWKEYBOARD& key) {
    const bool down = (key.Flags & RI_KEY_BREAK) == 0;
    if (key.VKey == VK_F4) {
        const bool was_held = f4_held.exchange(down);
        if (!(GetAsyncKeyState(VK_MENU) & 0x8000)) {
            if (down && !was_held) {
                const bool opening = !is_menu_open();
                clear_pending_events();
                if (opening)
                    release_game_input(input);
                set_menu_open(opening);
            }
            return true;
        }
    }

    const bool extended = (key.Flags & RI_KEY_E0) != 0;
    const unsigned index = (key.MakeCode & 0xff) + (extended ? 256u : 0u);
    if (is_menu_open()) {
        menu_keys[index] = down;
        if (key.VKey == VK_ESCAPE && down) {
            clear_pending_events();
            set_menu_open(false);
        } else if (const auto mapped = ui_key(key.VKey); mapped != ImGuiKey_None) {
            add_event({EventKind::key, mapped, down});
        }
        return true;
    }
    if (menu_keys[index]) {
        menu_keys[index] = down;
        return true;
    }
    gameplay_keys[index] = down ? HeldKey{key.VKey, USHORT(key.MakeCode | (extended ? 0x80 : 0)), extended}
                                : HeldKey{};
    return false;
}

bool handle_mouse(const RAWMOUSE& mouse) {
    const bool open = is_menu_open();
    bool released_menu_button = false;
    for (unsigned i = 0; i < mouse_down_flags.size(); ++i) {
        if (open && (mouse.usButtonFlags & mouse_down_flags[i]))
            menu_buttons[i] = true;
        if (mouse.usButtonFlags & mouse_up_flags[i]) {
            released_menu_button |= menu_buttons[i];
            menu_buttons[i] = false;
        }
    }
    if (!open && released_menu_button)
        return true;
    for (unsigned i = 0; i < mouse_down_flags.size(); ++i) {
        if (mouse.usButtonFlags & mouse_down_flags[i]) {
            if (open)
                add_event({EventKind::button, static_cast<int>(i), true});
            else
                gameplay_buttons[i] = true;
        }
        if (mouse.usButtonFlags & mouse_up_flags[i]) {
            if (open)
                add_event({EventKind::button, static_cast<int>(i), false});
            else
                gameplay_buttons[i] = false;
        }
    }
    if (open && (mouse.usButtonFlags & RI_MOUSE_WHEEL))
        add_event({EventKind::wheel, 0, false, static_cast<short>(mouse.usButtonData) / float(WHEEL_DELTA)});
    return open;
}

void process_ui_input(ImGuiIO& io, HWND hwnd, bool focused) {
    if (focused != was_focused) {
        io.AddFocusEvent(focused);
        was_focused = focused;
    }
    POINT cursor{};
    if (focused && GetCursorPos(&cursor) && ScreenToClient(hwnd, &cursor))
        io.AddMousePosEvent(static_cast<float>(cursor.x), static_cast<float>(cursor.y));
    else
        io.AddMousePosEvent(-FLT_MAX, -FLT_MAX);

    std::array<Event, 256> pending;
    std::size_t count;
    bool overflow;
    {
        std::lock_guard lock(input_mutex);
        count = event_count;
        overflow = input_overflow;
        std::copy_n(events.begin(), count, pending.begin());
        event_count = 0;
        input_overflow = false;
    }
    if (overflow || !focused) {
        io.ClearInputKeys();
        io.ClearInputMouse();
        return;
    }
    for (std::size_t i = 0; i < count; ++i) {
        const auto& event = pending[i];
        switch (event.kind) {
        case EventKind::key: io.AddKeyEvent(static_cast<ImGuiKey>(event.code), event.down); break;
        case EventKind::button: io.AddMouseButtonEvent(event.code, event.down); break;
        case EventKind::wheel: io.AddMouseWheelEvent(0, event.wheel); break;
        }
    }
}

bool initialize_menu(IDXGISwapChain* swap_chain) {
    if (current_swap_chain == swap_chain && imgui)
        return true;
    game_window.store(nullptr);
    if (imgui) {
        ImGui::SetCurrentContext(imgui);
        ImGui_ImplDX11_Shutdown();
        ImGui::DestroyContext(imgui);
        imgui = nullptr;
        immediate_context.Reset();
        device.Reset();
    }

    DXGI_SWAP_CHAIN_DESC info{};
    if (FAILED(swap_chain->GetDesc(&info)) || !info.OutputWindow ||
        FAILED(swap_chain->GetDevice(IID_PPV_ARGS(device.ReleaseAndGetAddressOf())))) {
        return false;
    }
    device->GetImmediateContext(immediate_context.ReleaseAndGetAddressOf());
    if (!immediate_context)
        return false;
    IMGUI_CHECKVERSION();
    imgui = ImGui::CreateContext();
    ImGui::SetCurrentContext(imgui);
    auto& io = ImGui::GetIO();
    io.IniFilename = nullptr;
    io.LogFilename = nullptr;
    io.ConfigFlags |= ImGuiConfigFlags_NavEnableKeyboard;
    if (!ImGui_ImplDX11_Init(device.Get(), immediate_context.Get())) {
        ImGui::DestroyContext(imgui);
        imgui = nullptr;
        return false;
    }
    ImGui::StyleColorsDark();
    auto& style = ImGui::GetStyle();
    style.WindowRounding = 9;
    style.FrameRounding = 5;
    style.GrabRounding = 4;
    style.WindowPadding = ImVec2(16, 14);
    style.ItemSpacing = ImVec2(10, 12);
    style.Colors[ImGuiCol_CheckMark] = ImVec4(0.34f, 0.83f, 0.76f, 1.0f);
    style.Colors[ImGuiCol_SliderGrab] = style.Colors[ImGuiCol_CheckMark];
    style.Colors[ImGuiCol_SliderGrabActive] = ImVec4(0.58f, 0.96f, 0.9f, 1.0f);
    current_swap_chain = swap_chain;
    was_focused = false;
    QueryPerformanceFrequency(&clock_frequency);
    QueryPerformanceCounter(&last_frame);
    if (config_path.empty())
        load_settings();
    game_window.store(info.OutputWindow);
    return true;
}

bool edit_highlight_color(const char* id, std::uint32_t& rgb) {
    float color[3]{
        slimct::color_channel(rgb, 16) / 255.0f,
        slimct::color_channel(rgb, 8) / 255.0f,
        slimct::color_channel(rgb, 0) / 255.0f,
    };
    if (!ImGui::ColorEdit3(id, color, ImGuiColorEditFlags_NoInputs | ImGuiColorEditFlags_NoLabel))
        return false;
    const auto channel = [](float value) { return unsigned(std::clamp(value, 0.0f, 1.0f) * 255.0f + 0.5f); };
    const auto next_rgb = (channel(color[0]) << 16) | (channel(color[1]) << 8) | channel(color[2]);
    return std::exchange(rgb, next_rgb) != next_rgb;
}

void draw_settings() {
    bool open = true;
    bool save_now = false;
    bool changed = false;
    ImGui::SetNextWindowPos(ImVec2(24, 34), ImGuiCond_FirstUseEver);
    ImGui::SetNextWindowSize(ImVec2(385, 0), ImGuiCond_Always);
    if (ImGui::Begin("Connect Tool Overlay", &open, ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoResize)) {
        ImGui::SetNextItemWidth(200);
        changed |= ImGui::SliderInt("Wire thickness", &settings.wires, min_size, max_size, "%d%%",
                                    ImGuiSliderFlags_NoInput);
        save_now |= ImGui::IsItemDeactivatedAfterEdit();
        ImGui::SetNextItemWidth(200);
        changed |= ImGui::SliderInt("Circle diameter", &settings.circles, min_size, max_size, "%d%%",
                                    ImGuiSliderFlags_NoInput);
        save_now |= ImGui::IsItemDeactivatedAfterEdit();
        if (ImGui::Checkbox("Show logic gate icons", &settings.icons)) {
            changed = true;
            save_now = true;
        }
        ImGui::SeparatorText("Connection highlights");
        const bool inputs_changed = ImGui::Checkbox("Highlight inputs", &settings.highlight_inputs);
        ImGui::SameLine(210);
        changed |= edit_highlight_color("Input highlight color", settings.input_color);
        const bool outputs_changed = ImGui::Checkbox("Highlight outputs", &settings.highlight_outputs);
        ImGui::SameLine(210);
        changed |= edit_highlight_color("Output highlight color", settings.output_color);
        changed |= inputs_changed || outputs_changed;
        save_now |= inputs_changed || outputs_changed;
        if (uses_opacity_shaders()) {
            ImGui::SetNextItemWidth(176);
            changed |= ImGui::SliderInt("Background opacity", &settings.background_opacity, 0, 100, "%d%%",
                                        ImGuiSliderFlags_NoInput);
            save_now |= ImGui::IsItemDeactivatedAfterEdit();
        }
        if (ImGui::Button("Reset defaults")) {
            settings = {};
            changed = true;
            save_now = true;
        }
        ImGui::SameLine();
        ImGui::TextDisabled("F4 or Esc to close");
        if (save_failed)
            ImGui::TextUnformatted("Could not save settings to the game folder.");
    }
    ImGui::End();
    if (changed) {
        apply_settings();
        dirty = true;
        save_failed = false;
        last_edit = GetTickCount64();
    }
    if (save_now || !open || (dirty && !save_failed && GetTickCount64() - last_edit >= 300))
        flush_settings();
    if (!open)
        set_menu_open(false);
}

void render_menu(IDXGISwapChain* swap_chain) {
    const HWND hwnd = game_window.load();
    const bool focused = GetForegroundWindow() == hwnd;
    if (!focused)
        f4_held.store(false);
    const bool open = is_menu_open();
    ImGui::SetCurrentContext(imgui);
    auto& io = ImGui::GetIO();
    if (!open) {
        if (last_frame_open) {
            flush_settings();
            io.ClearEventsQueue();
            io.ClearInputKeys();
            io.ClearInputMouse();
        }
        last_frame_open = false;
        return;
    }
    last_frame_open = true;

    RECT client{};
    if (!GetClientRect(hwnd, &client) || client.right <= 0 || client.bottom <= 0)
        return;
    ComPtr<ID3D11Texture2D> back_buffer;
    ComPtr<ID3D11RenderTargetView> target;
    if (FAILED(swap_chain->GetBuffer(0, IID_PPV_ARGS(back_buffer.GetAddressOf()))) ||
        FAILED(device->CreateRenderTargetView(back_buffer.Get(), nullptr, target.GetAddressOf()))) {
        return;
    }

    D3D11_TEXTURE2D_DESC surface{};
    back_buffer->GetDesc(&surface);
    io.DisplaySize = ImVec2(float(client.right), float(client.bottom));
    io.DisplayFramebufferScale = ImVec2(surface.Width / io.DisplaySize.x, surface.Height / io.DisplaySize.y);
    LARGE_INTEGER now{};
    QueryPerformanceCounter(&now);
    io.DeltaTime = clock_frequency.QuadPart
        ? std::clamp(float(now.QuadPart - last_frame.QuadPart) / float(clock_frequency.QuadPart), 0.001f, 0.1f)
        : 1.0f / 60.0f;
    last_frame = now;
    io.MouseDrawCursor = focused;
    process_ui_input(io, hwnd, focused);
    ImGui_ImplDX11_NewFrame();
    ImGui::NewFrame();
    draw_settings();
    ImGui::Render();

    auto* context = immediate_context.Get();
    ComPtr<ID3D11HullShader> hull;
    ComPtr<ID3D11DomainShader> domain;
    ComPtr<ID3D11ComputeShader> compute;
    context->HSGetShader(hull.GetAddressOf(), nullptr, nullptr);
    context->DSGetShader(domain.GetAddressOf(), nullptr, nullptr);
    context->CSGetShader(compute.GetAddressOf(), nullptr, nullptr);
    // The stock call site has just unbound the render targets. Return it to
    // that state and release the temporary view before Present or a resize.
    context->OMSetRenderTargets(1, target.GetAddressOf(), nullptr);
    ImGui_ImplDX11_RenderDrawData(ImGui::GetDrawData());
    context->OMSetRenderTargets(0, nullptr, nullptr);
    context->HSSetShader(hull.Get(), nullptr, 0);
    context->DSSetShader(domain.Get(), nullptr, 0);
    context->CSSetShader(compute.Get(), nullptr, 0);
}
} // namespace

extern "C" __declspec(dllexport) HRESULT WINAPI slimct_present(IDXGISwapChain* chain, UINT interval, UINT flags) {
    if (!(flags & DXGI_PRESENT_TEST)) {
        try {
            if (initialize_menu(chain))
                render_menu(chain);
        } catch (...) {
            set_menu_open(false);
            game_window.store(nullptr);
        }
    }
    return chain->Present(interval, flags);
}

extern "C" __declspec(dllexport) void WINAPI slimct_raw_input(void* input, HWND hwnd, const HRAWINPUT* handle) {
    if (game_window.load() == hwnd) {
        RAWINPUT raw{};
        UINT size = sizeof(raw);
        const UINT bytes = GetRawInputData(*handle, RID_INPUT, &raw, &size, sizeof(RAWINPUTHEADER));
        if (bytes != UINT(-1) && bytes >= sizeof(RAWINPUTHEADER)) {
            if (raw.header.dwType == RIM_TYPEKEYBOARD && handle_key(input, raw.data.keyboard))
                return;
            if (raw.header.dwType == RIM_TYPEMOUSE && handle_mouse(raw.data.mouse))
                return;
        }
        if (is_menu_open())
            return;
    }
    using ProcessRawInput = void (*)(void*, HWND, const HRAWINPUT*);
    game_address<ProcessRawInput>(process_raw_input_rva)(input, hwnd, handle);
}

extern "C" __declspec(dllexport) BOOL WINAPI slimct_set_cursor_pos(int x, int y) {
    return is_menu_open() ? TRUE : SetCursorPos(x, y);
}

extern "C" __declspec(dllexport) void WINAPI slimct_draw_connections(void* tool) {
    slimct::ConnectionHighlights highlights;
    try {
        highlights = collect_highlights(tool);
    } catch (const std::bad_alloc&) {
        // Leave this frame in its stock colors if the graph cannot be copied.
    }
    struct RestoreHighlights {
        const slimct::ConnectionHighlights* previous;
        ~RestoreHighlights() { active_highlights = previous; }
    } restore{std::exchange(active_highlights, highlights.focused > 0 ? &highlights : nullptr)};
    game_address<void (*)(void*)>(draw_connections_rva)(tool);
}

extern "C" __declspec(dllexport) void WINAPI slimct_submit_circle(
    void* batch, BillboardMarker* marker, const void* controller
) {
    if (controller) {
        if (std::atomic_ref(patch_state().gate_icons).load() &&
            game_field<const void*>(controller, 0) == game_address<const void*>(logic_controller_vtable_rva)) {
            const auto mode = game_field<std::uint8_t>(controller, logic_mode_offset);
            if (mode < 6)
                marker->texture_index = float(mode + 1);
        }
        if (active_highlights) {
            const int id = controller_id(controller);
            const auto tint = active_highlights->marker_color(id);
            if (tint != slimct::no_tint) {
                marker->color[0] = slimct::color_channel(tint, 16) / 255.0f;
                marker->color[1] = slimct::color_channel(tint, 8) / 255.0f;
                marker->color[2] = slimct::color_channel(tint, 0) / 255.0f;
            }
            if (uses_opacity_shaders()) {
                const int opacity = active_highlights->marker_opacity(id, tint);
                if (opacity == 0)
                    return;
                if (opacity < 100) {
                    // Preserve the game's texture cutoff by keeping the slider
                    // value separate from the marker's native alpha.
                    if (patch_state().wires.padding == opacity_marker) {
                        marker->scale_and_transform[3] = opacity_marker - opacity;
                    } else {
                        marker->color[3] *= opacity / 100.0f;
                        marker->scale_and_transform[3] = previous_opacity_marker;
                    }
                }
            }
        }
    }
    game_address<void (*)(void*, BillboardMarker*)>(submit_billboard_rva)(batch, marker);
}

extern "C" __declspec(dllexport) std::uint32_t WINAPI slimct_wire_color(
    const void* source, const void* destination, std::uint32_t stock
) noexcept {
    const bool use_alpha = uses_opacity_shaders();
    if (!active_highlights)
        return use_alpha ? stock | 0xFFu : stock;
    const int source_id = controller_id(source);
    const int destination_id = controller_id(destination);
    const auto color = active_highlights->wire_color(source_id, destination_id, stock);
    return use_alpha ? (color & 0xFFFFFF00u) | active_highlights->wire_alpha(source_id, destination_id) : color;
}

extern "C" __declspec(dllexport) void WINAPI slimct_bind_wires(void* buffer, void* shader) {
    // Update only the stock Connect Tool's 16-byte GPU constant buffer before
    // its original binding. No additional buffers are held across frames.
    static ID3D11Buffer* previous_buffer = nullptr;
    static float previous_width = -1;
    auto* device_state = *game_address<std::byte**>(dx11_device_rva);
    if (buffer && device_state) {
        auto* resource = *reinterpret_cast<std::byte**>(static_cast<std::byte*>(buffer) + 8);
        auto* context = *reinterpret_cast<ID3D11DeviceContext**>(device_state + 0x10);
        if (resource && context) {
            using GetBuffer = ID3D11Buffer** (*)(void*);
            const auto method = (*reinterpret_cast<GetBuffer**>(resource))[2];
            auto* gpu_buffer = *method(resource);
            const float width = std::atomic_ref(patch_state().wires.width).load();
            if (gpu_buffer && (gpu_buffer != previous_buffer || width != previous_width)) {
                D3D11_BUFFER_DESC description{};
                gpu_buffer->GetDesc(&description);
                if (description.ByteWidth == sizeof(WireConstants) &&
                    description.BindFlags == D3D11_BIND_CONSTANT_BUFFER && description.Usage == D3D11_USAGE_DEFAULT) {
                    const WireConstants constants{width, patch_state().wires.texture_aspect, 0,
                                                  patch_state().wires.padding};
                    context->UpdateSubresource(gpu_buffer, 0, nullptr, &constants, 0, 0);
                    previous_buffer = gpu_buffer;
                    previous_width = width;
                }
            }
        }
    }
    using BindConstantBuffer = void (*)(void*, void*);
    game_address<BindConstantBuffer>(bind_constant_buffer_rva)(buffer, shader);
}
