"""Build Hindsight's player from cross sections, in yards. Run with bpy 4.3 and Pillow."""
from pathlib import Path
from math import sin, cos, pi, sqrt, exp
import bpy, struct, sys
from mathutils import Vector
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
out = root / "Assets/Resources/Hindsight"
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

# Palette indices are shared with Athlete.shader. Local +Y becomes Unity +Z.
KIT, TRIM, RUBBER, PANTS, SKIN, SHELL, METAL, VISOR, SEAM, LINING = range(10)
materials = []
for name, color, rough, metal in [
    ("Royal", "063889", .72, 0), ("Gold", "ffb822", .55, 0),
    ("Carbon", "141723", .46, 0), ("Pearl", "eef2f6", .62, 0),
    ("Skin", "834932", .52, 0), ("Lacquer", "093c92", .2, .3),
    ("Titanium", "818895", .29, .79), ("Smoke", "213752", .092, .48),
    ("Thread", "b8c4d2", .68, 0), ("Liner", "242637", .78, 0)]:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = [((c/255+.055)/1.055)**2.4 for c in bytes.fromhex(color)] + [1]
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    materials.append(m)

joints = {"hips": (0,0,1.01), "chest": (0,0,1.1), "head": (0,.025,1.702)}
for s in [-1,1]:
    for name, point in zip(("thigh","calf","shoe","arm","fore","hand"), [
            (.117*s,0,1.01), (.117*s,0,.548), (.117*s,0,.092),
            (.263*s,0,1.568), (.315*s,0,1.228), (.316*s,0,.935)]):
        joints[name+str(s)] = point
# Secondary pivots preserve limb volume even in deep flexion. See AthleteSkin.Apply.
helpers = {}
for side in ("-1","1"):
    for label,a,b,blend in (("knee","thigh"+side,"calf"+side,.5),
                            ("pad","chest","arm"+side,.35),
                            ("elbow","arm"+side,"fore"+side,.5)):
        joints[label+side]=joints[b]
        helpers[label+side]=(a,b,blend)
verts, faces, tags, weights = [], [], [], []

def grid(rows, tag, bone, closed=True, caps=False):
    n = len(rows[0])
    start = len(verts)
    for i,row in enumerate(rows):
        for p in row:
            verts.append(tuple(p))
            weights.append(bone(p) if callable(bone) else (bone,bone,0))
        if i:
            a = start+(i-1)*n
            for j in range(n if closed else n-1):
                k = (j+1)%n
                faces.append((a+j,a+j+n,a+k+n,a+k))
                tags.append(tag)
    if caps:
        faces.extend([tuple(range(start,start+n)),tuple(reversed(range(len(verts)-n,len(verts))))])
        tags.extend([tag,tag])

def loft(bone, tag, x, profile, n=20, span=(-pi,pi), shape=None):
    closed = span == (-pi,pi)
    rows = []
    for z,w,d,y,*offset in profile:
        row = []
        for j in range(n):
            a = span[0]+(span[1]-span[0])*j/(n if closed else n-1)
            p = (x+w*sin(a)+(offset or [0])[0], y+d*cos(a), z)
            row.append(shape(p,a) if shape else p)
        rows.append(row)
    grid(rows,tag,bone,closed,closed)

def oval(bone,tag,xyz,size,n=12):
    x,y,z = xyz
    w,d,h = size
    loft(bone,tag,x,[(z+h*sin(a),w*cos(a),d*cos(a),y)
         for a in [-1.51,-1.1,-.65,0,.65,1.1,1.51]],n)

def tube(bone,tag,r,points,n=6):
    path = list(map(Vector,points))
    axis = Vector((0,0,1))
    rows = []
    for i,p in enumerate(path):
        t = (path[min(i+1,len(path)-1)]-path[max(i-1,0)]).normalized()
        if abs(axis.dot(t))>.97:
            axis = Vector((1,0,0))
        b = axis.cross(t).normalized()
        axis = t.cross(b)
        rows.append([p+r*(cos(2*pi*j/n)*axis+sin(2*pi*j/n)*b) for j in range(n)])
    grid(rows,tag,bone,True,True)

def waist(p):
    return ("hips","chest",max(0,min(1,(p[2]-1.023)/.165)))

# Compression pants, belt, shaped shoulder pads and jersey folds.
loft("hips",PANTS,0,[(.898,.128,.092,-.005),(.942,.188,.139,-.018),(.977,.215,.15,-.022),(1.014,.217,.152,-.017),(1.05,.208,.142,-.01),(1.111,.181,.125,0)])
loft("hips",RUBBER,0,[(1.052,.208,.147,-.01),(1.098,.196,.14,-.005)])
for i in range(8):
    a = (i+.5)*pi/4
    loft("hips",PANTS,0,[(1.047,.211,.15,-.01),(1.106,.199,.143,-.005)],4,(a-.065,a+.065))
for tag,w,d,h,y in [(LINING,.036,.012,.023,.14),(METAL,.031,.009,.019,.147),(RUBBER,.023,.007,.013,.151)]:
    loft('hips',tag,0,[(1.076+h*t,w*(.88 if abs(t)==1 else 1),d,y)
                        for t in (-1,-.81,.81,1)],12)
tube('hips',METAL,.0026,[(-.026,.157,1.075),(.008,.161,1.075),(.025,.156,1.077)],6)
for s in (-1,1):
    for a in (.37,.53,.69):
        oval('hips',LINING,(s*.203*sin(a),.146*cos(a)-.006,1.074),(.005,.005,.004),8)
body = [(1.088,.197,.14,0),(1.098,.21,.151,0),(1.108,.217,.154,.001),
        (1.123,.203,.146,.002),(1.14,.208,.153,.003),(1.158,.196,.143,0),
        (1.194,.201,.15,0),(1.225,.199,.148,-.003),(1.278,.215,.154,-.004),
        (1.335,.233,.165,-.002),(1.385,.251,.18,.001),(1.422,.267,.188,.002),
        (1.48,.279,.193,.003),(1.527,.283,.19,.003),(1.571,.288,.179,.003),
        (1.61,.28,.16,.001),(1.641,.258,.144,.004),(1.666,.219,.13,.006),
        (1.681,.143,.117,.008),(1.683,.085,.092,.009)]
