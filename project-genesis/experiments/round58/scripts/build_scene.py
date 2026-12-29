import bpy, bmesh, math, sys, json, os, time
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view
argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
def arg(k,d=None):
    return argv[argv.index(k)+1] if k in argv else d
OUT=arg('--out','renders/drafts/scene_test.png'); PROJ=arg('--projection','report/scene_projection.json')
ANG=float(arg('--door-angle','80')); SIDE=int(arg('--side','-1')); COLOR=arg('--color','green')
CAMPRESET=arg('--camera','default'); SAMPLES=int(arg('--samples','32')); W=int(arg('--width','1280')); H=int(arg('--height','720'))
CAMPOS=arg('--cam-pos'); CAMTGT=arg('--cam-target'); LENS=arg('--lens')
STATURE=float(arg('--stature','1.72')); STANCE=float(arg('--stance','1.0'))
FIG=arg('--figure','1') not in ('0','false','no'); RENDER=arg('--no-render','0') not in ('1','true','yes')
HANDLE_Z=float(arg('--handle-z','0.95'))
E=-SIDE  # environment mirror: back wall / lamps / signs live on E side so camera always sees the garage
for d in (os.path.dirname(OUT),os.path.dirname(PROJ)):
    if d: os.makedirs(d,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True); sc=bpy.context.scene
sc.render.engine='CYCLES'; sc.cycles.device='CPU'; sc.cycles.samples=SAMPLES; sc.cycles.use_denoising=True
sc.cycles.max_bounces=6; sc.cycles.transmission_bounces=6; sc.cycles.transparent_max_bounces=8; sc.cycles.glossy_bounces=4
sc.render.resolution_x=W; sc.render.resolution_y=H; sc.render.resolution_percentage=100; sc.render.image_settings.file_format='PNG'
sc.render.filepath=os.path.abspath(OUT); sc.render.film_transparent=False
try: sc.cycles.seed=5801; sc.cycles.use_animated_seed=False
except Exception: pass
try: sc.view_settings.view_transform='AgX'; sc.view_settings.look='AgX - Medium High Contrast'
except Exception: pass
sc.view_settings.exposure=0.12
# ---------------- materials ----------------
def srgb(h):
    h=h.lstrip('#'); c=[int(h[i:i+2],16)/255 for i in (0,2,4)]; return tuple((x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for x in c)
def setin(b,names,v):
    for n in names:
        if n in b.inputs:
            try: b.inputs[n].default_value=v; return
            except Exception: pass
def mat(name,hexcol,metallic=0.0,rough=0.5,coat=0.0,coatr=0.08,trans=0.0,ior=1.45,emission=None,emstr=0.0,alpha=1.0):
    m=bpy.data.materials.new(name); m.use_nodes=True; b=m.node_tree.nodes.get('Principled BSDF'); col=srgb(hexcol)
    setin(b,['Base Color'],(*col,1)); setin(b,['Metallic'],metallic); setin(b,['Roughness'],rough)
    setin(b,['Coat Weight','Clearcoat'],coat); setin(b,['Coat Roughness','Clearcoat Roughness'],coatr)
    setin(b,['Transmission Weight','Transmission'],trans); setin(b,['IOR'],ior); setin(b,['Alpha'],alpha)
    if emission: setin(b,['Emission Color','Emission'],(*srgb(emission),1)); setin(b,['Emission Strength'],emstr)
    return m
def texmat(name,base,rough=.55,scale=7.0,detail=4.0,bump=.12,bump_scale=22.0,contrast=1.35,metallic=0.0):
    m=bpy.data.materials.new(name); m.use_nodes=True; nt=m.node_tree; b=nt.nodes.get('Principled BSDF'); basec=srgb(base)
    tc=nt.nodes.new('ShaderNodeTexCoord'); nz=nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value=scale; nz.inputs['Detail'].default_value=detail; nz.inputs['Roughness'].default_value=.62
    nt.links.new(tc.outputs['Object'],nz.inputs['Vector'])
    ramp=nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position=.34; ramp.color_ramp.elements[0].color=(*[c*.62 for c in basec],1); ramp.color_ramp.elements[1].position=.70; ramp.color_ramp.elements[1].color=(*[min(1,c*contrast) for c in basec],1)
    nt.links.new(nz.outputs['Fac'],ramp.inputs['Fac']); nt.links.new(ramp.outputs['Color'],b.inputs['Base Color'])
    setin(b,['Roughness'],rough); setin(b,['Metallic'],metallic)
    if bump:
        nz2=nt.nodes.new('ShaderNodeTexNoise'); nz2.inputs['Scale'].default_value=bump_scale; nz2.inputs['Detail'].default_value=2.0; nt.links.new(tc.outputs['Object'],nz2.inputs['Vector'])
        bp=nt.nodes.new('ShaderNodeBump'); bp.inputs['Strength'].default_value=bump; bp.inputs['Distance'].default_value=.06; nt.links.new(nz2.outputs['Fac'],bp.inputs['Height']); nt.links.new(bp.outputs['Normal'],b.inputs['Normal'])
    return m
paint_colors={'green':'#0e5a39','blue':'#123b86','red':'#7f211f'}
M_PAINT=mat('CarPaint',paint_colors.get(COLOR,paint_colors['green']),metallic=.66,rough=.31,coat=.78,coatr=.12)
M_PAINT_DK=mat('CarPaintDark',paint_colors.get(COLOR,paint_colors['green']),metallic=.55,rough=.32,coat=.45,coatr=.12)
M_GLASS=mat('Glass', '#0b2226',metallic=0,rough=.035,trans=.30,ior=1.48,coat=.75,coatr=.025)
M_GLASS_DK=mat('GlassDark','#0b2024',metallic=0,rough=.06,trans=.28,ior=1.48,coat=.4,coatr=.04)
M_INNER=mat('InnerDark','#131416',metallic=0,rough=.82)
M_LEATHER=mat('LeatherDark','#1e1512',metallic=0,rough=.66)
M_WHEEL=mat('WheelLeather','#43291a',metallic=0,rough=.38,coat=.35,coatr=.16)
M_SEAT=mat('SeatCognac','#6a3d25',metallic=0,rough=.56,coat=.12,coatr=.25)
M_SEAT_DK=mat('SeatCognacDark','#3a2117',metallic=0,rough=.62,coat=.1)
M_DASH=mat('Dash','#121518',metallic=.08,rough=.46)
M_BLACK=mat('GlossBlack','#0a0c0d',metallic=.15,rough=.18,coat=.6,coatr=.05)
M_RUBBER=mat('Rubber','#08090a',metallic=0,rough=.88)
M_SILVER=mat('Silver','#c9d2d6',metallic=.85,rough=.22)
M_CHROME=mat('Chrome','#e6edf0',metallic=1,rough=.055)
M_TIRE=mat('Tire','#070708',metallic=0,rough=.9)
M_DARKMETAL=mat('DarkMetal','#15191b',metallic=.55,rough=.38)
M_SCREEN=mat('Screen','#12343a',metallic=0,rough=.14,emission='#4cc4ce',emstr=1.6)
M_LAMP=mat('LampWarm','#ffe9c2',metallic=0,rough=.35,emission='#ffe2b5',emstr=13)
M_LAMPCOOL=mat('LampCool','#e8f3ff',metallic=0,rough=.35,emission='#e6f1ff',emstr=10)
M_HEAD=mat('HeadLED','#eaf2ff',metallic=0,rough=.22,emission='#e8f2ff',emstr=7)
M_AMBER=mat('Amber','#ff9a3a',metallic=0,rough=.3,emission='#ff8a20',emstr=2.2)
M_TAIL=mat('TailLED','#e03524',metallic=0,rough=.28,emission='#ff2a16',emstr=2.4)
M_YELLOW=mat('BayPaint','#c9a737',metallic=0,rough=.55)
M_CONC=texmat('Concrete','#3c4143',rough=.68,scale=5.5,bump=.16)
M_CONC2=texmat('Concrete2','#4b5052',rough=.74,scale=4.0,bump=.2)
M_FLOOR=texmat('ConcreteFloor','#282c2e',rough=.34,scale=3.2,detail=5,bump=.10,bump_scale=48,contrast=1.5)
M_DADO=mat('DadoPaint','#1c2b2b',metallic=0,rough=.6)
M_RED=mat('FireRed','#8e2a22',metallic=.1,rough=.5)
M_SIGN=mat('SignPaint','#cfc0a0',metallic=0,rough=.55,emission='#cfc0a0',emstr=.10)
M_SIGNY=mat('SignYellow','#e0b43c',metallic=0,rough=.5,emission='#e0b43c',emstr=.12)
M_CAL=mat('Caliper','#b33822',metallic=.3,rough=.4)
M_ROTOR=mat('Rotor','#8b8f90',metallic=.85,rough=.34)
# ---------------- helpers ----------------
def link(obj):
    bpy.context.collection.objects.link(obj); return obj
def smooth(obj):
    for p in obj.data.polygons: p.use_smooth=True
def apply_mod(obj,md):
    bpy.context.view_layer.objects.active=obj; obj.select_set(True); bpy.ops.object.modifier_apply(modifier=md.name); obj.select_set(False)
def bevel(obj,w=.02,seg=2,angle=.5):
    md=obj.modifiers.new('Bevel','BEVEL'); md.width=w; md.segments=seg; md.limit_method='ANGLE'; md.angle_limit=angle; apply_mod(obj,md); smooth(obj); return obj
def box(name,size,loc,material,rot=(0,0,0),bv=0.0,seg=2):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc,rotation=rot); o=bpy.context.object; o.name=name; o.dimensions=size; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True); o.data.materials.append(material)
    if bv>0: bevel(o,bv,seg)
    return o
