# Slim Connect Tool

Slim Connect Tool gives the stock Connect Tool thinner wires, smaller connection circles, and optional logic gate symbols. Each logic gate’s circle can show its configured AND, OR, XOR, NAND, NOR, or XNOR symbol.

Target build **Scrap Mechanic 0.7.3.776** for Windows, including the Windows build under Proton or Wine. The patcher verifies the executable and backs it up before changing it.

## Install or update

1. Close Scrap Mechanic and extract the full ZIP. Open a terminal in the extracted folder with Python 3.10 or newer.
2. Install Pillow to generate the connection circle textures from the game’s artwork.

   ```sh
   python -m pip install Pillow
   ```

3. Run the patcher once. If Scrap Mechanic is in a custom location, pass the folder containing `Release/ScrapMechanic.exe`.

   ```sh
   python slim_connect_tool.py install
   python slim_connect_tool.py --game "/path/to/Scrap Mechanic" install
   ```

   On Linux you can use `python3`. On Windows you can use `py`.

4. Start Scrap Mechanic normally. Press **F4** to open **Connect Tool Overlay**. **F4** or **Esc** closes it.

The panel adjusts wire thickness and circle diameter independently from **25% to 100%**, and toggles logic gate icons. The changes take effect as you edit and save in `.slim-connect-tool/settings.txt` in the game folder. Fresh installs start at **45%** wire thickness and **60%** circle diameter with icons enabled. The patcher carries forward the settings from installations of the earlier Slim Connect Tool patch.

## Trace inputs and outputs

Equip the Connect Tool and aim at a connection circle. The mod highlights the direct wires and the circles they lead to.

- **Highlight inputs** lights the incoming wires and the parts that feed the aimed-at part. The default color is bright orange.
- **Highlight outputs** lights the outgoing wires and the parts they feed. The default color is bright green.

The two toggles are independent. Click the color swatch beside either toggle in the **F4** menu to change that direction’s color. Both highlights start enabled. If a neighboring part both feeds and receives a connection, its circle blends the two enabled colors.

While you hold the connect button and drag a wire, the highlights stay on the part where you started. The preview wire and the circle you’re aiming at stay fully visible.

**Background opacity** controls how much of the scene shows through unrelated wires and circles while a highlight is active. It starts at **35%**. Partial opacity skips a fine pattern of overlay pixels, which can look stippled on very thin wires. Set it to **100%** for full visibility or **0%** to hide unrelated wires and circles. The opacity setting saves with the other overlay settings.

## Restore the stock overlay

Close Scrap Mechanic, then run:

```sh
python slim_connect_tool.py --game "/path/to/Scrap Mechanic" restore
```

The backup stays at `.slim-connect-tool/ScrapMechanic.original.exe`. After restoring, you can remove that backup folder, the generated `Data/Textures/ConnectTool/SlimConnectTool` folder, `Release/SlimConnectToolRuntime.dll`, and the generated `Data/Shaders/hlsl/mask_wire.hlsl` and `Data/Shaders/hlsl/mask_billboard.hlsl` files. Earlier releases generated shader files beginning with `slim_` or `fade_` in the same folder.

## Runtime source

The bundled runtime uses Dear ImGui 1.92.5. To rebuild it on Linux with an x86-64 MinGW-w64 C++ compiler, run `bash runtime/build.sh`. The build script downloads the pinned source and verifies its SHA-256. The [Dear ImGui license](runtime/IMGUI-LICENSE.txt) is included.

## Patch manager integration

The standalone patcher supports `--json` before `status`, `install`, or `restore` for a machine-readable result. Run it through the repository's `Patch-Manager` to toggle Slim Connect Tool alongside Scrap Mechanics MCP. The installer reuses saved overlay settings when re-enabled. Local release ZIPs are kept in `releases/` and the built DLL is kept in `runtime/`.
