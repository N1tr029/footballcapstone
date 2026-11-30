/* Same schemaVersion 1 API contract as the Unity viewer. No external services. */
"use strict";
const $ = id => document.getElementById(id);
const state = {play:null, alternative:null, items:[], time:0, playing:false, mode:"recorded", request:0, uploading:false, review:null};
const escapePath = encodeURIComponent;
async function api(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) {
    const detail = body.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.analysisBlockers?.join("; ") || JSON.stringify(detail || body));
  }
  return body;
}
function notice(text) { $("message").textContent = text || ""; }
function bounds(play) {
  const snap = play.frames.findIndex(f => f.frameId === play.snapFrameId);
  const fps = play.frameRate || 10;
  return {snap:Math.max(0,snap), fps, min:-Math.max(0,snap)/fps, max:(play.frames.length-1-Math.max(0,snap))/fps};
}
async function loadLibrary(mode, selectId) {
  const version = ++state.request;
  state.mode = mode; state.playing = false; $("review").disabled = true; notice("Loading plays…");
  let items;
  if (mode === "film") {
    const [clips,examples] = await Promise.all([api("/video/clips"),api("/video/examples")]);
    items = clips.clips.filter(c=>c.hasTrack).map(c=>({id:c.clip,title:c.title||c.clip,url:`/video/clips/${escapePath(c.clip)}/tracking`,clip:c.clip}));
    items.push(...examples.examples.map(c=>({id:`example:${c.name}`,title:`${c.name} · example`,url:c.tracking})));
  } else {
    const games = await api("/games");
    if (!games.games.length) throw new Error("No recorded games have been loaded.");
    const game = games.games[0];
    const index = await api(`/plays?gameId=${game.gameId}`);
    let allowed = null;
    if (mode === "receiver") allowed = new Set((await api("/receiver-whatif?flagged=true")).plays.filter(p=>p.hasSimulated).map(p=>p.playId));
    items = index.plays.filter(p=>p.gameId===index.gameId && !p.description?.startsWith("SIMULATED") && (!allowed||allowed.has(p.id))).map(p=>({id:p.id,title:`Q${p.quarter} ${p.gameClock} · ${p.description}`,url:`/plays/${escapePath(p.id)}`}));
  }
  if (version !== state.request) return;
  state.items = items;
  $("plays").replaceChildren(...items.map(p=>new Option(p.title,p.id)));
  if (!items.length) throw new Error("No usable replays are available in this library yet.");
  $("plays").value = items.some(p=>p.id===selectId) ? selectId : mode==="film" && items.some(p=>p.id==="example:nfl_sf_sea_auto") ? "example:nfl_sf_sea_auto" : items[0].id;
  await loadPlay();
}
async function loadPlay() {
  const item = state.items.find(p=>p.id===$("plays").value);
  if (!item) return;
  const version = ++state.request;
  state.playing = false; state.alternative = null; state.review = null;
  document.body.classList.remove("compare"); $("review").disabled = true;
  $("review").textContent = "Compare model alternative"; notice("Loading replay…");
  const play = await api(item.url);
  if (version !== state.request) return;
  if (play.schemaVersion !== 1 || !play.frames?.length) throw new Error("This play has no compatible tracking frames.");
  state.play = play;
  const range = bounds(play); state.time = Math.max(range.min,-1.5);
  $("seek").min = range.min; $("seek").max = range.max; $("seek").value = state.time;
  $("title").textContent = play.possessionTeam && play.defensiveTeam ? `${play.possessionTeam} vs ${play.defensiveTeam}` : item.title;
  const film = state.mode === "film";
  $("origin").textContent = film ? "ESTIMATED FROM VIDEO" : play.simulated ? "SIMULATED" : "RECORDED";
  $("origin").classList.toggle("estimate",film||play.simulated);
  $("description").textContent = play.description || item.title;
  $("evidence").textContent = film ? (play.analysisReady ? (item.clip ? "Pass evidence is available. Run a model review to compare the throw." : "Pass evidence is available in this saved example. Upload its source clip to run a fresh model review.") : `Review unavailable: ${(play.analysisBlockers||["Insufficient pass evidence"]).join("; ")}`) : "Checking available model reviews…";
  notice(""); draw();
  try {
    if (state.mode === "receiver") {
      const review = await api(`/plays/${escapePath(item.id)}/receiver-whatif`);
      if (version !== state.request) return;
      state.review = review; showReceiver(review); $("review").disabled = !review.hasSimulated;
    } else if (film) $("review").disabled = !play.analysisReady || !item.clip;
    else {
      const list = await api("/suggested");
      if (version !== state.request) return;
      const available = list.plays.some(p=>p.playId===item.id);
      $("review").disabled = !available;
      $("evidence").textContent = available ? "Compare the recorded play with the model's suggested receiver." : "This play has no exported model alternative. Choose Receiver what-if to browse paired decisions.";
    }
  } catch(error) { if(version===state.request) $("evidence").textContent=error.message; }
}
function showReceiver(review) {
  const chosen=review.chosen, alt=review.alternative, gap=review.epa_gap, wp=review.win_prob_gap;
  $("evidence").textContent = alt ? `MODEL ESTIMATE\n${chosen.name} → ${alt.name}\nCompletion: ${(chosen.p_complete*100).toFixed(0)}% → ${(alt.p_complete*100).toFixed(0)}%\nExpected points gain: +${gap.expected.toFixed(2)} (range ${gap.low.toFixed(2)} to ${gap.high.toFixed(2)})${wp ? `\nWin probability gain: ${(wp.expected*100).toFixed(1)} percentage points` : ""}\n\nThe play call and quarterback's progression are unknown. This is an estimated alternative, not proof of a mistake.` : "No alternative receiver was available.";
  $("evidence").style.whiteSpace="pre-line";
}
async function compare() {
  const item=state.items.find(p=>p.id===$("plays").value); if(!item)return;
  const version=state.request; $("review").disabled=true; notice("Loading model comparison…");
  try {
    let result;
    if(state.mode==="film") {
      const review=await api(`/video/clips/${escapePath(item.clip)}/review`,{method:"POST"});
      result=review.forecast;
      if(version===state.request) $("evidence").textContent=[review.recommendation?.call,review.recommendation?.confidence?`${review.recommendation.confidence} confidence`:null,...(review.notes||[])].filter(Boolean).join("\n");
    } else result=await api(`/plays/${escapePath(item.id)}/${state.mode==="receiver"?"receiver-whatif/simulated":"suggested"}`);
    if(version!==state.request)return;
    if(!result?.frames?.length)throw new Error("The model returned no playable forecast.");
    state.alternative=result; document.body.classList.add("compare");
    $("alternative-title").textContent=state.mode==="receiver" ? "Alternative ball path" : "Suggested receiver";
    $("review").textContent="Comparison loaded";
    notice(state.mode==="receiver" ? "Model alternative: only the ball is simulated. Players retain their recorded paths; a different throw could change their reactions." : "The right-hand replay is a model estimate. Both views share the same time relative to the snap.");
    draw();
  } finally { if(version===state.request) $("review").disabled=false; }
}
function sample(play,time) {
  const range=bounds(play), position=Math.max(0,Math.min(play.frames.length-1,time*range.fps+range.snap));
  const a=play.frames[Math.floor(position)],b=play.frames[Math.ceil(position)],t=position%1;
  const next=new Map((b.players||[]).map(p=>[p.nflId,p]));
  const mix=(p,q)=>({...p,x:p.x+(q.x-p.x)*t,y:p.y+(q.y-p.y)*t});
  // Provenance follows the nearest sample; coordinates interpolate between endpoints.
  const players=(a.players||[]).map(p=>{const q=next.get(p.nflId)||p; return {...(t<.5?p:q),x:p.x+(q.x-p.x)*t,y:p.y+(q.y-p.y)*t};});
  return {players,ball:a.ball&&b.ball?mix(a.ball,b.ball):a.ball,event:a.event,frame:a.frameId,outside:time<range.min||time>range.max};
}
function field(canvas,play,time) {
  const dpr=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;
  if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
  const c=canvas.getContext("2d");c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,h);
  const pad=18,fw=w-2*pad,fh=h-2*pad, X=x=>pad+x/120*fw,Y=y=>h-pad-y/(160/3)*fh;
  c.fillStyle="#17452f";c.fillRect(0,0,w,h);
  for(let x=10;x<110;x+=10){c.fillStyle=(x/10)%2?"#194a33":"#1c5037";c.fillRect(X(x),pad,fw/12,fh);}
  c.fillStyle="#123b2a";c.fillRect(X(0),pad,fw/12,fh);c.fillRect(X(110),pad,fw/12,fh);
  c.strokeStyle="#d3e2d599";c.lineWidth=1;c.strokeRect(pad,pad,fw,fh);
  for(let x=10;x<=110;x+=5){c.beginPath();c.moveTo(X(x),pad);c.lineTo(X(x),h-pad);c.stroke();}
  c.fillStyle="#d3e2d580";c.font=`${Math.max(8,w/80)}px system-ui`;c.textAlign="center";
  for(let x=20;x<=100;x+=10){const n=x<=60?x-10:110-x;c.fillText(n,X(x),Y(7));c.fillText(n,X(x),Y(46));}
  if(play.lineOfScrimmage){c.strokeStyle="#70bdff";c.beginPath();c.moveTo(X(play.lineOfScrimmage),pad);c.lineTo(X(play.lineOfScrimmage),h-pad);c.stroke();}
  if(play.firstDownLine){c.strokeStyle="#f5d65e";c.beginPath();c.moveTo(X(play.firstDownLine),pad);c.lineTo(X(play.firstDownLine),h-pad);c.stroke();}
  const frame=sample(play,time), roster=new Map(play.players.map(p=>[p.nflId,p])),r=Math.max(4,Math.min(8,w/100));
  for(const p of frame.players){const info=roster.get(p.nflId)||{},observed=!p.trackingStatus||p.observed,offense=info.side==="offense",color=offense?"#58bdf8":info.side==="defense"?"#ffda65":"#ced7db";
    c.beginPath();c.arc(X(p.x),Y(p.y),r,0,Math.PI*2);c.strokeStyle=color;c.lineWidth=2;c.fillStyle=color;if(observed)c.fill();else c.stroke();
    c.fillStyle="#fff";c.textAlign="left";c.font=`${Math.max(8,r+2)}px system-ui`;
    c.fillText(info.jerseyNumber>0&&info.jerseyNumberKnown!==false?`#${info.jerseyNumber}`:info.trackId||info.position||String(p.nflId),X(p.x)+r+2,Y(p.y)-r);
  }
  if(frame.ball){const b=frame.ball;c.save();c.translate(X(b.x),Y(b.y));c.rotate(-.45);c.fillStyle="#9b542d";c.strokeStyle="#ffe0ba";c.lineWidth=1.2;c.beginPath();c.ellipse(0,0,r*1.3,r*.7,0,0,Math.PI*2);c.fill();c.stroke();c.strokeStyle="#fff";c.beginPath();c.moveTo(-r*.5,0);c.lineTo(r*.5,0);c.stroke();c.restore();}
  if(frame.outside){c.fillStyle="#10221ed9";c.fillRect(0,0,w,30);c.fillStyle="#f7e2b7";c.textAlign="center";c.font="12px system-ui";c.fillText("Outside this replay's time window · endpoint held",w/2,20);}
  return frame;
}
function draw() {
  $("play").textContent=state.playing?"Pause":"Play";
  if(!state.play)return;
  const frame=field($("original"),state.play,state.time);
  if(state.alternative)field($("alternative"),state.alternative,state.time);
  $("seek").value=state.time;$("clock").textContent=`${state.time.toFixed(1)} s from snap`;
  const seen=frame.players.filter(p=>!p.trackingStatus||p.observed).length;
  $("count").textContent=`${seen} / ${state.play.players.length}`;
  $("quality").textContent=`Players observed · ${frame.players.length-seen} estimated positions. Ball: ${frame.ball?.dataOrigin || (frame.ball?"recorded":"unavailable")}.`;
  $("event").textContent=frame.event?`Frame ${frame.frame} · ${frame.event.replaceAll("_"," ")}`:`Frame ${frame.frame}`;
}
async function upload(file) {
  if(!file||state.uploading)return;
  state.uploading=true;$("upload").disabled=true;
  try {
    notice("Uploading video…");const form=new FormData();form.append("file",file);form.append("autoAnalyze","true");
    const ticket=await api("/video/uploads",{method:"POST",body:form});
    if(!ticket.analysisJobId)throw new Error("The API returned no automatic analysis job.");
    history.replaceState(null,"",`/demo?job=${escapePath(ticket.analysisJobId)}`);
    await followJob(ticket.analysisJobId);
  } finally {state.uploading=false;$("upload").disabled=false;$("file").value="";}
}
async function followJob(jobId) {
    for(;;){const job=await api(`/video/jobs/${escapePath(jobId)}`);
      if(job.state==="failed")throw new Error(job.error||"Automatic analysis failed.");
      if(job.state==="done"){
        const plays=job.result?.plays||[],usable=plays.find(p=>p.hasTrack);
        if(!usable)throw new Error(plays.flatMap(p=>p.problems||[]).join("; ")||"No playable field shot could be tracked in this video.");
        $("library").value="film";await loadLibrary("film",usable.clip);
        notice(usable.analysisReady?"Upload complete. Replay and model review are ready.":"Upload complete. Replay ready; decision review needs more field or ball evidence.");
        history.replaceState(null,"","/demo");break;
      }
      notice(job.progress?.message||"Automatic analysis queued or running… Keep this Mac awake while it processes.");
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
}
async function bootstrap() {
  const jobId=new URLSearchParams(location.search).get("job");
  if(jobId&&/^[a-f0-9]{12}$/.test(jobId)) {
    state.uploading=true;$("upload").disabled=true;
    try { await followJob(jobId); }
    finally {state.uploading=false;$("upload").disabled=false;}
  } else await loadLibrary("recorded");
}
function run(action){Promise.resolve().then(action).catch(error=>notice(error.message));}
$("library").onchange=()=>run(()=>loadLibrary($("library").value));
$("plays").onchange=()=>run(loadPlay);
$("play").onclick=()=>{if(state.play){state.playing=!state.playing;draw();}};
$("restart").onclick=()=>{if(state.play){state.time=Math.max(bounds(state.play).min,-1.5);draw();}};
$("seek").oninput=()=>{state.playing=false;state.time=Number($("seek").value);draw();};
$("review").onclick=()=>run(compare);
$("upload").onclick=()=>$("file").click();
$("file").onchange=()=>run(()=>upload($("file").files[0]));
window.addEventListener("resize",draw);
let last=performance.now();
function animate(now){if(state.playing&&state.play){state.time+=Math.min(.1,(now-last)/1000)*Number($("speed").value);if(state.time>=bounds(state.play).max){state.time=bounds(state.play).max;state.playing=false;}draw();}last=now;requestAnimationFrame(animate);}
requestAnimationFrame(animate);run(bootstrap);
