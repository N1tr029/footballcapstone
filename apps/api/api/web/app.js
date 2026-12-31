/* Same schemaVersion 1 API contract as the Unity viewer. No external services. */
"use strict";
const $ = id => document.getElementById(id);
const state = {play:null, alternative:null, items:[], time:0, playing:false, mode:"film", reviewable:false, originalSupported:false, request:0, uploading:false, review:null, jobId:null, selectedVideo:null, gameId:null};
const escapePath = encodeURIComponent;
async function api(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) {
    const detail = body.detail;
    const error = new Error(typeof detail === "string" ? detail : detail?.analysisBlockers?.join("; ") || JSON.stringify(detail || body));
    error.status=response.status; throw error;
  }
  return body;
}
function notice(text) { $("message").textContent = text || ""; }
function bounds(play) {
  const snap = play.frames.findIndex(f => f.frameId === play.snapFrameId);
  const fps = play.frameRate || 10;
  return {snap:Math.max(0,snap), fps, min:-Math.max(0,snap)/fps, max:(play.frames.length-1-Math.max(0,snap))/fps};
}
function writtenCall(entry){return ({suggest_pass_next_time:"Consider a pass next time",suggest_run_play:"Consider a run",suggest_punt:"Consider a punt",consider_alternative:"Consider another receiver",consider_earlier_pass:"Consider an earlier pass",consider_run_lane:"Consider another run lane",no_clear_spatial_improvement:"No clear change suggested"})[entry.decision]||"Model recommendation";}
function writtenLabel(entry){return entry?.decision==="no_clear_spatial_improvement"?"Read model review":"Read suggested play";}
function isAlternative(entry) { return entry.decision!=="target_was_reasonable"; }
function comparisonStart(play) {
  let first=play.simulationStartFrameId>0?play.frames.findIndex(f=>f.frameId>=play.simulationStartFrameId):-1;
  if(first>=0)first=Math.max(0,first-1);
  else first=play.frames.findIndex(f=>f.event==="pass_forward"||f.event==="pass_shovel");
  const range=bounds(play);return first>=0?(first-range.snap)/range.fps:null;
}
function demoTitle(name){return ({nfl_sf_sea_auto:"49ers vs Seahawks · automatic tracking",nfl_sf_sea:"49ers vs Seahawks · reviewed example",nw_michigan_auto:"Michigan tracking demo",oregon_wsu_auto:"Oregon tracking demo"})[name]||name.replaceAll("_"," ");}
function unavailableReason(play){const reasons=(play.analysisBlockers||[]).join(" ").toLowerCase();if(reasons.includes("team")||reasons.includes("role")||reasons.includes("identity"))return "Team sides or player identities are unclear. You can still review the replay.";if(reasons.includes("carrier"))return "The ball carrier could not be tracked consistently. You can still review the replay.";if(reasons.includes("field")||reasons.includes("coordinate")||reasons.includes("registration"))return "The field view could not be measured reliably enough to compare space.";return "There is not enough reliable ball or carrier evidence for a suggestion. You can still review the replay.";}
function sourceLabel(){return ({film:"VIDEO UPLOADS",demos:"EXAMPLE VIDEO",recorded:"DATA",receiver:"DATA"})[state.mode];}
function uploadName(c){const id=c.sourceVideoId||c.clip.match(/^upload_([^_]+)_/)?.[1];return c.sourceFilename||(id?`Uploaded video ${id.slice(0,6).toUpperCase()}`:c.title||c.clip);}
function renderChoices(selectId,previousId){
  const film=state.mode==="film"||state.mode==="demos";
  let items=state.items;
  if(film){
    const videos=new Map(items.map(p=>[p.sourceKey,p.sourceName]));
    const requested=items.find(p=>p.id===selectId);
    const key=requested?.sourceKey||(videos.has(state.selectedVideo)?state.selectedVideo:videos.keys().next().value);
    state.selectedVideo=key;$("videos").replaceChildren(...[...videos].map(([id,name])=>new Option(name,id)));$("videos").value=key||"";
    items=items.filter(p=>p.sourceKey===key);$("videos").disabled=!videos.size;
  }
  $("plays").replaceChildren(...items.map(p=>new Option(p.clipLabel||p.title,p.id)));
  $("plays").disabled=!items.length;
  const chosen=selectId||previousId;$("plays").value=items.some(p=>p.id===chosen)?chosen:items[0]?.id||"";
}
function showContext(item,play){
  const film=state.mode==="film"||state.mode==="demos";
  $("context-title").textContent=film?item.sourceName:`${play.visitorTeam||play.possessionTeam} at ${play.homeTeam||play.defensiveTeam}`;
  if(!film)for(const option of $("games").options||[])if(option.value===String(play.gameId))option.text=$("context-title").textContent;
  $("selection-label").textContent=film?`${item.clipLabel}${play?.frames?.length?` · ${((play.frames.length-1)/(play.frameRate||10)).toFixed(1)} seconds`:""} · ${state.mode==="film"?"From your uploaded video":"Example footage"}`:`Play ${play.playId} · Q${play.quarter} ${play.gameClock||""} · ${play.down} & ${play.yardsToGo}`;
}
async function loadLibrary(mode, selectId,gameId) {
  leaveFilm();
  const version = ++state.request;
  const previousId=state.mode===mode?$("plays").value:null;
  state.mode=mode;state.playing=false;state.play=null;state.alternative=null;state.reviewable=false;
  $("source").pause();$("source").removeAttribute("src");$("source").load();
  $("watch-upload").hidden=true;
  $("library").value=mode;$("workspace").hidden=true;$("empty").hidden=true;$("reanalyze").hidden=true;
  $("my-videos").setAttribute("aria-pressed",String(mode==="film"||mode==="demos"));$("samples").setAttribute("aria-pressed",String(mode==="recorded"||mode==="receiver"));
  const film=mode==="film"||mode==="demos";
  $("game-choice").hidden=film;$("video-choice").hidden=!film;$("data-filter-choice").hidden=film;
  $("library-heading").textContent=mode==="film"?"Video uploads":mode==="demos"?"Example videos":"Data";
  $("play-choice-label").textContent=film?"Clip":"Play";$("games").disabled=true;
  $("suggestion-status").textContent="Checking availability";
  $("library-description").textContent=mode==="film"?"Your uploaded videos and the clips created from each one.":mode==="demos"?"Example footage for trying video analysis. Your uploads stay separate.":"Games and plays reconstructed from tracking datasets.";
  $("review").disabled=true;$("plays").disabled=true;$("plays").replaceChildren(new Option("Loading replays…",""));$("plays").value="";notice("Opening replays…");
  let items;
  if (mode === "film") {
    const clips=await api("/video/clips");
    items=clips.clips.map(c=>({id:c.clip,title:c.displayTitle||c.title||c.clip,sourceName:uploadName(c),videoId:c.sourceVideoId,sourceKey:c.sourceVideoId||c.sourceFilename||c.clip,clipLabel:c.title?.replace("Uploaded play","Clip")||"Clip",url:`/video/clips/${escapePath(c.clip)}/tracking`,reviewUrl:`/video/clips/${escapePath(c.clip)}/review`,clip:c.clip,blocked:!c.hasTrack,sourceUrl:`/video/clips/${escapePath(c.clip)}/source-preview.mp4`,problems:c.problems}));
  } else if(mode==="demos") {
    const examples=await api("/video/examples");
    items=examples.examples.sort((a,b)=>(b.name==="nfl_sf_sea_auto")-(a.name==="nfl_sf_sea_auto")).map(c=>({id:`example:${c.name}`,title:demoTitle(c.name),sourceName:demoTitle(c.name),sourceKey:c.name,clipLabel:"Example clip",url:c.tracking,reviewUrl:`/video/examples/${escapePath(c.name)}/review`}));
  } else {
    const games = await api("/games");
    if (!games.games.length) throw new Error("No recorded games have been loaded.");
    if(version!==state.request)return;
    const chosenGame=gameId||state.gameId;
    const game=games.games.find(g=>String(g.gameId)===String(chosenGame))||games.games[0];state.gameId=game.gameId;
    $("games").replaceChildren(...games.games.map(g=>new Option(g.visitorTeam&&g.homeTeam?`${g.visitorTeam} at ${g.homeTeam}`:`Game ${g.gameId}`,String(g.gameId))));$("games").value=String(game.gameId);$("games").disabled=false;
    const index=await api(`/plays?gameId=${game.gameId}`);
    let allowed=null;
    if(mode==="receiver")allowed=new Set((await api("/receiver-whatif?flagged=true")).plays.filter(p=>p.hasSimulated).map(p=>p.playId));
    else if($("data-filter").value==="suggested")allowed=new Set((await api("/suggested")).plays.filter(isAlternative).map(p=>p.playId));
    items=index.plays.filter(p=>p.gameId===index.gameId&&!p.description?.startsWith("SIMULATED")&&(!allowed||allowed.has(p.id))).map(p=>({id:p.id,title:`Play ${p.playId} · Q${p.quarter} ${p.gameClock} · ${p.description}`,url:`/plays/${escapePath(p.id)}`}));
  }
  if (version !== state.request) return;
  state.items = items;
  $("video-choice").hidden=!film||!items.length;$("game-choice").hidden=film||!items.length;
  renderChoices(selectId,previousId);
  if(!items.length){$("empty").hidden=false;$("empty-title").textContent=mode==="film"?"Your first video review starts here":"No plays in this view";$("empty-message").textContent=mode==="film"?"Watch your football video and mark moments while Hindsight tracks the players.":"Choose All plays, another game, or upload your own video.";notice("");return;}
  await loadPlay();
}
async function loadPlay() {
  const item = state.items.find(p=>p.id===$("plays").value);
  if (!item) return;
  const version = ++state.request;
  state.playing=false;state.play=null;state.alternative=null;state.review=null;state.reviewable=false;state.originalSupported=false;state.reviewOnly=null;state.sourceStarting=false;
  setReviewNotes([]);
  $("what-if-pass").disabled=true;$("what-if-run").disabled=true;$("what-if-close").hidden=true;$("what-if-notes").hidden=true;$("what-if-notes-text").textContent="";$("what-if-status").textContent="Checking choices…";
  $("workspace").hidden=true;$("source").pause();$("source").removeAttribute("src");$("source").load();
  $("reanalyze").hidden=!item.clip||!item.blocked;
  $("watch-upload").hidden=!/^[a-f0-9]{12}$/.test(item.videoId)||
    (!$("tracking").hidden&&item.videoId===state.film?.id);
  $("watch-upload").disabled=state.uploading;
  document.body.classList.remove("compare"); $("review").disabled = true;
  $("review").textContent="Show suggested play"; notice("Loading replay…");
  $("source-kind").textContent=sourceLabel();$("origin").textContent="ORIGINAL";
  if(item.blocked) {
    $("workspace").hidden=false;
    $("source-panel").open=true;state.play=null; document.body.classList.add("source-only"); $("views").hidden=false; $("source-panel").hidden=false;
    const video=$("source"); video.controls=true; video.src=item.sourceUrl;
    $("source-caption").textContent="Source footage · field reconstruction unavailable";
    showContext(item,null);$("title").textContent="Source video";$("suggestion-status").textContent="Tracking needed"; $("description").textContent="Original footage from your upload. Update tracking to create its field replay."; $("count").textContent="Unavailable";
    $("teams").textContent=""; $("quality").textContent="Tracking needs reanalysis."; $("event").textContent="";
    $("evidence").textContent="Update tracking to rebuild this clip automatically.";
    notice("This clip needs updated tracking. Choose Update tracking to rebuild it automatically."); return;
  }
  const play = await api(item.url);
  if (version !== state.request) return;
  if (play.schemaVersion !== 1 || !play.frames?.length) throw new Error("This play has no compatible tracking frames.");
  state.play=play;$("workspace").hidden=false; document.body.classList.remove("source-only"); $("views").hidden=false;
  const source=$("source"); source.pause(); source.controls=false;
  $("source-panel").hidden=!play.sourceVideo;
  if(play.sourceVideo) {source.src=play.sourceVideo.url;$("source-caption").textContent="Source footage · synchronized with the replay controls";}
  else source.removeAttribute("src");
  const range = bounds(play); state.time = Math.max(range.min,-1.5);
  $("seek").min = range.min; $("seek").max = range.max; $("seek").value = state.time;
  const film=state.mode==="film"||state.mode==="demos";
  showContext(item,play);$("title").textContent="Original play";
  $("origin").classList.toggle("estimate",false);
  $("description").textContent=film?"2D reconstruction from "+(state.mode==="film"?"your uploaded video":"demo footage")+". Positions may include estimates.":play.description||item.title;
  $("evidence").textContent=film?(play.analysisReady?"A suggested play is ready for this selection.":unavailableReason(play)):"Checking suggested play availability…";
  const groups=new Map();for(const p of play.players)groups.set(p.club||"unknown",(groups.get(p.club||"unknown")||0)+1);
  $("teams").textContent=[...groups].map(([club,count])=>`${club==="teamA"?"Team A":club==="teamB"?"Team B":club==="unknown"?"Unassigned":club}: ${count}`).join(" · ");
  notice(""); draw();
  try {
    if (state.mode === "receiver") {
      const review = await api(`/plays/${escapePath(item.id)}/receiver-whatif`);
      if (version !== state.request) return;
      state.review = review; showReceiver(review); state.reviewable=!!review.hasSimulated;
    } else if (film) state.reviewable=!!play.analysisReady&&!!item.reviewUrl;
    else {
      const list = await api("/suggested");
      if (version !== state.request) return;
      const entry = list.plays.find(p=>p.playId===item.id);
      state.reviewOnly=entry?.reviewOnly?entry:null;
      state.originalSupported=entry?.decision==="target_was_reasonable";
      state.reviewable=!!entry&&isAlternative(entry);
      $("evidence").textContent = state.reviewOnly ? writtenCall(state.reviewOnly)+". Its recommendation is available without an alternate replay." : state.originalSupported ? "Original target supported. The model reviewed this pass and found no clear receiver improvement." : state.reviewable ? "Compare a different receiver from the throw. Earlier frames are the original play." : "No supported pass comparison is available. This model reviews pass targets, not every play type.";
    }
  } catch(error) { if(version===state.request) $("evidence").textContent=error.message; }
  if(version===state.request){$("review").disabled=!state.reviewable;$("review").textContent=state.reviewOnly?writtenLabel(state.reviewOnly):state.reviewable?"Show suggested play":state.originalSupported?"Suggested play matches actual play":"Suggested play unavailable";$("suggestion-status").textContent=state.reviewOnly?"Recommendation available":state.reviewable?"Ready for this play":state.originalSupported?"Original target supported":"Unavailable for this play";state.originalEvidence=$("evidence").textContent;await loadWhatIfOptions(item,version);}
}
function showReceiver(review) {
  const chosen=review.chosen, alt=review.alternative, gap=review.epa_gap, wp=review.win_prob_gap;
  $("evidence").textContent = alt ? `MODEL ESTIMATE\n${chosen.name} → ${alt.name}\nCompletion: ${(chosen.p_complete*100).toFixed(0)}% → ${(alt.p_complete*100).toFixed(0)}%\nExpected points gain: +${gap.expected.toFixed(2)} (range ${gap.low.toFixed(2)} to ${gap.high.toFixed(2)})${wp ? `\nWin probability gain: ${(wp.expected*100).toFixed(1)} percentage points` : ""}\n\nThe play call and quarterback's progression are unknown. This is an estimated alternative, not proof of a mistake.` : "No alternative receiver was available.";
  $("evidence").style.whiteSpace="pre-line";
}
function setReviewNotes(notes) {
  $("review-notes").hidden=!notes.length;$("review-notes").open=false;
  $("review-notes-text").textContent=notes.join("\n\n");
}
function showVideoReview(review) {
  const recommendation=review.recommendation||{},evidence=recommendation.evidence||{};
  if(recommendation.method==="short_motion_spatial_review") {
    $("evidence").textContent=[recommendation.reason||"The model reviewed player movement and open space.","Low confidence spatial comparison.",recommendation.caveat||"Defensive reactions and play outcomes are not predicted."].join("\n\n");
    $("evidence").style.whiteSpace="pre-line";
    setReviewNotes(review.notes||[]);
    return;
  }
  const kind=recommendation.call?.type;
  const option=state.play?.players.find(p=>p.nflId===(kind==="unchanged"?evidence.targeted_receiver_id:evidence.best_alternative_receiver_id));
  const label=option?.jerseyNumber>0&&option.jerseyNumberKnown!==false?`#${option.jerseyNumber}`:option?.trackId||option?.name;
  const call=typeof recommendation.call==="string"?recommendation.call:"Pass decision review";
  const lines=[kind==="run"?"The model suggests considering a run.":kind==="unchanged"?"The model supports the original target.":label?`Possible alternative: ${label}`:call,
    recommendation.confidence?`${recommendation.confidence} confidence model estimate`:"Model estimate",
    "Player reactions and the catch outcome are not predicted."];
  $("evidence").textContent=lines.filter(Boolean).join("\n\n");
  $("evidence").style.whiteSpace="pre-line";
  setReviewNotes([...new Set([...(review.trackingQuality?.notes||[]),...(review.notes||[]).filter(note=>note.startsWith("Pass endpoints were inferred"))])]);
}
async function compare() {
  const item=state.items.find(p=>p.id===$("plays").value); if(!item)return;
  if(state.alternative && state.alternative.scenario?.author!=="user"){closeWhatIf();return;}
  if(state.reviewOnly){
    closeWhatIf();
    $("evidence").textContent=writtenCall(state.reviewOnly)+".";
    setReviewNotes([state.reviewOnly.reason,state.reviewOnly.caveat,"No alternate replay was generated; the original play remains selected."].filter(Boolean));
    $("review-notes").open=true;$("suggestion-status").textContent="Recommendation available · no replay";
    $("review").textContent=writtenLabel(state.reviewOnly);$("suggestion-status").textContent="Recommendation available · no replay";notice("");return;
  }
  if(!state.reviewable){notice("What-if unavailable for "+item.title+". "+$("evidence").textContent);return;}
  const version=state.request,comparison=state.comparisonRequest=(state.comparisonRequest||0)+1; $("review").disabled=true; notice("Loading model comparison…");
  try {
    let result;
    if(state.mode==="film"||state.mode==="demos") {
      const review=await api(item.reviewUrl,{method:"POST"});
      if(review.reviewOnly){
        const recommendation=review.recommendation||{};
        state.reviewOnly={decision:recommendation.decision,reason:recommendation.reason,caveat:recommendation.caveat};
        state.reviewable=true;showVideoReview(review);
        state.originalEvidence=$("evidence").textContent;
        setReviewNotes([recommendation.reason,recommendation.caveat,...(review.notes||[])].filter(Boolean));
        $("suggestion-status").textContent="Review available · no alternate replay";
        $("review").textContent="Read model review";$("review").disabled=false;
        notice("");return;
      }
      result=review.forecast;
      if(version===state.request) showVideoReview(review);
    } else result=await api(`/plays/${escapePath(item.id)}/${state.mode==="receiver"?"receiver-whatif/simulated":"suggested"}`);
    if(version!==state.request||comparison!==state.comparisonRequest)return;
    if(!result?.frames?.length)throw new Error("The model returned no playable forecast.");
    if(result.recommendation?.decision==="target_was_reasonable" || (state.mode!=="recorded" && result.recommendation?.call?.type==="unchanged")){state.originalSupported=true;state.reviewable=false;closeWhatIf();$("review").textContent="Suggested play matches actual play";$("evidence").textContent="The model found no clear receiver improvement.";return;}
    if(state.mode==="recorded"&&result.recommendation) {
      const rec=result.recommendation,label=id=>result.players?.find(p=>p.nflId===id)?.name||String(id);
      $("evidence").textContent=rec.decision==="suggest_run_play"?"The model suggests considering a run. The displayed run is an unscored illustration.":`Original target: ${label(rec.targetedNflId)}
Suggested target: ${label(rec.targetNflId)}

Player reactions are not modeled.`;
      setReviewNotes([rec.reason,rec.caveat,...(result.scenario?.assumptions||[])].filter(Boolean));
    }
    const spatial=(result.recommendation?.method==="short_motion_spatial_review");
    displayComparison(result,"Suggested play",spatial?"SPATIAL ESTIMATE":"MODEL ESTIMATE");
    $("review").textContent="Hide suggested play";$("suggestion-status").textContent="Showing model estimate";
    notice(state.mode==="receiver" ? "Model alternative: only the ball is simulated. Players retain their recorded paths; a different throw could change their reactions." : spatial ? "Short movement and open-space estimate. Defensive reactions and the play outcome are not predicted." : "Comparison starts at the throw. Earlier frames match the original play; the right-hand continuation is a model estimate.");
    draw();
  } finally { if(version===state.request && comparison===state.comparisonRequest) $("review").disabled=!state.reviewable; }
}
function whatIfRoute(item){return item.reviewUrl?item.reviewUrl.replace(/\/review$/,"/what-if"):`/plays/${escapePath(item.id)}/what-if`;}
async function loadWhatIfOptions(item,version){
  try{
    const choices=await api(whatIfRoute(item)+"/options");if(version!==state.request)return;
    state.scenarioOptions=choices;
    $("what-if-status").textContent=choices.available?`Run with ${choices.carrier?.name||choices.carrier?.trackId||"the ball carrier"}, or choose a receiver.`:choices.reason;
    $("what-if-receiver").replaceChildren(...(choices.receivers||[]).map(p=>new Option(`${p.jerseyNumber>0?"#"+p.jerseyNumber+" ":""}${p.name||p.trackId||p.nflId}`,p.nflId)));
    $("what-if-pass").disabled=!choices.passAvailable;$("what-if-run").disabled=!choices.runAvailable;
  }catch(error){if(version===state.request)$("what-if-status").textContent=error.message;}
}
function displayComparison(result,title,badge){
  const a=bounds(state.play),b=bounds(result),lo=Math.max(a.min,b.min),hi=Math.min(a.max,b.max);
  if(lo<=hi)state.time=Math.max(lo,Math.min(hi,comparisonStart(result)??state.time));
  state.alternative=result;document.body.classList.add("compare");
  $("alternative-title").textContent=title;$("comparison-kind").textContent=badge;
  $("seek").max=Math.min(a.max,b.max);$("what-if-close").hidden=false;draw();
}
function closeWhatIf(){
  state.comparisonRequest=(state.comparisonRequest||0)+1;state.alternative=null;document.body.classList.remove("compare");
  $("review").textContent=state.reviewOnly?writtenLabel(state.reviewOnly):state.originalSupported?"Suggested play matches actual play":state.reviewable?"Show suggested play":"Suggested play unavailable";
  $("review").disabled=!state.reviewable;$("evidence").textContent=state.originalEvidence;setReviewNotes([]);
  $("suggestion-status").textContent=state.reviewOnly?"Recommendation available":state.originalSupported?"Original target supported":state.reviewable?"Ready for this play":"Unavailable for this play";
  $("what-if-close").hidden=true;$("what-if-notes").hidden=true;if(state.play)$("seek").max=bounds(state.play).max;notice("");draw();
}
async function customWhatIf(kind){
  const item=state.items.find(p=>p.id===$("plays").value);if(!item||!state.play)return;
  const version=state.request,comparison=state.comparisonRequest=(state.comparisonRequest||0)+1;
  $("what-if-pass").disabled=true;$("what-if-run").disabled=true;notice("Creating your what-if…");
  try{
    let direction=$("what-if-direction").value;
    if(sourceMirrored(state.play))direction=direction==="left"?"right":direction==="right"?"left":direction;
    const result=await api(whatIfRoute(item),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({kind,playerNflId:Number($("what-if-receiver").value)||0,direction})});
    if(version!==state.request||comparison!==state.comparisonRequest)return;
    displayComparison(result,"Your what-if","ILLUSTRATION");
    $("what-if-status").textContent=result.scenario.title;
    $("what-if-notes").hidden=false;$("what-if-notes-text").textContent=result.scenario.assumptions.join("\n\n");
    $("review").textContent=state.reviewOnly?writtenLabel(state.reviewOnly):state.originalSupported?"Suggested play matches actual play":state.reviewable?"Show model suggestion":"Suggested play unavailable";
    notice(result.scenario.title+" Illustration only; reactions and outcomes are not predicted.");
  }finally{if(version===state.request){$("what-if-pass").disabled=!state.scenarioOptions?.passAvailable;$("what-if-run").disabled=!state.scenarioOptions?.runAvailable;}}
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
function kitColor(info,play) {
  const jersey=play.filmKits?.find(k=>k.club===info.club)?.jersey;
  if(jersey && /^#[0-9a-f]{6}$/i.test(jersey))return jersey;
  const club=(info.club||"unknown").toLowerCase();
  if(club==="unknown"||club==="?"||!club)return "#9baab5";
  if(club==="teama"||club==="kita")return "#ffda65";
  if(club==="teamb"||club==="kitb")return "#58bdf8";
  if(info.side==="offense")return "#ffda65";
  if(info.side==="defense")return "#58bdf8";
  const clubs=[...new Set(play.players.map(p=>(p.club||"unknown").toLowerCase()).filter(c=>c!=="unknown"&&c!=="?"))].sort();
  return clubs.indexOf(club)%2===0?"#ffda65":"#58bdf8";
}
function sourceMirrored(play) {
  return play.provenance?.coordinates?.source==="vision"&&play.provenance.mirrored===true;
}
function displayPoint(play,x,y) {
  return sourceMirrored(play)?{x:120-x,y:160/3-y}:{x,y};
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
  if(play.lineOfScrimmage){const x=sourceMirrored(play)?120-play.lineOfScrimmage:play.lineOfScrimmage;c.strokeStyle="#70bdff";c.beginPath();c.moveTo(X(x),pad);c.lineTo(X(x),h-pad);c.stroke();}
  if(play.firstDownLine){const x=sourceMirrored(play)?120-play.firstDownLine:play.firstDownLine;c.strokeStyle="#f5d65e";c.beginPath();c.moveTo(X(x),pad);c.lineTo(X(x),h-pad);c.stroke();}
  const frame=sample(play,time), roster=new Map(play.players.map(p=>[p.nflId,p])),r=Math.max(4,Math.min(8,w/100));
  for(const p of frame.players){const info=roster.get(p.nflId)||{},observed=!p.trackingStatus||p.observed,color=kitColor(info,play),point=displayPoint(play,p.x,p.y);
    c.beginPath();c.arc(X(point.x),Y(point.y),r,0,Math.PI*2);c.strokeStyle=color;c.lineWidth=2;c.fillStyle=color;if(observed)c.fill();else c.stroke();
    c.fillStyle="#fff";c.textAlign="left";c.font=`${Math.max(8,r+2)}px system-ui`;
    c.fillText(info.jerseyNumber>0&&info.jerseyNumberKnown!==false?`#${info.jerseyNumber}`:info.trackId||info.position||String(p.nflId),X(point.x)+r+2,Y(point.y)-r);
  }
  if(frame.ball){const b=displayPoint(play,frame.ball.x,frame.ball.y);c.save();c.translate(X(b.x),Y(b.y));c.rotate(-.45);c.fillStyle="#9b542d";c.strokeStyle="#ffe0ba";c.lineWidth=1.2;c.beginPath();c.ellipse(0,0,r*1.3,r*.7,0,0,Math.PI*2);c.fill();c.stroke();c.strokeStyle="#fff";c.beginPath();c.moveTo(-r*.5,0);c.lineTo(r*.5,0);c.stroke();c.restore();}
  if(frame.outside){c.fillStyle="#10221ed9";c.fillRect(0,0,w,30);c.fillStyle="#f7e2b7";c.textAlign="center";c.font="12px system-ui";c.fillText("Outside this replay's time window · endpoint held",w/2,20);}
  return frame;
}
function syncSource() {
  const video=$("source"),mapping=state.play?.sourceVideo;
  if(!mapping)return;
  const desired=Math.max(0,mapping.snapSeconds+state.time);
  if(video.readyState>=1&&Math.abs(video.currentTime-desired)>.15)video.currentTime=desired;
  video.playbackRate=Number($("speed").value);
  if(state.playing&&video.paused&&!state.sourceStarting) {
    state.sourceStarting=true; const version=state.request;
    video.play().catch(()=>{if(version===state.request){state.playing=false;notice("Press Play to start source video playback.");}}).finally(()=>{if(version===state.request)state.sourceStarting=false;});
  } else if(!state.playing&&!video.paused)video.pause();
}
function draw() {
  $("play").textContent=state.playing?"Pause":"Play";
  if(!state.play)return;
  syncSource();
  const frame=field($("original"),state.play,state.time);
  if(state.alternative)field($("alternative"),state.alternative,state.time);
  $("seek").value=state.time;$("clock").textContent=`${state.time.toFixed(1)} s from snap`;
  const seen=frame.players.filter(p=>!p.trackingStatus||p.observed).length;
  $("count").textContent=`${seen} / ${state.play.players.length}`;
  $("quality").textContent=`Players observed · ${frame.players.length-seen} estimated positions. Ball: ${frame.ball?.dataOrigin || (frame.ball?"recorded":"unavailable")}.`;
  $("event").textContent=frame.event?`Frame ${frame.frame} · ${frame.event.replaceAll("_"," ")}`:`Frame ${frame.frame}`;
}
// Keep the original file independent of the replay clock and analysis requests.
// Browsers retain only an object URL for playback. Notes belong to the server's
// video ID, so uploads with the same filename never share annotations.
function filmTime(seconds) {
  const ticks=Math.round(seconds*10);
  return Math.floor(ticks/600)+":"+String(Math.floor(ticks/10)%60).padStart(2,"0")+"."+ticks%10;
}
function saveFilm() {
  const film=state.film;
  if(!film?.id)return;
  try {
    const video=$("footage");
    if(video.readyState>=1)film.time=video.currentTime;
    localStorage.setItem("hindsight.film."+film.id,JSON.stringify({
      name:film.name,time:film.time,rate:$("film-speed").value,notes:film.notes
    }));
    $("note-storage").textContent="Notes saved in this browser.";
  } catch { $("note-storage").textContent="Storage unavailable. Notes stay in this tab."; }
}
function bindFilm(id,restore) {
  if(!/^[a-f0-9]{12}$/.test(id))return;
  const film=state.film;
  film.id=id;
  let saved;
  try {saved=JSON.parse(localStorage.getItem("hindsight.film."+id));} catch {}
  if(Array.isArray(saved?.notes))
    for(const note of saved.notes)if(Number.isFinite(note?.time)&&typeof note.text==="string")film.notes.push(note);
  if(restore) {
    if(saved?.name)film.name=saved.name;
    if(Number.isFinite(saved?.time))film.time=saved.time;
    if([".25",".5","1","1.5","2"].includes(saved?.rate))$("film-speed").value=saved.rate;
  }
  renderMarks();
  saveFilm();
}
function seekFilm(time) {
  const video=$("footage");
  if(video.readyState<1)return;
  video.pause();
  video.currentTime=Math.max(0,Math.min(video.duration,time));
}
function renderMarks() {
  const list=$("mark-list"),notes=state.film.notes;
  list.replaceChildren();
  $("mark-help").hidden=!!notes.length;
  for(const note of notes.sort((a,b)=>a.time-b.time)) {
    const item=document.createElement("li"),jump=document.createElement("button");
    const label=document.createElement("time"),remove=document.createElement("button");
    label.textContent=filmTime(note.time);
    jump.append(label,note.text||"Marked moment");
    jump.onclick=()=>seekFilm(note.time);
    remove.textContent="×";
    remove.setAttribute("aria-label","Remove note at "+label.textContent);
    remove.onclick=()=>{notes.splice(notes.indexOf(note),1);renderMarks();saveFilm();};
    item.append(jump,remove);
    list.append(item);
  }
}
function setFilm(name,file,id) {
  const video=$("footage");
  saveFilm();
  video.pause();
  if(state.film?.objectUrl)URL.revokeObjectURL(state.film.objectUrl);
  state.film={name,time:0,notes:[],objectUrl:file?URL.createObjectURL(file):null};
  $("film-time").textContent=filmTime(0);
  $("mark").disabled=true;$("mark-text").value="";
  $("film-speed").value="1";$("footage-error").hidden=true;
  $("note-storage").textContent="Notes stay in this tab until upload finishes.";
  video.src=state.film.objectUrl||`/video/uploads/${escapePath(id)}/source`;
  if(id)bindFilm(id,true);
  else renderMarks();
  $("footage-name").textContent=state.film.name;
}
function watchFilm() {
  state.request++;
  state.playing=false;state.play=null;
  $("source").pause();
  $("workspace").hidden=true;$("empty").hidden=true;$("library-toolbar").hidden=true;
  $("instant").hidden=false;$("watch-footage").hidden=true;
  $("library-heading").textContent="Film review";
  $("library-description").textContent="Review the original footage and mark moments to revisit.";
  $("viewer-type").hidden=true;
  $("my-videos").setAttribute("aria-pressed","true");$("samples").setAttribute("aria-pressed","false");
  notice("");
}
function leaveFilm() {
  if(!state.film)return;
  $("footage").pause();saveFilm();
  $("instant").hidden=true;$("library-toolbar").hidden=false;
  $("viewer-type").hidden=false;
  $("watch-footage").hidden=false;
}
function toggleProgress(expanded) {
  $("progress-detail").hidden=!expanded;
  $("toggle-progress").textContent=expanded?"Hide progress":"Show progress";
  $("toggle-progress").setAttribute("aria-expanded",String(expanded));
}
function tracking(status,detail,running=true) {
  $("tracking").hidden=false;
  $("tracking-status").textContent=status;
  $("tracking-detail").textContent=detail;
  $("progress").hidden=!running;
}
function resetTracking() {
  state.jobId=null;state.resultClip=null;
  for(const id of ["retry-job","cancel-job","open-replay","watch-footage"])$(id).hidden=true;
  toggleProgress(true);
  history.replaceState(null,"","/demo");
}
async function upload(file) {
  if(!file||state.uploading)return;
  state.uploading=true;$("upload").disabled=true;
  try {
    resetTracking();
    setFilm(file.name,file);
    watchFilm();
    tracking("Uploading video","You can watch and take notes while the file uploads.");
    const form=new FormData();form.append("file",file);form.append("autoAnalyze","true");
    const ticket=await api("/video/uploads",{method:"POST",body:form});
    bindFilm(ticket.videoId,false);
    if(!ticket.analysisJobId)throw new Error("The API returned no automatic analysis job.");
    history.replaceState(null,"",`/demo?job=${escapePath(ticket.analysisJobId)}`);
    await followJob(ticket.analysisJobId);
  } catch(error) {
    tracking("Upload interrupted",error.message,false);toggleProgress(true);
  } finally {state.uploading=false;$("upload").disabled=false;$("watch-upload").disabled=false;$("file").value="";}
}
async function followJob(jobId,resume=false) {
  state.jobId=jobId;$("retry-job").hidden=true;$("cancel-job").hidden=false;$("cancel-job").disabled=false;
  const version=state.request;
  let retries=0;
  tracking("Analysis in progress","Checking tracking status…");
  try {
    for(;;) {
      let job;
      try {job=await api(`/video/jobs/${escapePath(jobId)}`);retries=0;}
      catch(error) {
        if(error.status||retries++>=15)throw error;
        tracking("Reconnecting to analysis","Your job is saved.");
        await new Promise(resolve=>setTimeout(resolve,2000));continue;
      }
      if(resume) {
        resume=false;
        if(/^[a-f0-9]{12}$/.test(job.videoId)) {
          setFilm("Uploaded video",null,job.videoId);
          if(version===state.request)watchFilm();
          else $("watch-footage").hidden=false;
        }
      }
      if(job.state==="failed"||job.state==="cancelled")throw new Error(job.error||"Analysis cancelled.");
      if(job.state==="done") {
        const plays=job.result?.plays||(job.result?.clip?[job.result]:[]),usable=plays.find(p=>p.hasTrack),first=usable||plays[0];
        if(!first)throw new Error("No playable field shot could be tracked in this video.");
        state.resultClip=first.clip;
        $("open-replay").textContent=usable?"Open replay":"Open clip";
        $("open-replay").hidden=false;
        tracking(usable?"Replay ready":"Original clip ready",usable?
          (usable.analysisReady?"Tracking and model review are available.":"Tracking is available. Model review needs a clearer view."):
          "Field calibration could not produce a replay.",false);
        break;
      }
      tracking("Analysis in progress",job.cancelRequested?"Stopping at the next analysis checkpoint…":job.progress?.message||"Waiting for the next tracking step…");
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
  } catch(error) {
    tracking("Analysis interrupted",error.message,false);
    $("retry-job").hidden=false;
  } finally {$("cancel-job").hidden=true;$("watch-upload").disabled=false;}
}
async function retryJob() {
  if(state.uploading||!state.jobId)return;
  state.uploading=true;$("upload").disabled=true;
  try {
    const ticket=await api(`/video/jobs/${escapePath(state.jobId)}/retry`,{method:"POST"});
    history.replaceState(null,"",`/demo?job=${escapePath(ticket.id)}`);
    await followJob(ticket.id);
  } finally {state.uploading=false;$("upload").disabled=false;}
}
async function bootstrap() {
  const jobId=new URLSearchParams(location.search).get("job");
  if(jobId&&/^[a-f0-9]{12}$/.test(jobId)) {
    state.uploading=true;$("upload").disabled=true;
    try { notice("");await followJob(jobId,true); }
    finally {state.uploading=false;$("upload").disabled=false;}
  } else await loadLibrary("film");
}
function run(action){Promise.resolve().then(action).catch(error=>notice(error.message));}
$("library").onchange=()=>run(()=>loadLibrary($("library").value));
$("my-videos").onclick=()=>run(()=>loadLibrary("film"));
$("samples").onclick=()=>run(()=>loadLibrary("recorded"));
$("example-videos").onclick=()=>run(()=>loadLibrary("demos"));
$("games").onchange=()=>run(()=>loadLibrary("recorded",null,$("games").value));
$("data-filter").onchange=()=>run(()=>loadLibrary("recorded"));
$("videos").onchange=()=>run(async()=>{state.selectedVideo=$("videos").value;renderChoices();await loadPlay();});
$("sample-kind").onchange=()=>run(()=>loadLibrary($("sample-kind").value));
$("empty-upload").onclick=()=>$("file").click();
$("empty-samples").onclick=()=>run(()=>loadLibrary("recorded"));
$("plays").onchange=()=>run(loadPlay);
$("play").onclick=()=>{if(state.play){state.playing=!state.playing;draw();}};
$("restart").onclick=()=>{if(state.play){state.time=Math.max(bounds(state.play).min,-1.5);draw();}};
$("seek").oninput=()=>{state.playing=false;state.time=Number($("seek").value);draw();};
$("review").onclick=()=>run(compare);
$("what-if-pass").onclick=()=>run(()=>customWhatIf("pass"));
$("what-if-run").onclick=()=>run(()=>customWhatIf("run"));
$("what-if-close").onclick=closeWhatIf;
$("reanalyze").onclick=()=>run(async()=>{
  const item=state.items.find(p=>p.id===$("plays").value);if(!item?.clip||state.uploading)return;
  state.uploading=true;$("upload").disabled=true;$("reanalyze").disabled=true;
  try {resetTracking();const ticket=await api(`/video/clips/${escapePath(item.clip)}/reanalyze`,{method:"POST"});history.replaceState(null,"",`/demo?job=${ticket.jobId}`);await followJob(ticket.jobId);}
  finally {state.uploading=false;$("upload").disabled=false;$("reanalyze").disabled=false;}
});
$("retry-job").onclick=()=>run(retryJob);
$("cancel-job").onclick=()=>run(async()=>{
  const id=state.jobId;
  if(!id)return;
  $("cancel-job").disabled=true;
  try {
    await api(`/video/jobs/${escapePath(id)}/cancel`,{method:"POST"});
    if(id===state.jobId&&!$("cancel-job").hidden)tracking("Stopping analysis","Waiting for the next analysis checkpoint…");
  } catch(error) {
    $("cancel-job").disabled=false;
    throw error;
  }
});
$("source").onloadedmetadata=syncSource;
$("toggle-progress").onclick=()=>toggleProgress($("progress-detail").hidden);
$("watch-footage").onclick=watchFilm;
$("open-replay").onclick=()=>run(async()=>{
  history.replaceState(null,"","/demo");
  await loadLibrary("film",state.resultClip);
});
$("browse-library").onclick=()=>run(()=>loadLibrary("film"));
$("watch-upload").onclick=()=>{
  const item=state.items.find(p=>p.id===$("plays").value);
  if(state.uploading||!item?.videoId)return;
  resetTracking();
  $("tracking").hidden=true;
  setFilm(item.sourceName,null,item.videoId);
  watchFilm();
};
$("footage").onloadedmetadata=()=>{
  const video=$("footage");
  video.playbackRate=Number($("film-speed").value);
  if(state.film.time>0&&state.film.time<video.duration)video.currentTime=state.film.time;
  $("mark").disabled=false;
};
$("footage").onerror=()=>{$("footage-error").hidden=false;$("mark").disabled=true;};
$("footage").ontimeupdate=()=>{$("film-time").textContent=filmTime($("footage").currentTime);};
$("footage").onpause=saveFilm;
$("footage").onseeked=saveFilm;
window.addEventListener("pagehide",saveFilm);
$("film-speed").onchange=()=>{$("footage").playbackRate=Number($("film-speed").value);saveFilm();};
$("film-back").onclick=()=>seekFilm($("footage").currentTime-5);
$("film-next").onclick=()=>seekFilm($("footage").currentTime+5);
$("mark-text").onfocus=()=>$("footage").pause();
$("mark-form").onsubmit=event=>{
  event.preventDefault();
  if($("mark").disabled)return;
  const video=$("footage");
  video.pause();
  state.film.notes.push({time:video.currentTime,text:$("mark-text").value.trim()});
  $("mark-text").value="";renderMarks();saveFilm();
};
$("upload").onclick=()=>$("file").click();
$("file").onchange=()=>run(()=>upload($("file").files[0]));
window.addEventListener("resize",draw);
let last=performance.now();
function animate(now){if(state.playing&&state.play){state.time=state.play.sourceVideo&&$("source").readyState>=2&&!$("source").paused&&!$("source").seeking?$("source").currentTime-state.play.sourceVideo.snapSeconds:state.time+Math.min(.1,(now-last)/1000)*Number($("speed").value);if(state.time>=bounds(state.play).max){state.time=bounds(state.play).max;state.playing=false;}draw();}last=now;requestAnimationFrame(animate);}
requestAnimationFrame(animate);run(bootstrap);
