"""R58 stylized 3D figure built directly from world-space joints (pose3d.py) inside the Blender scene.
No manual joints: every limb follows J; the pull hand wraps the real hinged-door handle bar.
All geometry is procedural / self-made."""
import bpy, bmesh, math
from mathutils import Vector

UP=Vector((0,0,1))
def V(p): return Vector((float(p[0]),float(p[1]),float(p[2])))
def unit(v):
    v=Vector(v); n=v.length
    return v/n if n>1e-9 else Vector((1,0,0))
def clamp(x,a,b): return max(a,min(b,x))
def srgb(h):
    h=h.lstrip('#'); c=[int(h[i:i+2],16)/255 for i in (0,2,4)]
    return tuple((x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for x in c)
def setin(b,names,v):
    for n in names:
        if n in b.inputs:
            try: b.inputs[n].default_value=v; return
            except Exception: pass
def mkmat(name,hexcol,rough=.6,metallic=0.0,sss=0.0,sheen=0.0,coat=0.0,cloth=False,emission=None,emstr=0.0):
    m=bpy.data.materials.get(name)
    if m: return m
    m=bpy.data.materials.new(name); m.use_nodes=True; nt=m.node_tree; b=nt.nodes.get('Principled BSDF'); c=srgb(hexcol)
    setin(b,['Base Color'],(*c,1)); setin(b,['Roughness'],rough); setin(b,['Metallic'],metallic)
    if sss: setin(b,['Subsurface Weight'],sss); setin(b,['Subsurface Radius'],(0.9,0.35,0.16)); setin(b,['Subsurface Scale'],.045)
    if sheen: setin(b,['Sheen Weight'],sheen); setin(b,['Sheen Roughness'],.55); setin(b,['Sheen Tint'],(*c,1))
    if coat: setin(b,['Coat Weight'],coat); setin(b,['Coat Roughness'],.18)
    if emission: setin(b,['Emission Color','Emission'],(*srgb(emission),1)); setin(b,['Emission Strength'],emstr)
    if cloth:
        # subtle woven/fabric variation
        nz=nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value=260.0; nz.inputs['Detail'].default_value=2.0; nz.inputs['Roughness'].default_value=.7
        bp=nt.nodes.new('ShaderNodeBump'); bp.inputs['Strength'].default_value=.16; bp.inputs['Distance'].default_value=.003
        nt.links.new(nz.outputs['Fac'],bp.inputs['Height']); nt.links.new(bp.outputs['Normal'],b.inputs['Normal'])
    return m
def obj_from(name,verts,faces,mat,smooth=True):
    me=bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts],[],[tuple(f) for f in faces]); me.update()
    bm=bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm,faces=bm.faces); bm.to_mesh(me); bm.free()
    o=bpy.data.objects.new(name,me); bpy.context.collection.objects.link(o); me.materials.append(mat)
    if smooth:
        for p in me.polygons: p.use_smooth=True
    return o
def _frame(axis):
    w=unit(axis); ref=Vector((0,0,1)) if abs(w.z)<.9 else Vector((0,1,0))
    u=unit(w.cross(ref)); v=unit(w.cross(u)); return w,u,v
def capsule(name,a,b,ra,rb,mat,seg=18,capn=5):
    a=V(a); b=V(b); ax=b-a; L=ax.length
    if L<1e-6: return None
    w,u,v=_frame(ax)
    rings=[]
    for i in range(capn+1):
        ang=(i/capn)*(math.pi/2); r=1e-4 if i==0 else ra*math.sin(ang); t=-ra*math.cos(ang); rings.append((a+w*t,r))
    for j in range(1,6):
        t=L*j/5; r=ra+(rb-ra)*(j/5); rings.append((a+w*t,r))
    for i in range(1,capn+1):
        ang=(i/capn)*(math.pi/2); t=L+rb*math.sin(ang); r=1e-4 if i==capn else rb*math.cos(ang); rings.append((a+w*t,r))
    verts=[]; faces=[]
    for c,r in rings:
        for k in range(seg):
            th=2*math.pi*k/seg; verts.append(c+u*(r*math.cos(th))+v*(r*math.sin(th)))
    nr=len(rings)
    for i in range(nr-1):
        for k in range(seg):
            a0=i*seg+k; b0=i*seg+(k+1)%seg; c0=(i+1)*seg+(k+1)%seg; d0=(i+1)*seg+k; faces.append((a0,b0,c0,d0))
    faces.append(tuple(range(seg))[::-1]); faces.append(tuple(range((nr-1)*seg,nr*seg)))
    return obj_from(name,verts,faces,mat)
