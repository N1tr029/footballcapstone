"""Exercise the upload and footage clocks without a running analysis worker."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Browser logic requires Node")
def test_original_video_is_independent_of_tracking_and_notes_follow_the_video_id():
    script = Path(__file__).parents[1] / "api/web/app.js"
    test = r"""
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const code=fs.readFileSync(process.argv[1],"utf8").split("function run(action)")[0];
const nodes=new Map(),stored=new Map(),revoked=[];
function node() {
  return {value:"",children:[],pause(){this.paused=true;},setAttribute(){},
          append(...children){this.children.push(...children);},replaceChildren(){this.children=[];}};
}
function get(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}
const context={
  document:{getElementById:get,createElement:node},history:{replaceState(){}},
  localStorage:{getItem:id=>stored.get(id),setItem:(id,data)=>stored.set(id,data)},
  URL:{createObjectURL:f=>"blob:"+f.localId,revokeObjectURL:url=>revoked.push(url)},
  FormData:class{append(){}}
};
vm.createContext(context);
vm.runInContext(code+"\nglobalThis.snapshot=()=>state",context);
const video=get("footage"),videoId="abcd1234abcd",job="123456abcdef";
let release;
context.api=async path=>{
  if(path==="/video/uploads")return await new Promise(resolve=>release=resolve);
  assert.equal(path,"/video/jobs/"+job);
  return {state:"done",videoId,result:{plays:[{clip:"one",hasTrack:true,analysisReady:true}]}};
};
context.loadLibrary=async()=>assert.fail("Tracking replaced the active review");
(async()=>{
  const upload=context.upload({localId:1,name:"practice.mp4"});
  assert.equal(video.src,"blob:1");
  assert.equal(get("instant").hidden,false);
  Object.assign(video,{currentTime:3.75,readyState:2,paused:false,duration:20});
  get("film-speed").value=".5";
  context.snapshot().film.notes.push({time:3.75,text:"Read the safety"});
  context.toggleProgress(false);
  release({videoId,analysisJobId:job});
  await upload;
  assert.equal(get("progress-detail").hidden,true);
  assert.equal(get("open-replay").hidden,false);
  assert.equal(get("upload").disabled,false);
  assert.equal(video.src,"blob:1");
  assert.equal(video.currentTime,3.75);
  assert.equal(video.paused,false);
  assert.equal(get("mark-list").children.length,1);

  context.api=async()=>({state:"failed",error:"No field shot",videoId});
  await context.followJob(job);
  assert.equal(get("retry-job").hidden,false);
  assert.equal(get("instant").hidden,false);
  assert.equal(video.paused,false);
  assert.equal(video.currentTime,3.75);

  // Another video with the same filename must not inherit this file's notes.
  video.readyState=0;
  context.setFilm("practice.mp4",null,"222222222222");
  assert.equal(get("mark-list").children.length,0);
  assert.deepEqual(revoked,["blob:1"]);
  await context.followJob(job,true);
  assert.equal(video.src,"/video/uploads/"+videoId+"/source");
  assert.equal(context.snapshot().film.time,3.75);
  assert.equal(get("film-speed").value,".5");
  assert.equal(context.snapshot().film.notes[0].text,"Read the safety");
  const [jump,remove]=get("mark-list").children[0].children;
  video.readyState=2;video.currentTime=10;
  jump.onclick();
  assert.equal(video.currentTime,3.75);
  remove.onclick();
  assert.equal(get("mark-list").children.length,0);
  assert.equal(JSON.parse(stored.get("hindsight.film."+videoId)).notes.length,0);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node", "-e", test, str(script)], check=True, text=True)