def cyl(name,r,depth,loc,material,rot=(0,0,0),verts=48,bv=0.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts,radius=r,depth=depth,location=loc,rotation=rot); o=bpy.context.object; o.name=name; o.data.materials.append(material)
    if bv>0: bevel(o,bv,2)
    smooth(o); return o
def sphere(name,r,loc,material,scale=(1,1,1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=r,location=loc); o=bpy.context.object; o.name=name; o.scale=scale; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True); o.data.materials.append(material); smooth(o); return o
def torus(name,r,tube,loc,material,rot=(0,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=r,minor_radius=tube,major_segments=48,minor_segments=12,location=loc,rotation=rot); o=bpy.context.object; o.name=name; o.data.materials.append(material); smooth(o); return o
def rod(name,a,b,r,material,verts=20):
    a=Vector(a); b=Vector(b); v=b-a; o=cyl(name,r,v.length,(a+b)/2,material,verts=verts); o.rotation_euler=v.to_track_quat('Z','Y').to_euler(); return o
def loft(name,stations,material,n=48,p=3.0,cap=True):
    verts=[]; faces=[]
    for (x,w,zt,zb) in stations:
        zc=(zt+zb)/2; hh=(zt-zb)/2
        for k in range(n):
            a=2*math.pi*k/n; ca,sa=math.cos(a),math.sin(a); y=math.copysign(abs(ca)**(2/p),ca)*w; z=zc+math.copysign(abs(sa)**(2/p),sa)*hh; verts.append((x,y,z))
    for i in range(len(stations)-1):
        for k in range(n):
            a=i*n+k; b=i*n+(k+1)%n; c=(i+1)*n+(k+1)%n; d=(i+1)*n+k; faces.append((a,b,c,d))
    if cap:
        c0=len(verts); verts.append((stations[0][0],0,(stations[0][2]+stations[0][3])/2)); c1=len(verts); verts.append((stations[-1][0],0,(stations[-1][2]+stations[-1][3])/2))
        for k in range(n):
            faces.append((c0,(k+1)%n,k)); faces.append((c1,(len(stations)-1)*n+k,(len(stations)-1)*n+(k+1)%n))
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update(); bm=bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm,faces=bm.faces); bm.to_mesh(me); bm.free(); o=link(bpy.data.objects.new(name,me)); o.data.materials.append(material); smooth(o); return o
def boolean(obj,cutter,op='DIFFERENCE'):
    md=obj.modifiers.new('Cut','BOOLEAN'); md.operation=op; md.solver='EXACT'; md.object=cutter; apply_mod(obj,md); bpy.data.objects.remove(cutter,do_unlink=True); return obj
