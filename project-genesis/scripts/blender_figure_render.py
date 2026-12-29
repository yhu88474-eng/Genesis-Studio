"""Fixed local Blender 5.3 3D figure renderer (Round 11).
RUN ONLY via:
  Blender --background --factory-startup --disable-autoexec --threads 2 \
    --python blender_figure_render.py -- INPUT.json OUT.png
INPUT.json is restricted numeric/enum-only geometry emitted by
genesis_engine.blender_figure from a figure layer after the same IK/radii rules.
No planner code, expressions, files, URLs, add-ons or network are read.
Builds smooth metaball body/clothing/skin geometry, hair, hands/fingers, shoes,
camera, materials and area lights; renders a transparent RGBA layer.
"""
import bpy, sys, json, math
from pathlib import Path
from mathutils import Vector

REQ = ('head','neck','chest','pelvis','shoulder_l','shoulder_r','elbow_l','elbow_r','wrist_l','wrist_r','hip_l','hip_r','knee_l','knee_r','ankle_l','ankle_r')
RAD = ('head','neck','chest','pelvis','shoulder','hip','trapezius','upper_arm','forearm','thigh','shin','hand','foot','belt','part')
COLORS = ('skin','shirt','pants','hair','shoe','belt')

def fail(msg):
    print('BLENDER_FIGURE_ERROR '+str(msg), file=sys.stderr); raise SystemExit(2)

def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(float(x))

def load_input():
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    if len(args) != 2: fail('need INPUT.json OUT.png')
    d = json.loads(Path(args[0]).read_text())
    if not isinstance(d,dict) or set(d) != {'version','width','height','facing','joints','radii','colors','support'}:
        fail('restricted top-level schema mismatch')
    if d.get('version') != 'r12-blenderfigure-1': fail('version')
    w,h = d.get('width'), d.get('height')
    if not (isinstance(w,int) and isinstance(h,int) and 64 <= w <= 2048 and 64 <= h <= 2048): fail('bad width/height')
    if d.get('facing') not in ('left','right','back'): fail('bad facing enum')
    if not isinstance(d.get('joints'),dict) or set(d['joints']) != set(REQ): fail('joints keys')
    for k,v in d['joints'].items():
        if not (isinstance(v,list) and len(v)==2 and all(finite(x) for x in v) and -0.2 <= float(v[0]) <= 1.2 and -0.2 <= float(v[1]) <= 1.2): fail('bad joint '+k)
    if not isinstance(d.get('radii'),dict) or set(d['radii']) != set(RAD): fail('radii keys')
    for k,v in d['radii'].items():
        if not (finite(v) and -1e-8 <= float(v) <= 0.5): fail('bad radius '+k)
    if not isinstance(d.get('colors'),dict) or set(d['colors']) != set(COLORS): fail('colors keys')
    if not isinstance(d.get('support'), list) or len(d['support'])>24: fail('support list')
    for pt in d['support']:
        if not (isinstance(pt,list) and len(pt)==2 and all(finite(x) and -0.2 <= float(x) <= 1.2 for x in pt)): fail('bad support point')
    for k,v in d['colors'].items():
        if not isinstance(v,dict) or set(v) != {'rgb','alpha'}: fail('color schema '+k)
        if not (isinstance(v['rgb'],list) and len(v['rgb'])==3 and all(finite(x) and 0 <= float(x) <= 1 for x in v['rgb'])): fail('color rgb '+k)
        if not (finite(v['alpha']) and 0 <= float(v['alpha']) <= 1): fail('color alpha '+k)
    return d, args[1]

def lin(c):
    c=max(0.0,min(1.0,float(c)))
    return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4

def material(name, rgb, alpha, rough, cloth=False, skin=False, matte=False):
    m=bpy.data.materials.new('FIG_'+name)
    m.use_nodes=True
    nt=m.node_tree
    bs=next((n for n in nt.nodes if n.type=='BSDF_PRINCIPLED'), None)
    if bs is None: fail('no principled node')
    col=tuple(lin(c) for c in rgb)
    bs.inputs['Base Color'].default_value=(*col,1.0)
    bs.inputs['Roughness'].default_value=rough
    try: bs.inputs['Alpha'].default_value=alpha
    except Exception: pass
    if skin:
        for nm,val in (('Subsurface Weight',.03),('Specular IOR Level',.16)):
            try: bs.inputs[nm].default_value=val
            except Exception: pass
    if matte:
        try: bs.inputs['Specular IOR Level'].default_value=.18
        except Exception: pass
    if cloth:
        tex=nt.nodes.new('ShaderNodeTexNoise'); tex.inputs['Scale'].default_value=62.0
        try: tex.inputs['Detail'].default_value=2.2; tex.inputs['Roughness'].default_value=.62
        except Exception: pass
        bump=nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value=.34; bump.inputs['Distance'].default_value=.008
        nt.links.new(tex.outputs['Fac'],bump.inputs['Height']); nt.links.new(bump.outputs['Normal'],bs.inputs['Normal'])
    try:
        if alpha < .999: m.surface_render_method='DITHERED'
    except Exception: pass
    return m

