# Gravity Tool art

The original mesh and palette are generated in `model.py`. The three jaw assemblies frame a field lens. The rear gauge, top indicator and coil collars use the blue channel of the ASG texture for glow. The cable-free grip and control guard leave space at the right hand.

![Gravity Tool rendered from the procedural geometry](preview.png)

Run `bash art/build.sh` from the patch directory with Python, NumPy, Pillow, Blender 5.3 and ImageMagick 7 installed. The script regenerates the COLLADA file, both renderable descriptors, three TGA textures, this preview and the transparent 96-pixel inventory icon. The inventory UUID is defined separately in `game-mod/Gui/IconMap.xml`. The preview uses Blender lighting, so brightness in the game may differ.

The beam uses a separate double-sided quad in `Effects/Beam.dae`. The build runs `beam.py` to regenerate the glow texture for the game's Hologram shader. During a grab, the tool reuses 16 camera-facing segments along the curve.

The tool uses one rigid skin on the stock fertilizer animation attachment. The DAE contains 5,136 position records, 9,732 triangles and a single material. The game supplies first-person and third-person animations at runtime. No game models, textures or animation tracks are distributed with these files.
