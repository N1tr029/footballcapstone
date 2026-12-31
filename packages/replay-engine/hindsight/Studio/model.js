import {depthPass,playerPass,fieldPass,grassPass} from "./field.js";

const unit=v=>v.map(x=>x/Math.hypot(...v));
const cross=([a,b,c],[x,y,z])=>[b*z-c*y,c*x-a*z,a*y-b*x];
function basis(forward){
    const right=unit(cross([0,1,0],forward));
    const up=cross(forward,right);
    return [0,1,2].flatMap(i=>[right[i],up[i],forward[i]]);
}

// Use the same mesh and atlas files as Unity, without server-side aliases.
function asset(name){
    const unity=name.endsWith(".bytes")||name==="Digits.png";
    return new URL(unity?"../Assets/Resources/Hindsight/"+name:name,import.meta.url);
}

async function file(name,signature){
    const response=await fetch(asset(name));
    if(!response.ok)throw new Error("Missing "+name);
    const data=await response.arrayBuffer();
    if(new TextDecoder().decode(new Uint8Array(data,0,4))!==signature)throw new Error("Invalid "+name);
    return data;
}

async function photo(url){
    const img=new Image();
    img.src=asset(url);
    await img.decode();
    return img;
}

// Read the same two-bone skin, per-face materials and three jersey shapes as
// AthleteSkin.cs. The ball gets a rigid joint at index 21 in the combined VAO.
function mesh(gl,body,football,folds){
    const [bones,n,faces]=new Uint32Array(body,4,3);
    const [bn,bf]=new Uint32Array(football,4,2);
    const [first,length,shapes]=new Uint32Array(folds,4,3);
    if(bones!==21||shapes!==3||first+length>n||bn+n>65535)throw new Error("Incompatible player export");
    const verts=new Float32Array((n+bn)*32);
    const indices=new Uint16Array((faces+bf)*3);
    function read(buffer,ball,count,triangles,start,index){
        const view=new DataView(buffer);
        let offset=ball?12:16+bones*12;
        function scalar(){offset+=4;return view.getFloat32(offset-4,true)}
        function byte(){return view.getUint8(offset++)}
        for(let i=0;i<count;i++){
            const at=(start+i)*32;
            const x=scalar(),y=scalar(),z=scalar();
            verts.set([x,y,z,scalar(),scalar(),scalar()],at);
            if(ball){
                verts.set([21,21,0,1,0,Math.atan2(x,y)*.093,z,0],at+6);
                continue;
            }
            const a=byte(),b=byte(),w=scalar(),ao=scalar(),bone=w>.5?b:a;
            // Keep the shoulder UV projection continuous across the edge of
            // the printable patch. Only the eligibility mask cuts off there.
            const sleeve=[6,12,16,19].includes(bone);
            const torso=(bone===0||bone===1)&&Math.abs(z)>.078;
            const u=sleeve?Math.sign(x)*z*.292/.154:-Math.sign(z)*x;
            const v=sleeve?1.295+(y-1.506)*.253/.123:y;
            verts.set([a,b,w,ao,0,u,v,+((sleeve&&Math.abs(x)>.33)||torso)],at+6);
        }
        for(let i=0;i<triangles;i++){
            const tag=view.getUint8(offset+6);
            for(let k=0;k<3;k++){
                const id=start+view.getUint16(offset,true);
                offset+=2;
                indices[index++]=id;
                verts[id*32+10]=ball?[10,2,3][tag]:tag;
            }
            offset++;
        }
        if(offset!==buffer.byteLength)throw new Error("Unexpected mesh length");
    }
    read(body,false,n,faces,0,0);
    read(football,true,bn,bf,n,faces*3);
    const delta=new Float32Array(folds,16);
    for(let s=0;s<shapes;s++)for(let j=0;j<length;j++){
        const k=(s*length+j)*6;
        verts.set(delta.subarray(k,k+6),(first+j)*32+14+s*6);
    }
    const vao=gl.createVertexArray();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,verts,gl.STATIC_DRAW);
    let offset=0;
    [3,3,3,2,3,3,3,3,3,3,3].forEach((size,i)=>{
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i,size,gl.FLOAT,false,128,offset);
        offset+=4*size;
    });
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    return ()=>{
        gl.bindVertexArray(vao);
        gl.drawElements(gl.TRIANGLES,indices.length,gl.UNSIGNED_SHORT,0);
        gl.bindVertexArray(null);
    };
}