def fabric(p,a):
    x,y,z=p
    # Diagonal folds compress at the belt and armpits.
    tension=max(0,min(1,(1.4-z)*4.7))
    ripple = tension*(.005*sin(7*a+35*z)+.004*sin(82*z+5*sin(3*a)+a)
                      +.003*cos(123*z+3*sin(4*a)+3*a))
    ripple+=.002*sin(5*a+z*49)*abs(sin(a))**3
    # Taut bridge across two rigid chest plates. A shallow center channel and
    # eased lower rim break up the otherwise cylindrical cross section.
    front=max(0,cos(a))
    back=max(0,-cos(a))
    side=abs(sin(a))
    plate=exp(-((z-1.51)/.121)**4)
    ripple+=plate*front*(.016*exp(-((abs(x)-.128)/.098)**2)-.006*exp(-(x/.023)**2))
    ripple+=.013*plate*back*(side**.85)-.006*back*plate*exp(-(x/.029)**2)
    under=z-1.365-.024*front-.024*side**2
    ripple+=front*(.004*exp(-(under/.012)**2)-.006*exp(-((under+.015)/.012)**2))
    # The panels draw up into the armpit. Stagger folds so they bunch on
    # different bias lines on the two flanks.
    for i in range(3):
        line=z-1.227-.053*i-(.14-.016*i)*side**2-.014*sin(3*a+i)
        taper=side**1.7*exp(-((side-.82)/.31)**2)
        ripple+=taper*(.009*exp(-(line/.011)**2)-.005*exp(-((line+.015)/.01)**2))
    seam=abs(cos(a))-.417-.093*sin(12*z)
    ripple+=side**2*(.0026*exp(-(seam/.023)**2)-.0021*exp(-((seam-.047)/.024)**2))
    # Stretch across the rib cage, then bunch diagonally above the belt.
    ripple+=.009*exp(-((z-1.218-.028*sin(3*a))/.013)**2)
    ripple-=.005*exp(-((z-1.243-.033*sin(3*a))/.014)**2)
    ripple+=.006*exp(-((z-1.328-.061*cos(2*a))/.013)**2)
    ripple+=.005*exp(-((z-1.409-.023*sin(4*a))/.012)**2)
    # The jersey opening descends into the ribbed V. Leaving the original
    # round top here filled the neckline in when the runner bent forward.
    opening=max(0,min(1,(z-1.558)/.126))**1.6
    return x+ripple*sin(a),y+ripple*cos(a)-.025*opening*max(0,cos(a))**6,z+.2*ripple-.077*opening*max(0,cos(a))**6
sections=[]
for first,second in zip(body,body[1:]):
    count=max(1,round((second[0]-first[0])/.0065))
    sections.extend([tuple(a+(b-a)*j/count for a,b in zip(first,second)) for j in range(count)])
body_start=len(verts)
loft(waist,KIT,0,sections+[body[-1]],84,shape=fabric)
# Keep all attached panels in the same morph range as the fabric. Every
# piping vertex then follows the same gather and compression displacement.
def jersey_point(z,a,lift=0):
    for low,high in zip(body,body[1:]):
        if low[0]<=z<=high[0]:
            t=(z-low[0])/(high[0]-low[0])
            w,d,y=[b+(c-b)*t for b,c in zip(low[1:],high[1:])]
            return fabric(((w+lift)*sin(a),y+(d+lift)*cos(a),z),a)
    raise ValueError(z)
for s in (-1,1):
    # Insets frame the breathable side gusset. The angled yoke is sewn over
    # the upper chest and stops at the joint of the pad and sleeve.
    for end in (1,-1):
        for shift,rad in [(-.014,.0015),(.016,.0011)]:
            seam=[]
            for j in range(38):
                z=1.102+j*.009
                a=s*(pi/2-end*(.448+.092*sin(z*12)+shift))
                seam.append(jersey_point(z,a,.001))
            tube(waist,LINING if shift<0 else KIT,rad,seam,5)
        for rise,tag in [(0,KIT),(.006,LINING)]:
            stitch=[]
            for j in range(29):
                t=j/28
                a=s*(.36+.61*t)
                if end<0: a=pi-a
                stitch.append(jersey_point(1.592-.046*t+.026*t*t+rise,a,.0016))
            tube(waist,tag,.0015,stitch,5)
body_end=len(verts)
sleeve_indices=set()
loft("chest",SKIN,0,[(1.573,.118,.13,.019),(1.635,.105,.11,.024),(1.695,.093,.092,.029),(1.77,.092,.093,.036)],32)
def collar(p,a):
    x,y,z=p
    # Ribbing sits against the V rather than cutting across the sternum.
    return (x,y*(1-.32*max(-cos(a),0)),z-.082*max(cos(a),0)**6-.02*max(-cos(a),0))
for tag,offset,lift in [(LINING,-.004,.002),(TRIM,.001,0),(RUBBER,.014,0)]:
    loft("chest",tag,0,[(1.65+offset,.154+lift,.193+lift,0),(1.671+offset,.135+lift,.18+lift,0),
        (1.691+offset,.111+lift,.114+lift,0)],64,shape=collar)
# Raised stitched tab with an original H monogram at the base of the neckline.
for color,scale,y in [(TRIM,1,.203),(LINING,.81,.205)]:
    grid([[((u-.5)*scale*w,y-.002*abs(u-.5),1.579+scale*z)
           for u in (0,.25,.5,.75,1)] for z,w in [(.021,.043),(-.007,.04),(-.021,.012)]],color,'chest',False)
for x0 in (-.006,.006):
    tube('chest',PANTS,.002,[(x0-.002,.207,1.573),(x0+.002,.207,1.588)],5)
