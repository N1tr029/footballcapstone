"""Recover a goal-facing field from horizontal stripes and the three-yard try mark.

The try mark is a one-yard stroke at field center. The hash marks are shorter
and repeat every yard. Two long stripes alone never identify the end zone.
All distances here are in field yards, with depth measured away from the goal.
"""
from __future__ import annotations

from types import SimpleNamespace
import numpy as np

from ..field import NCAA
from .homography import Homography
from .vision import AutoRegistration


def _strokes(image):
    """Find light horizontal ridges with turf above and below, including worn paint."""
    import cv2
    h, w = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    turf = cv2.inRange(hsv, (24, 40, 29), (91, 255, 255))
    grey = cv2.GaussianBlur(np.minimum(image[:, :, 0], image[:, :, 2]), (5, 3), 0)
    k = max(3, round(w/160))
    contrast = cv2.subtract(grey, np.maximum(np.roll(grey, k, axis=0), np.roll(grey, -k, axis=0)))
    ridges = (np.roll(turf, k, axis=0) > 0) & (np.roll(turf, -k, axis=0) > 0) & (contrast > 26)
    ridges[:k] = ridges[-k:] = False
    ink = cv2.morphologyEx(ridges.astype('uint8'), cv2.MORPH_OPEN, np.ones((1, max(5, round(w*.006))), np.uint8))
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 5), np.uint8))
    stats = cv2.connectedComponentsWithStats(ink)[2][1:]
    ticks = [(x+a/2-w/2, y+b/2, a) for x,y,a,b,area in stats
             if .013*w < a < .12*w and a > 2.7*b and b >= 2 and y > .14*h]
    if not 5 <= len(ticks) <= 120 or not np.any(stats[:, 2] > w*.15):
        return [], [], None
    lines = cv2.HoughLinesP(ink, 1, np.pi/720, round(w*.062), minLineLength=w*.16, maxLineGap=w*.21)
    if lines is None:
        return [], [], None
    out = []
    ys, xs = np.nonzero(ink)
    xs = xs-w/2
    for x1,y1,x2,y2 in sorted(lines.reshape(-1,4), key=lambda r: r[0]-r[2]):
        if x2-x1 < w*.30 or abs(y2-y1) > .11*(x2-x1):
            continue
        m = (y2-y1)/(x2-x1)
        b = y1-m*(x1-w/2)
        if not .08*h < b < .97*h or any(abs(b-v)<.02*h for _,v,_ in out):
            continue
        good = abs(ys-m*xs-b) < k
        support = len(np.unique(xs[good]))/w
        if support < .18:
            continue
        slope, y = np.polyfit(xs[good], ys[good], 1)
        out.append((slope, y, support))
    return sorted(out, key=lambda r:r[1]), np.array(ticks), hsv