function program(gl,stages){
    const pass=gl.createProgram();
    stages.forEach((source,i)=>{
        const shader=gl.createShader(i?gl.FRAGMENT_SHADER:gl.VERTEX_SHADER);
        gl.shaderSource(shader,"#version 300 es\n"+source);
        gl.compileShader(shader);
        if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(shader));
        gl.attachShader(pass,shader);
        gl.deleteShader(shader);
    });
    gl.linkProgram(pass);
    if(!gl.getProgramParameter(pass,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(pass));
    const setters=[];
    for(let i=0;i<gl.getProgramParameter(pass,gl.ACTIVE_UNIFORMS);i++){
        const {name,type}=gl.getActiveUniform(pass,i);
        const loc=gl.getUniformLocation(pass,name);
        const key=name.replace("[0]","");
        const fn=new Map([
            [gl.FLOAT,v=>gl.uniform1f(loc,v)],
            [gl.FLOAT_VEC2,v=>gl.uniform2fv(loc,v)],
            [gl.FLOAT_VEC3,v=>gl.uniform3fv(loc,v)],
            [gl.FLOAT_MAT3,v=>gl.uniformMatrix3fv(loc,false,v)],
            [gl.FLOAT_MAT4,v=>gl.uniformMatrix4fv(loc,false,v)]
        ]).get(type)??(v=>gl.uniform1i(loc,v));
        setters.push(values=>fn(values[key]));
    }
    return values=>{gl.useProgram(pass);for(const set of setters)set(values)};
}

function textures(gl,atlas,day,dusk,size){
    const T=gl.TEXTURE_2D;
    function bind(i){
        gl.activeTexture(gl.TEXTURE0+i);
        gl.bindTexture(T,gl.createTexture());
    }
    [atlas,day,dusk].forEach((img,i)=>{
        bind(i);
        const max=Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE),size===1024?4096:8192);
        let src=img;
        if(img.width>max){
            src=document.createElement("canvas");
            src.width=max;src.height=Math.round(img.height*max/img.width);
            src.getContext("2d").drawImage(img,0,0,src.width,src.height);
        }
        gl.texImage2D(T,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,src);
        gl.texParameteri(T,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
        gl.texParameteri(T,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
        gl.generateMipmap(T);
    });
    bind(3);
    const samples=new Uint8Array(512*512);
    let seed=461;
    for(let i=0;i<samples.length;i++){
        seed=(Math.imul(seed,1664525)+1013904223)>>>0;
        samples[i]=seed>>>24;
    }
    gl.texImage2D(T,0,gl.R8,512,512,0,gl.RED,gl.UNSIGNED_BYTE,samples);
    gl.generateMipmap(T);
    bind(4);
    gl.texStorage2D(T,1,gl.DEPTH_COMPONENT24,size,size);
    gl.texParameteri(T,gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE);
    gl.texParameteri(T,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(T,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
    gl.texParameteri(T,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    const shadow=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,shadow);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,T,gl.getParameter(gl.TEXTURE_BINDING_2D),0);
    gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
    if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw new Error("Shadow map unavailable");
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);
    return shadow;
}

