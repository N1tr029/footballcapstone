"""Read unobstructed painted numerals across a shot, not a single chosen frame.

The field is a plane. Image-to-image registration lets a numeral revealed later
constrain an earlier view without any clicked field points.
"""
from __future__ import annotations

from collections import Counter,defaultdict
from functools import cache, partial
from types import SimpleNamespace
import subprocess
import numpy as np


def line_offsets(lines, y):
    """Count five-yard intervals, including missing lines obscured by players."""
    gaps = np.diff([line.x_at(y) for line in lines])
    pitch = np.median(gaps)
    if pitch <= 0:
        return list(range(len(lines)))
    steps = np.maximum(1, np.rint(gaps / pitch)).astype(int)
    # A partial line or a false detection shouldn't silently change the grid.
    steps[np.abs(gaps / pitch - steps) > .28] = 1
    return [0, *np.cumsum(steps).tolist()]


def _hash_peaks(image, h, spec):
    """Measure repeated one-yard ticks away from continuous five-yard lines."""
    import cv2
    from scipy.signal import find_peaks
    from .homography import Homography
    xs = [x for x in range(10,111) if x % 5]
    ys = np.arange(-3., spec.width, .1)
    x, y = np.meshgrid(xs, ys)
    coordinates = h.to_image(np.column_stack((x.ravel(),y.ravel()))).reshape(*x.shape,2)
    paint = cv2.inRange(cv2.cvtColor(image,cv2.COLOR_BGR2HSV), (0,0,135),(179,85,255))
    paint = cv2.dilate(paint, np.ones((3,9),np.uint8))
    hits = cv2.remap(paint,coordinates.astype("float32"),None,cv2.INTER_NEAREST)
    support = np.count_nonzero(hits,axis=1)
    peaks = find_peaks(support,distance=30,height=8,prominence=5)[0]
    ticks = [i for i in peaks if ys[i] < spec.width-13]
    return ys,support,ticks


def _hash_support(peaks, spec):
    # Require both rows. Single stripes, team logos and one visible hash
    # row cannot distinguish the field levels.
    ys,support,ticks=peaks
    return min(max((int(support[i]) for i in ticks if abs(ys[i]-target)<=1.25), default=0)
               for target in spec.hashes)


def _number_row(points, boundary, height):
    """Separate the far numerals from sideline graphics and a midfield logo."""
    slope,intercept=boundary
    offsets=[y-slope*x-intercept for x,y in points]
    groups=[[p for p,delta in zip(points,offsets) if abs(delta-depth)<=height*.033]
            for depth in offsets if depth>=height*.05]
    return max(groups,key=len,default=[])


def align_hashes(image, h, spec, peaks=None):
    """Check depth extrapolation with both rows of one-yard ticks.

    The far number row and far boundary occupy a narrow strip. Even a small
    offset there can move a receiver many yards across the near boundary.
    Correct only the cross-field scale, keeping longitudinal assignment fixed.
    """
    from .homography import Homography
    ys,support,ticks=peaks if peaks is not None else _hash_peaks(image,h,spec)
    if len(ticks)<2:
        return h, None
    near, far = sorted(sorted(ticks,key=lambda i:-support[i])[:2])
    depth = np.array(spec.hashes)-spec.width
    scale = float(np.dot(ys[[near,far]]-spec.width,depth)/np.dot(depth,depth))
    residual = np.max(np.abs(spec.width+scale*depth-ys[[near,far]]))
    # A different league's hash spacing, ambiguous paint or a cropped row
    # leaves the original map intact.
    if not .72 <= scale <= 1.4 or residual > 1.25 or abs(scale-1)<.045:
        return h, None
    matrix = np.array([[1,0,0],[0,scale,spec.width*(1-scale)],[0,0,1]])
    return Homography(h.H @ matrix), dict(scale=scale, tickCounts=support[[near,far]].tolist())


