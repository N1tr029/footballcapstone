"""Carrying one registration across a moving camera.

Every real clip pans. Four freely-licensed game videos were checked before writing
this and all four tracked the ball carrier — a phone in the stands, a broadcast
camera, a handheld at a high-school game. So the static-camera assumption that
:class:`PointClickRegistration` makes on its own is not a simplification you can
ship; it is wrong on the first video anyone uploads.

The fix does not need more clicking. A football field is a plane, so the map from
frame *n* to frame *n+1* is itself a homography, and it can be measured from the
paint and the turf texture without anyone naming anything. Compose those hop by hop
onto the one hand-registered frame and every frame is registered.

Two things make it work rather than drift into nonsense:

**The players are masked out.** Twenty-two people running is the most visually
salient motion in the frame and none of it belongs to the camera. Features are taken
from the field surface with the detector's own boxes painted out, so the estimate
describes the camera and not the running back.

**Drift is measured, not hoped about.** Errors compound multiplicatively across a
chain of homographies. Each hop is scored against its own inliers, and a frame whose
estimate is weak reports as unregistered rather than quietly poisoning every frame
after it. ``coverage`` tells you what fraction of the play survived.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field

import numpy as np

from .homography import Homography


def _cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "homography propagation needs opencv: pip install opencv-python"
        ) from e
    return cv2


@dataclass
class HopQuality:
    frame: int
    inliers: int
    tracked: int
    ok: bool
    reason: str = ""


@dataclass
class PropagationReport:
    hops: list[HopQuality] = dc_field(default_factory=list)
    registered: int = 0
    total: int = 0

    @property
    def coverage(self) -> float:
        return self.registered / self.total if self.total else 0.0

    def summary(self) -> str:
        weak = [h for h in self.hops if not h.ok]
        s = (f"registered {self.registered}/{self.total} frames "
             f"({self.coverage * 100:.0f}%)")
        if weak:
            s += f"; {len(weak)} weak hops, first at frame {weak[0].frame}"
        return s


def _stripe_correction(image, h, spec):
    """Estimate a small, independently supported downfield correction.

    Compare each candidate ridge with both sides in *field* coordinates.
    The same stripe remains detectable when the broadcast zooms into a
    shadow or changes exposure. A search never extends half a stripe pitch.
    """
    cv2 = _cv2()
    height, width = image.shape[:2]
    x, y = np.meshgrid(np.arange(spec.goal_a, spec.goal_b + .01, 5.),
                       np.arange(1., spec.width - 1., .35))
    grid = np.column_stack((x.ravel(), y.ravel()))
    u,v = h.to_image(grid).T
    grid = grid[(u>=0)&(u<width)&(v > .09*height)&(v < .83*height)]
    if len(grid)<80:return
    offsets=np.arange(-48,49)*.05
    pixels=h.to_image((grid[:,None,:]+np.column_stack((offsets,np.zeros_like(offsets)))).reshape(-1,2)).reshape(len(grid),len(offsets),2).astype('float32')
    paint=cv2.remap(image,pixels,None,cv2.INTER_LINEAR)
    values=np.minimum(paint[:,:,0],paint[:,:,2]).astype(float)
    # A narrow bright ridge with grass either side is a candidate stripe.
    contrast=values[:,7:-7]-np.maximum(values[:,:-14],values[:,14:])
    centers=offsets[7:-7]
    ids=np.argmax(contrast,axis=1)
    best=contrast[np.arange(len(ids)),ids]
    shift=centers[ids]
    xx,yy=grid.T
    # Require continuous support across the width of the field on each
    # line. Short hash marks, lettering, and player uniforms are insufficient.
    use=np.full(len(best),False)
    for stripe in np.unique(xx):
        selected=(xx==stripe)&(best>14)
        if np.sum(selected)<11:continue
        d=shift[selected]
        t=yy[selected]
        weights=np.ones_like(d)
        for radius in (.5,.26,.15):
            slope,inter=np.polyfit(t,d,1,w=weights)
            errors=np.abs(slope*t+inter-d)
            weights=1/(1+(errors/radius)**2)
        good=errors<.17
        if np.sum(good)<10 or np.ptp(t[good])<5:continue
        use[np.flatnonzero(selected)[good]]=True

    support=grid[use]
    if len(support)<48 or len(np.unique(support[:,0]))<3:return
    cx,cy=support.mean(axis=0)
    x,y=(support-[cx,cy]).T
    # First-order projective displacement. Regularize curvature hardest
    # so that a local estimate cannot stretch an entire end zone.
    design=np.column_stack([np.ones_like(x),x,y,x*x,x*y])
    penalty=np.diag([.1,2.,2.,1e5,1e5])
    w=np.ones(len(design))
    for scale in (.3,.18,.12,.08):
        lhs=design.T*w
        params=np.linalg.solve(lhs@design+penalty,lhs@shift[use])
        errors=np.abs(design@params-shift[use])
        w=1/(1+(errors/scale)**2)
    if np.sum(errors<.15)<40 or len(np.unique(x[errors<.15]))<3:return None
    a,b,c,d,e=params
    local=np.array([[1+b,c,a],[0.,1.,0.],[-d,-e,1.]])
    center=np.array([[1.,0.,cx],[0.,1.,cy],[0.,0.,1.]])
    correction=center@local@np.linalg.inv(center)
    movement=Homography(correction).to_image(grid)-grid

    if not np.isfinite(movement).all() or np.max(abs(movement))>2.25:return None
    return correction


def _field_corners(gray, mask, maximum):
    """Crop only the corner detector. LK and the returned points use full pixels."""
    cv2 = _cv2()
    active = np.flatnonzero(np.any(mask, axis=1))
    if not active.size:
        return None
    y0 = max(0, int(active[0])-8)
    y1 = min(len(mask), int(active[-1])+9)
    points = cv2.goodFeaturesToTrack(
        gray[y0:y1], maxCorners=maximum, qualityLevel=.01, minDistance=8,
        mask=mask[y0:y1], blockSize=7)
    if points is not None:
        points[:,0,1] += y0
    return points


def _stable_perspective(step, width, height):
    """Reject a large change in perspective between adjacent camera frames.

    A zoom or a pan can move the whole image a long way without changing
    its perspective. In contrast, fitting a homography to a small patch of
    turf may send the opposite corner nearly to infinity. Compare the range
    of the projective denominator across the image to its value at center.
    Translation, rotation and uniform scaling do not affect this ratio.
    """
    x, y, z = step[2]
    span = abs(x) * width + abs(y) * height
    center = abs(z + (x * width + y * height) / 2)
    return bool(np.isfinite(step).all() and center > 0 and span <= .05 * center)


def _checked_frames(frames, keys, measure, *, parallel=True, workers=2):
    """Read on the decoder owner, precompute a bounded set of independent checks.

    The video reader and the rolling camera correction are both sequential.
    Only immutable pixel measurements can run ahead, in bounded space.
    """
    import os
    if not parallel or len(keys) < 5 or os.environ.get("HINDSIGHT_SERIAL_TRACKING") == "1":
        for k in keys:
            pixels = frames[k]
            yield k, pixels, measure(k, pixels)
        return

    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    pending = deque()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for k in keys:
            pixels = frames[k]
            pending.append((k, pixels, pool.submit(measure, k, pixels)))
            if len(pending) == workers:
                key, image, future = pending.popleft()
                yield key, image, future.result()
        for key, image, future in pending:
            yield key, image, future.result()


class PropagatedRegistration:
    """One hand-registered anchor, carried across the whole clip.

    Implements the same ``at(frame_index)`` protocol as
    :class:`PointClickRegistration`, so nothing downstream knows the difference.
    """

    def __init__(
        self,
        base: Homography,
        anchor_frame: int = 0,
        spec=None,
        image_size: tuple[int, int] | None = None,
        min_inliers: int = 25,
        max_features: int = 1200,
        mask_boxes: dict[int, list[tuple[float, float, float, float]]] | None = None,
        horizon_frac: float = 0.35,
        motion_width: int | None = None,
    ) -> None:
        from .. import field as fieldmod

        self.base = base
        self.anchor_frame = anchor_frame
        self.spec = spec or fieldmod.NFL
        self.image_size = image_size
        self.min_inliers = min_inliers
        self.max_features = max_features
        self.mask_boxes = mask_boxes or {}
        self.horizon_frac = horizon_frac
        self.motion_width = motion_width

        self._H: dict[int, np.ndarray] = {anchor_frame: base.H.copy()}
        self.report = PropagationReport()

    # ------------------------------------------------------------------ build

    def build(self, source, start: int, stop: int, step: int = 1, *, parallel=False) -> PropagationReport:
        """Walk the clip from the anchor and register every frame.

        ``source`` is a :class:`~gridiron_tracking.video.VideoSource`.
        """
        cv2 = _cv2()

        self.report = PropagationReport(total=0)

        def prepare(img):
            # Estimate the warp at a bounded resolution, retaining every
            # camera tick. Pixel centers map as (x+.5)*scale-.5. Restore
            # full source coordinates before storing or testing paint.
            image_to_motion = None
            h,w = img.shape[:2]
            if self.motion_width and w > self.motion_width:
                mw, mh = self.motion_width, max(1, round(h*self.motion_width/w))
                img = cv2.resize(img, (mw,mh), interpolation=cv2.INTER_LINEAR)
                sx,sy = mw/w,mh/h
                image_to_motion = np.array([[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]])
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            return gray, img, image_to_motion

        def pairs(pool, mask_reader, tail):
            # One reader owns the motion mask cursor. Delay the wait until
            # after field segmentation so a detector batch cannot stall
            # independent image preparation. Compose in source order.
            from collections import deque
            pending = deque()
            last = None
            for i, img in source.frames(start, stop, step):
                gray, img, scale = prepare(img)
                task = None
                if pool is not None and last is not None:
                    j, prior, pixels = last
                    masks = (mask_reader.submit(self.mask_boxes.get, j, []) if mask_reader
                             else self.mask_boxes.get(j, []))
                    # Only recruit two extra workers after the detector has
                    # finished submitting frames. Keep the ten-frame limit.
                    extra = tail and self.mask_boxes.producer_done.is_set() and i % 3 == 0
                    executor = tail if extra else pool
                    task = executor.submit(self._hop, prior, gray, i, prev_image=pixels,
                                           prev_idx=j, regions=masks)
                pending.append((i, gray, img, scale, task))
                last = (i, gray, img)
                if len(pending) >= (10 if mask_reader else 5 if pool else 1):
                    yield pending.popleft()
            yield from pending

        from contextlib import nullcontext
        from concurrent.futures import ThreadPoolExecutor
        pool = ThreadPoolExecutor(4, thread_name_prefix="camera-hop") if parallel else nullcontext()
        from ..detection_stream import MotionMasks
        streamed = parallel and isinstance(self.mask_boxes, MotionMasks)
        reader = ThreadPoolExecutor(1, thread_name_prefix="motion-mask") if streamed else nullcontext()
        import os
        burst = (streamed and (os.cpu_count() or 1) >= 12 and
                 os.getenv("HINDSIGHT_CAMERA_TAIL") == "1")
        helpers = ThreadPoolExecutor(2, thread_name_prefix="camera-tail") if burst else nullcontext()
        with pool as worker, reader as cursor, helpers as tail:
            return self._compose(pairs(worker, cursor, tail))

    def _compose(self, pairs):
        prev_gray = prev_image = prev_idx = previous_sample = None
        to_anchor = np.eye(3)
        for i, gray, img, image_to_motion, task in pairs:
            can_use_pair = task is not None and previous_sample == prev_idx
            previous_sample = i
            self.report.total += 1

            if prev_gray is None:
                prev_gray, prev_idx = gray, i
                prev_image = img
                self._H[i] = self.base.H.copy()
                self.report.registered += 1
                self.report.hops.append(HopQuality(i, 0, 0, True, "anchor"))
                continue

            # A failed hop changes the reference frame for the next pair.
            if can_use_pair:
                step_H, q = task.result()
            else:
                step_H, q = self._hop(prev_gray, gray, i, prev_image=prev_image, prev_idx=prev_idx)
            if step_H is None:
                self.report.hops.append(q)
                # Keep the last registered frame as the reference. Advancing only
                # its pixels would silently omit the unsolved camera motion.
                continue

            # step_H maps previous-frame points to current-frame points. To send a
            # current-frame point back to the anchor we need the inverse, composed
            # onto whatever already took the previous frame there.
            if image_to_motion is not None:
                step_H = np.linalg.solve(image_to_motion, step_H @ image_to_motion)
            to_anchor = to_anchor @ np.linalg.inv(step_H)

            # base.H is field -> anchor pixels; to_anchor is current -> anchor.
            # So field -> current is inv(to_anchor) @ base.H.
            H_i = np.linalg.inv(to_anchor) @ self.base.H
            if abs(H_i[2, 2]) > 1e-12:
                H_i = H_i / H_i[2, 2]
            self._H[i] = H_i
            self.report.registered += 1
            self.report.hops.append(q)
            prev_gray, prev_idx = gray, i
            prev_image = img

        return self.report

    def place_on_field(self, base, anchor, spec):
        """Compose relative camera motion with the independently solved field."""
        if anchor not in self._H:
            raise ValueError("camera could not reach the field reference frame")
        transform = np.linalg.solve(self._H[anchor], base.H)
        for k, matrix in self._H.items():
            placed = matrix @ transform
            self._H[k] = placed/placed[2,2] if abs(placed[2,2]) > 1e-12 else placed
        self.base, self.spec, self.anchor_frame = base, spec, anchor

    def _retry_motion(self, prev_gray, gray, idx, prev_image, regions, failure):
        """Measure pan and zoom on fragmented turf when a full warp failed.

        A four-parameter similarity needs less evidence than a perspective
        warp. Still require two-way optical flow and broad spatial support.
        """
        cv2 = _cv2()
        if prev_image is None:
            return None, failure
        h, w = gray.shape
        # In close-ups, paint or an end zone can separate the grass into
        # several islands. Keep texture on all islands and their borders.
        hsv = cv2.cvtColor(prev_image, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (25,35,35), (95,255,255))
        # Solid end-zone paint may fill the frame. Admit only broad
        # connected color patches, never isolated flags or shirt details.
        color = cv2.inRange(hsv, (0,75,40), (179,255,235))
        color = cv2.morphologyEx(color, cv2.MORPH_OPEN, np.ones((17,17),np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(color)
        if count > 1:
            region = 1 + int(np.argmax(stats[1:,cv2.CC_STAT_AREA]))
            if stats[region,cv2.CC_STAT_AREA] > h*w*.12:
                mask[labels == region] = 255
        mask = cv2.dilate(mask, np.ones((21,21),np.uint8))
        mask[:int(h*.19)] = 0
        mask[int(h*.80):] = 0
        for x1,y1,x2,y2 in regions:
            if self.motion_width and self.image_size:
                sx,sy=w/self.image_size[0],h/self.image_size[1]
                x1,y1,x2,y2=x1*sx,y1*sy,x2*sx,y2*sy
            cv2.rectangle(mask,(int(x1)-10,int(y1)-10),(int(x2)+10,int(y2)+10),0,-1)
        a=cv2.goodFeaturesToTrack(prev_gray,min(500,self.max_features),.0015,6,mask=mask,blockSize=5)
        if a is None or len(a) < self.min_inliers:
            return None,failure
        b,s,_=cv2.calcOpticalFlowPyrLK(prev_gray,gray,a,None,winSize=(25,25),maxLevel=3)
        if b is None:
            return None,failure
        back,t,_=cv2.calcOpticalFlowPyrLK(gray,prev_gray,b,None,winSize=(25,25),maxLevel=3)
        if back is None:
            return None,failure
        keep = (s.ravel()>0)&(t.ravel()>0)&(np.linalg.norm(back-a,axis=2).ravel()<1.)
        aa,bb=a[keep,0],b[keep,0]
        if len(aa)<self.min_inliers:
            return None,failure
        transform,ok=cv2.estimateAffinePartial2D(aa,bb,ransacReprojThreshold=1.5)
        if transform is None or ok is None:
            return None,failure
        support=aa[ok.ravel()>0]
        if len(support)<max(self.min_inliers,.48*len(aa)):
            return None,failure
        if cv2.contourArea(cv2.convexHull(support)) < w*h*.04:
            return None,failure
        if not .88<np.linalg.norm(transform[:,0])<1.12 or abs(transform[1,0])>.08:
            return None,failure
        return np.vstack([transform,[0.,0.,1.]]),HopQuality(idx,len(support),len(a),True,"turf similarity")

    def _hop(self, prev_gray, gray, idx: int, *, prev_image=None, prev_idx=None, regions=None):
        cv2 = _cv2()
        h, w = prev_gray.shape[:2]

        # The crowd is the other big moving thing in frame, and it is above the
        # field. Ignoring the top of the image costs nothing and removes thousands
        # of useless corners.
        top = int(h * self.horizon_frac)
        if prev_image is not None:
            # Screen-fixed scoreboards can supply more corners than the moving
            # grass. A high inlier count on those corners describes the TV overlay,
            # not the camera. Select features on the actual playing surface.
            from .lines import turf_mask
            # The connected-component mask is fresh. Clear excluded rows
            # in place, preserving the full-field connectivity decision.
            mask = turf_mask(prev_image)
            mask[:top] = 0
            mask[int(h*.8):] = 0
        else:
            mask = np.zeros((h,w), np.uint8)
            mask[top:] = 255
        if regions is None:
            regions = self.mask_boxes.get(prev_idx if prev_idx is not None else idx, [])
        elif hasattr(regions, "result"):
            regions = regions.result()
        for (x1, y1, x2, y2) in regions:
            if self.motion_width and self.image_size:
                sx, sy = w/self.image_size[0], h/self.image_size[1]
                x1,y1,x2,y2 = x1*sx,y1*sy,x2*sx,y2*sy
            cv2.rectangle(mask, (int(x1) - 6, int(y1) - 6), (int(x2) + 6, int(y2) + 6), 0, -1)

        def retry(reason, count, inliers=0):
            failure = HopQuality(idx, inliers, count, False, reason)
            return self._retry_motion(prev_gray, gray, idx, prev_image, regions, failure)

        p0 = _field_corners(prev_gray, mask, self.max_features)
        if p0 is None or len(p0) < self.min_inliers:
            return retry("too few features", 0 if p0 is None else len(p0))

        p1, st, _ = cv2.calcOpticalFlowPyrLK(
            prev_gray, gray, p0, None,
            winSize=(21, 21), maxLevel=3,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
        )
        if p1 is None:
            return None, HopQuality(idx, 0, 0, False, "flow failed")

        good0 = p0[st == 1].reshape(-1, 2)
        good1 = p1[st == 1].reshape(-1, 2)
        if len(good0) < self.min_inliers:
            return retry("too few tracked", len(good0))

        H, inl = cv2.findHomography(good0, good1, cv2.RANSAC, 2.0, maxIters=3000)
        n_in = int(inl.sum()) if inl is not None else 0
        if H is None or n_in < self.min_inliers:
            return retry("no consensus", len(good0), n_in)
        if not _stable_perspective(H, w, h):
            return retry("unstable perspective", len(good0), n_in)

        return H, HopQuality(idx, n_in, len(good0), True)

    # --------------------------------------------------------------- protocol

    def at(self, frame_index: int) -> Homography | None:
        H = self._H.get(frame_index)
        return Homography(H) if H is not None else None

    def to_field(self, frame_index: int, image_pts, height_yards: float = 0.0):
        from .camera import ground_points_with_height

        h = self.at(frame_index)
        if h is None:
            return np.full((len(np.atleast_2d(image_pts)), 2), np.nan)
        return ground_points_with_height(
            h, image_pts, height_yards=height_yards, image_size=self.image_size
        )

    # ----------------------------------------------------------------- checks

    def drift_yards(self, frame_index: int, probe=None) -> float:
        """Deprecated: this measured nothing and returned 0.0 on every frame.

        It pushed field points to pixels and back through the *same* homography, which is
        an exact inverse by construction, so it reported perfect stability on a chain of
        composed estimates that may have been drifting badly. Sampled across the reference
        clip it returned 0.0 six times out of six.

        That is the same mistake as the registration it was meant to police: a round trip
        through one map cannot see whether the map is right. Use :meth:`paint_drift`,
        which needs the pixels and so can disagree with the arithmetic.
        """
        import warnings

        warnings.warn(
            "drift_yards round-trips through a single homography and always returns 0; "
            "use paint_drift(frames, spec), which checks against the paint",
            DeprecationWarning, stacklevel=2,
        )
        return float("nan")

    def _follow_pan(self, frames, keys, spec, log, paint_bands=None):
        """Carry stripe corrections across sustained pans and focal-length changes.

        Compare the corrected chain with the independent, unadjusted maps.
        If paint does not corroborate the recovery, leave the chain alone.
        """
        from .vision import _alignment_band, _score_paint

        if not self.image_size or len(keys) < 5:
            return {}
        center = np.array([self.image_size], dtype=float) / 2
        anchor_x = self.base.to_field(center)[0, 0]
        later = [k for k in keys if k > self.anchor_frame and k in self._H]
        travel = [abs(self.at(k).to_field(center)[0, 0] - anchor_x) for k in later]
        # A zoom can have almost no motion at the middle of the image.
        # Compare the ground footprint around the optical axis as well.
        probes = center + np.array([[-.2*self.image_size[0],0.],[.2*self.image_size[0],0.]])
        def footprint(h):
            a,b = h.to_field(probes)
            return np.linalg.norm(b-a)
        base_span = footprint(self.base)
        zoom = [abs(np.log(max(.001,footprint(self.at(k)))/max(.001,base_span))) for k in later]
        if max(travel, default=0.) < 15 and max(zoom, default=0.) < .18:
            return {}
        # Generate the band once for both candidate maps. Keep only scalar
        # scores after each comparison, even for a long clip.
        checks = {k for k, distance, change in zip(later, travel, zoom)
                  if not (distance < 8 and change < .12)}
        def alignment(k, pixels):
            if paint_bands and k in paint_bands:
                return paint_bands[k]
            return _alignment_band(pixels)
        def measure(k, pixels):
            return alignment(k, pixels) if k in checks else None

        baseline_scores, corrected_scores = {}, {}
        # A pan can be accepted only if at least three weak baseline maps
        # improve. For short shots first check that this is possible, keeping
        # the same bands for any needed second pass. Bound storage to 48 MiB.
        bands = {}
        if len(checks)*self.image_size[0]*self.image_size[1] <= 48*1024**2:
            selected = [k for k in later if k in checks]
            def initial(k, pixels):
                band = alignment(k, pixels)
                return band, _score_paint(band, self.at(k), spec)
            for k, _, (band, score) in _checked_frames(frames, selected, initial, workers=4):
                bands[k] = band
                baseline_scores[k] = score
            if sum(v < 3 for v in baseline_scores.values()) < 3:
                return baseline_scores
        residual = np.eye(3)
        updates = {self.anchor_frame: residual}
        recovered = lost = 0
        if bands:
            work = ((k, frames[k], bands.get(k)) for k in later)
        else:
            work = _checked_frames(frames, later, measure, workers=4)
        for k, pixels, band in work:
            current = Homography(self._H[k] @ residual)
            delta = _stripe_correction(pixels, current, spec)
            if delta is not None:
                residual = residual @ delta
                residual = residual / np.linalg.norm(residual[:, 0])
            updates[k] = residual
            if band is None:
                continue
            if k not in baseline_scores:
                baseline_scores[k] = _score_paint(band, self.at(k), spec)
            baseline = baseline_scores[k]
            corrected = corrected_scores[k] = _score_paint(band, Homography(self._H[k] @ residual), spec)
            if np.isfinite(baseline) and np.isfinite(corrected):
                recovered += int(baseline < 3 and corrected >= max(4., 2*baseline))
                lost += int(baseline >= 3 and corrected < .6*baseline)
        if recovered < 3 or lost:
            return baseline_scores
        previous = self.anchor_frame
        for k, correction in updates.items():
            for f in range(previous + 1, k + 1):
                if f in self._H:
                    weight = (f - previous) / (k - previous)
                    self._H[f] = self._H[f] @ ((1 - weight)*updates[previous] + weight*correction)
            previous = k
        if log:
            log(f"    camera motion: recovered field stripes across {recovered} weak pan or zoom checks")
        # At every sampled endpoint the interpolation weight is exactly 1.
        return corrected_scores

    def resnap(self, frames: dict, spec=None, min_score: float = 1.3, log=None, stride=1, *, paint_bands=None) -> dict:
        """Pull every frame's map back onto that frame's paint.

        Propagation composes one homography per hop and the errors multiply, so the chain
        is exact at the anchor and progressively invented after it. Measured on the
        reference clip: paint alignment 3.53 on the anchor frame, 2.6 in the middle, 1.35
        by the end — the last second of the play registered barely better than chance
        while every inlier count along the way looked healthy.

        The correction needs no model and no operator. Each frame already has an estimate
        good to a yard or so, and each frame has its own painted lines; snapping the
        estimate onto them turns a chain that drifts into a chain that is re-grounded
        every frame. Propagation still does the work of getting close — the snap has a
        search window narrower than the gap between yard lines, so it can only correct a
        fit that is nearly right, and on a frame where the paint is hidden it correctly
        declines and the propagated estimate stands.
        """
        from .sideline import refine_width, sideline_offset
        from .vision import paint_alignment, snap_to_paint

        spec = spec or self.spec
        before, after, fixed = [], [], 0
        order = sorted(frames)
        keys = order[::stride]
        if order and keys[-1] != order[-1]:
            keys.append(order[-1])
        scores = self._follow_pan(frames, keys, spec, log, paint_bands) if stride > 1 else {}
        maps = {k: self.at(k) for k in keys if k in self._H}
        def measure(k, pixels):
            if k in scores:
                return scores[k]
            if paint_bands and k in paint_bands:
                from .vision import _score_paint
                return _score_paint(paint_bands[k], maps[k], spec)
            return paint_alignment(pixels, maps[k], spec)

        corrections = {}
        boundaries = {}
        for i, pixels, b in _checked_frames(frames, maps, measure, parallel=stride > 1, workers=4):
            h = maps[i]
            corrections[i] = np.eye(3)
            if b < 6.0:
                h2, a = snap_to_paint(pixels, h, spec, rounds=2)
                before.append(b)
                accept = a > b and a >= min_score
                if accept and stride > 1:
                    delta = np.linalg.solve(h.H, h2.H)
                    accept = abs(delta[2, 2]) >= 1e-8
                    if accept:
                        corrections[i] = delta / delta[2, 2]
                if accept:
                    self._H[i] = h2.H.copy()
                    h = h2
                    fixed += 1
                after.append(a if accept else b)
            if stride > 1 and self.image_size:
                # The stripe score is insensitive to width. Even excellent
                # stripe agreement can coexist with a displaced sideline.
                boundaries[i] = sideline_offset(pixels, h, spec)
        if stride > 1:
            for start, end in zip(keys, keys[1:]):
                if start not in corrections or end not in corrections:
                    continue
                for f in range(start+1, end):
                    if f not in self._H:
                        continue
                    alpha = (f-start)/(end-start)
                    residual = (1-alpha)*corrections[start] + alpha*corrections[end]
                    self._H[f] = self._H[f] @ residual
            adjusted = refine_width(self._H, boundaries, spec, stride)
            if adjusted and log:
                log(f"    sideline paint: adjusted cross-field scale on {adjusted} frames")
        out = {
            "frames": len(before), "resnapped": fixed,
            "before": float(np.median(before)) if before else float("nan"),
            "after": float(np.median(after)) if after else float("nan"),
            "worst_before": float(np.min(before)) if before else float("nan"),
            "worst_after": float(np.min(after)) if after else float("nan"),
        }
        if log and not before:
            log("    no additional paint adjustments needed or supported")
        elif log:
            log(f"    re-snapped {fixed}/{out['frames']} frames onto the paint: "
                f"median alignment {out['before']:.2f} -> {out['after']:.2f}, "
                f"worst {out['worst_before']:.2f} -> {out['worst_after']:.2f}")
        return out

    def paint_drift(self, frames: dict, spec=None, every: int = 25) -> dict[int, float]:
        """Paint alignment at frames across the clip, so drift is visible rather than assumed.

        Propagation composes one homography per hop and errors multiply, so a chain that is
        perfect at the anchor can be yards out by the end of a play. The only check that
        can see that without ground truth is the one that looks at the picture: are this
        frame's drawn yard lines still on this frame's painted ones?

        Returns the score per sampled frame. A run that starts near 3 and ends near 1 has
        drifted into nonsense however clean its inlier counts looked.
        """
        from .vision import paint_alignment

        spec = spec or self.spec
        out: dict[int, float] = {}
        for i in sorted(frames)[::max(1, every)]:
            h = self.at(i)
            if h is None:
                out[i] = float("nan")
                continue
            out[i] = paint_alignment(frames[i], h, spec)
        return out
