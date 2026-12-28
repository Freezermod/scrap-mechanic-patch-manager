#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

typedef struct lua_State lua_State;
typedef int (*LuaFunction)(lua_State *);

typedef struct {
    const char *name;
    LuaFunction function;
} LuaMethod;

typedef struct {
    float x, y, z;
} Vector;

typedef struct {
    BYTE *object;
    BYTE *references;
} SharedCharacter;

typedef void (*ControllerStep)(BYTE *controller, void *world, float dt);
typedef SharedCharacter *(*GetCharacter)(SharedCharacter *, lua_State *, int);
typedef bool (*CheckServerContext)(bool);
typedef void (*RegisterMethods)(lua_State *, const char *, const LuaMethod *);

enum {
    GAME_TIMESTAMP = 0x675841f5,
    LOCAL_PLAYER_METHODS = 0xf39600,
    STOCK_GET_DIRECTION = 0x465c00,
    STOCK_GET_MOUSE_DELTA = 0x467ce0,
    LOCAL_PLAYER = 0x12675a8,
    LOOK_ANGLES = 0x28,
    INPUT_SLOTS = 0xf85fb0,
    STOCK_KEY_DOWN = 0x40fbb0,
    STOCK_SCROLL = 0x410460,
    STOCK_LOOK = 0x4106c0,
    CHARACTER_METHODS = 0xf442b0,
    CHARACTER_FROM_LUA = 0x561ea0,
    CHECK_SERVER_CONTEXT = 0x55d520,
    INTERACTABLE_FROM_LUA = 0x6037f0,
    INTERACTABLE_METHODS = 0xf46980,
    INTERACTABLE_EXTENDED_METHODS = 0xf47080,
    STOCK_INTERACTABLE_GET_TYPE = 0x604420,
    LOGIC_VTABLE = 0xfccbe0,
    APPLY_LOGIC_SETTINGS = 0x975110,
    LOGIC_MODE = 0xe3,
    STOCK_SET_WORLD_POSITION = 0x5626a0,
    CONTROLLER_VTABLE = 0xfd3088,
    CONTROLLER_STEP = 0x9b41d0,
    CHARACTER_CONTROLLER = 0xb48,
    CONTROLLER_GHOST = 0x38,
    GHOST_POSITION = 0x40,
    CONTROLLER_IMPULSE = 0x70,
    CONTROLLER_VELOCITY = 0xc0,
    CONTROLLER_FLOOR = 0xf0,
    CONTROLLER_ENABLED = 0xf3,
    CONTROLLER_TRAVEL_VELOCITY = 0x100,
    CONTROLLER_CONTACTS = 0x174,
    CONTROLLER_CONTACT_FLAG = 0x184,
    FLIGHT_TIMEOUT_MS = 600,
    MAX_FLIGHT_SPEED = 500,
    MAX_FLIGHTS = 64
};

typedef struct {
    BYTE *controller;
    BYTE *ghost;
    Vector velocity;
    ULONGLONG expires;
} Flight;

static INIT_ONCE initialize_once = INIT_ONCE_STATIC_INIT;
static SRWLOCK flight_lock = SRWLOCK_INIT;
static Flight flights[MAX_FLIGHTS];

static BYTE *game;
static ControllerStep stock_step;
static RegisterMethods register_methods;
static GetCharacter get_character;
static GetCharacter get_interactable;
static CheckServerContext check_server;
static int (*lua_top)(lua_State *);
static int (*lua_type_of)(lua_State *, int);
static double (*lua_number)(lua_State *, int);
static int (*lua_boolean)(lua_State *, int);
static void (*lua_push_bool)(lua_State *, int);
static void (*lua_push_integer)(lua_State *, ptrdiff_t);
static bool motion_available;
static bool rotation_available;

// Gravity Tool opts in only while grabbing. Preserve the stock per-frame
// mouse delta (including sensitivity and inversion) but leave the view angles
// and accumulated camera movement untouched when rotating a creation.
typedef bool (*InputHandler)(BYTE *, const int *);
static InputHandler stock_look, stock_scroll, stock_key_down;
static volatile LONG64 drag_expires;
static volatile LONG wheel, allow_rotation;

static bool focused(void)
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

static bool focused_drag(void)
{
    return focused() && (GetAsyncKeyState(VK_LBUTTON) & 0x8000);
}

