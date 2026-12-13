"""Procedural gravity manipulator. Tool space is X right, Y up and Z forward."""
from math import sin, cos, pi
from pathlib import Path

root = Path(__file__).resolve().parent.parent / "game-mod"
obj = root / "Objects/GravityTool"
gui = root / "Gui"

# Base color, gloss, glow, reflection
palette = [
    ("151c29", 44, 0, 20), ("344453", 88, 0, 58), ("647788", 120, 0, 75),
    ("b6cad2", 145, 0, 95), ("e6ebde", 82, 0, 32), ("e79028", 83, 0, 29),
    ("ffbc39", 90, 0, 35), ("b45b2f", 120, 0, 80), ("16d7ef", 100, 225, 38),
    ("a5faff", 100, 255, 32), ("0d5268", 130, 68, 80), ("272d35", 22, 0, 15),
    ("fe5c22", 82, 0, 36), ("963e1c", 54, 0, 42), ("728083", 56, 0, 42),
    ("f2ca72", 133, 0, 56)
]
verts, faces = [], []
center = .265
# All channels pivot in the attachment's local frame. Each vertex is
# rigidly weighted to one channel, including the sliding luminous details.
weights = []
channel = "jnt_fertilizer"
jaws = (pi/6, 5*pi/6, 3*pi/2)


def stack(pos, axis, section, layers, colors, spin=0):
    """Sweep a chamfered cross section through a sequence of scaled stations."""
    cx, cy, cz = pos
    u, v, w = axis
    start = len(verts)
    sides = len(section)
    for d, rx, ry in layers:
        for x, y in section:
            a, b = x * rx, y * ry
            a, b = a*cos(spin)-b*sin(spin), b*cos(spin)+a*sin(spin)
            weights.append(channel)
            verts.append(tuple(c + a*i + b*j + d*k for c,i,j,k in zip((cx,cy,cz),u,v,w)))
    def face(indices, c):
        faces.append((tuple(indices), c))
    face(range(start+sides-1,start-1,-1), colors[0])
    for n in range(len(layers)-1):
        for j in range(sides):
            a=start+n*sides+j
            b=start+n*sides+(j+1)%sides
            face((a,b,b+sides,a+sides), colors[n+1])
    end=start+(len(layers)-1)*sides
    face(range(end,end+sides), colors[-1])

Z=((1,0,0),(0,1,0),(0,0,1))
Y=((1,0,0),(0,0,-1),(0,1,0))
X=((0,1,0),(0,0,1),(1,0,0))
def drum(pos,r,l,c,bevel=.012,n=12,axis=Z,rim=None):
    t=min(r*.3,l*.3,bevel)
    ring=[(cos((i+.5)*2*pi/n),sin((i+.5)*2*pi/n)) for i in range(n)]
    h=l/2
    layers=[(-h,r-t,r-t),(-h+t,r,r),(h-t,r,r),(h,r-t,r-t)]
    stack(pos,axis,ring,layers,[c,rim if rim is not None else c,c,rim if rim is not None else c,c])
def box(pos,size,c,cut=.18,axis=Z,spin=0):
    a,b,h=[s/2 for s in size]
    t=min(a,b,h)*.18
    section=[(-1+cut,-1),(1-cut,-1),(1,-1+cut),(1,1-cut),
             (1-cut,1),(-1+cut,1),(-1,1-cut),(-1,-1+cut)]
    stack(pos,axis,section,[(-h,a-t,b-t),(-h+t,a,b),(h-t,a,b),(h,a-t,b-t)],[c]*5,spin)

# Double shell, winding stack and field lens.
for z,r,l,c in [
    (-.12,.227,.11,1),(.045,.279,.30,5),(.215,.292,.065,0),
    (.262,.25,.08,2),(.39,.206,.31,10),(.32,.225,.04,7),
    (.397,.225,.04,7),(.474,.225,.04,7),(.549,.273,.065,1),
    (.585,.285,.038,3),(.64,.277,.075,0),(.691,.248,.049,5),
    (.742,.197,.075,1),(.786,.16,.055,8),(.832,.135,.056,10),
    (.874,.103,.056,8),(.906,.074,.039,9)
]:
    drum((0,center,z),r,l,c,n=16)
for z in (.358,.435,.512):
    drum((0,center,z),.211,.032,8,.006,16)
