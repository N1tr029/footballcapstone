"""Fast capacity-bounded association on the source clock.

Each accepted observation uses a unique person detection. Pyramidal optical
flow predicts the *next search location*, never a measured player position.
"""
from __future__ import annotations

from bisect import bisect_left
from math import hypot
import os

import numpy as np
from scipy.optimize import linear_sum_assignment

from .detect.color import kit_color
from .identity import _flow_boxes


def deduplicate(detections):
    """Reject nested crops on the same head and torso, preserving crossings."""
    keep = []
    for d in sorted(detections, key=lambda a: -a.score):
        for p in keep:
            if p.x2 <= d.x1 or d.x2 <= p.x1 or p.y2 <= d.y1 or d.y2 <= p.y1:
                continue
            width = max(0., min(p.x2, d.x2) - max(p.x1, d.x1))
            height = max(0., min(p.y2, d.y2) - max(p.y1, d.y1))
            area = min(p.width*p.height, d.width*d.height)
            dx=abs(p.center[0]-d.center[0])/max(1,p.width,d.width)
            dy=abs(p.y1-d.y1)/max(1,p.height,d.height)
            # Two well-supported, offset torsos can overlap at a handoff.
            if dx > .2 and d.score > .35:
                continue
            if (area > 0 and ((width*height > .78*area and dx<.28 and dy<.18)
                              or (width*height > .68*area and dx<.13 and dy<.34))):
                break
        else:
            keep.append(d)
    return keep


def striped_shirt(image, d):
    """Repeated light/dark vertical bands on an upright official's chest."""
    import cv2
    from scipy.signal import find_peaks
    if d.width > .58*d.height or d.height < 36:
        return False
    patch = image[max(0,int(d.y1)):int(d.y2),max(0,int(d.x1)):int(d.x2)]
    if not patch.size:
        return False
    w = round(148*d.width/d.height)
    if w < 16:
        return False
    gray = cv2.resize(cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY),(w,148))
    shirt = gray[25:68,int(.14*w):int(.86*w)].astype(float)
    profile = shirt.mean(axis=0)
    bands = len(find_peaks(profile,prominence=20,distance=4)[0])
    across, along = (np.mean(abs(np.diff(shirt,axis=axis))) for axis in (1,0))
    return bands >= 3 and across > 1.25*along and across > 12


def _supported_formation(candidates, fps, height):
    """Weak seed boxes need repeated on-field support on distinct images."""
    from .auto_identity import iou
    result = {}
    rects = {f: [(d.x1, d.y1, d.x2, d.y2) for d, _ in pairs] for f, pairs in candidates.items()}
    for f, pairs in candidates.items():
        keep = []
        for (d, point), box in zip(pairs, rects[f]):
            cropped = d.y2 >= height - 2
            if d.score >= .25 and not cropped:
                keep.append((d, point))
                continue
            # A partial body must persist at the edge. Its detector box can
            # support identity, but its bottom may be above the player's feet.
            matches = sum(any(iou(box, other) > .55 for other in other_boxes)
                          for k, other_boxes in rects.items() if 0 < abs(k - f) <= .31 * fps)
            if matches >= 2:
                keep.append((d, point))
        result[f] = keep
    return result


def formation_candidates(frames, boxes, registration, fps, field_cuts):
    """Reject edge fragments, keeping substantial bodies with on-field support."""
    lo,hi = field_cuts if field_cuts else (0,registration.spec.width)
    lo,hi = max(0,lo),min(registration.spec.width-.5,hi)
    candidates = {}
    stripes = []
    first = min(frames)
    for f,ds in boxes.items():
        if f > first+2*fps or not ds:
            continue
        image = frames[f]
        xy = registration.to_field(f,[d.bottom_center for d in ds])
        candidates[f] = [(d,p) for d,p in zip(ds,xy) if d.score >= .14 and lo <= p[1] <= hi
                         and (d.y2 < image.shape[0]-2 or
                              (lo+3<p[1]<hi-3 and d.height>=.06*image.shape[0] and d.score>.28))
                         and d.y1 > 1]
        stripes.extend((f,p) for d,p in candidates[f] if striped_shirt(image,d))
    candidates = _supported_formation(candidates, fps, frames[first].shape[0])
    def official(f, point):
        matches = {k for k,p in stripes if abs(f-k)<=fps*.6 and np.linalg.norm(point-p)<1.25}
        return len(matches)>=2
    return {f:[d for d,p in pairs if not official(f,p)] for f,pairs in candidates.items()}


def _observations(frame, image, detections, registration, prepared=None):
    if not detections:
        return []
    field = registration.to_field(frame, [d.bottom_center for d in detections])
    result = []
    colors = prepared.get(frame, {}).get("colors", {}) if prepared else {}
    for d, xy in zip(detections, field):
        if not np.isfinite(xy).all() or d.height < 8 or d.width < 4:
            continue
        box = (d.x1, d.y1, d.x2, d.y2)
        color = colors[box] if box in colors else kit_color(image, d)
        result.append((np.asarray(xy), box, color, d.score))
    return result


