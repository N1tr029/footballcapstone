"use strict";
import {renderDiagram} from "./diagram.js";
const $=id=>document.getElementById(id);
const text=(id,value)=>{$(id).textContent=value};
const show=(id,visible)=>{$(id).hidden=!visible};
const status=(id,message,error=false)=>{
    text(id,message);
    $(id).classList.toggle("error",error);
};
function element(tag,value){
    const el=document.createElement(tag);
    el.textContent=value;
    return el;
}
async function request(url,options){
    const response=await fetch(url,options);
    const data=await response.json();
    if(!response.ok) throw new Error(typeof data.detail==="string"?data.detail:"Unable to analyze this input.");
    return data;
}
function download(data,filename){
    const link=document.createElement("a");
    link.href=URL.createObjectURL(data);
    link.download=filename;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}

const video=$("clip"), canvas=$("pins");
let file,points=[],estimated,selected=null,custom=false,editing=false,sourceUrl;
let fieldCursor=null,wide=false;
const coverage=new Map();
const targets=[];
let focusTrack=null;
function observed(frame,track){
    const row=coverage.get(frame);
    return !row||row.verified_ids.includes(track.id);
}
let version=0;
function transport(){
    const duration=Number.isFinite(video.duration)?video.duration:0;
    $("scrub").max=duration;
    $("scrub").value=video.currentTime;
    text("clock",video.currentTime.toFixed(2)+" / "+duration.toFixed(2)+" s");
    if(selected)for(const button of $("movement").querySelectorAll("button[data-time]")){
        const current=Math.abs(video.currentTime-Number(button.dataset.time))<.5/estimated.provenance.fps;
        button.setAttribute("aria-current",String(current));
    }
}
video.onloadedmetadata=()=>{ transport(); sizeCanvas() };
video.ontimeupdate=()=>{transport();drawTracks(video.currentTime)};
video.onseeked=()=>drawTracks(video.currentTime);
if(video.requestVideoFrameCallback){
    video.requestVideoFrameCallback(function frame(_,meta){
        drawTracks(meta.mediaTime);
        video.requestVideoFrameCallback(frame);
    });
}
video.onerror=()=>status("videoStatus","This browser couldn’t decode the video. Try an H.264 MP4.",true);
video.onplay=()=>{text("play","Ⅱ");$("play").ariaLabel="Pause"};
video.onpause=()=>{text("play","▶");$("play").ariaLabel="Play"};
$("play").onclick=()=>video.paused?video.play().catch(()=>status("videoStatus","Cannot play this clip.",true)):video.pause();
$("scrub").oninput=()=>{video.pause();video.currentTime=Number($("scrub").value)};
new ResizeObserver(sizeCanvas).observe(video);
function sizeCanvas(){
    if(!video.videoWidth||!video.videoHeight) return;
    const scale=Math.min(video.clientWidth/video.videoWidth,video.clientHeight/video.videoHeight);
    canvas.style.width=video.videoWidth*scale+"px";
    canvas.style.height=video.videoHeight*scale+"px";
    canvas.width=video.videoWidth;
    canvas.height=video.videoHeight;
    if(editing)drawPoints();else drawTracks(video.currentTime);
}
function drawTracks(seconds){
    if(!estimated||editing)return;
    fieldCursor?.(null);
    targets.length=0;
    text("visible","Outside analysis");
    const {frames,provenance:p}=estimated;
    const t=seconds-p.snap_frame/p.fps;
    const ctx=canvas.getContext("2d");
    ctx.clearRect(0,0,canvas.width,canvas.height);
    const step=1/p.output_fps;
    if(t<frames[0].t-step/2||t>frames.at(-1).t+step||seconds>=estimated.quality.decoded_frames/p.fps)return;
    const j=frames.findLastIndex(f=>f.t<=t);
    const a=frames[Math.max(0,j)],b=frames[Math.min(frames.length-1,j+1)];
    if(t-a.t>step&&b.t-t>step)return;
    const u=Math.max(0,Math.min(1,(t-a.t)/(b.t-a.t||1)));
    const [near,far,w]=u<.5?[a,b,u]:[b,a,1-u];
    if(Math.abs(near.t-t)>.5*step+.5/p.fps+.001)return;
    const row=coverage.get(near);
    const groups=row?.teamA.length&&row?.teamB.length?" · "+row.teamA.length+" blue / "+row.teamB.length+" red":"";
    text("visible",(row?.verified??near.players.length)+" in view"+groups);
    if(canvas.hidden&&!fieldCursor)return;
    const dense=!selected&&near.players.length>12;
    const r=Math.min(canvas.width/(dense?48:30),(dense?8:10)*canvas.width/(canvas.clientWidth||600));
    const closest=selected&&estimated.movement?.[selected]?.closest;
    const pair=closest&&Math.abs(t-closest.t)<=step/2?closest.id:null;
    const labels=[];
    for(const track of near.players){
        if(selected&&selected!==track.id&&pair!==track.id)continue;
        if(!observed(near,track))continue;
        const next=far.players.find(item=>item.id===track.id&&observed(far,item));
        const ratio=next&&Math.abs(far.t-near.t)<step*1.5?w:0;
        if(track.id===selected)fieldCursor?.({
            x:track.x+ratio*((next?.x??track.x)-track.x),
            y:track.y+ratio*((next?.y??track.y)-track.y)
        });
        if(canvas.hidden||track.u===undefined)continue;
        const x=canvas.width*(track.u+ratio*((next?.u??track.u)-track.u));
        const y=canvas.height*(track.v+ratio*((next?.v??track.v)-track.v));
        const team=row?.unknown.includes(track.id)?"unknown":track.team;
        const ink=selected===track.id?"#d1fa62":colors[team]||colors.unknown;
        ctx.beginPath();ctx.ellipse(x,y,1.65*r,.54*r,0,0,Math.PI*2);
        ctx.strokeStyle="#0d2026";ctx.lineWidth=.32*r;ctx.stroke();
        ctx.strokeStyle=ink;ctx.lineWidth=.16*r;ctx.stroke();
        const labelY=y+2.65*r<canvas.height?y+1.6*r:y-1.6*r;
        targets.push({x,y,id:track.id});
        if(dense&&labels.some(p=>Math.hypot(p.x-x,p.y-labelY)<2.15*r))continue;
        labels.push({x,y:labelY});
        targets.push({x,y:labelY,id:track.id});
        ctx.fillStyle="#0d2026";ctx.beginPath();ctx.arc(x,labelY,r,0,Math.PI*2);ctx.fill();
        ctx.fillStyle=ink;ctx.textAlign="center";ctx.textBaseline="middle";
        ctx.font="bold "+r*1.23+"px Arial";ctx.fillText(track.id.replace(/^t/,""),x,labelY);
    }
}
$("overlay").onchange=()=>{show("pins",$("overlay").checked);sizeCanvas()};
function drawPoints(){
    const ctx=canvas.getContext("2d");
    ctx.clearRect(0,0,canvas.width,canvas.height);
    const r=Math.max(9,14*canvas.width/(canvas.clientWidth||600));
    points.forEach((point,j)=>{
        const x=point.u*canvas.width,y=point.v*canvas.height;
        ctx.fillStyle="#d1fa62";ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill();
        ctx.fillStyle="#12200c";ctx.textAlign="center";ctx.textBaseline="middle";
        ctx.font=`bold ${r}px Arial`;ctx.fillText(j+1,x,y);
    });
}
function pointForm(){
    const list=$("landmarks");
    list.replaceChildren();
    points.forEach((point,j)=>{
        const row=element("div","");row.className="point";
        row.append(element("b",j+1));
        for(const axis of ["x","y"]){
            const input=document.createElement("input");
            input.type="number";input.step="any";input.placeholder=axis.toUpperCase()+" yards";
            input.min="0";input.max=axis==="x"?120:53.334;
            input.value=point[axis]===null?"":Number(point[axis].toFixed(4));
            input.ariaLabel=`Landmark ${j+1} field ${axis}`;
            input.oninput=()=>{point[axis]=input.value===""?null:input.valueAsNumber};
            row.append(input);
        }
        const remove=element("button","×");remove.ariaLabel="Remove landmark "+(j+1);
        remove.onclick=()=>{points.splice(j,1);pointForm()};
        row.append(remove);list.append(row);
    });
    drawPoints();
}
canvas.onclick=e=>{
    const bounds=canvas.getBoundingClientRect();
    if(!editing){
        if(!estimated||!focusTrack)return;
        const x=e.clientX-bounds.left,y=e.clientY-bounds.top;
        let nearest=null,best=21;
        for(const p of targets){
            const distance=Math.hypot(p.x*bounds.width/canvas.width-x,p.y*bounds.height/canvas.height-y);
            if(distance<best){nearest=p.id;best=distance}
        }
        if(nearest||selected)focusTrack(selected===nearest?null:nearest);
        return;
    }
    if(points.length>=12)return;
    points.push({u:(e.clientX-bounds.left)/bounds.width,v:(e.clientY-bounds.top)/bounds.height,x:null,y:null});
    pointForm();
    $("landmarks").lastElementChild.querySelector("input").focus({preventScroll:true});
};
$("clear").onclick=()=>{points=[];pointForm()};
function calibrate(active){
    editing=active;
    canvas.classList.remove("tracks");
    show("pins",active); show("calibration",active);show("ready",!active);
    $("play").disabled=$("scrub").disabled=active;
    text("edit",active?(custom||wide?"Back to automatic":"Back to clip"):(custom||wide?"Mark field manually":"Inspect calibration"));
    text("run",active?"Analyze with landmarks →":"Analyze clip →");
    if(active){
        canvas.ariaLabel="Mark first-frame field landmarks";
        video.pause();
        if(video.readyState)video.currentTime=0;
        sizeCanvas();pointForm();
    }
}
$("edit").onclick=()=>{status("videoStatus","");calibrate(!editing)};
function setup(){
    selected=null;
    fieldCursor=null;
    estimated=undefined;
    coverage.clear();
    focusTrack=null;
    targets.length=0;
    $("map").replaceChildren();
    $("roster").replaceChildren();
    show("overlayControl",false);show("pins",false);
    show("paths",false);show("result",false);show("setup",true);
    status("videoStatus","");
}
function busy(value){
    for(const id of ["choose","demo","wide","file","run","edit"])$(id).disabled=value;
    $("setup").setAttribute("aria-busy",String(value));
}
async function load(source,scrimmage=false){
    setup();
    const v=++version;
    video.pause();
    if(sourceUrl)URL.revokeObjectURL(sourceUrl);
    sourceUrl=undefined;
    custom=!!source;wide=scrimmage;file=source;points=[];
    $("snap").value=0;
    $("pan").checked=custom;
    $("level").value="nfl";
    show("demo",custom||wide);
    show("wide",!wide);
    text("filename",custom?source.name:wide?"Pocket drill":"Pursuit drill");
    text("source",custom?"Local clip":"Synthetic footage");
    text("setupTag",custom?"Your footage":wide?"Sample 02   /   11 vs 11":"Sample 01   /   3 vs 3");
    text("setupTitle",custom?"Field detection":wide?"Pocket drill":"Pursuit drill");
    text("setupCopy",custom?"Looking for yard lines and hash marks. If the field is unclear, you can still inspect tracks on the video.":wide?
        "The camera starts wide, then the line closes in. The analyzer receives only the video.":
        "Six players and four known field landmarks. Open your own clip or try 11 vs 11 to detect the field automatically.");
    calibrate(false);
    $("run").disabled=$("edit").disabled=true;
    if(custom||wide){
        video.src=custom?(sourceUrl=URL.createObjectURL(source)):"/studio/Scrimmage.mp4";
        $("ready").replaceChildren(element("b","Automatic calibration"),element("span","Visible players only · Local analysis"));
        return analyze();
    }
    video.src="/studio/Drill.mp4";
    $("ready").replaceChildren(element("b","Calibrated field"),element("span","48 frames · 24 fps · 720p"));
    try{
        const calibration=await request("/studio/Calibration.json");
        if(v!==version)return;
        points=calibration.points;
        $("run").disabled=$("edit").disabled=false;
    }catch{
        if(v===version)status("videoStatus","The sample is unavailable. Open your own MP4 to continue.",true);
    }
}
$("choose").onclick=()=>$("file").click();
$("file").onchange=()=>{
    const f=$("file").files[0];
    $("file").value="";
    if(!f)return;
    if(f.size>50*1024**2){
        setup();calibrate(false);status("videoStatus","Choose a clip up to 50 MiB. Previous clip retained.",true);
        return;
    }
    load(f);
};
$("demo").onclick=()=>load();
$("wide").onclick=()=>load(null,true);
$("reset").onclick=()=>{setup();calibrate(true)};
$("run").onclick=()=>analyze();
async function analyze(){
    const manual=editing||!(custom||wide);
    if(manual){
        let problem;
        if(points.length<4||points.some(p=>!Number.isFinite(p.x)||!Number.isFinite(p.y)))
            problem="Mark at least four points and fill in both coordinates for each.";
        else if(!$("snap").checkValidity()||$("snap").value==="")
            problem="Use a whole frame number from 0 to 149.";
        else if(points.some(p=>p.x<0||p.x>120||p.y<0||p.y>53.334))
            problem="Use field coordinates between 0 and 120 downfield and 0 and 53⅓ across.";
        if(problem){calibrate(true);status("videoStatus",problem,true);return}
    }
    const v=version;
    busy(true);
    calibrate(false);
    text("run","Analyzing…");
    const started=performance.now();
    const message=manual?"Matching people across frames":"Detecting field markings and tracking people";
    const progress=()=>status("videoStatus",message+" · "+Math.floor((performance.now()-started)/1000)+" s");
    progress();
    const timer=setInterval(progress,1000);
    try{
        const data=new FormData();
        const clip=file||await fetch(video.src).then(r=>{if(!r.ok)throw Error("Sample unavailable.");return r.blob()});
        data.append("video",clip,file?.name||"source.mp4");
        if(manual)data.append("calibration",JSON.stringify({
            points:points.map(p=>({...p,y:Math.min(p.y,160/3)})),level:$("level").value,
            snap_frame:Number($("snap").value),propagate:$("pan").checked
        }));
        const output=await request("/analysis/video",{method:"POST",body:data});
        if(v!==version)return;
        estimated=output;
        showResults();
        status("videoStatus","");
    }catch(error){
        if(v===version){
            calibrate(manual);
            status("videoStatus",error.message,true);
        }
    }finally{
        clearInterval(timer);
        if(v===version){
            busy(false);
            if(!editing)text("run","Analyze clip →");
        }
    }
}
$("export").onclick=()=>download(new Blob([JSON.stringify(estimated,null,2)],{type:"application/json"}),"hindsight-tracks.json");
$("diagram").onclick=async()=>{
    const id=selected,source=estimated;
    status("diagramStatus","");
    $("diagram").disabled=true;
    try{
        const png=await renderDiagram($("map").firstElementChild,source,id,custom);
        download(png,id?"hindsight-"+id+".png":"hindsight-paths.png");
    }catch{
        if(estimated===source)status("diagramStatus","Couldn’t export the diagram. Try again or save JSON.",true);
    }finally{$("diagram").disabled=false}
};