def _paired_digits(image, line, y1, y2, pitch):
    """Rectify the gap between digits around the stripe, which OCR can read as 1.

    Work in units of the five-yard pitch. Sample along the fitted yard line
    to keep sloping numbers upright and remove only the central half-yard.
    Preserve the original pixel coordinates for the field fit.
    """
    half = round(.38 * pitch)
    gap = max(1, round(.05 * pitch))
    rows = np.arange(y1, y2)
    if not len(rows) or half <= gap:
        return None
    centers = np.rint(line.x_at(rows)).astype(int)
    if centers.min() < half or centers.max() + half > image.shape[1]:
        return None
    offsets = np.r_[-half:-gap, gap:half]
    return image[rows[:, None], centers[:, None] + offsets]


def number_candidates(image,boxes=(),native=None, *, require_reference=False, reference_sideline=None):
    import cv2
    from .lines import find_yard_lines
    from ..jerseys import read_crop
    height,width=image.shape[:2]
    lines=find_yard_lines(image,min_length_px=width*.02,min_support=width*.25,max_lines=20)
    lines=[l for l in lines if width*.04<l.x_at(height*.25)<width*.96]
    lines.sort(key=lambda l:l.x_at(height*.25))
    if len(lines)<3:
        return [],[],lines
    pitch=float(np.median(np.diff([l.x_at(height*.25) for l in lines])))
    if pitch<width*.04:
        return [],[],lines
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    mask=cv2.inRange(hsv,(0,0,140),(179,80,255));mask[:int(height*.14)]=0;mask[int(height*.45):]=0
    for box in boxes:
        x1,y1,x2,y2=map(int,box)
        cv2.rectangle(mask,(max(0,x1-3),max(0,y1-3)),(x2+3,y2+3),0,-1)
    for line in lines:
        cv2.line(mask,(round(line.x_at(0)),0),(round(line.x_at(height)),height),0,max(3,round(width/240)))
    # Rows outside the possible number band have already been zeroed. Restore
    # full-frame coordinates before comparing glyphs with the yard lines.
    top, bottom = int(height*.14), int(height*.45)
    if bottom <= top:
        return [], [], lines
    _,_,stats,_=cv2.connectedComponentsWithStats(mask[top:bottom])
    stats[1:,1] += top
    glyphs=[s for s in stats[1:] if width*.006<=s[2]<=width*.09 and height*.015<=s[3]<=height*.07 and s[4]>=width*.09]
    labels=[];rows=[];regions=[]
    for index,line in enumerate(lines):
        near=[s for s in glyphs if abs(s[0]+s[2]/2-line.x_at(s[1]+s[3]/2))<pitch*.5]
        if len(near)<2:
            continue
        y=float(np.median([s[1]+s[3]/2 for s in near]));near=[s for s in near if abs(s[1]+s[3]/2-y)<height*.025]
        if not near or not any(s[0]+s[2]/2<line.x_at(y) for s in near) or not any(s[0]+s[2]/2>line.x_at(y) for s in near):
            continue
        x=line.x_at(y);rows.append([x,y])
        regions.append((index, line, near, x, y))
    if require_reference:
        # Numerals can only anchor this branch when there is a boundary
        # and a row at a physically plausible depth. Reject before OCR.
        if len(rows) < 2:
            return [], [], lines
        boundary = reference_sideline() if reference_sideline is not None else far_sideline(image)
        rows = _number_row(rows, boundary, height) if boundary else []
        if len(rows) < 2:
            return [], [], lines
    for index, line, near, x, y in regions:
        xa,xb=max(0,round(x-.62*pitch)),min(width,round(x+.62*pitch))
        ya,yb=max(0,round(y-height*.035)),min(height,round(y+height*.035))
        txa=max(0,min(s[0] for s in near)-8);txb=min(width,max(s[0]+s[2] for s in near)+8)
        tya=max(0,min(s[1] for s in near)-8);tyb=min(height,max(s[1]+s[3] for s in near)+8)
        digits = _paired_digits(image, line, tya, tyb, pitch)
        # Keep the original wide and glyph crops for labels near the image edge,
        # or if a missing yard line makes the estimated pitch unreliable.
        wide, tight = image[ya:yb, xa:xb], image[tya:tyb, txa:txb]
        stretches = (2, 3, 4, 5)
        crops = [(wide, stretches), (tight, stretches)]
        if digits is not None:
            # Spend the same eight OCR attempts, trying the stripe-free view first.
            crops = [(digits, (3, 4)), (wide, (2, 3, 4)), (tight, (3, 4, 5))]
        votes=Counter();confidence={}
        for original, scales in crops:
            crop=cv2.rotate(original,cv2.ROTATE_180)
            for stretch in scales:
                upright=cv2.resize(crop,None,fx=1,fy=stretch)
                try:
                    readings=read_crop(upright,native=native)
                except (OSError,subprocess.TimeoutExpired,ValueError):
                    readings=[]
                for reading in readings:
                    n=reading["number"]
                    if n in (10,20,30,40,50) and reading["confidence"]>=.85:
                        votes[n]+=1;confidence[n]=max(confidence.get(n,0),reading["confidence"])
                if len(votes)==1 and sum(votes.values())>=2:
                    break
            if len(votes)==1 and sum(votes.values())>=2:
                break
        if votes and len(votes)==1:
            n=votes.most_common(1)[0][0]
            labels.append({"number":n,"pixel":[float(x),float(y)],"gridIndex":index,"confidence":confidence[n]})
    return labels,rows,lines