class Builder:
    def __init__(self,d):
        self.d=d; self.aspect=d['width']/d['height']; self.facing=d['facing']; self.mats={}
    def xy(self,name):
        u,v=self.d['joints'][name]; return Vector((float(u)*self.aspect, 1.0-float(v)))
    def z(self,name):
        side='l' if name.endswith('_l') else ('r' if name.endswith('_r') else None)
        arm=name.startswith(('shoulder','elbow','wrist')); leg=name.startswith(('hip','knee','ankle'))
        if side is None: return 0.0
        if self.facing=='back':
            return .038 if arm else (.010 if leg else 0.0)
        if self.facing=='left': near = side=='l'
        else: near = side=='r'
        if arm: return .044 if near else -.040
        if leg: return .022 if near else -.020
        return 0.0
    def P(self,name):
        p=self.xy(name); return (p.x,p.y,self.z(name))
    def add(self, name, center, radius, typ='BALL'):
        self.builder_add(name,center,radius,typ)
    def families(self):
        for nm,col in (('shirt','shirt'),('pants','pants'),('skin','skin'),('hair','hair'),('shoe','shoe'),('belt','belt')):
            mb=bpy.data.metaballs.new('FIG_'+nm); mb.resolution=.0040; mb.render_resolution=.0030; mb.threshold=.6
            ob=bpy.data.objects.new('FIG_'+nm,mb); bpy.context.collection.objects.link(ob); mb.materials.append(self.mats[col])
            setattr(self,'mb_'+nm,mb)

    def ball(self,fam,co,r):
        mb=getattr(self,'mb_'+fam,None)
        if mb is None: return
        el=mb.elements.new(); el.co=co; el.radius=max(0.0004, float(r)*1.72); el.stiffness=2.0
    def chain(self,fam,a,b,r0,r1):
        va=Vector(a); vb=Vector(b); L=(vb-va).length
        if L < 1e-7: self.ball(fam,va,(r0+r1)/2); return
        step=max(.0015, min(max(r0,r1)*.52, .018)); n=max(1,int(math.ceil(L/step)))
        n=min(n,26)
        for i in range(n+1):
            t=i/n; self.ball(fam,va+(vb-va)*t, r0+(r1-r0)*t)

def ellipsoid(name, center, radii, angle, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=1.0, location=center)
    ob=bpy.context.object; ob.name=name
    ob.scale=(max(1e-5,radii[0]),max(1e-5,radii[1]),max(1e-5,radii[2])); ob.rotation_euler[2]=angle
    ob.data.materials.append(mat)
    for p in ob.data.polygons: p.use_smooth=True
    return ob

def dir2(ax,ay,bx,by):
    dx,dy=bx-ax,by-ay; L=math.hypot(dx,dy)
    if L<1e-7: return (0.0,-1.0),0.0
    return (dx/L,dy/L),math.atan2(dy,dx)