const colors={teamA:"#78c9ff",teamB:"#ff948a",unknown:"#e6e8e7"};
function field(id,points,minimumWidth,minimumHeight){
    const compact=id==="map"&&$(id).clientWidth<520;
    const width=compact?480:860,height=compact?320:455;
    const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
    const start=Math.min(...xs),end=Math.max(...xs);
    const top=Math.min(...ys),bottom=Math.max(...ys);
    const scale=Math.min((width-90)/Math.max(end-start,minimumWidth),(height-70)/Math.max(bottom-top,minimumHeight));
    const X=x=>width/2+(x-(start+end)/2)*scale;
    const Y=y=>height/2+(y-(top+bottom)/2)*scale;
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox",`0 0 ${width} ${height}`);
    svg.setAttribute("role","img");svg.setAttribute("aria-label",id==="map"?"Estimated paths in yards":"Projected players after release");
    $(id).replaceChildren(svg);
    function shape(tag,props,label){
        const item=document.createElementNS(svg.namespaceURI,tag);
        for(const [k,v] of Object.entries(props))item.setAttribute(k,v);
        if(label!==undefined)item.textContent=label;
        svg.append(item);
        return item;
    }
    function line(a,b,stroke,weight=1,dash=""){
        return shape("line",{x1:X(a.x),y1:Y(a.y),x2:X(b.x),y2:Y(b.y),stroke,"stroke-width":weight,"stroke-dasharray":dash});
    }
    function dot(p,fill,r,label){
        shape("circle",{cx:X(p.x),cy:Y(p.y),fill,r,stroke:"#102721","stroke-width":2});
        if(label!==undefined)shape("text",{x:X(p.x),y:Y(p.y)+5,"text-anchor":"middle","font-size":14,"font-weight":700,fill:"#0d171b"},label);
    }
    const relative=id==="map"&&estimated?.provenance.relative;
    const level=id==="map"?estimated?.provenance.level:"nfl";
    const inset=level==="college"?20:level==="high_school"?160/9:70.75/3;
    for(let x=0;x<=120;x++){
        if(x%5===0){
            if(x%10===0&&x<120)shape("rect",{x:X(x),y:Y(0),width:scale*5,height:scale*160/3,fill:"#ffffff06"});
            line({x,y:0},{x,y:160/3},"#588075",1.4);
            if(X(x)>15&&X(x)<width-15)
                shape("text",{x:X(x),y:21,fill:"#b0cbbf","font-size":14,"text-anchor":"middle"},
                    relative?(x>60?"+":"")+(x-60):x);
        }else for(const y of [inset,160/3-inset])line({x,y:y-.32},{x,y:y+.32},"#68887b",1.5);
    }
    for(const y of [0,160/3])line({x:0,y},{x:120,y},"#bbcfc2",3);
    function cursor(){
        const ring=shape("circle",{r:11,stroke:"#d1fa62","stroke-width":3,fill:"#101416aa",visibility:"hidden","data-cursor":""});
        return point=>{
            ring.setAttribute("visibility",point?"visible":"hidden");
            if(point){
                ring.setAttribute("cx",X(point.x));
                ring.setAttribute("cy",Y(point.y));
            }
        };
    }
    function projection(p){
        const stroke="var(--future)",cx=X(p.x),cy=Y(p.y);
        const origin={x:p.origin_x,y:p.origin_y};
        shape("circle",{cx,cy,r:p.radius_yards*scale,stroke,"stroke-width":2,
            fill:stroke,"fill-opacity":.15,"data-radius-yards":p.radius_yards});
        line(origin,p,stroke,5,"10 7").setAttribute("data-projection","true");
        shape("path",{d:`M${cx} ${cy-10}l10 10 -10 10 -10 -10Z`,fill:stroke,stroke:"#142222","stroke-width":2});
        svg.setAttribute("aria-label",relative?"Relative yards. The dashed line projects half a second beyond the last observation.":
            `Tracked paths in yards. The dashed line shows an ML estimate 0.5 seconds after the final sample at X ${p.x.toFixed(1)}, Y ${p.y.toFixed(1)}.`);
    }
    const overlap=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y)*scale<32;
    return {line,dot,cursor,projection,overlap};
}

