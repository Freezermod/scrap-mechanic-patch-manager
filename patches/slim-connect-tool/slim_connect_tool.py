"""Install, configure, or restore the Slim Connect Tool renderer patch."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from overlay_patch import (
    BUILD, DEFAULT_BACKGROUND_OPACITY, EXE, ICON_DIR, MAX_SIZE, MIN_SIZE, RUNTIME, PatchError, Settings,
    icon_textures, installed_settings, is_stock, patch_executable, uses_live_settings,
)
from opacity_shaders import opacity_shaders


BACKUP_DIR = Path(".slim-connect-tool")
BACKUP = BACKUP_DIR / "ScrapMechanic.original.exe"
CONFIG = BACKUP_DIR / "settings.txt"
BUNDLED_RUNTIME = Path(__file__).resolve().parent / "runtime" / RUNTIME.name


def read_config(game):
    try:
        fields = (game / CONFIG).read_text(encoding="ascii").split()
        if len(fields) == 3:
            wires, circles, icons = map(int, fields)
            if icons in (0, 1):
                return Settings(wires, circles, bool(icons))
        if len(fields) in (7, 8):
            wires, circles, icons, inputs, outputs = map(int, fields[:5])
            if all(flag in (0, 1) for flag in (icons, inputs, outputs)):
                input_rgb, output_rgb = (int(color, 16) for color in fields[5:7])
                opacity = int(fields[7]) if len(fields) == 8 else DEFAULT_BACKGROUND_OPACITY
                return Settings(wires, circles, bool(icons), bool(inputs), bool(outputs), input_rgb, output_rgb, opacity)
    except (OSError, ValueError, PatchError):
        pass
    return Settings()


def game_state(game):
    path = game / EXE
    if not path.is_file():
        raise PatchError(f"Choose the Scrap Mechanic folder containing {EXE.as_posix()}.")
    executable = path.read_bytes()
    if is_stock(executable):
        return executable, None
    backup = game / BACKUP
    if not backup.is_file():
        raise PatchError(f"Expected the stock {BUILD} executable or a copy backed up by Slim Connect Tool.")
    original = backup.read_bytes()
    if not is_stock(original):
        raise PatchError(f"The backup at {backup} is not the supported stock executable.")
    settings = installed_settings(executable, original)
    if uses_live_settings(executable, original):
        settings = read_config(game)
    return original, settings


def atomic_write(path, data, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".slimct-", delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
            output.close()
            if mode is not None:
                temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


@contextmanager
def install_lock(game):
    directory = game / BACKUP_DIR
    directory.mkdir(exist_ok=True)
    with (directory / "lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise PatchError("Another Slim Connect Tool installer is editing this game folder.") from error
        yield


def install(game, wires=None, circles=None, icons=None):
    game_state(game)
    if not BUNDLED_RUNTIME.is_file():
        raise PatchError(f"Extract the full release ZIP or build {RUNTIME.name} into the runtime folder.")
    runtime = BUNDLED_RUNTIME.read_bytes()
    with install_lock(game):
        original, current = game_state(game)
        current = current or read_config(game)
        settings = replace(
            current,
            wires=current.wires if wires is None else wires,
            circles=current.circles if circles is None else circles,
            icons=current.icons if icons is None else icons,
        )
        patched = patch_executable(original)
        assets = {ICON_DIR / name: data for name, data in icon_textures(game).items()}
        assets.update(opacity_shaders(game))
        backup = game / BACKUP
        executable = game / EXE
        mode = stat.S_IMODE(executable.stat().st_mode)
        if backup.exists():
            if not is_stock(backup.read_bytes()):
                raise PatchError(f"The existing backup at {backup} differs from the stock executable.")
        else:
            atomic_write(backup, original, mode)
        for relative_path, source in assets.items():
            path = game / relative_path
            if not path.is_file() or path.read_bytes() != source:
                atomic_write(path, source)
        runtime_path = game / RUNTIME
        if not runtime_path.is_file() or runtime_path.read_bytes() != runtime:
            atomic_write(runtime_path, runtime)
        config = (
            f"{settings.wires} {settings.circles} {int(settings.icons)} "
            f"{int(settings.highlight_inputs)} {int(settings.highlight_outputs)} "
            f"{settings.input_color:06X} {settings.output_color:06X} {settings.background_opacity}\n"
        ).encode("ascii")
        config_path = game / CONFIG
        if not config_path.is_file() or config_path.read_bytes() != config:
            atomic_write(config_path, config)
        if executable.read_bytes() != patched:
            atomic_write(executable, patched, mode)
        return settings


def restore(game):
    _, current = game_state(game)
    if current is None:
        return
    with install_lock(game):
        original, current = game_state(game)
        if current is not None:
            executable = game / EXE
            atomic_write(executable, original, stat.S_IMODE(executable.stat().st_mode))


def guess_game():
    candidates = [
        Path.cwd(),
        Path.home() / ".local/share/Steam/steamapps/common/Scrap Mechanic",
        Path.home() / ".steam/steam/steamapps/common/Scrap Mechanic",
    ]
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        if value := os.environ.get(variable):
            candidates.append(Path(value) / "Steam/steamapps/common/Scrap Mechanic")
    return next((path for path in candidates if (path / EXE).is_file()), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, help="Scrap Mechanic installation folder")
    parser.add_argument("--json", action="store_true", help="emit the patch status as JSON")
    commands = parser.add_subparsers(dest="action")
    apply = commands.add_parser("install", help="install or update the patch")
    apply.add_argument("--wires", type=int, help=f"wire thickness, {MIN_SIZE}–{MAX_SIZE} percent")
    apply.add_argument("--circles", type=int, help=f"circle diameter, {MIN_SIZE}–{MAX_SIZE} percent")
    apply.add_argument("--icons", action=argparse.BooleanOptionalAction, help="show logic gate icons")
    commands.add_parser("status", help="show the current overlay settings")
    commands.add_parser("restore", help="restore the original game executable")
    args = parser.parse_args()
    game = args.game.expanduser().resolve() if args.game else guess_game()

    try:
        if args.action is None:
            parser.print_help()
            return 0
        if game is None:
            raise PatchError("Pass --game with the path to your Scrap Mechanic folder.")
        if args.action == "install":
            settings = install(game, args.wires, args.circles, args.icons)
        elif args.action == "restore":
            restore(game)
            settings = None
        else:
            _, settings = game_state(game)
    except (PatchError, OSError, ValueError) as error:
        print(f"Slim Connect Tool: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"enabled": settings is not None, "build": BUILD,
                          "settings": asdict(settings) if settings is not None else None}))
        return 0

    if settings is None:
        print("Stock Connect Tool overlay.")
    else:
        icons = "on" if settings.icons else "off"
        print(f"Slim Connect Tool · Wires {settings.wires}% · Circles {settings.circles}% · Gate icons {icons}")
        inputs = f"#{settings.input_color:06X}" if settings.highlight_inputs else "off"
        outputs = f"#{settings.output_color:06X}" if settings.highlight_outputs else "off"
        print(f"Input highlights {inputs} · Output highlights {outputs} · Background opacity {settings.background_opacity}%")
        if args.action == "install":
            print("Launch Scrap Mechanic and press F4 for live settings.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