def _recover_gaps(tracked, observations, ids, teams, centers, fps, width=None):
    """A later detection can disambiguate a short gap. Never insert a prediction."""
    anchors = {pid: [f for f in sorted(tracked) if pid in tracked[f]] for pid in ids}
    points = {f: {b:xy for xy,b,_,_ in rows} for f,rows in observations.items()}
    def edge_return(pid, team, frame, at, seen, available):
        # One extra observation on re-entry during a pan. The track must
        # already have been reacquired without this weak detection.
        lo,hi = seen[at-1],seen[at]
        if (not width or hi-lo > 3*fps or hi-frame > .12*fps or at+1 >= len(seen)
                or seen[at+1]-hi > .12*fps or len(centers) != 2):
            return []
        later = seen[at+1]
        before, after = tracked[lo][pid], tracked[hi][pid]
        if before[0] > 2 and before[2] < width-2:
            return []
        support = [next((score for _,b,_,score in observations.get(k, ()) if b == tracked[k][pid]), 0.)
                   for k in (lo,hi,later)]
        if support[0] < .4 or support[1] < .25 or support[2] < .5:
            return []
        a,b,c = (points[k][tracked[k][pid]] for k in (lo,hi,later))
        if np.linalg.norm(c-b) > 1.25:
            return []
        rival = next(value for label,value in centers.items() if label != team)
        if rival is None or centers[team] is None:
            return []
        found = []
        for xy,box,color,score in available:
            if color is None or not .05 <= score < .4:
                continue
            h = box[3]-box[1]
            if h < 48 or box[1] < 2 or not .78*h < after[3]-after[1] < 1.25*h:
                continue
            if not ((before[0] <= 2 and box[0] < .25*h and box[2] < after[0]) or
                    (before[2] >= width-2 and box[2] > width-.25*h and box[0] > after[2])):
                continue
            if any(min(box[2],r)>max(box[0],x) and min(box[3],base)>max(box[1],y)
                   for x,y,r,base in tracked[frame].values()):
                continue
            if np.linalg.norm(color-centers[team])+30 > np.linalg.norm(color-rival):
                continue
            distance = np.linalg.norm(xy-b)
            if (distance < .75 and np.linalg.norm(xy-a) <= 1+11*(frame-lo)/fps
                    and np.linalg.norm(xy - (b+(b-c)*(hi-frame)/(later-hi))) < .75):
                found.append((distance,pid,box))
        return found if len(found) == 1 else []

    count=0
    for frame, rows in observations.items():
        available=[row for row in rows if row[1] not in tracked[frame].values()]
        if not available:
            continue
        offers = []
        for pid,team in zip(ids,teams):
            if pid in tracked[frame] or team not in centers:
                continue
            frames=anchors[pid]
            at=bisect_left(frames,frame)
            if at==0 or at>=len(frames):
                continue
            lo,hi=frames[at-1],frames[at]
            if hi-lo>fps*1.25:
                offers.extend(edge_return(pid,team,frame,at,frames,available))
                continue
            a,b=points[lo][tracked[lo][pid]],points[hi][tracked[hi][pid]]
            if np.linalg.norm(b-a)>1+11*(hi-lo)/fps:
                continue
            ratio = (frame-lo)/(hi-lo)
            projected = a+(b-a)*ratio
            expected = (1-ratio)*np.asarray(tracked[lo][pid]) + ratio*np.asarray(tracked[hi][pid])
            scale = max(24., expected[3]-expected[1])
            for xy,box,color,score in available:
                distance = np.linalg.norm(xy-projected)
                # Even a low-score box can resolve one short gap when two
                # earlier and later sightings agree in both field and pixel
                # coordinates. It never updates forward identity or velocity.
                if hi-lo <= .42*fps and box[1] > 2:
                    dx = .5*(box[0]+box[2]-expected[0]-expected[2])
                    dy = box[1]-expected[1]
                    top = np.hypot(dx,dy)/scale
                    size = (box[3]-box[1])/scale
                    if distance < 1.2 and top < .20 and .65 < size < 1.45 and score >= .05:
                        offers.append((distance+top,pid,box))
                        continue
                if color is None or score<.4:
                    continue
                own=np.linalg.norm(centers[team]-color)
                # A track leaving and re-entering at the same image edge
                # can be off camera longer. Require a close field match.
                edge = width and any(
                    (box[0] <= 2 and ref[0] <= 2) or (box[2] >= width-2 and ref[2] >= width-2)
                    for ref in (tracked[lo][pid],tracked[hi][pid]))
                edge_match = edge and distance < .8
                if hi-lo > fps*.95 and not edge_match:
                    continue
                margin = -10 if edge_match else 12
                if any(np.linalg.norm(c-color)<own+margin for t,c in centers.items() if t!=team):
                    continue
                if distance<1.6:
                    offers.append((distance+.003*own,pid,box))
        for error,pid,box in offers:
            if any(e<error+.35 and (p==pid or b==box) and (p,b)!=(pid,box) for e,p,b in offers):
                continue
            tracked[frame][pid]=box
            count+=1
    return count


def _repair_detours(tracked, observations, ids, fps, anchor):
    """Check for a short mistaken handoff between two tracks at an occlusion."""
    samples = sorted(f for f in tracked if f >= anchor)
    rows = {f: {box: (xy, score) for xy, box, _, score in obs} for f, obs in observations.items()}
    def sight(f, pid):
        return rows[f][tracked[f][pid]]
    repaired = 0
    for pid in ids:
        for n, lo in enumerate(samples[:-2]):
            nxt = samples[n+1]
            if pid not in tracked[lo] or pid not in tracked[nxt]:
                continue
            a, score = sight(lo, pid)
            # A sudden jump onto a merged or overlapping body precedes
            # the identity disappearing for at least two samples.
            if score < .60 or np.linalg.norm(sight(nxt,pid)[0]-a) < 1.25 + 10*(nxt-lo)/fps:
                continue
            window = []
            for k in range(n+1,len(samples)):
                if samples[k]-lo > fps*.95:
                    break
                window.append(samples[k])
            absent = next((i for i,f in enumerate(window) if pid not in tracked[f]), None)
            if absent is None:
                continue
            # Overlapping proposals can weakly prolong the wrong assignment.
            # Bound the supported part of the excursion separately from that
            # low-score tail. The full window is still capped at 0.95 seconds.
            supported = absent
            while supported > 0 and sight(window[supported-1], pid)[1] < .30:
                supported -= 1
            if supported > 4:
                continue
            hi = next((f for f in window[absent:] if pid in tracked[f]), None)
            if hi is None:
                continue
            between = window[:window.index(hi)]
            if len(between)-absent < 2:
                continue
            b, score = sight(hi, pid)
            if score < .60 or np.linalg.norm(b-a) > 1+6*(hi-lo)/fps:
                continue
            # Another track must have vanished at the jump, then continued
            # smoothly along this player's path before separating again.
            candidates = []
            for other in tracked[lo]:
                if other in tracked[nxt] or other not in tracked[hi]:
                    continue
                chain = [f for f in between if other in tracked[f]]
                if chain and sight(chain[0], other)[1] < .30:
                    # A single weak merged box can precede a clear run.
                    # Drop that box. Never transfer it as an observation.
                    chain = chain[1:]
                if len(chain) < 3 or chain != between[-len(chain):]:
                    continue
                if np.linalg.norm(sight(hi,other)[0]-b) < 1.5:
                    continue
                def consistent(f):
                    t = (f-lo)/(hi-lo)
                    expected = (1-t)*np.asarray(tracked[lo][pid]) + t*np.asarray(tracked[hi][pid])
                    box = tracked[f][other]
                    xy, confidence = sight(f,other)
                    err = np.hypot(.5*(box[0]+box[2]-expected[0]-expected[2]),box[1]-expected[1])
                    return (confidence > .4 and err < .22*(expected[3]-expected[1])
                            and np.linalg.norm(xy - (a+t*(b-a))) < 1.)
                if all(consistent(f) for f in chain):
                    candidates.append((other,chain))
            if len(candidates) == 1:
                other,chain = candidates[0]
                for f in between:
                    tracked[f].pop(pid,None)
                    if f in chain:
                        tracked[f][pid] = tracked[f].pop(other)
                repaired += 1
    return repaired


