"""Automatic fixed roster tracking and later-to-earlier identity reconciliation."""
from __future__ import annotations

import time
import math
import json
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from .contract import PlayTrack,PlayerFrame,RosterEntry,TrackingFrame


def iou(a,b):
    left=max(a[0],b[0]);top=max(a[1],b[1]);right=min(a[2],b[2]);bottom=min(a[3],b[3])
    area=max(0,right-left)*max(0,bottom-top)
    return area/max(1.,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-area)


def crossing_windows(boxes,teams,fps,maximum=8):
    """Teammates separate, overlap, then become clear again: backward-check there."""
    frames=sorted(boxes);windows=[]
    for a,b in combinations(teams,2):
        if teams[a]!=teams[b]:
            continue
        start=None;last_clear=None;overlap=0;clear=[]
        for frame in frames:
            here=boxes[frame]
            if a not in here or b not in here:
                if start is not None:
                    clear=[]
                continue
            touching=iou(here[a],here[b])>.15
            if touching:
                if start is None and last_clear is not None:
                    start=last_clear;overlap=0
                overlap+=1;clear=[]
            else:
                if start is not None:
                    clear.append(frame)
                    if len(clear)>=3:
                        if overlap>=2 and .1<=(frame-start)/fps<=3.0:
                            windows.append({"start":start,"stop":frame,"players":[a,b]})
                        start=None;overlap=0;clear=[]
                last_clear=frame
            if start is not None and frame-start>fps*3:
                start=None;overlap=0;last_clear=None
    # Prefer isolated crossings, not repeated permanent line-of-scrimmage contact.
    windows.sort(key=lambda w:(w["stop"]-w["start"],w["start"]))
    selected=[]
    for window in windows:
        if any(set(window["players"])&set(w["players"]) and
               not(window["start"]>w["stop"] or w["start"]>window["stop"]) for w in selected):
            continue
        selected.append(window)
        if len(selected)>=maximum:
            break
    return sorted(selected,key=lambda w:w["start"])


def reconcile_window(forward,backward,start,stop,pids,minimum_iou=.3):
    """A later clear observation must trace back to a known earlier athlete.

    Backward masks alone do not authorize a merge. Require a one-to-one match to
    both known pre-crossing identities. A failed seam leaves the ambiguity intact.
    """
    if start not in backward or any(p not in backward[start] or p not in forward[start] for p in pids):
        return {"accepted":False,"reason":"backward trace did not reach both earlier identities"}
    overlap=np.array([[iou(backward[start][a],forward[start][b]) for b in pids] for a in pids])
    rows,cols=linear_sum_assignment(1-overlap)
    if min(overlap[rows,cols])<minimum_iou:
        return {"accepted":False,"reason":"later observations do not match the earlier identity seam"}
    for row, col in zip(rows,cols):
        competing = max((overlap[row,j] for j in range(len(pids)) if j!=col),default=0.)
        if competing >= overlap[row,col]-.1 and competing > .2:
            return {"accepted":False,"reason":"earlier identity seam is ambiguous between teammates"}
    mapping={pids[i]:pids[j] for i,j in zip(rows,cols)}
    corrected=[];recovered=[]
    for frame in sorted(forward):
        if frame<start:
            continue
        old=dict(forward[frame])
        if frame>=stop:
            for p in pids:
                forward[frame].pop(p,None)
            for p in pids:
                if p in old:
                    forward[frame][mapping[p]]=old[p]
        if start<frame<stop and frame in backward:
            for p in pids:
                actual=mapping[p]
                if p not in backward[frame]:
                    continue
                if actual not in forward[frame]:
                    recovered.append({"frame":frame,"playerId":actual})
                elif iou(forward[frame][actual],backward[frame][p])<.3:
                    corrected.append({"frame":frame,"playerId":actual})
                forward[frame][actual]=backward[frame][p]
    return {"accepted":True,"mapping":mapping,"corrected":corrected,"recovered":recovered,
        "laterEvidenceFrame":stop,"earlierSeamFrame":start}