def tube(name,pts,radii,mat,seg=12,cap=True):
    pts=[V(p) for p in pts]; n=len(pts)
    if not isinstance(radii,(list,tuple)): radii=[radii]*n
    if len(radii)!=n:
        # allow scalar-ish resampling
        radii=[radii[0]+(radii[-1]-radii[0])*i/(n-1) for i in range(n)]
    tangents=[]
    for i in range(n):
        if i==0: t=pts[1]-pts[0]
        elif i==n-1: t=pts[-1]-pts[-2]
        else: t=pts[i+1]-pts[i-1]
        tangents.append(unit(t))
    ref=Vector((0,0,1)) if abs(tangents[0].z)<.9 else Vector((0,1,0))
    u=unit(tangents[0].cross(ref)); frames=[]
    for i,t in enumerate(tangents):
        if i>0: u=unit(u-t*u.dot(t))
        v=unit(t.cross(u)); frames.append((u.copy(),v.copy()))
    verts=[]; faces=[]
    for i,(c,r) in enumerate(zip(pts,radii)):
        u,v=frames[i]
        for k in range(seg):
            th=2*math.pi*k/seg; verts.append(c+u*(r*math.cos(th))+v*(r*math.sin(th)))
    for i in range(n-1):
        for k in range(seg):
            a=i*seg+k; b=i*seg+(k+1)%seg; c=(i+1)*seg+(k+1)%seg; d=(i+1)*seg+k; faces.append((a,b,c,d))
    if cap: faces.append(tuple(range(seg))[::-1]); faces.append(tuple(range((n-1)*seg,n*seg)))
    return obj_from(name,verts,faces,mat)
def ellipsoid(name,center,radii,axes,mat,seg=32,rings=18):
    c=V(center); a1,a2,a3=[unit(a) for a in axes]; r1,r2,r3=radii
    verts=[]; faces=[]
    verts.append(c+a3*r3); top=0
    for i in range(1,rings):
        lat=math.pi/2-math.pi*i/rings; cl=math.cos(lat); sl=math.sin(lat)
        for k in range(seg):
            th=2*math.pi*k/seg
            verts.append(c+a1*(r1*cl*math.cos(th))+a2*(r2*cl*math.sin(th))+a3*(r3*sl))
    bottom=len(verts); verts.append(c-a3*r3)
    for k in range(seg): faces.append((top,1+k,1+(k+1)%seg))
    for i in range(rings-2):
        base=1+i*seg; nxt=base+seg
        for k in range(seg): faces.append((base+k,nxt+k,nxt+(k+1)%seg,base+(k+1)%seg))
    base=1+(rings-2)*seg
    for k in range(seg): faces.append((bottom,base+(k+1)%seg,base+k))
    return obj_from(name,verts,faces,mat)
def ring_tube(name,center,ax1,ax2,rx,ry,r,mat,n=40,seg=10):
    c=V(center); ax1=unit(ax1); ax2=unit(ax2); ax3=unit(ax1.cross(ax2)); verts=[]; faces=[]
    for i in range(n):
        t=2*math.pi*i/n; cen=c+ax1*(rx*math.cos(t))+ax2*(ry*math.sin(t)); radial=unit(ax1*math.cos(t)+ax2*math.sin(t))
        for k in range(seg):
            th=2*math.pi*k/seg; verts.append(cen+radial*(r*math.cos(th))+ax3*(r*math.sin(th)))
    for i in range(n):
        ni=(i+1)%n
        for k in range(seg):
            a=i*seg+k; b=i*seg+(k+1)%seg; cc=ni*seg+(k+1)%seg; d=ni*seg+k; faces.append((a,b,cc,d))
    return obj_from(name,verts,faces,mat)
def ring_axis(name,center,axis,radius,tube_r,mat,n=28,seg=10):
    ax=unit(axis); ref=Vector((0,0,1)) if abs(ax.z)<.9 else Vector((0,1,0))
    a1=unit(ax.cross(ref)); a2=unit(ax.cross(a1)); return ring_tube(name,center,a1,a2,radius,radius,tube_r,mat,n,seg)
def loft_ellipses(name,centers,hws,hds,ax1,ax2,mat,seg=40):
    ax1=unit(ax1); ax2=unit(ax2); verts=[]; faces=[]; nr=len(centers)
    for c,hw,hd in zip(centers,hws,hds):
        c=V(c)
        for k in range(seg):
            t=2*math.pi*k/seg; verts.append(c+ax1*(hw*math.cos(t))+ax2*(hd*math.sin(t)))
    for i in range(nr-1):
        for k in range(seg):
            a=i*seg+k; b=i*seg+(k+1)%seg; cc=(i+1)*seg+(k+1)%seg; d=(i+1)*seg+k; faces.append((a,b,cc,d))
    faces.append(tuple(range(seg))[::-1]); faces.append(tuple(range((nr-1)*seg,nr*seg)))
    return obj_from(name,verts,faces,mat)