static int gravity_escape(lua_State *lua)
{
    if (!check_server(false)) return 0;
    lua_push_bool(lua, focused() && (GetAsyncKeyState(VK_SPACE) & 0x8000));
    return 1;
}

static bool dragging(BYTE *player)
{
    return GetTickCount64() < (ULONGLONG)InterlockedCompareExchange64(&drag_expires, 0, 0)
        && player == *(BYTE **)(game + LOCAL_PLAYER) && focused_drag();
}

// Reserve E only during an object drag. In particular, never pass a
// rotate press through to a switch or seat under the aiming reticle.
// Key releases always take the normal path.
static bool tool_key_down(BYTE *player, const int *event)
{
    if (event[1] == 'E' && allow_rotation && dragging(player)) return true;
    return stock_key_down(player, event);
}

static bool tool_look(BYTE *player, const int *event)
{
    if (!allow_rotation || !dragging(player) || !(GetAsyncKeyState('E') & 0x8000))
        return stock_look(player, event);
    double view[4];
    memcpy(view, player + LOOK_ANGLES, sizeof view);
    bool handled = stock_look(player, event);
    memcpy(player + LOOK_ANGLES, view, sizeof view);
    return handled;
}

static bool tool_scroll(BYTE *player, const int *event)
{
    if (!dragging(player) || (GetAsyncKeyState(VK_MENU) & 0x8000))
        return stock_scroll(player, event);
    if (event[0]) InterlockedExchangeAdd(&wheel, event[0] > 0 ? 1 : -1);
    return true;
}

static bool install_tool_input(void)
{
    InputHandler *slots = (InputHandler *)(game + INPUT_SLOTS);
    if ((BYTE *)slots[0] != game + STOCK_KEY_DOWN ||
        (BYTE *)slots[4] != game + STOCK_SCROLL || (BYTE *)slots[5] != game + STOCK_LOOK)
        return false;
    DWORD protection, previous;
    if (!VirtualProtect(slots, 6 * sizeof(*slots), PAGE_READWRITE, &protection)) return false;
    stock_key_down = slots[0];
    stock_scroll = slots[4];
    stock_look = slots[5];
    InterlockedExchangePointer((void *volatile *)&slots[4], (void *)tool_scroll);
    InterlockedExchangePointer((void *volatile *)&slots[5], (void *)tool_look);
    InterlockedExchangePointer((void *volatile *)&slots[0], (void *)tool_key_down);
    VirtualProtect(slots, 6 * sizeof(*slots), protection, &previous);
    return true;
}

extern bool write_noclip_settings(int speed, int sprint, int key, bool azerty);

static int save_noclip_settings(lua_State *lua)
{
    if (!check_server(false) || lua_top(lua) != 4 || lua_type_of(lua, 1) != 3 ||
        lua_type_of(lua, 2) != 3 || lua_type_of(lua, 3) != 3 || lua_type_of(lua, 4) != 1) return 0;
    double speed = lua_number(lua, 1), sprint = lua_number(lua, 2), key = lua_number(lua, 3);
    bool valid = speed >= 2 && speed <= MAX_FLIGHT_SPEED && sprint >= 2 && sprint <= MAX_FLIGHT_SPEED &&
        ((key >= 'A' && key <= 'Z') || (key >= VK_F1 && key <= VK_F12)) &&
        speed == (int)speed && sprint == (int)sprint && key == (int)key;
    lua_push_bool(lua, valid && write_noclip_settings((int)speed, (int)sprint, (int)key, lua_boolean(lua, 4)));
    return 1;
}

static int gravity_input(lua_State *lua)
{
    if (!check_server(false) || lua_top(lua) != 2) return 0;
    bool active = lua_boolean(lua, 1) && focused_drag();
    if (active && !stock_scroll && !install_tool_input()) return 0;
    bool rotate = active && lua_boolean(lua, 2);
    InterlockedExchange(&allow_rotation, rotate);
    // A missing release, disconnect or script error cannot leave input captured.
    InterlockedExchange64(&drag_expires, active ? GetTickCount64() + 150 : 0);
    LONG steps = InterlockedExchange(&wheel, 0);
    lua_push_bool(lua, rotate && (GetAsyncKeyState('E') & 0x8000));
    lua_push_bool(lua, active && (GetAsyncKeyState(VK_SHIFT) & 0x8000));
    lua_push_integer(lua, active ? steps : 0);
    return 3;
}