def _late_entries(tracked, observations, frames, roster, centers, anchor, fps, capacity, bounds):
    """Admit an edge entrant only when all same-kit IDs are accounted for."""
    from .contract import RosterEntry
    from .detect import Detection
    from .auto_identity import iou
    teams = {p.team for p in roster.values()}
    if len(centers) != 2 or set(centers) != teams:
        return []
    slots = {t: capacity - sum(p.team == t for p in roster.values()) for t in teams}
    if max(slots.values()) <= 0:
        return []
    samples = sorted(f for f in observations if f > anchor)
    candidates = {}
    for f in samples:
        height = frames[f].shape[0]
        candidates[f] = []
        for xy,box,color,score in observations[f]:
            if score < .48 or color is None or not (bounds[0]+2 < xy[1] < bounds[1]-2):
                continue
            if not 0 < xy[0] < 120 or box[1] < 2 or box[3] >= height-2:
                continue
            if box in tracked[f].values() or any(iou(box,b) > .2 for b in tracked[f].values()):
                continue
            distances = sorted((np.linalg.norm(c-color),t) for t,c in centers.items())
            (own,team),(other,_) = distances
            if slots[team] <= 0 or own > 65 or own+32 > other:
                continue
            if striped_shirt(frames[f], Detection(f,*box,score)):
                continue
            candidates[f].append((team,xy,box,score))
    # A single edge fragment or weak crop is not enough to exclude a
    # returning teammate. Require concurrent evidence or a recent measured
    # position too far away to reach the image edge at football speeds.
    evidence = {pid: {} for pid in roster}
    for f in sorted(observations):
        people = {box:pid for pid,box in tracked[f].items()}
        for xy,box,_,score in observations[f]:
            if score >= .4 and box in people:
                evidence[people[box]][f] = xy

    def distinct(pid, chain, start, xy):
        seen = evidence[pid]
        if any(k in seen for k in chain):
            return True
        prior = max((k for k in seen if k < start), default=None)
        if prior is None or start-prior > 2*fps:
            return False
        return np.linalg.norm(xy-seen[prior]) > 2 + 11*(start-prior)/fps

    entries = []
    for i,f in enumerate(samples):
        width = frames[f].shape[1]
        for team,xy,box,score in candidates[f]:
            if slots[team] <= 0 or (box[0] > 2 and box[2] < width-2):
                continue
            if box in tracked[f].values():
                continue
            chain = {f: box}
            confidence = [score]
            prev,position = box,xy
            for k in samples[i+1:]:
                if (k-next(reversed(chain)))/fps > .21:
                    break
                nearby = []
                for t,point,b,s in candidates[k]:
                    if t != team or b in tracked[k].values():
                        continue
                    dx = .5*(prev[0]+prev[2]-b[0]-b[2])
                    scale = prev[3]-prev[1]
                    if (.65*scale < b[3]-b[1] < 1.45*scale and
                            np.hypot(dx,prev[1]-b[1]) < .65*scale and np.linalg.norm(position-point) < 2.5):
                        nearby.append((b,point,s))
                if len(nearby) != 1:
                    break
                prev,position,s = nearby[0]
                chain[k] = prev
                confidence.append(s)
            if len(chain) < 6 or (max(chain)-f)/fps < .55 or np.median(confidence) < .72:
                continue
            if min(prev[0],width-prev[2]) < .6*(prev[3]-prev[1]):
                continue
            # No evidence that a missing teammate and this entrant are
            # distinct? Leave the person unassigned rather than duplicate.
            if any(e.team == team and not distinct(pid, chain, f, xy)
                   for pid,e in roster.items()):
                continue
            pid = next(f"p{j:02d}" for j in range(2*capacity) if f"p{j:02d}" not in roster)
            roster[pid] = RosterEntry(pid,team)
            evidence[pid] = {k:point for k in chain for point,b,_,_ in observations[k] if b == chain[k]}
            for k,b in chain.items():
                tracked[k][pid] = b
            entries.append(dict(playerId=pid, firstSourceFrame=f, lastSourceFrame=max(chain),
                                observations=len(chain), team=team))
            slots[team] -= 1
    return entries


def _kit_band(image, box, top, bottom, own, rival):
    """A cropped runner or fallen player can have the jersey outside the usual chest band."""
    import cv2
    x, y, r, b = box
    width, height = r-x, b-y
    stripe = image[max(0,int(y+top*height)):int(y+bottom*height),
                   max(0,int(x+.25*width)):int(r-.25*width)]
    if (min(stripe.shape[:2]) < 6 or own is None or rival is None
            or len(own) < 3 or len(rival) < 3):
        return False
    axis = own[:3]-rival[:3]
    separation = float(axis @ axis)
    if separation < 40**2:
        return False
    lab = cv2.cvtColor(stripe, cv2.COLOR_BGR2LAB).astype(np.float32)
    match = (lab-rival[:3]) @ axis / separation
    return np.count_nonzero((match > .75) & (lab[:,:,1] > 115)) > .5*match.size


def _recover_overlaps(tracked, frames, observations, boxes, registration, ids, teams, centers, fps):
    """Revisit nested crops only with independent support on both sides."""
    from .auto_identity import iou
    support = {pid: [f for f in sorted(tracked) if pid in tracked[f]] for pid in ids}
    points = {f: {box:xy for xy,box,_,_ in rows} for f,rows in observations.items()}
    teams_by_id = dict(zip(ids, teams))
    scores = {f: {b: score for _, b, _, score in rows} for f, rows in observations.items()}
    count = 0
    for f, active in tracked.items():
        if not active:
            continue
        possible = []
        for pid,team in zip(ids,teams):
            if pid in active or team not in centers:
                continue
            seen = support[pid]
            i = bisect_left(seen,f)
            if i == 0 or i == len(seen):
                continue
            lo,hi = seen[i-1],seen[i]
            if hi-lo > 1.5*fps or min(f-lo,hi-f) > .12*fps:
                continue
            if (tracked[lo][pid] not in points.get(lo, {}) or
                    tracked[hi][pid] not in points.get(hi, {})):
                continue
            t = (f-lo)/(hi-lo)
            predicted = tuple((1-t)*x+t*y for x,y in zip(tracked[lo][pid],tracked[hi][pid]))
            possible.append((pid,team,lo,hi,predicted))
        if not possible:
            continue
        # Reuse the first pass for surviving crops. Only suppressed overlaps
        # need another colour read or ground-plane projection.
        taken = set(active.values())
        rows = [row for row in observations.get(f, ()) if row[1] not in taken]
        # Filter distant suppressed proposals before re-sampling pixels.
        windows = [(.5*(x+r),max(24.,b-y)) for *_,(x,y,r,b) in possible]
        unused = [d for d in boxes[f] if d.score >= .05 and d.y1 > 2 and
                  (d.x1,d.y1,d.x2,d.y2) not in taken and
                  (d.x1,d.y1,d.x2,d.y2) not in points.get(f, {}) and
                  any(abs(.5*(d.x1+d.x2)-cx) <= .15*h and .65*h < d.height < 1.4*h
                      for cx,h in windows)]
        if unused:
            rows.extend(_observations(f,frames[f],unused,registration))
        offers = []
        for pid,team,lo,hi,expected in possible:
            a,b = points[lo][tracked[lo][pid]], points[hi][tracked[hi][pid]]
            if np.linalg.norm(b-a) > 1.0 + 11*(hi-lo)/fps:
                continue
            t = (f-lo)/(hi-lo)
            projected = a+t*(b-a)
            height = max(24.,expected[3]-expected[1])
            for xy,box,color,score in rows:
                if color is None or box[1] <= 2:
                    continue
                dx = .5*(box[0]+box[2]-expected[0]-expected[2])
                if abs(dx) > .15*height:
                    continue
                top = hypot(dx,box[1]-expected[1])/height
                size = (box[3]-box[1])/height
                if not .65 < size < 1.4:
                    continue
                if top > .15 or score < .12:
                    # A secondary match cannot displace an active track. Require
                    # reliable support on both sides and actual foot agreement.
                    if (hi-lo > .35*fps or len(centers) != 2 or height < 48
                            or abs(box[3]-expected[3]) > .10*height
                            or min(scores.get(k, {}).get(tracked[k][pid], 0.) for k in (lo,hi)) < .4
                            or np.linalg.norm(xy-projected) > .75):
                        continue
                    own = centers[team]
                    rival = next(c for label,c in centers.items() if label != team)
                    if own is None or rival is None:
                        continue
                    neighbors = [p for p,r in active.items() if iou(box,r) > .04]
                    if not neighbors:
                        # An isolated head-truncated body can sample pants as
                        # its kit. Check for the jersey at the top of the crop.
                        if (score < .15 or abs(dx) > .10*height or not .65 < size < .85
                                or not .15 < (box[1]-expected[1])/height < .35
                                or not _kit_band(frames[f],box,0,.25,own,rival)):
                            continue
                    else:
                        # A nested candidate is admissible only if two same-kit
                        # trajectories cross, with both athletes independently
                        # detected on either side and distinct centres now.
                        if (len(neighbors) != 1 or top > .15 or not .85 < size < 1.15
                                or np.linalg.norm(color-own)+25 > np.linalg.norm(color-rival)):
                            continue
                        q = neighbors[0]
                        if (teams_by_id.get(q) != team or q not in tracked[lo] or q not in tracked[hi]
                                or scores.get(f, {}).get(active[q], 0.) < .4 or iou(box,active[q]) > .55
                                or any(scores.get(k, {}).get(tracked[k][q], 0.) < .25 for k in (lo,hi))):
                            continue
                        def side(left,right):
                            return (left[0]+left[2]-right[0]-right[2])*.5
                        before,after = (side(tracked[k][pid],tracked[k][q]) for k in (lo,hi))
                        delta = side(box,active[q])
                        if (before*after >= 0 or min(abs(before),abs(after)) < .25*height
                                or abs(delta) < .15*height or delta*((1-t)*before+t*after) <= 0):
                            continue
                    offers.append((top+.10*np.linalg.norm(xy-projected)+.10*(1-score),pid,box))
                    continue
                distance = np.linalg.norm(xy-projected)
                if distance >= 2.:
                    continue
                overlap,near = max((iou(b,box),b) for b in active.values())
                horizontal = abs(near[0]+near[2]-box[0]-box[2])*.5/max(near[2]-near[0],box[2]-box[0])
                vertical = abs(near[1]-box[1])/max(near[3]-near[1],box[3]-box[1])
                if overlap > .68 or (overlap > .35 and max(horizontal,vertical) < .13):
                    continue
                own = np.linalg.norm(color-centers[team])
                other = min((np.linalg.norm(color-c) for p,c in centers.items() if p!=team),default=own)
                if own > other + 60:
                    continue
                if hi-lo > .55*fps:
                    if score < .30 or distance > .6 or not .8 < size < 1.25:
                        continue
                elif top >= .1 or (distance > 1.3 and score < .2) or (own > other and score < .30):
                    continue
                offers.append((top+.10*distance+.10*(1-score),pid,box))
        for error,pid,box in offers:
            if any(e < error+.05 and (p==pid or iou(b,box)>.5) and (p,b)!=(pid,box) for e,p,b in offers):
                continue
            active[pid]=box
            count+=1
    return count