# Rear instrument panel visible in first person.
for z,r,l,c in [(-.167,.204,.049,3),(-.193,.175,.03,0),(-.21,.107,.018,10),
                (-.222,.08,.016,8),(-.233,.044,.015,9)]:
    drum((0,center,z),r,l,c,n=16)
for i in range(12):
    angle=pi*i/6
    box((.14*cos(angle),center+.14*sin(angle),-.212),(.034,.022,.012),
        8 if i<9 else 2,spin=angle)
# Grip, battery heel, and guarded switch.
box((0,-.127,0),(.212,.246,.60),11,.28,Y)
for i in range(5):
    box((0,-.09-i*.061,0),(.233,.26,.029),1,.28,Y)
box((0,-.413,.038),(.30,.362,.117),5,.24,Y)
box((0,-.478,.038),(.32,.38,.066),0,.24,Y)
box((0,-.006,.159),(.127,.117,.097),12)
box((0,-.15,.182),(.056,.042,.173),2)
box((0,-.039,.263),(.056,.238,.044),2)
# Side badges, vent slots and retaining bolts.
for side in (-1,1):
    box((side*.261,center,.032),(.288,.229,.056),4,.26,X)
    for i in range(3):
        box((side*.293,center-.065+i*.065,.032),(.034,.136,.014),1,.15,X,.22)
    for y in (-.108,.108):
        drum((side*.292,center+y,.035),.018,.023,2,.003,6,X)
    box((side*.16,-.415,.038),(.044,.185,.023),8,.1,X)
box((0,center+.272,.065),(.17,.053,.209),1)
for i in range(3):
    box((0,center+.301,.002+i*.058),(.101,.016,.027),8 if i<2 else 9)
# Three articulated jaws. The two outboard forks frame the aiming point.
for index, angle in enumerate(jaws):
    channel = "gt_collar"
    c,s=cos(angle),sin(angle)
    def local(r,z,t=0):
        return (r*c-t*s,center+r*s+t*c,z)
    def rail(r1,z1,r2,z2,w,h,color,shift=0):
        dr,dz=r2-r1,z2-z1
        length=(dr*dr+dz*dz)**.5
        axis=((dz*c/length,dz*s/length,-dr/length),(-s,c,0),
              (dr*c/length,dr*s/length,dz/length))
        box(local((r1+r2)/2,(z1+z2)/2,shift),(h,w,length+.02),color,.2,axis)
    side=((c,s,0),(0,0,-1),(-s,c,0))
    rail(.225,.519,.406,.781,.186,.148,1)
    rail(.257,.516,.44,.75,.155,.109,5)
    channel = f"gt_jaw{index}"
    rail(.406,.774,.46,1.149,.133,.104,2)
    rail(.453,.786,.504,1.132,.156,.07,4)
    rail(.367,.858,.4,1.107,.087,.032,8)
    rail(.461,1.132,.276,1.399,.15,.106,5)
    rail(.422,1.115,.23,1.395,.126,.036,0)
    rail(.285,1.339,.227,1.423,.157,.128,1)
    rail(.229,1.317,.17,1.398,.131,.044,8)
    rail(.214,1.349,.18,1.393,.115,.033,9)
    for radius,z,r in [(.404,.771,.112),(.46,1.135,.088)]:
        drum(local(radius,z),r,.204,0,.01,10,side)
        for sign in (-1,1):
            drum(local(radius,z,sign*.105),r*.72,.018,3,.005,10,side)
            drum(local(radius,z,sign*.118),r*.41,.019,1,.004,6,side)
    for i in range(3):
        rail(.472+.006*i,.916+.041*i,.475+.006*i,.93+.041*i,.132,.044,1)

    # An illuminated inlay rises through the dark hinge cap and spine.
    channel = f"gt_lamp{index}"
    for sign in (-1,1):
        drum(local(.46,1.135,sign*.118),.033,.016,9,.004,10,side)
    rail(.491,.865,.519,1.084,.072,.016,9)
    rail(.432,1.191,.327,1.335,.087,.018,8)

# Reveal a second set of ticks and a bright bezel as the field energizes.
channel = "gt_gauge"
for i in range(12):
    angle=pi*(i+.5)/6
    box((.14*cos(angle),center+.14*sin(angle),-.187),(.037,.017,.012),
        9,spin=angle)
drum((0,center,-.178),.111,.007,8,.002,24)
channel = "gt_coil"
for z in (.358,.435,.512):
    drum((0,center,z),.197,.030,8,.004,20)
