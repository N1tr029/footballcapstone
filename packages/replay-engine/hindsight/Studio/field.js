// Field coordinates are yards, Y up and Z downfield. Every surface
// shares the camera, directional shadow map and stadium panorama.
const scene=`
precision highp float;
precision highp int;
uniform vec3 eye, root, sun, soleL, soleR;
uniform mat3 view, light;
uniform vec2 lens;
uniform float late;
vec4 project(vec3 p){
    vec3 v=view*(p-eye);
    return vec4(v.xy*lens,v.z*1.001-.08,v.z);
}
vec3 solar(vec3 p){
    return (light*(p-root-vec3(0,.91,0)))/vec3(1.53,1.53,4.5);
}
`;
const surface=`
uniform highp sampler2DShadow shadow;
uniform sampler2D bowl;
const float PI=3.14159265;
float sat(float x){return clamp(x,0.,1.);}
vec3 incident(){return mix(vec3(1.63,1.47,1.21),vec3(2.4,1.64,.94),late);}
float visibility(vec3 p,vec3 n){
    vec3 coord=solar(p+n*.0012)*.5+.5;
    if(any(lessThan(coord,vec3(.001)))||any(greaterThan(coord,vec3(.999)))) return 1.;
    coord.z-=.00020+.00032*(1.-sat(dot(n,sun)));
    vec2 texel=1./vec2(textureSize(shadow,0));
    float v=0.;
    for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++){
        v+=texture(shadow,coord+vec3(vec2(x,y)*texel*1.1,0.));
    }
    return v/9.;
}
vec3 sky(vec3 d,float level){
    float elevation=asin(clamp(d.y,-1.,1.))*180./PI;
    vec2 uv=vec2(.5+atan(d.x,d.z)/(2.*PI),(35.-elevation)/45.);
    vec3 img=textureLod(bowl,uv,level).rgb;
    vec3 zenith=mix(vec3(.51,.68,.85),vec3(.38,.53,.78),late);
    img=mix(img,zenith,smoothstep(18.,72.,elevation));
    return mix(img,vec3(.24,.405,.206),smoothstep(7.,20.,-elevation));
}
vec3 displayColor(vec3 c){
    c=max(vec3(0.),c);
    return pow(c*(1.+.16*c)/(c+.84),vec3(1./2.2));
}
float contact(vec3 p,vec3 ankle){
    vec2 v=p.xz-ankle.xz;
    return exp(-dot(v,v)*39.-max(0.,ankle.y-.1)*12.);
}
float shade(vec3 p){
    vec2 r=p.xz-root.xz;
    return (1.-.16*exp(-dot(r,r)*2.2))*(1.-.73*max(contact(p,soleL),contact(p,soleR)));
}
`;

const skin=`
layout(location=0) in vec3 pos;
layout(location=1) in vec3 normal;
layout(location=2) in vec3 blend;
layout(location=3) in vec2 info;
layout(location=4) in vec3 detail;
layout(location=5) in vec3 fold1;
layout(location=6) in vec3 normal1;
layout(location=7) in vec3 fold2;
layout(location=8) in vec3 normal2;
layout(location=9) in vec3 fold3;
layout(location=10) in vec3 normal3;
uniform mat4 bones[22];
uniform vec3 folds;
mat4 skinMatrix(){
    return bones[int(blend.x)]*(1.-blend.z)+bones[int(blend.y)]*blend.z;
}
vec3 deform(){
    return pos+folds.x*fold1+folds.y*fold2+folds.z*fold3;
}
`;
export const depthPass=[scene+skin+`
void main(){
    gl_Position=vec4(solar((skinMatrix()*vec4(deform(),1.)).xyz),1.);
}`,`precision highp float;
void main(){}`];