def look_at(obj,target):
    d=Vector(target)-obj.location; obj.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
def panel(name,pts,material,thick=0.0,normal=(0,1,0),smooth_shade=False):
    pts=[tuple(p) for p in pts]; n=len(pts)
    verts=list(pts); faces=[tuple(range(n))]
    if thick:
        nv=Vector(normal).normalized()*thick; verts += [tuple(Vector(p)+nv) for p in pts]; faces += [tuple(range(n,2*n))[::-1]] + [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update(); bm=bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm,faces=bm.faces); bm.to_mesh(me); bm.free(); o=link(bpy.data.objects.new(name,me)); o.data.materials.append(material)
    if smooth_shade: smooth(o)
    return o
def glass_grid(name,rows,material,us=6,vs=8):
    # rows: [bottom_left, bottom_right, top_left, top_right] as 3D endpoints; billowed surface
    bl,br,tl,tr=[Vector(p) for p in rows]; verts=[]; faces=[]
    for j in range(vs+1):
        v=j/vs
        for i in range(us+1):
            u=i/us; p=bl.lerp(br,u).lerp(tl.lerp(tr,u),v)
            p.y += (0.055 if p.y>0 else -0.055)*math.sin(math.pi*u)*math.sin(math.pi*v)
            p.z += .018*math.sin(math.pi*u)*math.sin(math.pi*v)
            verts.append(tuple(p))
    for j in range(vs):
        for i in range(us):
            a=j*(us+1)+i; b=a+1; c=a+us+2; d=a+us+1; faces.append((a,b,c,d))
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update(); bm=bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm,faces=bm.faces); bm.to_mesh(me); bm.free(); o=link(bpy.data.objects.new(name,me)); o.data.materials.append(material); smooth(o); return o
def text_obj(name,body,loc,size,material,rot=(0,0,0),extrude=.008,align='CENTER'):
    cu=bpy.data.curves.new(name,'FONT'); cu.body=body; cu.size=size; cu.align_x=align; cu.align_y='CENTER'; cu.extrude=extrude; cu.resolution_u=4
    o=link(bpy.data.objects.new(name,cu)); o.location=loc; o.rotation_euler=(math.pi/2,0,0 if E>0 else math.pi); o.data.materials.append(material)
    return o
# ---------------- garage ----------------
box('Floor',(40,40,0.10),(0,0,-0.05),M_FLOOR)
for x in (-5.2,-2.6,0,2.6,5.2): box('FloorSeamX'+str(x),(.022,22,.008),(x,E*.4,.006),M_DARKMETAL)
for y in (-6,-3,0,3,6): box('FloorSeamY'+str(y),(22,.022,.008),(0,E*y,.006),M_DARKMETAL)
# back wall (camera-facing side lives on E side)
box('BackWall',(24,.25,4.4),(0,E*4.6,2.2),M_CONC2)
box('WallDado',(24,.05,1.02),(0,E*4.45,.51),M_DADO)
for x in (-6,-3.5,-1,1.5,4,6.5): box('WallPanel'+str(x),(.04,.065,3.3),(x,E*4.44,2.35),M_CONC)
for z in (1.06,2.35,3.35): box('WallSeamZ'+str(z),(24,.05,.045),(0,E*4.43,z),M_DARKMETAL)
box('WallStripe',(24,.055,.055),(0,E*4.42,1.09),M_YELLOW)
box('LeftWall',(.25,16,4.4),(-7.2,E*1.0,2.2),M_CONC)
box('Ceil',(22,18,.16),(0,E*.5,3.55),M_CONC)
for y in (-4.4,-2.4,-.4,1.6,3.6): box('BeamY'+str(y),(16,.16,.20),(0,E*y,3.35),M_DARKMETAL)
for x in (-4.5,-1.0,2.5,6.0): box('BeamX'+str(x),(.18,13,.17),(x,E*.8,3.31),M_DARKMETAL)
for z in (3.16,3.24): rod('Pipe'+str(z),(-7.0,E*3.9,z),(7.0,E*3.9,z),.055,M_DARKMETAL)
# ventilation duct along back ceiling
cyl('Duct',.16,8.5,(-3.6,E*3.95,3.02),M_DARKMETAL,rot=(0,math.pi/2,0),verts=28)
for x in (-6,-4.5,-3,-1.5): torus('DuctBand'+str(x),.168,.028,(x,E*3.95,3.02),M_SILVER,rot=(0,math.pi/2,0))
# pillars (kept off-centre)
for (px,py) in [(-6.4,E*3.10),(7.6,E*3.20),(-8.2,E*3.6)]:
    box('Pillar'+str(px)+str(py),(.62,.62,3.3),(px,py,1.65),M_CONC2,bv=.035)
    for z in (.55,1.15,1.75,2.35): box('Haz'+str(px)+str(z),(.665,.665,.20),(px,py,z),M_YELLOW)
    box('PillarBand'+str(px),(.64,.64,.14),(px,py,1.45),M_BLACK)
# ceiling lamp fixtures + practicals
for i,x in enumerate((-2.4,.9,4.0)):
    box('LampHousing'+str(i),(1.7,.26,.07),(x,E*.55,3.40),M_DARKMETAL)
    box('LampPanel'+str(i),(1.45,.16,.025),(x,E*.55,3.35),M_LAMPCOOL)
