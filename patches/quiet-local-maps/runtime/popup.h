// Scrap Mechanic 0.7.3.776 uses the x64 MSVC std::string layout.
#include <stdint.h>
#include <string.h>

typedef struct {
    union { char small[16]; const char *heap; };
    size_t length, capacity;
} GameString;

typedef struct {
    uint32_t layout, padding;
    GameString title, message;
} Popup;

static const char *text_of(const GameString *s)
{
    return s->capacity < 16 ? s->small : s->heap;
}

static int error_popup(const Popup *popup)
{
    // Only the three single-OK layouts. Never answer Y/N, cancel or input dialogs.
    if (popup->layout > 2) return 0;
    const char *title = text_of(&popup->title);
    if (strstr(title, "#{ERRMSG_") || strstr(text_of(&popup->message), "#{ERRMSG_")) return 1;

    // PopUpManager expands these identifiers into localized strings at display time.
    static const char *const ids[] = {
        "VERSION_MISMATCH", "CONNECTION_TIMEOUT", "CONNECTION_LOST", "CONNECTION_FAILED",
        "SERVER_SHUTDOWN", "KICKED_FROM_SERVER", "INVALID_SHAPE_ID", "DATABASE_ERROR_MESSAGE",
        "ERROR_MESSAGE", "UNLOAD_MOD", "WARNING_TUNNELING", "#{WARNING}", "Error", "ERROR"
    };
    for (size_t i = 0; i < sizeof(ids) / sizeof(*ids); ++i)
        if (!strcmp(title, ids[i])) return 1;
    return 0;
}