export const playerPass=[scene+skin+`
out vec3 world, norm, rest, printUv;
out float ao;
flat out int part;
void main(){
    mat4 m=skinMatrix();
    world=(m*vec4(deform(),1.)).xyz;
    norm=mat3(m)*(normal+folds.x*normal1+folds.y*normal2+folds.z*normal3);
    rest=pos;
    part=int(info.y);
    ao=info.x;
    printUv=detail;
    gl_Position=project(world);
}`,scene+surface+`
uniform sampler2D digits, noiseMap;
uniform vec3 chin, ball, ballAxis;
uniform vec3 cloth, trim;
uniform float number;
in vec3 world, norm, rest, printUv;
in float ao;
flat in int part;
out vec4 color;

vec3 bump(vec3 n,float h){
    vec3 a=dFdx(world),b=dFdy(world);
    vec3 x=cross(b,n),y=cross(n,a);
    float det=dot(a,x);
    return normalize(n-sign(det)*(x*dFdx(h)+y*dFdy(h))/max(abs(det),1e-9));
}
void main(){
    vec3 n=normalize(norm),v=normalize(eye-world);
    float column=printUv.x/.146+(number>=10.?1.:.5);
    float digit=number>=10.&&column<1.?floor(number/10.):mod(number,10.);
    vec2 st=vec2((digit+fract(column))*.1,1.-(printUv.y-1.295)/.253);
    vec2 grad=printUv.xy*vec2(.1/.146,-1./.253);
    float ink=textureGrad(digits,st,dFdx(grad),dFdy(grad)).r;
    if(column<=0.||column>=(number>=10.?2.:1.)||st.y<=0.||st.y>=1.||printUv.z<.65)ink=0.;
    float fine=sat(1.-length(fwidth(rest))*225.);
    vec2 weave=rest.xy+vec2(.8,.2)*rest.z;
    float knit=sin(weave.x*1460.)*sin(weave.y*1630.)*fine;
    // Staggered pinholes in the mesh panels and broad, low-frequency
    // dye variation. Sample in rest space so details follow skinning.
    vec2 cell=weave*vec2(135.,154.);
    float filterWidth=length(fwidth(cell));
    cell.x+=.5*mod(floor(cell.y),2.);
    float hole=(1.-smoothstep(.105,.24,length(fract(cell)-.5)))*(1.-smoothstep(.28,.82,filterWidth));
    float fleck=texture(noiseMap,weave*.37).r-.5;
    float tone=texture(noiseMap,weave*.045).r-.5;
    vec2 pebble=fract(printUv.xy*245.)-.5;
    float grain=sat(1.-4.*dot(pebble,pebble))*fine;
    vec3 base=cloth;
    float rough=.67,metal=0.,height=0.,coat=0.;
    if(part==0){
        float perforation=hole*smoothstep(1.08,1.24,rest.y);
        base=mix(cloth*(1.+.12*knit+.10*fleck+.055*tone-.43*perforation),trim*(1.+.05*fleck),ink);
        rough=mix(.74,.47,ink)+.066*fleck;
        height=(.00018*knit-.00036*perforation)*(1.-ink)+.00036*ink;
    }
    if(part==1){base=trim;rough=.48;}
    if(part==2){base=vec3(.005,.007,.014)*(1.+.32*fleck);rough=.46+.18*fleck;}
    if(part==3){base=vec3(.79,.83,.89)*(1.+.085*knit+.075*fleck+.035*tone);height=.000095*knit;}
    if(part==4){
        // Sparse highlights on exposed skin break up the wider diffuse lobe.
        float perspiration=smoothstep(.09,.38,tone+.3*fleck);
        base=vec3(.293,.115,.062)*(1.+.13*fleck+.105*tone);
        base*=mix(vec3(1.07,.86,.74),vec3(1.),smoothstep(.48,.89,ao));
        rough=.51+.07*fleck-.19*perspiration;
        height=.00010*fleck;
    }
    if(part==5){base=cloth*.84;rough=.22;metal=.22;coat=.88;}
    if(part==6){base=vec3(.26,.30,.34);rough=.28;metal=.88;}
    if(part==7){base=vec3(.002,.009,.026);rough=.11;metal=.57;coat=1.;}
    if(part==8){base=vec3(.54,.59,.65);rough=.55;}
    if(part==9){base=vec3(.012,.016,.023);rough=.82;}
    if(part==10){base=vec3(.211,.047,.015)*(.94+.2*grain+.14*fleck);height=.00036*grain;rough=.58+.13*fleck;}
    n=bump(n,height);
    float nv=clamp(dot(v,n),.02,1.), nl=sat(dot(n,sun));
    vec3 h=normalize(v+sun);
    float nh=sat(dot(n,h)), lh=sat(dot(sun,h));
    float a2=pow(rough,4.);
    float D=a2/max(1.e-7,PI*pow(nh*nh*(a2-1.)+1.,2.));
    float k=pow(rough+1.,2.)*.125;
    float G=.25/(mix(nv,1.,k)*mix(nl,1.,k));
    vec3 f0=mix(vec3(.032),base,metal);
    vec3 F=mix(f0,vec3(1.),pow(1.-lh,5.));
    vec3 specular=D*G*F*PI;
    vec3 diffuse=(1.-F)*base*(1.-metal);
    float visible=visibility(world,n);
    vec3 key=visible*incident()*nl*(diffuse+specular);
    // Red light scatters farther under the skin than green or blue.
    if(part==4){
        vec3 wrap=vec3(.34,.15,.08);
        vec3 soft=max((dot(n,sun)+wrap)/(1.+wrap),0.);
        key+=visible*incident()*(soft-nl)*diffuse*.73;
    }
    vec3 hemi=mix(vec3(.206,.245,.164),vec3(.493,.628,.85),sat(.58+.48*n.y));
    // Approximate local sky occlusion by the helmet and held football.
    // Their world-space shadows follow the motion, unlike the baked seams.
    vec3 d=world-ball;
    vec3 q=d-.44*ballAxis*dot(d,ballAxis);
    float shadowBall=(1.-smoothstep(.086,.182,length(q)))*sat(-dot(n,normalize(q)));
    float shadowHead=(1.-smoothstep(.083,.335,distance(world,chin)))*(1.-smoothstep(1.64,1.74,rest.y));
    float localAO=(1.-.5*shadowBall)*(1.-.52*shadowHead);
    vec3 indirect=hemi*base*(1.-metal)*ao*ao*localAO;
    vec3 refl=reflect(-v,n);
    vec3 env=pow(sky(refl,part==5?6.7:rough*6.5),vec3(2.2));
    env*=mix(.76,1.6,smoothstep(.03,.47,refl.y));
    float incidence=pow(1.-nv,5.);
    vec3 reflected=env*(f0+(.95-f0)*incidence+.055*coat)*ao*(1.-rough*.88)*localAO;
    // Flat highlights along the exhibition deck on the lacquer only.
    if(part==5){
        float deck=(1.-smoothstep(.018,.064,abs(refl.y-.176)));
        float windows=smoothstep(.38,.52,cos(atan(refl.z,refl.x)*12.));
        reflected+=vec3(.29,.31,.34)*deck*windows*ao*(.38+incidence);
    }
    // A dark visor transmits little light. Its upper arc catches the
    // horizon and floodlights while the lower arc reflects the field.
    if(part==7){
        float horizon=smoothstep(1.80,1.90,rest.y);
        reflected=mix(reflected*.18,reflected*1.55,horizon);
        reflected+=vec3(.015,.045,.098)*horizon*horizon;
    }
    vec3 sheen=(part==0||part==3)?vec3(.055,.067,.092)*pow(1.-nv,3.)*ao*localAO:vec3(0.);
    if(part==0||part==3){
        // A broad grazing lobe on the woven panels follows their local folds.
        float grazing=pow(1.-sat(nv),2.5);
        sheen+=mix(base,vec3(.78,.86,1.),.23)*.19*grazing*ao*visible;
    }
    float bounce=smoothstep(-.03,.24,world.y);
    color=vec4(displayColor((key+indirect+reflected+sheen)*mix(.54,1.,bounce)),1.);
}`];

