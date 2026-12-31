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
oval("hips",METAL,(0,.14,1.076),(.039,.01,.022))
body = [(1.091,.196,.141,0),(1.107,.211,.152,0),(1.124,.202,.147,0),
        (1.142,.211,.153,0),(1.16,.202,.145,0),(1.198,.21,.15,0),
        (1.225,.207,.148,0),(1.298,.224,.16,0),(1.406,.257,.182,0),
        (1.485,.279,.191,0),(1.55,.293,.187,0),(1.607,.305,.164,0),
        (1.656,.26,.14,0),(1.686,.147,.122,0),(1.683,.085,.097,0)]
def fabric(p,a):
    x,y,z=p
    # Diagonal folds compress at the belt and armpits.
    tension=max(0,min(1,(1.4-z)*4.7))
    ripple = tension*(.005*sin(7*a+35*z)+.004*sin(82*z+5*sin(3*a)+a)
                      +.003*cos(123*z+3*sin(4*a)+3*a))
    ripple+=.002*sin(5*a+z*49)*abs(sin(a))**3
    ripple+=.007*max(0,1-abs(z-1.47)*9)*cos(4*a)*cos(a)**2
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
    count=max(1,round((second[0]-first[0])/.009))
    sections.extend([tuple(a+(b-a)*j/count for a,b in zip(first,second)) for j in range(count)])
loft(waist,KIT,0,sections+[body[-1]],64,shape=fabric)
body_end=len(verts)
sleeve_indices=set()
loft("chest",SKIN,0,[(1.573,.118,.13,.019),(1.635,.105,.11,.024),(1.695,.093,.092,.029),(1.77,.092,.093,.036)],32)
for tag,offset in [(TRIM,0),(RUBBER,.014)]:
    loft("chest",tag,0,[(1.65+offset,.154,.193,0),(1.671+offset,.135,.18,0),
        (1.691+offset,.111,.114,0)],64,shape=lambda p,a:(p[0],p[1]*(1-.32*max(-cos(a),0)),p[2]-.082*max(cos(a),0)**6-.02*max(-cos(a),0)))
