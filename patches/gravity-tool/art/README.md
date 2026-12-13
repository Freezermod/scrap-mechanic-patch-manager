# Gravity Tool art

The original mesh and palette are generated in `model.py`. The three jaw assemblies frame a field lens. The rear gauge, top indicator and coil collars use the blue channel of the ASG texture for glow. The cable-free grip and control guard leave space at the right hand.

![Gravity Tool rendered from the procedural geometry](preview.png)

Run `bash art/build.sh` from the patch directory with Python, NumPy, Pillow, Blender 5.3 and ImageMagick 7 installed. The script regenerates the COLLADA file, both renderable descriptors, three TGA textures, this preview and the transparent 96-pixel inventory icon. The inventory UUID is defined separately in `game-mod/Gui/IconMap.xml`. The preview uses Blender lighting, so brightness in the game may differ.

The beam uses a separate double-sided quad in `Effects/Beam.dae`. The build runs `beam.py` to regenerate the glow texture for the game's Hologram shader. During a grab, the tool reuses 16 camera-facing segments along the curve.

The mesh contains 6,288 position records, 11,924 triangles and one material. Each vertex follows one joint. The stock fertilizer attachment carries the tool and the game supplies the character animations at runtime.

`motion.py` defines nine animated joints for the collar, three jaws, three light strips, rear gauge and coil rings. Run `python art/export.py` to regenerate the mesh, textures, renderable descriptors and `Claws.dae`. The clip runs from closed at 0 seconds to fully open at 1 second. Both views sample it at the opening fraction calculated by `GravityTool.lua`, so a release can reverse the motion mid-stroke.