def _solutions(lines, ticks, hsv):
    """Rectify convergence of the long lines and check tick spacing in depth."""
    h,w = hsv.shape[:2]
    if len(lines)<2:
        return
    for (m,g,s0), (n,five,s5) in zip(lines,lines[1:]):
        if not (.12*h < g < .55*h and .09*h < five-g < .62*h and s0+s5 > .65):
            continue
        # Require a painted band across the end zone. Midfield logos often
        # have light strokes too, so we also require a separate try mark.
        zone = hsv[max(0,int(g-.19*h)):int(g-.035*h)]
        letter = (zone[:,:,1] < 110) & (zone[:,:,2] > 105)
        if np.mean(letter.any(axis=0)) < .25:
            continue
        c = (n-m)/(five-g)
        if abs(c)*w > .25:
            continue
        m0 = m-c*g
        x,y,width = ticks.T
        u = x/(1+c*x)
        v = (y-m0*x)/(1+c*x)
        frac = (v-g)/(five-g)
        # Each hash column stays straight after this projective rectification.
        # Look for at least four observed strokes spanning the five-yard stripe.
        for i in np.flatnonzero((frac > .05) & (frac < 1.) & (width > .013*w)):
            for j in np.flatnonzero((frac > 1.1) & (v-v[i] > (five-g)*.7) & (abs(u-u[i]) < .25*w)):
                a = (u[j]-u[i])/(v[j]-v[i])
                if abs(a) > .66:
                    continue
                b = u[i]-a*v[i]
                near = (abs(u-(a*v+b)) < np.maximum(.012*w, .35*width)) & (frac > .04)
                if near.sum() < 4:
                    continue
                for k in np.arange(-.01,.086,.002):
                    # d=0 and d=5 are known; solve the remaining perspective
                    # parameter against one-yard ticks. Never extrapolate past
                    # the vanishing line.
                    d = 5*frac/np.maximum(.35,1+5*k*(frac-1))
                    yard = np.rint(d)
                    kept = near & (abs(d-yard)<.145) & (yard>0) & (yard%5!=0) & (1-k*yard>.12)
                    if kept.sum()<4 or not kept[i] or not kept[j]:
                        continue
                    if len(np.unique(yard[kept]))!=kept.sum() or np.ptp(yard[kept])<4:
                        continue
                    # The scale at the goal is constrained by both the width
                    # of a tick and its distance to midfield's transverse axis.
                    size = width*(1-k*yard)/(1+c*x)**2
                    typical = np.median(size[kept])
                    scatter = np.median(abs(size[kept]/typical-1))
                    if scatter>.30:
                        continue
                    for t in np.flatnonzero(~near & (abs(d-3)<.18)):
                        gap = (u[t]-a*v[t]-b)*(1-3*k)
                        if abs(gap)<.14*w or size[t] <= 1.12*typical:
                            continue
                        # This fallback identifies college geometry only.
                        # A different hash spacing cannot be inferred safely.
                        reach = NCAA.mid_y-NCAA.hash_inset+1/3
                        pitch = abs(gap)/reach
                        # An occluding player can truncate several strokes.
                        # In that case require an independent ten-yard line
                        # at the expected depth and one full-length stroke.
                        third = any(s>.45 and abs((five-g)*(1-5*k)*2-(q-g)*(1-10*k)) < (five-g)*.07
                                    for _,q,s in lines if q>five)
                        strong = .73 < typical*1.5/pitch < 1.26 and size[t] < 2.2*typical
                        partial = third and .7 < size[kept].max()*1.5/pitch < 1.3
                        if not (.82 < size[t]/pitch < 1.19 and (strong or partial)):
                            continue
                        if any(abs((five-g)*(1-5*k)*10-5*(q-g)*(1-10*k)) > (five-g)*1.8
                               for _,q,s in lines if q>five and s>.46 and q>g+1.8*(five-g)):
                            continue
                        err = np.mean((d[kept]-yard[kept])**2)+(d[t]-3)**2
                        rank = (kept.sum(), -err-.01*scatter)
                        # Field to depth and transverse offset relative to
                        # the hash column, then image perspective and roll.
                        hash_y = NCAA.mid_y+np.sign(gap)*reach
                        world = np.array([[-1,0,NCAA.goal_b],[0,-1,hash_y],[0,0,1]])
                        depth = np.array([1.,0.,0.])
                        z = np.array([-k,0.,1.])
                        row = g*z + (five-g)*(1-5*k)/5*depth
                        col = a*row + b*z + np.array([0,pitch,0])
                        plane = np.array([col,row,z]) @ world
                        restore = np.array([[1-w/2*c,0,w/2],[m0,1,0],[-c,0,1]])
                        H = Homography(restore @ plane)
                        marks = [(NCAA.goal_b-yard[l], hash_y) for l in np.flatnonzero(kept)]
                        marks.append((NCAA.goal_b-3, NCAA.mid_y))
                        points = np.vstack([ticks[kept,:2],ticks[t,:2]])+[w/2,0]
                        err_yards = np.linalg.norm(H.to_field(points)-marks,axis=1)
                        if err_yards.max() <= .45:
                            yield rank, H, list(zip(marks,points)), (g,five),int(np.sign(gap))


