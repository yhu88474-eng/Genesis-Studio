"""R58 world-space full-body door-pull solver. Inputs: handle world (from hinged door), camera projection, stature, stance; outputs 3D joints + 2D projected joints. No manual joints."""
import json, math, numpy as np
L={'torso':.24,'cn':.07,'nh':.10,'upper':.18,'fore':.16,'hand':.10,'thigh':.26,'shin':.25,'foot':.045,'sh_fwd':.11,'sh_up':.04,'hip_off':.05}
UP=np.array([0,0,1.0])
def unit(v):
    n=float(np.linalg.norm(v)); return np.asarray(v,float)/n if n>1e-9 else np.array([1.,0,0])
def solve_ik3(root,target,l1,l2,prefer):
    root=np.asarray(root,float); target=np.asarray(target,float); v=target-root; d=max(1e-9,float(np.linalg.norm(v))); dmax=(l1+l2)*.995; t=target.copy()
    if d>dmax: t=root+v/d*dmax; v=t-root; d=dmax
    a=(l1*l1-l2*l2+d*d)/(2*d); h=math.sqrt(max(0.0,l1*l1-a*a)); u=v/d; m=root+u*a
    # arbitrary perpendicular
    ref=np.array([0,0,1.0]) if abs(u[2])<.9 else np.array([0,1.0,0]); p=unit(np.cross(u,ref)); q=np.cross(u,p)
    e1=m+p*h; e2=m-p*h; e=(e1 if prefer(e1,e2) else e2); return e,t
def project(P,cam,W,H):
    M=np.asarray(cam['matrix_world'],float); R=M[:3,:3]; loc=M[:3,3]; C=R.T@(np.asarray(P,float)-loc); x,y,z=C[0],C[1],-C[2]
    f=W*float(cam['lens'])/float(cam['sensor_width']); return [W/2+f*x/z,H/2-f*y/z,float(z)]