tube('chest',PANTS,.002,[(-.006,.207,1.58),(.006,.207,1.58)],5)
for s in (-1,1):
    tag=str(s)
    arm,fore,hand = [k+tag for k in ("arm","fore","hand")]
    thigh,calf,shoe = [k+tag for k in ("thigh","calf","shoe")]
    x=.117*s
    knee,pad,elbow = [k+tag for k in ("knee","pad","elbow")]
    def hip(p):
        # The front of the kneecap tracks the angle bisector. The fabric behind
        # the joint folds toward the leg bones sooner so it does not balloon.
        y,z=p[1:3]
        reach=.081+.035*cos(12*y)
        if z<.548:
            return knee,calf,min(1,(.548-z)/.078)
        if z<.69:
            return knee,thigh,min(1,(z-.548)/reach)
        return (thigh,"hips",max(0,min(1,(p[2]-.846)/.203)))
    def tailoring(p,a):
        u,v,z=p
        seam=.0034*cos(136*z+2*sin(a*3))*exp(-((z-.659)/.055)**2)
        quad=.009*exp(-((z-.80)/.09)**2)*cos(3*a+s*.56)
        # Rounded rectangular thigh insert underneath the stretched fabric.
        a4=((a-s*.18)/.78)**4+((z-.803)/.091)**4
        pad=.0145*exp(-a4)+.003*exp(-((a4-1.2)/.48)**2)
        # Separate the kneecap insert, lateral quad and tendon silhouette.
        cap=(a/.91)**4+((z-.554)/.061)**4
        pad+=.008*exp(-cap)+.002*exp(-((cap-1.22)/.49)**2)
        seam+=.004*exp(-((z-.619-.02*cos(2*a))/.063)**2)*sin(155*z+2*sin(4*a))
        seam+=.0046*exp(-((z-.928+.064*sin(a*s))/.067)**2)*sin(141*z+4*sin(2*a+s))
        seam+=.0021*exp(-((z-.472)/.014)**2)
        inner=exp(-((z-.72)/.109)**2-((a+s*.93)/.49)**2)
        outer=exp(-((z-.831)/.113)**2-((a-s*1.08)/.63)**2)
        quad+=.008*inner+.006*outer
        return u+sin(a)*(seam+quad*.72+pad),v+cos(a)*(seam+quad+pad),z
    leg=[(.455,.081,.087,-.002),(.473,.081,.086,-.002),(.492,.083,.092,0),
         (.508,.085,.094,.004),(.525,.086,.097,.008),(.546,.086,.1,.011),
         (.566,.087,.103,.01),(.587,.089,.106,.008),(.608,.09,.107,.005),
         (.63,.093,.11,.003),(.65,.095,.112,.002),(.666,.096,.115,.002),
         (.69,.10,.12,.002),(.718,.105,.128,.003),(.763,.113,.139,0),
         (.81,.117,.144,0),(.857,.121,.148,-.004),(.898,.12,.151,-.008),
         (.924,.118,.155,-.015),(.948,.114,.152,-.019),(.973,.109,.147,-.019),
         (1.008,.098,.136,-.018),(1.058,.07,.106,-.012)]
    leg=[tuple(u+(v-u)*k/3 for u,v in zip(a,b))
         for a,b in zip(leg,leg[1:]) for k in range(3)]+[leg[-1]]
    loft(hip,PANTS,x,leg,40,shape=tailoring)
    for color,width in [(KIT,.195),(TRIM,.06)]:
        a=s*pi/2
        lift=.001 if color==KIT else .002
        loft(hip,color,x,[(z,w+lift,d+lift,y) for z,w,d,y in leg if .49<z<1.05],
            7,(a-width,a+width),shape=tailoring)

    # A bonded edge at the bottom of the football pants.
    for z in (.461,.468):
        loft(hip,SEAM,x,[(z,.0825,.088,-.002),(z+.002,.0825,.088,-.002)],36)
    # Contoured knee insert and double-needle seam on the pants.
    for z in [.702,.707]:
        tube(hip,SEAM,.0013,[(x+.104*sin(a*.125),.003+.127*cos(a*.125),z+.014*cos(a*.125)) for a in range(-10,11)],4)
    def inseam(z,w,d,y):
        a=-.86*s
        return tailoring((x+(w+.001)*sin(a),y+(d+.001)*cos(a),z),a)
    tube(hip,SEAM,.0019,[inseam(*row) for row in leg if .623<row[0]<.921],5)
    def stocking(p,a):
        u,v,z=p
        gastro=exp(-((z-.368-.022*s*sin(a))/.063)**2)
        return u+.003*gastro*sin(a),v-.008*gastro*(1-.74*cos(2*a))*max(-cos(a),0),z
    def sock_cuff(p):
        # Share the pant hem's knee deformation to keep the sock below it
        # during a planted turn with a deeply flexed knee.
        if p[2]<.414: return calf,calf,0.
        return hip(p)
    loft(sock_cuff,KIT,x,[(.19,.047,.053,-.005),(.211,.054,.064,-.008),(.229,.054,.068,-.01),(.27,.062,.077,-.014),
        (.314,.072,.089,-.018),(.343,.077,.094,-.02),(.382,.081,.093,-.016),
        (.403,.08,.093,-.013),(.441,.073,.081,-.006),(.47,.064,.068,0),(.482,.061,.065,0)],28,shape=stocking)
    for z,h,c in [(.44,.011,TRIM),(.424,.011,PANTS),(.453,.009,PANTS)]:
        loft(sock_cuff,c,x,[(z,.078,.087,-.007),(z+h,.077,.086,-.006)],28)
    def sock(p):
        return (calf,shoe,max(0,min(1,(.202-p[2])/.10)))
    loft(sock,PANTS,x,[(.092,.044,.047,0),(.134,.047,.052,0),(.16,.057,.061,0),
        (.17,.06,.064,0),(.184,.058,.066,-.003),(.205,.06,.071,-.007),
        (.211,.061,.072,-.008),(.213,.054,.064,-.008)],28)
    def boot(p,a):
        u,v,z=p
        # Anatomical last. The medial arch scoops inward above the shank.
        arch=exp(-((v-.045)/.055)**2)*max(0,-s*sin(a))**3
        return u-.014*s*cos(a)+s*.011*arch, v, z
    upper=[(.026,.068,.156,.069),(.039,.074,.169,.073),(.051,.075,.17,.073),
        (.059,.074,.168,.072),(.066,.072,.161,.069),(.078,.069,.151,.062),
        (.086,.067,.135,.049),(.103,.065,.117,.028),(.125,.062,.095,.008),
        (.139,.062,.083,.001),(.154,.063,.071,-.006)]
    loft(shoe,RUBBER,x,upper,36,shape=boot)
    def vamp(a,z,lift=0):
        for lo,hi in zip(upper,upper[1:]):
            if lo[0]-1e-8<=z<=hi[0]+1e-8:
                w,d,c=[u+(v-u)*(z-lo[0])/(hi[0]-lo[0]) for u,v in zip(lo[1:],hi[1:])]
                return boot((x+(w+lift)*sin(a),c+(d+lift)*cos(a),z),a)
    def plate(p,a):
        u,v,z=boot(p,a)
        return u,v,z+.014*max(0,cos(a))**12+.004*max(0,-s*sin(a))**6
    loft(shoe,TRIM,x,[(.019,.068,.16,.071),(.023,.074,.165,.072),(.036,.076,.17,.073)],36,shape=plate)
    loft(shoe,METAL,x,[(.034,.0765,.17,.073),(.038,.077,.171,.073),(.041,.076,.17,.073)],36,shape=plate)
    # Under-plate spines and replaceable stud tips. Preserve both contact
    # heights and the original motion solver's .190 yard toe pivot.
    for k in (-1,1):
        for y,w in [(-.047,.036),(.007,.041),(.095,.045),(.141,.048),(.190,.039)]:
            sx=x+k*w-.01*s*(y-.06)/.13
            loft(shoe,METAL,sx,[(.001,.007,.01,y),(.012,.009,.012,y),
                (.017,.014,.017,y),(.027,.017,.02,y)],7)
            loft(shoe,RUBBER,sx,[(.001,.0074,.0104,y),(.007,.009,.012,y)],7)
        tube(shoe,LINING,.005,[(x+k*w-.01*s*(y-.06)/.13,y,.019)
             for y,w in [(-.047,.036),(.007,.041),(.055,.025),(.095,.045),(.141,.048),(.190,.039)]])
    # Molded heel cup with a turned edge and a perforated toe guard.
    def heel(a):
        return .079+.034*max(0,-cos(a))**2
    angles=[1.45+(2*pi-2.9)*j/26 for j in range(27)]
    grid([[vamp(a,.041+(heel(a)-.041)*t,.0026) for a in angles]
          for t in (0,.3,.56,.82,1)],LINING,shoe,False)
    tube(shoe,SEAM,.0015,[vamp(a,heel(a),.003) for a in angles],5)
    angles=[i*.07 for i in range(-14,15)]
    def toe_edge(a):
        return .048+.022*cos(a*1.42)**2
    grid([[vamp(a,.046+(toe_edge(a)-.046)*t,.0025) for a in angles]
          for t in (0,.5,1)],LINING,shoe,False)
    tube(shoe,SEAM,.0013,[vamp(a,toe_edge(a),.0028) for a in angles],5)
    for i in range(-5,6):
        a=i*.095
        tube(shoe,RUBBER,.0018,[vamp(a+da,.059-.007*abs(a),.0026) for da in (-.022,.022)],5)
    for k in (-1,1):
        # The woven quarter panel sits under an integral lace stay.
        panel=[]
        for j in range(8):
            t=j/7
            z=.047+t*.078
            panel.append([vamp(k*(.83+.134*i-.34*t),z-.003*i*t,.002) for i in range(9)])
        grid(panel if k>0 else panel[::-1],KIT,shoe,False)
        for j in range(6):
            tube(shoe,LINING,.0021,[vamp(k*(.9+.17*j-.34*t),.048+(.074-.003*j)*t,.0034)
                                    for t in (0,.24,.5,.75,1)],5)
        tube(shoe,TRIM,.0023,[vamp(k*(.81+.12*i),.045+.00096*i,.0035) for i in range(12)],6)
    # Raised tongue, welted eyelets and crossed laces follow the curved upper.
    grid([[vamp(i*.105,z,.0055-.00008*i*i) for i in range(-6,7)]
          for z in (.074,.078,.086,.103,.114,.125,.139,.15)],LINING,shoe,False)
    for k in (-1,1):
        tube(shoe,KIT,.0048,[vamp(k*.55,z,.0036) for z in (.078,.086,.103,.125,.139,.144)])
        for j in range(6):
            z=.081+.011*j
            tube(shoe,METAL,.0016,[vamp(k*.535+.069*sin(i*pi/4),z+.0028*cos(i*pi/4),.008)
                                   for i in range(9)],5)
            if j<5:
                tube(shoe,PANTS,.0028,[vamp(k*(.535-1.07*t),z+.011*t,
                    .008+.004*sin(pi*t)+.002*k*sin(pi*t)) for t in (0,.2,.4,.6,.8,1)],6)
        tube(shoe,PANTS,.0028,[vamp(k*a,z,lift) for a,z,lift in
            [(.535,.136,.009),(.22,.138,.014),(.015,.141,.015),(.24,.147,.02),
             (.47,.146,.018),(.42,.142,.017),(.04,.14,.019),(.32,.134,.02),(.37,.125,.019)]])
    loft(sock,LINING,x,[(.104,.067,.092,.007),(.137,.066,.078,-.004),(.147,.063,.074,-.005)])
    loft(sock,RUBBER,x,[(.142,.066,.077,-.005),(.15,.065,.074,-.006),(.155,.057,.067,-.006)],24)
    # Distinct biceps and triceps heads flank a shallow lateral groove.
    x=s*.315
    def muscle(p,a):
        px,py,z=p
        outer=s*sin(a)
        front,back=max(cos(a),0),max(-cos(a),0)
        biceps=.014*exp(-((z-1.354+.022*outer)/.051)**2)*front**3
        triceps=.012*exp(-((z-1.381-.017*outer)/.067)**2)*back**2
        fascia=.006*exp(-((z-1.325)/.062)**2)*max(outer,0)**3
        divide=.005*exp(-((cos(a)+.12+(z-1.344)*2)/.16)**2)*max(outer,0)
        r=biceps+triceps+fascia-divide
        return px+r*sin(a),py+r*cos(a),z
    loft(arm,SKIN,x,[(1.267,.048,.057,0),(1.282,.063,.069,0),
        (1.294,.067,.076,.002,-s*.004),(1.304,.071,.079,.005,-s*.005),
        (1.319,.075,.082,.006,-s*.007),(1.336,.078,.086,.007,-s*.008),
        (1.352,.08,.087,.006,-s*.01),(1.368,.082,.088,.004,-s*.012),
        (1.384,.081,.087,.003,-s*.013),(1.401,.079,.085,.002,-s*.014),
        (1.417,.076,.083,.002,-s*.016),(1.5,.077,.084,0,-s*.027)],28,shape=muscle)
    def sleeve(p):
        u,v,z=p
        t=max(0,min(1,(z-1.463)/.135))
        return arm,pad,t*t*(3-2*t)
    sleeve_start=len(verts)
    def pad_surface(p,a):
        u,v,z=p
        # A stiff shell gives a flatter top and squarer front and rear corners.
        shaped=max(0,min(1,(z-1.473)/.097))
        square=.011*shaped*sin(2*a)**2
        gathers=.0046*sin(9*a+27*z)*exp(-((z-1.442)/.063)**2)
        edge=.005*exp(-((z-1.54-.013*cos(2*a))/.022)**2)
        join=-.003*exp(-((z-1.64+.009*cos(2*a))/.009)**2)
        r=gathers+edge+square+join
        return u+sin(a)*r,v+cos(a)*r,z+.002*cos(8*a)*exp(-((z-1.45)/.046)**2)-.006*shaped*s*sin(a)
    loft(sleeve,KIT,x,[(1.402,.085,.103,0,-.01*s),(1.435,.094,.117,0,-.014*s),
        (1.482,.105,.132,0,-.023*s),(1.514,.11,.144,0,-.028*s),
        (1.55,.117,.152,0,-.036*s),(1.597,.119,.15,0,-.041*s),
        (1.624,.118,.149,0,-.044*s),(1.638,.116,.147,0,-.045*s),
        (1.649,.114,.143,0,-.047*s),(1.66,.11,.139,0,-.05*s),
        (1.669,.104,.131,0,-.054*s),(1.675,.094,.12,0,-.059*s),
        (1.679,.076,.103,0,-.067*s),(1.682,.042,.07,0,-.082*s),
        (1.682,.021,.046,0,-.094*s)],40,shape=pad_surface)
    sleeve_indices.update(range(sleeve_start,len(verts)))
    for z,c,h,w,d in [(1.402,TRIM,.018,.087,.107),(1.446,PANTS,.013,.101,.126),(1.47,TRIM,.025,.107,.134)]:
        loft(sleeve,c,x,[(z,w,d,0,-s*(z-1.35)*.18),(z+h,w+.005,d+.006,0,-s*(z+h-1.35)*.18)],40,shape=pad_surface)
    def elbow_joint(p):
        dz=p[2]-1.228
        return elbow,(arm if dz>0 else fore),min(1,abs(dz)/.068)
    def hinge(p,a):
        u,v,z=p
        inside=max(cos(a),0)**2
        tip=max(-cos(a),0)**4*exp(-((z-1.226)/.027)**2)
        crease=inside*exp(-((z-1.224)/.044)**2)*(.003*sin(214*z+1.6*sin(a))-.005)
        return u+sin(a)*crease,v+cos(a)*crease-.009*tip,z
    # Flexible elbow panel over a molded rear insert, weighted to the
    # bisector helper so the elbow keeps volume in deep flexion.
    cuff=[(1.143,.068,.073,.005),(1.158,.07,.074,.004),
        (1.179,.068,.073,0),(1.194,.065,.071,-.002),
        (1.206,.064,.071,-.003),(1.217,.065,.073,-.006),
        (1.227,.066,.073,-.008),(1.238,.066,.072,-.008),
        (1.248,.065,.071,-.005),(1.259,.064,.07,-.003),
        (1.271,.066,.072,-.002),(1.282,.069,.075,0),(1.297,.074,.082,.003)]
    loft(elbow_joint,LINING,x,cuff,28,shape=hinge)
    for z,w,d in [(1.144,.07,.075),(1.284,.074,.082)]:
        loft(elbow_joint,RUBBER,x,[(z,w,d,.003),(z+.012,w+.001,d+.001,.003)],28)
    def elbow_pad(row,t):
        z,w,d,y=row
        f=max(.01,1-((z-1.228)/.056)**2)**.48
        a=pi-.35*s+t*f*1.17
        lift=.0028+.006*f*(1-t*t)
        return hinge((x+(w+lift)*sin(a),y+(d+lift)*cos(a),z),a)
    grid([[elbow_pad(row,i/6) for i in range(-6,7)] for row in cuff[2:-2]],RUBBER,elbow_joint,False)
    for k in (-1,1):
        tube(elbow_joint,KIT,.0018,[elbow_pad(row,k*.94) for row in cuff[2:-2]],5)
    def tendon(p,a):
        u,v,z=p
        # Radial muscle runs diagonally toward the thumb, with a flatter
        # ulnar border and a small notch at the wrist.
        radial=max(0,.75*cos(a)+.66*s*sin(a))**5
        head=exp(-((z-1.102)/.063)**2)
        r=.008*head*radial-.0025*head*cos(3*a+s*.72)
        r+=.002*exp(-((z-1.019)/.055)**2)*cos(4*a+7*s*z)
        return u+r*sin(a),v+r*cos(a),z
    loft(fore,SKIN,x,[(.914,.036,.038,0),(.965,.041,.045,0),(.984,.042,.046,0),
        (.998,.044,.048,0),(1.019,.046,.051,.001),(1.044,.049,.055,.003),
        (1.067,.052,.06,.004),(1.089,.056,.063,.005),(1.107,.059,.065,.005),
        (1.125,.063,.067,.005),(1.143,.065,.068,.005),(1.16,.062,.062,0)],24,shape=tendon)
    # Athletic tape overlaps in shallow spirals over the glove closure.
    def taped(p,a):
        return p[0],p[1],p[2]+.004*sin(a+.5*s)
    loft(fore,PANTS,x,[(.918,.045,.049,0),(.923,.048,.052,0),(.961,.047,.052,0),
        (.976,.048,.052,0),(.983,.044,.048,0)],24,shape=taped)
    for i in range(4):
        z=.925+i*.014
        loft(fore,SEAM,x,[(z,.0483,.0524,0),(z+.002,.0488,.053,0)],20,shape=taped)
    loft(fore,KIT,x,[(.932,.049,.054,0),(.947,.05,.0545,0)],24,shape=taped)
    # A broad metacarpal bridge, separate palm reinforcement and a flexible
    # wrist join keep the cuff connected when the hand rolls around the ball.
    def wrist(p):
        return hand,fore,max(0,min(1,(p[2]-.913)/.034))
    palm=[(.831,.014,.04,.004),(.836,.021,.052,.004),
         (.845,.025,.058,.004),(.854,.027,.059,.004),
         (.87,.028,.057,.004),(.886,.029,.055,.005),
         (.902,.032,.05,.004),(.918,.034,.047,.001),
         (.931,.038,.044,0),(.947,.038,.04,0)]
    def glove(p,a):
        u,v,z=p
        f=max(0,min(1,(.914-z)/.05))
        # Flatten the palm with a slight cup across the fingers.
        return u+s*f*(.004*max(s*sin(a),0)-.011*cos(a)**2),v,z+.006*max(0,-cos(a))*f
    loft(wrist,PANTS,x,palm,24,shape=glove)
    def hand_surface(row,angle,lift):
        z,w,d,y=row
        return glove((x+(w+lift)*sin(angle),y+(d+lift)*cos(angle),z),angle)
    for direction,material in [(s,KIT),(-s,SEAM)]:
        def panel_pt(row,t):
            z=row[0]
            span=1.08-.44*min(1,abs(z-.862)/.06)
            return hand_surface(row,pi/2*direction+t*span,.002+.0015*(1-t*t))
        grid([[panel_pt(row,i/5) for i in range(-5,6)] for row in palm[2:8]],material,wrist,False)
        for k in (-1,1):
            tube(wrist,PANTS,.0014,[panel_pt(row,k*.95) for row in palm[2:8]],5)
    for i in range(4):
        a=(.64+.61*i)*s
        tube(hand,TRIM,.00185,[hand_surface(row,a+(pi/2*s-a)*j*.115,.004)
            for j,row in enumerate(palm[3:7])],5)
    for row in palm[4:7]:
        tube(hand,LINING,.0011,[hand_surface(row,-pi/2*s+k*.225,.0038)
                               for k in range(-3,4)],4)
    # Sweep variable-radius cross sections along the articulated finger.
    # A dorsal frame follows each bend, so the padded inserts and piping
    # remain on the outside, including when a fingertip curls under.
    def digit(centers,radii):
        basis=[]
        for i,center in enumerate(centers):
            t=(centers[min(i+1,len(centers)-1)]-centers[max(0,i-1)]).normalized()
            a=t.cross(Vector((0,s,0))).normalized()
            b=a.cross(t)
            basis.append((a,b))
        def section(i,angle,lift=0):
            a,b=basis[i]
            r=radii[i]
            return centers[i]+a*((r+lift)*cos(angle))+b*((.95*r+lift)*sin(angle))
        grid([[section(i,j*pi/5) for j in range(10)] for i in range(len(centers))],PANTS,hand,True,True)
        for lo,hi,material in [(1,4,KIT),(5,7,SEAM),(8,10,KIT)]:
            grid([[section(i,j*.37,.0012+.0014*(1-(j/3)**2)) for j in range(-3,4)]
                  for i in range(lo,hi+1)],material,hand,False)
        tube(hand,SEAM,.0011,[section(i,1.21,.0006) for i in range(1,11)],4)
        for i in (4,7):
            tube(hand,LINING,.00125,[section(i,j*.43,.0015) for j in range(-3,4)],4)
    for i in range(4):
        y=(.044,.016,-.012,-.038)[i]
        skew=(.005,.001,-.001,-.006)[i]
        radius=(.0135,.0138,.013,.0118)[i]
        length=(.975,1.055,1,.83)[i]
        curl=(.87,1,1.08,1.18)[i]
        path=[(.003,.866,1.16),(.005,.851,1.28),(.006,.841,1.19),
              (.005,.83,1),(.002,.82,.94),(-.002,.809,1.04),
              (-.008,.798,1.02),(-.016,.789,.9),(-.026,.781,.95),
              (-.039,.776,.92),(-.051,.774,.85),(-.058,.774,.63),(-.061,.774,.28)]
        joint=[Vector((x+s*(u*curl-.008*(y/.046)**2),y+skew*j/12,
                       .852+(z-.852)*length+.002*abs(i-1))) for j,(u,z,_) in enumerate(path)]
        digit(joint,[r*radius for _,_,r in path])
    # The opposed thumb folds across the grippy palm beneath the index.
    path=[(.002,.027,.91,.02),(-.008,.037,.9,.023),
          (-.017,.047,.892,.022),(-.023,.054,.883,.021),
          (-.029,.061,.876,.018),(-.036,.065,.868,.0175),
          (-.044,.066,.859,.017),(-.05,.063,.852,.015),
          (-.056,.058,.846,.016),(-.062,.052,.841,.015),
          (-.066,.046,.838,.014),(-.07,.042,.836,.009),(-.071,.04,.835,.004)]
    digit([Vector((x+s*u,v,z)) for u,v,z,_ in path],[r for _,_,_,r in path])

