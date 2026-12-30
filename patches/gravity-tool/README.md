# Gravity Tool

Grab a movable part of a creation or carry another player in Scrap Mechanic Creative. All blocks welded together into one rigid body move as a unit. You can freeze one side of a bearing, then grab the other side and swing it around the joint.

The tool holds the point you clicked. At pickup it estimates rotational inertia from the mass, position and dimensions of each welded shape. This keeps wide, lightly built wings from triggering excessive steering torque. Tracking speeds up gradually beyond 12 metres, and a short spring response gives the object weight. A curved beam follows the grabbed point as it catches up with your aim. The beam uses the game's Hologram shader.

When a grab connects, the collar turns, the three claws open and vibrate, and the blue gauge fills from left to right. Dropping the object drains the gauge and fades the hum over 140 ms. A quick re-grab resumes the same loop. A miss opens the claws partway with a short bleep. Freezing and unfreezing use the same chime. Releasing several bodies together plays it once.

Your own cues follow the camera in both views and match your character's velocity to prevent pitch shifts. Other players' tools emit sound at their hands. All cues use Scrap Mechanic’s built-in audio.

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

| Input | Action |
| --- | --- |
| Hold left click | Grab the point under the crosshair. Release to drop. |
| Scroll up or down | Push away or pull closer by 0.5 m up close or about 10% per step beyond 5 m. Alt + scroll keeps camera zoom. |
| Hold E and move the mouse | Rotate around the grabbed point using the camera's up and right axes. Release E to resume looking around. |
| Hold Shift with E | Snap to the world grid in 45° steps. The camera picks which way each mouse movement turns the body. |
| Right click without holding anything | Freeze a movable body under the crosshair. Right-click the same body again to unfreeze it in place. |
| Right click while holding a body | Freeze at the current pose and disconnect the beam, even if left click is still down. |
| R (Reload) with the tool equipped | Unfreeze all bodies frozen by your tool. You can keep holding another body or player. |
| Grab a frozen body again | Unfreeze only that body. Release left click to drop it. |

The stock E Use prompt may still appear over a switch during a grab. Release the body before using the switch. While carrying another player, release left click or right-click to let them go. They can crouch or press Space to break free. Players cannot be rotated or frozen. A seated, downed, tumbling or crouching player cannot be picked up.

## Reach and joints

- The host checks the first collision along a 16,384 m ray. Only objects loaded by the game can be hit. Remove the lift before grabbing a body.
- Right-click to freeze a body, then use the same tool to grab its neighbour. For a bearing, drag the free end around the pivot or hold E to rotate around its axis. Shift snaps the rotation you add with E in 45° steps. For a piston, pull along its axis. The piston motor and travel limits still apply.
- The tool checks for a direct bearing or piston connection to a body you froze when you start a grab. On a two-body mechanism the tool compensates for the free side’s weight at the frozen base.
- On a heavy multi-body creation, grab a large chassis section for the strongest control. The tool helps connected bodies accelerate and turn with the chassis without setting their orientation. When one section accounts for at least 80% of the mass and weighs more than four times the grabbed part, the tool shares linear acceleration across the creation. Wheels can still turn on their bearings. Grab the fuselage or chassis to rotate the entire creation. Sections held separately by the same tool are excluded from this assistance.
- Each tool can hold up to 16 frozen bodies. A freeze brakes motion and corrects drift. It is a temporary physical hold. Fast grabs can overshoot briefly, and collisions or powered joints may still displace the frozen body. Re-grab with the same tool to release it. A mass change can break a hold. Freezes end when the tool is destroyed or the world closes.
- The installer never edits a save. Remove the tool from your hotbar and deselect the world mod before uninstalling it.

The [model, textures and claw motion](art/README.md) are original. Run [the callback tests](tests/gravity.lua) from the repository root with `lua patches/gravity-tool/tests/gravity.lua` to check rotation, player grabs, long reach, chassis assistance, joint handling, animation and sound cleanup.