def solve_pose(proj,stature=1.72,stance=1.0,handle_override=None,angle_override=None):
    s=float(stature); side=int(proj['side']); H=np.array(proj['handle_world'] if handle_override is None else handle_override,float); H[2]=float(proj['handle_world'][2]) if handle_override is None else H[2]
    angle=float(proj.get('door_angle_deg',64) if angle_override is None else angle_override); brace=float(np.clip(angle/64.0,0,1)); stance=float(stance)
    # car forward +X; person stands near-side/rear of handle. anchor -> handle horizontal direction:
    f0=np.array([.45,-side*.25]); f0=f0/np.linalg.norm(f0); f=np.array([f0[0],f0[1],0.0]); rnear=np.array([-side*f0[1],side*f0[0],0.0])
    dist=float(np.clip(.46*(s/1.72),.40,.58)); anchor=np.array([H[0]-f[0]*dist,H[1]-f[1]*dist,0.0])
    foot_h=L['foot']*s; legsum=(L['thigh']+L['shin'])*s; armtot=(L['upper']+L['fore']+L['hand'])*s
    # feet: pull side back/outside-near, other forward
    st=stance*(1.0+0.08*brace); front=(.10+.035*brace)*s*st; back=(.11+.04*brace)*s*st; lat=(.06+.025*brace)*s*st
    foot_p=anchor - f*back + rnear*lat; foot_o=anchor + f*front - rnear*lat
    ank_p=foot_p+UP*foot_h; ank_o=foot_o+UP*foot_h
    pelvis_xy=anchor.copy()
    for _ in range(9):
        base_z=(.525-.025*brace-.015*max(0,stance-1))*s
        # max feasible pelvis z from both legs
        lim=[]
        for ank,hip_side in ((ank_p,1),(ank_o,-1)):
            hip_xy=pelvis_xy[:2]+rnear[:2]*hip_side*L['hip_off']*s; hd=float(np.linalg.norm(hip_xy-ank[:2])); lim.append(float(ank[2])+math.sqrt(max(0.0,(.975*legsum)**2-hd*hd)))
        pz=max(.34*s,min(base_z,min(lim))); pelvis=np.array([pelvis_xy[0],pelvis_xy[1],pz])
        # torso lean back from handle
        lean=(.03+.045*brace+.018*max(0,stance-1))*s
        chest=pelvis - f*lean + UP*L['torso']*s; neck=chest+UP*L['cn']*s - f*.01*s; head=neck+UP*L['nh']*s+f*.02*s
        sh_p=chest + rnear*L['sh_fwd']*s + UP*L['sh_up']*s + f*.02*s; sh_o=chest - rnear*L['sh_fwd']*s + UP*L['sh_up']*s
        # reach check; if too far move anchor/pelvis toward handle and retry
        maxr=.965*armtot; rr=float(np.linalg.norm(H-sh_p))
        if rr>maxr:
            shift=min(.5*(rr-maxr)+.004,.09); anchor=anchor+f*shift; foot_p=anchor-f*back+rnear*lat; foot_o=anchor+f*front-rnear*lat; ank_p=foot_p+UP*foot_h; ank_o=foot_o+UP*foot_h; pelvis_xy=anchor.copy(); continue
        break
    # pull arm: palm at handle; wrist set back along shoulder->handle; hand bone fixed
    hd=unit(H-sh_p); wr_p=H-hd*L['hand']*s
    el_p,w_act=solve_ik3(sh_p,wr_p,L['upper']*s,L['fore']*s,lambda a,b:a[2]<b[2]); palm_p=H.copy()
    # idle arm: relaxed slightly bent, down/back/outside; full lengths
    wr_target=sh_o-UP*.200*s-f*.090*s-rnear*.030*s
    el_o,w_o=solve_ik3(sh_o,wr_target,L['upper']*s,L['fore']*s,lambda a,b:float(np.dot(a-sh_o,f))<float(np.dot(b-sh_o,f)))
    palm_o=w_o+unit(w_o-el_o)*L['hand']*s
    # hips/legs: pull side near, other far
    hip_p=pelvis+rnear*L['hip_off']*s; hip_o=pelvis-rnear*L['hip_off']*s
    kn_p,an_p=solve_ik3(hip_p,ank_p,L['thigh']*s,L['shin']*s,lambda a,b:float(np.dot(a-hip_p,f))>float(np.dot(b-hip_p,f)))
    kn_o,an_o=solve_ik3(hip_o,ank_o,L['thigh']*s,L['shin']*s,lambda a,b:float(np.dot(a-hip_o,f))>float(np.dot(b-hip_o,f)))
    ps='r' if side<0 else 'l'; os='l' if side<0 else 'r'
    J={'head':head,'neck':neck,'chest':chest,'pelvis':pelvis}
    J[f'shoulder_{ps}']=sh_p; J[f'shoulder_{os}']=sh_o; J[f'elbow_{ps}']=el_p; J[f'elbow_{os}']=el_o; J[f'wrist_{ps}']=w_act; J[f'wrist_{os}']=w_o; J[f'palm_{ps}']=palm_p; J[f'palm_{os}']=palm_o
    J[f'hip_{ps}']=hip_p; J[f'hip_{os}']=hip_o; J[f'knee_{ps}']=kn_p; J[f'knee_{os}']=kn_o; J[f'ankle_{ps}']=an_p; J[f'ankle_{os}']=an_o
    # support / COM (weights); f,r basis
    w={'head':.08,'neck':.02,'chest':.24,'pelvis':.22,'shoulder_l':.02,'shoulder_r':.02,'elbow_l':.025,'elbow_r':.025,'wrist_l':.015,'wrist_r':.015,'palm_l':.01,'palm_r':.01,'hip_l':.04,'hip_r':.04,'knee_l':.05,'knee_r':.05,'ankle_l':.03,'ankle_r':.03}
    com=sum(J[k]*w[k] for k in J)/sum(w.values()); cf=float(np.dot(com-anchor,f)); cr=float(np.dot(com-anchor,rnear));
    a1=float(np.dot(ank_p-anchor,f)); a2=float(np.dot(ank_o-anchor,f)); b1=float(np.dot(ank_p-anchor,rnear)); b2=float(np.dot(ank_o-anchor,rnear))
    # footprint extents (+/- 0.10m along facing, +/- 0.06m lateral)
    fmin=min(a1,a2)-.07; fmax=max(a1,a2)+.16; rmin=min(b1,b2)-.07; rmax=max(b1,b2)+.07
    support=bool(fmin<=cf<=fmax and rmin<=cr<=rmax)
    metrics={'palm_err_m':round(float(np.linalg.norm(palm_p-H)),5),'ankle_l_z_err_m':round(abs(J['ankle_l'][2]-foot_h),5),'ankle_r_z_err_m':round(abs(J['ankle_r'][2]-foot_h),5),'com_support':support,'com_f':round(cf,3),'com_r':round(cr,3),'stance_m':round(float(np.linalg.norm(ank_p[:2]-ank_o[:2])),3),'anchor_handle_dist_m':round(float(np.linalg.norm(H[:2]-anchor[:2])),3),'shoulder_handle_m':round(float(np.linalg.norm(H-sh_p)),3),'arm_length_m':round(armtot,3),'pull_side':ps,'gaze_down_deg':round(math.degrees(math.atan2(head[2]-H[2],max(1e-6,float(np.linalg.norm(H[:2]-head[:2]))))),1),'head_z':round(float(head[2]),3),'handle_z':round(float(H[2]),3)}
    return J,metrics
def project_pose(J,proj,W=1280,H=720):
    cam=proj['camera']; P={k:project(v,cam,W,H) for k,v in J.items()}
    return P,{'camera':cam,'resolution':[W,H],'world_joints':{k:[round(float(x),4) for x in v] for k,v in J.items()},'px_joints':{k:[round(v[0],2),round(v[1],2)] for k,v in P.items()}}