def solve(image):
    lines,ticks,hsv = _strokes(image)
    if len(lines)<2:
        return None
    choices = list(_solutions(lines,ticks,hsv))
    if not choices:
        return None
    rank,h,pairs,depth,side = max(choices,key=lambda c:c[0])
    if any(q[0]==rank[0] and (p!=depth or s!=side) for q,_,_,p,s in choices):
        return None
    return h,pairs,depth,side


def alignment(image, homography):
    """Compare full transverse ridges with the same visible rows shifted off paint.

    A tight end camera can see less than 10% of the field. Densely sample
    across each stripe. Exclude the part of the field behind the camera.
    """
    import cv2
    if homography is None:
        return float("nan")
    h,w = image.shape[:2]
    grey = cv2.GaussianBlur(np.minimum(image[:,:,0],image[:,:,2]),(5,3),0)
    k = max(4, round(w/150))
    contrast = cv2.subtract(grey, np.maximum(np.roll(grey,k,axis=0), np.roll(grey,-k,axis=0)))
    mask = cv2.dilate((contrast>24).astype('uint8'), np.ones((k+1,3),np.uint8))
    x,y = np.meshgrid(np.arange(NCAA.goal_b, NCAA.goal_b-21, -5), np.linspace(1,NCAA.width-1,320))
    pts = np.column_stack([x.ravel(),y.ravel(),np.ones(x.size)])
    sign = np.sign(homography.H[2] @ [NCAA.goal_b,NCAA.mid_y,1])
    def count(offset):
        uv = (pts-[offset,0,0]) @ homography.H.T
        uv = uv[uv[:,2]*sign>1e-8]
        xy = np.rint(uv[:,:2]/uv[:,2:])
        u,v = xy[(xy[:,0]>=0)&(xy[:,0]<w)&(xy[:,1]>k)&(xy[:,1]<h-k)].astype(int).T
        return np.count_nonzero(mask[v,u]),len(u)
    hits,n = count(0.)
    controls,m = np.sum([count(d) for d in (-2.5,2.5)],axis=0)
    if n < 45 or m < 45 or hits+controls<8:
        return float("nan")
    return float((hits/n)/max(.02,controls/m))


def calibrate(frames, fps, level=None, log=lambda *a: None):
    """Require two separate fits to agree on the goal, scale and side of center."""
    if level not in (None,'college','ncaa'):
        return None
    order = sorted(frames)
    prior = None
    probes = np.array([[x,y] for x in (104,109) for y in (20,26.65,33.3)])
    for i in sorted({round(s*fps) for s in (0.,.1,.2,.5,.7,.8,1.,1.25)}):
        if i >= len(order):
            break
        frame = order[i]
        image = frames[frame]
        fit = solve(image)
        if fit is None:
            continue
        h,pairs,depth,side = fit
        score = alignment(image,h)
        if not np.isfinite(score) or score < 1.6:
            continue
        if prior is not None:
            key, prev, prev_pairs, prev_score, prev_side = prior
            delta = h.to_field(prev.to_image(probes))-probes
            if (side == prev_side and frame-key <= fps*.4 and np.isfinite(delta).all()
                    and np.max(np.linalg.norm(delta,axis=1)) < 1.2):
                result = AutoRegistration(homography=prev, spec=NCAA, correspondences=prev_pairs,
                              reading=SimpleNamespace(level="college"), verdict="good",
                              paint=prev_score, notes=["two goal-facing fits with a three-yard mark"])
                result.frame = key
                result.evidence = dict(method="end view", referenceSourceFrame=key,
                                       confirmationFrame=frame, confirmationPaint=score,
                                       hashStrokes=len(prev_pairs)-1)
                log(f"    goal-facing hash column confirmed on frames {key} and {frame}")
                return result
        prior = frame,h,pairs,score,side
    return None
