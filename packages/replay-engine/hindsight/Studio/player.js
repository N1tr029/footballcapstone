import {studio} from "./model.js";

const $=id=>document.getElementById(id);
const canvas=$("model");
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const set=(id,text)=>$(id).textContent=text;
const buttons=id=>Array.from($(id).querySelectorAll("button"));
function select(id,index){
    buttons(id).forEach((b,j)=>b.setAttribute("aria-pressed",String(index===j)));
}
function linear(hex){
    return hex.slice(1).match(/../g).map(c=>Math.pow(parseInt(c,16)/255,2.2));
}

async function init(){
    const {draw,poses,hz}=await studio(canvas);
    const state={frame:36,mode:"body",number:15,late:true};
    let playing=false, playback=0, redraw=0;
    function camera(){
        state.angle=state.mode==="boot"?1.58:state.mode==="kit"?-.72:-.29;
        state.tilt=state.mode==="boot"?.116:.025;
        state.zoom=1;
    }
    function uniform(i){
        const style=buttons("kits")[i].style;
        state.cloth=linear(style.getPropertyValue("--jersey"));
        state.trim=linear(style.getPropertyValue("--trim"));
        select("kits",i);
    }
    function render(){
        redraw=0;
        draw(state);
        const f=state.frame,p=poses[f];
        const phase=f<34?0:f<41?1:2;
        set("phase",["Lowering into the cut","Right foot planted","Driving to the left"][phase]);
        set("focus",[
            "Watch the hips lower as the runner brakes and reaches out with the right cleat.",
            "The right cleat holds the turf. At frame 40 the heel rises while the front studs stay planted.",
            "The front studs release and loose turf kicks back as the runner accelerates."
        ][phase]);
        select("marks",phase);
        set("velocity",p[21].toFixed(2));
        set("hip",p[22].toFixed(2));
        set("bearing",Math.round(Math.abs(p[23]))+"°"+(p[23]<-.5?" L":""));
        $("frame").value=f+1;
        set("out",String(f+1).padStart(2,"0")+" / 72");
        set("elevation",state.late?"21° elevation":"35.5° elevation");
        select("lights",+state.late);
        select("views",["body","kit","boot"].indexOf(state.mode));
    }
    function refresh(){if(!redraw)redraw=requestAnimationFrame(render)}
    function run(value){
        playing=value;
        cancelAnimationFrame(playback);
        set("play",playing?"Ⅱ":"▶");
        $("play").ariaLabel=playing?"Pause drill":"Play drill";
        if(!playing)return;
        let last=performance.now(),frame=state.frame;
        function tick(now){
            frame=(frame+(now-last)*hz*Number($("speed").value)/1000)%poses.length;
            last=now;
            if(Math.floor(frame)!==state.frame){
                state.frame=Math.floor(frame);
                refresh();
            }
            playback=requestAnimationFrame(tick);
        }
        playback=requestAnimationFrame(tick);
    }
    function seek(i){run(false);state.frame=clamp(i,0,poses.length-1);refresh()}
    $("play").onclick=()=>run(!playing);
    $("frame").oninput=()=>seek(Number($("frame").value)-1);
    $("back").onclick=()=>seek(state.frame-1);
    $("next").onclick=()=>seek(state.frame+1);
    $("reset").onclick=()=>{camera();refresh()};
    $("number").oninput=()=>{
        if($("number").value!==""&&$("number").validity.valid){
            state.number=$("number").valueAsNumber;
            refresh();
        }
    };
    $("number").onchange=()=>{$("number").value=state.number};
    buttons("marks").forEach(b=>b.onclick=()=>seek(Number(b.dataset.at)-1));
    buttons("kits").forEach((b,i)=>b.onclick=()=>{uniform(i);refresh()});
    buttons("views").forEach(b=>b.onclick=()=>{state.mode=b.dataset.mode;camera();refresh()});
    buttons("lights").forEach((b,i)=>b.onclick=()=>{state.late=Boolean(i);refresh()});

    const contacts=new Map();
    function span(){
        const [a,b]=contacts.values();
        return Math.max(5,Math.hypot(a.x-b.x,a.y-b.y));
    }
    function zoom(multiplier){state.zoom=clamp(state.zoom*multiplier,.68,2.4);refresh()}
    function orbit(x,y){
        state.angle+=x;
        state.tilt=clamp(state.tilt+y,-.09,.85);
        refresh();
    }
    canvas.onpointerdown=e=>{
        canvas.setPointerCapture(e.pointerId);
        contacts.set(e.pointerId,{x:e.clientX,y:e.clientY});
    };
    canvas.onpointermove=e=>{
        const start=contacts.get(e.pointerId);
        if(!start)return;
        const previous=contacts.size===2?span():0;
        contacts.set(e.pointerId,{x:e.clientX,y:e.clientY});
        if(previous)zoom(span()/previous);
        else orbit((e.clientX-start.x)*.009,(e.clientY-start.y)*.0045);
    };
    canvas.onlostpointercapture=canvas.onpointercancel=canvas.onpointerup=e=>contacts.delete(e.pointerId);
    canvas.addEventListener("wheel",e=>{
        e.preventDefault();
        zoom(Math.exp(clamp(-e.deltaY*.001,-.3,.3)));
    },{passive:false});
    canvas.onkeydown=e=>{
        switch(e.key){
            case "ArrowLeft":orbit(-.13,0);break;
            case "ArrowRight":orbit(.13,0);break;
            case "ArrowDown":orbit(0,-.07);break;
            case "ArrowUp":orbit(0,.07);break;
            case "=":case "+":zoom(1.12);break;
            case "-":zoom(1/1.12);break;
            case " ":run(!playing);break;
            default:return;
        }
        e.preventDefault();
    };
    document.addEventListener("visibilitychange",()=>{if(document.hidden)run(false)});
    canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();run(false);fallback("Lost graphics device")});
    canvas.addEventListener("webglcontextrestored",()=>location.reload());
    camera();uniform(0);
    for(const id of ["transport","controls","reset"])$(id).hidden=false;
    render();
    $("poster").hidden=true;
    set("state","Live 3D");
    new ResizeObserver(refresh).observe(canvas);
}

function fallback(reason){
    console.error(reason);
    for(const id of ["transport","controls","reset","model"])$(id).hidden=true;
    $("warn").hidden=$("poster").hidden=false;
    set("state","Blender render");
}
init().catch(fallback);
