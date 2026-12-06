"""Renderer patch for the Windows Scrap Mechanic 0.7.3.776 build."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack, pack_into, unpack_from
import xml.etree.ElementTree as ET

from opacity_shaders import BILLBOARD_SHADER, LINE_SHADER, OPACITY_MARKER


BUILD = "0.7.3.776"
STOCK_SHA256 = "e9bee2ca8f5888fdea9e8f668e69729b95526f3b0377babe848e1a85ce945626"
EXE = Path("Release/ScrapMechanic.exe")
CONNECT_TEXTURES = Path("Data/Textures/ConnectTool")
ICON_DIR = CONNECT_TEXTURES / "SlimConnectTool"
RUNTIME = Path("Release/SlimConnectToolRuntime.dll")
GATE_MODES = ("and", "or", "xor", "nand", "nor", "xnor")
MIN_SIZE = 25
MAX_SIZE = 100
DEFAULT_INPUT_COLOR = 0xFF6600
DEFAULT_OUTPUT_COLOR = 0x39FF14
DEFAULT_BACKGROUND_OPACITY = 35

IMAGE_BASE = 0x140000000
SECTION_RVA = 0x13E9000
RUNTIME_DATA_RVA = 0x13EA000
TEXT_FILE_DELTA = 0xC00
SECTION_NAME = b".slimct\x00"
LEGACY_MARKER = b"SlimConnectTool\x00\x01"
LIVE_MARKER = b"SlimConnectTool\x00\x02"
HIGHLIGHTS_MARKER = b"SlimConnectTool\x00\x03"
ALPHA_MARKER = b"SlimConnectTool\x00\x04"
TINT_MARKER = b"SlimConnectTool\x00\x05"
MARKER = b"SlimConnectTool\x00\x06"
PATCH_MARKERS = (LEGACY_MARKER, LIVE_MARKER, HIGHLIGHTS_MARKER, ALPHA_MARKER, TINT_MARKER, MARKER)
OPACITY_SHADER_PATHS = {
    4: ("slim_wire.hlsl", "slim_billboard.hlsl"),
    5: ("fade_wire.hlsl", "fade_billboard.hlsl"),
    6: (LINE_SHADER[1], BILLBOARD_SHADER[1]),
}

STOCK_WIRE_WIDTH = 0.0125
STOCK_WIRE_ASPECT = 0.25
STOCK_CIRCLE_SIZE = 0.25
LOAD_WIRE_CONSTANTS = 0x9056E0
SCALE_CIRCLE = 0x2BC16F
CIRCLE_TEXTURE_ARGUMENT = 0x2B47EC
SUBMIT_CIRCLE = 0x2BC292
SUBMIT_BILLBOARD = 0x772030
LOGIC_CONTROLLER_VTABLE = 0xFCCBE0
PRESENT = 0x91553F
PROCESS_RAW_INPUT = 0x42AEA8
BIND_WIRE_BUFFER = 0xAD8CD7
RECENTER_CURSOR = (
    (0x3E84F6, "ff 15 6c 27 af 00"),
    (0xB47EBE, "ff 15 a4 2d 39 00"),
)
CAPTURE_CAMERA_CURSOR = 0xB47E6F
CAMERA_CAPTURE = 0xB47E78
CAMERA_FREE_CURSOR = 0xB48429
DRAW_CONNECTIONS = 0x2B8122
WIRE_COLOR_SITE = 0x2BC776
JOINT_LIST_SITE = 0x2BC82C
PREVIEW_WIRE_SITE = 0x2BD8AF


class PatchError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    wires: int = 45
    circles: int = 60
    icons: bool = True
    highlight_inputs: bool = True
    highlight_outputs: bool = True
    input_color: int = DEFAULT_INPUT_COLOR
    output_color: int = DEFAULT_OUTPUT_COLOR
    background_opacity: int = DEFAULT_BACKGROUND_OPACITY

    def __post_init__(self):
        for value in (self.wires, self.circles):
            if type(value) is not int or not MIN_SIZE <= value <= MAX_SIZE:
                raise PatchError(f"Size must be a whole percentage from {MIN_SIZE} to {MAX_SIZE}.")
        for flag in (self.icons, self.highlight_inputs, self.highlight_outputs):
            if type(flag) is not bool:
                raise PatchError("Overlay toggles must be on or off.")
        for color in (self.input_color, self.output_color):
            if type(color) is not int or not 0 <= color <= 0xFFFFFF:
                raise PatchError("Highlight colors must be six-digit RGB colors.")
        if type(self.background_opacity) is not int or not 0 <= self.background_opacity <= 100:
            raise PatchError("Background opacity must be a whole percentage from 0 to 100.")


def is_stock(executable):
    return sha256(executable).hexdigest() == STOCK_SHA256


def align(value, alignment):
    return (value + alignment - 1) & -alignment


def patch_executable(stock, settings=Settings(), *, version=len(PATCH_MARKERS)):
    if not is_stock(stock):
        raise PatchError(f"This patch requires the supported Scrap Mechanic {BUILD} executable.")

    legacy = version == 1
    has_highlights = version >= 3
    has_opacity = version in OPACITY_SHADER_PATHS
    if not legacy:
        # The runtime reads user settings from disk. Keep the executable identical
        # across settings changes so the installer can still validate it exactly.
        settings = Settings()
    result = bytearray(stock)
    marker = PATCH_MARKERS[version - 1]
    section = bytearray(marker + bytes((settings.wires, settings.circles, settings.icons)))
    runtime_data = bytearray()
    relocations = []

    def add(data, alignment=1, *, writable=False):
        target, base = (runtime_data, RUNTIME_DATA_RVA) if writable else (section, SECTION_RVA)
        target.extend(bytes(align(len(target), alignment) - len(target)))
        rva = base + len(target)
        target.extend(data)
        return rva

    def patch_instruction(rva, original, replacement):
        offset = rva - TEXT_FILE_DELTA
        if result[offset:offset + len(original)] != original or len(original) != len(replacement):
            raise PatchError(f"Unexpected renderer instruction at RVA 0x{rva:x}.")
        result[offset:offset + len(original)] = replacement

    def relative(target, end):
        return pack("<i", target - end)

    if settings.wires != MAX_SIZE:
        # ShapeRendering's line buffer begins with width, then texture aspect and scroll.
        marker_value = -123.0 if version == 4 else OPACITY_MARKER if has_opacity else 0
        wire = add(pack("<4f", STOCK_WIRE_WIDTH * settings.wires / 100, STOCK_WIRE_ASPECT, 0, marker_value), 16,
                   writable=not legacy)
        patch_instruction(
            LOAD_WIRE_CONSTANTS,
            bytes.fromhex("66 0f 6f 05 58 29 6f 00"),
            bytes.fromhex("66 0f 6f 05") + relative(wire, LOAD_WIRE_CONSTANTS + 8),
        )
    if settings.circles != MAX_SIZE:
        # This multiplier is used for both the regular and highlighted motorpoint size.
        circle = add(pack("<f", STOCK_CIRCLE_SIZE * settings.circles / 100), 4, writable=not legacy)
        patch_instruction(
            SCALE_CIRCLE,
            bytes.fromhex("f3 0f 59 35 ed b2 d3 00"),
            bytes.fromhex("f3 0f 59 35") + relative(circle, SCALE_CIRCLE + 8),
        )

    if settings.icons or not legacy:
        # The texture loader reads a vector of MSVC strings. Supply a read-only vector
        # with the stock circle in layer 0 and one texture for each native logic mode.
        texture_names = ["motorpoint.png"]
        texture_names.extend(f"SlimConnectTool/{mode}.png" for mode in GATE_MODES)
        paths = [f"$GAME_DATA/Textures/ConnectTool/{name}".encode("ascii") for name in texture_names]
        path_rvas = [add(path + b"\0") for path in paths]
        strings = add(b"".join(
            pack("<4Q", IMAGE_BASE + rva, 0, len(path), len(path))
            for rva, path in zip(path_rvas, paths)
        ), 8)
        strings_end = strings + 32 * len(paths)
        vector = add(pack("<3Q", IMAGE_BASE + strings, IMAGE_BASE + strings_end, IMAGE_BASE + strings_end), 8)
        relocations.extend(range(strings, strings_end, 32))
        relocations.extend((vector, vector + 8, vector + 16))

        # lea rdx, [rip + vector]; ret
        load_textures = SECTION_RVA + len(section)
        add(bytes.fromhex("48 8d 15") + relative(vector, load_textures + 7) + b"\xc3")
        patch_instruction(
            CIRCLE_TEXTURE_ARGUMENT, bytes.fromhex("48 8d 54 24 58"),
            b"\xe8" + relative(load_textures, CIRCLE_TEXTURE_ARGUMENT + 5),
        )

        # The caller holds a live controller at [rsp+0x30] before CALL.
        # Only LogicController has a logic mode at +0xe3. Its stock marker's
        # position.w is layer 0. Write mode + 1 for the six valid modes.
        icon_flag = add(pack("<I", settings.icons), 4, writable=True) if not legacy else None
        select_icon = SECTION_RVA + len(section)
        if not has_highlights and icon_flag is not None:
            # cmp dword [rip + icon_flag], 0; je submit
            add(b"\x83\x3d" + relative(icon_flag, select_icon + 7) + b"\x00\x74\x2c")
        if not has_highlights:
            logic_test = SECTION_RVA + len(section)
            add(
                bytes.fromhex("4c 8b 54 24 38")  # mov r10, [rsp+0x38]
                + bytes.fromhex("4c 8d 1d") + relative(LOGIC_CONTROLLER_VTABLE, logic_test + 12)
                + bytes.fromhex(
                    "4d 39 1a"              # cmp [r10], r11
                    " 75 1b"                # jne submit
                    " 45 0f b6 92 e3 00 00 00"  # movzx r10d, byte [r10+0xe3]
                    " 41 83 fa 05"          # cmp r10d, 5
                    " 77 0d"                # ja submit
                    " 41 ff c2"             # inc r10d
                    " f3 41 0f 2a c2"       # cvtsi2ss xmm0, r10d
                    " f3 0f 11 42 0c"       # movss [rdx+0xc], xmm0
                )
            )
            submit = SECTION_RVA + len(section)
            add(b"\xe9" + relative(SUBMIT_BILLBOARD, submit + 5))
            patch_instruction(
                SUBMIT_CIRCLE, bytes.fromhex("e8 99 5d 4b 00"),
                b"\xe8" + relative(select_icon, SUBMIT_CIRCLE + 5),
            )

    pe = unpack_from("<I", result, 0x3C)[0]
    optional = pe + 24
    section_count = unpack_from("<H", result, pe + 6)[0]
    headers_end = optional + unpack_from("<H", result, pe + 20)[0] + section_count * 40
    section_alignment, file_alignment = unpack_from("<2I", result, optional + 32)
    reloc_directory = optional + 112 + 5 * 8
    reloc_rva, reloc_size = unpack_from("<2I", result, reloc_directory)

    if not legacy:
        menu_flag = add(bytes(4), 4, writable=True)
        import_directory = optional + 112 + 8
        import_rva, import_size = unpack_from("<2I", result, import_directory)
        # The stock import descriptors are in .rdata. Preserve each descriptor
        # and its original DLL/API references, then add our explicit dependency.
        import_file_offset = import_rva - 0xE00
        existing_imports = result[import_file_offset:import_file_offset + import_size - 20]
        if result[import_file_offset + import_size - 20:import_file_offset + import_size] != bytes(20):
            raise PatchError("The stock import table is missing its terminator.")
        dll = add(RUNTIME.name.encode("ascii") + b"\0", writable=True)
        exports = ("slimct_present", "slimct_raw_input", "slimct_bind_wires", "slimct_set_cursor_pos")
        if has_highlights:
            exports += ("slimct_draw_connections", "slimct_submit_circle", "slimct_wire_color")
        import_names = [add(b"\0\0" + name.encode("ascii") + b"\0", 2, writable=True) for name in exports]
        thunks = pack(f"<{len(import_names) + 1}Q", *import_names, 0)
        lookup = add(thunks, 8, writable=True)
        iat = add(thunks, 8, writable=True)
        imports = existing_imports + pack("<5I", lookup, 0, 0, dll, iat) + bytes(20)
        imports_rva = add(imports, 4, writable=True)
        pack_into("<2I", result, import_directory, imports_rva, len(imports))

        # Present's swap chain is already in RCX. Preserve its interval and flags.
        patch_instruction(
            PRESENT, bytes.fromhex("48 8b 01 45 33 c0 8b 56 60 ff 50 40"),
            bytes.fromhex("45 33 c0 8b 56 60 ff 15") + relative(iat, PRESENT + 12),
        )
        for site, expected, slot in (
            (PROCESS_RAW_INPUT, "e8 83 18 11 00", iat + 8),
            (BIND_WIRE_BUFFER, "e8 a4 4b e7 ff", iat + 16),
        ):
            thunk = SECTION_RVA + len(section)
            add(b"\xff\x25" + relative(slot, thunk + 6))
            patch_instruction(site, bytes.fromhex(expected), b"\xe8" + relative(thunk, site + 5))
        for site, expected in RECENTER_CURSOR:
            patch_instruction(site, bytes.fromhex(expected), b"\xff\x15" + relative(iat + 24, site + 6))

        # The camera also reads cursor deltas before moving the cursor back.
        # Take its stock free-cursor branch while the settings panel owns input.
        capture_thunk = SECTION_RVA + len(section)
        add(
            b"\x83\x3d" + relative(menu_flag, capture_thunk + 7) + b"\x00\x75\x0a"
            + bytes.fromhex("40 84 f6 74 05")
            + b"\xe9" + relative(CAMERA_CAPTURE, capture_thunk + 19)
            + b"\xe9" + relative(CAMERA_FREE_CURSOR, capture_thunk + 24)
        )
        patch_instruction(
            CAPTURE_CAMERA_CURSOR, bytes.fromhex("40 84 f6 0f 84 b1 05 00 00"),
            b"\xe9" + relative(capture_thunk, CAPTURE_CAMERA_CURSOR + 5) + b"\x90" * 4,
        )

        if has_highlights:
            draw = SECTION_RVA + len(section)
            add(b"\xff\x25" + relative(iat + 32, draw + 6))
            patch_instruction(
                DRAW_CONNECTIONS, bytes.fromhex("e8 29 3e 00 00"),
                b"\xe8" + relative(draw, DRAW_CONNECTIONS + 5),
            )
            # The marker call already has the batch and the marker. Its third
            # argument is the controller retained by the original render loop.
            circle = SECTION_RVA + len(section)
            add(bytes.fromhex("4c 8b 44 24 38 ff 25") + relative(iat + 40, circle + 11))
            patch_instruction(
                SUBMIT_CIRCLE, bytes.fromhex("e8 99 5d 4b 00"),
                b"\xe8" + relative(circle, SUBMIT_CIRCLE + 5),
            )
            # The game's directed wire starts at the current controller and
            # ends at its child. R12D holds the original marker's ABGR color.
            # Convert it to the line buffer's RGBA word and tint just this
            # edge before the original vector insertion.
            wire = SECTION_RVA + len(section)
            arguments = bytes.fromhex("48 8b 4c 24 30 48 8b 53 10 45 8b c4 41 0f c8")
            add(arguments + b"\xff\x15" + relative(iat + 48, wire + len(arguments) + 6))
            add(bytes.fromhex("89 44 24 68 49 8b 55 08 49 3b 55 10"))
            jump = SECTION_RVA + len(section)
            add(b"\xe9" + relative(WIRE_COLOR_SITE + 8, jump + 5))
            patch_instruction(
                WIRE_COLOR_SITE, bytes.fromhex("49 8b 55 08 49 3b 55 10"),
                b"\xe9" + relative(wire, WIRE_COLOR_SITE + 5) + b"\x90" * 3,
            )
            # Joint wires reuse the same stack record after the controller
            # children, so restore the undirected stock color at that boundary.
            joint = SECTION_RVA + len(section)
            original_joint = bytes.fromhex("48 8b b8 b0 00 00 00")
            if has_opacity:
                # Draw the stock joint wire color at the opacity of its owner.
                # The list head in RDI survives the call to the runtime.
                arguments = original_joint + bytes.fromhex("48 8b c8 33 d2 45 8b c4 41 0f c8")
                add(arguments + b"\xff\x15" + relative(iat + 48, joint + len(arguments) + 6))
                add(bytes.fromhex("89 44 24 68"))
            else:
                add(bytes.fromhex("45 8b cc 41 0f c9 44 89 4c 24 68") + original_joint)
            jump = SECTION_RVA + len(section)
            add(b"\xe9" + relative(JOINT_LIST_SITE + len(original_joint), jump + 5))
            patch_instruction(
                JOINT_LIST_SITE, original_joint,
                b"\xe9" + relative(joint, JOINT_LIST_SITE + 5) + b"\x90" * 2,
            )

        if has_opacity:
            # The in-progress wire uses the same instance buffer. Keep its alpha
            # full before either the direct write or vector-insertion path.
            preview = SECTION_RVA + len(section)
            original_preview = bytes.fromhex("48 81 c1 40 06 00 00")
            add(bytes.fromhex("c6 44 24 48 ff") + original_preview)
            jump = SECTION_RVA + len(section)
            add(b"\xe9" + relative(PREVIEW_WIRE_SITE + len(original_preview), jump + 5))
            patch_instruction(
                PREVIEW_WIRE_SITE, original_preview,
                b"\xe9" + relative(preview, PREVIEW_WIRE_SITE + 5) + b"\x90" * 2,
            )
            stock_shaders = (LINE_SHADER[0], BILLBOARD_SHADER[0])
            for stock_shader, mod_shader in zip(stock_shaders, OPACITY_SHADER_PATHS[version]):
                prefix = b"$GAME_DATA/Shaders/hlsl/"
                original = prefix + stock_shader.encode("ascii") + b"\0"
                replacement = prefix + mod_shader.encode("ascii") + b"\0"
                if len(original) != len(replacement) or result.count(original) != 1:
                    raise PatchError(f"Unexpected renderer path for {stock_shader}.")
                start = result.index(original)
                result[start:start + len(original)] = replacement

    if relocations:
        # Extend the stock .reloc section into its file-alignment padding.
        reloc_header = headers_end - 40
        reloc_virtual_size, reloc_va, reloc_raw_size, reloc_raw = unpack_from("<4I", result, reloc_header + 8)
        entries = [0xA000 | (rva - SECTION_RVA) for rva in relocations]  # IMAGE_REL_BASED_DIR64
        entries.extend([0] * (len(entries) % 2))
        block = pack("<II", SECTION_RVA, 8 + 2 * len(entries)) + pack(f"<{len(entries)}H", *entries)
        if reloc_rva != reloc_va or reloc_virtual_size != reloc_size or reloc_size + len(block) > reloc_raw_size:
            raise PatchError("The stock relocation table has an unexpected layout.")
        result[reloc_raw + reloc_size:reloc_raw + reloc_size + len(block)] = block
        pack_into("<I", result, reloc_header + 8, reloc_size + len(block))
        pack_into("<I", result, reloc_directory + 4, reloc_size + len(block))

    sections = [(SECTION_NAME, section, SECTION_RVA, 0x60000020, optional + 4)]
    if not legacy:
        if SECTION_RVA + len(section) > RUNTIME_DATA_RVA:
            raise PatchError("The runtime code exceeds its reserved section.")
        sections.append((b".slimdt\0", runtime_data, RUNTIME_DATA_RVA, 0xC0000040, optional + 8))
    for name, data, rva, flags, size_field in sections:
        raw_size = align(len(data), file_alignment)
        pack_into(
            "<8s6I2HI", result, headers_end, name, len(data), rva,
            raw_size, len(result), 0, 0, 0, 0, flags,
        )
        headers_end += 40
        section_count += 1
        previous_size = unpack_from("<I", result, size_field)[0]
        pack_into("<I", result, size_field, previous_size + raw_size)
        pack_into("<I", result, optional + 56, align(rva + len(data), section_alignment))
        result.extend(data.ljust(raw_size, b"\0"))
    pack_into("<H", result, pe + 6, section_count)
    return bytes(result)


def uses_live_settings(executable, stock):
    return executable[len(stock):].startswith(PATCH_MARKERS[1:])


def installed_settings(executable, stock):
    if is_stock(executable):
        return None
    original_size = len(stock)
    marker = executable[original_size:original_size + len(MARKER)]
    if marker not in PATCH_MARKERS:
        raise PatchError(f"The selected executable is not the supported {BUILD} build or this mod's patch.")
    data = executable[original_size + len(MARKER):original_size + len(MARKER) + 3]
    if len(data) != 3 or data[2] not in (0, 1):
        raise PatchError("The installed patch is incomplete.")
    settings = Settings(data[0], data[1], bool(data[2]))
    if executable != patch_executable(stock, settings, version=PATCH_MARKERS.index(marker) + 1):
        raise PatchError("The installed executable differs from the patch produced by this tool.")
    return settings


def icon_textures(game):
    """Build six billboard layers from the selected game's own gate artwork."""
    try:
        from PIL import Image
    except ImportError as error:
        raise PatchError("Logic gate icons require Pillow. Run: python -m pip install Pillow") from error

    gate_ui = game / "Data/Gui/Resolutions/1920x1080/LogicGate"
    try:
        group = ET.parse(gate_ui / "LogicGateIcons.xml").find(".//Group")
    except ET.ParseError as error:
        raise PatchError("The game logic gate icon definitions could not be read.") from error
    if group is None:
        raise PatchError("The game logic gate icon sheet is missing its frame definitions.")
    frame_width, frame_height = map(int, group.attrib["size"].split())
    with Image.open(gate_ui / group.attrib["texture"]) as source:
        sheet = source.convert("RGBA")
    with Image.open(game / CONNECT_TEXTURES / "motorpoint.png") as source:
        marker = source.convert("RGBA")
    if marker.size != (128, 128):
        raise PatchError("The stock connection circle texture must be 128 × 128 pixels.")

    textures = {}
    for mode in GATE_MODES:
        frame = group.find(f"./Index[@name='{mode}']/Frame")
        if frame is None:
            raise PatchError(f"The game icon sheet is missing the {mode.upper()} icon.")
        x, y = map(int, frame.attrib["point"].split())
        mask = sheet.crop((x, y, x + frame_width, y + frame_height)).getchannel("A")
        bounds = mask.getbbox()
        if not bounds:
            raise PatchError(f"The game icon sheet has an empty {mode.upper()} icon.")
        mask = mask.crop(bounds)
        mask.thumbnail((78, 65), Image.Resampling.LANCZOS)
        texture = marker.copy()
        texture.paste(
            (20, 20, 20, 255),
            ((marker.width - mask.width) // 2, (marker.height - mask.height) // 2),
            mask,
        )
        output = BytesIO()
        texture.save(output, format="PNG")
        textures[f"{mode}.png"] = output.getvalue()
    return textures