def _hidden_feet(boxes, fps):
    """Keep visible torsos for identity but withhold truncated ground points.

    During a crossing the bottom of a detector box can track a defender's
    shoulder. Look for an abrupt loss of height, a continuous head path and
    an overlapping body in front. Require full-height support on both sides.
    """
    ticks = sorted(boxes)
    hidden = {}
    for i, left in enumerate(ticks):
        for pid, a in boxes[left].items():
            for count in (2, 1):
                j = i + count + 1
                if j >= len(ticks):
                    continue
                right = ticks[j]
                b = boxes[right].get(pid)
                if not b or right-left > .36*fps or a[3]-a[1] < 48:
                    continue
                if not .8 < (b[3]-b[1])/(a[3]-a[1]) < 1.25:
                    continue

                def clipped(f):
                    box = boxes[f].get(pid)
                    if not box:
                        return False
                    x, y, r, base = box
                    t = (f-left)/(right-left)
                    height = (1-t)*(a[3]-a[1]) + t*(b[3]-b[1])
                    if not .52*height < base-y < .83*height:
                        return False
                    dx = .5*(x+r - (1-t)*(a[0]+a[2]) - t*(b[0]+b[2]))
                    if abs(dx) > .18*height or abs(y - (1-t)*a[1] - t*b[1]) > .09*height:
                        return False
                    lost = (1-t)*a[3] + t*b[3] - base
                    if lost < .14*height:
                        # A foreground player can gradually uncover the legs.
                        # Only allow a shallower second cut when the same body
                        # still crosses both lower boxes. Require a severe first
                        # cut. Never reject a lone shallow overlap or a crouch.
                        if count != 2 or f != middle[-1] or lost < .10*height:
                            return False
                        prior = boxes[middle[0]]
                        l0, _, r0, foot = prior[pid]
                        t0 = (middle[0]-left)/(right-left)
                        if (1-t0)*a[3]+t0*b[3]-foot < .20*height:
                            return False
                        return any(other != pid and other in prior
                                   and bottom > base+.25*height and top < base-.12*height
                                   and min(r,end)-max(x,start) > .5*(r-x)
                                   and prior[other][1] < foot-.12*height
                                   and prior[other][3] > foot+.25*height
                                   and min(r0,prior[other][2])-max(l0,prior[other][0]) > .5*(r0-l0)
                                   for other,(start,top,end,bottom) in boxes[f].items())
                    return any(bottom > base+.25*height and top < base-.12*height and
                               min(r, end) - max(x, start) > .5*(r-x)
                               for start, top, end, bottom in boxes[f].values())

                middle = ticks[i+1:j]
                if all(clipped(f) for f in middle):
                    for f in middle:
                        hidden.setdefault(pid, set()).add(f)
                    break
    return hidden


def resample(roster,boxes,registration,*,fps,snap,first,last,rate=10,hidden_feet=None):
    from . import kinematics
    times=np.arange(math.ceil((first-snap)/fps*rate),math.floor((last-snap)/fps*rate)+1)/rate
    output=[TrackingFrame(t=round(float(t),3),events=["ball_snap"] if abs(t)<1e-9 else []) for t in times]
    # Apply each frame's ground-plane projection once to all visible feet.
    by_player = {pid: [] for pid in roster}
    for frame, identities in sorted(boxes.items()):
        feet = {pid: ((x1+x2)/2,y2) for pid,(x1,y1,x2,y2) in identities.items()
                if pid in roster and frame not in (hidden_feet or {}).get(pid, ())}
        if not feet:
            continue
        points = registration.to_field(frame,list(feet.values()))
        for pid,xy in zip(feet,points,strict=True):
            if np.isfinite(xy).all() and -5<=xy[0]<=125 and -5<=xy[1]<=58:
                by_player[pid].append(((frame-snap)/fps,xy))
    for pid, observed in by_player.items():
        hidden = (hidden_feet or {}).get(pid, ())
        if not observed:
            continue
        ts=np.array([t for t,_ in observed]);xy=np.array([p for _,p in observed]);indices=[];path=[]
        slots = np.searchsorted(ts, times).tolist()
        for i,(t,at) in enumerate(zip(times,slots)):
            if at<len(ts) and abs(ts[at]-t)<1e-7:
                indices.append(i);path.append(xy[at]);continue
            if at==0 or at==len(ts):
                nearest=0 if at==0 else len(ts)-1
                if abs(ts[nearest]-t)<=.5/rate+1e-7:
                    indices.append(i);path.append(xy[nearest])
                continue
            if ts[at]-ts[at-1]>.25 or any(ts[at-1] < (f-snap)/fps < ts[at] for f in hidden):
                # At 29.97/59.94 fps, even a sampled source frame drifts a
                # few milliseconds from the replay clock. Keep that sighting
                # within its own frame interval without bridging the absence.
                nearest = at if ts[at]-t < t-ts[at-1] else at-1
                if abs(ts[nearest]-t) <= .5/fps + 1e-7:
                    indices.append(i);path.append(xy[nearest])
                continue
            a=(t-ts[at-1])/(ts[at]-ts[at-1]);indices.append(i);path.append(xy[at-1]*(1-a)+xy[at]*a)
        cuts=[0]+[i for i in range(1,len(indices)) if indices[i]-indices[i-1]>1]+[len(indices)]
        for lo,hi in zip(cuts,cuts[1:]):
            if lo==hi:
                continue
            at=indices[lo:hi];coords=np.array(path[lo:hi])
            kin=kinematics.derive(times[at],kinematics.smooth(coords,window=5))
            for j,i in enumerate(at):
                output[i].players[pid]=PlayerFrame(float(coords[j,0]),float(coords[j,1]),
                    s=float(kin["s"][j]),a=float(kin["a"][j]),dir=float(kin["dir"][j]),
                    o=float(kin["dir"][j]),o_source="from_velocity")
    return output


