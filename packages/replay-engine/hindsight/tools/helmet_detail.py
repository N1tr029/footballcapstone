"""Varsity head assembly. The open cage keeps the face visible at game scale."""
from math import pi, sin, cos, exp, sqrt

# Keep the existing single-pass palette and the yard-space head pivot.
KIT, TRIM, RUBBER, PANTS, SKIN, SHELL, METAL, VISOR, SEAM, LINING = range(10)


def build_helmet(grid, loft, oval, tube):
    h = "head"

    def section(profile, z):
        for a, b in zip(profile, profile[1:]):
            if a[0] <= z <= b[0]:
                t = (z-a[0])/(b[0]-a[0])
                return tuple(u+(v-u)*t for u, v in zip(a[1:], b[1:]))
        raise ValueError(z)

    # The jaw narrows beneath the cheeks. The last column traces the
    # sagittal profile of the bridge and the tip of the nose.
    skull = [
        # z, half width, back, front, nose projection
        (1.712,.028,.061,.134,0), (1.721,.046,.028,.146,0),
        (1.734,.064,.003,.156,0), (1.744,.071,-.012,.157,0),
        (1.751,.075,-.022,.152,0), (1.758,.076,-.026,.154,0),
        (1.765,.078,-.029,.159,0), (1.770,.079,-.031,.160,0),
        (1.773,.079,-.032,.158,0), (1.777,.080,-.034,.162,0),
        (1.781,.081,-.035,.161,0), (1.787,.082,-.037,.156,0),
        (1.794,.083,-.039,.155,.002), (1.799,.084,-.041,.154,.009),
        (1.804,.085,-.043,.153,.022), (1.810,.086,-.045,.152,.030),
        (1.816,.087,-.046,.151,.026), (1.823,.088,-.048,.150,.023),
        (1.831,.089,-.049,.149,.020), (1.840,.089,-.051,.149,.016),
        (1.846,.089,-.052,.149,.014), (1.851,.090,-.053,.149,.012),
        (1.856,.090,-.054,.149,.011), (1.862,.090,-.055,.149,.010),
        (1.869,.090,-.056,.150,.009), (1.876,.090,-.056,.152,.006),
        (1.884,.091,-.056,.151,.003), (1.897,.092,-.055,.147,0),
        (1.925,.089,-.049,.137,0), (1.958,.075,-.034,.111,0),
        (1.982,.046,-.016,.083,0), (1.991,.015,.014,.049,0),
    ]

    def surface(x, z):
        w, back, front, bridge = section(skull, z)
        u = abs(x)
        def hill(cx, cz, sx, sz):
            return exp(-((u-cx)/sx)**2-((z-cz)/sz)**2)
        y = (back+front)*.5+(front-back)*.5*sqrt(max(0,1-(u/w)**2))
        y += bridge*exp(-(u/(.010+.004*exp(-((z-1.811)/.009)**2)))**2)
        y += .0145*hill(.016,1.806,.0078,.0075)          # alae
        y -= .003*hill(.022+.50*(1.806-z),1.792,.004,.018)
        y += .0025*hill(.006,1.790,.0035,.009)         # philtrum
        y -= .005*hill(.030,1.773,.006,.009)
        y += .004*hill(.008,1.753,.021,.016)
        y -= .003*hill(.035,1.753,.012,.022)
        y += .003*hill(.043,1.794,.017,.026)
        y += .003*hill(.051,1.770,.014,.015)
        y -= .003*hill(.005,1.874,.003,.008)
        y += .002*hill(.014,1.869,.006,.011)
        y += .011*hill(.050,1.831,.022,.021)           # malar prominence
        y += .010*hill(.034,1.871+.10*(u-.03),.029,.010)
        y -= .011*hill(.035,1.855,.020,.011)           # orbit
        y += .003*hill(.039,1.844,.017,.003)
        return y

    # Concentrate angular samples at the front of the skull.
    angles = [-pi/2+pi*i/68 for i in range(69)]
    angles.extend(pi/2+pi*i/12 for i in range(1,12))
    rows = []
    for z,w,back,front,nose in skull:
        row = []
        for a in angles:
            x = w*sin(a)
            y = surface(x,z) if cos(a)>=0 else (front+back+(front-back)*cos(a))*.5
            row.append((x,y,z))
        rows.append(row)
    grid(rows,SKIN,h,True,True)

    # A ribbon following the actual face rather than a flat painted plane.
    def patch(side, tag, center, width, line, height, front, samples=18):
        rows = []
        for j in range(3):
            row = []
            for i in range(samples+1):
                t = (2*i/samples-1)*side
                x = (center+t*width)*side
                z = line(t)+(j-1)*height(t)
                row.append((x,front(x,z,t,j),z))
            rows.append(row)
        grid(rows,tag,h,False)

    def skin_at(lift):
        return lambda x,z,t,j: surface(x,z)+lift

    # Rounded vermilion, central cupid's bow and an inset lip seam.
    def aperture_line(t):
        return 1.773-.0031*t*t+.00045*cos(2*pi*t)-.00028*sin(pi*t*t)
    for side in (-1,1):
        rows=[]
        for j in range(5):
            v=j/4
            row=[]
            for i in range(-15,16):
                t=i/15
                x=.030*t
                d=(.0078-.0011*cos(t*pi*3) if side>0 else .0088)*(1-t*t)+.0002
                z=aperture_line(t)+side*(.0008*(1-t*t)+v*d)
                lift=(.0025+.0027*sin(pi*v)-.003*v)*(1-t*t)
                row.append((x,surface(x,z)+lift,z))
            rows.append(row)
        grid(rows[::side],SKIN,h,False)
    patch(1,LINING,0,.030,aperture_line,
          lambda t:.00023+.00081*(1-t*t),skin_at(.00225),30)
    for s in (-1,1):
        patch(s,LINING,.013,.0048,lambda t:1.802+.0014*t,
              lambda t:.0003+.0017*(1-t*t),skin_at(.0016),10)
        # A slightly narrowed gaze under the brow. Clip the iris to the
        # lid aperture so the upper lid always covers the top of the pupil.
        def gaze(t):
            return 1.854+.00085*t+.00055*(1-t*t)
        def aperture(t):
            return .00015+.0044*(1-t*t)
        def cornea(x,z,t,j):
            return surface(x,z)+.0020+.0048*(1-t*t)-.00065*(j-1)**2
        patch(s,SEAM,.035,.016,gaze,aperture,cornea)
        for radius,color,lift in [(.0065,RUBBER,.00105),(.0036,VISOR,.00165)]:
            def iris(x,z,t,j):
                return cornea(x,z,(abs(x)-.035)/.016,j)+lift
            patch(s,color,.034,radius,lambda t:gaze((radius*t-.001)/.016),
                  lambda t:min(aperture((radius*t-.001)/.016),radius*sqrt(max(0,1-t*t))+.00008),
                  iris,14)
        x = s*.034-.0019
        oval(h,PANTS,(x,surface(x,1.856)+.0089,1.856),(.00095,.00055,.00095),6)
        for direction in (-1,1):
            rows=[]
            for j in range(4):
                v=j/3
                row=[]
                for i in range(-11,12):
                    t=i*s/11
                    x=s*(.035+.0165*t)
                    z=gaze(t)+direction*(aperture(t)+(.006*v-.0005)*(1-t*t))
                    y=surface(x,z)+(.0023+.0058*(1-t*t))*(1-v*v)+.00025
                    row.append((x,y,z))
                rows.append(row)
            grid(rows[::direction],SKIN,h,False)
        patch(s,LINING,.035,.016,lambda t:gaze(t)+aperture(t),
              lambda t:.00008+.00085*(1-t*t),
              lambda x,z,t,j:cornea(x,z,t,j)+.00145)
        patch(s,LINING,.036,.026,lambda t:1.869+.0019*t+.00175*sin((t+.30)*pi)+.00031*sin(35*t),
              lambda t:.00018+.0032*(1-t*t)*(1-.40*t),skin_at(.0016),26)
        # Tapered glare-reducing eye paint across the cheek.
        patch(s,RUBBER,.045,.021,lambda t:1.835+.0019*t+.0026*t*t+.00032*cos(14*t),
              lambda t:.0015+.0029*(1-t**4)+.00038*cos(17*t),skin_at(.00125),24)

    # Curved shell and open face. The dark interior is its own recessed
    # band so the brow remains readable even in a white uniform.
    shell = [
        (1.746,.115,.124,.020),(1.759,.131,.136,.020),
        (1.786,.140,.151,.020),(1.821,.147,.161,.021),
        (1.854,.152,.169,.022),(1.889,.155,.178,.023),
        (1.905,.156,.180,.024),(1.927,.155,.180,.024),
        (1.949,.151,.176,.023),(1.974,.142,.168,.021),
        (1.998,.130,.153,.020),(2.019,.112,.134,.019),
        (2.036,.091,.110,.018),(2.049,.066,.080,.018),
        (2.057,.042,.050,.018),(2.061,.018,.020,.018),
        (2.062,.002,.002,.018)]
    # Reuse the exact sidewall edge samples across the crown. The tiny
    # top is capped with a final row, leaving the brow open below.
    angles=[-.965+1.93*i/18 for i in range(18)]
    angles.extend(.965+(2*pi-1.93)*i/39 for i in range(39))
    grid([[(w*sin(a),c+d*cos(a),z) for a in angles]
          for z,w,d,c in shell[5:]],SHELL,h,True,False)
    loft(h,SHELL,0,[(2.0618,.004,.004,.018),(2.0621,.002,.002,.018)],10)
    loft(h,SHELL,0,shell[:6],40,(.965,2*pi-.965))
    loft(h,LINING,0,[(z,w-.012,d-.012,c) for z,w,d,c in shell[:7]],
         32,(.934,2*pi-.934))
    loft(h,RUBBER,0,[(1.881,.15,.167,.021),(1.888,.157,.181,.023),
         (1.900,.157,.181,.024)],34,(-1.03,1.03))
    loft(h,PANTS,0,[(1.893,.16,.183,.024),(1.896,.161,.185,.024),
         (1.911,.161,.185,.024),(1.915,.158,.183,.024)],16,(-.294,.294))
    loft(h,LINING,0,[(1.772,.138,.148,.018),(1.79,.144,.158,.02)],24,(2.54,2*pi-2.54))

    # Flush crown paint follows both sides of the profile over the apex.
    for center,half,tag in [(0,.014,TRIM),(-.021,.0036,PANTS),(.021,.0036,PANTS)]:
        path = [(row,1) for row in shell[6:15]]+[(row,-1) for row in shell[14::-1]]
        rows = []
        for (z,w,d,y),direction in path:
            row=[]
            for i in range(-2,3):
                x=center+half*i/2
                q=sqrt(1-(x/w)**2)
                row.append((x,y+direction*(d+.0016)*q,z+.00165*max(0,(z-1.99)/.067)))
            if rows and direction<0 and z==2.057:
                rows.append([(p[0],.018,2.0638-2.3*p[0]*p[0]) for p in row])
            rows.append(row)
        grid(rows,tag,h,False)

    def rail(angle,z,lift=0):
        w,d,c=section(shell,z)
        return (sin(angle)*(w+lift),c+(d+lift)*cos(angle),z)

    def cage(a,level):
        width,reach,z,tilt=[(.145,.132,1.793,.026),(.137,.123,1.748,.034),
                            (.116,.106,1.704,.037)][level]
        return (width*sin(a),.107+reach*cos(a),z+tilt*(1-cos(a)))

    for s in (-1,1):
        # Energy-absorbing pads nesting between the shell and mandible.
        oval(h,LINING,(s*.097,.059,1.798),(.032,.068,.068),14)
        oval(h,RUBBER,(s*.098,.105,1.796),(.022,.029,.049),12)
        tube(h,LINING,.008,[rail(s*.968,z,-.003) for z,_,_,_ in shell[:6]],8)
        tube(h,RUBBER,.0046,[rail(s*a,1.751,.002) for a in (1,1.24,1.53,1.85,2.2,2.6,2.88,pi)],8)

        def flank(y,z,lift):
            w,d,c=section(shell,z)
            return (s*(lift+w*sqrt(max(0,1-((y-c)/d)**2))),y,z)

        # Straight-edged team flashes and the raised shoulder of the shell.
        for j,tag in enumerate((TRIM,PANTS)):
            rows=[]
            for i in range(27):
                t=i/26
                y=-.081+.197*t
                z=1.943+.040*sin(t*pi*.88)-.027*j
                width=(.011-.004*j)*(1-t)**.6+.00018
                rows.append([flank(y,z+k*width,.0016) for k in (-1,0,1)])
            grid(rows[::s],tag,h,False)

        # A narrow rolled edge catches light along each painted vent well.
        for i in range(5):
            y,z,span,depth=[(.061,2.014,.021,.0048),(.007,2.025,.021,.0048),
                            (-.049,2.022,.019,.0048),(-.099,1.907,.012,.004),
                            (-.097,1.922,.012,.004)][i]
            for lift,mat,scale in [(.0017,SHELL,1.45),(.0028,LINING,1.03),(.0036,RUBBER,.80)]:
                rows=[]
                for k in range(-5,6):
                    v=k/5
                    r=scale*depth*sqrt(max(0,1-v**4))+.00017
                    rows.append([flank(y+scale*span*v,z+v*.004+k2*r,lift+(.0002 if mat==SHELL and k2==0 else 0))
                                 for k2 in (-1,0,1)])
                grid(rows[::s],mat,h,False)

        # Swept joint across the molded brow insert and rear shell.
        tube(h,SHELL,.0025,[rail(s*(1.04+.085*i),1.889+.00035*sin(i*.73),.001) for i in range(25)],6)
        # Stepped ear port and shielded side fasteners.
        def port(tag,profile):
            rows=[]
            for x,r in profile:
                rows.append([(s*x,.036+r*cos(t*2*pi/22),1.812+s*r*sin(t*2*pi/22))
                             for t in range(22)])
            grid(rows[::-1],tag,h)
        port(SHELL,[(.138,.03),(.149,.026),(.151,.0215)])
        port(SEAM,[(.151,.0215),(.152,.0195),(.152,.017),(.148,.016)])
        port(RUBBER,[(.148,.016),(.148,.0001)])
        for i in (-1,0,1):
            y=.036+i*.008
            x,_,z=flank(y,1.775,.002)
            oval(h,LINING,(x,y,z),(.0028,.0026,.0026),6)
        # Lower rear impact ridge and a locking clip at the side rail.
        tube(h,SHELL,.0036,[flank(-.040-.010*i,1.79+.0018*i*i,.0006) for i in range(9)],7)
        oval(h,LINING,rail(s*.975,1.818,.002),(.015,.013,.017),10)
        oval(h,METAL,rail(s*.978,1.818,.014),(.007,.008,.007),9)
        for a,z in [(1.17,1.857),(1.07,1.778)]:
            x,y,_=rail(s*a,z,.002)
            oval(h,RUBBER,(x,y,z),(.009,.012,.012),8)
            oval(h,METAL,(x+s*.005,y+.002,z),(.006,.008,.008),8)
        # A four-point harness with flat tapes and a fitted chin cup.
        for start,end in [(rail(s*1.17,1.857,.007),(s*.042,.156,1.736)),
                          (rail(s*1.07,1.778,.008),(s*.041,.149,1.722))]:
            path = [start,(s*.121,.127,start[2]-.021),
                    (s*.085,.145,end[2]+.015),end]
            tube(h,PANTS,.0058,path,7)
            tube(h,SEAM,.00165,[(x,y+.0054,z+.0015) for x,y,z in path],5)
        oval(h,RUBBER,(s*.092,.142,1.759),(.012,.009,.013),8)

        # Wrap the webbing ends around the chin cup.
        tube(h,PANTS,.0062,[(s*.083,.146,1.750),(s*.065,.158,1.737),
                             (s*.044,.169,1.729)],7)
        oval(h,SEAM,(s*.044,.168,1.729),(.0078,.005,.0078),9)
        # Side spars follow the cage tangency and return into molded clips.
        tube(h,METAL,.006,[rail(s*1.03,1.876,.005),(s*.146,.144,1.854),
                            cage(s*1.04,0),cage(s*.93,1),cage(s*.86,2)],9)
        tube(h,METAL,.0051,[cage(s*.35,0),cage(s*.35,1),cage(s*.35,2)],8)
        tube(h,METAL,.0054,[rail(s*1.09,1.776,.003),cage(s*1.25,1),cage(s*1.13,2)],8)
        tube(h,LINING,.009,[rail(.414*s,1.912,.003),rail(.414*s,1.895,.013),
                            rail(.414*s,1.879,.012)],8)
        oval(h,METAL,rail(.414*s,1.902,.017),(.006,.004,.006),8)

    # Avoid a solid visor across the eyes. The forehead rail attaches to
    # two clips, while the lower rails clear the nose and lips.
    tube(h,METAL,.0053,[rail(1.06*i/16,1.883+.004*cos(i*pi/16),.011) for i in range(-16,17)],9)
    for level in range(3):
        span=(pi*.5,pi*.5,1.13)[level]
        tube(h,METAL,.0054,[cage(span*i/15,level) for i in range(-15,16)],9)
    oval(h,LINING,(0,.139,1.726),(.064,.033,.026),18)
    oval(h,PANTS,(0,.145,1.724),(.062,.034,.024),18)
    for i in (-1,0,1):
        oval(h,LINING,(.012*i,.179-.0007*i*i,1.722),(.0027,.0015,.0023),7)
    tube(h,SEAM,.0022,[(.054*sin(i*.14),.145+.034*cos(i*.14),1.716+.010*(i/9)**2)
                       for i in range(-9,10)],6)