def _separate_crossings(tracked, frames, boxes, registration, teams, centers, fps):
    """Separate two opponents inside one tall detection using actual sub-boxes.

    A merged box puts the rear player's feet on the near player's yard line.
    Require distinct kits, agreeing positions on both sides of the crossing,
    and a unique pair of detector proposals. Never synthesize either box.
    """
    from .auto_identity import iou

    if len(centers) != 2:
        return []
    samples = sorted(tracked)
    strong = {}
    for f in samples:
        scores = {(d.x1, d.y1, d.x2, d.y2): d.score for d in boxes[f]}
        strong[f] = {pid: b for pid, b in tracked[f].items() if scores.get(b, 0) >= .4}
    evidence = []
    for i, f in enumerate(samples):
        active = tracked[f]
        if not active:
            continue
        unused = [d for d in boxes[f] if d.score >= .1 and
                  (d.x1, d.y1, d.x2, d.y2) not in active.values()]
        if len(unused) < 2:
            continue
        for pid, merged in list(active.items()):
            team = teams[pid]
            if team not in centers:
                continue
            x, y, right, bottom = merged
            h = bottom - y
            # Two offset torsos sharing a silhouette, each with its own feet.
            inside = [d for d in unused if .48*h < d.height < .82*h and
                      x - .1*h < d.x1 and d.x2 < right + .1*h]
            upper = [d for d in inside if abs(d.y1-y) < .06*h]
            lower = [d for d in inside if abs(d.y2-bottom) < .06*h and d.score >= .2]
            if len(upper) != 1 or len(lower) != 1 or lower[0].y1-upper[0].y1 < .22*h:
                continue
            rows = _observations(f, frames[f], [upper[0], lower[0]], registration)
            if len(rows) != 2 or any(r[2] is None for r in rows):
                continue
            (a, rear, top_color, _), (b, front, low_color, _) = rows
            other = next(t for t in centers if t != team)
            def margin(color):
                return np.linalg.norm(color-centers[other]) - np.linalg.norm(color-centers[team])
            if margin(top_color) < 25 or margin(low_color) > -25 or iou(rear, front) > .53:
                continue
            if any(max(iou(rear, c), iou(front, c)) > .4 for k, c in active.items() if k != pid):
                continue

            def reference(order):
                for k in order:
                    if abs(k-f) > .8*fps:
                        break
                    if pid not in strong[k]:
                        continue
                    parent = strong[k][pid]
                    if parent[3]-parent[1] > .92*h:
                        continue
                    rivals = [q for q, box in strong[k].items() if teams[q] == other and
                              q not in active and iou(parent, box) < .45]
                    if rivals:
                        return k, rivals
                return None, ()
            left, before = reference(reversed(samples[:i]))
            right_frame, after = reference(samples[i+1:])
            if not before or not after or right_frame-left > 1.2*fps:
                continue
            def supported(key, point):
                def ground(k):
                    l, _, r, base = strong[k][key]
                    return np.asarray(registration.to_field(k, [((l+r)*.5, base)])[0])
                start, end = ground(left), ground(right_frame)
                fraction = (f-left)/(right_frame-left)
                return (np.linalg.norm(start-end) <= 1+11*(right_frame-left)/fps and
                        np.linalg.norm(point - (start + fraction*(end-start))) < 1.15)
            matches = [q for q in before if q in after and supported(q, b)]
            if len(matches) != 1 or not supported(pid, a):
                continue
            rival = matches[0]
            active[pid], active[rival] = rear, front
            evidence.append(dict(frame=f, rear=pid, front=rival, before=left, after=right_frame))
            break
    return evidence


