"""Manage the Scrap Mechanics MCP bridge and serve its local tools."""

import argparse
from dataclasses import asdict, dataclass
from functools import wraps
import json
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any, Literal
from uuid import UUID, uuid4


MOD_ID = "6f28c93b-99e0-44d8-9b58-e36b768a08e2"
MOD_SOURCE = Path(__file__).resolve().parent / "game-mod"
ENABLED = ".blueprint-editor-enabled.json"
MAILBOX = ".blueprint-editor-bridge-"
PROTOCOL = 2
GateMode = Literal["AND", "OR", "XOR", "NAND", "NOR", "XNOR"]


@dataclass
class BlockPlacement:
    shape_uuid: UUID
    position: tuple[int, int, int]
    size: tuple[int, int, int] = (1, 1, 1)


@dataclass
class ShapeReference:
    body_id: int
    shape_id: int


@dataclass
class ControllerReference:
    body_id: int
    interactable_id: int


@dataclass
class PlacePart:
    op: Literal["place_part"]
    name: str
    body_id: int
    shape_uuid: UUID
    position: tuple[int, int, int]
    x_axis: tuple[int, int, int] = (1, 0, 0)
    z_axis: tuple[int, int, int] = (0, 0, 1)


@dataclass
class WireParts:
    op: Literal["wire"]
    parent: str | ControllerReference
    child: str | ControllerReference
    action: Literal["connect", "disconnect"] = "connect"


@dataclass
class PaintPart:
    op: Literal["paint"]
    target: str | ShapeReference
    color: str


