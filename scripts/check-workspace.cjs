// Run with the Hindsight workspace, Playwright, Chrome and hardware WebGL 2.
const {chromium}=require(process.env.PLAYWRIGHT_PATH||"playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const root=process.env.HINDSIGHT_URL||"http://127.0.0.1:8765/";
const shots=process.env.HINDSIGHT_SCREENSHOTS;
const folder=path.resolve(__dirname,"../packages/replay-engine/hindsight/Studio");

async function check(browser,width,height){
    const page=await browser.newPage({viewport:{width,height}});
    page.setDefaultTimeout(30000);
    const failures=[];
    page.on("pageerror",e=>failures.push(e.message));
    page.on("response",r=>{if(r.status()>=400)failures.push(r.status()+" "+r.url())});
    async function capture(tag){
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Overflow on "+tag);
        if(shots){
            fs.mkdirSync(shots,{recursive:true});
            await page.screenshot({path:path.join(shots,width+"-"+tag+".png"),fullPage:true});
        }
    }
    const wait=fn=>page.waitForFunction(fn);
    const at=s=>page.locator(s);
    async function diagram(tag){
        const pending=page.waitForEvent("download");
        await at("#diagram").click();
        const png=await pending;
        const bytes=fs.readFileSync(await png.path());
        assert.equal(bytes.toString("ascii",1,4),"PNG");
        assert.equal(bytes.readUInt32BE(16),1800);
        assert(bytes.length>50000);
        if(shots)await png.saveAs(path.join(shots,width+"-"+tag+".png"));
        await png.delete();
    }
    await page.goto(root);
    await wait(()=>document.querySelector("#clip").readyState>1);
    await capture("film");
    await at("#edit").click();
    assert.equal(await at("#landmarks .point").count(),4);
    await at("#edit").click();
    async function analyze(){
        const pending=page.waitForResponse(r=>r.url().endsWith("/analysis/video"));
        await at("#run").click();
        const response=await pending;
        if(!response.ok())throw new Error(await response.text());
        const data=await response.json();
        assert.equal(data.frames.length,20);
        assert.equal(data.quality.tracks,6);
        assert.equal(Object.keys(data.movement).length,6);
        assert(Object.values(data.movement).some(m=>m.projection));
        await at("#roster .row").first().waitFor();
        assert.equal(await at("#roster .row").count(),6);
        await diagram("paths");
        let exported=false;
        for(const [id,m] of Object.entries(data.movement)){
            assert(m.peak_speed_yps>0&&m.closest&&m.cut===null);
            await at('[data-track="'+id+'"]').click();
            assert.equal(await at("#moments button").count(),2);
            assert.equal(await at("#movementProjection").isVisible(),Boolean(m.projection));
            if(m.projection){
                assert.equal(await at("#map [data-projection]").count(),1);
                assert.equal(m.projection.horizon_seconds,.5);
                if(!exported){
                    await diagram("diagram");
                    exported=true;
                }
                await at("#projectionOrigin").click();
                await page.waitForFunction(t=>{
                    const el=document.querySelector("#clip");
                    return el.paused&&!el.seeking&&Math.abs(el.currentTime-t)<.005;
                },m.projection.source_frame/data.provenance.fps);
                await capture("projection");
            }
            for(const index of [0,1]){
                const button=at("#moments button").nth(index);
                const expected=index?m.closest.source_frame/data.provenance.fps:m.peak_speed_t;
                await button.click();
                await page.waitForFunction(t=>{
                    const el=document.querySelector("#clip");
                    return el.paused&&!el.seeking&&Math.abs(el.currentTime-t)<.005;
                },expected);
            }
        }
        assert(await page.evaluate(()=>document.querySelector("#pins").getContext("2d")
            .getImageData(0,0,1280,720).data.some(x=>x>0)));
        await capture("movement");
        const download=page.waitForEvent("download");
        await at("#export").click();
        const saved=await download;
        assert.deepEqual(JSON.parse(fs.readFileSync(await saved.path(),"utf8")),data);
        await saved.delete();
        return data;
    }
    const sample=await analyze();
    await at("nav [href='#forecast']").click();
    await at("#receivers .row").first().waitFor();
    assert.equal(await at("#receivers .row").count(),5);
    await at("#receivers .row").last().click();
    await wait(()=>document.querySelector("#verdict").textContent.includes("yards"));
    await at("#horizon").selectOption("5");
    await wait(()=>document.querySelector("#context").textContent.startsWith("0.5"));
    await capture("forecast");
    await at("#pass").selectOption("2022090800_1563");
    await at("#horizon").selectOption("20");
    await wait(()=>document.querySelector("#receivers").textContent.includes("Out of bounds"));
    await at("nav [href='#film']").click();
    const detected=page.waitForResponse(r=>r.url().endsWith("/analysis/video"),{timeout:120000});
    await at("#file").setInputFiles(path.join(folder,"Drill.mp4"));
    const automatic=await (await detected).json();
    assert.equal(automatic.provenance.calibration,"auto");
    assert.equal(automatic.provenance.relative,true);
    assert.equal(automatic.coverage.peak_verified,6);
    await at("#reset").waitFor();
    assert.match(await at("#visible").textContent(),/in view/);
    assert.match(await at("#mapTitle").textContent(),/Relative/);
    await capture("automatic");
    const view=await at("#pins").boundingBox();
    const person=automatic.frames[0].players.find(p=>automatic.coverage.frames[0].verified_ids.includes(p.id));
    await at("#pins").click({position:{x:view.width*person.u,y:view.height*person.v}});
    assert.equal(await at("#roster [aria-pressed=true]").getAttribute("data-track"),person.id);
    await at("#clearTrack").click();
    await at("#peak").click();
    assert.match(await at("#visible").textContent(),/6 in view/);
    await at("#reset").click();
    await wait(()=>document.querySelector("#clip").readyState>1);
    await at("#pan").uncheck();
    const points=JSON.parse(fs.readFileSync(path.join(folder,"Calibration.json"),"utf8")).points;
    const bounds=await at("#pins").boundingBox();
    for(const [i,p] of points.entries()){
        await at("#pins").click({position:{x:p.u*bounds.width,y:p.v*bounds.height}});
        const inputs=at(".point").nth(i).locator("input");
        await inputs.first().fill(String(p.x));
        await inputs.last().fill(String(p.y));
    }
    await analyze();
    if(width>1000){
        const pending=page.waitForResponse(r=>r.url().endsWith("/analysis/video"),{timeout:180000});
        await at("#wide").click();
        const data=await (await pending).json();
        assert.equal(data.provenance.calibration,"auto");
        assert.equal(data.coverage.peak_verified,22);
        await at("#peak").click();
        await wait(()=>document.querySelector("#visible").textContent.includes("22 in view"));
        await capture("scrimmage");
    }
    const studio=await at("nav [href*='Player']").getAttribute("href");
    await page.goto(new URL(studio,root).href);
    await wait(()=>document.querySelector("#state").textContent!=="Loading player");
    assert.equal(await at("#state").textContent(),"Live 3D");
    assert((await at("#frame").boundingBox()).width>width*.28);
    assert.equal(await at("#velocity").textContent(),"4.05");
    await capture("player");
    if(width===390){
        await page.setViewportSize({width:320,height:640});
        await capture("compact");
        await page.setViewportSize({width,height});
    }
    await at("[data-mode=boot]").click();
    await at("[data-at='46']").click();
    await wait(()=>document.querySelector("#out").textContent.startsWith("46"));
    await capture("footwork");
    await at("[data-mode=kit]").click();
    await at("[data-at='8']").click();
    await at("#lights button").first().click();
    await at("#kits button").nth(1).click();
    await at("#number").fill("84");
    await at("#model").press("ArrowRight");
    await capture("kit");
    await at("#play").click();
    await wait(()=>Number(document.querySelector("#frame").value)>10);
    await at("#play").click();
    const gpu=await page.evaluate(async()=>{
        // Exercise every movement sample in each of the three camera modes.
        const {studio}=await import("/studio/model.js");
        const canvas=document.createElement("canvas");
        canvas.style.cssText="position:fixed;width:480px;height:320px;inset:0";
        document.body.append(canvas);
        const {poses,draw}=await studio(canvas);
        const gl=canvas.getContext("webgl2");
        const pixel=new Uint8Array(4);
        let count=0;
        const start=performance.now();
        for(const mode of ["body","kit","boot"])for(let frame=0;frame<poses.length;frame++){
            draw({frame,mode,tilt:.08,angle:frame*.085,zoom:1,number:84,
                late:frame%2===0,cloth:[.003,.038,.22],trim:[.96,.71,.039]});
            gl.readPixels(canvas.width/2,canvas.height/2,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
            if(gl.getError()||gl.isContextLost()||!pixel.slice(0,3).some(x=>x))throw Error("Frame "+frame+" failed in "+mode);
            count++;
        }
        canvas.remove();
        return {frames:count,elapsed:Math.round(performance.now()-start)};
    });
    assert.equal(gpu.frames,216);
    assert.deepEqual(failures,[]);
    console.log(width+" px verified",sample.quality, gpu);
    await page.close();
}

(async()=>{
    const browser=await chromium.launch({channel:"chrome",headless:true});
    try{
        await check(browser,1370,935);
        await check(browser,390,844);
    }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