def _split_teammates(tracked, frames, boxes, teams, centers, fps, anchor):
    """Resolve a same-kit crossing when both individual detections return.

    The detector sometimes returns a box around the pair plus one candidate
    per player. A forward track can own both the combined crop and the wrong
    half of it. Use independent sightings on both sides to order the two
    individual detections. A lone merged crop is never shared or split.
    """
    from .auto_identity import iou
    if len(centers) != 2:
        return []
    samples = sorted(tracked)
    strong = {}
    for f in samples:
        scores = {(d.x1,d.y1,d.x2,d.y2):d.score for d in boxes[f]}
        strong[f] = {pid: box for pid,box in tracked[f].items() if scores.get(box,0) >= .45}

    def middle(box):
        return (box[0]+box[2])*.5

    def support(i, step, p, q):
        for j in range(i+step, len(samples) if step>0 else -1, step):
            other = samples[j]
            if abs(other-samples[i]) > .48*fps:
                break
            people = strong[other]
            if p in people and q in people and iou(people[p], people[q]) < .3:
                return other
        return None

    resolved = []
    for i,f in enumerate(samples):
        people = tracked[f]
        if f == anchor or i == 0 or i+1 == len(samples):
            continue
        candidates = {(d.x1,d.y1,d.x2,d.y2):d for d in boxes[f] if d.score >= .32}
        if not candidates.keys() - set(people.values()):
            continue
        for p,outer in list(people.items()):
            x,y,r,b = outer
            h = b-y
            team = teams[p]
            if team not in centers or h < 45 or r-x < .62*h:
                continue
            def inside(box):
                return (abs(box[1]-y) < .09*h and abs(box[3]-b) < .14*h
                        and x-.06*h <= box[0] and box[2] <= r+.06*h
                        and .25*h < box[2]-box[0] < .76*(r-x))
            nested = [pid for pid,box in people.items() if pid != p and teams[pid] == team
                      and box in candidates and inside(box) and iou(outer, box) > .33]
            if len(nested) != 1:
                continue
            q = nested[0]
            sub = people[q]
            unused = [box for box in candidates if box not in people.values() and inside(box)
                      and iou(box,sub) < .35 and abs(middle(sub)-middle(box)) > .24*h]
            if len(unused) != 1:
                continue
            alt = unused[0]
            if any(max(iou(sub, box), iou(alt, box)) > .35 for pid,box in people.items() if pid not in (p,q)):
                continue
            left, right = support(i,-1,p,q), support(i,1,p,q)
            if left is None or right is None or right-left > .64*fps:
                continue
            a,before = strong[left][p],strong[left][q]
            c,after = strong[right][p],strong[right][q]
            if (middle(a)-middle(before))*(middle(c)-middle(after)) >= 0:
                continue
            if any(not .72*h < rect[3]-rect[1] < 1.35*h for rect in (a,before,c,after)):
                continue
            alpha = (f-left)/(right-left)
            u = middle(a)*(1-alpha) + middle(c)*alpha
            v = middle(before)*(1-alpha) + middle(after)*alpha
            if abs(u-v) < .12*h:
                continue
            one,two = (sub,alt) if (u-v)*(middle(sub)-middle(alt)) > 0 else (alt,sub)
            error = abs(middle(one)-u)+abs(middle(two)-v)
            old = abs(middle(outer)-u)+abs(middle(sub)-v)
            if error > .25*h or old-error < .14*h:
                continue
            other = next(value for name,value in centers.items() if name != team)
            colors = [kit_color(frames[f], candidates[box]) for box in (one,two)]
            if any(col is None or np.linalg.norm(col-centers[team])+18 > np.linalg.norm(col-other)
                   for col in colors):
                continue
            people[p],people[q] = one,two
            resolved.append(dict(frame=f, players=[p,q], before=left, after=right))
            break
    return resolved


def _pair_bridge(frames, tracked, ticks, ids):
    """Require independent forward and reverse head trajectories across a merger.

    Image points can only reject or confirm a permutation of existing boxes.
    They never create detections or ground positions.
    """
    import cv2
    start, end = ticks[0], ticks[-1]
    boxes = np.array([tracked[f][p] for f in (start, end) for p in ids],
                     np.float32).reshape(2, 2, 4)
    sizes = boxes[:, :, 2:] - boxes[:, :, :2]
    heights = sizes[:, :, 1]
    if heights.min() < 60 or sizes[:, :, 0].min() < 30 or heights.max() > 2*heights.min():
        return
    h = float(np.median(heights))
    lo = np.maximum(0, np.floor(boxes[:, :, :2].min(axis=(0, 1)) - .3*h)).astype(int)
    right, bottom = np.ceil(boxes[:, :, 2:].max(axis=(0, 1)) + .3*h).astype(int)
    bottom = round(bottom - heights.min()*.55)
    left, top = lo
    if (right-left)*(bottom-top) > 500_000 or end-start > 64:
        return
    # Only consider short, fully resident shots. Do not seek a lazy decoder.
    frames = getattr(frames, "cache", frames)
    if any(f not in frames for f in range(start, end+1)):
        return
    rows, cols = frames[start].shape[:2]
    if not (0 <= left < right <= cols and 0 <= top < bottom <= rows):
        return
    images = [cv2.cvtColor(frames[f][top:bottom, left:right], cv2.COLOR_BGR2GRAY)
              for f in range(start, end+1)]
    offsets = boxes[:, :, :2] - lo.astype(np.float32)
    grid = np.array([[x,y] for x in np.linspace(.22,.78,8) for y in np.linspace(.04,.34,4)],
                    np.float32)
    w = 2*(round(h*.1)//2) + 1
    paths = []
    support = []
    for k, seq in enumerate((images, images[::-1])):
        xy = (grid*sizes[k,:,None,:]+offsets[k,:,None,:]).reshape(-1,2)
        valid = np.ones(len(xy), bool)
        route = [xy]
        for a, b in zip(seq, seq[1:]):
            new, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, xy, None, winSize=(w,w), maxLevel=2)
            back, rev, _ = cv2.calcOpticalFlowPyrLK(b, a, new, None, winSize=(w,w), maxLevel=2)
            valid &= (ok[:,0]==1) & (rev[:,0]==1) & (np.linalg.norm(xy-back, axis=1)<h*.018)
            if valid.sum() < 10:
                return
            xy = new
            route.append(xy)
        rel = (xy-offsets[1-k,:,None,:])/sizes[1-k,:,None,:]
        inside = (rel[:,:,0]>.1) & (rel[:,:,0]<.9) & (rel[:,:,1]>0) & (rel[:,:,1]<.5)
        exclusive = inside & valid & ~inside[::-1]
        votes = exclusive.reshape(2,2,-1).sum(axis=2)
        for i in range(2):
            if votes[i,1-i] < max(5, 3*votes[i,i]):
                return
        support.append(votes.tolist())
        # The medians use only seeds tracked all the way to the opposite endpoint.
        paths.append(np.stack([np.median(np.asarray(route)[::1-2*k, exclusive[i]],axis=1)
                               for i in ([1,0] if k == 0 else [0,1])]) + lo)
    if np.linalg.norm(paths[0]-paths[1],axis=2).max() > h*.15:
        return
    # Keep the original single detection during ambiguous overlap. Move
    # the seam earlier only where it excludes the original owner's head.
    seam = ticks[-2]
    for f in reversed(ticks[2:-2]):
        x, y, r, base = tracked[f][ids[1]]
        both = [path[:,f-start] for path in paths]
        if not all(x < new[0] < r and y < new[1] < y+.5*(base-y)
                   and (old[0] < x-h*.1 or old[0] > r+h*.1 or old[1] < y-h*.1)
                   for new, old in both):
            break
        seam = f
    return dict(players=list(ids), first=start, last=end, seam=seam, votes=support)