static BYTE *controller_ghost(BYTE *controller)
{
    return *(BYTE **)(controller + CONTROLLER_GHOST);
}

/* Call with flight_lock held. */
static Flight *find_flight(BYTE *controller)
{
    if (!controller) return NULL;
    for (size_t i = 0; i < MAX_FLIGHTS; ++i) {
        if (flights[i].controller == controller) return &flights[i];
    }
    return NULL;
}

static bool update_flight(BYTE *controller, BYTE *ghost, Vector velocity, bool disable)
{
    if (!disable && !ghost) return false;
    AcquireSRWLockExclusive(&flight_lock);
    Flight *flight = find_flight(controller);
    ULONGLONG now = GetTickCount64();
    if (disable) {
        if (flight) *flight = (Flight){0};
    } else {
        if (!flight) {
            for (size_t i = 0; i < MAX_FLIGHTS; ++i) {
                if (flights[i].expires <= now) {
                    flight = &flights[i];
                    break;
                }
            }
        }
        if (flight) *flight = (Flight){controller, ghost, velocity, now + FLIGHT_TIMEOUT_MS};
    }
    ReleaseSRWLockExclusive(&flight_lock);
    return disable || flight != NULL;
}

static void step(BYTE *controller, void *world, float dt)
{
    BYTE *ghost = controller_ghost(controller);
    AcquireSRWLockShared(&flight_lock);
    const Flight *flight = find_flight(controller);
    bool flying = flight && flight->ghost == ghost && flight->expires > GetTickCount64();
    Vector velocity = flying ? flight->velocity : (Vector){0};
    ReleaseSRWLockShared(&flight_lock);

    if (!flying || !ghost || !controller[CONTROLLER_ENABLED] || !(dt > 0 && dt <= 0.25f)) {
        stock_step(controller, world, dt);
        return;
    }

    // Move the same collision object used by the stock character step.
    Vector *position = (Vector *)(ghost + GHOST_POSITION);
    position->x += velocity.x * dt;
    position->y += velocity.y * dt;
    position->z += velocity.z * dt;
    *(Vector *)(controller + CONTROLLER_VELOCITY) = velocity;
    *(Vector *)(controller + CONTROLLER_IMPULSE) = (Vector){0};
    *(Vector *)(controller + CONTROLLER_TRAVEL_VELOCITY) = (Vector){0};
    controller[CONTROLLER_FLOOR] = 0;
    controller[CONTROLLER_FLOOR + 1] = 0;
    memset(controller + CONTROLLER_CONTACTS, 0xff, 16);
    controller[CONTROLLER_CONTACT_FLAG] = 0;
}

static void release_character(SharedCharacter character)
{
    BYTE *references = character.references;
    if (!references || InterlockedDecrement((LONG *)(references + 8)) != 0) return;
    typedef void (*Release)(BYTE *);
    Release *methods = *(Release **)references;
    methods[0](references);
    if (InterlockedDecrement((LONG *)(references + 12)) == 0) methods[1](references);
}

static int gate_mode(lua_State *lua)
{
    if (lua_top(lua) != 1 || !check_server(true)) return 0;
    SharedCharacter gate = {0};
    get_interactable(&gate, lua, 1);
    bool valid = gate.object && *(BYTE **)gate.object == game + LOGIC_VTABLE && gate.object[LOGIC_MODE] <= 5;
    if (valid) lua_push_integer(lua, gate.object[LOGIC_MODE]);
    release_character(gate);
    return valid ? 1 : 0;
}