export async function studio(canvas){
    const gl=canvas.getContext("webgl2",{alpha:false,antialias:true});
    if(!gl)throw new Error("WebGL 2 is unavailable");
    const [body,football,folds,animation,atlas,day,dusk]=await Promise.all([
        file("Varsity.bytes","HSA2"),file("Leather.bytes","HSB1"),file("Folds.bytes","HSF1"),
        file("Cut.bin","HSP1"),photo("Digits.png"),photo("Afternoon.jpg"),photo("Sunset.jpg")
    ]);
    const size=canvas.clientWidth<650?1024:2048;
    const shadow=textures(gl,atlas,day,dusk,size);
    const [depth,player,field,grass]=[depthPass,playerPass,fieldPass,grassPass].map(s=>program(gl,s));
    const drawMesh=mesh(gl,body,football,folds);
    const [count,hz,stride]=new Uint32Array(animation,4,3);
    if(count!==72||hz!==48||stride!==376)throw new Error("Incompatible drill");
    const poses=Array.from({length:count},(_,i)=>new Float32Array(animation,16+i*stride*4,stride));
    const launch=poses.findIndex((p,i)=>i>36&&p[19]>.009);
    const foot=poses[launch-1].slice(18,21);
    foot[1]=.005;
    const releaseDir=unit(Array.from(poses[launch-1].slice(0,3),(v,i)=>v-poses[launch+3][i]));
    gl.enable(gl.DEPTH_TEST);
    function draw({frame,angle,tilt,mode,late,number,cloth,trim,zoom}){
        const scale=Math.min(2,Math.max(1.65,devicePixelRatio),1920/canvas.clientWidth);
        const width=Math.round(canvas.clientWidth*scale),height=Math.round(canvas.clientHeight*scale);
        if(!width||!height)return;
        if(width!==canvas.width||height!==canvas.height){
            canvas.width=width;canvas.height=height;
        }
        const p=poses[frame],root=p.subarray(0,3);
        const target=[root[0]*.65+p[6]*.35,.94,root[2]*.65+p[8]*.35];
        let h=2.2;
        if(mode==="kit"){
            for(let i=0;i<3;i++)target[i]=(p[6+i]+p[15+i])*.5;
            target[1]+=.06; h=1.12;
        }else if(mode==="boot"){
            for(let i=0;i<3;i++)target[i]=p[12+i];
            target[1]+=.18; h=.85;
        }
        h*=Math.max(1,height/width*.82)/zoom;
        const distance=4.9*h;
        const forward=unit([-Math.sin(angle)*Math.cos(tilt),-Math.sin(tilt),-Math.cos(angle)*Math.cos(tilt)]);
        const eye=target.map((x,i)=>x-forward[i]*distance);
        eye[1]=Math.max(.07,eye[1]);
        const sun=unit(late?[-6,2.4,1.7]:[-2.5,4.48,5.75]);
        const options={
            root,eye,sun,late:+late,number,cloth,trim,folds:p.subarray(3,6),bones:p.subarray(24),
            view:basis(unit(target.map((x,i)=>x-eye[i]))),light:basis(sun.map(x=>-x)),
            lens:[9.8*height/width,9.8],soleL:p.subarray(9,12),soleR:p.subarray(12,15),
            digits:0,bowl:late?2:1,noiseMap:3,shadow:4,
            chin:p.subarray(6,9),ball:p.subarray(15,18),ballAxis:p.subarray(368,371),
            age:(frame-launch+1)/hz,toe:foot,releaseDir,flying:0
        };
        gl.bindFramebuffer(gl.FRAMEBUFFER,shadow);
        gl.viewport(0,0,size,size);
        gl.clear(gl.DEPTH_BUFFER_BIT);
        depth(options);drawMesh();
        gl.bindFramebuffer(gl.FRAMEBUFFER,null);
        gl.viewport(0,0,width,height);
        gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
        field(options);gl.drawArrays(gl.TRIANGLES,0,3);
        player(options);drawMesh();
        if(mode!=="kit"){
            grass(options);gl.drawArrays(gl.TRIANGLES,0,3*(size===1024?32000:92000));
            if(options.age>=0&&options.age<.54){
                grass({...options,flying:1});gl.drawArrays(gl.TRIANGLES,0,3*74);
            }
        }
    }
    return {poses,hz,draw};
}