def _merged_teammates(tracked, frames, roster, anchor, fps):
    """Recheck a sustained same-team two-to-one-to-two observation."""
    def close(a, b):
        x,y,u,v = a
        l,t,r,s = b
        return (max(x,l)-min(u,r) < min(v-y,s-t)*.32 and abs(y-t)<max(v-y,s-t)*.56)

    ticks = sorted(tracked)
    candidates = []
    for p in roster:
        if roster[p].team not in ("teamA", "teamB"):
            continue
        last = None
        for i, f in enumerate(ticks):
            if p not in tracked[f]:
                continue
            j, last = last, i
            if (j is None or j<4 or ticks[j]<anchor or i+4>=len(ticks)
                    or not .35*fps<=f-ticks[j]<=1.5*fps or i-j<3):
                continue
            if any(p not in tracked[k] for k in ticks[j-4:j]+ticks[i+1:i+5]):
                continue
            for q in tracked[f]:
                if p==q or roster[p].team!=roster[q].team or q not in tracked[ticks[j]]:
                    continue
                if not all(close(tracked[k][p],tracked[k][q]) for k in (ticks[j],f)):
                    continue
                if all(q in tracked[k] for k in ticks[j-4:i+5]):
                    candidates.append((ticks[j-1:i+2],(p,q)))
    # Multiple mergers can involve a third teammate. Abstain rather than
    # applying an order-dependent permutation.
    if len(candidates) != 1:
        return
    window, pair = candidates[0]
    evidence = _pair_bridge(frames, tracked, window, pair)
    if evidence:
        p, q = pair
        remap = {p:q, q:p}
        for f in ticks:
            if f >= evidence["seam"]:
                tracked[f] = {remap.get(pid,pid):box for pid,box in tracked[f].items()}
    return evidence


def _kit_continuity(frames, samples, start, end, origin, target, own, rival):
    """Check a connected patch of the same kit throughout a short contact."""
    import cv2
    axis = own[:3] - rival[:3]
    separation = float(axis @ axis)
    if separation < 40**2:
        return False
    previous = None
    for f in samples:
        t = (f-start)/(end-start)
        x,y,r,b = np.rint((1-t)*np.asarray(origin) + t*np.asarray(target)).astype(int)
        patch = frames[f][max(0,y):b,max(0,x):r]
        if min(patch.shape[:2]) < 20:
            return False
        lab = cv2.cvtColor(patch,cv2.COLOR_BGR2LAB).astype(np.float32)
        # Project onto the measured kit axis, excluding green field
        # pixels. The search window itself never becomes a detection.
        match = (lab-rival[:3]) @ axis / separation
        mask = np.uint8((match > .75) & (lab[:,:,1] > 115))
        joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5,5),np.uint8))
        n, _, stats, centers = cv2.connectedComponentsWithStats(joined)
        if n < 2:
            return False
        j = 1+np.argmax(stats[1:,-1])
        relative = centers[j] / [patch.shape[1],patch.shape[0]]
        if stats[j,-1] < .17*mask.size or np.max(abs(relative-.5)) > .33:
            return False
        if previous is not None and np.linalg.norm(relative-previous) > .38:
            return False
        previous = relative
    return True


def _bracketed(tracked, samples, pair, origin, target):
    """Both opponents must still overlap the search window on opposite sides."""
    from .auto_identity import iou
    for f in samples:
        people = tracked[f]
        if any(p not in people for p in pair):
            return False
        t = (f-samples[0])/(samples[-1]-samples[0])
        window = tuple(a+t*(b-a) for a,b in zip(origin, target))
        cx2 = window[0]+window[2]
        sides = [people[p][0]+people[p][2]-cx2 for p in pair]
        if sides[0]*sides[1] >= 0 or any(iou(window,people[p]) < .015 for p in pair):
            return False
    return True


def _recover_contact(tracked, frames, boxes, roster, centers, anchor, fps):
    """Recover a distinct torso inside a pile. Never publish an estimated box."""
    from .auto_identity import iou
    if len(centers) != 2:
        return []
    samples = sorted(f for f in tracked if f >= anchor)
    seen = {}
    recovered = []
    for i,f in enumerate(samples):
        people = tracked[f]
        missing = [pid for pid in seen if pid not in people and f-samples[seen[pid]] <= fps]
        # Snapshot the original hits only. A low-confidence recovery
        # cannot become an anchor for more weak crops.
        seen.update({pid:i for pid in people})
        if len(people)<2 or not missing:
            continue
        origins = [(p, tracked[samples[seen[p]]][p]) for p in missing]
        offers = []
        for d in boxes[f]:
            if not .05 <= d.score < .12 or d.height < .08*frames[f].shape[0]:
                continue
            box = (d.x1,d.y1,d.x2,d.y2)
            if not .5 < d.width/d.height < 1.5 or box in people.values():
                continue
            cx,cy = d.center
            # A distant, unmatched crop cannot be in contact here. Apply
            # the same displacement gate before computing any colour.
            nearby = [p for p,(x,y,r,b) in origins if hypot(cx-.5*(x+r),cy-.5*(y+b)) <= b-y]
            if not nearby:
                continue
            overlap = [(iou(box,b),p) for p,b in people.items()]
            if not .12 < max(overlap)[0] <= .65:
                continue
            color = kit_color(frames[f],d)
            if color is None:
                continue
            for pid in nearby:
                team = roster[pid].team
                if team not in centers:
                    continue
                own,rival = centers[team],next(c for k,c in centers.items() if k!=team)
                if own is None or rival is None:
                    continue
                mixed = np.linalg.norm(own-color)+15 > np.linalg.norm(rival-color)
                # Require a visible opponent at contact and no plausible
                # competing teammate. A weak crop alone is insufficient.
                opponents = [people[p] for v,p in overlap if v>.12 and roster[p].team!=team]
                if not opponents:
                    continue
                if d.width < d.height and not any(b[2]-b[0] >= b[3]-b[1] for b in opponents):
                    continue
                if any(v>.15 and roster[p].team==team for v,p in overlap):
                    continue
                start = samples[seen[pid]]
                origin = tracked[start][pid]
                if i-seen[pid] == 1:
                    # The final clear crop often lasts just one more sample
                    # as two opponents close. Require both bodies, a strong
                    # prior detection and a tight match to the same torso.
                    if (f-start > .14*fps or len([p for v,p in overlap if v > .06 and
                            roster[p].team != team]) < 2 or iou(origin,box) < .43 or
                            not any(prior.score >= .24 and
                                    (prior.x1,prior.y1,prior.x2,prior.y2) == origin
                                    for prior in boxes[start])):
                        continue
                scale = origin[3]-origin[1]
                if mixed:
                    # In a pile two defenders may occupy the upper half. Accept
                    # a lower jersey only between the same two opponents along
                    # the whole interval, with a supported prior detection and
                    # the unbroken kit check below. Never fabricate a gap box.
                    if (i-seen[pid] < 3 or len(opponents) != 2 or not .5*scale < d.height < 2*scale
                            or not any(prior.score >= .3 and
                                       (prior.x1,prior.y1,prior.x2,prior.y2) == origin
                                       for prior in boxes[start])):
                        continue
                    pair = [p for v,p in overlap if v>.12 and roster[p].team != team]
                    if (not _bracketed(tracked, samples[seen[pid]:i+1], pair, origin, box)
                            or not _kit_band(frames[f],box,.45,.8,own,rival)):
                        continue
                elif not .5*scale < d.height < 1.7*scale:
                    continue
                if _kit_continuity(frames, samples[seen[pid]:i+1], start, f, origin, box, own, rival):
                    offers.append((pid,box,d.score))
        for pid,box,score in offers:
            if sum(p==pid or iou(b,box)>.4 for p,b,_ in offers) == 1:
                people[pid] = box
                recovered.append(dict(playerId=pid,frame=f,detectorScore=round(float(score),4),
                                      start=samples[seen[pid]]))
    return recovered


