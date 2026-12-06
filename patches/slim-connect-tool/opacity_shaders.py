"""Generate opacity-aware variants from the installed 0.7.3 shaders."""

from pathlib import Path


SHADER_DIRECTORY = Path("Data/Shaders/hlsl")
# A new filename forces the game to build new entries in its shader cache.
LINE_SHADER = ("main_line.hlsl", "mask_wire.hlsl")
BILLBOARD_SHADER = ("main_billboard.hlsl", "mask_billboard.hlsl")
OPACITY_MARKER = -124.0
COVERAGE_FUNCTION = """
// Discard before the overlay pass writes depth and stencil, so the game
// can draw the world at that pixel. Keep the pattern fixed on screen.
void applySlimCoverage( float2 position, float opacity )
{
    if( opacity < 1.0 )
    {
        float noise = frac( 52.9829189 * frac( dot( floor( position ), float2( 0.06711056, 0.00583715 ) ) ) );
        if( opacity <= noise )
            discard;
    }
}
"""


def opacity_shaders(game):
    def render(names, edits):
        stock, output = names
        original = (game / SHADER_DIRECTORY / stock).read_bytes()
        source = original.decode("ascii").replace("\r\n", "\n")
        for before, after in edits:
            if source.count(before) != 1:
                raise ValueError(f"Unexpected shader source in {stock}. Restore the stock shader and retry.")
            source = source.replace(before, after, 1)
        if b"\r\n" in original:
            source = source.replace("\n", "\r\n")
        return SHADER_DIRECTORY / output, source.encode("ascii")

    output_include = '#include "common_ps_output.hlsl"'
    coverage = (output_include, output_include + "\n" + COVERAGE_FUNCTION)
    line = render(LINE_SHADER, (
        coverage,
        ("float3 \tvColor\t\t\t: COLOR;", "float3 \tvColor\t\t\t: COLOR;\n"
         "\tnointerpolation float fSlimOpacity : TEXCOORD3;"),
        ("output.vColor = input.vColor.abg;", "output.vColor = input.vColor.abg;\n"
         f"\toutput.fSlimOpacity = _fPadding == {OPACITY_MARKER} ? input.vColor.r : 1.0;"),
        ("return writeForwardOnlyColor( vColor.rgb * input.vColor.rgb, 1.0 );",
         "applySlimCoverage( input.vPosition.xy, input.fSlimOpacity );\n"
         "\treturn writeForwardOnlyColor( vColor.rgb * input.vColor.rgb, 1.0 );"),
        ("return writeForwardOnlyColor( vColor.rgb * input.vColor.rgb, vColor.a * fFade );",
         "applySlimCoverage( input.vPosition.xy, input.fSlimOpacity );\n"
         "\treturn writeForwardOnlyColor( vColor.rgb * input.vColor.rgb, vColor.a * fFade );"),
        ("void commonPS( VS_OUTPUT input ) {}", "void commonPS( VS_OUTPUT input )\n"
         "{\n\tapplySlimCoverage( input.vPosition.xy, input.fSlimOpacity );\n}"),
    ))
    billboard = render(BILLBOARD_SHADER, (
        coverage,
        ("float3 \tvUv0\t\t\t: TEXCOORD0;", "float3 \tvUv0\t\t\t: TEXCOORD0;\n"
         "\tnointerpolation float fSlimMarker : TEXCOORD1;"),
        ("output.vVertexColor = input.vColor;", "output.vVertexColor = input.vColor;\n"
         "\toutput.fSlimMarker = input.vSize.w;"),
        ("return writeForwardOnlyColor( vDiffuse.rgb, vDiffuse.a );",
         "// The unused instance component carries the percent for faded Connect Tool circles.\n"
         f"\t\tfloat opacityPercent = {OPACITY_MARKER} - input.fSlimMarker;\n"
         "\t\tif( opacityPercent > 0.0 && opacityPercent < 100.0 )\n"
         "\t\t\tapplySlimCoverage( input.vPosition.xy, opacityPercent / 100.0 );\n"
         "\t\treturn writeForwardOnlyColor( vDiffuse.rgb, vDiffuse.a );"),
    ))
    return dict((line, billboard))