static int set_gate_mode(lua_State *lua)
{
    if (lua_top(lua) != 2 || lua_type_of(lua, 2) != 3 || !check_server(true)) return 0;
    double value = lua_number(lua, 2);
    if (!(value >= 0 && value <= 5) || value != (int)value) return 0;

    SharedCharacter gate = {0};
    get_interactable(&gate, lua, 1);
    bool valid = gate.object && *(BYTE **)gate.object == game + LOGIC_VTABLE;
    bool changed = valid && gate.object[LOGIC_MODE] != (BYTE)value;
    if (changed) {
        // The stock server settings handler consumes one mode byte and marks the controller dirty.
        BYTE mode = (BYTE)value;
        typedef struct {
            DWORD bit_count, bit_offset;
            BYTE inline_buffer[0x100];
            BYTE *data;
        } SettingsPacket;
        _Static_assert(offsetof(SettingsPacket, data) == 0x108, "Unexpected settings stream layout");
        SettingsPacket packet = { .bit_count = 8, .data = &mode };
        typedef void (*ApplySettings)(BYTE *, void *);
        ((ApplySettings)(game + APPLY_LOGIC_SETTINGS))(gate.object, &packet);
    }
    release_character(gate);
    if (valid) lua_push_bool(lua, changed);
    return valid ? 1 : 0;
}

static int flight_velocity(lua_State *lua, bool server)
{
    int count = lua_top(lua);
    bool disable = count == 2 && lua_type_of(lua, 2) == 1 && !lua_boolean(lua, 2);
    bool accepted = false;
    Vector velocity = {0};
    if (!disable && count == 4 && lua_type_of(lua, 2) == 3 &&
        lua_type_of(lua, 3) == 3 && lua_type_of(lua, 4) == 3) {
        velocity = (Vector){ lua_number(lua, 2), lua_number(lua, 3), lua_number(lua, 4) };
        accepted = velocity.x * velocity.x + velocity.y * velocity.y + velocity.z * velocity.z
            <= MAX_FLIGHT_SPEED * MAX_FLIGHT_SPEED + 1;
    }
    if ((disable || accepted) && check_server(server)) {
        SharedCharacter character = {0};
        get_character(&character, lua, 1);
        BYTE *controller = character.object ? *(BYTE **)(character.object + CHARACTER_CONTROLLER) : NULL;
        BYTE *ghost = controller && *(BYTE **)controller == game + CONTROLLER_VTABLE
            ? controller_ghost(controller) : NULL;
        accepted = update_flight(controller, ghost, velocity, disable);
        release_character(character);
    } else {
        accepted = false;
    }
    lua_push_bool(lua, accepted);
    return 1;
}

static int set_flight_velocity(lua_State *lua)
{
    return flight_velocity(lua, true);
}

static int predict_flight_velocity(lua_State *lua)
{
    return flight_velocity(lua, false);
}