def prepare_association(pixels, boxes, fps, *, sample=None, panels=False):
    """Prepare image-only features while the field and teams remain unknown.

    A chunk of detections may arrive before the camera is solved. Use the full
    sample schedule to identify the adjacent images in each direction. A
    later cut, gap or occlusion always falls back to the same live estimator.
    No source frames, team labels or player assignments are retained here.
    Optional compact number panels are indexed by the exact source crop.
    """
    import cv2
    from .detect.color import kit_colors
    from .identity import _flow_boxes

    ticks = sorted(boxes if sample is None else sample)
    result = {}
    gray = {}
    for i, f in enumerate(ticks):
        if f not in boxes or f not in pixels:
            continue
        image = pixels[f]
        # Sideline crowds can contribute dozens of small crops per frame.
        # Budget only the prefetch, never the tracker, by apparent body size.
        height = image.shape[0]
        bodies = {(d.x1,d.y1,d.x2,d.y2): d for d in boxes[f]
                  if d.height >= .05*height and d.width >= 4 and d.score >= .1
                  and (d.y2 >= .18*height or d.height >= .08*height)}
        if not bodies:
            continue
        colors = dict(zip(bodies, kit_colors(image, list(bodies.values()))))
        motion = {}
        # Formation selection considers only the first two seconds of film.
        neighbors = ticks[i+1:i+2]
        if i and f <= ticks[0]+2*fps:
            neighbors.append(ticks[i-1])
        gray = {k:v for k,v in gray.items() if k == f or k in neighbors}
        for other in neighbors:
            if other in pixels:
                for k in (f, other):
                    if k not in gray:
                        gray[k] = cv2.cvtColor(pixels[k], cv2.COLOR_BGR2GRAY)
                moved = _flow_boxes(gray, f, other, list(bodies))
                motion[other] = dict(zip(bodies, moved))
        result[f] = {"motion": motion, "colors": colors}
        if panels:
            from .jerseys import prepare_panels
            result[f]["panels"] = prepare_panels(image, bodies)
    return result