# hanging practical lamp over far bay
rod('HangRodA',(-2.3,E*3.0,3.45),(-2.3,E*3.0,2.86),.018,M_DARKMETAL); rod('HangRodB',(-1.3,E*3.0,3.45),(-1.3,E*3.0,2.86),.018,M_DARKMETAL)
box('HangLamp',(1.25,.20,.09),(-1.8,E*3.0,2.80),M_DARKMETAL,bv=.025)
box('HangLampPanel',(1.05,.12,.03),(-1.8,E*3.0,2.748),M_LAMP)
# parking bay lines / wheel stop
for x in (-2.85,1.05,4.95): box('BayLine'+str(x),(.075,5.8,.012),(x,E*1.35,.012),M_YELLOW)
for y in (.95,2.15): box('BayLineCross'+str(y),(8.4,.055,.012),(1.25,E*y,.012),M_YELLOW)
box('WheelStop',(.22,1.5,.13),(-2.9,E*.05,.065),M_CONC,bv=.03)
box('WheelStopBand',(.23,1.15,.035),(-2.9,E*.05,.10),M_YELLOW,bv=.01)
# wall sign P2 / LEVEL 2
text_obj('SignP2','P2',(0.65,E*4.44,2.30),.74,M_SIGN,rot=(E*math.pi/2,0,0))
text_obj('SignLevel','LEVEL 2',(0.65,E*4.435,1.88),.19,M_SIGN,rot=(E*math.pi/2,0,0))
text_obj('SignSection','SECTION B  ·  EXIT  →',(0.65,E*4.435,1.70),.095,M_SIGNY,rot=(E*math.pi/2,0,0))
# wall lightbox vertical + fire cabinet + bollards
box('WallLightBar',(.06,.05,.72),(-1.75,E*4.40,2.1),M_LAMP,bv=.012)
box('WallLightBar2',(.06,.05,.72),(3.4,E*4.40,2.1),M_LAMP,bv=.012)
box('FireCab',(.38,.12,.62),(-5.2,E*4.37,1.35),M_RED,bv=.025)
box('FireCabFace',(.30,.03,.50),(-5.2,E*4.30,1.35),M_DARKMETAL,bv=.015)
for bx in (-3.2,2.2):
    cyl('Bollard'+str(bx),.075,.78,(bx,E*2.25,.39),M_YELLOW,verts=24,bv=.02)
    for z in (.25,.58): cyl('BollardBand'+str(bx)+str(z),.079,.055,(bx,E*2.25,z),M_BLACK,verts=24)
# ---------------- car body ----------------
stations=[(-2.36,.58,.78,.51),(-2.33,.80,.90,.40),(-2.20,.90,.94,.32),(-1.95,.925,.955,.28),(-1.55,.93,.96,.27),(-.95,.93,.96,.26),(-.30,.93,.965,.26),(.40,.93,.965,.26),(.95,.93,.955,.26),(1.40,.925,.945,.26),(1.75,.915,.925,.27),(2.05,.895,.895,.29),(2.23,.85,.85,.32),(2.34,.70,.78,.40),(2.36,.58,.70,.48)]
body=loft('Body',stations,M_PAINT,n=72,p=4.6)
# wheel arch cuts + open-door pocket
for wx in (-1.47,1.45):
    cut=cyl('ArchCut',.405,2.5,(wx,0,.355),M_BLACK,rot=(math.pi/2,0,0),verts=56); boolean(body,cut)
cutter=box('DoorCut',(.91,.92,.68),(.405,SIDE*.88,.64),M_BLACK); boolean(body,cutter)
bevel(body,.022,2)
for wx in (-1.47,1.45):
    for sy in (-1,1): cyl('WheelWell',.405,.12,(wx,sy*.84,.355),M_BLACK,rot=(math.pi/2,0,0),verts=48)
# roof panel
roofst=[(-1.045,.61,1.41,1.365),(-.96,.69,1.438,1.385),(-.75,.765,1.46,1.405),(-.40,.79,1.475,1.41),(-.05,.785,1.478,1.412),(.20,.745,1.468,1.408),(.36,.68,1.445,1.394)]
roof=loft('Roof',roofst,M_PAINT,n=56,p=3.8); bevel(roof,.024,2)
# pillars
for sy in (-1,1):
    rod('APillar',(.94,sy*.82,.985),(.36,sy*.675,1.435),.040,M_PAINT)
    rod('BPillar',(-.08,sy*.845,.985),(-.08,sy*.705,1.442),.036,M_BLACK)
    rod('C-PillarEdge',(-1.34,sy*.85,.995),(-.86,sy*.71,1.425),.048,M_PAINT)
    rod('RoofRail',(.36,sy*.675,1.432),(-1.00,sy*.675,1.415),.018,M_CHROME)
    if sy==SIDE: rod('BeltTrimRear',(-1.55,sy*.86,1.005),(-.105,sy*.86,1.005),.014,M_CHROME)
    else: rod('BeltTrim',(-1.55,sy*.86,1.005),(.94,sy*.86,1.005),.014,M_CHROME)
    # C-pillar sail panel between side glass and rear glass
    panel('CPillarPanel'+str(sy),[(-.86,sy*.715,1.425),(-1.02,sy*.66,1.42),(-1.62,sy*.815,.985),(-1.34,sy*.848,.99)],M_PAINT,thick=.035,normal=(0,sy,0))
# windshield / rear glass
glass_grid('Windshield',[(.945,-.79,.985),(.945,.79,.985),(.365,-.675,1.428),(.365,.675,1.428)],M_GLASS)
glass_grid('RearGlass',[(-1.625,-.80,.985),(-1.625,.80,.985),(-1.025,-.655,1.418),(-1.025,.655,1.418)],M_GLASS_DK)
# cowl + wipers
box('Cowl',( .07,1.58,.035),(.965,0,.992),M_BLACK,bv=.012)
for sy in (-1,1):
    rod('WiperArm'+str(sy),(.985,sy*.46,1.006),(.90,sy*.24,1.032),.008,M_BLACK)
    rod('WiperBlade'+str(sy),(.90,sy*.24,1.032),(.875,sy*.02,1.036),.007,M_BLACK)
# side glass
fs=-SIDE
glass_grid('FarFrontGlass',[(.885,fs*.84,.992),(-.10,fs*.845,.992),(.86,fs*.795,1.07),(.36,fs*.675,1.42)],M_GLASS_DK,us=5,vs=6)
# fix lower edge: build as panel for exact shape instead of grid for front far
bpy.data.objects.remove(bpy.data.objects.get('FarFrontGlass'),do_unlink=True)
panel('FarFrontGlass',[(.86,fs*.842,.995),(-.12,fs*.845,.995),(-.12,fs*.712,1.425),(.36,fs*.682,1.425),(.86,fs*.80,1.075)],M_GLASS_DK)
for sy in (-1,1):
    panel('RearSideGlass'+str(sy),[(-.105,sy*.842,.995),(-1.335,sy*.848,.995),(-.865,sy*.715,1.42),(-.105,sy*.708,1.425)],M_GLASS_DK)