const turf=`
float paint(vec2 p){
    float y=p.y-.85;
    float w=max(fwidth(y)*.65,.001);
    float full=abs(mod(y+2.5,5.)-2.5);
    float hashmark=abs(fract(y+.5)-.5);
    float x=min(abs(p.x-.4833),abs(p.x-6.65));
    float mark=1.-smoothstep(.0555-w,.0555+w,full);
    float dash=(1.-smoothstep(.0555-w,.0555+w,hashmark))*(1.-smoothstep(.31,.35,x));
    return max(mark,dash);
}
vec3 mulch(vec2 p,float white){
    float stripe=mod(floor((p.y-.85)/5.),2.);
    return mix(mix(vec3(.042,.133,.032),vec3(.049,.154,.036),stripe),vec3(.63,.67,.58),white);
}
`;
export const fieldPass=[scene+`
out vec3 ray;
void main(){
    vec2 p=vec2((gl_VertexID==1)?3.:-1.,(gl_VertexID==2)?3.:-1.);
    ray=transpose(view)*vec3(p/lens,1.);
    gl_Position=vec4(p,.99999,1.);
}`,scene+surface+turf+`
uniform sampler2D noiseMap;
in vec3 ray;
out vec4 color;
void main(){
    vec3 d=normalize(ray);
    vec3 farSky=sky(d,1.94);
    float dist=eye.y/max(.00001,-d.y);
    vec3 p=eye+dist*d;
    vec2 coord=p.xz;
    float fuzz=(texture(noiseMap,coord*.004).r-.5)*.19;
    float grit=(texture(noiseMap,coord*.6).r-.5);
    float clump=texture(noiseMap,coord*.07).r-.5;
    float white=paint(coord);
    vec3 base=mulch(coord,white)*(1.+fuzz+.86*grit+.36*clump);
    float vis=visibility(p,vec3(0,1,0));
    vec3 lighting=vec3(.49,.59,.71)*shade(p)+incident()*sun.y*vis;
    vec3 grass=displayColor(base*lighting);
    float radius=1./max(.001,max(abs(d.x)/31.,abs(d.z)/67.));
    float blend=smoothstep(.69,1.,dist/radius);
    color=vec4(mix(grass,farSky,blend),1.);
    if(blend<.999){
        vec4 clip=project(p);
        gl_FragDepth=clamp(.5+.5*clip.z/clip.w,0.,.99998);
    }else gl_FragDepth=.99999;
}`];