def _contact_paths(tracked, frames, roster, centers, registration, fps):
    """Use a distinct visible jersey to guide a replay gap between two crops.

    A body on the ground can move sideways while both players share one
    detection. A connected uniform patch is neither a person detection nor
    a foot. Keep its bounded displacements separate from sourceBoxes and the
    sparse observations. Reject the whole interval on any ambiguous sample.
    """
    from .auto_identity import iou
    if len(centers) != 2:
        return []
    times = sorted(tracked)
    paths = []
    for pid, entry in roster.items():
        team = entry.team
        if team not in centers:
            continue
        rival = next(k for k in centers if k != team)
        own, other = centers[team][:3], centers[rival][:3]
        axis = own - other
        separation = float(axis @ axis)
        if separation < 40**2:
            continue
        sightings = [j for j,f in enumerate(times) if pid in tracked[f]]
        for a,b in zip(sightings, sightings[1:]):
            lo, hi = times[a], times[b]
            if b-a < 4 or not .4*fps <= hi-lo <= 2*fps:
                continue
            if not all(any(roster[q].team == rival and iou(tracked[f][pid], rect) > .05
                           for q,rect in tracked[f].items()) for f in (lo,hi)):
                continue
            start, end = np.asarray(tracked[lo][pid]), np.asarray(tracked[hi][pid])
            if any(r-x < .5*(base-y) or base-y < frames[f].shape[0]*.075
                   for f,(x,y,r,base) in ((lo,start),(hi,end))):
                continue
            # A running route crossing a defender is not a sustained pile.
            # Reject register jumps and fast exits before examining the crop.
            ground = [np.asarray(registration.to_field(f,[((x+r)*.5,base)])[0])
                      for f,(x,_,r,base) in ((lo,start),(hi,end))]
            if (not np.isfinite(ground).all() or
                    np.linalg.norm(ground[1]-ground[0]) > min(4.,4.5*(hi-lo)/fps)):
                continue
            points = []
            previous = None
            for f in times[a:b+1]:
                t = (f-lo)/(hi-lo)
                expected = (1-t)*start + t*end
                nearby = {roster[q].team for q,rect in tracked[f].items()
                          if q != pid and iou(expected,rect) > .035}
                if nearby != {rival}:
                    break
                patch = _contact_patch(frames[f], expected, other, axis, separation)
                if patch is None or (previous is not None and np.linalg.norm(previous-patch) > .33):
                    break
                previous = patch
                x,y,r,base = expected
                # The detector box gives scale. Only use relative patch motion
                # and remove any offset present at the measured endpoints.
                foot = np.array([(x+r)*.5,base])
                guide = foot + patch * [r-x, base-y]
                position = np.asarray(registration.to_field(f,[guide])[0])
                if not np.isfinite(position).all():
                    break
                points.append(position)
            if len(points) != b-a+1:
                continue
            delta = []
            for f,point in zip(times[a+1:b],points[1:-1]):
                t = (f-lo)/(hi-lo)
                change = point - ((1-t)*points[0] + t*points[-1])
                size = float(np.linalg.norm(change))
                if size > 3.:
                    break
                # Silhouette motion is less reliable than a fresh detection.
                # Limit the field-space correction to 0.6 yards.
                dx,dy = change * min(.40,.60/max(.01,size))
                delta.append([f,round(float(dx),3),round(float(dy),3)])
            if len(delta) == b-a-1:
                paths.append(dict(playerId=pid, start=lo, stop=hi, offsets=delta))
    return paths


def _contact_patch(image, expected, other, axis, separation):
    import cv2
    x,y,r,b = expected
    w,h = r-x,b-y
    left,top,right,bottom = np.rint([x-.22*w, y-.2*h, r+.22*w, b+.24*h]).astype(int)
    if min(left,top)<0 or right>image.shape[1] or bottom>image.shape[0] or min(w,h)<20:
        return None
    lab = cv2.cvtColor(image[top:bottom,left:right],cv2.COLOR_BGR2LAB).astype(np.float32)
    mask = np.uint8((((lab-other) @ axis)/separation > .75) & (lab[:,:,1] > 115))
    kernel = np.ones((7,7),np.uint8)
    joined = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,kernel)
    n, _, stats, centers = cv2.connectedComponentsWithStats(joined)
    if n < 2:
        return None
    rank = 1 + np.argsort(stats[1:,-1])[::-1]
    count = stats[rank[0],-1]
    if count < .19*w*h or count > .98*w*h or (n > 2 and stats[rank[1],-1] > .38*count):
        return None
    cx,cy = centers[rank[0]]
    offset = np.array([(left+cx-(x+r)*.5)/w, (top+cy-(y+b)*.5)/h])
    return offset if max(abs(offset)) < .46 else None


def _prepared_flow(frames, previous, current, rects, prepared, seen=None, pyramid=None, eligible=None):
    """Use exact feature motion for matching crops. Propagate missed boxes live."""
    cached = prepared.get(previous, {}).get("motion", {}).get(current, {})
    if not cached:
        return _flow_boxes(frames, previous, current, rects)
    # Restrict the lower-resolution search to missing tracks on the
    # Windows CUDA profile. It can change re-entry decisions on Metal.
    groups = (False,) if seen is None else (False, True)
    cached = dict(cached)
    for dormant in groups:
        missing = [box for j, box in enumerate(rects)
                   if (eligible is None or eligible[j]) and tuple(box) not in cached
                   and (seen is None or (seen[j] != previous) == dormant)]
        if missing:
            options = {"pyramid": pyramid} if pyramid is not None else {}
            if dormant:
                options["coarse"] = True
            moved = _flow_boxes(frames, previous, current, missing, **options)
            cached.update(zip(map(tuple, missing), moved))
    return [cached.get(tuple(box), box) for box in rects]


def _assignment_cost(flow, obs, dt, travel, distances, velocity, colors, teams, centers, image_height):
    """Apply reach, shape, appearance and gap gates across the full assignment."""
    n, m = len(flow), len(obs)
    src = np.asarray(flow, dtype=float)
    dst = np.asarray([row[1] for row in obs], dtype=float)
    scores = np.asarray([row[3] for row in obs], dtype=float)
    gap = np.abs(dt[:, None])
    scale = np.maximum(24., src[:,3:4]-src[:,1:2])
    height = dst[:,3]-dst[:,1]
    use = ((gap <= 3.) & (travel <= 3.5+13*gap) & (distances <= np.minimum(9.,3.5+10*gap))
           & (scores >= .10) & (height >= .36*scale) & (height <= 2.8*scale))
    use &= ~((gap > 1.15) & (dst[:,2]-dst[:,0] > 1.35*height))
    use &= ~((gap > .35) & (scores < .4) & (dst[:,1] < 2) & (height < .04*image_height))
    use &= ~((gap > .15) & (gap < .35) & (travel > 2.) & (distances > 2.)
             & (np.linalg.norm(velocity,axis=1)[:,None] < 3.))

    # Cache team-to-crop distances across all athletes wearing the same kit.
    appearance = np.full((n,m),.4)
    has_kit = np.zeros((n,m),bool)
    columns = [j for j,row in enumerate(obs) if row[2] is not None]
    if centers and columns:
        samples = np.stack([obs[j][2] for j in columns])
        errors = {t:np.linalg.norm(samples-c,axis=1) for t,c in centers.items()}
        for team, own in errors.items():
            others = [v for t,v in errors.items() if t != team]
            other = np.minimum.reduce(others) if others else own
            rows = [i for i,t in enumerate(teams) if t==team]
            key = np.ix_(rows,columns)
            has_kit[key] = True
            diff = own-other
            use[key] &= (diff <= np.where(gap[rows] > .24,35,60))
            use[key] &= (gap[rows] <= 1.15) | ((own+20 <= other) & (own <= 85))
            appearance[key] = np.minimum(.8,own/145)+np.clip(diff/65,0,1.2)
        rows = [i for i,c in enumerate(colors) if c is not None and teams[i] in centers]
        if rows:
            origin = np.stack([colors[i] for i in rows])
            appearance[np.ix_(rows,columns)] += np.minimum(.38,np.linalg.norm(
                origin[:,None,:]-samples[None,:,:],axis=2)/280)
    use &= has_kit | (gap <= 1.15)

    dx = (src[:,0:1]+src[:,2:3]-dst[:,0]-dst[:,2])*.5
    dy = (src[:,1:2]+src[:,3:4]-dst[:,1]-dst[:,3])*.5
    pixel = np.hypot(dx,dy)/scale
    field = distances/(1+np.minimum(2.,gap)*2.2)
    motion = np.minimum(3.25*pixel/(1+gap), .42+.77*field)
    top = np.hypot(dx,.7*(src[:,1:2]-dst[:,1]))/scale
    motion = np.minimum(motion+.5,.72*motion+np.minimum(1.,2.2*top/(1+gap)))
    shape = np.minimum(.65,np.abs(np.log(np.maximum(height,1.e-6)/scale))*.75)
    total = (motion+.32*field+.58*appearance+shape+.4*(1-scores)
             +np.clip((gap-.11)*1.25,0.,.80))
    cost = np.full((n,m+n),1e4)
    cost[:,:m] = np.where(use,total,1e4)
    live = np.flatnonzero(gap[:,0] <= 3.)
    cost[live, m+live] = np.where(gap[live,0] <= .24,4.,3.7)
    return cost


