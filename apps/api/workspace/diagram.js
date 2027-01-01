// Draw only the estimated geometry and its legend. No frames, source paths,
// filenames, roster metadata or external references leave the page.
export async function renderDiagram(source,data,id,custom){
    const svg=source.cloneNode(true);
    svg.querySelector("[data-cursor]")?.remove();
    const amber="#ffd080",lime="#d1fa62",paper="#101618",white="#f7faf9",muted="#b8caca";
    const motion=data.movement?.[id],future=motion?.projection;
    const {width,height}=svg.viewBox.baseVal;
    const w=1640,h=Math.round(w*height/width);
    svg.setAttribute("width",w);
    svg.setAttribute("height",h);
    svg.setAttribute("font-family","Arial, sans-serif");
    const markup=new XMLSerializer().serializeToString(svg).replaceAll("var(--future)",amber);
    const image=new Image();
    image.src=URL.createObjectURL(new Blob([markup],{type:"image/svg+xml;charset=utf-8"}));
    try{await image.decode()}finally{URL.revokeObjectURL(image.src)}

    const canvas=document.createElement("canvas");
    canvas.width=1800;
    canvas.height=h+492;
    const ctx=canvas.getContext("2d",{alpha:false});
    function text(value,x,y,size,color=white,style="bold",align="left"){
        ctx.font=style+" "+size+"px Arial, sans-serif";
        ctx.textAlign=align;ctx.fillStyle=color;ctx.fillText(value,x,y);
    }
    ctx.fillStyle=paper;ctx.fillRect(0,0,canvas.width,canvas.height);
    text("HINDSIGHT",80,85,44,lime,"italic bold");
    text(custom?"LOCAL FILM":"SYNTHETIC FOOTAGE",1720,83,26,muted,"bold","right");
    text(id?"Track "+id.replace(/^t/,"")+" movement":"Player paths",77,187,78);
    const info=motion&&Number.isFinite(motion.path_yards)
        ? motion.path_yards.toFixed(1)+" yd over "+motion.observed_seconds.toFixed(1)+" s"
        : data.quality.tracks+" tracks";
    text(info,1720,185,40,white,"bold","right");
    ctx.fillStyle="#15322c";ctx.fillRect(80,248,w,h);
    ctx.drawImage(image,80,248,w,h);
    const legend=h+334;
    text(data.provenance.relative?"Relative yards · yard line unknown":"Estimated paths in yards",80,legend,34);
    text("Small dot at start   /   Track ID at end",1720,legend,30,muted,"normal","right");
    if(future){
        text("Dashed line   /   0.5 s projection",80,legend+66,31,amber);
        text("Circle   /   "+future.radius_yards.toFixed(2)+" yd reference error radius",1720,legend+66,29,amber,"normal","right");
        text("Radius covers 80% of errors on held-out plays with added noise from one game. This clip may differ.",80,legend+114,26,muted,"normal");
    }else{
        text("Line breaks indicate missing samples. Track numbers are local to this clip.",80,legend+70,30,muted,"normal");
    }
    return new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(new Error("PNG encoding failed")),"image/png"));
}
