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