const trackName=id=>"Track "+id.replace(/^t/,"");
function metric(value,label,unit=""){
    const item=element("div",""),number=element("strong",value);
    if(unit)number.append(element("span"," "+unit));
    item.append(number,element("small",label));
    return item;
}
function seekClip(seconds){
    video.pause();
    video.currentTime=seconds;
    transport();
    drawTracks(seconds);
    video.closest(".player").scrollIntoView({block:"nearest"});
}
function projectionPanel(p){
    show("movementProjection",!!p);
    show("projectionLegend",!!p);
    const jump=$("projectionOrigin");
    if(!p){
        jump.onclick=null;
        delete jump.dataset.time;
        return;
    }
    const seconds=p.source_frame/estimated.provenance.fps;
    const shift=Math.hypot(p.x-p.origin_x,p.y-p.origin_y).toFixed(1);
    const radius=p.radius_yards.toFixed(2)+" yd";
    text("projectionShift",shift+" yd displacement");
    text("mapRadius",radius+" error radius");
    text("projectionRadius",`The ${radius} radius shows the 80th percentile of errors on held-out plays from one game with added noise. Errors on this clip can be larger.`);
    text("originTime","▶ "+seconds.toFixed(2)+" s");
    jump.dataset.time=seconds;
    jump.onclick=()=>seekClip(seconds);
}
$("projectionMap").onclick=()=>{
    $("paths").focus({preventScroll:true});
    $("paths").scrollIntoView({block:"center"});
};
function movementPanel(projection){
    const movement=selected&&estimated.movement?.[selected];
    show("overview",!movement);
    show("movement",!!movement);
    show("allTracks",!!selected);
    show("trackHint",!selected&&!!estimated.movement);
    text("resultTitle",selected?trackName(selected)+(movement?" movement":""):"Track estimates");
    $("moments").replaceChildren();
    projectionPanel(projection);
    if(!movement)return;
    const {fps,snap_frame}=estimated.provenance;
    const {observed_seconds,path_yards,peak_speed_yps,peak_speed_t,cut,closest}=movement;
    $("totals").replaceChildren(
        metric(Number.isFinite(path_yards)?path_yards.toFixed(1):"—","Distance",Number.isFinite(path_yards)?"yd":""),
        metric(observed_seconds.toFixed(1),"Observed","s")
    );
    function moment(label,value,unit,t,frame,missing){
        if(!Number.isFinite(value)||!Number.isFinite(t)){
            const empty=element("div",label);
            empty.className="moment";
            empty.append(element("span",missing));
            $("moments").append(empty);
            return;
        }
        // Track timestamps are relative to the snap. The transport always
        // shows time from the start of the source clip, including pre-snap film.
        const seconds=Math.max(0,Number.isInteger(frame)?frame/fps:t+snap_frame/fps);
        const duration=video.duration||estimated.quality.decoded_frames/fps;
        const button=element("button","");
        button.className="moment";
        button.dataset.time=seconds;
        button.style.setProperty("--at",Math.min(100,100*seconds/duration)+"%");
        const name=element("span",label);
        const amount=value.toFixed(unit==="°"?0:1)+unit;
        name.append(element("strong",amount));
        button.append(name,element("time","▶ "+seconds.toFixed(2)+" s"));
        button.ariaLabel=`${label}, ${amount}. Jump to ${seconds.toFixed(2)} seconds in the clip`;
        button.onclick=()=>seekClip(seconds);
        $("moments").append(button);
    }
    const hasMoments=Number.isFinite(peak_speed_t)||!!cut||!!closest;
    show("momentHead",hasMoments);
    show("noMoments",!hasMoments);
    if(!hasMoments)return;
    moment("Peak speed",peak_speed_yps," yd/s",peak_speed_t,null,"No reliable speed");
    moment("Sharpest turn",cut?.degrees,"°",cut?.t,cut?.source_frame,"No clear turn ≥45°");
    moment(closest?"Closest gap · "+trackName(closest.id):"Closest gap",closest?.yards," yd",
        closest?.t,closest?.source_frame,"No reliable pair");
}