# The face and equipment are rigid with the helmet pivot.
sys.path.insert(0, str(root / "tools"))
from helmet_detail import build_helmet
build_helmet(grid, loft, oval, tube)

mesh=bpy.data.meshes.new("Hindsight / Varsity")
mesh.from_pydata(verts,[],faces)
obj=bpy.data.objects.new("Varsity",mesh)
bpy.context.collection.objects.link(obj)
for mat in materials:
    mesh.materials.append(mat)
for poly,tag in zip(mesh.polygons,tags):
    poly.material_index=tag
    poly.use_smooth=True
mesh.update()
mesh.calc_loop_triangles()
assert not mesh.validate()
# One compact skinned mesh. Mirror winding when mapping Z up to Y up.
# Bake short-range occlusion on the bind mesh for contact at the seams.
from mathutils.bvhtree import BVHTree
tree=BVHTree.FromPolygons(verts,faces)
def occlusion(v):
    n=v.normal.normalized()
    tangent=n.orthogonal().normalized()
    bitangent=n.cross(tangent)
    start=v.co+n*.002
    blocked=0
    for i in range(24):
        u=(i+.5)/24
        a=2.399963*i
        ray=n*sqrt(1-u)+(tangent*cos(a)+bitangent*sin(a))*sqrt(u)
        hit=tree.ray_cast(start,ray,.09)[3]
        if hit is not None: blocked+=1-hit/.09
    return 1-.61*blocked/24