def far_sideline(image, *, quick=False):
    import cv2
    height,width=image.shape[:2];hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    if height < 4 or width <= 60:
        return None
    paint=cv2.inRange(hsv[:height//4],(0,0,140),(179,80,255))
    turf=cv2.inRange(hsv,(25,40,35),(95,255,255))
    # A long white edge with grass only on its field side is already
    # unambiguous at a fifth of a degree. Measure the original pixel endpoints
    # and use the finer scan for short, occluded or low-contrast boundaries.
    if quick:
        winner = _sideline_candidate(paint, turf, np.pi/900)
        if winner and winner[0] >= .75:
            return winner[1:]
    winner = _sideline_candidate(paint, turf, np.pi/1800)
    return winner[1:] if winner else None


def _sideline_candidate(paint, turf, theta):
    import cv2
    height, width = turf.shape
    lines=cv2.HoughLinesP(paint,1,theta,100,minLineLength=int(width*.2),maxLineGap=30)
    candidates=[]
    for x1,y1,x2,y2 in (lines.reshape(-1,4) if lines is not None else []):
        if abs(x2-x1)<50 or abs((y2-y1)/(x2-x1))>.2:
            continue
        slope=(y2-y1)/(x2-x1);intercept=y1-slope*x1
        xs=np.arange(30,width-30,5);ys=np.rint(xs*slope+intercept).astype(int)
        below=turf[np.clip(ys+15,0,height-1),xs].mean()/255
        above=turf[np.clip(ys-15,0,height-1),xs].mean()/255
        if below>.65:
            candidates.append((below-above+abs(x2-x1)/width*.3,slope,intercept))
    return max(candidates) if candidates else None


def image_registration(source,target,source_boxes=(),target_boxes=()):
    import cv2
    def describe(image,boxes):
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV);mask=cv2.inRange(hsv,(25,20,30),(100,255,255))
        for box in boxes:
            x1,y1,x2,y2=map(int,box);cv2.rectangle(mask,(x1,y1),(x2,y2),0,-1)
        return cv2.ORB_create(nfeatures=5000).detectAndCompute(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),mask)
    a,da=describe(source,source_boxes);b,db=describe(target,target_boxes)
    if da is None or db is None:
        return None
    matches=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da,db,k=2)
    good=[m for pair in matches if len(pair)==2 for m,n in [pair] if m.distance<.7*n.distance]
    if len(good)<25:
        return None
    h,inliers=cv2.findHomography(np.float32([a[m.queryIdx].pt for m in good]),
        np.float32([b[m.trainIdx].pt for m in good]),cv2.RANSAC,3)
    return h if inliers is not None and inliers.sum()>=25 else None