def interp_path(vals,t):
    t=clamp(t,0,1)*(len(vals)-1); i=min(int(t),len(vals)-2); f=t-i; return vals[i]*(1-f)+vals[i+1]*f

def build(J,metrics,px,info):
    sc=float(info['STATURE'])/1.72; SIDE=int(info['SIDE']); ps=metrics['pull_side']; oth='l' if ps=='r' else 'r'
    P=V(J['pelvis']); C=V(J['chest']); H=V(info['handle']); barA=V(info['barA']); barB=V(info['barB']); bar_u=unit(barB-barA)
    cam_loc=V(info['cam_loc']) if 'cam_loc' in info else Vector((4.8,SIDE*6.4,2.3))
    Jp={k:V(v) for k,v in J.items()}
    # body axes from joints, not hand-set
    lat=unit(Vector((Jp[f'shoulder_{ps}'].x-Jp[f'shoulder_{oth}'].x,Jp[f'shoulder_{ps}'].y-Jp[f'shoulder_{oth}'].y,0.0)))
    fwd=unit(Vector((-lat.y,lat.x,0.0)))
    Wp=Jp[f'wrist_{ps}']; Pm=Jp[f'palm_{ps}']; Wq=Jp[f'wrist_{oth}']; Pq=Jp[f'palm_{oth}']
    # ---------------- materials ----------------
    SKIN=mkmat('F_Skin','#b97e57',rough=.56,sss=.065)
    SKIN_D=mkmat('F_SkinShade','#98613f',rough=.6,sss=.05)
    SKIN_H=mkmat('F_SkinHi','#c99570',rough=.5,sss=.065)
    LIP=mkmat('F_Lip','#995345',rough=.52,sss=.05)
    HAIR=mkmat('F_Hair','#201612',rough=.48)
    HAIR_H=mkmat('F_HairHi','#3b2a20',rough=.42)
    BEARD=mkmat('F_Beard','#33251d',rough=.78)
    BROW=mkmat('F_Brow','#241914',rough=.72)
    EYE_W=mkmat('F_EyeWhite','#d5c8b3',rough=.34,coat=.25)
    IRIS=mkmat('F_Iris','#4a3324',rough=.22,coat=.5)
    PUPIL=mkmat('F_Pupil','#0a0807',rough=.18,coat=.5)
    NAIL=mkmat('F_Nail','#dcb494',rough=.32,coat=.35)
    JACKET=mkmat('F_Jacket','#b85327',rough=.58,sheen=.35,cloth=True)
    JACKET_D=mkmat('F_JacketDark','#833717',rough=.62,sheen=.3,cloth=True)
    JACKET_H=mkmat('F_JacketHi','#cc6a35',rough=.54,sheen=.35,cloth=True)
    ZIP=mkmat('F_Zip','#b9a98c',rough=.32,metallic=.75)
    SILVER=mkmat('F_Silver','#d5dde0',rough=.22,metallic=.9)
    TEE=mkmat('F_Tee','#e2d5bb',rough=.72,cloth=True)
    PANTS=mkmat('F_Pants','#242c35',rough=.74,sheen=.22,cloth=True)
    PANTS_D=mkmat('F_PantsDark','#161c23',rough=.76,sheen=.2,cloth=True)
    PANTS_H=mkmat('F_PantsHi','#303b47',rough=.72,sheen=.22,cloth=True)
    SHOE=mkmat('F_Shoe','#3c2b21',rough=.5,coat=.18,cloth=True)
    SHOE_H=mkmat('F_ShoeHi','#5a4030',rough=.44,coat=.2)
    SOLE=mkmat('F_Sole','#14110f',rough=.72)
    WELT=mkmat('F_Welt','#7b6047',rough=.6)
    LACE=mkmat('F_Lace','#cbb99d',rough=.74,cloth=True)
    WATCH=mkmat('F_Watch','#101315',rough=.4,metallic=.35)
    # ---------------- torso / jacket ----------------
    hem=P-fwd*(.015*sc)-UP*(.070*sc)
    centers=[hem,P-fwd*(.004*sc)+UP*(.005*sc),P.lerp(C,.34)-fwd*(.003*sc),P.lerp(C,.62)+fwd*(.005*sc),P.lerp(C,.86)+fwd*(.007*sc),C+UP*(.025*sc)+fwd*(.002*sc),C+UP*(.060*sc)-fwd*(.004*sc)]
    hws=[.185*sc,.188*sc,.170*sc,.183*sc,.196*sc,.205*sc,.194*sc]
    hds=[.112*sc,.118*sc,.107*sc,.117*sc,.128*sc,.127*sc,.111*sc]
    loft_ellipses('F_JacketBody',centers,hws,hds,lat,fwd,JACKET,seg=44)
    ring_tube('F_JacketHem',hem+UP*(.010*sc),lat,fwd,.184*sc,.112*sc,.013*sc,JACKET_D,n=44,seg=10)
    # zipper + pull + chest pocket
    zpts=[]; 
    for f in (.06,.18,.32,.46,.60,.74,.86,.95):
        c=interp_path(centers,f); hd=interp_path(hds,f); zpts.append(c+fwd*(hd+.004*sc))
    tube('F_Zipper',zpts,[.0055*sc]*len(zpts),ZIP,seg=8)
    zp=zpts[-2]+fwd*(.006*sc)+UP*(.004*sc); ellipsoid('F_ZipPull',zp,(.007*sc,.010*sc,.017*sc),(lat,fwd,UP),SILVER,seg=16,rings=8)
    c80=interp_path(centers,.80); hd80=interp_path(hds,.80)
    cpts=[c80+fwd*(hd80+.006*sc)+lat*(t*sc) for t in (.018,.055,.095,.125)]
    tube('F_ChestZip',cpts,[.0042*sc]*len(cpts),ZIP,seg=8)
    ellipsoid('F_ChestZipPull',cpts[-1]+fwd*(.006*sc)-UP*(.008*sc),(.006*sc,.008*sc,.014*sc),(lat,fwd,UP),SILVER,seg=14,rings=8)
    # collar ring around neck base
    collar_c=Jp['neck']-UP*(.030*sc)+fwd*(.002*sc)
    ring_tube('F_Collar',collar_c,lat,fwd,.081*sc,.073*sc,.023*sc,JACKET_D,n=36,seg=12)
    ellipsoid('F_CollarFront',collar_c+fwd*(.064*sc)-UP*(.016*sc),(.050*sc,.020*sc,.030*sc),(lat,fwd,UP),JACKET,seg=22,rings=10)
    # ---------------- pelvis & legs ----------------
    ellipsoid('F_Hips',P-UP*(.022*sc)-fwd*(.004*sc),(.158*sc,.118*sc,.105*sc),(lat,fwd,UP),PANTS,seg=32,rings=14)
    knee_folds=[]
    def leg(sd,is_pull):
        hip=Jp[f'hip_{sd}']; knee=Jp[f'knee_{sd}']; ank=Jp[f'ankle_{sd}']
        capsule('F_Thigh'+sd,hip,knee,.088*sc,.066*sc,PANTS,seg=22,capn=6)
        capsule('F_Shin'+sd,knee,ank,.064*sc,.047*sc,PANTS,seg=20,capn=6)
        # trouser knee crease + seam
        d1=unit(ank-knee); side=unit(lat-d1*lat.dot(d1)); f1=unit(side.cross(d1));
        if f1.dot(fwd)<0: f1=-f1
        for j,(off,rad) in enumerate(((-.030,.0042),(.006,.0038))):
            p0=knee+f1*(.052*sc+off*.4)+side*(-.040*sc)+UP*(off*sc); p1=knee+f1*(.065*sc+off*.4)+side*(.0)+UP*(off*sc); p2=knee+f1*(.052*sc+off*.4)+side*(.040*sc)+UP*(off*sc)
            tube('F_KneeCrease'+sd+str(j),[p0,p1,p2],[rad*sc,rad*sc*1.1,rad*sc],PANTS_D,seg=7)
        # cargo pocket on the near leg (pull side)
        if is_pull:
            pc=hip.lerp(knee,.56)+lat*(.072*sc)+fwd*(.018*sc)
            ellipsoid('F_CargoPocket',pc,(.058*sc,.020*sc,.066*sc),(fwd,lat,UP),PANTS_H,seg=24,rings=12)
            tube('F_CargoFlap',[pc+fwd*(.035*sc)+UP*(.040*sc)+lat*(.022*sc),pc+UP*(.040*sc)+lat*(.028*sc),pc-fwd*(.035*sc)+UP*(.040*sc)+lat*(.022*sc)],[.005*sc]*3,PANTS_D,seg=7)
            ellipsoid('F_CargoButton',pc+UP*(.040*sc)+lat*(.030*sc),(.008*sc,.006*sc,.008*sc),(fwd,lat,UP),ZIP,seg=12,rings=8)
        # cuff
        ring_axis('F_Cuff'+sd,ank-d1*(.030*sc),d1,.052*sc,.012*sc,PANTS_D,n=24,seg=9)
    leg(ps,True); leg(oth,False)
    # ---------------- shoes ----------------
    def shoe(sd,is_pull):
        ank=Jp[f'ankle_{sd}']
        toe=unit(fwd+lat*((.16 if is_pull else -.10)*sc))
        side=unit(Vector((toe.y,-toe.x,0.0)))
        ax=(side,toe,UP)
        base=Vector((ank.x,ank.y,0.0))
        sco=base+toe*(.060*sc)+UP*(.016*sc)
        ellipsoid('F_Sole'+sd,sco,(.054*sc,.146*sc,.016*sc),ax,SOLE,seg=28,rings=10)
        ring_tube('F_Welt'+sd,base+toe*(.060*sc)+UP*(.030*sc),side,toe,.052*sc,.140*sc,.0055*sc,WELT,n=36,seg=8)
        ellipsoid('F_ShoeUpper'+sd,base+toe*(.052*sc)+UP*(.050*sc),(.050*sc,.122*sc,.041*sc),ax,SHOE,seg=32,rings=14)
        ellipsoid('F_ShoeHeel'+sd,base-toe*(.036*sc)+UP*(.052*sc),(.045*sc,.044*sc,.043*sc),ax,SHOE,seg=28,rings=12)
        ellipsoid('F_ShoeToe'+sd,base+toe*(.143*sc)+UP*(.036*sc),(.047*sc,.062*sc,.031*sc),ax,SHOE_H,seg=28,rings=12)
        # laces across instep
        for j,(to,zz,hw) in enumerate(((.045,.088,.030),(.075,.086,.032),(.103,.078,.033))):
            a=base+toe*(to*sc)+side*(-hw*sc)+UP*(zz*sc); b=base+toe*(to*sc)+side*(hw*sc)+UP*(zz*sc)
            mid=(a+b)*.5+UP*(.007*sc)
            tube('F_Lace'+sd+str(j),[a,mid,b],[.0042*sc,.0048*sc,.0042*sc],LACE,seg=7)
    shoe(ps,True); shoe(oth,False)
    # ---------------- arms ----------------
    def sleeve(sd,is_pull):
        sh=Jp[f'shoulder_{sd}']; el=Jp[f'elbow_{sd}']; wr=Jp[f'wrist_{sd}']
        fd=unit(wr-el); end=wr-fd*(.028*sc)
        capsule('F_UpperArm'+sd,sh,el,.070*sc,.060*sc,JACKET,seg=22,capn=6)
        capsule('F_ForeArm'+sd,el,end,.060*sc,.045*sc,JACKET,seg=22,capn=6)
        # elbow fold / seam
        d1=unit(el-sh); side=unit(lat-d1*lat.dot(d1)); f1=unit(side.cross(d1))
        if f1.dot(fwd)<0: f1=-f1
        p0=el-f1*(.030*sc)+side*(-.040*sc); p1=el+f1*(.050*sc)+side*(.0); p2=el-f1*(.030*sc)+side*(.040*sc)
        tube('F_ElbowFold'+sd,[p0,p1,p2],[.004*sc,.0052*sc,.004*sc],JACKET_D,seg=7)
        # ribbed cuff
        ring_axis('F_SleeveCuff'+sd,end,fd,.048*sc,.012*sc,JACKET_D,n=24,seg=9)
        if is_pull:
            # clean sleeve with a subtle zip on the forearm
            axis=unit(el-sh); out=unit(lat-axis*lat.dot(axis)); pc=sh.lerp(el,.52)+out*(.061*sc)
            a=pc+axis*(.030*sc)+out*(.004*sc); b=pc+axis*(.004*sc)+out*(.004*sc)
            tube('F_SleeveZip',[a,b],[.0036*sc,.0036*sc],ZIP,seg=7)
            ellipsoid('F_SleeveZipPull',b+UP*(.007*sc),(.005*sc,.007*sc,.010*sc),(out,axis,UP),SILVER,seg=12,rings=8)
            # shoulder seam
            sp0=sh+UP*(.052*sc)-fwd*(.010*sc); sp1=sh+UP*(.048*sc)+fwd*(.035*sc)
            tube('F_ShoulderSeam',[sp0,sp1],[.0032*sc,.0030*sc],JACKET_D,seg=7)
        else:
            # wrist watch
            wc=wr-fd*(.042*sc)
            ring_axis('F_WatchBand'+sd,wc,fd,.036*sc,.010*sc,WATCH,n=24,seg=9)
            face_c=wc+lat*(.036*sc)
            ellipsoid('F_WatchFace',face_c,(.010*sc,.019*sc,.019*sc),(lat,fd,unit(lat.cross(fd))),SILVER,seg=20,rings=10)
            ellipsoid('F_WatchDial',face_c+lat*(.007*sc),(.004*sc,.014*sc,.014*sc),(lat,fd,unit(lat.cross(fd))),WATCH,seg=18,rings=8)
    sleeve(ps,True); sleeve(oth,False)
    # ---------------- pulling hand: wraps the real handle bar ----------------
    vd=unit(cam_loc-H); e1=unit(vd-bar_u*vd.dot(bar_u)); e2=unit(e1.cross(bar_u))
    if e2.z<0: e1=-e1; e2=-e2
    palm_c=H-e1*(.017*sc)+e2*(.018*sc)
    capsule('F_PullWrist',Wp,palm_c,.029*sc,.036*sc,SKIN,seg=18,capn=5)
    ellipsoid('F_PullPalm',palm_c,(.050*sc,.041*sc,.024*sc),(bar_u,e2,e1),SKIN,seg=28,rings=14)
    ellipsoid('F_PullKnuckles',H-bar_u*0+e2*(.040*sc)-e1*(.022*sc),(.052*sc,.018*sc,.016*sc),(bar_u,e2,e1),SKIN,seg=24,rings=10)
    Rf=.033*sc
    offs=(-.039,-.013,.013,.039)
    for k,off in enumerate(offs):
        pts=[H+bar_u*(off*sc)-e1*(.025*sc)+e2*(.041*sc)]
        angs=(-28,4,38,72,104,130)
        rads=(.0128,.0124,.0117,.0108,.0098,.0085)
        for ang,r in zip(angs,rads):
            th=math.radians(ang); pts.append(H+bar_u*(off*sc)+e1*(Rf*math.sin(th))+e2*(Rf*math.cos(th)))
        tube('F_PullFinger'+str(k),pts,[r*sc for r in (.0130,.0128,.0124,.0117,.0108,.0098,.0085)],SKIN,seg=10)
        tip=pts[-1]; tan=unit(tip-pts[-2])
        ellipsoid('F_FingerNail'+str(k),tip+e1*(.0032*sc)+tan*(.004*sc),(.0060*sc,.0085*sc,.0026*sc),(bar_u,tan,e1),NAIL,seg=18,rings=8)
        # knuckle crease
        kp=pts[1]; tube('F_Knuckle'+str(k),[kp-bar_u*(.007*sc)+e2*(.007*sc),kp+bar_u*(.007*sc)+e2*(.007*sc)],[.0026*sc]*2,SKIN_D,seg=6)
    tside=-1 if (Jp['pelvis']-H).dot(bar_u)<=0 else 1
    tp=[palm_c+bar_u*(tside*.038*sc)-e2*(.010*sc)+e1*(.004*sc),
        H+bar_u*(tside*.058*sc)+e1*(.014*sc)-e2*(.022*sc),
        H+bar_u*(tside*.060*sc)+e1*(.034*sc)-e2*(.008*sc),
        H+bar_u*(tside*.048*sc)+e1*(.038*sc)+e2*(.010*sc),
        H+bar_u*(tside*.034*sc)+e1*(.035*sc)+e2*(.023*sc)]
    tube('F_PullThumb',tp,[r*sc for r in (.0185,.0175,.0160,.0135,.0100)],SKIN,seg=12)
    tt=unit(tp[-1]-tp[-2]); ellipsoid('F_ThumbNail',tp[-1]+e1*(.003*sc)+tt*(.003*sc),(.0065*sc,.0095*sc,.0028*sc),(bar_u,tt,e1),NAIL,seg=18,rings=8)
    # ---------------- idle hand ----------------
    hd_q=unit(Pq-Wq); rq=unit(lat-hd_q*lat.dot(hd_q)); uq=unit(rq.cross(hd_q))
    capsule('F_IdleWrist',Wq,Wq+hd_q*(.075*sc),.028*sc,.034*sc,SKIN,seg=16,capn=5)
    pc_q=Wq+hd_q*(.088*sc)
    ellipsoid('F_IdlePalm',pc_q,(.043*sc,.052*sc,.026*sc),(rq,hd_q,uq),SKIN,seg=26,rings=12)
    for k,off in enumerate((-.030,-.010,.010,.030)):
        p0=pc_q+hd_q*(.032*sc)+rq*(off*sc)+uq*(.004*sc)
        p1=p0+hd_q*(.020*sc)+uq*(.006*sc)
        p2=p0+hd_q*(.034*sc)+uq*(.015*sc)
        p3=p0+hd_q*(.038*sc)+uq*(.027*sc)
        tube('F_IdleFinger'+str(k),[p0,p1,p2,p3],[.0105*sc,.0100*sc,.0090*sc,.0072*sc],SKIN,seg=10)
        ellipsoid('F_IdleNail'+str(k),p3+uq*(.003*sc),(.0055*sc,.008*sc,.0025*sc),(rq,unit(p3-p2),uq),NAIL,seg=16,rings=8)
    tq_side=1 if (Pq-pc_q).dot(rq)>=0 else -1
    q0=pc_q+rq*(tq_side*.033*sc)+hd_q*(.004*sc)+uq*(.008*sc)
    q1=q0+hd_q*(.020*sc)+uq*(.012*sc)+rq*(tq_side*.008*sc)
    q2=q1+hd_q*(.024*sc)+uq*(.020*sc)
    tube('F_IdleThumb',[q0,q1,q2],[.016*sc,.0135*sc,.0098*sc],SKIN,seg=11)
    ellipsoid('F_IdleThumbNail',q2+uq*(.004*sc),(.006*sc,.0085*sc,.0026*sc),(rq,unit(q2-q1),uq),NAIL,seg=16,rings=8)
    # ---------------- neck & head ----------------
    hc=Jp['head']+UP*(.006*sc)
    hxy=Vector((H.x-hc.x,H.y-hc.y,0.0))
    if hxy.length<1e-4: hxy=fwd.copy()
    Fh=unit(unit(hxy)*1.0+Vector((0,0,-.34)))
    Rh=unit(Fh.cross(UP)); Uh=unit(Rh.cross(Fh))
    nbase=Jp['neck']-UP*(.015*sc)
    capsule('F_Neck',nbase,hc-Fh*(.042*sc)-Uh*(.062*sc),.051*sc,.048*sc,SKIN,seg=20,capn=6)
    ellipsoid('F_Skull',hc,(.080*sc,.093*sc,.106*sc),(Rh,Fh,Uh),SKIN,seg=44,rings=26)
    ellipsoid('F_Jaw',hc+Fh*(.024*sc)-Uh*(.060*sc),(.063*sc,.068*sc,.059*sc),(Rh,Fh,Uh),SKIN,seg=34,rings=18)
    ellipsoid('F_Chin',hc+Fh*(.060*sc)-Uh*(.083*sc),(.030*sc,.026*sc,.023*sc),(Rh,Fh,Uh),SKIN,seg=28,rings=14)
    # eyes
    for sgn in (-1,1):
        ec=hc+Fh*(.084*sc)+Uh*(.020*sc)+Rh*(sgn*.034*sc)
        ellipsoid('F_EyeWhite'+str(sgn),ec,(.0172*sc,.0100*sc,.0098*sc),(Rh,Fh,Uh),EYE_W,seg=26,rings=14)
        ic=ec+Fh*(.0075*sc)-Uh*(.0032*sc)+Rh*(sgn*.0020*sc)
        ellipsoid('F_Iris'+str(sgn),ic,(.0090*sc,.0052*sc,.0090*sc),(Rh,Fh,Uh),IRIS,seg=24,rings=14)
        ellipsoid('F_Pupil'+str(sgn),ic+Fh*(.0038*sc),(.0043*sc,.0028*sc,.0045*sc),(Rh,Fh,Uh),PUPIL,seg=20,rings=12)
        ellipsoid('F_EyeHi'+str(sgn),ic+Fh*(.0060*sc)+Rh*(sgn*.0022*sc)+Uh*(.0030*sc),(.0014*sc,.0009*sc,.0014*sc),(Rh,Fh,Uh),mkmat('F_EyeSpark','#f7efdf',rough=.2,emission='#f7efdf',emstr=.1),seg=12,rings=8)
        lp=[ec+Rh*(sgn*t*.020*sc)+Uh*(.0098*sc+.0040*sc*(1-t*t))-Fh*(.0015*sc) for t in (-1,-.5,0,.5,1)]
        tube('F_Lash'+str(sgn),lp,[.0026*sc,.0031*sc,.0032*sc,.0029*sc,.0020*sc],BROW,seg=7)
        bp=[hc+Fh*(.091*sc)+Uh*(.054*sc+(.005*sc if -.45<t<.75 else 0))+Rh*(sgn*(.012+.050*t)*sc) for t in (-1,-.45,.15,.75,1.0)]
        tube('F_Brow'+str(sgn),bp,[.0066*sc,.0068*sc,.0062*sc,.0048*sc,.0028*sc],BROW,seg=8)
    # nose: narrow bridge, small tip, alar wings
    ellipsoid('F_NoseBridge',hc+Fh*(.095*sc)+Uh*(.014*sc),(.014*sc,.025*sc,.038*sc),(Rh,Fh,Uh),SKIN,seg=26,rings=14)
    ellipsoid('F_NoseTip',hc+Fh*(.122*sc)-Uh*(.021*sc),(.0185*sc,.022*sc,.017*sc),(Rh,Fh,Uh),SKIN,seg=26,rings=14)
    for sgn in (-1,1):
        ellipsoid('F_NoseWing'+str(sgn),hc+Fh*(.111*sc)-Uh*(.032*sc)+Rh*(sgn*.013*sc),(.010*sc,.015*sc,.011*sc),(Rh,Fh,Uh),SKIN,seg=20,rings=10)
        ellipsoid('F_Nostril'+str(sgn),hc+Fh*(.116*sc)-Uh*(.038*sc)+Rh*(sgn*.010*sc),(.0046*sc,.0075*sc,.0038*sc),(Rh,Fh,Uh),SKIN_D,seg=14,rings=8)
    # mouth
    mc=hc+Fh*(.092*sc)-Uh*(.056*sc)
    ellipsoid('F_UpperLip',mc+Uh*(.004*sc),(.025*sc,.010*sc,.0055*sc),(Rh,Fh,Uh),LIP,seg=24,rings=10)
    ellipsoid('F_LowerLip',mc-Uh*(.006*sc),(.022*sc,.011*sc,.0065*sc),(Rh,Fh,Uh),LIP,seg=24,rings=10)
    ml=[mc+Fh*(.009*sc)+Uh*(.002*sc*(1-t*t))+Rh*(t*.024*sc) for t in (-1,-.4,0,.4,1)]
    tube('F_MouthLine',ml,[.0022*sc,.0018*sc,.0016*sc,.0018*sc,.0022*sc],mkmat('F_MouthDark','#6f3b30',rough=.6),seg=6)
    # ears
    for sgn in (-1,1):
        earc=hc+Rh*(sgn*.079*sc)-Fh*(.008*sc)-Uh*(.004*sc)
        ellipsoid('F_Ear'+str(sgn),earc,(.012*sc,.022*sc,.032*sc),(Rh,Fh,Uh),SKIN,seg=24,rings=14)
        ellipsoid('F_EarIn'+str(sgn),earc+Rh*(sgn*.006*sc)+Fh*(.003*sc),(.0055*sc,.013*sc,.022*sc),(Rh,Fh,Uh),SKIN_D,seg=18,rings=10)
    # hair: short, swept back with a few ridges
    ellipsoid('F_HairBack',hc-Fh*(.032*sc)+Uh*(.050*sc),(.085*sc,.092*sc,.076*sc),(Rh,Fh,Uh),HAIR,seg=40,rings=22)
    ellipsoid('F_HairTop',hc+Fh*(.006*sc)+Uh*(.100*sc),(.074*sc,.083*sc,.036*sc),(Rh,Fh,Uh),HAIR,seg=34,rings=18)
    ellipsoid('F_HairFringe',hc+Fh*(.046*sc)+Uh*(.097*sc),(.058*sc,.030*sc,.023*sc),(Rh,Fh,Uh),HAIR,seg=30,rings=16)
    for sgn in (-1,1):
        ellipsoid('F_Sideburn'+str(sgn),hc+Rh*(sgn*.077*sc)+Uh*(.004*sc),(.010*sc,.020*sc,.036*sc),(Rh,Fh,Uh),HAIR,seg=22,rings=12)
    for j,off in enumerate((-.052,-.026,0.0,.026,.052)):
        path=[hc+Rh*(off*sc)+Fh*(f*sc)+Uh*(u*sc) for f,u in ((.060,.100),(.020,.114),(-.022,.118),(-.060,.111),(-.088,.096))]
        tube('F_HairRidge'+str(j),path,[.0050*sc,.0066*sc,.0070*sc,.0060*sc,.0042*sc],HAIR_H,seg=8)
    ellipsoid('F_Quiff',hc+Fh*(.048*sc)+Uh*(.111*sc)-Rh*(.008*sc),(.036*sc,.038*sc,.017*sc),(Rh,Fh,Uh),HAIR,seg=26,rings=12)
    print('FIG built joints; sc',round(sc,3),'pull',ps,'H',[round(x,2) for x in H])
