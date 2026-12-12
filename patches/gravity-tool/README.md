# Gravity Tool

Move loose creations and other players in Scrap Mechanic Creative. The tool holds the point you clicked and keeps the creation's orientation until you rotate it. A short spring response gives the object weight. The beam bends toward the cursor while the grabbed point catches up.

![Original three-jaw Gravity Tool with a cyan field lens](art/preview.png)

## Installation

1. Close Scrap Mechanic. Set the game and user data folders in Patch Manager.
2. If you use Noclip or MCP, update Noclip to 1.1.0 or newer first. Gravity Tool includes the same input runtime and can run with flight disabled.
3. In **Patch sources → Add a patch**, paste the URL below. Download and enable **Gravity Tool**.
4. Enable **Gravity Tool** in the Creative world's **Mods** list. Open the inventory, search for **Gravity Tool** and put it on your hotbar.

```text
https://raw.githubusercontent.com/Freezermod/scrap-mechanic-patch-manager/main/updates/gravity-tool.json
```

Install the same version on each PC for multiplayer. The native input helper targets Scrap Mechanic 0.7.3.776. A client with only the Lua mod can still grab, freeze and release, and use Q to turn a creation in 45° steps. If you roll Noclip back to 1.0.0, that installer can replace the input helper. Update Noclip and re-enable Gravity Tool to restore it.

## Controls

| Input | While holding a creation |
| --- | --- |
| Hold left click | Grab the point under the crosshair. Release to drop. |
| Scroll up or down | Push away or pull closer in half-metre steps. Alt + scroll keeps camera zoom. |
| Hold E and move the mouse | Rotate around the grabbed point. Release E to resume looking around. |
| Hold Shift with E | Snap rotation to 45° steps. |
| Right click | Freeze at the current pose and disconnect the beam, even if left click is still down. |
| Grab a frozen creation again | Unfreeze immediately. Release left click to drop it. |

R has no Gravity Tool action. The stock E Use prompt may still appear over a switch during a grab. Release the creation before using the switch. While carrying another player, release left click or right-click to let them go. They can crouch or press Space to break free. Players cannot be rotated or frozen. A seated, downed, tumbling or crouching player cannot be picked up.

## Limits

- Reach is 30 metres. Detach creations from terrain and remove the lift before grabbing them.
- The host steers the original bodies with impulses and torque. Joints and collisions stay active. Uneven loads and impacts can cause some movement.
- Each tool can hold up to 16 frozen creations, each with up to 256 bodies. A freeze is a temporary physical hold. Re-grab with the same tool to release it. Freezes end when the tool is destroyed or the world closes. A change to mass or creation ID can release a hold.
- The installer never edits a save. Remove the tool from your hotbar and deselect the world mod before uninstalling it.

The [model and textures](art/README.md) are original. See the [player callback test](tests/players.lua) for reproducible checks using simulated characters.