# hood / fender crease lines, cowl trim, door seams on far side
for sy in (-1,1):
    if sy==SIDE:
        rod('ShoulderCreaseRear',(-2.12,sy*.913,.84),(-.12,sy*.918,.84),.011,M_PAINT_DK)
        rod('ShoulderCreaseFront',(.885,sy*.918,.84),(1.95,sy*.918,.835),.011,M_PAINT_DK)
    else: rod('ShoulderCrease'+str(sy),(-2.12,sy*.913,.84),(1.95,sy*.918,.835),.011,M_PAINT_DK)
    box('SideSkirt'+str(sy),(2.15,.075,.085),(.0,sy*.895,.325),M_DARKMETAL,bv=.022)
    box('RearDoorSeam'+str(sy),(.016,.016,.42),(-1.02,sy*.929,.77),M_BLACK,bv=.003)
    box('FrontDoorSeamFar'+str(sy),(.016,.016,.42),(-.08,sy*.929,.77),M_BLACK,bv=.003) if sy!=SIDE else None
    box('HoodShut'+str(sy),(.016,1.38,.014),(1.91,sy*.38,.902),M_BLACK,bv=.003) if False else None
# hood shut lines: two gentle creases on hood
# clean hood surface (no raised rods)
# trunk shut line
box('TrunkShut',( .014,1.48,.014),(-1.93,0,.958),M_BLACK,bv=.003)
# front fascia: slim LED headlamps + light bar + lower intake
for sy in (-1,1):
    box('HeadHousing'+str(sy),(.072,.40,.082),(2.285,sy*.55,.805),M_BLACK,bv=.03,seg=3,rot=(0,.18,0))
    box('HeadDRL'+str(sy),(.015,.32,.019),(2.320,sy*.55,.822),M_HEAD,bv=.006,rot=(0,.18,0))
    sphere('HeadProjector'+str(sy),.021,(2.326,sy*.59,.795),M_HEAD,scale=(.35,1.0,1.0))
box('FrontBadge',(.018,.13,.045),(2.366,0,.72),M_CHROME,bv=.01)
box('LowerIntake',(.035,.88,.13),(2.34,0,.435),M_BLACK,bv=.028)
for z in (.398,.435,.472): box('IntakeSlat'+str(z),(.026,.82,.016),(2.364,0,z),M_DARKMETAL,bv=.005)
box('FrontLip',(.13,1.54,.045),(2.34,0,.337),M_BLACK,bv=.018)
box('SplitterEdge',(.055,1.44,.018),(2.415,0,.307),M_DARKMETAL,bv=.008)
box('Plate',(.022,.34,.09),(2.377,0,.575),M_SIGN,bv=.011)
for i,yy in enumerate((-.10,-.033,.04,.11)): box('PlateChar'+str(i),(.008,.036,.048),(2.391,yy,.575),M_BLACK,bv=.005)
# rear fascia
for sy in (-1,1):
    box('TailHousing'+str(sy),(.07,.48,.11),(-2.31,sy*.56,.86),M_BLACK,bv=.03)
    box('TailLED'+str(sy),(.028,.40,.032),(-2.35,sy*.56,.885),M_TAIL,bv=.012)
box('TailBar',(.02,1.16,.022),(-2.365,0,.885),M_TAIL,bv=.008)
box('RearDiffuser',(.12,1.50,.16),(-2.33,0,.40),M_BLACK,bv=.03)
for sy in (-1,1):
    box('Exhaust'+str(sy),(.06,.18,.08),(-2.36,sy*.55,.35),M_SILVER,bv=.018)
    box('RearReflector'+str(sy),(.025,.22,.028),(-2.36,sy*.62,.56),M_TAIL,bv=.008)
# mirrors: far side fixed; near side parented to open door
for sy in (-1,1):
    if sy==SIDE: continue
    box('MirrorArmFar',(.07,.15,.03),(.88,sy*.95,1.025),M_BLACK,bv=.014)
    box('MirrorHousingFar',(.13,.16,.08),(.87,sy*1.015,1.075),M_PAINT,bv=.035,seg=3)
    box('MirrorGlassFar',(.012,.12,.055),(.80,sy*1.015,1.075),M_GLASS_DK,bv=.01)
# door handles on closed doors (far front + both rear)
def fixed_handle(name,sy,x):
    y=sy*.90
    box(name+'Recess',(.27,.03,.075),(x,y,.945),M_BLACK,bv=.02)
    rod(name+'Bar',(x-.11,y+sy*.035,.945),(x+.11,y+sy*.035,.945),.020,M_CHROME)
    for dx in (-.115,.115): box(name+'Cap'+str(dx),(.032,.035,.05),(x+dx,y+sy*.04,.945),M_SILVER,bv=.008)
fixed_handle('HandleFarFront',-SIDE,-.08)
for sy in (-1,1): fixed_handle('HandleRear'+str(sy),sy,-1.54)
# wheels
for wx in (-1.47,1.45):
    for sy in (-1,1):
        y=sy*.815
        cyl('Tire',.345,.245,(wx,y,.345),M_TIRE,rot=(math.pi/2,0,0),verts=64,bv=.042)
        torus('TireShoulder',.323,.018,(wx,sy*.928,.345),M_TIRE,rot=(math.pi/2,0,0))
        cyl('RimBarrel',.24,.03,(wx,sy*.934,.345),M_DARKMETAL,rot=(math.pi/2,0,0),verts=48)
        torus('RimLip',.246,.012,(wx,sy*.948,.345),M_SILVER,rot=(math.pi/2,0,0))
        cyl('Hub',.060,.045,(wx,sy*.948,.345),M_SILVER,rot=(math.pi/2,0,0),verts=32,bv=.008)
        for k in range(5):
            a=2*math.pi*k/5+.26
            for da in (-.075,.075):
                p1=(wx+.055*math.cos(a+da*.5),sy*.949,.345+.055*math.sin(a+da*.5)); p2=(wx+.238*math.cos(a+da),sy*.945,.345+.238*math.sin(a+da))
                rod('Spoke',p1,p2,.0135 if da<0 else .011,M_SILVER)
        cyl('BrakeRotor',.19,.018,(wx,sy*.918,.345),M_ROTOR,rot=(math.pi/2,0,0),verts=40)
        box('Caliper',(.09,.055,.15),(wx+.115,sy*.912,.345+.09),M_CAL,bv=.022,rot=(0,.35,0))
