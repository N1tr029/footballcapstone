"""Seeded outdoor lighting, turf and stadium backdrop for athlete motion studies.

The field is measured in yards with Z up. No external models or textures.
setup_field leaves the camera, animation, render device and colour management
to the caller. The densest grass is around the eight-yard cut drill.
"""
import random
from math import cos, sin, pi

import bpy
import numpy as np
from mathutils import Vector


def _surface(name, rgb, gain=0, rough=.8):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Roughness"].default_value = rough
    if gain:
        shader.inputs["Emission Color"].default_value = (*rgb, 1)
        shader.inputs["Emission Strength"].default_value = gain
    return mat


def _mesh(scene, name, verts, faces, palette, indices):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for mat in palette:
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index", np.asarray(indices, dtype=np.int32))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def _turf(scene, wide=False):
    # Move the near hash row into the drill. The paired hashes are 6 1/6 yards apart.
    left = -23.1
    right = left + 160/3
    hashes = [left+.5, left+70.75/3, right-70.75/3, right-.5]
    offset = .85
    colors = [(.038,.117,.031),(.043,.146,.037),(.057,.155,.031),(.056,.134,.026),
              (.081,.205,.051),(.063,.211,.043),(.119,.247,.046),(.086,.183,.048),
              (.024,.083,.023),(.085,.143,.026),(.158,.214,.06),(.033,.106,.032),
              (.60,.649,.566),(.74,.762,.647),(.47,.541,.421),(.72,.721,.62)]
    mats = [_surface("Fescue %02d" % i, c) for i,c in enumerate(colors)]
    for mat in mats:
        mat.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = .14
    for i in (0,1,12):
        nt = mats[i].node_tree
        nodes = nt.nodes
        link = nt.links.new
        coord = nodes.new("ShaderNodeTexCoord")
        for scale, weight in [(1.7,.26), (165,.58)]:
            tex = nodes.new("ShaderNodeTexNoise")
            tex.inputs["Scale"].default_value = scale
            tex.inputs["Detail"].default_value = 2
            link(coord.outputs["Object"], tex.inputs["Vector"])
            shade = nodes.new("ShaderNodeMixRGB")
            shade.inputs[1].default_value = (*(x*(1-weight) for x in colors[i]),1)
            shade.inputs[2].default_value = (*(x*(1+weight) for x in colors[i]),1)
            link(tex.outputs["Fac"], shade.inputs[0])
            if scale < 2:
                broad = shade
        mix = nodes.new("ShaderNodeMixRGB")
        mix.inputs[0].default_value = .36
        link(shade.outputs[0],mix.inputs[1])
        link(broad.outputs[0],mix.inputs[2])
        link(mix.outputs[0],nodes["Principled BSDF"].inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .52
        bump.inputs["Distance"].default_value = .007
        link(tex.outputs[0],bump.inputs["Height"])
        link(bump.outputs[0],nodes["Principled BSDF"].inputs["Normal"])

    points, faces, ids = [], [], []
    def strip(x1, x2, y1, y2, z, mat):
        j = len(points)
        points.extend([(x1,y1,z),(x2,y1,z),(x2,y2,z),(x1,y2,z)])
        faces.append((j,j+1,j+2,j+3))
        ids.append(mat)
    strip(-42,43,-74,74,-.014,0)
    for band in range(-12,12):
        y = offset+5*band
        strip(left,right,y,y+5,-.009,band%2)
        strip(left,right,y-1/18,y+1/18,-.007,12)
        for step in range(1,5):
            for x in hashes:
                strip(x-1/3,x+1/3,y+step-1/18,y+step+1/18,-.007,12)
    strip(left-.7,left,-60,60,-.006,12)
    strip(right,right+.7,-60,60,-.006,12)
    _mesh(scene,"Mown field",points,faces,mats,ids)

    # Densely sample the contact patch. Independent taper and lean make dew
    # glints and self-shadows follow the actual sun direction.
    rng = np.random.default_rng(732)
    n = 235000
    x, y = rng.uniform([-6.4,-8.2],[4.4,7.8],(n,2)).T
    # A feathered fringe prevents a rectangular seam where detailed turf
    # transitions into the bump-shaded field farther from the lens.
    margin = 59000
    x[:margin] = rng.uniform(-10,7,margin)
    y[:margin] = rng.uniform(-14,10,margin)
    fade = np.minimum(np.clip((x+6.4)/2.9,0,1),np.clip((y+8.2)/3.44,0,1))
    fade[:margin] = np.minimum(np.clip((x[:margin]+10)/3.6,0,1),np.clip((y[:margin]+14)/5.8,0,1))
    if wide:
        # Cover the camera footprint with uniform density in the analysis drill.
        x, y = rng.uniform([-22,-22],[12,22],(n,2)).T
        fade = 1
    a = rng.uniform(0,2*pi,n)
    h = rng.uniform(.009,.029,n)*fade
    w = rng.uniform(.0013,.0036,n)
    dx,dy = w*np.cos(a),w*np.sin(a)
    grass = np.empty((n,3,3),np.float32)
    grass[:,0] = np.column_stack((x-dx,y-dy,np.full(n,-.009)))
    grass[:,1] = np.column_stack((x+dx,y+dy,np.full(n,-.009)))
    grass[:,2] = np.column_stack((x+.006+.011*np.sin(a),y-.01*np.cos(a),h-.009))
    color = rng.integers(0,12,n,dtype=np.int32)
    mark = abs((y-offset+2.5)%5-2.5) < 1/18
    for center in hashes:
        mark |= (abs(x-center)<1/3) & (abs((y-offset+.5)%1-.5)<1/18)
    color[mark] = 12 + color[mark]%4
    # Bulk arrays avoid the large Python tuple overhead of a strand field.
    mesh = bpy.data.meshes.new("Individual blades")
    mesh.vertices.add(3*n)
    mesh.vertices.foreach_set("co",grass.ravel())
    mesh.loops.add(3*n)
    mesh.loops.foreach_set("vertex_index",np.arange(3*n,dtype=np.int32))
    mesh.polygons.add(n)
    mesh.polygons.foreach_set("loop_start",3*np.arange(n,dtype=np.int32))
    for mat in mats:
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index",color)
    mesh.update(calc_edges=True)
    scene.collection.objects.link(bpy.data.objects.new("Short turf",mesh))


def _stands(scene):
    randomizer = random.Random(961)
    pick,uniform = randomizer.choice,randomizer.uniform
    mats = [_surface("Concrete",(.145,.161,.18)),
            _surface("Riser",(.018,.023,.032)),
            _surface("Steel",(.46,.50,.54),rough=.36),
            _surface("Padding",(.005,.023,.076)),
            _surface("Ribbon blue",(.012,.098,.49),.9),
            _surface("Ribbon white",(.76,.89,1),1.5),
            _surface("Ribbon gold",(.92,.51,.028),1.1),
            _surface("Chain crew orange",(.95,.115,.006)),
            _surface("Stadium lamps",(.93,.97,1),9)]
    jerseys = [(.016,.043,.129),(.017,.044,.23),(.02,.084,.304),(.027,.087,.35),
               (.047,.15,.42),(.012,.024,.054),(.001,.021,.095),(.025,.024,.042),
               (.68,.78,.79),(.77,.79,.77),(.27,.30,.35),(.92,.58,.045),
               (.22,.031,.016),(.15,.19,.24),(.013,.094,.155)]
    skins = [(.29,.16,.089),(.10,.04,.019),(.57,.33,.21),(.45,.24,.151)]
    mats += [_surface("Crowd",c,.09) for c in jerseys+skins]
    points,faces,ids = [],[],[]

    def quad(a,b,c,d,mat):
        j=len(points)
        points.extend((a,b,c,d))
        faces.append((j,j+1,j+2,j+3))
        ids.append(mat)

    def panel(x,y0,y1,z0,z1,mat):
        quad((x,y0,z0),(x,y1,z0),(x,y1,z1),(x,y0,z1),mat)

    def ring(cx,cy,z,rad,dep):
        return [(cx+dep*cos(j*pi/3),cy+rad*sin(j*pi/3),z) for j in range(6)]

    def shell(a,b,mat,cap=False):
        j=len(points)
        points.extend(a+b)
        for i in range(6):
            u,v=j+i,j+(i+1)%6
            faces.append((u,v,v+6,u+6))
            ids.append(mat)
        if cap:
            faces.append(tuple(range(j+6,j+12)))
            ids.append(mat)

    def fan(x,y,z,jersey,scale=1):
        h = scale*uniform(.85,1.17)
        tone = 9+len(jerseys)+randomizer.randrange(len(skins))
        drift = uniform(-.08,.08)
        shell(ring(x,y,z,.203,.122),ring(x+.02,y+drift,z+.525*h,.265,.146),jersey,True)
        shell(ring(x+.033,y+drift,z+.525*h,.135,.115),
              ring(x+.041,y+drift,z+.698*h,.104,.12),tone)
        shell(ring(x+.041,y+drift,z+.698*h,.13,.134),
              ring(x+.041,y+drift,z+.762*h,.078,.082),pick([1,3,jersey]),True)
        if uniform(0,1) < .115:
            for sign in [-1,1]:
                shell(ring(x+.04,y+drift+sign*.19,z+.48*h,.057,.045),
                      ring(x+.16,y+drift+sign*.34,z+.98*h,.039,.031),tone,True)

    # Long side of the stadium, framed from the center hash.
    panel(-31,-96,76,0,1.85,3)
    panel(-30.96,-96,76,1.82,1.91,2)
    # Interrupt the ribbon at access gates. Keep the background quieter
    # than the player even where the camera passes a bright panel.
    for y in range(-96,76,12):
        if y%48==0:
            panel(-30.93,y,y+7.6,0,1.86,1)
            continue
        panel(-30.93,y,y+8.6,.46,.57,4)
        for i in range(3):
            x0=y+8.86+i*.4
            quad((-30.93,x0,.46),(-30.93,x0+.18,.46),(-30.93,x0+.61,1.21),(-30.93,x0+.43,1.21),6)
    for base_x,base_z in [(-32,2.08),(-48,11.04)]:
        panel(base_x,-107,71,base_z-.53,base_z,1)
        for row in range(17):
            x,z = base_x-.81*row,base_z+.405*row
            panel(x,-106,70,z-.405,z,0)
            quad((x,-106,z),(x,70,z),(x-.81,70,z),(x-.81,-106,z),1)
            for seat in range(-170,113):
                if seat%24<2 or randomizer.random()<.045: continue
                y=seat*.62+uniform(-.042,.042)
                fan(x-.37,y,z+.18,9+randomizer.randrange(len(jerseys)))
            for y in range(-60,68,15):
                quad((x,y,z+.02),(x,y+1.2,z+.02),(x-.81,y+1.2,z+.02),(x-.81,y,z+.02),0)
        panel(base_x-13.76,-106,70,base_z+6.48,base_z+8.98,1)
        panel(base_x-13.68,-106,70,base_z+6.59,base_z+7.52,4)
        for y in range(-104,70,12):
            panel(base_x-13.64,y,y+2.9,base_z+6.70,base_z+7.39,6)
            for j in range(5):
                panel(base_x-13.64,y+3.45+j*.63,y+3.82+j*.63,base_z+6.83,base_z+7.29,5)
    # Sideline staff in varied groups, position markers and equipment cases.
    for i in range(94):
        y=uniform(-65,58)
        x=uniform(-29.8,-25.1)
        jersey=pick([3,3,3,11,15,17,18])
        for side in [-1,1]:
            shell(ring(x,y+side*.14,0,.064,.083),ring(x,y+side*.093,.92,.107,.109),pick([1,3,17]))
        fan(x,y,.88,jersey,1.28)
    for y in [-51,-34,-12,12,31,51]:
        shell(ring(-24.4,y,0,.035,.035),ring(-24.4,y,2.21,.035,.035),7)
        panel(-24.4,y-.20,y+.20,1.65,2.18,7)
        panel(-24.398,y-.15,y+.15,1.73,2.12,1)
    stands = _mesh(scene,"Sideline and stands",points,faces,mats,ids)
    stands.location.y = -22
    # The opposite ribbon is visible in the helmet and visor even though
    # it is behind the camera. Both sidelines share a single mesh.
    opposite = stands.copy()
    opposite.name = "Home stands"
    opposite.rotation_euler.z = pi
    opposite.location.y = 22
    scene.collection.objects.link(opposite)
    # High banks along the end of the field break up the sky reflection.
    points,faces,ids = [],[],[]
    for x in range(-45,46,15):
        quad((x-6,63,12),(x+6,63,12),(x+6,63,14.9),(x-6,63,14.9),1)
        for j in range(16):
            a=x-5.8+j*.73
            for z in [12.24,13.09,13.94]:
                quad((a,62.9,z),(a+.54,62.9,z),(a+.54,62.9,z+.55),(a,62.9,z+.55),8)
    _mesh(scene,"End zone lights",points,faces,mats,ids)


def setup_field(scene, wide=False):
    """Add a sunlit field and distant crowd for a close shot from the +X sideline."""
    _turf(scene, wide)
    _stands(scene)
    world=bpy.data.worlds.new("Outdoor sky")
    world.use_nodes=True
    world.node_tree.nodes["Background"].inputs[0].default_value=(.453,.583,.756,1)
    scene.world=world
    sun=bpy.data.lights.new("Afternoon sun","SUN")
    sun.energy=5.25
    sun.angle=.036
    sun.color=(1,.888,.721)
    key=bpy.data.objects.new("Afternoon sun",sun)
    scene.collection.objects.link(key)
    key.location=(-2.5,5.75,4.48)
    key.rotation_euler=(-Vector(key.location)).to_track_quat('-Z','Y').to_euler()


def low_sun(scene):
    key = bpy.data.objects["Afternoon sun"]
    key.location = (-6,1.7,2.4)
    key.rotation_euler = (-key.location).to_track_quat('-Z','Y').to_euler()
    key.data.energy = 7.6
    key.data.angle = .026
    key.data.color = (1,.642,.321)
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.355,.484,.726,1)


