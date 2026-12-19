"""One instanced renderer for interactive Qt and offscreen MCP snapshots."""

import math
from collections import Counter, defaultdict

import moderngl as gl
import numpy as np
from PIL import Image

from models import matrix
from studio import FLAT
from tile_format import WATER

VERTEX = """#version 330
in vec3 point;
in vec4 row0, row1, row2, paint;
uniform mat4 vp;
out vec3 world, tint;
flat out int object_id;
void main(){
    vec4 p=vec4(point,1.);
    world=vec3(dot(p,row0),dot(p,row1),dot(p,row2));
    tint=paint.rgb;
    object_id=int(paint.a);
    gl_Position=vp*vec4(world,1.);
}
"""
FRAGMENT = """#version 330
in vec3 world,tint;
flat in int object_id;
uniform int picked;
uniform bool grid;
uniform float clip_above;
uniform bool hide_ground;
layout(location=0) out vec4 color;
layout(location=1) out int tag;
void main(){
    if(world.z > clip_above || (hide_ground && object_id==0))discard;
    // Keep centimetre-scale trim distinct even far from a street-level camera.
    gl_FragDepth=log2(1.0+1.0/gl_FragCoord.w)/log2(8001.0);
    vec3 normal=normalize(cross(dFdx(world),dFdy(world)));
    float light=.78+.29*dot(normal,normalize(vec3(-.45,-.55,1.)));
    vec3 rgb=tint*light;
    if(object_id==0){
        rgb=mix(rgb,vec3(.65,.68,.41),clamp(world.z*.012,-.15,.48));
        if(grid){
            vec2 line=abs(fract(world.xy/64.+.5)-.5)*64./fwidth(world.xy);
            rgb=mix(rgb,vec3(.16,.27,.26),.55*(1.-smoothstep(.3,1.,min(line.x,line.y))));
        }
    }
    if(object_id==picked)rgb=mix(rgb,vec3(1.,.62,.05),.6);
    color=vec4(rgb,1.);
    tag=object_id;
}
"""


def camera_axes(azimuth, elevation):
    a, e = map(math.radians, (azimuth, elevation))
    back = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
    right = np.array([math.cos(a), math.sin(a), 0])
    return right, back


def camera(target, distance, azimuth, elevation, aspect):
    right, back = camera_axes(azimuth, elevation)
    axes = np.array([right, np.cross(back, right), back])
    view = np.eye(4)
    view[:3, :3] = axes
    view[:3, 3] = -axes @ (np.array(target) + back * distance)
    near, far = max(0.04, distance * 0.001), 8000
    cot = 1 / math.tan(math.radians(25))
    proj = np.array(
        [
            [cot / aspect, 0, 0, 0],
            [0, cot, 0, 0],
            [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)],
            [0, 0, -1, 0],
        ]
    )
    return proj @ view