def associate(frames, boxes, registration, roster, anchor, fps, log, *, capacity=None, bounds=None, prepared=None):
    """Optionally extend an incomplete roster with verified edge entrants."""
    ids = list(roster)
    seeds = _observations(anchor, frames[anchor], boxes[anchor], registration, prepared)
    if len(seeds) != len(ids):
        raise ValueError("formation contains a player without a usable field point")
    tracked = {anchor: {pid: seed[1] for pid, seed in zip(ids, seeds)}}
    observations = {anchor: seeds}
    colors = [s[2] for s in seeds]
    teams = [roster[pid].team for pid in ids]
    centers = {}
    for team in set(teams):
        samples = [color for t, color in zip(teams, colors) if t == team and color is not None]
        if samples:
            centers[team] = np.median(samples, axis=0)
    coarse_search = os.name == "nt" and os.getenv("HINDSIGHT_CUDA") == "1"
    audit = dict(matches=0, reacquired=0, rejectedAmbiguous=0)
    # Track outwards from the formation, so pre-snap motion never depends on
    # post-snap identities. Any distinct edge entrants are checked later.
    for order in ([f for f in sorted(boxes) if f > anchor],
                  [f for f in sorted(boxes, reverse=True) if f < anchor]):
        previous = anchor
        pyramid = {}
        positions = np.array([seed[0] for seed in seeds], float)
        velocity = np.zeros_like(positions)
        seen = np.full(len(ids), anchor)
        rects = [s[1] for s in seeds]
        for f in order:
            tracked[f] = {}
            if len(tracked) % 12 == 0:
                log(f"    player association: {len(tracked)}/{len(boxes)} samples")
            obs = _observations(f, frames[f], deduplicate(boxes[f]), registration, prepared)
            observations[f] = obs
            if not obs:
                continue
            # The same three-second gate below rules out any later match.
            dt = (f - seen)/fps
            flow = (_prepared_flow(frames, previous, f, rects, prepared, seen if coarse_search else None, pyramid, np.abs(dt) <= 3.)
                    if prepared else _flow_boxes(frames, previous, f, rects))
            xy = np.array([item[0] for item in obs])
            # Players disappear behind blockers while changing direction.
            # Limit stale momentum there. Allow a longer forecast for a
            # runner leaving or re-entering at the horizontal image edge.
            ahead = positions + velocity*np.clip(dt[:, None], -1., 1.)
            predicted = positions + velocity*np.clip(dt[:, None], -.45, .45)
            distances = np.linalg.norm(predicted[:,None] - xy[None,:], axis=2)
            width = frames[f].shape[1]
            for j, (_, box, _, _) in enumerate(obs):
                if box[0] < 2 or box[2] >= width - 2:
                    distances[:,j] = np.linalg.norm(ahead - xy[j],axis=1)
            travel = np.linalg.norm(positions[:,None] - xy[None,:], axis=2)
            m = len(obs)
            cost = _assignment_cost(flow, obs, dt, travel, distances, velocity,
                                    colors, teams, centers, frames[f].shape[0])
            rows, cols = linear_sum_assignment(cost)
            # A nearby player who already has a clearly better assignment
            # does not make a returning track ambiguous. Test both competing
            # identities and competing bodies against their assigned costs.
            best = cost[rows, cols]
            assigned_cost = np.full(m + len(ids), 1e4)
            assigned_cost[cols] = best
            for i,j in zip(rows,cols):
                if j >= m or cost[i,j] >= cost[i,m+i]:
                    continue
                if abs(dt[i]) > .24:
                    if (np.count_nonzero(cost[:,j] < np.minimum(cost[i,j],best)+.14)>1 or
                            np.count_nonzero(cost[i,:m] < np.minimum(cost[i,j],assigned_cost[:m])+.14)>1):
                        audit["rejectedAmbiguous"] += 1
                        continue
                    audit["reacquired"] += 1
                speed = (xy[j]-positions[i])/dt[i]
                speed *= min(1., 12/max(.01, np.linalg.norm(speed)))
                velocity[i] = .56*velocity[i] + .44*speed
                positions[i], seen[i] = xy[j], f
                flow[i] = tracked[f][ids[i]] = obs[j][1]
                audit["matches"] += 1
            previous, rects = f, flow
    audit["detours"] = _repair_detours(tracked, observations, ids, fps, anchor)
    audit["gapMatches"] = _recover_gaps(tracked, observations, ids, teams, centers, fps, frames[anchor].shape[1])
    audit["overlapMatches"] = _recover_overlaps(tracked,frames,observations,boxes,registration,ids,teams,centers,fps)
    audit["separatedCrossings"] = _separate_crossings(
        tracked, frames, boxes, registration, dict(zip(ids, teams)), centers, fps)
    audit["teammateSplits"] = _split_teammates(
        tracked, frames, boxes, dict(zip(ids,teams)), centers, fps, anchor)
    audit["contactMatches"] = _recover_contact(tracked,frames,boxes,roster,centers,anchor,fps)
    bridge = _merged_teammates(tracked, frames, roster, anchor, fps)
    if bridge:
        audit["mergedTeammates"] = bridge
    if capacity is not None:
        limits = bounds if bounds else (0.,registration.spec.width)
        audit["lateEntries"] = _late_entries(tracked, observations, frames, roster, centers, anchor, fps,
                                             capacity, (max(0.,limits[0]), min(registration.spec.width,limits[1])))
    paths = _contact_paths(tracked, frames, roster, centers, registration, fps)
    if paths:
        audit["contactPaths"] = paths
    audit["matches"] = sum(len(boxes) for f, boxes in tracked.items() if f != anchor)
    return tracked, audit
