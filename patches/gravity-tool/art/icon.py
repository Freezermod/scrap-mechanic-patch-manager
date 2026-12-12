"""Run with Blender in background mode to render the procedural model."""
import bpy, sys
sys.dont_write_bytecode = True
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import palette, verts, faces, gui

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.samples=40
scene.cycles.max_bounces=4
scene.render.resolution_x=scene.render.resolution_y=576
scene.render.resolution_percentage=100
scene.render.film_transparent=True
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
scene.world = bpy.data.worlds.new('Softbox')
scene.world.color=(.44,.52,.65)
mesh=bpy.data.meshes.new('Manipulator')
mesh.from_pydata(verts,[],[ids for ids,c in faces])
scene.collection.objects.link(bpy.data.objects.new('Manipulator',mesh))
for code,gloss,glow,metal in palette:
    mat=bpy.data.materials.new(code)
    mat.use_nodes=True
    surf=mat.node_tree.nodes.get('Principled BSDF').inputs
    rgb=tuple((x/255)**2.2 for x in bytes.fromhex(code))+(1,)
    surf['Base Color'].default_value=rgb
    surf['Metallic'].default_value=metal/123
    surf['Roughness'].default_value=.6-gloss/450
    surf['Emission Color'].default_value=rgb
    surf['Emission Strength'].default_value=glow/83
    mesh.materials.append(mat)
for poly,(_,c) in zip(mesh.polygons,faces): poly.material_index=c
target=Vector((0,.15,.53))
for pos,energy,tint in [((2,3,1),210,(1,.93,.78)),((-3,2,-1),240,(.72,.9,1)),
                        ((1,0,4),95,(.6,.85,1)),((.65,.4,.95),4,(.04,.8,1))]:
    bpy.ops.object.light_add(type='AREA',location=pos)
    light=bpy.context.object
    light.rotation_euler=(target-light.location).to_track_quat('-Z','Y').to_euler()
    light.data.energy=energy
    light.data.color=tint
    light.data.shape='DISK'
    light.data.size=2 if energy>10 else .35
bpy.ops.object.camera_add(location=(-3.35,.35,2.35))
cam=bpy.context.object
scene.camera=cam
cam.data.type='ORTHO'
from mathutils import Matrix
view = (cam.location-target).normalized()
right = Vector((0,1,0)).cross(view).normalized()
cam.rotation_euler=Matrix((right,view.cross(right),view)).transposed().to_euler()
cam.rotation_euler.rotate_axis('Z',-.72)
bpy.context.view_layer.update()
coords=[cam.matrix_world.inverted()@Vector(v) for v in verts]
limits=[(min(v[i] for v in coords),max(v[i] for v in coords)) for i in range(2)]
cam.location+=cam.rotation_euler.to_matrix()@Vector(tuple((lo+hi)/2 for lo,hi in limits)+(0,))
cam.data.ortho_scale=max(hi-lo for lo,hi in limits)*1.08
scene.render.filepath=str(Path(__file__).with_name('preview.png'))
bpy.ops.render.render(write_still=True)
