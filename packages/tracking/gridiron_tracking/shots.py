"""Continuous footage in, candidate plays out.

Everything else in this package starts from a clip somebody already chose: a spec names
a video, a first frame and a last frame, and the pipeline runs between them. That is the
right shape for measuring accuracy and the wrong shape for footage, because nobody hands
you a five-second window — they hand you a quarter, and a quarter is mostly not football.

Two facts decide how this has to work.

**Long recordings require bounded memory.** The scanner streams thumbnails and
keeps compact descriptors for the current shot plus summaries of completed shots.
For a short desktop upload that fits the available memory budget, the job may
hold decoded frames for the tracker. It drops them on overflow or job exit.

**A broadcast is a sequence of shots, not a video.** The camera cuts — to a replay, to
the coach, to the crowd, to a graphic — and a homography propagated across a cut is not
drifting, it is describing a camera that no longer exists. Registration therefore has to
be per shot, which means the shots have to be found first. This is the step that was
missing, and without it a quarter is not one hard problem but several hundred.

What this does *not* do is decide which shots are plays. It scores them, with features
that are named and measurable, and leaves the call to whoever reads the list — the same
arrangement as registration, for the same reason: a confident wrong answer about which
shots matter is more expensive than an honest shortlist.

The turf fraction is the feature that earns its place. A live play is framed on grass
and almost nothing else is: a crowd shot is a wall of people, a coach is a close-up, a
graphic is flat colour. It does not separate a live play from a *replay* of one — both
are grass — which is why the score is a shortlist and not a verdict.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Iterator

import numpy as np

# OpenCV hue is 0-179, so green turf sits around 35-85. The saturation and value floors
# matter more than the hue window: they are what reject the grey of a stadium roof and
# the near-black of a shadowed tunnel, both of which can land in the green hue bin when
# they are almost colourless and the hue is therefore meaningless.
TURF_HUE = (30, 90)
TURF_SAT_MIN = 40
TURF_VAL_MIN = 40

# A hard cut changes the whole frame at once. A dissolve distributes the
# change across several frames. Look for those bursts within each hard cut.
CUT_DISTANCE = 0.35

# Below this a "shot" is a flash frame, a graphic sting, or the tail of a dissolve.
MIN_SHOT_FRAMES = 8


def play_window(path, shot, maximum_seconds=20):
    """Bound long shots around field motion measured during the linear scan.

    Reuse the scan to avoid seeking and decoding the video again. Preserve a lead
    into the action for field calibration and downstream snap detection.
    The path argument remains for callers using the existing scan API.
    """
    if shot.seconds <= maximum_seconds:
        return shot.start_frame, shot.end_frame + 1
    length = max(1, round(maximum_seconds * shot.fps))
    peak = getattr(shot, "peak_frame", None)
    if peak is None:
        peak = (shot.start_frame + shot.end_frame) // 2
    lead = round(min(8, maximum_seconds / 2) * shot.fps)
    start = min(max(shot.start_frame, peak - lead), shot.end_frame + 1 - length)
    return start, start + length


@dataclass
class Shot:
    """One continuous camera, described by numbers cheap enough to compute streaming."""

    index: int
    start_frame: int
    end_frame: int          # inclusive
    fps: float

    turf: float = 0.0       # mean fraction of the frame that is grass
    turf_sd: float = 0.0    # how much that wandered; a pan across a field is steady
    grid: float = 0.0       # of 16 cells, the fraction that are majority turf
    blob: float = 0.0       # largest single non-turf object, as a fraction of the frame
    motion: float = 0.0     # mean absolute inter-frame change, 0-1
    brightness: float = 0.0
    cut_in: float = 0.0     # how hard the cut into this shot was
    field_grid: float = 0.0  # spread of turf below the measured field horizon
    field_blob: float = 1.0  # foreground occlusion in that same region
    wide_grid: float = 0.0   # sustained full-frame view before a pan to the sideline
    wide_blob: float = 1.0
    field_details: float = 0.0  # small, separate features surrounded by turf
    peak_frame: int | None = None
    closeup: bool = False    # one dominant subject against otherwise bare turf
    idle: bool = False       # inactive span of an uninterrupted camera
    whole_file: bool = False  # one continuous shot covering the entire upload

    @property
    def n_frames(self) -> int:
        return self.end_frame - self.start_frame + 1

    @property
    def seconds(self) -> float:
        return self.n_frames / self.fps if self.fps else 0.0

    @property
    def start_t(self) -> float:
        return self.start_frame / self.fps if self.fps else 0.0

    def playlike(self) -> float:
        """How much this looks like a wide shot of live football, 0 to 1.

        Not the turf fraction, which was the obvious feature and the wrong one. A
        close-up of a quarterback is half grass — it is all background — so it scored
        0.65 here, above a real play, while a genuine 20-second play scored 0.00 because
        a length veto cut it off. Both failures were found by looking at the frames
        rather than at the numbers, which is the only way either would have surfaced.

        What separates a wide field shot is that the grass is *everywhere* and nothing
        large is in front of it:

        ``grid``  of sixteen cells, how many are mostly turf. A close-up has grass in
                  the background cells only; a wide shot has it in nearly all of them.
        ``blob``  the largest single non-turf object. A torso filling the frame is one
                  big blob; twenty-two players at distance are twenty-two small ones.

        Length is now a floor, not a veto. A play is at least a couple of seconds, but
        the upper bound was wrong: broadcasts hold a wide shot through the tackle and
        the aftermath, and a 20-second shot is routinely one play.

        Calibrated against six frames the author labelled by eye. That is enough to
        place a threshold and nowhere near enough to trust the exact value of one — the
        margins below are a frame or two wide. It is a shortlist, not a verdict.

        It still cannot separate a live play from a replay of one. Both are wide, both
        are grass, and what distinguishes them is a graphic wipe and a frame rate that
        are not in these features. Expect replays in the hits.
        """
        if self.idle or self.closeup:
            return 0.
        moving = np.clip(self.motion / 0.04, 0.0, 1.0)
        length = np.clip((self.seconds - 2.0) / 2.0, 0.0, 1.0)
        # A coach may trim a clip to the formation and first step. Only
        # waive the duration penalty for an uninterrupted, very wide upload
        # with sustained field details. Keep the motion test for stills.
        if (self.whole_file and 2 <= self.seconds < 4 and self.field_details >= 14
                and self.wide_grid >= .85 and self.wide_blob <= .18 and self.motion >= .002):
            length = 1.
        # Geometric mean, not a product. The four are each a veto — a zero anywhere is
        # still a zero — but multiplying them outright compounds mediocrity: a genuine
        # play that is merely acceptable on three features scored 0.5 x 0.5 x 0.5 = 0.12
        # and was thrown away. The root keeps "any zero kills it" while letting a shot
        # that is middling everywhere score middling rather than near nothing.
        scores=[]
        for grid,blob in ((self.grid,self.blob),(self.field_grid,self.field_blob),
                          (self.wide_grid,self.wide_blob)):
            spread=np.clip((grid-.55)/.20,0.,1.)
            clear=np.clip((.45-blob)/.20,0.,1.)
            parts=np.array([spread,clear,moving,length],dtype=float)
            scores.append(float(np.exp(np.log(parts).mean())) if (parts>0).all() else 0.)
        # A painted end zone can absorb half of a wide shot into one
        # non-turf blob. Many separated features on the remaining field
        # distinguish that view from a player filling half the frame.
        if self.field_details >= 8:
            scores.append(float(np.cbrt(min(1., self.field_details / 20) * moving * length)))
        return max(scores)

    def why(self) -> str:
        return (f"turf {self.turf:.2f}  grid {self.grid:.2f}  blob {self.blob:.2f}  "
                f"{self.seconds:4.1f}s  motion {self.motion:.3f}  score {self.playlike():.2f}")


def field_region(is_turf):
    """Measure the field beneath a horizon, rather than counting the stadium.

    Keep foreground people in the crop: a large coach/crowd still vetoes it.
    Never promote a thin sliver of turf into a full usable field view.
    """
    import cv2
    height=is_turf.shape[0]
    runs=np.convolve((is_turf.mean(axis=1)>.4).astype(float),np.ones(4)/4,mode="valid")
    starts=np.flatnonzero(runs>=.75)
    if not len(starts):return 0.,1.
    start = int(starts[0])
    end = int(starts[-1]) + 4
    # An elevated sideline camera often includes stands above the far
    # boundary and spectators below the near boundary. Restrict the crop
    # only for a substantial, broadly green band bounded on both sides.
    if (start >= height * .1 and end - start >= height * .2
            and end < height * .95 and is_turf[start:end].mean() >= .6):
        field = is_turf[start:end]
    else:
        field = is_turf[start:]
    if len(field) < max(4, height*.15) or field.shape[1] < 4: return 0., 1.
    # Same unequal cells as array_split, without 16 Python means per frame.
    def cell_starts(n):
        size,extra=divmod(n,4)
        ends=np.arange(4)
        return size*ends+np.minimum(ends,extra)
    rs, cs = cell_starts(len(field)), cell_starts(field.shape[1])
    hits = np.add.reduceat(np.add.reduceat(field, rs, axis=0), cs, axis=1)
    grid=float((hits*2 > np.outer(np.diff(np.r_[rs,len(field)]),np.diff(np.r_[cs,field.shape[1]]))).mean())
    count,_,stats,_=cv2.connectedComponentsWithStats((~field).astype(np.uint8),8)
    blob=float(stats[1:,cv2.CC_STAT_AREA].max()/field.size) if count>1 else 0.
    return grid,blob


def _field_details(stats):
    """Count small interior components in the fixed 160 x 90 thumbnail.

    This is a scale cue from the existing connected components, not a
    player count. Paint, numbers and jerseys all contribute.
    """
    x, y, w, h, area = stats[1:].T
    return int(np.count_nonzero((x > 0) & (y > 0) & (x+w < 160) & (y+h < 90)
                                & (area >= 3) & (area < 90) & (w <= h*1.25)
                                & (h >= 2) & (h < 16)))


def _isolated_foreground(is_turf):
    """Look for a tall central subject with empty grass on either side.

    Ignore the score strip and the stands. A single stripe is too narrow,
    while a row of linemen usually extends well beyond the middle half.
    """
    columns = np.count_nonzero(~is_turf[8:72], axis=0)
    middle = columns[40:120]
    return bool(middle.max() >= 56 and np.count_nonzero(middle >= 36) >= 12
                and columns[:40].sum() + columns[120:].sum() < 64*80*.20)


def _scan_images(cap, stride, save=None):
    """Decode on one thread and prefetch at most six more thumbnails."""
    import cv2

    def decoded():
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            if save is not None:
                save.append(frame)
            if stride <= 1 or not i % stride:
                yield i, _thumbnail(frame, cv2)
            i += 1

    stream = decoded()
    if os.environ.get("HINDSIGHT_SERIAL_TRACKING") == "1":
        yield from stream
        return

    def batch():
        return list(islice(stream, 6))

    # Wait for the reader on cancellation before the caller releases the capture.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="shot-scan") as worker:
        future = worker.submit(batch)
        while images := future.result():
            future = worker.submit(batch)
            yield from images


def _descriptors(path: str | Path, stride: int = 1) -> Iterator[tuple[int, np.ndarray, float, float, float, float, float, float, float, int, bool]]:
    """Frame index, hue histogram, turf fraction, brightness, motion — one frame at a time.

    The desktop can share this decode with the same short upload's tracking job.
    """
    try:
        import cv2
    except ImportError as e:  # pragma: no cover - depends on the install
        raise ImportError("shot segmentation needs opencv: pip install opencv-python") from e

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise FileNotFoundError(f"cannot open {path}")
    from .video import scan_sink, scan_finished
    try:
        save = scan_sink(path, cap)
        if save is not None and save.block is not None and stride == 1:
            from concurrent.futures.process import BrokenProcessPool
            try:
                result = _parallel_scan(cap, save)
            except (BrokenProcessPool, OSError):
                result = None
            if result is not None:
                yield from result
                return
            # Inaccurate metadata or changing frame sizes invalidate the
            # speculative window. Reopen for a normal, complete linear read.
            save.close()
            cap.release()
            cap = cv2.VideoCapture(str(path))
            if not cap.isOpened():
                raise OSError(f"cannot reopen {path}")
            save = None
        with closing(_scan_images(cap, stride, save)) as images:
            yield from _features(images, cv2)
    finally:
        cap.release()
        scan_finished()


def _parallel_scan(cap, scan):
    """Keep the decoder independent of thumbnail conversion and cut scoring."""
    from .frame_workers import submit
    pending = []
    try:
        for i in range(scan.count):
            ok, frame = scan.read(cap, i)
            if not ok or scan.path is None:
                return None
            scan.append(frame)
            if (i+1) % 32 == 0 or i+1 == scan.count:
                # A single leading image supplies the same previous-frame
                # brightness and motion context at every chunk boundary.
                start = i // 32 * 32
                keys = range(max(0,start-1), i+1)
                pending.append(submit(scan, "thumbnails", keys, start))
        if cap.grab():
            return None
        scan.finish()
        return [row for job in pending for row in job.result()]
    finally:
        scan.finish()


def _thumbnail(frame, cv2):
    if frame.shape[:2] == (1080, 1920):
        frame = cv2.resize(frame, (960, 540))
    return cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)


def _features(images, cv2):
    prev_small = None
    for i, small in images:
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]

        is_turf = ((h >= TURF_HUE[0]) & (h <= TURF_HUE[1])
                   & (s >= TURF_SAT_MIN) & (v >= TURF_VAL_MIN))
        turf = float(is_turf.mean())
        grid=float((is_turf[:88].reshape(4,22,4,40).mean(axis=(1,3))>.5).mean())
        n_lab, _, stats, _ = cv2.connectedComponentsWithStats(
            (~is_turf).astype(np.uint8), 8)
        blob = (float(stats[1:, cv2.CC_STAT_AREA].max() / is_turf.size)
                if n_lab > 1 else 0.0)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 8], [0, 180, 0, 256])
        hist = (hist / (hist.sum() or 1.0)).flatten()
        bright = float(np.mean(v) / 255.0)
        grey = (small[:, :, 0].astype(np.float32) + small[:, :, 1] + small[:, :, 2]) / 3
        motion = 0.0 if prev_small is None else float(np.mean(np.abs(grey - prev_small)) / 255.0)
        prev_small = grey
        field_grid,field_blob=field_region(is_turf)
        details = _field_details(stats) if turf > .3 and n_lab > 8 else 0
        isolated = turf > .45 and blob > .075 and _isolated_foreground(is_turf)
        yield i, hist, turf, bright, motion, grid, blob, field_grid, field_blob, details, isolated


def _dissolves(distances, threshold, fps, min_frames=MIN_SHOT_FRAMES):
    """Return boundaries at the clean side of short histogram change bursts.

    Ignore isolated flashes and prolonged movement. A fade can start at
    the very first frame after a hard cut into a title graphic.
    """
    active = distances > threshold / 3
    edges = np.flatnonzero(np.diff(active.astype(np.int8), prepend=0, append=0))
    for start, stop in edges.reshape(-1, 2):
        if (start < min_frames and start != 1) or len(distances) - stop < min_frames:
            continue
        if not 3 <= stop - start <= max(6, round(fps * .5)):
            continue
        burst = distances[start:stop]
        if burst.max() >= threshold / 2 and burst.sum() >= threshold * 1.5:
            yield int(stop - 1)


def _wide_view(values, fps):
    """Look for two continuous seconds of unobstructed field in a moving shot."""
    width = max(1, round(2 * fps))
    if len(values) >= width:
        sums = np.cumsum(np.vstack((np.zeros(4), values[:, [3, 4, 0, 8]])), axis=0)
        windows = (sums[width:] - sums[:-width]) / width
        visible = (windows[:, 2] >= .45) & (windows[:, 1] <= .55)
        details = float(windows[visible, 3].max(initial=0))
        grid, blob = windows[np.argmax(windows[:, 0] - windows[:, 1]), :2]
        if grid >= .75 and blob <= .3:
            return float(grid), float(blob), details
        return 0., 1., details
    return 0., 1., 0.


def _sustained_field(values, fps):
    # Protect a wide view followed by a zoom, even if most of the shot
    # is a close-up. Allow an occasional foreground obstruction.
    n = max(1, round(fps))
    clear = (values[:, 9] == 0) & (values[:, 3] >= .75) & (values[:, 4] < .15)
    sums = np.cumsum(np.r_[0, clear])
    return np.any(sums[n:] - sums[:-n] >= .85*n)


def _camera_windows(values, fps):
    """Split an uninterrupted wide camera at quiet moments, retaining idle spans for census."""
    n = len(values)
    if n < fps * 60:
        yield 0, n, False
        return
    if fps < 1:
        yield 0, n, True
        return

    # Field detail and movement must coincide for most of a two-second interval.
    # A noisy blank field, one flash or a moving crowd alone is insufficient.
    wide = (values[:, 3] >= .65) & (values[:, 4] <= .35)
    motion = values[:, 2]
    moving = wide & (values[:, 8] >= 6) & (motion >= .006)
    width = max(1, round(2 * fps))
    counts = np.cumsum(np.r_[0, moving])
    active = counts[width:] - counts[:-width] >= .6 * width
    if not active.any():
        yield 0, n, True
        return

    # Keep cuts out of bursts of action and avoid a tiny last fragment.
    radius = max(1, round(fps / 2))
    sums = np.cumsum(np.r_[0., motion])
    start = 0
    while start < n:
        stop = n
        if n - start > round(20 * fps):
            lo = start + max(1, round(12 * fps))
            hi = min(start + round(20 * fps), n - round(6 * fps))
            energy = sums[lo+radius:hi+radius+1] - sums[lo-radius:hi-radius+1]
            stop = lo + int(np.argmin(energy))
        yield start, stop, not active[start:stop-width+1].any()
        start = stop


def segment(path: str | Path, fps: float | None = None,
            cut_distance: float = CUT_DISTANCE,
            min_frames: int = MIN_SHOT_FRAMES) -> list[Shot]:
    """Split continuous footage into shots in one pass with bounded decoded storage."""
    try:
        import cv2
    except ImportError as e:  # pragma: no cover
        raise ImportError("shot segmentation needs opencv") from e

    if fps is None:
        cap = cv2.VideoCapture(str(path))
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
        cap.release()

    shots: list[Shot] = []
    cur: list[tuple[float, ...]] = []
    start = 0
    prev_hist = None
    cut_in = 0.0
    last_i = 0

    def close(end_i: int, next_cut: float) -> None:
        nonlocal cur, start, cut_in
        if len(cur) >= min_frames:
            block = np.array(cur, dtype=float)
            cuts = [0, *_dissolves(block[:, 7], cut_distance, fps, min_frames), len(block)]
            for left, right in zip(cuts, cuts[1:]):
                if right - left < min_frames:
                    continue
                distance = cut_in if not left else float(block[left, 7])
                camera = block[left:right]
                for lo, hi, idle in _camera_windows(camera, fps):
                    append_shot(camera[lo:hi], start + left + lo, distance if not lo else 0., idle)
        cur = []
        start = end_i + 1
        cut_in = next_cut

    def append_shot(a, first, distance, idle):
        wide_grid, wide_blob, field_details = _wide_view(a, fps)
        # Smooth a half second of motion and discount the crowd or a wipe
        # during a pan. Keep the preceding frames for field registration.
        width = min(len(a), max(1, round(fps / 2)))
        field = np.maximum(a[:, 3] - a[:, 4], a[:, 5] - a[:, 6])
        motion = a[:, 2] * np.clip(field, 0, 1)
        motion[0] = 0.
        sums = np.cumsum(np.r_[0., motion])
        peak = int(np.argmax(sums[width:] - sums[:-width])) + width // 2
        shots.append(Shot(
            index=len(shots), start_frame=first, end_frame=first + len(a) - 1, fps=fps,
            turf=float(a[:, 0].mean()), turf_sd=float(a[:, 0].std()),
            grid=float(a[:, 3].mean()), blob=float(a[:, 4].mean()),
            field_grid=float(a[:, 5].mean()), field_blob=float(a[:, 6].mean()),
            wide_grid=wide_grid, wide_blob=wide_blob, field_details=field_details, peak_frame=first + peak,
            brightness=float(a[:, 1].mean()),
            # The first frame of a shot has no predecessor inside it.
            motion=float(a[1:, 2].mean()) if len(a) > 1 else 0.0,
            cut_in=distance, idle=idle,
            closeup=bool(field_details < 8 and a[:, 9].mean() >= .4 and
                         not _sustained_field(a, fps)),
        ))

    for i, hist, turf, bright, motion, grid, blob, field_grid, field_blob, details, isolated in _descriptors(path):
        last_i = i
        d = 0.
        if prev_hist is not None:
            # Bhattacharyya: 0 identical, 1 disjoint. Robust to the brightness swings a
            # correlation metric reads as a cut.
            d = float(cv2.compareHist(prev_hist.astype("float32"),
                                      hist.astype("float32"), cv2.HISTCMP_BHATTACHARYYA))
            if d >= cut_distance:
                close(i - 1, d)
                d = 0.
        prev_hist = hist
        cur.append((turf, bright, motion, grid, blob, field_grid, field_blob, d, details, isolated))
    close(last_i, 0.0)
    if len(shots) == 1 and shots[0].start_frame == 0 and shots[0].end_frame == last_i:
        shots[0].whole_file = True
    return shots


def census(shots: list[Shot], threshold: float = 0.35) -> str:
    """What a piece of footage actually contains, said in one block."""
    if not shots:
        return "no shots found"
    total = sum(s.seconds for s in shots)
    hits = [s for s in shots if s.playlike() >= threshold]
    play_t = sum(s.seconds for s in hits)
    lines = [
        f"  shots              {len(shots)} over {total / 60:.1f} min",
        f"  median shot        {np.median([s.seconds for s in shots]):.1f}s",
        f"  candidate plays    {len(hits)}  ({play_t / 60:.1f} min, "
        f"{play_t / total * 100:.0f}% of the footage)",
        f"  on grass at all    {sum(1 for s in shots if s.turf > 0.4)} shots",
        "",
        "  best candidates:",
    ]
    for s in sorted(hits, key=lambda s: -s.playlike())[:12]:
        lines.append(f"    {s.start_t / 60:5.2f}min  frames {s.start_frame}-{s.end_frame}  {s.why()}")
    return "\n".join(lines)
