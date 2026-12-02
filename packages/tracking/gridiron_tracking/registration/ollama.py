"""Local structured vision transport for Windows/Linux; no hosted API or key."""
from __future__ import annotations
import base64
import json
import urllib.request

BASE_URL="http://127.0.0.1:11434"
_active=set()


def generate_json(image,system,prompt,schema,*,model,max_tokens=4000):
    import cv2
    global _active
    model=model.removeprefix("ollama:")
    height,width=image.shape[:2]
    if width>1600:image=cv2.resize(image,(1600,round(height*1600/width)))
    ok,data=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,90])
    if not ok:raise ValueError("cannot encode the source image")
    payload={"model":model,"stream":False,"think":False,"format":schema,
        "messages":[{"role":"system","content":system},
        {"role":"user","content":prompt+" Return only JSON matching the provided schema.","images":[base64.b64encode(data).decode()]}],
        "options":{"temperature":0,"seed":0,"num_predict":max_tokens,"num_ctx":8192},"keep_alive":"5m"}
    request=urllib.request.Request(BASE_URL+'/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    _active.add(model)
    with urllib.request.urlopen(request,timeout=300) as response:result=json.load(response)
    if result.get('error'):raise RuntimeError(result['error'])
    return result['message']['content'],int(result.get('eval_count',0))


def release():
    global _active
    for model in tuple(_active):
        request=urllib.request.Request(BASE_URL+'/api/generate',data=json.dumps({'model':model,'keep_alive':0}).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=10) as response:response.read()
        except OSError:continue
        _active.discard(model)