@dataclass
class SetGateMode:
    op: Literal["set_gate_mode"]
    target: str | ControllerReference
    mode: GateMode


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.write("\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def mod_path(user_data):
    return user_data / "Mods" / MOD_ID


def mod_installed(path):
    if not path.exists():
        return False
    if read_json(path / "description.json").get("localId") != MOD_ID:
        raise ValueError(f"An unrelated mod already occupies {path}")
    return True


def mod_status(path):
    installed = mod_installed(path)
    return {"installed": installed, "enabled": installed and (path / ENABLED).is_file(),
            "mod_path": str(path)}


def configure_mod(user_data, action):
    path = mod_path(user_data)
    if action == "status":
        return mod_status(path)

    from filelock import FileLock, Timeout

    try:
        with FileLock(user_data / ".scrap-mechanic-mcp-install.lock", timeout=8):
            installed = mod_installed(path)
            if not installed and action == "disable":
                return mod_status(path)

            # Stage outside Mods so the game sees only the active installation.
            with tempfile.TemporaryDirectory(dir=user_data, prefix=".scrap-mechanic-mcp-") as staging:
                payload = Path(staging) / "payload"
                previous = Path(staging) / "previous"
                if action == "enable":
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(MOD_SOURCE, payload)
                    write_json(payload / ENABLED, {"enabled": True})
                if installed:
                    path.rename(previous)
                if action == "enable":
                    try:
                        payload.rename(path)
                    except OSError:
                        if installed:
                            previous.rename(path)
                        raise
            return mod_status(path)
    except Timeout as error:
        raise ValueError("Another Patch Manager is changing Scrap Mechanics MCP.") from error


def blueprint_dir(library, blueprint_id):
    return library / str(UUID(blueprint_id))


def controller_index(blueprint):
    parts = [part for body in blueprint["bodies"] for part in body["childs"]]
    records = {}
    for part in parts + (blueprint.get("joints") or []):
        controller = part.get("controller")
        if controller is not None and "id" in controller:
            key = controller["id"]
            if key in records:
                raise ValueError(f"Duplicate controller ID {key}")
            records[key] = part
    return parts, records


def mailbox(path, number, kind):
    return path / f"{MAILBOX}{number}-{kind}.json"


def bridge_status(path, number):
    try:
        status_file = mailbox(path, number, "status")
        if not (path / ENABLED).is_file() or time.time() - status_file.stat().st_mtime >= 4:
            return None
        status = read_json(status_file)
        if (status.get("protocol") == PROTOCOL and status.get("connected")
                and status.get("bridge") == number and status.get("session")):
            status["bridge"] = number
            return status
    except (OSError, ValueError, AttributeError):
        pass
    return None


def list_bridges(path):
    bridges = []
    for item in path.glob(f"{MAILBOX}*-status.json"):
        number = item.name.removeprefix(MAILBOX).removesuffix("-status.json")
        if number.isdecimal():
            status = bridge_status(path, int(number))
            if status:
                bridges.append(status)
    return sorted(bridges, key=lambda bridge: bridge["bridge"])


def resolve_bridge(path, identifier):
    if isinstance(identifier, int):
        return identifier
    requested = identifier.strip()
    if not requested:
        raise ValueError("Choose a bridge name or number.")
    matches = [item for item in list_bridges(path)
               if item.get("name", "").casefold() == requested.casefold()]
    if not matches:
        if requested.isascii() and requested.isdecimal():
            return int(requested)
        raise ValueError(f"No loaded bridge is named {requested!r}. Use live_session to list bridges.")
    if len(matches) > 1:
        options = ", ".join(str(item["bridge"]) for item in matches)
        raise ValueError(f"Name {requested!r} matches bridges {options}. Select by number.")
    return matches[0]["bridge"]


def call_game(path, identifier, operation, session=None, **args):
    from filelock import FileLock, Timeout

    number = resolve_bridge(path, identifier)
    if not 1 <= number <= 9999:
        raise ValueError("Bridge number must be from 1 to 9999.")
    if not (path / ENABLED).is_file():
        raise ValueError("Enable Scrap Mechanics MCP in Patch Manager first.")
    request = mailbox(path, number, "request")
    reply = mailbox(path, number, "response")
    try:
        with FileLock(path / f"{MAILBOX}{number}.lock", timeout=8):
            status = bridge_status(path, number)
            if not status:
                raise ValueError(f"Bridge #{number} is unavailable. Use live_session to list loaded bridges.")
            if session is not None and session != status["session"]:
                raise ValueError("The bridge session changed. Inspect the creation again.")
            request_id = str(uuid4())
            write_json(request, {"id": request_id, "bridge": number, "session": status["session"],
                                 "operation": operation, "args": args})
            try:
                deadline = time.monotonic() + (180 if operation == "edit_batch" else 6)
                while time.monotonic() < deadline:
                    if operation == "edit_batch":
                        current = bridge_status(path, number)
                        if current and current["session"] != status["session"]:
                            raise ValueError("The bridge session changed. Inspect the creation again.")
                    try:
                        response = read_json(reply)
                    except (FileNotFoundError, PermissionError, ValueError):
                        time.sleep(0.05)
                        continue
                    if (response.get("id") == request_id
                            and response.get("session") == status["session"]):
                        if not response.get("ok"):
                            raise ValueError(response.get("error", "The game rejected the request."))
                        return response["result"]
                    time.sleep(0.05)
                raise ValueError("The game did not acknowledge the request. Inspect its state before retrying.")
            finally:
                request.unlink(missing_ok=True)
    except Timeout as error:
        raise ValueError(f"Bridge #{number} is processing another request.") from error


def make_server(user_data):
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    server = MCPServer("Scrap Mechanics MCP")
    library = user_data / "Blueprints"
    bridge = mod_path(user_data)

    def tool(function):
        @wraps(function)
        def invoke(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except (ValueError, OSError) as error:
                raise ToolError(str(error)) from error
        return server.tool()(invoke)

    @tool
    def list_blueprints() -> list[dict[str, Any]]:
        """List local blueprint names and IDs."""
        result = []
        for item in sorted(library.glob("*/description.json")):
            try:
                blueprint_id = str(UUID(item.parent.name))
                description = read_json(item)
                if (item.parent / "blueprint.json").is_file():
                    result.append({"id": blueprint_id, "name": description.get("name", "")})
            except (OSError, ValueError):
                continue
        return result

    @tool
    def inspect_blueprint(blueprint_id: str) -> dict[str, Any]:
        """Read controller IDs, part positions, gate modes, and outgoing wires from a saved blueprint."""
        blueprint = read_json(blueprint_dir(library, blueprint_id) / "blueprint.json")
        parts, records = controller_index(blueprint)
        nodes = []
        for key, part in records.items():
            controller = part["controller"]
            node = {"id": key, "outgoing": [child["id"] for child in controller.get("controllers") or []]}
            for field in ("shapeId", "pos", "color"):
                if field in part:
                    node[field] = part[field]
            if "mode" in controller:
                node["mode"] = controller["mode"]
            nodes.append(node)
        return {"version": blueprint.get("version"), "bodies": len(blueprint["bodies"]),
                "parts": len(parts), "dependencies": blueprint.get("dependencies", []),
                "controllers": nodes}

    @tool
    def live_session() -> dict[str, Any]:
        """List loaded in-game bridge names, numbers, and their session tokens."""
        bridges = list_bridges(bridge)
        return {"connected": bool(bridges), "bridges": bridges}

    @tool
    def live_bodies(bridge_number: int | str, session: str | None = None) -> dict[str, Any]:
        """List the bodies of a creation. Pass a bridge name or number as bridge_number."""
        return call_game(bridge, bridge_number, "bodies", session)

    @tool
    def live_inspect_body(bridge_number: int | str, session: str, body_id: int) -> dict[str, Any]:
        """Inspect a body on the selected creation, including parts, logic states, and wires."""
        result = call_game(bridge, bridge_number, "inspect", session, body_id=body_id)
        result["shapes"] = result.get("shapes") or []
        for shape in result["shapes"]:
            interactable = shape.get("interactable")
            if interactable:
                interactable["outgoing"] = interactable.get("outgoing") or []
        return result

    @tool
    def live_wire(bridge_number: int | str, session: str, parent_body: int, parent_id: int,
                  child_body: int, child_id: int, action: Literal["connect", "disconnect"]) -> dict[str, Any]:
        """Connect or disconnect two interactables on the selected creation."""
        return call_game(bridge, bridge_number, "wire", session, parent_body=parent_body,
                         parent_id=parent_id, child_body=child_body, child_id=child_id, action=action)

    @tool
    def live_paint(bridge_number: int | str, session: str, body_id: int, shape_id: int,
                   color: str) -> dict[str, Any]:
        """Paint one part or block on the selected creation with a six-digit RGB color."""
        return call_game(bridge, bridge_number, "paint", session, body_id=body_id,
                         shape_id=shape_id, color=color.removeprefix("#"))

    @tool
    def live_place(bridge_number: int | str, session: str, body_id: int, shape_uuid: str,
                   position: tuple[int, int, int], x_axis: tuple[int, int, int] = (1, 0, 0),
                   z_axis: tuple[int, int, int] = (0, 0, 1),
                   size: tuple[int, int, int] | None = None) -> dict[str, Any]:
        """Place a part at local grid coordinates. For a block, give a size and check whether it attached."""
        args = dict(body_id=body_id, uuid=str(UUID(shape_uuid)), position=position,
                    x_axis=x_axis, z_axis=z_axis)
        if size is not None:
            args["size"] = size
        return call_game(bridge, bridge_number, "place", session, **args)

    @tool
    def live_place_blocks(bridge_number: int | str, session: str, body_id: int,
                          blocks: list[BlockPlacement]) -> dict[str, Any]:
        """Build up to 256 blocks in one batch using body-local grid coordinates.

        Supply the layout in any order. Face-connected blocks build outward from the body.
        Each disconnected group is placed separately at its requested position.
        Positions are minimum grid corners. Sizes default to 1 by 1 by 1.
        Results use one-based input indices. Entries can share a shape ID if the game merges blocks.
        Inspect the creation before retrying any unconfirmed indices.
        Inspect grid_bounds on the body to find occupied cells and attachment faces.
        """
        payload = [{"uuid": str(block.shape_uuid), "position": block.position, "size": block.size}
                   for block in blocks]
        result = call_game(bridge, bridge_number, "place_blocks", session, body_id=body_id, blocks=payload)
        for key in ("attached", "disconnected", "unconfirmed"):
            result[key] = result.get(key) or []
        return result

    @tool
    def live_remove(bridge_number: int | str, session: str, body_id: int, shape_id: int) -> dict[str, Any]:
        """Remove a part or block from the selected creation."""
        return call_game(bridge, bridge_number, "remove", session, body_id=body_id, shape_id=shape_id)

    @tool
    def live_set_gate_mode(bridge_number: int | str, session: str, body_id: int,
                           interactable_id: int, mode: GateMode) -> dict[str, Any]:
        """Set a vanilla logic gate's mode in place and preserve its connections."""
        return call_game(bridge, bridge_number, "set_gate_mode", session, body_id=body_id,
                         interactable_id=interactable_id, mode=mode)

    @tool
    def live_edit_batch(bridge_number: int | str, session: str,
                        operations: list[PlacePart | WireParts | PaintPart | SetGateMode],
                        dry_run: bool = False) -> dict[str, Any]:
        """Apply up to 2,048 part, wire, paint, and vanilla gate-mode edits in order.

        Give each new part a unique name such as keyboard.A. Later operations can reference
        that name or use existing body and shape/interactable IDs. Up to 256 parts can be placed.
        The dry run checks names, live references, geometry and overlaps without editing the world. The game checks
        whether an actual placement or connection is accepted during execution.
        Results use one-based input indices and identify the operations that succeeded.
        """
        payload = []
        for operation in operations:
            fields = asdict(operation)
            if isinstance(operation, PlacePart):
                fields["shape_uuid"] = str(operation.shape_uuid)
            elif isinstance(operation, PaintPart):
                fields["color"] = operation.color.removeprefix("#")
            payload.append(fields)
        return call_game(bridge, bridge_number, "edit_batch", session, operations=payload, dry_run=dry_run)

    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-data", required=True, type=Path,
                        help="Scrap Mechanic User_<Steam ID> directory")
    parser.add_argument("action", choices=("serve", "enable", "disable", "status"))
    args = parser.parse_args()
    user_data = args.user_data.expanduser().resolve()
    if not user_data.is_dir():
        parser.error(f"User data directory does not exist: {user_data}")
    if args.action == "serve":
        make_server(user_data).run()
    else:
        try:
            print(json.dumps(configure_mod(user_data, args.action)))
        except (OSError, ValueError) as error:
            parser.exit(1, f"Scrap Mechanics MCP: {error}\n")


if __name__ == "__main__":
    main()