static BOOL CALLBACK initialize(PINIT_ONCE once, PVOID parameter, PVOID *context)
{
    (void)once;
    (void)parameter;
    (void)context;
    HMODULE original = GetModuleHandleW(L"ScrapNoclipLuaOriginal.dll");
    if (!original) return FALSE;
    register_methods = (RegisterMethods)(void *)GetProcAddress(original, "luaL_register");
    lua_top = (void *)GetProcAddress(original, "lua_gettop");
    lua_type_of = (void *)GetProcAddress(original, "lua_type");
    lua_number = (void *)GetProcAddress(original, "lua_tonumber");
    lua_boolean = (void *)GetProcAddress(original, "lua_toboolean");
    lua_push_bool = (void *)GetProcAddress(original, "lua_pushboolean");
    lua_push_integer = (void *)GetProcAddress(original, "lua_pushinteger");

    game = (BYTE *)GetModuleHandleW(NULL);
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    if (!dos || dos->e_magic != IMAGE_DOS_SIGNATURE) return TRUE;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.TimeDateStamp != GAME_TIMESTAMP ||
        nt->OptionalHeader.SizeOfImage <= CONTROLLER_VTABLE + 16) return TRUE;

    // Confirm the movement entry, Lua character lookup, and registration table for this game build.
    static const BYTE step_code[] = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x57, 0x48, 0x83, 0xec, 0x50,
                                    0x80, 0xb9, 0xf3, 0, 0, 0, 0};
    static const BYTE lookup_code[] = {0x48, 0x89, 0x5c, 0x24, 0x10, 0x48, 0x89, 0x6c, 0x24, 0x18};
    static const BYTE server_code[] = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x57, 0x48, 0x83, 0xec, 0x40, 0x0f, 0xb6, 0xd1};
    if (memcmp(game + CHECK_SERVER_CONTEXT, server_code, sizeof server_code)) return TRUE;
    check_server = (CheckServerContext)(game + CHECK_SERVER_CONTEXT);

    static const BYTE logic_code[] = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x74,
                                     0x24, 0x10, 0x57, 0x48, 0x83, 0xec, 0x20};
    const LuaMethod *interactables = (const LuaMethod *)(game + INTERACTABLE_METHODS);
    const LuaMethod *extended = (const LuaMethod *)(game + INTERACTABLE_EXTENDED_METHODS);
    if (lua_push_integer && (BYTE *)interactables[1].function == game + STOCK_INTERACTABLE_GET_TYPE &&
        (BYTE *)extended[1].function == game + STOCK_INTERACTABLE_GET_TYPE &&
        !memcmp(game + INTERACTABLE_FROM_LUA, lookup_code, sizeof lookup_code) &&
        !memcmp(game + APPLY_LOGIC_SETTINGS, logic_code, sizeof logic_code)) {
        get_interactable = (GetCharacter)(game + INTERACTABLE_FROM_LUA);
    }

    const LuaMethod *player = (const LuaMethod *)(game + LOCAL_PLAYER_METHODS);
    static const BYTE look_code[] = {0xf2, 0x0f, 0x10, 0x47, 0x28, 0x66, 0x0f, 0x5a, 0xc0};
    rotation_available = lua_push_integer && nt->OptionalHeader.SizeOfImage >= LOCAL_PLAYER + sizeof(void *) &&
        (BYTE *)player[3].function == game + STOCK_GET_DIRECTION &&
        (BYTE *)player[24].function == game + STOCK_GET_MOUSE_DELTA &&
        !memcmp(game + 0x40dd3b, look_code, sizeof look_code);

    ControllerStep *slot = (ControllerStep *)(game + CONTROLLER_VTABLE + sizeof(void *));
    const LuaMethod *methods = (const LuaMethod *)(game + CHARACTER_METHODS);
    if ((BYTE *)*slot != game + CONTROLLER_STEP ||
        (BYTE *)methods[2].function != game + STOCK_SET_WORLD_POSITION ||
        memcmp(game + CONTROLLER_STEP, step_code, sizeof step_code) ||
        memcmp(game + CHARACTER_FROM_LUA, lookup_code, sizeof lookup_code)) return TRUE;

    DWORD protection;
    if (!VirtualProtect(slot, sizeof(*slot), PAGE_READWRITE, &protection)) return TRUE;
    stock_step = *slot;
    get_character = (GetCharacter)(game + CHARACTER_FROM_LUA);
    InterlockedExchangePointer((void *volatile *)slot, (void *)step);
    DWORD previous;
    VirtualProtect(slot, sizeof(*slot), protection, &previous);
    motion_available = true;
    return TRUE;
}

void luaL_register(lua_State *lua, const char *library, const LuaMethod *methods)
{
    if (!InitOnceExecuteOnce(&initialize_once, initialize, NULL, NULL) || !register_methods) return;
    register_methods(lua, library, methods);
    if (motion_available && methods == (const LuaMethod *)(game + LOCAL_PLAYER_METHODS)) {
        static const LuaMethod settings_methods[] = {
            {"saveNoclipSettings", save_noclip_settings},
            {NULL, NULL}
        };
        register_methods(lua, NULL, settings_methods);
    }
    if (rotation_available && methods == (const LuaMethod *)(game + LOCAL_PLAYER_METHODS)) {
        static const LuaMethod rotation_methods[] = {
            {"gravityInput", gravity_input},
            {"gravityEscape", gravity_escape},
            {NULL, NULL}
        };
        register_methods(lua, NULL, rotation_methods);
    }
    if (motion_available && methods == (const LuaMethod *)(game + CHARACTER_METHODS)) {
        static const LuaMethod flight_methods[] = {
            {"setNoclipVelocity", set_flight_velocity},
            {"predictNoclipVelocity", predict_flight_velocity},
            {NULL, NULL}
        };
        register_methods(lua, NULL, flight_methods);
    }
    if (get_interactable && (methods == (const LuaMethod *)(game + INTERACTABLE_METHODS)
                         || methods == (const LuaMethod *)(game + INTERACTABLE_EXTENDED_METHODS))) {
        static const LuaMethod gate_methods[] = {
            {"getMcpGateMode", gate_mode},
            {"setMcpGateMode", set_gate_mode},
            {NULL, NULL}
        };
        register_methods(lua, NULL, gate_methods);
    }
}
