"""Export a rigidly skinned COLLADA tool and small mirrored texture atlas."""
from math import pi, sin, cos
from xml.etree import ElementTree as ET
from json import dumps
from PIL import Image, ImageDraw
import numpy as np
from model import root, obj, gui, faces, verts, palette, weights as channels
from motion import pose, gauge

def node(parent, tag, text=None, **props):
    el=ET.SubElement(parent,tag,**{k:str(v) for k,v in props.items()})
    if text is not None:
        el.text=text
    return el

def source(parent, name, data, params, size=None, strings=False):
    width=size or len(params)
    assert len(data)%width==0
    el=node(parent,'source',id=name)
    node(el,'Name_array' if strings else 'float_array',' '.join(map(str,data)),id=name+'-array',count=len(data))
    access=node(node(el,'technique_common'),'accessor',source='#'+name+'-array',count=len(data)//width,stride=width)
    for p in params:
        node(access,'param',name=p,type='name' if strings else ('float4x4' if width==16 else 'float'))

def floats(a):
    return [f'{v:.7f}'.rstrip('0').rstrip('.') for v in np.asarray(a).flatten()]

doc=ET.Element('COLLADA',xmlns='http://www.collada.org/2005/11/COLLADASchema',version='1.4.1')
meta=node(doc,'asset')
for k in ['created','modified']:
    node(meta,k,'2026-12-12T00:00:00Z')
node(meta,'unit',meter='0.01',name='centimeter')
node(meta,'up_axis','Y_UP')
fx=node(node(doc,'library_effects'),'effect',id='fieldFX')
tech=node(node(fx,'profile_COMMON'),'technique',sid='common')
node(node(node(tech,'lambert'),'diffuse'),'color','1 1 1 1')
node(node(node(doc,'library_materials'),'material',id='field',name='field'),'instance_effect',url='#fieldFX')
mesh=node(node(node(doc,'library_geometries'),'geometry',id='clamp',name='clamp'),'mesh')
indices=[]
uvs={}
normals=[]
vs=np.array(verts)
for i,(ids,c) in enumerate(faces):
    a,b,d=vs[list(ids[:3])]
    normal=np.cross(b-a,d-a)
    assert np.linalg.norm(normal)>1e-10
    normals.append(normal/np.linalg.norm(normal))
    uv=[]
    for j in range(len(ids)):
        angle=2*pi*j/len(ids)
        point=((c%8+.5+.27*cos(angle))/8,(c//8+.5+.27*sin(angle))/4)
        uv.append(uvs.setdefault(point,len(uvs)))
    for j in range(1,len(ids)-1):
        for k in (0,j,j+1):
            indices.extend((ids[k],i,uv[k]))
source(mesh,'position',floats(vs),'XYZ')
source(mesh,'normal',floats(normals),'XYZ')
source(mesh,'texcoord',floats(list(uvs)),'ST')
node(node(mesh,'vertices',id='vertices'),'input',semantic='POSITION',source='#position')
ts=node(mesh,'triangles',material='field',count=len(indices)//9)
node(ts,'input',semantic='VERTEX',source='#vertices',offset=0)
node(ts,'input',semantic='NORMAL',source='#normal',offset=1)
node(ts,'input',semantic='TEXCOORD',source='#texcoord',offset=2,set=0)
node(ts,'p',' '.join(map(str,indices)))
print(len(verts),'vertices',len(indices)//9,'triangles')
# Joint names and neutral transform implement the built-in tool animation interface.
joints=['jnt_right_weapon','jnt_fertilizer', *pose(0), *gauge(0)]
identity=[int(i%5==0) for i in range(16)]
matrix=' '.join(map(str,identity))
skin=node(node(node(doc,'library_controllers'),'controller',id='rig'),'skin',source='#clamp')
node(skin,'bind_shape_matrix',matrix)
source(skin,'bones',joints,['JOINT'],strings=True)
source(skin,'inverse',identity*len(joints),['TRANSFORM'],16)
source(skin,'weights',[1],['WEIGHT'])
links=node(skin,'joints')
node(links,'input',semantic='JOINT',source='#bones')
node(links,'input',semantic='INV_BIND_MATRIX',source='#inverse')
weights=node(skin,'vertex_weights',count=len(verts))
node(weights,'input',semantic='JOINT',source='#bones',offset=0)
node(weights,'input',semantic='WEIGHT',source='#weights',offset=1)
node(weights,'vcount',('1 '*len(verts)).strip())
assert len(channels) == len(verts)
node(weights,'v',' '.join(f'{joints.index(j)} 0' for j in channels))
scene=node(node(doc,'library_visual_scenes'),'visual_scene',id='GravityTool',name='GravityTool')
parent=scene
for j in joints[:2]:
    parent=node(parent,'node',id=j,name=j,sid=j,type='JOINT')
    node(parent,'matrix',matrix,sid='matrix')
for j in joints[2:]:
    bone=node(parent,'node',id=j,name=j,sid=j,type='JOINT')
    node(bone,'matrix',matrix,sid='matrix')
inst=node(node(scene,'node',id='frame',name='frame'),'instance_controller',url='#rig')
node(inst,'skeleton','#'+joints[0])
node(node(node(inst,'bind_material'),'technique_common'),'instance_material',symbol='field',target='#field')
node(node(doc,'scene'),'instance_visual_scene',url='#GravityTool')
ET.indent(doc)
ET.ElementTree(doc).write(obj/'GravityTool.dae',encoding='utf-8',xml_declaration=True)

# Independent tracks let the dial keep filling as the jaws start vibrating.
def export_clip(name, motion, steps):
    clip=ET.Element('COLLADA',doc.attrib)
    clip.append(meta)
    animations=node(clip,'library_animations')
    skel=node(node(clip,'library_visual_scenes'),'visual_scene',id=name,name=name)
    frames=[motion(i/steps) for i in range(steps+1)]
    for j in frames[0]:
        bone=node(skel,'node',id=j,name=j,sid=j,type='JOINT')
        node(bone,'matrix',matrix,sid='matrix')
        anim=node(animations,'animation',id=j+'-anim',name=j)
        source(anim,j+'-time',floats(np.linspace(0,1,len(frames))),['TIME'])
        source(anim,j+'-pose',floats([frame[j] for frame in frames]),['TRANSFORM'],16)
        source(anim,j+'-blend',['LINEAR']*len(frames),['INTERPOLATION'],strings=True)
        sampler=node(anim,'sampler',id=j+'-sampler')
        for semantic,src in [('INPUT','time'),('OUTPUT','pose'),('INTERPOLATION','blend')]:
            node(sampler,'input',semantic=semantic,source='#'+j+'-'+src)
        node(anim,'channel',source='#'+j+'-sampler',target=j+'/matrix')
    node(node(clip,'scene'),'instance_visual_scene',url='#'+name)
    ET.indent(clip)
    ET.ElementTree(clip).write(obj/(name+'.dae'),encoding='utf-8',xml_declaration=True)


export_clip('Claws', pose, 30)
export_clip('Gauge', gauge, 12)

# Vertical symmetry avoids a dependence on the importer's UV convention.
for channel in ['dif','asg','nor']:
    im=Image.new('RGBA',(256,128))
    draw=ImageDraw.Draw(im)
    for i,(hexcolor,gloss,glow,reflect) in enumerate(palette):
        color={'dif':tuple(bytes.fromhex(hexcolor))+(255,),
               'asg':(0,gloss,glow,reflect),'nor':(128,128,255,255)}[channel]
        for y in (i//8,3-i//8):
            x=i%8
            draw.rectangle((32*x,32*y,32*x+31,32*y+31),fill=color)
    im.save(obj/('gravity_'+channel+'.tga'),compression='tga_rle')
prefix='$CONTENT_DATA/Objects/GravityTool/'
lod={'mesh':prefix+'GravityTool.dae',
     'subMeshList':[{'textureList':[prefix+'gravity_'+k+'.tga' for k in ('dif','asg','nor')],
                     'color':'ffffff','material':'DifAsgNor'}],
     'maxViewDistance':1000.0}
for suffix in ['_preview','']:
    if not suffix:
        lod['animationList']=[{'name':f'gravity_{name.lower()}_{view}', 'file':prefix+name+'.dae'}
                              for name in ('Claws','Gauge') for view in ('fp','tp')]
        lod['includes']=['POSITION','UV0','NORMAL','TANGENTS','BLEND_INDICES','BLEND_WEIGHTS']
    (obj/('GravityTool'+suffix+'.rend')).write_text(dumps({'lodList':[lod]},indent=2)+'\n')