bones=list(joints)
with (out/"Varsity.bytes").open("wb") as f:
    def put(fmt,*args):
        f.write(struct.pack("<"+fmt,*args))
    put("4sIII",b"HSA2",len(bones),len(verts),len(mesh.loop_triangles))
    for x,y,z in joints.values():
        put("3f",x,z,y)
    for v,(a,b,t) in zip(mesh.vertices,weights):
        x,y,z=v.co
        i,j,k=v.normal
        put("6fBBff",x,z,y,i,k,j,bones.index(a),bones.index(b),t,occlusion(v))
    for tri in mesh.loop_triangles:
        i,j,k=tri.vertices
        put("3HB",i,k,j,tags[tri.polygon_index])

# Author once in bind space. Unity and Blender apply the same weights before
# skinning. Opposed folds follow the turn, while the belt stays anchored.
from math import atan2
def fold_shapes(p):
    x,y,z=p
    if z<=1.104 or z>=1.495:
        return [Vector((0,0,0))]*3
    angle=atan2(x,y)
    radius=Vector((x,y,0)).normalized()
    fade=sin(pi*(z-1.104)/.391)**1.25
    shapes=[]
    for side in [-1,1]:
        line=z-1.292-side*.11*sin(angle+.55)
        pinch=.014*exp(-(line/.019)**2)-.009*exp(-((line-.024)/.013)**2)
        folds=pinch+.004*cos(z*93+side*8*sin(angle))
        shapes.append(radius*(fade*folds))
    compress=fade*(.008*sin(94*z+3*sin(angle*2))+.006*cos(61*z+2*sin(angle*3)))
    shapes.append(radius*(.68+.32*cos(angle))*compress)
    return shapes