function showResults(){
    status("diagramStatus","");
    const {quality:q,frames,provenance:source,warnings}=estimated;
    const image=estimated.mode==="image";
    const counts=estimated.coverage;
    const tracks=new Map(),samples=[];
    frames.forEach((frame,index)=>{
        if(counts)coverage.set(frame,counts.frames[index]);
        for(const p of frame.players){
            if(!observed(frame,p))continue;
            if(!tracks.has(p.id))tracks.set(p.id,[]);
            const row=coverage.get(frame);
            const team=row?.unknown.includes(p.id)?"unknown":p.team;
            const point={...p,index,t:frame.t,team};
            tracks.get(p.id).push(point);samples.push(point);
        }
    });
    show("setup",false);show("paths",!image&&samples.length>0);show("result",true);
    text("method",image?"Video only · Field scale unavailable":source.relative?
        "Auto calibration · Relative yards":source.calibration==="auto"?"Auto calibration · Field located":"Landmark calibration");
    text("reset",source.calibration==="manual"?"Adjust field landmarks":"Mark field manually");
    text("mapTitle",source.relative?"Relative yards · Yard line unknown":"Paths on the field");
    show("overlayControl",true);
    canvas.classList.add("tracks");
    show("pins",$("overlay").checked);
    if(video.ended)video.currentTime=0;
    sizeCanvas();
    $("metrics").replaceChildren(metric(tracks.size,"Track IDs"),metric(counts?.peak_verified??"—","Peak in view"));
    const mean=counts?" · "+counts.mean_verified+" in view on average":"";
    const agreement=Number.isFinite(q.agreement)?` ${Math.round(100*q.agreement)}% box agreement measures overlap with detections, not position accuracy.`:"";
    text("quality",`${q.analysis_frames??q.decoded_frames} frames analyzed · ${source.output_fps} samples/s${mean}. One person can have several IDs.`+agreement);
    const peak=counts?.frames.find(f=>f.verified>0&&f.verified===counts.peak_verified);
    show("peak",!!peak);
    if(peak){
        const time=peak.source_frame/source.fps;
        text("peak","▶ Most in view · "+time.toFixed(2)+" s");
        $("peak").onclick=()=>{selectTrack(null);seekClip(time)};
    }
    text("warnings",[...warnings,...(image?[]:["Jersey groups are estimates. Officials may be included."])].join(" "));
    canvas.ariaLabel="Select a track by tapping its marker";
    if(image)text("trackHint","Tap a marker on the video to isolate a track.");
    else if(Object.values(estimated.movement||{}).some(m=>m?.projection)){
        $("trackHint").replaceChildren(element("b","◆ "), "A diamond marks tracks with a half-second ML estimate.");
    }else text("trackHint","Inspect speed, direction changes and gaps.");
    const roster=$("roster");
    roster.replaceChildren();
    const ranked=[...tracks];
    const crowded=tracks.size>12;
    const seconds=key=>estimated.movement?.[key]?.observed_seconds??tracks.get(key).length/source.output_fps;
    if(crowded)ranked.sort(([a],[b])=>seconds(b)-seconds(a));
    roster.classList.toggle("crowded",crowded);
    function draw(plot,active){
        const ends=[];
        for(const [key,path] of ranked){
            const color=colors[path[0].team]||colors.unknown;
            const focus=selected===key;
            if(focus!==active)continue;
            const dim=selected&&!focus||crowded&&!focus&&!seconds(key);
            for(let j=1;j<path.length;j++){
                if(path[j].index===path[j-1].index+1&&path[j].t-path[j-1].t<1.5/source.output_fps)
                    plot.line(path[j-1],path[j],dim?color+"45":color,focus?6:3);
            }
            plot.dot(path[0],dim?color+"80":color,4);
            ends.push({key,color,focus,dim,point:path.at(-1)});
        }
        // Keep each marker at its actual field coordinates. In a crowd,
        // reserve space for the longest visible tracks and the selected ID.
        const labels=[];
        for(const {key,color,focus,dim,point} of ends){
            const compact=crowded&&!focus&&(dim||labels.some(p=>plot.overlap(p,point)));
            if(!compact)labels.push(point);
            plot.dot(point,focus?"#d1fa62":dim?color+"80":color,compact?5:14,
                compact?undefined:key.replace(/^t/,""));
        }
    }
    function drawMap(p){
        const visible=crowded&&selected?tracks.get(selected):samples;
        const bounds=p?[...visible,{x:p.x-p.radius_yards,y:p.y-p.radius_yards},
            {x:p.x+p.radius_yards,y:p.y+p.radius_yards}]:visible;
        const plot=field("map",bounds,15,8);
        draw(plot,false);
        if(p)plot.projection(p);
        draw(plot,true);
        fieldCursor=selected?plot.cursor():null;
        text("mapNote",selected?`${trackName(selected)} · The lime ring follows the clip. Gaps in the path indicate missing samples.`:
            crowded?"Overlapping labels and short fragments are hidden. Select a track to zoom in. Multiple IDs can belong to one player.":
            "Each trace follows one track. A break means the player went unobserved. Select a track to isolate it.");
    }
    function selectTrack(id){
        selected=id;
        show("clearTrack",!!selected);
        for(const row of roster.children)row.setAttribute("aria-pressed",String(selected===row.dataset.track));
        const p=selected&&estimated.movement?.[selected]?.projection;
        movementPanel(p);
        if(!image&&samples.length)drawMap(p);
        if(selected){
            const path=tracks.get(selected);
            const t=video.currentTime-source.snap_frame/source.fps;
            if(!path.some(p=>Math.abs(p.t-t)<=.5/source.output_fps)){
                video.pause();
                video.currentTime=Math.max(0,path[0].t+source.snap_frame/source.fps);
            }
        }
        transport();
        drawTracks(video.currentTime);
    }
    focusTrack=selectTrack;
    $("clearTrack").onclick=()=>selectTrack(null);
    $("allTracks").onclick=()=>{selectTrack(null);roster.firstElementChild?.focus({preventScroll:true})};
    for(const [key,path] of ranked){
        const row=element("button","");row.className="row";row.dataset.track=key;
        row.setAttribute("aria-controls",image?"clip":"movement map");
        const label=element("span","");const marker=element("i","");
        marker.style.background=colors[path[0].team]||colors.unknown;
        label.append(marker,trackName(key));
        const move=estimated.movement?.[key];
        if(move?.projection){
            const diamond=element("b"," ◆");
            diamond.title="Half-second ML estimate available";
            label.append(diamond);
        }
        const summary=move?.observed_seconds
            ? (Number.isFinite(move.path_yards)?move.path_yards.toFixed(1)+" yd":"—")+" · "+move.observed_seconds.toFixed(1)+" s"
            : path.length+" samples";
        row.append(label,element("span",summary));
        row.onclick=()=>{
            selectTrack(key===selected?null:key);
            if($("result").getBoundingClientRect().top<0)$("result").scrollIntoView({block:"start"});
        };
        roster.append(row);
    }
    selectTrack(null);
}

