"""Offline shape check for isolated block numerals on an otherwise unreadable back."""
from functools import lru_cache

import cv2
import numpy as np


# Original block-letter strokes, row bit masks from top to bottom. Apply
# several stroke widths to each digit. No roster, team or model data needed.
_BLOCK = (
    (14,27,27,27,27,27,14), (15,31,3,3,3,3,3),
    (31,3,3,15,24,24,31), (31,3,3,15,3,3,31),
    (19,27,27,27,31,3,3), (31,24,24,30,3,3,31),
    (31,24,24,31,27,27,31), (31,3,3,6,6,12,12),
    (31,27,27,14,27,27,31), (31,27,27,31,3,3,31),
)


def _normalize(images):
    v = np.asarray(images, np.float32).reshape(-1,20,16)
    v -= v.mean(axis=(1,2), keepdims=True)
    # Suppress a lighting gradient across a curved shoulder.
    v -= .45*v.mean(axis=1, keepdims=True)
    v -= .25*v.mean(axis=2, keepdims=True)
    v = v.reshape(len(v),-1)
    return v / np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-5)


@lru_cache(maxsize=1)
def _stencils():
    images = []
    for pattern in _BLOCK:
        bits = ((np.array(pattern)[:,None] >> np.arange(4,-1,-1)) & 1).astype(np.uint8)
        for gap in (2,4,6):
            for bar in (3,5):
                rows = np.repeat(bits,[bar,3,3,bar,3,3,bar],0)
                img = np.repeat(rows,[3,3,gap,3,3],1)
                glyph = cv2.resize(img*255,(16,20),interpolation=cv2.INTER_AREA)
                images.append(cv2.GaussianBlur(glyph,(3,3),.75))
    y,x = np.indices((20,16),np.float32)
    y = y/19-.5
    maps = [np.stack([off+x/15*(1-2*off)+y*slope,.5+size*y],axis=-1)
            for slope in (-.22,-.1,0,.1,.22) for off in (0,.03,.07) for size in (.90,.95,1)]
    return _normalize(images), np.vstack(maps)


def _match(panel):
    stencils, maps = _stencils()
    h,w = panel.shape
    coords = maps*np.float32([w-7,h-7])+3
    trials = cv2.remap(panel,coords,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    scores = (_normalize(trials) @ stencils.T).reshape(-1,10,6).max(axis=(0,2))
    rival, winner = np.argsort(scores)[-2:]
    if scores[winner]>=.72 and scores[winner]-scores[rival]>=.15:
        return int(winner),float(scores[winner])


def _lone_digit(channel, cut, height):
    width = channel.shape[1]
    _,labels,stats,_ = cv2.connectedComponentsWithStats((channel>cut).astype(np.uint8))
    for index,(x,y,w,h,n) in enumerate(stats[1:].tolist(),1):
        if (x<=1 or x+w>=width-1 or y<=0 or y+h>=len(channel)-1 or
                not (.11*height<h<.265*height and .32*h<w<1.2*h and .25<n/(w*h)<.85
                     and abs(x+.5*w-.5*width)<.22*width and .12*height<y+.5*h<.37*height)):
            continue
        mask = (labels[y:y+h,x:x+w]==index).astype(np.uint8)
        (cx,cy),(rw,rh),angle = cv2.minAreaRect(cv2.findNonZero(mask))
        if abs(angle)>45:
            angle += 90 if angle<0 else -90
            rw,rh = rh,rw
        if not (.4*rh<rw<.84*rh and max(18,.1*height)<rh<.25*height and abs(angle)<35):
            continue
        # Require visible, quiet fabric on both sides. Out-of-frame pixels
        # are treated as ink so clipping cannot erase a companion digit.
        pad = int(.6*rw)
        matrix = cv2.getRotationMatrix2D((cx+x,cy+y),angle,1.)
        matrix[:,2] += [rw/2+pad-cx-x,rh/2+3-cy-y]
        ch = cv2.warpAffine(channel,matrix,(round(rw)+2*pad+1,round(rh)+7),
                            flags=cv2.INTER_CUBIC,borderValue=255)
        sides = [ch[4:-4,:pad-1],ch[4:-4,-pad+1:]]
        if ch[3:-3,pad:-pad].std()<25 or any((side>cut).mean()>.12 for side in sides):
            continue
        match = _match(ch[:,pad-3:3-pad])
        if match:
            yield match


def observations(views):
    """Require four independent frames and stability across two thresholds."""
    votes = {}
    stable = set()
    for frame,torso,height in views:
        _,g,r = cv2.split(torso)
        for channel,cuts in ((cv2.min(r,g),(90,120)),(cv2.subtract(r,g),(40,65))):
            if cv2.minMaxLoc(channel)[1] <= cuts[0]:
                continue
            detections = [dict(_lone_digit(channel,cut,height)) for cut in cuts]
            for number in detections[0].keys() & detections[1].keys():
                stable.add((frame,number))
            for readings in detections:
                for number,score in readings.items():
                    votes[frame,number] = max(score,votes.get((frame,number),0))
    if len({n for _,n in votes})!=1 or len(votes)<4 or len(stable)<2:
        return []
    return [dict(frame=f,number=n,confidence=round(score,3),source="isolated block digit")
            for (f,n),score in votes.items()]