# ---------------- interior ----------------
box('CabinFloor',(2.05,1.48,.06),(-.25,0,.40),M_INNER)
box('TransTunnel',(.95,.24,.22),(-.12,0,.56),M_INNER,bv=.07)
# front seats (both): dark bolsters + cognac inserts
for sy in (-1,1):
    yy=sy*.39
    box('SeatBase'+str(sy),(.52,.48,.14),(.10,yy,.62),M_SEAT_DK,bv=.06,seg=3)
    box('SeatInsertBase'+str(sy),(.38,.28,.045),(.12,yy,.70),M_SEAT,bv=.035,seg=3)
    for off in (-1,1): box('SeatBolsterF'+str(sy)+str(off),(.46,.075,.16),(.10,yy+off*.215,.68),M_SEAT_DK,bv=.055,seg=3,rot=(off*.15,0,0))
    box('SeatBack'+str(sy),(.16,.48,.68),(-.10,yy,.96),M_SEAT_DK,rot=(0,-.16,0),bv=.065,seg=3)
    box('SeatInsertBack'+str(sy),(.04,.30,.52),(-.015,yy,.98),M_SEAT,rot=(0,-.16,0),bv=.028,seg=3)
    for off in (-1,1): box('SeatBolsterB'+str(sy)+str(off),(.17,.085,.62),(-.075,yy+off*.22,.96),M_SEAT_DK,rot=(off*.14,-.16,0),bv=.055,seg=3)
    box('Headrest'+str(sy),(.14,.28,.20),(-.22,yy,1.30),M_SEAT,bv=.055,seg=3)
    for zz in (.80,.95,1.10): box('SeatStitch'+str(sy)+str(zz),(.012,.26,.008),(-.045,yy,zz),M_SEAT_DK,bv=.002)
# rear bench
box('RearBench',(.56,1.32,.15),(-.80,0,.62),M_SEAT_DK,bv=.06,seg=3)
box('RearBenchInsert',(.40,1.08,.045),(-.79,0,.70),M_SEAT,bv=.03,seg=3)
box('RearBack',(.16,1.32,.64),(-1.00,0,.96),M_SEAT_DK,rot=(0,-.14,0),bv=.06,seg=3)
box('RearBackInsert',(.04,.98,.44),(-.93,0,.99),M_SEAT,rot=(0,-.14,0),bv=.025,seg=3)
for sy in (-1,1): box('RearHeadrest'+str(sy),(.12,.26,.18),(-1.04,sy*.38,1.29),M_SEAT,bv=.05,seg=3)
# headliner, far door cards, window backing around cabin
box('Headliner',(1.34,1.34,.035),(-.33,0,1.405),M_INNER,bv=.02)
box('FarRearDoorCard',(1.15,.05,.48),(-.62,-SIDE*.845,.78),M_LEATHER,bv=.025)
box('NearRearDoorCard',(.98,.05,.48),(-.62,SIDE*.845,.78),M_LEATHER,bv=.025)
box('FarDashEnd',(.50,.05,.60),(.58,-SIDE*.845,.82),M_DASH,bv=.02)
box('RearBulk',(.10,1.42,.72),(-1.22,0,.92),M_INNER,bv=.025)
box('ParcelShelf',(.45,1.36,.05),(-1.43,0,1.04),M_INNER,bv=.02)
# dashboard, cluster, center screen
box('Dash',(.36,1.50,.26),(.68,0,.88),M_DASH,bv=.055,seg=3)
box('DashTop',(.48,1.38,.065),(.71,0,1.005),M_DASH,bv=.03,seg=3)
box('DashTrim',(.025,1.28,.035),(.515,0,.955),M_CHROME,bv=.012)
box('CenterScreen',(.025,.44,.20),(.505,0,.93),M_SCREEN,bv=.012)
box('Cluster',(.035,.34,.13),(.555,SIDE*.39,1.00),M_SCREEN,bv=.015,rot=(0,.12,0))
box('Console',(.62,.24,.20),(.10,0,.60),M_DASH,bv=.045,seg=3)
box('Armrest',(.42,.20,.065),(-.35,0,.80),M_LEATHER,bv=.03,seg=3)
box('ConsoleTrim',(.50,.05,.025),(.12,0,.705),M_CHROME,bv=.008)
cyl('GearKnob',.035,.07,(.06,0,.73),M_BLACK,verts=24,bv=.015)
# steering wheel
WC=Vector((.385,SIDE*.40,1.005)); wn=Vector((-.94,0,.34)).normalized(); wu=Vector((0,1,0)); wv=wn.cross(wu).normalized()
# ensure wv points up
if wv.z<0: wv=-wv
o=torus('SteeringWheel',.158,.024,tuple(WC),M_WHEEL); o.rotation_euler=wn.to_track_quat('Z','Y').to_euler()
o=torus('SteerTrimRing',.075,.008,tuple(WC),M_CHROME); o.rotation_euler=wn.to_track_quat('Z','Y').to_euler()
o=cyl('SteerHub',.055,.045,tuple(WC),M_DARKMETAL,verts=32); o.rotation_euler=wn.to_track_quat('Z','Y').to_euler()
for ang in (90,210,330):
    a=math.radians(ang); tip=WC+wu*(math.cos(a)*.150)+wv*(math.sin(a)*.150); rod('SteerSpoke',WC,tuple(tip),.012,M_SILVER)