shape_names=["Gather left","Gather right","Compress"]
moves=[fold_shapes(p) for p in verts[body_start:body_end]]
obj.shape_key_add(name="Basis")
with (out/"Folds.bytes").open("wb") as stream:
    stream.write(struct.pack("<4sIII",b"HSF1",body_start,len(moves),len(shape_names)))
    for index,label in enumerate(shape_names):
        key=obj.shape_key_add(name=label,from_mix=False)
        shaped=mesh.copy()
        for j,offsets in enumerate(moves,body_start):
            shaped.vertices[j].co+=offsets[index]
            key.data[j].co=shaped.vertices[j].co
        shaped.update()
        for j,offsets in enumerate(moves,body_start):
            dx,dy,dz=offsets[index]
            nx,ny,nz=shaped.vertices[j].normal-mesh.vertices[j].normal
            stream.write(struct.pack("<6f",dx,dz,dy,nx,nz,ny))
        bpy.data.meshes.remove(shaped)

# Build the ball with its long axis on Blender Y (Unity Z).
def make_ball():
    global verts,faces,tags,weights
    athlete=verts,faces,tags,weights
    verts,faces,tags,weights=[],[],[],[]
    def radius(t):
        return .093*(1-(t/.154)**2)**.71
    def point(t,a,extra=0):
        r=radius(t)+extra
        return (r*sin(a),t,r*cos(a))
    grid([[point(.15395*sin(pi*(i/32-.5)),j*pi/24) for j in range(48)]
          for i in range(33)],0,None,True,True)
    # Travel along Y with the perimeter directed toward +X at the crown.
    faces[:]=[tuple(reversed(face)) for face in faces]
    for j in range(4):
        tube(None,1,.00165,[point(.153*cos(pi*i/32),pi*j/2,-.0006) for i in range(33)])
    for s in (-1,1):
        tube(None,2,.00195,[point(.058*i/8,.039*s,.001) for i in range(-8,9)])
    for i in range(8):
        tube(None,2,.00245,[point((i-3.5)*.014,a*.041,.004-.00048*abs(a)) for a in range(-5,6)])
    ball=bpy.data.meshes.new("Four panel leather")
    ball.from_pydata(verts,[],faces)
    for poly,tag in zip(ball.polygons,tags):
        poly.material_index=tag
        poly.use_smooth=True
    ball.update()
    ball.calc_loop_triangles()
    with (out/"Leather.bytes").open("wb") as file:
        file.write(struct.pack("<4sII",b"HSB1",len(verts),len(ball.loop_triangles)))
        for v in ball.vertices:
            x,y,z=v.co
            i,j,k=v.normal
            file.write(struct.pack("<6f",x,z,y,i,k,j))
        for t in ball.loop_triangles:
            i,j,k=t.vertices
            file.write(struct.pack("<3HB",i,k,j,tags[t.polygon_index]))
    verts,faces,tags,weights=athlete
    return ball

ball_mesh=make_ball()

# Octagonal varsity stencil, sampled in local space on the chest and back.
digits=Image.new("L",(1280,192))
draw=ImageDraw.Draw(digits)
# Solid collegiate block numerals with chamfered corners. The UV islands
# leave a gutter so the mip chain cannot smear adjacent glyphs at game scale.
def octagon(i,x,y,w,h,r,fill=255):
    left=i*128+x
    draw.polygon([(left+u,y+v) for u,v in
        [(r,0),(w-r,0),(w,r),(w,h-r),(w-r,h),(r,h),(0,h-r),(0,r)]],fill)
for n in range(10):
    if n==1:
        draw.polygon([(n*128+x,y) for x,y in [(17,50),(47,8),(82,8),(82,153),(111,153),
            (111,184),(17,184),(17,153),(46,153),(46,50)]],255)
        continue
    if n==4:
        draw.polygon([(n*128+x,y) for x,y in [(13,8),(45,8),(45,92),(77,92),(77,58),
            (109,58),(109,92),(119,92),(119,123),(109,123),(109,184),(77,184),
            (77,123),(13,123)]],255)
        continue
    if n==7:
        draw.polygon([(n*128+x,y) for x,y in [(11,8),(116,8),(116,40),(67,184),
            (30,184),(81,38),(11,38)]],255)
        continue
    octagon(n,11,8,106,176,17)
    if n==0:
        octagon(n,44,37,40,118,6,0)
        continue
    for top in (True,False):
        y=37 if top else 111
        octagon(n,44,y,40,44,5,0)
        open_left=n in ((2,3) if top else (3,5,9))
        open_right=n in ((5,6) if top else (2,))
        if open_left:
            draw.rectangle((n*128+8,y+12,n*128+54,y+45),fill=0)
        if open_right:
            draw.rectangle((n*128+75,y-1,n*128+119,y+31),fill=0)