def calibrate(frames,boxes,*,fps,cache_dir,level=None,log=lambda *a:None,quick=False):
    """Use later readable labels to calibrate the same camera's earlier paint."""
    from ..jerseys import native_binary, native_session
    with native_session(native_binary(cache_dir)) as native:
        return _calibrate(frames,boxes,fps,native,level,log,quick=quick)


def _calibrate(frames,boxes,fps,native,level,log,*,quick=False):
    from ..field import NFL,NCAA,HIGH_SCHOOL
    from .homography import Homography,transform
    from .vision import AutoRegistration, _PaintMasks, _score_paint, turf_overlap, sanity_problems, snap_to_paint

    order=sorted(frames);reference=None;reference_lines=[];row_points=[]
    votes=defaultdict(list);evidence=[];tried=0
    # Evaluate Hough lazily, only for plausible rows. Keep one result per
    # sampled index in this shot, including the eventual fixed reference.
    @cache
    def sideline_at(frame):
        return far_sideline(frames[frame], quick=True) if quick else far_sideline(frames[frame])

    attempted_offsets = set()
    masks = None
    samples = order[::max(1,round(fps/5))][:45]
    # Give a static, partially obscured number time to become readable.
    # Keep the same reference and retry the intervening images on failure.
    # Two quick checks, then short bursts every two seconds. Read adjacent
    # frames in each burst to test agreement, including competing readings.
    early = [0, 1] + [i for start in range(10, len(samples), 10)
                      for i in range(start, start + 4)]
    for i in dict.fromkeys(early + list(range(len(samples)))):
        if i >= len(samples):
            continue
        # For background uploads, sample distinct views while looking for
        # the first usable sideline. Once found, allow adjacent frames for
        # consensus. Leave the exhaustive search to explicit reanalysis.
        if quick:
            if tried >= 16 or (reference is None and tried >= 4):
                break
            if reference is None and i > 1 and i % 10:
                continue
        frame = samples[i]
        if quick and reference is None:
            labels,rows,lines=number_candidates(frames[frame],boxes.get(frame,[]),native,
                                               require_reference=True, reference_sideline=partial(sideline_at,frame))
        else:
            labels,rows,lines=number_candidates(frames[frame],boxes.get(frame,[]),native)
        tried+=1
        if reference is None:
            if len(rows)<2 or len(lines)<3:
                continue
            if not quick:
                boundary=sideline_at(frame)
                if boundary is None:
                    continue
                rows=_number_row(rows,boundary,frames[frame].shape[0])
                if len(rows)<2:
                    continue
            reference=frame;reference_lines=lines;row_points=list(rows)
            offsets=line_offsets(lines,frames[reference].shape[0]*.25)
        if not labels:
            continue
        mapping=np.eye(3) if frame==reference else image_registration(frames[frame],frames[reference],
            boxes.get(frame,[]),boxes.get(reference,[]))
        if mapping is None:
            continue
        pitch=float(np.median(np.diff([l.x_at(frames[reference].shape[0]*.25) for l in reference_lines])))
        for label in labels:
            pixel=transform(mapping,[label["pixel"]])[0]
            index=min(range(len(reference_lines)),key=lambda i:abs(reference_lines[i].x_at(pixel[1])-pixel[0]))
            if abs(reference_lines[index].x_at(pixel[1])-pixel[0])>pitch*.3:
                continue
            votes[offsets[index]].append((label["number"],frame));evidence.append({**label,"frame":frame,"referenceGridIndex":offsets[index]})
        agreed={}
        for index,observed in votes.items():
            count=Counter(n for n,_ in observed);number,support=count.most_common(1)[0]
            if support/sum(count.values())>=.8:
                agreed[index]=number
        if len(set(agreed.values()))<2 or len({f for seen in votes.values() for _,f in seen})<2:
            continue
        options=[]
        for index,number in agreed.items():
            for x in (10+number,110-number):
                base=x-5*index
                matching=[i for i,n in agreed.items() if abs(50-abs((base+5*i)-60)-n)<.01]
                if len(matching)>=2 and len({agreed[i] for i in matching})>=2:
                    options.append((len(matching),base))
        if not options:
            continue
        _,base=max(options)
        if any(not 10<=base+5*i<=110 for i in offsets):
            continue
        # All fit points come from the one fixed reference. More votes
        # only change its fit if they change which stripe was identified.
        if base in attempted_offsets:
            continue
        attempted_offsets.add(base)
        sideline=sideline_at(reference);row=np.polyfit(np.array(row_points)[:,0],np.array(row_points)[:,1],1)
        results=[]
        specs=[NFL,NCAA,HIGH_SCHOOL]
        if level in ("nfl","college","high_school"):
            specs=[{"nfl":NFL,"college":NCAA,"high_school":HIGH_SCHOOL}[level]]
        # NCAA and high school use the same outer dimensions and numeral
        # inset. Fit each distinct stripe geometry once, then evaluate the
        # measured hash peaks separately against each league's hash rows.
        geometries = defaultdict(list)
        for spec in specs:
            geometry = (spec.width, spec.length, spec.goal_a, spec.goal_b, spec.number_inset)
            geometries[geometry].append(spec)
        for levels in geometries.values():
            spec = levels[0]
            pairs=[]
            for index,line in zip(offsets,reference_lines):
                slope=(line.x_at_bottom-line.x_at_top)/(line.y_bottom-line.y_top)
                intercept=line.x_at_top-slope*line.y_top
                for (a,b),field_y in ((sideline,spec.width),(row,spec.width-spec.number_inset-1)):
                    x=(slope*b+intercept)/(1-slope*a);y=a*x+b
                    pairs.append(((base+5*index,field_y),(x,y)))
            try:
                h=Homography.fit(np.array([a for a,_ in pairs]),np.array([b for _,b in pairs]),threshold_px=8)
            except (ValueError, np.linalg.LinAlgError):
                continue
            problems=sanity_problems(h,(frames[reference].shape[1],frames[reference].shape[0]),spec,correspondences=pairs)
            if problems:
                continue
            if masks is None and len(geometries) > 1:
                masks = _PaintMasks.measure(frames[reference])
            shared = {} if masks is None else {"masks": masks}
            h,score=snap_to_paint(frames[reference],h,spec,**shared)
            turf=turf_overlap(frames[reference],h,spec,**shared)
            if np.isfinite(score) and score>=1.6 and turf>=.75:
                peaks=_hash_peaks(frames[reference],h,spec)
                for candidate in levels:
                    results.append((_hash_support(peaks,candidate),score,candidate,h,pairs,turf,peaks))
        if results:
            # Long yard lines can give a high score at the wrong depth.
            # Prefer a fit with two confirmed hash rows over an unsupported
            # extrapolation. If neither has both rows, keep the paint score.
            count,score,spec,h,pairs,turf,peaks=max(results,key=lambda r:(r[0],r[1]))
            adjusted,hashes=align_hashes(frames[reference],h,spec,peaks)
            if hashes is not None:
                if masks is None:
                    masks = _PaintMasks.measure(frames[reference])
                adjusted_score=_score_paint(masks.band,adjusted,spec)
                adjusted_turf=turf_overlap(frames[reference],adjusted,spec,masks=masks)
                if adjusted_turf>=.75 and adjusted_score>=max(1.6,score*.9):
                    h,score,turf=adjusted,adjusted_score,adjusted_turf
                else:
                    hashes=None
            result=AutoRegistration(homography=h,spec=spec,correspondences=pairs,
                reading=SimpleNamespace(level={"NFL":"nfl","NCAA":"college","NFHS":"high_school"}[spec.name]),
                verdict="good",paint=score,turf=turf,
                notes=["automatic temporal numeral OCR and measured paint intersections; no clicked calibration points"])
            result.frame=reference
            result.evidence={"numbers":evidence,"referenceSourceFrame":reference,"framesExamined":tried,
                "hashSupport":{r[2].name:r[0] for r in results}}
            if hashes is not None:
                result.evidence["hashCorrection"]=hashes
            log(f"    automatic paint calibration: source {reference}, {len(evidence)} numeral readings, paint {score:.2f}")
            return result
        if tried>=45:
            break
    return None