for s in (-1,1):
    tube("chest",LINING,.003,[(s*.215,-.072,1.31),(s*.255,-.076,1.48),
        (s*.232,-.105,1.62),(s*.205,0,1.676),(s*.23,.11,1.625),(s*.246,.09,1.49)])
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
        return u+sin(a)*(seam+quad*.42+pad),v+cos(a)*(seam+quad+pad),z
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
    loft(calf,KIT,x,[(.19,.047,.053,-.005),(.211,.054,.064,-.008),(.229,.054,.068,-.01),(.27,.062,.077,-.014),
        (.314,.072,.089,-.018),(.343,.077,.094,-.02),(.382,.081,.093,-.016),
        (.403,.08,.093,-.013),(.441,.073,.084,-.007),(.48,.068,.077,0),(.505,.065,.069,0)],28,shape=stocking)
    for z,h,c in [(.44,.011,TRIM),(.424,.011,PANTS),(.453,.009,PANTS)]:
        loft(calf,c,x,[(z,.082,.094,-.009),(z+h,.081,.091,-.008)],28)
    def sock(p):
        return (calf,shoe,max(0,min(1,(.202-p[2])/.10)))
    loft(sock,PANTS,x,[(.092,.044,.047,0),(.134,.047,.052,0),(.16,.057,.061,0),
        (.17,.06,.064,0),(.184,.058,.066,-.003),(.205,.06,.071,-.007),
        (.211,.061,.072,-.008),(.213,.054,.064,-.008)],28)
    def boot(p,a):
        return (p[0]-.014*s*cos(a),p[1],p[2])
    upper=[(.025,.068,.156,.069),(.04,.074,.169,.073),(.051,.075,.17,.073),
        (.066,.072,.161,.069),(.078,.069,.151,.062),(.086,.067,.135,.049),
        (.103,.065,.117,.028),(.125,.062,.095,.008),(.15,.063,.071,-.006)]
    loft(shoe,RUBBER,x,upper,32,shape=boot)
    def panel(side,y,z):
        for bottom,top in zip(upper,upper[1:]):
            if bottom[0]<=z<=top[0]:
                w,d,c=[a+(b-a)*(z-bottom[0])/(top[0]-bottom[0]) for a,b in zip(bottom[1:],top[1:])]
                v=(y-c)/d
                return x+side*(.001+w*sqrt(max(0,1-v*v)))-.014*s*v,y,z
    # Heel cup and swept reinforcement tapes. The two-tone outsole curves
    # up at the toe, while the actual stud contact plane stays at .001 yd.
    def plate(p,a):
        u,v,z=boot(p,a)
        return u,v,z+.014*max(0,cos(a))**12
    loft(shoe,TRIM,x,[(.02,.069,.161,.071),(.035,.075,.169,.073)],32,shape=plate)
    loft(shoe,LINING,x,[(.038,.077,.17,.073),(.076,.074,.154,.063),(.121,.066,.1,.009)],24,(1.74,2*pi-1.74),shape=boot)
    for k in (-1,1):
        tube(shoe,SEAM,.0017,[panel(k,.004+.011*i,.05+.0015*i) for i in range(17)],5)
        for j in range(3):
            tube(shoe,TRIM if j==0 else LINING,.0036,
                 [panel(k,.031+.022*j+.006*i,.043+(.0073-.0012*j)*i) for i in range(11)],6)
        for y in [-.047,.007,.095,.141,.19]:
            sx=x+k*.043-.01*s*(y-.06)/.13
            loft(shoe,METAL,sx,[(.001,.008,.011,y),(.018,.011,.014,y),(.028,.017,.02,y)],7)
            loft(shoe,RUBBER,sx,[(.001,.0084,.0114,y),(.007,.0098,.0128,y)],7)
    oval(shoe,LINING,(x-.006*s,.104,.096),(.044,.068,.032),16)
    for i in range(5):
        y=.068+i*.021
        z=.149-i*.011
        for k in (-1,1):
            oval(shoe,METAL,(x-.008*s+k*.036,y,z-.014),(.007,.006,.004),8)
            tube(shoe,PANTS,.0031,[(x-.008*s+k*.036,y,z-.014),(x-.006*s,y+.01,z+.002*k),
                                    (x-.01*s-k*.036,y+.021,z-.025)],6)
    # Continuous ankle collar, outsole ridge and heel counter.
    loft(sock,LINING,x,[(.104,.067,.092,.007),(.137,.066,.078,-.004),(.145,.063,.074,-.005)])
    loft(shoe,METAL,x,[(.035,.075,.17,.073),(.039,.076,.171,.073)],32,shape=plate)
    # Deltoid and biceps, cuff bands, elbow sleeve, tapered forearms.
    x=s*.315
    def muscle(p,a):
        px,py,z=p
        curve=exp(-((z-1.35)/.067)**2)
        radius=curve*(.005+.009*cos(2*a)+.004*s*sin(3*a))
        return px+radius*sin(a),py+radius*cos(a),z
    loft(arm,SKIN,x,[(1.268,.044,.056,0),(1.28,.062,.07,0),
        (1.303,.071,.081,.004,-s*.005),(1.336,.084,.093,.006,-s*.008),
        (1.365,.087,.094,.004,-s*.012),(1.399,.082,.089,.004,-s*.014),(1.5,.077,.084,0,-s*.027)],28,shape=muscle)
    def sleeve(p):
        u,v,z=p
        t=max(0,min(1,(z-1.463)/.135))
        return arm,pad,t*t*(3-2*t)
    sleeve_start=len(verts)
    def pad_surface(p,a):
        u,v,z=p
        gathers=.0046*sin(9*a+27*z)*exp(-((z-1.442)/.063)**2)
        edge=.007*exp(-((z-1.556-.013*cos(2*a))/.028)**2)
        return u+sin(a)*(gathers+edge),v+cos(a)*(gathers+.5*edge),z+.002*cos(8*a)*exp(-((z-1.45)/.046)**2)
    loft(sleeve,KIT,x,[(1.402,.085,.103,0,-.01*s),(1.435,.094,.117,0,-.014*s),
        (1.482,.105,.132,0,-.023*s),(1.514,.11,.144,0,-.028*s),
        (1.55,.117,.156,0,-.036*s),(1.597,.118,.153,0,-.043*s),
        (1.632,.111,.144,0,-.049*s),(1.653,.099,.133,0,-.058*s),
        (1.668,.081,.111,0,-.067*s),(1.678,.041,.082,0,-.083*s),
        (1.679,.014,.04,0,-.1*s)],40,shape=pad_surface)
    sleeve_indices.update(range(sleeve_start,len(verts)))
    for z,c,h,w,d in [(1.402,TRIM,.018,.087,.107),(1.446,PANTS,.013,.101,.126),(1.47,TRIM,.025,.107,.134)]:
        loft(sleeve,c,x,[(z,w,d,0,-s*(z-1.35)*.18),(z+h,w+.005,d+.006,0,-s*(z+h-1.35)*.18)],40,shape=pad_surface)
    def elbow_joint(p):
        dz=p[2]-1.228
        return elbow,(arm if dz>0 else fore),min(1,abs(dz)/.068)
    # Thin compression sleeve follows the two long bones at its cuffs.
    loft(elbow_joint,LINING,x,[(1.143,.068,.073,.005),(1.158,.07,.074,.004),
        (1.179,.069,.073,0),(1.2,.066,.071,-.002),(1.217,.065,.073,-.006),
        (1.231,.065,.072,-.008),(1.248,.066,.071,-.005),(1.264,.067,.072,-.003),
        (1.282,.069,.075,0),(1.297,.074,.082,.003)],28)
    for z,w,d in [(1.144,.069,.075),(1.284,.074,.082)]:
        loft(elbow_joint,RUBBER,x,[(z,w,d,.003),(z+.012,w+.001,d+.001,.003)],28)
    loft(fore,SKIN,x,[(.91,.039,.04,0),(.991,.046,.048,0),(1.087,.056,.065,.005),
        (1.145,.067,.07,.005),(1.169,.061,.062,0)])
    loft(fore,PANTS,x,[(.919,.05,.051,0),(.981,.051,.054,0)])
    loft(fore,KIT,x,[(.934,.052,.054,0),(.952,.053,.055,0)])
    # Padded back, contrasting inset palm and raised knuckle seams.
    oval(hand,PANTS,(x,.004,.876),(.035,.055,.082),20)
    oval(hand,KIT,(x+.026*s,.003,.88),(.014,.047,.052),20)
    oval(hand,SEAM,(x-.028*s,.004,.878),(.009,.041,.051),18)
    for z in (.864,.876,.888):
        tube(hand,LINING,.0015,[(x-s*(.037-.002*abs(k)),k*.015,z+.004*k) for k in (-2,-1,0,1,2)],5)
    for z in [.861,.876,.891]:
        tube(hand,TRIM,.0025,[(x+s*(.041-.006*abs(k)),k*.021,z-.007*abs(k)) for k in [-1,0,1]],5)
    for i in range(5):
        loft(fore,SEAM,x,[(.919+i*.012,.0509,.052,0),(.921+i*.012,.0517,.054,0)],20)
    for i in range(4):
        y=.041-.024*i
        dz=(.003,0,.005,.016)[i]
        r=(.0117,.012,.0114,.0103)[i]
        tip=(x-(.061-dz*.72)*s,y,.782+dz)
        tube(hand,PANTS,r,[(x,y,.864),(x+s*.002,y,.836),(x-.008*s,y,.806+dz*.45),
            (x-.019*s,y,.788+dz),(x-.037*s,y,.777+dz),tip],10)
        oval(hand,PANTS,tip,(r,r,r),10)
        tube(hand,KIT,.0026,[(x+.013*s,y,.844),(x+.004*s,y,.804+dz*.45),
            (x-.012*s,y,.779+dz),(x-.033*s,y,.766+dz)],6)
        tube(hand,SEAM,.0016,[(x+.013*s,y+k*.008,.816+dz*.45+.003*abs(k)) for k in [-1,0,1]],5)
    tube(hand,PANTS,.016,[(x,.042,.901),(x-.028*s,.066,.861),(x-.056*s,.046,.84)],10)
    oval(hand,PANTS,(x-.056*s,.046,.84),(.016,.016,.016))