def turf_kick(scene, toe, direction, release, hz):
    """Ballistic dirt and grass at toe-off in the drill's world space."""
    rng = random.Random(461)
    u = rng.uniform
    palette = [_surface("Divot",rgb) for rgb in (
        (.044,.023,.009),(.133,.073,.023),(.16,.259,.028),(.30,.383,.084),(.42,.402,.123))]
    across = Vector((-direction.y,direction.x,0))
    scene.timeline_markers.new("Push off",frame=release)
    for i in range(74):
        grass = i < 46
        # Include a few heavier clods that read at a sideline distance.
        w = u(.002,.0058) if grass else u(.004,.009)
        if i%11==0:
            w *= 1.95
        h = u(.009,.021) if grass else 1.4*w
        verts = [(-w,0,0),(w,0,0),(0,w,0),(w*.8,0,h),(0,-w,-h*.72)]
        faces = [(0,1,3),(1,2,3),(2,0,3),(1,0,4),(2,1,4),(0,2,4)]
        mat = rng.choice(palette[2:] if grass else palette[:2])
        chip = _mesh(scene,"Clipping" if grass else "Soil",verts,faces,[mat],[0]*len(faces))
        start = toe + u(-.045,.045)*across + u(-.025,.052)*direction
        start.z = .008
        speed = u(.65,2.8)*direction + u(-.8,.8)*across
        speed.z = u(.68,2.48) * (1 if grass else .87)
        spin = Vector((u(-22,22),u(-23,23),u(-35,35)))
        delay = u(-.017,.038)
        gravity = 9.81/.9144
        for frame in range(release-2,scene.frame_end+1):
            t = (frame-release)/hz-delay
            age = max(0,t)
            chip.location = start + speed*age
            chip.location.z -= .5*gravity*age*age
            chip.rotation_euler = spin*age
            size = min(1,max(0,min(t*hz+1,chip.location.z/.009)))
            chip.scale = (size,)*3
            for prop in ("location","rotation_euler","scale"):
                chip.keyframe_insert(prop,frame=frame)
            if chip.location.z < 0:
                break
        for curve in chip.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
