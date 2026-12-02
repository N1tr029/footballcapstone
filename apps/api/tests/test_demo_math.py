"""Exercise replay timing/provenance without requiring a graphical browser in CI."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for browser replay math checks")
def test_interpolation_preserves_observation_status_and_snap_alignment():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const context={document:{},window:{devicePixelRatio:1}};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0]+'\nglobalThis.sampleReplay=sample;',context);
const play={frameRate:10,snapFrameId:2,frames:[0,1,2].map((n)=>({frameId:n+1,players:[{nflId:1,x:10*n,y:2*n,trackingStatus:n===2?'interpolated':'tracked',observed:n!==2}],ball:{x:10*n,y:2*n}}))};
const middle=context.sampleReplay(play,.05);
assert.equal(middle.players[0].x,15);
assert.equal(middle.players[0].observed,false);
assert.equal(middle.ball.x,15);
assert.equal(context.sampleReplay(play,0).players[0].x,10);
assert.equal(context.sampleReplay(play,-2).players[0].x,0);
assert.equal(context.sampleReplay(play,2).players[0].x,20);
assert.equal(context.sampleReplay(play,2).outside,true);
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for browser startup checks")
def test_job_resume_does_not_depend_on_recorded_data_and_releases_the_upload_button():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const source=fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0];
async function scenario(query, failJob=false) {
  const button={disabled:false}, calls=[];
  const context={document:{getElementById:()=>button},window:{devicePixelRatio:1},location:{search:query},URLSearchParams};
  vm.createContext(context);vm.runInContext(source,context);
  context.loadLibrary=async name=>{calls.push(name);if(query)throw new Error('recorded data unavailable');};
  context.followJob=async id=>{calls.push(id);if(failJob)throw new Error('job failed');};
  if(failJob)await assert.rejects(context.bootstrap(),/job failed/);
  else await context.bootstrap();
  assert.equal(button.disabled,false);
  return calls;
}
(async()=>{
  assert.deepEqual(await scenario('?job=abcdef123456'),['abcdef123456']);
  assert.deepEqual(await scenario('?job=abcdef123456',true),['abcdef123456']);
  assert.deepEqual(await scenario(''),['film']);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for browser kit checks")
def test_unknown_offense_does_not_collapse_team_colors():
    script=Path(__file__).parents[1]/"api/web/app.js"
    test=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const context={document:{},window:{devicePixelRatio:1}};vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0],context);
const a={club:'teamA',side:'teama'},b={club:'teamB',side:'teamb'},u={club:'unknown'};
const play={players:[a,b,u]};
assert.notEqual(context.kitColor(a,play),context.kitColor(b,play));
assert.notEqual(context.kitColor(u,play),context.kitColor(b,play));
const custom={players:[{club:'Michigan'},{club:'Northwestern'}]};
assert.notEqual(context.kitColor(custom.players[0],custom),context.kitColor(custom.players[1],custom));
"""
    subprocess.run(["node","-e",test,str(script)],check=True,capture_output=True,text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for library navigation checks")
def test_uploads_and_demos_are_separate_and_empty_uploads_never_show_sample_data():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map(),calls=[];
function element(id){if(!nodes.has(id))nodes.set(id,{value:'',hidden:false,disabled:false,textContent:'',setAttribute(k,v){this[k]=v},replaceChildren(...options){this.options=options},pause(){},load(){},removeAttribute(){}});return nodes.get(id)}
const context={document:{getElementById:element},window:{devicePixelRatio:1},Option:function(text,value){this.text=text;this.value=value}};
vm.createContext(context);vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0]+'\nglobalThis.snapshot=()=>state;',context);
let clips=[{clip:'upload_123_01',title:'My uploaded play',hasTrack:true}],delayed=null;
context.api=async path=>{calls.push(path);if(path==='/video/clips'){if(delayed)return await delayed;return {clips}}if(path==='/video/examples')return {examples:[{name:'demo',tracking:'/demo-track'}]};throw Error('Unexpected API '+path)};
context.loadPlay=async()=>{};
(async()=>{
 await context.loadLibrary('film');assert.equal(calls.at(-1),'/video/clips');assert.deepEqual(Array.from(context.snapshot().items,p=>p.id),['upload_123_01']);assert.equal(context.snapshot().items[0].sourceUrl,'/video/clips/upload_123_01/source-preview.mp4');
 await context.loadLibrary('demos');assert.equal(calls.at(-1),'/video/examples');assert.deepEqual(Array.from(context.snapshot().items,p=>p.id),['example:demo']);
 vm.runInContext('state.play={description:"Old sample game"}',context);clips=[];await context.loadLibrary('film');
 assert.equal(context.snapshot().play,null);assert.equal(element('empty').hidden,false);assert.equal(element('workspace').hidden,true);assert.equal(element('plays').disabled,true);assert.equal(element('my-videos')['aria-pressed'],'true');
 let resolve;delayed=new Promise(done=>resolve=done);const old=context.loadLibrary('film');await context.loadLibrary('demos');resolve({clips:[{clip:'stale-upload'}]});await old;
 assert.equal(context.snapshot().mode,'demos');assert.deepEqual(Array.from(context.snapshot().items,p=>p.id),['example:demo']);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for source-only navigation checks")
def test_source_only_upload_keeps_its_identity_and_clears_previous_sample_description():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map();
function element(id){if(!nodes.has(id))nodes.set(id,{value:'',hidden:false,textContent:'',pause(){},load(){},removeAttribute(){}});return nodes.get(id)}
const context={document:{getElementById:element,body:{classList:{add(){},remove(){}}}},window:{devicePixelRatio:1}};
vm.createContext(context);vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0],context);
vm.runInContext('state.mode="film";state.items=[{id:"upload",title:"My practice.mp4",sourceName:"My practice.mp4",clipLabel:"Clip 1",blocked:true,sourceUrl:"/source"}]',context);
element('plays').value='upload';element('description').textContent='BUF at LA sample game';
(async()=>{
 await context.loadPlay();
 assert.equal(element('workspace').hidden,false);assert.equal(element('views').hidden,false);
 assert.equal(element('source-kind').textContent,'VIDEO UPLOADS');assert.equal(element('context-title').textContent,'My practice.mp4');
 assert.equal(element('description').textContent.includes('sample game'),false);
 assert.equal(element('source').src,'/source');assert.equal(element('source-panel').open,true);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for parent-video navigation checks")
def test_clip_selection_preserves_its_parent_video_and_keeps_identical_filenames_separate():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map();
function element(id){if(!nodes.has(id))nodes.set(id,{value:'',hidden:false,disabled:false,textContent:'',setAttribute(){},replaceChildren(...options){this.options=options},pause(){},load(){},removeAttribute(){}});return nodes.get(id)}
const context={document:{getElementById:element},window:{devicePixelRatio:1},Option:function(text,value){this.text=text;this.value=value}};
vm.createContext(context);vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0]+'\nglobalThis.snapshot=()=>state;',context);
const clips=[{clip:'a1',sourceVideoId:'a',sourceFilename:'Practice.mp4',title:'Uploaded play 1',hasTrack:true},{clip:'a2',sourceVideoId:'a',sourceFilename:'Practice.mp4',title:'Uploaded play 2',hasTrack:true},{clip:'b1',sourceVideoId:'b',sourceFilename:'Practice.mp4',title:'Uploaded play 1',hasTrack:true}];
context.api=async()=>({clips});context.loadPlay=async()=>{};
(async()=>{
 await context.loadLibrary('film','b1');
 assert.equal(element('videos').options.length,2);assert.equal(element('videos').value,'b');assert.equal(element('plays').value,'b1');
 assert.deepEqual(element('plays').options.map(p=>p.value),['b1']);
 vm.runInContext('state.selectedVideo="a"',context);context.renderChoices();
 assert.deepEqual(element('plays').options.map(p=>p.value),['a1','a2']);assert.equal(element('plays').options[1].text,'Clip 2');
 context.renderChoices('a2');assert.equal(element('plays').value,'a2');assert.equal(element('videos').value,'a');
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for suggestion-context checks")
def test_suggested_play_keeps_game_context_and_starts_inside_the_shared_replay_window():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes=new Map(),calls=[];
function element(id){if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',disabled:false});return nodes.get(id)}
const context={document:{getElementById:element,body:{classList:{add(){},remove(){}}}},window:{devicePixelRatio:1}};
vm.createContext(context);vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0]+'\nglobalThis.snapshot=()=>state;',context);
vm.runInContext('state.mode="recorded";state.reviewable=true;state.items=[{id:"game_56"}];state.time=-.1;state.play={frameRate:10,snapFrameId:2,frames:[{frameId:1},{frameId:2},{frameId:3}]};',context);
element('plays').value='game_56';element('context-title').textContent='BUF at LA';element('selection-label').textContent='Play 56';
context.api=async path=>{calls.push(path);return {frameRate:10,snapFrameId:1,frames:[{frameId:1},{frameId:2},{frameId:3}]}};context.draw=()=>{};
(async()=>{
 await context.compare();assert.deepEqual(calls,['/plays/game_56/suggested']);assert.equal(Math.abs(context.snapshot().time),0);
 assert.equal(element('context-title').textContent,'BUF at LA');assert.equal(element('selection-label').textContent,'Play 56');
 await context.compare();assert.equal(context.snapshot().alternative,null);assert.equal(element('plays').value,'game_56');
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed for suggestion classification checks")
def test_unchanged_target_is_not_an_alternative_and_comparison_opens_at_the_throw():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const context={document:{},window:{devicePixelRatio:1}};vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8').split('function run(action)')[0],context);
const reviews=[{playId:'same',decision:'target_was_reasonable'},{playId:'other',decision:'consider_alternative'}];
assert.deepEqual(reviews.filter(context.isAlternative).map(x=>x.playId),['other']);
const play={frameRate:10,snapFrameId:20,simulationStartFrameId:40,frames:[
 {frameId:10},{frameId:20},{frameId:30,event:'pass_forward'},{frameId:40},{frameId:50}]};
assert.equal(context.comparisonStart(play),.1);
delete play.simulationStartFrameId;assert.equal(context.comparisonStart(play),.1);
assert.equal(context.comparisonStart({frameRate:10,snapFrameId:1,frames:[{frameId:1}]}),null);
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)