let initialized=false,forecastVersion=0,target=null;
async function listPasses(){
    status("forecastStatus","Loading pass plays…");
    try{
        const {games}=await request("/games");
        const indexes=await Promise.all(games.map(game=>request("/plays?gameId="+game.gameId)));
        const passes=indexes.flatMap(game=>game.plays).filter(p=>["C","IN","I"].includes(p.passResult)&&!p.simulated);
        if(!passes.length)throw new Error("No recorded pass plays are loaded.");
        $("pass").replaceChildren(...passes.map(p=>new Option(`${p.possessionTeam} · Q${p.quarter} ${p.gameClock} · ${p.down} & ${p.yardsToGo} · #${p.playId}`,p.id)));
        if(passes.some(p=>p.id==="2022090800_1030"))$("pass").value="2022090800_1030";
        initialized=true;
        predict();
    }catch(error){status("forecastStatus",error.message,true)}
}
async function predict(){
    const seq=++forecastVersion;
    const path="/plays/"+encodeURIComponent($("pass").value);
    const query=new URLSearchParams({horizonFrames:$("horizon").value});
    if(target!==null)query.set("targetNflId",target);
    status("forecastStatus","Estimating positions at the selected time…");
    text("verdict","");text("context","");text("scenario","Model projection");
    for(const id of ["receivers","projection","notes"])$(id).replaceChildren();
    try{
        const [play,result]=await Promise.all([request(path),request(path+"/forecast?"+query)]);
        if(seq!==forecastVersion)return;
        text("scenario",result.trainingGame?"Simulation · Training game":"Simulation · Pass model");
        const players=result.players.map(p=>({...play.players.find(r=>r.nflId===p.nflId),...p}));
        const chart=field("projection",players,43,49);
        const focal=target??result.receivers.find(r=>r.eligible)?.nflId??result.receivers.find(r=>r.inBounds!==false)?.nflId;
        if(focal===undefined)throw new Error("All receivers project out of bounds. Try a shorter time after release.");
        const focus=players.find(p=>p.nflId===focal);
        const distance=p=>Math.hypot(p.x-focus.x,p.y-focus.y);
        const nearest=players.filter(p=>p.side==="defense").sort((a,b)=>distance(a)-distance(b))[0];
        chart.line({x:play.lineOfScrimmage,y:0},{x:play.lineOfScrimmage,y:160/3},"#e7f4fcaa",2,"6 6");
        chart.line(focus,nearest,"#d1fa62",3,"5 4");
        for(const p of players)if(p!==focus)chart.dot(p,p.side==="offense"?colors.teamA:colors.teamB,8);
        chart.dot(nearest,colors.teamB,12,nearest.jerseyNumber);
        chart.dot(focus,"#d1fa62",15,focus.jerseyNumber);
        text("context",`${result.horizonSeconds.toFixed(1)} seconds after release · ${play.possessionTeam} offense against ${play.defensiveTeam}. The dashed line connects the selected receiver to the nearest projected defender.`);
        for(const p of result.receivers){
            const row=element("button","");row.className="row";
            row.setAttribute("aria-pressed",String(focal===p.nflId));
            const title=element("span",`#${p.jerseyNumber}  ${p.name}`);
            if(p.inBounds===false){
                row.disabled=true;
                title.append(document.createElement("br"),element("small","Out of bounds"));
            }else if(!p.eligible)title.append(document.createElement("br"),element("small","Behind the line"));
            row.append(title,element("span",`${p.separationYards.toFixed(2)} yd`));
            row.onclick=()=>{target=p.nflId;predict()};
            $("receivers").append(row);
        }
        text("verdict",result.review?.reason??"Select a receiver to test that read.");
        $("notes").replaceChildren(...result.notes.map(n=>element("p",n)));
        status("forecastStatus",result.trainingGame?"The model trained on this game. The projected gaps illustrate its behavior and do not predict catch probability.":"");
    }catch(error){
        if(seq===forecastVersion)status("forecastStatus",error.message,true);
    }
}
$("pass").onchange=()=>{target=null;predict()};
$("horizon").onchange=()=>{target=null;predict()};
function route(){
    const mode=location.hash==="#forecast"?"forecast":"film";
    for(const a of document.querySelectorAll("nav a")){
        if(a.hash==="#"+mode)a.setAttribute("aria-current","page");
        else a.removeAttribute("aria-current");
    }
    show("forecast",mode==="forecast");show("film",mode==="film");
    if(mode==="forecast"){
        video.pause();if(!initialized)listPasses();
    }
    window.scrollTo(0,0);
}
window.onhashchange=route;
load();
route();
