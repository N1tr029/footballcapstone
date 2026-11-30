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
vm.runInContext('state.mode="film";state.items=[{id:"upload",title:"My practice.mp4",blocked:true,sourceUrl:"/source"}]',context);
element('plays').value='upload';element('description').textContent='BUF at LA sample game';
(async()=>{
 await context.loadPlay();
 assert.equal(element('workspace').hidden,false);assert.equal(element('views').hidden,false);
 assert.equal(element('source-kind').textContent,'YOUR VIDEO');assert.equal(element('title').textContent,'My practice.mp4');
 assert.equal(element('description').textContent.includes('sample game'),false);
 assert.equal(element('source').src,'/source');assert.equal(element('source-panel').open,true);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, capture_output=True, text=True)