def build(d, out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    W,H=d['width'],d['height']; A=W/H
    scene=bpy.context.scene
    scene.render.engine='BLENDER_EEVEE'
    scene.render.resolution_x=W; scene.render.resolution_y=H; scene.render.resolution_percentage=100
    scene.render.film_transparent=True
    scene.render.image_settings.file_format='PNG'; scene.render.image_settings.color_mode='RGBA'
    scene.render.filepath=str(out)
    try: scene.eevee.taa_render_samples=32
    except Exception: pass
    try:
        scene.view_settings.view_transform='Standard'
        scene.view_settings.exposure=-1.0
    except Exception: pass
    w=bpy.data.worlds.new('FIG_World'); w.use_nodes=True; scene.world=w
    bg=w.node_tree.nodes.get('Background'); bg.inputs[0].default_value=(.06,.075,.09,1); bg.inputs[1].default_value=.42
    b=Builder(d); cols=d['colors']
    b.mats={ 'skin': material('skin',cols['skin']['rgb'],cols['skin']['alpha'],.68,skin=True),
             'shirt': material('shirt',cols['shirt']['rgb'],cols['shirt']['alpha'],.90,cloth=True),
             'pants': material('pants',cols['pants']['rgb'],cols['pants']['alpha'],.94,cloth=True),
             'hair': material('hair',cols['hair']['rgb'],cols['hair']['alpha'],.88,matte=True),
             'shoe': material('shoe',cols['shoe']['rgb'],cols['shoe']['alpha'],.64),
             'belt': material('belt',cols['belt']['rgb'],cols['belt']['alpha'],.74) }
    b.families()
    R={k:float(v) for k,v in d['radii'].items()}
    def P(k): return b.P(k)

    # shirt: slightly tapered torso, trapezius slope neck->shoulder (not a square yoke),
    # slimmer sleeves. Joint positions/radii inputs remain untouched.
    chest=P('chest'); pelvis=P('pelvis'); waist=(chest[0]+(pelvis[0]-chest[0])*.68, chest[1]+(pelvis[1]-chest[1])*.68, 0.0)
    rw=max(min(R['chest'],R['pelvis'])*.90,.5*(R['chest']+R['pelvis'])*.82)
    b.chain('shirt',chest,waist,R['chest']*.94,rw*.94)
    for s in ('l','r'):
        b.chain('shirt',P('neck'),P('shoulder_'+s),R['neck']*.80,R['trapezius']*.72)
    b.chain('shirt',P('shoulder_l'),P('shoulder_r'),R['shoulder']*.74,R['shoulder']*.74)
    for s in ('l','r'):
        shp=P('shoulder_'+s); elp=P('elbow_'+s)
        b.chain('shirt',shp,elp,R['upper_arm']*.84,R['upper_arm']*.70)
        # deltoid + bicep swell: less like a constant radius pipe; joints unchanged
        b.ball('shirt',shp,R['shoulder']*.78)
        b.ball('shirt',tuple((shp[k]+elp[k])*.5 for k in range(3)),R['upper_arm']*.80)
    # collar + shirt hem (generic garment cues, no colour/texture assumptions)
    nk=P('neck'); ellipsoid('FIG_collar',(nk[0],nk[1]-R['neck']*.10,nk[2]+.018),(R['neck']*1.55,R['neck']*.62,R['neck']*1.72),0,b.mats['shirt'])
    ellipsoid('FIG_shirt_hem',(waist[0],waist[1]+R['belt']*.40,waist[2]),(rw*1.02,R['belt']*.70,rw*1.02),0,b.mats['shirt'])
    # neck + head/jaw + forearms + nose/ears
    b.chain('skin',P('neck'),P('head'),R['neck']*1.2,R['head']*.72)
    b.ball('skin',P('head'),R['head']*.94)
    b.ball('skin',(P('head')[0],P('head')[1]-R['head']*.27,P('head')[2]),R['head']*.63)
    for s in ('l','r'):
        elp=P('elbow_'+s); wrp=P('wrist_'+s)
        b.chain('skin',elp,wrp,R['forearm']*1.05,R['forearm']*.64)
        b.ball('skin',tuple((elp[k]+wrp[k])*.5 for k in range(3)),R['forearm']*.98)
        # subtle sleeve cuff at the elbow end, made of the shirt material
        shp=P('shoulder_'+s)
        b.ball('shirt',tuple(elp[k]*.88+shp[k]*.12 for k in range(3)),R['upper_arm']*.72)
    if b.facing!='back':
        dx=-1 if b.facing=='left' else 1; hp=P('head')
        b.ball('skin',(hp[0]+dx*R['head']*.82,hp[1]-R['head']*.03,hp[2]+.012),R['head']*.24)
        b.ball('skin',(hp[0]-dx*R['head']*.57,hp[1]+R['head']*.02,hp[2]),R['head']*.20)
    # pants: waist->pelvis, hip yoke, thighs, shins
    b.chain('pants',waist,pelvis,rw*.96,max(R['pelvis'],rw)*.94)
    b.chain('pants',P('hip_l'),P('hip_r'),R['hip']*.86,R['hip']*.86)
    for s in ('l','r'):
        b.chain('pants',P('hip_'+s),P('knee_'+s),R['thigh']*.90,R['thigh']*.72)
        b.chain('pants',P('knee_'+s),P('ankle_'+s),R['shin']*.86,R['shin']*.52)
    # belt: slim band (ellipsoid) at the waist
    bc=(waist[0],waist[1],.0)
    ellipsoid('FIG_belt_band',bc,(min(rw,R['chest'])*.96,max(.004,R['belt']*1.05),min(rw,R['chest'])*.94),0,b.mats['belt'])

    # hair volume (behind/above head, no face covering on profile views)
    hp=P('head'); hr=R['head']; dx=-1 if b.facing=='left' else (1 if b.facing=='right' else 0)
    if b.facing=='back':
        ellipsoid('FIG_hair',(hp[0],hp[1]+hr*.04,hp[2]+hr*.14),(hr*1.00,hr*1.03,hr*.85),0,b.mats['hair'])
        # irregular crown/side tufts break the perfect-ball silhouette
        for k,(ax,ay,az,sx,sy) in enumerate([(-.40,.35,.13,.42,.42),(.43,.28,.12,.35,.36),(-.10,.52,.16,.43,.30),(.53,-.10,.11,.29,.37),(-.53,-.04,.10,.29,.34)]):
            ellipsoid('FIG_hair_tuft_%d'%k,(hp[0]+ax*hr,hp[1]+ay*hr,hp[2]+az*hr),(hr*sx,hr*sy,hr*.60),0,b.mats['hair'])
    else:
        ellipsoid('FIG_hair',(hp[0]-dx*hr*.16,hp[1]+hr*.22,hp[2]+hr*.08),(hr*.90,hr*.82,hr*.85),0,b.mats['hair'])
        ellipsoid('FIG_hair_fringe',(hp[0]+dx*hr*.33,hp[1]+hr*.46,hp[2]+hr*.10),(hr*.56,hr*.34,hr*.76),0,b.mats['hair'])
        ellipsoid('FIG_hair_crown',(hp[0]-dx*hr*.03,hp[1]+hr*.56,hp[2]+hr*.08),(hr*.52,hr*.32,hr*.63),0,b.mats['hair'])
        ellipsoid('FIG_hair_back',(hp[0]-dx*hr*.46,hp[1]+hr*.06,hp[2]+hr*.03),(hr*.36,hr*.49,hr*.55),0,b.mats['hair'])
    # eyes (dark hair material), only when face visible
    if b.facing!='back':
        hp=P('head'); ex=hp[0]+dx*hr*.47; ey=hp[1]+hr*.12
        ellipsoid('FIG_eye',(ex,ey,hr*.82),(hr*.105,hr*.075,hr*.035),0,b.mats['hair'])

    # hands: palm + four fingers + thumb, all based on elbow->wrist direction
    for s in ('l','r'):
        w=P('wrist_'+s); el=P('elbow_'+s); hrad=R['hand']
        (dxd,dyd),ang=dir2(el[0],el[1],w[0],w[1]);
        if math.hypot(dxd,dyd)<.5: dxd,dyd=0,-1; ang=-math.pi/2
        px_,py_=-dyd,dxd
        # A real palm plate sits forward of a tapered wrist; fingers extend
        # BEYOND its knuckle edge instead of emerging from the forearm.
        pc=(w[0]+dxd*hrad*.98,w[1]+dyd*hrad*.98,w[2])
        ellipsoid('FIG_palm_'+s,pc,(hrad*1.08,hrad*.80,hrad*.64),ang,b.mats['skin'])
        b.ball('skin',(w[0]+dxd*hrad*.30,w[1]+dyd*hrad*.30,w[2]),hrad*.68)
        for i,(off,fac) in enumerate(zip((-.60,-.2,.2,.60),(1.00,1.16,1.20,.93))):
            bx_=w[0]+dxd*hrad*1.84+px_*off*hrad; by_=w[1]+dyd*hrad*1.84+py_*off*hrad
            fl=hrad*fac
            cx=bx_+dxd*fl*.42; cy=by_+dyd*fl*.42
            ellipsoid('FIG_finger_%s_%d'%(s,i),(cx,cy,w[2]),(fl*.62,hrad*.155,hrad*.185),ang,b.mats['skin'])
        th=(w[0]+dxd*hrad*.82+px_*hrad*.76,w[1]+dyd*hrad*.82+py_*hrad*.76,w[2])
        ellipsoid('FIG_thumb_'+s,th,(hrad*.64,hrad*.18,hrad*.20),ang-.55,b.mats['skin'])

    # feet: side views extend along facing; back view is a short heel/sole volume
    for s in ('l','r'):
        an=P('ankle_'+s); fr=R['foot']; sx=-1 if b.facing=='left' else 1
        if b.facing=='back':
            ellipsoid('FIG_shoe_'+s,(an[0],an[1]-fr*.34,an[2]),(fr*.64,fr*.78,fr*.66),0,b.mats['shoe'])
            ellipsoid('FIG_sole_'+s,(an[0],an[1]-fr*.82,an[2]),(fr*.66,fr*.22,fr*.76),0,b.mats['shoe'])
        else:
            ellipsoid('FIG_shoe_'+s,(an[0]+sx*fr*.52,an[1]-fr*.34,an[2]),(fr*.93,fr*.46,fr*.58),0,b.mats['shoe'])
            ellipsoid('FIG_sole_'+s,(an[0]+sx*fr*.54,an[1]-fr*.68,an[2]),(fr*.95,fr*.17,fr*.62),0,b.mats['shoe'])

    # Grounded-only local contact shadow: requires an authored support footprint
    # (standing), and only shadows feet actually near the lowest sole. No shadow
    # for unsupported/jumping figures; this is not a global floor shadow.
    if d.get('support'):
        def _foot_bottom(s):
            an=P('ankle_'+s); fr=R['foot']
            return an[0] + ((0 if b.facing=='back' else (-1 if b.facing=='left' else 1))*fr*.32), an[1] - fr*(1.08 if b.facing=='back' else .80), fr
        fs={s:_foot_bottom(s) for s in ('l','r')}; low=min(v[1] for v in fs.values())
        shadow_specs=((1.50,.32,.12),(1.05,.23,.17),(.66,.14,.20))
        for s,(cx,cy,fr) in fs.items():
            if cy-low > .055: continue
            for k,(mx,my,al) in enumerate(shadow_specs):
                sm=material('shadow_%s_%d'%(s,k),(.015,.020,.028),al,1.0)
                ellipsoid('FIG_contact_%s_%d'%(s,k),(cx,cy-.002*k,-.040-.001*k),(fr*mx,fr*my,.0008),0,sm)

    # convert metaballs to meshes for smooth shading + subtle geometric cloth folds
    for nm in ('shirt','pants','skin','hair','shoe','belt'):
        ob=getattr(b,'mb_'+nm,None) or bpy.data.objects.get('FIG_'+nm)
        # main family object is first 'FIG_'+nm; hair/shoe/belt are mesh already, skip if no metaball
    for nm in ('shirt','pants','skin'):
        ob=bpy.data.objects.get('FIG_'+nm)
        if ob is None or ob.type!='META': continue
        bpy.ops.object.select_all(action='DESELECT'); bpy.context.view_layer.objects.active=ob; ob.select_set(True)
        try: bpy.ops.object.convert(target='MESH')
        except Exception: pass
        mob=bpy.context.view_layer.objects.active
        for poly in mob.data.polygons: poly.use_smooth=True
        if nm in ('shirt','pants'):
            tex=bpy.data.textures.new('FIG_fold_'+nm,'CLOUDS'); tex.noise_scale=.048; tex.noise_depth=1
            mod=mob.modifiers.new('ClothFold','DISPLACE'); mod.texture=tex; mod.strength=.006; mod.mid_level=.5; mod.texture_coords='GLOBAL'
    # fallback: hair/shoe/belt are mesh objects, give smooth polys
    for ob in bpy.context.scene.objects:
        if ob.type=='MESH':
            for p in ob.data.polygons: p.use_smooth=True

    # camera (orthographic, pixel-normalized world); identity rotation looks -Z
    cd=bpy.data.cameras.new('FIG_cam'); cd.type='ORTHO'; cd.ortho_scale=A
    cam=bpy.data.objects.new('FIG_cam',cd); scene.collection.objects.link(cam); scene.camera=cam
    cam.location=(A/2,.5,3.0); cam.rotation_euler=(0,0,0)
    # area lights: warm key, cool fill, rim (world scale)
    def light(name, loc, energy, color, size):
        ld=bpy.data.lights.new(name,'AREA'); ld.energy=energy; ld.color=color; ld.shape='DISK'; ld.size=size
        lo=bpy.data.objects.new(name,ld); scene.collection.objects.link(lo); lo.location=loc
        d=Vector((A/2,.48,.0))-lo.location; lo.rotation_euler=d.to_track_quat('-Z','Y').to_euler()
        return lo
    light('FIG_key',(A*.22,1.04,1.25),44,(1.0,.86,.72),.75)
    light('FIG_fill',(A*.93,.58,.80),16,(.66,.80,1.0),.9)
    light('FIG_rim',(A*.10,.35,-.65),34,(.72,.85,1.0),.55)

    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

def main():
    d,out=load_input()
    try: build(d,out)
    except SystemExit: raise
    except Exception as e: fail(repr(e))
    print('BLENDER_FIGURE_OK '+out)

if __name__=='__main__': main()
