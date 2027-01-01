/* Export a silent, local 4:5 product demo from the same assets and API as
   the browser. Run with the workspace server running. Needs Playwright
   (Chrome), FFmpeg on PATH or FFMPEG, and no external footage. */
const { chromium }=require(process.env.PLAYWRIGHT_PATH || "playwright");
const { spawn }=require("node:child_process");
const { once }=require("node:events");
const fs=require("node:fs");
const path=require("node:path");
const folder=path.resolve(__dirname,"../packages/replay-engine/hindsight/Studio");
const fps=24;
const cuts=[0,72,168,264,360,504,576];
const inspect=process.argv.includes("--inspect");

async function compose(){
    const browser=await chromium.launch({channel:"chrome",headless:true});
    const output=path.join(folder,"Hindsight.mp4");
    const pending=path.join(folder,".render-"+process.pid+".mp4");
    let ff;
    try{
        const page=await browser.newPage();
        await page.goto(new URL("/studio/Player.html",process.env.HINDSIGHT_URL||"http://127.0.0.1:8765/").href);
        await page.evaluate(async ({cuts,fps})=>{
            async function get(url,options){
                const response=await fetch(url,options);
                if(!response.ok)throw new Error(await response.text());
                return response.json();
            }
            const upload=new FormData();
            upload.append("video",await fetch("/studio/Scrimmage.mp4").then(r=>r.blob()),"source.mp4");
            const result=await get("/analysis/video",{method:"POST",body:upload});
            const pass=await get("/plays/2022090800_1030/forecast?horizonFrames=10");
            if(result.mode!=="field"||result.provenance.calibration!=="auto"||result.quality.tracks!==22||
               !pass.simulated||!pass.trainingGame||pass.receivers.length!==5)
                throw new Error("Source analysis changed. Check the captions before rendering.");
            const series=new Map();
            for(const f of result.frames){
                for(const p of f.players){
                    if(!series.has(p.id))series.set(p.id,[]);
                    series.get(p.id).push({...p,t:f.t});
                }
            }
            if([...series.values()].some(row=>row.length!==20||row.some(p=>p.u===undefined)))
                throw new Error("Incomplete drill");
            const [runner,stats]=Object.entries(result.movement)
                .filter(([id,m])=>m.closest&&m.closest.t>=.8&&m.closest.t<1.9&&m.path_yards&&
                    result.coverage.frames.every(row=>row.t>m.closest.t||
                        [id,m.closest.id].every(key=>row.verified_ids.includes(key))))
                .sort((a,b)=>b[1].path_yards-a[1].path_yards)[0];
            const gap=stats.closest;
            const live=document.createElement("canvas");
            live.style.cssText="position:fixed;width:800px;height:720px;left:-1000px";
            document.body.append(live);
            const rig=await (await import("/studio/model.js")).studio(live);
            const kit={late:true,number:15,cloth:[.0008,.049,.251],trim:[1,.535,.024],zoom:1};
            const loadMovie=async (file)=>{
                const el=document.createElement("video");
                el.muted=true;
                await new Promise((resolve,reject)=>{
                    el.onloadeddata=resolve;
                    el.onerror=()=>reject(new Error(file));
                    el.src="/studio/"+file;
                });
                return el;
            };
            const cut=await loadMovie("Cut.mp4"), drill=await loadMovie("Scrimmage.mp4");
            const detail=new Image();detail.src="/studio/Detail.png";await detail.decode();
            const canvas=document.createElement("canvas");
            canvas.width=1080;canvas.height=1350;
            const ctx=canvas.getContext("2d",{alpha:false});
            const paper="#101618",white="#f8faf9",green="#d1fa62",muted="#bbc8c9",blue="#79c8ff",red="#ff9488";
            const ink=p=>p.team==="teamA"?blue:red;
            const clamp=x=>Math.max(0,Math.min(1,x));
            const ease=x=>1-Math.pow(1-clamp(x),3);
            function rect(x,y,w,h,fill){ctx.fillStyle=fill;ctx.fillRect(x,y,w,h)}
            function text(value,x,y,size,color=white,weight="bold",font="Arial",align="left"){
                ctx.fillStyle=color;ctx.textAlign=align;ctx.font=`${weight} ${size}px ${font}`;
                ctx.fillText(value,x,y);
            }
            function dot(x,y,r,color){
                ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
            }
            function line(x1,y1,x2,y2,color,w=2){
                ctx.strokeStyle=color;ctx.lineWidth=w;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
            }
            function gradient(y,h,from,to){
                const fade=ctx.createLinearGradient(0,y,0,y+h);
                fade.addColorStop(0,from);fade.addColorStop(1,to);rect(0,y,1080,h,fade);
            }
            function mast(number,title){
                ctx.save();ctx.translate(60,49);ctx.scale(1.52,1.52);
                ctx.fillStyle=green;
                ctx.fill(new Path2D("M9 2h7l-3 10h8L24 2h7l-8 28h-7l3-11h-8L8 30H1zM0 2h6L4 9zM34 30h-6l2-7z"));
                ctx.restore();
                text("HINDSIGHT",126,90,42,white,"italic bold");
                text(number+"  /  "+title,1015,83,24,green,"bold","Consolas","right");
            }
            function drawField(t,highlight){
                const pair=[runner,gap.id].flatMap(id=>series.get(id));
                const x0=(Math.min(...pair.map(p=>p.x))+Math.max(...pair.map(p=>p.x)))/2;
                const y0=(Math.min(...pair.map(p=>p.y))+Math.max(...pair.map(p=>p.y)))/2;
                const X=x=>540+(x-x0)*53,Y=y=>733+(y-y0)*53;
                rect(60,365,960,736,"#16372f");
                for(let x=0;x<=120;x+=5){
                    if(X(x)<60||X(x)>970)continue;
                    line(X(x),365,X(x),1101,"#487268");
                    text((x>60?"+":"")+(x-60),X(x)+12,407,23,"#aecbc2","500","Consolas");
                }
                text("Relative yards",92,1062,30,"#aecbc2","500","Consolas");
                ctx.lineCap="round";
                if(highlight){
                    const a=series.get(runner).find(p=>Math.abs(p.t-gap.t)<.001);
                    const b=series.get(gap.id).find(p=>Math.abs(p.t-gap.t)<.001);
                    line(X(a.x),Y(a.y),X(b.x),Y(b.y),green,6);
                }
                for(const [id,values] of series){
                    if(id!==runner&&id!==gap.id)continue;
                    const color=ink(values[0]);
                    const end=t*(values.length-1);
                    const m=Math.floor(end);
                    for(let j=1;j<values.length;j++){
                        const a=values[j-1],b=values[j];
                        if(values[j].t<=gap.t)line(X(a.x),Y(a.y),X(b.x),Y(b.y),j<=m?color:color+"38",j<=m?6:3);
                    }
                    const a=values[m],b=values[Math.min(m+1,values.length-1)];
                    const x=X(a.x+(b.x-a.x)*(end-m)),y=Y(a.y+(b.y-a.y)*(end-m));
                    if(highlight&&(id===runner||id===gap.id))dot(x,y,27,green);
                    dot(x,y,21,color);text(id.slice(1),x,y+9,25,paper,"bold","Arial","center");
                }
            }
            async function movie(el,time,x,y,w,h){
                const target=Math.min(time,el.duration-.02);
                if(Math.abs(el.currentTime-target)>1e-6){
                    await new Promise((resolve,reject)=>{
                        el.onseeked=resolve;el.onerror=reject;el.currentTime=target;
                    });
                }
                ctx.drawImage(el,x,y,w,h);
            }
            window.drawFrame=async n=>{
                const j=cuts.findLastIndex(v=>v<=n);
                const f=n-cuts[j],duration=cuts[j+1]-cuts[j],t=f/(duration-1);
                rect(0,0,1080,1350,paper);
                if(j===0){
                    await movie(cut,(f+.25)/fps,-284,80,1648,1030);
                    gradient(80,194,paper,"#10161800");
                    gradient(957,153,"#10161800",paper);
                    mast("01","PLAYER MOTION");
                    text("Read the cut.",59,1174,103);
                    text("Original 3D drill   /   Half speed",64,1252,34,green,"500");
                }else if(j===1){
                    const foot=f>=54;
                    const frame=foot?31+Math.floor((f-54)*.62):36;
                    const angle=foot?1.32-.32*(f-54)/42:-1.25+2.17*(.5-.5*Math.cos(f/53*Math.PI));
                    rig.draw({...kit,frame,angle,tilt:foot?.12:.04,mode:foot?"boot":"body"});
                    ctx.drawImage(live,0,180,1080,972);
                    gradient(180,80,paper,"#10161800");
                    gradient(1095,57,"#10161800",paper);
                    mast("02","LIVE 3D");
                    text(foot?"Drive off the turf.":"Hold the plant.",58,1214,77);
                    text("59° left cut    /    "+rig.poses[frame][21].toFixed(2)+" yd/s    /    48 Hz drill",62,1287,33,green,"500");
                }else if(j===2){
                    mast("03","VIDEO ANALYSIS");
                    text("11 vs 11.",58,220,91);
                    text("One camera.",58,315,91);
                    const time=(Math.floor(f/2)+.25)/fps;
                    await movie(drill,time,0,387,1080,607.5);
                    const at=Math.min(time*10,19),m=Math.floor(at);
                    const row=result.coverage.frames[Math.round(at)];
                    for(const [id,values] of series){
                        if(!row.verified_ids.includes(id))continue;
                        const a=values[m],b=values[Math.min(m+1,19)];
                        const x=(a.u+(b.u-a.u)*(at-m))*1080,y=387+(a.v+(b.v-a.v)*(at-m))*607.5;
                        const emphasis=id===runner||id===gap.id;
                        ctx.beginPath();ctx.ellipse(x,y,emphasis?16:10,emphasis?6:4,0,0,Math.PI*2);
                        ctx.lineWidth=5;ctx.strokeStyle=paper;ctx.stroke();ctx.lineWidth=3;ctx.strokeStyle=ink(a);ctx.stroke();
                        if(emphasis){
                            dot(x,y+26,16,paper);text(id.slice(1),x,y+33,21,ink(a),"bold","Arial","center");
                        }
                    }
                    text(row.verified+" in view",59,1110,58);
                    text("Field detected automatically",59,1176,56);
                    text("Synthetic footage   /   OpenCV YOLOX-S",63,1262,32,green,"500");
                }else if(j===3){
                    mast("04","FIELD TRACKS");
                    text("From pixels to yards",57,218,82);
                    text("Two opposing jerseys, sampled at 10 Hz.",62,295,40,muted,"500");
                    drawField(clamp(f/48)*gap.t/1.9,f>=48);
                    text("Track "+runner.slice(1)+" to track "+gap.id.slice(1),62,1207,55);
                    text(gap.yards.toFixed(1)+" yd",1018,1207,59,green,"bold","Arial","right");
                    text("Closest observed gap for track "+runner.slice(1)+"   /   "+gap.t.toFixed(1)+" s",63,1272,32,green,"500");
                }else if(j===4){
                    mast("05","PASS FORECAST");
                    text("Who has space?",58,220,91);
                    text("Projected gap to the nearest defender",62,306,43,muted,"500");
                    text("BUF  /  Q2  11:44    •    1.0 s after release",63,389,34,green,"bold","Consolas");
                    pass.receivers.forEach((p,i)=>{
                        const y=512+i*119;
                        const c=i===0?green:blue;
                        text("#"+p.jerseyNumber+"   "+p.position,61,y,40,white,"bold","Consolas");
                        rect(310,y-29,475,28,"#293537");
                        rect(310,y-29,475*(p.separationYards/Math.max(8,pass.receivers[0].separationYards))*ease((f-i*3)/24),28,c);
                        text(p.separationYards.toFixed(2)+" yd",1017,y,43,c,"bold","Consolas","right");
                    });
                    line(60,1086,1020,1086,"#485557");
                    text("Forecast from game tracking",60,1164,47);
                    text("This game was in the training set.",62,1229,37,muted,"500");
                    text("Separation alone cannot predict a catch.",62,1281,37,muted,"500");
                }else{
                    ctx.drawImage(detail,-303,0,1536,960);
                    gradient(0,210,"#101618c0","#10161800");
                    gradient(627,333,"#10161800",paper);
                    mast("06","HINDSIGHT");
                    text("HINDSIGHT",52,1064,145,white,"italic bold");
                    text("Football movement and coverage analysis",62,1160,45,green,"500");
                    text("Blender   /   WebGL   /   OpenCV   /   Python",64,1257,31,muted,"500","Consolas");
                }
                rect(0,1341,1080*n/(cuts.at(-1)-1),9,green);
                return canvas.toDataURL("image/jpeg",.965).split(",")[1];
            };
        },{cuts,fps});
        if(!inspect){
            ff=spawn(process.env.FFMPEG||"ffmpeg",["-loglevel","error","-y","-f","image2pipe","-vcodec","mjpeg","-framerate",String(fps),"-i","pipe:0","-an","-c:v","libx264","-preset","fast","-crf","15","-vf","scale=in_range=full:out_range=limited:in_color_matrix=bt601:out_color_matrix=bt709","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-pix_fmt","yuv420p","-movflags","+faststart",pending],{stdio:["pipe","inherit","inherit"]});
            await once(ff,"spawn");
        }
        const frames=inspect?[10,100,148,210,345,421,550]:Array.from({length:cuts.at(-1)},(_,i)=>i);
        for(const i of frames){
            const frame=Buffer.from(await page.evaluate(i=>window.drawFrame(i),i),"base64");
            if(inspect)fs.writeFileSync(path.join(require("os").tmpdir(),`hs-frame-${i}.jpg`),frame);
            else if(!ff.stdin.write(frame))await once(ff.stdin,"drain");
            if(i%60===0)console.log("Frame",i);
        }
        if(ff){
            const completed=once(ff,"close");
            ff.stdin.end();
            const [code]=await completed;
            if(code!==0)throw new Error("Video encoding failed");
            fs.renameSync(pending,output);
        }
    } finally {
        if(ff&&!ff.stdin.writableEnded){
            const stopped=once(ff,"close");
            ff.stdin.end();
            await stopped;
        }
        if(fs.existsSync(pending))fs.unlinkSync(pending);
        await browser.close();
    }
}
compose().catch(error=>{console.error(error);process.exitCode=1});
