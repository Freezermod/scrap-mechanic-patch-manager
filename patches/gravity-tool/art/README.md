# Gravity Tool art

The original mesh and palette are generated in `model.py`. The three jaw assemblies frame a field lens. The rear gauge, top indicator and coil collars use the blue channel of the ASG texture for glow. The cable-free grip and control guard leave space at the right hand.

![Gravity Tool rendered from the procedural geometry](preview.png)

Run `bash art/build.sh` from the patch directory with Python, NumPy, Pillow, Blender 5.3 and ImageMagick 7 installed. The script regenerates the COLLADA file, both renderable descriptors, three TGA textures, this preview and the transparent 96-pixel inventory icon. The inventory UUID is defined separately in `game-mod/Gui/IconMap.xml`. The preview uses Blender lighting, so brightness in the game may differ.

The beam uses a separate double-sided quad in `Effects/Beam.dae`. The build runs `beam.py` to regenerate the glow texture for the game's Hologram shader. During a grab, the tool reuses 16 camera-facing segments along the curve.

The mesh contains 6,048 position records, 11,468 triangles and one material. Each vertex follows one joint. The stock fertilizer attachment carries the tool and the game supplies the character animations at runtime.

`motion.py` defines two independent animation tracks. `Claws.dae` controls the collar, jaws, tip contacts, center light and coil rings. `Gauge.dae` lights the 12 dial segments and three top bars in sequence. Both views sample these one-second clips using the opening and charge fractions calculated by `GravityTool.lua`. This keeps the gauge steady while the claws vibrate. Run `python art/export.py` to regenerate both clips, the mesh, textures and renderable descriptors.