# door jambs / sill / latch
for xx in (-.045,.855): box('Jamb'+str(xx),(.055,.13,.66),(xx,SIDE*.845,.66),M_DARKMETAL,bv=.015)
box('SillInner',(1.0,.09,.09),(.40,SIDE*.86,.335),M_DARKMETAL,bv=.02)
# ambient strips
box('AmbientDash',(.015,1.1,.012),(.545,0,.905),M_SCREEN,bv=.004)
box('AmbientFoot',(.02,.9,.014),(.48,0,.48),M_SCREEN,bv=.004)
# ---------------- hinged door ----------------
HINGE=Vector((.84,SIDE*.93,.52)); empty=bpy.data.objects.new('DoorHinge',None); link(empty); empty.location=HINGE; empty.rotation_euler=(0,0,-SIDE*math.radians(ANG))
doorparts=[]
def dbox(name,size,loc,material,rot=(0,0,0),bv=0.0,seg=2):
    o=box(name,size,loc,material,rot=rot,bv=bv,seg=seg); o.parent=empty; doorparts.append(o); return o
def drod(name,a,b,r,material):
    o=rod(name,a,b,r,material); o.parent=empty; doorparts.append(o); return o
def dpanel(name,pts,material,thick=0.0,normal=(0,SIDE,0),shade=False):
    o=panel(name,pts,material,thick=thick,normal=normal,smooth_shade=shade); o.parent=empty; doorparts.append(o); return o
# outer skin (local relative to hinge; world z = local z + .52)
dbox('DoorOuter',(.88,.058,.66),(-.44,SIDE*.030,.13),M_PAINT,bv=.028,seg=3)
dbox('DoorLowerTrim',(.86,.065,.055),(-.44,SIDE*.032,-.185),M_DARKMETAL,bv=.018)
dbox('DoorCrease',(.80,.014,.016),(-.44,SIDE*.062,.14),M_PAINT_DK,bv=.004)
dbox('DoorBelt',(.86,.022,.026),(-.44,SIDE*.060,.468),M_CHROME,bv=.008)
# inner shell, armrest, speaker, pull, map pocket
dbox('DoorInnerShell',(.82,.035,.54),(-.43,-SIDE*.035,.11),M_LEATHER,bv=.025,seg=3)
dbox('DoorArmrest',(.55,.055,.075),(-.40,-SIDE*.070,.055),M_SEAT_DK,bv=.03,seg=3)
dbox('DoorArmrestTrim',(.40,.025,.025),(-.42,-SIDE*.095,.085),M_SEAT,bv=.01,seg=2)
cyl('DoorSpeaker',.085,.022,(-.40,-SIDE*.060,-.055),M_DARKMETAL,rot=(math.pi/2,0,0),verts=32,bv=.01)
torus('DoorSpeakerRing',.085,.012,(-.40,-SIDE*.073,-.055),M_SILVER,rot=(math.pi/2,0,0))
dbox('DoorPull',(.18,.028,.032),(-.64,-SIDE*.068,.30),M_SILVER,bv=.012)
# trapezoid window frame + glass
drod('DoorFrameTop',(-.875,SIDE*.018,.905),(-.075,SIDE*.018,.585),.021,M_BLACK)
drod('DoorFrameFront',(-.075,SIDE*.018,.585),(-.075,SIDE*.018,.485),.026,M_BLACK)
drod('DoorFrameRear',(-.875,SIDE*.018,.485),(-.875,SIDE*.018,.905),.026,M_BLACK)
drod('DoorFrameBottom',(-.885,SIDE*.018,.485),(-.055,SIDE*.018,.485),.024,M_BLACK)
drod('DoorWindowTrim',(-.875,SIDE*.045,.492),(-.06,SIDE*.045,.492),.011,M_CHROME)
# window rolled down: only a thin glass edge remains at the sill
o=panel('DoorGlassEdge',[(-.855,SIDE*.006,.505),(-.095,SIDE*.006,.505),(-.095,SIDE*.006,.548),(-.855,SIDE*.006,.555)],M_GLASS_DK); o.parent=empty; doorparts.append(o)
# door handle
HX=-.76; HY=SIDE*.112; HZ=HANDLE_Z-.52
dbox('HandleRecess',(.30,.028,.095),(HX,SIDE*.064,HZ),M_BLACK,bv=.024,seg=3)
drod('DoorHandleBar',(HX-.115,HY,HZ),(HX+.115,HY,HZ),.0215,M_CHROME)
drod('HandleStandRear',(HX-.115,SIDE*.056,HZ),(HX-.115,HY,HZ),.013,M_SILVER)
dbox('HandleEndRear',(.04,.042,.058),(HX-.12,HY,HZ),M_SILVER,bv=.012)
drod('HandleStandFront',(HX+.115,SIDE*.056,HZ),(HX+.115,HY,HZ),.013,M_SILVER)
dbox('HandleEndFront',(.04,.042,.058),(HX+.12,HY,HZ),M_SILVER,bv=.012)
# hinge barrels, mirror on door, latch
for z in (-.12,.44): drod('DoorHingeCyl',(-.018,SIDE*.005,z),(-.018,SIDE*.005,z+.08),.030,M_SILVER)
mm=dbox('MirrorArmNear',(.07,.11,.028),(.02,SIDE*.045,.53),M_BLACK,bv=.012)
mm=dbox('MirrorHousingNear',(.13,.16,.08),(.02,SIDE*.10,.555),M_PAINT,bv=.035,seg=3)
mg=dbox('MirrorGlassNear',(.012,.12,.055),(-.05,SIDE*.10,.555),M_GLASS_DK,bv=.01)
# ---------------- lights ----------------
def area(name,loc,target,energy,size,color=(1,1,1),shape='RECTANGLE',size_y=None):
    ld=bpy.data.lights.new(name,'AREA'); ld.energy=energy; ld.size=size; ld.color=color
    if size_y: ld.shape=shape; ld.size_y=size_y
    o=link(bpy.data.objects.new(name,ld)); o.location=loc; look_at(o,target); return o
def spot(name,loc,target,energy,angle=55,blend=.4,color=(1,1,1),radius=.15):
    ld=bpy.data.lights.new(name,'SPOT'); ld.energy=energy; ld.color=color; ld.spot_size=math.radians(angle); ld.spot_blend=blend; ld.shadow_soft_size=radius
    o=link(bpy.data.objects.new(name,ld)); o.location=loc; look_at(o,target); return o