digits.convert("RGB").save(out/"Digits.png")
print("Mesh",len(verts),len(mesh.loop_triangles),flush=True)
if "--preview" in sys.argv:
    # A studio inspection, independent of Unity lighting.
    # Editable Blender armature with the exact Unity bind pivots.
    import json, tempfile
    sys.path.insert(0,str(root/"tools"))
    from jersey import key_folds,fold_weights
    from mathutils import Quaternion
    rig=bpy.data.armatures.new("Varsity")
    arm=bpy.data.objects.new("Player",rig)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active=arm
    bpy.ops.object.mode_set(mode='EDIT')
    for name,point in joints.items():
        b=rig.edit_bones.new(name)
        b.head=point
        b.tail=Vector(point)+Vector((0,.095,0))
    bpy.ops.object.mode_set(mode='OBJECT')
    groups={name:obj.vertex_groups.new(name=name) for name in bones}
    for i,(a,b,t) in enumerate(weights):
        if 1-t: groups[a].add([i],1-t,'REPLACE')
        if t: groups[b].add([i],t,'REPLACE')
    obj.modifiers.new("Skin","ARMATURE").object=arm
    uv=mesh.uv_layers.new(name="Uniform")
    for polygon in mesh.polygons:
        front=polygon.center.y>0
        print_panel=polygon.vertices[0]<body_end and abs(polygon.center.y)>.078
        shoulder_print=polygon.vertices[0] in sleeve_indices and abs(polygon.center.x)>.335
        for index in polygon.loop_indices:
            x,y,z=verts[mesh.loops[index].vertex_index]
            if shoulder_print:
                # Smaller numbers share the same atlas as the chest.
                uv.data[index].uv=(.5+(y if x>0 else -y)/.154,(z-1.506)/.123)
            elif print_panel:
                uv.data[index].uv=(.5+(-x if front else x)/.292,(z-1.295)/.253)
            else:
                uv.data[index].uv=(-1,-1)
    source=Path(tempfile.gettempdir())/"HindsightMotion"
    shots=["Sprint","Pass","Line"]
    rush=json.loads((source/"Rush.json").read_text())
    poses=[r["pose"] for r in rush]
    leather=bpy.data.materials.new("Pebbled leather")
    leather.use_nodes=True
    shader=leather.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value=(.185,.043,.014,1)
    shader.inputs["Roughness"].default_value=.62
    grain=leather.node_tree.nodes.new("ShaderNodeTexVoronoi")
    grain.inputs["Scale"].default_value=72
    height=leather.node_tree.nodes.new("ShaderNodeBump")
    height.invert=True
    height.inputs["Strength"].default_value=.68
    height.inputs["Distance"].default_value=.0013
    leather.node_tree.links.new(grain.outputs[0],height.inputs["Height"])
    leather.node_tree.links.new(height.outputs[0],shader.inputs["Normal"])
    for m in [leather,materials[RUBBER],materials[PANTS]]:
        ball_mesh.materials.append(m)
    football=bpy.data.objects.new("Football",ball_mesh)
    bpy.context.collection.objects.link(football)
    football.rotation_mode='QUATERNION'
    def world(v): return Vector((v["X"],v["Z"],v["Y"]))
    for i,record in enumerate(rush):
        football.location=world(record["center"])
        football.rotation_quaternion=world(record["axis"]).to_track_quat('Y','Z')
        football.keyframe_insert("location",frame=i+1)
        football.keyframe_insert("rotation_quaternion",frame=i+1)
    football.hide_render=football.hide_viewport=False
    for prop in ["hide_render","hide_viewport"]:
        football.keyframe_insert(prop,frame=48)
    football.hide_render=football.hide_viewport=True
    for prop in ["hide_render","hide_viewport"]:
        football.keyframe_insert(prop,frame=49)

    def skin_pose(frame):
        result={}
        for name,j in zip(bones,frame):
            q=j["Rotation"]
            result[name]=Quaternion((q['W'],-q['X'],-q['Z'],-q['Y'])),world(j["Point"])
        for name,(a,b,t) in helpers.items():
            result[name]=(result[a][0].slerp(result[b][0],t),result[b][1])
        return result

    for i,frame in enumerate(poses+[json.loads((source/(name+".json")).read_text()) for name in shots]):
        mapping=skin_pose(frame)
        key_folds(mesh,mapping["hips"][0],mapping["chest"][0],i+1)
        for name,(rotation,position) in mapping.items():
            mat=rotation.to_matrix().to_4x4()
            mat.translation=position
            b=arm.pose.bones[name]
            b.matrix=mat
            b.keyframe_insert("location",frame=i+1)
            b.keyframe_insert("rotation_quaternion",frame=i+1)
    scene=bpy.context.scene
    scene.frame_end=len(poses)
    scene.render.fps=24
    for i,name in enumerate(shots):
        scene.timeline_markers.new(name,frame=len(poses)+i+1)
    scene.frame_set(1)
    # Local-space ink and a fine knit normal for studio viewing.
    jersey=materials[KIT].node_tree
    nodes=jersey.nodes
    link=jersey.links.new
    tex=nodes.new("ShaderNodeTexImage")
    tex.extension='CLIP'
    img=Image.new('RGB',(256,192))
    for i,num in enumerate((1,5)):
        img.paste(digits.crop((128*num,0,128*num+128,192)),(128*i,0))
    img.save(source/"studio_digits.png")
    tex.image=bpy.data.images.load(str(source/"studio_digits.png"))
    tex.image.pack()
    (source/"studio_digits.png").unlink()
    mix=nodes.new("ShaderNodeMixRGB")
    mix.inputs[1].default_value=(.003,.027,.155,1)
    mix.inputs[2].default_value=(1,.52,.025,1)
    link(tex.outputs[0],mix.inputs[0])
    link(mix.outputs[0],nodes["Principled BSDF"].inputs[0])
    noise=nodes.new("ShaderNodeTexNoise")
    coord=nodes.new("ShaderNodeTexCoord")
    link(coord.outputs["Generated"],noise.inputs["Vector"])
    noise.inputs["Scale"].default_value=360
    bump=nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value=.55
    bump.inputs["Distance"].default_value=.002
    link(noise.outputs[0],bump.inputs["Height"])
    weave=nodes.new("ShaderNodeTexVoronoi")
    weave.inputs["Scale"].default_value=210
    weave.inputs["Randomness"].default_value=.15
    link(coord.outputs["Generated"],weave.inputs["Vector"])
    pore=nodes.new("ShaderNodeValToRGB")
    pore.color_ramp.elements[0].position=.13
    pore.color_ramp.elements[0].color=(.19,.2,.22,1)
    pore.color_ramp.elements[1].position=.30
    link(weave.outputs[0],pore.inputs[0])
    knit=nodes.new("ShaderNodeMixRGB")
    knit.blend_type="MULTIPLY"
    knit.inputs[0].default_value=.78
    link(mix.outputs[0],knit.inputs[1])
    link(pore.outputs[0],knit.inputs[2])
    link(knit.outputs[0],nodes["Principled BSDF"].inputs[0])
    for part,amount,scale in [(SKIN,.24,130),(PANTS,.33,250),(SHELL,.09,380),(RUBBER,.28,150),(TRIM,.28,280)]:
        nt=materials[part].node_tree
        surface=nt.nodes["Principled BSDF"]
        n=nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value=scale
        n.inputs["Detail"].default_value=3.5
        bump_node=nt.nodes.new("ShaderNodeBump")
        bump_node.inputs["Strength"].default_value=amount
        bump_node.inputs["Distance"].default_value=.0014
        nt.links.new(nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"],n.inputs["Vector"])
        nt.links.new(n.outputs[0],bump_node.inputs["Height"])
        nt.links.new(bump_node.outputs[0],surface.inputs["Normal"])
        # Gloss and colour vary over exposed skin, cloth and shell without
        # moving with camera space. Use an anchored texture to avoid swimming.
        coarse=nt.nodes.new("ShaderNodeTexNoise")
        coarse.inputs["Scale"].default_value=22 if part==SKIN else 13
        coarse.inputs["Detail"].default_value=4
        nt.links.new(nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"],coarse.inputs["Vector"])
        variation=nt.nodes.new("ShaderNodeMapRange")
        variation.inputs["From Min"].default_value=.29
        variation.inputs["From Max"].default_value=.68
        base=surface.inputs["Roughness"].default_value
        variation.inputs["To Min"].default_value=.24 if part==SKIN else max(.12,base-.12)
        variation.inputs["To Max"].default_value=.54 if part==SKIN else base+.13
        nt.links.new(coarse.outputs[0],variation.inputs[0])
        nt.links.new(variation.outputs[0],surface.inputs["Roughness"])
        if part in (SKIN,PANTS):
            tint=nt.nodes.new("ShaderNodeMixRGB")
            base_color=surface.inputs["Base Color"].default_value[:]
            tint.inputs[1].default_value=tuple(v*(.59 if part==SKIN else .78) for v in base_color[:3])+(1,)
            tint.inputs[2].default_value=tuple(v*(1.29 if part==SKIN else 1.08) for v in base_color[:3])+(1,)
            nt.links.new(coarse.outputs[0],tint.inputs[0])
            nt.links.new(tint.outputs[0],surface.inputs["Base Color"])
        if part==SKIN:
            surface.inputs["Roughness"].default_value=.39
            surface.inputs["Subsurface Weight"].default_value=.09
            surface.inputs["Subsurface Scale"].default_value=.008
        elif part==SHELL:
            surface.inputs["Coat Weight"].default_value=.7
            surface.inputs["Coat Roughness"].default_value=.12
    link(bump.outputs[0],nodes["Principled BSDF"].inputs["Normal"])

    def aim(o,xyz):
        o.rotation_euler = (Vector(xyz)-o.location).to_track_quat('-Z','Y').to_euler()
    scene=bpy.context.scene
    scene.world=bpy.data.worlds.new("Studio")
    scene.world.color=(.074,.1,.14)
    for p,energy,size in [((3,3,5),440,1.45),((-2,1,2),64,2),((-2,-2,3),515,1.5)]:
        bpy.ops.object.light_add(type='AREA',location=p)
        light=bpy.context.object
        light.data.energy=energy
        light.data.shape='RECTANGLE'
        light.data.size_y=size*.45
        light.data.color=(1,.901,.79) if p[0]>0 else (.68,.81,1)
        light.data.size=size
        aim(light,(0,0,1))
    bpy.ops.mesh.primitive_plane_add(size=100)
    bpy.context.object.data.materials.append(materials[RUBBER])
    bpy.ops.object.camera_add(location=(3.6,4,1.72))
    scene.camera=cam=bpy.context.object
    cam.data.type='ORTHO'
    cam.data.ortho_scale=2.2
    aim(cam,(0,0,1.02))
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.render.engine='CYCLES'
    scene.cycles.samples=48 if "--gpu" in sys.argv else 12
    if "--gpu" in sys.argv:
        prefs=bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type="OPTIX"
        prefs.get_devices()
        if not any(device.type=="OPTIX" for device in prefs.devices):
            raise RuntimeError("OptiX device unavailable. Omit --gpu for CPU rendering.")
        for device in prefs.devices: device.use=device.type=="OPTIX"
        scene.cycles.device="GPU"
        scene.cycles.denoiser="OPTIX"
        scene.render.use_persistent_data=True
    scene.cycles.use_denoising=True
    scene.render.resolution_x=840
    scene.render.resolution_y=1000
    studio=root/"Studio"
    studio.mkdir(exist_ok=True)
    scene.render.filepath="//Stride/"
    scene.frame_set(7)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(studio/"Varsity.blend"))
    if "--asset-only" in sys.argv:
        sys.exit(0)
    def block_study():
        pair=json.loads((source/"Block.json").read_text())
        origin=sum((world(player["origin"]) for player in pair),Vector())*.5
        obj.hide_render=True
        scene.frame_set(50)
        cam.location=(1.7,-5.4,1.62)
        aim(cam,(0,0,.92))
        cam.data.ortho_scale=3.04
        scene.render.resolution_x=1200
        scene.render.resolution_y=820
        for i,player in enumerate(pair):
            skin=mesh.copy()
            athlete=bpy.data.objects.new(str(player["number"]),skin)
            bpy.context.collection.objects.link(athlete)
            athlete.location=world(player["origin"])-origin
            athlete.rotation_euler.z=-player["angle"]*pi/180
            athlete.scale=(1.165,1.13,1)
            transforms=skin_pose(player["pose"])
            athlete.shape_key_clear()
            folds=fold_weights(transforms["hips"][0],transforms["chest"][0])
            for j,offsets in enumerate(moves,body_start):
                for delta,w in zip(offsets,folds):
                    skin.vertices[j].co+=delta*w
            def deform(p,bone):
                q,t=transforms[bone]
                return q @ (p-Vector(joints[bone]))+t
            for v,(a,b,w) in zip(skin.vertices,weights):
                v.co=deform(v.co,a).lerp(deform(v.co,b),w)
            skin.update()
            cloth=materials[KIT].copy()
            skin.materials[KIT]=cloth
            label=Image.new("RGB",(256,192))
            for k,numeral in enumerate(str(player["number"]).zfill(2)):
                n=int(numeral)
                label.paste(digits.crop((128*n,0,128*n+128,192)),(128*k,0))
            label.save(source/f"number-{i}.png")
            cloth.node_tree.nodes[tex.name].image=bpy.data.images.load(str(source/f"number-{i}.png"),check_existing=False)
            if i:
                ink=cloth.node_tree.nodes[mix.name]
                ink.inputs[1].default_value=(.85,.9,.95,1)
                ink.inputs[2].default_value=(.014,.05,.25,1)
                skin.materials[TRIM]=materials[LINING]
                skin.materials[SHELL]=materials[PANTS]
                skin.materials[SKIN]=materials[SKIN].copy()
                tone=next(node for node in skin.materials[SKIN].node_tree.nodes if node.type=="MIX_RGB")
                tone.inputs[1].default_value=(.29,.116,.066,1)
                tone.inputs[2].default_value=(.5,.218,.145,1)
        scene.render.filepath=str(studio/"Block.png")
        bpy.ops.render.render(write_still=True)

    if "--block" in sys.argv:
        block_study()
        sys.exit(0)
    scene.render.filepath=str(studio/"Carry.png")
    bpy.ops.render.render(write_still=True)
    if '--inspect' in sys.argv: sys.exit(0)
    for f,name in enumerate(shots):
        scene.frame_set(len(poses)+f+1)
        scene.render.filepath=str(studio/(name+".png"))
        bpy.ops.render.render(write_still=True)
    if "--stride" in sys.argv:
        import imageio_ffmpeg, subprocess
        frames=source/"frames"
        frames.mkdir(exist_ok=True)
        scene.cycles.samples=24 if "--gpu" in sys.argv else 6
        scene.render.resolution_x=896 if "--gpu" in sys.argv else 608
        scene.render.resolution_y=1120 if "--gpu" in sys.argv else 768
        cam.location=(4.8,3.2,1.48)
        aim(cam,(0,.05,1.01))
        scene.render.filepath=str(frames/"stride_")
        bpy.ops.render.render(animation=True)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-y",
            "-framerate","24","-i",str(frames/"stride_%04d.png"),"-an","-c:v","libx264",
            "-crf","16","-pix_fmt","yuv420p","-movflags","+faststart",str(studio/"Stride.mp4")],check=True)