# Helmet. Keep the jaw opening clear of the shell and build an independent cage.
h = "head"
oval(h,SKIN,(0,.056,1.828),(.109,.116,.14),20)
oval(h,LINING,(0,.062,1.758),(.108,.099,.075),20)
shell = [(1.762,.129,.137,.018),(1.809,.148,.159,.022),(1.893,.159,.182,.025),
    (1.933,.157,.185,.026),(1.977,.146,.171,.021),(2.021,.114,.136,.019),
    (2.049,.074,.09,.018),(2.061,.032,.04,.018),(2.064,.005,.006,.018)]
loft(h,SHELL,0,shell[2:],56)
loft(h,SHELL,0,shell[:3],32,(.98,2*pi-.98))
loft(h,VISOR,0,[(1.802,.135,.17,.028),(1.826,.15,.184,.028),
    (1.89,.156,.183,.027),(1.914,.154,.173,.027)],28,(-1.1,1.1))
# Recessed gasket, curved brow bumper and two removable mounting clips.
loft(h,RUBBER,0,[(1.887,.158,.186,.027),(1.908,.16,.187,.026)],32,(-1.08,1.08))
loft(h,PANTS,0,[(1.898,.162,.19,.027),(1.918,.162,.19,.027),
    (1.922,.159,.188,.027)],18,(-.32,.32))
loft(h,LINING,0,[(1.895,.156,.185,.025),(1.913,.158,.188,.025)],28,(2.45,2*pi-2.45))
tube(h,RUBBER,.0032,[(.135*sin(i*.055),.028+.17*cos(i*.055),1.803+.006*(i/20)**2)
                     for i in range(-20,21)],6)