area('KeyWarm',(4.7,SIDE*3.5,4.55),(0.15,SIDE*.15,.82),980,4.0,(1.0,.88,.74))
area('RoofStrip',(0.35,0.0,3.26),(0.35,0.0,1.0),280,3.0,(.82,.92,1.0),size_y=.22)
area('FrontStrip',(2.05,SIDE*1.2,3.24),(2.0,0.0,1.0),260,1.5,(1.0,.94,.86),size_y=.20)
area('RimCool',(-4.4,E*1.9,2.85),(0.0,0.0,1.05),900,2.2,(.55,.78,1.0))
area('FillCool',(1.0,SIDE*5.6,2.15),(0.35,SIDE*.45,.9),420,3.4,(.70,.83,1.0))
area('BgWarm',(-4.0,E*3.4,3.05),(-2.5,E*4.4,1.8),560,2.4,(1.0,.60,.34))
area('BgCool',(5.8,E*3.0,3.1),(4.4,E*4.4,2.0),320,2.6,(.55,.78,1.0))
area('Interior',(0.12,SIDE*.26,1.34),(.32,SIDE*.34,.86),24,.48,(1.0,.77,.54))
area('CabinKick',(.95,SIDE*.20,1.18),(.42,SIDE*.40,.95),7,.22,(1.0,.82,.64))
area('WheelGlow',(.20,SIDE*.22,1.28),(.39,SIDE*.40,.98),9,.26,(1.0,.80,.58))
# open-door puddle / ground bounce
pud=empty.matrix_world @ Vector((-.42,SIDE*.10,-.22)); spot('Puddle',tuple(pud),(pud.x-.15,pud.y-SIDE*.15,0.0),18,70,.5,(1.0,.72,.45),.12)
# camera
camd=bpy.data.cameras.new('Cam'); cam=link(bpy.data.objects.new('Cam',camd)); sc.camera=cam; camd.lens=43; camd.sensor_width=36
if CAMPRESET=='alt':
    cam.location=(3.9,SIDE*6.4,1.86); look_at(cam,(0.12,0.0,.88)); camd.lens=36
else:
    cam.location=(4.8,SIDE*6.4,2.30); look_at(cam,(-0.45,0.0,.90)); camd.lens=41
if CAMPOS: cam.location=tuple(float(x) for x in CAMPOS.split(','))
if CAMTGT: look_at(cam,tuple(float(x) for x in CAMTGT.split(',')))
if LENS: camd.lens=float(LENS)
# focus / slight depth of field
foc=empty.copy(); link(foc); foc.name='Focus'; foc.location=(0.35,SIDE*1.0,.98)
camd.dof.use_dof=True; camd.dof.focus_object=foc; camd.dof.aperture_fstop=4.5
bpy.context.view_layer.update()
# projection metadata
handle_local=Vector((HX,HY,HZ))
handle_world=empty.matrix_world @ handle_local; barA=empty.matrix_world @ Vector((HX-.115,HY,HZ)); barB=empty.matrix_world @ Vector((HX+.115,HY,HZ))
closed_handle=HINGE+handle_local
def w2p(P):
    co=world_to_camera_view(sc,cam,Vector(P)); return [round(co.x*W,2),round((1-co.y)*H,2),round(co.z,3)]
proj={'resolution':[W,H],'door_angle_deg':ANG,'side':SIDE,'color':COLOR,'camera_preset':CAMPRESET,'camera':{'location':list(cam.location),'matrix_world':[list(r) for r in cam.matrix_world],'lens':camd.lens,'sensor_width':camd.sensor_width,'sensor_fit':camd.sensor_fit},'hinge':list(HINGE),'handle_world':list(handle_world),'handle_bar_world':[list(barA),list(barB)],'closed_handle_world':list(closed_handle),'handle_final_px':w2p(handle_world),'handle_bar_px':[w2p(barA),w2p(barB)],'test_projected':{'hinge':w2p(HINGE),'headlights':w2p((2.28,SIDE*.63,.80)),'rear':w2p((-2.25,SIDE*.6,.85)),'floor_origin':w2p((0,0,0))}}
# pose solve in world coordinates from the projected handle
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from pose3d import solve_pose,project_pose
pose_proj=dict(proj); pose_proj['closed_handle_world']=list(closed_handle)
J,metrics=solve_pose(pose_proj,stature=STATURE,stance=STANCE)
# when closed, force closed handle; solve_pose otherwise uses real hinge handle
if abs(ANG)<1e-6:
    J,metrics=solve_pose(pose_proj,stature=STATURE,stance=STANCE,handle_override=list(closed_handle),angle_override=0)
    # recompute against the closed-door handle bar for hand placement
    barA=HINGE+Vector((HX-.115,HY,HZ)); barB=HINGE+Vector((HX+.115,HY,HZ)); handle_world=closed_handle.copy()
px_joints,pose_meta=project_pose(J,pose_proj,W,H)
proj['pose']={'stature':STATURE,'stance':STANCE,'metrics':metrics,'world_joints':pose_meta['world_joints'],'px_joints':px_joints,'handle_bar_world_final':[list(barA),list(barB)],'handle_world_final':list(handle_world)}
# ---------------- figure ----------------
if FIG:
    try:
        import figure3d
        figure3d.build(J,metrics,px_joints,{'barA':barA,'barB':barB,'handle':handle_world,'SIDE':SIDE,'STATURE':STATURE,'ANG':ANG,'cam_loc':tuple(cam.location)})
    except Exception as e:
        print('FIGURE ERROR',repr(e)); raise
with open(PROJ,'w') as f: json.dump(proj,f,indent=2)
if RENDER:
    t=time.time(); bpy.ops.render.render(write_still=True); print('RENDER',OUT,'time',round(time.time()-t,2),'handle',list(handle_world),'px',proj['handle_final_px'],'figure',FIG)
else:
    print('NO-RENDER handle',list(handle_world),'px',proj['handle_final_px'],'figure',FIG)