export const grassPass=[scene+`
uniform vec3 toe,releaseDir;
uniform float age;
uniform bool flying;
out vec3 world;
flat out float variation, soil;
float random(uint n){
    n^=n>>16; n*=0x7feb352du; n^=n>>15; n*=0x846ca68bu; n^=n>>16;
    return float(n)/4294967296.;
}
void main(){
    uint id=uint(gl_VertexID/3)*10u;
    int vertex=gl_VertexID%3;
    variation=random(id+1u);
    vec2 uv=vec2(random(id+2u),random(id+3u))-.5;
    float phase=random(id+4u)*6.283;
    vec2 axis=vec2(cos(phase),sin(phase));
    float width=.0012+.002*random(id+5u);
    float height=.009+.016*random(id+6u);
    vec3 p=vec3(uv.x*5.,-.003,uv.y*5.);
    soil=0.;
    if(flying){
        float t=age-.036*random(id+7u);
        p=toe+vec3(uv.x*.07,.005,uv.y*.07);
        p+=t*(releaseDir*(.66+random(id+8u)*2.)+vec3(releaseDir.z,0.,-releaseDir.x)*uv.x*1.7);
        p.y+=t*(.65+random(id+9u)*1.8-5.365*t);
        phase+=t*28.;
        axis=vec2(cos(phase),sin(phase));
        width*=2.7;
        if(id%3u==0u)soil=1.;
        if(t<0.||p.y<0.)p.y=-1.;
    }else{
        // Keep blades anchored when the camera follows the runner.
        p.xz=mod(p.xz-root.xz+2.5,5.)-2.5+root.xz;
        height*=1.-smoothstep(1.7,2.5,length(p.xz-root.xz));
    }
    if(vertex==2){
        p.y+=height;
        p.xz+=axis.yx*.011+vec2(.005,0);
    }else p.xz+=axis*width*(vertex==0?-1.:1.);
    world=p;
    gl_Position=project(p);
}`,scene+surface+turf+`
in vec3 world;
flat in float variation,soil;
out vec4 color;
void main(){
    vec3 base=mix(mulch(world.xz,paint(world.xz)),vec3(.1,.053,.015),soil);
    vec3 illumination=vec3(.44,.56,.65)*shade(world)+incident()*sun.y*visibility(world,vec3(0,1,0));
    color=vec4(displayColor(base*illumination*(.55+1.16*variation)),1.);
}`];
