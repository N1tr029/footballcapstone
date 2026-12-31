"""Check cross-field scale against sustained, visible sideline boundaries.

Five-yard lines constrain the downfield coordinate. They cannot tell whether
a tight view calibrated from two hash rows extrapolates to the right width.
Only update that width, keeping midfield, stripe spacing and perspective.
"""

from __future__ import annotations

import numpy as np


def _edge_offset(frame, h, spec, side):
    """Measured minus expected distance from center, in yards, or None."""
    import cv2

    height, width = frame.shape[:2]
    edge = spec.mid_y * (1 + side)
    # Probe at quarter-yard intervals along the sideline. Cull columns
    # before remapping, particularly useful for the tightest zooms.
    x = np.arange(.125, spec.length, .25)
    ends = np.column_stack((np.repeat(x, 2), np.tile([edge-7, edge+7], len(x))))
    p = h.to_image(ends).reshape(-1, 2, 2)
    x = x[np.all((p.max(1) > 0) & (p.min(1) < [width, height]), axis=1)]
    if len(x) < 18:
        return None

    # Rows run from inside to outside on both sides of the field.
    offsets = np.arange(-70, 51) * .1
    grid = np.stack(np.meshgrid(x, edge + side * offsets), axis=-1)
    uv = h.to_image(grid.reshape(-1, 2)).reshape(grid.shape).astype(np.float32)
    u, v = uv.transpose(2, 0, 1)
    valid = (u >= 1) & (u < width-1) & (v >= 1) & (v < .84*height)
    b, g, r = cv2.remap(frame, uv, None, cv2.INTER_LINEAR).astype(np.float32).transpose(2, 0, 1)
    turf = ((g-b > 10) & (g >= r)) | ((r-g > 37) & (r-b > 32))
    white = np.minimum(np.minimum(b, g), r)
    chroma = b - g

    def sample(a, shift):
        return a[30+shift:111+shift]

    # A bright inside edge, sometimes just a thin outline against a
    # colored border. Require turf extending almost three yards inside
    # it to reject the *next* parallel stripe beyond the team area.
    power = (sample(white, 1) - sample(white, -1)
             + .4*(sample(white, 3) - sample(white, -3))
             + .55*(sample(chroma, 4) - sample(chroma, -4)))
    ridge = np.maximum(sample(white, 1), sample(white, 2))
    power *= (sample(valid, 5) & sample(valid, -29)
              & (ridge > sample(white, -4) + 10)
              & sample(turf, -4) & sample(turf, -6)
              & sample(turf, -20) & sample(turf, -29))
    peaks = power.argmax(axis=0)
    use = power[peaks, np.arange(len(x))] >= 24
    if use.sum() < 16:
        return None
    measured = sample(offsets, 0)[peaks[use]]
    # A width adjustment must hold across the visible boundary. A logo,
    # graphic, diagonal edge or tilted map needs a different explanation.
    center = np.median(measured)
    agree = np.abs(measured - center) < .35
    if agree.sum() < max(16, .4 * valid[30:111].any(axis=0).sum()):
        return None
    span = np.ptp(x[use][agree])
    if span < 4 or abs(center) > 3.8:
        return None
    return float(np.mean(measured[agree]))


def sideline_offset(frame, h, spec):
    """Use a single visible boundary, or require agreement when both show."""
    offsets = [_edge_offset(frame, h, spec, sign) for sign in (-1, 1)]
    values = [d for d in offsets if d is not None]
    if not values or max(values) - min(values) > .6:
        return None
    return sum(values) / len(values)


def refine_width(maps, offsets, spec, stride):
    """Blend corroborated scale measurements on an unbroken motion chain.

    Require four successive observations at roughly 4 Hz. Keep through
    short occlusions, attenuate over longer gaps, and never fill holes.
    """
    if len(offsets) < 4:
        return 0
    indices = np.array(sorted(maps))
    runs = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
    return sum(_refine_run(maps, run, offsets, spec, stride) for run in runs)


def _refine_run(maps, indices, offsets, spec, stride):
    keys = [f for f in indices if f in offsets]
    accepted = set()
    aligned = set()
    for i in range(3, len(keys)):
        window = keys[i-3:i+1]
        if window[-1] - window[0] > 3*stride:
            continue
        values = [offsets[k] for k in window]
        if None in values or max(values)-min(values) > .6:
            continue
        if abs(sum(values)/4) >= .8:
            accepted.update(window)
        elif max(abs(value) for value in values) <= .25:
            aligned.update(window)
    if not accepted:
        return 0

    # Protect well-aligned intervals when the camera starts moving.
    # Two separately convincing runs implying an abrupt jump in width
    # are ambiguous. Avoid introducing a camera jump between them.
    anchors = sorted(accepted | aligned)
    raw = np.array([offsets[k] if k in accepted else 0. for k in anchors])
    if np.any(abs(np.diff(raw)) > .6 * np.maximum(1., np.diff(anchors)/stride)):
        return 0

    # Median filtering suppresses fractional-pixel flicker. Interpolate
    # the residual on the field plane, never interpolate image cameras.
    shifts = [np.median([raw[j] for j in range(max(0, i-1), min(len(anchors), i+2))
                         if abs(anchors[j]-f) <= stride]) for i, f in enumerate(anchors)]
    delta = np.interp(indices, anchors, shifts)
    pos = np.searchsorted(anchors, indices)
    left, right = np.take(anchors, [pos-1, pos], mode="clip")
    distance = np.minimum(abs(indices-left), abs(indices-right)) / stride
    # Do not introduce a scale pulse when a fast sweep temporarily hides
    # the stripe and the same width is confirmed on the other side.
    low, high = np.take(shifts, [pos-1, pos], mode="clip")
    bridged = (left < right) & (right-left <= 12*stride) & (abs(low-high) <= .6)
    distance[bridged] = 0.
    delta *= np.clip((9-distance)/6, 0., 1.)
    changed = 0
    for f, shift in zip(indices, delta):
        if abs(shift) < 1e-6:
            continue
        correction = np.eye(3)
        correction[1, 1] += shift/spec.mid_y
        correction[1, 2] = -shift
        maps[f] = maps[f] @ correction
        changed += 1
    return changed