def track(frames,boxes,registration,*,fps,snap,weights,cache_dir,capacity=11,
          backward=True,jerseys=True,role_check=True,detector_spec=None,role_model=None,field_cuts=None,snap_known=True,log=lambda *a:None,fast=False,timings=None,prepared=None,submit_jerseys=None):
    from .automatic import choose_formation
    from .identity import from_video
    from .sam_video import track_boxes

    started = time.perf_counter()
    if timings is None:
        timings = {}
    role_evidence=None
    if fast:
        from .flow_identity import deduplicate,formation_candidates
        # Formation and the primary association pass use unique bodies.
        # Keep the underlying proposals for a later two-sided overlap check.
        proposals = boxes
        boxes = {f: deduplicate(dets) for f,dets in boxes.items()}
    if fast and role_check:
        candidates=formation_candidates(frames,boxes,registration,fps,field_cuts)
        try:
            anchor=choose_formation(candidates,frames,registration,fps,capacity,
                                    before=snap if snap_known else None, prepared=prepared)
            boxes[anchor]=candidates[anchor]
            role_evidence={"available":True,"method":"on-field geometry and repeated striped-shirt checks",
                           "initialPeople":len(candidates[anchor]),"tiled":False}
        except ValueError:
            pass  # Unclear or overcrowded views still get the local model check.
    if role_evidence is None:
        seeds = {f:[d for d in ds if d.score >= .14] for f,ds in boxes.items()} if fast else boxes
        anchor=choose_formation(seeds,frames,registration,fps,capacity,before=snap if snap_known else None,
                                allow_officials=role_check,prepared=prepared)
        boxes[anchor] = seeds[anchor]
    if role_check and role_evidence is None:
        from .athlete_roles import refine
        from .registration.local import release
        try:
            boxes[anchor],role_evidence=refine(frames[anchor],boxes[anchor],registration,anchor,
                cache_dir=Path(cache_dir)/"roles",detector_spec=None if fast else detector_spec,
                model=role_model,capacity=capacity,field_cuts=field_cuts,log=log)
        except (RuntimeError,ValueError,OSError) as error:
            role_evidence={"available":False,"reason":str(error)}
            log(f"    role check unavailable: {error}")
        finally:release()
    if fast:
        boxes[anchor] = deduplicate(boxes[anchor])
    if len(boxes[anchor])<6:raise ValueError("too few verified athletes in the automatic formation")
    if len(boxes[anchor])>capacity*2:
        raise ValueError("automatic uniform-role verification could not establish a roster within football team capacity")
    # The existing constrained jersey classifier supplies stable team labels.
    # For a cropped formation use upper bounds, never force equal visible counts.
    if len(boxes[anchor])==capacity*2:
        initial=from_video({anchor:frames[anchor]},{anchor:boxes[anchor]},registration,
            anchor,fps,snap,capacity)
        roster=initial.roster
    else:
        from .detect.color import kit_color,cluster_teams
        from .teams import constrained_teams
        samples={str(i):[kit_color(frames[anchor],d)] for i,d in enumerate(boxes[anchor])}
        labels,centers=cluster_teams({k:v for k,v in samples.items() if v[0] is not None})
        centers=centers[np.argsort(-centers[:,0])];probabilities={}
        for i in range(len(boxes[anchor])):
            c=samples[str(i)][0];distance=np.linalg.norm(centers-c,axis=1) if c is not None else np.ones(2)
            probability=np.exp(-distance*distance/(2*35**2));probabilities[str(i)]=probability/probability.sum()
        labels=constrained_teams(probabilities,[list(probabilities)],capacity=capacity)
        roster={f"p{i:02d}":RosterEntry(id=f"p{i:02d}",team=labels.get(str(i)) or "unknown")
                for i in range(len(boxes[anchor]))}
    seeds={pid:[d.x1,d.y1,d.x2,d.y2] for pid,d in zip(roster,boxes[anchor])}
    evidence=Path(cache_dir).parent/"formation.json"
    evidence.parent.mkdir(parents=True,exist_ok=True)
    evidence.write_text(json.dumps({"frame":anchor,"roster":{pid:e.to_json() for pid,e in roster.items()},"boxes":seeds,"roleCheck":role_evidence}))
    log(f"    automatic formation: source {anchor}, {len(roster)} identities")
    timings["formation"] = round(time.perf_counter()-started, 3)
    started = time.perf_counter()
    if fast:
        from .flow_identity import associate
        tracked,observation_checks = associate(frames, {**proposals, anchor: boxes[anchor]},
            registration, roster, anchor, fps, log, capacity=capacity, bounds=field_cuts,
            prepared=prepared)
        reconciliations, reacquisitions = [], []
        method = "formation with bidirectional optical flow and unique detector assignments"
        note = "Image motion predicts search areas. Assigned boxes support samples. Same-kit crossings can switch identities."
        if observation_checks.get("contactPaths"):
            observation_checks["contactClock"] = {"fps":float(fps), "snap":int(snap)}
            note += " Visible uniform motion guides some contact gaps in replay only. These positions remain estimated."
        if observation_checks["lateEntries"]:
            note += " Separate athletes entering the image were confirmed after formation. They appear in replay from their first observation."
    else:
        method = "automatic detector-seeded SAM 2 with backward crossing and single-player reacquisition checks"
        note = "Fixed IDs and teams persist. Hidden poses are absent from observation data and filled explicitly for replay; backward corrections require a matching earlier identity seam."
        tracked=track_boxes(frames,anchor,seeds,fps=fps,weights=weights,cache_dir=cache_dir,log=log)
        if anchor>min(frames):
            tracked.update(track_boxes(frames,anchor,seeds,fps=fps,weights=weights,cache_dir=cache_dir,reverse=True,log=log))
        teams={pid:e.team for pid,e in roster.items()};reconciliations=[]
        if backward:
            for window in crossing_windows(tracked,teams,fps):
                start,stop=window["start"],window["stop"];pids=window["players"]
                later={pid:tracked[stop][pid] for pid in pids}
                reverse=track_boxes(frames,stop,later,fps=fps,weights=weights,cache_dir=cache_dir,
                                    reverse=True,stop=start,log=log)
                result=reconcile_window(tracked,reverse,start,stop,pids)
                reconciliations.append({**window,**result})
        from .identity_observations import reconcile
        original_masks=tracked
        tracked,observation_checks=reconcile(tracked,boxes,registration,roster,anchor,fps)
        log(f"    identity observations: {observation_checks}")
        reacquisitions=[]
        if backward:
            from .reacquisition import recover
            reacquisitions=recover(tracked,original_masks,boxes,frames,fps=fps,weights=weights,
                cache_dir=cache_dir,log=log,registration=registration)
    if jerseys and submit_jerseys is not None:
        # The association is now final. Number reading can overlap resampling,
        # geometry checks and ball analysis, which never consume jersey labels.
        from copy import deepcopy
        submit_jerseys(_number_reads, PlayTrack(roster=deepcopy(roster)), tracked,
                       boxes, fps, cache_dir, prepared)
    hidden = _hidden_feet(tracked, fps) if fast else {}
    if hidden:
        observation_checks["hiddenFeet"] = {pid: sorted(keys) for pid, keys in hidden.items()}
        note += " Truncated boxes keep the image identity but have no measured field location."
    out=PlayTrack(roster=roster,frames=resample(roster,tracked,registration,fps=fps,snap=snap,
        first=min(frames),last=max(frames),hidden_feet=hidden),meta={"source":"vision","rate":10,"fps_in":fps,
        "identity":{"method":method,
            "automatic":True,"anchorSourceFrame":anchor,"rosterSize":len(roster),
            "newIdentitiesAfterAnchor":len(roster)-len(seeds),"operatorAnchors":[],
            "sourceBoxes":{str(f):b for f,b in tracked.items()},"backwardChecks":reconciliations,
            "observationChecks":observation_checks,"teamLocked":True,
            "reacquisitionChecks":reacquisitions,
            "roleCheck":role_evidence,
            "note":note}})
    timings["identity"] = round(time.perf_counter()-started, 3)
    started = time.perf_counter()
    if jerseys and submit_jerseys is None:
        _number_reads(out, tracked, boxes, fps, cache_dir, prepared, frames, log)
    timings["jerseys"] = round(time.perf_counter()-started, 3)
    return out