def ground(scene):
    # Use four corners for flat cells and the native 2 m samples for relief.
    vertices = []
    indices = []
    total = 0
    for i in range(-scene.size // 2, scene.size // 2):
        for j in range(-scene.size // 2, scene.size // 2):
            g = np.asarray(scene.grids.get((i, j), FLAT))
            if g.min() == g.max():
                g = g[::32, ::32]
            n = len(g)
            y, x = np.mgrid[:n, :n]
            vertices.append(
                np.stack([64 * i + x * (64 / (n - 1)), 64 * j + y * (64 / (n - 1)), g], axis=-1).reshape(
                    -1, 3
                )
            )
            start = (y[:-1, :-1] * n + x[:-1, :-1] + total).reshape(-1, 1)
            indices.append(start + np.array([0, 1, n + 1, 0, n + 1, n]))
            total += n * n
    return np.vstack(vertices), np.vstack(indices)


class Renderer:
    def __init__(self):
        self.ctx = gl.create_standalone_context(backend="egl")
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.ctx.enable(gl.DEPTH_TEST)
        self.cache = {}
        self.batches = []
        self.frame = None

    def clear(self):
        for _, batches in self.cache.values():
            self.release(batches)
        self.cache.clear()
        self.batches.clear()

    @staticmethod
    def release(batches):
        for vao, transforms, indices, positions, _ in batches:
            for resource in (vao, transforms, indices, positions):
                resource.release()

    def batch(self, verts, faces, instances):
        positions = self.ctx.buffer(np.ascontiguousarray(verts, "f4"))
        indices = self.ctx.buffer(np.ascontiguousarray(faces, "u4"))
        transforms = self.ctx.buffer(np.ascontiguousarray(instances, "f4"))
        vao = self.ctx.vertex_array(
            self.program,
            [(positions, "3f", "point"), (transforms, "4f 4f 4f 4f /i", "row0", "row1", "row2", "paint")],
            indices,
        )
        return vao, transforms, indices, positions, len(instances)

    def upload(self, scene, models, collision=False, issues=(), visible=None):
        # Partition by original index so an edit only invalidates its own chunk.
        # Include picking IDs and highlight state, even when two models look alike.
        self.stats = Counter()
        self.rebuilt = 0
        terrain_key = (scene.size, {k: np.asarray(v, dtype="f8").tobytes() for k, v in scene.grids.items()})
        if None not in self.cache or self.cache[None][0] != terrain_key:
            mesh = self.batch(*ground(scene), [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.47, 0.63, 0.36, 0]])
            if None in self.cache:
                self.release(self.cache[None][1])
            self.cache[None] = terrain_key, [mesh]
        groups = defaultdict(list)
        for i, a in enumerate(scene.objects):
            if visible is None or i in visible:
                groups[a.asset_id, i // 1024].append(i)
        for old in list(self.cache):
            if old is not None and old not in groups:
                self.release(self.cache.pop(old)[1])
        for chunk, rows in groups.items():
            uid = chunk[0]
            parts, mode = models.parts(uid, collision)
            self.stats[mode] += len(rows)
            signature = (
                models,
                collision,
                tuple(
                    (
                        i,
                        a.x,
                        a.y,
                        a.z,
                        a.yaw,
                        a.pitch,
                        a.roll,
                        tuple(a.scale),
                        tuple(a.colors.items()),
                        i in issues,
                    )
                    for i in rows
                    for a in (scene.objects[i],)
                ),
            )
            if chunk in self.cache and self.cache[chunk][0] == signature:
                continue
            self.rebuilt += len(rows)
            meshes = []
            defaults = scene.db.library.get(uid, {}).get("colors", {})
            # One packed instance buffer per model, reused across its materials.
            instances = np.empty((len(rows), 16), dtype="f4")
            for j, index in enumerate(rows):
                instances[j, :12] = matrix(scene.objects[index]).ravel()
                instances[j, 15] = index + 1
            for pts, indices, key in parts:
                for j, index in enumerate(rows):
                    a = scene.objects[index]
                    code = a.colors.get(
                        key, defaults.get(key, "448998" if uid == WATER else "b2b5ae")
                    ).lstrip("#")
                    if mode == "unknown":
                        code = "ef58c9"
                    elif mode == "collision":
                        code = "42c5ce"
                    if index in issues:
                        code = "ff3735"
                    rgb = [v / 255 for v in bytes.fromhex(code[:6])]
                    instances[j, 12:15] = rgb
                meshes.append(self.batch(pts, indices, instances))
            if chunk in self.cache:
                self.release(self.cache[chunk][1])
            self.cache[chunk] = signature, meshes
        self.batches = [(mesh[0], mesh[-1]) for chunk in (None, *groups) for mesh in self.cache[chunk][1]]
        return dict(self.stats)

    def render(
        self,
        width,
        height,
        target,
        distance,
        azimuth=0,
        elevation=45,
        selected=-1,
        grid=False,
        clip_above=None,
        hide_ground=False,
    ):
        if not self.frame or self.frame.size != (width, height):
            if self.frame:
                for attachment in (*self.frame.color_attachments, self.frame.depth_attachment):
                    attachment.release()
                self.frame.release()
            size = width, height
            self.frame = self.ctx.framebuffer(
                [self.ctx.texture(size, 4), self.ctx.texture(size, 1, dtype="i4")],
                self.ctx.depth_renderbuffer(size),
            )
        self.frame.use()
        self.frame.clear(0.70, 0.81, 0.86, 1.0)
        vp = camera(target, distance, azimuth, elevation, width / height)
        self.program["vp"].write(vp.T.astype("f4").tobytes())
        self.program["picked"].value = selected + 1 if selected >= 0 else -1
        self.program["grid"].value = grid
        self.program["clip_above"].value = 1e9 if clip_above is None else clip_above
        self.program["hide_ground"].value = hide_ground
        for vao, count in self.batches:
            vao.render(instances=count)
        return self.frame.read(components=4, alignment=1)

    def pick(self, x, y):
        raw = self.frame.read(
            viewport=(x, self.frame.height - 1 - y, 1, 1), attachment=1, components=1, dtype="i4"
        )
        return int.from_bytes(raw, "little", signed=True) - 1

    def snapshot(
        self,
        target,
        distance,
        azimuth,
        elevation,
        grid=False,
        selected=-1,
        clip_above=None,
        hide_ground=False,
    ):
        w, h = 1280, 800
        raw = self.render(w, h, target, distance, azimuth, elevation, selected, grid, clip_above, hide_ground)
        return Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", 0, -1).convert("RGB")

    def close(self):
        self.clear()
        if self.frame:
            for attachment in (*self.frame.color_attachments, self.frame.depth_attachment):
                attachment.release()
            self.frame.release()
        self.program.release()
        self.ctx.release()
