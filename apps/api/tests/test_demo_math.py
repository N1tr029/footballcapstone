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
  assert.deepEqual(await scenario(''),['recorded']);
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