def _number_reads(out, tracked, boxes, fps, cache_dir, prepared, frames, log):
    from .jerseys import annotate
    ocr_boxes={}
    for frame,people in tracked.items():
        detections=boxes.get(frame,[])
        pids=list(people)
        if not detections or not pids:
            continue
        proposals=[[d.x1,d.y1,d.x2,d.y2] for d in detections]
        a=np.asarray([people[pid] for pid in pids],float)[:,None,:]
        b=np.asarray(proposals,float)[None,:,:]
        wh=np.maximum(0,np.minimum(a[...,2:],b[...,2:])-np.maximum(a[...,:2],b[...,:2]))
        area=wh[...,0]*wh[...,1]
        overlap=area/np.maximum(1.,(a[...,2]-a[...,0])*(a[...,3]-a[...,1])+
                                (b[...,2]-b[...,0])*(b[...,3]-b[...,1])-area)
        rows,cols=linear_sum_assignment(1-overlap)
        ocr_boxes[frame]={pids[i]:proposals[j] for i,j in zip(rows,cols)
            if overlap[i,j]>.35 and detections[j].score>.5}
    options = {"prepared": prepared} if prepared else {}
    annotate(out,frames,ocr_boxes,fps=fps,cache_dir=Path(cache_dir)/"ocr",log=log, **options)
    return out