for s in [-1,1]:
    tube(h,LINING,.011,[(.065*s,.204,1.918),(.065*s,.213,1.891),(.065*s,.208,1.877)],8)
    oval(h,METAL,(.065*s,.218,1.906),(.007,.004,.007),10)
    # The lower snap anchors a second webbing strap under the chin.
    tube(h,SEAM,.006,[(.138*s,.11,1.784),(.117*s,.126,1.755),(.06*s,.169,1.727)],8)
    tube(h,PANTS,.005,[(.137*s,.114,1.792),(.112*s,.141,1.765),(.051*s,.181,1.744)],8)
    oval(h,SHELL,(.121*s,.044,1.818),(.034,.083,.087))
    for c,x,r in [(METAL,.153,.024),(RUBBER,.157,.017)]:
        oval(h,c,(x*s,.045,1.815),(.005,r,r))
    for z in [1.866,1.78]:
        oval(h,METAL,(.137*s,.109,z),(.012,.011,.012),8)
        oval(h,RUBBER,(.144*s,.115,z),(.006,.006,.006),8)
    tube(h,PANTS,.008,[(s*.151,.077,1.864),(s*.12,.098,1.791),(s*.05,.155,1.716)])
    tube(h,METAL,.008,[(s*.142,.114,1.88),(s*.151,.156,1.839),(s*.134,.193,1.78),
        (s*.092,.214,1.716),(s*.046,.224,1.704)])
    tube(h,METAL,.006,[(s*.124,.113,1.774),(s*.126,.189,1.757),(s*.11,.226,1.742)])
    tube(h,METAL,.006,[(s*.048,.255,1.796),(s*.046,.244,1.742),(s*.046,.224,1.704)])
    # Wrap two swept flashes around the side of the helmet.
    def on_shell(z,y,lift):
        for a,b in zip(shell,shell[1:]):
            if a[0]<=z<=b[0]:
                w,d,c=[v+(u-v)*(z-a[0])/(b[0]-a[0]) for u,v in zip(b[1:],a[1:])]
                return (s*(lift+w*sqrt(max(0,1-((y-c)/d)**2))),y,z)
    for j,color in enumerate([TRIM,PANTS]):
        rows=[]
        for i in range(29):
            t=i/28
            y=-.093+t*.219
            z=1.924+.056*sin(pi*t*.83)-.031*j
            w=.014*(1-t)**.65+.0001
            rows.append([on_shell(z+k*w,y,.0022) for k in [-1,0,1]])
        if s<0: rows.reverse()
        grid(rows,color,h,False)
    for i in range(3):
        # Recessed ventilation slots conform to the curvature of the helmet.
        z=2.016+.009*i
        y=.056-.051*i
        rows=[]
        for k in range(13):
            span=.005*sqrt(1-(k/6-1)**2)+.0002
            rows.append([on_shell(z+span*j,y+.003*(k-6),.0017) for j in [-1,0,1]])
        if s<0: rows.reverse()
        grid(rows,RUBBER,h,False)
    for z,y in [(1.931,-.121),(1.954,-.108),(1.977,-.095)]:
        tube(h,LINING,.005,[on_shell(z+k*.003,y+.008*k,.001) for k in range(-2,3)],7)
    # Jaw strap buckle and rear shell piping.
    tube(h,SEAM,.0033,[on_shell(z,y,.0018) for z,y in [(1.87,.1),(1.89,.071),(1.894,.012),(1.89,-.059),(1.87,-.109)]])
    oval(h,PANTS,(s*.119,.102,1.794),(.015,.014,.019),10)
    oval(h,METAL,(s*.128,.111,1.794),(.009,.009,.01),10)
for z,r,w in [(1.89,.217,.146),(1.797,.256,.144),(1.749,.248,.128),(1.703,.227,.068)]:
    tube(h,METAL,.006,[(w*sin(i*pi/24),.14+(r-.14)*cos(i*pi/24),z+.009*abs(i/12)) for i in range(-12,13)],8)
oval(h,PANTS,(0,.155,1.732),(.069,.033,.039))
tube(h,SEAM,.003,[(.063*sin(i*.13),.156+.034*cos(i*.13),1.717+.016*(i/10)**2)
                   for i in range(-10,11)],6)
for x,r,c in [(0,.015,TRIM),(-.024,.004,PANTS),(.024,.004,PANTS)]:
    path = [(x,y+(d+.001)*sqrt(1-(x/w)**2),z) for z,w,d,y in shell[2:-1]]
    path += [(x,.018,2.064-x*x*1.6)]
    path += [(x,y-(d+.001)*sqrt(1-(x/w)**2),z) for z,w,d,y in shell[-2::-1]]
    tube(h,c,r,[(a,b-.006*cos(i*pi/(len(path)-1)) if not x else b,z-(.009 if not x else 0)) for i,(a,b,z) in enumerate(path)],10)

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
body_start=body_end-64*(len(sections)+1)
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
